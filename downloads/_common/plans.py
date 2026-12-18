"""Download plan builders & execution loop.

Scan-or-query-DB plan construction for per-day / per-year / per-chunk
download loops, plus the generic RunStats + run_plan_with_sleep executor.

Also the py home of the download backfill horizon (DEFAULT_START_DATE /
ARCHIVE_RECENT_YEARS / ArchiveRange): the SQL static config
``static.download_range`` row ``'archive'`` is the source of record
(database/sql/static/download_range/), these constants are the code-side
fallback used when no DB connection is open or the row is missing.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

from pydantic import BaseModel

from _common._holidays_and_weekdays import (
    business_days,
    date_range_backward,
    date_range_forward,
    expected_publish_session,
    last_business_day,
)
from downloads._common.filescan import (
    MIN_VALID_BYTES,
    scan_present_chunk_dates,
    scan_present_chunk_keys,
    scan_present_day_keys,
    scan_present_year_keys,
)

from downloads._common.data_definitions import (
    ChunkDownloadPlan,
    ChunkDownloadPlanItem,
    DayDownloadPlan,
    DayDownloadPlanItem,
    RunStats,
    YearDownloadPlan,
    YearDownloadPlanItem,
)
logger = logging.getLogger(__name__)

# Empty markers newer than this many calendar days are retried on each run
# (a recent "no data" response is often just an export that wasn't
# published yet when first requested — retrying keeps per-security loaded
# dates aligned; old markers stay skipped as confirmed no-data dates).
# 10d (was 3d): anti-bot blocks / publication delays can string several
# nightly failures together across weekends + holidays; a 3d window made
# those markers permanent holes the builds then baked in as zero margin.
EMPTY_MARKER_RETRY_DAYS: int = 10

# ---------------------------------------------------------------------------
# The project's download backfill horizon — ONE py home. The SQL static
# config ``static.download_range`` row ``'archive'`` is the source of
# record; these constants are the code-side mirror used when no DB
# connection is open or the row is missing. Archive tasks resolve their
# window through :class:`ArchiveRange` / :func:`load_archive_range`;
# changing the horizon = edit the seed file
# database/sql/static/download_range/01_seed_archive.sql and re-apply it.
# ---------------------------------------------------------------------------

# Archive backfill range start (was 2020-01-01; user-directed 2026-12-15:
# "update the range start to 2018-01-01").
DEFAULT_START_DATE = "2018-01-01"

# How many years short of today the archive window stops: the archive
# halves cover [start, today - recent_years], the daily trend halves cover
# (today - recent_years, today] — together they tile [start, today] with
# no blind zone.
ARCHIVE_RECENT_YEARS: int = 1


def _shift_years(d: date, years: int) -> date:
    """*d* moved *years* calendar years back, Feb-29-safe (29 Feb → 28 Feb)."""
    try:
        return d.replace(year=d.year - years)
    except ValueError:  # Feb 29 landing on a non-leap target year
        return d.replace(year=d.year - years, day=28)


class ArchiveRange(BaseModel):
    """The download archive backfill range, resolved from
    ``static.download_range`` (row ``'archive'``) with the module
    constants as the code-side fallback.

    The window contract for EVERY download archive task:
    archive = ``[start, end(today)]``, trend = ``(end(today), today]``.
    """

    start: date
    recent_years: int = ARCHIVE_RECENT_YEARS

    def end(self, today: Optional[date] = None) -> date:
        """The archive window's upper bound: today minus recent_years."""
        return _shift_years(today or date.today(), self.recent_years)

    def recent_start(self, today: Optional[date] = None) -> date:
        """The trend window's lower bound: the day after :meth:`end`."""
        return self.end(today) + timedelta(days=1)

    def archive_window(
        self, today: Optional[date] = None,
    ) -> Tuple[date, date]:
        """The archive window as a ``(start, end)`` pair."""
        return (self.start, self.end(today))

    @classmethod
    def fallback(cls) -> "ArchiveRange":
        """The code-constant range (used when the static row is missing)."""
        return cls(start=date.fromisoformat(DEFAULT_START_DATE),
                   recent_years=ARCHIVE_RECENT_YEARS)

    @classmethod
    def load(cls, conn: Any) -> "ArchiveRange":
        """Read the ``'archive'`` row of ``static.download_range``.

        *conn* is a sync psycopg connection (the download tree's planner
        style). JSONB arrives as a ``str`` under the asyncpg codec-less
        read path — ``json.loads`` it (the
        ``strategy.factors_and_algos.loader._coerce_params`` gotcha).
        Falls back to the module constants when the row, the schema or
        the DB is unavailable, so a run never blocks on the config read.
        """
        fallback = cls.fallback()
        try:
            row = conn.execute(
                "SELECT document FROM static.download_range "
                "WHERE range_key = 'archive'"
            ).fetchone()
        except Exception as exc:  # noqa: BLE001 — config reads never block a run
            logger.warning("[archive-range] static.download_range unreadable "
                           "(%s) — code fallback start=%s recent_years=%s",
                           exc, fallback.start, fallback.recent_years)
            return fallback
        if row is None:
            logger.warning("[archive-range] static.download_range has no "
                           "'archive' row — code fallback start=%s "
                           "recent_years=%s", fallback.start,
                           fallback.recent_years)
            return fallback
        document = row[0]
        if isinstance(document, str):
            document = json.loads(document)
        rng = cls.model_validate(document)
        logger.info("[archive-range] resolved from static.download_range: "
                    "start=%s recent_years=%s → archive [%s, end(today)], "
                    "trend (%s, today]", rng.start, rng.recent_years,
                    rng.start, rng.recent_start())
        return rng


