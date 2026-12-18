"""Portfolio builder — async run sub-algos + weight-blend into a portfolio.

This module orchestrates the MIXED mode of :class:`AlgoSignalCollector`:

  1. :meth:`PortfolioRunner.run_sub_algos` (Phase 1): async-gather each
     sub-algo's backtest. Each sub-algo runs INDEPENDENTLY via the shared
     runner, writing its own ``strategy_identity`` run (``strategy_name =
     algo_name``) — incrementally: a sub-algo's live run for a code is
     extended in place, an up-to-date code is skipped before any fetch
     (``strategy._common.incremental``). Sub-algos with weight 0 are
     skipped. A connection POOL is used so the sub-algos run
     concurrently — a single asyncpg connection serializes queries.

  2. :meth:`PortfolioRunner.build_algo_portfolio` (Phase 2): after sub-algos
     finish, run the PORTFOLIO backtest using the collector's blended
     fetch+apply+engine. The portfolio is its own ``strategy_identity``
     run (``strategy_name = portfolio_name(selection)``) that combines
     sub-algo signals by weight into one consolidated ``signal_confidence``,
     then runs the same signal-agnostic engine — likewise extended in
     place. The portfolio's OHLC period (start_date / end_date on
     strategy_identity) is the union of sub-algo periods.

Both phases report a :class:`RunOutcome`; ``touched_seq_ids`` collects
every run written so the risk pass recomputes exactly those.

Position-awareness
------------------
The blend is only valid for NON-POSITION-AWARE algos
(``POSITION_AWARE = False``): position-aware algos' signals depend on their
own portfolio state, so blending their signals across algos would be
inconsistent. All current algos (macd) are position-irrelevant — their
signals depend only on market data. The check is enforced in
:func:`check_position_aware` before Phase 1 starts.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any, Dict, List, Optional

import pandas as pd

from strategy._common.incremental import RunOutcome
from strategy.factors_and_algos import get_algo
from strategy.factors_and_algos._algo.registry import short_name
from strategy.factors_and_algos._algo.fault_tolerance import append_ft_suffix

import logging
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Portfolio naming
# ---------------------------------------------------------------------------

#: Trained keys the Phase-2 portfolio run applies from its algo_configs
#: row (written by the trainer: the kernel block + the conf gate + the
#: execution keys — fixed at the strategy defaults). Applied over the
#: trading layer so a trained row's values beat the STRATEGY_PARAMS
#: defaults — the mixed mirror of the binary path's load_params
#: precedence. (buy_exec_delay / sell_exec_delay stay in the tuple for
#: stale v2-v6 rows; the kernel trainer never writes them.)
_TRAINED_PORTFOLIO_KEYS = (
    "conf_threshold",
    "buy_exec_delay",
    "sell_exec_delay",
    "min_holding_period",
)


def portfolio_name(
    selection: Dict[str, float],
    fault_tolerance: float = 0,
) -> str:
    """Build the portfolio strategy_name from the family selection.

    e.g. {"macd": 1.0, "mov_rsi": 1.0} -> "portfolio:macd+mov_rsi"
    With fault_tolerance=10 -> "portfolio:macd+mov_rsi_ft10"

    Weighting was REMOVED (2026-11-07, user-directed "remove weighting
    from signals"): a mixed selection blends at EQUAL weight and the
    name carries ONLY the family names (a legacy weight value in the
    dict is ignored — the CLI no longer produces one). The name is
    stable (sorted by family name) so the same selection always maps to
    the same strategy_name — this is what makes the portfolio idempotent
    (its live run is found by strategy_name and extended in place).
    """
    parts = [short_name(name) for name in sorted(selection)]
    base = "portfolio:" + ("+".join(parts) if parts else "empty")
    return append_ft_suffix(base, fault_tolerance)


# ---------------------------------------------------------------------------
# Position-awareness guard
# ---------------------------------------------------------------------------
def check_position_aware(selection: Dict[str, float]) -> None:
    """Verify all selected algos are position-irrelevant (POSITION_AWARE=False).

    Raises ``ValueError`` if any algo is position-aware — the blend is only
    valid when each algo's signal on a given (code, date) is independent of
    the others' trading decisions.
    """
    for name, weight in selection.items():
        if weight == 0:
            continue
        algo = get_algo(name)
        if getattr(algo, "POSITION_AWARE", False):
            raise ValueError(
                f"algo '{name}' is POSITION_AWARE=True; the portfolio blend "
                f"is only valid for position-irrelevant algos. Exclude "
                f"'{name}' or set POSITION_AWARE=False in its config."
            )


# ---------------------------------------------------------------------------
# Phase 1 + 2 orchestrator (conn/pool-scoped)
# ---------------------------------------------------------------------------
class PortfolioRunner:
    """Conn/pool-scoped orchestrator for the mixed-mode run (Phase 1
    sub-algos on pooled connections + Phase 2 blended portfolio).

    Code motion of the former module-level conn/pool-first functions: each
    keeps its name, sequencing, and log lines. ``__init__`` absorbs the
    state that is identical at BOTH call sites in
    ``strategy.singleton_trading.__main__`` (mixed branch): conn (Phase 2),
    pool (Phase 1), collector (Phase 2, mixed-mode), selection,
    trading_layer, fault_tolerance, force, seq_no, t0. ``dry_run`` stays a
    method parameter because the two call sites pass different expressions
    (Phase 1 is invoked with dry_run=False, Phase 2 with args.dry_run);
    sec_type / codes vary per sec_type-loop iteration and stay method
    parameters. Pure helpers (portfolio_name, check_position_aware)
    remain module-level above.
    """

    def __init__(
        self,
        conn,
        pool,
        collector,
        selection: Dict[str, float],
        *,
        trading_layer: dict,
        fault_tolerance: float = 0,
        kernel_overrides: Optional[dict] = None,
        force: bool,
        seq_no: Optional[int],
        t0: float,
        archive: bool = False,
    ) -> None:
        self.conn = conn              # Phase 2 (build_algo_portfolio)
        self.pool = pool              # Phase 1 (run_sub_algos)
        self.collector = collector    # Phase 2 (mixed-mode collector)
        self.selection = selection
        self.trading_layer = trading_layer
        self.fault_tolerance = fault_tolerance
        #: CLI-sourced kernel overrides (--kernel-json); merged over the
        #: portfolio's algo_configs row (config sourcing ONLY — the
        #: precedence itself lives in _kernel.config.resolve_kernel).
        self.kernel_overrides = kernel_overrides
        self.force = force
        # The --archive run mode (user-directed 2026-12-16): every runner
        # pass of this orchestrator (sub-algos + portfolio) compares its
        # families' history_signals event keys against its stored daily
        # coverage first — mutually exclusive with --force.
        self.archive = archive
        self.seq_no = seq_no
        self.t0 = t0
        #: Every run_one_sec_type outcome of this orchestrator (Phase 1
        #: sub-algos + Phase 2 portfolio) — the risk pass scope.
        self.outcomes: List[RunOutcome] = []

    @property
    def touched_seq_ids(self) -> List[int]:
        """Every run written by this orchestrator, Phase 1 + Phase 2
        (insertion order, no duplicates)."""
        out: List[int] = []
        for outcome in self.outcomes:
            for seq_id in outcome.touched_seq_ids:
                if seq_id not in out:
                    out.append(seq_id)
        return out

    async def _run_one_sub_algo(
        self,
        *,
        algo_name: str,
        sec_type: str,
        codes: List[str],
        dry_run: bool,
    ) -> RunOutcome:
        """Run ONE sub-algo's backtest on its own pooled connection.

        Loads the algo's DB-backed params (algo defaults < DB < trading-layer
        overrides), then calls the shared ``run_one_sec_type``. The strategy_name
        stored in strategy_identity is the algo_name itself (e.g.
        "macd"), or ``algo_name_ft{N}`` when fault_tolerance > 0,
        so each algo's runs are stored and queried under their own name.
        The run is incremental: a code's live run is extended in place,
        an up-to-date code is skipped before any fetch.

        Returns the run's outcome (the risk pass scope).
        """
        from strategy._common.runner import StrategyRunner
        from strategy.factors_and_algos import (
            AlgoSignalCollector, ensure_default_config, load_params,
        )

        strategy_name = append_ft_suffix(algo_name, self.fault_tolerance)

        async with self.pool.acquire() as conn:
            # Ensure a default algo_configs row exists for each code (so
            # load_params finds something). Idempotent.
            for code in codes:
                inserted = await ensure_default_config(
                    conn, algo_name, sec_type, code, algo_name,
                )
                if inserted:
                    logger.info(f"    [algo_configs] inserted default {algo_name} "
                          f"config for {sec_type}/{code}")
            # Load merged params (algo DEFAULT < DB < trading-layer overrides).
            # Uses the FIRST code as the config source (params are per-algo, not
            # per-code — they share the same algo_configs strategy_name).
            primary_code = codes[0] if codes else ""
            params = await load_params(
                conn, algo_name, sec_type, primary_code, algo_name,
                strategy_overrides=self.trading_layer,
            )

            # Binary collector for this one algo.
            collector = AlgoSignalCollector({algo_name: 1.0})
            return await StrategyRunner(
                conn, force=self.force, seq_no=self.seq_no,
                dry_run=dry_run, t0=self.t0,
                archive=self.archive, archive_families=(algo_name,),
            ).run_one_sec_type(
                strategy_name=strategy_name,
                sec_type=sec_type,
                codes=codes,
                params=params,
                fetch_signal_fn=collector.fetch_signal_data,
                backtest_fn=collector.run_backtest,
                daily_fn=collector.compute_daily_rows,
            )

    async def run_sub_algos(
        self,
        *,
        sec_type: str,
        codes: List[str],
        dry_run: bool,
    ) -> List[str]:
        """Phase 1: async-gather each sub-algo's backtest.

        Each sub-algo (weight != 0) runs independently on its own pooled
        connection via :func:`_run_one_sub_algo`. ``asyncio.gather`` runs them
        concurrently; every outcome lands on ``self.outcomes``. Returns the
        list of algo_names that ran.

        ``trading_layer`` carries the engine-consumed keys (min_holding_period,
        buy_notional, skip_final_liquidation) shared across all sub-algos.
        ``fault_tolerance`` > 0 appends ``_ft{N}`` to each sub-algo's
        strategy_name (so FT and non-FT runs coexist in the DB).
        """
        check_position_aware(self.selection)

        tasks = []
        ran_names: List[str] = []
        for algo_name, weight in self.selection.items():
            if weight == 0:
                continue
            ran_names.append(algo_name)
            tasks.append(
                self._run_one_sub_algo(
                    algo_name=algo_name,
                    sec_type=sec_type,
                    codes=codes,
                    dry_run=dry_run,
                )
            )
        if not tasks:
            logger.info("  [portfolio] no sub-algos with non-zero weight; skipping Phase 1.")
            return []

        logger.info(f"\n[Phase 1] Running {len(tasks)} sub-algo(s) concurrently: "
              f"{ran_names}")
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for name, res in zip(ran_names, results):
            if isinstance(res, Exception):
                logger.error(f"    [Phase 1] {name}: ERROR {type(res).__name__}: {res}")
                self._record_failure(sec_type, name, res)
            else:
                self.outcomes.append(res)
                logger.info(f"    [Phase 1] {name}: {res.summary()}")
        return ran_names

    @staticmethod
    def _record_failure(sec_type: str, algo_name: str, exc: BaseException) -> None:
        """A failed sub-algo must not sink the others — but it must not
        vanish either: the process still exits 0, so the failure rides a
        caution row (Monitor → Cautions tab; the dedupe key folds a
        recurring failure onto one open row)."""
        from _common import caution_log

        caution_log.record_service_error(
            f"strategy.singleton_trading [{sec_type}]: sub-algo "
            f"'{algo_name}' failed ({type(exc).__name__}); the other "
            f"sub-algos and the portfolio still ran",
            dedupe_key=(f"singleton-trading:sub-algo:{sec_type}:{algo_name}:"
                        f"{type(exc).__name__}"),
            detail={"sec_type": sec_type, "algo": algo_name,
                    "error": f"{type(exc).__name__}: {exc}"[:2000]},
            severity="error",
        )
        # The run may exit right after this — outlive the daemon writer.
        caution_log.flush(timeout_s=5.0)

    def _resolve_portfolio_params(
        self,
        pf_config_name: str,
        db_params: Optional[dict],
        config_source: Any,
        *,
        sec_type: str,
    ) -> tuple[Dict[str, Any], Any]:
        """Build the resolved params dict + KernelParams from one
        ``algo_configs`` row (or None for code defaults). Shared by
        :meth:`portfolio_params` and :meth:`build_algo_portfolio`'s
        per-code grouping so both resolve identically. ``sec_type`` is
        the scope's: a stored v8–v10 kernel block that names no curve
        code projects onto that scope's default dim."""
        from strategy.factors_and_algos._kernel import resolve_kernel

        params = dict(self.trading_layer)
        kernel = resolve_kernel(db_params, self.kernel_overrides,
                                sec_type=sec_type)
        # The persisted shape + the version it stamps (v11 for a kernel
        # of ``total`` history rows, v12 once a row names another
        # descriptor): a TRAINED kernel lists every continuous dim
        # explicitly and its live history cells; the neutral kernel
        # serializes as it did before (no fingerprint move for an
        # untrained portfolio) and carries the normalize block while the
        # stage is on (the default).
        params["kernel"] = kernel.params_dump()
        params["params_version"] = kernel.params_version
        if db_params:
            trained_keys = {
                key: db_params[key] for key in _TRAINED_PORTFOLIO_KEYS
                if key in db_params
            }
            params.update(trained_keys)
            if trained_keys:
                logger.info(f"    [algo_configs] applied trained keys from "
                      f"'{pf_config_name}' row: {trained_keys}")
        # The no-action consumption state (2026-12-16, user-directed
        # "integrate no action to singleton strategy in Model config"):
        # carried VERBATIM from the row — the trainer preserves the
        # block unsearched (the custom family's admitted-marks
        # suppression reads it, ALGO_PARAM_KEYS) — default ON where a
        # row predates the block.
        params["no_action"] = dict(
            (db_params or {}).get("no_action") or {"enabled": True})
        if config_source is not None:
            params["config_source"] = config_source.model_dump(mode="json")
        return params, kernel

    def _log_resolved_kernel(self, kernel, has_override: bool, group_note: str = "") -> None:
        gate_on = any(w != 0.0 for w in kernel.gate.values()) or not kernel.gate
        cells = kernel.history_cells()
        continuous = kernel.live_dim_weights()
        continuous_on = list(continuous)
        logger.info(f"    [kernel] {portfolio_name(self.selection, fault_tolerance=self.fault_tolerance)}"
              f"{group_note}: "
              f"enabled={kernel.enabled} "
              f"gate={'naive' if not kernel.gate else 'trained'}(active={gate_on}) "
              f"history={len(cells)} cell(s)"
              + ("".join(f" t-{lag}:{desc}[buy {buy:g} · sell {sell:g}]"
                         for lag, desc, buy, sell in cells) if cells else "")
              + f" amplify={kernel.amplify:g}"
              + (" continuous{"
                 + ", ".join(f"{name}:{continuous[name]:g}" for name in continuous_on)
                 + "}" if continuous_on else " continuous=off")
              # The input stage: the band the families' events are
              # sized on before the kernels read them.
              + f" normalize={kernel.normalize.describe()}"
              + (" (CLI/DB override)" if has_override else ""))

    async def portfolio_params(
        self, *, sec_type: str, codes: List[str],
    ) -> Dict[str, Any]:
        """Resolve the portfolio run's params dict for one scope's primary
        code: the trading layer + the kernel config (code-defaults < the
        portfolio's algo_configs row < --kernel-json) + the trained row's
        execution keys + the provenance of the row the kernel was resolved
        from.

        Split out of :meth:`build_algo_portfolio` so the exact params a
        portfolio run resolves with can be reproduced outside a run (the
        config fingerprint / A/B harnesses) — same code path, same dict.
        """
        from strategy.factors_and_algos import load_algo_config, load_config_source

        pf_config_name = portfolio_name(self.selection)
        db_params = None
        config_source = None
        if codes:
            db_params = await load_algo_config(
                self.conn, sec_type, codes[0], pf_config_name,
            )
            config_source = await load_config_source(
                self.conn, sec_type, codes[0], pf_config_name,
            )
        params, kernel = self._resolve_portfolio_params(
            pf_config_name, db_params, config_source, sec_type=sec_type)
        if self.collector is not None:
            # The collector fetches the valuation / risk curves the
            # kernel's today kernels read — it must know them BEFORE
            # the fetch (the runner's fetch callable carries no params).
            self.collector.set_kernel_sources_cfg(kernel)
        self._log_resolved_kernel(kernel, bool(db_params or self.kernel_overrides))
        return params

    async def resolve_kernel_groups(
        self,
        *,
        sec_type: str,
        codes: List[str],
    ) -> List[tuple[Dict[str, Any], Any, bool, List[str]]]:
        """The Phase-2 grouping: each code's resolved ``(params, kernel)``
        from its OWN ``strategy.algo_configs`` row, the codes sharing the
        identical resolved params kept together in code order as
        ``(params, kernel, has_override, codes)``.

        Shared by :meth:`build_algo_portfolio` and the forecast's
        strategy-frame reader (``strategy.forecast_next_day.
        strategy_frames.StrategyFrameReader``): a σ scenario is blended
        under exactly the config the run would resolve for its code."""
        import json as _json
        from strategy.factors_and_algos.loader import load_algo_configs_batch

        pf_config_name = portfolio_name(self.selection)
        # Batch-fetch active algo_configs per code and group codes whose
        # resolved params JSON is identical (preserves code order).
        rows_by_code = await load_algo_configs_batch(
            self.conn, sec_type, codes, pf_config_name,
        )
        groups: Dict[str, tuple[Dict[str, Any], Any, bool, List[str]]] = {}
        for code in codes:
            db_params, config_source = rows_by_code.get(code, (None, None))
            params, kernel = self._resolve_portfolio_params(
                pf_config_name, db_params, config_source, sec_type=sec_type)
            key = _json.dumps(params, sort_keys=True, default=str)
            if key not in groups:
                groups[key] = (
                    params, kernel, bool(db_params or self.kernel_overrides), [],
                )
            groups[key][3].append(code)
        return list(groups.values())

    async def build_algo_portfolio(
        self,
        *,
        sec_type: str,
        codes: List[str],
        dry_run: bool,
    ) -> RunOutcome:
        """Phase 2: run the portfolio backtest (blended signals).

        Resolves ``strategy.algo_configs`` PER CODE (2026-12-14) so a
        multi-code incremental run honors each trained code's own kernel
        config (gate + history lags + amplify + today kernels) without
        applying ``codes[0]``'s row across unrelated codes or wiping out
        another code's trained run. Codes sharing the identical resolved
        params (typically every untrained code on the neutral kernel) run
        together in ONE batched ``StrategyRunner`` pass.
        """
        from strategy._common.runner import StrategyRunner

        pf_name = portfolio_name(self.selection, fault_tolerance=self.fault_tolerance)
        logger.info(f"\n[Phase 2] Building portfolio '{pf_name}' "
              f"(blended backtest over {len(codes)} code(s))...")

        # the run's Phase-2 grouping: each code's resolved config
        grouped = await self.resolve_kernel_groups(
            sec_type=sec_type, codes=codes)

        combined = RunOutcome(strategy_name=pf_name, sec_types=[sec_type])
        n_groups = len(grouped)
        for idx, (params, kernel, has_override, group_codes) in enumerate(
            grouped, start=1,
        ):
            if self.collector is not None:
                self.collector.set_kernel_sources_cfg(kernel)
            group_note = (
                f" [group {idx}/{n_groups}, {len(group_codes)} code(s)]"
                if n_groups > 1 else ""
            )
            self._log_resolved_kernel(kernel, has_override, group_note=group_note)
            outcome = await StrategyRunner(
                self.conn, force=self.force, seq_no=self.seq_no,
                dry_run=dry_run, t0=self.t0,
                archive=self.archive,
                archive_families=tuple(
                    name for name, w in self.selection.items() if w != 0),
            ).run_one_sec_type(
                strategy_name=pf_name,
                sec_type=sec_type,
                codes=group_codes,
                params=params,
                fetch_signal_fn=self.collector.fetch_signal_data,
                backtest_fn=self.collector.run_backtest,
                daily_fn=self.collector.compute_daily_rows,
            )
            self.outcomes.append(outcome)
            combined.merge(outcome)
        logger.info(f"    [Phase 2] portfolio '{pf_name}': {combined.summary()}")
        return combined


