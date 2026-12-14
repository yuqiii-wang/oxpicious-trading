"""SSE stream IO — CSV archive writer and DB upsert / connection helpers.

Shared by the stock flow (``_stock.py``) and the index flow (``_index.py``).
``write_snapshot_csv`` appends each polled snapshot to a daily CSV file under
``temps/<subdir>/``; ``StreamIo.load_bars`` upserts identity rows (FK parent)
then intraday bars for one asset type.

The former module-level conn-first helpers are grouped as methods of
:class:`StreamIo` (the conn-scoped IO scope): the daemon constructs one
instance and passes it around. The DB connection itself stays an EXPLICIT
per-call argument (never instance state) — the streaming loop rebinds its
``conn`` from ``_ensure_conn`` / ``_recover_conn`` returns when a session
breaks, and that recovery flow must not move into a hidden attribute.
``write_snapshot_csv`` stays module-level (pure file writer — no conn, no
state) so ``_options`` can reuse it without instance plumbing;
``_prepopulate_finished_codes`` is a staticmethod for the same reason (the
per-flow wrappers in ``_stock.py`` / ``_etf.py`` / ``_index.py`` call it
directly).
"""
from __future__ import annotations

import asyncio
import csv
from datetime import datetime, time
from pathlib import Path
from typing import List, Optional

from downloads._common import (
    resolve_out_dir,
    setup_logger,
)
from _common.db_commons import (
    bulk_upsert,
    get_db_connection,
)

from ._ledger import IntradayBarProgress
from ._model import AssetStream, CSV_COLUMNS, CLOSE_TIME

logger = setup_logger("stream_sse")


