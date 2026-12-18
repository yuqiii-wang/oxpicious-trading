"""Fault tolerance — bidirectional OHLC stress test on decision days.

When ``fault_tolerance > 0`` (0-20%), the baseline backtest runs first
to identify BUY/SELL decision dates. Then the OHLC on those dates is
perturbed in **both** directions (UP and DOWN) by
``ft% × |Δclose|``, and the algo's ``apply_signals`` is re-run on each
stressed OHLC **using the same precomputed tech stats** (MA, std, RSI
from the DB — NOT recomputed).

Why both directions?
--------------------
The "adverse" direction depends on the algo's signal logic:

  - **Trend-following** (MACD): BUY = bullish momentum → DOWN weakens
    it (breaks the crossover). SELL = bearish momentum → UP weakens it.
  - **Mean-reversion** (Bollinger Bands): BUY = oversold (z < −k) → UP
    weakens it (towards the band). SELL = overbought (z > k) → DOWN
    weakens it.

Since no single direction is adverse for all algos, BOTH directions
are run and BOTH stressed confidences are stored. The UI shows both
metrics so the user can see which direction was adverse for that algo.

Result annotation
-----------------
For each baseline decision, two fields are attached:

  - ``ft_stressed_conf_up``: |stressed signal| when OHLC moved UP.
    0 if the trade would be REMOVED under UP stress (sign flipped).
  - ``ft_stressed_conf_down``: |stressed signal| when OHLC moved DOWN.
    0 if the trade would be REMOVED under DOWN stress.

NULL when no FT was applied (baseline strategy). The baseline decisions
themselves are unchanged (same dates, sides, P&L) — the FT data is a
comparison annotation on trade_decision rows.
"""
from __future__ import annotations

from typing import Any, Dict, List

import numpy as np
import pandas as pd

from _common.df_utils import (
    grouped_shift, host_array, py_date_scalar, safe_columns,
)


# ---------------------------------------------------------------------------
#  Strategy-name suffix
# ---------------------------------------------------------------------------
def append_ft_suffix(name: str, ft: float) -> str:
    """Append ``_ft{N}`` suffix when ``ft > 0`` (e.g. ``macd`` → ``macd_ft10``)."""
    if not ft or float(ft) <= 0:
        return name
    return f"{name}_ft{int(round(float(ft)))}"


