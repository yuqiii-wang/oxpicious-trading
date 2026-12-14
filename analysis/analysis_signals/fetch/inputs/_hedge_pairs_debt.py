"""The hedge_pairs family's DEBT-mode input fetcher (analysis.
analysis_signals.fetch.inputs._hedge_pairs_debt) — the second pair
universe inside the family's run (2026-11-29, user-directed "in Hedge
Pairs signals, set up a new mode debt, in which yield curve and index
curve and broadmarket curve three curves are present", the universe then
fixed by "only study about broad market index such as 沪深300"; the yield
side widened the same day by "besides treasury, there are other types
of debt, study them").

THE TWO LEGS of a debt pair '<index>~<curve>_<tenor>' (the rule carries
the pair's OWN two legs since the 2026-11-29 two-leg refactor,
user-directed "refactor the rule that there should be two legs" — the
broad-market curve left the trigger and the witnesses; it stays in the
INDUSTRY trio's rule):

  leg A  the INDEX curve — a broad-market FLAGSHIP index's daily close
         (stats.sec_index_tags.industry_id = 'benchmark_broadmarket':
         上证指数 / 上证50 / 沪深300 / 科创50 …) that carries an earnings
         yield source (analysis.pe rows) — the premium's equity leg. A
         flagship without a PE source (深证成指 — SZSE-published, csindex
         serves no PE for it) drops out of the universe and rejoins
         automatically once one lands (the universe view is data-driven).
  leg B  the YIELD curve — one of config HP_DEBT_YIELD_LEGS: the ChinaBond
         TREASURY curve (stats.debt_treasury) at 1Y / 5Y / 10Y / 30Y, or
         a CREDIT curve (stats.debt_credit_curve — 中短期票据 / 城投债 /
         二级资本债 / 同业存单, one flagship grade per family) at its
         tenor. Every equity leg pairs with EVERY yield leg. The LEVEL is
         the curve (the page plots it, the events witness it); for the
         pair's RETURN math the fetch maps it into a CONSTANT-DURATION
         total-return image: r_t = y_{t-1}/252 − D_mod(t)·Δy_t, the par
         -bond modified duration at the LEG'S OWN tenor, px = 100·exp(cumsum
         (log1p(r))). Why not a published treasury index: the repo's 中证
         10年国债 (H11077) regresses on Δy with duration β 4.8 and R² 0.60
         (2026-11-29 study, temp_scripts/hp_debt_erp_study_2026-11-29.py
         section A) — a lossy image of the curve the mode is defined on.
         The leg's TREND gauge is NOT an oscillator on that image: it is
         the YIELD LEVEL's own z-score against its trailing 20-row mean
         (attach_yield_trend — config HP_DEBT_YIELD_TREND_WINDOW / the
         study on config HP_DEBT_YIELD_RALLY_ZS).

WHAT THE YIELD LEG BRINGS (the study, temp_scripts/
hp_debt_curves_study_2026-11-29.py — all 40 curve x tenor candidates as
the wash's leg over the 4 flagships): the grades inside a credit family
are indistinguishable; the TENOR / TYPE is what differs. The 1Y / NCD
legs are LIQUIDITY gauges (same-day corr(index return, Δy) ≈ 0.0…0.10,
image vol 0.4% — no duration to speak of); the 5Y+ legs are the duration
see-saw (+0.15…+0.22; the credit curves track the 5Y treasury). The
trend gauge reads on every leg (σ units — one scale), so a rally bar
means the same on a 1Y leg and a 30Y one.

Every debt event also carries the day's EQUITY-BOND PREMIUM reading of
its index as context (analysis.debt_equity_premium: erp, its rolling
3-year z, the expanding percentile — the premium keeps ITS OWN risk-free
leg, the 10Y treasury, whatever yield leg the pair rides) — composed
from the debt analytics table, never re-derived here.

THE YIELD LEVEL + THE SEE-SAW (2026-11-30, the yield-level refactor —
user-directed "if approach to all year low, should consider sell … on
low yield consider sell, high yield consider buy"; the study temp_scripts/
hp_debt_level_seesaw_study_2026-11-30.py):

  attach_yield_level   per (code, date) on each curve's OWN calendar —
    ``dlo`` / ``dhi``: the yield's distance in bp ABOVE its trailing
    HP_DEBT_LEVEL_WINDOW-row low / BELOW its high ("the year" = the
    Yield Streaks card's period-252 window); ``blo`` / ``bhi``: the
    POINT-IN-TIME band — the pct / (100 − pct) percentiles of the
    trailing window SHIFTED one row (the card's band without its
    within-month look-ahead); ``hi_streak``: the yield above the band
    high; ``hi_run`` / ``hi_turn``: the run of consecutive rows above
    the band high ending at the PRIOR row, and the TURN — the first row
    back inside after >= HP_DEBT_HIGH_STREAK_MIN_RUN of them.
  attach_pair_seesaw   per (pair code, date) on the PAIR frame — the
    Stock-Bond See-Saw card's gauge: the rolling corr of the index's
    daily return with the yield leg's change (bp) over the trailing
    HP_DEBT_SEESAW_WINDOW pair rows (>= half a window of pairs), from
    running sums (cuDF lacks rolling().corr()).

cudf layout: the fetches are plain SQL-view reads; each yield leg's
price image is ONE host-numpy boundary (the ~1.7k-row curve calendar
unwrapped once, the par-bond duration sum + the cumulative return in
numpy, materialized through the REAL DataFrame ctor with the DB-read
date convention) — tiny series with no grouped structure to keep on the
GPU. The trend and level gauges are whole-frame grouped rolling ops on
the ~24k-row curve frame (cudf-native; the band's two quantiles ride the
shared grouped_rolling_quantile — the accepted CPU convention); the
see-saw is whole-frame grouped rolling sums on the debt chunk. The
frames hand over to the family's existing pair machinery unchanged
(build_pair_chunk / _attach_pair_value / _attach_trio_columns — every
step per-pair or per-(pair, date))."""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd
from pydantic import BaseModel

