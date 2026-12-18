"""analysis.market_crowdedness.pipeline — the entry pipeline class.

``MarketCrowdednessAnalysis`` (a :class:`DataAnalysis` subclass) owns
the run lifecycle: incremental scope, membership/names fetch, the
year-pinned coverage check, the chunked compute, the force/incremental
writes for the four output tables, and the identity + sanity summary.
The metric definition and layout live in the ``__main__.py`` docstring.
"""
from __future__ import annotations

import datetime
import gc
import logging
import time

import numpy as np
import pandas as pd

from _common.build_commons import rec_cols
from _common.data_analysis import DataAnalysis
from _common.db_commons import (
    analyze_tables_async,
    bulk_upsert_async,
    copy_frame_chunked_async,
)
from _common.df_utils import epoch_col_to_dt64, host_array, host_unique
from _common.labels import SEC_TYPE_CODE
from _common.sql_views import render_sql_view
from _common.sql_writes import render_sql_write
from analysis._common import diff_write_scope_async, sanitize_for_db_insert

from analysis.market_crowdedness.compute import _compute_crowdedness
from analysis.market_crowdedness.config import (
    ANALYSIS_DESCRIPTION,
    ANALYSIS_NAME,
    HOT_TECH_FLOAT_COLUMNS,
    HOT_TECH_OUT_COLUMNS,
    HOT_TECH_TABLE,
    INC_LOOKBACK_DAYS,
    OUT_COLUMNS,
    OUT_FLOAT_COLUMNS,
    PCT_WINDOW,
    PINNED_OUT_COLUMNS,
    SETS_OUT_COLUMNS,
    SETS_TABLE,
    TABLE,
    YEAR_TABLE,
)
from analysis.market_crowdedness.fetch import (
    _fetch_amounts,
    _fetch_membership,
    _fetch_returns,
    _fetch_stock_names,
    _fetch_tech,
)

logger = logging.getLogger(__name__)


