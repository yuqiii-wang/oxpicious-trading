"""Fetch layer for analysis.oracle_signals — the per-sec_type source
frames read through the SQL-view templates under
database/sql_views/analysis/oracle_signals/. Class-first: one fetcher
class owning the sec_type + code scope.

Two source families:
  security sec_types (etf / index / stock) — daily closes from the
    sec_type's own bars table (config.SEC_TYPE_SOURCES), passed as a
    fragment arg;
  the DEBT sec_type (4) — the ChinaBond yield curves: the treasury
    curve (stats.debt_treasury, wide cb_<tenor> columns, one read per
    tenor) + the credit curves (stats.debt_credit_curve, long, ONE read
    bucketed host-side by the credit_curve / bond_tenor label codes) —
    the hedge_pairs debt-mode read pattern
    (analysis/analysis_signals/fetch/inputs/_hedge_pairs_debt.py). The
    series code is the curve x tenor key ('cgb_10y'); ``close`` carries
    the YIELD in % — the pipeline inverts it (1/y) into the engine so the v7
    grammar's buy/sell land in bond terms (buy = yield local high).

Dates carry the epoch-float8 DB-read convention converted at the frame
boundary via epoch_col_to_dt64 (datetime64[us], cudf-clean); every
frame is sorted (code, date) — the engine's per-code chronological walk
relies on this order."""
from __future__ import annotations

import pandas as pd

from _common.build_commons import rec_cols
from _common.df_utils import epoch_col_to_dt64, host_array
from _common.labels import BOND_TENOR_CODE, CREDIT_CURVE_CODE
from _common.sql_views import frag, render_sql_view
from analysis.oracle_signals import config

# label-int -> token decoders (the long credit rows ride their codes)
_CURVE_BY_CODE: dict[int, str] = {v: k for k, v in CREDIT_CURVE_CODE.items()}
_TENOR_BY_CODE: dict[int, str] = {v: k for k, v in BOND_TENOR_CODE.items()}


