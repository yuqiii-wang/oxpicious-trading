"""Entry point for analysis.analysis_signals.

Run via ``python -m analysis.analysis_signals``.

The redesigned SIGNAL RULES tier (2026-10-14): six detection
families, each a set of RuleEntry engines (engines/signal_families) —
they measure SELF-ADAPTIVE per-(code, sub signal type, trend, regime,
action) cells on each code's own history and write

  analysis_signals.signal_rules     the rule cells (the engine entry +
                                    the CONSTANT rule_params; the family
                                    knowledge lives in
                                    static.signal_rules_docs)
  analysis_signals.history_signals  the history populated by REPLAYING
                                    those rules (episode first days)
  analysis_signals.history_signal_performance
                                    the DATED daily snapshot of every
                                    MEASURED item per rule cell (the
                                    evidence measure block, the pooled
                                    tier, the gate verdict, the boost
                                    conf — the 2026-10-19 split; never
                                    purged)

Modes:
  incremental (default): a family whose every requested code already
    reaches its data horizon with a live rules scope is skipped.
  --force: purges the sec_type's rows in both tables and re-emits
    (history_signal_performance is NEVER purged — past snapshots are
    the point of the table).
  --debt-only (2026-11-30, hedge_pairs alone; either incremental or
    with --force): the SCOPED run of the family's DEBT mode — the
    broad-market flagship x ChinaBond yield-leg pairs ONLY. No industry
    chunk runs (~3 minutes against the whole family's ~35; the
    component frame is still the whole family's — the registered
    cells' pooled tier judges that population), and every wipe /
    freshness test / portfolio rewrite stays inside the debt pair
    codes; the industry pairs' rows are left as they are, save for the
    shared market cells (沪深300 — the broad market AND a debt
    flagship) whose re-registered ids are re-pointed in their portfolio
    rules (run.run_family).

Universe: --codes 'all' (default) resolves the sec_type's FULL code
universe from its base stats table (close IS NOT NULL) — every index
since 2026-11-07 (user-directed); --codes 'test' is the named test
scope (the 10 study indices — test runs only), --codes <list> an
explicit scope (_common.code_scope.CodeScope);
crowdedness runs the codes with crowdedness rows at the sec_type
(fetch/inputs.resolve_crowdedness_universe; index only),
volatility runs the codes with realized-vol rows at the sec_type
(fetch/inputs.resolve_volatility_universe; index only — the vol panel
covers every index code since 2026-11-29),
the money-flow families (vwap / mfi / cmf / ad) run the REQUESTED
--codes scope intersected with the codes whose analysis.
mov_ave_money_flow rows carry the family's OHLCV inputs (fetch/inputs.
resolve_money_flow_universe — turnover for vwap / mfi, also the
published high/low for cmf / ad; a test / explicit scope stays small), and
hedge_pairs runs the ALL-INDUSTRY-PAIRS universe
(fetch/inputs.resolve_hedge_pair_universe) plus, since 2026-11-29, the
DEBT-mode pairs — the broad-market flagship indices with a PE source x
the ChinaBond yield legs (the treasury curve at 1Y / 5Y / 10Y / 30Y, the
credit curves at 1Y / 3Y / 5Y — config HP_DEBT_YIELD_LEGS),
'<index>~<curve>_<tenor>' (fetch/inputs.resolve_hedge_debt_pairs), or
under --debt-only those debt pairs ALONE;
--codes is ignored for all three.
Bootstrap-first layout: the runtime setup runs before this module's
imports.
"""
from __future__ import annotations

import argparse
import asyncio
import sys

from _common.data_pipeline import DataPipeline, bootstrap_runtime

bootstrap_runtime()

from _common.code_scope import CodeScope  # noqa: E402
from _common.log_setup import setup_logging  # noqa: E402

from analysis.analysis_signals.engines.signal_families import (
    SIGNAL_FAMILY_ENTRIES,
    family_label,
)
from analysis.analysis_signals.config import MONEY_FLOW_FAMILIES  # noqa: E402
from analysis.analysis_signals.run import (
    HISTORY_TABLE,
    PERF_TABLE,
    RULES_TABLE,
    run_family,
)

