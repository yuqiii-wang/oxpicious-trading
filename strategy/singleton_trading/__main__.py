"""CLI entry: ``python -m strategy.singleton_trading --algo <algo>``.

Pure ENTRY POINT. ``--algo`` selects a pluggable signal algo from
``strategy.factors_and_algos`` (default ``macd``). The DB strategy identity
(``strategy_identity.strategy_name``) is the **algo name**, so each algo's
runs are stored and queried under their own name.

Two modes
---------
BINARY (single family): ``--algo macd``. The collector delegates
fetch/apply/backtest to that one family's algo. The strategy_name stored
in the DB is the family name itself.

MIXED (kernel comb — weighting REMOVED 2026-11-07, user-directed; the
combination is the convolution kernels since 2026-12-12):
``--algo macd,mov_rsi``. Two phases:
  1. Phase 1 — ``run_sub_algos``: each family runs INDEPENDENTLY on its
     own pooled connection (async gather), writing its own strategy_identity
     run (strategy_name = family name).
  2. Phase 2 — ``build_algo_portfolio``: the collector (mixed mode) runs
     the kernel-combined backtest under a new ``portfolio:macd+mov_rsi``
     strategy_name (the gate kernel + five history kernels — no weight
     suffixes).

After both phases, risks are computed for every run the pass wrote
(sub-algos + portfolio).

INCREMENTAL MISSING-DATE RUN (2026-11-28) — the default (no ``--force``)
keeps ONE LIVE RUN per (strategy, sec_type, code, config) and extends it
in place: a code whose live run already covers its bars is skipped before
any fetch; the others are recomputed whole, the stored rows are verified
against the recompute, and only the missing / changed dates are written.
A changed config (a retrained algo_configs row) starts a NEW run and
keeps the old one as inactive history; ``--force`` rebuilds the run in
place. The contract lives in ``strategy._common.incremental``; the risk
pass recomputes exactly the runs written.

ARCHIVE REPAIR MODE (2026-12-16, user-directed; default off) —
``--archive`` compares the run's source-of-record (the selected
families' event keys in ``analysis_signals.history_signals``) against
its stored ``strategy.strategy_daily`` coverage over the FULL history
(``strategy._common.archive``) and feeds the plan into the verdict
computation: flagged codes get EXTEND verdicts (the extend pass's
whole-run recompute + HeadDiff verification escalates to an in-place
rebuild) instead of riding the UP_TO_DATE skip. Db-only rows are
reported, never deleted. Mutually exclusive with ``--force`` (exit 2).

Per-(security, date-range) algo params are loaded from
``strategy.algo_configs`` (a default row is inserted on first run if none
exists); trading-layer keys (min_holding_period, buy_notional) come from STRATEGY_PARAMS / CLI.

The :class:`SingletonTradingStrategy` entry class (a
:class:`StrategyPipeline` subclass) owns the runtime lifecycle + DB
connection/pool lifecycle; the pipeline branches live in run().
Bootstrap-first layout: the runtime setup runs before this module's
pandas-importing strategy imports.
"""
from __future__ import annotations

import os
import sys

# Runtime bootstrap — pre-check → silence warnings → cudf.pandas hook →
# UTF-8 stdout. MUST run before the strategy imports below (fetch / algos
# / engine pull pandas; the hook must patch the pandas import first).
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

from _common.code_scope import CodeScope
from _common.numba_cache import NumbaCache
from strategy._common.db import print_wall_time  # noqa: F401
from strategy._common.strategy_base import StrategyPipeline
from strategy._common.constants import (
    ALL_SEC_TYPES,
    DEFAULT_BUY_NOTIONAL,
    VALID_STRATEGY_SEC_TYPES,
)
from strategy._trading.constants import DEFAULT_FAULT_TOLERANCE
from strategy.singleton_trading import DEFAULT_ALGO, STRATEGY_PARAMS
from strategy._risks import RiskRunner
from strategy.factors_and_algos import (
    AlgoSignalCollector,
    ensure_default_config, load_config_source, load_params,
    portfolio_name,
)
# PortfolioRunner comes from the module directly — the lazy facade's
# __getattr__ machinery stays untouched.
from strategy.factors_and_algos.portfolio import PortfolioRunner
from strategy.factors_and_algos._algo.fault_tolerance import append_ft_suffix
from strategy.factors_and_algos._algo.registry import solo_conflict
import strategy.factors_and_algos._kernel.position  # noqa: F401

