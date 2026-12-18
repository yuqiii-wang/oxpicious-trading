"""KernelPipeline — the ONLY orchestrator of the kernel comb.

Stage order on the unified mixed frame's ``sig_<family>`` columns
(the frame MUST be sorted by (code, date) — the collector's merge
guarantees it):

    (1) GATE KERNEL   — ``gate_raw = Σ_d g_d·sig_d[t] / Σ_d g_d`` over
                        the gate's DIMENSIONS (``_kernel.gate_dims``,
                        2026-12-15: the Short-Term Movs families, the
                        INDIVIDUAL custom rules ``custom:<sub_type>``
                        and the CO-FIRE dims
                        ``compounding:<family>`` the kernel's map
                        names — each dim its own weight, the families'
                        weighted AVERAGE, NaN→0 — the engine sizes a
                        BUY by the confidence, so the average keeps a
                        1-of-N event small and the neutral gate
                        reproduces the equal-weight blend). The EVENT
                        signals only — the custom rules (TODAY-ONLY:
                        the family and the individual rules alike) and
                        the co-fire dims never enter a day's
                        potentials. The custom family carries NO
                        family dim (2026-12-15, user-directed "remove
                        custom (netted)") — its netted signal is not a
                        gate input, only its rule dims are. The ONLY
                        action source. A dim's
                        weight moves within the nine-step vocabulary
                        0 / 0.25 / 0.5 / 0.75 / 1 / 1.25 / 1.5 / 1.75 / 2.
    (2) HISTORY       — the DESCRIPTOR TENSOR over the lag days
        KERNEL           t-1 .. t-10 (2026-12-15, user-directed "need
                        add dim such as signal count, total confidence,
                        etc, and let extend to 10d history"; it was the
                        5 x 2 day-potential matrix). Each lag day carries
                        one reading per DESCRIPTOR and side over the
                        accumulated families' signals that day —
                        ``any`` (the side fired), ``count`` (signal
                        count), ``total`` (total confidence — the former
                        day potential), ``mean`` (the fired signals'
                        average confidence), ``max`` (the strongest
                        single signal) — each 0..100, 0 when the side did
                        not fire. One cell per (lag day, descriptor,
                        side) with a weight:
                        ``hist_raw = Σ_cells ( +w⁺·buy[t-lag, desc]
                                               − w⁻·sell[t-lag, desc] )
                                      / Σ_cells (w⁺ + w⁻)``
                        (the first ``lag`` bars of each code read 0).
                        Ten lag days x five descriptors x two sides =
                        100 cells a kernel may carry, whatever the family
                        count (the trainer sweeps the count / total / max
                        columns since 2026-12-15) — it was a weight per
                        (lag, family), then the 10-cell matrix. The
                        history may carry a value on any bar
                        but NEVER triggers an action alone; a today-only
                        family never enters a day's readings.
    (3) THE DECISION  — THE GATE ALONE TRIGGERS: a bar fires iff
                        ``|gate_raw| >= conf_threshold`` (the blend's
                        dust threshold — the gate's own verdict, taken
                        BEFORE any amplification). On a fired bar the
                        history AMPLIFIES when it agrees with the gate's
                        side (or is 0):
                        ``conf = clip(gate_raw + amplify·hist_raw,
                        -100, 100)``
                        and the gate NULLIFIES it when it disagrees:
                        ``conf = gate_raw``. A non-fired bar carries
                        ``conf = 0`` whatever the history says (its
                        value is still on the evidence columns).
    (4) CONTINUOUS    — the kernels that process CONTINUOUS data
        KERNELS           (:mod:`..._kernel.continuous`, 2026-12-13
                        user-directed "only Today"; every dim a rule
                        since 2026-12-14). Each LIVE dim — a valuation
                        curve, a risk curve, the position — reads its own
                        daily series TODAY and turns it into a signed
                        TILT scaled by its weight (positive = favours
                        holding). A FIRED decision is scaled by
                        ``1 + tilt`` for a BUY and ``1 - tilt`` for a
                        SELL, clamped to ``[conf_threshold, 100]`` on the
                        gate's own side.

GATE CONTROL / AMPLIFICATION-ONLY (2026-12-14, user-directed "the gate
kernel has the ultimate control over if a signal should be triggered, so
that all valuation, risk and position new kernel sit behind the gate
more as signal amplification rather than trigger"). The comb keeps four
invariants on every bar:

  I1  the trigger is the gate's own — a signal fires iff
      ``|gate_raw| >= conf_threshold``; no history weight, amplification
      or continuous kernel can create a trigger on a bar the gate did
      not fire;
  I2  a fired gate always trades — the amplifiers never cancel one (the
      continuous kernels' clamp keeps the confidence at or above
      ``conf_threshold``; they used to floor at 0 and veto);
  I3  no amplifier flips the side — the confidence keeps the gate's
      sign;
  I4  amplification is magnitude only — every kernel's whole effect is
      the size of a decision the gate already made.

Evidence columns written for the reason builder / UI (the engine never
reads them): ``kernel_gate`` / ``kernel_hist`` (the two raw scores),
the lagged history readings the history read — only when the history is
on: ``kernel_pot_buy_<lag>`` / ``kernel_pot_sell_<lag>`` (the ``total``
descriptor, every lag day — the columns a run has always carried) and
``kernel_pot_<desc>_<side>_<lag>`` (another descriptor, its live lag
days) — and ``kernel_state`` (smallint: 0 inactive / 1 gate-only / 2 amplify /
3 nullify — the ``_kernel.data_definitions`` codes); on the continuous
path also ``kernel_dim_<dim>`` (each live dim's score at the bar — the
position dim's its level at the fired bar), ``kernel_tilt`` (the curve
dims' weighted sum before the position term) and ``kernel_scale`` (the
factor ACTUALLY applied to the fired decision — ``|conf| / |base|``,
after the clamp). The per-family ``algo_w_<family>`` share columns carry
each family's gate share for the collector's ``__MIX__`` reason.

This module imports siblings only — never the engine, never the DB.
The collector calls :meth:`KernelPipeline.blend`.

cudf note (cudf-dtypes): ONE whole-frame HOST core. The inputs unwrap
once via ``host_array`` (:class:`_SignalColumns`), the gate / history /
decision arithmetic runs as plain float64 numpy in the SAME operation
order the compiled twin applies (IEEE elementwise ops — bit-identical to
the pandas path on either backend), and each result column materializes
once. Why host: the trainer blends the SAME small frames a few hundred
times per study, and under the cudf.pandas proxy every one of the ~200
small column operations paid a dispatch + a fallback log line (234 ms
per blend on a 1,350-row frame, 2026-12-14 probe) — the frames sit far
below the router's GPU breakeven (``groupby_shift`` 318k rows), so
nothing of it ran on the GPU anyway. The position kernel's sequential
state recursion is a ``@cached_njit`` core (``position.py`` documents
the boundary — the FMA rule keeps recursive float chains off the CUDA
target).
"""
from __future__ import annotations

