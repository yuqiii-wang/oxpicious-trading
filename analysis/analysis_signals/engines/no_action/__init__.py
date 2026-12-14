"""The NO-ACTION tier (analysis.analysis_signals.engines.
no_action — 2026-11-18): per-family trigger-time INVALIDATION rules
plus the cross-family FATIGUE filter (config-gated, retired),
computed INDEPENDENTLY of the positive-confidence path.

Since the 2026-12-13 migration (user-directed "migrate them out to
as independent sub signal type rules ... follow the same set up
logic as a proper rule as typical buy/sell signals but it is for no
action with negative confidence score") the marks are STANDARD rows
emitted through the family's rule entry (sibling module entry.py,
registered in SIGNAL_FAMILY_ENTRIES): history_signals rows under
each rule's OWN signal_sub_type (the 7000+ block,
NO_ACTION_SUB_TYPE_CODE) at the fixed negative-bp confidence, plus
one signal_rules REGISTRATION row per (code-with-marks, rule) —
pooled trend 4 / regime 4, the declined action, is_valid FALSE (the
reject-row convention) — and the run's audit digest as the dated
history_signal_performance snapshot. The dedicated overlay table
(analysis_signals.no_action_signals, 2026-11-18..2026-12-13)
retired with the migration.

The registry maps family labels to their rule classes (dispatch,
never if/else); a family absent from the registry gets the FATIGUE
filter only. The caller is the entry's run() — the entry merges the
rows into run_family's shared writes + audits. The accompanying
audit digest re-measures each rule's marked vs kept populations on
the frame's forward blend (the conservatism contract's run-time
teeth — logged by run_family every run).
"""
from __future__ import annotations

import logging

from _common.df_utils import host_array, safe_columns
from _common.labels import NO_ACTION_SUB_TYPE_CODE, SIGNAL_TYPE_CODE

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.no_action.base import (
    NoActionCtx,
    NoActionRule,
    fired_day_key,
    fired_row_key,
    materialize,
    positive_fired_rows,
)
from analysis.analysis_signals.engines.no_action.boll_rules import (
    BollBandwalkSell,
    BollQuietSell,
    BollSqueezeBreakdown,
)
from analysis.analysis_signals.engines.no_action.crowd_rules import (
    CrowdLoneSell,
    CrowdLoneWashoutBuy,
    CrowdQuietSell,
    CrowdSqueezeBuy,
)
from analysis.analysis_signals.engines.no_action.fatigue import (
    FatigueFilter,
)
from analysis.analysis_signals.engines.no_action.macd_rules import (
    MacdChop,
    MacdPanicSell,
    MacdQuietSell,
    MacdTinyCross,
)
from analysis.analysis_signals.engines.no_action.ma_rules import (
    MaOrderlyBounceBuy,
    MaQuietSell,
    MaThinTurnoverBuy,
    MaWhipsaw,
)
from analysis.analysis_signals.engines.no_action.momentum_rules import (
    MomentumLoneBuy,
    MomentumLoneSell,
    MomentumSqueezeBuy,
)
from analysis.analysis_signals.engines.no_action.rf_rules import (
    RfFloorQuietBuy,
    RfSqueezeBreak,
)
from analysis.analysis_signals.engines.no_action.rebound_rules import (
    ReboundPeDeadzone,
    ReboundSqueezeBuy,
    ReboundVolLullBuy,
)
from analysis.analysis_signals.engines.no_action.rsi_rules import (
    RsiBandwalkSell,
    RsiChopSell,
    RsiLoneBuy,
    RsiQuietSell,
    RsiSqueezeBuy,
)

logger = logging.getLogger(__name__)

#: family label -> its invalidation rule classes (the FATIGUE
#: filter joins every standalone family implicitly — cross-family).
#: Shipped + retired alike live here: the registry is the vocabulary,
#: config NO_ACTION_ACTIVE_RULES decides what fires.
NO_ACTION_RULES: dict[str, list[type[NoActionRule]]] = {
    "mov_rsi": [RsiBandwalkSell, RsiSqueezeBuy, RsiQuietSell, RsiChopSell,
                RsiLoneBuy],
    "bollinger": [BollSqueezeBreakdown, BollBandwalkSell, BollQuietSell],
    "ma_cross": [MaWhipsaw, MaQuietSell, MaOrderlyBounceBuy,
                 MaThinTurnoverBuy],
    "rebound": [ReboundPeDeadzone, ReboundSqueezeBuy, ReboundVolLullBuy],
    "macd": [MacdChop, MacdTinyCross, MacdQuietSell, MacdPanicSell],
    "momentum": [MomentumSqueezeBuy, MomentumLoneBuy, MomentumLoneSell],
    "rf_break": [RfSqueezeBreak, RfFloorQuietBuy],
    "crowdedness": [CrowdSqueezeBuy, CrowdLoneSell, CrowdLoneWashoutBuy,
                    CrowdQuietSell],
}