def load_archive_range(conn: Optional[Any] = None) -> ArchiveRange:
    """Convenience resolver: :meth:`ArchiveRange.load` with a held
    connection, or a short-lived one when the caller has none open yet."""
    if conn is not None:
        return ArchiveRange.load(conn)
    from _common.db_commons import get_db_connection
    try:
        with get_db_connection() as conn:
            return ArchiveRange.load(conn)
    except Exception as exc:  # noqa: BLE001 — config reads never block a run
        fallback = ArchiveRange.fallback()
        logger.warning("[archive-range] DB unavailable (%s) — code fallback "
                       "start=%s recent_years=%s", exc, fallback.start,
                       fallback.recent_years)
        return fallback




def _add_stale_empty_markers(
    out_dir: Path,
    prefixes: List[str],
    present_by_prefix: Dict[str, Set[date]],
    *,
    ext_glob: str = "*.csv",
) -> None:
    """Treat only STALE empty-marker dates as present (already tried).

    Empty markers (0-byte csv/xlsx pairs written when a date returned no
    data) newer than EMPTY_MARKER_RETRY_DAYS are left out so the download
    plan retries them — recent "no data" responses usually just mean the
    exchange export was not published yet when first requested.

    Scans both all files (min_bytes=0) and valid files (min_bytes=MIN_VALID_BYTES)
    to correctly isolate 0-byte empty markers from real data files.
    """
    all_files = scan_present_day_keys(
        out_dir, prefixes=prefixes, min_bytes=0, ext_glob=ext_glob,
    )
    valid_files = scan_present_day_keys(
        out_dir, prefixes=prefixes, min_bytes=MIN_VALID_BYTES, ext_glob=ext_glob,
    )
    retry_cutoff = date.today() - timedelta(days=EMPTY_MARKER_RETRY_DAYS)
    for p in prefixes:
        # Empty markers = files that exist but are too small to be valid
        empty_markers = all_files.get(p, set()) - valid_files.get(p, set())
        stale_markers = {d for d in empty_markers if d <= retry_cutoff}
        present_by_prefix[p] |= stale_markers


