"""Kernel vocabulary + blend-state codes — boundary constants only.

The convolution-kernel comb's closed vocabularies, mirrored by the
trainer's search space and the UI's rendering. No pandas, no compute:
the blend that applies the kernels lives in
:mod:`strategy.factors_and_algos._kernel.pipeline`, the trainer that
searches them in :mod:`strategy.factors_and_algos._kernel.train`.
"""
from __future__ import annotations

#: The closed vocabulary of one kernel weight (gate weight, history lag
#: weight, today-kernel weight) — the trained choices. Ratios matter, not
#: scale: the blend clips to ±100 and the engine sizes a BUY by the
#: confidence, so only the relative magnitudes of the kernels shape the
#: signal.
KERNEL_WEIGHT_LEVELS = (
    0.0,   # that input contributes nothing (a lag kernel off, a family
           # out of the gate, a today kernel inert)
    0.5,   # half weight
    1.0,   # unit weight (the naive kernel)
    2.0,   # double weight
)

#: The closed vocabulary of the AMPLIFICATION factor — how much an
#: agreeing history score adds on top of the gate. 0 = the history is
#: inert (the gate fires alone — the production default); 2 = the
#: history can double the gate's conviction up to the ±100 clip. The
#: fine steps (0.25 / 0.75 / 1.5) calibrate against the confidence
#: distribution: both scores are weighted AVERAGES of ±100 signals, so
#: A scales how far the agreeing history pushes the blended confidence
#: (and through qty = confidence, the BUY size). Searched ONLY by the
#: trainer's Stage C — the amplification stage (the hierarchy studies
#: the gate and the history structure first).
AMPLIFY_LEVELS = (
    0.0,
    0.25,
    0.5,
    0.75,
    1.0,
    1.5,
    2.0,
)

#: Levels compare within this tolerance (JSON round-trips of 0.5 / 1 / 2).
LEVEL_EPS: float = 1e-9

#: The history lags — five 1-D kernels, one per lag: t-1 .. t-5. The
#: window is the analysis tier's episode span (the K=5 absorb), so the
#: history kernels read exactly the trailing episode's events.
HISTORY_LAGS: tuple = (1, 2, 3, 4, 5)

#: THE TODAY KERNELS (2026-12-13, user-directed "add these kernel: only
#: Today, one valuation kernel ..., one risk kernel ..., one position
#: kernel"): the three confidence SCALERS that read today only — never a
#: lag. Each turns its own state into a signed TILT on the gate/history
#: decision (positive = favours HOLDING: a bigger BUY, a smaller SELL)
#: scaled by its kernel weight, the same weight vocabulary as the gate
#: and the history kernels. All three default to weight 0 = inert, so an
#: untrained kernel set is bit-identical to the pre-2026-12-13 blend.
TODAY_KERNELS: tuple = (
    "valuation",   # the valuation curve's own-history rank — cheap tilts
                   # towards buying (and away from selling)
    "risk",        # the risk curve's own-history rank — high risk tilts
                   # away from buying (and towards selling)
    "position",    # the strategy's own rolling position — a low position
                   # tilts towards buying, a high one towards selling
)

#: The families that join the GATE kernel at t but are NEVER accumulated
#: into the history lag kernels (2026-12-13, user-directed "add custom
#: signal to gate kernel (no accumulative not added to history
#: convolutional kernel)"): a custom-rule fire is a day-0 trigger, its
#: lagged copies carry no episode information. They take a gate weight
#: like any family and no lag weight at all.
TODAY_ONLY_FAMILIES: tuple = ("custom",)

#: The position kernel's reference floor, in lots (one lot = one
#: full-confidence BUY = 100 qty units). "Low" / "high" position is
#: judged against the larger of this floor and the strategy's own
#: trailing-window peak, so a strategy that never held more than one
#: lot reads a full-confidence BUY as its full position.
FULL_LOT: float = 1.0

#: The position kernel's rolling reference window, in bars — the
#: standard year (the trailing peak of the held position the "high"
#: position is judged against).
DEFAULT_POSITION_WINDOW: int = 252

#: A carried-forward valuation / risk reading older than this many bars
#: (a quarter) reads NEUTRAL — a curve that stopped publishing is no
#: cheapness / risk evidence, not a stale one.
STALE_BARS: int = 63

#: ``kernel_state`` column codes — the per-bar decision state the blend
#: writes for the reason builder / UI (smallint codes, never text).
STATE_INACTIVE: int = 0   # no weighted gate signal today — history may
                          # carry a value but NO action triggers
STATE_GATE: int = 1       # gate fires alone (no history to weigh in)
STATE_AMPLIFY: int = 2    # gate agrees with the history side — the
                          # history convolution results amplify the gate
STATE_NULLIFY: int = 3    # gate disagrees — the gate NULLIFIES the
                          # history signals and fires on its own weight

#: ``training_trials.stage`` codes — WHICH STAGE of the hierarchical
#: search evaluated a trial (smallint codes, label_dim domain
#: ``training_stage``). NULL = a pre-staged row (the former flat sweep
#: over all coordinates together, 2026-12-12 and earlier).
STAGE_BASELINE: int = 0   # the reference kernels (gate-only naive /
                          # full-naive) graded before the stages run
STAGE_GATE: int = 1       # Stage A — family selection: the gate weights
                          # sweep alone, history off
STAGE_HISTORY: int = 2    # Stage B — temporal structure: the history
                          # weights sweep, the Stage A gate frozen
STAGE_AMPLIFY: int = 3    # Stage C — amplification: the factor sweeps,
                          # gate + history frozen
STAGE_TODAY: int = 4      # Stage D — the today kernels: the valuation /
                          # risk / position weights sweep, everything
                          # the earlier stages fixed left frozen

__all__ = [
    "AMPLIFY_LEVELS",
    "DEFAULT_POSITION_WINDOW",
    "FULL_LOT",
    "HISTORY_LAGS",
    "KERNEL_WEIGHT_LEVELS",
    "LEVEL_EPS",
    "STAGE_AMPLIFY",
    "STAGE_BASELINE",
    "STAGE_GATE",
    "STAGE_HISTORY",
    "STAGE_TODAY",
    "STALE_BARS",
    "STATE_AMPLIFY",
    "STATE_GATE",
    "STATE_INACTIVE",
    "STATE_NULLIFY",
    "TODAY_KERNELS",
    "TODAY_ONLY_FAMILIES",
]