def family_rules(label: str) -> list[NoActionRule]:
    """The family's ACTIVE rule instances — the registry filtered by
    the calibration verdict (config NO_ACTION_ACTIVE_RULES: a rule
    ships only with measured separation + rarity; the retired ones
    stay implemented for the vocabulary) + the fatigue filter when
    its own gate is on. Empty when the tier is disabled."""
    if not cfg.NO_ACTION_ENABLED:
        return []
    active = set(cfg.NO_ACTION_ACTIVE_RULES)
    rules: list[NoActionRule] = [cls() for cls
                                 in NO_ACTION_RULES.get(label, [])
                                 if cls.REASON in active]
    if cfg.NO_ACTION_FATIGUE_ENABLED:
        rules.append(FatigueFilter())
    return rules


def evaluate_family(label: str, frame, history_rows: list[dict],
                    as_of=None, rule_entry: str | None = None,
                    ) -> tuple[list[dict], list[dict], dict]:
    """The per-family no-action evaluation — frame + fired rows in,
    STANDARD rows + audit digest out (the entry owns the merge into
    run_family's writes).

    Returns ``(rules_rows, history_rows, audit_digest)``: the
    history rows are the marks (each under its rule's OWN sub type,
    negative confidence); the rules rows are the per-(code-with-marks,
    rule) REGISTRATION cells beside the family's positive cells. The
    digest maps each rule's reason to the marked-vs-kept
    forward-blend contrast (the fixed blend, sign-aligned by the
    declined action — the same measurement contract the families use;
    blend-unrealized newest rows are skipped)."""
    rules = family_rules(label)
    if not rules:
        return [], [], {}
    fired = positive_fired_rows(history_rows)
    if not fired or frame is None or frame.empty:
        return [], [], {}
    ctx = NoActionCtx(frame)
    for r in fired:
        ctx.add_fired(r["code"], r["date"], r["action"])
    ctx.n_codes = len({r["code"] for r in fired})
    out_rules: list[dict] = []
    out_history: list[dict] = []
    try:
        for rule in rules:
            rule.attach(frame, ctx)
        cols = [c for rule in rules for c in rule.CONTEXT_COLS]
        arrays = {c: host_array(frame[c]) for c in cols}
        # the marks keyed by the fired ROW identity (the digest's
        # cohorts) + the per-(reason, code) meta the registration
        # rows need (the marked action + sec_type code)
        marked: dict[str, set[tuple]] = {}
        meta: dict[tuple[str, str], tuple[int, int]] = {}
        # ONE mark per (rule, code, DAY): the history PK is
        # (code, sec_type, signal_type, sub_type, date, time, tier)
        # and the mark carries the RULE'S sub type — two fired twins
        # of the same family+action on one day (rsi10_1pct + rsi6_1pct
        # together) both match e.g. rsi_lone_buy and would collide
        # (the old overlay table distinguished them by the TWIN's sub
        # type, a PK member it carried and history_signals does not).
        # The mark is DAY-level advice — the first matching fired row
        # (deterministic run_cells emission order) restates itself;
        # the digest below keeps counting the full matched population.
        seen_day: set[tuple[str, str, int]] = set()
        for r in fired:
            i = ctx.pos_index.get(fired_day_key(r["code"], r["date"]))
            if i is None:
                # a fired row outside the prepared frame (a sourced
                # tier leftover) — never mark what we cannot see
                continue
            ctxv = {c: arrays[c][i] for c in cols}
            day_us = fired_day_key(r["code"], r["date"])[1]
            for rule in rules:
                if rule.matches(r, ctxv):
                    marked.setdefault(rule.REASON, set()).add(
                        fired_row_key(r))
                    meta.setdefault((rule.REASON, r["code"]),
                                    (r["action"], r["sec_type"]))
                    dk = (rule.REASON, r["code"], day_us)
                    if dk not in seen_day:
                        seen_day.add(dk)
                        out_history.append(materialize(r, rule))
        digest = _audit_digest(frame, fired, marked, ctx, rules)
        out_rules = _rule_rows(rules, marked, meta, digest, as_of,
                               rule_entry)
        return out_rules, out_history, digest
    finally:
        # every helper column this tier added starts with _na_ —
        # leave the caller's frame exactly as it arrived (the
        # isolation contract extends to the in-memory frame)
        added = [c for c in safe_columns(frame) if c.startswith("_na_")]
        if added:
            frame.drop(columns=added, inplace=True, errors="ignore")


