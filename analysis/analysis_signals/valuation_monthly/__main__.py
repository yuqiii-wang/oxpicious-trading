"""CLI entry: ``python -m analysis.analysis_signals.valuation_monthly --types
equity_bond_premium,bond_equity_premium [--codes important]``.

The ``analysis_monthly`` tier's step (2026-12-08, user-directed "two
tasks, nightly is for new one daily value incremental by constant
static rules, while monthly is for review rules and history
performance"): the MONTHLY review of the premium valuation curves.
The NIGHTLY ``analysis.analysis_signals.valuation`` run keeps adding the new day's
values incrementally under the rules as they stand (analysis_daily
step 22, untouched); THIS pass asks whether the rules still ARE what
the history performance on record was built under, and reruns that
history when they are not.

THE CHECK is a rules FINGERPRINT (the weekend Train gate's pattern,
2026-12-01): the gate hashes each tracked type's rule document plus
the substrate constants its curve is computed from and diffs it
against the fingerprint stored by the LAST successful monthly pass
(analysis_signals.valuation_rule_state — written only here, since the nightly
rewrites every mirror of the definition). Differs or no baseline →
the child ``analysis.analysis_signals.valuation`` run goes out WITH ``--force`` (that
type's valuation scope purged and rebuilt: the curve values AND the
dated forecast runs re-measured from them); unchanged → the plain
incremental run (the new month's missing keys only; the evaluation
stage re-measures the month ends either way). Mechanics:
``analysis/analysis_signals/valuation_monthly/state.py``.

``--force`` bypasses the gate (the always-full escape hatch).
``--archive`` (2026-12-16, user-directed) rides through to the child —
when the gate did NOT force it, the child valuation run is spawned
with ``--archive`` (its source-vs-DB full-history comparison decides
the keys; mutually exclusive with the child's ``--force``, so a
gate-forced pass drops it). The scope
is a passed argument, never coded: ``--types`` (required — ONE
comma-separated label token, validated against static.label_dim
'valuation_type'; the child runs exactly these types through its own
``--types`` filter) and ``--codes`` (passed through verbatim — the
child's own CodeScope expands keywords like ``important``; none = the
sec_types' full universes). The tier passes the NIGHTLY scope
(``--codes important``) so the monthly pass never widens what the
tables hold.

The child is spawned exactly like the trainer's post-training run
(the trainer's post-training-run spawn pattern — the former ``strategy.weekend_run._spawn_child`` module, removed 2026-12-10): ``python -u -m
analysis.analysis_signals.valuation`` with the same argument surface, stdio inherited
so its output streams into the same job log, the exit code propagated
(a failed child fails the step honestly). The state rows are written
ONLY after a child exit 0 — a failed run leaves the previous
fingerprints standing and the next pass re-decides.

UNLIKE the Saturday job cadence (the former weekend_run precedent), this wrapper SELF-REGISTERS
(``_common.service_heartbeat.autoregister`` after argparse): the
arrangement's calendar verdict reads the service's
``monitor.service_audit`` row (``last_success_by_service`` — the
monthly boundary is computed off its last normal exit), and a
chain-ridden step without one would read as DUE EVERY NIGHT. The
weekend gate skips registration only because its Saturday job IS the
cadence; this step rides the nightly chain, so its own row IS the
cadence record (the child's row stays the data run's record).
"""
from __future__ import annotations

import argparse
import asyncio
import subprocess
import sys

# Runtime bootstrap — pre-check → silence warnings → cudf.pandas hook →
# UTF-8 stdout. MUST precede the valuation imports below (config pulls
# the debt-analytics + pe configs). Idempotent.
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

from _common.caution_log import record
from _common.db_commons import get_db_connection_async
from _common.labels import VALUATION_TYPE_CODE
from _common.log_setup import setup_logging
from _common.service_heartbeat import autoregister, note_exit

from analysis.analysis_signals.valuation_monthly.state import (
    RuleDefinitionFingerprints,
    RulesReviewGate,
    RuleStateStore,
)

logger = setup_logging("valuation_monthly")


