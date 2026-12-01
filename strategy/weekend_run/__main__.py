"""CLI entry: ``python -m strategy.weekend_run --algo <families>
--sec-type index``.

The ``strategy_weekend`` tier's RUN step (2026-12-01, user-directed
"check after training model if config is updated, if not changed, just
do incremental run strategy"): the weekly strategy run AFTER the weekly
Train Model, with the run MODE decided by whether the training SHIPPED
a config — a FULL ``--force`` rebuild of the scope only when a trained
``algo_configs`` row dated TODAY is what the run would load, otherwise
the plain incremental run (the nightly job's default: up-to-date codes
are skipped before any fetch).

THE CHECK is the trained-config PROVENANCE of the scope's first code
(:func:`strategy.factors_and_algos.loader.load_config_source` — the
same loader row the child's run resolves its params from: binary mode
loads its config for the first code, mixed mode reads the portfolio row
from the first discovered code). A trained (``is_default = FALSE``) row
with ``start_date = today`` is the signature of the trainer's
``upsert_best_params`` having run today — a shipped study; a
train-gate FAIL writes nothing and the loader keeps the default row.
Under a shipped retrain the incremental planner would start new runs
for every code anyway (the config fingerprint differs), so the
incremental branch never under-runs a shipped model — the force branch
exists to also rebuild the UNCHANGED sub-algo runs in place alongside
the retrained portfolio.

The child is spawned exactly like the trainer's own post-training run
(``_optm_engine.__main__._run_trained_strategy``): ``python -m
strategy.singleton_trading`` with the same argument surface, stdio
inherited so its output streams into the same job log, the exit code
propagated (a failed child fails the step honestly — the caution trail
records it).

``--force`` bypasses the gate (the always-full escape hatch). The
scope is a passed argument, never coded: explicit ``--codes CODE...``
(passed through verbatim — no ``test`` / ``all`` keywords here,
expanding those is the child's own ``_common.code_scope`` business) or
none = the sec_type's full universe, discovered at run time.
"""
from __future__ import annotations

import argparse
import asyncio
import datetime
import subprocess
import sys

from pydantic import BaseModel

# Runtime bootstrap — pre-check → silence warnings → cudf.pandas hook →
# UTF-8 stdout. MUST precede the strategy imports below (they pull
# pandas). Idempotent: the strategy.singleton_trading import re-invokes
# it and the module flag guards.
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

from _common.caution_log import record
from _common.db_commons import get_db_connection_async
from _common.log_setup import setup_logging
from strategy._common.fetch import discover_available_codes
from strategy.factors_and_algos import portfolio_name
from strategy.factors_and_algos.loader import load_config_source
# The single source of the --algo parse (comma list, weights stripped,
# oracle solo-only) — the wrapper passes --algo through to the child
# verbatim and needs the parsed selection only for the ft-less config
# key the gate checks. The parse lives in the entry module
# (strategy/singleton_trading/__main__.py) — import it by its dotted
# path: the bare package name resolves the package __init__, which does
# not re-export it.
from strategy.singleton_trading.__main__ import _parse_algo_arg

logger = setup_logging("weekend_run")


class RunDecision(BaseModel):
    """The gate's verdict — the child's run mode plus the why (logged
    into the step's job log so the tier's night is auditable)."""

    force: bool
    reason: str


class TrainedConfigGate:
    """Force-vs-incremental from the trained-config provenance.

    Holds the (conn, sec_type, strategy_name, first_code) the check is
    made against; :meth:`decide` resolves the FIRST code's active
    ``algo_configs`` row (the one the child run loads) and upgrades the
    run to ``--force`` only when that row is a trained row dated today.
    """

    def __init__(self, conn, sec_type: str, strategy_name: str,
                 first_code: str) -> None:
        self._conn = conn
        self._sec_type = sec_type
        self._strategy_name = strategy_name
        self._first_code = first_code

    async def decide(self, today: datetime.date | None = None
                     ) -> RunDecision:
        today = today or datetime.date.today()
        source = await load_config_source(
            self._conn, self._sec_type, self._first_code,
            self._strategy_name,
        )
        if source is None:
            return RunDecision(force=False, reason=(
                f"no active {self._strategy_name} config row for "
                f"{self._sec_type}/{self._first_code} — the default "
                "params apply, incremental run"))
        if not source.is_default and source.start_date == today:
            return RunDecision(force=True, reason=(
                f"trained config row dated {today.isoformat()} "
                f"(params_version {source.params_version}) shipped "
                "today for the scope's first code — full --force "
                "rebuild"))
        kind = ("the default row" if source.is_default
                else f"a trained row dated {source.start_date.isoformat()}")
        return RunDecision(force=False, reason=(
            f"config unchanged today ({kind} is what the run loads) — "
            "nothing shipped today, incremental run"))


