"""The QUIET-MARKET no-action rules (engines/no_action/quiet_market.py
— 2026-11-27, the per-family NOISE study: docs/
no_action_noise_study_2026-11-27.md).

The study measured every generic trigger-day market state on every
family's fired population (full index universe). Its cross-family
finding: the noise state is a QUIET market, not a choppy one —
frequent up-and-down movement (sign reversals) marked BETTER signals
in 15 of 17 family x action cells, while signals fired out of a
COMPRESSED range (buys) or inside a VOLATILITY CONTRACTION (sells)
underperformed in most families and failed the gate outright in the
ones shipped here. The standing asymmetry holds untouched: no
builder touches drop depth or velocity (vol EXPANSION marks the edge
— the best signals everywhere measured).

The second batch added the VOLATILITY LULL (the rebound family
study): a CAPITULATION trough break whose 20-row realized vol is
contracted against its own 60-row level measures negative — a
capitulation is a volatility event, a quiet one is a drift. The lull
is family-specific: on reclaim buys it measures fine, and in the
other buy families the same cut is a vol-SCALE effect only (the
vol-normalized delta vanishes), so `VolLullBuy` subclasses name the
sub types the condition was measured on.

The context builders (the close range, the volatility contraction,
the volatility lull, the Kaufman efficiency ratio) are whole-frame
grouped ops on the
prepared frame's ``price`` (the family frames carry no high/low — the
range is read off the close series), shared by the family modules'
concrete rule classes (REASON / FAMILY / bar), as the registry is keyed
per family. Bars are CONSTANTS read from config per family — the
per-code trailing-quantile form was measured too and marks a different
population (it does not reproduce mov_rsi's separation).
"""
from __future__ import annotations

from typing import ClassVar

from _common.df_utils import grouped_rolling_agg, grouped_shift, safe_columns

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.no_action.base import NoActionRule

#: the realized-vol window and its trailing-year baseline (the
#: stats.market_regimes vol convention's windows; the baseline is
#: SHIFTED one row so the day never sets its own bar)
_RV_WINDOW = 20
_RV_BASE_WINDOW = 252
_RV_BASE_MIN_PERIODS = 60
#: the SHORT-TERM lull: the realized-vol window against its own
#: medium-term level (rebound — measured on the family's capitulation
#: buys; the harness's rv_ratio_20_60)
_RV_MID_WINDOW = 60


def attach_close_range(frame, window: int) -> str:
    """``(max price - min price) / price`` over the trailing ``window``
    of the code's own traded rows — NaN until the full window. Adds the
    ``_na_crange{window}`` context column in place (idempotent) and
    returns its name."""
    col = f"_na_crange{window}"
    if col in set(safe_columns(frame)):
        return col
    hi = grouped_rolling_agg(frame, ["code"], "price", window,
                             min_periods=window, agg="max")
    lo = grouped_rolling_agg(frame, ["code"], "price", window,
                             min_periods=window, agg="min")
    frame[col] = (hi - lo) / frame["price"]
    return col


def _attach_realized_vol(frame) -> None:
    """``_na_ret`` (the daily return) and ``_na_rv20`` (its windowed
    std) — the shared base of the two volatility-contraction builders
    (idempotent)."""
    if "_na_rv20" in set(safe_columns(frame)):
        return
    grouped_shift(frame, ["code"], "price", out_names="_na_price_p",
                  periods=1)
    frame["_na_ret"] = frame["price"] / frame["_na_price_p"] - 1.0
    frame["_na_rv20"] = grouped_rolling_agg(
        frame, ["code"], "_na_ret", _RV_WINDOW, min_periods=_RV_WINDOW,
        agg="std")


def attach_vol_contraction(frame) -> str:
    """``rv20 / mean(rv20 over the trailing 252 rows, shifted) - 1`` —
    the 20-row realized volatility against its own trailing-year level
    (negative = contracted). Adds ``_na_rv_ratio`` in place
    (idempotent) and returns its name; NaN until both windows are
    full."""
    col = "_na_rv_ratio"
    if col in set(safe_columns(frame)):
        return col
    _attach_realized_vol(frame)
    frame["_na_rv_base"] = grouped_rolling_agg(
        frame, ["code"], "_na_rv20", _RV_BASE_WINDOW,
        min_periods=_RV_BASE_MIN_PERIODS, agg="mean")
    # the SHIFTED baseline (the day never sets its own bar)
    grouped_shift(frame, ["code"], "_na_rv_base", out_names="_na_rv_base_p",
                  periods=1)
    frame[col] = frame["_na_rv20"] / frame["_na_rv_base_p"] - 1.0
    return col