def _rule_rows(rules: list[NoActionRule],
               marked: dict[str, set[tuple]],
               meta: dict[tuple[str, str], tuple[int, int]],
               digest: dict, as_of, rule_entry: str | None,
               ) -> list[dict]:
    """The REGISTRATION cells — one signal_rules row per
    (code-with-marks, active rule), the standard cell shape with the
    no-action verdict: pooled trend 4 / regime 4 (the rules are
    FAMILY-CONSTANT conditions — a study bar per family, not a
    per-cell adaptive measurement, so the pooled axes are the honest
    identity — the sparse-families precedent), the DECLINED action,
    is_valid FALSE (a reject-row convention: the negative confidence
    carries the verdict), the constant condition on rule_params (the
    audit's bar_def.kind contract included) and the run's digest
    entry as the measured snapshot (the rule-level evidence: the
    marked cohort's own forward blend)."""
    if not marked or as_of is None:
        return []
    d = digest or {}
    rows: list[dict] = []
    for rule in rules:
        if rule.REASON not in marked:
            continue
        m = d.get(rule.REASON, {})
        sub_code = NO_ACTION_SUB_TYPE_CODE[rule.REASON]
        params = rule.params()
        params["no_action"] = True
        params["confidence_bp"] = rule.confidence_bp()
        params["bar_def"] = {"kind": "no_action",
                             **params.get("condition", {})}
        for (reason, code), (action, sec_code) in sorted(meta.items()):
            if reason != rule.REASON:
                continue
            rows.append({
                "code": code,
                "sec_type": sec_code,
                "signal_type": SIGNAL_TYPE_CODE[rule.FAMILY],
                "signal_sub_type": sub_code,
                "trend": 4, "regime_state": 4,
                "action": action,
                "is_valid": False,
                "is_in_portfolio": False,
                "rule_entry": rule_entry or "NoActionEntry",
                "rule_params": params,
                "_performance": {
                    "date": as_of,
                    "n_episodes": m.get("marked_n", 0),
                    "dir_ave_pct": m.get("marked_dir_ave_pct"),
                    "dir_std_pct": None,
                    "t_stat": None,
                    "hit_rate": None,
                },
            })
    return rows


def _audit_digest(frame, fired: list[dict],
                  marked: dict[str, set[tuple]], ctx: NoActionCtx,
                  rules: list[NoActionRule]) -> dict:
    """Each active rule's marked-vs-kept forward-blend contrast —
    the run-time separation check (a rule whose marked population
    stops measuring worse than its kept one is retired at the next
    calibration pass; the measurement decides, not taste). ``marked``
    keys each rule's own rows by the fired row's identity (several
    rows share a fired day); the kept cohort is the fired
    rows inside the rule's declared scope (its declined action, its
    sub types when it names them) that it did not mark — the
    families' same-side contract (a sell's forward blend is negated),
    on the population the rule was measured on."""
    if "_blend" not in set(safe_columns(frame)):
        return {}
    blend = host_array(frame["_blend"])
    scope = [(rule.REASON, set(rule.action_codes()), rule.sub_type_codes())
             for rule in rules if rule.REASON in marked]
    acc = {reason: {"m": 0.0, "mn": 0, "k": 0.0, "kn": 0}
           for reason in marked}
    for r in fired:
        i = ctx.pos_index.get(fired_day_key(r["code"], r["date"]))
        if i is None:
            continue
        b = blend[i]
        if b is None or b != b:  # NaN — the 20d future not realized
            continue
        # sign-aligned by the FIRED row's own action (the families'
        # measurement contract: a sell's forward blend is negated)
        val = b * (1.0 if r["action"] == 0 else -1.0)
        key = fired_row_key(r)
        for reason, own, subs in scope:
            if r["action"] not in own or (
                    subs is not None and r["signal_sub_type"] not in subs):
                continue  # outside the rule's reference population
            v = acc[reason]
            if key in marked[reason]:
                v["m"] += val
                v["mn"] += 1
            else:
                v["k"] += val
                v["kn"] += 1
    return {
        reason: {
            "marked_n": v["mn"],
            "marked_dir_ave_pct": round(v["m"] / v["mn"] * 100.0, 3)
            if v["mn"] else None,
            "kept_n": v["kn"],
            "kept_dir_ave_pct": round(v["k"] / v["kn"] * 100.0, 3)
            if v["kn"] else None,
        }
        for reason, v in acc.items()
    }


__all__ = ["NO_ACTION_RULES", "evaluate_family", "family_rules"]