import logging
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from _common.df_utils import host_array, safe_columns

logger = logging.getLogger(__name__)

from strategy.factors_and_algos._algo.tuning import (
    SIGNAL_CONFIDENCE_THRESHOLD,
)
from strategy.factors_and_algos._kernel.config import KernelParams
from strategy.factors_and_algos._kernel.continuous import (
    ContinuousInputs,
    ContinuousKernelBank,
    score_col,
)
from strategy.factors_and_algos._kernel.data_definitions import (
    DEFAULT_HISTORY_DESCRIPTOR,
    EVIDENCE_DP,
    HISTORY_DESCRIPTORS,
    HISTORY_LAGS,
    SEARCHED_HISTORY_DESCRIPTORS,
    STATE_AMPLIFY,
    STATE_GATE,
    STATE_NULLIFY,
    TODAY_ONLY_FAMILIES,
)
from strategy.factors_and_algos._kernel.gate_dims import (
    KIND_FAMILY,
    dim_share_col,
    dim_signal_col,
    kernel_gate_dims,
)
from strategy.factors_and_algos._kernel.position import PositionTrack

#: History scores below this magnitude read as zero (float dust around
#: an exactly-empty history).
_HIST_EPS: float = 1e-12

#: Evidence rounding of the ``kernel_*`` columns (the reason JSON reads
#: them at 2 dp).
_EVIDENCE_DP: int = EVIDENCE_DP

