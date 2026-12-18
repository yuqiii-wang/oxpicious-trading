"""analysis.signal_rules_audit — configuration constants."""
from __future__ import annotations

from pydantic import BaseModel, Field

TYPE_AUDIT_TABLE = "analysis_signals.signal_type_audit"
OVERLAP_AUDIT_TABLE = "analysis_signals.signal_overlap_audit"
BALANCE_TABLE = "analysis_signals.signal_side_balance"
COMPOUNDING_AUDIT_TABLE = "analysis_signals.signal_compounding_audit"
COMPOUNDING_PAIRS_AUDIT_TABLE = "analysis_signals.signal_compounding_pairs_audit"
VALUATION_AUDIT_TABLE = "analysis_signals.valuation_audit"
RISK_AUDIT_TABLE = "analysis_signals.risk_audit"

# Every table the run owns (the --force scope delete + the post-run
# ANALYZE): the three year-grain audits, the two current-state
# compounding tables and the two continuous per-year audits.
ALL_AUDIT_TABLES = (
    TYPE_AUDIT_TABLE,
    OVERLAP_AUDIT_TABLE,
    BALANCE_TABLE,
    COMPOUNDING_AUDIT_TABLE,
    COMPOUNDING_PAIRS_AUDIT_TABLE,
    VALUATION_AUDIT_TABLE,
    RISK_AUDIT_TABLE,
)

ANALYSIS_NAME = "signal_rules_audit"

DESCRIPTION = (
    "Signal rules audit over ALL the signal rules' history: per YEAR "
    "per family — trigger-day counts, buy/sell split, code/day spread "
    "and the share of the period's signal universe (signal_type_audit); "
    "per YEAR per ORDERED family pair — the overlap (of A's trigger "
    "days, the fraction B also fired on), the chance expectation, the "
    "lift, Jaccard and the same/opposite-action splits "
    "(signal_overlap_audit); per family the COMPOUNDING axis's "
    "current-state census — co-fire twins beside their plain bearers, "
    "the twins' latest snapshots and the pair-rule aggregates "
    "(signal_compounding_audit + signal_compounding_pairs_audit); per "
    "YEAR the CONTINUOUS valuation / risk rules' month-end forecast "
    "runs audited for side balance and side separation (valuation_audit "
    "+ risk_audit); with --balance the buy/sell side-balance LADDER per "
    "series and bar step — cells, gate pass rate, fires, the "
    "in-sample / ungated / walk-forward edges, the even bar and the "
    "stance comparison (signal_side_balance). The census/overlap "
    "population is history_signals' standalone trading tier UNION the "
    "custom tier's positive fires (2026-12-16, user-directed: the audit "
    "covers all the signal rules). Read by the Analysis → Signals → "
    "Signal Rules Audit page."
)

# Population contract (standalone trading signals only) lives in the
# signal_events / signal_years view files + the DDL banners — never a
# Python-side copy of the WHERE clause.

# Incremental recompute slack: the most recent N COMPLETE years (plus
# the trailing current year, always) recompute every run — late writes
# to history_signals (a --force'ed rebuild, a new family graduating)
# correct the just-closed years. Past years outside the grace compute
# once. --force recomputes every event-bearing year.
GRACE_YEARS = 1

# The audit's default security scope (the study scope: index).
DEFAULT_SEC_TYPE = "index"

SEC_TYPE_CHOICES = ("index", "etf", "stock")


# ---------------------------------------------------------------------------
# The side-balance sweep (python -m analysis.signal_rules_audit --balance)
# ---------------------------------------------------------------------------
# The WALK-FORWARD evaluation window: the last N calendar years of the
# family frame evaluate the cells selected on everything before them
# (relative to the frame's as-of year, so the out-of-sample read keeps
# its shape as history grows — 3 years = 2024..2026 on a 2026 frame).
WALK_FORWARD_EVAL_YEARS = 3


class BalanceSpec(BaseModel):
    """One swept family: the engine entry that builds the candidates
    (analysis.analysis_signals.engines.signal_families.<module>.<cls>),
    the config grid constant it reads its bar steps from, the
    production (shipped) grid, the WIDENED audit grid (a superset — the
    extension steps are audit-only vocabulary) and the direction in
    which a LOOSER bar moves the step value: 'up' = a larger tail
    percent (the nested quantile tails), 'down' = a smaller k (the
    fixed sigma bands)."""

    family: str
    entry_module: str
    entry_class: str
    grid_attr: str
    # int | float, NEVER coerced: the engines format their sub type names
    # off the grid's own literals ("rsi14_1pct" — a float 1.0 would name
    # it "rsi14_1.0pct" and lose the registered code)
    shipped: tuple[int | float, ...]
    extended: tuple[int | float, ...]
    loosen: str = Field(pattern="^(up|down)$")


