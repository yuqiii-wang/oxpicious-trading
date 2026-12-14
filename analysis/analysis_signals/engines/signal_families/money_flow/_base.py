"""Shared base of the four MONEY-FLOW signal families (analysis.
analysis_signals.engines.signal_families.money_flow._base, 2026-12-07).

vwap / mfi / cmf / ad each read the ma-spread pipeline's money-flow
value table (analysis.mov_ave_money_flow) through ONE fetch shape
(fetch.inputs._money_flow) and share the family shape: the security
itself is traded (the indicator columns are the TRIGGER, the frame's
``price`` the response axis — the crowdedness/volatility precedent),
REGIME-FREE + trend split, plain K=5 absorb, ohlcv boost off. They are
FOUR signal types on purpose: each is its own pick-strip button on the
Short-Term Movs page, disabled when the picked security's source cannot
compute it (no turnover → all four; close + turnover only → cmf and ad,
which need the day's published range).

This module carries the cross / lag building blocks the rules share and
the DIVERGENCE scan (the one host-numpy boundary of the package: the
consecutive-pivot comparison is sequential per code — the mov_rsi
failure-swing precedent; whole-frame grouped ops everywhere else).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import grouped_shift, host_array
from numpy.lib.stride_tricks import sliding_window_view

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.rule_base import Candidate, RuleEntry
from analysis.analysis_signals.fetch.inputs import fetch_money_flow_inputs
from analysis.trends import REENTRY_EXIT_DAYS

# the divergence scan's per-row outputs: the trigger flag, the
# trigger-day reading, the FIRST pivot's reference reading and the
# confidence depth — buy (b_*) and sell (s_*) sides
_DIV_KEYS = ("trig", "val", "ref", "dp")
_DIV_COLS = tuple(f"{side}_{k}" for side in ("b", "s") for k in _DIV_KEYS)


class MoneyFlowEntry(RuleEntry):
    """The four money-flow families' shared RuleEntry shape (see the
    module docstring) + the one fetch every entry rides."""

    REGIME_FREE = True
    USES_TREND_SPLIT = True
    # plain K-absorb (the volatility/macd precedent — a family's own
    # trend-aware A/B is a measured decision away)
    TREND_AWARE_REENTRY = False
    OHLCV_BOOST = False

    async def fetch_frame(self) -> pd.DataFrame:
        return await fetch_money_flow_inputs(self.read_conn, self.sec_type,
                                             self.codes)

    # -- the shared rules --------------------------------------------------
    def run_divergence(
        self, frame: pd.DataFrame, sub_type: str, osc_col: str,
        cols: dict[str, str], *, depth_unit: str,
        bar_def: dict, extra_params: dict | None = None,
        normalize: bool = False,
    ) -> tuple[list[dict], list[dict]]:
        """One divergence sub type over columns :meth:`attach_divergence`
        stamped: BUY at the confirmation of a price LOWER low whose
        reading holds HIGHER (accumulation under a lower price), SELL at
        a price HIGHER high whose reading is LOWER (distribution). The
        recorded value is the reading on the trigger day; the reference
        the reading at the first pivot (with ``normalize`` — the
        attach's own flag — the value is its change from the first pivot
        in units, reference 0); the depth the readings' gap in the
        family's unit."""
        buy_col = cols["b_val"] if normalize else osc_col
        sell_col = cols["s_val"] if normalize else osc_col
        common = {
            "k": REENTRY_EXIT_DAYS,
            "value_col": osc_col,
            "depth_factor": 0.5,
            "extra_params": {
                "depth_unit": depth_unit,
                "pivot_half_width": cfg.DIV_PIVOT_HALF_WIDTH,
                "max_pivot_gap": cfg.DIV_MAX_PIVOT_GAP,
                "bar_def": bar_def,
                **(extra_params or {}),
            },
        }
        r_buy, h_buy = self.run_cells(
            frame, sub_type, "buy",
            [Candidate(
                key="bullish_divergence",
                mask=(frame[cols["b_trig"]] > 0).fillna(False),
                reference=frame[cols["b_ref"]],
                depth=frame[cols["b_dp"]],
                params={"divergence": "bullish"},
                value_col=buy_col,
            )],
            **common,
        )
        r_sell, h_sell = self.run_cells(
            frame, sub_type, "sell",
            [Candidate(
                key="bearish_divergence",
                mask=(frame[cols["s_trig"]] > 0).fillna(False),
                reference=frame[cols["s_ref"]],
                depth=frame[cols["s_dp"]],
                params={"divergence": "bearish"},
                value_col=sell_col,
            )],
            **common,
        )
        return r_buy + r_sell, h_buy + h_sell

    def attach_divergence(
        self, frame: pd.DataFrame, osc_col: str,
        unit_col: str | float, tag: str, *, normalize: bool = False,
    ) -> dict[str, str]:
        """Stamp the divergence outputs on the frame (columns
        ``_dv{tag}_{b,s}_{trig,val,ref,dp}``; 0 where no trigger) and
        return the key -> column map. ``unit_col`` — the reading column
        (or a constant) one unit of confidence depth is measured in.
        ``normalize`` records the trigger-day reading as its change from
        the first pivot's level IN UNITS (reference 0) — for a reading
        with no meaningful absolute level (the A/D line).

        THE HOST-NUMPY BOUNDARY: code / price / reading / unit leave the
        frame ONCE via ``host_array``; the sequential per-code pivot
        scan runs in plain numpy (:func:`divergence_scan`); the
        full-length result buffers are assigned straight back as frame
        columns — no mid-flow Series hybrids."""
        codes = host_array(frame["code"])
        price_np = host_array(frame["price"].astype("float64"))
        osc_np = host_array(frame[osc_col].astype("float64"))
        if isinstance(unit_col, (int, float)):
            unit_np = np.full(len(frame), float(unit_col), dtype="float64")
        else:
            unit_np = host_array(frame[unit_col].astype("float64"))
        bnd = np.flatnonzero(np.r_[True, codes[1:] != codes[:-1]])
        bnd = np.r_[bnd, len(codes)]
        out = {c: np.zeros(len(frame)) for c in _DIV_COLS}
        for i in range(len(bnd) - 1):
            s, e = int(bnd[i]), int(bnd[i + 1])
            part = divergence_scan(
                price_np[s:e], osc_np[s:e], unit_np[s:e],
                cfg.DIV_PIVOT_HALF_WIDTH, cfg.DIV_MAX_PIVOT_GAP,
                normalize=normalize,
            )
            for c in _DIV_COLS:
                out[c][s:e] = part[c]
        cols: dict[str, str] = {}
        for c in _DIV_COLS:
            col = f"_dv{tag}_{c}"
            frame[col] = out[c]
            cols[c] = col
        return cols


