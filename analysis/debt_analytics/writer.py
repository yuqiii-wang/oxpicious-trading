"""Write layer for analysis.debt_analytics — one class writing each
output table. --force: COPY-rebuild of the whole frame into the purged
table (conflict-free). Incremental (default): only the rows whose
primary key is missing are upserted — the existence check reads the
pipeline's OWN target table (the sanctioned inline check; the read side
lives in database/sql_views). The frames carry the full point-in-time
history either way; the incremental filter happens host-side on the
small key columns. The on-demand single-index run (--code) writes the
whole frame instead (``only_missing=False``): every row of the one code
is upserted with its recomputed values.

AN INTERIOR BACKFILL RESTATES FORWARD. A missing key that lies BEHIND the
table's newest row means an earlier SOURCE row arrived late — builds.bond
filling a hole in stats.debt_treasury, stats.debt_omo or the repo fixings
(its own per-table scope, builds/bond/incremental.py) — and the rows
already stored after it were derived without that row: a cumulative PCA
score, a rolling / expanding channel, a policy-rate step carried forward.
So every row from the earliest such key on is rewritten too, and an
incremental run equals a --force rebuild row for row. A frontier append
(the daily case) has no interior key and writes only the new keys, as
before.

A LOOKBACK horizon is the one shape the key diff cannot see: a row whose
stored value reads observations looked up over a trailing window
(the NCD-vs-policy spreads carry the latest MLF / 7D OMO rate for at most
``tender_carry_days``) changes when a rate observation is backfilled
inside that window — with no key to show for it. Those tables rewrite
their horizon on every run (``DebtTableWriter.LOOKBACK_HORIZON_DAYS``)."""
from __future__ import annotations

from datetime import date
import logging

import numpy as np
import pandas as pd

from _common.db_commons import (
    analyze_tables_async,
    bulk_upsert_async,
    copy_frame_chunked_async,
)
from _common.df_utils import host_array, host_unique

from analysis._common import sanitize_for_db_insert
from analysis.debt_analytics import config

logger = logging.getLogger(__name__)


