"""Batched fetch→backtest→upsert runner shared across strategies.

A strategy package provides two callables:
  - fetch_signal_fn(conn, sec_type, codes) -> DataFrame
  - backtest_fn(df, params, sec_type, codes) -> List[decision dict]

and this runner handles the rest:
  - discovering all codes (when --codes omitted / --all given)
  - batching large code sets (BATCH_SIZE) to bound peak memory
  - the INCREMENTAL plan: which codes need work at all (see below)
  - inserting ONE strategy_seq PER CODE (pure identity row) + its 1:1
    strategy_results row (run RESULTS: dates, total_buy_cost, first-buy
    normalization anchor, P&L summary) — or extending the code's LIVE run
  - bulk-inserting that code's decisions under its own seq_id (each decision
    carries normalized_fill_price, base = 100 at the first BUY fill)
  - consistent logging

No fixed capital: all metrics in normalized units (base=100 at first BUY).
Money uses shares = total_qty / 100; cash = cumulative (qty/100) × norm_price;
total_buy_cost = peak capital deployed = (max(total_qty_after)/100) ×
normalized_mean_buy_price — the risk score's loss_fraction denominator and
the Portfolio list's return_pct basis (the UI's return metric is the
annualized return on an assumed start cash of 100, computed by the API).

INCREMENTAL MISSING-DATE RUN (2026-11-28) — one live run per (strategy,
sec_type, code, config), extended in place. ``run_one_sec_type`` first
gives every code a verdict (:class:`strategy._common.incremental.
IncrementalPlanner`): a code whose live run already covers its bars (and
has its risk row) is skipped BEFORE any fetch; the others are recomputed
whole (the signal sources revise history, so that is the only exact
way), the stored rows before the live run's end_date are verified
against the recompute (:class:`HeadDiff`), and only the missing /
changed dates are written (:class:`TailWriter`). A head whose position
path differs → the run is rebuilt in place; head decisions whose
EVIDENCE text drifted → refreshed with a two-column UPDATE; a changed
config (fingerprint) → a new run, the old one kept as inactive history;
``--force`` → rebuild in place. A live run whose recompute decides
nothing (the strategy's signals no longer fire for that code) is
deactivated and kept. The returned :class:`RunOutcome` carries the
touched seq ids — the risk pass recomputes exactly those, never the
superseded history.

``run_one_sec_type`` / ``discover_and_run`` are methods of the conn-scoped
:class:`StrategyRunner`; the pure helpers ``_compute_total_buy_cost`` /
``_compute_info_fields`` stay module-level.
"""
from __future__ import annotations

import time
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional

import numpy as np

from _common.df_utils import host_array
from _common.labels import SEC_TYPE_CODE
from strategy._common.constants import BATCH_SIZE
from strategy._common.db import print_build_header, print_wall_time
from strategy._common.fetch import discover_available_codes
from strategy._common.incremental import (
    ExtendWrite,
    HeadDiff,
    HeadVerdict,
    IncrementalPlanner,
    RunOutcome,
    RunResults,
    StoredRun,
    StoredRunLoader,
    TailWriter,
    Verdict,
)
from strategy._common.upsert import (
    assign_decision_no, upsert_strategy_seq, insert_strategy_results,
    insert_decisions,
    insert_daily_rows,
)

import logging
logger = logging.getLogger(__name__)


def _compute_total_buy_cost(decisions: List[Dict[str, Any]]) -> float:
    """Peak capital deployed = (max(total_qty_after) / 100) ×
    normalized_mean_buy_price at that decision.

    Money uses shares = total_qty / 100 (normalized share count). All metrics
    are in normalized units (base=100 at first BUY). Stored on
    strategy_results as the risk score's loss_fraction denominator and the
    Portfolio list's return_pct basis.
    """
    if not decisions:
        return 0.0
    max_d = max(decisions, key=lambda d: d.get("total_qty_after") or 0.0)
    return (max_d.get("total_qty_after") or 0.0) / 100.0 * \
           (max_d.get("normalized_mean_buy_price") or 0.0)


