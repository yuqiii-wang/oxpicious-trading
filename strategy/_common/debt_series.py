"""ChinaBond yield-curve series loader and constant-duration bond price image
for ``sec_type='debt'`` across strategy backtest, risks, and oracle replay.

A yield curve carries YIELD (%) rather than a security price. Under the house
debt axiom (yield HIGH = BUY / cheap bond, yield LOW = SELL / rich bond),
feeding raw yield % as ``close_price`` into ``strategy._trading.engine`` would
invert P&L. Instead, this module maps each yield series into its par-bond
constant-duration total-return price image (identical to
``analysis/analysis_signals/fetch/inputs/_hedge_pairs_debt.bond_price_image``):

    r_t = (y_{t-1} / 100) / 252 - D_mod(maturity, y_{t-1} / 100) * (dy_t / 100)
    px_t = 100 * exp(cumsum(log1p(r_t)))

Curves have no intraday OHLC, so open/high/low/close all equal ``px_t``,
while ``yield_pct`` travels alongside as an auxiliary column for reason text,
signal evaluation, and UI display.

cudf layout: ONE host-numpy boundary per batch (~80 curves x ~1.7k rows —
tiny series); frames materialize through the REAL pandas DataFrame ctor
(``pd.DataFrame._fsproxy_slow``) with ``datetime64[us]`` dates and ``float64``
measures (zero ``[cudf fallback]`` lines).
"""
from __future__ import annotations

from typing import Dict, List, Sequence, Tuple

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict

from _common.labels import BOND_TENOR_CODE, BOND_TENOR_STD_MAX_CODE
from _common.sql_views import render_sql_view

TRADING_DAYS_PER_YEAR = 252.0
_MIN_STEP_RETURN = -0.99

_YIELD_SERIES_VIEW = "strategy/debt/yield_series"
_STD_TENORS_VIEW = "strategy/debt/std_tenors"
_HORIZON_VIEW = "strategy/debt/horizon"


class DebtCodeParts(BaseModel):
    """Parsed ``<curve>_<tenor>`` debt series key (e.g. ``cgb_10y``)."""

    model_config = ConfigDict(frozen=True)

    code: str
    curve: str
    tenor: str
    tenor_code: int


def parse_debt_code(code: str) -> DebtCodeParts:
    """Split ``<curve>_<tenor>`` at the LAST underscore (credit curves carry
    underscores themselves, e.g. ``lgbv_aa_plus_5y``)."""
    sep = code.rfind("_")
    if sep <= 0 or sep >= len(code) - 1:
        raise ValueError(
            f"invalid debt series code {code!r}: expected '<curve>_<tenor>'"
        )
    curve, tenor = code[:sep], code[sep + 1:]
    tenor_code = BOND_TENOR_CODE.get(tenor)
    if tenor_code is None:
        raise ValueError(
            f"unknown bond_tenor {tenor!r} in debt code {code!r}"
        )
    return DebtCodeParts(
        code=code, curve=curve, tenor=tenor, tenor_code=tenor_code,
    )


def split_debt_filter_args(
    codes: Sequence[str],
) -> Tuple[List[str], List[str], List[int]]:
    """Return ``(sorted_codes, distinct_curves, distinct_tenor_codes)`` for
    PK index pushdown into ``analysis.debt_roof_floor_*`` SQL views."""
    sorted_codes = sorted(dict.fromkeys(codes))
    curves: set[str] = set()
    tenors: set[int] = set()
    for code in sorted_codes:
        parts = parse_debt_code(code)
        curves.add(parts.curve)
        tenors.add(parts.tenor_code)
    return sorted_codes, sorted(curves), sorted(tenors)


def tenor_years(token: str) -> float:
    """Standard bond_tenor token -> maturity in years ('10y' -> 10.0)."""
    unit, val = token[-1], float(token[:-1])
    if unit == "y":
        return val
    if unit == "m":
        return val / 12.0
    if unit == "d":
        return val / 365.0
    raise ValueError(f"unsupported standard tenor token: {token!r}")


def effective_maturity(
    token: str,
    std_tenors: Sequence[str] | None = None,
) -> float:
    """Par-bond maturity (years) for a standard OR composite mean tenor
    ('all' / 'short' <= 1y / 'long' > 1y)."""
    if token not in ("all", "short", "long"):
        return tenor_years(token)
    if std_tenors:
        yrs = [tenor_years(t) for t in std_tenors]
        if token == "short":
            yrs = [y for y in yrs if y <= 1.0]
        elif token == "long":
            yrs = [y for y in yrs if y > 1.0]
        if yrs:
            return float(sum(yrs) / len(yrs))
    # Fallback when a curve's standard-tenor set is absent
    return {"short": 0.5, "long": 7.0, "all": 4.0}[token]


def par_bond_modified_duration(
    yld_pct: np.ndarray,
    maturity: float,
) -> np.ndarray:
    """Modified duration (years) of a par bond of ``maturity`` years at each
    yield (%). Sub-year tenors use money-market D = maturity / (1 + y)."""
    y = np.asarray(yld_pct, dtype="float64") / 100.0
    if maturity < 1.0:
        return maturity / (1.0 + y)
    n = int(round(maturity))
    ks = np.arange(1, n + 1, dtype="float64")
    disc = (1.0 + y)[:, None] ** (-ks[None, :])
    macaulay = (ks[None, :] * y[:, None] * disc).sum(axis=1) + n * disc[:, -1]
    return macaulay / (1.0 + y)


