"""_common.archive_compare — the ``--archive`` run mode of the
builds.* / analysis.* / strategy.* tasks: the source-of-record vs
DB comparison that decides what to compute.

User-directed 2026-12-16: every build/analysis/strategy task gains
``--archive`` (default False). Enabled, the task reads its
CORRESPONDING SOURCE data and compares it against the target DB table
over the FULL history, then computes exactly what the comparison says
is missing or divergent and loads that into the target tables:

  * **missing records** — every source key the target table lacks,
    ANYWHERE in history (not just the newest dates — an older gap, e.g.
    a provider timeout weeks ago, is part of the same plan);
  * **divergent records** — keys present on both sides whose declared
    value columns differ beyond a tolerance (the FULL comparison of the
    csv/md source records vs the DB table records);
  * **db-only records** — target rows with no source record. REPORTED
    only — never deleted (the source tree is redundant by design and a
    rotated archive never invalidates stored history).

The comparison is implemented HERE, in one common module, for BOTH
kinds of source data (user-directed 2026-12-16 "implement in common
module the downloads vs non-downloads data comparison"):

  * the **downloads side** — the staged csv files under ``temps/``
    (:class:`CsvSourceAdapter`; one file per date / per year / range
    chunk / combined — anything ``pd.read_csv`` reads), and the md
    article/bulletin files (:class:`CallableSourceAdapter` wrapping the
    task's own loader);
  * the **non-downloads side** — analysis/strategy tasks whose inputs
    are computed data have no staged files; their source-of-record is
    the upstream DB table (:class:`DbSourceAdapter`).

Wiring contract (the ONE pattern every task follows):

    # add_arguments: declare the flag (the shared helper)
    self.add_archive_arg(parser)          # DataBuild/DataAnalysis delegate

    # apply_args: nothing to derive — the run mode is read in run();
    #   --archive vs --force/--date conflicts are validated centrally
    #   (DataPipeline.parse_argv -> validate_archive_mode, exit 2).

    # run(), where the task plans its compute:
    if self.args.archive:
        comparison = ArchiveComparison(
            source=CsvSourceAdapter(root=TEMPS_DIR, patterns=("*.csv",),
                                    key_cols=("date", "code"),
                                    value_cols=SOURCE_VALUE_COLS),
            target_table="stats.x", conn=self.conn, ...)
        plan = await comparison.run()
        if plan.is_noop:
            return          # logged; nothing missing/divergent
        # compute only the recompute set: filter the task's rows/loops
        # through comparison.filter_recompute(frame) /
        # comparison.missing_dates_by_code() / plan.recompute_dates.

Run-mode semantics (composition with the existing modes):

  * default off — a plain run and every orchestration tier step are
    untouched (no new tasks, no tier registrations: archives stay a
    DOWNLOADS concept, the 2026-12-04 rule; ``--archive`` is a run MODE
    of the existing missing-date build, not an archive build);
  * ``--archive`` excludes ``--force`` / ``--date`` (exit 2) — a forced
    rebuild recomputes everything anyway and a single-date run is
    narrower than any plan;
  * composes with the scope args (``--sec-type`` / ``--codes`` /
    ``--code``): the scope narrows the comparison's keys, never what
    the table holds;
  * divergent recomputation is an UPSERT (the plan never purges), so
    path-dependent tables restate forward from the earliest affected
    date the way their own incremental planner does.

Dataframe rules per ``cudf-dtypes``: the staged reads are the sanctioned
small-CSV host route (``dtype=str`` reads, explicit date/numeric
normalization, ``host_unique``/``to_py_dates`` at the boundaries); all
comparisons are whole-frame merges (``merge(..., indicator=True)``) and
column arithmetic — GPU under cudf.pandas, zero per-group python loops.
DB key/value fetches are bounded by the candidate sets the caller
already holds (the source's own dates and codes — never a whole-table
scan); the TARGET fetch rides the task's OWN-TARGET write connection,
the DbSourceAdapter rides the lag-gated SOURCE read connection.
"""
from __future__ import annotations

import argparse
import datetime
import glob as _glob
import os
import re
from abc import ABC, abstractmethod
from typing import Callable, Iterable, Sequence

from pydantic import BaseModel, ConfigDict