# ---------------------------------------------------------------------------
# Delegating wrappers — lazy-facade import contract
# ---------------------------------------------------------------------------
async def run_sub_algos(
    pool,
    selection: Dict[str, float],
    *,
    sec_type: str,
    codes: List[str],
    trading_layer: dict,
    fault_tolerance: float = 0,
    force: bool,
    seq_no: Optional[int],
    dry_run: bool,
    t0: float,
) -> List[str]:
    """Delegating wrapper kept for the lazy-facade import contract —
    ``strategy.factors_and_algos`` resolves ``run_sub_algos`` via
    ``getattr(portfolio, name)`` (PEP 562 machinery that must stay
    untouched), so the module keeps the former pool-first signature.

    Constructs a :class:`PortfolioRunner` on the caller-supplied pool and
    runs Phase 1. ``conn`` / ``collector`` are Phase-2 state — not needed
    here (passed as None).
    """
    return await PortfolioRunner(
        conn=None, pool=pool, collector=None, selection=selection,
        trading_layer=trading_layer, fault_tolerance=fault_tolerance,
        force=force, seq_no=seq_no, t0=t0,
    ).run_sub_algos(sec_type=sec_type, codes=codes, dry_run=dry_run)


async def build_algo_portfolio(
    conn,
    collector,
    selection: Dict[str, float],
    *,
    sec_type: str,
    codes: List[str],
    trading_layer: dict,
    fault_tolerance: float = 0,
    kernel_overrides: Optional[dict] = None,
    force: bool,
    seq_no: Optional[int],
    dry_run: bool,
    t0: float,
) -> None:
    """Delegating wrapper kept for the lazy-facade import contract (see
    :func:`run_sub_algos`).

    Constructs a :class:`PortfolioRunner` on the caller-supplied connection +
    collector and runs Phase 2. ``pool`` is Phase-1 state — not needed here
    (passed as None).
    """
    await PortfolioRunner(
        conn=conn, pool=None, collector=collector, selection=selection,
        trading_layer=trading_layer, fault_tolerance=fault_tolerance,
        kernel_overrides=kernel_overrides,
        force=force, seq_no=seq_no, t0=t0,
    ).build_algo_portfolio(sec_type=sec_type, codes=codes, dry_run=dry_run)


__all__ = [
    "portfolio_name",
    "check_position_aware",
    "PortfolioRunner",
    "run_sub_algos",
    "build_algo_portfolio",
]