#: The history evidence columns' prefixes (``kernel_pot_buy_1`` … — the
#: lagged ``total`` readings, the columns a run has always carried).
POT_BUY_COL_PREFIX: str = "kernel_pot_buy_"
POT_SELL_COL_PREFIX: str = "kernel_pot_sell_"

#: The descriptors' registry order (the blend accumulates a lag day's
#: cells in it).
_DESCRIPTOR_ORDER: Dict[str, int] = {
    spec.name: spec.index for spec in HISTORY_DESCRIPTORS}


def pot_col(side: str, lag: int,
            desc: str = DEFAULT_HISTORY_DESCRIPTOR) -> str:
    """The evidence column of one lagged history reading (``side`` is
    ``buy`` / ``sell``). The ``total`` descriptor keeps the column name
    a run has always carried (``kernel_pot_<side>_<lag>``); another
    descriptor names itself (``kernel_pot_<desc>_<side>_<lag>``)."""
    if desc == DEFAULT_HISTORY_DESCRIPTOR:
        return f"kernel_pot_{side}_{lag}"
    return f"kernel_pot_{desc}_{side}_{lag}"


def _lagged(x: np.ndarray, lag: int, code_ids: np.ndarray) -> np.ndarray:
    """``x`` shifted ``lag`` rows down WITHIN each code (the per-code
    grouped shift the history reads): the first ``lag`` bars of a code
    read 0 (a NaN shift filled with 0). ``code_ids`` is the frame's
    contiguous int group id per row — a lagged row counts only when its
    source row belongs to the same code."""
    n = x.shape[0]
    out = np.zeros(n, dtype=np.float64)
    if lag < n:
        same = code_ids[lag:] == code_ids[:-lag]
        out[lag:][same] = x[:-lag][same]
    return out


class _SignalColumns:
    """The blend's inputs unwrapped ONCE (the pandas → numpy boundary):
    each family's ``sig_<family>`` column — or any named signal column a
    gate dim resolves to (the custom rules'
    ``sig_custom_<sub_type>``, the co-fire dims'
    ``sig_compounding_<family>``) — as a raw float64 host array with
    NaN → 0 (the ``fillna(0.0)`` the former pandas terms applied), plus
    the frame's contiguous per-code group ids."""

    __slots__ = ("_df", "_columns", "_cache", "code_ids")

    def __init__(self, df: pd.DataFrame, columns) -> None:
        self._df = df
        self._columns = columns
        self._cache: Dict[str, np.ndarray] = {}
        self.code_ids = (
            PositionTrack.code_ids_of(df) if len(df) else np.zeros(0, np.int32))

    def sig(self, family: str) -> np.ndarray:
        arr = self._cache.get(family)
        if arr is None:
            arr = self.column(f"sig_{family}")
        return arr

    def column(self, name: str) -> np.ndarray:
        """One signal column as a raw float64 host array, NaN → 0 — a
        gate dim's own series (a family's, a custom rule's, a co-fire
        dim's)."""
        arr = self._cache.get(name)
        if arr is None:
            raw = host_array(self._df[name]).astype(
                np.float64, copy=False)
            arr = np.where(np.isnan(raw), 0.0, raw)
            self._cache[name] = arr
        return arr

    def has(self, name: str) -> bool:
        return name in self._columns


