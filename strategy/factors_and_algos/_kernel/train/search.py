"""The kernel coordinate-sweep search — HOW the kernels train.

THE TRAINING-METHOD STUDY (2026-12-12, user-directed: "study how to
train the convolutional kernels for there are discrete and
non-strict-monotonicity nature of the loss"):

1. WHY NOT GRADIENTS. The kernels act on the backtest through SIGN
   flips (agree / nullify / amplify) and the engine's discrete rules,
   so the loss is a PIECEWISE-CONSTANT function of the weights: almost
   every weight perturbation leaves the trade path unchanged, and the
   few that matter jump discontinuously. A gradient (or a smooth
   surrogate — tanh-softened signs, straight-through estimators) points
   nowhere on such a landscape: the measured surface is flat almost
   everywhere with cliffs in between, so gradient magnitude carries no
   information about improvement.

2. WHY NOT PURE RANDOM SEARCH. The kernel weights are strongly
   INTERACTING (a lag weight only pays when the gate weight lets the
   history through; the amplification only pays when lag weights are
   non-zero). A random joint draw never assembles the interaction; a
   COORDINATE sweep holds everything else fixed while one weight moves,
   so every evaluation measures that weight's marginal effect under the
   current context — and re-sweeping after a commit re-measures it
   under the NEW context, which is exactly how the interaction gets
   explored.

3. NON-STRICT MONOTONICITY. Improving one coordinate can (and often
   does) worsen the loss until a SECOND coordinate also moves — the
   loss is not monotone along any coordinate path. The sweep therefore
   (a) runs MULTIPLE passes over all coordinates (default 3), so a
   coordinate the first pass could not improve alone gets re-tried in
   the context the other commits built; (b) keeps the best-so-far
   kernel in memory (elite retention) and never regresses; (c) seeds
   from the BETTER of the two naive baselines (the gate-only production
   default and the full-naive kernel), so the search starts on a
   trading, DD-feasible point instead of a cold zero-history kernel;
   (d) breaks ties toward the CURRENT value (a plateau never churns the
   kernel — churn would be pure evaluation spend).

4. THE DISCRETE SPACE IS SMALL AND MEANINGFUL. Every kernel weight
   moves within a closed level vocabulary — a SIGNAL's gate weight (the
   custom rules + the Short-Term Movs families) within 0 / 0.25 / 0.5 /
   0.75 / 1 / 1.25 / 1.5 / 1.75 / 2 (2026-12-14, user-directed; it was
   0 / 0.5 / 1 / 2), a history day's buy / sell potential weight and a
   continuous dim's weight within 0 / 0.5 / 1 / 2, the amplification
   within 0 / 0.25 / 0.5 / 0.75 / 1 / 1.5 / 2 — each level a DIFFERENT
   blend regime, not a micro-step. The candidate count per coordinate is
   8 for a gate family and 3 for the others, so a full sweep costs ≈
   alternatives × (#coordinates) evaluations and each evaluation is one
   deterministic backtest (same fetch-once frames, same engine), i.e.
   the search budget is KNOWN upfront (max_evals caps it).

5. THE HIERARCHY — STAGES A / B / C (2026-12-12, user-directed: "keep
   coordinate sweeps, but introduce hierarchical optimization"). The
   three coordinate KINDS are optimized in ORDER, one stage each,
   instead of all together:

     Stage A — FAMILY SELECTION (the gate): the gate weights sweep
       ALONE and the history stays OFF — which families carry useful
       independent information at t. Highest priority.
     Stage B — TEMPORAL STRUCTURE (the history): the Stage-A gate is
       FROZEN and the history DESCRIPTOR TENSOR's (lag day, descriptor,
       side) weights sweep — which lag days' readings, of which kind
       (``any`` / ``count`` / ``total`` / ``mean`` / ``max``), demonstrate
       additional predictive value. Second priority.
     Stage C — SCALING: gate + history are FROZEN and every CONFIDENCE
       SCALER is set by ONE fixed exhaustive grid — the amplification
       factor (how hard an agreeing history pushes the blended
       confidence) and the three CONTINUOUS kernels (valuation / risk /
       position). Third priority.

   WHY THIS ORDER: optimized together, the history kernel can
   compensate for a weak gate — a complicated winner whose apparent
   performance depends on interactions that do not generalize. The
   gate establishes the underlying signal quality first; the history
   must demonstrate ADDITIONAL value on top of it; the scalers are
   calibrated last (their right range depends on the confidence
   distribution the first two stages produce). Each sweep stage keeps
   the sweep mechanics above (shuffle, strict improvement, anti-churn,
   multi-pass); the stage seeds CHAIN — Stage B starts from the better
   of the Stage-A winner and that same gate with the naive history
   switched on, Stage C from the Stage-B winner — so the final kernel
   never regresses within its lineage. The OOS ship gate (unchanged,
   vs the gate-only baseline) remains the final arbiter that the history
   added out-of-sample value.

6. STAGE C — THE AMPLIFICATION GRID, THEN THE DIMS SWEEP (2026-12-14).
   Both halves are multiplicative SCALERS on the same gate/history
   decision, so their right values depend on each other: the
   amplification is read first over its 7 levels at the continuous dims
   inert, then the dims sweep (coordinate sweeps like Stages A / B),
   then the amplification is re-checked at the chosen dims. It was ONE
   exhaustive grid over the three continuous kernels (4^k = 64 points
   at k = 3) while a family read one curve; since every dim is a rule
   (2026-12-14, user-directed "every dim is mapped to a rule") a scope
   carries up to twelve — 4^12 is no grid — so the dims take the sweep
   mechanics, 3 alternatives each (their weights stay at 0 / 0.5 / 1 /
   2: the loosened nine-step vocabulary is the SIGNALS' — the gate). A
   dim ships only on a strict in-sample improvement; a dim with no
   source data on the study's frames gets no coordinate (every
   candidate would tie its seed — pure spend); the position dim always
   has data (the strategy's own book). The custom rules ride the Stage A
   gate as a family and never enter a day's readings.

7. THE HISTORY IS THE DAY-POTENTIAL MATRIX (2026-12-14, user-directed
   "for t-5 to t-1, simplify the matrix do not need to assign weight
   per day per family, but aggregate them per day to as t-1, ..., t-5 a
   day buy/sell potential kernel matrix ... do not append/add more
   training steps; but study to reduce training complexity"). Stage B's
   coordinates are TEN — a buy and a sell weight per lag day t-1..t-5 —
   whatever the family count (it was 5 × families: 70 at the index
   nightly's 14 accumulated families). Why it matters beyond the count:
   the ledger of the ten staged runs before the change shows Stage B
   budget-stopped in 8 of 10 — cut mid-sweep-2 of a 630-eval demand
   (247–267 evals), 93% of its commits (123 of 132) in sweep 1 — so the
   per-family history could never complete two sweeps. Ten coordinates
   cost 30 evals a sweep: all three sweeps fit in 90. No stage is added
   or reordered (A gate → B history → C scaling).

8. THE HISTORY IS THE DESCRIPTOR TENSOR (2026-12-15, user-directed "The
   history potential design in singleton strategy is too naive, need
   add dim such as signal count, total confidence, etc, and let extend
   to 10d history, rerun strategy for study and do implementation"; the
   study: skill Part 33). Item 7's matrix is the tensor's ``total``
   descriptor over five lag days. A lag day now carries one reading per
   DESCRIPTOR and side — ``any`` (the side fired), ``count`` (signal
   count), ``total`` (total confidence, the former day potential),
   ``mean`` (the fired signals' average confidence), ``max`` (the
   strongest single signal) — over the lag days t-1..t-10: 100
   coordinates, 300 evals a sweep, a 900-eval demand. What the study
   measured on 493 indices: ten days of ``count`` + ``total`` alone tie
   the ten-cell matrix out-of-sample (217 wins / 216 losses), while a
   CONFIDENCE-LEVEL descriptor (``mean`` / ``max`` / ``any``) carries
   the gain (353 / 109, the trained kernels a confirmation amplifier —
   a signal with same-side support in the window gets more size) and is
   what puts lags 6..10 to work. The naive history seed stays the
   ``total`` cells at unit weight (the full-naive kernel); every other
   descriptor starts inert like any other stage input.

   NARROWED THE SAME DAY (2026-12-15, user-directed "for history
   potential, let only do count, total, and max, remove other factors"):
   Stage B sweeps ``count`` / ``total`` / ``max`` — 60 coordinates, 180
   evals a sweep, a 540-eval demand. ``any`` and ``mean`` stay in the
   registry — a stored kernel naming them reads and blends as recorded —
   and get no coordinate. The study's arms did not include this
   three-descriptor set (it measured all five, and ``count`` + ``total``
   alone); of the confidence-level descriptors it found to carry the
   gain, ``max`` is the one kept.
"""
from __future__ import annotations

