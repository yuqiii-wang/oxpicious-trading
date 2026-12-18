"""The CONTINUOUS kernels — three rule kinds over every dim.

Two KINDS of kernel read two kinds of input (2026-12-14, user-directed
"only custom and short term movs signals have actions, the valuation,
risk and position three kernels are designed to process continuous
data"). The EVENT kernels read the signals' sparse events — the gate at
t, the history's lagged day readings (:mod:`..._kernel.pipeline`). The
CONTINUOUS kernels each process a CONTINUOUS series — a dense daily
reading — and only ever SCALE a decision the gate already fired.

EVERY DIM IS A RULE (2026-12-14, user-directed "refactor CONTINUOUS
KERNELS to that every dim is mapped to a rule, e.g., pe as a dim, pe
ratio another dim"). The three kernels are the three RULE KINDS; each
is instantiated once per DIM of its series the scope carries — every
valuation curve, every risk curve, the position
(:mod:`strategy.factors_and_algos._kernel.sources`) — and every dim has
its own weight:

    valuation   cheapness[t]  a valuation curve's own-history
                              percentile rank mapped to [-1, 1]
                              (+1 = cheapest)        tilt = +w · cheapness
    risk        risk[t]       a risk curve's own-history percentile
                              rank mapped to [-1, 1]
                              (+1 = the risk end)     tilt = -w · risk
    position    level[t]      the reference book's held position against
                              its rolling reference, [-1, 1]
                              (-1 = empty, +1 = full)
                                                     tilt = w · min(level, 0)

THE POSITION DIM READS ITS LIGHT SIDE ONLY (2026-12-15, user-directed
"Correct position kernel" on the skill's Part 35 record): a book below
the middle of its rolling range scales a BUY DOWN and a SELL UP; a heavy
book (``level ≥ 0``) adds nothing. It was ``-w · level`` on both sides
(a light book amplified the BUY, a heavy one clamped it) — measured the
wrong way round on 493 indices in both eras. The level is read off the
UN-SCALED walk (:mod:`strategy.factors_and_algos._kernel.position`).

A dim at weight 0 is inert (the default). A positive tilt favours
HOLDING: a BUY is scaled by ``1 + tilt``, a SELL by ``1 - tilt``,
clamped to ``[conf_threshold, 100]`` on the gate's own side.

GATE CONTROL / AMPLIFICATION-ONLY (2026-12-14, user-directed "the gate
kernel has the ultimate control over if a signal should be triggered"):
a continuous kernel never fires a decision, never flips its side and
never cancels one (the pipeline's invariants I1–I4).

The kernels read TODAY only (2026-12-13, user-directed "only Today") —
never a lag. The position dim's score is ENDOGENOUS: the book the engine
itself would hold entering the bar with this dim inert — the reference
book the walk keeps while it scales the decisions
(:class:`PositionTrack`).

cudf note (cudf-dtypes): ONE whole-frame HOST core — the rank columns
unwrap once via ``host_array`` and the score arithmetic is plain float64
numpy in the SAME operation order the compiled twin applies
(:func:`strategy.factors_and_algos._kernel.numba_kernels.blend_segment_njit`):
the dims' tilts accumulate in REGISTRY order.
The trainer's array cache scores its packed rank arrays through the same
static helpers, so one scoring implementation serves both paths.
"""
from __future__ import annotations

import logging
from typing import ClassVar, Dict, List, NamedTuple, Optional, Tuple

import numpy as np
import pandas as pd

from _common.df_utils import host_array

from strategy.factors_and_algos._kernel.config import KernelParams
from strategy.factors_and_algos._kernel.data_definitions import (
    EVIDENCE_DP,
    SCORE_COL_PREFIX,
)
from strategy.factors_and_algos._kernel.position import PositionTrack
from strategy.factors_and_algos._kernel.sources import (
    HIGH_IS_CHEAP,
    POSITION_FAMILY,
    RISK_FAMILY,
    VALUATION_FAMILY,
    ContinuousDimSpec,
    dim_of,
)

logger = logging.getLogger(__name__)


def score_col(name: str) -> str:
    """The frame evidence column of one dim's score (its name's dots
    become underscores)."""
    return SCORE_COL_PREFIX + name.replace(".", "_")


