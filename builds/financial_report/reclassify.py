"""Holder-type re-derivation for builds.financial_report.

Every stored holder type is DERIVED data: the verdict of the JSON rule
``database/sec_statics/holder_type_rules.json``
(:class:`database.sec_statics.holder_type_rules_store.HolderTypeRuleSet`)
over the holder's name and its observed 股东性质 values.
:class:`HolderReclassifier` re-runs that derivation and mirrors it onto the
position rows, for one of two scopes:

  * the WHOLE registry — ``python -m builds.financial_report --reclassify``
    (through the builder area server's jobs API), after the rule file
    changed;
  * the holders an incremental run just wrote — the build's closing type
    pass. The rule takes a holder's WHOLE nature set (the 国有法人 flag may
    sit on one position row while the others print none), which only the
    stored position rows know, so the resolve-time verdict alone would let
    one holder's position rows disagree.

Only registry rows whose verdict changed are rewritten; the position
mirror rewrites exactly the rows that differ from their registry row.
"""
from __future__ import annotations

from collections import Counter
from typing import Dict, Iterable, List, Optional

from pydantic import BaseModel, ConfigDict, Field

from _common.labels import SEC_OWNER_SUB_TYPE_LABEL, SEC_OWNER_TYPE_LABEL
from builds.financial_report.upsert import HolderUpsert
from database.sec_statics.holder_type_rules_store import (
    HolderTypeRuleSet, HolderTypeVerdict,
)

import logging
logger = logging.getLogger(__name__)


class HolderRecord(BaseModel):
    """One stats.sec_holders row + the holder's observed natures (the
    holder_natures view's row contract)."""

    model_config = ConfigDict(frozen=True)

    holder_id: str
    name: str
    type: Optional[int] = None
    sub_type: Optional[int] = None
    aliases: List[str] = Field(default_factory=list)
    natures: List[Optional[str]] = Field(default_factory=list)


class ReclassifyReport(BaseModel):
    """What one type pass did."""

    scope: str
    n_holders: int = 0
    n_changed: int = 0
    n_positions_mirrored: int = 0
    # "old -> new" label pair → holders that moved (changed rows only)
    transitions: Dict[str, int] = Field(default_factory=dict)
    # new type label → holders in scope
    by_type: Dict[str, int] = Field(default_factory=dict)


def _transition_label(rec: HolderRecord, verdict: HolderTypeVerdict) -> str:
    """"old -> new" for one changed holder — the type pair, or the
    sub_type pair when only the state-owned refinement moved."""
    old_type = SEC_OWNER_TYPE_LABEL[rec.type] if rec.type is not None else "null"
    if rec.type != verdict.type_code:
        return f"{old_type} -> {verdict.type}"
    old_sub = (
        SEC_OWNER_SUB_TYPE_LABEL[rec.sub_type] if rec.sub_type is not None else "-")
    new_sub = verdict.sub_type or "-"
    return f"{verdict.type}: {old_sub} -> {new_sub} (sub_type only)"


class HolderReclassifier:
    """Re-derive the holder types of one scope and mirror them onto the
    position rows (one asyncpg connection, through :class:`HolderUpsert`)."""

    def __init__(self, conn, rule_set: HolderTypeRuleSet) -> None:
        self.conn = conn
        self.rule_set = rule_set

    async def run(self, holder_ids: Optional[Iterable[str]] = None) -> ReclassifyReport:
        """Re-derive every holder (``holder_ids`` None) or the named ones."""
        upsert = HolderUpsert(self.conn)
        scope = "all holders" if holder_ids is None else "the run's holders"
        records = [
            HolderRecord.model_validate(dict(row))
            for row in await upsert.load_holder_records(holder_ids)
        ]
        changed_rows: List[Dict[str, object]] = []
        transitions: Counter = Counter()
        by_type: Counter = Counter()
        for rec in records:
            verdict = self.rule_set.classify(rec.holder_id, rec.natures)
            by_type[verdict.type] += 1
            if (rec.type, rec.sub_type) == (verdict.type_code, verdict.sub_type_code):
                continue
            transitions[_transition_label(rec, verdict)] += 1
            changed_rows.append({
                "holder_id": rec.holder_id,
                "name": rec.name,
                "type": verdict.type_code,
                "sub_type": verdict.sub_type_code,
                "aliases": rec.aliases,
            })
        if changed_rows:
            await upsert.retype_holders(changed_rows)
        mirrored = await upsert.mirror_position_types([r.holder_id for r in records])
        report = ReclassifyReport(
            scope=scope,
            n_holders=len(records),
            n_changed=len(changed_rows),
            n_positions_mirrored=mirrored,
            transitions={
                key: transitions[key]
                for key in sorted(transitions, key=lambda k: (-transitions[k], k))
            },
            by_type={
                key: by_type[key]
                for key in sorted(by_type, key=lambda k: (-by_type[k], k))
            },
        )
        logger.info(
            "[type pass] %s: %d holders, %d re-typed, %d position rows "
            "mirrored", report.scope, report.n_holders, report.n_changed,
            report.n_positions_mirrored)
        for pair, count in report.transitions.items():
            logger.info("    %5d  %s", count, pair)
        logger.info("    by type: " + ", ".join(
            f"{label}={count}" for label, count in report.by_type.items()))
        return report