# ---------------------------------------------------------------------------
#  Whole-frame building blocks (pure pandas / cuDF)
# ---------------------------------------------------------------------------

def lag(frame: pd.DataFrame, cols: list[str], out_names: list[str],
        periods: int) -> None:
    """Add per-code lagged copies of ``cols`` as ``out_names`` — the
    rules' legs read only PAST rows (the shared grouped_shift)."""
    grouped_shift(frame, ["code"], cols, out_names=out_names,
                  periods=periods)


def cross_masks(v: pd.Series, v_prev: pd.Series,
                l: pd.Series | float,
                l_prev: pd.Series | None = None,
                ) -> tuple[pd.Series, pd.Series]:
    """(cross-up, cross-down) of the value ``v`` through the line ``l``
    between the prior row and the current one. The line is a Series (an
    indicator — pass its lagged copy as ``l_prev``) or a scalar (a
    buffer level — its lag is itself). A prior row with a missing value
    or line never crosses (the first valid row of a code is not a
    cross)."""
    if l_prev is None:
        l_prev = l
    known = v_prev.notna()
    if isinstance(l_prev, pd.Series):
        known = known & l_prev.notna()
    above = v > l
    above_prev = v_prev > l_prev
    below = v < l
    below_prev = v_prev < l_prev
    up = (above & ~above_prev & known).fillna(False)
    dn = (below & ~below_prev & known).fillna(False)
    return up, dn


