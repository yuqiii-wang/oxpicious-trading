"""The monthly premium-curve review pass's tracking state — the rules
FINGERPRINT the gate diffs and the ``analysis_signals.valuation_rule_state``
store it diffs against.

THE PROBLEM THIS SOLVES: every mirror of a rule definition is rewritten
by the NIGHTLY ``analysis.analysis_signals.valuation`` run (the general rule rows'
``rules`` JSONB; the run rows' ``rule_params``), so a mirror always
carries the CURRENT definition and cannot tell whether the definition
CHANGED since the last monthly review. The store here is written ONLY
by the monthly gate, after a successful child run — its rows are the
"as of the last monthly pass" image. The gate diffs the current
definition against it: changed (or no baseline yet) → the child goes
out with ``--force`` (that type's valuation scope purged and rebuilt —
the curve values AND the dated forecast runs re-measured from them);
unchanged → the plain incremental run.

THE FINGERPRINT mirrors ``strategy._common.incremental.
config_fingerprint`` (the trained-config provenance hash, 2026-11-28):
canonical JSON (sorted keys, no whitespace) → sha256 hex. It is built
over the rule DOCUMENT (the analysis_signals.valuation_rules ``rules`` shape —
curve / reading / evaluation) plus the SUBSTRATE CONSTANTS the curve is
computed from (the premium benchmark legs, the trailing-rank windows,
``config.RULES_VERSION``) — a change to the computation that the
document does not carry must bump ``RULES_VERSION`` to be seen.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping, Sequence

from pydantic import BaseModel

from _common.labels import VALUATION_TYPE_CODE
from _common.sql_views import render_sql_view
from _common.sql_writes import load_sql_write

from analysis.analysis_signals.valuation import config
from analysis.analysis_signals.valuation.rules import rule_of

_SELECT = "analysis/analysis_signals/valuation_monthly/state/stored_fingerprints"
_UPSERT = "analysis/analysis_signals/valuation_monthly/state/upsert_fingerprints"


def _canonical_json(obj: Any) -> str:
    """Stable text of a JSON value (sorted keys, no whitespace) — the
    strategy runner's config-fingerprint construction."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


# The SUBSTRATE CONSTANTS each tracked type's curve is computed from,
# beside its rule document (the premium legs are IMPORTED config —
# single sources of truth; a type without an entry fingerprints its
# document alone). Anything else that changes a type's computation — a
# step's formula, a fetch shape — rides ``config.RULES_VERSION``.
_SUBSTRATE_BY_TYPE: dict[str, dict[str, Any]] = {
    # the equity scopes' premium: earnings yield (100/PE) − the 10Y CGB
    # yield, ranked on the equity window
    "equity_bond_premium": {
        "risk_free_leg": config.ERP_TREASURY_COL,
        "equity_benchmark_code": config.ERP_EQUITY_BENCHMARK_CODE,
        "window": config.PE_WINDOW,
        "min_obs": config.PE_MIN_OBS,
    },
    # the debt scope's reverse premium: the raw yield − the SSE
    # Composite's earnings yield, ranked on the debt window
    "bond_equity_premium": {
        "equity_benchmark_code": config.ERP_EQUITY_BENCHMARK_CODE,
        "window": config.DEBT_WINDOW,
        "min_obs": config.DEBT_MIN_OBS,
    },
}


class RunDecision(BaseModel):
    """The gate's verdict — the child's run mode plus the why (logged
    into the step's job log so the monthly pass is auditable)."""

    force: bool
    reason: str


class RuleDefinitionFingerprints:
    """The CURRENT fingerprint of each tracked type's rule definition —
    what the run would build under, computed in-process from the rule
    documents and the config constants."""

    @classmethod
    def of(cls, type_labels: Sequence[str]) -> dict[str, str]:
        out: dict[str, str] = {}
        for label in type_labels:
            payload: dict[str, Any] = {
                "rule_version": config.RULES_VERSION,
                "rule": rule_of(label).model_dump(mode="json"),
                "substrate": _SUBSTRATE_BY_TYPE.get(label, {}),
            }
            out[label] = hashlib.sha256(
                _canonical_json(payload).encode("utf-8")).hexdigest()
        return out


class RuleStateStore:
    """Read/write of ``analysis_signals.valuation_rule_state`` — the gate's own
    snapshot of the fingerprints the last successful monthly pass ran
    under. Addressed by the tracked types' label codes (the SMALLINT
    ``valuation_type`` domain); never written by the nightly run."""

    def __init__(self, conn) -> None:
        self._conn = conn

    async def stored_fingerprints(
            self, type_labels: Sequence[str]) -> dict[str, str]:
        """The stored fingerprint per requested type; a type with no row
        (no baseline yet) is absent from the result."""
        codes = [VALUATION_TYPE_CODE[label] for label in type_labels]
        rendered = render_sql_view(_SELECT, valuation_types=codes)
        rows = await self._conn.fetch(rendered.sql, *rendered.params)
        by_code: Mapping[int, str] = {
            r["valuation_type"]: r["rules_fingerprint"] for r in rows}
        return {label: by_code[VALUATION_TYPE_CODE[label]]
                for label in type_labels
                if VALUATION_TYPE_CODE[label] in by_code}

    async def save(self, fingerprints: Mapping[str, str]) -> None:
        """Upsert the tracked types' fingerprints (the post-run
        capture; executemany over the tracked types)."""
        text = load_sql_write(_UPSERT)
        await self._conn.executemany(text, [
            (VALUATION_TYPE_CODE[label], fingerprint)
            for label, fingerprint in fingerprints.items()])


class RulesReviewGate:
    """Force-vs-incremental from the tracked rules fingerprints.

    Holds the (conn, type_labels) the review is made against;
    :meth:`decide` diffs each tracked type's CURRENT rule fingerprint
    against the one the last successful monthly pass stored and upgrades
    the run to ``--force`` when any type has no baseline or a differing
    one (the reason names the types — the monthly pass's audit line)."""

    def __init__(self, conn, type_labels: Sequence[str]) -> None:
        self._conn = conn
        self._types = list(type_labels)

    async def decide(self) -> RunDecision:
        store = RuleStateStore(self._conn)
        current = RuleDefinitionFingerprints.of(self._types)
        stored = await store.stored_fingerprints(self._types)
        missing = [t for t in self._types if t not in stored]
        if missing:
            return RunDecision(force=True, reason=(
                f"no tracked baseline for {', '.join(missing)} — "
                "establishing one under the current rules (full --force "
                "rebuild)"))
        changed = [t for t in self._types if stored[t] != current[t]]
        if changed:
            return RunDecision(force=True, reason=(
                f"rule definition adjusted since the last monthly pass "
                f"for {', '.join(changed)} — history performance rerun "
                "(full --force rebuild)"))
        return RunDecision(force=False, reason=(
            f"rule definitions unchanged since the last monthly pass "
            f"({', '.join(self._types)}) — incremental run"))
