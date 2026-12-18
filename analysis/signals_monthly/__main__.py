"""CLI entry: ``python -m analysis.signals_monthly [--force]``.

The ``analysis_monthly`` tier's second step (2026-12-08, user-directed
"study the mechanism of analysis signal rules and history performance,
set up a monthly task to run to fine tune rules as a monthly task, that
will check if rules hold or need to adjust, and if adjusted, need to
rerun history performance, otherwise that if rules are unchanged not
even for params, then run performance history only incremental by
month"): the MONTHLY review of the analysis-signal RULES. The NIGHTLY
``analysis.analysis_signals`` run (analysis_daily steps 10 / 19 / 23)
keeps the rules tier current incrementally under the rules as they
stand — and its horizon-based skip never dates a definition change, so
a rule/param edit leaves the stored cells stale until something forces
a rebuild. THIS pass asks, per family, whether the rule definition
still IS what the stored rules + history performance were built under,
and reruns that family's FULL history performance when it is not.

THE CHECK is a rules FINGERPRINT (the valuation monthly gate's
pattern, same day): the gate hashes each family's rule definition —
its config constants (family-attributed + shared), its engine + fetch
code, the shared measurement machinery and the trends classifier, plus
``config.RULES_VERSION`` — and diffs it against the fingerprint stored
by the LAST successful monthly pass (``analysis.signal_rule_state`` —
written only here). Adjusted or no baseline → that family's child run
goes out WITH ``--force`` (its scopes purged and rebuilt: the rule
cells re-emitted, the trigger history replayed, the performance
snapshot re-stamped); unchanged → the plain incremental run. Mechanics:
``analysis/signals_monthly/state.py``.

THE CHILD SCOPE is DERIVED, never duplicated: this wrapper reads
``scripts/orchestration/analysis_daily.json`` and mirrors every step
whose ``script`` is ``analysis.analysis_signals`` — today the index run
(all families), the important-stocks run and the ETF run — so the
monthly pass can never widen what the tables hold and follows the
nightly scope automatically when it changes. A fourth child rides only
here: ``--debt-only`` (the hedge_pairs DEBT mode has no nightly home —
the monthly pass is its cadence, forced when hedge_pairs' fingerprint
changed, incremental otherwise). ``--force`` bypasses the gate (the
always-full escape hatch: every family forced in every child).
``--archive`` (2026-12-16, user-directed) rides through to the
children — every child the gate did NOT force is spawned with
``--archive`` (its per-family source-vs-history comparison decides
the keys; mutually exclusive with the child's ``--force``, so a
gate-forced family drops it).

The children are spawned exactly like the valuation monthly's
(the trainer's post-training-run spawn pattern — the former ``strategy.weekend_run._spawn_child`` module, removed 2026-12-10): ``python -u -m
analysis.analysis_signals`` with stdio inherited so their output
streams into the same job log, the exit codes collected — ANY failure
fails the step honestly (a caution row, no baseline write: a failed run
leaves the previous fingerprints standing and the next pass
re-decides). A forced child carries ``--analyze`` (a full-history
rebuild refreshes the tables' planner statistics; the incremental tail
does not — the nightly cadence governs those).

UNLIKE the Saturday job cadence (the former weekend_run precedent), this wrapper SELF-REGISTERS
(``_common.service_heartbeat.autoregister`` after argparse): the
arrangement's calendar verdict reads the service's
``monitor.service_audit`` row (``last_success_by_service`` — the
monthly boundary is computed off its last normal exit), and a
chain-ridden step without one would read as DUE EVERY NIGHT. The
children's rows stay the data runs' records.

Manual/test runs may narrow the pass: ``--sec-types`` (a comma subset
of index,stock,etf,debt) and the per-scope overrides ``--codes-index /
--codes-stock / --codes-etf`` + ``--families-index / --families-stock /
--families-etf`` (the tier passes none — the derivation IS the scope).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
from pathlib import Path

# Runtime bootstrap — pre-check → silence warnings → cudf.pandas hook →
# UTF-8 stdout. MUST precede the signals imports below (the registry
# pulls the family engines). Idempotent.
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

from pydantic import BaseModel

from _common.caution_log import record
from _common.db_commons import get_db_connection_async
from _common.log_setup import setup_logging
from _common.service_heartbeat import autoregister, note_exit

from analysis.analysis_signals.engines.signal_families import (
    SIGNAL_FAMILY_ENTRIES,
    family_label,
)
from analysis.signals_monthly.state import (
    RuleDefinitionFingerprints,
    RulesReviewGate,
    RuleStateStore,
)

logger = setup_logging("signals_monthly")

# the tracked families = the registry (the --families vocabulary's live
# set); every family is fingerprinted, whatever the child scopes run.
TRACKED_FAMILIES: tuple[str, ...] = tuple(SIGNAL_FAMILY_ENTRIES)

# the nightly tier file whose analysis_signals steps ARE the monthly
# children's scope (single source of truth — never duplicated here).
_DAILY_TIER_PATH = (Path(__file__).resolve().parents[2]
                    / "scripts" / "orchestration" / "analysis_daily.json")
_CHILD_SCRIPT = "analysis.analysis_signals"
_SCOPE_CHOICES = ("index", "stock", "etf", "debt")


class ChildScope(BaseModel):
    """One nightly analysis_signals step, mirrored: the sec_type, the
    codes scope token (None = the sec_type's full universe) and the
    family list (None = every registry family)."""

    sec_type: str
    codes: str | None = None
    families: tuple[str, ...] | None = None


def _parse_step_flags(args: list[str]) -> dict[str, str]:
    """The tier step's ``args`` array as a flag → value map (a ``--flag``
    followed by a non-flag token consumes it)."""
    flags: dict[str, str] = {}
    i = 0
    while i < len(args):
        token = args[i]
        if token.startswith("--"):
            nxt = args[i + 1] if i + 1 < len(args) else None
            if nxt is not None and not nxt.startswith("--"):
                flags[token[2:]] = nxt
                i += 2
                continue
        i += 1
    return flags


class SignalsMonthlyRun:
    """``python -m analysis.signals_monthly`` — the tier's step: derive
    the child scopes from the nightly tier, decide the forced families
    through :class:`RulesReviewGate`, spawn the child runs, capture the
    fingerprints on success."""

    component = "signals_monthly"

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        self._parser = parser
        parser.add_argument(
            "--sec-types", default=None,
            help="Comma subset of index,stock,etf,debt to run (default: "
                 "all — the three derived nightly scopes + the debt "
                 "child). Manual/test narrowing only; the tier passes "
                 "none.",
        )
        for st in ("index", "stock", "etf"):
            parser.add_argument(
                f"--codes-{st}", default=None,
                help=f"Override the derived --codes of the {st} child "
                     f"(the derivation carries the nightly scope).",
            )
            parser.add_argument(
                f"--families-{st}", default=None,
                help=f"Override the derived --families of the {st} "
                     f"child (a comma label list; the derivation "
                     f"carries the nightly scope).",
            )
        parser.add_argument(
            "--force", action="store_true",
            help="Bypass the rules-fingerprint gate — every family "
                 "forced in every child run.",
        )
        # --archive (user-directed 2026-12-16): declared + validated
        # HERE (a plain class — no DataPipeline.parse_argv central
        # check); when set, every child run whose family list the gate
        # did NOT force carries --archive (the child's own archive
        # branch does the real work) — mutually exclusive with the
        # child's --force, so a gate-forced family drops it.
        from _common.archive_compare import add_archive_arg

        add_archive_arg(parser)

    # -- the derived child scopes ------------------------------------------

    def _validated_families(self, token: str) -> tuple[str, ...]:
        labels = tuple(dict.fromkeys(
            family_label(part.strip()) for part in token.split(",")
            if part.strip()))
        unknown = [f for f in labels if f not in SIGNAL_FAMILY_ENTRIES]
        if unknown:
            self._parser.error(
                f"unknown signal family label(s) {', '.join(unknown)} — "
                f"expected any of {', '.join(SIGNAL_FAMILY_ENTRIES)}")
        return labels

    def _child_scopes(self) -> tuple[list[ChildScope], bool]:
        """The nightly tier's analysis_signals steps, in file order, plus
        whether the DEBT child runs (the --sec-types filter governs both;
        'debt' is the debt child's token)."""
        doc = json.loads(
            _DAILY_TIER_PATH.read_text(encoding="utf-8"))
        specs: list[ChildScope] = []
        for num in sorted(doc, key=lambda k: int(k)):
            step = doc[num]
            if step.get("script") != _CHILD_SCRIPT:
                continue
            flags = _parse_step_flags(step.get("args", []))
            families = (self._validated_families(flags["families"])
                        if "families" in flags else None)
            specs.append(ChildScope(
                sec_type=flags.get("sec-type", "index"),
                codes=flags.get("codes"),
                families=families,
            ))
        if not specs:
            raise RuntimeError(
                f"{_DAILY_TIER_PATH}: no {_CHILD_SCRIPT} steps — the "
                "monthly children have no scope to mirror")
        run_debt = True
        if self.args.sec_types:
            wanted = {family_label(part.strip())
                      for part in self.args.sec_types.split(",")
                      if part.strip()}
            unknown = wanted - set(_SCOPE_CHOICES)
            if unknown:
                self._parser.error(
                    f"--sec-types: unknown scope(s) {', '.join(sorted(unknown))}"
                    f" — expected any of {', '.join(_SCOPE_CHOICES)}")
            specs = [s for s in specs if s.sec_type in wanted]
            run_debt = "debt" in wanted
        return specs, run_debt

    # -- the gate + the child runs -----------------------------------------

    async def run(self) -> int:
        specs, run_debt = self._child_scopes()

        conn = await get_db_connection_async()
        try:
            decision = await RulesReviewGate(
                conn, TRACKED_FAMILIES).decide()
        finally:
            await conn.close()

        forced = (sorted(TRACKED_FAMILIES) if self.args.force
                  else decision.force_families)
        mode = ("FULL --force rebuild"
                if forced else "incremental")
        logger.info(
            f"\n=== signals monthly gate: {mode} ===\n"
            f"  families: {', '.join(TRACKED_FAMILIES)}\n"
            f"  forced: {', '.join(forced) if forced else '(none)'}\n"
            f"  gate: {decision.reason}\n"
            f"  --force override: {self.args.force}")

        exits: list[tuple[str, int]] = []
        for spec in specs:
            spec_forced = [f for f in forced
                           if spec.families is None or f in spec.families]
            cmd = self._equity_child_cmd(spec, spec_forced)
            exits.append((f"{spec.sec_type}",
                          await self._spawn_child(cmd)))
        if run_debt:
            exits.append(("debt", await self._spawn_child(
                self._debt_child_cmd("hedge_pairs" in forced))))

        failed = [(label, code) for label, code in exits if code != 0]
        if failed:
            record(
                "service", "error",
                "Monthly signal rules review failed — the affected "
                "families keep the history on record until the next "
                "monthly pass re-decides",
                dedupe_key="signals-monthly:child-failed",
                detail={
                    "failures": [{"child": label, "exit_code": code}
                                 for label, code in failed],
                    "forced": forced,
                    "force_override": self.args.force,
                },
            )
            # the pass did NOT achieve its job — the audit row must not
            # read as a normal exit, or the arrangement's monthly
            # boundary would mark the pass satisfied and never retry
            # (note_exit before the exit wins over the atexit hook's
            # 'process exit' — the first note is the truthful one).
            note_exit(
                "monthly pass failed: "
                + ", ".join(f"{label} exit {code}" for label, code in failed),
                False)
            return failed[0][1]

        conn = await get_db_connection_async()
        try:
            await RuleStateStore(conn).save(
                RuleDefinitionFingerprints.of(TRACKED_FAMILIES))
        finally:
            await conn.close()
        logger.info("=== tracked fingerprints captured for %s ===",
                    ", ".join(TRACKED_FAMILIES))
        return 0

    def _equity_child_cmd(self, spec: ChildScope,
                          spec_forced: list[str]) -> list[str]:
        """The child command for one nightly-mirrored scope: the forced
        families go out with --force + --analyze, the unchanged run
        mirrors the nightly step verbatim."""
        cmd = [sys.executable, "-u", "-m", _CHILD_SCRIPT,
               "--sec-type", spec.sec_type]
        codes = getattr(self.args, f"codes_{spec.sec_type}") or spec.codes
        if codes:
            cmd += ["--codes", codes]
        override = getattr(self.args, f"families_{spec.sec_type}")
        if override:
            spec = spec.model_copy(
                update={"families": self._validated_families(override)})
        if spec_forced:
            cmd += ["--families", ",".join(spec_forced),
                    "--force", "--analyze"]
        else:
            if spec.families is not None:
                cmd += ["--families", ",".join(spec.families)]
            if self.args.archive:
                # the un-forced child compares its families' sources vs
                # history_signals over the FULL history (user-directed
                # 2026-12-16); a forced child takes --force instead —
                # the child rejects the combination (exit 2)
                cmd.append("--archive")
        return cmd

    def _debt_child_cmd(self, forced: bool) -> list[str]:
        """The DEBT-mode child — no nightly home, the monthly pass IS its
        cadence: forced exactly when hedge_pairs' fingerprint changed."""
        cmd = [sys.executable, "-u", "-m", _CHILD_SCRIPT,
               "--sec-type", "index", "--debt-only"]
        if forced:
            cmd += ["--force", "--analyze"]
        elif self.args.archive:
            # the un-forced debt child rides --archive (user-directed
            # 2026-12-16); hedge_pairs itself has no (date, code)
            # source table, so the child logs the family's plain-gate
            # fallback — the flag still governs every decidable family
            # the child would run (none under --debt-only today, but
            # the pass stays future-proof to the family loop)
            cmd.append("--archive")
        return cmd

    async def _spawn_child(self, cmd: list[str]) -> int:
        """Spawn one child run (the trainer's post-training-run
        pattern): stdio inherited so the child's output streams into
        the same job log; the exit code returned — a failed run fails
        the step honestly (the caller collects, records the caution and
        skips the baseline write)."""
        logger.info(f"=== child run: {' '.join(cmd[1:])} ===")
        completed = await asyncio.to_thread(subprocess.run, cmd)
        logger.info(f"=== child run exit code {completed.returncode} ===")
        return completed.returncode


def main() -> None:
    entry = SignalsMonthlyRun()
    parser = argparse.ArgumentParser(
        prog="python -m analysis.signals_monthly",
        description="The analysis_monthly tier's step: review the "
                    "analysis-signal rules — rerun the FULL history "
                    "performance of the families whose rule definition "
                    "changed since the last monthly pass, else run "
                    "incrementally.",
    )
    entry.add_arguments(parser)
    entry.args = parser.parse_args()
    # --archive usage contract (a plain class — no DataPipeline central
    # validation): --archive + --force is a contradiction (the forced
    # children rebuild everything anyway) — exit 2 before registering.
    from _common.archive_compare import validate_archive_mode

    validate_archive_mode(entry.args)
    # SELF-REGISTER (after argparse — --help / bad-argv exits are not
    # audited as runs): the arrangement's monthly calendar verdict reads
    # this service's monitor.service_audit row; without it the step
    # reads as due every night. See the module docstring.
    autoregister()
    raise SystemExit(asyncio.run(entry.run()))


if __name__ == "__main__":
    main()