from _common.build_commons import rec_cols
from _common.df_utils import (corr_from_running_sums, epoch_col_to_dt64,
                              grouped_rolling_agg, grouped_rolling_quantile,
                              grouped_shift, host_array)
from _common.labels import (BOND_TENOR_CODE, BOND_TENOR_STD_MAX_CODE,
                            CREDIT_CURVE_CODE, SEC_TYPE_CODE)
from _common.sql_views import frag, render_sql_view

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.fetch.inputs import _hedge_pairs as hp

logger = logging.getLogger(__name__)

_VIEW_ROOT = "analysis/analysis_signals/fetch/inputs/_hedge_pairs/"
INDEX_STATS_TABLE = hp.INDEX_STATS_TABLE
attach_component_rsi = hp._attach_component_rsi
TREASURY_CURVE = cfg.HP_DEBT_CURVE

# the equity-bond premium context columns a debt pair frame carries
ERP_CONTEXT_COLUMNS: tuple[str, ...] = ("erp", "erp_z", "erp_pct")


def yield_z_token(z: float) -> str:
    """A yield rally bar's column-name token — 2.0 → '2p0', 1.5 → '1p5',
    0.5 → '0p5' (the bar_def carries the float itself)."""
    return f"{z:.1f}".replace(".", "p")


def yield_trend_columns() -> tuple[str, ...]:
    """The yield leg's TREND columns on the debt frames: the z-score
    (``yz``) + the rally / selloff breach bools per bar (``yr_{tok}`` /
    ``ys_{tok}``); on a PAIR frame each carries the ``_b`` suffix."""
    toks = [yield_z_token(z) for z in cfg.HP_DEBT_YIELD_RALLY_ZS]
    return ("yz", *(f"yr_{t}" for t in toks), *(f"ys_{t}" for t in toks))


def attach_yield_trend(curve: pd.DataFrame) -> pd.DataFrame:
    """The yield legs' TREND gauges per (code, date), on each curve's OWN
    calendar: ``yz`` = (yld − MA_N) / σ_N over the trailing
    HP_DEBT_YIELD_TREND_WINDOW rows (ddof 0 — the study's definition) —
    the level's standardized extension below / above its own mean. A
    bond RALLY = yields FALLING = a NEGATIVE z. NaN until the window is
    full and where the window's σ is 0 (a pinned yield). The breach bools
    per rally bar z (pure bool — a NaN-gauged row reads False):
    ``yr_{tok}`` = the RALLY (yz <= −z), ``ys_{tok}`` = the SELLOFF
    (yz >= +z — the measured asymmetry check reads that side). Whole-
    frame grouped rolling ops; no look-ahead — the window ends at the
    row (a standardized distance, not a shifted percentile bar)."""
    keys = ["code"]
    w = cfg.HP_DEBT_YIELD_TREND_WINDOW
    out = curve.copy()
    ma = grouped_rolling_agg(out, keys, "yld", w, min_periods=w, agg="mean")
    sd = grouped_rolling_agg(out, keys, "yld", w, min_periods=w, agg="std",
                             ddof=0)
    out["yz"] = (out["yld"] - ma) / sd.where(sd > 0.0)
    for z in cfg.HP_DEBT_YIELD_RALLY_ZS:
        tok = yield_z_token(z)
        out[f"yr_{tok}"] = (out["yz"] <= -z).fillna(False)
        out[f"ys_{tok}"] = (out["yz"] >= z).fillna(False)
    return out


def level_columns() -> tuple[str, ...]:
    """The yield legs' LEVEL columns on the curve / debt frames: the
    distances from the trailing-year low / high (``dlo`` / ``dhi``, bp),
    the yield's position in that range (``pos``, 0 = the low, 1 = the
    high — the bond's SELL zone reads it), the point-in-time band legs
    (``blo`` / ``bhi``), the HIGH-streak state and its turn
    (``hi_streak`` / ``hi_run`` / ``hi_turn``); on a PAIR frame each
    carries the ``_b`` suffix."""
    return ("dlo", "dhi", "pos", "blo", "bhi", "hi_streak", "hi_run",
            "hi_turn")