def build_day_download_plan(
    *,
    out_dir: Path,
    start_date: date,
    end_date: date,
    type_configs: Dict[str, Dict[str, Any]],
    min_bytes: int = MIN_VALID_BYTES,
    weekdays_only: bool = True,
    sort_newest_first: bool = True,
    ext_glob: str = "*.xlsx",
    db_table: Optional[str] = None,
    db_date_column: str = "date",
    db_exchange: Optional[str] = None,
    skip_empty_markers: bool = False,
) -> DayDownloadPlan:
    """Build a per-day download plan.

    When *db_table* is provided, missing trading days are computed via
    :func:`_common.pre_check_and_load.check_identity` (which skips holidays and weekends
    via ``_common._holidays_and_weekdays``) instead of scanning the local
    filesystem.  All types share the same DB-derived missing-date set —
    a date missing from the DB is queued for download for every type.

    *db_exchange* is forwarded to ``check_identity`` as the
    ``exchange`` filter, so multi-source identity tables (e.g.
    ``stats.stock_identity`` fed by SZSE + SSE + BSE) can be queried
    per-exchange.

    *skip_empty_markers* — when True, also scans local ``*.csv`` files
    (including 0-byte empty markers created when a date was previously
    fetched but the server returned no data) and treats those dates as
    "already tried" so they are excluded from the download plan. This
    works in both DB-first and filesystem-scan modes. In DB-first mode,
    dates present in the DB are already excluded; *skip_empty_markers*
    additionally excludes dates that have a local empty-marker CSV but
    are not yet in the DB (download was attempted, no data found, build
    step has not run).
    """
    type_keys = list(type_configs.keys())
    prefix_map = {tk: type_configs[tk]["prefix"] for tk in type_keys}
    prefixes = list(prefix_map.values())

    all_dates = business_days(start_date, end_date, reverse=sort_newest_first) if weekdays_only else list(
        reversed(list(date_range_backward(end_date, start_date))) if sort_newest_first else list(date_range_forward(start_date, end_date))
    )
    if not weekdays_only and not sort_newest_first:
        all_dates = list(date_range_forward(start_date, end_date))
    elif not weekdays_only and sort_newest_first:
        all_dates = list(date_range_backward(end_date, start_date))

    # DB-first missing-date detection with a local-file fallback: when the
    # identity DB is unreachable (down / connection timeout), the plan falls
    # back to scanning the local temps files — a date with a valid cached
    # file counts as present, every other date is queued for download.
    missing_from_db: Optional[Set[date]] = None
    if db_table:
        from _common.pre_check_and_load import check_identity
        try:
            # check_identity returns the set of expected trading days that are
            # NOT in the identity table; the present set is the complement within
            # all_dates. skip_holidays matches the weekdays_only filter so the
            # expected-date generation matches all_dates.
            missing_from_db = check_identity(
                db_table, start_date, end_date,
                date_column=db_date_column,
                exchange=db_exchange,
                skip_holidays=weekdays_only,
            )
        except Exception as e:
            logger.warning(
                "db_table %s unreachable (%s: %s) — falling back to local "
                "file scan for missing dates", db_table, type(e).__name__, e)

    if missing_from_db is not None:
        # IMPORTANT: DB-first alone is not sufficient because identity tables
        # are shared across multiple downloaders (archive, trend, etc.). A
        # date marked "present" in stats.stock_identity by the archive
        # downloader does NOT mean the trend downloader has its own CSV file
        # for that date. So we cross-check the DB-derived present set against
        # local valid xlsx files — a date is truly present only when BOTH
        # the DB has it AND this downloader has a local file. Stale empty
        # markers (0-byte files older than EMPTY_MARKER_RETRY_DAYS) are also
        # treated as present regardless of DB state, since they represent a
        # confirmed "server returned no data" result from THIS downloader.
        present_from_db = set(all_dates) - missing_from_db

        # Cross-check with local valid xlsx files — this downloader must
        # actually have a file for the date to be truly cached.
        local_valid = scan_present_day_keys(
            out_dir, prefixes=prefixes, min_bytes=min_bytes, ext_glob=ext_glob,
        )
        present_by_prefix: Dict[str, Set[date]] = {
            p: present_from_db & local_valid.get(p, set())
            for p in prefixes
        }
        if skip_empty_markers:
            _add_stale_empty_markers(out_dir, prefixes, present_by_prefix)
    else:
        present_by_prefix = scan_present_day_keys(
            out_dir, prefixes=prefixes, min_bytes=min_bytes, ext_glob=ext_glob,
        )
        if skip_empty_markers:
            _add_stale_empty_markers(out_dir, prefixes, present_by_prefix)

    plan = DayDownloadPlan()
    plan.total_expected = len(all_dates) * len(type_keys)

    present_total = 0
    for tk in type_keys:
        prefix = prefix_map[tk]
        present = present_by_prefix.get(prefix, set())
        present_total += len(present & set(all_dates))

    plan.present_count = present_total

    for d in all_dates:
        for tk in type_keys:
            prefix = prefix_map[tk]
            present = present_by_prefix.get(prefix, set())
            if d not in present:
                plan.items.append(DayDownloadPlanItem(type_key=tk, prefix=prefix, day=d))

    return plan




