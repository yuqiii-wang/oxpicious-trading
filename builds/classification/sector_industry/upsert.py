"""DB-upsert orchestrator.

Upserts the classification state to stats.sec_classification +
stats.sec_index_tags, delegating each leaf's rows to its own upsert module in
hierarchy order:

    indices (sec_classification type='index' + sec_index_tags)
      → etfs   (sec_classification type='etf')
      → stocks (sec_classification type='stock')

Labels (sector_label, industry_label, industry_slug) are DENORMALIZED onto
every sec_classification row by looking them up from the in-memory catalog
at upsert time (in each leaf upsert module).  No separate catalog table is
needed — the former stats.sec_sector_industry_map has been DROPPED.

NOTE: stats.sec_issuers is no longer upserted here — it has been MOVED to
builds.sec_info (``python -m builds.sec_info``).  The in-memory issuer
matchers (load_issuers + build_issuer_matchers + match_etf_issuer) are still
used above this layer to populate the logical sec_classification.issuer_id
reference; no DB sec_issuers table is needed at classification time.

``force`` — when True, truncates stats.sec_classification entirely before
upserting, removing stale rows (e.g. ETFs no longer in the CSV, indices no
longer in the JSON).  When False (default), existing index/ETF rows are
upserted in place (stale rows preserved).  sec_index_tags is always
truncated + rebuilt (needed for correctness when JSON is hand-edited).
Stock rows are always DELETEd + re-inserted (the set of qualifying indices
can change between runs).  monitor.src_data_audit follows the same
force semantics (truncated in force mode, upserted in place otherwise).

After all leaf upserts, ``_update_is_active`` recomputes the ``is_active``
flag for every row from the identity tables (index/stock/etf_identity):
a security is active iff it has >=1 record in the trailing 365 days.
"""
from __future__ import annotations

import datetime
from typing import Any, Dict

from _common.build_commons import truncate_table_async

from builds.classification.sector_industry.index.upsert import (
    upsert_index_tags,
    upsert_indices,
)
from builds.classification.sector_industry.index.etf.upsert import upsert_etfs
from builds.classification.sector_industry.index.stock.upsert import upsert_stocks
from builds.classification.sector_industry.src_data_audit import upsert_src_data_audit

import logging
logger = logging.getLogger(__name__)


# Trailing window for the is_active check: a security is active iff it has
# >=1 record in its identity table within the last IS_ACTIVE_LOOKBACK_DAYS days.
IS_ACTIVE_LOOKBACK_DAYS = 365


# (sec_type, identity_table) pairs used to derive is_active.  index and etf
# codes are bare 6-digit; stock codes carry the .SZ/.SS exchange suffix — in
# every case sec_classification.code matches the identity-table code directly.
_IDENTITY_TABLES = (
    ("index", "stats.index_identity"),
    ("stock", "stats.stock_identity"),
    ("etf", "stats.etf_identity"),
)


