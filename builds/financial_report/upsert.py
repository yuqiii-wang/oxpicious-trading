"""DB writers for builds.financial_report.

Three targets:
  1. stats.sec_holder_positions — one row per (code, report_date,
     list_type, rank); incremental missing-key fill (DB-first query) or
     --force purge-by-scope + reload.
  2. stats.sec_holders — the holder entity registry (upsert; types
     never downgrade from a classified code back to NULL — they are
     DERIVED from database/sec_statics/holder_type_rules.json and
     re-derived by builds/financial_report/reclassify.py; rows without a
     position row are pruned — the registry exists because the position
     rows name it).
  3. stats.stock_report_dividends — the stock reports' dividend facts
     (plan / implementation / annual summary), one row per
     (code, dividend_year, kind, seq); same incremental/force contract.

Every statement lives in the SQL trees, none inline: the reads are view
templates under database/sql_views/builds/financial_report/upsert/, the
purges / the registry upsert / the prune are write actions under
database/sql_writes/builds/financial_report/upsert/ (plain ``$n``
placeholders, re-read on edit), and the bulk row upserts ride the
_common.db_commons helpers. The registry-side reads / writes of the type
pass (holder_natures view, the bulk re-type upsert, the position-row
mirror) ride this class too.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from _common.build_commons import bulk_upsert_async
from _common.sql_views import frag, render_sql_view
from _common.sql_writes import load_sql_write, render_sql_write

logger = logging.getLogger(__name__)

# the SQL tree locations (view templates / write actions mirror this module)
_VIEWS = "builds/financial_report/upsert/"
_ACTIONS = "builds/financial_report/upsert/"

POSITIONS_COLS = [
    "code", "sec_type", "report_date", "list_type", "rank", "holder_id",
    "holder_name", "holder_nature", "holder_type", "sub_type", "is_self",
    "hold_shares", "hold_ratio_pct", "source",
]

DIVIDEND_COLS = [
    "code", "dividend_year", "kind", "seq", "per_10_cash",
    "bonus_shares_per_10", "conversion_per_10", "total_cash",
    "payout_ratio_pct", "record_date", "ex_date", "pay_date", "source",
    "report_date",
]


def _tag_count(tag: str) -> int:
    """The row count of a completion tag (``DELETE 12`` → 12)."""
    return int(tag.rsplit(" ", 1)[-1])


# the distinct reports a holder must appear in for its name to vouch for a
# wrapped line during extraction (HolderExtractor's known names): two —
# one report alone may carry a garbled parse
KNOWN_NAME_MIN_REPORTS = 2


class HolderUpsert:
    """Conn-scoped DB writers for the holder domain (one asyncpg conn)."""

    def __init__(self, conn) -> None:
        self.conn = conn

    async def existing_position_keys(
        self, sources: Iterable[str],
    ) -> Set[Tuple[str, object, int, int]]:
        """(code, report_date, list_type, rank) keys already present for
        the given sources — the incremental skip set."""
        view = render_sql_view(_VIEWS + "existing_position_keys",
                               sources=list(sources))
        rows = await self.conn.fetch(view.sql, *view.params)
        return {(r["code"], r["report_date"], r["list_type"], r["rank"])
                for r in rows}

    async def existing_report_dates(self) -> Set[Tuple[str, object]]:
        """(code, report_date) pairs already present — the per-report
        incremental skip set (a report is re-parsed only when a row is
        missing from it)."""
        view = render_sql_view(_VIEWS + "existing_report_dates")
        rows = await self.conn.fetch(view.sql)
        return {(r["code"], r["report_date"]) for r in rows}

    async def load_holder_registry(self) -> Dict[str, Dict[str, Any]]:
        """{holder_id: {name, type, sub_type, aliases}} — the registry
        cache the matcher resolves against."""
        view = render_sql_view(_VIEWS + "holder_registry")
        rows = await self.conn.fetch(view.sql)
        return {
            r["holder_id"]: {
                "name": r["name"], "type": r["type"],
                "sub_type": r["sub_type"],
                "aliases": list(r["aliases"] or []),
            }
            for r in rows
        }

    async def load_known_names(self, min_reports: int = KNOWN_NAME_MIN_REPORTS
                               ) -> List[str]:
        """The holder ids at least ``min_reports`` distinct reports print —
        the KNOWN names the extractor matches a report's wrapped name lines
        against (a line that starts one of these opens a holder of its
        own). Read before a --force purge empties the position rows the
        count runs over: the state the previous build left is what vouches."""
        view = render_sql_view(_VIEWS + "holder_known_names",
                               min_reports=min_reports)
        rows = await self.conn.fetch(view.sql, *view.params)
        return [r["holder_id"] for r in rows]

    async def purge_scope(self, sources: List[str],
                          codes: Optional[List[str]] = None) -> int:
        """--force support: purge the rows of the given sources, scoped to
        ``codes`` (the discovered reports' DB-format codes) when the run
        was narrowed — a --codes --force probe must not wipe the other
        codes' rows of the same source. The count of rows purged."""
        if codes:
            write = render_sql_write(
                _ACTIONS + "sec_holder_positions/purge_scope", sources, codes)
        else:
            write = render_sql_write(
                _ACTIONS + "sec_holder_positions/purge_sources", sources)
        tag: str = await self.conn.execute(write.sql, *write.params)
        return _tag_count(tag)

    async def write_positions(self, rows: List[Dict[str, Any]]) -> None:
        """Upsert one batch of sec_holder_positions rows (dicts — the
        helper takes the ordered key union)."""
        if not rows:
            return
        inserted = await bulk_upsert_async(
            self.conn, "stats.sec_holder_positions", rows,
            key_columns=["code", "report_date", "list_type", "rank"],
        )
        logger.info("[positions] wrote %d rows", inserted)

    async def write_holders(self, rows: List[Dict[str, Any]]) -> None:
        """Upsert the holder registry rows (a prior non-NULL type/sub_type
        never downgrades to NULL — the NULL-typed new entity only fills
        when the stored value IS NULL)."""
        if not rows:
            return
        upserts = [
            (r["holder_id"], r["name"], r["type"], r["sub_type"],
             r["aliases"])
            for r in rows
        ]
        await self.conn.executemany(
            load_sql_write(_ACTIONS + "sec_holders/upsert"), upserts)
        logger.info("[holders] registry upserts: %d", len(upserts))

    async def prune_unreferenced_holders(self) -> int:
        """Delete the registry rows no position row references (stale keys
        a re-keying or a --force reload left behind); the count pruned."""
        write = render_sql_write(_ACTIONS + "sec_holders/prune_unreferenced")
        tag: str = await self.conn.execute(write.sql)
        pruned = _tag_count(tag)
        if pruned:
            logger.info("[holders] pruned %d registry rows without a "
                        "position row", pruned)
        return pruned

    # ------------------------------------------------------------------
    # the type pass (builds/financial_report/reclassify.py)
    # ------------------------------------------------------------------
    async def load_holder_records(
        self, holder_ids: Optional[Iterable[str]] = None,
    ) -> List[Dict[str, Any]]:
        """The registry rows + each holder's observed natures (the
        holder_natures view): every holder, or only ``holder_ids``."""
        view = render_sql_view(
            _VIEWS + "holder_natures",
            scope_pred=frag(
                "" if holder_ids is None
                else "WHERE h.holder_id = ANY($1::text[])"),
        )
        rows = await self.conn.fetch(
            view.sql, *([] if holder_ids is None else [list(holder_ids)]))
        return [dict(row) for row in rows]

    async def retype_holders(self, rows: List[Dict[str, Any]]) -> int:
        """Upsert the re-typed registry rows (dicts carrying holder_id /
        name / type / sub_type / aliases — the helper takes the ordered
        key union)."""
        if not rows:
            return 0
        return await bulk_upsert_async(
            self.conn, "stats.sec_holders", rows, key_columns=["holder_id"],
        )

    async def mirror_position_types(self, holder_ids: List[str]) -> int:
        """Copy the registry's type / sub_type onto the holders' position
        rows (only rows that differ); the count of rows rewritten."""
        if not holder_ids:
            return 0
        write = render_sql_write(
            _ACTIONS + "sec_holder_positions/mirror_holder_type", holder_ids)
        tag: str = await self.conn.execute(write.sql, *write.params)
        return _tag_count(tag)


class DividendUpsert:
    """Conn-scoped DB writers for the stock-report dividend domain
    (stats.stock_report_dividends; one asyncpg conn)."""

    def __init__(self, conn) -> None:
        self.conn = conn

    async def existing_report_dates(self) -> Set[Tuple[str, object]]:
        """(code, report_date) pairs already present — the per-report
        incremental skip set (union with the holders' set: a report is
        re-parsed when EITHER output is missing it)."""
        view = render_sql_view(_VIEWS + "dividend_report_dates")
        rows = await self.conn.fetch(view.sql)
        return {(r["code"], r["report_date"]) for r in rows}

    async def purge_scope(self, sources: List[str],
                          codes: Optional[List[str]] = None) -> int:
        """--force support: purge the dividend rows of the given corpus
        sources (scoped to ``codes`` when the run was narrowed). The
        count of rows purged."""
        if codes:
            write = render_sql_write(
                _ACTIONS + "stock_report_dividends/purge_scope",
                sources, codes)
        else:
            write = render_sql_write(
                _ACTIONS + "stock_report_dividends/purge_sources", sources)
        tag: str = await self.conn.execute(write.sql, *write.params)
        return _tag_count(tag)

    async def write_dividends(self, rows: List[Dict[str, Any]]) -> None:
        """Upsert one batch of stock_report_dividends rows (dicts in
        DIVIDEND_COLS order — the helper takes the ordered key union)."""
        if not rows:
            return
        inserted = await bulk_upsert_async(
            self.conn, "stats.stock_report_dividends", rows,
            key_columns=["code", "dividend_year", "kind", "seq"],
        )
        logger.info("[dividends] wrote %d rows", inserted)