__all__ = [
    "DEFAULT_ATOL",
    "DEFAULT_RTOL",
    "ArchiveComparison",
    "ArchivePlan",
    "CallableSourceAdapter",
    "CsvSourceAdapter",
    "DbSourceAdapter",
    "SourceAdapter",
    "add_archive_arg",
    "validate_archive_mode",
]

# A value comparison is tolerance-based, not byte-exact: the builds
# round to 6 decimals at the write boundary (sanitize_for_db_insert),
# so 6-dp-equal values are the SAME record.
DEFAULT_ATOL = 1e-6
DEFAULT_RTOL = 1e-6

# The staged files' empty markers (confirmed-no-data semantics with
# mtimes the downloads retry logic reads) carry no keys — skipped by
# size, never deleted (temps-backfill rule).
MIN_SOURCE_FILE_BYTES = 64

_FILENAME_DATE_RE = re.compile(r"(\d{8})")

# rendered views (database/sql_views/_common/archive_compare/)
_VIEW_TARGET = "_common/archive_compare/target_records"
_VIEW_TARGET_UNSCOPED = "_common/archive_compare/target_records_unscoped"
_VIEW_DB_SOURCE = "_common/archive_compare/db_source_records"
_VIEW_DB_SOURCE_UNSCOPED = "_common/archive_compare/db_source_records_unscoped"


# ---------------------------------------------------------------------------
# the --archive argument (declared through the DataBuild/DataAnalysis
# delegates; validated centrally in DataPipeline.parse_argv)
# ---------------------------------------------------------------------------
def add_archive_arg(parser: argparse.ArgumentParser) -> None:
    """Declare ``--archive`` (default False) on a task's parser."""
    parser.add_argument(
        "--archive", action="store_true", default=False,
        help="Archive repair mode: compare the task's source-of-record "
             "data (the staged csv/md download files under temps/, or "
             "for analysis/strategy tasks their upstream DB table) "
             "against the target table over the FULL history — every "
             "missing record anywhere in history plus a full value "
             "comparison of the records both sides hold — then compute "
             "and load exactly those rows. Not just the newest dates. "
             "Mutually exclusive with --force / --date.",
    )


def validate_archive_mode(args: argparse.Namespace) -> None:
    """Exit 2 when ``--archive`` conflicts with the whole-rebuild flags.

    ``--force`` recomputes everything (a comparison would decide
    nothing) and ``--date`` is narrower than any plan — both are usage
    errors, mirroring the ``--date ⊕ --force`` rule. Called from
    ``DataPipeline.parse_argv`` for every task that parsed an
    ``--archive`` flag, so a wiring that forgets the check is still
    safe. A no-op unless ``--archive`` was passed: the hand-rolled
    entry points call it unguarded, and a plain forced run there must
    not exit 2 (the 2026-12-16 00:47 analysis_signals run did).
    """
    if not getattr(args, "archive", False):
        return
    conflicts = []
    if getattr(args, "force", False):
        conflicts.append("--force")
    if getattr(args, "date", None):
        conflicts.append("--date")
    if conflicts:
        from _common.build_commons import logger

        logger.error(
            f"[ARG-ERROR] --archive is mutually exclusive with "
            f"{' and '.join(conflicts)} — an archive run decides WHAT "
            f"to compute from the source-vs-DB comparison; a forced/"
            f"single-date run recomputes a scope regardless"
        )
        raise SystemExit(2)


# ---------------------------------------------------------------------------
# source adapters — the source-of-record side of one comparison
# ---------------------------------------------------------------------------
def _normalize_source_frame(frame, key_cols: Sequence[str],
                            value_cols: Sequence[str], date_col: str):
    """Normalize one comparison frame (source OR target) to the
    key/value contract: the date column as datetime64[ns], non-date key
    columns STR (stripped — the source side reads staged csv columns as
    str, so int/smallint PK columns coming back from asyncpg must be
    stringified the same way or the key merge mixes str with int64 and
    raises), value columns float64 (coerced). Whole-frame pandas."""
    import numpy as np
    import pandas as pd
    from _common.df_utils import to_dt64

    frame = frame.copy()
    # Date normalization through the ARRAY form: to_dt64's Series return
    # (pd.Series(host_ndarray, index=...)) is the banned mid-flow hybrid
    # under cudf.pandas — on a NON-DEFAULT index the proxy ctor
    # mis-aligns and the setitem writes NaT over most rows (2026-12-17:
    # the first builds.bond --archive run lost 12/16 OMA dates, then
    # died on `date < None` in the candidates sort). The ndarray
    # setitem is positional — the index cannot corrupt it.
    frame[date_col] = to_dt64(frame[date_col].to_numpy(), unit="ns")
    for col in key_cols:
        if col == date_col:
            continue
        frame[col] = frame[col].astype(str).str.strip()
    for col in value_cols:
        frame[col] = pd.to_numeric(frame[col], errors="coerce").astype(
            "float64")
    return frame[list(key_cols) + list(value_cols)]