class DebtTableWriter:
    """Writes one pipeline output table."""

    # table → the trailing calendar days its rows read observations over
    # (see the module docstring): rewritten on every incremental run.
    LOOKBACK_HORIZON_DAYS: dict[str, int] = {
        config.NCD_POLICY_SPREAD_TABLE: config.CONFIG.tender_carry_days,
    }

    # Wholesale-rebuild tables whose stored rows SHIFT whenever new
    # observations arrive (yield-streak episodes close/bridge; yield-RSI
    # ordinal history ranks shift across the series' whole history — the
    # analysis.pe_pct_streaks / analysis.mov_ave_rsi_ranks precedent).
    # They DELETE + COPY-rebuild on EVERY run (incremental included);
    # --force truncates like the rest.
    REPLACE_TABLES: frozenset[str] = frozenset({
        config.YIELD_STREAKS_TABLE,
        config.DEBT_RSI_RANKS_TABLE,
    })

    def __init__(self, conn, force: bool) -> None:
        self.conn = conn
        self.force = force

    async def write(self, table: str, frame: pd.DataFrame, *, key_columns: list[str],
                    columns: list[str], numeric_cols: list[str], label: str = "",
                    only_missing: bool = True,
                    date_cols: list[str] | None = None) -> int:
        """Upsert (incremental) or COPY-rebuild (--force) ``frame``.

        ``only_missing=False`` — the on-demand single-index run — upserts
        the WHOLE frame: every row of the one code is rewritten with its
        recomputed channel / percentile, not just the keys the table
        lacks (the single-code convention of the other analysis mains).

        ``date_cols`` — the frame's DATE columns at the write boundary
        (default ``["date"]``; the yield-streaks episodes carry
        start_date / end_date instead). A REPLACE_TABLES table wipes its
        rows and COPY-rebuilds on every run."""
        date_cols = ["date"] if date_cols is None else date_cols
        replace = table in self.REPLACE_TABLES and not self.force
        if replace:
            # The wholesale wipe runs BEFORE the empty check: an empty
            # episode frame must still empty the table.
            await self.conn.execute(f"DELETE FROM {table}")
        if frame.empty:
            return 0
        if self.force or replace:
            n = await copy_frame_chunked_async(
                self.conn, table, frame,
                columns=columns,
                numeric_cols=numeric_cols,
                round_to=None,
                date_cols=date_cols,
                partition_key=date_cols[0],
                label=label)
            await analyze_tables_async(self.conn, [table])
            return n
        if only_missing:
            if key_columns[0] == "curve":
                return await self._write_missing_curve_tenor(
                    frame, table,
                    key_columns=key_columns,
                    columns=columns,
                    numeric_cols=numeric_cols,
                    date_cols=date_cols,
                    label=label,
                )
            missing = await self._missing_mask(frame, table, key_columns)
            if missing is None:
                return 0
            frame = frame[missing]
            if frame.empty:
                return 0
        rows = sanitize_for_db_insert(
            frame, numeric_cols=numeric_cols, round_to=None,
            date_cols=date_cols)
        if not rows:
            return 0
        return await bulk_upsert_async(
            self.conn, table, rows, key_columns=key_columns)

    # -- incremental scope -------------------------------------------------

    async def _write_missing_curve_tenor(
        self, frame: pd.DataFrame, table: str, *,
        key_columns: list[str], columns: list[str],
        numeric_cols: list[str], date_cols: list[str], label: str,
    ) -> int:
        """[curve, tenor, date, ...] incremental write: diffs per
        (curve, tenor) series on the frame's deduplicated (curve, tenor,
        date) keys. Brand-new (curve, tenor) series have zero existing rows
        in DB (guaranteed conflict-free) and write via chunked COPY +
        ANALYZE; existing series with missing / restated dates write via
        bulk_upsert_async."""
        rows = await self.conn.fetch(
            f"SELECT curve, tenor, array_agg(DISTINCT date ORDER BY date) AS dates "
            f"FROM {table} GROUP BY curve, tenor"
        )
        have: dict[tuple[str, int], set[date]] = {}
        max_have: dict[tuple[str, int], date] = {}
        for row in rows:
            key = (str(row["curve"]), int(row["tenor"]))
            days = list(row["dates"])
            if days:
                have[key] = set(days)
                max_have[key] = days[-1]

        uniq = frame[["curve", "tenor", "date"]].drop_duplicates()
        u_curve = host_array(uniq["curve"].to_numpy())
        u_tenor = host_array(uniq["tenor"].to_numpy())
        u_date_raw = host_array(uniq["date"].to_numpy())
        # Both sides Python datetime.date (asyncpg DATE[] already returns
        # datetime.date; .astype("datetime64[D]").tolist() emits datetime.date
        # so membership & min/max compare equal types).
        u_days = u_date_raw.astype("datetime64[D]").tolist()

        by_series: dict[tuple[str, int], list[int]] = {}
        for idx, (c, t) in enumerate(zip(u_curve.tolist(), u_tenor.tolist())):
            by_series.setdefault((c, int(t)), []).append(idx)

        new_series_pos: list[int] = []
        upsert_pos: list[int] = []
        n_new_series = 0
        for key, idxs in by_series.items():
            seen = have.get(key)
            if seen is None:
                n_new_series += 1
                new_series_pos.extend(idxs)
                continue
            unseen_days = [u_days[i] for i in idxs if u_days[i] not in seen]
            if not unseen_days:
                continue
            earliest = min(unseen_days)
            if earliest < max_have[key]:
                logger.info(
                    "        %s [%s:%d]: interior backfill at %s (newest stored %s) — "
                    "restating every row of the series from it on",
                    table, key[0], key[1], earliest, max_have[key],
                )
                upsert_pos.extend(i for i in idxs if u_days[i] >= earliest)
            else:
                upsert_pos.extend(i for i in idxs if u_days[i] not in seen)

        real_df = getattr(pd.DataFrame, "_fsproxy_slow", pd.DataFrame)
        df_ctor = real_df if type(frame) is real_df else pd.DataFrame

        def _slice_keys(positions: list[int]) -> pd.DataFrame:
            pos_arr = np.asarray(positions, dtype="int64")
            keep_df = df_ctor({
                "curve": [str(u_curve[i]) for i in positions],
                "tenor": u_tenor[pos_arr],
                "date": u_date_raw[pos_arr],
            })
            return frame.merge(keep_df, on=["curve", "tenor", "date"], how="inner")

        total_written = 0
        if new_series_pos:
            new_frame = _slice_keys(new_series_pos)
            logger.info("        %s: %d new (curve, tenor) series (%s rows) — COPY",
                        table, n_new_series, f"{len(new_frame):,}")
            total_written += await copy_frame_chunked_async(
                self.conn, table, new_frame,
                columns=columns,
                numeric_cols=numeric_cols,
                round_to=None,
                date_cols=date_cols,
                partition_key=date_cols[0],
                label=label)
            await analyze_tables_async(self.conn, [table])

        if upsert_pos:
            up_frame = _slice_keys(upsert_pos)
            up_rows = sanitize_for_db_insert(
                up_frame, numeric_cols=numeric_cols, round_to=None,
                date_cols=date_cols)
            if up_rows:
                total_written += await bulk_upsert_async(
                    self.conn, table, up_rows, key_columns=key_columns)

        return total_written

    async def _missing_mask(self, frame: pd.DataFrame, table: str,
                            key_columns: list[str]) -> "pd.Series | None":
        """Boolean mask of the frame rows to write, or None when nothing
        is missing. Key shapes: [date], [date, tenor] (by date),
        [code, date] (by code x date). A missing date behind the table's
        newest row is an INTERIOR backfill: the mask then covers every
        row from its earliest date on (the module docstring's restatement
        rule). Frame-native masks throughout — no host-array Series
        between GPU ops."""
        if key_columns[0] == "code":
            return await self._missing_code_dates(frame, table)
        have = await self._have_dates(table)
        frame_days = host_array(frame["date"].to_numpy()).astype("datetime64[D]")
        missing_days = np.setdiff1d(np.unique(frame_days), have)
        keep = None
        if missing_days.size:
            keep = frame["date"].isin(missing_days.astype("datetime64[us]"))
            if have.size and missing_days[0] < have.max():
                logger.info("        %s: interior backfill at %s (newest stored %s) — "
                            "restating every row from it on", table,
                            missing_days[0], have.max())
                keep = keep | (frame["date"] >= np.datetime64(missing_days[0], "us"))
        horizon = self.LOOKBACK_HORIZON_DAYS.get(table)
        if horizon is not None and frame_days.size:
            window = (frame["date"] > np.datetime64(frame_days.max(), "us")
                      - np.timedelta64(horizon, "D"))
            keep = window if keep is None else (keep | window)
        if keep is None or not bool(keep.any()):
            return None
        return keep

    async def _missing_code_dates(self, frame: pd.DataFrame, table: str) -> "pd.Series | None":
        """[code, date] variant: per code, the dates the table lacks
        (one vectorized (code match) & (date unseen) pass per code); a
        code's interior backfill restates that code's rows forward."""
        rows = await self.conn.fetch(f"SELECT code, date FROM {table}")
        have: dict[str, list] = {}
        for row in rows:
            have.setdefault(row["code"], []).append(row["date"])
        mask = None
        for code in host_unique(frame["code"]):
            seen = np.asarray(have.get(code, []), dtype="datetime64[us]")
            of_code = frame["code"] == code
            unseen = of_code & ~frame["date"].isin(seen)
            unseen_dates = host_array(frame.loc[unseen, "date"].to_numpy())
            if unseen_dates.size == 0:
                continue
            earliest = unseen_dates.min()
            if seen.size and earliest < seen.max():
                logger.info("        %s [%s]: interior backfill at %s (newest stored "
                            "%s) — restating every row of the code from it on",
                            table, code, earliest, seen.max())
                unseen = unseen | (of_code & (frame["date"] >= earliest))
            mask = unseen if mask is None else (mask | unseen)
        return mask

    async def _have_dates(self, table: str) -> np.ndarray:
        """The table's existing dates as a raw host datetime64[D] array."""
        rows = await self.conn.fetch(f"SELECT DISTINCT date FROM {table}")
        return np.asarray([row["date"] for row in rows], dtype="datetime64[D]")
