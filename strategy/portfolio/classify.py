"""PortfolioClassifier — the Portfolio tab's 4-category classification
(``strategy.portfolio_classification``; rule + study anchors in
``config.py``).

Whole-frame pandas under cudf.pandas (imported into the singleton run's
process, where ``bootstrap_runtime`` has already activated the hook — the
standalone ``__main__`` activates itself). The frame vocabulary: small
dimension frames (universe codes, valuation summaries, debt curve registry)
plus ONE closes tail frame per equity sec_type whose grouped rolling std
mirrors ``analysis.volatility``'s hv formula exactly (log-return std
ddof=1 over the trailing ``vol_window_rows`` rows, min ``vol_min_rows``,
x sqrt(252) x 100). No per-group python loops; string columns are the
small frames' code keys only (cuDF-native hash ops).
"""
from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd

from _common.db_commons import bulk_upsert_async
from _common.df_utils.groupby import grouped_shift
from _common.df_utils.rolling import grouped_rolling_agg
from _common.df_utils.sanitize import sanitize_for_db_insert
from _common.log_setup import setup_logging

from strategy.portfolio.config import (
    CATEGORY_CREDIT,
    CATEGORY_DEFENSIVE,
    CATEGORY_HIGH_VOL,
    CATEGORY_TREASURY,
    CLASSIFY_PARAMS,
    DEBT_CREDIT_CURVE_SECTORS,
    DEBT_CREDIT_ETF_INDUSTRIES,
    DEBT_TREASURY_CURVE_SECTORS,
    DEBT_TREASURY_ETF_INDUSTRIES,
    EQUITY_SEC_TYPES,
    MODE_SINGLETON,
    PE_CODES_SEC_TYPE,
    PortfolioClassifyParams,
)
from strategy.portfolio.data_definitions import PortfolioClassificationRow

logger = setup_logging("portfolio.classify")

TABLE = "strategy.portfolio_classification"

_UNIVERSE_SQL = {
    # index / etf: the sec_type's full basic-stats universe (with a close row)
    "index": "SELECT DISTINCT code FROM stats.index_basic_stats",
    "etf": "SELECT DISTINCT code FROM stats.etf_basic_stats",
    # stock: IMPORTANT codes only for the base universe (user-directed
    # "only important stocks are used for computation") UNIONed with the
    # codes that already hold an active baseline run — the portfolio shows
    # what exists, so a previously-computed code keeps its bucket
    "stock": """
        SELECT DISTINCT code FROM stats.stock_basic_stats
        WHERE code IN (SELECT code FROM stats.sec_importance_ranks
                       WHERE sec_type = 2 AND importance_rank <= 1)
        UNION
        SELECT DISTINCT code FROM strategy.strategy_identity
        WHERE sec_type = 'stock' AND is_active AND parent_seq_id IS NULL
    """,
    # debt: every ChinaBond curve x tenor the identity registry has seen,
    # UNIONed with the codes holding an active run
    "debt": """
        SELECT DISTINCT code FROM stats.debt_identity
        UNION
        SELECT DISTINCT code FROM strategy.strategy_identity
        WHERE sec_type = 'debt' AND is_active AND parent_seq_id IS NULL
    """,
}

_CURVE_SECTOR_SQL = """
    SELECT code, sector_id FROM static.debt_classification
"""

_BOND_ETF_SQL = """
    SELECT DISTINCT code FROM stats.sec_classification
    WHERE type = 'etf' AND is_active AND industry_id = ANY($1)
"""

_PE_SQL = """
    SELECT sec_type, code, latest_pe, latest_dividend_yield
    FROM analysis.pe_codes
"""

_INDEX_VOL_SQL = """
    SELECT DISTINCT ON (code) code, date, hv_252
    FROM analysis.volatility
    WHERE sec_type = 1 AND hv_252 IS NOT NULL
    ORDER BY code, date DESC
"""

_TAIL_CLOSES_SQL = """
    SELECT code, close
    FROM (
        SELECT code, date, close,
               row_number() OVER (PARTITION BY code ORDER BY date DESC) AS rn
        FROM {table}
        WHERE close IS NOT NULL AND code = ANY($1)
    ) t
    WHERE rn <= $2
    -- each code's tail oldest-first: the frame arrives pre-sorted
    -- (code, date) so the grouped kernels never re-sort (and no
    -- object-date column ever rides the frame)
    ORDER BY code, rn DESC
"""

_BASIC_STATS_TABLE = {
    "index": "stats.index_basic_stats",
    "etf": "stats.etf_basic_stats",
    "stock": "stats.stock_basic_stats",
}