class SourceAdapter(ABC):
    """One comparison's SOURCE side.

    Concrete adapters: :class:`CsvSourceAdapter` (staged csv files),
    :class:`DbSourceAdapter` (upstream DB table),
    :class:`CallableSourceAdapter` (the task's own loader — md articles
    and other non-tabular sources). Subclasses declare the key/value
    contract and implement :meth:`load`.
    """

    key_cols: tuple[str, ...] = ()
    value_cols: tuple[str, ...] = ()
    date_col: str = "date"
    # the non-date key column the comparison binds its scope on (the
    # first of key_cols, typically 'code'); None for date-only grains.
    scope_col: str | None = None
    label: str = "source"

    @abstractmethod
    async def load(self, scope_values: Sequence | None = None):
        """The source records as one frame: ``key_cols + value_cols``,
        the date column datetime64[ns]. ``scope_values`` (the caller's
        run scope for ``scope_col``) narrows the records when given."""
        raise NotImplementedError

    def scope_values_of(self, frame) -> list:
        """The frame's own scope values (the bound candidate set for
        the target fetch — 'pass the scope you already hold')."""
        if self.scope_col is None:
            return []
        from _common.df_utils import host_unique

        return sorted(host_unique(frame[self.scope_col]))


class CsvSourceAdapter(SourceAdapter):
    """The staged csv download files under ``temps/<dataset>/``.

    Reads every file matching ``patterns`` (per-date files, year files,
    range chunks, combined CSVs — anything ``pd.read_csv`` handles with
    ``dtype=str``), skips the 0-byte/empty markers by size, normalizes
    the declared columns and dedupes the keys LAST-FILE-WINS (sorted
    file order = oldest first, so the freshest download of a key wins).
    A multi-source dataset whose cells need per-source priority merge
    should wrap its own converter (``load_and_merge``) in a
    :class:`CallableSourceAdapter` instead — the raw adapter is for
    single-source trees.
    """

    def __init__(
        self,
        root: str,
        patterns: Iterable[str],
        key_cols: Sequence[str],
        *,
        date_col: str = "date",
        value_cols: Sequence[str] = (),
        date_formats: Sequence[str] = ("%Y-%m-%d",),
        filename_date: bool = False,
        encoding: str = "utf-8-sig",
        label: str | None = None,
    ) -> None:
        self.root = root
        self.patterns = tuple(patterns)
        self.key_cols = tuple(key_cols)
        self.value_cols = tuple(value_cols)
        self.date_col = date_col
        self.date_formats = tuple(date_formats)
        self.filename_date = filename_date
        self.encoding = encoding
        self.label = label or f"csv:{root}"
        self.scope_col = self.key_cols[1] if len(self.key_cols) > 1 else None
        self.n_files = 0

    def _parse_dates(self, series):
        import pandas as pd

        for fmt in self.date_formats:
            try:
                return pd.to_datetime(series, format=fmt)
            except (ValueError, TypeError):
                continue
        return pd.to_datetime(series, errors="coerce")

    async def load(self, scope_values: Sequence | None = None):
        import pandas as pd
        from _common.df_utils import safe_columns

        files: list[str] = []
        for pattern in self.patterns:
            files.extend(_glob.glob(os.path.join(self.root, pattern)))
        files = sorted(set(files))
        frames = []
        for seq, path in enumerate(files):
            if os.path.getsize(path) < MIN_SOURCE_FILE_BYTES:
                continue  # the empty marker carries no keys
            frame = pd.read_csv(path, dtype=str, encoding=self.encoding)
            if frame.empty:
                continue
            present = set(safe_columns(frame))
            if self.date_col in present:
                # A declared non-ISO date column parses through the
                # declared format chain (to_dt64 normalizes downstream —
                # the formats are honored, not decorative).
                frame[self.date_col] = self._parse_dates(frame[self.date_col])
            if self.filename_date and self.date_col not in present:
                match = _FILENAME_DATE_RE.search(os.path.basename(path))
                if match is None:
                    continue
                import numpy as np

                ts = pd.to_datetime(match.group(1), format="%Y%m%d")
                buf = np.full(len(frame), ts.to_datetime64())
                frame[self.date_col] = buf
                present = present | {self.date_col}
            missing = [
                c for c in (*self.key_cols, *self.value_cols)
                if c not in present
            ]
            if missing:
                continue  # a file of another shape in the same tree
            frame["_file_seq"] = seq
            frames.append(
                frame[list(self.key_cols) + list(self.value_cols)
                      + ["_file_seq"]]
            )
        self.n_files = len(frames)
        if not frames:
            return None
        allf = pd.concat(frames, ignore_index=True)
        allf = allf.sort_values("_file_seq").drop_duplicates(
            subset=list(self.key_cols), keep="last")
        del allf["_file_seq"]
        out = _normalize_source_frame(
            allf, self.key_cols, self.value_cols, self.date_col)
        if scope_values and self.scope_col is not None:
            out = out[out[self.scope_col].isin(list(scope_values))]
        return out

    def describe(self) -> str:
        return f"{self.label} ({self.n_files} files)"