import itertools
import math
import random
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from strategy.factors_and_algos._kernel.config import (
    ContinuousDimCfg,
    HistoryDayCfg,
    KernelParams,
)
from strategy.factors_and_algos._kernel.data_definitions import (
    AMPLIFY_LEVELS,
    DEFAULT_HISTORY_DESCRIPTOR,
    HISTORY_DESCRIPTORS,
    HISTORY_LAGS,
    HistoryDescriptor,
    KERNEL_WEIGHT_LEVELS,
    LEVEL_EPS,
    POTENTIAL_SIDES,
    SEARCHED_HISTORY_DESCRIPTORS,
    SIGNAL_WEIGHT_LEVELS,
    STAGE_BASELINE,
    STAGE_GATE,
    STAGE_HISTORY,
    STAGE_SCALING,
)
from strategy.factors_and_algos._kernel.gate_dims import (
    ADMITTED_RULE_SUB_TYPES,
    DIM_SEP,
    is_gate_family,
)
from strategy.factors_and_algos._kernel.sources import CONTINUOUS_DIMS, dim_of

#: The registry order of the continuous dims (an unregistered name sorts
#: last) — the order a frozen draft lists its dims in.
_DIM_ORDER = {spec.name: spec.index for spec in CONTINUOUS_DIMS}
#: The registry order of the history descriptors — the order a frozen
#: draft lists a lag day's cells in.
_DESCRIPTOR_ORDER = {spec.name: spec.index for spec in HISTORY_DESCRIPTORS}
#: The descriptors Stage B sweeps, in registry order (Python
#: data_definitions.SEARCHED_HISTORY_DESCRIPTORS — ``count`` / ``total`` /
#: ``max`` since 2026-12-15). The registry keeps ``any`` and ``mean``: a
#: stored kernel naming them still reads and blends as recorded, they
#: just get no coordinate.
_SEARCHED_DESCRIPTORS: Tuple[HistoryDescriptor, ...] = tuple(
    spec for spec in HISTORY_DESCRIPTORS
    if spec.name in SEARCHED_HISTORY_DESCRIPTORS)
from strategy.factors_and_algos._kernel.train.evaluate import (
    KernelStudy,
)

#: A coordinate: (kind, key) where kind ∈ gate | day | amplify | dim
#: and key is the family (gate), the lag day, descriptor and side as
#: ``"<lag>:<desc>:<side>"`` (day — the history tensor's cell), the
#: continuous dim's name (dim) or None (amplify).
Coordinate = Tuple[str, Optional[str]]

#: The default coordinate-shuffle seed (2026-12-15). An unseeded sweep
#: draws a different order every run, and the order is material: under
#: the same budget the in-sample winner's page-annualized return spread
#: 5 .. 15 pp (median) across seeds 0 / 1 / 2 on the 10 test indices,
#: and which seed won in-sample did not predict the out-of-sample result
#: (the escape study, 6.3 pp OOS spread). The same study now replays the
#: same sweep; ``--seed`` draws another order deliberately.
DEFAULT_SEED: int = 0

#: THE PARAMETER AUDIT (2026-12-15, user-directed "ensure all params are
#: to optimized") — what the sweep searches and what it holds fixed, each
#: fixed one measured on the 10 test indices with the production search:
#:
#:   searched        34 gate dims (the 14 family dims — custom carries
#:                   none —, 6 per-side custom-rule dims, 14 co-fire dims;
#:                   2026-12-17 the netted 3 rule dims split per side;
#:                   the nine signal-weight steps 0 / 0.25 / 0.5 / 0.75 /
#:                   1 / 1.25 / 1.5 / 1.75 / 2 KEPT), 60 history cells
#:                   (10 lag days × count / total / max × buy / sell),
#:                   the amplification, 12 continuous dims (0 / 0.5 / 1 / 2)
#:                   + the NO-ACTION ADMISSION vector (7 admitted rules'
#:                   on/off flags, its own greedy sweep before Stage A).
#:   flat            conf_threshold 1.25 .. 20 — the median in-sample
#:                   loss is −5.0 at every level; a per-code in-sample
#:                   pick transferred OOS on 6 of 10 codes and failed on
#:                   4, and displaced both kernels that would have shipped
#:                   (2 → 0 of 10). NOT a coordinate.
#:   flat            position_window 63 / 126 / 252 / 504 — median
#:                   in-sample loss −4.91 / −5.05 / −5.06 / −5.00, ships
#:                   2 vs 2. NOT a coordinate.
#:   flat            min_holding_period 1 .. 20 — a mild in-sample tilt
#:                   to short holds (hp 1: median −5.42 against −5.03 at
#:                   the default 5), inside the seed noise. NOT a
#:                   coordinate.
#:   flat            normalize.floor 0.5 / 0.9 — 2 .. 3 pp WORSE in-sample
#:                   than the default 0.75 under a return objective.
#:   non-transfer.   a final-context re-probe of the gate + history
#:                   stages: +0.5 .. +2.7 pp in-sample, nothing OOS.
#:   by design       fee / slippage / fault tolerance / buy_notional
#:                   (facts), test_frac / the split / the bootstrap
#:                   (protocol), the 25% DD cap (policy), MIN_FAMILIES
#:                   (the co-fire signal's own definition), the family
#:                   rule params (their TUNABLE_SPACE is empty).


def _split_day_key(key: str) -> Tuple[int, str, str]:
    """A history tensor cell's key ``"<lag>:<desc>:<side>"`` →
    ``(lag, descriptor, side)``."""
    lag_key, desc, side = key.split(":")
    return int(lag_key), desc, side