# Load the disk-cached position-walk @cached_njit kernel from
# <repo>/.cache/numba (incremental — skips kernels already warmed by
# bootstrap_runtime).
NumbaCache.prewarm()
from strategy._common.fetch import (
    discover_available_codes,
    validate_important_stock_codes,
)

from _common.log_setup import setup_logging

logger = setup_logging("singleton_trading")

# Engine/runner-consumed keys that stay CLI-driven (NOT stored in the DB
# default algo_configs row). Everything else in the merged params comes from
# the algo's DEFAULT_PARAMS + the DB row.
_TRADING_LAYER_KEYS = ("min_holding_period", "buy_notional", "fault_tolerance")


def _parse_algo_arg(raw: str) -> dict:
    """Parse the --algo CLI value into ``{algo_name: 1.0}`` (NO weights).

    Accepted format: a comma list of signal family names —

      - "macd"            -> {"macd": 1.0}          (binary)
      - "macd,mov_rsi"    -> {"macd": 1.0, "mov_rsi": 1.0}  (mixed)

    Weighting was REMOVED (2026-11-07, user-directed "remove weighting
    from signals"): a mixed selection blends the picked-up events at
    EQUAL weight (the collector normalizes). A legacy ":weight" suffix
    ("macd:0.5") is tolerated and IGNORED (stripped) so stale callers
    don't crash. Names may be any analysis signal family (see
    ``registry.get_algo``).

    ORACLE is SOLO-ONLY (2026-11-21, user-directed "the optimization
    only optimizes on oracle only if on oracle mode, not to load other
    signals"): any multi-name selection carrying a SOLO mode is rejected
    — the hindsight replay never loads or blends other families (the
    UI's oracle mode toggle already forces this; this guards the CLI).
    The solo algos are the registry's declaration (``SOLO_ALGOS``) —
    never a name hardcoded here.
    """
    selection: dict = {}
    for part in raw.split(","):
        name = part.split(":", 1)[0].strip()
        if not name:
            continue
        selection[name] = 1.0
    if not selection:
        raise ValueError(f"--algo '{raw}' parsed to an empty selection")
    solo = solo_conflict(selection)
    if solo is not None:
        raise SystemExit(
            f"{solo} is solo-only ({solo} mode): a solo mode never "
            f"loads other signal families — got '--algo {raw}'"
        )
    return selection