# ---------------------------------------------------------------------------
#  The divergence scan (the host-numpy boundary core)
# ---------------------------------------------------------------------------

def divergence_scan(price: np.ndarray, osc: np.ndarray, unit: np.ndarray,
                    half_width: int, max_gap: int, *,
                    normalize: bool = False) -> dict[str, np.ndarray]:
    """One code's consecutive-pivot divergence scan (the HOST-NUMPY
    BOUNDARY core — the sequential pivot-pair comparison has no
    vectorized form; the mov_rsi failure-swing precedent). A PIVOT is
    the extreme of the ``2 * half_width + 1`` rows around it (a wholly
    finite window; ties keep the FIRST index). Two CONSECUTIVE pivots of
    the same side at most ``max_gap`` rows apart:

      bullish  price lower low   while the reading holds HIGHER
      bearish  price higher high while the reading is LOWER

    The trigger is the second pivot's CONFIRMATION day (``half_width``
    rows after it — the first day the pivot is observable, no
    look-ahead); the depth is the readings' gap at the two pivots in
    ``unit`` (read at the second pivot; a missing or non-positive unit
    skips the pair). The recorded value is the reading on the trigger
    day and the reference the reading at the first pivot — or, with
    ``normalize``, the trigger-day reading's change from the first
    pivot IN UNITS with reference 0. Returns the ``_DIV_COLS`` buffers
    aligned to the code's rows — 0 where no trigger."""
    n = len(price)
    out = {c: np.zeros(n) for c in _DIV_COLS}
    k = int(half_width)
    if n < 2 * k + 1:
        return out
    w = sliding_window_view(price, 2 * k + 1)
    finite = np.isfinite(w).all(axis=1)
    center = w[:, k]
    # the window extremes ignore a missing row (the finite gate below
    # is what validates the pivot — the fills only keep min/max quiet)
    lo = np.where(np.isnan(w), np.inf, w)
    hi = np.where(np.isnan(w), -np.inf, w)
    pivot_low = (finite & (center < lo[:, :k].min(axis=1))
                 & (center <= lo[:, k + 1:].min(axis=1)))
    pivot_high = (finite & (center > hi[:, :k].max(axis=1))
                  & (center >= hi[:, k + 1:].max(axis=1)))
    sides = (
        (np.flatnonzero(pivot_low) + k, "b_"),
        (np.flatnonzero(pivot_high) + k, "s_"),
    )
    for pivots, pre in sides:
        is_low = pre == "b_"
        for p1, p2 in zip(pivots[:-1].tolist(), pivots[1:].tolist()):
            if p2 - p1 > max_gap:
                continue
            o1, o2 = float(osc[p1]), float(osc[p2])
            if not (np.isfinite(o1) and np.isfinite(o2)):
                continue
            if is_low:
                if not (price[p2] < price[p1] and o2 > o1):
                    continue
            elif not (price[p2] > price[p1] and o2 < o1):
                continue
            trig = p2 + k
            if trig >= n:
                continue  # the pivot is not confirmed yet
            u = float(unit[p2])
            if not (np.isfinite(u) and u > 0.0):
                continue
            tv = float(osc[trig])
            if not np.isfinite(tv):
                continue
            out[pre + "trig"][trig] = 1.0
            if normalize:
                out[pre + "val"][trig] = (tv - o1) / u
            else:
                out[pre + "val"][trig] = tv
                out[pre + "ref"][trig] = o1
            out[pre + "dp"][trig] = abs(o2 - o1) / u
    return out