def attach_vol_lull(frame) -> str:
    """``rv20 / rv60 - 1`` — the 20-row realized volatility against its
    own 60-row level (negative = the short-term volatility contracted
    below the medium-term one: a lull). Adds ``_na_rv_ratio_20_60`` in
    place (idempotent) and returns its name; NaN until both windows
    are full."""
    col = "_na_rv_ratio_20_60"
    if col in set(safe_columns(frame)):
        return col
    _attach_realized_vol(frame)
    frame["_na_rv60"] = grouped_rolling_agg(
        frame, ["code"], "_na_ret", _RV_MID_WINDOW,
        min_periods=_RV_MID_WINDOW, agg="std")
    frame[col] = frame["_na_rv20"] / frame["_na_rv60"] - 1.0
    return col


def attach_efficiency(frame, window: int) -> str:
    """The Kaufman EFFICIENCY RATIO over the trailing ``window`` rows —
    ``|price_t - price_{t-w}| / sum(|daily change|)``: the net travel
    divided by the path length (low = the curve oscillates without
    going anywhere — the range-bound market). Adds
    ``_na_er{window}`` in place (idempotent) and returns its name;
    NaN until the full window."""
    col = f"_na_er{window}"
    if col in set(safe_columns(frame)):
        return col
    if "_na_price_p" not in set(safe_columns(frame)):
        grouped_shift(frame, ["code"], "price", out_names="_na_price_p",
                      periods=1)
    frame["_na_absd"] = (frame["price"] - frame["_na_price_p"]).abs()
    path = grouped_rolling_agg(frame, ["code"], "_na_absd", window,
                               min_periods=window, agg="sum")
    lag = f"_na_price_l{window}"
    grouped_shift(frame, ["code"], "price", out_names=lag, periods=window)
    frame[col] = (frame["price"] - frame[lag]).abs() / path
    return col


class QuietRangeBuy(NoActionRule):
    """NO BUY at a trigger out of a COMPRESSED close range — the
    range-bound market wearing a tail/breakout costume: the breach has
    no displacement behind it, so its reversion/continuation premise
    does not hold. The subclass names its family; the range window and
    the bar (a fraction of price) come from config per family."""

    ACTIONS: ClassVar[tuple[str, ...]] = ("buy",)
    CONTEXT_COLS: ClassVar[tuple[str, ...]] = ("_na_quiet_range",)
    #: narrowed from the base's Optional — every concrete rule names its family
    FAMILY: ClassVar[str]

    def attach(self, frame, ctx) -> None:
        attach_close_range(frame, cfg.NO_ACTION_QUIET_RANGE_WINDOW[self.FAMILY])
        rng = frame[f"_na_crange{cfg.NO_ACTION_QUIET_RANGE_WINDOW[self.FAMILY]}"]
        # NaN comparisons read False — early rows never squeeze-mark
        frame["_na_quiet_range"] = rng.notna() & (rng < self.bar_pct())

    def bar_pct(self) -> float:
        return float(cfg.NO_ACTION_QUIET_RANGE_PCT[self.FAMILY])

    def condition_params(self) -> dict:
        w = cfg.NO_ACTION_QUIET_RANGE_WINDOW[self.FAMILY]
        return {
            "range": f"(max price - min price) / price over the trailing "
                     f"{w} rows",
            "cut": f"< {self.bar_pct():.1%}",
            "evidence": "measured 2026-11-27 (the per-family noise study): "
                        "monotone in the cut, within-cell separation, "
                        "year-stable",
        }


