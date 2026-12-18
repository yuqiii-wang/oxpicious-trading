"""The COMPOUNDING pass's reads (analysis.analysis_signals.compounding.fetch).

SQL-file-first reads over one (sec_type, codes) scope, each a template
under database/sql_views/analysis/analysis_signals/compounding/:

  base_prices         the base OHLCV frame (code, date, price + the
                      OHLC-estimated flag) — the SAME price expression
                      as the family fetches; the pass derives two day
                      grids from it (config.GRID_BASE_CLEAN / _ALL)
  ma_gap_prices       the ma_cross family's own day grid (the mov_ave
                      gap table's population, the base price)
  rf_estimate_prices  the rf_break family's own day grid (the estimates
                      table's breakout-method rows, its own today_close)
  fired_events        every positive standalone-tier event of the codes
                      — the families' history_signals rows plus the
                      custom tier's fires plus (2026-12-16, the options
                      co-fire window) the strike-wall family's
                      observational breaches as side-mapped PARTNER fires
  plain_cells         the PLAIN trading cells (is_valid TRUE, standalone
                      tier, NOT is_compounding) with their gate bar
                      constants — the only rows a twin is written beside

The price grids ride the lag-gated read route (stats.* and the other
pipelines' analysis.* sources this pass never writes); the two
own-schema reads (events, cells) stay on the primary connection. The
grids and the events use the per-code LATERAL shape in _FETCH_CODE_CHUNK
chunks (fetch.inputs._shared.fetch_lateral_input_rows — each chunk
touches only its own codes' hash partitions and releases its locks
between chunks).
"""
from __future__ import annotations

import json
import logging

import pandas as pd

from _common.build_commons import rec_cols
from _common.df_utils import epoch_col_to_dt64
from _common.labels import (SEC_TYPE_CODE, SIGNAL_SUB_TYPE_CODE,
                            SIGNAL_TYPE_CODE)
from _common.sql_views import frag, render_sql_view
from analysis.mov_ave_spread.config import PRICE_SOURCE

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.fetch.inputs._ma_cross import MA_GAP_TABLE
from analysis.analysis_signals.fetch.inputs._rf_break import (
    RF_ESTIMATE_TABLE,
)
from analysis.analysis_signals.fetch.inputs._shared import (
    fetch_lateral_input_rows,
)

from .config import OBSERVATION_SIDE

logger = logging.getLogger(__name__)

# the OBSERVATIONAL partner families' signal_type codes — fired_events'
# second value arg (the view's {{obs_types}}; bound AFTER sec_type in
# params_pre — the chunk's codes are the helper's FIRST positional
# argument): the strike-wall breaches + the options_vix euphoria-peak
# flag (its only wait-emitting sub — the gated subs emit actions 0/1)
_OBS_TYPES = [SIGNAL_TYPE_CODE["options_wall"],
              SIGNAL_TYPE_CODE["options_vix"]]

_GRID_COLUMNS = ["code", "date", "price"]
_BASE_COLUMNS = _GRID_COLUMNS + ["ohl_est"]
_EVENT_COLUMNS = ["code", "date", "signal_type", "signal_sub_type",
                  "action", "regime_state", "is_custom", "is_obs"]
# the twin bearers' frame: the cell key + the gate BAR constants the
# twin's own verdict reads (rule_params.gate — the rule itself is copied
# by the INSERT ... SELECT write, never moved through the pass)
_CELL_COLUMNS = ["code", "signal_type", "signal_sub_type", "trend",
                 "regime_state", "action", "gate_min_pct", "sample_floor"]


def _frame(rows: list, columns: list[str]) -> pd.DataFrame:
    """The fetchers' shared ctor: column lists -> frame with the date as
    datetime64[us] (the DB-read convention)."""
    if not rows:
        return pd.DataFrame(columns=columns)
    df = pd.DataFrame(rec_cols(rows), columns=columns)
    df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
    return df