# ---------------------------------------------------------------------------
#  OHLC stress (single direction)
# ---------------------------------------------------------------------------
def _stress_ohlc_directional(
    df: pd.DataFrame,
    decisions: List[Dict[str, Any]],
    ft_pct: float,
    direction: int,
) -> pd.DataFrame:
    """Perturb OHLC on decision dates in ONE direction.

    ``direction`` = +1 shifts all decision-day OHLC UP by
    ``(ft_pct/100) × |Δclose|``; −1 shifts DOWN. Non-decision rows are
    untouched. Tech-stat columns (MA, std, RSI, …) are left AS-IS from
    the DB — only ``open/high/low/close`` are perturbed.
    """
    ft = float(ft_pct) / 100.0
    if ft <= 0 or df.empty or not decisions:
        return df.copy()

    stressed = df.copy()

    # |Δclose| per code (first row per code is NaN → fill 0). The shared
    # grouped_shift helper (the repo's GPU-fast grouped layout) — the
    # naked groupby().diff().abs().fillna() chain logged a fallback per
    # stress pass and demoted the frame for every later op in it.
    grouped_shift(stressed, "code", "close_price",
                  out_names=["_delta_close"], periods=1)
    stressed["_delta_close"] = (
        stressed["_delta_close"].abs().fillna(0.0)
    )

    # Decision-day flag via ONE vectorized host pair-set pass. (The
    # former merge against an externally-built dec frame puts a REAL
    # pandas side into the cudf merge chain — the list-of-dicts ctor
    # lands object/[us]-mismatched date columns and the merge crashes
    # with "all inputs must be Index".) int64 key = code-id << 40 |
    # day-ordinal — exact for midnight dates, no per-row python.
    codes_h = host_array(stressed["code"])
    dates_h = host_array(stressed["date"])
    codes_u, codes_inv = np.unique(codes_h, return_inverse=True)
    code_id = {c: i for i, c in enumerate(codes_u.tolist())}
    days_h = dates_h.astype("datetime64[D]").view("int64")
    frame_key = (codes_inv.astype(np.int64) << 40) | days_h
    dec_pairs = [
        (code_id.get(d["code"]),
         np.datetime64(d["exec_date"], "D").view("int64"))
        for d in decisions
    ]
    dec_pairs = [(i, day) for i, day in dec_pairs if i is not None]
    if dec_pairs:
        dec_key = np.array(
            [(i << 40) | day for i, day in dec_pairs], dtype=np.int64,
        )
        dec_flag = np.isin(frame_key, dec_key)
    else:
        dec_flag = np.zeros(len(stressed), dtype=bool)
    stressed["_is_dec"] = dec_flag

    # Uniform shift on all decision dates (direction determines sign).
    # Series.where (native) instead of the .loc boolean-mask setitem —
    # non-decision rows keep a 0.0 shift, so the OHLC add is a no-op
    # there (identical values, no per-op cudf fallback).
    shift = (direction * ft) * stressed["_delta_close"].where(
        stressed["_is_dec"], 0.0)
    for col in ("open_price", "high_price", "low_price", "close_price"):
        if col in safe_columns(stressed):
            stressed[col] = stressed[col] + shift

    # ``_stress_shift`` left the frame with the vectorized ``shift``
    # Series (2026-11-26) — dropping it here raised
    # KeyError "['_stress_shift'] not found in axis" on every stress pass.
    return stressed.drop(columns=["_is_dec", "_delta_close"])


# ---------------------------------------------------------------------------
#  Stressed-confidence attachment (bidirectional)
# ---------------------------------------------------------------------------
def _build_conf_lookup(
    stressed_df: pd.DataFrame, column: str = "signal_confidence",
) -> Dict[tuple, float]:
    """Build (code, date) -> confidence lookup from a stressed df.

    ``column`` is the frame column the stressed confidence is read from
    — ``signal_confidence`` (the default), or the algo's own confidence
    column when it declares ``FT_CONFIDENCE_COLUMN`` (an algo whose
    engine confidence is a quantity, not a confidence).

    One host-array extraction per column — an ``iterrows`` here pays a
    cudf.pandas fast→slow dispatch per cell over the FULL stressed OHLC
    history of every code.
    """
    if stressed_df.empty or column not in safe_columns(stressed_df):
        return {}
    sub = stressed_df[["code", "date", column]].dropna(subset=[column])
    # Keys carry the date as python date (py_date_scalar) — the decision
    # side of attach_ft_stressed_conf speaks python dates; mixed key
    # types hash differently and miss silently.
    return {
        (code, py_date_scalar(date)): float(val)
        for code, date, val in zip(
            host_array(sub["code"]),
            host_array(sub["date"]),
            host_array(sub[column]),
        )
    }


def _stressed_magnitude(stressed_sig: float, side: str) -> float:
    """Convert a stressed signal_confidence to a magnitude or 0 (removed).

    If the stressed signal has the SAME sign as the baseline side (BUY>0,
    SELL<0), return |stressed signal| (trade survives, confidence was cut).
    Otherwise (sign flip or zero) return 0 — the trade would be REMOVED
    under that direction's stress.
    """
    if side == "BUY" and stressed_sig > 0:
        return round(abs(stressed_sig), 4)
    if side == "SELL" and stressed_sig < 0:
        return round(abs(stressed_sig), 4)
    return 0.0