class QuietVolSell(NoActionRule):
    """NO SELL at a top-tail trigger while realized volatility is
    CONTRACTED against its own trailing-year level — an exhaustion
    reading born of a drift, not a blow-off: nothing is stretched, so
    there is no top to exit. The subclass names its family; the
    contraction bar (rv20 / yearly mean - 1) comes from config per
    family."""

    ACTIONS: ClassVar[tuple[str, ...]] = ("sell",)
    CONTEXT_COLS: ClassVar[tuple[str, ...]] = ("_na_quiet_vol",)
    #: narrowed from the base's Optional — every concrete rule names its family
    FAMILY: ClassVar[str]

    def attach(self, frame, ctx) -> None:
        attach_vol_contraction(frame)
        ratio = frame["_na_rv_ratio"]
        # NaN comparisons read False — early rows never quiet-mark
        frame["_na_quiet_vol"] = ratio.notna() & (ratio < self.bar_ratio())

    def bar_ratio(self) -> float:
        return float(cfg.NO_ACTION_QUIET_VOL_RATIO[self.FAMILY])

    def condition_params(self) -> dict:
        return {
            "vol": "rv20 (20-row std of daily returns) vs its own "
                   "trailing-252-row mean, shifted",
            "cut": f"rv20 / yearly mean - 1 < {self.bar_ratio():.3f}",
            "evidence": "measured 2026-11-27 (the per-family noise study): "
                        "the marked cohort fails the sell gate, "
                        "within-cell separation",
        }


class QuietVolBuy(QuietVolSell):
    """NO BUY at a trigger while realized volatility is CONTRACTED
    against its own trailing-year level — the buy-side twin of
    `QuietVolSell`: a floor break on quiet volatility is a drift, not
    a displacement. The subclass names the family AND the sub types it
    was measured on (rf_break: the floor side only — on the roof side
    the same contraction is the family's best cohort). Shares the
    builder, the context column and the per-family bar
    (NO_ACTION_QUIET_VOL_RATIO)."""

    ACTIONS: ClassVar[tuple[str, ...]] = ("buy",)

    def condition_params(self) -> dict:
        return {
            "vol": "rv20 (20-row std of daily returns) vs its own "
                   "trailing-252-row mean, shifted",
            "cut": f"rv20 / yearly mean - 1 < {self.bar_ratio():.3f}",
            "evidence": "measured 2026-11-27 (the rf_break family noise "
                        "study, floor side): the marked cohort's hit, "
                        "median and risk-adjusted mean all fall, "
                        "monotone across the bar, 7/7 years",
        }


class QuietChopSell(NoActionRule):
    """NO SELL at a top-tail trigger while the price path is
    RANGE-BOUND — a low Kaufman efficiency ratio: the curve oscillates
    without net travel, so the exhaustion reading is a drift, not a
    blow-off. The measured form of the "frequent fluctuation"
    intuition: direction-change COUNTS do not separate anywhere, but
    oscillation without displacement does — on the SELL side. The
    subclass names its family; the window and the efficiency bar come
    from config per family."""

    ACTIONS: ClassVar[tuple[str, ...]] = ("sell",)
    CONTEXT_COLS: ClassVar[tuple[str, ...]] = ("_na_quiet_chop",)
    #: narrowed from the base's Optional — every concrete rule names its family
    FAMILY: ClassVar[str]

    def attach(self, frame, ctx) -> None:
        attach_efficiency(frame, cfg.NO_ACTION_QUIET_CHOP_WINDOW[self.FAMILY])
        er = frame[f"_na_er{cfg.NO_ACTION_QUIET_CHOP_WINDOW[self.FAMILY]}"]
        # NaN comparisons read False — early rows never chop-mark
        frame["_na_quiet_chop"] = er.notna() & (er < self.bar_er())

    def bar_er(self) -> float:
        return float(cfg.NO_ACTION_QUIET_CHOP_ER[self.FAMILY])

    def condition_params(self) -> dict:
        w = cfg.NO_ACTION_QUIET_CHOP_WINDOW[self.FAMILY]
        return {
            "efficiency": f"Kaufman ER over the trailing {w} rows "
                          f"(|net change| / path length)",
            "cut": f"< {self.bar_er():g}",
            "evidence": "measured 2026-11-27 (the per-family noise study): "
                        "monotone in the cut, the marked cohort measures "
                        "negative, within-cell separation",
        }


