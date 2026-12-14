"""Debt Roof/Floor Trendlines signal algos for ``sec_type='debt'``.

Strictly causal host-boundary evaluation matching
``data_viz/src/analysis/pages/Debt/chartOption/curveSignalOption.ts``
(``evaluateCurveRoofFloorRule``):
  - Band position compares today's yield against the PRIOR session's
    estimated ``(roof, floor)`` band: ``pos = (y - floor) / (roof - floor)``.
  - Warmup = 120 sessions (``RF_RULE_WARMUP_ROWS``); initial stance is flat
    (``sell``) at index ``warmup``; state transitions emit BUY (yield high)
    and SELL (yield low) events.
  - ``debt_rf_reject``: 60d OLS channel (``method=3, period=60``) roof
    rejection (was ``pos >= 1.0``, closes ``< 1.0``) = BUY; floor bounce
    (was ``pos <= 0.0``, closes ``> 0.0``) = SELL.
  - ``debt_rf_touch``: 60d OLS channel roof-zone entry (``pos >= 0.85``) =
    BUY; floor-zone entry (``pos <= 0.15``) = SELL.
  - ``debt_rf_trendline_reject``: 120d anchor trendline (``method=0,
    period=120``) roof rejection = BUY; floor bounce = SELL.

cudf layout: ONE host-numpy boundary per code (the stateful stance machine
requires sequential transitions; ~80 curves x ~1.7k rows). Frames materialize
via ``pd.DataFrame._fsproxy_slow`` with ``datetime64[us]`` dates and float64
numeric columns (zero ``[cudf fallback]`` lines).
"""
from __future__ import annotations

import math
from typing import Literal, Tuple

import numpy as np
import pandas as pd

from _common.df_utils import host_array
from _common.labels import ROOF_FLOOR_METHOD_CODE
from _common.sql_views import render_sql_view
from strategy._common.debt_series import DebtSeriesLoader, split_debt_filter_args
from strategy.factors_and_algos._algo.base import AlgoBase

RF_RULE_ROOF_ZONE = 0.85
RF_RULE_FLOOR_ZONE = 0.15
RF_RULE_WARMUP_ROWS = 120
RF_RULE_SLOPE_LOOKBACK = 10
_MIN_BAND_SPAN = 1e-6

DEBT_RF_ALGO_NAMES: tuple[str, ...] = (
    "debt_rf_reject",
    "debt_rf_touch",
    "debt_rf_trendline_reject",
)

_INPUTS_VIEW = "strategy/debt/roof_floor_inputs"