def attach_yield_level(curve: pd.DataFrame) -> pd.DataFrame:
    """The yield legs' LEVEL gauges per (code, date), on each curve's
    OWN calendar. "The year" is the trailing HP_DEBT_LEVEL_WINDOW rows
    (the Yield Streaks card's period-252 window):

    ``dlo`` = (yld − min)·100 — bp ABOVE the trailing-year low (0 = a new
    year low; the bond at its all-year HIGH — the level-veto gauge);
    ``dhi`` = (max − yld)·100 — bp BELOW the trailing-year high.
    ``pos`` = (yld − min) / (max − min) — the yield's position in its
    trailing-year range (0 = the low, 1 = the high; NaN in a flat
    window): the bond's SELL-stance zone reads it (config
    HP_DEBT_BOND_SELL_POS).
    ``blo`` / ``bhi`` — the POINT-IN-TIME band: the pct / (100 − pct)
    percentiles of the trailing window SHIFTED one row (the family's
    bar convention — no look-ahead; the card's own band anchors each
    month at its LAST observation, a within-month look-ahead fine for an
    analysis card and unusable for a signal). ``hi_streak`` = the yield
    above the band high; ``hi_run`` = the run of consecutive streak rows
    ending at the PRIOR row (a rolling sum of the lagged streak flag —
    NaN inside the run's warm-up); ``hi_turn`` = the TURN: the first row
    back inside the band after >= HP_DEBT_HIGH_STREAK_MIN_RUN rows above
    it (pure bool). Whole-frame grouped rolling ops."""
    keys = ["code"]
    w = cfg.HP_DEBT_LEVEL_WINDOW
    q = cfg.HP_DEBT_LEVEL_BAND_PCT / 100.0
    run = cfg.HP_DEBT_HIGH_STREAK_MIN_RUN
    out = curve.copy()
    lo = grouped_rolling_agg(out, keys, "yld", w, min_periods=w, agg="min")
    hi = grouped_rolling_agg(out, keys, "yld", w, min_periods=w, agg="max")
    out["dlo"] = (out["yld"] - lo) * 100.0
    out["dhi"] = (hi - out["yld"]) * 100.0
    rng = hi - lo
    out["pos"] = ((out["yld"] - lo) / rng.where(rng > 0.0)).fillna(np.nan)
    for col, quant in (("blo", q), ("bhi", 1.0 - q)):
        out[col] = grouped_shift(
            out.assign(_raw=grouped_rolling_quantile(
                out, keys, "yld", w, w, quant)),
            keys, ["_raw"], out_names=["_s"], periods=1,
        )["_s"]
    streak = (out["yld"] > out["bhi"]).fillna(False)
    out["hi_streak"] = streak
    lag = grouped_shift(out.assign(_s=streak.astype("float64")), keys,
                        ["_s"], out_names=["_l"], periods=1)["_l"]
    out["hi_run"] = grouped_rolling_agg(
        out.assign(_l=lag), keys, "_l", run, min_periods=run, agg="sum")
    # the turn: all ``run`` PRIOR rows above the band (NaN never equals
    # the run) and today back inside
    out["hi_turn"] = (out["hi_run"] == float(run)) & ~out["hi_streak"]
    return out


def rsi_level_columns() -> tuple[str, ...]:
    """The yield legs' RSI columns on the curve / debt frames (the
    logic-anchor's "recently high / low" determination — config
    HP_DEBT_RSI_WINDOWS x HP_DEBT_RSI_TAILS): per window the Wilder RSI
    of the YIELD LEVEL (``yrsi_w{w}``), its own trailing-rank bars
    SHIFTED one row (``ybar_h{p}_w{w}`` / ``ybar_l{p}_w{w}``), the
    recently-high / low STATE bools (``yhi{p}_w{w}`` / ``ylo{p}_w{w}``)
    and their state-run ENTRY signals (``yhie{p}_w{w}`` /
    ``yloe{p}_w{w}``); on a PAIR frame each carries the ``_b`` suffix.
    The VALUES are READ from the analysis.debt_roof_floor_lines lattice
    (debt_analytics owns the kernel — fetch_yield_rsi below); this
    tuple is the frame contract only."""
    cols: list[str] = []
    for w in cfg.HP_DEBT_RSI_WINDOWS:
        suf = f"_w{w}"
        cols.append(f"yrsi{suf}")
        for p in cfg.HP_DEBT_RSI_TAILS:
            cols += [f"ybar_h{p}{suf}", f"ybar_l{p}{suf}",
                     f"yhi{p}{suf}", f"ylo{p}{suf}",
                     f"yhie{p}{suf}", f"yloe{p}{suf}"]
    return tuple(cols)


