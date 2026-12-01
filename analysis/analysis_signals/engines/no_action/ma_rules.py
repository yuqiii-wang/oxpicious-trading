"""ma_cross's no-action rules (engines/no_action/ma_rules.py).

`ma_quiet_sell` (NO SELL — SHIPPED 2026-11-27, the per-family noise
study; quiet_market.py): a failed-rally / washout SELL while realized
volatility is CONTRACTED against its trailing-year level — an exit
signal in a market that is not moving; the retest breakdown is a
drift through the MA, not a rollover. Measured on the fired sells:
marked -0.92% vs kept +0.48% (0.6% of fired sells), within-cell
+165bp, 6/7 years. RE-SCOPED 2026-11-28 to the ma20_retest sub type
(the nine_to_one_dn rule-type study's flag, verified
`_ma_quiet_scope.py` / `_ma_quiet_scope2.py`): 181 of the 269 marks
sat on the MARKET-LEVEL ma_9to1_dn sub type — 103 dates, 12
independent episodes — where they are FLAT once each date counts once
(marked dates +0.22% vs kept dates +0.18%, a -4bp gap, 1/7 years; the
row-level -1.19% is 118 rows of 2025 alone) and fail the pooled /
within-cell / halves / years legs on their own. The retest sub type
carries the whole separation: marked -0.37% / 52% vs kept +0.53% /
58% (88 marks, 0.2% of fired sells), within-cell +111 [+26,+245],
pooled [+17,+197], 6/7 years, halves +53/+111, and the date-level gap
+88bp [+12,+183]. A per-index volatility contraction says nothing
about a market-wide 9:1 decline day.

`ma_orderly_bounce_buy` (NO BUY — IMPLEMENTED 2026-11-27, NOT ACTIVE):
an MA reclaim cross that is the FIRST BOUNCE OF AN ORDERLY DECLINE —
the 20-row price path is efficient (a high Kaufman efficiency ratio)
and its net move is down. Row-weighted it passes every leg (marked
+0.82% / 61% hit vs kept +2.49% / 70%, within-cell +181bp, 6/7 years;
weak at 3/5/10 days, recovered by day 20 — the bounce is EARLY, not
wrong), and the OPPOSITE direction (an orderly RISE) does not
separate. It is NOT active because the marked days CLUSTER: once each
day counts once the contrast nearly vanishes (marked dates +0.83% /
59% vs kept dates +0.99% / 62% — a 16bp gap against the shipped
rules' 44-99bp). The row-weighted gap is mostly kept rows piling into
a few market-wide rally days. The rule stays implemented for the
vocabulary; re-activate only with date-level evidence.

`ma_thin_turnover_buy` (NO BUY — SHIPPED 2026-11-28; the turnover seam
the user directed "from build stats as src to load to analysis then to
signal"): a ma252_gap deep-gap BUY on THIN TURNOVER — the day's
trading_amount below 70% of its own 252d turnover MA
(analysis.mov_ave_trading_amt.trading_amt_ma252; the raw ratio the
family fetch already carries as `amt_ratio`). A deep gap on an index
nobody is trading has no displacement behind it — the gap's
mean-reversion premise needs participants. Measured in the exact
production form on the ma252_gap buys: < 0.70: +0.06% / 51% hit,
median +0.06% vs kept +1.84% / 67% (1.6% of fired buys; within-cell
+162bp [+94,+225], pooled [+67,+306], 4/6 years, halves +147/+235,
date-equal +0.17% vs +0.60%, 123/141 codes; risk-adjusted the marked
cohort earns a 22nd of the kept's). The wider cuts measured too:
< 0.7722: +0.21% / 53% (2.4%, within +163 [+101,+233], date-level
+45bp); < 0.80: +0.28% (2.8% — production-inflates past the budget
margin, per the rf_break lesson). ma120_gap in the same state is
weaker (within +81 [+20,+133] at 0.6887, date-equal +0.56 vs +0.53
— marked NOT below kept) and is NOT scoped.

`ma_whipsaw` (NO BUY — RETIRED 2026-11-19, INVERTED: the marked buys
measured BETTER, +2.13% vs kept +1.25%, 0/7 years — a flip-heavy
history is a range and range-floor reclaims are the best long
entries) — the classic MA criticism, the reason the `is_typical`
uninterrupted-run split exists: a reclaim whose recent history is a
rapid alternation of below<->above flips. The 2026-11-27 noise study
re-measured the frequency axis at every cut and confirms: MORE flips
= BETTER reclaims. The rule stays implemented for the vocabulary.

Per fired sub type: ma20_cross counts gap20 flips, ma60_cross
counts gap60 flips (the frame's price-vs-MA GAP columns — the
family's own state axis, read independently here).
"""
from __future__ import annotations