logger = setup_logging("analysis_signals")


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="python -m analysis.analysis_signals",
        description="Populate the signal rules tier (signal_rules + "
                    "history_signals) for the detection families.",
    )
    p.add_argument("--force", action="store_true",
                   help="purge the sec_type's rows in both tables and "
                        "re-emit everything")
    p.add_argument("--sec-type", default="index",
                   choices=("index", "etf", "stock"),
                   help="security type scope (default: index)")
    p.add_argument("--families", default=",".join(SIGNAL_FAMILY_ENTRIES),
                   help="comma-separated family labels (default: all)")
    p.add_argument("--codes", default="all",
                   help="comma-separated codes, 'all' (default): the "
                        "sec_type's full universe resolved from its base "
                        "stats table (close IS NOT NULL) — the daily run "
                        "covers every index since 2026-11-07; 'test': the "
                        "named test scope (the 10 study indices — test "
                        "runs only, _common.code_scope); ignored for the "
                        "options families "
                         "(stats.options_terms), crowdedness (the codes "
                         "with crowdedness rows), volatility (the codes "
                         "with realized-vol rows) and hedge_pairs (its "
                         "all-industry-pairs universe resolves from the "
                         "composites + offsets); NARROWS the money-flow "
                         "families (vwap / mfi / cmf / ad run the scope's "
                         "codes whose money-flow rows carry their inputs)")
    p.add_argument("--analyze", action="store_true",
                   help="run ANALYZE on the two tables after the writes")
    p.add_argument("--no-boost", action="store_true",
                   help="force the ohlcv boost off (the A/B switch; "
                        "default = each family's OHLCV_BOOST class flag)")
    p.add_argument("--no-no-action", action="store_true",
                   help="disable the NO-ACTION overlay tier (the A/B "
                        "isolation switch; default ON — with it off "
                        "the positive tables must stay bit-identical)")
    p.add_argument("--debt-only", action="store_true",
                   help="hedge_pairs: run the DEBT mode's pairs ONLY "
                        "(the broad-market flagship x ChinaBond yield-leg "
                        "pairs) — no industry chunk, every wipe / rewrite "
                        "scoped to the debt pair codes; combines with "
                        "--force (purge + regenerate) or runs incremental")
    return p.parse_args()