class OracleSources:
    """The pipeline's source reader for one sec_type + code scope."""

    def __init__(self, conn, sec_type: str, codes: list[str]) -> None:
        self.conn = conn
        self.sec_type = sec_type
        self.codes = codes
        # None for the debt sec_type (no bars table — its own views)
        self.spec = config.SEC_TYPE_SOURCES.get(sec_type)

    # -- security sec_types (bars-table closes) ---------------------------

    async def fetch_daily_closes(self) -> pd.DataFrame:
        """Daily closes — [code, date, close] (one row per (code, date)
        bar with a close in the sec_type's basic-stats table), sorted
        (code, date) — the engine's per-code chronological walk relies
        on this order."""
        view = render_sql_view(
            "analysis/oracle_signals/daily_closes",
            bars_table=frag(self.spec.bars_table),
            codes=self.codes,
        )
        rows = await self.conn.fetch(view.sql, *view.params)
        if not rows:
            return pd.DataFrame(columns=["code", "date", "close"])
        cols = rec_cols(rows)
        cols["date"] = epoch_col_to_dt64(cols.pop("date_epoch"))
        return pd.DataFrame(
            cols, columns=["code", "date", "close"]
        ).sort_values(["code", "date"]).reset_index(drop=True)

    async def resolve_universe(self) -> list[str]:
        """The sec_type's run universe: data-driven — every code with
        close data in the sec_type's own basic-stats table (every
        security sec_type since the 2026-11-28 widening)."""
        view = render_sql_view(
            "analysis/oracle_signals/universe_codes",
            bars_table=frag(self.spec.bars_table),
        )
        rows = await self.conn.fetch(view.sql, *view.params)
        return [r["code"] for r in rows if r["code"] is not None]

    # -- the debt sec_type (ChinaBond yield curves) ------------------------

    async def resolve_debt_universe(self) -> list[str]:
        """The debt run universe: every ChinaBond curve x standard-tenor
        series with published rows (config's treasury tenor columns +
        credit tenor codes; the yield-streaks universe), as
        'cgb_10y'-shape codes."""
        view = render_sql_view(
            "analysis/oracle_signals/debt_universe",
            treasury_curve=config.DEBT_TREASURY_CURVE,
            tenor_tokens=[c.removeprefix("cb_")
                          for c in config.DEBT_TREASURY_TENOR_COLS],
            tenor_codes=list(config.DEBT_CREDIT_TENOR_CODES),
        )
        rows = await self.conn.fetch(view.sql, *view.params)
        return [r["code"] for r in rows if r["code"] is not None]

    async def fetch_debt_yields(self) -> pd.DataFrame:
        """The debt series — [code, date, close] with close = the YIELD
        in % (positive; the pipeline inverts it 1/y into the engine), one
        row per (curve_tenor code, published session), sorted (code,
        date). The treasury legs read the wide table (one read per
        tenor), the credit legs the long table (ONE read, bucketed
        host-side by the label codes) — the hedge_pairs debt-mode
        pattern."""
        curve, treasury_tokens, credit_pairs = self._split_debt_codes()
        blocks: list[pd.DataFrame] = []
        for token in treasury_tokens:
            epochs, ylds = await self._fetch_treasury_series(token)
            blocks.append(self._series_frame(
                f"{config.DEBT_TREASURY_CURVE}_{token}", epochs, ylds))
        if credit_pairs:
            blocks.extend(await self._fetch_credit_series(credit_pairs))
        if not blocks:
            return pd.DataFrame(columns=["code", "date", "close"])
        out = pd.concat(blocks, ignore_index=True)
        return out.sort_values(["code", "date"]).reset_index(drop=True)

    def _split_debt_codes(
            self) -> tuple[str, list[str], list[tuple[str, str]]]:
        """The scoped codes split into the treasury tenor tokens and the
        credit (curve, tenor) pairs — split at the LAST underscore (the
        curve keys carry underscores themselves: 'lgbv_aaa_1y'; the
        treasury leg's code is '<DEBT_TREASURY_CURVE>_<tenor>')."""
        treasury: list[str] = []
        credit: list[tuple[str, str]] = []
        for code in self.codes:
            sep = code.rfind("_")
            curve, tenor = code[:sep], code[sep + 1:]
            if curve == config.DEBT_TREASURY_CURVE:
                treasury.append(tenor)
            else:
                credit.append((curve, tenor))
        return config.DEBT_TREASURY_CURVE, sorted(treasury), sorted(credit)

    async def _fetch_treasury_series(
            self, token: str) -> tuple[list[float], list[float]]:
        """One treasury tenor's (epoch, yld) columns — the LEVEL, in %."""
        view = render_sql_view(
            "analysis/oracle_signals/debt_treasury_series",
            tenor_col=frag(f"cb_{token}"),
        )
        rows = await self.conn.fetch(view.sql, *view.params)
        return ([float(r["date"]) for r in rows],
                [float(r["yld"]) for r in rows])

    async def _fetch_credit_series(
            self, pairs: list[tuple[str, str]]) -> list[pd.DataFrame]:
        """The credit legs' series in ONE read: the credit view's (epoch,
        curve code, tenor code, yld) rows bucketed per (curve, tenor) —
        the label codes decoded host-side through _common.labels."""
        view = render_sql_view(
            "analysis/oracle_signals/debt_credit_series",
            curve_codes=sorted({CREDIT_CURVE_CODE[c] for c, _ in pairs}),
            tenor_codes=sorted({BOND_TENOR_CODE[t] for _, t in pairs}),
        )
        rows = await self.conn.fetch(view.sql, *view.params)
        by_key: dict[tuple[int, int], list[tuple[float, float]]] = {}
        for r in rows:
            by_key.setdefault(
                (int(r["curve_code"]), int(r["tenor_code"])), []
            ).append((float(r["date"]), float(r["yld"])))
        blocks: list[pd.DataFrame] = []
        for (cc, tn), observations in by_key.items():
            curve = _CURVE_BY_CODE[cc]
            tenor = _TENOR_BY_CODE[tn]
            epochs = [p[0] for p in observations]
            ylds = [p[1] for p in observations]
            blocks.append(self._series_frame(
                f"{curve}_{tenor}", epochs, ylds))
        return blocks

    @staticmethod
    def _series_frame(code: str, epochs: list[float],
                      ylds: list[float]) -> pd.DataFrame:
        """One leg's (code, date, close) frame off raw host columns —
        the DB-read date convention (epoch float -> datetime64[us]); the
        REAL DataFrame ctor over plain lists."""
        df = pd.DataFrame({
            "code": [code] * len(epochs),
            "date": host_array(epochs).tolist(),
            "close": host_array(ylds).tolist(),
        })
        df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
        return df