from typing import ClassVar

import pandas as pd

from _common.df_utils import grouped_rolling_agg, grouped_shift, safe_columns
from _common.labels import SIGNAL_SUB_TYPE_CODE

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.no_action.base import NoActionRule
from analysis.analysis_signals.engines.no_action.quiet_market import (
    QuietVolSell,
    attach_efficiency,
)

#: fired sub type -> the gap column whose flips count
_SUB_WINDOW = {"ma20_cross": "gap20", "ma60_cross": "gap60"}


class MaWhipsaw(NoActionRule):
    """NO BUY at a reclaim inside a recent below/above flip chop."""

    REASON: ClassVar[str] = "ma_whipsaw"
    FAMILY: ClassVar[str | None] = "ma_cross"
    ACTIONS: ClassVar[tuple[str, ...]] = ("buy",)
    SUB_TYPES: ClassVar[tuple[str, ...]] = ("ma20_cross", "ma60_cross")
    CONTEXT_COLS: ClassVar[tuple[str, ...]] = ("_na_ma_flips20",
                                               "_na_ma_flips60")

    def attach(self, frame: pd.DataFrame, ctx) -> None:
        for sub, gap_col in _SUB_WINDOW.items():
            w = int(gap_col[3:])
            above = frame[gap_col].fillna(0.0) >= 0
            frame["_na_ma_above"] = above
            grouped_shift(frame, ["code"], "_na_ma_above",
                          out_names="_na_ma_above_p", periods=1)
            flip = above != frame["_na_ma_above_p"].fillna(False)
            frame["_na_ma_flipf"] = flip.astype("float64")
            cnt = grouped_rolling_agg(
                frame, ["code"], "_na_ma_flipf",
                cfg.NO_ACTION_MA_WHIPSAW_WINDOW, min_periods=1,
                agg="sum",
            )
            frame[f"_na_ma_flips{w}"] = cnt

    def condition(self, row: dict, ctxv: dict) -> bool:
        sub = {v: k for k, v in SIGNAL_SUB_TYPE_CODE.items()}.get(
            row["signal_sub_type"])
        gap_col = _SUB_WINDOW.get(sub or "")
        if gap_col is None:
            return False
        cnt = ctxv.get(f"_na_ma_flips{gap_col[3:]}")
        return cnt is not None and cnt >= cfg.NO_ACTION_MA_WHIPSAW_FLIPS

    def condition_params(self) -> dict:
        return {
            "flips": f">= {cfg.NO_ACTION_MA_WHIPSAW_FLIPS} "
                     f"below->above flips in the trailing "
                     f"{cfg.NO_ACTION_MA_WHIPSAW_WINDOW} traded rows",
            "per_sub": "ma20_cross counts gap20 flips, ma60_cross "
                       "gap60",
        }


class MaQuietSell(QuietVolSell):
    """NO SELL at a failed-rally retest (ma20_retest) in a volatility
    contraction. Scoped to the per-index retest sub type since
    2026-11-28: on the market-level ma_9to1_dn exit the same
    contraction does not separate at the date level (the module
    docstring)."""

    REASON: ClassVar[str] = "ma_quiet_sell"
    FAMILY: ClassVar[str] = "ma_cross"
    SUB_TYPES: ClassVar[tuple[str, ...]] = ("ma20_retest",)