def _default_min_holding_period() -> int:
    """The strategy's own SELL gate when a caller names none (the
    collector always passes the run's value; the default is the
    trading-layer constant)."""
    from strategy.singleton_trading import STRATEGY_PARAMS

    return int(STRATEGY_PARAMS["min_holding_period"])


class ContinuousInputs:
    """What the continuous kernels read on one blend: the unified frame
    (sorted by (code, date)), its column set (a dim whose rank column is
    not on it reads neutral) and the frame's per-code group ids."""

    __slots__ = ("frame", "columns", "code_ids")

    def __init__(
        self,
        frame: pd.DataFrame,
        columns,
        code_ids: np.ndarray,
    ) -> None:
        self.frame = frame
        self.columns = columns
        self.code_ids = code_ids


class ContinuousKernel:
    """Base of the continuous kernels — one DIM's rule: a weight and the
    signed TILT it turns its own score into.

    ``direction`` is the sign convention — +1: a HIGH score favours
    holding (scales the BUY up and the SELL down); -1: a HIGH score
    favours reducing. The tilt is ``direction × weight × score`` in that
    exact operation order (the compiled twin computes the same chain).
    The position dim is the exception — its rule is the light side only
    (:class:`PositionKernel`; :func:`dim_tilt` is the one arithmetic the
    evidence builder applies to every dim)."""

    direction: ClassVar[float]

    __slots__ = ("name", "weight")

    def __init__(self, name: str, weight: float) -> None:
        self.name = name
        self.weight = float(weight)

    @property
    def is_live(self) -> bool:
        """True when the kernel carries weight (it scales decisions)."""
        return self.weight > 0.0

    def score(self, inputs: ContinuousInputs) -> Optional[np.ndarray]:
        """The kernel's continuous series read off the frame at each row,
        [-1, 1] (0 = no reading). None when the kernel is inert or its
        series was not fetched. The position kernel's series is
        endogenous — its level comes out of the book walk instead, so it
        returns None here."""
        return None

    def tilt(self, score: np.ndarray) -> np.ndarray:
        """The kernel's signed tilt per row."""
        return self.direction * self.weight * score


class _CurveKernel(ContinuousKernel):
    """A dim over ONE fetched curve: its as-of rank column read off the
    frame and mapped by the family's rule."""

    __slots__ = ("rank_col",)

    def __init__(self, name: str, weight: float, rank_col: str) -> None:
        super().__init__(name, weight)
        self.rank_col = rank_col

    def score_of(self, rank: np.ndarray) -> np.ndarray:
        """The family's rule on the dim's own rank array ([-1, 1])."""
        raise NotImplementedError

    def score(self, inputs: ContinuousInputs) -> Optional[np.ndarray]:
        if not self.is_live or self.rank_col not in inputs.columns:
            return None
        rank = host_array(
            inputs.frame[self.rank_col]).astype(np.float64, copy=False)
        return self.score_of(rank)


class ValuationKernel(_CurveKernel):
    """The VALUATION rule — cheapness: cheap encourages the BUY and
    discourages the SELL, dear the other way. One kernel per valuation
    dim; each curve's own rank column carries its curve, so a kernel can
    never score a different curve under the wrong cheapness sign."""

    direction: ClassVar[float] = 1.0

    __slots__ = ("valuation_type",)

    def __init__(self, name: str, weight: float, valuation_type: int,
                 rank_col: str) -> None:
        super().__init__(name, weight, rank_col)
        self.valuation_type = int(valuation_type)

    @staticmethod
    def score_rank(rank: np.ndarray, valuation_type: int) -> np.ndarray:
        """The cheapness of a valuation curve's own-history rank array:
        [-1, 1] with the curve's CHEAP end high (+1 = cheapest — which
        end that is depends on the curve), a missing reading 0."""
        score = ((2.0 * rank - 1.0) if valuation_type in HIGH_IS_CHEAP
                 else (1.0 - 2.0 * rank))
        return np.clip(np.where(np.isnan(score), 0.0, score), -1.0, 1.0)

    def score_of(self, rank: np.ndarray) -> np.ndarray:
        return self.score_rank(rank, self.valuation_type)


