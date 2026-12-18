"""Entry point for analysis.smallcap_rotation.

Run via ``python -m analysis.smallcap_rotation``.

Small-Cap Rotation — the large-cap-crowdedness vs 中小盘 rotation study
series, ONE row per trading date (analysis.smallcap_rotation; see
database/sql/analysis/smallcap_rotation.sql): the 中小盘 strategy
theme's equal-weight composite (the theme's active index members,
resolved from stats.sec_classification industry_id='STRAT_MID_SMALL'
at run time) measured against TWO comparators (2026-12-17,
user-directed "should study small cap vs large cap, and small cap vs
broadmarket index" — config.COMPARATORS): the large-cap index 沪深300
(config.LARGE_CAP_CODE, also the crowd gauge pool) and the broad-market
index 上证指数 (config.BROADMARKET_CODE) — daily returns, 20-row
realized vols, per-comparator daily excess, the large-cap crowd gauge
(crowdedness_score_ma5 of the 沪深300 pool from
analysis.market_crowdedness) with its trailing-1260-row percentile
rank and the >= 0.80 crowd-event flag, the forward cumulative
theme-vs-comparator excess over the next 5/10/20/60 rows per
comparator, each comparator's own forward 5/20-row returns, and (the
rise/fall spread study) the ROLLING two-curve gaps (spread_large /
spread_market — trailing 120-row rebase), the rot20 rotation rolls and
the comparators' shock z-scores (large_z / market_z).

THE PHENOMENON (2026-12-16 study, trailing-5y): when the large-cap
pool is crowded (gauge at >= the 80th pct of its own history), capital
rotates toward smaller capitalizations — the theme beats the LARGE-CAP
index over the following weeks (vs 沪深300: +0.25% / +0.42% / +0.53% /
+0.97% forward excess at 5/10/20/60 rows vs ~51-54% calm baseline, win
65-68%) and its ABSOLUTE fluctuation rises (fwd 20-row ann-vol 19.7%
after events vs 14.7% calm). The response builds with a LAG: a 10-20-
row rotation build, not a same-day jump. THE 2026-12-17 EXTENSION: the
rotation is a SIZE rotation, not small-cap alpha over the whole market
— vs 上证指数 the same events measure +0.09% / +0.07% / -0.11% / -0.78%
(win 23% at 60 rows) and the two daily excess series correlate only
0.62, so BOTH comparators are stored and the panel renders them side
by side. Serves the Market Crowdedness page's 中小盘 mode through
GET /api/analysis/market-crowdedness/small-cap.

Market-level grain — no --sec-type, no --codes: the pipeline covers no
code universe (ONE series; the theme membership is data-defined by the
classification, the benchmark/gauge is the metric parameter
config.BENCHMARK_CODE with its reason stated there).

Incremental by missing dates plus a REFRESH_ROWS trailing re-derive
(the forward excess matures — a row's fwd_excess_60 fills only after
60 more rows — and the rolling vols / percentile rank drift with new
bars); --force truncates and regenerates.

With --archive (user-directed 2026-12-16): the same FULL-HISTORY
missing-date plan WITHOUT the trailing refresh — this pipeline's own
planner is the per-key anti-join at a finer admission predicate than
the archive engine expresses (the source coverage is the benchmark's
close dates INTERSECTED with the theme's computed-row admission, a
post-compute predicate), so the plan runs directly with this reason
logged; db-only rows are reported, never deleted. Mutually exclusive
with --force.
"""
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

import time

import numpy as np

from _common.log_setup import setup_logging

from _common.data_analysis import DataAnalysis
from _common.db_commons import analyze_tables_async, truncate_table_async
from analysis._common import sanitize_for_db_insert
from analysis.smallcap_rotation import config
from analysis.smallcap_rotation.compute import RotationSeriesBuilder
from analysis.smallcap_rotation.fetch import SmallcapRotationSources
from analysis.smallcap_rotation.store import RotationStore

logger = setup_logging("smallcap_rotation")

ANALYSIS_NAME = config.ANALYSIS_NAME
ANALYSIS_DESCRIPTION = config.ANALYSIS_DESCRIPTION
TABLE = config.TABLE