class MaOrderlyBounceBuy(NoActionRule):
    """NO BUY at an MA reclaim cross that is the first bounce of an
    ORDERLY DECLINE: the 20-row price path is efficient (the Kaufman
    ER at/above the bar — a straight-line slide through the MA) and
    its net move is down, so the cross is a small bounce against an
    intact decline. NOT ACTIVE (the module docstring: the contrast is
    row-weighted only). The efficiency bar and the path window come
    from config."""

    REASON: ClassVar[str] = "ma_orderly_bounce_buy"
    FAMILY: ClassVar[str] = "ma_cross"
    ACTIONS: ClassVar[tuple[str, ...]] = ("buy",)
    SUB_TYPES: ClassVar[tuple[str, ...]] = ("ma20_cross", "ma60_cross")
    CONTEXT_COLS: ClassVar[tuple[str, ...]] = ("_na_ma_orderly",)

    def attach(self, frame: pd.DataFrame, ctx) -> None:
        w = cfg.NO_ACTION_ORDERLY_MOVE_WINDOW
        attach_efficiency(frame, w)
        lag = "_na_ma_price_move_lag"
        grouped_shift(frame, ["code"], "price", out_names=lag, periods=w)
        er = frame[f"_na_er{w}"]
        move = frame["price"] / frame[lag] - 1.0
        # NaN comparisons read False — early rows never orderly-mark
        frame["_na_ma_orderly"] = (er.notna() & (er >= self.bar_er())
                                   & move.notna() & (move <= 0.0))

    def bar_er(self) -> float:
        return float(cfg.NO_ACTION_ORDERLY_ER[self.FAMILY])

    def condition_params(self) -> dict:
        w = cfg.NO_ACTION_ORDERLY_MOVE_WINDOW
        return {
            "efficiency": f"Kaufman ER over the trailing {w} rows "
                          f"(|net change| / path length)",
            "cut": f"ER >= {self.bar_er():g} AND the {w}-row net move "
                   f"<= 0 (an orderly decline)",
            "evidence": "measured 2026-11-27 (the ma_cross family noise "
                        "study): weak at 3/5/10 days and recovered by day "
                        "20 (the bounce is early), within-cell separation",
        }


class MaThinTurnoverBuy(NoActionRule):
    """NO BUY at a ma252_gap deep-gap trigger on THIN TURNOVER — the
    day's trading_amount below the bar share of its own 252d turnover
    MA. Reads the prepared frame's ``amt_ratio`` column (the raw
    quantity every family fetch carries; kept by finalize_input_frame
    since 2026-11-28) — no new frame compute. A deep gap on an index
    nobody is trading has no displacement behind it."""

    REASON: ClassVar[str] = "ma_thin_turnover_buy"
    FAMILY: ClassVar[str] = "ma_cross"
    ACTIONS: ClassVar[tuple[str, ...]] = ("buy",)
    SUB_TYPES: ClassVar[tuple[str, ...]] = ("ma252_gap",)
    CONTEXT_COLS: ClassVar[tuple[str, ...]] = ("_na_thin_turnover",)

    def attach(self, frame: pd.DataFrame, ctx) -> None:
        if "amt_ratio" in set(safe_columns(frame)):
            ratio = frame["amt_ratio"]
            # NaN comparisons read False — rows without the ratio
            # (no amount or no MA row yet) never mark
            frame["_na_thin_turnover"] = ratio.notna() & (
                ratio < self.bar_ratio())
        else:
            # no turnover seam in this frame — no evidence, no claim
            frame["_na_thin_turnover"] = pd.Series(
                False, index=frame.index, dtype="bool")

    def bar_ratio(self) -> float:
        return float(cfg.NO_ACTION_THIN_TURNOVER_RATIO[self.FAMILY])

    def condition_params(self) -> dict:
        return {
            "turnover": "the day's trading_amount / its own 252d "
                        "turnover MA (analysis.mov_ave_trading_amt)",
            "cut": f"< {self.bar_ratio():.2f}",
            "evidence": "measured 2026-11-28 (the ma_cross family noise "
                        "study, production form): the marked cohort fails "
                        "the buy gate, within-cell separation, monotone "
                        "across the cut",
        }


__all__ = ["MaOrderlyBounceBuy", "MaQuietSell", "MaThinTurnoverBuy",
           "MaWhipsaw"]