# the LATTICE's stored column -> the frame contract's column, per
# (window w x rank tail p): debt_analytics computes the vocabulary on
# the yield series (analysis.debt_roof_floor_lines — the kernel, the
# shifted top / bottom rank bars, the recently-high / low states and
# their 0->1 entry edges); the fetch maps it 1:1
_LATTICE_TO_FRAME: dict[str, str] = {
    src: dst
    for w in cfg.HP_DEBT_RSI_WINDOWS
    for p in cfg.HP_DEBT_RSI_TAILS
    for src, dst in (
        (f"yrsi_bar_h{p}_{w}", f"ybar_h{p}_w{w}"),
        (f"yrsi_bar_l{p}_{w}", f"ybar_l{p}_w{w}"),
        (f"recent_high{p}_{w}", f"yhi{p}_w{w}"),
        (f"recent_low{p}_{w}", f"ylo{p}_w{w}"),
        (f"recent_high_ent{p}_{w}", f"yhie{p}_w{w}"),
        (f"recent_low_ent{p}_{w}", f"yloe{p}_w{w}"),
    )
}
_LATTICE_RSI: dict[str, str] = {
    f"yrsi_{w}": f"yrsi_w{w}" for w in cfg.HP_DEBT_RSI_WINDOWS
}


def seesaw_columns() -> tuple[str, ...]:
    """The pair frame's SEE-SAW column(s): the rolling corr of the
    index's daily return with the yield leg's change (the Stock-Bond
    See-Saw card's gauge) — ``seesaw_c{W}``."""
    return (f"seesaw_c{cfg.HP_DEBT_SEESAW_WINDOW}",)


def attach_pair_seesaw(frame: pd.DataFrame) -> pd.DataFrame:
    """The STOCK-BOND SEE-SAW gauge onto the debt pair frame, in place:
    per pair code the Pearson corr of the index leg's daily return
    (``ret_a``, %) with the yield leg's change (``yld`` diff, bp) over
    the trailing HP_DEBT_SEESAW_WINDOW pair rows — pairwise-complete,
    NULL until >= half a window of pairs (the card's
    analysis.debt_stock_bond_seesaw definitions on the pair's own
    calendar). POSITIVE = the see-saw (stocks up → yields up → bonds
    down): the two legs actually hedge. The corr restates from grouped
    rolling sums (cuDF lacks rolling().corr() — the shared
    corr_from_running_sums). Reads ``ret_a`` (the pair value's own
    return column) and ``yld`` (the pair's yield-leg level, merged
    before this call)."""
    keys = ["code"]
    w = cfg.HP_DEBT_SEESAW_WINDOW
    min_n = w // 2
    out = frame
    prev = grouped_shift(out.assign(_y=out["yld"]), keys, ["_y"],
                         out_names=["_yl"], periods=1)["_yl"]
    out["_sy"] = (out["yld"] - prev) * 100.0
    both = out["ret_a"].notna() & out["_sy"].notna()
    out["_sx"] = (out["ret_a"] * 100.0).where(both)
    out["_sy"] = out["_sy"].where(both)
    out["_sxx"] = out["_sx"] ** 2
    out["_syy"] = out["_sy"] ** 2
    out["_sxy"] = out["_sx"] * out["_sy"]
    sums = {c: grouped_rolling_agg(out, keys, c, w, min_periods=min_n,
                                   agg="sum")
            for c in ("_sx", "_sy", "_sxx", "_syy", "_sxy")}
    n = grouped_rolling_agg(out, keys, "_sx", w, min_periods=min_n,
                            agg="count")
    out[seesaw_columns()[0]] = corr_from_running_sums(
        n, sums["_sx"], sums["_sy"], sums["_sxx"], sums["_syy"],
        sums["_sxy"], min_n)
    return out.drop(columns=["_sx", "_sy", "_sxx", "_syy", "_sxy"])


def tenor_years(token: str) -> float:
    """A standard bond_tenor label token → years ('1y' 1.0, '30y' 30.0,
    '6m' 0.5, '9m' 0.75) — the par-bond maturity of a leg's price image."""
    unit, n = token[-1], float(token[:-1])
    if unit == "y":
        return n
    return n / 12.0 if unit == "m" else n / 365.0


def effective_maturity(token: str,
                       std_tenors: list[str] | tuple[str, ...] | None = None,
                       ) -> float:
    """Par-bond maturity (years) for a standard OR composite mean tenor
    ('all' / 'short' <= 1y / 'long' > 1y). For composite buckets, returns
    the arithmetic mean of ``tenor_years`` across the curve's published
    standard tenors in that bucket."""
    if token not in ("all", "short", "long"):
        return tenor_years(token)
    if not std_tenors:
        raise ValueError(
            f"effective_maturity({token!r}) requires published standard tenors"
        )
    yrs = [tenor_years(t) for t in std_tenors]
    if token == "short":
        yrs = [y for y in yrs if y <= 1.0]
    elif token == "long":
        yrs = [y for y in yrs if y > 1.0]
    if not yrs:
        raise ValueError(
            f"curve has no standard tenors in composite bucket {token!r}"
        )
    return float(sum(yrs) / len(yrs))