def build_year_download_plan(
    *,
    out_dir: Path,
    start_date: date,
    end_date: date,
    type_configs: Dict[str, Dict[str, Any]],
    min_bytes: int = MIN_VALID_BYTES,
    always_refresh_years: Optional[Set[int]] = None,
    ext_glob: str = "*.xlsx",
    db_table: Optional[str] = None,
    db_date_column: str = "date",
) -> YearDownloadPlan:
    """Build a per-year download plan.

    When *db_table* is provided, years with NO row in the DB table within
    [start_date, end_date] are computed via
    :func:`_common.pre_check_and_load.check_identity_years` instead of scanning the local
    filesystem. A year is "present" if it has at least one row.
    """
    type_keys = list(type_configs.keys())
    prefix_map = {tk: type_configs[tk]["prefix"] for tk in type_keys}
    prefixes = list(prefix_map.values())

    years = list(range(start_date.year, end_date.year + 1))

    # DB-first missing-year detection with the same local-file fallback as
    # the per-day plan: DB unreachable -> years with a valid local file count
    # as present, everything else downloads.
    missing_years: Optional[Set[int]] = None
    if db_table:
        from _common.pre_check_and_load import check_identity_years
        try:
            missing_years = check_identity_years(
                db_table, start_date, end_date,
                date_column=db_date_column,
            )
        except Exception as e:
            logger.warning(
                "db_table %s unreachable (%s: %s) — falling back to local "
                "file scan for missing years",
                db_table, type(e).__name__, e)

    if missing_years is not None:
        present_from_db = set(years) - missing_years

        # Cross-check with local valid year files — a year is truly present
        # only when BOTH the DB has it AND this downloader has a local file
        # for that year. Same shared-table issue as per-day plans.
        local_valid = scan_present_year_keys(
            out_dir, prefixes=prefixes, min_bytes=min_bytes, ext_glob=ext_glob,
        )
        present_by_prefix: Dict[str, Set[int]] = {
            p: present_from_db & local_valid.get(p, set())
            for p in prefixes
        }
    else:
        present_by_prefix = scan_present_year_keys(
            out_dir, prefixes=prefixes, min_bytes=min_bytes, ext_glob=ext_glob,
        )

    plan = YearDownloadPlan()
    plan.total_expected = len(years) * len(type_keys)

    always_refresh = always_refresh_years or set()

    for tk in type_keys:
        prefix = prefix_map[tk]
        present = present_by_prefix.get(prefix, set())
        for y in years:
            if y in present and y not in always_refresh:
                plan.present_count += 1
            else:
                plan.items.append(YearDownloadPlanItem(type_key=tk, prefix=prefix, year=y))

    return plan




