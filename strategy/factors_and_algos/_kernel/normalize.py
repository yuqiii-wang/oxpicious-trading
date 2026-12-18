"""SignalNormalizer — the kernel comb's INPUT stage (2026-12-14).

User-directed, verbatim: "for constituent signals, before loading, let
do normalization that signal need to reference itself to normalize
confidence so that all signal types have the same weight from the
beginning with normalized confidence, add signal normalization before
strategy run and training start".

A picked-up event used to replay FLAT: every event of every family at
±100, whatever the analysis tier recorded as its confidence. The
recorded bp confidence is evidence on scales that differ by an order of
magnitude between families (10 test indices: a macd sell reads a 29bp
median, a ma_cross sell 39bp, a custom fire 443bp), so it could never
feed the engine raw — and flat it carried no information at all.

THE STAGE. Each event's size is its recorded confidence's OWN-HISTORY
PERCENTILE RANK:

  - the pool is the SAME FAMILY's earlier events of the SAME SIDE on the
    SAME code — a BUY is ranked against the buys that precede it, a SELL
    against the sells. Each pool is one series, so both sides of
    every family land on the same distribution and no family's exits
    come out systematically weaker than its entries;
  - CAUSAL, EXPANDING within the 5Y LOOKBACK CAP: the pool is the event
    itself and every earlier event of its series within
    ``MAX_LOOKBACK.days`` of the event's own date (older events evicted;
    2026-12-15 — the pool was unbounded before), never a later one. The
    stage reads nothing from the future, and appending bars never
    rewrites an earlier event's size — the incremental run's stored rows
    reproduce;
  - WEAK precedence on ties (the share of the pool at or below the
    event): the rank lies in (0, 1], and a pool of equal confidences
    ranks every member 1.0 — a family whose evidence never varies keeps
    its flat full-size replay.

The rank is mapped onto the engine scale INSIDE A BAND::

    conf = 100 · (floor + (1 − floor) · rank)

so a family's strongest-so-far evidence trades at full size and its
weakest at ``100 · floor`` (75 by default). Every family's events share
one distribution on that band, however different their bp scales are —
all signal types weigh the same from the beginning, and the size still
follows the evidence.

SIZE-ONLY BY THE BAND (the floor is not a free choice). The gate kernel
averages over ALL gate families, so a LONE event reads ``conf / N`` and
fires only when that clears the dust threshold (5.0). At the default
floor the weakest event still fires alone for up to N = 15 (the index
nightly's family count): the stage scales a decision the family's
detector already made and never removes it — the gate-control
principle. A lower floor lets weak lone events drop through the
threshold (measured on the 10 test indices, the share of lone events
that keep firing at N = 15 is 57% at a 0.5 floor and 31% at 0.0).

Families that record no confidence keep the flat replay: the debt
roof/floor algos (their own state machine — no ``hist_*`` evidence) and
any frame without the evidence column pass through untouched.

WHERE IT RUNS. On each family's frame at FETCH time — the collector's
mixed fetch (the strategy run) and the trainer's one fetch, both through
``AlgoSignalCollector.set_kernel_sources_cfg`` — never per blend: the
rank is built on the code's WHOLE fetched history before any segment
slices it, so the trainer's out-of-sample span is graded on ranks that
carry the in-sample history (a per-segment rank would start cold at the
split). Binary (single-family) runs fetch through the family's own algo
and stay the flat replay of the recorded signal timing.

cudf note (cudf-dtypes): ONE per-series HOST core. The expanding
weak-precedence rank over SPARSE events has no cuDF-native form (a
grouped ``expanding().rank`` drops to CPU pandas and ranks ties to
their average), so the three columns the stage reads unwrap once via
``host_array``, each (code, side) series ranks in one blocked matrix
pass, and the magnitude lands on the frame as one float64 host column.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import host_array, safe_columns
from _common.labels import ACTION_CODE
from _common.lookback import MAX_LOOKBACK

from strategy.factors_and_algos._kernel.config import NormalizeCfg
from strategy.factors_and_algos._kernel.data_definitions import (
    NORMALIZED_CONF_COL,
)

#: Rows per block of the expanding rank — bounds the (block × series)
#: comparison matrix a very long event history builds.
_RANK_BLOCK: int = 2048

#: The frame columns the stage reads: the family's event evidence.
#: (``date`` is read SEPARATELY when present — it bounds the pool to the
#: 5y lookback cap; a frame without it keeps the legacy unbounded pool.)
_INPUT_COLS: tuple = ("code", "hist_action", "hist_confidence")

#: Microseconds per day — the unit of the frames' datetime64[us] date
#: column once unwrapped to int64.
_US_PER_DAY: float = 86_400_000_000.0


def expanding_weak_rank(values: np.ndarray,
                        dates_us: np.ndarray | None = None,
                        ) -> np.ndarray:
    """The expanding weak-precedence percentile rank of each value in
    ``values`` (a 1-D float64 host array, in event order): the share of
    the value's own pool — itself and every earlier value — at or below
    it, in (0, 1]. All-equal input ranks every value 1.0.

    ``dates_us`` (int64 microseconds, same order) bounds each pool to
    the 5y lookback cap: only the earlier values within
    ``MAX_LOOKBACK.days`` of the event's own date join it (None keeps
    the legacy unbounded pool).

    One blocked matrix pass: for a block of events the pool mask (the
    earlier-or-equal ordinal) and the value compare build a
    ``block × seen`` boolean matrix, counted per row."""
    m = values.shape[0]
    out = np.empty(m, dtype=np.float64)
    if m == 0:
        return out
    ordinals = np.arange(m, dtype=np.int64)
    cutoff_us = float(MAX_LOOKBACK.days) * _US_PER_DAY
    for start in range(0, m, _RANK_BLOCK):
        stop = min(start + _RANK_BLOCK, m)
        in_pool = ordinals[None, :stop] <= ordinals[start:stop, None]
        if dates_us is not None:
            in_pool &= (
                dates_us[None, :stop]
                >= dates_us[start:stop, None] - cutoff_us)
        counted = np.count_nonzero(
            (values[None, :stop] <= values[start:stop, None]) & in_pool,
            axis=1,
        )
        out[start:stop] = counted / (ordinals[start:stop] + 1.0)
    return out


class SignalNormalizer:
    """Sizes a family's picked-up events by their own-history rank.

    One instance per collector, built from the kernel the next mixed
    fetch is prepared for (:class:`NormalizeCfg`). ``annotate`` runs on
    each family's freshly fetched frame and writes
    :data:`~strategy.factors_and_algos._kernel.data_definitions.NORMALIZED_CONF_COL`
    — the engine-scale magnitude on the replayable event rows, NaN
    elsewhere; the family's ``apply_signals`` reads it instead of the
    flat constant. ``last_sized`` counts the events the most recent
    ``annotate`` sized (0 when it passed the frame through)."""

    def __init__(self, cfg: NormalizeCfg) -> None:
        self.cfg = cfg
        self.floor = float(cfg.floor)
        self.last_sized: int = 0

    # ------------------------------------------------------------------
    @property
    def enabled(self) -> bool:
        return bool(self.cfg.enabled)

    def magnitude_of(self, rank: np.ndarray) -> np.ndarray:
        """The engine-scale magnitude of an own-history rank (0..1):
        ``100 · (floor + (1 − floor) · rank)``."""
        return 100.0 * (self.floor + (1.0 - self.floor) * rank)

    def rank_of(self, magnitude: float):
        """The own-history rank a normalized magnitude encodes (the band
        map inverted); None when the stage is off or the band has no
        width."""
        return self.cfg.rank_of(magnitude)

    # ------------------------------------------------------------------
    def annotate(self, df: pd.DataFrame) -> pd.DataFrame:
        """Write the normalized magnitude on a family's fetched frame
        (sorted by (code, date); in place — the frame is the caller's
        fresh fetch). A no-op when the stage is off, the frame is empty,
        or the family records no event evidence (no ``hist_*`` columns:
        the debt roof/floor algos).

        Only REPLAYABLE events are ranked and sized — an event row (the
        fetch's buy / sell pickup) with a non-negative finite confidence
        — the same rows the family's ``apply_signals`` replays. A BUY
        ranks against the earlier buys of its code, a SELL against the
        earlier sells, whatever fired between them."""
        self.last_sized = 0
        if df.empty or not self.cfg.enabled:
            return df
        columns = safe_columns(df)
        if any(col not in columns for col in _INPUT_COLS):
            return df

        confidence = host_array(df["hist_confidence"]).astype(
            np.float64, copy=False)
        action = host_array(df["hist_action"]).astype(np.float64, copy=False)
        codes = host_array(df["code"])
        dates_us: np.ndarray | None = None
        if "date" in columns:
            dates_us = host_array(df["date"]).astype("int64")
        is_sell = action == float(ACTION_CODE["sell"])
        is_replayable = (
            ((action == float(ACTION_CODE["buy"])) | is_sell)
            & ~np.isnan(confidence) & (confidence >= 0.0)
        )
        magnitude = np.full(confidence.shape[0], np.nan, dtype=np.float64)

        rows = np.flatnonzero(is_replayable)
        if rows.size:
            # Rows are (code, date)-sorted, so each code's event rows are
            # one contiguous block — and within a block each side's rows
            # are that side's series in date order (the two sides
            # interleave in time, so a side is never a contiguous run of
            # its own: it is the block's rows of that side).
            row_codes = codes[rows]
            new_code = np.empty(rows.size, dtype=bool)
            new_code[0] = True
            new_code[1:] = row_codes[1:] != row_codes[:-1]
            starts = np.flatnonzero(new_code)
            ends = np.append(starts[1:], rows.size)
            for first, last in zip(starts.tolist(), ends.tolist()):
                block = rows[first:last]
                for side_rows in (block[~is_sell[block]], block[is_sell[block]]):
                    if side_rows.size:
                        magnitude[side_rows] = self.magnitude_of(
                            expanding_weak_rank(confidence[side_rows],
                                                dates_us[side_rows]
                                                if dates_us is not None
                                                else None))
        self.last_sized = int(rows.size)

        df[NORMALIZED_CONF_COL] = magnitude
        return df


__all__ = ["SignalNormalizer", "expanding_weak_rank"]