class CompoundingFetch:
    """The pass's scope reads (see the module docstring)."""

    def __init__(self, conn, read_conn, sec_type: str,
                 codes: list[str]) -> None:
        self._conn = conn
        self._read_conn = read_conn
        self._sec_type = sec_type
        self._codes = sorted(codes)
        self._st = SEC_TYPE_CODE[sec_type]

    @property
    def codes(self) -> list[str]:
        return list(self._codes)

    async def base_prices(self) -> pd.DataFrame:
        """(code, date, price, ohl_est) per code over EVERY close row,
        sorted ASC — both base grids derive from it."""
        if not self._codes:
            return pd.DataFrame(columns=_BASE_COLUMNS)
        base, price_expr = PRICE_SOURCE[self._sec_type]
        # analysis/analysis_signals/compounding/base_prices
        # (the template's codes slot is bound per chunk by
        # fetch_lateral_input_rows — the render only fixes the SQL text)
        view = render_sql_view(
            "analysis/analysis_signals/compounding/base_prices",
            codes=self._codes,
            price_expr=frag(price_expr),
            base_table=frag(base),
        )
        return _frame(
            await fetch_lateral_input_rows(self._read_conn, view.sql,
                                           self._codes),
            _BASE_COLUMNS)

    async def ma_gap_prices(self) -> pd.DataFrame:
        """The ma_cross family's day grid: the mov_ave gap table's
        (code, date) population at the base price."""
        if not self._codes:
            return pd.DataFrame(columns=_GRID_COLUMNS)
        base, price_expr = PRICE_SOURCE[self._sec_type]
        # analysis/analysis_signals/compounding/ma_gap_prices
        view = render_sql_view(
            "analysis/analysis_signals/compounding/ma_gap_prices",
            codes=self._codes,
            price_expr=frag(price_expr),
            ma_gap_table=frag(MA_GAP_TABLE),
            base_table=frag(base),
            sec_type=self._st,
        )
        return _frame(
            await fetch_lateral_input_rows(self._read_conn, view.sql,
                                           self._codes, (self._st,)),
            _GRID_COLUMNS)

    async def rf_estimate_prices(self) -> pd.DataFrame:
        """The rf_break family's day grid: the roof/floor estimates
        table's breakout-method rows, the price its own today_close."""
        if not self._codes:
            return pd.DataFrame(columns=_GRID_COLUMNS)
        method_codes = ",".join(str(m) for _, m in cfg.RF_BREAK_METHODS)
        # analysis/analysis_signals/compounding/rf_estimate_prices
        view = render_sql_view(
            "analysis/analysis_signals/compounding/rf_estimate_prices",
            codes=self._codes,
            rf_estimate_table=frag(RF_ESTIMATE_TABLE),
            sec_type=self._st,
            method_codes=frag(method_codes),
        )
        return _frame(
            await fetch_lateral_input_rows(self._read_conn, view.sql,
                                           self._codes, (self._st,)),
            _GRID_COLUMNS)

    async def fired_events(self) -> pd.DataFrame:
        """Every positive standalone-tier event of the codes (the
        families' rows + the custom tier's), sorted by (code, date)."""
        if not self._codes:
            return pd.DataFrame(columns=_EVENT_COLUMNS)
        # analysis/analysis_signals/compounding/fired_events
        view = render_sql_view(
            "analysis/analysis_signals/compounding/fired_events",
            codes=self._codes,
            sec_type=self._st,
            obs_types=_OBS_TYPES,
        )
        df = _frame(
            await fetch_lateral_input_rows(self._conn, view.sql,
                                           self._codes,
                                           (self._st, _OBS_TYPES)),
            _EVENT_COLUMNS)
        if df.empty:
            return df
        # the OBSERVATIONAL events carry no side (wait rows): the fetch
        # maps each to its own direction (whole-frame elementwise masks —
        # the side is the sub type's, compounding.config OBSERVATION_SIDE)
        obs = df["is_obs"].fillna(False).astype("bool")
        sub = df["signal_sub_type"]
        for sub_code, side in OBSERVATION_SIDE.items():
            df["action"] = df["action"].mask(obs & (sub == sub_code), side)
        df["action"] = df["action"].astype("int64")
        return df

    async def plain_cells(self) -> pd.DataFrame:
        """The scope's PLAIN trading cells with their gate bars
        (gate_min_pct: rule_params.gate.min_pct in PERCENT, 0.0 where the
        family ships no bar; sample_floor: the side's floor)."""
        if not self._codes:
            return pd.DataFrame(columns=_CELL_COLUMNS)
        # analysis/analysis_signals/compounding/plain_cells
        view = render_sql_view(
            "analysis/analysis_signals/compounding/plain_cells",
            sec_type=self._st,
            codes=self._codes,
        )
        rows = await self._conn.fetch(view.sql, *view.params)
        if not rows:
            return pd.DataFrame(columns=_CELL_COLUMNS)
        cols: dict[str, list] = {c: [] for c in _CELL_COLUMNS}
        for r in rows:
            gate = r["gate"]
            gate = json.loads(gate) if isinstance(gate, str) else (gate or {})
            cols["code"].append(r["code"])
            for c in ("signal_type", "signal_sub_type", "trend",
                      "regime_state", "action"):
                cols[c].append(int(r[c]))
            min_pct = gate.get("min_pct")
            cols["gate_min_pct"].append(
                float(min_pct) if min_pct is not None else 0.0)
            cols["sample_floor"].append(int(gate.get("sample_floor") or 0))
        df = pd.DataFrame(cols)
        for c in ("signal_type", "signal_sub_type", "trend",
                  "regime_state", "action", "sample_floor"):
            df[c] = df[c].astype("int64")
        df["gate_min_pct"] = df["gate_min_pct"].astype("float64")
        return df