class ValuationMonthlyRun:
    """``python -m analysis.analysis_signals.valuation_monthly`` — the tier's step:
    parse the scope, decide the mode through
    :class:`RulesReviewGate`, spawn the child ``analysis.analysis_signals.valuation``
    run, capture the fingerprints on success."""

    component = "valuation_monthly"

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        self._parser = parser
        parser.add_argument(
            "--types", required=True,
            help="The valuation TYPES to review — ONE comma-separated "
                 "label token of static.label_dim 'valuation_type' "
                 "(e.g. equity_bond_premium,bond_equity_premium), "
                 "passed to the child's --types verbatim. The monthly "
                 "tier passes the two premium types.",
        )
        parser.add_argument(
            "--codes", nargs="+", default=None,
            help="Passed through verbatim to the child run. No "
                 "'test'/'all'/'important' keywords are expanded HERE — "
                 "expanding those is the child's own CodeScope "
                 "business. None = the sec_types' full universes.",
        )
        parser.add_argument(
            "--force", action="store_true",
            help="Bypass the rules-fingerprint gate — always the full "
                 "--force rebuild.",
        )
        # --archive (user-directed 2026-12-16): declared + validated
        # HERE (a plain class — no DataPipeline.parse_argv central
        # check); when set, the spawned child valuation run carries
        # --archive (its own archive branch does the real work) unless
        # this pass decided --force for it — the two child flags are
        # mutually exclusive (the child's validate_archive_mode would
        # exit 2), and a forced rebuild recomputes everything anyway.
        from _common.archive_compare import add_archive_arg

        add_archive_arg(parser)

    def _parsed_types(self) -> tuple[str, ...]:
        """--types as its validated labels (the child runs exactly
        these). One comma token; an unknown label is a hard parse
        error — a typo must not silently review the wrong types."""
        labels = tuple(dict.fromkeys(
            part.strip() for part in self.args.types.split(",")
            if part.strip()))
        if not labels:
            self._parser.error("--types: empty type list")
        unknown = [t for t in labels if t not in VALUATION_TYPE_CODE]
        if unknown:
            self._parser.error(
                "--types: unknown valuation type label(s) "
                f"{', '.join(unknown)} — expected any of "
                f"{', '.join(VALUATION_TYPE_CODE)}")
        return labels

    async def run(self) -> int:
        types = self._parsed_types()

        conn = await get_db_connection_async()
        try:
            decision = await RulesReviewGate(conn, types).decide()
        finally:
            await conn.close()

        force = self.args.force or decision.force
        mode = "FULL --force rebuild" if force else "incremental"
        logger.info(
            f"\n=== valuation monthly gate: {mode} ===\n"
            f"  types: {', '.join(types)}\n"
            f"  gate: {decision.reason}\n"
            f"  --force override: {self.args.force}")
        return await self._spawn_child(types, force)

    async def _spawn_child(self, types: tuple[str, ...],
                           force: bool) -> int:
        """Spawn the scoped child run (the trainer's post-training-run
        pattern): stdio inherited so the child's output streams into
        the same job log; the exit code propagated — a failed run
        fails the step honestly. On exit 0 the tracked fingerprints
        are captured (a failed run writes nothing — the next pass
        re-decides against the standing baseline)."""
        cmd = [
            sys.executable, "-u", "-m", "analysis.analysis_signals.valuation",
            "--types", ",".join(types),
        ]
        if self.args.codes:
            cmd += ["--codes", *self.args.codes]
        if force:
            cmd.append("--force")
        elif self.args.archive:
            # --archive rides the child when the fingerprint gate did
            # NOT force it (user-directed 2026-12-16) — the child's
            # archive branch is the real comparison; orthogonal to the
            # gate, whose --force decision above is left as it is
            cmd.append("--archive")
        logger.info(f"=== child run: {' '.join(cmd[1:])} ===")
        completed = await asyncio.to_thread(subprocess.run, cmd)
        logger.info(f"=== child run exit code {completed.returncode} ===")
        if completed.returncode != 0:
            record(
                "service", "error",
                "Monthly premium valuation review failed — the premium "
                "curves keep the history on record until the next "
                "monthly pass re-decides",
                dedupe_key="valuation-monthly:child-failed",
                detail={
                    "types": list(types), "codes": self.args.codes,
                    "force": force,
                    "exit_code": completed.returncode,
                },
            )
            # the pass did NOT achieve its job — the audit row must not
            # read as a normal exit, or the arrangement's monthly
            # boundary would mark the pass satisfied and never retry
            # (note_exit before the exit wins over the atexit hook's
            # 'process exit' — the first note is the truthful one).
            note_exit(
                f"monthly pass failed: valuation child exit "
                f"{completed.returncode}",
                False)
            return completed.returncode

        conn = await get_db_connection_async()
        try:
            await RuleStateStore(conn).save(
                RuleDefinitionFingerprints.of(types))
        finally:
            await conn.close()
        logger.info("=== tracked fingerprints captured for %s ===",
                    ", ".join(types))
        return 0


def main() -> None:
    entry = ValuationMonthlyRun()
    parser = argparse.ArgumentParser(
        prog="python -m analysis.analysis_signals.valuation_monthly",
        description="The analysis_monthly tier's step: review the "
                    "premium valuation rules — rerun the FULL history "
                    "performance only when a rule definition changed "
                    "since the last monthly pass, else run "
                    "incrementally.",
    )
    entry.add_arguments(parser)
    entry.args = parser.parse_args()
    # --archive usage contract (a plain class — no DataPipeline central
    # validation): --archive + --force is a contradiction (the forced
    # child rebuilds everything anyway) — exit 2 before registering.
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