class StreamIo:
    """Conn-scoped IO scope for the SSE stream — the former module-level
    conn-first helpers of ``_io.py`` (connection recovery, identity+bar
    upserts, intraday completeness / progress reads, finished-codes
    prepopulation) grouped as one object. Stateless: every WRITER method
    takes the live ``conn`` explicitly so the daemon's
    reconnect-and-rebind flow is preserved verbatim. The progress reads
    are the exception: they render the shared sql_view template (asyncpg
    ``$n`` placeholders) and therefore run on their own asyncpg primary
    connection — see ``_fetch_progress_row_async``.
    """

    @staticmethod
    def _prepopulate_finished_codes(
        conn,
        trade_date,
        finished_codes: set,
        table: str = "stats.stock_intraday_5min",
        exchange_filter: Optional[str] = "SS",
    ) -> None:
        """Query an intraday table to find securities that already have a 15:00
        bar for trade_date. Their bare codes are added to finished_codes.

        This is called at startup to prevent re-processing securities if the
        script restarts after the market has closed.

        ``table`` selects the intraday table (stock vs index). ``exchange_filter``
        restricts to one exchange for stocks ('SS'); pass None for indices
        (index_intraday_5min has no exchange column and codes are already bare).
        """
        query = f"SELECT DISTINCT code FROM {table} WHERE date = %s AND time = %s"
        params: list = [trade_date, CLOSE_TIME]
        if exchange_filter is not None:
            query += " AND exchange = %s"
            params.append(exchange_filter)
        try:
            with conn.cursor() as cur:
                cur.execute(query, tuple(params))
                for r in cur.fetchall():
                    full_code = r[0]
                    # Strip the exchange suffix to get bare code (no-op for
                    # indices and ETFs — already bare).
                    bare = full_code.split(".")[0]
                    finished_codes.add(bare)
        except Exception as e:  # noqa: BLE001
            logger.warning("Failed to pre-populate finished_codes from %s: %s", table, e)

    def _ensure_conn(self, conn):
        """Return a live psycopg connection, reconnecting if closed."""
        if conn is None or getattr(conn, "closed", False):
            logger.info("Reconnecting to database …")
            return get_db_connection()
        return conn

    def _recover_conn(self, conn):
        """Return a writable connection after a failed write, rolling back or
        reconnecting as needed.

        bulk_upsert rolls back its own chunk transaction, but a failed
        executemany can still leave the session holding an aborted transaction
        or a broken connection; without this cleanup one asset's rejected write
        would fail every later asset's write on the same session.
        """
        try:
            conn.rollback()
            return conn
        except Exception:  # noqa: BLE001
            logger.warning("DB session unusable after failed write; reconnecting …")
            try:
                conn.close()
            except Exception:
                pass
            return get_db_connection()

    def load_bars(self, conn, asset: AssetStream, identity_rows: List[dict], bar_rows: List[dict]) -> None:
        """Upsert identity rows (FK parent) then intraday bars for one asset type.

        Dedup identity rows by (date, code) — aggregate_bars emits one identity
        row per bar, so duplicate keys in a single INSERT ... ON CONFLICT raise
        "cannot affect row a second time".
        """
        if identity_rows:
            seen = set()
            uniq = []
            for r in identity_rows:
                k = (r["date"], r["code"])
                if k in seen:
                    continue
                seen.add(k)
                uniq.append(r)
            bulk_upsert(conn, asset.identity_table, uniq, ["date", "code"])
        if bar_rows:
            bulk_upsert(conn, asset.intraday_table, bar_rows, ["date", "code", "time"])
            # advance the completeness ledger per date written — the
            # CSV-backfill guard reads it instead of re-aggregating the
            # intraday table (see _ledger.py); a failed advance only
            # costs one re-verified cycle, so it never breaks the load.
            by_date: dict = {}
            for r in bar_rows:
                by_date.setdefault(r["date"], []).append(r)
            ledger = IntradayBarProgress()
            for d, rows in by_date.items():
                ledger.note_loaded(conn, asset, d, rows)

    @staticmethod
    async def _fetch_progress_row_async(asset, trade_date) -> dict:
        """One render of the shared intraday-progress sql_view template
        on the asyncpg PRIMARY connection (``database/sql_views/downloads/
        stream/sse/price/_io/intraday_progress.sql`` — the poller's
        completeness counts in ONE round trip; moved here 2026-11-21 from
        inline SQL so every caller renders the SAME query, table names
        riding the args per the SQL-first rule).

        asyncpg, not the poller's psycopg session: rendered views carry
        asyncpg-style ``$n`` placeholders, which psycopg's client-side
        binder rejects ('0 placeholders but 3 parameters were passed' —
        the 2026-11-21..26 is_intraday_complete failures, caution
        15213). The PRIMARY, not the read replica: the read checks the
        process's OWN just-written bars, so replica lag would flip
        completeness to False.

        The code column is 'code' on stock/etf/index tables but
        'contract_code' on the options tables (OptionsStream.code_column);
        the exchange column exists only on the stock/etf bar tables, so
        it rides as a fragment reference (literal NULL otherwise) with
        the value still bound.
        """
        from _common.db_commons import get_db_connection_async
        from _common.sql_views import frag, render_sql_view

        code_col = getattr(asset, "code_column", "code")
        exchange = getattr(asset, "exchange", None)
        rendered = render_sql_view(
            "downloads/stream/sse/price/_io/intraday_progress",
            identity_table=frag(asset.identity_table),
            intraday_table=frag(asset.intraday_table),
            code_col=frag(code_col),
            exchange_col=frag("exchange" if exchange is not None else "NULL"),
            exchange=exchange,
            close_time=CLOSE_TIME,
            trade_date=trade_date,
        )
        result = {
            "trade_date": None,
            "n_identity": 0,
            "n_total_codes": 0,
            "max_time": None,
            "n_codes_done": 0,
            "close_reached": False,
        }
        conn = await get_db_connection_async()
        try:
            row = await conn.fetchrow(rendered.sql, *rendered.params)
        finally:
            await conn.close()
        if row is None:
            return result
        keys = ("trade_date", "n_identity", "n_total_codes", "max_time",
                "n_codes_done", "close_reached")
        return {k: row[k] for k in keys}

    @classmethod
    def _fetch_progress_row(cls, asset, trade_date) -> dict:
        """:meth:`_fetch_progress_row_async` behind the poller's
        synchronous flow (the ``big_moves.BigMoveObserver.observe``
        pattern — ``asyncio.run`` per call; the check fires a handful of
        times per trading day, so a fresh event loop per call is fine)."""
        return asyncio.run(cls._fetch_progress_row_async(asset, trade_date))

    def is_intraday_complete(self, asset: AssetStream, trade_date, threshold: float = 0.95,
                             last_window: Optional[time] = None) -> bool:
        """Check if the intraday table already has sufficient bars up to CLOSE_TIME
        for the given trade_date. Returns True if the ratio of distinct codes
        with a CLOSE_TIME bar to total identity codes >= threshold.

        This catches edge cases where only a few codes have 15:00 bars while
        hundreds of others are missing (suspended stocks, partial DB failures).
        A 95% threshold handles suspended stocks gracefully.

        ``last_window``: the CSV's own last 5-min window. On days the source
        stopped before CLOSE_TIME (early halt) the date can never reach
        CLOSE_TIME; once the DB's latest bar reaches ``last_window`` the day
        is complete and the 95% ratio check is skipped — it is meaningless for
        short days, and unattainable in general for indices (identity rows
        cover far more codes than the stream tracks).
        """
        try:
            row = self._fetch_progress_row(asset, trade_date)
            n_total = row["n_total_codes"]
            if n_total == 0:
                return False
            max_time = row["max_time"]
            if max_time is None:
                return False
            if max_time < CLOSE_TIME:
                # Short day (source ended before 15:00): complete once the DB
                # has caught up with the CSV's own last window.
                return last_window is not None and max_time >= last_window

            n_done = row["n_codes_done"]
            ratio = n_done / n_total if n_total > 0 else 0.0
            return ratio >= threshold
        except Exception as e:
            logger.warning("is_intraday_complete(%s) failed: %s", asset.name, e)
            return False

    def get_intraday_progress(self, asset: AssetStream, trade_date) -> dict:
        """Get progress stats for an asset's intraday data for a given date.

        One render of the shared sql_view template (see
        ``_fetch_progress_row``); the returned dict shape is unchanged:

          - n_identity: number of identity rows
          - n_bars: number of intraday bars (at least the close codes)
          - max_time: latest bar time (or None)
          - n_codes_done: number of codes with CLOSE_TIME bar
          - n_total_codes: number of distinct codes in identity table
          - complete: whether the latest bar has reached CLOSE_TIME
        """
        result = {
            "n_identity": 0,
            "n_bars": 0,
            "max_time": None,
            "n_codes_done": 0,
            "n_total_codes": 0,
            "complete": False,
        }
        try:
            row = self._fetch_progress_row(asset, trade_date)
            result["n_identity"] = row["n_identity"]
            if result["n_identity"] == 0:
                return result
            result["n_total_codes"] = row["n_total_codes"]
            result["max_time"] = row["max_time"]
            result["n_codes_done"] = row["n_codes_done"]
            result["n_bars"] = result["n_codes_done"]  # at least
            result["complete"] = row["close_reached"]
        except Exception as e:
            logger.warning("get_intraday_progress(%s) failed: %s", asset.name, e)

        return result