class DayReadings:
    """A lag day's readings per frame row — the HISTORY kernel's inputs:
    per DESCRIPTOR and side, what the accumulated families' signals read
    that day, each 0..100 and 0 when the side did not fire (the registry:
    :data:`~strategy.factors_and_algos._kernel.data_definitions.HISTORY_DESCRIPTORS`).

    A lazy cache over one blend call: a descriptor's ``(buy, sell)``
    arrays are computed the first time a live cell reads it, in the
    family order and the operation order the compiled twin
    (:func:`..._kernel.numba_kernels.blend_segment_njit`) applies — the
    ``total`` arrays are the former day potentials, term for term."""

    __slots__ = ("_families", "_signals", "_gate_weights", "_total", "_cache")

    def __init__(
        self,
        families: Sequence[str],
        signals: _SignalColumns,
        gate_weights: Dict[str, float],
    ) -> None:
        self._families = list(families)
        self._signals = signals
        self._gate_weights = gate_weights
        # The normalizer of the normalized readings — the accumulated
        # families' gate total (the compiled twin's running sum over the
        # same order).
        total = 0.0
        for fam in self._families:
            if fam in TODAY_ONLY_FAMILIES:
                continue
            total += gate_weights[fam]
        self._total = total
        self._cache: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}

    @classmethod
    def of(
        cls,
        families: Sequence[str],
        signals: _SignalColumns,
        gate_weights: Dict[str, float],
    ) -> "DayReadings":
        """The readings of a blend from the families' signals and the
        gate's weights. A family out of the gate (weight 0) contributes
        nothing; a today-only family is never accumulated. Every reading
        is 0 when no accumulated family carries gate weight."""
        return cls(families, signals, gate_weights)

    def of_descriptor(self, desc: str) -> Tuple[np.ndarray, np.ndarray]:
        """The descriptor's ``(buy, sell)`` reading arrays — computed on
        first use. ``any`` = 100 where the side fired; ``count`` = the
        fired families' gate weight as a share of the gate total;
        ``total`` = their gate-weighted confidence as a share of the gate
        total; ``mean`` = their gate-weighted average confidence among
        the fired; ``max`` = the strongest single fired signal."""
        cached = self._cache.get(desc)
        if cached is not None:
            return cached
        n = self._signals.code_ids.shape[0]
        zeros = (np.zeros(n, dtype=np.float64), np.zeros(n, dtype=np.float64))
        if desc not in _DESCRIPTOR_ORDER or self._total <= 0.0:
            self._cache[desc] = zeros
            return zeros
        # The day's per-side measures over the accumulated families, each
        # accumulated from 0.0 in family order — the compiled twin's own
        # chains. ``total`` / ``mean`` read the confidence sums, ``any`` /
        # ``count`` / ``mean`` the fired weight, ``max`` the strongest
        # single signal.
        need_total = desc in ("total", "mean")
        need_count = desc in ("any", "count", "mean")
        tot_buy = np.zeros(n, dtype=np.float64)
        tot_sell = np.zeros(n, dtype=np.float64)
        cnt_buy = np.zeros(n, dtype=np.float64)
        cnt_sell = np.zeros(n, dtype=np.float64)
        mx_buy = np.zeros(n, dtype=np.float64)
        mx_sell = np.zeros(n, dtype=np.float64)
        for fam in self._families:
            if fam in TODAY_ONLY_FAMILIES:
                continue
            w = self._gate_weights[fam]
            if w == 0.0:
                continue
            s = self._signals.sig(fam)
            pos = np.where(s > 0.0, s, 0.0)
            neg = np.where(s < 0.0, -s, 0.0)
            if need_total:
                tot_buy += w * pos
                tot_sell += w * neg
            if need_count:
                cnt_buy += np.where(s > 0.0, w, 0.0)
                cnt_sell += np.where(s < 0.0, w, 0.0)
            if desc == "max":
                mx_buy = np.maximum(mx_buy, pos)
                mx_sell = np.maximum(mx_sell, neg)
        total = self._total
        if desc == "any":
            out = (np.where(cnt_buy > 0.0, 100.0, 0.0),
                   np.where(cnt_sell > 0.0, 100.0, 0.0))
        elif desc == "count":
            out = (100.0 * cnt_buy / total, 100.0 * cnt_sell / total)
        elif desc == "total":
            out = (tot_buy / total, tot_sell / total)
        elif desc == "mean":
            out = (np.where(cnt_buy > 0.0, tot_buy / cnt_buy, 0.0),
                   np.where(cnt_sell > 0.0, tot_sell / cnt_sell, 0.0))
        else:
            out = (mx_buy, mx_sell)
        self._cache[desc] = out
        return out


