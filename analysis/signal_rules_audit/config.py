"""analysis.signal_rules_audit — configuration constants."""
from __future__ import annotations

from pydantic import BaseModel, Field

TYPE_AUDIT_TABLE = "analysis_signals.signal_type_audit"
OVERLAP_AUDIT_TABLE = "analysis_signals.signal_overlap_audit"
BALANCE_TABLE = "analysis_signals.signal_side_balance"

ANALYSIS_NAME = "signal_rules_audit"

DESCRIPTION = (
    "Signal rules audit over the standalone signal families' history "
    "(analysis_signals.history_signals standalone trading tier): per "
    "YEAR per family — trigger-day counts, buy/sell split, code/day "
    "spread and the share of the period's signal universe "
    "(signal_type_audit); per YEAR per ORDERED family pair — the "
    "overlap (of A's trigger days, the fraction B also fired on), the "
    "chance expectation, the lift, Jaccard and the same/opposite-action "
    "splits (signal_overlap_audit); with --balance the buy/sell "
    "side-balance LADDER per series and bar step — cells, gate pass "
    "rate, fires, the in-sample / ungated / walk-forward edges, the "
    "even bar and the stance comparison (signal_side_balance). Read by "
    "the Analysis → Signals → Signal Rules Audit page."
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