def _trailing_vol(closes: pd.DataFrame, params: PortfolioClassifyParams) -> pd.Series:
    """(code, close) tail frame pre-sorted (code, date) chronologically ->
    per-code latest vol (% annualized).

    The analysis.volatility hv construction verbatim (whole-frame pandas,
    the shared _common.df_utils grouped helpers, one pass): ln close,
    grouped shift for the predecessor, ret_1d = ln_close - ln_close_shift,
    then grouped rolling std (ddof=1, window = ``vol_window_rows``,
    min_periods = ``vol_min_rows`` — a young code reads its longest
    available window; below the floor it reads NaN), annualized
    x sqrt(252) x 100.
    """
    ln_close = np.log(np.where(closes["close"] > 0.0, closes["close"], np.nan))
    closes = closes.assign(ln_close=ln_close)
    grouped_shift(closes, ["code"], "ln_close",
                  out_names="ln_close_shift", periods=1, sort=False)
    closes["ret_1d"] = closes["ln_close"] - closes["ln_close_shift"]
    std = grouped_rolling_agg(
        closes, ["code"], "ret_1d", params.vol_window_rows,
        min_periods=params.vol_min_rows, agg="std", ddof=1, sort=False)
    closes = closes.assign(vol_ann=std * math.sqrt(252.0) * 100.0)
    out = closes[["code", "vol_ann"]]
    return out.dropna(subset=["vol_ann"]).groupby("code", as_index=False)["vol_ann"].last()