class RiskKernel(_CurveKernel):
    """The RISK rule — the curve's high end discourages the BUY and
    encourages the SELL, its low end the other way. One kernel per risk
    dim."""

    direction: ClassVar[float] = -1.0

    @staticmethod
    def score_rank(rank: np.ndarray) -> np.ndarray:
        """The risk of a risk curve's own-history rank array: [-1, 1]
        (+1 = the curve's risk end), a missing reading 0."""
        score = 2.0 * rank - 1.0
        return np.clip(np.where(np.isnan(score), 0.0, score), -1.0, 1.0)

    def score_of(self, rank: np.ndarray) -> np.ndarray:
        return self.score_rank(rank)


class PositionKernel(ContinuousKernel):
    """The POSITION rule — THE LIGHT SIDE ONLY (2026-12-15): a book
    below the middle of its rolling range (the strategy has been net
    selling) scales the BUY DOWN and the SELL UP; a heavy book adds
    nothing. Its score is the REFERENCE book's level against its rolling
    reference — the book the engine would hold with this dim inert,
    kept by the walk that scales the decisions (the level at bar t is
    read entering t). The one dim of its family. Its tilt is
    ``weight × min(level, 0)`` — computed inside the walk, never through
    ``direction`` (the sign named here is its active side's)."""

    direction: ClassVar[float] = 1.0

    __slots__ = ("window",)

    def __init__(self, name: str, weight: float, window: int) -> None:
        super().__init__(name, weight)
        self.window = int(window)

    def walk(
        self,
        inputs: ContinuousInputs,
        base: np.ndarray,
        exogenous_tilt: np.ndarray,
        *,
        threshold: float,
        min_holding_period: Optional[int],
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Walk the frame's fired bars keeping the REFERENCE book and
        scale each decision by the exogenous tilt plus this dim's own
        light-side term. Returns ``(total tilt, level, confidence)`` —
        the total tilt per row (0 where nothing fires), the reference
        book's level read at each fired tradable bar (NaN elsewhere) and
        the scaled confidence."""
        if min_holding_period is None:
            min_holding_period = _default_min_holding_period()
        return PositionTrack(self.weight, self.window).run_arrays(
            base, exogenous_tilt,
            PositionTrack.tradable_mask(inputs.frame), inputs.code_ids,
            conf_threshold=threshold,
            min_holding_period=min_holding_period,
        )


def dim_score(spec: ContinuousDimSpec, rank: np.ndarray) -> np.ndarray:
    """A curve dim's score off its rank array — the ONE scoring the
    reference blend (:meth:`_CurveKernel.score`) and the trainer's array
    cache both use."""
    if spec.family == VALUATION_FAMILY:
        return ValuationKernel.score_rank(rank, int(spec.valuation_type))
    if spec.family == RISK_FAMILY:
        return RiskKernel.score_rank(rank)
    raise ValueError(f"{spec.name} is not a curve dim")


def kernel_of(spec: ContinuousDimSpec, weight: float,
              position_window: int) -> ContinuousKernel:
    """One dim's kernel — the rule its family names, weighted."""
    if spec.family == VALUATION_FAMILY:
        return ValuationKernel(spec.name, weight, spec.valuation_type,
                               spec.rank_col)
    if spec.family == RISK_FAMILY:
        return RiskKernel(spec.name, weight, spec.rank_col)
    return PositionKernel(spec.name, weight, position_window)


def dim_tilt(spec: ContinuousDimSpec, weight: float, score: float) -> float:
    """A dim's TILT at one bar from its score and weight — the ONE
    arithmetic the reason builder's evidence applies per dim. A curve
    dim: ``direction × weight × score``; the position dim: its light
    side only, ``weight × min(score, 0)`` (a heavy book adds nothing)."""
    if spec.family == POSITION_FAMILY:
        return weight * (score if score < 0.0 else 0.0)
    return spec.direction * weight * score


class ContinuousOutcome(NamedTuple):
    """What the continuous kernels did on one blend.

    ``scores`` holds every live dim's score per row under its name (a
    curve's [-1, 1] reading, 0 where it had none; the position dim's
    level at the fired bars, NaN elsewhere); ``tilt`` the TOTAL today
    tilt — the curve dims' weighted sum plus the position dim's
    light-side term (the curve sum alone when the position dim is
    inert); ``scale`` the factor ACTUALLY applied to each fired decision
    (0 elsewhere)."""

    confidence: np.ndarray
    scale: np.ndarray
    scores: Dict[str, np.ndarray]
    tilt: np.ndarray


class ContinuousKernelBank:
    """The continuous kernels of one blend, built from the kernel
    configuration: one kernel per LIVE dim, in registry order (the order
    the compiled twin accumulates too — whatever order the payload lists
    its dims in). The bank reads each dim's series, sums the tilts and
    scales the fired decisions (the blend's stage 4). A dim the registry
    does not know reads inert, logged once per bank."""

    def __init__(self, cfg: KernelParams) -> None:
        kernels: List[Tuple[int, ContinuousKernel]] = []
        for dim in cfg.live_dims():
            spec = dim_of(dim.name)
            if spec is None:
                logger.warning(
                    "[kernel] continuous dim '%s' is not a registered dim "
                    "— inert", dim.name)
                continue
            kernels.append((spec.index, kernel_of(
                spec, dim.weight, cfg.position_window)))
        kernels.sort(key=lambda item: item[0])
        self.kernels: List[ContinuousKernel] = [k for _, k in kernels]
        self.position: Optional[PositionKernel] = next(
            (k for k in self.kernels if isinstance(k, PositionKernel)), None)
        #: The curve dims — their series is read off the frame.
        self.curve_kernels: List[_CurveKernel] = [
            k for k in self.kernels if isinstance(k, _CurveKernel)]

    def is_active(self) -> bool:
        """True when at least one dim carries weight."""
        return bool(self.kernels)

    def apply(
        self,
        inputs: ContinuousInputs,
        base: np.ndarray,
        *,
        threshold: float,
        min_holding_period: Optional[int],
    ) -> ContinuousOutcome:
        """Scale the gate/history decisions ``base`` (non-zero on the
        fired bars only) by the dims' tilt — the curve dims' weighted
        sum, plus the position dim's light-side term when it is live. A
        BUY is scaled by ``1 + tilt``, a SELL by ``1 - tilt``, kept
        inside ``[threshold, 100]`` on the gate's own side."""
        n = base.shape[0]
        scores: Dict[str, np.ndarray] = {}
        tilt: Optional[np.ndarray] = None
        for kernel in self.curve_kernels:
            score = kernel.score(inputs)
            if score is None:
                continue
            scores[kernel.name] = score
            term = kernel.tilt(score)
            tilt = term if tilt is None else tilt + term
        if tilt is None:
            tilt = np.zeros(n, dtype=np.float64)

        if self.position is not None:
            tilt, level, confidence = self.position.walk(
                inputs, base, tilt, threshold=threshold,
                min_holding_period=min_holding_period)
            scores[self.position.name] = level
        else:
            sign = (base > 0.0).astype(np.float64) \
                - (base < 0.0).astype(np.float64)
            scaled = np.clip(base * (1.0 + sign * tilt), -100.0, 100.0)
            confidence = _clamp_to_gate(base, scaled, threshold)

        fired = base != 0.0
        scale = np.zeros(n, dtype=np.float64)
        scale[fired] = np.abs(confidence[fired]) / np.abs(base[fired])
        return ContinuousOutcome(
            confidence=confidence,
            scale=np.round(scale, EVIDENCE_DP),
            scores=scores,
            tilt=tilt,
        )


def _clamp_to_gate(base: np.ndarray, scaled: np.ndarray,
                   threshold: float) -> np.ndarray:
    """Keep a scaled decision on its gate's side and INSIDE
    ``[threshold, 100]`` (invariants I2 / I3): an off-side value (a
    huge tilt) and anything the dampening pushed under the dust
    threshold both settle at the threshold on the gate's side."""
    sign = (base > 0.0).astype(np.float64) - (base < 0.0).astype(np.float64)
    same_side = (((scaled > 0.0) & (base > 0.0))
                 | ((scaled < 0.0) & (base < 0.0)))
    magnitude = np.where(same_side, np.abs(scaled), 0.0)
    np.maximum(magnitude, threshold, out=magnitude)
    return sign * magnitude


__all__ = [
    "ContinuousInputs",
    "ContinuousKernel",
    "ContinuousKernelBank",
    "ContinuousOutcome",
    "PositionKernel",
    "RiskKernel",
    "ValuationKernel",
    "dim_score",
    "dim_tilt",
    "kernel_of",
    "score_col",
]