class KernelPipeline:
    """Applies the configured kernels and writes the consolidated
    ``signal_confidence``. One instance per blend call (stateless).

    The frame's columns are the truth for the continuous dims: a live
    dim whose rank column the fetch did not carry reads neutral for the
    whole blend (each curve rides its own ``kernel_rank_<dim>`` column)."""

    def __init__(self, cfg: KernelParams) -> None:
        self.cfg = cfg

    # ------------------------------------------------------------------
    def blend(
        self,
        df: pd.DataFrame,
        families: Sequence[str],
        *,
        conf_threshold: float = SIGNAL_CONFIDENCE_THRESHOLD,
        min_holding_period: Optional[int] = None,
    ) -> pd.DataFrame:
        """Blend the per-family columns through the kernels and return
        the frame carrying ``signal_confidence`` / ``signal_value`` /
        ``kernel_*`` evidence / ``algo_w_<family>`` (the raw
        ``sig_<family>`` columns stay on the frame — the collector
        renames them to ``algo_conf_<family>`` for the reason builder).

        The frame must be sorted by (code, date): the history reads the
        lag days' readings at t-lag through per-code shifts.
        ``conf_threshold`` / ``min_holding_period`` are the engine's
        own gates — the threshold is the TRIGGER test on the gate (and
        the floor the amplifiers keep), and the position dim's reference
        book mirrors both, so the level it reads is the position the
        engine would hold with the dim inert."""
        families = list(families)
        threshold = float(conf_threshold)
        columns = safe_columns(df)
        n = len(df)
        signals = _SignalColumns(df, columns)

        # (1) the gate kernel — today's weighted signal over the gate's
        # DIMENSIONS (the families, the individual custom rules and the
        # co-fire dims the kernel's map names — ``_kernel.gate_dims``),
        # NORMALIZED by the gate's own weight total (a weighted AVERAGE —
        # the comb blend's semantics: the engine sizes a BUY by the
        # confidence, so an unnormalized sum would fire a 1-of-N
        # families event at full size; the neutral kernel must reproduce
        # the equal-weight blend exactly). A dim whose signal column the
        # frame does not carry (a custom rule without the family's
        # fetch, a co-fire dim on a frame built before the derivation)
        # is dropped from the gate — its weight never deflates the
        # others (logged once per call).
        all_weights, dim_keys = self.cfg.gate_dim_weights_of(families)
        dims = kernel_gate_dims(families, self.cfg.gate)
        gate_weights: Dict[str, float] = {}
        for dim in dims:
            col = dim_signal_col(dim)
            if dim.kind == KIND_FAMILY or (
                    dim.key in dim_keys and signals.has(col)):
                gate_weights[dim.key] = all_weights.get(dim.key, 0.0)
        dropped = [dim.key for dim in dims
                   if dim.key not in gate_weights]
        if dropped:
            logger.warning(
                "[kernel] gate dims dropped — no signal column on the "
                "frame: %s", ", ".join(dropped))
        gate_total = float(sum(gate_weights.values()))
        gate_raw = None
        for dim in dims:
            w = gate_weights.get(dim.key, 0.0)
            if w != 0.0:
                term = w * signals.column(dim_signal_col(dim))
                gate_raw = term if gate_raw is None else gate_raw + term
        if gate_raw is None or gate_total <= 0.0:
            gate_raw = np.zeros(n, dtype=np.float64)
        else:
            gate_raw = np.clip(gate_raw / gate_total, -100.0, 100.0)

        # (2) the history kernel — the descriptor tensor over the lagged
        # day readings, normalized by the history's own weight total the
        # same way.
        cells = self.cfg.history_cells()
        readings = DayReadings(families, signals, gate_weights) if cells else None
        hist_raw = self._history_score(cells, readings, signals.code_ids)

        # (3) the decision — the gate alone triggers (I1); on a fired
        # bar the history amplifies / is nullified. Float dust around an
        # exactly-cancelled history reads as ZERO (the compiled twin's
        # rule): with many buy and sell cells the tensor can cancel to
        # ~1e-16, and adding amplify × dust would wobble the gate's own
        # confidence by an ulp.
        hist_raw = np.where(np.abs(hist_raw) > _HIST_EPS, hist_raw, 0.0)
        fired = (
            (np.abs(gate_raw) >= threshold) if threshold > 0.0
            else (gate_raw != 0.0)
        )
        hist_nonzero = np.abs(hist_raw) > _HIST_EPS
        agree = (
            (((hist_raw > 0.0) & (gate_raw > 0.0))
             | ((hist_raw < 0.0) & (gate_raw < 0.0)))
            & hist_nonzero
        ) | ~hist_nonzero
        amplified = np.clip(
            gate_raw + self.cfg.amplify * hist_raw, -100.0, 100.0)
        conf = np.where(agree, amplified, gate_raw)   # disagree → gate alone
        conf = np.where(fired, conf, 0.0)             # not fired → no action

        state = (fired.astype(float) * float(STATE_GATE)
                 + (fired & hist_nonzero & agree).astype(float)
                 * float(STATE_AMPLIFY - STATE_GATE)
                 + (fired & hist_nonzero & ~agree).astype(float)
                 * float(STATE_NULLIFY - STATE_GATE))

        # (4) the continuous kernels — inert at weight 0 (the default):
        # the confidence above is the final one, bit-identical to the
        # kernel comb without them.
        if self.cfg.has_continuous():
            outcome = ContinuousKernelBank(self.cfg).apply(
                ContinuousInputs(df, columns, signals.code_ids),
                conf, threshold=threshold, min_holding_period=min_holding_period)
            conf = outcome.confidence
            df["kernel_scale"] = outcome.scale
            df["kernel_tilt"] = np.round(outcome.tilt, _EVIDENCE_DP)
            for name, score in outcome.scores.items():
                df[score_col(name)] = np.round(score, _EVIDENCE_DP)

        df["signal_confidence"] = conf
        df["signal_value"] = np.abs(conf)
        df["kernel_gate"] = np.round(gate_raw, _EVIDENCE_DP)
        df["kernel_hist"] = np.round(hist_raw, _EVIDENCE_DP)
        df["kernel_state"] = state
        if readings is not None:
            # The lagged readings the history read — the FULL GRID the
            # trigger UI renders: every searched descriptor (plus one a
            # legacy kernel names) on every lag day, explicit zeros where
            # a day read nothing (2026-12-15: it was cell-by-cell — a
            # non-live cell's lag day carried no column at all). The
            # ``total`` descriptor keeps the bare ``kernel_pot_<side>
            # _<lag>`` names a run has always carried.
            descs = sorted(
                set(SEARCHED_HISTORY_DESCRIPTORS)
                | {desc for _lag, desc, _wb, _ws in cells},
                key=_DESCRIPTOR_ORDER.__getitem__)
            for desc in descs:
                buy, sell = readings.of_descriptor(desc)
                for lag in HISTORY_LAGS:
                    df[pot_col("buy", lag, desc)] = np.round(
                        _lagged(buy, lag, signals.code_ids), _EVIDENCE_DP)
                    df[pot_col("sell", lag, desc)] = np.round(
                        _lagged(sell, lag, signals.code_ids), _EVIDENCE_DP)

        # The gate share per resolved dim — the __MIX__ contribution
        # weights (a family's ``algo_w_<family>``, a dim key's
        # column-safe ``algo_w_<key>``).
        total = float(sum(gate_weights.values()))
        for dim in dims:
            if dim.key not in gate_weights:
                continue
            share = (
                gate_weights[dim.key] / total) if total > 0.0 else 0.0
            df[dim_share_col(dim)] = share
        return df

    # ------------------------------------------------------------------
    @staticmethod
    def _history_score(
        cells: List[Tuple[int, str, float, float]],
        readings: Optional[DayReadings],
        code_ids: np.ndarray,
    ) -> np.ndarray:
        """``hist_raw`` — the descriptor tensor applied to the lagged day
        readings, normalized by the tensor's own weight total. Zero when
        the history is off. The cells accumulate in (lag, descriptor)
        order, each ``w⁺·buy[t-lag, desc] − w⁻·sell[t-lag, desc]`` — the
        compiled twin computes the same chain (a ``total``-only kernel
        reproduces the former day matrix term for term)."""
        if readings is None or not cells:
            return np.zeros(code_ids.shape[0], dtype=np.float64)
        h_sum: Optional[np.ndarray] = None
        hist_total = 0.0
        for lag, desc, w_buy, w_sell in cells:
            hist_total += w_buy + w_sell
            buy, sell = readings.of_descriptor(desc)
            term = (w_buy * _lagged(buy, lag, code_ids)
                    - w_sell * _lagged(sell, lag, code_ids))
            h_sum = term if h_sum is None else h_sum + term
        if h_sum is None or hist_total <= 0.0:
            return np.zeros(code_ids.shape[0], dtype=np.float64)
        return h_sum / hist_total


__all__ = ["DayReadings", "KernelPipeline", "pot_col"]
