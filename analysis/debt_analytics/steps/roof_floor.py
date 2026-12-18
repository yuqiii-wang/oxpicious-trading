"""Roof/floor trendlines + level estimates + the short-term signal rule
step for analysis.debt_analytics.

The debt port of the MA-Spread roof/floor stack
(``analysis.mov_ave_spread`` — the ohlc anchor lines +
``roof_floor_estimate``): per ChinaBond yield series (the registry —
the treasury curve at EVERY bond tenor it publishes plus the 12 credit
curves at every published tenor, via the module-level
``build_yield_observation_frame``; 2026-12-01 user-directed — the UI's
tenor pick moved into the classification nav as the next-level filter,
so the registry derives its tenor ladder from the sources, never a
pinned list), the structural ROOF/FLOOR anchor lines per window
(``analysis.debt_roof_floor_lines``) and the quantitative roof/floor
LEVEL ESTIMATES per method (``analysis.debt_roof_floor_estimates``) —
the "Movements" card of the Short-Term Movements page (短期高低位).

2026-12-01 — the step ALSO owns the SHORT-TERM SIGNAL RULE substrate:
the former stand-alone ``analysis.debt_short_term_movements`` table
(the Series history card's py, removed 2026-12-01 — the roof/floor
stack covers the yield + its trailing envelope, user-directed "remove
Series history, delete py since Roof/Floor Trendlines have covered")
is folded into the lines rows as the RULE columns: the trailing-range
position (``range_pos_252`` — 0 = the year low, 1 = the year high), the
bp distance to each extreme, and the recent-high determination per RSI
window (``yrsi_30`` / ``yrsi_25`` / ``yrsi_6`` — Wilder RSI of the YIELD at
the debt-specific windows 30 primary / 25 secondary / 6 the fastest
(2026-12-02, user-directed "rsi 6 should also be present") — each with
its shifted trailing-row top-2% bar ``yrsi_bar_<w>`` and the state
``recent_high_<w>`` = the RSI at/above its bar). 2026-12-02 (user-directed
"debt signal should check from analysis debt data rather than ad-hoc
computation from somewhere else"): the lines also carry the DETERMINATION
LATTICE — per (window x tail) the shifted top / bottom rank bars
(``yrsi_bar_h{p}_<w>`` / ``yrsi_bar_l{p}_<w>``), the recently-high / low
states (``recent_high{p}_<w>`` / ``recent_low{p}_<w>``) and their 0→1
entry edges (``recent_high_ent{p}_<w>`` / ``recent_low_ent{p}_<w>``) —
the vocabulary the hedge_pairs debt rules READ from here instead of
recomputing the kernel. The rule columns are
PERIOD-INVARIANT (one value per series per session, repeated across the
six window rows exactly like ``yield_pct``).

2026-12-16 — the debt-window study
(temp_scripts/debt_stm_stats_study_2026-12-16.py, user-directed "study
ma spread stats audit such as rsi and trend etc, re-adjust the time such
as for debt ma20 can be more useful than ma5 for debt is less volatile,
study a few stats which can be also used in debt, self run to estimate
what periods or percentile to adjust"): the RSI windows gain the LONG
60 + 90 (the recent-high entries on credit >=1Y measure +13.3/+15.6 bp
above the carry baseline there — hit 73-75% — vs the equity grid's
+7.6-8.4; tail 5% the debt-optimal cut), and the rule panel gains the
MA TREND BLOCK: the yield's SMA at the debt-sized windows 20/60/120
(``yma_{w}``), its above/below state and cross edges, and the
DEBT-SIZED ALIGNMENT CHAIN y>ma20>ma60>ma120 — the 0..3 leg score
(``ma_align_score``, NULL until warm; 0 IS a meaningful score) and the
full-stack edges (``ma_stack_ent`` / ``ma_stack_exit`` — the studied
timing stat, the stack BREAK on credit >=1Y +24.1 bp hit 86% t 27.7
7/7y; ``ma_bear_stack_*`` the score-0 mirror, a definitional gauge).
The plain yield-vs-SMA trend STATE never beats buy&hold on the CGB legs
— the state columns are context, never a shipped rule.

=======================================================================
  FINANCIAL SEMANTICS
=======================================================================

A YIELD HAS NO INTRADAY RANGE — the kernel's price/high/low are all the
session's yield, so every anchor value, slope and estimate is a YIELD
level (%). The polarity mirrors the price reading: the ROOF is the
window's resistance on the YIELD (a yield pressing its roof = rates
stretched HIGH = the bond at its year-LOW price = the BUY-polarity side
of the debt axiom "high yield → buy"), the FLOOR the mirror.

POINT-IN-TIME — every row reads observations up to its own date only
(the strictly-causal window rule ``[max(0, i-w+1), i]`` in published
sessions; partial windows at a series' history start are legitimate
anchor levels — the lines rows start at a series' FIRST session, NOT at
the rule window's 252nd like the former movements table; the rule
columns are NULL until their windows warm up; the UI captions a partial
window's true length).

ANCHOR LINES (two-point half-split semantics, the mov_ave_spread
anchor rule): the window's 1st half extreme (ties → earliest) is the
1st anchor; the 2nd anchor is the extreme searched from ``gap``
sessions later (gap = ceil(0.2*w), a 20-session floor for w >= 60),
its VALUE being that session's yield; the line's slope runs through
both anchors (yield units per session) and ``change_since_last_*`` /
``days_since_last_*`` read against the side's LAST anchor (the 2nd
whenever present). NULL where a side's anchors do not determine a line.

ESTIMATE METHODS — the SHARED ``static.label_dim`` 'roof_floor_method'
registry (trendline 0 / donchian 1 / quantile 2 / channel 3 / boll 4 /
median 5 — the SAME codes analysis.mov_ave_spreads_roof_floor_estimates
stores; no new vocabulary). trendline = the anchor line extrapolated to
the row date; donchian = the window's max/min yield; quantile = the
rolling 90th/10th yield percentile; channel = the OLS fit on session
position at the row date ± 2 residual σ (≥ 3 obs); boll = SMA ± 2
population σ; median = the NaN-skipping consensus of the five.
``is_recently_breached`` = ALL of the last 5 sessions beyond the d-5
line (the kernel's ESTIMATE_BREACH_SPAN_DAYS). 2026-11-30 measured
(temp_scripts/debt_roof_floor_quality_study_2026-11-30.py): in the
2020-2026 falling-yield regime the single-method trendline
extrapolates a median 115 sessions past its 2nd anchor (363 at 1260d)
and its roof sits BELOW its own floor on ~31% of chart rows, while the
median consensus brackets the yield on ~95% — the UI defaults to the
median method; all six ship.

THE SHORT-TERM SIGNAL RULE (the recent-high determination, 2026-11-30,
user-directed "if debt yield is recently high should buy, otherwise
sell"; the studied winner,
temp_scripts/hp_debt_recent_state_study_2026-11-30.py): the WILDER RSI
of the YIELD LEVEL (the shared ``analysis.trends`` kernel — the
mov_rsi contract, ewm alpha=1/w, adjust=False, ignore_na=True, GPU-first
grouped ewm) at each config window (30 primary / 25 secondary — the
hedge_pairs HP_DEBT_RSI_WINDOWS, deliberately NOT the equity grid; 6
joined 2026-12-02, user-directed "rsi 6 should also be present"),
its own trailing-252-row 98th-percentile bar SHIFTED one row (min 120 —
the family's point-in-time bar convention, no look-ahead), and the
STATE ``recent_high_<w>`` = the RSI at/above its bar — the yield
stretched HIGH = the bond at its year-LOW price = BUY the bond;
otherwise SELL. The BUY entry is the state's 0→1 edge, the sell EXIT
the 1→0 edge — STORED since 2026-12-02 (the lattice's
``recent_high_ent{p}_<w>`` / ``recent_low_ent{p}_<w>`` columns; the
lattice spans both rank tails 2/5 and both sides, the mirror of the
hedge_pairs debt rules' determination vocabulary, which reads these
columns instead of recomputing the kernel). The range
legs ride the same rows: ``range_pos_252`` over the trailing-252
published observations (0 = the year low, 1 = the year high; NULL on a
degenerate flat window) and the bp distances to the extremes — the
curve rule's BUY zone reads ``range_pos_252`` >= 1/3 (the upper
two-thirds; the 2026-11-30 loosening study).

=======================================================================
  GPU / HOST BOUNDARY
=======================================================================

Layout per cudf-dtypes: the observation assembly is whole-frame pandas
on the proxy (``build_yield_observation_frame``), and so is the RULE
panel (grouped rolling / shift + the shared ``_wilder_rsi`` kernel —
the signals pipeline's zero-fallback bar; the bar's quantile pass the
accepted CPU-fallback convention, one signature). The anchor core is
the mov_ave_spread SANCTIONED host block
(``compute_group_anchors_all_windows`` — sparse-table argmax, one call
per series covering ALL windows); the per-group REAL frames carry their
identity columns AND the period-invariant rule columns host-side (one
``host_array`` unwrap per column, inside the boundary) and concatenate
ONCE via the REAL concat (the B-A3 batched pattern — no proxy/host
hybrid in between). The estimates ride the kernel's whole-frame passes
unchanged (grouped rolling GPU under cudf.pandas; the quantile pass the
accepted CPU-fallback convention; the trendline method its own
sanctioned host core; the median the host column-fold) — no new
fallback signatures beyond the quantile's. The melts are slice + rename
+ assign + concat; strings never enter the compute frame (the int16
``series_code`` stand-in joins the (curve, tenor) identity back at the
write boundary). Days-since columns carry NaN where a side has no
anchor → nullable ``Int64`` AT the melt boundary only. Yields are
bounded (~0-10% of scale), so the numeric columns cannot overflow their
NUMERIC ranges — no price-scale overflow guard (the mov_ave price
melt's guard is a price-units precaution).
"""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from _common.df_utils import (
    grouped_rolling_agg,
    grouped_rolling_quantile,
    grouped_shift,
    host_array,
    safe_columns,
    trailing_ordinal_rank,
)
from _common.lookback import MAX_LOOKBACK
from analysis.debt_analytics import config
from analysis.debt_analytics.data_definitions import (
    ROOF_FLOOR_ESTIMATES_OUT_COLUMNS,
    ROOF_FLOOR_LINES_OUT_COLUMNS,
    RSI_RANKS_OUT_COLUMNS,
)
from analysis.mov_ave_spread._common.ohlc_vector import (
    compute_group_anchors_all_windows,
)
from analysis.mov_ave_spread.roof_floor_estimate.compute import (
    compute_estimate_columns,
)
from analysis.mov_ave_spread.roof_floor_estimate.methods import (
    ESTIMATE_METHOD_CODE,
    ESTIMATE_METHOD_ORDER,
)
from analysis.trends.trend_state import _wilder_rsi

