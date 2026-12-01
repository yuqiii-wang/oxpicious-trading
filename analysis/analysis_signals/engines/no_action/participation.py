"""The MARKET-PARTICIPATION no-action rule (engines/no_action/
participation.py — 2026-11-27, the per-family noise study's second
generic finding; docs/no_action_noise_study_2026-11-27.md section
10.5).

An index signal is a MARKET-TIMING claim, and its measured edge lives
in market-wide moves — the days many indices trigger together
(momentum: 41+ indices breaching the same day measure +3.56% / 86%
hit, 64% of the family's rows). A trigger the market did not join —
the code is among the very few indices firing that action that day —
is an idiosyncratic move wearing the family's costume: the reversion
/ continuation premise is a market-level phenomenon and does not hold
for one name. Swept across the families at "<= 1 index firing that
day": 6-7 of 7 years everywhere it was measurable, the early/late
halves agreeing, and it holds on rf_break's ROOF side where the
quiet-market axes invert.

The state is read off the run's OWN fired rows — how many DISTINCT
codes fired the action that day (observable at the close) — so the
rule adds nothing to the frame: it reads the driver's context
(``NoActionCtx.fired_codes``). It is the cleanest axis of the study
because a marked day has at most ``max_codes`` firing indices: the
contrast cannot be a clustering artefact and the date-level gap equals
the row-level one.

CONSERVATISM: the count is over the run's code scope, so a narrow
scope would read every trigger as lone — the rule never marks below
NO_ACTION_LONE_MIN_UNIVERSE codes in the run (no evidence, no claim).
Bars are per family in config; the subclass names its family, its
action and — through them — the population it was measured on.
"""
from __future__ import annotations

from typing import ClassVar

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.no_action.base import (
    NoActionCtx,
    NoActionRule,
)


class LoneTrigger(NoActionRule):
    """NO <action> at a trigger the market did not join: the code is
    among at most ``max_codes`` distinct indices firing this action
    that day. The subclass names its family and its action."""

    CONTEXT_COLS: ClassVar[tuple[str, ...]] = ()
    #: narrowed from the base's Optional — every concrete rule names its family
    FAMILY: ClassVar[str]

    def attach(self, frame, ctx: NoActionCtx) -> None:
        # nothing to add to the frame — the verdict reads the run's own
        # fired rows through the driver's context
        self._ctx = ctx

    def max_codes(self) -> int:
        return int(cfg.NO_ACTION_LONE_MAX_CODES[self.FAMILY])

    def condition(self, row: dict, ctxv: dict) -> bool:
        if self._ctx.n_codes < cfg.NO_ACTION_LONE_MIN_UNIVERSE:
            return False  # a narrow run scope — no evidence, no claim
        return self._ctx.fired_code_count(
            row["code"], row["date"], row["action"]) <= self.max_codes()

    def condition_params(self) -> dict:
        return {
            "participation": "distinct codes of the family firing this "
                             "action on the fired day",
            "cut": f"<= {self.max_codes()}",
            "evidence": "measured 2026-11-27 (the per-family noise study): "
                        "the marked cohort's hit, median and risk-adjusted "
                        "mean all fall, 6-7 of 7 years, monotone in the "
                        "count",
        }


__all__ = ["LoneTrigger"]
