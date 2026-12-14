"""The CUSTOM rules tier's rule rows (analysis.analysis_signals.custom
rules, 2026-12-10; CELL MIGRATION 2026-12-11 — user-directed, aligned
to the Short-Term Movs rules panel, then the same day "in simple, no
trend, just all"): the analysis_signals.custom_rules population — one
rule row per (code, sec_type, signal_sub_type, action) per RULE (the
tier's rule classes, engines.py's CustomRule contract) with BOTH
context axes stamped the CONSTANT POOLED 4 'all' (trend + regime; the
sparse-population convention — the retired options families' shape:
the fixed definition measures ONE population per side, nothing varies
by trend or regime). The row carries the CONSTANT rule definition +
the pooled measured evidence in rule_params (JSONB), the signal_rules
grammar (rule_entry + a JSON document) at the lean tier's scope.
Written and rewritten every run (current-state, like signal_rules);
the evidence is INFORMATIONAL and so is is_valid — the signal tier's
side bar (GATE_DIR_AVE_MIN) restated for the three gap rules, the
rule's OWN premise for the no_jump rule (``CustomRule.row_params`` —
the rule class owns its reading, never a branch here), NEVER a gate
(nothing stops firing). The fires' own trend rides the events only.
"""
from __future__ import annotations

import pandas as pd

from . import config as cfg
from .engine import CustomRule


class CustomRulesStep:
    """Builds the custom_rules rows for one run scope: every in-scope
    code x both actions x EVERY rule (the tier's CustomRule classes —
    a new rule joins by being added to the run's rules list), BOTH
    context axes stamped the constant pooled 4, the constant definition
    + the pooled evidence digest + the informational validity
    reading. An n=0 evidence is an honest absence — the row still
    ships (the rule is in force for the security whether or not it has
    fired)."""

    def __init__(self, rules: list[CustomRule]) -> None:
        self.rules = rules

    def build(
        self,
        codes: list[str],
        sec_type_code: int,
        evidence_by_rule: dict[int, dict[tuple[str, int], object]],
    ) -> pd.DataFrame:
        """The rules frame in RULES_OUT_COLUMNS (real host frame — the
        write boundary's input). One row per (code, rule, DECLARED
        side) — the rule's ``sides`` (both actions by default; the
        sell-only rule's buy side never ships a row);
        ``evidence_by_rule`` keys each rule's pooled digest by its sub
        type code. The row's rule_params carry the side's CONFIDENCE
        ladder beside the definition (the 2026-12-13 MFE20 basis —
        each tier's measured MFE20 + its signed blend-edge record); the
        payload and its validity reading are the RULE's own
        (``row_params`` — a rule's reading lives on its class)."""
        rows: list[dict] = []
        for rule in self.rules:
            rule_evidence = evidence_by_rule.get(rule.sub_type_code, {})
            for code in codes:
                for action_code in rule.sides:
                    ev = rule_evidence.get((code, action_code),
                                           rule.empty_evidence())
                    params, passed = rule.row_params(ev, action_code)
                    rows.append({
                        "code": code,
                        "sec_type": int(sec_type_code),
                        "signal_type": cfg.SIGNAL_TYPE_CUSTOM,
                        "signal_sub_type": int(rule.sub_type_code),
                        "trend": int(cfg.TREND_POOLED),
                        "regime_state": int(cfg.REGIME_POOLED),
                        "action": int(action_code),
                        "is_valid": bool(passed),
                        "rule_entry": rule.rule_entry,
                        "rule_params": params.to_json(),
                    })
        real_pd = getattr(pd, "_fsproxy_slow", pd)
        frame = real_pd.DataFrame(rows, columns=cfg.RULES_OUT_COLUMNS)
        return frame