def par_bond_modified_duration(yld_pct: np.ndarray,
                               maturity: float = cfg.HP_DEBT_BOND_MATURITY,
                               ) -> np.ndarray:
    """Modified duration (years) of a PAR bond of ``maturity`` years at
    each yield: for a whole number of years the coupon equals the yield,
    so Macaulay D = Σ k·y·v^k + n·v^n with v = 1/(1+y) (price = 1),
    modified D = D/(1+y); a sub-year maturity (the NCD curves' 6m / 9m
    legs) is the money-market approximation D = maturity/(1+y) — no
    coupon stream to sum. Host numpy on a raw array (one (T, n)
    broadcast — the yield calendar is ~1.7k rows)."""
    y = np.asarray(yld_pct, dtype="float64") / 100.0
    if maturity < 1.0:
        return maturity / (1.0 + y)
    n = int(round(maturity))
    ks = np.arange(1, n + 1, dtype="float64")
    disc = (1.0 + y)[:, None] ** (-ks[None, :])
    macaulay = (ks[None, :] * y[:, None] * disc).sum(axis=1) \
        + n * disc[:, -1]
    return macaulay / (1.0 + y)


def bond_price_image(yld_pct: np.ndarray,
                     maturity: float | None = None) -> np.ndarray:
    """The yield curve's constant-duration total-return image (base
    100): r_t = y_{t-1}/252 − D_mod(t)·Δy_t on the DECIMAL yield (the
    carry leg + the duration P&L; Δy of 1 percentage point = 0.01),
    px = 100·exp(Σ log1p(r)); the first row (no prior yield) compounds
    flat. ``maturity`` — the par bond's years (the leg's tenor); None =
    the config benchmark maturity."""
    y = np.asarray(yld_pct, dtype="float64") / 100.0
    y_prev = np.r_[np.nan, y[:-1]]
    d_mod = par_bond_modified_duration(
        yld_pct, cfg.HP_DEBT_BOND_MATURITY if maturity is None else maturity)
    ret = y_prev / cfg.HP_DEBT_TRADING_DAYS - d_mod * (y - y_prev)
    ret = np.where(np.isfinite(ret), ret, 0.0)
    return 100.0 * np.exp(np.cumsum(np.log1p(ret)))


class DebtYieldLeg(BaseModel):
    """One YIELD leg of the debt universe: a ChinaBond curve
    (static.debt_classification.code) at a standard tenor (the
    bond_tenor label token). Configures the fetch; never rides a
    frame."""

    curve: str
    tenor: str

    @property
    def code(self) -> str:
        """The leg's code — the pair-code suffix '<curve>_<tenor>'."""
        return f"{self.curve}_{self.tenor}"

    @property
    def is_treasury(self) -> bool:
        return self.curve == TREASURY_CURVE

    @property
    def maturity(self) -> float:
        """The par-bond maturity (years) of the leg's price image."""
        return tenor_years(self.tenor)


def _epoch_frame(code: str, epochs: np.ndarray, values: np.ndarray,
                 value_col: str) -> pd.DataFrame:
    """A leg's (code, date, value) frame off raw host columns — the DB
    -read date convention (epoch float → datetime64[us]); the REAL
    DataFrame ctor over plain lists (rec_cols needs DB records, these
    are built columns)."""
    df = pd.DataFrame({
        "code": [code] * len(epochs),
        "date": host_array(epochs).tolist(),
        value_col: host_array(values).tolist(),
    })
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    return df