class VolLullBuy(NoActionRule):
    """NO BUY at a trigger inside a volatility LULL — the 20-row
    realized volatility CONTRACTED against its own 60-row level. A
    capitulation is a volatility event (panic); a trough break on
    contracting volatility is a drift wearing a capitulation costume,
    so the bounce premise does not hold. The subclass names the family
    AND the sub types the condition was measured on (the module
    docstring: the lull is not a generic buy axis); the lull bar
    (rv20 / rv60 - 1) comes from config per family."""

    ACTIONS: ClassVar[tuple[str, ...]] = ("buy",)
    CONTEXT_COLS: ClassVar[tuple[str, ...]] = ("_na_vol_lull",)
    #: narrowed from the base's Optional — every concrete rule names its family
    FAMILY: ClassVar[str]

    def attach(self, frame, ctx) -> None:
        attach_vol_lull(frame)
        ratio = frame["_na_rv_ratio_20_60"]
        # NaN comparisons read False — early rows never lull-mark
        frame["_na_vol_lull"] = ratio.notna() & (ratio < self.bar_ratio())

    def bar_ratio(self) -> float:
        return float(cfg.NO_ACTION_VOL_LULL_RATIO[self.FAMILY])

    def condition_params(self) -> dict:
        return {
            "vol": "rv20 (20-row std of daily returns) vs rv60 "
                   "(the 60-row std)",
            "cut": f"rv20 / rv60 - 1 < {self.bar_ratio():.2f}",
            "evidence": "measured 2026-11-27 (the rebound family noise "
                        "study): the marked cohort measures negative, "
                        "monotone across horizons, within-cell separation",
        }


class VolPanicSell(NoActionRule):
    """NO SELL at a trigger inside a PANIC state — the MIRROR of
    `QuietVolSell`: the 20-row realized volatility EXPANDED to/above
    the high bar against its own 60-row level AND the 60-row net move
    is down (a declining market in vol expansion — the
    Daniel-Moskowitz panic window: crashes cluster there and the
    following move is the rebound, so an exit-timing sell fires
    latest and harvests the bounce). The decline leg is
    load-bearing: without it the same vol state does not separate.
    The subclass names the family; the expansion bar (rv20 / rv60 − 1)
    and the move window come from config. Measured on the macd
    cross-down sells (2026-11-28, the macd_cross_dn rule-type study —
    Daniel & Moskowitz JFE 2016): marked −1.18% / 31% hit vs kept
    +0.56% / 60% (0.9% of fired sells; within-cell +208bp
    [+10,+364], pooled [+71,+266], 7/7 years, halves +159/+171,
    date-equal −0.75% / +0.44%)."""

    ACTIONS: ClassVar[tuple[str, ...]] = ("sell",)
    CONTEXT_COLS: ClassVar[tuple[str, ...]] = ("_na_vol_panic",)
    #: narrowed from the base's Optional — every concrete rule names its family
    FAMILY: ClassVar[str]

    def attach(self, frame, ctx) -> None:
        attach_vol_lull(frame)
        w = cfg.NO_ACTION_PANIC_MOVE_WINDOW
        lag = "_na_panic_price_lag"
        grouped_shift(frame, ["code"], "price", out_names=lag, periods=w)
        ratio = frame["_na_rv_ratio_20_60"]
        move = frame["price"] / frame[lag] - 1.0
        # NaN comparisons read False — early rows never panic-mark
        frame["_na_vol_panic"] = (ratio.notna() & (ratio >= self.bar_ratio())
                                  & move.notna() & (move <= 0.0))

    def bar_ratio(self) -> float:
        return float(cfg.NO_ACTION_PANIC_VOL_RATIO[self.FAMILY])

    def condition_params(self) -> dict:
        w = cfg.NO_ACTION_PANIC_MOVE_WINDOW
        return {
            "vol": "rv20 (20-row std of daily returns) vs rv60 "
                   "(the 60-row std)",
            "cut": f"rv20 / rv60 - 1 >= {self.bar_ratio():.2f} AND the "
                   f"{w}-row net move <= 0 (a declining market in vol "
                   f"expansion — the panic window)",
            "evidence": "measured 2026-11-28 (the macd_cross_dn rule-type "
                        "study; Daniel & Moskowitz JFE 2016): the marked "
                        "cohort measures negative, 7/7 years, within-cell "
                        "separation; the decline leg is load-bearing",
        }


__all__ = ["QuietRangeBuy", "QuietVolSell", "QuietVolBuy", "QuietChopSell",
           "VolLullBuy", "VolPanicSell", "attach_close_range",
           "attach_efficiency", "attach_vol_contraction", "attach_vol_lull"]
