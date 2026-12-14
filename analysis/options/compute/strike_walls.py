"""Per-strike OI wall + gamma exposure (analysis.options_strike_oi_gex) and
its daily headline (analysis.options_wall_gex_stats).

The 2026-12-09 options-walls statistical guide, two grains of one pass over
the contract chain:

  Per strike (options_strike_oi_gex), two scopes riding one row:
    OI wall (the *_45d columns) — open interest summed over the NEAR-TERM
      expiries (days_to_expiry <= WALL_NEAR_DTE): call_oi_45d, put_oi_45d,
      net_oi_45d = call - put, each with its *_delta_1d against the SAME
      strike on the underlying's PREVIOUS session (a session without a
      near-term contract at that strike leaves NULL — the prior session is
      joined by DATE, never a shifted row that could reach an older date).
    GEX (the *_gex columns) — the WHOLE chain:
      call_gex =  open_interest * gamma * contract multiplier * spot
      put_gex  = -(same)                      (the dealer sign convention)
      net_gex  = call_gex + put_gex
      Multiplier = the venue's contract unit (CFFEX index options 100 yuan
      per point, ETF options the 10,000-share unit — adjusted "A" contracts
      carry a slightly different unit that stats does not store); spot in
      yuan (ETF quotes arrive on the x1000 厘 scale, gamma is per yuan).

  Per (underlying, date) (options_wall_gex_stats): the CALL WALL / PUT WALL
    = the near-term strikes holding the largest call / put OI (ties -> the
    lower strike), their normalized distance from spot (call:
    (strike - spot) / spot; put: (spot - strike) / spot — the away-from-spot
    sign of options_walls.gap_pct, negative once breached), the wall's own
    day-over-day OI change (absolute and %), the chain's call / put / net
    GEX, and the GAMMA WALL = the strike with the largest |net per-strike
    GEX| (the pin) with its signed distance.

cudf layout (cudf-dtypes): whole-frame grouped agg / shift / merge / idxmax
only — no per-group python loops, no host transfer.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict

from _common.labels import OPTION_TYPE_CODE
from analysis.options.config import (
    GEX_CONTRACT_MULTIPLIER,
    GEX_ETF_PRICE_SCALE,
    STRIKE_OI_GEX_RESULT_COLUMNS,
    WALL_GEX_STATS_RESULT_COLUMNS,
    WALL_NEAR_DTE,
)

_WALL_KEYS = ["underlying_code", "date"]
_STRIKE_KEYS = ["underlying_code", "date", "strike_price"]

# Multiplier key by underlying_target_type.
_ETF = "ETF"
_INDEX = "INDEX"


class StrikeWallsGexParams(BaseModel):
    """Constants of the strike walls / GEX read (config defaults)."""

    near_dte: int = WALL_NEAR_DTE
    multipliers: dict[str, float] = dict(GEX_CONTRACT_MULTIPLIER)
    etf_price_scale: float = GEX_ETF_PRICE_SCALE


class StrikeWallsGexResult(BaseModel):
    """The two grains one pass emits (full history in, the caller filters)."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    strike: pd.DataFrame     # STRIKE_OI_GEX_RESULT_COLUMNS
    summary: pd.DataFrame    # WALL_GEX_STATS_RESULT_COLUMNS


def _max_oi_wall(
    strike: pd.DataFrame,
    oi_col: str,
    delta_col: str,
) -> pd.DataFrame:
    """Per (underlying, date): the near-term strike holding the max ``oi_col``.

    The strike frame is strike-sorted, so ``idxmax`` resolves a tie to the
    LOWER strike. Returns [underlying_code, date, strike, oi, delta,
    chg_pct] — ``chg_pct`` = delta / |previous-session OI| * 100, NULL where
    the prior level is unknown or zero.
    """
    cand = strike.loc[(strike["n_oi"] > 0) & strike[oi_col].gt(0.0)]
    idx = cand.groupby(_WALL_KEYS, sort=False)[oi_col].idxmax()
    out = cand.loc[idx][
        ["underlying_code", "date", "strike_price", oi_col, delta_col]
    ].rename(columns={
        "strike_price": "strike", oi_col: "oi", delta_col: "delta",
    }).reset_index(drop=True)
    prev = out["oi"] - out["delta"]
    out["chg_pct"] = (out["delta"] / prev.abs() * 100.0).where(prev > 0.0)
    return out