def build_bond_price_image(
    yld_pct: np.ndarray,
    maturity: float,
) -> np.ndarray:
    """Constant-duration par-bond total-return index (base = 100):
    r_t = y_{t-1}/252 - D_mod(t) * dy_t; px = 100 * exp(cumsum(log1p(r)))."""
    y = np.asarray(yld_pct, dtype="float64") / 100.0
    if len(y) == 0:
        return np.empty(0, dtype="float64")
    y_prev = np.r_[np.nan, y[:-1]]
    d_mod = par_bond_modified_duration(yld_pct, maturity)
    ret = y_prev / TRADING_DAYS_PER_YEAR - d_mod * (y - y_prev)
    ret = np.where(np.isfinite(ret), ret, 0.0)
    ret = np.maximum(ret, _MIN_STEP_RETURN)
    return 100.0 * np.exp(np.cumsum(np.log1p(ret)))


class DebtSeriesLoader:
    """Conn-scoped loader for ChinaBond debt series and their total-return
    bond price images."""

    def __init__(self, conn) -> None:
        self._conn = conn

    async def fetch_horizon(self):
        """Latest date in ``analysis.debt_roof_floor_lines`` (period 60)."""
        view = render_sql_view(_HORIZON_VIEW)
        return await self._conn.fetchval(view.sql, *view.params)

    async def fetch_std_tenors_by_curve(
        self, curves: Sequence[str],
    ) -> Dict[str, List[str]]:
        """Published standard tenor labels per curve (for composite maturity)."""
        if not curves:
            return {}
        view = render_sql_view(
            _STD_TENORS_VIEW,
            curves=sorted(set(curves)),
            std_max_code=BOND_TENOR_STD_MAX_CODE,
        )
        rows = await self._conn.fetch(view.sql, *view.params)
        out: Dict[str, List[str]] = {}
        for r in rows:
            out.setdefault(str(r["curve"]), []).append(str(r["tenor"]))
        return out

    def attach_bond_prices(
        self,
        codes: np.ndarray,
        curves: np.ndarray,
        tenors: np.ndarray,
        yields: np.ndarray,
        std_tenors_by_curve: Dict[str, List[str]],
    ) -> np.ndarray:
        """Compute per-code constant-duration bond total-return price array
        aligned with input rows sorted by ``(code, date)``."""
        n = len(yields)
        px = np.empty(n, dtype="float64")
        if n == 0:
            return px
        # Group boundaries on pre-sorted code array (host boundary)
        i = 0
        while i < n:
            code = codes[i]
            j = i + 1
            while j < n and codes[j] == code:
                j += 1
            curve = str(curves[i])
            tenor = str(tenors[i])
            mat = effective_maturity(tenor, std_tenors_by_curve.get(curve))
            px[i:j] = build_bond_price_image(yields[i:j], mat)
            i = j
        return px

    async def fetch_ohlc_df(self, codes: Sequence[str]) -> pd.DataFrame:
        """Fetch debt yield series and synthesize OHLC bond price columns
        (``open_price``, ``high_price``, ``low_price``, ``close_price`` =
        total-return bond price image, plus ``yield_pct``)."""
        if not codes:
            return pd.DataFrame()
        sorted_codes, curves, tenors = split_debt_filter_args(codes)
        view = render_sql_view(
            _YIELD_SERIES_VIEW,
            codes=sorted_codes,
            curves=curves,
            tenors=tenors,
        )
        rows = await self._conn.fetch(view.sql, *view.params)
        if not rows:
            return pd.DataFrame()

        std_tenors = await self.fetch_std_tenors_by_curve(curves)
        cols = list(zip(*rows))
        raw = dict(zip(rows[0].keys(), cols))
        code_arr = np.asarray(raw["code"], dtype=object)
        curve_arr = np.asarray(raw["curve"], dtype=object)
        tenor_arr = np.asarray(raw["tenor"], dtype=object)
        date_arr = np.asarray(raw["date"], dtype="datetime64[s]").astype(
            "datetime64[us]"
        )
        yld_arr = np.asarray(raw["yield_pct"], dtype="float64")
        px_arr = self.attach_bond_prices(
            code_arr, curve_arr, tenor_arr, yld_arr, std_tenors,
        )
        return pd.DataFrame._fsproxy_slow({
            "sec_type": np.full(len(rows), "debt", dtype=object),
            "code": code_arr,
            "date": date_arr,
            "open_price": px_arr,
            "high_price": px_arr,
            "low_price": px_arr,
            "close_price": px_arr,
            "yield_pct": yld_arr,
        })


__all__ = [
    "DebtCodeParts",
    "DebtSeriesLoader",
    "TRADING_DAYS_PER_YEAR",
    "build_bond_price_image",
    "effective_maturity",
    "par_bond_modified_duration",
    "parse_debt_code",
    "split_debt_filter_args",
    "tenor_years",
]