def attach_ft_stressed_conf(
    decisions: List[Dict[str, Any]],
    stressed_up_df: pd.DataFrame,
    stressed_down_df: pd.DataFrame,
    *,
    column: str = "signal_confidence",
) -> List[Dict[str, Any]]:
    """Attach ``ft_stressed_conf_up`` and ``ft_stressed_conf_down`` to each
    baseline decision.

    For each decision, the stressed confidence is looked up (``column``,
    default ``signal_confidence``) in BOTH the up-shifted and
    down-shifted signal dfs. Each direction's magnitude is stored
    independently (no "adverse" pick — the UI shows both so the user can
    see which direction was adverse for that algo).
    """
    if not decisions:
        return decisions

    up_lookup = _build_conf_lookup(stressed_up_df, column)
    down_lookup = _build_conf_lookup(stressed_down_df, column)

    for d in decisions:
        key = (d["code"], d["exec_date"])
        side = d["side"]
        up_sig = up_lookup.get(key, 0.0)
        down_sig = down_lookup.get(key, 0.0)
        d["ft_stressed_conf_up"] = _stressed_magnitude(up_sig, side)
        d["ft_stressed_conf_down"] = _stressed_magnitude(down_sig, side)

    return decisions


# ---------------------------------------------------------------------------
#  Two-pass runner (used by AlgoBase + AlgoSignalCollector)
# ---------------------------------------------------------------------------
def run_ft_stress(
    algo,
    df: pd.DataFrame,
    params: dict,
    sec_type: str,
    codes: list,
    baseline_decisions: List[Dict[str, Any]],
    signal_reason_fn,
) -> List[Dict[str, Any]]:
    """Run the bidirectional FT stress pass after the baseline backtest.

    Steps:
      1. Produce two stressed OHLC dfs: all decision dates shifted UP,
         and all shifted DOWN, by ``ft% × |Δclose|``.
      2. Re-run ``algo.apply_signals`` on EACH stressed df (same tech
         stats from DB — NOT recomputed).
      3. For each baseline decision, look up the stressed confidence in
         BOTH directions and store BOTH magnitudes
         (``ft_stressed_conf_up`` + ``ft_stressed_conf_down``).

    Returns the **baseline decisions** (unchanged dates/sides/P&L) with
    both FT metrics annotated on each row.
    """
    ft = float(params.get("fault_tolerance", 0) or 0)
    if ft <= 0 or not baseline_decisions:
        return baseline_decisions

    # 1. Stress OHLC in both directions.
    stressed_up = _stress_ohlc_directional(df, baseline_decisions, ft, +1)
    stressed_down = _stress_ohlc_directional(df, baseline_decisions, ft, -1)

    if stressed_up.empty and stressed_down.empty:
        for d in baseline_decisions:
            d["ft_stressed_conf_up"] = None
            d["ft_stressed_conf_down"] = None
        return baseline_decisions

    # 2. Re-run apply_signals on each stressed OHLC (same tech stats), then
    #    apply the SAME base signal tuning (sub-threshold conf < 5 → 0) so
    #    the FT magnitude correctly reflects "trade removed under stress"
    #    when the stressed signal drops below the threshold — skipped for
    #    algos that consume no dust threshold (``DUST_FILTER`` False — the
    #    oracle): their stressed magnitudes stay the raw re-applied signal.
    from strategy.factors_and_algos._algo.tuning import tune_signals
    dust = getattr(algo, "DUST_FILTER", True)
    if not stressed_up.empty:
        stressed_up = algo.apply_signals(stressed_up, params)
        if dust:
            stressed_up = tune_signals(stressed_up)
    if not stressed_down.empty:
        stressed_down = algo.apply_signals(stressed_down, params)
        if dust:
            stressed_down = tune_signals(stressed_down)

    # 3. Attach both directional stressed confidences to each decision —
    #    read off the algo's own confidence column when it declares one
    #    (``FT_CONFIDENCE_COLUMN``), else off ``signal_confidence``.
    baseline_decisions = attach_ft_stressed_conf(
        baseline_decisions, stressed_up, stressed_down,
        column=getattr(algo, "FT_CONFIDENCE_COLUMN", None) or "signal_confidence",
    )

    return baseline_decisions