def _gamma_wall(strike: pd.DataFrame) -> pd.DataFrame:
    """Per (underlying, date): the strike with the largest |net per-strike GEX|.

    Returns [underlying_code, date, strike, net] — the pin's signed net GEX.
    """
    cand = strike.loc[strike["net_gex"].notna()].copy()
    cand["_abs_net"] = cand["net_gex"].abs()
    idx = cand.groupby(_WALL_KEYS, sort=False)["_abs_net"].idxmax()
    return cand.loc[idx][
        ["underlying_code", "date", "strike_price", "net_gex"]
    ].rename(columns={"strike_price": "strike", "net_gex": "net"}) \
        .reset_index(drop=True)


class StrikeWallsGexComputer:
    """Builds the per-strike OI/GEX profile and its daily wall headline."""

    def __init__(self, params: StrikeWallsGexParams | None = None) -> None:
        self.params = params or StrikeWallsGexParams()

    def run(self, df: pd.DataFrame) -> StrikeWallsGexResult:
        """Compute both grains off the contract chain.

        Args:
            df: fetch_strike_walls_rows frame — date, option_type,
                underlying_code, underlying_target_type, days_to_expiry,
                strike_price, open_interest, underlying_close, gamma
                (open_interest > 0 and a SETTLED session — settle > 0;
                gamma NULL where unsolved).

        Returns:
            StrikeWallsGexResult — every (underlying, date, strike) of the
            chain and every (underlying, date) carrying one; the caller
            filters to its missing pairs.
        """
        if df.empty:
            return StrikeWallsGexResult(
                strike=pd.DataFrame(columns=STRIKE_OI_GEX_RESULT_COLUMNS),
                summary=pd.DataFrame(columns=WALL_GEX_STATS_RESULT_COLUMNS),
            )
        p = self.params
        work = df[[
            "date", "option_type", "underlying_code", "underlying_target_type",
            "days_to_expiry", "strike_price", "open_interest",
            "underlying_close", "gamma",
        ]].copy()

        # ---- per-contract legs ------------------------------------------------
        is_call = work["option_type"].eq(OPTION_TYPE_CODE["CALL"])
        is_etf = work["underlying_target_type"].eq(_ETF)
        price_scale = np.where(is_etf, p.etf_price_scale, 1.0)
        multiplier = np.where(
            is_etf, p.multipliers[_ETF], p.multipliers[_INDEX],
        )
        # Spot in underlying units (ETF: 厘 -> yuan); GEX per contract.
        spot = work["underlying_close"] / price_scale
        gex = work["open_interest"] * work["gamma"] * spot * multiplier
        # where() keeps a NaN gamma NaN on its own side, 0 on the other.
        work["call_gex"] = gex.where(is_call, 0.0)
        work["put_gex"] = (-gex).where(~is_call, 0.0)
        work["gex_valid"] = gex.notna().astype("int64")
        work["call_oi"] = work["open_interest"].where(is_call, 0.0)
        work["put_oi"] = work["open_interest"].where(~is_call, 0.0)
        work["near"] = (
            work["days_to_expiry"] <= p.near_dte
        ).astype("int64")

        # ---- per-strike aggregates (outer union of the two scopes) ---------
        near = work.loc[work["near"] == 1]
        oi_agg = near.groupby(_STRIKE_KEYS, sort=False, as_index=False).agg(
            call_oi=("call_oi", "sum"), put_oi=("put_oi", "sum"),
            n_oi=("near", "sum"),
        )
        gex_agg = work.groupby(_STRIKE_KEYS, sort=False, as_index=False).agg(
            call_gex=("call_gex", "sum"), put_gex=("put_gex", "sum"),
            n_gamma=("gex_valid", "sum"),
        )
        strike = oi_agg.merge(gex_agg, on=_STRIKE_KEYS, how="outer")
        strike["n_oi"] = strike["n_oi"].fillna(0.0).astype("int64")
        strike["n_gamma"] = strike["n_gamma"].fillna(0.0).astype("int64")

        # ---- previous-session alignment (by DATE, same strike) --------------
        sessions = work[_WALL_KEYS].drop_duplicates().sort_values(
            _WALL_KEYS, ignore_index=True,
        )
        sessions["prev_date"] = sessions.groupby(
            "underlying_code", sort=False,
        )["date"].shift(1)
        # Each PRIOR-session strike row is keyed onto the session that
        # FOLLOWS it (nxt: date = the prior session, next_date = its
        # successor), so the left merge below lands the previous session's
        # level on today's row of the SAME strike. (Keying the other way
        # round — the successor's date onto the prior row — pulls the NEXT
        # session's OI: a look-ahead, NULL only on the last date.)
        nxt = sessions.loc[sessions["prev_date"].notna()][
            ["underlying_code", "prev_date", "date"]
        ].rename(columns={"prev_date": "date", "date": "next_date"})
        prior = strike.merge(nxt, on=_WALL_KEYS, how="inner")
        prior = prior.drop(columns=["date"]).rename(columns={
            "next_date": "date", "call_oi": "_call_prev", "put_oi": "_put_prev",
        })
        strike = strike.merge(
            prior[["underlying_code", "date", "strike_price", "_call_prev", "_put_prev"]],
            on=_STRIKE_KEYS, how="left",
        )

        # ---- the row's own values -------------------------------------------
        # (recomputed on the post-merge frame — the index the Series align to)
        has_oi = strike["n_oi"] > 0
        strike["call_oi_45d"] = strike["call_oi"].where(has_oi)
        strike["put_oi_45d"] = strike["put_oi"].where(has_oi)
        strike["net_oi_45d"] = (
            strike["call_oi_45d"] - strike["put_oi_45d"]
        ).where(has_oi)
        strike["call_oi_45d_delta_1d"] = strike["call_oi_45d"] - strike["_call_prev"]
        strike["put_oi_45d_delta_1d"] = strike["put_oi_45d"] - strike["_put_prev"]
        strike["net_oi_45d_delta_1d"] = (
            strike["call_oi_45d_delta_1d"] - strike["put_oi_45d_delta_1d"]
        )
        has_gex = strike["n_gamma"] > 0
        strike["call_gex"] = strike["call_gex"].where(has_gex)
        strike["put_gex"] = strike["put_gex"].where(has_gex)
        strike["net_gex"] = (
            strike["call_gex"] + strike["put_gex"]
        ).where(has_gex)
        # Strike order inside (underlying, date) makes idxmax tie-break low.
        strike = strike.sort_values(_STRIKE_KEYS, ignore_index=True)

        # ---- daily headline ----------------------------------------------------
        spot_by_day = work.groupby(_WALL_KEYS, sort=False, as_index=False).agg(
            spot=("underlying_close", "first"),
        )
        parts = (
            (_max_oi_wall(strike, "call_oi_45d", "call_oi_45d_delta_1d"), {
                "strike": "call_wall_strike", "oi": "call_wall_oi",
                "delta": "call_wall_oi_delta_1d",
                "chg_pct": "call_wall_oi_chg_pct_1d",
            }),
            (_max_oi_wall(strike, "put_oi_45d", "put_oi_45d_delta_1d"), {
                "strike": "put_wall_strike", "oi": "put_wall_oi",
                "delta": "put_wall_oi_delta_1d",
                "chg_pct": "put_wall_oi_chg_pct_1d",
            }),
            (_gamma_wall(strike), {
                "strike": "gamma_wall_strike", "net": "gamma_wall_gex",
            }),
        )
        summary = spot_by_day
        for part, renames in parts:
            summary = summary.merge(
                part.rename(columns=renames), on=_WALL_KEYS, how="left",
            )

        strike["_near_strike"] = has_oi.astype("int64")
        totals = strike.groupby(_WALL_KEYS, sort=False, as_index=False).agg(
            call_gex=("call_gex", "sum"), put_gex=("put_gex", "sum"),
            n_gex=("net_gex", "count"),
            n_strikes_45d=("_near_strike", "sum"),
        )
        any_gex = totals["n_gex"] > 0
        totals["call_gex"] = totals["call_gex"].where(any_gex)
        totals["put_gex"] = totals["put_gex"].where(any_gex)
        totals["net_gex"] = (
            totals["call_gex"] + totals["put_gex"]
        ).where(any_gex)
        summary = summary.merge(
            totals.drop(columns=["n_gex"]), on=_WALL_KEYS, how="left",
        )

        sp = summary["spot"]
        with np.errstate(invalid="ignore", divide="ignore"):
            summary["call_wall_dist_pct"] = (
                summary["call_wall_strike"] - sp
            ) / sp * 100.0
            summary["put_wall_dist_pct"] = (
                sp - summary["put_wall_strike"]
            ) / sp * 100.0
            summary["gamma_wall_dist_pct"] = (
                summary["gamma_wall_strike"] - sp
            ) / sp * 100.0

        return StrikeWallsGexResult(
            strike=strike[STRIKE_OI_GEX_RESULT_COLUMNS].sort_values(
                ["date", "underlying_code", "strike_price"], ignore_index=True,
            ),
            summary=summary[WALL_GEX_STATS_RESULT_COLUMNS].sort_values(
                ["date", "underlying_code"], ignore_index=True,
            ),
        )
