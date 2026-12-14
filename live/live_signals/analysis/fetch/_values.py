"""The value/threshold space of the live breach check
(live.live_signals.analysis.fetch._values).

WHERE the family's current value comes from (the ONE declarative
SIGNAL_VALUE_SOURCE map — the live tier's only family knowledge) and
HOW a config's value / bar resolve in that space:

  LiveValues         — the code's current values (fetched once per
                       code and shared by every active config; see
                       _sources).
  SIGNAL_VALUE_SOURCE— signal_type → source kind. A family without an
                       entry has no current value ⇒ its configs are
                       skipped as not comparable (never invented).
  sub_type parsers   — the window rides IN the sub_type (rsi14 —
                       rsi{W}_{pct}pct).
  resolve_value      — one config's current value in its threshold's
                       space.
  resolve_threshold  — one rule cell's bar for THIS check, from its
                       OWN bar_def (rule_params.bar_def): bollinger's
                       FIXED ±kσ constant; mov_rsi's per-code ADAPTIVE
                       percentile tail (the trailing-2520d quantile the
                       fetch layer computes). None when not derivable
                       (never invented).

mov_rsi (rsi{W}_{pct}pct) and bollinger (boll{W}_{k}std — the FIXED ±kσ
band constant; the current value is the latest close's σ-depth z,
computed on the fly from the price history) were the original signal
families; the money-flow era (2026-12-08) adds vwap and mfi over the
ma-spread pipeline's analysis.mov_ave_money_flow (source kind "mf"):

  vwap   only the vwap20_stretch cells join the live check — their bar
         (|close − VWAP(20)| ≥ k·σ) IS a level breach in the stored
         vwap_20_dev σ-depth space (the k rides rule_params top
         level). The cross cells (close × vwap line) and the
         bounce/reject slope legs are crosses / intraday-range
         structures — no level-breach space, skipped as not
         comparable.
  mfi    only the mfi{W}_{P}pct tail cells join — their bar is the
         per-code ADAPTIVE percentile tail of the stored mfi_{W}
         series (the mov_rsi rolling_quantile machinery in MFI
         space, bars fetched per check into values.mf_bars; the
         family picks the bar map in resolve_threshold). The fswing
         cells SHARE the rolling_quantile bar_def kind — the tail
         sub_type shape (mfi{W}_{P}pct) is what gates the value
         resolution; the fswing / divergence triggers are pattern
         structures and stay skipped.
  cmf / ad are NOT in the map at all: their cells are crosses of the
         0 / strength lines, pivot divergences and slope-sign
         comparisons — nothing in this evaluator's value×threshold
         space can express them (never invented; the forecast tier's
         SKIPPED_FAMILIES carries the same verdict with its own
         reason).

No numpy, no pandas — plain Python over asyncpg rows.
"""
from __future__ import annotations

from pydantic import BaseModel, Field

from _common.labels import ACTION_CODE


# ---- THE value-source map (the live tier's only family knowledge) --------
#
# signal_type → the kind of the current value its thresholds live in.
# Both families' bars are static in their own spaces (mov_rsi's window
# percentile bar / bollinger's FIXED ±kσ band constant, stored on the
# row); the evaluator needs no per-family logic — only this lookup of
# WHERE today's value comes from.
SIGNAL_VALUE_SOURCE: dict[str, str] = {
    "mov_rsi": "rsi",               # latest rsi_{W}days (sub_type rsi{W}_{pct}pct)
    "bollinger": "boll",            # latest daily z from the closes (sub_type boll{W}_{k}std)
    "vwap": "mf",                   # latest vwap_20_dev (sub_type vwap20_stretch only)
    "mfi": "mf",                    # latest mfi_{W} (sub_type mfi{W}_{P}pct only)
}

# Source kinds served by the shared indicator-row fetchers
# (fetch_current_values) — the kinds→fetcher routing of _sources.
_RSI_ROW_KINDS = {"rsi"}
_BOLL_ROW_KINDS = {"boll"}
_MF_ROW_KINDS = {"mf"}