class SmallcapRotationAnalysis(DataAnalysis):
    """``python -m analysis.smallcap_rotation`` — the large-cap
    crowdedness vs 中小盘 rotation study series."""

    title = ("ANALYZE SMALLCAP ROTATION — the 中小盘 composite vs the "
             "large-cap and broad-market comparators beside the "
             "large-cap crowd gauge")
    component = "smallcap_rotation"

    def add_arguments(self, parser) -> None:
        self.add_force_arg(parser)
        self.add_archive_arg(parser)

    def apply_args(self) -> None:
        pass

    def header_fields(self) -> dict:
        return {
            "tables": TABLE,
            "mode": ("FORCE (truncate + full recompute)"
                     if self.args.force
                     else "archive (full source-vs-DB comparison)"
                     if self.args.archive
                     else "incremental (missing dates + trailing refresh)"),
        }

    async def run(self) -> None:
        t0 = time.time()
        force = bool(self.args.force)

        logger.info("=" * 78)
        logger.info("  SMALLCAP ROTATION  (%s mode)",
                    "FORCE" if force
                    else "archive" if self.args.archive else "incremental")
        logger.info("=" * 78)

        # ---- [sr1/4] fetch sources (replica via the lag gate) ---------
        sources = SmallcapRotationSources(self.read_conn)
        members = await sources.fetch_theme_members()
        logger.info("[sr1/4] theme %s members: %s.",
                    config.THEME_INDUSTRY_ID, ", ".join(members))
        closes = await sources.fetch_closes(
            members + [stem_code for _, stem_code in config.COMPARATORS])
        crowd = await sources.fetch_crowd()
        logger.info("[sr1/4] %s close row(s), %s crowd row(s).",
                    f"{len(closes):,}", f"{len(crowd):,}")
        if closes.empty or crowd.empty:
            logger.info("[sr1/4] source reads empty — nothing to compute.")
            return

        # ---- [sr2/4] compute (full frame — the forward excess needs
        #      future rows; a trailing re-derive rides the same pass) --
        frame, contributing = RotationSeriesBuilder().build(
            closes, crowd, members)
        logger.info("[sr2/4] %s study row(s) (%.1fs).",
                    f"{len(frame):,}", time.time() - t0)
        if frame.empty:
            logger.info("[sr2/4] no defined rows — nothing to write.")
            return
        source_dates = set(_host_dates(frame["date"]))

        # ---- [sr3/4] plan + write --------------------------------------
        if force:
            await truncate_table_async(self.conn, TABLE)
            planned = None  # every row
        else:
            stored = await sources.fetch_stored_dates()
            missing = source_dates - stored
            if self.args.archive:
                # The pipeline's own planner IS the full-history
                # anti-join (see docstring) — exact missing only, no
                # trailing refresh; db-only rows are reported by the
                # morning checks, never deleted here.
                planned = missing
                logger.info(
                    "[sr3/4] [archive] full source-vs-DB plan: the "
                    "pipeline's own per-key anti-join runs directly "
                    "(finer admission predicate than the archive "
                    "engine — the source coverage intersects the "
                    "theme's computed-row admission).")
            else:
                planned = missing | set(
                    sorted(source_dates)[-config.REFRESH_ROWS:])
            if not planned:
                logger.info(
                    "[sr3/4] no missing dates, refresh window covered "
                    "— nothing to do.")
                await self.upsert_identity(
                    ANALYSIS_NAME, ANALYSIS_NAME, ANALYSIS_DESCRIPTION)
                return
            logger.info("[sr3/4] %s planned date(s): %s .. %s.",
                        f"{len(planned):,}", min(planned), max(planned))
            keep = np.array(sorted(planned), dtype="datetime64[D]") \
                .astype("datetime64[us]")
            frame = frame[frame["date"].isin(keep)]
            contributing = contributing[contributing["date"].isin(keep)]

        rows = _materialize_rows(frame, contributing, members)
        store = RotationStore()
        n = await store.upsert(self.conn, rows)
        if force:
            await analyze_tables_async(self.conn, [TABLE])
        logger.info("[sr3/4] wrote %s row(s).", f"{n:,}")

        # ---- [sr4/4] identity + sanity ---------------------------------
        await self.upsert_identity(
            ANALYSIS_NAME, ANALYSIS_NAME, ANALYSIS_DESCRIPTION)
        summary = await self.conn.fetchrow(f"""
            SELECT COUNT(*) AS n_rows, MIN(date) AS first_date,
                   MAX(date) AS last_date
              FROM {TABLE}
        """)
        if summary:
            logger.info(
                "[sr4/4] %s row(s), %s .. %s.",
                f"{summary['n_rows']:,}", summary["first_date"],
                summary["last_date"])


def _host_dates(date_col) -> list:
    """datetime64[us] column -> python dates (one host pass — the
    write-boundary convention)."""
    from _common.df_utils import host_array

    arr = host_array(date_col.to_numpy()).astype("datetime64[D]")
    return [np.datetime64(v, "D").item() for v in arr]


def _materialize_rows(frame, contributing, members: list[str]) -> list[dict]:
    """Row dicts for the upsert: sanitize + the three boundary-only
    columns (the nullable crowd-event flag, the member count and the
    comma-joined member evidence). ONE host pass over the small planned
    frame; the flag/count/values leave the frame ONCE per column via
    host_array (the cudf-dtypes write-boundary convention) so only
    python scalars reach asyncpg."""
    from _common.df_utils import host_array

    member_cols = [c for c in contributing.columns if c != "date"]
    members_by_date: dict = {}
    for date_val, row_mask in zip(
            _host_dates(contributing["date"]),
            host_array(
                contributing[member_cols].to_numpy()).astype(bool).tolist()):
        members_by_date[date_val] = ", ".join(
            m for m, on in zip(members, row_mask) if on)

    rows = sanitize_for_db_insert(
        frame.drop(columns=["is_crowd_event"]),
        numeric_cols=config.OUT_FLOAT_COLUMNS,
        round_to=None, date_cols=["date"])
    pct_vals = host_array(
        frame["crowd_large_pct"].to_numpy()).astype("float64")
    ev_vals = host_array(frame["is_crowd_event"].to_numpy()).astype(bool)
    n_vals = host_array(
        frame["theme_n"].to_numpy(dtype="object", na_value=None)).tolist()
    for r, p, e, n_val in zip(rows, pct_vals, ev_vals, n_vals):
        # No defined crowd row that day -> the event flag stays NULL.
        r["is_crowd_event"] = bool(e) if np.isfinite(p) else None
        r["theme_n"] = n_val
        r["theme_members"] = members_by_date.get(r["date"])
    return rows


def main() -> None:
    SmallcapRotationAnalysis().execute()


if __name__ == "__main__":
    main()