class DbSourceAdapter(SourceAdapter):
    """An upstream DB table as the source-of-record — the analysis /
    strategy tasks whose inputs are computed data (no staged files):
    the comparison reads the SOURCE table (lag-gated read connection)
    and compares it against the task's own target table."""

    def __init__(
        self,
        table: str,
        key_cols: Sequence[str],
        *,
        read_conn,
        date_col: str = "date",
        value_cols: Sequence[str] = (),
        date_from: datetime.date | None = None,
        date_to: datetime.date | None = None,
        label: str | None = None,
    ) -> None:
        self.table = table
        self.key_cols = tuple(key_cols)
        self.value_cols = tuple(value_cols)
        self.read_conn = read_conn
        self.date_col = date_col
        self.date_from = date_from
        self.date_to = date_to
        self.label = label or f"table:{table}"
        self.scope_col = self.key_cols[1] if len(self.key_cols) > 1 else None

    async def load(self, scope_values: Sequence | None = None):
        import pandas as pd
        from _common.build_commons import rec_cols
        from _common.sql_views import frag, render_sql_view

        if self.read_conn is None:
            raise ValueError(
                "DbSourceAdapter needs the task's lag-gated read_conn "
                "(the SOURCE read connection)"
            )
        key_select = ", ".join(self.key_cols)
        value_select = "".join(
            f", {c}::float8 AS {c}" for c in self.value_cols)
        scoped = self.scope_col is not None and scope_values
        if scoped:
            view = render_sql_view(
                _VIEW_DB_SOURCE,
                table=frag(self.table),
                key_select=frag(key_select),
                value_select=frag(value_select),
                date_col=frag(self.date_col),
                scope_col=frag(self.scope_col),
                scope_values=list(scope_values),
                date_from=self.date_from,
                date_to=self.date_to,
            )
        else:
            view = render_sql_view(
                _VIEW_DB_SOURCE_UNSCOPED,
                table=frag(self.table),
                key_select=frag(key_select),
                value_select=frag(value_select),
                date_col=frag(self.date_col),
                date_from=self.date_from,
                date_to=self.date_to,
            )
        rows = await self.read_conn.fetch(view.sql, *view.params)
        if not rows:
            return None
        cols = rec_cols(rows)
        out = pd.DataFrame(
            {c: pd.Series(cols[c]) for c in (*self.key_cols,
                                             *self.value_cols)}
        )
        # Same contract as the target side (str keys incl. int PK columns,
        # dt64[ns] dates, float64 values) so the key merges align.
        return _normalize_source_frame(
            out, self.key_cols, self.value_cols, self.date_col)

    def describe(self) -> str:
        return self.label