async def amain() -> None:
    args = _parse_args()
    labels = [family_label(s.strip()) for s in args.families.split(",")
              if s.strip()]
    unknown = [l for l in labels if l not in SIGNAL_FAMILY_ENTRIES]
    if unknown:
        raise SystemExit(f"unknown families: {unknown} "
                         f"(known: {sorted(SIGNAL_FAMILY_ENTRIES)})")
    if args.debt_only:
        if args.families == ",".join(SIGNAL_FAMILY_ENTRIES):
            # --debt-only without an explicit --families: the flag's
            # documented semantic is hedge_pairs ALONE — narrow the
            # default all-families list instead of dying mid-run at the
            # first non-hedge family (the 2026-11-30 14:41 crash class:
            # '--debt-only is a hedge_pairs mode, not mov_rsi').
            logger.info("[debt-only] narrowing the default family list "
                        "to hedge_pairs (the flag runs the debt mode "
                        "alone)")
            labels = ["hedge_pairs"]
        elif "hedge_pairs" not in labels:
            raise SystemExit("--debt-only applies to --families "
                             "hedge_pairs")
        elif len(labels) != 1:
            raise SystemExit("--debt-only runs hedge_pairs alone — drop "
                             "the other families from --families")
    scope = CodeScope.parse(args.codes)
    all_codes = scope.is_all
    codes = list(scope.codes)

    from _common.db_commons import (
        REPLICA_MAX_LAG_BYTES,
        analyze_tables_async,
        get_db_connection_async,
        get_read_db_connection_async,
        read_target_async,
    )
    conn = await get_db_connection_async()
    # Lag-gated read route (mirrors DataAnalysis.amain, _common.
    # data_analysis): the replica serves SOURCE reads — the stats.*
    # base tables and the OTHER pipelines' analysis.* outputs this run
    # never writes — while its WAL replay backlog is at or under the
    # 64MB cap, else the primary for this run (the probe decision is
    # logged with its reason). OWN-target reads, MIXED reads and every
    # write stay on conn (the families' run_family reads its own
    # analysis_signals tables it wrote earlier in the same pass).
    from analysis.analysis_signals.fetch.inputs._shared import (
        ReplicaFallbackReadConn,
    )
    route = await read_target_async()
    if route.target == "replica":
        read_conn = ReplicaFallbackReadConn(
            await get_read_db_connection_async(), on_replica=True,
        )
        reason = f"backlog {(route.backlog_bytes or 0) / 1048576:.1f}MB"
    else:
        read_conn = ReplicaFallbackReadConn(
            await get_db_connection_async(), on_replica=False,
        )
        if route.backlog_bytes is not None:
            reason = (
                f"backlog {route.backlog_bytes / 1048576:.1f}MB > "
                f"{REPLICA_MAX_LAG_BYTES / 1048576:.0f}MB cap"
            )
        else:
            reason = "lag probe failed"
    logger.info(f"    [DB] read conn -> {route.target} ({reason})")
    try:
        if all_codes:
            from analysis.analysis_signals.fetch.inputs import (
                resolve_sec_type_universe,
            )
            codes = await resolve_sec_type_universe(read_conn, args.sec_type)
            if not codes:
                logger.warning(f"[universe] no {args.sec_type} codes with "
                               f"close data — nothing to do")
                return
        else:
            # the named test scope or an explicit list — the PASSED
            # --codes value (_common.code_scope.CodeScope)
            codes = await scope.resolve(read_conn, args.sec_type)
        totals = {"rules": 0, "history": 0}
        for label in labels:
            if label == "crowdedness":
                # the crowdedness universe is DATA-DRIVEN (the codes
                # with crowdedness rows at the sec_type — index; etf/
                # stock have no crowdedness data, the family skips) —
                # --codes is ignored
                from analysis.analysis_signals.fetch import (
                    resolve_crowdedness_universe,
                )
                fam_codes = await resolve_crowdedness_universe(
                    read_conn, args.sec_type,
                )
            elif label == "volatility":
                # the volatility universe is DATA-DRIVEN (the codes
                # with realized-vol rows at the sec_type — index; the
                # vol panel covers every index code since 2026-11-29;
                # etf/stock have no vol rows yet, the family skips) —
                # --codes is ignored
                from analysis.analysis_signals.fetch import (
                    resolve_volatility_universe,
                )
                fam_codes = await resolve_volatility_universe(
                    read_conn, args.sec_type,
                )
            elif label in MONEY_FLOW_FAMILIES:
                # the money-flow universe is the REQUESTED --codes scope
                # intersected with the codes whose money-flow rows carry
                # the FAMILY's inputs (turnover for vwap / mfi; also the
                # published high/low for cmf / ad — the data decides who
                # can trigger; a named / test scope stays small)
                from analysis.analysis_signals.fetch import (
                    resolve_money_flow_universe,
                )
                fam_codes = await resolve_money_flow_universe(
                    read_conn, args.sec_type, label, codes,
                )
            elif label == "seesaw":
                # the see-saw universe is INDEX-ONLY (the measured
                # population — the gauge reads the code's own return
                # against the 10Y yield; the study's scope is the
                # indices). The index sec_type rides the run's
                # PASSED --codes scope (test included); etf/stock
                # resolve empty and the family skips
                from analysis.analysis_signals.fetch import (
                    resolve_seesaw_universe,
                )
                fam_codes = await resolve_seesaw_universe(
                    read_conn, args.sec_type,
                )
                if args.sec_type == "index" and not all_codes:
                    # a named --codes scope (the test scope / an
                    # explicit list) narrows the data-driven universe
                    fam_codes = [c for c in fam_codes if c in set(codes)]
            elif label == "hedge_pairs":
                # the pair universe is DATA-DRIVEN (the offsets table's
                # disjoint offset-opposite industry pairs) — the codes
                # are the 'A~B' pair ids; --codes is ignored. The DEBT
                # mode (2026-11-29) appends its own data-driven pairs:
                # the broad-market flagships with a PE source x the
                # yield legs ('<index>~<curve>_<tenor>')
                from analysis.analysis_signals import config as cfg
                from analysis.analysis_signals.fetch.inputs import (
                    resolve_hedge_debt_pairs,
                    resolve_hedge_pair_universe,
                )
                if args.debt_only:
                    # the SCOPED run (2026-11-30): the debt pairs ALONE
                    # — the industry universe is not even resolved
                    if not cfg.HP_DEBT_MODE:
                        raise SystemExit("--debt-only needs config "
                                         "HP_DEBT_MODE on")
                    fam_codes = [p["code"]
                                 for p in await resolve_hedge_debt_pairs(
                                     read_conn)]
                else:
                    fam_codes = [p["code"]
                                 for p in await resolve_hedge_pair_universe(
                                     read_conn)]
                    if cfg.HP_DEBT_MODE:
                        fam_codes += [p["code"]
                                      for p in
                                      await resolve_hedge_debt_pairs(
                                          read_conn)]
            else:
                fam_codes = codes
            if not fam_codes:
                logger.warning(f"[{label}] empty code scope — skip")
                continue
            n_rules, n_hist = await run_family(
                conn, label, args.sec_type, fam_codes, force=args.force,
                boost=False if args.no_boost else None,
                no_action=not args.no_no_action,
                debt_only=args.debt_only,
                # read_conn: the families' INPUT fetches (stats.* and the
                # other pipelines' analysis.* value sources) ride the
                # lag-gated read route; run_family's own-target reads and
                # writes stay on conn
                read_conn=read_conn,
            )
            totals["rules"] += n_rules
            totals["history"] += n_hist
        analyze_tables = [RULES_TABLE, HISTORY_TABLE, PERF_TABLE]
        if args.analyze and (totals["rules"] or totals["history"]):
            await analyze_tables_async(conn, analyze_tables)
        logger.info(f"done: {totals['rules']} rule cells, "
                    f"{totals['history']} history events")
    finally:
        # read_conn first, then conn — the DataAnalysis cleanup order;
        # the timed graceful close (DataPipeline.close_conn) so a heavy
        # WAL checkpoint cannot stall the run's exit
        if read_conn is not None:
            await DataPipeline.close_conn(read_conn)
        await conn.close()


def main() -> None:
    # The fleet's audit life — DataPipeline.execute()'s boundary,
    # mirrored for this hand-rolled main (the 2026-10-14 redesign
    # dropped the base-class wrapper and the orchestrated runs went
    # INVISIBLE: no monitor.service_heartbeat row, no service_audit
    # exit, so the arranger's last_success froze at 10-14 and step 9
    # re-arranged due every pass). Register the heartbeat + run-audit
    # row, report the Phase 4 progress states around the async body,
    # and hold any claimed PAUSE at this boundary. Registration is
    # fail-soft — monitoring never kills a run.
    from _common.service_heartbeat import autoregister

    try:
        autoregister()
    except Exception as e:  # noqa: BLE001 — monitoring never kills a run
        print(
            f"[service_heartbeat] registration failed for "
            f"analysis.analysis_signals: {e}",
            file=sys.stderr, flush=True,
        )
    from _common.post_check import post_check
    from _common.service_heartbeat import pause_checkpoint, report_progress

    try:
        report_progress(state="running", force=True)
        pause_checkpoint()
        asyncio.run(amain())
    finally:
        report_progress(state="done", force=True)
        post_check()


if __name__ == "__main__":
    main()
