"""analysis.signal_rules_audit — the signal rules audit entry point.

Audits the standalone signal families' history
(analysis_signals.history_signals standalone trading tier) at two
grains, per YEAR period:

  1. TypeSummaryStep  — analysis_signals.signal_type_audit: per family
     trigger-day counts, buy/sell split, code/day spread, the share of
     the period's signal universe;
  2. OverlapAuditStep — analysis_signals.signal_overlap_audit: per
     ORDERED pair (A = base, B = other) how much of A's history is
     also observed in B's — overlap_pct, the chance expectation
     (expected_pct), the lift, Jaccard, and the same/opposite-action
     splits of the co-firing days.

Incremental (default): a complete year computes once; the trailing
current year and the most recent --grace-years complete years recompute
every run (late history_signals writes / rebuilt histories). Years with
no events never materialize rows and count as covered; years still in
the audit tables but no longer event-bearing are purged (stale rows
from a shrunken history). ``--force`` deletes the sec_type's rows in the audit tables and
recomputes every event-bearing year.

``--balance`` additionally rebuilds the buy/sell SIDE-BALANCE ladder
(analysis_signals.signal_side_balance — balance.py: every swept
series' bar steps re-measured on the family engines' widened grids,
the walk-forward edges, the even bar and the stance comparison). It is
a whole-history re-measure, so it is opt-in (about 2-3 min per family
at index scope) and implied by ``--force``; the ladder is current-state
per scope (purged, then rewritten).

Usage (WSL conda):
  python -m analysis.signal_rules_audit [--force] [--balance]
      [--sec-type index] [--grace-years N]
"""
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()  # cudf.pandas hook BEFORE pandas first import

from _common.data_analysis import DataAnalysis  # noqa: E402
from _common.db_commons import (  # noqa: E402
    analyze_tables_async,
    get_existing_keys_async,
)
from _common.labels import SEC_TYPE_CODE  # noqa: E402

from analysis.signal_rules_audit.config import (  # noqa: E402
    BALANCE_TABLE,
    DEFAULT_SEC_TYPE,
    DESCRIPTION,
    GRACE_YEARS,
    OVERLAP_AUDIT_TABLE,
    SEC_TYPE_CHOICES,
    TYPE_AUDIT_TABLE,
)
from analysis.signal_rules_audit.periods import (  # noqa: E402
    PeriodGrid,
    period_bounds,
)
from analysis.signal_rules_audit.steps import (  # noqa: E402
    OverlapAuditStep,
    TypeSummaryStep,
    _purge_periods,
    fetch_signal_events,
    fetch_signal_years,
)


def _existing_periods(entries: set) -> set[int]:
    """get_existing_keys_async(["period"]) entries → plain year ints."""
    out: set[int] = set()
    for entry in entries:
        out.add(int(entry[0] if isinstance(entry, (tuple, list)) else entry))
    return out


class SignalRulesAuditAnalysis(DataAnalysis):
    """The signal rules audit (family census + pairwise overlap)."""

    title = "SIGNAL RULES AUDIT (family census + pairwise overlap)"
    description = DESCRIPTION
    component = "signal_rules_audit"

    def add_arguments(self, ap) -> None:
        ap.add_argument(
            "--sec-type", choices=list(SEC_TYPE_CHOICES),
            default=DEFAULT_SEC_TYPE,
            help="The audit's security scope. Default: index.",
        )
        self.add_force_arg(ap)
        ap.add_argument(
            "--balance", action="store_true",
            help="Also rebuild the buy/sell SIDE-BALANCE ladder "
                 "(analysis_signals.signal_side_balance: every series' "
                 "bar steps re-measured on the family engines' widened "
                 "grids — about 2-3 min per family at index scope). "
                 "Implied by --force.",
        )
        ap.add_argument(
            "--grace-years", type=int, default=GRACE_YEARS,
            help=f"The most recent N complete years (plus the trailing "
                 f"current year, always) recompute every run. "
                 f"Default: {GRACE_YEARS}.",
        )

    def header_fields(self) -> dict:
        return {
            "mode": (
                "FORCE (sec_type rows deleted, every event year rebuilt)"
                if self.args.force
                else "incremental (missing + trailing + grace years)"
            ),
            "sec_type": self.args.sec_type,
            "grace_years": self.args.grace_years,
            "side_balance": bool(self.args.balance or self.args.force),
        }

    async def run(self) -> None:
        conn = self.conn
        sec_code = int(SEC_TYPE_CODE[self.args.sec_type])

        if self.args.force:
            await self.delete_sec_type_rows(
                [TYPE_AUDIT_TABLE, OVERLAP_AUDIT_TABLE, BALANCE_TABLE],
                [sec_code])

        # SRC read (analysis_signals.history_signals — another pipeline's
        # output) — rides the lag-gated read conn
        event_years = await fetch_signal_years(self.read_conn, sec_code)
        if not event_years:
            print(f"[signal_rules_audit] no standalone trading events at "
                  f"sec_type={self.args.sec_type} — nothing to audit")
            return
        existing = _existing_periods(
            await get_existing_keys_async(conn, TYPE_AUDIT_TABLE, ["period"]))

        grid = PeriodGrid(
            event_years=frozenset(event_years),
            grace_years=self.args.grace_years,
            force=self.args.force,
        )
        targets = grid.targets(existing)
        # Years still materialized but no longer event-bearing (a
        # shrunken/rebuilt history) are stale — purge, never recompute.
        stale = sorted(existing - event_years)
        if targets or stale:
            await self._run_census(event_years, grid, targets, stale,
                                   sec_code)
        else:
            print("[signal_rules_audit] all periods up to date — nothing "
                  "to compute")
        if self.args.balance or self.args.force:
            # imported on demand — the sweep pulls the signal engines
            from analysis.signal_rules_audit.balance import SideBalanceStep
            await SideBalanceStep().run(conn, self.read_conn, sec_code,
                                        self.args.sec_type)
        await analyze_tables_async(conn, [TYPE_AUDIT_TABLE,
                                          OVERLAP_AUDIT_TABLE,
                                          BALANCE_TABLE])

    async def _run_census(self, event_years: set, grid: PeriodGrid,
                          targets: list[int], stale: list[int],
                          sec_code: int) -> None:
        """The census + overlap pass over the target year periods."""
        conn = self.conn
        if stale:
            print(f"[signal_rules_audit] purging {len(stale)} stale "
                  f"year(s) with no events: {stale}")
            for table in (TYPE_AUDIT_TABLE, OVERLAP_AUDIT_TABLE):
                await _purge_periods(conn, table, sec_code, stale)

        # SRC read (analysis_signals.history_signals) — rides the read conn
        events = await fetch_signal_events(self.read_conn, sec_code)
        print(
            f"[signal_rules_audit] sec_type={self.args.sec_type} "
            f"({sec_code}): {len(targets)} target year(s) of "
            f"{len(grid.all_years())} event-bearing; "
            f"{len(events):,} day observations"
        )

        for period in targets:
            period_start, period_end = period_bounds(period)
            for step in (TypeSummaryStep(), OverlapAuditStep()):
                await step.run(conn, events, sec_code, period,
                               period_start, period_end)


if __name__ == "__main__":
    SignalRulesAuditAnalysis().execute()
