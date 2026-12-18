"""analysis.smallcap_rotation.store — the write boundary.

The table is small (~1700 rows total): every write rides the upsert
rung (``bulk_upsert_async``) — no COPY machinery. The force mode
purges the whole table first (``chunked_purge_async`` — the ONE-CALL
form of the bulk-delete rule), then upserts the full frame.
"""
from _common.db_commons import bulk_upsert_async, chunked_purge_async

from analysis.smallcap_rotation import config


class RotationStore:
    """Upsert / purge for analysis.smallcap_rotation (PK: date)."""

    TABLE = config.TABLE
    KEY_COLUMNS = ["date"]

    async def purge(self, conn) -> int:
        """Whole-table delete (the force mode's only purge scope — the
        table is ONE series)."""
        return await chunked_purge_async(
            conn, self.TABLE,
            where_sql="date IS NOT NULL",
            key_column="date",
        )

    async def upsert(self, conn, rows: list[dict]) -> int:
        return await bulk_upsert_async(
            conn, self.TABLE, rows, self.KEY_COLUMNS)
