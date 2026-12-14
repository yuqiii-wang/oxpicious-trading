"""The NO-ACTION tier's rule ENTRIES (analysis.analysis_signals.
engines.no_action.entry — 2026-12-13 migration, user-directed: "migrate
them out to as independent sub signal type rules rather than existing
merged with typical buy/sell signals; must follow the same set up logic
as a proper rule as typical buy/sell signals but it is for no action
with negative confidence score").

The migration's shape: every active invalidation rule (the registry in
this package's __init__, gated by config NO_ACTION_ACTIVE_RULES) is now
an INDEPENDENT signal_sub_type of its own family (the 7000+ label block,
NO_ACTION_SUB_TYPE_CODE) and emits through the STANDARD rule machinery —
signal_rules rows (pooled trend 4 / regime 4, the declined action,
is_valid FALSE, the constant condition on rule_params) + history_signals
rows (the fired twin's identity restated under the rule's OWN sub type,
the fixed negative-bp confidence of config NO_ACTION_CONF_BP) + the
dated history_signal_performance snapshot (the in-run audit digest) —
the exact lifecycle of a positive rule cell, with the verdict negated.
The dedicated overlay table (analysis_signals.no_action_signals,
2026-11-18..2026-12-13) retires with the migration.

What stays from the overlay era: the measured CONDITIONS (the rule
classes + their attach/masks — the 2026-11-27/28 noise study's bars are
untouched), the OVERLAY-ONLY semantics (a mark exists only on a day the
family's own positive tier fired — the rules match FIRED rows; the twin
check is audit_no_action_rows), and the fixed negative confidence per
reason (the marker is the product, the magnitude a severity hint).

Fired-aware protocol: run_family passes the accumulated positive fired
rows to entries declaring FIRED_AWARE (the no-action entries run LAST —
registry order — so every family trigger fired this run is in hand).
The entry is otherwise a plain RuleEntry: the wipe/purge scopes are the
family's own (the standard scopes cover the new rows — they ride the
family's signal_type at the FALSE tier), finalize_boost is the inert
default, and the rows merge into run_family's shared writes + audits.
"""
from __future__ import annotations

import pandas as pd

from analysis.analysis_signals.engines.no_action import evaluate_family
from analysis.analysis_signals.engines.rule_base import RuleEntry


class NoActionEntryBase(RuleEntry):
    """One family's no-action sub types as ONE rule entry — the
    negatives' runner beside the family's positive entries.

    Pooled both axes (the sparse-family precedent: the rules are
    FAMILY-CONSTANT conditions — a 2026-11-27 study bar per family, not
    a per-cell adaptive measurement — so trend 4 / regime 4 is the
    honest cell identity), non-portfolio, no trend-days write of its
    own, no boost. ``fetch_frame`` is never called: the entry rides the
    family's shared prepared frame (run_family prepares it on entry0 —
    the first, positive, entry)."""

    #: run_family hands the accumulated positive fired rows to entries
    #: declaring this (the no-action entries run LAST — registry order)
    FIRED_AWARE = True
    USES_TREND_SPLIT = False
    REGIME_FREE = True
    WRITES_TREND_DAYS = False
    #: the in-run audit digest (marked-vs-kept per reason) of the LAST
    #: run() — run_family's conservatism log reads it after the loop
    audit_digest: dict | None = None

    async def fetch_frame(self) -> pd.DataFrame:
        # never called (see the class docstring) — the ABC hook exists
        # for entry0, and the no-action entries are never first
        return pd.DataFrame()

    def run(self, frame: pd.DataFrame,
            fired_rows: list[dict] | None = None,
            ) -> tuple[list[dict], list[dict]]:
        """Evaluate the family's active invalidation rules over the
        prepared frame + the run's fired rows; return STANDARD rows —
        (signal_rules rows, history_signals rows) — merged into the
        family's shared writes. The fired rows are the OVERLAY BASIS
        (positive_fired_rows filters again inside evaluate_family)."""
        if fired_rows is None or frame is None or frame.empty:
            self.audit_digest = {}
            return [], []
        rules_rows, history_rows, self.audit_digest = evaluate_family(
            self.FAMILY, frame, fired_rows,
            as_of=self._performance_as_of(frame),
            rule_entry=self.entry_name,
        )
        return rules_rows, history_rows


# one entry per standalone family that carries no-action rules (the
# registry below is the dispatch — a family absent here has no marks;
# the portfolio tier is out of scope as it always was)
class RsiNoActionEntry(NoActionEntryBase):
    FAMILY = "mov_rsi"
    PACKAGE = "no_action"


class BollNoActionEntry(NoActionEntryBase):
    FAMILY = "bollinger"
    PACKAGE = "no_action"


class MaNoActionEntry(NoActionEntryBase):
    FAMILY = "ma_cross"
    PACKAGE = "no_action"


class MomentumNoActionEntry(NoActionEntryBase):
    FAMILY = "momentum"
    PACKAGE = "no_action"


class RfNoActionEntry(NoActionEntryBase):
    FAMILY = "rf_break"
    PACKAGE = "no_action"


class ReboundNoActionEntry(NoActionEntryBase):
    FAMILY = "rebound"
    PACKAGE = "no_action"


class MacdNoActionEntry(NoActionEntryBase):
    FAMILY = "macd"
    PACKAGE = "no_action"


class CrowdNoActionEntry(NoActionEntryBase):
    FAMILY = "crowdedness"
    PACKAGE = "no_action"


#: family label -> the no-action entry class appended to its
#: SIGNAL_FAMILY_ENTRIES list (registry order = pipeline order: the
#: negatives run after every positive entry of the family)
NO_ACTION_ENTRIES: dict[str, type[NoActionEntryBase]] = {
    "mov_rsi": RsiNoActionEntry,
    "bollinger": BollNoActionEntry,
    "ma_cross": MaNoActionEntry,
    "momentum": MomentumNoActionEntry,
    "rf_break": RfNoActionEntry,
    "rebound": ReboundNoActionEntry,
    "macd": MacdNoActionEntry,
    "crowdedness": CrowdNoActionEntry,
}

__all__ = ["NO_ACTION_ENTRIES", "NoActionEntryBase",
           "RsiNoActionEntry", "BollNoActionEntry", "MaNoActionEntry",
           "MomentumNoActionEntry", "RfNoActionEntry",
           "ReboundNoActionEntry", "MacdNoActionEntry",
           "CrowdNoActionEntry"]