def evaluate_curve_rf_arrays(
    yields: np.ndarray,
    band_roof: np.ndarray,
    band_floor: np.ndarray,
    ch60_roof: np.ndarray,
    ch60_floor: np.ndarray,
    mode: Literal["reject", "touch"],
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Run the strictly-causal Roof/Floor Trendlines stance machine over one
    curve's aligned host numpy arrays.

    Returns ``(sig_conf, band_pos, slope_falling)`` aligned 1:1 with input:
      - ``sig_conf``: ``+100.0`` on BUY transition, ``-100.0`` on SELL
        transition, ``0.0`` otherwise (full-size flat replay matching
        ``AnalysisSignalAlgoBase.EVENT_CONFIDENCE``).
      - ``band_pos``: yield position inside prior session's band (NaN when
        undefined).
      - ``slope_falling``: ``1.0`` falling / ``0.0`` rising / ``NaN`` unknown
        for the 60d channel midline 10-session slope context gauge.
    """
    n = len(yields)
    sig_conf = np.zeros(n, dtype="float64")
    band_pos_out = np.full(n, np.nan, dtype="float64")
    slope_out = np.full(n, np.nan, dtype="float64")
    if n == 0:
        return sig_conf, band_pos_out, slope_out

    # 60d channel midline 10-session slope context gauge
    mids = 0.5 * (ch60_roof + ch60_floor)
    for i in range(RF_RULE_SLOPE_LOOKBACK, n):
        cur = mids[i]
        past = mids[i - RF_RULE_SLOPE_LOOKBACK]
        if np.isfinite(cur) and np.isfinite(past):
            slope_out[i] = 1.0 if cur <= past else 0.0

    stance: int = 0  # 0 = unset/warmup, -1 = flat/sell, +1 = long/buy
    prev_at_roof = False
    prev_at_floor = False
    prev_in_roof_zone = False
    prev_in_floor_zone = False

    for i in range(n):
        y = float(yields[i])
        pos = np.nan
        if i > 0 and np.isfinite(y):
            r_prev = float(band_roof[i - 1])
            f_prev = float(band_floor[i - 1])
            if np.isfinite(r_prev) and np.isfinite(f_prev):
                span = r_prev - f_prev
                if span > _MIN_BAND_SPAN:
                    pos = (y - f_prev) / span
        band_pos_out[i] = pos

        has_pos = np.isfinite(pos)
        at_roof = has_pos and pos >= 1.0
        at_floor = has_pos and pos <= 0.0
        in_roof_zone = has_pos and pos >= RF_RULE_ROOF_ZONE
        in_floor_zone = has_pos and pos <= RF_RULE_FLOOR_ZONE

        if mode == "reject":
            buy_trig = (not at_roof) and prev_at_roof and has_pos
            sell_trig = (not at_floor) and prev_at_floor and has_pos
        else:
            buy_trig = in_roof_zone and (not prev_in_roof_zone)
            sell_trig = in_floor_zone and (not prev_in_floor_zone)

        if i == RF_RULE_WARMUP_ROWS:
            stance = -1
        elif i > RF_RULE_WARMUP_ROWS and stance != 0:
            if stance == -1 and buy_trig and not sell_trig:
                stance = 1
                sig_conf[i] = 100.0
            elif stance == 1 and sell_trig:
                stance = -1
                sig_conf[i] = -100.0

        prev_at_roof = at_roof
        prev_at_floor = at_floor
        prev_in_roof_zone = in_roof_zone
        prev_in_floor_zone = in_floor_zone

    return sig_conf, band_pos_out, slope_out


class DebtRoofFloorAlgoBase(AlgoBase):
    """Shared base for the three ChinaBond yield-curve Roof/Floor Trendlines
    signal algos (``sec_type='debt'``)."""

    BAND_PREFIX: str = "ch60"          # "ch60" | "tl120"
    RULE_MODE: Literal["reject", "touch"] = "reject"
    BAND_LABEL: str = "Channel(60d)"

    POSITION_AWARE: bool = False
    REQUIRED_COLUMNS: tuple = (
        "yield_pct", "ch60_roof", "ch60_floor", "tl120_roof", "tl120_floor",
    )
    ALGO_PARAM_KEYS: tuple = ()
    TUNABLE_SPACE: dict = {}
    DEFAULT_PARAMS: dict = {
        "signal_source": "analysis.debt_roof_floor_estimates",
    }

    async def fetch_signal_data(
        self, conn, sec_type: str, codes: list,
    ) -> pd.DataFrame:
        if sec_type != "debt":
            raise ValueError(
                f"{self.ALGO_NAME} only runs for sec_type='debt' "
                f"(got {sec_type!r})"
            )
        if not codes:
            return pd.DataFrame()

        sorted_codes, curves, tenors = split_debt_filter_args(codes)
        view = render_sql_view(
            _INPUTS_VIEW,
            codes=sorted_codes,
            curves=curves,
            tenors=tenors,
            channel_method=ROOF_FLOOR_METHOD_CODE["channel"],
            trendline_method=ROOF_FLOOR_METHOD_CODE["trendline"],
        )
        rows = await conn.fetch(view.sql, *view.params)
        if not rows:
            return pd.DataFrame()

        loader = DebtSeriesLoader(conn)
        std_tenors = await loader.fetch_std_tenors_by_curve(curves)

        cols = list(zip(*rows))
        raw = dict(zip(rows[0].keys(), cols))
        code_arr = np.asarray(raw["code"], dtype=object)
        curve_arr = np.asarray(raw["curve"], dtype=object)
        tenor_arr = np.asarray(raw["tenor"], dtype=object)
        date_arr = np.asarray(raw["date"], dtype="datetime64[s]").astype(
            "datetime64[us]"
        )
        yld_arr = np.asarray(raw["yield_pct"], dtype="float64")
        px_arr = loader.attach_bond_prices(
            code_arr, curve_arr, tenor_arr, yld_arr, std_tenors,
        )

        def _f64(values) -> np.ndarray:
            arr = np.asarray(values, dtype=object)
            out = np.full(len(arr), np.nan, dtype="float64")
            for idx, v in enumerate(arr):
                if v is not None:
                    out[idx] = float(v)
            return out

        return pd.DataFrame._fsproxy_slow({
            "sec_type": np.full(len(rows), "debt", dtype=object),
            "code": code_arr,
            "date": date_arr,
            "open_price": px_arr,
            "high_price": px_arr,
            "low_price": px_arr,
            "close_price": px_arr,
            "yield_pct": yld_arr,
            "ch60_roof": _f64(raw["ch60_roof"]),
            "ch60_floor": _f64(raw["ch60_floor"]),
            "tl120_roof": _f64(raw["tl120_roof"]),
            "tl120_floor": _f64(raw["tl120_floor"]),
        })

    def apply_signals(self, df: pd.DataFrame, params: dict) -> pd.DataFrame:
        if df.empty:
            out = df.copy()
            out["signal_confidence"] = pd.Series(dtype="float64")
            out["signal_value"] = pd.Series(dtype="float64")
            out["rf_band_pos"] = pd.Series(dtype="float64")
            out["rf_slope_falling"] = pd.Series(dtype="float64")
            return out

        codes = host_array(df["code"])
        yields = host_array(df["yield_pct"]).astype("float64", copy=False)
        ch60_r = host_array(df["ch60_roof"]).astype("float64", copy=False)
        ch60_f = host_array(df["ch60_floor"]).astype("float64", copy=False)
        band_r = host_array(df[f"{self.BAND_PREFIX}_roof"]).astype(
            "float64", copy=False
        )
        band_f = host_array(df[f"{self.BAND_PREFIX}_floor"]).astype(
            "float64", copy=False
        )

        n = len(yields)
        sig_conf = np.zeros(n, dtype="float64")
        band_pos = np.full(n, np.nan, dtype="float64")
        slope_fl = np.full(n, np.nan, dtype="float64")

        i = 0
        while i < n:
            code = codes[i]
            j = i + 1
            while j < n and codes[j] == code:
                j += 1
            sc, bp, sf = evaluate_curve_rf_arrays(
                yields[i:j],
                band_r[i:j],
                band_f[i:j],
                ch60_r[i:j],
                ch60_f[i:j],
                self.RULE_MODE,
            )
            sig_conf[i:j] = sc
            band_pos[i:j] = bp
            slope_fl[i:j] = sf
            i = j

        out = df.copy()
        out["signal_confidence"] = sig_conf
        out["signal_value"] = yields
        out["rf_band_pos"] = band_pos
        out["rf_slope_falling"] = slope_fl
        return out

    def build_signal_reason(
        self, row, side: str, params: dict, confidence: float,
    ) -> str:
        def _finite(v) -> float | None:
            if v is None:
                return None
            try:
                f = float(v)
            except (TypeError, ValueError):
                return None
            return f if math.isfinite(f) else None

        yld = _finite(row.get("yield_pct"))
        pos = _finite(row.get("rf_band_pos"))
        slope = _finite(row.get("rf_slope_falling"))
        yld_txt = f"yield={yld:.4f}%" if yld is not None else "yield=NA"
        pos_txt = f"pos={round(pos * 100)}%" if pos is not None else "pos=NA"
        slope_txt = (
            "60d-mid=falling" if slope is not None and slope >= 0.5
            else "60d-mid=rising" if slope is not None
            else "60d-mid=NA"
        )
        if self.RULE_MODE == "reject":
            trigger = (
                "roof rejection (yield high turned down)"
                if side == "BUY"
                else "floor bounce (yield low turned up)"
            )
        else:
            trigger = (
                "entered roof zone (yield high >=85%)"
                if side == "BUY"
                else "entered floor zone (yield low <=15%)"
            )
        return (
            f"[{self.ALGO_NAME} {self.BAND_LABEL}] {side}: {trigger} | "
            f"{yld_txt}, {pos_txt}, {slope_txt}"
        )


class DebtRfRejectAlgo(DebtRoofFloorAlgoBase):
    """60d OLS channel roof rejection (BUY) / floor bounce (SELL)."""

    ALGO_NAME = "debt_rf_reject"
    BAND_PREFIX = "ch60"
    RULE_MODE = "reject"
    BAND_LABEL = "Channel(60d)"


class DebtRfTouchAlgo(DebtRoofFloorAlgoBase):
    """60d OLS channel roof-zone (>=85% BUY) / floor-zone (<=15% SELL)."""

    ALGO_NAME = "debt_rf_touch"
    BAND_PREFIX = "ch60"
    RULE_MODE = "touch"
    BAND_LABEL = "Channel(60d)"


class DebtRfTrendlineRejectAlgo(DebtRoofFloorAlgoBase):
    """120d Roof/Floor trendline rejection (BUY) / floor bounce (SELL)."""

    ALGO_NAME = "debt_rf_trendline_reject"
    BAND_PREFIX = "tl120"
    RULE_MODE = "reject"
    BAND_LABEL = "Trendline(120d)"