class CallableSourceAdapter(SourceAdapter):
    """The task's OWN loader as the source — md article/bulletin trees
    and other non-tabular sources (a wrapped
    ``builds.text.loaders.load_md_articles``, a dataset's
    ``load_and_merge`` converter). The callable returns the frame with
    ``key_cols + value_cols`` (sync or awaitable); the engine
    normalizes it to the comparison's contract."""

    def __init__(
        self,
        loader: Callable,
        key_cols: Sequence[str],
        *,
        date_col: str = "date",
        value_cols: Sequence[str] = (),
        label: str = "callable",
    ) -> None:
        import inspect

        self.loader = loader
        self.key_cols = tuple(key_cols)
        self.value_cols = tuple(value_cols)
        self.date_col = date_col
        self.label = label
        self.scope_col = self.key_cols[1] if len(self.key_cols) > 1 else None
        self._loader_is_async = inspect.iscoroutinefunction(loader)

    async def load(self, scope_values: Sequence | None = None):
        from _common.df_utils import safe_columns

        if self._loader_is_async:
            frame = await self.loader()
        else:
            frame = self.loader()
        if frame is None or frame.empty:
            return None
        # Column-presence guard (the same contract CsvSourceAdapter's
        # shape check gives file trees): a declared column the loader's
        # frame lacks is a wiring bug — fail loudly, not KeyError.
        present = set(safe_columns(frame))
        missing = [
            c for c in (*self.key_cols, *self.value_cols)
            if c not in present and c != self.date_col
        ]
        if missing:
            raise ValueError(
                f"{self.label}: loader frame lacks declared column(s) "
                f"{missing} — fix the adapter's key/value contract"
            )
        out = _normalize_source_frame(
            frame, self.key_cols, self.value_cols, self.date_col)
        if scope_values and self.scope_col is not None:
            out = out[out[self.scope_col].isin(list(scope_values))]
        return out

    def describe(self) -> str:
        return self.label


# ---------------------------------------------------------------------------
# the comparison result
# ---------------------------------------------------------------------------
class ArchivePlan(BaseModel):
    """The loggable decision of one archive comparison — WHAT the task
    computes (the recompute set = missing ∪ divergent) and what it
    found report-only (db-only rows). The frames behind the counts stay
    on the :class:`ArchiveComparison` that produced the plan."""
    model_config = ConfigDict(frozen=True)

    target_table: str
    source: str
    key_cols: tuple[str, ...]
    value_cols: tuple[str, ...]
    n_source_keys: int
    n_target_keys: int
    n_missing: int
    n_divergent: int
    n_db_only: int
    source_empty: bool = False
    missing_dates: tuple[datetime.date, ...] = ()
    divergent_dates: tuple[datetime.date, ...] = ()
    recompute_dates: tuple[datetime.date, ...] = ()

    @property
    def is_noop(self) -> bool:
        """Nothing to compute — the target already matches the source."""
        return self.n_missing == 0 and self.n_divergent == 0

    def summary(self) -> str:
        if self.source_empty:
            return (
                f"[archive] {self.source} holds no records — nothing "
                f"to compare {self.target_table} against (no purge, no "
                f"recompute)"
            )
        parts = [
            f"[archive] {self.source} vs {self.target_table}: "
            f"source {self.n_source_keys:,} keys, target "
            f"{self.n_target_keys:,} keys",
            f"missing {self.n_missing:,}",
        ]
        if self.value_cols:
            parts.append(f"divergent {self.n_divergent:,}")
        parts.append(f"db-only {self.n_db_only:,} (report-only)")
        if self.is_noop:
            parts.append("nothing to compute")
        else:
            span = ""
            if self.recompute_dates:
                span = (f" over {len(self.recompute_dates):,} dates "
                        f"({self.recompute_dates[0]} .. "
                        f"{self.recompute_dates[-1]})")
            parts.append(f"recompute {self.n_missing + self.n_divergent:,}"
                         f"{span}")
        return "; ".join(parts)


