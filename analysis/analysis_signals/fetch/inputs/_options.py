"""The options signal families' value source (analysis.analysis_signals.
fetch.inputs._options, 2026-12-15): the sec_type's BASE OHLCV frame —
one row per clean-close session of the option UNDERLYING — with the
options substrate LEFT JOINed per (underlying, date):

  has_vol — 1 on the sessions with a vol-index row (the options-VALID
                                    subsequence), 0 elsewhere
  analysis.options_vol_index        vol30  — the 30-day model-free
                                    implied vol (VIX-style)
  analysis.options_vol_index_stats  vol_z20 (the stored 20-session z),
                                    rv20 (the 20-session realized vol)
  analysis.options_wall_gex_stats   call_wall / put_wall (the largest
                                    near-term <= 45-DTE open-interest
                                    strikes) + call_dist / put_dist —
                                    their distance from spot in percent,
                                    POSITIVE inside the walls, NEGATIVE
                                    once breached
  analysis.options_bands            band_event (the corridor's
                                    fresh-cross event: EXIT_LOW /
                                    EXIT_HIGH / REENTER / NONE) +
                                    exit_class (FLUSH / BREAK / NOISE
                                    by the breach depth dev_z in
                                    sigma20 units) — the 2026-12-17
                                    wall rules study's flush/noise
                                    populations

The families trade the UNDERLYING (the crowdedness / volatility
precedent: the options columns are the TRIGGER, the base close stays
the response axis). Rows without an options row that session (the
index base table carries rows the options tables lack — holiday rows,
a missing session, the sessions before the chain listed) carry NULLs —
the engines compute every trigger feature on the options-VALID
subsequence, so no trigger can fire there.

The universe is DATA-DRIVEN: the stats.options_terms underlyings at
the sec_type on the measured venues (config
OPTIONS_UNIVERSE_EXCHANGES) with at least one vol-index row. index =
the CFFEX index options, etf = the SZSE ETF options; stock resolves
empty and the families skip.

No ohlcv-boost axis columns (the families run boost OFF) — the frame
finalizes with the epoch float8 → datetime64[us] step only.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.build_commons import rec_cols
from _common.df_utils import (
    epoch_col_to_dt64,
    grouped_rolling_agg,
    grouped_shift,
)
from _common.labels import SEC_TYPE_CODE
from _common.sql_views import frag, render_sql_view

from analysis.analysis_signals import config as cfg
from analysis.mov_ave_spread.config import OHL_EST_FILTER, PRICE_SOURCE

from ._shared import fetch_lateral_input_rows

# the fetched vocabulary (the ctor shape): the base frame's key + price
# and the options columns the two families' triggers read — since the
# 2026-12-17 wall rules study also the OI-mass corridor's fresh-cross
# events with their exit-quality class (analysis.options_bands: the
# wall family's ow_exit_flush_low / ow_exit_noise_low read them)
_OPTIONS_FETCH_COLUMNS = [
    "code", "date", "price", "_vol_epoch", "has_vol",
    "vol30", "vol_z20", "rv20",
    "call_wall", "call_dist", "put_wall", "put_dist",
    "band_event", "exit_class", "dev_z",
]

# the TRIGGER features computed at this boundary on the options-valid
# subsequence (the study's frame — the sessions with a vol-index row;
# every lag / rolling window steps over OPTIONS sessions, never over the
# base rows the options tables lack). NULL off the subsequence and
# inside each window's warm-up:
#   vol_chg         the vol-index change over OVIX_VOL_CHG_WINDOW
#                   options sessions, PERCENT (the study's slope5)
#   close_chg       the close's change over the same window (c5)
#   atr20           the day move's normalizer: the mean |close - prior
#                   close| over the PRIOR OVIX_ATR_WINDOW options
#                   sessions (shifted one session — today's move never
#                   sizes its own bar)
#   day_atr         today's close-to-close move in atr20 units (r1_atr)
#   rv_z            rv20's z over its own last OVIX_RV_Z_WINDOW
#                   REPORTED rv_20 observations (realized vol elevated
#                   when > 0) — the options source carries sessions
#                   whose rows quote no underlying close (rv_20 NULL
#                   for that session; 2026-09-21 / 09-28 / 10-08 /
#                   10-19 / 12-14 on the CFFEX chains): the z window
#                   steps over them instead of going blind for a
#                   window after each (the study's frame dropped those
#                   sessions the same way)
#   put_dist_prev / call_dist_prev   the wall distances one options
#                   session ago (the breach = the distance's sign flip)
# (the peak rules' former vol_prior_max feature — the prior-120-session
# vol max — left with the 2026-12-17 peak reshape: the peak bar now
# reads the stored vol_z_20 extreme, not a vol-ATH level)
OPTIONS_SESSION_FEATURES = (
    "vol_chg", "close_chg", "atr20", "day_atr", "rv_z",
    "put_dist_prev", "call_dist_prev",
)


def attach_options_session_features(df: pd.DataFrame) -> pd.DataFrame:
    """Add the options-session TRIGGER features to the fetched frame
    (OPTIONS_SESSION_FEATURES): computed per code on the options-valid
    subsequence with the shared grouped helpers (whole-frame grouped
    ops — the subsequence is a row filter of the (code, date)-sorted
    frame, so every group's row order is the options-session order),
    then joined back onto the base frame by the (code, date) key — the
    regime-join precedent. Off the subsequence the features are NULL:
    no trigger can fire there."""
    if df.empty:
        for col in OPTIONS_SESSION_FEATURES:
            df[col] = np.nan
        return df
    keys = ["code"]
    opt = df.loc[df["has_vol"] == 1, ["code", "date", "price", "vol30",
                                      "rv20", "put_dist", "call_dist"]]
    # the lags: the change-pair window (vol + close), the prior close,
    # and the wall distances one options session back
    opt = grouped_shift(
        opt, keys, ["vol30", "price"],
        out_names=["_vol_lag", "_px_lag"], periods=cfg.OVIX_VOL_CHG_WINDOW,
    )
    opt = grouped_shift(opt, keys, ["price"], out_names=["_px_prev"])
    opt = grouped_shift(opt, keys, ["put_dist", "call_dist"],
                        out_names=["put_dist_prev", "call_dist_prev"])
    # the day move's own absolute size -> the PRIOR-window mean (ATR)
    opt["_abs_move"] = (opt["price"] - opt["_px_prev"]).abs()
    opt = grouped_shift(
        opt.assign(_raw=grouped_rolling_agg(
            opt, keys, "_abs_move", cfg.OVIX_ATR_WINDOW,
            min_periods=cfg.OVIX_ATR_WINDOW, agg="mean",
        )), keys, ["_raw"], out_names=["atr20"],
    )
    # the vol index's PRIOR-window max left with the 2026-12-17 peak
    # reshape (the peak bar reads the stored vol_z_20 extreme now)
    opt["vol_chg"] = (opt["vol30"] / opt["_vol_lag"] - 1.0) * 100.0
    opt["close_chg"] = opt["price"] / opt["_px_lag"] - 1.0
    opt["day_atr"] = (opt["price"] - opt["_px_prev"]) / opt["atr20"]
    # realized vol's own trailing z (sample std, ddof 1 — the study's)
    # over the REPORTED rv_20 observations only (the rv-valid
    # subsequence of the options-valid one)
    rv = opt.loc[opt["rv20"].notna(), ["code", "date", "rv20"]]
    rv_mean = grouped_rolling_agg(
        rv, keys, "rv20", cfg.OVIX_RV_Z_WINDOW,
        min_periods=cfg.OVIX_RV_Z_WINDOW, agg="mean",
    )
    rv_std = grouped_rolling_agg(
        rv, keys, "rv20", cfg.OVIX_RV_Z_WINDOW,
        min_periods=cfg.OVIX_RV_Z_WINDOW, agg="std", ddof=1,
    )
    rv["rv_z"] = (rv["rv20"] - rv_mean) / rv_std
    opt = opt.merge(rv[["code", "date", "rv_z"]],
                    on=["code", "date"], how="left")
    return df.merge(
        opt[["code", "date", *OPTIONS_SESSION_FEATURES]],
        on=["code", "date"], how="left",
    )


def options_target_type(sec_type: str) -> str | None:
    """The stats.options_terms.underlying_target_type of a sec_type
    (config OPTIONS_TARGET_SEC_TYPE, the inverse lookup); None for a
    sec_type with no option underlyings (stock)."""
    return next(
        (target for target, st in cfg.OPTIONS_TARGET_SEC_TYPE.items()
         if st == sec_type),
        None,
    )


async def resolve_options_universe(conn, sec_type: str) -> list[str]:
    """The options families' universe: the option underlyings at the
    sec_type on the measured venues with a vol-index row (data-driven
    — a code without options data can never trigger). Empty for a
    sec_type with no option underlyings (stock) — the families skip."""
    target = options_target_type(sec_type)
    if target is None or SEC_TYPE_CODE.get(sec_type) is None:
        return []
    # analysis/analysis_signals/fetch/inputs/_options/options_universe
    view = render_sql_view(
        "analysis/analysis_signals/fetch/inputs/_options/"
        "options_universe",
        target_type=target,
        exchanges=list(cfg.OPTIONS_UNIVERSE_EXCHANGES),
    )
    rows = await conn.fetch(view.sql, *view.params)
    return sorted(r["code"] for r in rows)


async def fetch_options_inputs(conn, sec_type: str,
                               codes: list[str]) -> pd.DataFrame:
    """The options families' joined long-format input frame — the base
    OHLCV frame of each underlying with the options substrate LEFT
    JOINed per (code, date): one row per (code, date), the price in the
    mov_ave_spread convention (the response axis), the vol-index /
    stats / strike-wall columns (NULL where the options pipeline has no
    row that session).

    NO date bounds — each code's FULL base history is fetched (the
    options-valid subsequence's lag / ATR / peak windows need every
    options session; the forward blend and the trend context need the
    code's own whole close series). All numerics cast ::float8, the
    date epoch-converted — the frame the engines receive is
    cudf-representable from construction. Ends with the options-session
    TRIGGER features (attach_options_session_features)."""
    if not codes:
        return pd.DataFrame(
            columns=_OPTIONS_FETCH_COLUMNS + list(OPTIONS_SESSION_FEATURES))

    base, price_expr = PRICE_SOURCE[sec_type]
    ohl_est_filter = OHL_EST_FILTER[sec_type]
    # analysis/analysis_signals/fetch/inputs/_options/options_inputs
    view = render_sql_view(
        "analysis/analysis_signals/fetch/inputs/_options/"
        "options_inputs",
        codes=sorted(codes),
        price_expr=frag(price_expr),
        base_table=frag(base),
        ohl_est_filter=frag(ohl_est_filter),
    )
    rows = await fetch_lateral_input_rows(conn, view.sql, codes)
    if not rows:
        return pd.DataFrame(
            columns=_OPTIONS_FETCH_COLUMNS + list(OPTIONS_SESSION_FEATURES))
    df = pd.DataFrame(rec_cols(rows), columns=_OPTIONS_FETCH_COLUMNS)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    # the vol-index row's presence (its own date, NULL without a row)
    # flags the options-valid subsequence
    df["has_vol"] = df["_vol_epoch"].notna().astype("int8")
    df = df.drop(columns=["_vol_epoch"])
    return attach_options_session_features(df)