class MarketCrowdednessAnalysis(DataAnalysis):
    """``python -m analysis.market_crowdedness`` — market crowdedness."""

    title = ("ANALYZE MARKET CROWDEDNESS — per-index/industry "
             "crowdedness curve")
    component = "market_crowdedness"
    # The page toggle exposes index + industry only; the pipeline covers
    # the same two sides (full active classified universe on both).
    sec_types = ("index", "industry")

    def add_arguments(self, parser) -> None:
        self.add_sec_type_arg(parser)
        self.add_force_arg(parser)
        self.add_archive_arg(parser)

    def apply_args(self) -> None:
        pass

    def header_fields(self) -> dict:
        return {
            "tables": ("analysis.market_crowdedness "
                       "(+_year, _hot_sets, _hot_tech)"),
            "sec_types": ", ".join(self.resolve_sec_types()),
            "mode": "FORCE (delete scoped sec_types + full recompute)"
                    if self.args.force
                    else "archive (full source-vs-DB comparison)"
                    if self.args.archive
                    else "incremental (missing dates only)",
        }

    async def run(self) -> None:
        t0 = time.time()
        scoped = self.resolve_sec_types()
        sec_type_codes = [SEC_TYPE_CODE[st] for st in scoped]
        force = bool(self.args.force)

        logger.info("\n" + "=" * 78)
        logger.info("  MARKET CROWDEDNESS v2  (%s mode, sec_types: %s)",
                    "FORCE" if force
                    else "archive" if self.args.archive else "incremental",
                    ", ".join(scoped))
        logger.info("=" * 78)

        # ---- [mc1/5] incremental scope: which dates are missing -------
        lo = datetime.date(1990, 1, 1)
        hi = datetime.date.today()
        target_dates: set | None = None
        # SOURCE read (stats.stock_liquidity_margin, built by builds.*) —
        # rides the lag-gated read conn.
        amt_range = await self.read_conn.fetchrow(
            "SELECT MIN(date) AS lo, MAX(date) AS hi "
            "FROM stats.stock_liquidity_margin WHERE trading_amount > 0"
        )
        if not force:
            target_dates = set()
            for st in scoped:
                st_code = SEC_TYPE_CODE[st]
                target_dates |= await self.find_missing_dates(
                    TABLE, ["stats.stock_identity"], sec_type=st_code)
                # The year variants share the rolling gates — their
                # missing dates piggyback on the same calendar diff.
                target_dates |= await self.find_missing_dates(
                    YEAR_TABLE, ["stats.stock_identity"],
                    sec_type=st_code)
                # The hot-tech aggregates share the same pool calendar —
                # their missing dates piggyback on the same diff (the
                # gates differ but the window clamp below bounds them
                # identically).
                target_dates |= await self.find_missing_dates(
                    HOT_TECH_TABLE, ["stats.stock_identity"],
                    sec_type=st_code)
            if self.args.archive:
                # --archive (user-directed 2026-12-16): the plan IS the
                # planner's own FULL-HISTORY date diff (identity calendar
                # vs the target per sec_type — every missing date
                # anywhere, clamped only by the unfillable pre-history /
                # warm-up edges below). The rendered comparison views are
                # not substituted: the source-of-record's grain is
                # (date, stock_code) rows of stats.stock_liquidity_margin
                # while the target's is (pool_code, sec_type, date) —
                # pools derived from member trading, no matching key the
                # source carries — and the shared target views cannot
                # bind sec_type. The db-only report below runs once per
                # scoped sec_type on the primary table; the year /
                # hot_sets / hot_tech satellites ride the same dates.
                await self._report_db_only_dates(scoped)
            if not target_dates:
                logger.info("[mc1/5] no missing dates — nothing to do.")
                await self.upsert_identity(
                    ANALYSIS_NAME, ANALYSIS_NAME, ANALYSIS_DESCRIPTION)
                return
            # Clamp to the amounts table's actual range: stock_identity
            # dates back to 2003 but stock_liquidity_margin starts ~2020,
            # and dates with no amount data can NEVER gain a row — without
            # the clamp every incremental run would recompute the full
            # window chasing unfillable pre-history dates. The FIRST
            # amounts date is excluded too: it has no previous traded day,
            # so its gross Δamt is zero by construction and no row can be
            # defined on it.
            if amt_range and amt_range["lo"] is not None:
                target_dates = {
                    d for d in target_dates
                    if amt_range["lo"] < d <= amt_range["hi"]
                }
                # Percentile warm-up: a row needs >= MIN_PCT_OBS (60)
                # defined pillar days of trailing history, so dates
                # before the 60th trading day after the first amounts
                # date can NEVER gain a row (same rationale as the
                # range clamp — without this edge every incremental run
                # chases the unfillable warm-up window). 120 calendar
                # days safely bounds 60 trading days incl. holiday
                # clustering; fillable dates later than a pool's own
                # inception are all past this edge.
                warmup_edge = (amt_range["lo"]
                               + datetime.timedelta(days=120))
                target_dates = {
                    d for d in target_dates if d >= warmup_edge
                }
            if not target_dates:
                logger.info(
                    "[mc1/5] missing dates all outside the amounts range "
                    "— nothing to do.")
                await self.upsert_identity(
                    ANALYSIS_NAME, ANALYSIS_NAME, ANALYSIS_DESCRIPTION)
                return
            lo = min(target_dates) - datetime.timedelta(
                days=INC_LOOKBACK_DAYS)
            hi = max(target_dates)
            logger.info("[mc1/5] %d missing date(s): %s .. %s "
                        "(+%d-day lookback)",
                        len(target_dates), min(target_dates), hi,
                        INC_LOOKBACK_DAYS)
        else:
            logger.info("[mc1/5] FORCE mode — full history recompute.")

        # ---- [mc2/5] membership + names ------------------------------
        # SOURCE reads (sec_composition / sec_classification /
        # stock_identity) — lag-gated read conn.
        members = await _fetch_membership(self.read_conn, scoped)
        if members.empty:
            logger.info("[mc2/5] no membership rows — nothing to compute.")
            return
        stock_codes = host_unique(members["stock_code"])
        names = await _fetch_stock_names(self.read_conn, stock_codes)
        n_pools = len(host_unique(members["pool_code"]))
        logger.info("[mc2/5] %d pool(s), %d member stock(s).",
                    n_pools, len(stock_codes))

        # ---- [mc1b/5] year-pinned coverage ---------------------------
        # A (pool, year) set can only be DERIVED from full history — an
        # incremental window never covers a past year's data. When a pool
        # is missing a frozen roster year (first run, a new pool, the
        # year roll, a pipeline-down gap) the pinned pass widens to
        # a FULL-window backfill — provided the gap pool has a member
        # that ever traded (a structurally roster-less pool must not
        # widen the window every night; _pinned_backfill_needed); the
        # rolling write is still guarded by its present-date safety
        # filter.
        frozen_sets = pd.DataFrame(
            columns=["sec_type", "pool_code", "hot_year", "hot_rank",
                     "stock_code"])
        if not force and amt_range and amt_range["lo"] is not None:
            frozen_sets = await self._load_frozen_sets(sec_type_codes)
            if await self._pinned_backfill_needed(
                frozen_sets, members, amt_range["lo"], amt_range["hi"],
            ):
                lo = min(lo, amt_range["lo"])
                logger.info(
                    "[mc1b/5] frozen-roster coverage gap — pinned "
                    "FULL-window backfill this run.")
            else:
                logger.info("[mc1b/5] frozen rosters OK "
                            "(%s roster row(s)).", f"{len(frozen_sets):,}")

        # ---- [mc3/5] amounts + returns + tech + compute --------------
        # SOURCE reads (stock_liquidity_margin / stock_basic_stats /
        # v_stock_daily) — lag-gated read conn.
        amt = await _fetch_amounts(self.read_conn, stock_codes, lo, hi)
        ret = await _fetch_returns(self.read_conn, stock_codes, lo, hi)
        tech = await _fetch_tech(self.read_conn, stock_codes, lo, hi)
        logger.info("[mc3/5] %s amount row(s), %s return row(s), "
                    "%s tech row(s) in window — computing.",
                    f"{len(amt):,}", f"{len(ret):,}", f"{len(tech):,}")
        out, pinned_out, sets_out, tech_out = _compute_crowdedness(
            members, amt, ret, tech, names, frozen_sets)
        del members, amt, ret, tech
        gc.collect()
        logger.info("        -> %s crowdedness row(s), %s pinned "
                    "row(s), %s roster row(s), %s hot-tech row(s) "
                    "(%.1fs)",
                    f"{len(out):,}", f"{len(pinned_out):,}",
                    f"{len(sets_out):,}", f"{len(tech_out):,}",
                    time.time() - t0)
        if (out.empty and pinned_out.empty and sets_out.empty
                and tech_out.empty):
            logger.info("        no defined rows — nothing to write.")
            return

        # ---- [mc4/5] write --------------------------------------------
        if force:
            await self.delete_sec_type_rows(
                [TABLE, YEAR_TABLE, SETS_TABLE, HOT_TECH_TABLE],
                sec_type_codes)
            # copy_frame_chunked_async defaults keep the bulk-write
            # discipline engaged: partition-key-aligned chunks, one
            # COMMIT per chunk, the 0.5 s inter-chunk cool-down (10 s
            # once the write reaches 20+ chunks) and the replica-lag
            # wait (chunk_pause_s=None would disable them — never pass
            # it here).
            n = await copy_frame_chunked_async(
                self.conn, TABLE, out,
                columns=OUT_COLUMNS,
                numeric_cols=OUT_FLOAT_COLUMNS,
                round_to=None,  # pre-rounded in _compute_crowdedness
                date_cols=["date"],
                label="[mc4/5]",
            )
            n_q = 0
            if not pinned_out.empty:
                n_q = await copy_frame_chunked_async(
                    self.conn, YEAR_TABLE, pinned_out,
                    columns=PINNED_OUT_COLUMNS,
                    numeric_cols=OUT_FLOAT_COLUMNS,
                    round_to=None,  # pre-rounded in _finalize_pillars
                    date_cols=["date"],
                    label="[mc4/5]",
                )
            n_s = 0
            if not sets_out.empty:
                n_s = await copy_frame_chunked_async(
                    self.conn, SETS_TABLE, sets_out,
                    columns=SETS_OUT_COLUMNS,
                    numeric_cols=[],
                    round_to=None,
                    date_cols=[],
                    label="[mc4/5]",
                )
            n_t = 0
            if not tech_out.empty:
                n_t = await copy_frame_chunked_async(
                    self.conn, HOT_TECH_TABLE, tech_out,
                    columns=HOT_TECH_OUT_COLUMNS,
                    numeric_cols=HOT_TECH_FLOAT_COLUMNS,
                    round_to=None,  # pre-rounded in _compute_pool_batch
                    date_cols=["date"],
                    label="[mc4/5]",
                )
            await analyze_tables_async(
                self.conn,
                [TABLE, YEAR_TABLE, SETS_TABLE, HOT_TECH_TABLE])
            logger.info("[mc4/5] wrote %s row(s), %s pinned row(s), "
                        "%s roster row(s), %s hot-tech row(s).",
                        f"{n:,}", f"{n_q:,}", f"{n_s:,}", f"{n_t:,}")
        else:
            to_write = await self._filter_missing_dates(
                out, TABLE, sec_type_codes)
            rows = sanitize_for_db_insert(
                to_write, numeric_cols=OUT_FLOAT_COLUMNS,
                round_to=None, date_cols=["date"],
            )
            n = 0
            if rows:
                n = await bulk_upsert_async(
                    self.conn, TABLE, rows,
                    key_columns=["code", "sec_type", "date"],
                )
            open_year: int | None = None
            if amt_range and amt_range["hi"] is not None:
                open_year = int(amt_range["hi"].year)
            n_q = await self._write_pinned_incremental(
                pinned_out, sec_type_codes, open_year)
            n_s = await self._write_sets_incremental(sets_out)
            to_write_t = await self._filter_missing_dates(
                tech_out, HOT_TECH_TABLE, sec_type_codes)
            rows_t = sanitize_for_db_insert(
                to_write_t, numeric_cols=HOT_TECH_FLOAT_COLUMNS,
                round_to=None, date_cols=["date"],
            )
            n_t = 0
            if rows_t:
                n_t = await bulk_upsert_async(
                    self.conn, HOT_TECH_TABLE, rows_t,
                    key_columns=["code", "sec_type", "date"],
                )
            logger.info("[mc4/5] wrote %s row(s), %s pinned row(s), "
                        "%s roster row(s), %s hot-tech row(s).",
                        f"{n:,}", f"{n_q:,}", f"{n_s:,}", f"{n_t:,}")

        # ---- [mc5/5] identity + sanity summary ------------------------
        await self.upsert_identity(
            ANALYSIS_NAME, ANALYSIS_NAME, ANALYSIS_DESCRIPTION)
        summary = await self.conn.fetch("""
            SELECT sec_type, COUNT(*) AS n_rows,
                   COUNT(DISTINCT code) AS n_codes,
                   MIN(date) AS first_date, MAX(date) AS last_date,
                   ROUND(AVG(crowdedness_score), 4) AS avg_score,
                   ROUND(MAX(crowdedness_score), 4) AS max_score,
                   COUNT(comovement) AS n_comovement,
                   COUNT(valuation) AS n_valuation,
                   ROUND(AVG(comovement), 4) AS avg_comovement,
                   ROUND(AVG(valuation), 4) AS avg_valuation,
                   ROUND(AVG(top1_share), 4) AS avg_top1,
                   ROUND(AVG(top10_share), 4) AS avg_top10,
                   ROUND(AVG(effective_n), 2) AS avg_effective_n
            FROM analysis.market_crowdedness
            GROUP BY sec_type ORDER BY sec_type
        """)
        logger.info("\n      Summary by sec_type:")
        for r in summary:
            logger.info("        sec_type=%s: %s rows . %s codes . "
                        "%s -> %s . avg=%s max=%s . comovement(%s rows) "
                        "avg=%s . valuation(%s rows) avg=%s . "
                        "top1=%s top10=%s effN=%s",
                        r["sec_type"], f"{r['n_rows']:,}", r["n_codes"],
                        r["first_date"], r["last_date"],
                        r["avg_score"], r["max_score"],
                        f"{r['n_comovement']:,}", r["avg_comovement"],
                        f"{r['n_valuation']:,}", r["avg_valuation"],
                        r["avg_top1"], r["avg_top10"], r["avg_effective_n"])
        sample = await self.conn.fetch("""
            SELECT code, sec_type, date, crowdedness_score,
                   concentration, flow_change, comovement, valuation,
                   top1_share, top5_share, top10_share, effective_n,
                   concentration_pct, flow_pct, comovement_pct,
                   valuation_pct, top_stocks
            FROM analysis.market_crowdedness
            WHERE date = (SELECT MAX(date) FROM analysis.market_crowdedness)
            ORDER BY crowdedness_score DESC
            LIMIT 5
        """)
        logger.info("      Latest-date top-5 crowdedness sample:")
        for r in sample:
            logger.info("        %s (sec_type=%s) %s: score=%s "
                        "conc=%s/%s flow=%s/%s cmv=%s/%s val=%s/%s "
                        "top1/5/10=%s/%s/%s effN=%s | %s",
                        r["code"], r["sec_type"], r["date"],
                        r["crowdedness_score"],
                        r["concentration"], r["concentration_pct"],
                        r["flow_change"], r["flow_pct"],
                        r["comovement"], r["comovement_pct"],
                        r["valuation"], r["valuation_pct"],
                        r["top1_share"], r["top5_share"],
                        r["top10_share"], r["effective_n"],
                        (r["top_stocks"][:50] + "…")
                        if r["top_stocks"] and len(r["top_stocks"]) > 50
                        else r["top_stocks"])

        # Year-pinned + hot-tech store summary — the CHEAP read
        # (analysis/market_crowdedness/pipeline/store_summary: COUNT(*)
        # over the per-partition date indexes + the index-edge MAX(date)
        # frontier). The former full-history GROUP BY censuses sorted the
        # 5.4M-row year table (24.5s/run — monitor.sql_audit f069fe5f)
        # and the hot-tech store (5.7s/run — d0a28d17) every run just to
        # log counts; the audit trail's decision-bearing counts are the
        # run's own [mc4/5] write lines above, and the coverage still
        # shows here (row count + frontier date per store).
        store_rows = await self.conn.fetch(render_sql_view(
            "analysis/market_crowdedness/pipeline/store_summary",
        ).sql)
        stores = {r["store"]: r for r in store_rows}
        year_s = stores.get("year")
        tech_s = stores.get("hot_tech")
        n_rosters = await self.conn.fetchval(
            "SELECT COUNT(*) FROM analysis.market_crowdedness_hot_sets")
        logger.info("\n      Year-pinned store (%s roster row(s)): "
                    "~%s rows, through %s",
                    f"{n_rosters:,}",
                    f"{int(year_s['n_rows']):,}" if year_s else "0",
                    year_s["last_date"] if year_s else None)
        logger.info("      Hot-tech store: ~%s rows, through %s",
                    f"{int(tech_s['n_rows']):,}" if tech_s else "0",
                    tech_s["last_date"] if tech_s else None)
        tsample = await self.conn.fetch("""
            SELECT code, sec_type, date, hot_n,
                   mean_px_vs_ma20, mean_px_vs_ma20_pct,
                   mean_rsi14, mean_roc20, mean_amt_vs_ma20, mean_ret
            FROM analysis.market_crowdedness_hot_tech
            WHERE date = (SELECT MAX(date)
                          FROM analysis.market_crowdedness_hot_tech)
            ORDER BY mean_px_vs_ma20_pct DESC NULLS LAST
            LIMIT 5
        """)
        logger.info("      Latest-date top-5 hot-tech sample "
                    "(by mean_px_vs_ma20_pct):")
        for r in tsample:
            logger.info("        %s (sec_type=%s) %s: hot_n=%s "
                        "px20=%s/%s rsi=%s roc=%s amt20=%s ret=%s",
                        r["code"], r["sec_type"], r["date"], r["hot_n"],
                        r["mean_px_vs_ma20"], r["mean_px_vs_ma20_pct"],
                        r["mean_rsi14"], r["mean_roc20"],
                        r["mean_amt_vs_ma20"], r["mean_ret"])

        logger.info("\n  market_crowdedness wall time: %.1fs",
                    time.time() - t0)

    # ------------------------------------------------------------------
    #  Incremental write helper
    # ------------------------------------------------------------------

    async def _report_db_only_dates(self, scoped: list[str]) -> None:
        """--archive db-only report (user-directed 2026-12-16): dates the
        primary table holds per scoped sec_type that the amounts calendar
        (the DISTINCT dates stats.stock_liquidity_margin carries with
        trading_amount > 0 — the source-of-record every pool row is
        derived from) does not. REPORT ONLY — never deleted. Operator-
        triggered mode only, so the full-table DISTINCT read is paid
        once per run."""
        source_dates = {
            r["date"] for r in await self.read_conn.fetch(
                "SELECT DISTINCT date FROM stats.stock_liquidity_margin "
                "WHERE trading_amount > 0")
        }
        for st in scoped:
            st_code = SEC_TYPE_CODE[st]
            rows = await self.conn.fetch(
                f"SELECT DISTINCT date FROM {TABLE} WHERE sec_type = $1",
                st_code,
            )
            db_only = sorted(
                {r["date"] for r in rows} - source_dates)
            if db_only:
                logger.info(
                    "[mc1/5] [archive] %s: %d date(s) stored but not in "
                    "the amounts calendar (db-only, report-only): "
                    "%s .. %s", st, len(db_only), db_only[0], db_only[-1])

    async def _filter_missing_dates(
        self, frame: pd.DataFrame, table: str, sec_type_codes: list,
    ) -> pd.DataFrame:
        """Post-compute incremental safety filter: keep only rows whose
        date is still missing for this sec_type in ``table`` (the
        rolling path's present-date guard, shared with the hot-tech
        write)."""
        kept: list[pd.DataFrame] = []
        for code in sec_type_codes:
            part = frame[frame["sec_type"] == code]
            if part.empty:
                continue
            rows_seen = await self.conn.fetch(
                f"SELECT DISTINCT date FROM {table} WHERE sec_type = $1",
                code,
            )
            present = {r["date"] for r in rows_seen if r["date"]}
            if present:
                miss_arr = np.array(
                    sorted(present), dtype="datetime64[D]"
                ).astype("datetime64[us]")
                part = part[~part["date"].isin(miss_arr)]
            if not part.empty:
                kept.append(part)
        return (pd.concat(kept, ignore_index=True)
                if kept else frame.iloc[0:0])

    # ------------------------------------------------------------------
    #  Year-pinned helpers (frozen-roster IO + incremental writes)
    # ------------------------------------------------------------------

    async def _load_frozen_sets(self, sec_type_codes: list) -> pd.DataFrame:
        """The closed-year rosters for the scoped sec_types —
        [sec_type, pool_code, hot_year(int64), hot_rank, stock_code];
        empty when nothing is frozen yet."""
        cols = ["sec_type", "pool_code", "hot_year", "hot_rank",
                "stock_code"]
        # analysis/market_crowdedness/pipeline/frozen_hot_sets
        view = render_sql_view(
            "analysis/market_crowdedness/pipeline/frozen_hot_sets",
            sec_types=sec_type_codes,
        )
        rows = await self.conn.fetch(view.sql, *view.params)
        if not rows:
            return pd.DataFrame(columns=cols)
        df = pd.DataFrame(rec_cols(rows), columns=cols)
        df["sec_type"] = df["sec_type"].astype("int16")
        df["hot_year"] = df["hot_year"].astype("int64")
        df["hot_rank"] = df["hot_rank"].astype("int64")
        return df

    def _pinned_gap_pools(
        self,
        frozen_sets: pd.DataFrame,
        members: pd.DataFrame,
        amt_lo: datetime.date,
        amt_hi: datetime.date,
    ) -> dict[tuple[int, str], set[str]]:
        """The (sec_type, pool) -> member-stock map of the pools lacking
        a frozen roster for some year they should cover (all data years
        since their first frozen one) — those sets derive only from FULL
        history, so this is the CANDIDATE set for a full-window backfill,
        before :meth:`_pinned_backfill_needed` verifies the pools can
        derive a roster at all. An empty roster frame (first run) makes
        every membership pool a candidate. Host walk over the small
        roster/membership frames."""
        gaps: dict[tuple[int, str], set[str]] = {}
        if members.empty:
            return gaps
        data_years = list(range(amt_lo.year, amt_hi.year + 1))
        frozen_map: dict[tuple[int, str], set[int]] = {}
        if not frozen_sets.empty:
            sec_h = host_array(frozen_sets["sec_type"].to_numpy()).astype(
                "int64")
            pool_h = host_array(frozen_sets["pool_code"].to_numpy())
            year_h = host_array(frozen_sets["hot_year"].to_numpy()).astype(
                "int64")
            for s, p, y in zip(sec_h, pool_h, year_h):
                frozen_map.setdefault((int(s), str(p)), set()).add(int(y))
        m_sec = host_array(members["sec_type"].to_numpy()).astype("int64")
        m_pool = host_array(members["pool_code"].to_numpy())
        m_stock = host_array(members["stock_code"].to_numpy())
        for s, p, c in zip(m_sec.tolist(), m_pool.tolist(),
                           m_stock.tolist()):
            key = (int(s), str(p))
            if key in gaps:
                gaps[key].add(str(c))
                continue
            ks = frozen_map.get(key)
            if not ks:
                gap = True  # a pool with no frozen roster at all
            else:
                first = min(ks)
                gap = any(y >= first and y not in ks for y in data_years)
            if gap:
                gaps[key] = {str(c)}
        return gaps

    async def _pinned_backfill_needed(
        self,
        frozen_sets: pd.DataFrame,
        members: pd.DataFrame,
        amt_lo: datetime.date,
        amt_hi: datetime.date,
    ) -> bool:
        """True when a roster gap can actually be closed by a FULL-window
        backfill: at least one gap pool has a member that EVER traded.

        A pool none of whose members has any trading-amount row over the
        whole history is structurally roster-less — no load window can
        derive a set for it — so it must not widen the window (one such
        pool kept the coverage check failing on EVERY incremental run,
        re-fetching + recomputing the full history nightly; the
        2026-11-26 coverage study). The verification probes the amounts
        table over the gap pools' members only (a PK lookup per code), so
        normal nights — no gap — pay nothing."""
        gaps = self._pinned_gap_pools(frozen_sets, members, amt_lo, amt_hi)
        if not gaps:
            return False
        stocks = sorted({c for cs in gaps.values() for c in cs})
        # analysis/market_crowdedness/pipeline/pools_with_amounts
        view = render_sql_view(
            "analysis/market_crowdedness/pipeline/pools_with_amounts",
            stock_codes=stocks,
        )
        traded = {
            # SOURCE probe (stats.stock_liquidity_margin) — read conn.
            r["stock_code"] for r in await self.read_conn.fetch(
                view.sql, *view.params)
        }
        real = {k for k, cs in gaps.items() if cs & traded}
        logger.info(
            "[mc1b/5] roster coverage: %d gap pool(s), %d structurally "
            "roster-less (excluded: %s), %d closeable -> %s",
            len(gaps), len(gaps) - len(real),
            ", ".join(f"{p}(st={s})" for s, p in
                      sorted(set(gaps) - real)[:8]) or "none",
            len(real),
            "full-window backfill" if real else "no backfill")
        if len(real) < len(gaps):
            logger.info(
                "[mc1b/5] %d roster-gap pool(s) have NO member that ever "
                "traded — structurally roster-less, excluded from the "
                "coverage check: %s", len(gaps) - len(real),
                ", ".join(f"{p}(st={s})" for s, p in
                          sorted(set(gaps) - real)[:8]))
        return bool(real)

    async def _write_pinned_incremental(
        self,
        pinned_out: pd.DataFrame,
        sec_type_codes: list,
        open_year: int | None,
    ) -> int:
        """Year variants, split by write semantics:

          - MISSING (hot_year, date) pairs are conflict-free by
            construction -> the throttled COPY path (the first backfill
            is millions of rows — an upsert of that size took the server
            down 2026-11-14).
          - PRESENT rows of CLOSED years are not rewritten (their stored
            history stays as-is).
          - PRESENT rows of the OPEN year are DIFF-written over the
            frame's FULL-HISTORY tail only (analysis._common
            diff_write_scope_async): rows IS DISTINCT FROM the stored
            row are upserted, one statement + COMMIT per changed-row
            chunk — only what actually moved, where the former blind
            upsert rewrote every present open-year row (the whole
            open-year span, ~775K rows on a full-window night).

        Why the tail only: a row's percentile is its rank within its own
        trailing PCT_WINDOW pool-date rows, NaN-padded at the head of
        the frame it is computed in — so a WINDOWED recompute gives
        every row less than PCT_WINDOW rows from the frame start a
        percentile over a TRUNCATED history. Overwriting those stored
        rows from the window would replace correct full-history values
        with truncated ones (it was masked while the nightly full-window
        backfill recomputed everything with full history; the 2026-11-26
        coverage study). Present rows whose trailing window lies wholly
        inside the frame are the only ones the window can restate
        correctly. Nothing is deleted: an open-year row the windowed
        frame no longer produces may simply be a warm-up artifact."""
        if pinned_out.empty:
            return 0
        n_written = 0
        for code in sec_type_codes:
            part = pinned_out[pinned_out["sec_type"] == code]
            if part.empty:
                continue
            # analysis/market_crowdedness/pipeline/year_present_pairs
            view = render_sql_view(
                "analysis/market_crowdedness/pipeline/year_present_pairs",
                sec_type=code,
            )
            rows = await self.conn.fetch(view.sql, *view.params)
            part = part.assign(_present=np.int8(0))
            if rows:
                c = rec_cols(rows)
                c["date"] = epoch_col_to_dt64(c["date"])
                present = pd.DataFrame(c, columns=["hot_year", "date"])
                present = present.assign(_hit=np.int8(1))
                part = part.merge(
                    present, on=["hot_year", "date"], how="left")
                part["_present"] = part["_present"].where(
                    part["_hit"].isna(), np.int8(1))
                part = part.drop(columns=["_hit"])
            is_present = part["_present"] == 1
            # Without an open year (no amounts) nothing is an overwrite.
            is_open = (part["hot_year"] == open_year
                       if open_year is not None
                       else part["hot_year"].isna())

            missing = part[~is_present].drop(columns=["_present"])
            if not missing.empty:
                # COPY with no purge: the missing-pair filter guarantees
                # the PKs are absent (the db-sql-write conflict-free rule
                # satisfied by the filter, not a DELETE).
                n_written += await copy_frame_chunked_async(
                    self.conn, YEAR_TABLE, missing,
                    columns=PINNED_OUT_COLUMNS,
                    numeric_cols=OUT_FLOAT_COLUMNS,
                    round_to=None,  # pre-rounded in _finalize_pillars
                    date_cols=["date"],
                    label="[mc4/5]",
                )

            open_rows = part[is_open]
            if open_rows.empty:
                continue
            # Per-pool date position inside the frame — over EVERY
            # open-year row the frame holds, present or not (the
            # percentile history ran over all of them): the trailing
            # PCT_WINDOW rows lie wholly in the frame from position
            # PCT_WINDOW - 1 on; earlier positions = truncated history.
            # (sec_type, code, date) is unique here, so the sort order
            # is deterministic without a stable-sort request.
            open_rows = open_rows.sort_values(["sec_type", "code", "date"])
            open_rows = open_rows.assign(_pos=open_rows.groupby(
                ["sec_type", "code"], sort=False).cumcount())
            in_tail = open_rows["_pos"] >= PCT_WINDOW - 1
            is_stored = open_rows["_present"] == 1
            n_warmup = int((is_stored & ~in_tail).sum())
            tail = open_rows[is_stored & in_tail].drop(
                columns=["_present", "_pos"])
            if n_warmup:
                logger.info(
                    "[mc4/5] %s open-year row(s) inside the window's "
                    "warm-up region left as stored (truncated trailing "
                    "history — not rewritable from the window)",
                    f"{n_warmup:,}")
            if tail.empty:
                continue
            n_up, _ = await diff_write_scope_async(
                self.conn, table=YEAR_TABLE, frame=tail,
                columns=PINNED_OUT_COLUMNS,
                key_cols=("code", "sec_type", "hot_year", "date"),
                scope_where_sql="s.sec_type = $1 AND s.hot_year = $2",
                scope_params=[int(code), int(open_year)],
                label=f"crowdedness_year[open {open_year}]",
                delete_vanished=False,
            )
            n_written += n_up
        return n_written

    async def _write_sets_incremental(self, sets_out: pd.DataFrame) -> int:
        """Replace the DERIVED rosters: per (sec_type, year) delete
        exactly the re-derived pools' rows, then upsert the fresh sets —
        a plain upsert would leave stale members of a shrunken roster."""
        if sets_out.empty:
            return 0
        # Group the derived (sec_type, year) blocks — host walk over
        # the small roster frame.
        y_h = host_array(sets_out["hot_year"].to_numpy()).astype("int64")
        st_h = host_array(sets_out["sec_type"].to_numpy()).astype("int64")
        code_h = host_array(sets_out["code"].to_numpy())
        groups: dict[tuple[int, int], set[str]] = {}
        for s, y, c in zip(st_h, y_h, code_h):
            groups.setdefault((int(s), int(y)), set()).add(str(c))
        for (s, y), codes in groups.items():
            # market_crowdedness/pipeline/market_crowdedness_hot_sets/
            # delete_derived
            write = render_sql_write(
                "analysis/market_crowdedness/pipeline/"
                "market_crowdedness_hot_sets/delete_derived",
                s, y, sorted(codes),
            )
            await self.conn.execute(write.sql, *write.params)
        row_dicts = sanitize_for_db_insert(
            sets_out, numeric_cols=[],
            round_to=None, date_cols=[],
        )
        if not row_dicts:
            return 0
        return await bulk_upsert_async(
            self.conn, SETS_TABLE, row_dicts,
            key_columns=["code", "sec_type", "hot_year", "stock_code"],
        )