_ENG = "analysis.analysis_signals.engines.signal_families."
_TAIL_EXT = (1, 2, 3, 5, 10, 15, 20)

# The NESTED-CARVE families only (a deep breach counts once, at its
# deepest claim — so the ladder's cumulative view is a plain prefix
# sum). The at-least candidate families (vwap20_stretch) and the
# single-candidate sides (the crosses — macd / vwap / cmf / ad; their
# only lever is the evidence GATE) are not laddered here; the family
# table still shows their buy/sell split off the stored events.
BALANCE_SPECS: dict[str, BalanceSpec] = {
    "mov_rsi": BalanceSpec(
        family="mov_rsi", entry_module=_ENG + "mov_rsi.engine",
        entry_class="RsiTailEntry", grid_attr="RSI_TAIL_PCTS",
        shipped=(1, 2, 3), extended=_TAIL_EXT, loosen="up"),
    "bollinger": BalanceSpec(
        family="bollinger", entry_module=_ENG + "boll_std.engine",
        entry_class="BollBandEntry", grid_attr="BOLL_KS",
        shipped=(2.0, 2.5, 3.0),
        extended=(1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0), loosen="down"),
    "momentum": BalanceSpec(
        family="momentum", entry_module=_ENG + "momentum.engine",
        entry_class="MomentumTailEntry", grid_attr="MOMENTUM_TAIL_PCTS",
        shipped=(1, 2, 3), extended=_TAIL_EXT, loosen="up"),
    "volatility": BalanceSpec(
        family="volatility", entry_module=_ENG + "volatility.engine",
        entry_class="VolatilityTailEntry", grid_attr="VOL_TAIL_PCTS",
        shipped=(5, 10, 15, 20), extended=(5, 10, 15, 20, 30, 40),
        loosen="up"),
    "mfi": BalanceSpec(
        family="mfi", entry_module=_ENG + "money_flow.mfi",
        entry_class="MfiEntry", grid_attr="MFI_TAIL_PCTS",
        shipped=(1, 2, 3, 5), extended=_TAIL_EXT, loosen="up"),
}


# ---------------------------------------------------------------------------
# The CONTINUOUS valuation / risk audits (per-year side balance +
# separation) — one ContinuousAuditStep per kind
# ---------------------------------------------------------------------------
class ContinuousKindSpec(BaseModel):
    """One continuous tier's audit shape: which kind stamp the shared
    continuous_runs fetch view stamps its rows with, which audit table
    the step writes, the rule type/sub column names of that table and
    the side vocabulary its census/separation columns carry.

    Sides are the tier's positional pair — the POS side is the rule's
    primary reading (valuation: cheap = valuation_side 0; risk: high =
    risk_side 0), the NEG side its opposite. sep_pos_share = the share
    of separable codes where the POS side's mean fwd_high beats the NEG
    side's; sep_neg_share = the share where the NEG side's mean fwd_low
    sits below the POS side's. The mean_* columns are the pooled
    complete-window means per side (fwd_high / fwd_low × pos / neg)."""

    kind: int
    table: str
    type_col: str
    sub_col: str
    side_pos: int
    side_neg: int
    n_pos: str
    n_neg: str
    sep_pos_share: str
    sep_neg_share: str
    mean_high_pos: str
    mean_high_neg: str
    mean_low_pos: str
    mean_low_neg: str


CONTINUOUS_KIND_SPECS: tuple[ContinuousKindSpec, ...] = (
    ContinuousKindSpec(
        kind=0, table=VALUATION_AUDIT_TABLE,
        type_col="valuation_type", sub_col="valuation_sub_type",
        side_pos=0, side_neg=1,
        n_pos="n_cheap", n_neg="n_expensive",
        sep_pos_share="sep_high_share", sep_neg_share="sep_low_share",
        mean_high_pos="mean_high_cheap", mean_high_neg="mean_high_expensive",
        mean_low_pos="mean_low_cheap", mean_low_neg="mean_low_expensive",
    ),
    ContinuousKindSpec(
        kind=1, table=RISK_AUDIT_TABLE,
        type_col="risk_type", sub_col="risk_sub_type",
        side_pos=0, side_neg=1,
        n_pos="n_high", n_neg="n_low",
        sep_pos_share="sep_high_share", sep_neg_share="sep_low_share",
        mean_high_pos="mean_high_high", mean_high_neg="mean_high_low",
        mean_low_pos="mean_low_high", mean_low_neg="mean_low_low",
    ),
)
