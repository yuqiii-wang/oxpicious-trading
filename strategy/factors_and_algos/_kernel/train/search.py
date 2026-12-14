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
   moves within the closed level vocabulary 0 / 0.5 / 1 / 2 (the same
   levels the former weight matrix used) and the amplification within
   0 / 0.5 / 1 / 2 — each level a DIFFERENT blend regime, not a
   micro-step. The candidate count per coordinate is 3, so a full sweep
   costs ≈ 3 × (#coordinates) evaluations — linear in the family count
   and each evaluation is one deterministic backtest (same fetch-once
   frames, same engine), i.e. the search budget is KNOWN upfront
   (max_evals caps it).

THE TEMPORAL-ARRANGEMENT STUDY (user-directed: "study how to better
arrange the convolutional kernel with respect to temporal walk
through") — the ``arrangement`` parametrization of the SAME free kernel
shape:

  - ``free``    (default) — five INDEPENDENT per-lag kernels: every
    (lag, family) weight is its own coordinate (5N + N + 1 space). The
    search can shape any temporal profile (front-loaded, back-loaded,
    per-family staggered).
  - ``shared``  — ONE history kernel applied at EVERY lag (the history
    score is h·Σ_lag sig[t-lag]): N + N + 1 space. The temporal profile
    is FLAT — a pure episode-sum (the analysis tier's K=5 episode as
    one block).
  - ``decay``   — one history kernel h + a geometric DECAY λ applied
    over the lags (lag k carries λ^(k-1)·h): N + N + λ + 1 space. The
    temporal profile is monotone decaying — recent days weigh more.

All three evaluate and persist the SAME free 5-lag kernel shape (the
arrangement is a search-side constraint, never a schema). Comparing
their OOS gates IS the arrangement study — the winner's learned lag
profile (which lags carry weight, center of mass) is the empirical
answer to how the kernels best arrange across the walk.

5. THE HIERARCHY — STAGES A / B / C (2026-12-12, user-directed: "keep
   coordinate sweeps, but introduce hierarchical optimization"). The
   three coordinate KINDS are optimized in ORDER, one stage each,
   instead of all together:

     Stage A — FAMILY SELECTION (the gate): the gate weights sweep
       ALONE and the history stays OFF — which families carry useful
       independent information at t. Highest priority.
     Stage B — TEMPORAL STRUCTURE (the history): the Stage-A gate is
       FROZEN and the history weights sweep (per arrangement; FREE is
       the default) — which (lag, family) cells demonstrate additional
       predictive value. Second priority.
     Stage C — AMPLIFICATION: gate + history are FROZEN and the factor
       sweeps over its 7-level grid — how hard an agreeing history
       pushes the blended confidence. Third priority.

   WHY THIS ORDER: optimized together, the history kernel can
   compensate for a weak gate — a complicated winner whose apparent
   performance depends on interactions that do not generalize. The
   gate establishes the underlying signal quality first; the history
   must demonstrate ADDITIONAL value on top of it; the amplification
   is calibrated last (its right range depends on the confidence
   distribution the first two stages produce). Each stage keeps the
   sweep mechanics above (shuffle, strict improvement, anti-churn,
   multi-pass); the stage seeds CHAIN — Stage B starts from the better
   of the Stage-A winner and that same gate with the naive history
   switched on, Stage C from the Stage-B winner — so the final kernel
   never regresses within its lineage. The OOS ship gate (unchanged,
   vs the gate-only baseline) remains the final arbiter that the
   history added out-of-sample value.

6. STAGE D — THE TODAY KERNELS (2026-12-13, user-directed "add these
   kernel: only Today, one valuation kernel ..., one risk kernel ...,
   one position kernel ..."). The valuation / risk / position weights
   sweep LAST, with everything the earlier stages fixed frozen: they
   are confidence SCALERS on the gate/history decision (a multiplicative
   tilt), so they ride the decision structure rather than shape it —
   and their right range depends on the confidence distribution Stage C
   calibrated. Seeded from the Stage C winner at weight 0 (inert); a
   today kernel with no source data on the study's frames gets no
   coordinate (every candidate would tie its seed — pure spend). Each
   moves in the same closed level vocabulary; the custom rules ride the
   Stage A gate as a family and get no Stage B coordinate (a today-only
   family is never accumulated).
"""
from __future__ import annotations

import math
import random
from typing import Callable, Dict, List, Optional, Tuple

from strategy.factors_and_algos._kernel.config import (
    KernelParams,
    LagKernelCfg,
)
from strategy.factors_and_algos._kernel.data_definitions import (
    AMPLIFY_LEVELS,
    HISTORY_LAGS,
    KERNEL_WEIGHT_LEVELS,
    STAGE_AMPLIFY,
    STAGE_BASELINE,
    STAGE_GATE,
    STAGE_HISTORY,
    STAGE_TODAY,
    TODAY_KERNELS,
    TODAY_ONLY_FAMILIES,
)
from strategy.factors_and_algos._kernel.train.evaluate import (
    KernelStudy,
    grade,
)

#: The decay levels (the ``decay`` arrangement's λ coordinate).
DECAY_LEVELS: Tuple[float, ...] = (0.5, 0.75, 0.9, 1.0)

#: A coordinate: (kind, key) where kind ∈ gate | lag | amplify | decay
#: | today and key is the family (gate / lag), the today kernel's name
#: (today) or None (amplify / decay).
Coordinate = Tuple[str, Optional[str]]

ARRANGEMENTS: Tuple[str, ...] = ("free", "shared", "decay")


# ---------------------------------------------------------------------------
# The kernel space — coordinates + candidate values per arrangement
# ---------------------------------------------------------------------------
class KernelSpace:
    """The search space of one arrangement over the study's families.

    Evaluates and persists the FREE kernel shape; the arrangement only
    decides which coordinates exist and how a coordinate's value maps
    into the kernel draft.
    """

    def __init__(
        self,
        families: List[str],
        arrangement: str = "free",
        today_available: Tuple[str, ...] = TODAY_KERNELS,
    ):
        if arrangement not in ARRANGEMENTS:
            raise ValueError(
                f"unknown arrangement '{arrangement}' — "
                f"one of {list(ARRANGEMENTS)}")
        unknown = [k for k in today_available if k not in TODAY_KERNELS]
        if unknown:
            raise ValueError(
                f"unknown today kernel(s) {unknown} — one of {list(TODAY_KERNELS)}")
        self.families = sorted(families)
        self.arrangement = arrangement
        #: The families the history kernels may ACCUMULATE — every family
        #: but the today-only ones (the custom rules ride the gate only).
        self.accumulated: List[str] = [
            f for f in self.families if f not in TODAY_ONLY_FAMILIES]
        #: The today kernels the study has source data for — the only
        #: ones that get a coordinate (the position kernel always has:
        #: it is the strategy's own book).
        self.today_available: Tuple[str, ...] = tuple(
            k for k in TODAY_KERNELS if k in today_available)
        #: Coordinates in a stable canonical order (the sweep shuffles).
        self.coordinates: List[Coordinate] = [("gate", f) for f in families]
        if arrangement == "free":
            self.coordinates += [
                ("lag", f"{lag}:{f}")
                for lag in HISTORY_LAGS for f in self.accumulated
            ]
        elif arrangement == "shared":
            self.coordinates += [("lag", f"shared:{f}") for f in self.accumulated]
        else:  # decay
            self.coordinates += [("lag", f"shared:{f}") for f in self.accumulated]
            self.coordinates.append(("decay", None))
        self.coordinates.append(("amplify", None))
        self.coordinates += [("today", name) for name in self.today_available]

    # ------------------------------------------------------------------
    # Baselines
    # ------------------------------------------------------------------
    def naive_gate_only(self) -> KernelParams:
        """The production default: the naive gate (every family 1.0),
        history OFF — today's equal-weight blend, no temporal memory."""
        return KernelParams(gate={f: 1.0 for f in self.families},
                            history=[], amplify=1.0)

    def naive_full(self) -> KernelParams:
        """The full-naive kernel: naive gate + every (lag, family) at
        unit weight + amplification 1.0 — the unshaped temporal sum. The
        lag kernels cover the accumulated families only (a today-only
        family is never accumulated); the today kernels stay inert."""
        return KernelParams(
            gate={f: 1.0 for f in self.families},
            history=[LagKernelCfg(lag=lag, weights={f: 1.0 for f in self.accumulated})
                     for lag in HISTORY_LAGS],
            amplify=1.0,
        )

    def space_size(self) -> int:
        """The categorical space the arrangement spans (formal — the
        sweep visits a fraction of it)."""
        n = len(self.families)
        accumulated = len(self.accumulated)
        today = len(self.today_available)
        levels = len(KERNEL_WEIGHT_LEVELS)
        amp_levels = len(AMPLIFY_LEVELS)
        if self.arrangement == "free":
            return (levels ** (n + 5 * accumulated + today)) * amp_levels
        if self.arrangement == "shared":
            return (levels ** (n + accumulated + today)) * amp_levels
        return (
            (levels ** (n + accumulated + today))
            * amp_levels
            * len(DECAY_LEVELS)
        )

    # ------------------------------------------------------------------
    # Coordinate reads / writes on a draft
    # ------------------------------------------------------------------
    @staticmethod
    def _today_weight(draft: KernelParams, name: str) -> float:
        """One today kernel's weight on the draft."""
        if name == "valuation":
            return draft.valuation.weight
        if name == "risk":
            return draft.risk.weight
        return draft.position.weight

    @staticmethod
    def _set_today_weight(draft: KernelParams, name: str, value: float) -> None:
        """Set one today kernel's weight on the draft."""
        if name == "valuation":
            draft.valuation.weight = value
        elif name == "risk":
            draft.risk.weight = value
        else:
            draft.position.weight = value

    def get(self, draft: KernelParams, coord: Coordinate) -> float:
        kind, key = coord
        if kind == "gate":
            return draft.gate.get(key, 0.0)
        if kind == "amplify":
            return draft.amplify
        if kind == "today":
            return self._today_weight(draft, key)
        if kind == "decay":
            return self._decay_of(draft)
        lag_key, family = key.split(":", 1)
        if lag_key == "shared":
            if self.arrangement == "decay":
                # The decay draft's base is its lag-1 row (the λ^(k-1)
                # shape means the lag rows DIVERGE — a shared read must
                # return the base weight, not fail the equal-shape
                # probe).
                return (draft.history[0].weights.get(family, 0.0)
                        if draft.history else 0.0)
            kernel = self._shared_kernel(draft)
            return kernel.weights.get(family, 0.0) if kernel else 0.0
        lag = int(lag_key)
        for k in draft.history:
            if k.lag == lag:
                return k.weights.get(family, 0.0)
        return 0.0

    def candidates(self, coord: Coordinate, current: float) -> List[float]:
        """The coordinate's candidate values ≠ current (the level
        vocabulary; the decay coordinate uses DECAY_LEVELS)."""
        kind, _ = coord
        levels = DECAY_LEVELS if kind == "decay" else (
            AMPLIFY_LEVELS if kind == "amplify" else KERNEL_WEIGHT_LEVELS)
        return [v for v in levels if abs(v - current) > 1e-9]

    def set(self, draft: KernelParams, coord: Coordinate, value: float)\
            -> None:
        kind, key = coord
        if kind == "gate":
            draft.gate[key] = value
            return
        if kind == "amplify":
            draft.amplify = value
            return
        if kind == "today":
            self._set_today_weight(draft, key, value)
            return
        if kind == "decay":
            self._apply_decay(draft, value)
            return
        lag_key, family = key.split(":", 1)
        if lag_key != "shared":
            lag = int(lag_key)
            for k in draft.history:
                if k.lag == lag:
                    k.weights[family] = value
                    return
            draft.history.append(
                LagKernelCfg(lag=lag, weights={family: value}))
            draft.history.sort(key=lambda k: k.lag)
            return
        if self.arrangement == "decay":
            # Edit the lag-1 BASE weights, then re-apply the current λ —
            # the decay shape stays exact after every base edit.
            self._ensure_lag_rows(draft)
            draft.history[0].weights[family] = value
            self._apply_decay(draft, self._decay_of(draft))
            return
        # shared arrangement: every lag row carries the same weights.
        kernel = self._shared_kernel(draft)
        if kernel is None:
            self._ensure_lag_rows(draft)
            kernel = draft.history[0]
        kernel.weights[family] = value
        self._spread_shared(draft, kernel)

    # ------------------------------------------------------------------
    # Shared / decay bookkeeping (free-form reads stay exact)
    # ------------------------------------------------------------------
    def _ensure_lag_rows(self, draft: KernelParams) -> None:
        """Guarantee the draft carries one (all-zero) row per lag 1..5,
        sorted — the shape every shared/decay edit assumes."""
        have = {k.lag: k for k in draft.history}
        draft.history = [
            have.get(lag) or LagKernelCfg(lag=lag, weights={})
            for lag in HISTORY_LAGS
        ]

    def _shared_kernel(self, draft: KernelParams) -> Optional[LagKernelCfg]:
        """The lag-1 kernel when all five lag rows carry the SAME
        weights (a shared draft); None when they diverge (a free or
        decay-shaped draft)."""
        if not draft.history or len(draft.history) != len(HISTORY_LAGS):
            return None
        first = draft.history[0]
        for k in draft.history[1:]:
            if k.lag == first.lag or k.weights != first.weights:
                return None
        return first

    def _spread_shared(self, draft: KernelParams,
                       kernel: LagKernelCfg) -> None:
        """Copy the shared kernel's weights onto every lag row."""
        for k in draft.history:
            if k.lag != kernel.lag:
                k.weights = dict(kernel.weights)

    def _decay_of(self, draft: KernelParams) -> float:
        """λ back-solved from a decay-shaped draft: the lag-2 / lag-1
        weight ratio of the first family with a non-zero pair, snapped
        to the nearest decay level (float dust from λ products
        included); 1.0 when unshaped."""
        if not draft.history or len(draft.history) != len(HISTORY_LAGS):
            return 1.0
        first = draft.history[0]
        second = next(
            (k for k in draft.history if k.lag == 2), None)
        if second is None:
            return 1.0
        for f, w1 in first.weights.items():
            if w1 <= 0.0:
                continue
            w2 = second.weights.get(f, 0.0)
            if abs(w2 - w1) <= 1e-9:
                return 1.0
            if w2 > 0.0:
                ratio = w2 / w1
                return min(DECAY_LEVELS, key=lambda v: abs(v - ratio))
        return 1.0

    def _apply_decay(self, draft: KernelParams, lam: float) -> None:
        """Reshape every lag row to λ^(k-1) × the lag-1 weights."""
        self._ensure_lag_rows(draft)
        base = dict(draft.history[0].weights)
        draft.history = [
            LagKernelCfg(
                lag=lag,
                weights={f: w * (lam ** (lag - 1)) for f, w in base.items()},
            )
            for lag in HISTORY_LAGS
        ]

    def freeze(self, draft: KernelParams) -> KernelParams:
        """A materialized copy of the draft (rounded to the level
        vocabulary — the decay arrangement's λ^(k-1) products land on
        non-vocabulary values by design; the schema accepts any finite
        non-negative float, the LEVELS vocabulary is the SEARCH's
        vocabulary)."""
        return draft.model_copy(deep=True)


# ---------------------------------------------------------------------------
# The hierarchical staged sweep
# ---------------------------------------------------------------------------
#: The four stages' titles (the log faces + the report's ``stages``
#: blocks, keyed by the stage's name).
STAGE_TITLES: Dict[str, str] = {
    "gate": "Stage A — family selection (gate)",
    "history": "Stage B — temporal structure (history)",
    "amplify": "Stage C — amplification",
    "today": "Stage D — today kernels (valuation / risk / position)",
}

#: The stages in optimization order (the report's ``stages`` blocks and
#: the budget shares follow it).
STAGE_ORDER: Tuple[str, ...] = ("gate", "history", "amplify", "today")

#: The per-stage coordinate kinds (a coordinate's ``kind`` is the first
#: element of its :data:`Coordinate` tuple).
STAGE_KINDS: Dict[str, Tuple[str, ...]] = {
    "gate": ("gate",),
    "history": ("lag", "decay"),
    "amplify": ("amplify",),
    "today": ("today",),
}

#: The stages' log letters (the trial labels' leading A / B / C / D).
STAGE_LETTER: Dict[str, str] = {
    "gate": "A",
    "history": "B",
    "amplify": "C",
    "today": "D",
}

#: The stage codes the trial ledger stores (label_dim domain
#: ``training_stage``).
STAGE_CODES: Dict[str, int] = {
    "gate": STAGE_GATE,
    "history": STAGE_HISTORY,
    "amplify": STAGE_AMPLIFY,
    "today": STAGE_TODAY,
}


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
    stages_left)``) — sound for three stages of similar size, wrong for
    four: a stage's natural demand is ``sweeps × 3 × its coordinates``,
    and the stages differ by an order of magnitude (14 families: Stage A
    42 evals per sweep, Stage B 210, Stage C 6, Stage D 9). Run #151
    (2026-12-12) stopped Stage B mid-sweep at 159 of its 210 first-sweep
    evals — 17 of 70 coordinates never visited, in a shuffled order —
    while 143 of the 400 budgeted evals went unspent, because the small
    stages cannot spend an equal share and an unused share only rolls
    FORWARD. Now a stage's cap is the smaller of its full demand
    (``max_sweeps × sweep``) and the larger of (what is left minus a
    RESERVE of one full sweep for every later stage) and (an equal share
    of what is left): a sufficient budget is allocated by demand, a
    too-small one degrades to equal shares with every stage still funded
    (the first form of this rule starved Stages C / D outright when
    Stage B's first sweep did not fit). The last active stage takes
    everything left. A single-coordinate stage runs ONE sweep: it tries
    every alternative against the same context, so a second pass could
    only repeat them.
    """

    def __init__(
        self,
        study: KernelStudy,
        space: KernelSpace,
        seed: Optional[int] = None,
        max_sweeps: int = 3,
        max_evals: int = 400,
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
    def _evaluate(self, draft: KernelParams, label: str,
                  stage: int = STAGE_BASELINE) -> dict:
        """Grade a draft on the in-sample span; buffer the trial row."""
        cfg = self.space.freeze(draft)
        trial_no = len(self.trial_records)
        if self.capture_trial_paths:
            bundle, pooled = grade(self.study, cfg, segment="is",
                                   capture_pooled=True, search=True)
            self.trial_returns[trial_no] = pooled
        else:
            bundle = grade(self.study, cfg, segment="is", search=True)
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

    @staticmethod
    def _coord_label(coord: Coordinate, value: float) -> str:
        """One candidate's log face — ``A s1 gate[macd]=0`` style (the
        decay coordinate alone reads as λ; the amplify coordinate has
        no key)."""
        kind, key = coord
        if kind == "decay":
            what = "decay λ"
        elif key is not None:
            what = f"{kind}[{key}]"
        else:
            what = kind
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
        skip_reason: str = "the arrangement has no such coordinates",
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
        for sweep in range(1, sweeps + 1):
            if self.n_evals >= budget_end:
                self._log_line(f"    stage budget reached mid-sweep — "
                               f"stopping the stage")
                break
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
                for value in space.candidates(coord, current):
                    if self.n_evals >= budget_end:
                        # The cap is exact: a coordinate's alternatives
                        # stop mid-way when the budget lands inside it
                        # (checking only between coordinates let a stage
                        # overshoot by up to alternatives − 1 evals —
                        # 402 evaluated on a 400 budget, run #154).
                        self._log_line(f"        budget reached inside "
                                       f"{self._coord_label(coord, value)} "
                                       f"— stopping the stage")
                        break
                    trial = space.freeze(draft)
                    space.set(trial, coord, value)
                    bundle = self._evaluate(
                        trial,
                        f"{STAGE_LETTER[name]} s{sweep} "
                        f"{self._coord_label(coord, value)}",
                        stage=stage,
                    )
                    summary["n_evals"] += 1
                    if bundle["loss"] < best_bundle["loss"] - 1e-9:
                        # STRICT improvement only — a tie keeps the
                        # current value (the anti-churn rule).
                        best_bundle = bundle
                        draft = trial
                        self._current_trial_no = \
                            self.trial_records[-1]["trial_no"]
                        summary["n_committed"] += 1
                        changed += 1
                        self._log_line(
                            f"      → improved (loss "
                            f"{bundle['loss']}); committed")
            if not changed:
                self._log_line(f"    sweep {sweep}: no coordinate improved "
                               f"— the stage reached a sweep-local optimum")
                break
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
        """True when every family sits at the unit gate weight (the
        draft the Stage-B naive-history seed would duplicate)."""
        return all(abs(draft.gate.get(f, 0.0) - 1.0) <= 1e-9
                   for f in self.space.families)

    # ------------------------------------------------------------------
    def run(self) -> dict:
        """Baselines → Stage A (gate) → Stage B (history) → Stage C
        (amplify) → Stage D (today kernels). Returns the outcome: the
        winning draft (the last stage's output) + its IS bundle + the
        baselines' bundles + the per-stage summaries."""
        space = self.space
        self._log_line(f"  baselines: naive gate-only (the production "
                       f"default) + full-naive kernel")
        gate_bundle = self._evaluate(space.naive_gate_only(),
                                     "baseline gate-only naive")
        full_bundle = self._evaluate(space.naive_full(),
                                     "baseline full-naive kernel")

        stages: Dict[str, dict] = {}
        # The stages that actually carry coordinates share the budget
        # left after the baselines (a stage with nothing to sweep — an
        # arrangement without its coordinates, a study without a today
        # kernel's source data — takes no share).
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
            for coord in space.coordinates:
                if coord[0] in STAGE_KINDS["history"]:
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
        # Stage C — the amplification alone, gate + history frozen.
        # ------------------------------------------------------------------
        draft, bundle_c, stages["amplify"] = self._stage(
            "amplify",
            [c for c in space.coordinates if c[0] in STAGE_KINDS["amplify"]],
            draft,
            bundle_b,
            "Stage B winner",
            STAGE_AMPLIFY,
            budget_end=self._stage_budget_end("amplify", active),
        )

        # ------------------------------------------------------------------
        # Stage D — the today kernels (valuation / risk / position)
        # alone, everything the earlier stages fixed frozen. Seeded from
        # the Stage C winner at weight 0 (inert): a today kernel ships
        # only on a strict in-sample improvement.
        # ------------------------------------------------------------------
        draft, _, stages["today"] = self._stage(
            "today",
            [c for c in space.coordinates if c[0] in STAGE_KINDS["today"]],
            draft,
            bundle_c,
            "Stage C winner (today kernels inert)",
            STAGE_TODAY,
            budget_end=self._stage_budget_end("today", active),
            skip_reason=("no today kernel has source data on this study's "
                         "frames"),
        )

        winner = self.trial_records[self._current_trial_no]
        # The evaluation memo's tally (report-only): how many search
        # evaluations reproduced a decision column already graded.
        memo = {"hits": int(self.study.memo_hits),
                "misses": int(self.study.memo_misses)}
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
            "baselines": {
                "gate_only": gate_bundle,
                "full_naive": full_bundle,
            },
            "stages": stages,
            "memo": memo,
            "n_evals": self.n_evals,
            "n_coordinates": len(space.coordinates),
            "space_size": space.space_size(),
        }

    # ------------------------------------------------------------------
    def _active_stages(self) -> List[str]:
        """The stages (in :data:`STAGE_ORDER`) that carry at least one
        coordinate in this arrangement / study."""
        return [
            name for name in STAGE_ORDER
            if any(c[0] in STAGE_KINDS[name] for c in self.space.coordinates)
        ]

    def _stage_budget_end(self, name: str, active: List[str]) -> int:
        """The evaluation index stage ``name`` may spend up to — its
        DEMAND, never less than a fair share:

            cap = min(sweeps × sweep, max(remaining − reserve, share))

        ``sweep`` is the stage's own first-sweep cost (every alternative
        of each of its coordinates), ``reserve`` one full sweep for each
        LATER stage (the least each can use, so a big Stage B cannot
        starve the stages after it), ``share`` an equal division of what
        is left across the stages still to run. A sufficient budget is
        allocated by demand (the small stages cannot spend an equal
        share); a too-small one degrades to equal shares with every
        stage still funded. The last active stage takes everything left;
        a stage with no coordinates takes nothing."""
        if name not in active:
            return self.n_evals
        index = active.index(name)
        remaining = self.max_evals - self.n_evals
        if remaining <= 0:
            return self.n_evals
        stages_left = len(active) - index
        if stages_left == 1:
            return self.max_evals
        sweep = self._sweep_size(name)
        reserve = sum(self._sweep_size(later)
                      for later in active[index + 1:])
        share = math.ceil(remaining / stages_left)
        cap = min(self.max_sweeps * sweep, max(remaining - reserve, share))
        return self.n_evals + min(cap, remaining)

    def _sweep_size(self, name: str) -> int:
        """Evaluations one full sweep of the stage costs: every
        alternative of each of its coordinates (3 per weight coordinate,
        6 for the amplification)."""
        kinds = STAGE_KINDS[name]
        return sum(
            len(self.space.candidates((kind, None), -1.0)) - 1
            for kind, _ in self.space.coordinates if kind in kinds
        )


__all__ = [
    "ARRANGEMENTS",
    "CoordinateSweepSearch",
    "DECAY_LEVELS",
    "KernelSpace",
    "STAGE_CODES",
    "STAGE_KINDS",
    "STAGE_LETTER",
    "STAGE_ORDER",
    "STAGE_TITLES",
]