class DebtPairInputs:
    """The DEBT mode's universe + curves: resolves the flagship equity
    legs, fetches their closes, every yield leg's level (and maps it
    into the price image) and the premium context, and holds the frames
    the family's chunked run consumes:

      legs         [DebtYieldLeg] — the yield legs (config
                   HP_DEBT_YIELD_LEGS unless given)
      pairs        [{leg_a, leg_b, code, score, rho}] — every flagship
                   with a PE source x every yield leg
      index_legs   (code, date, price) — the flagship closes, to join the
                   family's COMPONENT frame (their registered standalone
                   mov_rsi cells map into the debt portfolio rules)
      curve        (code, date, yld) — the yield LEVELS, one code per leg
                   (the curve the page plots and the events carry)
      yield_trend  (code, date, yz, yr_*, ys_*) — the legs' TREND gauges
                   on the curve's own calendar (attach_yield_trend)
      yield_level  (code, date, dlo, dhi, pos, blo, bhi, hi_streak,
                   hi_run, hi_turn) — the legs' LEVEL gauges on the same
                   calendar (attach_yield_level)
      yield_rsi    (code, date, yrsi_w{w}, ybar_*, yhi*, ylo*, yhie*,
                   yloe*) — the legs' RSI gauges on the yield LEVEL: the
                   logic-anchor's "recently high / low" determination,
                   READ from the analysis.debt_roof_floor_lines lattice
                   (debt_analytics owns the computation — fetch_yield_
                   rsi; the wash's recent-high anchor class + the bond
                   stance read them)
      yield_leg    (code, date, price) — the legs' price images
      yield_comp   yield_leg + the family's RSI / bar gauges + the trend
                   gauges — each yield leg's own per-curve gauges; kept OUT
                   of the component frame (pseudo-codes that must not
                   register standalone cells). The RSI / bar columns exist
                   for the shared trio join and the pair grids' column
                   contract only — the two-leg rule reads NONE of them on
                   a yield leg (the trend gauge is the yield level's z)
      legs_df      index_legs + yield_leg — the pair builder's legs frame
      premium      (code, date, erp, erp_z, erp_pct) — the event-day
                   context
    """

    def __init__(self, conn, legs: list[DebtYieldLeg] | None = None) -> None:
        """``conn`` — this class is a PURE FETCH holder (every read is
        SRC: the base stats table, the debt curves, the classification,
        analysis.debt_equity_premium, the debt_analytics lattice); the
        callers pass the lag-gated READ connection
        (RuleEntry.read_conn / amain's read_conn), never the pipeline's
        write conn."""
        self.conn = conn
        self.legs: list[DebtYieldLeg] = (
            legs if legs is not None
            else [DebtYieldLeg(curve=c, tenor=t)
                  for c, t in cfg.HP_DEBT_YIELD_LEGS])
        self.pairs: list[dict] = []
        self.index_legs: pd.DataFrame | None = None
        self.curve: pd.DataFrame | None = None
        self.yield_trend: pd.DataFrame | None = None
        self.yield_level: pd.DataFrame | None = None
        self.yield_rsi: pd.DataFrame | None = None
        self.yield_leg: pd.DataFrame | None = None
        self.yield_comp: pd.DataFrame | None = None
        self.legs_df: pd.DataFrame | None = None
        self.premium: pd.DataFrame | None = None

    # -- universe -----------------------------------------------------------
    async def resolve_pairs(self) -> list[dict]:
        """The DEBT-mode universe: every broad-market flagship with an
        earnings-yield source x every yield leg (pair code
        '<index>~<curve>_<tenor>'). Sorted by the index code, the legs
        in config order."""
        view = render_sql_view(
            _VIEW_ROOT + "debt_universe",
            index_stats_table=frag(INDEX_STATS_TABLE),
            sec_type_index=SEC_TYPE_CODE["index"],
        )
        rows = await self.conn.fetch(view.sql, *view.params)
        legs = sorted({r["leg_a"] for r in rows})
        self.pairs = [
            {"leg_a": c, "leg_b": leg.code, "code": f"{c}~{leg.code}",
             "score": None, "rho": None}
            for c in legs for leg in self.legs
        ]
        logger.info(f"[hedge_pairs] debt mode: {len(self.pairs)} pairs — "
                    f"{len(legs)} broad-market flagships with a PE source "
                    f"({', '.join(legs)}) x {len(self.legs)} yield legs "
                    f"({', '.join(leg.code for leg in self.legs)})")
        return self.pairs

    # -- fetch --------------------------------------------------------------
    async def _fetch_index_closes(self, codes: list[str],
                                  ) -> pd.DataFrame:
        """The flagship indices' closes — one row per (index, date)."""
        view = render_sql_view(
            _VIEW_ROOT + "debt_index_closes",
            index_stats_table=frag(INDEX_STATS_TABLE),
            codes=sorted(codes),
        )
        rows = await self.conn.fetch(view.sql, *view.params)
        if not rows:
            return pd.DataFrame(columns=["code", "date", "price"])
        df = pd.DataFrame(rec_cols(rows), columns=["code", "date", "price"])
        df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
        return df

    async def _fetch_treasury_leg(self, leg: DebtYieldLeg,
                                  ) -> tuple[np.ndarray, np.ndarray]:
        """A treasury leg's level: raw (epoch, yld) columns — the LEVEL,
        in % (the date lands as the epoch float the DB-read convention
        converts)."""
        view = render_sql_view(
            _VIEW_ROOT + "debt_yield_curve",
            tenor_col=frag(f"cb_{leg.tenor}"),
        )
        rows = await self.conn.fetch(view.sql, *view.params)
        return (np.array([float(r[0]) for r in rows], dtype="float64"),
                np.array([float(r[1]) for r in rows], dtype="float64"))

    async def _fetch_credit_legs(self, legs: list[DebtYieldLeg],
                                 ) -> dict[str, tuple[np.ndarray, np.ndarray]]:
        """The credit legs' levels in ONE read: the credit-curve view's
        (epoch, curve code, tenor code, yld) rows bucketed per leg —
        the label codes decoded host-side through _common.labels."""
        view = render_sql_view(
            _VIEW_ROOT + "debt_credit_curve",
            curve_codes=sorted({CREDIT_CURVE_CODE[leg.curve]
                                for leg in legs}),
            tenor_codes=sorted({BOND_TENOR_CODE[leg.tenor]
                                for leg in legs}),
        )
        rows = await self.conn.fetch(view.sql, *view.params)
        by_code: dict[tuple[int, int], list[tuple[float, float]]] = {}
        for r in rows:
            by_code.setdefault((int(r["curve_code"]), int(r["tenor_code"])),
                               []).append((float(r["date"]), float(r["yld"])))
        out: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        for (cc, tn), pairs in by_code.items():
            curve = next(k for k, v in CREDIT_CURVE_CODE.items() if v == cc)
            tenor = next(k for k, v in BOND_TENOR_CODE.items() if v == tn)
            out[f"{curve}_{tenor}"] = (
                np.array([p[0] for p in pairs], dtype="float64"),
                np.array([p[1] for p in pairs], dtype="float64"))
        return out

    async def _fetch_std_tenors(self) -> dict[str, list[str]]:
        """Published standard tenors (codes <= BOND_TENOR_STD_MAX_CODE) per
        ChinaBond curve — used to compute the exact effective mean maturity
        of composite mean legs ('all' / 'short' / 'long')."""
        view = render_sql_view(
            _VIEW_ROOT + "debt_std_tenors",
            std_max_code=BOND_TENOR_STD_MAX_CODE,
        )
        rows = await self.conn.fetch(view.sql, *view.params)
        out: dict[str, list[str]] = {}
        for r in rows:
            out.setdefault(str(r["curve"]), []).append(str(r["tenor"]))
        return out

    async def _fetch_yield_levels(
            self) -> dict[str, tuple[np.ndarray, np.ndarray]]:
        """Every yield leg's LEVEL: {leg code: (epoch, yld)} — the
        treasury legs off the wide treasury table (one read per tenor),
        the credit legs off the long credit table (one read)."""
        out: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        treasury = [leg for leg in self.legs if leg.is_treasury]
        credit = [leg for leg in self.legs if not leg.is_treasury]
        for leg in treasury:
            out[leg.code] = await self._fetch_treasury_leg(leg)
        if credit:
            out.update(await self._fetch_credit_legs(credit))
        return out

    async def _fetch_premium(self, codes: list[str]) -> pd.DataFrame:
        """The indices' equity-bond premium readings (context only)."""
        view = render_sql_view(
            _VIEW_ROOT + "debt_equity_premium", codes=sorted(codes))
        rows = await self.conn.fetch(view.sql, *view.params)
        cols = ["code", "date", *ERP_CONTEXT_COLUMNS]
        if not rows:
            return pd.DataFrame(columns=cols)
        df = pd.DataFrame(rec_cols(rows), columns=cols)
        df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
        return df

    async def _fetch_yield_rsi(self) -> pd.DataFrame:
        """The yield legs' RSI DETERMINATION gauges per (code, date),
        READ from the analysis.debt_roof_floor_lines lattice —
        debt_analytics owns the Wilder-RSI kernel, the shifted rank
        bars, the recently-high / low states and their entry edges
        (2026-12-02, user-directed "debt signal should check from
        analysis debt data rather than ad-hoc computation from
        somewhere else"; the lattice spans windows 30/25/6 x tails 2/5
        both sides — rsi6 present since the same day, user-directed
        "rsi 6 should also be present"). The nightlies order
        debt_analytics (analysis_daily step 9) BEFORE this pipeline
        (step 10), so the lattice is current at read time. The lattice
        columns map 1:1 onto the frame contract (_LATTICE_TO_FRAME);
        the state / entry smallints land as pure bools (a NULL warm-up
        row reads False — the stored contract), the RSI / bar columns
        as float64."""
        view = render_sql_view(_VIEW_ROOT + "debt_yield_rsi")
        rows = await self.conn.fetch(view.sql, *view.params)
        cols = ["curve", "tenor", "date",
                *_LATTICE_RSI, *_LATTICE_TO_FRAME]
        if not rows:
            return pd.DataFrame(columns=cols)
        df = pd.DataFrame(rec_cols(rows), columns=cols)
        df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
        token = {v: k for k, v in BOND_TENOR_CODE.items()}
        df["code"] = df["curve"] + "_" + df["tenor"].map(token)
        df = df.rename(columns={**_LATTICE_RSI, **_LATTICE_TO_FRAME})
        for col in _LATTICE_TO_FRAME.values():
            if col.startswith(("yhi", "ylo")):   # yhi/ylo/yhie/yloe
                df[col] = df[col].fillna(0).eq(1)
            else:                                # yrsi / ybar floats
                df[col] = df[col].astype("float64")
        for col in _LATTICE_RSI.values():
            df[col] = df[col].astype("float64")
        return df[["code", "date", *rsi_level_columns()]]

    # -- build --------------------------------------------------------------
    async def build(self) -> bool:
        """Resolve the universe and build every frame; False when the
        mode has no pair to run (no flagship with a PE source, or no
        yield leg with rows)."""
        pairs = await self.resolve_pairs()
        if not pairs:
            return False
        codes = [p["leg_a"] for p in pairs]
        self.index_legs = await self._fetch_index_closes(sorted(set(codes)))
        levels = await self._fetch_yield_levels()
        std_tenors = await self._fetch_std_tenors()
        self.premium = await self._fetch_premium(sorted(set(codes)))
        if self.index_legs.empty or not levels:
            logger.warning("[hedge_pairs] debt mode: a leg carries no "
                           "rows — the mode is skipped this run")
            return False
        # every yield leg's price image — each ONE host-numpy boundary
        # (the raw yield column unwrapped once; the image lands back as
        # a plain column-list frame through the standard ctor)
        price_parts: list[pd.DataFrame] = []
        curve_parts: list[pd.DataFrame] = []
        built: list[str] = []
        summary: list[str] = []
        for leg in self.legs:
            level = levels.get(leg.code)
            if level is None or len(level[0]) == 0:
                logger.warning(f"[hedge_pairs] debt mode: the yield leg "
                               f"{leg.code} carries no rows — skipped")
                continue
            epochs, yld = level
            ok = np.isfinite(yld)
            epochs, yld = host_array(epochs[ok]), host_array(yld[ok])
            maturity = effective_maturity(leg.tenor, std_tenors.get(leg.curve))
            price = bond_price_image(yld, maturity=maturity)
            price_parts.append(_epoch_frame(leg.code, epochs, price, "price"))
            curve_parts.append(_epoch_frame(leg.code, epochs, yld, "yld"))
            d_mod = float(par_bond_modified_duration(
                yld[len(yld) - 1:], maturity)[0])
            built.append(leg.code)
            summary.append(f"{leg.code} {len(yld)} rows, last "
                           f"{yld[-1]:.4f}% (D_mod {d_mod:.2f}), image "
                           f"{price[-1]:.2f}")
        if not built:
            logger.warning("[hedge_pairs] debt mode: no yield leg with "
                           "rows — the mode is skipped this run")
            return False
        self.legs = [leg for leg in self.legs if leg.code in built]
        self.pairs = [p for p in self.pairs if p["leg_b"] in built]
        logger.info(f"[hedge_pairs] debt mode: {len(self.pairs)} pairs, "
                    f"{len(built)} yield legs — {'; '.join(summary)}")
        sort_keys = ["code", "date"]
        self.yield_leg = pd.concat(price_parts, ignore_index=True) \
            .sort_values(sort_keys).reset_index(drop=True)
        # the LEVELs themselves (the curves the page plots / the events
        # carry), keyed by the leg code
        self.curve = pd.concat(curve_parts, ignore_index=True) \
            .sort_values(sort_keys).reset_index(drop=True)
        # the legs' TREND gauges — the yield level's z against its own
        # trailing mean (whole-frame grouped rolling ops on the levels),
        # joined onto each yield leg's per-curve comp frame by (code, date)
        # (kept OUT of the component frame — pseudo-codes that register no
        # standalone cells; the debt chunk's component frame is comp +
        # these). The RSI / bar columns beside them serve the shared trio
        # join and the pair grids' column contract only.
        self.yield_trend = attach_yield_trend(self.curve)[
            ["code", "date", *yield_trend_columns()]]
        # the legs' LEVEL gauges — the trailing-year low / high distances,
        # the point-in-time band and the HIGH-streak turn (the level veto
        # + the bond BUY rule read them; the same (leg B, date) join)
        self.yield_level = attach_yield_level(self.curve)[
            ["code", "date", *level_columns()]]
        # the legs' RSI gauges on the yield LEVEL — the logic-anchor's
        # "recently high / low" determination (the same (leg B, date)
        # join; the wash's recent-high anchor class + the bond stance)
        # — READ from the analysis.debt_roof_floor_lines lattice
        # (debt_analytics owns the computation; the nightly orders it
        # step 9 before this pipeline's step 10)
        self.yield_rsi = await self._fetch_yield_rsi()
        self.yield_comp = attach_component_rsi(self.yield_leg).merge(
            self.yield_trend, on=["code", "date"], how="left") \
            .sort_values(sort_keys).reset_index(drop=True)
        self.legs_df = pd.concat([self.index_legs, self.yield_leg],
                                 ignore_index=True) \
            .sort_values(sort_keys).reset_index(drop=True)
        return True


async def resolve_hedge_debt_pairs(conn) -> list[dict]:
    """The DEBT-mode pair universe alone (the pipeline's code scope —
    analysis_signals.__main__ appends it to the industry pairs)."""
    return await DebtPairInputs(conn).resolve_pairs()


__all__ = ["DebtPairInputs", "DebtYieldLeg", "resolve_hedge_debt_pairs",
           "bond_price_image", "par_bond_modified_duration", "tenor_years",
           "effective_maturity",
           "attach_yield_trend", "attach_yield_level",
           "yield_z_token", "yield_trend_columns",
           "level_columns", "rsi_level_columns", "seesaw_columns",
           "ERP_CONTEXT_COLUMNS"]