def write_snapshot_csv(
    update_dt: datetime,
    snapshot: dict,
    csv_subdir: str = "sse_intraday",
    csv_prefix: str = "sse_intraday",
    fieldnames: Optional[List[str]] = None,
) -> Path:
    """Append one polled snapshot to the daily CSV file under temps/<subdir>/.

    One file per trading day, named <prefix>_YYYYMMDD.csv (using the server
    update date). Every poll appends rows to the same daily file; the header
    is written only when the file is created (or is empty). Volume and amount
    are stored raw (shares / yuan) as returned by the endpoint.
    ``fieldnames`` overrides the column schema (defaults to the equity
    CSV_COLUMNS; the options asset passes OPTIONS_CSV_COLUMNS).
    """
    columns = fieldnames if fieldnames is not None else CSV_COLUMNS
    out_dir = resolve_out_dir(__file__, csv_subdir, None)
    ds = update_dt.strftime("%Y%m%d")
    out_file = out_dir / f"{csv_prefix}_{ds}.csv"
    iso = update_dt.strftime("%Y-%m-%d %H:%M:%S")

    needs_header = (not out_file.exists()) or out_file.stat().st_size == 0
    with open(out_file, "a", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        if needs_header:
            writer.writeheader()
        for code, rec in snapshot.items():
            row = {"update_time": iso, "code": code}
            for col in columns:
                if col in ("update_time", "code"):
                    continue
                row[col] = rec.get(col)
            writer.writerow(row)
    return out_file