class WeekendStrategyRun:
    """``python -m strategy.weekend_run`` — the tier's run step: parse
    the scope, decide the mode through :class:`TrainedConfigGate`, spawn
    the child ``strategy.singleton_trading`` run."""

    component = "weekend_run"

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--algo", required=True,
            help="Analysis signal family(ies) — passed through verbatim "
                 "to the child run (same format as strategy.singleton_"
                 "trading's --algo).",
        )
        parser.add_argument(
            "--sec-type", required=True, choices=("index", "etf", "stock"),
            help="The scope's sec_type (the child runs the same one).",
        )
        parser.add_argument(
            "--codes", nargs="+", default=None,
            help="Explicit codes — passed through verbatim; the gate "
                 "checks the FIRST one (the code whose config row the "
                 "child run loads). None = the sec_type's full universe, "
                 "discovered at run time. No 'test'/'all' keywords — "
                 "expanding those is the child's own CodeScope business.",
        )
        parser.add_argument(
            "--force", action="store_true",
            help="Bypass the trained-config gate — always the full "
                 "--force rebuild.",
        )

    async def run(self) -> int:
        args = self.args
        selection = _parse_algo_arg(args.algo)
        # The ft-LESS config key (the trainer upserts under it; the run
        # identity's _ft{N} suffix is run-only and never part of a
        # config key).
        strategy_name = portfolio_name(selection)

        conn = await get_db_connection_async()
        try:
            if args.codes:
                codes = list(args.codes)
            else:
                codes = await discover_available_codes(conn, args.sec_type)
                logger.info(f"    [scope] discovered {len(codes)} code(s) "
                            f"for {args.sec_type}")
            if codes:
                decision = await TrainedConfigGate(
                    conn, args.sec_type, strategy_name, codes[0],
                ).decide()
            else:
                decision = RunDecision(force=False, reason=(
                    f"no codes discovered for {args.sec_type} — "
                    "incremental (the child run will no-op)"))
        finally:
            await conn.close()

        force = args.force or decision.force
        mode = "FULL --force rebuild" if force else "incremental"
        logger.info(
            f"\n=== weekend run gate: {mode} ===\n"
            f"  strategy: {strategy_name}\n"
            f"  gate: {decision.reason}\n"
            f"  --force override: {args.force}")
        return await self._spawn_child(args, force)

    async def _spawn_child(self, args: argparse.Namespace,
                           force: bool) -> int:
        """Spawn the run-once CLI (the trainer's post-training-run
        pattern): stdio inherited so the child's output streams into the
        same job log; the exit code propagated — a failed run fails the
        step honestly (the training_runs row of step 1, if any, stays
        'completed' — the study itself succeeded)."""
        cmd = [
            sys.executable, "-m", "strategy.singleton_trading",
            "--algo", args.algo,
            "--sec-type", args.sec_type,
        ]
        if args.codes:
            cmd += ["--codes", *args.codes]
        if force:
            cmd.append("--force")
        logger.info(f"=== child run: {' '.join(cmd[1:])} ===")
        completed = await asyncio.to_thread(subprocess.run, cmd)
        logger.info(f"=== child run exit code {completed.returncode} ===")
        if completed.returncode != 0:
            record(
                "service", "error",
                "Weekend strategy run failed — the universe keeps the "
                "previous config's runs until the next strategy_daily "
                "pass self-heals",
                dedupe_key="weekend-run:child-failed",
                detail={
                    "algo": args.algo, "sec_type": args.sec_type,
                    "codes": args.codes, "force": force,
                    "exit_code": completed.returncode,
                },
            )
        return completed.returncode


def main() -> None:
    entry = WeekendStrategyRun()
    parser = argparse.ArgumentParser(
        prog="python -m strategy.weekend_run",
        description="The strategy_weekend tier's RUN step: run the "
                    "weekly strategy FULL (--force) only when the "
                    "training shipped a trained config dated today, "
                    "else incrementally.",
    )
    entry.add_arguments(parser)
    entry.args = parser.parse_args()
    raise SystemExit(asyncio.run(entry.run()))


if __name__ == "__main__":
    main()