class LiveValues(BaseModel):
    """The code's CURRENT values, one source kind each (fetched once
    per code and shared by every active config), plus the ADAPTIVE
    bars (the trailing-2520d percentile tails keyed (window, tail_pct,
    side) — fetched once per code, shared by every tail cell):
    rsi_bars over the RSI series (mov_rsi), mf_bars over the stored
    MFI series (mfi)."""

    close: float | None = None             # latest intraday bar close
    rsi: dict[int, float] = Field(default_factory=dict)
    boll: dict[int, float] = Field(default_factory=dict)
    # the money-flow row's day-close columns, keyed by column name
    # (vwap_20_dev, mfi_14, mfi_10 — the stretch / tail cells' spaces)
    mf: dict[str, float] = Field(default_factory=dict)
    rsi_bars: dict[tuple[int, int, str], float] = Field(
        default_factory=dict,
    )
    mf_bars: dict[tuple[int, int, str], float] = Field(
        default_factory=dict,
    )


def sub_type_window(sub_type: str) -> int | None:
    """The window rides in the sub_type for the indicator kinds
    (rsi14 / boll20): the FIRST integer run. None when the sub_type
    carries no window."""
    digits = ""
    for ch in sub_type:
        if ch.isdigit():
            digits += ch
        elif digits:
            break
    return int(digits) if digits else None


def mfi_tail_window(sub_type: str) -> int | None:
    """The window of an mfi TAIL sub type (mfi14_1pct → 14) — None for
    every other shape (mfi14_fswing / mfi14_div share the tail cells'
    rolling_quantile bar_def kind but trigger on pattern structures,
    not level breaches; their value never resolves)."""
    if not sub_type.startswith("mfi") or not sub_type.endswith("pct"):
        return None
    return sub_type_window(sub_type)


def resolve_threshold(sig: dict, values: LiveValues) -> float | None:
    """One active RULE CELL's bar for this check, resolved from its OWN
    bar_def (rule_params.bar_def — the self-adaptive prepared bar the
    engine measured on the code's history):

      fixed_sigma      bollinger's FIXED ±kσ constant (buy breaches
                       below −k, sell above +k)
      vwap_stretch     the money-flow stretch band's FIXED ±kσ constant
                       in the vwap_20_dev space (the k rides rule_params
                       top level — the same ±k convention as
                       fixed_sigma; 2026-12-08)
      rolling_quantile the per-code ADAPTIVE percentile tail — the
                       trailing-2520d quantile computed at fetch time;
                       the FAMILY picks the bar series (mov_rsi →
                       values.rsi_bars over the RSI history, mfi →
                       values.mf_bars over the stored MFI history)

    None when the def kind is unknown or its bar is not derivable —
    never invented."""
    bar_def = sig.get("bar_def") or {}
    kind = bar_def.get("kind")
    # the cell's action rides as its static.label_dim SMALLINT code
    # (0 buy / 1 sell) — the same convention the evaluator compares by
    sell = sig.get("action") == ACTION_CODE["sell"]
    if kind == "fixed_sigma":
        k = float(bar_def["k"])
        return k if sell else -k
    if kind == "vwap_stretch":
        k = sig.get("k")
        return None if k is None else (float(k) if sell else -float(k))
    if kind == "rolling_quantile":
        pct = int(bar_def["tail_pct"])
        w = sig.get("window")
        if w is None:
            w = sub_type_window(sig["signal_sub_type"])
        if w is None:
            return None
        bars = (values.mf_bars if sig.get("signal_type") == "mfi"
                else values.rsi_bars)
        return bars.get((int(w), pct, "sell" if sell else "buy"))
    return None


def resolve_value(sig: dict, values: LiveValues) -> float | None:
    """One active config's current value in its threshold's space, or
    None when not comparable (unknown source kind / missing fragment /
    missing current value — never invented)."""
    kind = SIGNAL_VALUE_SOURCE.get(sig["signal_type"])
    if kind is None:
        return None
    if kind == "mf":
        # the money-flow space: the stored day-close columns of
        # analysis.mov_ave_money_flow. vwap resolves ONLY the stretch
        # cells (the σ-depth z); mfi ONLY the tail sub types — the
        # cross / slope / fswing / divergence cells' triggers have no
        # value×threshold expression here and stay not comparable.
        if sig["signal_type"] == "vwap":
            if (sig.get("bar_def") or {}).get("kind") != "vwap_stretch":
                return None
            w = sig.get("window") or sub_type_window(sig["signal_sub_type"])
            return values.mf.get(f"vwap_{w}_dev") if w else None
        if sig["signal_type"] == "mfi":
            w = mfi_tail_window(sig["signal_sub_type"])
            return values.mf.get(f"mfi_{w}") if w else None
        return None
    w = sub_type_window(sig["signal_sub_type"])
    if w is None:
        return None
    if kind == "rsi":
        return values.rsi.get(w)
    if kind == "boll":
        return values.boll.get(w)
    return None