# ---------------------------------------------------------------------------
# The kernel space — coordinates + candidate values
# ---------------------------------------------------------------------------
class KernelSpace:
    """The search space over the study's families: the gate's per-DIM
    weights (the families, the individual custom rules' PER-SIDE dims
    ``custom:<sub>:<side>`` and the co-fire dims — ``_kernel.gate_dims``;
    ``gate_dims`` names the keys, default the bare families), the
    history kernel's DESCRIPTOR TENSOR (a buy and a sell weight per lag
    day × SEARCHED descriptor — ten lag days × the ``count`` / ``total``
    / ``max`` descriptors × two sides, whatever the family count), the
    amplification and the continuous dims' weights.

    The tensor's coordinates cover the SEARCHED descriptors only
    (:data:`SEARCHED_HISTORY_DESCRIPTORS`); the registry's other two
    (``any`` / ``mean``) stay readable — a draft seeded from a stored
    kernel may carry their cells and the sweep leaves them untouched."""

    def __init__(
        self,
        families: List[str],
        dims_available: Sequence[str] = (),
        gate_dims: Optional[Sequence[str]] = None,
    ):
        unknown = [d for d in dims_available if dim_of(d) is None]
        if unknown:
            raise ValueError(
                f"unknown continuous dim(s) {unknown} — one of "
                f"{[spec.name for spec in CONTINUOUS_DIMS]}")
        self.families = sorted(families)
        #: The gate's DIM keys — one coordinate each (the families, the
        #: individual custom rules ``custom:<sub_type>``, the co-fire
        #: dims ``compounding:<family>``; default the bare families).
        self.gate_dims: List[str] = (
            list(gate_dims) if gate_dims is not None else list(families))
        #: The FAMILY dims among them — the keys a naive draft holds at
        #: unit weight (a dim key carries ":" — an extra a neutral map
        #: never names; a rules-only family such as custom carries no
        #: family dim: it joins the gate only through its rule dims).
        self.gate_family_dims: List[str] = [
            d for d in self.gate_dims
            if DIM_SEP not in d and is_gate_family(d)]
        #: The continuous dims the study has source data for — the only
        #: ones that get a coordinate (the position dim always does: it
        #: is the strategy's own book) — in registry order.
        self.dims_available: Tuple[str, ...] = tuple(
            sorted(set(dims_available), key=_DIM_ORDER.__getitem__))
        #: Coordinates in a stable canonical order (the sweep shuffles):
        #: the gate (one per dim — the custom rules and the co-fire dims
        #: included), the history tensor (lag day × SEARCHED descriptor ×
        #: side), the amplification and the continuous dims.
        self.coordinates: List[Coordinate] = [
            ("gate", d) for d in self.gate_dims]
        self.coordinates += [
            ("day", f"{lag}:{desc.name}:{side}")
            for lag in HISTORY_LAGS
            for desc in _SEARCHED_DESCRIPTORS
            for side in POTENTIAL_SIDES
        ]
        self.coordinates.append(("amplify", None))
        self.coordinates += [("dim", name) for name in self.dims_available]

    # ------------------------------------------------------------------
    # Baselines
    # ------------------------------------------------------------------
    def naive_gate_only(self) -> KernelParams:
        """The production default: the naive gate (every FAMILY dim 1.0),
        history OFF — the equal-weight blend, no temporal memory. The
        dim keys (the custom rules, the co-fire dims) are not named: an
        untrained kernel carries them at weight 0."""
        return KernelParams(
            gate={f: 1.0 for f in self.gate_family_dims},
            history=[], amplify=1.0)

    def naive_full(self) -> KernelParams:
        """The full-naive kernel: naive gate + every lag day's ``total``
        buy / sell reading at unit weight + amplification 1.0 — the
        unshaped temporal sum (each lag day's net reading averaged; the
        former day matrix's naive kernel). The other descriptors and the
        continuous kernels stay inert."""
        return KernelParams(
            gate={f: 1.0 for f in self.gate_family_dims},
            history=[HistoryDayCfg(lag=lag, buy=1.0, sell=1.0)
                     for lag in HISTORY_LAGS],
            amplify=1.0,
        )

    def space_size(self) -> int:
        """The categorical space the tensor spans (formal — the sweep
        visits a fraction of it): over the SEARCHED descriptors."""
        n = len(self.gate_dims)
        k = len(self.dims_available)
        amp_levels = len(AMPLIFY_LEVELS)
        return (len(SIGNAL_WEIGHT_LEVELS) ** n
                * len(KERNEL_WEIGHT_LEVELS) ** (
                    len(HISTORY_LAGS) * len(_SEARCHED_DESCRIPTORS)
                    * len(POTENTIAL_SIDES) + k)
                * amp_levels)

    # ------------------------------------------------------------------
    # The scaling stage's demand
    # ------------------------------------------------------------------
    def scaling_demand(self, sweeps: int) -> int:
        """Evaluations the scaling stage costs to run WHOLE: the
        amplification's other levels at the dims inert, ``sweeps`` passes
        of the dims sweep (every alternative of each dim) and the
        amplification's other levels again at the chosen dims (that last
        block runs only when the sweep committed)."""
        return (2 * (len(AMPLIFY_LEVELS) - 1)
                + sweeps * (len(KERNEL_WEIGHT_LEVELS) - 1)
                * len(self.dims_available))

    # ------------------------------------------------------------------
    # Coordinate reads / writes on a draft
    # ------------------------------------------------------------------
    def get(self, draft: KernelParams, coord: Coordinate) -> float:
        kind, key = coord
        if kind == "gate":
            return draft.gate.get(key, 0.0)
        if kind == "amplify":
            return draft.amplify
        if kind == "dim":
            return draft.dim_weight(key)
        # A history tensor cell: "<lag>:<desc>:buy" / "<lag>:<desc>:sell".
        lag, desc, side = _split_day_key(key)
        for cell in draft.history:
            if cell.lag == lag and cell.desc == desc:
                return cell.buy if side == "buy" else cell.sell
        return 0.0

    def candidates(self, coord: Coordinate, current: float) -> List[float]:
        """The coordinate's candidate values ≠ current (the level
        vocabulary; the amplification its own grid)."""
        kind, _ = coord
        levels = (AMPLIFY_LEVELS if kind == "amplify"
                  else SIGNAL_WEIGHT_LEVELS if kind == "gate"
                  else KERNEL_WEIGHT_LEVELS)
        return [v for v in levels if abs(v - current) > LEVEL_EPS]

    def set(self, draft: KernelParams, coord: Coordinate, value: float)\
            -> None:
        kind, key = coord
        if kind == "gate":
            draft.gate[key] = value
            return
        if kind == "amplify":
            draft.amplify = value
            return
        if kind == "dim":
            # A dim set to 0 stays LISTED (inert): a trained payload
            # carries every dim the study probed, inert or live.
            for dim in draft.continuous:
                if dim.name == key:
                    dim.weight = value
                    break
            else:
                draft.continuous.append(
                    ContinuousDimCfg(name=key, weight=value))
            return
        lag, desc, side = _split_day_key(key)
        for cell in draft.history:
            if cell.lag == lag and cell.desc == desc:
                if side == "buy":
                    cell.buy = value
                else:
                    cell.sell = value
                # A cell left with no weight on either side leaves the
                # tensor (the payload never carries an off cell).
                if cell.is_off():
                    draft.history.remove(cell)
                return
        draft.history.append(
            HistoryDayCfg(lag=lag, desc=desc, **{side: value}))
        draft.history.sort(
            key=lambda c: (c.lag, _DESCRIPTOR_ORDER[c.desc]))

    # ------------------------------------------------------------------
    def freeze(self, draft: KernelParams) -> KernelParams:
        """A materialized copy of the draft (its gate map, history cells
        and kernel blocks deep-copied — a trial never shares state with
        the draft it was frozen from)."""
        out = draft.model_copy(deep=True)
        # The dim list in registry order (the payload's and the ledger's
        # face; the blend orders its own terms).
        out.continuous.sort(
            key=lambda dim: (_DIM_ORDER.get(dim.name, len(_DIM_ORDER)),
                             dim.name))
        return out

    def with_dims_inert(self, draft: KernelParams) -> KernelParams:
        """A materialized copy of the draft listing every dim the study
        has data for, the unlisted ones at weight 0 — the explicit
        listing a trained payload carries. The blend is unchanged (an
        inert dim adds no term)."""
        out = draft.model_copy(deep=True)
        listed = {dim.name for dim in out.continuous}
        for name in self.dims_available:
            if name not in listed:
                out.continuous.append(ContinuousDimCfg(name=name, weight=0.0))
        return out