def _compute_info_fields(
    code_decisions: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Derive the strategy_results row fields from one code's decisions.

    Returns a dict with: total_buy_cost, first_buy_date, first_buy_fill_price,
    total_realized_pnl, total_abs_pnl, n_sells, n_buys.

    The first BUY is the normalization anchor (first_buy_fill_price);
    trade_decision.normalized_fill_price = fill_price / this * 100, so the
    first BUY reads as 100. By construction every code with decisions has
    ≥1 BUY (SELLs need a prior BUY), so first_buy_* are populated; they're
    left None in the degenerate no-BUY case (strategy_results allows NULL).

    start_date / end_date are NOT derived here — the caller passes the
    code's OHLC period (code_df date min/max) so strategy_results dates
    match strategy_identity dates (the run's DATA period, not the last
    decision's exec_date — the position is typically held after the last
    trade).
    """
    first_buy = next(
        (d for d in code_decisions if d.get("side") == "BUY"), None,
    )
    sells = [d for d in code_decisions if d.get("side") == "SELL"]
    return {
        "total_buy_cost": _compute_total_buy_cost(code_decisions),
        "first_buy_date": first_buy["exec_date"] if first_buy else None,
        "first_buy_fill_price": (
            float(first_buy["fill_price"]) if first_buy else None
        ),
        "total_realized_pnl": round(
            sum(d.get("realized_pnl") or 0.0 for d in sells), 4),
        "total_abs_pnl": round(
            sum(abs(d.get("realized_pnl") or 0.0) for d in sells), 4),
        "n_sells": len(sells),
        "n_buys": sum(1 for d in code_decisions if d.get("side") == "BUY"),
    }


def _results_row(
    code_start, code_end, info: Dict[str, Any],
) -> RunResults:
    """The whole-run strategy_results carrier from the info fields."""
    return RunResults(
        start_date=code_start, end_date=code_end,
        total_buy_cost=info["total_buy_cost"],
        first_buy_date=info["first_buy_date"],
        first_buy_fill_price=info["first_buy_fill_price"],
        total_realized_pnl=info["total_realized_pnl"],
        total_abs_pnl=info["total_abs_pnl"],
        n_sells=info["n_sells"], n_buys=info["n_buys"],
    )


class StrategyRunner:
    """Conn-scoped orchestrator for the batched fetch→backtest→upsert
    pipeline (one asyncpg connection).

    ``__init__`` absorbs ONLY the state that is constant across every
    run_one_sec_type call within one process run (force / seq_no / dry_run /
    t0 — threaded unchanged from the CLI at all call sites, binary and
    mixed). The per-call state stays a method parameter because it differs
    between calls: strategy_name / sec_type(s) / codes / params / the
    fetch_signal_fn / backtest_fn / daily_fn callbacks (binary collector vs
    each sub-algo's binary collector vs the mixed portfolio collector) /
    discovery.
    """

    def __init__(
        self,
        conn,
        *,
        force: bool,
        seq_no: Optional[int],
        dry_run: bool,
        t0: float,
        archive: bool = False,
        archive_families: tuple = (),
    ) -> None:
        self.conn = conn
        self.force = force
        self.seq_no = seq_no
        self.dry_run = dry_run
        self.t0 = t0
        # The --archive run mode (user-directed 2026-12-16): the run's
        # source-of-record (analysis_signals.history_signals for the
        # given families) vs its stored strategy_daily coverage, over the
        # FULL history — the flagged codes get EXTEND verdicts instead of
        # UP_TO_DATE. Excludes --force (validate_archive_mode).
        self.archive = archive
        self.archive_families = tuple(archive_families)

    async def run_one_sec_type(
        self,
        *,
        strategy_name: str,
        sec_type: str,
        codes: list,
        params: dict,
        fetch_signal_fn: Callable,
        backtest_fn: Callable,
        daily_fn: Optional[Callable] = None,
    ) -> RunOutcome:
        """Fetch + backtest + write one sec_type's worth of codes,
        incrementally.

        [0/4] every code gets a verdict BEFORE any fetch: a live run whose
        period already covers the code's bars is skipped outright, so a
        re-run on an unchanged horizon costs two small queries. The codes
        that need work are fetched and backtested in batches (BATCH_SIZE)
        to bound peak memory — each code's whole run is recomputed, exactly
        as a full rebuild would.

        [3/4] writes go by verdict: a stored head the recompute reproduces
        → only dates from the live run's end_date on are rewritten (the
        stored last bar's provisional LAST DAY SELL plus the bars that
        arrived), with a two-column refresh of any head decision whose
        EVIDENCE text drifted; a head whose position path the recompute
        no longer reproduces → in-place rebuild through the bulk helpers;
        no live run / a changed config → a new seq.

        Returns the :class:`RunOutcome` — its ``touched_seq_ids`` scope
        the risk pass.
        """
        all_codes = list(codes)
        outcome = RunOutcome(strategy_name=strategy_name, sec_types=[sec_type])

        print_build_header(
            f"STRATEGY · {strategy_name.upper()} [{sec_type}]",
            **{
                "sec_type": sec_type,
                "n_codes": str(len(all_codes)),
                "buy_notional": f"{params.get('buy_notional', 0):,.0f}",
                "mode": "DRY-RUN" if self.dry_run
                        else f"seq_no={'auto' if self.seq_no is None else self.seq_no}"
                             f"{' (archive)' if self.archive else ''}"
                             f"{' (force)' if self.force else ' (incremental)'}",
            }
        )

        # Cap the backtest horizon at the analysis pipeline's last processed
        # date (MAX(date) in analysis.mov_ave_spreads_detail for this
        # sec_type). The UI chart renders OHLC from that table, so decisions —
        # including the LAST DAY SELL — must stay within its date range to
        # land on visible candles. stats.<sec>_basic_stats can run ahead of the
        # analysis build (live intraday partial bars), which would otherwise
        # place the last-day sell beyond the chart's last candlestick.
        if sec_type == "debt":
            from strategy._common.debt_series import DebtSeriesLoader

            horizon = await DebtSeriesLoader(self.conn).fetch_horizon()
        else:
            horizon = await self.conn.fetchval(
                "SELECT MAX(date) FROM analysis.mov_ave_spreads_detail "
                "WHERE sec_type = $1",
                # the detail table's sec_type stores its static.label_dim SMALLINT code
                SEC_TYPE_CODE[sec_type],
            )
        if horizon is not None:
            logger.info(f"    -> analysis horizon cap: {horizon}")

        # ---- 0a. --archive: the source-vs-DB coverage plan -------------
        # (user-directed 2026-12-16) The run's source-of-record — the
        # families' event keys in analysis_signals.history_signals with
        # the collector's own predicates — vs the stored strategy_daily
        # keys of the run's live runs, over the FULL history (see
        # strategy._common.archive). Codes the plan flags get EXTEND
        # verdicts instead of UP_TO_DATE below; the extend pass's whole
        # recompute + HeadDiff escalates them to an in-place rebuild when
        # the stored head diverges. The plan never purges (db-only keys
        # are reported, never deleted). No-op vs --force: the central
        # validation already rejects that combination (exit 2).
        archive_repair: set = set()
        if self.archive:
            from strategy._common.archive import RunSourceCoverageCompare

            repair = await RunSourceCoverageCompare(
                self.conn, strategy_name=strategy_name, sec_type=sec_type,
                families=self.archive_families, codes=all_codes,
            ).run()
            archive_repair = set(repair)
            if not repair:
                logger.info(
                    "    -> archive plan: nothing flagged; the stored "
                    "coverage reproduces the source")

        # ---- 0. Incremental plan --------------------------------------
        plan = await IncrementalPlanner(
            self.conn, strategy_name=strategy_name, sec_type=sec_type,
            params=params, horizon=horizon, force=self.force,
            archive_repair=archive_repair,
        ).plan(all_codes)
        outcome.n_codes = len(all_codes)
        outcome.n_up_to_date = plan.counts().get(Verdict.UP_TO_DATE, 0)
        outcome.n_no_data = plan.counts().get(Verdict.NO_DATA, 0)
        logger.info(f"    -> incremental plan: {plan.summary()}")
        codes = plan.codes(Verdict.EXTEND, Verdict.REBUILD, Verdict.NEW)
        if not codes:
            logger.info("\n    -> every code is up to date — nothing to fetch, "
                  "backtest or write.")
            return outcome

        n_batches = (len(codes) + BATCH_SIZE - 1) // BATCH_SIZE

        # ---- 1-2. Fetch + backtest (batched for large code sets) --------
        # Group decisions by code so we can write one seq per code.
        decisions_by_code: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        # Save each code's OHLC df for BOTH the per-code date range (needed for
        # strategy_identity.start_date/end_date = the OHLC period the strategy
        # is run over) AND the daily-row computation (after decisions numbered).
        df_by_code: Dict[str, Any] = {}

        for bi in range(n_batches):
            batch_codes = codes[bi * BATCH_SIZE : (bi + 1) * BATCH_SIZE]
            if n_batches > 1:
                logger.info(f"\n[1/4] Fetching batch {bi+1}/{n_batches} "
                      f"({len(batch_codes)} codes)...")
            else:
                logger.info("\n[1/4] Fetching signal data...")
            df = await fetch_signal_fn(self.conn, sec_type, batch_codes)
            if df.empty:
                logger.info(f"    -> batch {bi+1}: no data; skipping.")
                continue
            # Trim to the analysis horizon (vectorized boolean mask) so the
            # backtest never runs past the dates the chart can render.
            # np.datetime64 scalar: cudf-native comparison (the frame's
            # date column is datetime64[us]; a python date scalar is an
            # invalid comparison there).
            if horizon is not None:
                df = df[df["date"] <= np.datetime64(horizon, "us")]
                if df.empty:
                    logger.info(f"    -> batch {bi+1}: no rows within the analysis "
                          f"horizon; skipping.")
                    continue
            if n_batches > 1:
                logger.info(f"    -> batch {bi+1}: {len(df):,} rows, "
                      f"{df['code'].nunique()} code(s)")
            else:
                logger.info(f"    -> {len(df):,} rows, {df['code'].nunique()} code(s), "
                      f"{df['date'].min()} .. {df['date'].max()}")

            # Save per-code OHLC slices for the per-code date range (seq
            # start_date/end_date) AND the daily-row computation.
            for code, code_df in df.groupby("code", sort=False):
                df_by_code[code] = code_df

            logger.info(f"\n[2/4] Backtest{' batch ' + str(bi+1) if n_batches > 1 else ''}...")
            decisions = backtest_fn(df, params, sec_type, batch_codes)
            # Each decision dict carries `code` (set by backtest_single_code).
            # Group by code so we can write one seq per code below.
            for d in decisions:
                decisions_by_code[d["code"]].append(d)
            if n_batches > 1:
                logger.info(f"    -> batch {bi+1}: {len(decisions)} decisions "
                      f"(running codes: {len(decisions_by_code)})")

        # A live run whose recompute decides NOTHING (the strategy's
        # signals no longer fire for that code upstream — including a run
        # superseded by a config change whose new replay fires nothing,
        # verdict NEW with a live run) is deactivated — kept in the
        # history, never deleted — whatever the other codes did. Judged
        # per code, right where the run was scheduled. Without the NEW
        # arm a fingerprint-changed silent code keeps its stale ACTIVE
        # run frozen forever (H11014's oracle run, stuck at its old
        # config's end_date since 2026-12-03 while the check nagged).
        silenced = [
            c for c in codes
            if plan.plans[c].live is not None
            and c not in decisions_by_code
        ]
        if silenced:
            for c in silenced:
                logger.warning(
                    f"    [incremental] {c}: the recompute decides nothing "
                    f"for '{strategy_name}' — live run "
                    f"{plan.plans[c].live.seq_id} deactivated (kept)")
            if not self.dry_run:
                await TailWriter(self.conn).deactivate(
                    [plan.plans[c].live.seq_id for c in silenced])
            outcome.n_deactivated = len(silenced)

        if not decisions_by_code:
            logger.info("\n    -> no decisions generated; skipping this sec_type.")
            return outcome

        total_n_buys = sum(
            1 for ds in decisions_by_code.values() for d in ds if d["side"] == "BUY"
        )
        total_n_sells = sum(
            1 for ds in decisions_by_code.values() for d in ds if d["side"] == "SELL"
        )
        total_realized = sum(
            d.get("realized_pnl") or 0.0
            for ds in decisions_by_code.values()
            for d in ds if d["side"] == "SELL"
        )
        total_buy_cost_all = sum(
            _compute_total_buy_cost(ds) for ds in decisions_by_code.values()
        )
        logger.info(f"\n    -> TOTAL: {sum(len(v) for v in decisions_by_code.values())} "
              f"decisions across {len(decisions_by_code)} codes "
              f"({total_n_buys} BUY, {total_n_sells} SELL)")
        logger.info(f"    -> total buy cost (all codes): {total_buy_cost_all:,.2f} (normalized)")
        logger.info(f"    -> realized P&L (sum across codes): {total_realized:,.2f} (normalized)")

        if self.dry_run:
            logger.info("\n[3/4] --dry-run: skipping DB write.")
            logger.info("\n[4/4] Skipped (dry-run).")
            # Show sample from the first code with decisions.
            sample_code = next(iter(decisions_by_code))
            for d in decisions_by_code[sample_code][:6]:
                logger.info(f"    {d['exec_date']} {d['side']:4s} {d['code']} "
                      f"qty={d['qty']:.6f} @ {d['fill_price']:.4f} "
                      f"realized={d['realized_pnl']:.2f} | {d['signal_reason']}")
            return outcome

        # ---- 3-4. Write by verdict -------------------------------------
        # One write unit per code: extend / rebuild in place / new run.
        logger.info(f"\n[3/4] Writing {len(decisions_by_code)} code(s) by verdict "
              f"(extend tail / rebuild in place / new run)...")
        writer = TailWriter(self.conn)
        stored: Dict[int, StoredRun] = {}
        extend_ids = sorted({
            plan.plans[c].live.seq_id for c in decisions_by_code
            if plan.plans[c].verdict == Verdict.EXTEND
        })
        if extend_ids:
            stored = await StoredRunLoader(self.conn).load(extend_ids)

        tail_writes: List[ExtendWrite] = []
        n_decisions_inserted = 0
        n_daily_inserted = 0
        n_seqs_skipped = 0
        for code, code_decisions in decisions_by_code.items():
            # Per-code OHLC period = the date range the strategy is run over.
            # Host-array min/max (the per-code Series.min/max proxies log
            # a transfer-blocked fallback each) — python dates for the
            # asyncpg natural-key params.
            code_df = df_by_code.get(code)
            if code_df is None or code_df.empty:
                continue  # no OHLC slice (shouldn't happen — decisions came from it)
            d_arr = host_array(code_df["date"].to_numpy())
            code_start = d_arr.min().astype("datetime64[D]").item()
            code_end = d_arr.max().astype("datetime64[D]").item()

            cp = plan.plans[code]
            verdict = cp.verdict

            # -- extend: verify the stored head, write only the tail ----
            if verdict == Verdict.EXTEND:
                live = cp.live
                # The whole recomputed run, numbered over its full length
                # (the daily rows' decision links need the numbering).
                ordered = assign_decision_no(list(code_decisions))
                info = _compute_info_fields(ordered)
                daily_all = (
                    daily_fn(df_by_code[code], ordered,
                             info["first_buy_fill_price"])
                    if daily_fn is not None else []
                )
                st = stored.get(live.seq_id)
                if st is not None and st.decisions:
                    verdict = HeadDiff.compare(st, ordered, daily_all,
                                               live.end_date)
                else:
                    verdict = HeadVerdict(matches=False,
                                          first_divergence=live.end_date)
                if verdict.matches:
                    tail_writes.append(TailWriter.build_extend(
                        live=live, sec_type=sec_type, decisions=ordered,
                        daily_rows=daily_all, stored=st,
                        results=_results_row(code_start, code_end, info),
                        evidence_updates=verdict.evidence_updates,
                    ))
                    outcome.n_extended += 1
                    outcome.n_evidence_updated += len(verdict.evidence_updates)
                    if live.seq_id not in outcome.touched_seq_ids:
                        outcome.touched_seq_ids.append(live.seq_id)
                    continue
                # the recompute no longer reproduces the stored position
                # path (a source revised history) → rebuild the run in place
                logger.info(f"    [incremental] {code}: stored run differs "
                      f"from the recompute before {live.end_date} "
                      f"(first divergence {verdict.first_divergence}) "
                      f"— rebuilding in place")
                verdict = Verdict.REBUILD

            # -- rebuild in place / new run: bulk helpers ---------------
            if verdict == Verdict.REBUILD:
                seq_id = cp.live.seq_id
                await writer.purge(seq_id)
                outcome.n_rebuilt += 1
            else:
                # NEW: natural key (strategy, sec_type, code, period).
                # Returns None when that key already exists (a run of
                # another config over the identical period) — skipped, as
                # before this refactor; with --force that row is replaced.
                seq_id = await upsert_strategy_seq(
                    self.conn, strategy_name=strategy_name, sec_type=sec_type,
                    code=code, start_date=code_start, end_date=code_end,
                    params=params, force=self.force, seq_no=self.seq_no,
                )
                if seq_id is None:
                    n_seqs_skipped += 1
                    continue
                outcome.n_new += 1

            # strategy_results = 1:1 results row (dates, total_buy_cost,
            # first-buy anchor, P&L summary). Dates mirror the identity row:
            # the code's OHLC period (code_start/code_end), NOT the first/last
            # decision — the position is typically held after the last trade,
            # so the run's end must be the last DATA date.
            info = _compute_info_fields(code_decisions)
            await insert_strategy_results(
                self.conn, seq_id, sec_type, code,
                start_date=code_start,
                end_date=code_end,
                total_buy_cost=info["total_buy_cost"],
                first_buy_date=info["first_buy_date"],
                first_buy_fill_price=info["first_buy_fill_price"],
                total_realized_pnl=info["total_realized_pnl"],
                total_abs_pnl=info["total_abs_pnl"],
                n_sells=info["n_sells"],
                n_buys=info["n_buys"],
            )
            # insert_decisions calls assign_decision_no in place, so
            # code_decisions now carries decision_no — needed for the
            # daily-row linkage.
            n_ins = await insert_decisions(self.conn, seq_id, code_decisions)

            # Compute + insert daily portfolio state (unrealized_pnl = P&L
            # if all remaining position sold at the day's close). Requires the
            # code's OHLC df + the numbered decisions + the first-buy anchor.
            if daily_fn is not None and code in df_by_code:
                anchor_price = info["first_buy_fill_price"]
                daily_rows = daily_fn(df_by_code[code], code_decisions, anchor_price)
                n_daily_inserted += await insert_daily_rows(self.conn, seq_id, daily_rows)

            if verdict == Verdict.REBUILD:
                await writer.finish_rebuild(seq_id, code_start, code_end)
            if seq_id not in outcome.touched_seq_ids:
                outcome.touched_seq_ids.append(seq_id)
            n_decisions_inserted += n_ins

        # -- the verified tails: one small transaction per group ---------
        await writer.extend(tail_writes)
        n_tail_decisions = sum(len(w.decisions) for w in tail_writes)
        n_tail_daily = sum(len(w.daily_rows) for w in tail_writes)

        outcome.n_decisions_written = n_decisions_inserted + n_tail_decisions
        outcome.n_daily_written = n_daily_inserted + n_tail_daily
        skip_msg = f" (skipped {n_seqs_skipped} period already present)" if n_seqs_skipped else ""
        logger.info(f"\n[4/4] {strategy_name} [{sec_type}]: {outcome.summary()}"
              + skip_msg)
        return outcome

    async def discover_and_run(
        self,
        *,
        strategy_name: str,
        sec_types: list,
        codes_by_st: Optional[Dict[str, list]],
        params: dict,
        fetch_signal_fn: Callable,
        backtest_fn: Callable,
        daily_fn: Optional[Callable] = None,
        discovery: bool,
    ) -> RunOutcome:
        """Top-level driver: for each sec_type, either use explicit codes or
        discover them, then call run_one_sec_type. Returns the folded
        :class:`RunOutcome` of every sec_type.

        Shared by every strategy's __main__.py so the CLI parsing is the only
        strategy-specific part of the entry point.
        """
        t0 = time.time()
        outcome = RunOutcome(strategy_name=strategy_name, sec_types=[])
        for st in sec_types:
            if discovery:
                logger.info(f"\n>>> Discovering available codes for sec_type={st} "
                      f"from analysis.mov_ave_spreads_detail...")
                codes = await discover_available_codes(self.conn, st)
                logger.info(f"    -> found {len(codes)} code(s)")
                if not codes:
                    logger.info("    -> no data; skipping.")
                    continue
            else:
                codes = codes_by_st[st]

            outcome.merge(await self.run_one_sec_type(
                strategy_name=strategy_name,
                sec_type=st,
                codes=codes,
                params=params,
                fetch_signal_fn=fetch_signal_fn,
                backtest_fn=backtest_fn,
                daily_fn=daily_fn,
            ))
        if len(sec_types) > 1:
            logger.info(f"\n    -> {strategy_name}: {outcome.summary()}")
        return outcome