def build_chunk_download_plan(
    *,
    out_dir: Path,
    chunks_by_type: Dict[str, List[Tuple[date, date]]],
    type_configs: Dict[str, Dict[str, Any]],
    min_bytes: int = MIN_VALID_BYTES,
    ext_glob: str = "*.xlsx",
    db_table: Optional[str] = None,
    db_date_column: str = "date",
    always_refresh_keys: Optional[Iterable[Tuple[date, date]]] = None,
) -> ChunkDownloadPlan:
    """Build a per-chunk download plan.

    When *db_table* is provided, a chunk is considered "present" if its end
    date exists in the DB table. Missing chunk-end dates are computed via
    :func:`_common.pre_check_and_load.check_identity` with ``skip_holidays=False`` (chunk
    end dates may fall on non-trading days). A chunk is "missing" if its
    end date is in the missing set.

    This is a heuristic — the build script processes chunks sequentially, so
    the end date being present implies the chunk was fully processed.

    *always_refresh_keys* — chunk keys that never count as present: the
    chunk twin of the year plan's ``always_refresh_years``. A caller that
    knows a chunk's CONTENT is behind (:class:`ChunkCoverage`) hands the key
    here and the plan queues it although a valid file sits on disk.
    """
    type_keys = list(type_configs.keys())
    prefix_map = {tk: type_configs[tk]["prefix"] for tk in type_keys}
    prefixes = list(prefix_map.values())
    refresh: Set[Tuple[date, date]] = set(always_refresh_keys or ())

    # Same DB-unreachable fallback as the per-day plan: a connection
    # failure downgrades the chunk plan to the local-file scan below.
    missing_from_db: Optional[Set[date]] = None
    if db_table:
        all_chunks_flat = [c for chunks in chunks_by_type.values() for c in chunks]
        if all_chunks_flat:
            min_cs = min(c[0] for c in all_chunks_flat)
            max_ce = max(c[1] for c in all_chunks_flat)
            from _common.pre_check_and_load import check_identity
            try:
                # skip_holidays=False because chunk end dates may fall on
                # weekends/holidays
                missing_from_db = check_identity(
                    db_table, min_cs, max_ce,
                    date_column=db_date_column,
                    skip_holidays=False,
                )
            except Exception as e:
                logger.warning(
                    "db_table %s unreachable (%s: %s) — falling back to "
                    "local file scan for missing chunks",
                    db_table, type(e).__name__, e)

    if missing_from_db is not None:
        # A chunk (cs, ce) is "present from DB" if its end date is NOT in the
        # missing set.
        present_from_db_by_prefix: Dict[str, Set[Tuple[date, date]]] = {
            p: {(cs, ce) for (cs, ce) in chunks_by_type.get(tk, []) if ce not in missing_from_db}
            for p, tk in zip(prefixes, type_keys)
        }

        # Cross-check with local valid chunk files — a chunk is truly present
        # only when BOTH the DB says it's done AND this downloader has the
        # local file. Same shared-table issue as per-day plans.
        local_valid = scan_present_chunk_keys(
            out_dir, prefixes=prefixes, min_bytes=min_bytes, ext_glob=ext_glob,
        )
        present_by_prefix: Dict[str, Set[Tuple[date, date]]] = {
            p: present_from_db_by_prefix.get(p, set()) & local_valid.get(p, set())
            for p in prefixes
        }
    else:
        present_by_prefix = scan_present_chunk_keys(
            out_dir, prefixes=prefixes, min_bytes=min_bytes, ext_glob=ext_glob,
        )

    plan = ChunkDownloadPlan()

    for tk in type_keys:
        prefix = prefix_map[tk]
        present = present_by_prefix.get(prefix, set())
        chunks = chunks_by_type.get(tk, [])
        plan.total_expected += len(chunks)
        for (cs, ce) in chunks:
            key = (cs, ce)
            if key in present and key not in refresh:
                plan.present_count += 1
            else:
                plan.items.append(
                    ChunkDownloadPlanItem(type_key=tk, prefix=prefix, chunk_start=cs, chunk_end=ce)
                )

    return plan


def stabilize_open_chunk(
    chunks: List[Tuple[date, date]],
    end: date,
    today: Optional[date] = None,
) -> List[Tuple[date, date]]:
    """Key a window's open-ended trailing chunk by its YEAR END.

    A window that runs into the present ends its last chunk at "today".
    Keyed by that date the chunk got a NEW file name on every run
    (shibor_his_20260101_20261127, …_20261128, … — 101 overlapping
    year-to-date files per data type by 2026-11-28) while a name already on
    disk was never refreshed: the 07:16 run named the day's chunk before
    the 11:00 fixing existed, and the 16:00 run then skipped it as cached —
    the newest chunk sat a session behind for good.

    The year-end key gives the partial year ONE stable name across runs —
    the completed years' own convention, and the chinabond / us_treasury
    year files' — so a refresh overwrites instead of accumulating. Only a
    January-anchored chunk of a window that actually reaches the present is
    re-keyed; a historical window (an explicit past ``--end-date``) keeps
    its exact chunks. The REQUEST window stays clamped to ``end``: callers
    pass ``min(chunk_end, end)`` to the source and use the key for the
    file name only.
    """
    today = today or date.today()
    if not chunks:
        return []
    cs, ce = chunks[-1]
    year_end = date(cs.year, 12, 31)
    if (ce == end and cs == date(cs.year, 1, 1)
            and ce < year_end and end >= last_business_day(today)):
        return [*chunks[:-1], (cs, year_end)]
    return list(chunks)