# ---------------------------------------------------------------------------
# The hierarchical staged sweep
# ---------------------------------------------------------------------------
#: The three stages' titles (the log faces + the report's ``stages``
#: blocks, keyed by the stage's name).
STAGE_TITLES: Dict[str, str] = {
    "gate": "Stage A — family selection (gate)",
    "history": "Stage B — temporal structure (history)",
    "scaling": "Stage C — scaling (amplification + continuous dims)",
}

#: The stages in optimization order (the report's ``stages`` blocks and
#: the budget shares follow it).
STAGE_ORDER: Tuple[str, ...] = ("gate", "history", "scaling")

#: The per-stage coordinate kinds (a coordinate's ``kind`` is the first
#: element of its :data:`Coordinate` tuple). Stage C's kinds are the two
#: confidence scalers — the amplification (its fixed grid) and the
#: continuous dims (the sweep).
STAGE_KINDS: Dict[str, Tuple[str, ...]] = {
    "gate": ("gate",),
    "history": ("day",),
    "scaling": ("amplify", "dim"),
}

#: The stages' log letters (the trial labels' leading A / B / C).
STAGE_LETTER: Dict[str, str] = {
    "gate": "A",
    "history": "B",
    "scaling": "C",
}

#: The stage codes the trial ledger stores (label_dim domain
#: ``training_stage``). Codes 3 / 4 (``amplify`` / ``today``) belong to
#: runs recorded 2026-12-12..14, when the scalers were two stages.
STAGE_CODES: Dict[str, int] = {
    "gate": STAGE_GATE,
    "history": STAGE_HISTORY,
    "scaling": STAGE_SCALING,
}

#: The ADMISSION stage's greedy passes (its own budget — outside
#: ``--max-evals``; each pass line-searches every admitted rule's
#: weight over the whole level vocabulary at the current best, a
#: no-improvement pass ends it).
ADMISSION_SWEEPS: int = 2


def sweep_no_action_admission(
    study, families: Sequence[str], log_line,
) -> Optional[Dict[str, float]]:
    """The NO-ACTION ADMISSION stage (2026-12-17, user-directed "bring
    all custom signals to strategy singleton to get optimized", then
    "the no action also has weight"): the custom tier's ADMITTED marks'
    per-rule WEIGHTS swept GREEDILY at the naive gate-only kernel,
    BEFORE the baselines and the staged search — the winning vector
    fixes the study's pack basis for every later stage and fold
    (``study.admission``; every array cache builds at it). Returns the
    winner, or ``None`` when the study has nothing to sweep (no custom
    family in the selection).

    Each rule's weight lives in the SIGNAL-WEIGHT vocabulary (the gate
    dims' nine steps): weight 0 = the rule's marks out of the pooled
    admission, >= 1 = the full drop of the marked side's own fires,
    in between a partial damp (the fires scale by ``1 - min(W, 1)`` —
    W the strongest enabled marking rule's weight on the day-side). The
    seed is ALL-1 (the shipped default — the pre-weight block's full
    suppression); a coordinate's line search tries every other level at
    the current context and commits a STRICT loss improvement only
    (ties keep the current). The grade is the FULL-series pack
    (:meth:`KernelStudy.grade_admission` — one base pack at the
    all-zero vector, every vector graded on its scaled clone) at the
    naive gate-only kernel: the admission is an INPUT-STAGE decision
    (the normalize-sizing class — it shapes how the marks suppress the
    custom fires before any kernel blends), decided once per study on
    the full span, never re-decided per stage or fold; the ledger
    records it as such (``statics.no_action_admission``). With no marks
    in scope every vector grades identical and the all-1 seed ships.

    The vector ships into ``statics['no_action']['rules']`` (the block
    the study graded under and the run consumes) and the trial record
    into ``statics['no_action_admission']``."""
    if "custom" not in families:
        log_line("  admission: no custom family in the selection — the "
                 "marks' weights stay at the all-1 default by absence")
        return None
    rules = [int(s) for s in ADMITTED_RULE_SUB_TYPES]
    vector: Dict[str, float] = {str(sub): 1.0 for sub in rules}
    best = study.grade_admission(vector, families)
    evals = 1
    trials = [{
        "vector": "all-1",
        "loss": round(float(best["loss"]), 4),
    }]
    log_line(f"  admission seed (all weights 1): loss {best['loss']}")
    committed: List[str] = []
    for _sweep in range(ADMISSION_SWEEPS):
        improved = False
        for sub in rules:
            key = str(sub)
            current = vector[key]
            best_level: Optional[float] = None
            best_bundle = best
            for level in SIGNAL_WEIGHT_LEVELS:
                if abs(level - current) <= LEVEL_EPS:
                    continue
                trial = dict(vector)
                trial[key] = level
                bundle = study.grade_admission(trial, families)
                evals += 1
                trials.append({
                    "vector": ",".join(
                        f"{s}:{v:g}"
                        for s, v in sorted(trial.items(),
                                           key=lambda kv: int(kv[0]))),
                    "loss": round(float(bundle["loss"]), 4),
                })
                if bundle["loss"] < best_bundle["loss"] - 1e-9:
                    best_level, best_bundle = level, bundle
            if best_level is not None:
                vector[key] = best_level
                best = best_bundle
                improved = True
                committed.append(f"{sub}->{best_level:g}")
                log_line(
                    f"  admission committed: rule {sub} weight "
                    f"{best_level:g} (loss {best_bundle['loss']})")
        if not improved:
            break
    log_line(
        f"  admission winner: {sum(1 for v in vector.values() if v <= 0.0)} "
        f"rule(s) out, "
        f"{sum(1 for v in vector.values() if 0.0 < v < 1.0)} damped · "
        f"{evals} evals · loss {best['loss']}"
        + (f" · committed {', '.join(committed)}" if committed else
           " · committed nothing (the all-1 default ships)"))
    return vector