logger = logging.getLogger(__name__)

# The anchor frame's per-window VALUE/DATE/SLOPE columns, mapped to the
# lines table's LONG *_over_period schema (the kernel's wide names →
# the melt renames).
_LINE_RENAMES: dict[str, str] = {
    "high": "high_over_period",
    "high_date": "high_date_over_period",
    "low": "low_over_period",
    "low_date": "low_date_over_period",
    "high_2nd": "high_2nd_over_period",
    "high_2nd_date": "high_2nd_date_over_period",
    "low_2nd": "low_2nd_over_period",
    "low_2nd_date": "low_2nd_date_over_period",
    "high_line_slope": "high_line_slope_over_period",
    "low_line_slope": "low_line_slope_over_period",
    "change_since_last_high": "change_since_last_high",
    "days_since_last_high": "days_since_last_high",
    "change_since_last_low": "change_since_last_low",
    "days_since_last_low": "days_since_last_low",
}


def build_yield_observation_frame(
    cfg: config.DebtAnalyticsConfig,
    curve: pd.DataFrame, credit: pd.DataFrame,
) -> tuple[pd.DataFrame, list[tuple[str, int]]]:
    """The full-history yield observation frame [series_code, date,
    value] + its host-side (curve, tenor) key list — the SHARED series
    registry of the roof/floor step AND its short-term signal rule
    columns (the yield-streaks assembly: series_code is the SMALL int16
    stand-in for the (curve, tenor) string pair — strings never ride
    the compute frame; they join back at the write boundary)."""
    keys: list[tuple[str, int]] = []
    parts: list[pd.DataFrame] = []

    def _add(key: tuple[str, int], obs: pd.DataFrame) -> None:
        """Register one series' observations under its int16 code."""
        code = len(keys)
        keys.append(key)
        v = obs.dropna(subset=["value"])
        if v.empty:
            return
        v = v.sort_values("date").reset_index(drop=True)
        v["series_code"] = np.int16(code)
        parts.append(v[["series_code", "date", "value"]])

    for col, tenor_code in cfg.roof_floor_treasury_legs:
        _add((cfg.roof_floor_curve, int(tenor_code)),
             curve[["date", col]].rename(columns={col: "value"}))

    if not credit.empty and "yield_pct" in safe_columns(credit):
        for (curve_key, tenor), grp in credit.groupby(
                ["curve", "tenor"], sort=False):
            _add((str(curve_key), int(tenor)),
                 grp[["date", "yield_pct"]]
                 .rename(columns={"yield_pct": "value"}))

    if not parts:
        return pd.DataFrame(
            columns=["series_code", "date", "value"]), keys
    obs = pd.concat(parts, ignore_index=True)
    return obs.sort_values(
        ["series_code", "date"]).reset_index(drop=True), keys