class SingletonTradingStrategy(StrategyPipeline):
    """``python -m strategy.singleton_trading`` — algo backtest runner.

    The mixed-mode pool (one connection per sub-algo, capped at 4) is
    opened by the StrategyPipeline amain() template when apply_args()
    sets ``pool_size``; binary mode runs on the single connection.
    """

    component = "singleton_trading"

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--algo", default=DEFAULT_ALGO,
            help=(
                f"Analysis signal family(ies) whose recorded events drive "
                f"the backtest (picked up from analysis_signals.history_"
                f"signals). Default: {DEFAULT_ALGO}. Binary: 'macd'. "
                f"Mixed (kernel comb): 'macd,mov_rsi'."
            ),
        )
        parser.add_argument(
            "--sec-type", choices=VALID_STRATEGY_SEC_TYPES, default=None,
        )
        CodeScope.add_arg(parser)
        parser.add_argument("--all", action="store_true")
        parser.add_argument("--buy-notional", type=float, default=DEFAULT_BUY_NOTIONAL)
        parser.add_argument("--seq-no", type=int, default=None)
        parser.add_argument("--force", action="store_true")
        self.add_archive_arg(parser)
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument(
            "--fault-tolerance", type=float, default=DEFAULT_FAULT_TOLERANCE,
            help="Fault tolerance percentage (0-20), pinned to 10 by default "
                 "(see strategy/_trading/constants.py). When >0, BUY fills are "
                 "adversely shifted by ft%% of |delta_close| (engine stress) "
                 "and a two-pass stress annotation runs: baseline decisions, "
                 "then OHLC perturbed on those dates, indicators recomputed, "
                 "and the algo re-run on stressed data. Strategy name gets "
                 "_ft{N} suffix.",
        )
        parser.add_argument(
            "--kernel-json", default=None,
            help=(
                "MIXED-mode kernel-config overrides (JSON), merged over "
                "the portfolio's algo_configs row and the default config "
                "(the neutral kernel: the naive gate, history off) — e.g. "
                '\'{"enabled": false}\' to disable the kernel comb, or '
                '\'{"gate": {"macd": 1.0, "mov_rsi": 2.0}, "history": '
                '[{"lag": 1, "buy": 1.0, "sell": 0.5}], "amplify": 1.0}\' '
                "for an explicit kernel set (the history is the "
                "day-potential matrix — a buy / sell weight per lag day). "
                "See strategy/factors_and_algos/_kernel/config.py."
            ),
        )

    def apply_args(self) -> None:
        args = self.args

        self.ft = max(0.0, min(20.0, args.fault_tolerance))
        self.selection = _parse_algo_arg(args.algo)
        self.is_mixed = len(
            {n: w for n, w in self.selection.items() if w != 0}
        ) > 1

        # Trading-layer params (shared across all algos + the portfolio).
        # fault_tolerance is threaded into params so the two-pass runner in
        # AlgoBase.run_backtest / AlgoSignalCollector.run_backtest picks it up.
        self.trading_layer = {
            "min_holding_period": STRATEGY_PARAMS["min_holding_period"],
            "buy_notional": args.buy_notional,
        }
        if self.ft > 0:
            self.trading_layer["fault_tolerance"] = self.ft

        self.scope = CodeScope() if args.all else CodeScope.parse(args.codes)
        if args.sec_type == "stock" and (args.all or self.scope.is_all):
            raise SystemExit(
                "stock strategy runs are enabled for important stocks "
                "(importance_rank <= 1) only — pass --codes important or "
                "explicit rank 0-1 stock codes"
            )
        self.discovery = args.all or self.scope.is_all
        self.sec_types = (args.sec_type,) if args.sec_type else ALL_SEC_TYPES
        self.codes_by_st = (
            {args.sec_type: list(self.scope.codes)}
            if self.scope.kind == "codes" and args.sec_type else None
        )

        # MIXED-mode kernel overrides (--kernel-json): validated NOW via
        # the kernel schema so an invalid override fails fast at startup,
        # not mid-run. None keeps the default config / DB row.
        self.kernel_overrides = None
        if args.kernel_json:
            import json as _json
            from strategy.factors_and_algos._kernel import KernelParams
            try:
                raw = _json.loads(args.kernel_json)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"--kernel-json is not valid JSON: {exc}"
                ) from exc
            if not isinstance(raw, dict):
                raise ValueError("--kernel-json must be a JSON object")
            # Validate through the strict schema (CLI is not a stale row —
            # invalid values SHOULD fail loudly here).
            KernelParams.model_validate(raw)
            self.kernel_overrides = raw

        # Mixed mode only: one pooled connection per non-zero sub-algo.
        self.pool_size = (
            min(sum(1 for w in self.selection.values() if w != 0), 4)
            if self.is_mixed else None
        )

    async def run(self) -> None:
        conn = self.conn
        args = self.args
        ft = self.ft
        selection = self.selection
        sec_types = self.sec_types
        t0 = self.t0

        # Resolve scope per sec_type and enforce important-stocks-only rule.
        codes_by_st: dict[str, list[str]] | None = (
            dict(self.codes_by_st) if self.codes_by_st else None
        )
        explicit_codes_mode = self.scope.kind == "codes" and bool(args.sec_type)
        if args.sec_type:
            if self.scope.kind in ("important", "test"):
                resolved = await self.scope.resolve(conn, args.sec_type)
                codes_by_st = {args.sec_type: resolved}
                logger.info(
                    "    [scope] %s (%s) -> %d code(s)",
                    args.sec_type, self.scope.describe(), len(resolved),
                )
            elif args.sec_type == "stock" and codes_by_st:
                try:
                    await validate_important_stock_codes(conn, codes_by_st["stock"])
                except ValueError as exc:
                    logger.error(f"error: {exc}")
                    raise SystemExit(2) from None
        elif "stock" in sec_types:
            # Bare multi-sec-type discovery (e.g. strategy_once.json): keep the
            # stock leg strictly limited to important stocks (rank 0-1).
            imp_stocks = await CodeScope(kind="important").resolve(conn, "stock")
            codes_by_st = codes_by_st or {}
            codes_by_st["stock"] = imp_stocks
            logger.info(
                "    [scope] stock (important ranks 0-1) -> %d code(s)",
                len(imp_stocks),
            )

        # What the run wrote, per sec_type — (strategy_name, codes) — for
        # the tail's forecast hook (filled by the mixed branch; a binary
        # run is never the forecast's portfolio).
        forecast_runs: dict[str, tuple[str, list[str]]] = {}

        if not self.is_mixed:
            # ---- BINARY mode: single algo (existing path) ----
            algo_name = next(iter(selection))
            strategy_name = append_ft_suffix(algo_name, ft)
            collector = AlgoSignalCollector({algo_name: 1.0})

            from strategy.factors_and_algos import get_algo
            params = {
                **get_algo(algo_name).DEFAULT_PARAMS,
                **dict(STRATEGY_PARAMS),
            }
            params["buy_notional"] = args.buy_notional
            if ft > 0:
                params["fault_tolerance"] = ft

            # DB-backed param loading (explicit-code runs; scoped universe runs
            # like nightly oracle load defaults without inserting hundreds of
            # redundant default rows).
            if explicit_codes_mode and codes_by_st:
                for st in sec_types:
                    for code in codes_by_st.get(st, []):
                        inserted = await ensure_default_config(
                            conn, algo_name, st, code, algo_name,
                        )
                        if inserted:
                            logger.info(f"    [algo_configs] inserted default "
                                  f"{algo_name} config for {st}/{code}")
                primary_st = next(iter(codes_by_st))
                primary_code = codes_by_st[primary_st][0]
                tl = {
                    k: params[k] for k in _TRADING_LAYER_KEYS
                    if k in params and k != "min_holding_period"
                }
                params = await load_params(
                    conn, algo_name, primary_st, primary_code, algo_name,
                    strategy_overrides=tl,
                )
                params.setdefault(
                    "min_holding_period",
                    STRATEGY_PARAMS["min_holding_period"],
                )
                source = await load_config_source(
                    conn, primary_st, primary_code, algo_name,
                )
                if source is not None:
                    params["config_source"] = source.model_dump(mode="json")
                logger.info(f"    [algo_configs] loaded {algo_name} params from DB "
                      f"for {primary_st}/{primary_code}")

            from strategy._common.runner import StrategyRunner

            outcome = await StrategyRunner(
                conn, force=args.force, seq_no=args.seq_no,
                dry_run=args.dry_run, t0=t0,
                # --archive (user-directed 2026-12-16): the run's
                # source-of-record vs its stored daily coverage — the
                # families' history_signals event keys vs
                # strategy.strategy_daily over the FULL history; flagged
                # codes recompute and verify instead of riding the
                # up-to-date skip. Mutually exclusive with --force
                # (validate_archive_mode, exit 2).
                archive=args.archive, archive_families=(algo_name,),
            ).discover_and_run(
                strategy_name=strategy_name,
                sec_types=list(sec_types), codes_by_st=codes_by_st,
                params=params, fetch_signal_fn=collector.fetch_signal_data,
                backtest_fn=collector.run_backtest, daily_fn=collector.compute_daily_rows,
                discovery=self.discovery or bool(codes_by_st is None),
            )
            if not args.dry_run:
                # Risks for exactly the runs this pass wrote.
                await RiskRunner(
                    conn, force=args.force,
                ).compute_and_upsert_risks(
                    sec_types=list(sec_types),
                    seq_ids=outcome.touched_seq_ids,
                )
        else:
            # ---- MIXED mode: sub-algos + portfolio ----
            pf_name = portfolio_name(selection, fault_tolerance=ft)
            logger.info(f"\n=== MIXED mode ===\n  selection: {selection}\n  "
                  f"portfolio_name: {pf_name}\n  sub-algos to run: "
                  f"{[n for n, w in selection.items() if w != 0]}")
            if ft > 0:
                logger.info(f"  fault_tolerance: {ft}% (strategy names get _ft{int(round(ft))} suffix)")

            collector = AlgoSignalCollector(selection)  # mixed-mode collector

            # One conn/pool-scoped portfolio orchestrator for the whole mixed
            # run: pool drives Phase 1 (sub-algos), conn + collector Phase 2
            # (blended portfolio). Everything ctor-held here is identical at
            # both call sites across the per-sec_type loop; dry_run /
            # sec_type / codes stay per-call.
            portfolio = PortfolioRunner(
                conn, self.pool, collector, selection,
                trading_layer=self.trading_layer, fault_tolerance=ft,
                kernel_overrides=self.kernel_overrides,
                force=args.force, seq_no=args.seq_no, t0=t0,
                archive=args.archive,
            )

            for st in sec_types:
                # Resolve codes for this sec_type.
                if codes_by_st and st in codes_by_st:
                    codes = codes_by_st[st]
                elif self.discovery:
                    logger.info(f"\n>>> Discovering available codes for sec_type={st} "
                          f"from analysis.mov_ave_spreads_detail...")
                    codes = await discover_available_codes(conn, st)
                    logger.info(f"    -> found {len(codes)} code(s)")
                    if not codes:
                        continue
                else:
                    continue

                # Phase 1: async-run sub-algos independently (pooled).
                # Each sub-algo gets the _ft{N} suffix in its strategy_name
                # so FT and non-FT runs coexist in the DB.
                if not args.dry_run:
                    await portfolio.run_sub_algos(
                        sec_type=st, codes=codes,
                        dry_run=False,
                    )
                else:
                    logger.info(f"\n[Phase 1] --dry-run: skipping sub-algo runs "
                          f"for {st}.")

                # Phase 2: portfolio (blended backtest).
                await portfolio.build_algo_portfolio(
                    sec_type=st, codes=codes,
                    dry_run=args.dry_run,
                )
                forecast_runs[st] = (pf_name, codes)

            if not args.dry_run:
                # Risks for every run this pass wrote (sub-algos +
                # portfolio, every sec_type) — one bulk-loaded pass over
                # the touched runs, never the superseded inactive history.
                await RiskRunner(
                    conn, force=args.force,
                ).compute_and_upsert_risks(
                    sec_types=list(sec_types),
                    seq_ids=portfolio.touched_seq_ids,
                )

        if not args.dry_run:
            # Portfolio sync — the Portfolio tab's classification +
            # performance substrate refreshes on EVERY singleton run
            # (2026-12-10, user-directed "on every singleton run, should
            # also update accordingly the portfolio data"): performance for
            # exactly the sec_types this run touched, classification for
            # every sec_type once per day. Best-effort: a sync failure
            # logs but never fails the finished strategy run.
            from strategy.portfolio import PortfolioSyncRunner

            await PortfolioSyncRunner(conn).sync_after_run(
                sec_types=tuple(sec_types), force=args.force,
            )

            # Forecast sync — THE RUN'S OWN σ-SCENARIO TEST (2026-12-14,
            # user-directed "strategy singleton daily incremental run
            # will also test the diff 6 std scenarios as assumed next
            # day, and record the result to forecast"): a run of the
            # NIGHTLY PORTFOLIO decides the six ±kσ next-day scenarios
            # for its whole scope right here — the strategy's own signal
            # path (the synthetic day's picked-up family events → this
            # run's kernel blend → the engine's execution gate) — and
            # registers each decision + its constituent factors + the
            # model config in strategy.forecast_next_day (incremental: a
            # code whose anchor is current under its current model config
            # AND its current inputs horizon — the last bar the
            # analysis_signals step has recorded for it — is skipped). The
            # forecast no longer reads a stored position state and no
            # longer spawns a strategy run. Any other
            # strategy (oracle / a single family / another selection) is
            # not the nightly portfolio and is skipped. Same contract as
            # the portfolio sync: awaited, best-effort, never fails the
            # run.
            from strategy.forecast_next_day.sync import ForecastSyncRunner

            await ForecastSyncRunner(conn).sync_after_run(forecast_runs)


if __name__ == "__main__":
    SingletonTradingStrategy().execute()