class ChunkCoverage:
    """Whether a prefix's dated chunk files are COMPLETE — the content
    gate of a chunked daily series (SHIBOR, the ChinaMoney repo fixings).

    A chunk file on disk is not a finished chunk. ``is_fresh_within``'s
    rule applies: a file says nothing about whether the source published
    newer records since it was written. The gate names the dates the
    source still OWES and maps them to the chunks to fetch again:

      * interior holes — every WEEKDAY session of the family calendar
        that no chunk holds (``family_dates``: the debt family's identity
        dates, the interbank calendar). Weekends are left out on purpose:
        ChinaBond also publishes on the year-end valuation days
        (2022-12-31, 2023-12-31) and no fixing does, so those identity
        dates are sessions a fixing source does not owe — counted, they
        re-fetched two full years on every run;
      * the frontier — ``expected_latest`` when no chunk holds it yet:
        ``expected_publish_session`` (time-of-day aware) unless the caller
        supplies the date for a series with its own cadence.

    Nothing owed → the caller makes no request at all; a chunk holding an
    owed date → fetched again over the same file. ``held_dates`` is the
    union over every chunk file of the prefix, so legacy overlapping names
    still count for what they hold.
    """

    def __init__(self, held_dates: Set[date], *,
                 family_dates: Iterable[date] = (),
                 expected_latest: Optional[date] = None) -> None:
        self.held_dates: Set[date] = set(held_dates)
        self.family_dates: Set[date] = {d for d in family_dates if d.weekday() < 5}
        self.expected_latest: Optional[date] = expected_latest

    @property
    def missing_dates(self) -> Set[date]:
        """The dates the source owes: interior holes plus the frontier."""
        owed = (self.family_dates - self.held_dates)
        if (self.expected_latest is not None
                and self.expected_latest not in self.held_dates):
            owed = owed | {self.expected_latest}
        return owed

    @property
    def is_complete(self) -> bool:
        return not self.missing_dates

    def stale_keys(self, chunks: Iterable[Tuple[date, date]]) -> Set[Tuple[date, date]]:
        """The chunks that hold an owed date — the ones to fetch again."""
        owed = self.missing_dates
        return {(cs, ce) for (cs, ce) in chunks
                if any(cs <= d <= ce for d in owed)}

    def summary(self) -> str:
        """The gate's one-line reading for the run log."""
        if not self.held_dates:
            return "no local dates held"
        newest = max(self.held_dates)
        if self.is_complete:
            return f"complete through {newest} ({len(self.held_dates):,} dates held)"
        owed = sorted(self.missing_dates)
        return (f"holding {len(self.held_dates):,} dates through {newest}; "
                f"owed {len(owed)}: {', '.join(str(d) for d in owed[:8])}"
                f"{' …' if len(owed) > 8 else ''}")

    @classmethod
    def of(cls, out_dir: Path, prefix: str, *, date_column: str,
           family_table: Optional[str] = None, eod_hour: int = 17,
           now: Optional[datetime] = None,
           first_chunk_start: Optional[date] = None,
           expected_latest: Optional[date] = None) -> "ChunkCoverage":
        """Read the gate's inputs for one prefix: the local content
        (always) and the family calendar (DB-first — an unreachable table
        degrades to the frontier rule alone, the plan builders' own
        fallback; None = a series with no per-session calendar).
        ``eod_hour`` is the source's publication hour: at/after it on a
        trading day the day's session is expected, before it only the
        previous one (expected_publish_session) — unless the caller hands
        in ``expected_latest`` for a series that publishes on its own
        cadence."""
        held = scan_present_chunk_dates(out_dir, prefix=prefix, date_column=date_column)
        family: Set[date] = set()
        if family_table:
            from _common.pre_check_and_load.identity import identity_dates
            try:
                family = identity_dates(family_table, first_chunk_start)
            except Exception as e:
                logger.warning(
                    "family table %s unreachable (%s: %s) — chunk coverage "
                    "falls back to the frontier rule alone",
                    family_table, type(e).__name__, e)
        if expected_latest is None:
            expected_latest = expected_publish_session(now, eod_hour=eod_hour)
        return cls(held, family_dates=family, expected_latest=expected_latest)




def run_plan_with_sleep(
    items: Iterable[Any],
    *,
    download_fn: Callable[[Any], Optional[Path]],
    sleep_sec: float,
    stats: Optional[RunStats] = None,
    logger: Optional[Any] = None,
    log_label: str = "",
    quick_sleep_multiplier: float = 0.1,
) -> RunStats:
    stats = stats or RunStats()
    try:
        for item in items:
            result_path = download_fn(item)
            if result_path is not None:
                stats.downloaded += 1
                stats.files.append(str(result_path))
            else:
                stats.failed += 1
            time.sleep(sleep_sec)
    except KeyboardInterrupt:
        if logger:
            logger.warning("%sInterrupted by user", log_label)
    return stats