class SectorIndustryUpsert:
    """Conn-scoped DB-upsert orchestrator for the classification state.

    Code motion of the former module-level conn-first functions: each keeps
    its name, SQL, sequencing, and log lines — the ``conn`` parameter became
    ``self.conn``. The leaf upsert modules (index / etf / stock) stay
    function-based (per plan), and the lookback / identity-table constants
    stay module-level.
    """

    def __init__(self, conn) -> None:
        self.conn = conn

    async def upsert_to_db(
        self,
        state: Dict[str, Any],
        verbose: bool = True,
        force: bool = False,
    ) -> None:
        """Upsert the classification state to the DB (orchestrates the leaf upserts)."""
        catalog = state["catalog"]

        # --- 0. Force mode: truncate sec_classification to remove stale rows ---
        if force:
            if verbose:
                logger.info(f"    [DB] Force mode: truncating stats.sec_classification...")
            await truncate_table_async(self.conn, "stats.sec_classification")

        # --- 0. Migrate old NULL parent_index_code → '' (new NOT NULL schema) ---
        # Idempotent: no-op once all rows have been migrated.
        await self.conn.execute(
            "UPDATE stats.sec_classification SET parent_index_code = '' "
            "WHERE parent_index_code IS NULL"
        )

        # NOTE: stats.sec_issuers is now populated by builds.sec_info (run separately).
        # The logical sec_classification.issuer_id reference is matched in-memory
        # above this layer (build_issuer_matchers + match_etf_issuer), so no DB
        # sec_issuers row needs to exist at classification time.

        # --- 1. Upsert indices + index tags ---
        await upsert_indices(self.conn, catalog, state["indices"], verbose=verbose)
        await upsert_index_tags(self.conn, state["indices"], verbose=verbose)

        # --- 2. Upsert ETFs ---
        await upsert_etfs(self.conn, catalog, state["etfs"], verbose=verbose)

        # --- 3. Upsert stocks ---
        await upsert_stocks(self.conn, catalog, state["stocks"], verbose=verbose)

        # --- 4. Upsert the source-data coverage audit (monitor.src_data_audit) ---
        await upsert_src_data_audit(self.conn, state, verbose=verbose, force=force)

        # --- 5. Recompute is_primary_exchange from exchange (derived column) ---
        await self._update_is_primary_exchange(verbose=verbose)

        # --- 6. Recompute is_active from identity tables (trailing 1 year) ---
        await self._update_is_active(verbose=verbose)

    async def _update_is_primary_exchange(self, verbose: bool = True) -> None:
        """Recompute stats.sec_classification.is_primary_exchange from exchange.

        Derived column — ALWAYS generated by this rule (never set manually):
          SS / STAR / SZ / GEM / BJ  -> TRUE   (Greater-China primary exchanges)
          HK / OVERSEAS              -> FALSE  (cross-border / non-Greater-China)
          NULL / unrecognized        -> NULL   (synthetic DUMMY indices)

        Mirrors the ``_is_primary_exchange`` helper in
        sector_industry/exchange.py (the Python-side source of truth).  Runs as
        a post-upsert single UPDATE so every row — including stock rows that
        bypassed ON CONFLICT via DELETE+INSERT and any pre-existing rows in
        non-force mode — is re-derived from its final ``exchange`` value.
        """
        await self.conn.execute("""
        UPDATE stats.sec_classification
           SET is_primary_exchange = CASE
                WHEN exchange IN ('SS', 'STAR', 'SZ', 'GEM', 'BJ') THEN TRUE
                WHEN exchange IN ('HK', 'OVERSEAS') THEN FALSE
                ELSE NULL
           END
    """)
        if verbose:
            row = await self.conn.fetchrow(
                "SELECT COUNT(*) FILTER (WHERE is_primary_exchange) AS primary_ex, "
                "COUNT(*) FILTER (WHERE is_primary_exchange IS FALSE) AS cross_border, "
                "COUNT(*) FILTER (WHERE is_primary_exchange IS NULL) AS null_ex "
                "FROM stats.sec_classification")
            logger.info(f"    [DB] is_primary_exchange: {row['primary_ex']:,} primary, "
                  f"{row['cross_border']:,} cross-border, {row['null_ex']:,} NULL")

    async def _update_is_active(self, verbose: bool = True) -> None:
        """Recompute stats.sec_classification.is_active from identity tables.

        A security is active iff it has >=1 record in the trailing
        IS_ACTIVE_LOOKBACK_DAYS days in its identity table:
            index → stats.index_identity   (code = bare 6-digit)
            stock → stats.stock_identity   (code = with .SZ/.SS suffix)
            etf   → stats.etf_identity     (code = bare 6-digit)
        Dummy indices (is_dummy=TRUE) are always active — they are synthetic
        parents for orphan ETFs and have no identity records of their own.
        Everything else (delisted ETFs, dead indices, old stocks with no recent
        data) is marked inactive.
        """
        threshold = datetime.date.today() - datetime.timedelta(
            days=IS_ACTIVE_LOOKBACK_DAYS)

        # Reset all rows to inactive, then mark active based on recent records.
        await self.conn.execute("UPDATE stats.sec_classification SET is_active = FALSE")

        # Dummy indices are synthetic parents — always active.
        await self.conn.execute(
            "UPDATE stats.sec_classification SET is_active = TRUE "
            "WHERE is_dummy = TRUE")

        for sec_type, identity_table in _IDENTITY_TABLES:
            await self.conn.execute(f"""
            UPDATE stats.sec_classification sc
               SET is_active = TRUE
              FROM (
                    SELECT code
                      FROM {identity_table}
                     WHERE date >= $1::date
                     GROUP BY code
                   ) recent
             WHERE sc.code = recent.code
               AND sc.type = $2
        """, threshold, sec_type)

        if verbose:
            row = await self.conn.fetchrow(
                "SELECT COUNT(*) FILTER (WHERE is_active) AS active, "
                "COUNT(*) AS total FROM stats.sec_classification")
            logger.info(f"    [DB] is_active: {row['active']:,}/{row['total']:,} rows "
                  f"active (threshold {threshold.isoformat()})")