class RoofFloorStep:
    """The yield series' roof/floor anchor lines + level estimates + the
    short-term signal rule columns (all riding the same registry).

    ``curve`` / ``credit`` — the treasury wide frame [date, cb_1y ..
    cb_30y] (the config's tenor columns,
    ``DebtSources.fetch_treasury_curve``) and the credit curves' long
    frame [curve, date, tenor, yield_pct]
    (``DebtSources.fetch_credit_curves``). Both are FULL-history frames.
    ``build()`` returns ``(lines, estimates)`` — two frames in their
    OUT_COLUMNS order (both empty when no source rows exist); the lines
    frame carries the period-invariant RULE columns on every window
    row."""

    def __init__(self, cfg: config.DebtAnalyticsConfig,
                 curve: pd.DataFrame, credit: pd.DataFrame) -> None:
        self.cfg = cfg
        self.curve = curve
        self.credit = credit

    def build(self) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        """Compute all three panels over the shared registry (empty
        frames in the tables' column order when no source rows exist):
        the anchor lines, the level estimates, and the yield-RSI history
        ranks (``analysis.debt_rsi_ranks`` — the RSI panel's ordinal
        history ranks, the mov_ave_rsi_ranks semantics on the yield
        series)."""
        obs, keys = build_yield_observation_frame(
            self.cfg, self.curve, self.credit)
        if obs.empty:
            return (pd.DataFrame(columns=ROOF_FLOOR_LINES_OUT_COLUMNS),
                    pd.DataFrame(columns=ROOF_FLOOR_ESTIMATES_OUT_COLUMNS),
                    pd.DataFrame(columns=RSI_RANKS_OUT_COLUMNS))
        # The kernel's stand-in frame: [sec_type, code, date, price,
        # high, low] with high = low = price (a yield has no intraday
        # range) and the int16 series stand-in as code. obs is already
        # sorted [series_code, date]; sec_type is a constant group key.
        df = obs.rename(columns={"series_code": "code", "value": "price"})
        df["sec_type"] = np.int16(0)
        df["high"] = df["price"]
        df["low"] = df["price"]
        # The rule columns first — the per-group line panels read them
        # off the same stand-in frame (the estimates kernel then adds
        # its own wide columns; both slice explicitly, never positionally).
        df = self._rule_panel(df)
        rsi_ranks = self._rsi_ranks_panel(df, keys)
        return (self._lines_panel(df, keys),
                self._estimates_panel(df, keys),
                rsi_ranks)

    # -- the short-term signal rule panel -----------------------------------

    def rule_columns(self) -> list[str]:
        """The rule's output column names in table order: the range legs
        + one (RSI, bar, state) triple per config RSI window (the UI
        overlay's contract — the primary top-2% bar's high side) + the
        DETERMINATION LATTICE per (window x tail): the shifted top /
        bottom rank bars, the recently-high / low states and their
        entry edges — the vocabulary the hedge_pairs debt rules read
        from this table (2026-12-02, user-directed "debt signal should
        check from analysis debt data rather than ad-hoc computation
        from somewhere else") — plus the MA TREND block (2026-12-16,
        CURVE_RULE_MA_WINDOWS): the yield's SMA per window, its
        above/below state and cross edges, and the debt-sized alignment
        chain's score + full-stack edges."""
        cols = ["range_pos_252", "dist_high_252_bp", "dist_low_252_bp"]
        for w in self.cfg.curve_rule_rsi_windows:
            cols += [f"yrsi_{w}", f"yrsi_bar_{w}", f"recent_high_{w}"]
            for p in self.cfg.curve_rule_rsi_tails:
                cols += [
                    f"yrsi_bar_h{p}_{w}", f"yrsi_bar_l{p}_{w}",
                    f"recent_high{p}_{w}", f"recent_low{p}_{w}",
                    f"recent_high_ent{p}_{w}", f"recent_low_ent{p}_{w}",
                ]
        for w in self.cfg.curve_rule_ma_windows:
            cols += [
                f"yma_{w}", f"yma_state_{w}",
                f"yma_cross_up_{w}", f"yma_cross_dn_{w}",
            ]
        cols += [
            "ma_align_score",
            "ma_stack_ent", "ma_stack_exit",
            "ma_bear_stack_ent", "ma_bear_stack_exit",
        ]
        return cols

    def _rule_panel(self, df: pd.DataFrame) -> pd.DataFrame:
        """Compute the period-invariant RULE columns on the stand-in
        frame and return it (one value per series per session; the
        per-group line panel carries them onto every window row — the
        whole-frame compute, the former movements panel's rule section
        verbatim): the trailing-range position + bp distances over the
        config's range window of published observations, then per RSI
        window the Wilder RSI of the YIELD and the DETERMINATION
        LATTICE — per (window x tail) the shifted top / bottom rank
        bars, the recently-high / low states and their 0->1 entry edges
        (see the module docstring — BUY the bond while the recent-high
        state reads 1; the entries are the anchor-signal classes the
        debt rules read) — plus the legacy per-window triple (the
        primary top-2% bar's high side, the UI overlay's contract) —
        plus the MA TREND block (2026-12-16): the yield's SMA per
        CURVE_RULE_MA_WINDOWS window with its above/below state and
        cross edges, and the debt-sized alignment chain's 0..3 score +
        full-stack entry/exit edges (the 2026-12-16 debt-window study's
        measured timing stat).
        Rows before a window's warm-up carry NULL / 0 (the stored
        contract: a NaN bar keeps the state off; the alignment score
        is the one NULL-not-0 column — 0 is a meaningful score)."""
        win = self.cfg.curve_rule_range_window

        # ---- Trailing-range legs over the last `win` published
        # observations (incl. today); NaN until the window is full.
        df["_roll_high"] = grouped_rolling_agg(
            df, "code", "price", window=win, min_periods=win, agg="max")
        df["_roll_low"] = grouped_rolling_agg(
            df, "code", "price", window=win, min_periods=win, agg="min")
        span = df["_roll_high"] - df["_roll_low"]
        # 0 = the trailing-year LOW, 1 = the trailing-year HIGH; a
        # degenerate flat window (span 0) carries no position — NULL.
        df["range_pos_252"] = np.where(
            span > 0,
            (df["price"] - df["_roll_low"]) / span.where(span > 0),
            np.nan,
        )
        df["dist_high_252_bp"] = (df["_roll_high"] - df["price"]) * 100.0
        df["dist_low_252_bp"] = (df["price"] - df["_roll_low"]) * 100.0

        # ---- Per RSI window: the kernel expects the code/price key pair
        # (already the stand-in frame's names — the int code IS the group
        # key); the bars ride the shared grouped_rolling_quantile (CPU
        # fallback — the accepted convention, one signature) SHIFTED one
        # row (point-in-time, no look-ahead) — top AND bottom per tail.
        rank_win = self.cfg.curve_rule_rsi_rank_window
        rank_min = self.cfg.curve_rule_rsi_rank_min
        tails = self.cfg.curve_rule_rsi_tails
        primary_tail = self.cfg.curve_rule_rsi_tail_pct
        for w in self.cfg.curve_rule_rsi_windows:
            rsi = f"yrsi_{w}"
            df[rsi] = _wilder_rsi(df, w)
            df = df.drop(columns=["_trend_delta"])
            for p in tails:
                bar_h_raw = f"_bar_h_raw{p}_{w}"
                bar_l_raw = f"_bar_l_raw{p}_{w}"
                bar_h = f"yrsi_bar_h{p}_{w}"
                bar_l = f"yrsi_bar_l{p}_{w}"
                df = df.assign(**{
                    bar_h_raw: grouped_rolling_quantile(
                        df, "code", rsi, rank_win, rank_min,
                        1.0 - p / 100.0),
                    bar_l_raw: grouped_rolling_quantile(
                        df, "code", rsi, rank_win, rank_min,
                        p / 100.0),
                })
                df[[bar_h, bar_l]] = grouped_shift(
                    df, "code", [bar_h_raw, bar_l_raw],
                    out_names=[bar_h, bar_l], periods=1,
                )[[bar_h, bar_l]]
                # The states both sides; NaN bars (the warm-up) keep
                # the states off (0).
                known = df[bar_h].notna() & df[bar_l].notna()
                high = (df[rsi] >= df[bar_h]).fillna(False)
                low = (df[rsi] <= df[bar_l]).fillna(False)
                high_col = f"recent_high{p}_{w}"
                low_col = f"recent_low{p}_{w}"
                df[high_col] = known.astype("int64") * high.astype("int64")
                df[low_col] = known.astype("int64") * low.astype("int64")
                # The ENTRY edges — the states' 0->1 transitions (the
                # prior stored state off, or the warm-up before it).
                # The shift's temp columns ride the assign() copy — the
                # compute frame never carries them.
                known_i = known.astype("int64")
                for state_col, ent_col in (
                        (high_col, f"recent_high_ent{p}_{w}"),
                        (low_col, f"recent_low_ent{p}_{w}")):
                    prev = grouped_shift(
                        df.assign(**{f"_ps{p}_{w}": df[state_col]}),
                        "code", [f"_ps{p}_{w}"],
                        out_names=[f"_pp{p}_{w}"], periods=1,
                    )[f"_pp{p}_{w}"]
                    ent = (df[state_col] == 1) & (prev.fillna(0) == 0)
                    df[ent_col] = known_i * ent.astype("int64")
            # The LEGACY triple — the primary tail's high side (the UI
            # overlay's contract; aliases of the lattice's columns).
            df[f"yrsi_bar_{w}"] = df[f"yrsi_bar_h{primary_tail}_{w}"]
            df[f"recent_high_{w}"] = df[f"recent_high{primary_tail}_{w}"]

        # ---- MA TREND block (2026-12-16, the debt-window study): per
        # window the yield's SMA (min_periods = the window), the
        # above/below STATE (1 = the yield AT/ABOVE its SMA — the
        # rising-yield arrangement; 0 = below — the yield downtrend the
        # bond rides), the cross EDGES both sides (the prior session
        # on the other side), then the DEBT-SIZED ALIGNMENT CHAIN
        # y>ma20>ma60>ma120 (the study's winning chain): score = the
        # positive legs 0..3, NULL before every leg's window warms up
        # (0 is a MEANINGFUL score — the full bear-yield arrangement —
        # so unknown must stay NULL, unlike the 0-off states), and the
        # full-stack edges — ma_stack_ent/exit = the score's entry
        # into / exit from 3 (the studied timing stat: the stack BREAK
        # on credit >=1Y +24.1 bp hit 86% 7/7y), ma_bear_stack_*/exit
        # = the score-0 mirror (the full falling-yield arrangement —
        # the bond bull's own stack; a definitional gauge, unmeasured).
        ma_cols = {}
        for w in self.cfg.curve_rule_ma_windows:
            ma_col = f"yma_{w}"
            df[ma_col] = grouped_rolling_agg(
                df, "code", "price", window=w, min_periods=w, agg="mean")
            prev_y = grouped_shift(
                df.assign(**{"_py": df["price"]}),
                "code", ["_py"], out_names=["_pyo"], periods=1,
            )["_pyo"]
            prev_ma = grouped_shift(
                df.assign(**{f"_pm{w}": df[ma_col]}),
                "code", [f"_pm{w}"], out_names=[f"_pmo{w}"], periods=1,
            )[f"_pmo{w}"]
            known = df[ma_col].notna() & prev_ma.notna() & prev_y.notna()
            above = (df["price"] >= df[ma_col]).fillna(False)
            ma_cols[f"yma_state_{w}"] = (
                known.astype("int64") * above.astype("int64"))
            up = known & (df["price"] > df[ma_col]).fillna(False) \
                & (prev_y <= prev_ma).fillna(False)
            dn = known & (df["price"] < df[ma_col]).fillna(False) \
                & (prev_y >= prev_ma).fillna(False)
            ki = known.astype("int64")
            ma_cols[f"yma_cross_up_{w}"] = ki * up.astype("int64")
            ma_cols[f"yma_cross_dn_{w}"] = ki * dn.astype("int64")
        w1, w2, w3 = self.cfg.curve_rule_ma_windows[:3]
        legs_known = (df[f"yma_{w1}"].notna() & df[f"yma_{w2}"].notna()
                      & df[f"yma_{w3}"].notna())
        score = (
            (df["price"] > df[f"yma_{w1}"]).fillna(False).astype("int64")
            + (df[f"yma_{w1}"] > df[f"yma_{w2}"]).fillna(False).astype("int64")
            + (df[f"yma_{w2}"] > df[f"yma_{w3}"]).fillna(False).astype("int64")
        )
        ma_cols["ma_align_score"] = score.where(legs_known, np.nan)
        prev_score = grouped_shift(
            df.assign(**{"_psc": ma_cols["ma_align_score"]}),
            "code", ["_psc"], out_names=["_psco"], periods=1,
        )["_psco"]
        known_s = legs_known & prev_score.notna()
        ki_s = known_s.astype("int64")
        ma_cols["ma_stack_ent"] = ki_s * (
            (known_s & (score == 3) & (prev_score < 3).fillna(False))
            .astype("int64"))
        ma_cols["ma_stack_exit"] = ki_s * (
            (known_s & (score < 3) & (prev_score == 3))
            .astype("int64"))
        ma_cols["ma_bear_stack_ent"] = ki_s * (
            (known_s & (score == 0) & (prev_score > 0).fillna(False))
            .astype("int64"))
        ma_cols["ma_bear_stack_exit"] = ki_s * (
            (known_s & (score > 0) & (prev_score == 0))
            .astype("int64"))
        for col, values in ma_cols.items():
            df[col] = values
        df.drop(columns=["_roll_high", "_roll_low"], inplace=True)
        return df

    # -- the yield-RSI history ranks panel ------------------------------------

    def _rsi_ranks_panel(self, df: pd.DataFrame,
                         keys: list[tuple[str, int]]) -> pd.DataFrame:
        """The yield-RSI HISTORY RANKS frame (analysis.debt_rsi_ranks):
        per series per session, the ordinal rank of each config RSI
        window's yield-RSI within the series' own TRAILING 1260-row (5y
        lookback cap, 2026-12-15; was the full non-null history) window
        ending at it — rank 1 = highest, N = lowest, earlier session
        breaks ties, dense 1..N (the analysis.mov_ave_rsi_ranks
        semantics on the yield registry; the UI's top/bottom pct split
        cuts at ceil(pct/2 * MAX(rank)) per window).

        HOST-NUMPY BOUNDARY: the sliding ordinal rank has no cuDF
        form — ``_common.df_utils.trailing_ordinal_rank`` over the
        (code, date)-sorted frame (the rsi_ranks step's helper; the
        probe brute-force-verified it). Ranks stay float64 in the
        compute frame (NaN = unranked); the integer/NULL split happens
        at the write boundary via the emit frame below (host-pure
        object arrays)."""
        real_pd = getattr(pd, "_fsproxy_slow", pd)
        rsi_cols = [f"yrsi_{w}" for w in self.cfg.curve_rule_rsi_windows]
        base = df[["code", "date", *rsi_cols]].copy()
        base = base.sort_values(["code", "date"]).reset_index(drop=True)
        codes = host_array(base["code"].astype(str))
        starts = np.flatnonzero(np.r_[True, codes[1:] != codes[:-1]])
        rank_cols: list[str] = []
        for w, rsi in zip(self.cfg.curve_rule_rsi_windows, rsi_cols):
            out_col = f"rank_yrsi_{w}"
            rank_cols.append(out_col)
            values = host_array(
                base[rsi].to_numpy(dtype="float64", na_value=np.nan))
            base[out_col] = trailing_ordinal_rank(
                values, starts, MAX_LOOKBACK.rows)

        # ---- emit boundary: identity join + COPY-safe object columns --
        # Both `base` and `lookup` use the proxied pd.DataFrame ctor (no
        # REAL/proxied merge mismatch), then unwrap once into the REAL
        # emit frame with Python int / None for COPY safety.
        lookup = pd.DataFrame({
            "code": np.arange(len(keys), dtype=np.int16),
            "curve": [k[0] for k in keys],
            "tenor": np.asarray([k[1] for k in keys], dtype=np.int16),
        })
        out = base[["code", "date", *rank_cols]].merge(
            lookup, on="code", how="inner")
        out = out.sort_values(
            ["curve", "tenor", "date"]).reset_index(drop=True)
        emit: dict[str, np.ndarray] = {
            "curve": host_array(out["curve"].to_numpy()),
            "tenor": host_array(out["tenor"].to_numpy()),
            "date": host_array(out["date"].to_numpy()),
        }
        for col in rank_cols:
            arr = host_array(
                out[col].to_numpy(dtype="float64", na_value=np.nan))
            obj = np.empty(arr.size, dtype=object)
            valid = np.isfinite(arr)
            obj[valid] = arr[valid].astype("int64")
            obj[~valid] = None
            emit[col] = obj
        return real_pd.DataFrame(emit, columns=RSI_RANKS_OUT_COLUMNS)

    # -- the anchor lines panel ---------------------------------------------

    def _lines_panel(self, df: pd.DataFrame,
                     keys: list[tuple[str, int]]) -> pd.DataFrame:
        """The LONG anchor-lines frame: one row per (curve, tenor, date,
        period) with the window's anchor values/dates/slopes and the
        since-last-anchor move. The per-group anchor core is the
        sanctioned host block; identity columns join host-side and the
        melt runs on the merged REAL frame."""
        windows = self.cfg.roof_floor_windows
        rule_cols = self.rule_columns()
        real_concat = getattr(pd.concat, "_fsproxy_slow", pd.concat)
        per_group: list[pd.DataFrame] = []
        for key, g in df.groupby(["sec_type", "code"], sort=False):
            anchors = compute_group_anchors_all_windows(
                g[["date", "price", "high", "low"]], windows)
            # The anchors frame is REAL and indexed like g — attach the
            # group's stand-in code + the date/yield columns as host
            # arrays (one unwrap per column, inside the boundary); the
            # period-INVARIANT rule columns ride along the same way
            # (one value per session, repeated onto every window row —
            # exactly like yield_pct).
            anchors.insert(0, "series_code", np.int16(key[1]))
            anchors["date"] = host_array(g["date"].to_numpy())
            anchors["yield_pct"] = host_array(g["price"].to_numpy())
            for col in rule_cols:
                anchors[col] = host_array(g[col].to_numpy())
            per_group.append(anchors)
        merged = real_concat(per_group, ignore_index=True)

        # ---- the wide → LONG melt: one slice + rename per window ----
        parts: list[pd.DataFrame] = []
        for w in windows:
            ren = {f"{src}_{w}d": dst for src, dst in _LINE_RENAMES.items()}
            part = merged[
                ["series_code", "date", "yield_pct", *rule_cols, *ren]]
            parts.append(part.rename(columns=ren).assign(period=w))
        long = real_concat(parts, ignore_index=True)
        return self._finish(long, keys, estimates=False, float_round=4,
                            slope_round=6)

    # -- the level-estimates panel -------------------------------------------

    def _estimates_panel(self, df: pd.DataFrame,
                         keys: list[tuple[str, int]]) -> pd.DataFrame:
        """The LONG estimates frame: one row per (curve, tenor, date,
        period, method) — the kernel's whole-frame wide passes melted at
        the boundary (the kernel mutates ``df`` in place, adding its
        wide columns)."""
        windows = self.cfg.roof_floor_windows
        wide = compute_estimate_columns(df)
        parts: list[pd.DataFrame] = []
        for w in windows:
            for m in ESTIMATE_METHOD_ORDER:
                part = wide[["code", "date", "today_close",
                             f"roof_{m}_{w}d", f"floor_{m}_{w}d",
                             f"breached_{m}_{w}d"]].rename(columns={
                    # the stand-in rides as `code` on the kernel frame;
                    # the shared finish merges on `series_code`
                    "code": "series_code",
                    "today_close": "yield_pct",
                    f"roof_{m}_{w}d": "roof_estimate",
                    f"floor_{m}_{w}d": "floor_estimate",
                    f"breached_{m}_{w}d": "is_recently_breached",
                })
                parts.append(part.assign(
                    period=w, method=np.int16(ESTIMATE_METHOD_CODE[m])))
        long = pd.concat(parts, ignore_index=True)
        long["is_recently_breached"] = (
            long["is_recently_breached"].astype(bool))
        return self._finish(long, keys, estimates=True, float_round=4,
                            slope_round=None)

    # -- the write-boundary assembly ------------------------------------------

    def _finish(self, long: pd.DataFrame, keys: list[tuple[str, int]],
                *, estimates: bool, float_round: int,
                slope_round: int | None) -> pd.DataFrame:
        """Join the (curve, tenor) identity back, round to the tables'
        storage precision, cast the nullable day counts at the boundary,
        and emit the OUT_COLUMNS order. The lookup frame is built with
        the ctor class `long` carries — REAL for the host-concatenated
        lines panel, proxied for the GPU-concatenated estimates panel
        (mixing them is the REAL/proxied merge TypeError class)."""
        data = {
            "series_code": np.arange(len(keys), dtype=np.int16),
            "curve": [k[0] for k in keys],
            "tenor": np.asarray([k[1] for k in keys], dtype=np.int16),
        }
        if estimates:
            lookup = pd.DataFrame(data)
        else:
            lookup = getattr(pd.DataFrame, "_fsproxy_slow", pd.DataFrame)(data)
        out = long.merge(lookup, on="series_code", how="inner")
        out = out.sort_values(
            ["curve", "tenor", "date", "period"]).reset_index(drop=True)
        # Host-pure membership (the cudf-dtypes `c in df.columns` rule).
        names = set(safe_columns(out))
        out["yield_pct"] = out["yield_pct"].round(float_round)
        levels = ("high_over_period", "low_over_period",
                  "high_2nd_over_period", "low_2nd_over_period",
                  "roof_estimate", "floor_estimate")
        for col in levels:
            if col in names:
                out[col] = out[col].round(float_round)
        slopes = ("high_line_slope_over_period", "low_line_slope_over_period",
                  "change_since_last_high", "change_since_last_low")
        for col in slopes:
            if col in names:
                out[col] = out[col].round(slope_round or float_round)
        for col in ("days_since_last_high", "days_since_last_low"):
            if col in names:
                # Nullable ints AT the emit boundary only (cudf-dtypes).
                out[col] = out[col].astype("Int64")
        # The rule columns (lines panel only): NUMERIC(8,4) levels and
        # NUMERIC(10,2) bp distances; the 0/1 states stay plain int64.
        if not estimates:
            for col in ("range_pos_252", "dist_high_252_bp",
                        "dist_low_252_bp"):
                if col in names:
                    out[col] = out[col].round(
                        2 if col.endswith("_bp") else float_round)
            for col in names:
                if col.startswith("yrsi_"):
                    out[col] = out[col].round(float_round)
                elif col.startswith("yma_") and col[4:].isdigit():
                    # The SMA levels only — the state / cross columns
                    # are 0/1 ints and stay untouched.
                    out[col] = out[col].round(float_round)
        cols = (ROOF_FLOOR_ESTIMATES_OUT_COLUMNS if estimates
                else ROOF_FLOOR_LINES_OUT_COLUMNS)
        return out[cols]