class ArchiveComparison:
    """One source-vs-target comparison (the ``--archive`` engine).

    ``run()`` loads the source records, fetches the target table's
    existing records bounded by the source's own dates and scope values
    (own-target connection), and splits the keys:

      missing    source keys the target lacks — recompute
      divergent  shared keys whose value columns differ beyond
                 ``atol + rtol·|target|`` — recompute (only when
                 ``value_cols`` is declared)
      db-only    target keys with no source record — REPORT ONLY

    Attributes after ``run()``: ``missing_frame`` / ``divergent_frame``
    / ``db_only_frame`` / ``recompute_frame`` (key columns; the recompute
    set is missing ∪ divergent) and ``plan`` (the
    :class:`ArchivePlan`).
    """

    def __init__(
        self,
        *,
        source: SourceAdapter,
        target_table: str,
        conn,
        read_conn=None,
        scope_values: Sequence | None = None,
        atol: float = DEFAULT_ATOL,
        rtol: float = DEFAULT_RTOL,
        logger=None,
    ) -> None:
        self.source = source
        self.target_table = target_table
        self.conn = conn
        self.read_conn = read_conn
        self._scope_narrow = list(scope_values) if scope_values else None
        self.atol = atol
        self.rtol = rtol
        self.logger = logger

        self.source_frame = None
        self.target_frame = None
        self.missing_frame = None
        self.divergent_frame = None
        self.db_only_frame = None
        self.recompute_frame = None
        self.plan: ArchivePlan | None = None

    # -- fetches ----------------------------------------------------------
    async def _fetch_target(self, date_candidates: list, scope_vals: list):
        import pandas as pd
        from _common.build_commons import rec_cols
        from _common.sql_views import frag, render_sql_view

        key_select = ", ".join(self.source.key_cols)
        value_select = "".join(
            f", {c}::float8 AS {c}" for c in self.source.value_cols)
        if self.source.scope_col is not None and scope_vals:
            view = render_sql_view(
                _VIEW_TARGET,
                table=frag(self.target_table),
                key_select=frag(key_select),
                value_select=frag(value_select),
                date_col=frag(self.source.date_col),
                date_candidates=date_candidates,
                scope_col=frag(self.source.scope_col),
                scope_values=scope_vals,
            )
        else:
            view = render_sql_view(
                _VIEW_TARGET_UNSCOPED,
                table=frag(self.target_table),
                key_select=frag(key_select),
                value_select=frag(value_select),
                date_col=frag(self.source.date_col),
                date_candidates=date_candidates,
            )
        rows = await self.conn.fetch(view.sql, *view.params)
        if not rows:
            return None
        cols = rec_cols(rows)
        out = pd.DataFrame(
            {c: pd.Series(cols[c]) for c in (*self.source.key_cols,
                                             *self.source.value_cols)}
        )
        # Same contract as the source side (str keys incl. int PK columns,
        # dt64[ns] dates, float64 values) so the key merges align.
        return _normalize_source_frame(
            out, self.source.key_cols, self.source.value_cols,
            self.source.date_col)

    # -- comparison (the sanctioned HOST core) ----------------------------
    # The key diff and value compare run on plain host numpy / python
    # sets, NOT frame merges: the two sides are built from different
    # parents (a staged-file loader's real-pandas frame vs a DB fetch's
    # cudf-proxied frame) and a pandas merge over that mixed parentage
    # dispatches into real-pandas internals with a proxy index — the
    # live "TypeError: all inputs must be Index" of 2026-12-16. This is
    # the gather/index-algorithm host core the cudf-dtypes skill
    # sanctions (unwrap once via host_array; the result frames
    # re-materialize through pd.Series/pd.DataFrame at the boundary).
    @staticmethod
    def _host_key_columns(frame, key_cols: Sequence[str], date_col: str) -> dict:
        """The key columns as ONE host-numpy boundary: the date column
        canonicalized to int64 ns (hashable, sortable), every other key
        column to fixed-width unicode str (matches the str-normalized
        source keys for int PK columns too)."""
        from _common.df_utils import host_array

        cols: dict = {}
        for c in key_cols:
            arr = host_array(frame[c].to_numpy())
            if c == date_col:
                arr = arr.astype("datetime64[ns]").astype("int64")
            else:
                arr = arr.astype("U")
            cols[c] = arr
        return cols

    @staticmethod
    def _key_tuples(cols: dict, key_cols: Sequence[str]) -> list:
        return list(zip(*(cols[c].tolist() for c in key_cols)))

    def _first_occurrences(self, tuples: list) -> list:
        """The distinct keys in first-occurrence order (the drop-
        duplicates(keep='first') contract)."""
        seen: set = set()
        out: list = []
        for t in tuples:
            if t not in seen:
                seen.add(t)
                out.append(t)
        return out

    def _frame_from_key_tuples(self, tuples: list):
        """The result frames re-materialized through pd.Series (the same
        parentage the fetch frames carry) — date back to datetime64[ns]."""
        import numpy as np
        import pandas as pd

        out = pd.DataFrame()
        for i, c in enumerate(self.source.key_cols):
            if c == self.source.date_col:
                out[c] = pd.Series(
                    list(np.array([t[i] for t in tuples],
                                  dtype="int64").astype("datetime64[ns]")))
            else:
                out[c] = pd.Series([t[i] for t in tuples])
        return out

    def _compare_core(self, src, tgt):
        """The full comparison on the host core. Returns (n_src_keys,
        n_tgt_keys, missing_keys, divergent_keys, db_only_keys,
        per-column divergent counts) — the key lists are
        first-occurrence-ordered tuples of the canonical keys."""
        import numpy as np
        from _common.df_utils import host_array

        key_cols = list(self.source.key_cols)
        src_tuples = self._key_tuples(
            self._host_key_columns(src, key_cols, self.source.date_col),
            key_cols)
        src_keys = self._first_occurrences(src_tuples)
        if tgt is None:
            return len(src_keys), 0, src_keys, [], [], {}
        tgt_tuples = self._key_tuples(
            self._host_key_columns(tgt, key_cols, self.source.date_col),
            key_cols)
        tgt_keys = self._first_occurrences(tgt_tuples)
        src_set = set(src_tuples)
        tgt_set = set(tgt_tuples)

        missing = self._first_occurrences(
            [t for t in src_tuples if t not in tgt_set])
        db_only = self._first_occurrences(
            [t for t in tgt_tuples if t not in src_set])
        if not self.source.value_cols:
            return (len(src_keys), len(tgt_keys), missing, [], db_only, {})

        # The shared keys (first occurrence on each side) for the value
        # comparison — gathered through the two positional dicts.
        matched = self._first_occurrences(
            [t for t in src_tuples if t in tgt_set])
        if not matched:
            return (len(src_keys), len(tgt_keys), missing, [], db_only, {})
        src_pos = {t: i for i, t in enumerate(src_tuples)}
        tgt_pos = {t: i for i, t in enumerate(tgt_tuples)}
        per_col: dict[str, int] = {}
        divergent_mask: np.ndarray | None = None
        for col in self.source.value_cols:
            svals = host_array(src[col].to_numpy()).astype("float64")
            tvals = host_array(tgt[col].to_numpy()).astype("float64")
            sm = np.array([svals[src_pos[t]] for t in matched])
            tm = np.array([tvals[tgt_pos[t]] for t in matched])
            # Null-aware: NULL ≡ NaN both directions; a null against a
            # value diverges; NaN > tol is False so both-null never flags.
            null_only = np.isnan(sm) != np.isnan(tm)
            delta = np.abs(sm - tm)
            tol = self.atol + self.rtol * np.abs(tm)
            col_mask = null_only | (delta > tol)
            per_col[col] = int(col_mask.sum())
            divergent_mask = col_mask if divergent_mask is None \
                else (divergent_mask | col_mask)
        divergent = [t for t, d in zip(matched, divergent_mask) if d]
        return (len(src_keys), len(tgt_keys), missing, divergent, db_only,
                per_col)

    # -- public -----------------------------------------------------------
    def missing_dates_by_scope(self) -> dict:
        """``{scope value: (dates...)}`` of the RECOMPUTE set (missing ∪
        divergent) — the per-code plan a per-code compute loop walks.
        Empty dict for date-only grains."""
        if self.recompute_frame is None or self.recompute_frame.empty:
            return {}
        if self.source.scope_col is None:
            return {}
        from _common.df_utils import host_unique, to_py_dates

        # A COPY of the key columns: to_py_dates mutates IN PLACE — the
        # recompute frame's date column must stay datetime64 so a later
        # filter_recompute merge (task frames are dt64) keeps matching.
        frame = to_py_dates(
            self.recompute_frame[list(self.source.key_cols)].copy(),
            [self.source.date_col])
        out: dict = {}
        for rec in frame[list(self.source.key_cols)].to_dict(
                orient="records"):
            out.setdefault(rec[self.source.scope_col], []).append(
                rec[self.source.date_col])
        return {
            k: tuple(sorted(dict.fromkeys(v))) for k, v in out.items()
        }

    def filter_recompute(self, frame):
        """The rows of ``frame`` whose keys are in the recompute set
        (missing ∪ divergent), as a NEW frame (index reset, original
        row order kept for pandas; the merge contract under cudf keeps
        left order for matching keys)."""
        if self.recompute_frame is None or self.recompute_frame.empty:
            return frame.iloc[0:0]
        return frame.merge(
            self.recompute_frame, on=list(self.source.key_cols),
            how="inner")

    async def run(self) -> ArchivePlan:
        import numpy as np
        from _common.df_utils import host_unique, to_py_dates

        src = await self.source.load(scope_values=self._scope_narrow)
        scope_vals: list = []
        if src is not None and src.empty:
            src = None
        if src is not None:
            scope_vals = self.source.scope_values_of(src)
            if self._scope_narrow is not None and scope_vals:
                keep = set(map(str, self._scope_narrow))
                scope_vals = [v for v in scope_vals if str(v) in keep]

        if src is None:
            self.plan = ArchivePlan(
                target_table=self.target_table,
                source=self.source.describe(),
                key_cols=self.source.key_cols,
                value_cols=self.source.value_cols,
                n_source_keys=0, n_target_keys=0, n_missing=0,
                n_divergent=0, n_db_only=0, source_empty=True,
            )
            if self.logger:
                self.logger.info(self.plan.summary())
            return self.plan

        # A COPY: to_py_dates mutates IN PLACE — extracting the date
        # candidates from src itself would leave its date column as
        # object python dates and break the ns-keyed merges below.
        date_series = to_py_dates(
            src[[self.source.date_col]].copy(),
            [self.source.date_col])[self.source.date_col]
        date_candidates = sorted(set(host_unique(date_series)))

        tgt = await self._fetch_target(date_candidates, scope_vals)
        if tgt is not None and tgt.empty:
            tgt = None

        # The comparison runs on the HOST core (see _compare_core — the
        # two sides carry different frame parentages, so no pandas merge
        # ever touches them); the result frames re-materialize through
        # pd.Series with the datetime64 date column intact for the
        # task-side merges.
        (n_src_keys, n_tgt_keys, missing_keys, divergent_keys, db_only_keys,
         per_col_counts) = self._compare_core(src, tgt)
        self.missing_frame = self._frame_from_key_tuples(missing_keys)
        self.divergent_frame = self._frame_from_key_tuples(divergent_keys)
        self.db_only_frame = self._frame_from_key_tuples(db_only_keys)
        # missing ∪ divergent — disjoint by construction (missing keys
        # have no target row, divergent keys share one).
        self.recompute_frame = self._frame_from_key_tuples(
            missing_keys + divergent_keys)

        date_idx = self.source.key_cols.index(self.source.date_col)

        def _dates_from(tuples) -> tuple:
            if not tuples:
                return ()
            days = np.array(
                [t[date_idx] for t in tuples],
                dtype="int64").astype("datetime64[ns]").astype(
                    "datetime64[D]")
            return tuple(sorted(set(days.astype(object).tolist())))

        self.plan = ArchivePlan(
            target_table=self.target_table,
            source=self.source.describe(),
            key_cols=self.source.key_cols,
            value_cols=self.source.value_cols,
            n_source_keys=n_src_keys,
            n_target_keys=n_tgt_keys,
            n_missing=len(missing_keys),
            n_divergent=len(divergent_keys),
            n_db_only=len(db_only_keys),
            missing_dates=_dates_from(missing_keys),
            divergent_dates=_dates_from(divergent_keys),
            recompute_dates=_dates_from(missing_keys + divergent_keys),
        )
        if self.logger:
            self.logger.info(self.plan.summary())
            if per_col_counts:
                detail = ", ".join(
                    f"{c}={n:,}" for c, n in per_col_counts.items())
                self.logger.info(f"[archive] divergent by column: {detail}")
        return self.plan
