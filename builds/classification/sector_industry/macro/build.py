"""Macro classification leaf — US + Global + CN Macro series into
stats.macro_classification.

The macro sibling of the index / etf / stock leaves (a much smaller one):
the universe is ENUMERATED in the hand-editable static JSON
``database/sec_statics/macro_classification.json`` (read via
``database.sec_statics.macro_classification_store`` — no keyword rules, no
shard tree, no tags). The CN branch (L1 sector ``CN`` 中国宏观) is the
PBoC policy side — what the PBoC does: administered rates and open-market
operations, defined once in ``stats.v_cn_macro_series`` (each CN code IS
its source column). The build:

  1. Loads the JSON (catalog + items — the authoritative classification).
  2. Fetches live coverage (first_date / last_date / n_days) per series
     over ``stats.v_macro_series_identity`` — the macro universe's ONE
     identity view, every backing table already unioned there (the
     sql_views template ``builds/classification/sector_industry/macro/
     coverage``).
  3. Denormalizes the catalog labels onto every row, derives sort_order
     from the JSON declaration order and is_active from the trailing-365d
     coverage (the sec_classification is_active semantics), and upserts to
     stats.macro_classification (force = truncate first).

Refuses an item whose (sector_id, industry_id) has no catalog entry —
denormalized labels are the nav tree's only label source (the
builds.bond curve-identity precedent of refusing unclassified curves).
"""
from __future__ import annotations

import datetime
from typing import Any, Dict, List, Optional

from _common.build_commons import bulk_upsert_async, truncate_table_async
from _common.labels import MACRO_SOURCE_CODE
from _common.sql_views import render_sql_view
from database.sec_statics.macro_classification_store import load_macro_classification

import logging
logger = logging.getLogger(__name__)

TABLE = "stats.macro_classification"
COVERAGE_VIEW = "builds/classification/sector_industry/macro/coverage"
IS_ACTIVE_LOOKBACK_DAYS = 365


class MacroClassificationBuilder:
    """Static JSON + live coverage -> stats.macro_classification.

    ``conn`` is the build's asyncpg connection (the ClassificationBuild
    lifecycle owns it — opened only when not --no-db, so a --no-db run
    simply skips this leaf).
    """

    def __init__(self, conn) -> None:
        self.conn = conn

    async def run(self, *, verbose: bool = True, force: bool = False) -> None:
        state = load_macro_classification()
        if state is None:
            logger.warning(
                "    [MACRO] database/sec_statics/macro_classification.json "
                "missing or malformed — stats.macro_classification left untouched")
            return
        rows = await self._build_rows(state["catalog"], state["items"])
        if force:
            if verbose:
                logger.info(f"    [MACRO] Force mode: truncating {TABLE}...")
            await truncate_table_async(self.conn, TABLE)
        inserted = await bulk_upsert_async(self.conn, TABLE, rows, ["code"])
        if verbose:
            logger.info(f"    [MACRO] Upserted {inserted:,} macro series rows into {TABLE}")

    # ------------------------------------------------------------------
    # Row assembly — static classification x live coverage
    # ------------------------------------------------------------------
    async def _build_rows(self, catalog: Dict[str, Any],
                          items: Dict[str, Any]) -> List[Dict[str, Any]]:
        """One stats.macro_classification row per JSON item, labels from the
        catalog, coverage from the backing stats tables, sort_order from the
        JSON declaration order."""
        coverage = await self._fetch_coverage()
        today = datetime.date.today()
        active_floor = today - datetime.timedelta(days=IS_ACTIVE_LOOKBACK_DAYS)

        rows: List[Dict[str, Any]] = []
        for sort_order, (code, item) in enumerate(items.items()):
            sector = catalog.get(item["sector_id"])
            if sector is None:
                raise RuntimeError(
                    f"macro item {code!r} names sector_id {item['sector_id']!r} "
                    f"with no catalog entry (database/sec_statics/"
                    f"macro_classification.json)")
            industry = sector.get("industries", {}).get(item["industry_id"])
            if industry is None:
                raise RuntimeError(
                    f"macro item {code!r} names industry_id {item['industry_id']!r} "
                    f"with no catalog entry under {item['sector_id']!r} "
                    f"(database/sec_statics/macro_classification.json)")
            source_code = MACRO_SOURCE_CODE.get(item.get("macro_source", ""))
            if source_code is None:
                raise RuntimeError(
                    f"macro item {code!r} names macro_source {item.get('macro_source')!r} "
                    f"— not a static.label_dim 'macro_source' label")
            cov = coverage.get(code)
            last_date = self._parse_date(cov.get("last_date") if cov else None)
            rows.append({
                "code": code,
                "name": item.get("name", ""),
                "sector_id": item["sector_id"],
                "sector_label": sector["label"],
                "industry_id": item["industry_id"],
                "industry_label": industry["label"],
                "industry_slug": industry["slug"],
                "is_industry_not_strategy": True,
                "macro_source": source_code,
                "unit": item.get("unit", ""),
                "sort_order": sort_order,
                "first_date": self._parse_date(cov.get("first_date") if cov else None),
                "last_date": last_date,
                "n_days": int(cov["n_days"]) if cov else 0,
                "is_active": last_date is not None and last_date >= active_floor,
            })
        return rows

    async def _fetch_coverage(self) -> Dict[str, Dict[str, Any]]:
        """Per-series coverage off the backing stats tables (the sql_views
        template — never inline SQL)."""
        view = render_sql_view(COVERAGE_VIEW)
        db_rows = await self.conn.fetch(view.sql, *view.params)
        return {r["code"]: dict(r) for r in db_rows}

    @staticmethod
    def _parse_date(raw: Optional[str]) -> Optional[datetime.date]:
        if not raw:
            return None
        return datetime.date.fromisoformat(str(raw)[:10])