class PortfolioClassifier:
    """Classifies the portfolio universe into the 4 categories and upserts
    ``strategy.portfolio_classification``."""

    def __init__(
        self,
        conn,
        read_conn=None,
        params: PortfolioClassifyParams = CLASSIFY_PARAMS,
        mode: int = MODE_SINGLETON,
    ) -> None:
        self.conn = conn
        self.read_conn = read_conn or conn
        self.params = params
        self.mode = mode

    # -- date guard --------------------------------------------------------

    async def classified_today(self, sec_types: tuple[str, ...]) -> set[str]:
        """The sec_types whose classification is already current today (the
        singleton run hook re-runs classification once per day per
        sec_type unless --force).

        The guard reads ``classified_date`` — the date the classification
        was COMPUTED, written by every upsert. It read ``max(updated_at)``
        before 2026-12-14, but the shared bulk upsert's DO UPDATE sets
        only the row payload's columns and the payload carries no
        ``updated_at``, so that column kept its insert-time default and
        the guard never passed: all 3,825 rows were re-classified on
        every singleton invocation (13-14 s each; ``classified_date``
        current, ``updated_at`` four days stale — the 2026-12-14 probe)."""
        rows = await self.conn.fetch(
            """
            SELECT sec_type, max(classified_date) AS d
            FROM strategy.portfolio_classification
            WHERE mode = $1 AND sec_type = ANY($2)
            GROUP BY sec_type
            """,
            self.mode, list(sec_types),
        )
        today = date.today()
        return {r["sec_type"] for r in rows if r["d"] == today}

    # -- entry -------------------------------------------------------------

    async def classify(
        self,
        sec_types: tuple[str, ...] = EQUITY_SEC_TYPES + ("debt",),
        codes_by_st: dict[str, list[str]] | None = None,
    ) -> int:
        """Classify + upsert each sec_type's slice. ``codes_by_st`` narrows
        a sec_type's universe to the passed codes (the run scope) — an
        absent entry = the full data-driven universe. Returns rows written.
        """
        n_total = 0
        for st in sec_types:
            codes = (codes_by_st or {}).get(st)
            n_total += await self._classify_sec_type(st, codes)
        return n_total

    async def _classify_sec_type(self, sec_type: str, codes: list[str] | None) -> int:
        if sec_type == "debt":
            rows = await self._debt_rows(codes)
        else:
            rows = await self._equity_rows(sec_type, codes)
        if not rows:
            logger.info("[%s] no universe codes — nothing classified", sec_type)
            return 0
        payloads = [r.model_dump() for r in rows]
        n = await bulk_upsert_async(
            self.conn, TABLE, payloads,
            key_columns=["mode", "sec_type", "code"],
        )
        # A code that left the universe (delisted / out of the important
        # scope with no remaining run) loses its row.
        kept = [r.code for r in rows]
        await self.conn.execute(
            f"DELETE FROM {TABLE} WHERE mode = $1 AND sec_type = $2 "
            "AND NOT (code = ANY($3))",
            self.mode, sec_type, kept,
        )
        cats = {}
        for r in rows:
            cats[r.category] = cats.get(r.category, 0) + 1
        logger.info("[%s] classified %d code(s) %s", sec_type, n, cats)
        return n

    # -- row builders ------------------------------------------------------

    async def _debt_rows(self, codes: list[str] | None) -> list[PortfolioClassificationRow]:
        universe = await self.conn.fetch(_UNIVERSE_SQL["debt"])
        uni_codes = [r["code"] for r in universe]
        if codes is not None:
            wanted = set(codes)
            uni_codes = [c for c in uni_codes if c in wanted]
        curve_sector = {
            r["code"]: r["sector_id"]
            for r in await self.read_conn.fetch(_CURVE_SECTOR_SQL)
        }
        rows: list[PortfolioClassificationRow] = []
        for code in uni_codes:
            # The code grammar is <curve>_<tenor> where the curve ITSELF may
            # carry underscores (mtn_aaa_3y, lgbv_aa_2_10y) — the curve key
            # is everything before the LAST underscore.
            sector = curve_sector.get(code.rsplit("_", 1)[0])
            if sector in DEBT_TREASURY_CURVE_SECTORS:
                cat = CATEGORY_TREASURY
            elif sector in DEBT_CREDIT_CURVE_SECTORS:
                cat = CATEGORY_CREDIT
            else:
                # an unregistered curve cannot claim a debt bucket
                continue
            rows.append(PortfolioClassificationRow(
                mode=self.mode, sec_type="debt", code=code,
                category=cat, classified_date=date.today(),
            ))
        return rows

    async def _equity_rows(
        self, sec_type: str, codes: list[str] | None,
    ) -> list[PortfolioClassificationRow]:
        universe = await self.read_conn.fetch(_UNIVERSE_SQL[sec_type])
        uni_codes = [r["code"] for r in universe]
        if codes is not None:
            wanted = set(codes)
            uni_codes = [c for c in uni_codes if c in wanted]
        if not uni_codes:
            return []

        frame = pd.DataFrame({"code": uni_codes, "sec_type": sec_type})

        # volatility: indices read the nightly panel; ETFs / stocks compute
        # the same statistic off the closes tail (analysis.volatility runs
        # index-only today)
        if sec_type == "index":
            vol_rows = await self.read_conn.fetch(_INDEX_VOL_SQL)
            vol = pd.DataFrame(
                [(r["code"], float(r["hv_252"])) for r in vol_rows],
                columns=["code", "vol_ann"],
            )
        else:
            closes = await self.read_conn.fetch(
                _TAIL_CLOSES_SQL.format(table=_BASIC_STATS_TABLE[sec_type]),
                uni_codes, self.params.vol_window_rows + 1,
            )
            closes_df = pd.DataFrame(
                [(r["code"], float(r["close"])) for r in closes],
                columns=["code", "close"],
            )
            vol = _trailing_vol(closes_df, self.params)
        frame = frame.merge(vol, on="code", how="left")

        # valuation summary (PE + dividend yield; 0 etf / 1 index / 2 stock)
        pe_st = PE_CODES_SEC_TYPE[sec_type]
        pe_rows = await self.read_conn.fetch(_PE_SQL)
        pe = pd.DataFrame(
            [(r["code"], float(r["latest_pe"]) if r["latest_pe"] is not None else None,
              float(r["latest_dividend_yield"]) if r["latest_dividend_yield"] is not None else None)
             for r in pe_rows if r["sec_type"] == pe_st],
            columns=["code", "pe", "div_yield"],
        )
        frame = frame.merge(pe, on="code", how="left")

        # cross-sectional percentiles WITHIN the sec_type's classified
        # universe; missing PE contributes the median prior
        frame["vol_pctile"] = frame["vol_ann"].rank(pct=True)
        frame["pe_pctile"] = frame["pe"].rank(pct=True)
        pe_used = frame["pe_pctile"].fillna(self.params.missing_pe_pctile)
        vol_used = frame["vol_pctile"]
        score = 0.5 * (1.0 - vol_used) + 0.5 * (1.0 - pe_used)
        is_defensive = score >= self.params.defensive_score_threshold
        frame["category"] = np.where(is_defensive, CATEGORY_DEFENSIVE, CATEGORY_HIGH_VOL)

        # bond ETFs route to the DEBT buckets first (classification-driven
        # override — a treasury bond ETF is not an equity holding)
        if sec_type == "etf":
            treasury = {
                r["code"] for r in await self.read_conn.fetch(
                    _BOND_ETF_SQL, sorted(DEBT_TREASURY_ETF_INDUSTRIES))
            }
            credit = {
                r["code"] for r in await self.read_conn.fetch(
                    _BOND_ETF_SQL, sorted(DEBT_CREDIT_ETF_INDUSTRIES))
            }
            frame["category"] = np.where(
                frame["code"].isin(treasury), CATEGORY_TREASURY,
                np.where(frame["code"].isin(credit), CATEGORY_CREDIT,
                         frame["category"]),
            )

        today = date.today()
        rows: list[PortfolioClassificationRow] = []
        records = sanitize_for_db_insert(
            frame[["code", "vol_ann", "vol_pctile", "pe", "pe_pctile", "div_yield"]],
            numeric_cols=["vol_ann", "vol_pctile", "pe", "pe_pctile", "div_yield"],
        )
        for rec, cat in zip(records, frame["category"].tolist()):
            rows.append(PortfolioClassificationRow(
                mode=self.mode, sec_type=sec_type, code=rec["code"],
                category=int(cat),
                vol_ann=rec["vol_ann"], vol_pctile=rec["vol_pctile"],
                pe=rec["pe"], pe_pctile=rec["pe_pctile"],
                div_yield=rec["div_yield"], classified_date=today,
            ))
        return rows