class CoordinateSweepSearch:
    """The HIERARCHICAL staged coordinate sweep over a
    :class:`KernelSpace` (the docstring holds the method study: why
    sweeps, why baselines, why ties keep current, why the A/B/C order).

    Each stage sweeps ITS OWN coordinate kinds with everything else
    frozen, seeded from the previous stage's winner; the sweep
    mechanics inside a stage are unchanged (shuffle, strict-improvement
    commits, ties keep current, up to ``max_sweeps`` passes). Buffers
    one trial record per evaluation (the training ledger's row shape,
    carrying the stage code) and one log line per step, and stops on
    the stage-sweep/budget limits — never on "no improvement" alone
    (non-strict monotonicity: the NEXT sweep may still move a stuck
    coordinate).

    THE EVALUATION BUDGET IS GLOBAL, ALLOCATED BY DEMAND (2026-12-14).
    The first form split it in equal shares (``ceil(remaining /
    stages_left)``) — sound for three stages of similar size, wrong
    when they differ by an order of magnitude. Run #151 (2026-12-12)
    stopped Stage B mid-sweep at 159 of its 210 first-sweep evals — 17
    of 70 coordinates never visited, in a shuffled order — while 143 of
    the 400 budgeted evals went unspent, because a small stage cannot
    spend an equal share and an unused share only rolls FORWARD. Now a
    sweep stage's cap is the smaller of its full demand (``max_sweeps ×
    sweep``) and the larger of (what is left minus a RESERVE of one full
    sweep for every later sweep stage plus the scaling grid's whole
    size) and (an equal share of what is left): a sufficient budget is
    allocated by demand, a too-small one degrades to equal shares with
    every stage still funded. The last sweep stage takes everything the
    later stages do not reserve. A single-coordinate stage runs ONE
    sweep: it tries every alternative against the same context, so a
    second pass could only repeat them.

    THE BUDGET FITS EVERY STAGE'S WHOLE DEMAND AT THE DEFAULT (2026-12-14).
    Stage C's demand is fixed (:meth:`KernelSpace.scaling_demand` — 48 to
    120 evaluations over the 4 to 12 dims a strategy scope carries): its
    amplification blocks always run, and the earlier sweep stages reserve
    the whole stage. The CLI's default budget (1700 since 2026-12-17's
    per-side custom dims; 1600 before, 1400 at the descriptor-tensor
    landing) fits every stage's WHOLE demand on the index nightly's 15
    families since the gate levels loosened to the nine-step vocabulary
    and the history became the descriptor tensor (Stage A 816 + Stage B
    540 + Stage C 120, plus the baselines and the admission sweep's own
    ~15 evals; Stage B was 900 while the tensor still swept five
    descriptors, and 600 with the ten-cell day matrix until 2026-12-15);
    before the day-potential matrix (70 history coordinates) the same
    budget cut Stage B in 8 of 10 recorded runs. A budget too small for
    a stage's whole demand degrades to equal shares with every stage
    still funded.
    """

    def __init__(
        self,
        study: KernelStudy,
        space: KernelSpace,
        seed: Optional[int] = None,
        max_sweeps: int = 3,
        max_evals: int = 480,
        log: Optional[Callable[[str], None]] = None,
        capture_trial_paths: bool = False,
    ):
        self.study = study
        self.space = space
        self.rng = random.Random(seed)
        self.max_sweeps = max_sweeps
        self.max_evals = max_evals
        self._log = log or (lambda msg: None)
        self.capture_trial_paths = capture_trial_paths
        #: One record per evaluation: {trial_no, kernel, bundle, stage}
        #: — the ledger rows (search span grades).
        self.trial_records: List[dict] = []
        #: trial_no → the pooled IS level path ({"dates", "levels"}, the
        #: bootstrap module's input for the PBO/DSR diagnostics).
        #: IN-MEMORY ONLY — never on ``trial_records`` (the ledger
        #: serializes those) and never inside the outcome dict.
        self.trial_returns: Dict[int, dict] = {}
        self.log_lines: List[str] = []
        self.n_evals = 0
        #: The current draft's own trial (every draft state was
        #: evaluated when it became current — the winner IS the final
        #: draft, so the winner trial is the one that set it).
        self._current_trial_no = 0

    def _log_line(self, msg: str) -> None:
        self.log_lines.append(msg)
        self._log(msg)

    # ------------------------------------------------------------------
    def _record(self, cfg: KernelParams, label: str, stage: int,
                result) -> dict:
        """Buffer one evaluated candidate — the trial row + its log line.
        ``result`` is what ``study.grade_train`` returned (the bundle, or
        ``(bundle, pooled)`` when the trial paths are captured)."""
        trial_no = len(self.trial_records)
        if self.capture_trial_paths:
            bundle, pooled = result
            self.trial_returns[trial_no] = pooled
        else:
            bundle = result
        self.n_evals += 1
        record = {
            "trial_no": trial_no,
            "kernel": cfg.model_dump(),
            "search_metrics": bundle,
            "search_loss": float(bundle["loss"]),
            "label": label,
            "stage": int(stage),
        }
        self.trial_records.append(record)
        self._log_line(
            f"    eval #{record['trial_no']} {label}: loss {bundle['loss']}"
            f" · calmar {bundle.get('calmar')} · ret"
            f" {bundle.get('total_return')} · dd {bundle.get('max_dd_pct')}"
            f" · trades {bundle.get('n_trades')}")
        return bundle

    def _evaluate(self, draft: KernelParams, label: str,
                  stage: int = STAGE_BASELINE) -> dict:
        """Grade a draft on the in-sample span; buffer the trial row —
        the search's training grade (:meth:`KernelStudy.grade_train`: the
        ``"is"`` segment under the positional split, the current fold's
        prefix under the walk-forward)."""
        cfg = self.space.freeze(draft)
        return self._record(
            cfg, label, stage,
            self.study.grade_train(cfg, capture_pooled=self.capture_trial_paths))

    def _grade(self, trials: List[KernelParams], labels: List[str],
               stage: int) -> List[dict]:
        """Grade a coordinate's alternatives against one context — under
        the walk-forward in ONE batched kernel call
        (:meth:`KernelStudy.grade_train_batch`: the alternatives of the
        coordinate blend and backtest together, the parallel wake-up paid
        once); under the positional split one evaluation at a time,
        exactly as before. The trial rows come back in the candidates'
        order."""
        if self.study.walkforward is None:
            return [self._evaluate(trial, label, stage)
                    for trial, label in zip(trials, labels)]
        cfgs = [self.space.freeze(trial) for trial in trials]
        results = self.study.grade_train_batch(
            cfgs, self.study.fold,
            capture_pooled=self.capture_trial_paths)
        return [self._record(cfg, label, stage, result)
                for cfg, label, result in zip(cfgs, labels, results)]

    @staticmethod
    def _coord_label(coord: Coordinate, value: float) -> str:
        """One candidate's log face — ``A s1 gate[macd]=0`` or
        ``B s1 day[2:total:buy]=0.5`` style (the amplify coordinate has
        no key)."""
        kind, key = coord
        what = kind if key is None else f"{kind}[{key}]"
        return f"{what}={value:g}"

    # ------------------------------------------------------------------
    def _stage(
        self,
        name: str,
        coords: List[Coordinate],
        draft: KernelParams,
        seed_bundle: dict,
        seed_label: str,
        stage: int,
        budget_end: int,
        skip_reason: str = "the space has no such coordinates",
    ) -> Tuple[KernelParams, dict, dict]:
        """One hierarchy stage: up to ``max_sweeps`` passes over the
        stage's coordinates (everything else frozen on ``draft``),
        strict improvement over the stage's best commits, ties keep the
        current value. Returns (draft, bundle, summary) — the summary
        is the report's ``stages`` block for the stage."""
        space = self.space
        summary: dict = {
            "stage": int(stage),
            "title": STAGE_TITLES[name],
            "seed": seed_label,
            "n_coordinates": len(coords),
        }
        if not coords:
            summary["skipped"] = skip_reason
            self._log_line(f"  {STAGE_TITLES[name]}: skipped — {skip_reason}")
            summary["winner_trial_no"] = self._current_trial_no
            summary["search_loss"] = float(seed_bundle["loss"])
            summary["kernel"] = self.space.freeze(draft).model_dump()
            return draft, seed_bundle, summary
        if self.n_evals >= budget_end:
            summary["skipped"] = "evaluation budget exhausted"
            self._log_line(f"  {STAGE_TITLES[name]}: skipped — evaluation "
                           f"budget ({self.max_evals}) exhausted")
            summary["winner_trial_no"] = self._current_trial_no
            summary["search_loss"] = float(seed_bundle["loss"])
            summary["kernel"] = self.space.freeze(draft).model_dump()
            return draft, seed_bundle, summary
        cap = budget_end - self.n_evals
        # A single-coordinate stage tries every alternative against one
        # context in its first sweep — a second sweep could only repeat
        # them (the committed value's own alternatives were all graded).
        sweeps = 1 if len(coords) == 1 else self.max_sweeps
        self._log_line(f"  {STAGE_TITLES[name]}: {len(coords)} coordinates "
                       f"· budget {cap} evals · seed {seed_label} (loss "
                       f"{seed_bundle['loss']})")
        summary["n_evals"] = 0
        summary["n_committed"] = 0
        summary["budget"] = int(cap)
        summary["sweeps"] = int(sweeps)
        best_bundle = seed_bundle
        ran = 0
        for sweep in range(1, sweeps + 1):
            if self.n_evals >= budget_end:
                self._log_line(f"    stage budget reached mid-sweep — "
                               f"stopping the stage")
                break
            ran = sweep
            order = list(coords)
            self.rng.shuffle(order)
            changed = 0
            self._log_line(f"    sweep {sweep}/{sweeps}: "
                           f"{len(order)} coordinates")
            for coord in order:
                if self.n_evals >= budget_end:
                    self._log_line(f"      stage budget reached — "
                                   f"stopping the stage")
                    break
                current = space.get(draft, coord)
                # Every alternative is graded against THIS context: a
                # commit below changes only the coordinate swept, so each
                # trial is the draft with that one value. The cap is
                # exact: a coordinate's alternatives stop mid-way when
                # the budget lands inside it (checking only between
                # coordinates let a stage overshoot by up to
                # alternatives − 1 evals — 402 evaluated on a 400
                # budget, run #154).
                trials: List[KernelParams] = []
                values: List[float] = []
                for value in space.candidates(coord, current):
                    if self.n_evals + len(trials) >= budget_end:
                        self._log_line(f"        budget reached inside "
                                       f"{self._coord_label(coord, value)} "
                                       f"— stopping the stage")
                        break
                    trial = space.freeze(draft)
                    space.set(trial, coord, value)
                    trials.append(trial)
                    values.append(value)
                labels = [
                    f"{STAGE_LETTER[name]} s{sweep} "
                    f"{self._coord_label(coord, value)}" for value in values]
                first_no = len(self.trial_records)
                for i, bundle in enumerate(
                        self._grade(trials, labels, stage)):
                    summary["n_evals"] += 1
                    if bundle["loss"] < best_bundle["loss"] - 1e-9:
                        # STRICT improvement only — a tie keeps the
                        # current value (the anti-churn rule).
                        best_bundle = bundle
                        draft = trials[i]
                        self._current_trial_no = first_no + i
                        summary["n_committed"] += 1
                        changed += 1
                        self._log_line(
                            f"      → improved (loss "
                            f"{bundle['loss']}); committed")
            if not changed:
                self._log_line(f"    sweep {sweep}: no coordinate improved "
                               f"— the stage reached a sweep-local optimum")
                break
        # The passes that actually ran (a pass that commits nothing ends
        # the stage; a budget cut can stop it mid-pass) — not the cap.
        summary["sweeps"] = int(ran)
        summary["winner_trial_no"] = self._current_trial_no
        summary["search_loss"] = float(best_bundle["loss"])
        summary["kernel"] = self.space.freeze(draft).model_dump()
        self._log_line(f"  {STAGE_TITLES[name]} winner: trial "
                       f"#{self._current_trial_no} (loss "
                       f"{best_bundle['loss']}, {summary['n_committed']} "
                       f"committed move(s))")
        return draft, best_bundle, summary

    # ------------------------------------------------------------------
    def _gate_is_naive(self, draft: KernelParams) -> bool:
        """True when the draft is the NAIVE gate: every FAMILY dim at the
        unit weight and no dim key named (a naive seed holds the extras
        at weight 0 — unnamed — so testing them for 1.0 would never
        read a naive gate as naive). The draft the Stage-B naive-history
        seed would duplicate."""
        if any(DIM_SEP in key for key in draft.gate):
            return False
        return all(abs(draft.gate.get(d, 0.0) - 1.0) <= 1e-9
                   for d in self.space.gate_family_dims)

    # ------------------------------------------------------------------
    def _scaling_stage(
        self,
        name: str,
        draft: KernelParams,
        seed_bundle: dict,
        seed_label: str,
    ) -> Tuple[KernelParams, dict]:
        """Stage C — SCALING: the amplification and the continuous dims
        on the frozen gate + history (the method study's item 6).

          1. AMPLIFY — every other amplification level at the dims inert;
          2. DIMS — coordinate sweeps over the dims the study has source
             data for (every alternative of each dim's weight, up to
             ``max_sweeps`` passes — the sweep mechanics of Stages A / B);
          3. AMPLIFY RE-CHECK — the other amplification levels again at
             the dims (2) chose; skipped when (2) committed nothing (it
             would repeat (1)).

        A point commits on a strict improvement over the stage's best so
        far (ties keep the earlier point); a dim ships only on a strict
        in-sample improvement over the inert point at the chosen
        amplification. The seed lists every dim inert, so the stage's
        winner always carries the explicit dim list a trained payload
        stores. Returns ``(draft, summary)`` — the summary is the
        report's ``stages.scaling`` block: the sweep's bookkeeping plus
        ``grid`` (the amplification blocks) and ``continuous`` (the dims
        verdict the Model Configs dialog shows)."""
        space = self.space
        letter = STAGE_LETTER[name]
        stage = STAGE_CODES[name]
        title = STAGE_TITLES[name]
        dims = [c for c in space.coordinates if c[0] == "dim"]
        recheck = len(AMPLIFY_LEVELS) - 1
        draft = space.with_dims_inert(draft)
        best_draft: KernelParams = draft
        best_bundle: dict = seed_bundle
        best_trial_no: int = self._current_trial_no
        n_committed: int = 0

        def consider(level: float, note: str) -> None:
            """Grade the stage's best at another amplification level; a
            strict improvement commits it."""
            nonlocal best_draft, best_bundle, best_trial_no, n_committed
            trial = space.freeze(best_draft)
            space.set(trial, ("amplify", None), level)
            bundle = self._evaluate(
                trial, f"{letter} amplify {level:g} ({note})", stage=stage)
            if bundle["loss"] < best_bundle["loss"] - 1e-9:
                best_bundle = bundle
                best_draft = trial
                best_trial_no = self.trial_records[-1]["trial_no"]
                self._current_trial_no = best_trial_no
                n_committed += 1
                self._log_line(
                    f"      → improved (loss {bundle['loss']}); committed")

        def face(weights: Dict[str, float]) -> str:
            return " · ".join(f"{k} {w:g}" for k, w in weights.items())

        self._log_line(
            f"  {title}: amplify {len(AMPLIFY_LEVELS)} levels at the dims "
            f"inert, then {len(dims)} dim coordinate(s) over "
            f"{len(KERNEL_WEIGHT_LEVELS)} levels · seed {seed_label} (loss "
            f"{seed_bundle['loss']})")

        # (1) the amplification at the dims inert — the seed's own level
        # is already graded.
        n0 = self.n_evals
        for level in AMPLIFY_LEVELS:
            if abs(level - draft.amplify) <= LEVEL_EPS:
                continue
            consider(level, "dims inert")
        blocks: List[dict] = [{"name": "amplify",
                               "n_evals": self.n_evals - n0}]
        inert = {
            "trial_no": int(best_trial_no),
            "loss": float(best_bundle["loss"]),
            "calmar": float(best_bundle.get("calmar") or 0.0),
        }

        # (2) the dims sweep at the chosen amplification — every move
        # against the inert point at that same level. Its cap leaves
        # room for the re-check.
        sweep_start = len(self.trial_records)
        draft, bundle, summary = self._stage(
            "scaling", dims, best_draft, best_bundle, seed_label, stage,
            budget_end=self.max_evals - (recheck if dims else 0),
            skip_reason=("no continuous dim has source data on this "
                         "study's frames"))
        n_dim_evals = int(summary.get("n_evals") or 0)
        dim_commits = int(summary.get("n_committed") or 0)
        blocks.append({"name": "dims", "n_evals": n_dim_evals})
        # The sweep's winner (its last committed trial) is the incumbent
        # the re-check grades against — take its trial number over.
        best_trial_no = self._current_trial_no
        # The sweep's own trials (the re-check below grades amplification
        # levels, never dim moves — it stays out of the dims verdict).
        tried = self.trial_records[sweep_start:len(self.trial_records)]
        best_draft, best_bundle = draft, bundle

        # (3) the amplification again at the chosen dims — only when the
        # sweep committed (else this repeats (1)).
        n0 = self.n_evals
        if dims and dim_commits:
            live = draft.live_dim_weights()
            for level in AMPLIFY_LEVELS:
                if abs(level - draft.amplify) <= LEVEL_EPS:
                    continue
                consider(level, f"dims {face(live)}")
        blocks.append({"name": "amplify re-check",
                       "n_evals": self.n_evals - n0})

        winner = space.freeze(best_draft)
        live = winner.live_dim_weights()
        best_tried = (min(tried, key=lambda record: record["search_loss"])
                      if tried else None)
        best_face: Optional[dict] = None
        if best_tried is not None:
            best_face = {
                "trial_no": int(best_tried["trial_no"]),
                "loss": float(best_tried["search_loss"]),
                "calmar": float(
                    (best_tried.get("search_metrics") or {}).get("calmar")
                    or 0.0),
                "weights": {
                    row["name"]: float(row["weight"])
                    for row in (best_tried.get("kernel") or {}).get(
                        "continuous", [])
                    if isinstance(row, dict)
                    and float(row.get("weight") or 0.0) > 0.0},
            }
        summary.update({
            "seed": seed_label,
            "n_coordinates": 1 + len(dims),
            # The WHOLE stage: its amplification blocks and the dims sweep.
            "n_evals": int(sum(block["n_evals"] for block in blocks)),
            "n_committed": int(n_committed + dim_commits),
            "grid": {
                "amplify_levels": [float(a) for a in AMPLIFY_LEVELS],
                "blocks": blocks,
            },
            "continuous": (
                {"skipped": ("no continuous dim has source data on this "
                             "study's frames")}
                if not dims
                else {"dims": [key for _, key in dims],
                      "levels": [float(v) for v in KERNEL_WEIGHT_LEVELS],
                      "n_evals": n_dim_evals,
                      "n_committed": dim_commits,
                      "sweeps": int(summary.get("sweeps") or 0),
                      "n_live": len(live),
                      "live": {k: float(w) for k, w in live.items()},
                      "inert": inert,
                      "best": best_face}),
            "winner_trial_no": int(best_trial_no),
            "search_loss": float(best_bundle["loss"]),
            "kernel": winner.model_dump(),
        })
        self._log_line(
            f"  {title} winner: trial #{best_trial_no} (loss "
            f"{best_bundle['loss']}, {n_committed + dim_commits} committed "
            f"move(s)) · amplify {winner.amplify:g} · dims {face(live) or 'inert'}")
        return best_draft, summary

    # ------------------------------------------------------------------
    def run(self) -> dict:
        """Baselines → Stage A (gate) → Stage B (history) → Stage C (the
        scaling stage: the amplification grid + the continuous dims).
        Returns the
        outcome: the winning draft (the last stage's output) + its IS
        bundle + the baselines' bundles + the per-stage summaries."""
        space = self.space
        self._log_line(f"  baselines: naive gate-only (the production "
                       f"default) + full-naive kernel")
        gate_bundle = self._evaluate(space.naive_gate_only(),
                                     "baseline gate-only naive")
        full_bundle = self._evaluate(space.naive_full(),
                                     "baseline full-naive kernel")

        stages: Dict[str, dict] = {}
        # The stages that carry coordinates share the budget left after
        # the baselines (a stage without coordinates takes no share).
        active = self._active_stages()

        # ------------------------------------------------------------------
        # Stage A — the gate weights alone, history off. The gate-only
        # naive kernel (trial 0) is the seed; its bundle is already
        # graded, no re-evaluation.
        # ------------------------------------------------------------------
        draft, bundle_a, stages["gate"] = self._stage(
            "gate",
            [c for c in space.coordinates if c[0] in STAGE_KINDS["gate"]],
            space.naive_gate_only(),
            gate_bundle,
            "gate-only naive (baseline trial 0)",
            STAGE_GATE,
            budget_end=self._stage_budget_end("gate", active),
        )

        # ------------------------------------------------------------------
        # Stage B — the history weights, the Stage-A gate frozen. Seeded
        # from the better of the Stage-A winner (history still off) and
        # that same gate with the naive history switched on — the same
        # better-seed rule the flat sweep had, applied at the stage's
        # boundary. When Stage A kept the naive gate the alt candidate
        # IS the full-naive baseline (trial 1): reuse, no re-evaluation.
        # ------------------------------------------------------------------
        if self._gate_is_naive(draft):
            alt = None
            alt_bundle = full_bundle
            alt_label = "the full-naive kernel (baseline trial 1)"
        elif self.n_evals < self.max_evals:
            alt = space.freeze(draft)
            # The naive history = the `total` cells at unit weight (the
            # full-naive kernel's history at this gate); the other
            # descriptors start inert like every other stage input.
            for coord in space.coordinates:
                if (coord[0] in STAGE_KINDS["history"]
                        and _split_day_key(coord[1])[1]
                        == DEFAULT_HISTORY_DESCRIPTOR):
                    space.set(alt, coord, 1.0)
            alt_bundle = self._evaluate(
                alt, "Stage B seed candidate: naive history at the "
                     "selected gate")
            alt_label = "naive history at the selected gate"
        else:
            alt = None
            alt_bundle = bundle_a
            alt_label = "Stage A winner (budget exhausted before alt seed)"
        seed_draft, seed_bundle = draft, bundle_a
        seed_label = "Stage A winner (history off)"
        if alt_bundle["loss"] < bundle_a["loss"] - 1e-9:
            seed_draft = alt if alt is not None else space.naive_full()
            seed_bundle = alt_bundle
            seed_label = alt_label
            # The alt's trial (evaluated above, or baseline trial 1)
            # becomes the current draft — the winner points at it until
            # the stage commits something better.
            self._current_trial_no = (
                self.trial_records[-1]["trial_no"] if alt is not None else 1)
        draft, bundle_b, stages["history"] = self._stage(
            "history",
            [c for c in space.coordinates if c[0] in STAGE_KINDS["history"]],
            seed_draft,
            seed_bundle,
            seed_label,
            STAGE_HISTORY,
            budget_end=self._stage_budget_end("history", active),
        )

        # ------------------------------------------------------------------
        # Stage C — SCALING: the amplification grid, then the continuous
        # dims' sweeps, the gate + history frozen. Seeded from the Stage B
        # winner with every dim inert: a dim ships only on a strict
        # in-sample improvement.
        # ------------------------------------------------------------------
        draft, stages["scaling"] = self._scaling_stage(
            "scaling", draft, bundle_b,
            "Stage B winner (continuous dims inert)")

        outcome = self._outcome(draft, stages)
        outcome["baselines"] = {
            "gate_only": gate_bundle,
            "full_naive": full_bundle,
        }
        return outcome

    # ------------------------------------------------------------------
    def run_fold(self, seed: KernelParams, fold: int) -> dict:
        """One WALK-FORWARD fold's search — ``fold`` ≥ 1 (the caller
        sets ``study.fold``; fold 0 IS :meth:`run`): the staged sweep
        WARM-STARTED from the previous fold's winner ``seed``.

        The previous fold's kernel is registered as trial 0 and graded
        on THIS fold's prefix (under the walk-forward that grade is a
        20-row extension of the engine state it left), then the three
        stages re-sweep their own coordinates in the usual order with
        everything else as the seed carries it: Stage A the gate at the
        seed's own history and dims, Stage B the history at Stage A's
        gate (the naive-history seed candidate only when that gate
        carries no history yet), Stage C the scaling stage as always.
        Nothing restarts from the naive kernel — each fold refines the
        kernel the last one shipped with the rows the new boundary
        added, and the same coordinate order is drawn (the same seed).
        The budget (``max_evals`` / ``max_sweeps``) is the fold's own."""
        space = self.space
        active = self._active_stages()
        seed_draft = space.freeze(seed)
        self._log_line(f"  fold {fold}: warm start from fold {fold - 1}'s "
                       f"winner (the kernel re-swept on this fold's prefix)")
        seed_bundle = self._evaluate(
            seed_draft, f"fold {fold} seed: fold {fold - 1} winner")
        stages: Dict[str, dict] = {}

        draft, bundle_a, stages["gate"] = self._stage(
            "gate",
            [c for c in space.coordinates if c[0] in STAGE_KINDS["gate"]],
            seed_draft, seed_bundle, f"fold {fold - 1} winner",
            STAGE_GATE,
            budget_end=self._stage_budget_end("gate", active),
        )

        # Stage B — the history at Stage A's gate. The naive-history seed
        # candidate (the ``total`` cells at unit weight) is graded only
        # when the gate carries no history yet.
        alt = None
        if draft.history:
            alt_bundle = bundle_a
        elif self.n_evals < self.max_evals:
            alt = space.freeze(draft)
            for coord in space.coordinates:
                if (coord[0] in STAGE_KINDS["history"]
                        and _split_day_key(coord[1])[1]
                        == DEFAULT_HISTORY_DESCRIPTOR):
                    space.set(alt, coord, 1.0)
            alt_bundle = self._evaluate(
                alt, "Stage B seed candidate: naive history at the "
                     "selected gate")
        else:
            alt_bundle = bundle_a
        seed_draft, seed_bundle = draft, bundle_a
        seed_label = "Stage A winner"
        if alt_bundle["loss"] < bundle_a["loss"] - 1e-9:
            seed_draft = alt
            seed_bundle = alt_bundle
            seed_label = "naive history at the selected gate"
            self._current_trial_no = self.trial_records[-1]["trial_no"]
        draft, bundle_b, stages["history"] = self._stage(
            "history",
            [c for c in space.coordinates if c[0] in STAGE_KINDS["history"]],
            seed_draft, seed_bundle, seed_label,
            STAGE_HISTORY,
            budget_end=self._stage_budget_end("history", active),
        )

        draft, stages["scaling"] = self._scaling_stage(
            "scaling", draft, bundle_b,
            "Stage B winner (continuous dims inert)")

        return self._outcome(draft, stages)

    # ------------------------------------------------------------------
    def _outcome(self, draft: KernelParams, stages: Dict[str, dict]) -> dict:
        """The outcome of a finished search (:meth:`run` /
        :meth:`run_fold`): the winning draft (the last stage's output) +
        its IS bundle + the per-stage summaries."""
        space = self.space
        winner = self.trial_records[self._current_trial_no]
        # The evaluation memo's tally (report-only): how many search
        # evaluations reproduced a decision column already graded.
        memo = {"hits": int(self.study.memo_hits),
                "misses": int(self.study.memo_misses)}
        if self.study.walkforward is not None:
            memo["walkforward"] = dict(self.study.walkforward.stats)
            memo["memo_cells"] = int(self.study.walkforward.memo_cells)
        self._log_line(
            f"  evaluation memo: {memo['hits']} reuse(s) of "
            f"{memo['hits'] + memo['misses']} search evaluation(s) "
            f"(a candidate whose blend reproduces an already-graded "
            f"decision column)")
        return {
            "draft": draft,
            "kernel": winner["kernel"],
            "search_metrics": winner["search_metrics"],
            "search_loss": winner["search_loss"],
            "winner_trial_no": self._current_trial_no,
            "stages": stages,
            "memo": memo,
            "n_evals": self.n_evals,
            "n_committed": int(sum(
                int(block.get("n_committed") or 0)
                for block in stages.values())),
            "n_coordinates": len(space.coordinates),
            "space_size": space.space_size(),
        }

    # ------------------------------------------------------------------
    def _active_stages(self) -> List[str]:
        """The stages (in :data:`STAGE_ORDER`) that carry at least one
        coordinate in this study."""
        return [
            name for name in STAGE_ORDER
            if any(c[0] in STAGE_KINDS[name] for c in self.space.coordinates)
        ]

    def _stage_budget_end(self, name: str, active: List[str]) -> int:
        """The evaluation index stage ``name`` may spend up to — its
        DEMAND, never less than a fair share:

            cap = min(sweeps × sweep, max(remaining − reserve, share))

        ``sweep`` is the stage's own first-sweep cost (every alternative
        of each of its coordinates), ``reserve`` what every LATER stage
        needs to run once — one full sweep for a sweep stage, the whole
        grid for the scaling stage (the least each can use, so a big
        Stage B cannot starve the stages after it) — and ``share`` an
        equal division of what is left across the stages still to run. A
        sufficient budget is allocated by demand (the small stages cannot
        spend an equal share); a too-small one degrades to equal shares
        with every stage still funded. The last active stage takes
        everything left; a stage with no coordinates takes nothing."""
        if name not in active:
            return self.n_evals
        index = active.index(name)
        remaining = self.max_evals - self.n_evals
        if remaining <= 0:
            return self.n_evals
        stages_left = len(active) - index
        if stages_left == 1:
            return self.max_evals
        sweep = self._stage_demand(name)
        reserve = sum(self._stage_demand(later)
                      for later in active[index + 1:])
        share = math.ceil(remaining / stages_left)
        cap = min(self.max_sweeps * sweep, max(remaining - reserve, share))
        return self.n_evals + min(cap, remaining)

    def _stage_demand(self, name: str) -> int:
        """Evaluations a stage needs to run ONCE to completion — what the
        budget reserves for it: a sweep stage's full first sweep (every
        alternative of each of its coordinates — 8 per gate family, 3 per
        other weight, 6 for the amplification), the scaling stage's whole
        demand (its amplification blocks + its dims sweeps)."""
        if name == "scaling":
            return self.space.scaling_demand(self.max_sweeps)
        kinds = STAGE_KINDS[name]
        return sum(
            len(self.space.candidates((kind, None), -1.0)) - 1
            for kind, _ in self.space.coordinates if kind in kinds
        )


__all__ = [
    "DEFAULT_SEED",
    "CoordinateSweepSearch",
    "KernelSpace",
    "STAGE_CODES",
    "STAGE_KINDS",
    "STAGE_LETTER",
    "STAGE_ORDER",
    "STAGE_TITLES",
]
