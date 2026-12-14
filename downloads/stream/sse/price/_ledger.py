"""Intraday-bar completeness ledger access for the SSE price stream.

`stats.intraday_bar_progress` (see its DDL banner) carries one row per
(sec_type, date): the latest 5-min bar time actually committed to the
asset's intraday table. The CSV-backfill guard reads it instead of
aggregating the multi-GB intraday tables every 5-minute cycle
(monitor.sql_audit: 13.6M heap rows / 3.7s per probe), and every bar
write path (live loader + backfill) advances it.

Class shape (:class:`IntradayBarProgress`): the read bootstrap and the
GREATEST-advance write live on one object; every method takes the live
``conn`` explicitly (the daemon's reconnect-and-rebind flow). Ledger
failures degrade to the pre-ledger behavior — a read logs and answers
from the intraday table, a write logs and skips (the guard then just
re-verifies that date next cycle; ``bulk_upsert`` committed the bars, so
nothing can be lost).

Zero-bar dates (the pre-history / weekend dates parsed from CSV
filenames) can never get a ledger row, so :meth:`IntradayBarProgress.
bulk_max_times` clamps its bootstrap aggregate to the intraday table's
actual date range and keeps an in-process negative cache of dates
PROVEN to hold zero bars — without them every poll cycle re-aggregated
the same dead dates forever (monitor.sql_audit: 5,518s / 1,497 calls,
2026-12-09).
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Dict, List, Optional, Set, Tuple

logger = logging.getLogger("stream_sse")

# label_dim 'sec_type' codes for the three SSE bar streams (options rides
# its own single-date path and writes no ledger rows).
_ASSET_SEC_TYPE_CODE = {"etf": 0, "index": 1, "stock": 2}

_LEDGER_TABLE = "stats.intraday_bar_progress"

# The GREATEST advance: only ever rise, absorb out-of-order files (an
# older CSV backfilled after a newer one must not lower the ledger).
_NOTE_SQL = f"""
    INSERT INTO {_LEDGER_TABLE} (sec_type, date, max_time)
    VALUES (%s, %s, %s)
    ON CONFLICT (sec_type, date) DO UPDATE SET
        max_time = GREATEST({_LEDGER_TABLE}.max_time, EXCLUDED.max_time),
        updated_at = NOW()
