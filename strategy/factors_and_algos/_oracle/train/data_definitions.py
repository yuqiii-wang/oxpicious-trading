"""Typed row contracts of the oracle trainer's ledger writes.

What the trainer writes crosses into :mod:`..persist` as these
pydantic carriers and converts at the write boundary via
``model_dump()`` — never as loose dicts. The ledger TABLES are the
Singleton's shared ``strategy.training_runs`` / ``training_trials``;
an oracle row is told apart by its ``strategy_name`` ('oracle') and its
``statics.method`` (``exhaustive``), not by any column of its own. Since
2026-12-15 a swing-account run also stamps ``statics.params_version``
(the oracle model's params version) — the run recorded by the EARLIER
oracle trainer on 2026-12-14 (the 192-point fixed-lot grade-curve grid
graded by Calmar) carries the same method tag without it, and the UI
renders the two eras apart.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from pydantic import BaseModel, Field

__all__ = [
    "METHOD",
    "RunOutcome",
    "STAGE_BASELINE",
    "TrialRecord",
]

#: The ``statics.method`` tag of an oracle training run. The kernel
#: trainer stamps ``hierarchical``; this one is a single exhaustive
#: grid, so the tag names that (the Training Logs' strip shape is
#: picked off it — an oracle run reads as the flat four-step sweep:
#: Baselines → Sweep → Grade → Gate).
METHOD: str = "exhaustive"

#: The trials' ``stage`` code (label_dim domain ``training_stage``):
#: 0 = baseline. A GRID point carries no stage (NULL) — the domain has
#: no code for an exhaustive sweep and the ledger reads NULL as
#: "evaluated outside the staged search".
STAGE_BASELINE: int = 0


class TrialRecord(BaseModel):
    """One evaluated model config — the ledger's ``training_trials`` row.

    ``model`` is the config payload the trial replayed (the column is
    ``kernel`` — the ledger's name for "the evaluated payload"; an
    oracle row carries the model config there)."""

    trial_no: int
    model: Dict[str, Any]
    metrics: Dict[str, Any]
    loss: float
    stage: Optional[int] = None


class RunOutcome(BaseModel):
    """A finished study's outcome — the ``training_runs`` header's
    outcome cells. The metric bundles are the grade's own dicts (JSONB
    at the write boundary)."""

    winner_trial_no: int
    space_size: int
    best_params: Dict[str, Any]
    winner_kernel: Dict[str, Any]
    search_metrics: Dict[str, Any]
    test_metrics: Dict[str, Any]
    report: Dict[str, Any] = Field(default_factory=dict)