"""


class IntradayBarProgress:
    """The completeness ledger for one daemon's bar streams."""

    def __init__(self) -> None:
        # Per-asset guards against re-proving zero-bar dates (see
        # bulk_max_times): the intraday table's (MIN(date), MAX(date))
        # span, bootstrapped once per instance, and the dates PROVEN to
        # hold zero bars. In-memory only — the daemon's watchdog restarts
        # rebuild them at negligible cost.
        self._range_by_asset: Dict[str, Tuple[date, date]] = {}
        self._empty_dates_by_asset: Dict[str, Set[date]] = {}

    def _table_date_range(
        self,
        conn,
        asset,
    ) -> Optional[Tuple[date, date]]:
        """(MIN(date), MAX(date)) of the asset's intraday table, read once
        per instance (both edges ride the (date) index) and cached for the
        daemon's lifetime. None when the probe failed or the table is empty
        — the caller then skips the clamp (and the probe retries next
        cycle)."""
        cached = self._range_by_asset.get(asset.name)
        if cached is not None:
            return cached
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT MIN(date), MAX(date) FROM {asset.intraday_table}"
                )
                row = cur.fetchone()
        except Exception as e:  # noqa: BLE001 — degrade: skip the clamp
            logger.warning("intraday date-range probe failed for %s: %s",
                           asset.name, e)
            return None
        if row is None or row[0] is None:
            return None
        rng: Tuple[date, date] = (row[0], row[1])
        self._range_by_asset[asset.name] = rng
        return rng

    def bulk_max_times(
        self,
        conn,
        asset,
        all_dates: Set[date],
    ) -> Dict[date, Optional[object]]:
        """{date: MAX(time)} per date from the ledger, bootstrapping any
        date the ledger does not know yet from one bounded intraday-table
        aggregate (the pre-ledger query shape — after the first pass the
        ledger answers everything and the table is never re-scanned).

        A date with zero bars can NEVER get a ledger row (``note_loaded``
        fires only when bar rows were written), so unguarded it would be
        re-aggregated every poll cycle forever — the pre-history /
        weekend dates parsed from CSV filenames cost ~3.7s per probe
        (monitor.sql_audit: 5,518s / 1,497 calls). Two guards keep the
        bootstrap bounded:

          - the aggregate is CLAMPED to the intraday table's actual date
            range (:meth:`_table_date_range`, bootstrapped once) — a date
            outside the span has no rows there by construction;
          - a date PROVEN to hold zero bars (outside the span, or probed
            and absent from the aggregate) is remembered in an in-process
            negative cache for the daemon's lifetime — never re-probed.
            A ledger row for the date supersedes its cached-empty entry,
            so bars that arrive later (the live date's own rows land with
            their ledger advance) flip the answer on the next read.
        """
        if not all_dates:
            return {}
        st = _ASSET_SEC_TYPE_CODE.get(asset.name)
        if st is None:
            return {}
        empty = self._empty_dates_by_asset.setdefault(asset.name, set())
        rows = []
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT date, max_time FROM {_LEDGER_TABLE} "
                    f"WHERE sec_type = %s AND date = ANY(%s)",
                    (st, sorted(all_dates)),
                )
                rows = cur.fetchall()
        except Exception as e:  # noqa: BLE001 — degrade to the table query
            logger.warning("progress ledger read failed (%s) — "
                           "falling back to the intraday table", e)
            rows = []
        known = {r[0]: r[1] for r in rows}
        empty.difference_update(known)
        missing = sorted(d for d in all_dates if d not in known and d not in empty)
        if missing:
            rng = self._table_date_range(conn, asset)
            if rng is not None:
                lo, hi = rng
                # Outside the table's span = zero rows by construction —
                # proven empty without touching the table.
                empty.update(d for d in missing if d < lo or d > hi)
                missing = [d for d in missing if lo <= d <= hi]
        if missing:
            probed = False
            boot_rows = []
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        f"SELECT date, MAX(time) AS max_time "
                        f"FROM {asset.intraday_table} "
                        f"WHERE date = ANY(%s) "
                        f"GROUP BY date",
                        (missing,),
                    )
                    boot_rows = cur.fetchall()
                    probed = True
            except Exception as e:  # noqa: BLE001
                logger.warning("intraday bootstrap read failed for %s: %s",
                               asset.name, e)
                boot_rows = []
            boot: Dict[date, object] = {}
            unproven: Set[date] = set()
            for d, t in boot_rows:
                if t is not None:
                    boot[d] = t
                else:
                    unproven.add(d)
            if probed:
                # Probed and still absent → zero bars, proven at this
                # pass: remembered so no later cycle pays the aggregate
                # again (a NULL max — rows without a time — stays
                # unproven, as before).
                empty.update(
                    d for d in missing if d not in boot and d not in unproven
                )
            for d, t in boot.items():
                self.note_loaded(conn, asset, d, [(None, None, t)])
                known[d] = t
        return {d: known.get(d) for d in all_dates}

    def note_loaded(self, conn, asset, trade_date: date, bar_rows: List[dict]) -> None:
        """Advance the ledger to what was just committed for a date.

        ``bar_rows`` are the written bar dicts (or (code, date, time)
        tuples from the bootstrap) — the max ``time`` among them is a
        guaranteed lower bound of the intraday table's true MAX(time).
        Never raises: a failed advance only costs one re-verified cycle.
        """
        st = _ASSET_SEC_TYPE_CODE.get(asset.name)
        if st is None:
            return
        times = []
        for r in bar_rows:
            t = r["time"] if isinstance(r, dict) else r[2]
            if t is not None:
                times.append(t)
        if not times:
            return
        try:
            with conn.cursor() as cur:
                cur.execute(_NOTE_SQL, (st, trade_date, max(times)))
        except Exception as e:  # noqa: BLE001 — never break the write path
            logger.warning("progress ledger advance failed for %s %s: %s",
                           asset.name, trade_date, e)
