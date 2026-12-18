"""THE WALK-FORWARD PROTOCOL of the kernel trainer (2026-12-16).

User-directed, the protocol itself: "refactor the training that starting
from having accumulated history data for 5 years, then start making
prediction of next 20d for buy/sell, then, do incremental by 20d forward
that e.g., with [5] year + 20d to test next 20d, then [5] year + 40d to
test next next [20d], etc, study what this means to OOS and IS, the
refactor the test rather than next making prediction to next more than 1
year as a whole; then do a exponential decaying weights where the most
recent test results are heavier, while just the earliest 5 year is the
lightest ... for the training is much heavier now, ensure GPU usage by
numba and cudf, and since the data is ok a rolling nature, ensure only
the incremental is added rather than whole dataset re-computation".
User-directed, the same day's RESHAPE: "only 4 future steps by a stride
of 60d, a total of 240d, for the lookback implement a min of 5 years,
then extend to a max 8 years, earlier than 8 years can just forget the
data".

THE FOLDS. The former protocol cut ONE holdout off the end (the last 20 %
— more than a year on the test indices) and tested the winner on it as a
whole. The walk-forward replaces it with a sequence of 60-row TEST
BLOCKS (``block_rows`` — 60 since the 2026-12-16 resources study: the
same gate verdicts at ~40 % of the training compute; 20 was the original
stride) — and, reshaped the same day, only ``n_blocks`` (4) of them,
anchored at the LATEST bar: the boundaries ``axis_len - k * block_rows``
for ``k = n_blocks .. 1`` then the axis end — a total of 240 trading
rows. Fold ``k`` (``k = 0 .. K-1``) trains on the code's TRAILING
LOOKBACK before boundary ``k`` — the last ``max_lookback_rows``
(8 x 252 = 2016 rows) of the rows before it, and only when at least
``min_lookback_rows`` (the house 5-year cap, ``MAX_LOOKBACK.rows`` =
1260) of them exist: a code with less has no valid training window and
never trains (its test rows, if any, are decided by kernels it
contributed nothing to). Rows EARLIER than the 8-year window are
FORGOTTEN — no fold ever reads them. Fold ``K`` (one past the last
block) trains through the latest bar — its own trailing window — and is
the kernel that ships. (The first cut of the protocol, earlier the same
day, walked every 60 rows from a fixed 5-year burn-in through the whole
history with an EXPANDING window; here the training windows SLIDE once a
code's history passes the 8-year cap.)

WHAT IT MEANS FOR TRAINING AND TEST. Training is no longer one span:
every fold has its own — the trailing lookback before its boundary.
Test is no longer one holdout but the STITCHED record of the test
blocks — every row of the last 240 is decided by the kernel that had
NOT seen it. TRADING STARTS AT THE FIRST BOUNDARY (the first block's
first date): the TEST SEGMENT is ONE book that starts flat there and
runs through the latest bar with the kernel swapped every block — a
position opened by one fold's kernel is held or closed by a later
fold's — graded whole and per block (the former protocol's holdout
semantics, what the gate's bootstrap and the official risk score read).
Beside it sits the TRAINING SEGMENT — the final kernel's fold-0 grade,
its trailing window before the first boundary — the lightest-weighted
part of the decay grade. (One engine from the first row across both was
tried first: the
engine anchors at the first BUY and stacks its book without limit, so a
book opened years before the boundary made the test blocks' PnL the
swings of an old position stack rather than the fold kernels' decisions
— on 000001 the baseline read -0.6 % there against +5.5 % from the flat
start.)

THE INCREMENTAL ENGINE. While a code's window start is UNCHANGED from
the previous fold — its history is still under the 8-year cap — the
folds nest and nothing is recomputed:
  * the SIGNALS are packed ONCE (:class:`SegmentArrayCache` over the
    full series, the families' own GPU pass) and every fold's span is a
    row slice of it — the blend is causal (verified: a prefix of the
    full-series blend IS the prefix blend), so a kernel's confidence
    COLUMN is blended once over the whole series and read by every fold
    (``columns``, under their own cell budget, the oldest evicted);
  * the BACKTEST carries its state. A kernel's engine state at a
    boundary (quantity, basis, the last-buy index, the compensated PnL
    sum, the peak capital, the daily pass's running values —
    ``numba_kernels.WF_STATE_N``) is kept, and a later fold ENTERS with
    it and processes only its new rows: bit-identical to a run from the
    window start (``backtest_walk_one_njit``);
  * the POOLED DRAWDOWN is carried too (``pool_walk_batch_njit``): a
    fold's grade needs the drawdown of its whole span, and the
    drawdown pass is a recurrence over the dates, so each kernel keeps
    the FOUR SCALARS its pass left off at (the running peak, the max
    drawdown and its slot, the day count) and a later fold continues
    the recurrence over its new rows only — the same comparisons a
    from-scratch pass makes;
  * the alternatives of one coordinate are evaluated in ONE batched
    kernel call (``blend_walk_batch_njit`` / ``backtest_walk_batch_njit``
    / ``pool_walk_batch_njit``, a ``prange`` over candidate x code) — the
    parallel wake-up is paid once per coordinate, and the sequential
    commit rule replays on the results so the sweep's trajectory is the
    unbatched one's.
Once any active code's window SLID (the 8-year cap binds — its window
start moved forward), the carry is invalid: the book it carried and the
pooled path it summarized span rows the fold has FORGOTTEN. The fold
then re-runs EVERY code FRESH from its own window start (zeroed engine
state, zeroed pooled scalars) — with only ``n_blocks`` + 1 folds the
recompute is bounded, and the parity contract still holds: a fold's
bundle equals the reference grade on the same window frames.
The exactness contract (the chain equals a fresh run at every boundary,
the carried pool equals the from-scratch pool, a fold's bundle equals
the reference grade on the same window frames) is verified by
``temp_scripts/verify_walk_forward_parity_2026-12-16.py``.
A kernel is keyed by its own parameters: the same kernel graded again at
the same fold is a dictionary hit, at a later fold an extension over the
block's rows (a fresh run when the window slid).

THE DECAY WEIGHTS. The grade weighs every day's PnL by
``2 ** (-age / half_life_rows)`` — the latest day 1, each half-life back
halved: the most recent test blocks are the heaviest, the lookback
window (the lightest per-day weights in the whole path) still counts a
little. The weighted equity is ``L'_t = sum_{u <= t} w_u * (L_u - L_{u-1})`` over
the pooled level path; its drawdown and its final level are graded
against the UNSCALED peak capital the path deployed (so a block's
return on capital is weighted by its recency). ``half_life_rows`` None
grades unweighted.

THE ALPHA/BETA GRADING (2026-12-16, user-directed: "since only 60d is
study, refactor the grading to alpha vs beta ... find the gap of the
curve t+1 to t+60, then it is the baseline, then alpha means extra
profit from the fluctuation; if t+1 to t+60 sees continuous drop, alpha
at zero is already the biggest win"). A 60-row block's raw PnL is
mostly the market's own move — the grade must measure SKILL, not the
era's direction. The MARKET BASELINE (beta) is the underlying's
buy-and-hold gap per block: consecutive ``block_rows``-row chords,
``100 × (close[last]/close[first] − 1)`` per code per chord (one lot,
gross of fees — the alpha honestly carries the strategy's cost drag),
pooled to the date axis the same way the strategy path pools. ALPHA =
the strategy's PnL less that baseline; in a continuously falling block
a flat book sits at the alpha ceiling (+|gap|, pure avoidance) and a
fully-invested book earns alpha 0 (it merely matched holding). The
grade — the fold in-sample objective AND the decay-weighted walk grade
— is the α Calmar: alpha PnL over the strategy's REAL max drawdown
(capital preservation stays the constraint; the no-trade refusal stays
on the strategy's own trade count — a never-trading kernel is refused
even where its bear-era alpha would flatter it). Raw faces are kept on
every bundle beside the alpha faces, so an older consumer reads the
same numbers it always did.

WHERE THE GPU IS (and is not). cudf.pandas packs the signal bank and
runs the families' signal pass on the GPU — ONCE for the whole
walk-forward, where a per-fold segment cache would rerun it per fold;
the gate bootstrap and the CSCV PBO are ``@cached_cuda_jit``. The engine
itself — recursive float chains with multiplies feeding adds — stays CPU
numba by the FMA rule (the CUDA target contracts ``a + b*c``;
cudf-dtypes): its cost is made small by carrying the state, not by
moving it.

cudf note (cudf-dtypes): ONE host-numpy boundary core — the fold spans
are row prefixes of the cache's packed arrays; the only frame operations
are the engine's own projected last-day sell price per boundary and per
test segment (``_last_day_sell_price`` on a prefix of the code's frame,
the same pandas ops the segment cache runs once).
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, ClassVar, Dict, List, Optional, Sequence, Tuple

import numpy as np
from pydantic import BaseModel, Field, model_validator

from _common.lookback import MAX_LOOKBACK
from strategy._trading.engine import _last_day_sell_price
from strategy.factors_and_algos._kernel.config import KernelParams
from strategy.factors_and_algos._kernel.numba_kernels import (
    WF_STATE_N,
    backtest_segment_njit,
    backtest_walk_batch_njit,
    blend_segment_njit,
    blend_walk_batch_njit,
    pool_and_drawdown_njit,
    pool_walk_batch_njit,
)
from strategy.factors_and_algos._kernel.train.evaluate import (
    KernelStudy,
    SegmentArrayCache,
    aggregate,
    official_risk_score,
    run_evaluation,
)
from strategy.factors_and_algos._kernel.train.loss import (
    CALMAR_LOSS,
    TRADING_DAYS_PER_YEAR,
    LossEvaluation,
    annualized_faces,
    excess_faces,
)

#: The state row's ``n_ret`` slot (numba_kernels._WF_N_RET).
_N_RET_SLOT = 10

#: The training lookback's MAXIMUM in trading rows (``max_lookback_rows``):
#: 8 x 252 = 2016 — user-directed 2026-12-16 ("for the lookback implement
#: a min of 5 years, then extend to a max 8 years, earlier than 8 years
#: can just forget the data"). The MINIMUM is the house 5-year cap
#: (``MAX_LOOKBACK.rows`` = 1260); a fold's window is the code's trailing
#: rows before its boundary clamped to this span — a trainer's in-sample
#: window, the history-lookback skill's named trainer exception.
TRAIN_LOOKBACK_MAX_ROWS: int = 8 * TRADING_DAYS_PER_YEAR

#: The walk-forward's test blocks (``n_blocks``): user-directed
#: 2026-12-16 — "only 4 future steps by a stride of 60d, a total of
#: 240d". ``block_rows`` carries the stride.
DEFAULT_WF_BLOCKS: int = 4


class WalkForwardCfg(BaseModel):
    """The walk-forward protocol's parameters (never searched — the
    protocol, as ``test_frac`` was)."""

    #: The test blocks: 4 strides of ``block_rows`` anchored at the
    #: latest bar — the last ``n_blocks * block_rows`` trading rows.
    n_blocks: int = Field(default=DEFAULT_WF_BLOCKS, ge=1)
    #: A test block's rows on the union date axis (trading days).
    block_rows: int = Field(default=60, ge=2)
    #: The MINIMUM training lookback in a code's own trading rows (the
    #: house 5-year cap — below it a code has no valid window and never
    #: trains).
    min_lookback_rows: int = Field(
        default_factory=lambda: MAX_LOOKBACK.rows, ge=1)
    #: The MAXIMUM training lookback (8 years — rows earlier than the
    #: window are forgotten: no fold ever reads them).
    max_lookback_rows: int = Field(default=TRAIN_LOOKBACK_MAX_ROWS, ge=1)
    #: The decay half-life in trading days; None grades unweighted.
    half_life_rows: Optional[int] = Field(default=126, ge=1)
    #: Fewer test blocks than this on the date axis → the study is too
    #: short for a walk-forward and the positional split stands in.
    min_blocks: int = Field(default=3, ge=1)
    #: The grade includes the first block (the fold-0 training window) at
    #: its decayed weight — the lightest. False grades the test blocks
    #: only.
    grade_training: bool = True

    @model_validator(mode="after")
    def _lookback_span(self) -> "WalkForwardCfg":
        if self.max_lookback_rows < self.min_lookback_rows:
            raise ValueError(
                "max_lookback_rows must be >= min_lookback_rows "
                f"({self.max_lookback_rows} < {self.min_lookback_rows})")
        return self


class FoldPlan:
    """The walk-forward boundaries and training windows over a
    :class:`SegmentArrayCache`: ``axis_bounds[k]`` (a date-axis slot; the
    last = the axis length) — the LAST ``n_blocks`` blocks of
    ``block_rows`` rows anchored at the latest bar; ``ends[k, c]`` the
    row fold ``k``'s training ends at for code ``c`` and ``starts[k, c]``
    where its TRAILING LOOKBACK window begins (the last
    ``max_lookback_rows`` rows before the boundary, never before the
    code's first row — rows earlier are forgotten); ``active[k, c]``
    whether that window holds ``min_lookback_rows`` rows. ``n_folds`` is
    the number of test blocks ``K``; the fold index runs ``0 .. K``
    (``K`` = train through the latest bar)."""

    @classmethod
    def axis_bounds_of(cls, axis_len: int, cfg: "WalkForwardCfg") -> List[int]:
        """The boundary slots of a ``axis_len``-long date axis: the last
        ``n_blocks`` blocks of ``block_rows`` ending at the axis end,
        capped where the first boundary would leave less than the
        minimum lookback (an axis too short for ``n_blocks`` blocks
        hosts fewer — ``folds_on_axis`` reads the same cap)."""
        n = cls.folds_on_axis(axis_len, cfg)
        return ([axis_len - k * int(cfg.block_rows)
                 for k in range(n, 0, -1)] + [axis_len])

    @classmethod
    def folds_on_axis(cls, axis_len: int, cfg: "WalkForwardCfg") -> int:
        """How many test blocks a ``axis_len``-long date axis carries:
        ``n_blocks`` unless the first boundary would sit inside the
        minimum lookback — then fewer (the plan is applicable from
        ``cfg.min_blocks``)."""
        n = int(cfg.n_blocks)
        while (n > 0
               and axis_len - n * int(cfg.block_rows) < int(cfg.min_lookback_rows)):
            n -= 1
        return n

    def __init__(self, cfg: WalkForwardCfg, cache: SegmentArrayCache) -> None:
        self.cfg = cfg
        axis_len = cache.axis_len
        bounds = self.axis_bounds_of(axis_len, cfg)
        self.axis_bounds: List[int] = bounds
        self.n_folds: int = len(bounds) - 1
        n_codes = cache.n_codes
        max_lb = int(cfg.max_lookback_rows)
        ends = np.empty((self.n_folds + 1, n_codes), dtype=np.int64)
        starts = np.empty((self.n_folds + 1, n_codes), dtype=np.int64)
        for c in range(n_codes):
            lo = int(cache.code_starts[c])
            hi = int(cache.code_ends[c])
            slots = cache.date_axis_idx[lo:hi]
            for k, a in enumerate(bounds):
                e = lo + int(np.searchsorted(slots, a, side="left"))
                ends[k, c] = e
                starts[k, c] = max(lo, e - max_lb)
        self.ends: np.ndarray = ends
        self.starts: np.ndarray = starts
        self.active: np.ndarray = (
            ends - starts) >= int(cfg.min_lookback_rows)
        #: Test block ``k`` spans axis slots ``[axis_bounds[k],
        #: axis_bounds[k+1])`` — its first and last date.
        self.test_starts: List[Any] = [
            cache.axis_dates[a] for a in bounds[:-1]]
        self.test_ends: List[Any] = [
            cache.axis_dates[a - 1] for a in bounds[1:]]
        self.applicable: bool = self.n_folds >= int(cfg.min_blocks)

    def describe(self) -> Dict[str, Any]:
        return {
            "n_folds": int(self.n_folds),
            "block_rows": (int(self.axis_bounds[1] - self.axis_bounds[0])
                           if self.n_folds else int(0)),
            "test_span_rows": int(
                self.n_folds * (self.axis_bounds[1] - self.axis_bounds[0])
                if self.n_folds else 0),
            "min_lookback_rows": int(self.cfg.min_lookback_rows),
            "max_lookback_rows": int(self.cfg.max_lookback_rows),
            "first_test": self.test_starts[0] if self.test_starts else None,
            "applicable": bool(self.applicable),
        }


class _StateEntry:
    """A kernel's engine state for one code at its latest boundary —
    ``boundary`` = the row ``b`` with rows ``[lo, b)`` processed as normal
    bars (the re-entry row of the next fold), ``state`` the
    ``WF_STATE_N`` row, ``returns`` the code's trade returns up to the
    boundary (before the boundary row's liquidation)."""

    __slots__ = ("boundary", "state", "returns")

    def __init__(self, boundary: int, state: np.ndarray,
                 returns: np.ndarray) -> None:
        self.boundary = boundary
        self.state = state
        self.returns = returns


class _PooledCarry:
    """Where a kernel's pooled drawdown recurrence stood over the rows
    before fold ``fold``'s liquidation row — what the next fold's grade
    continues from (:func:`numba_kernels.pool_walk_batch_njit`)."""

    __slots__ = ("fold", "peak", "max_dd", "trough", "n_days")

    def __init__(self, fold: int, peak: float, max_dd: float, trough: int,
                 n_days: int) -> None:
        self.fold = fold
        self.peak = peak
        self.max_dd = max_dd
        self.trough = trough
        self.n_days = n_days


class WalkPath:
    """The walk-forward record of one training, in two segments. The
    TRAINING SEGMENT (``train_bundle``) is the final kernel's fold-0
    grade — its trailing lookback window before the first boundary, under
    the kernel that ships. The TEST SEGMENT is a flat start at the first
    boundary under the stitched column (fold ``k``'s kernel on test
    block ``k``): ``test_bundle`` its grade (the fast engine's, then the
    reference engine's once ``reference_test`` ran), ``test_block_pnl``
    the level change per test block, ``test_dates`` / ``test_levels`` the
    pooled path the gate's bootstrap reads. ``levels`` is the decay
    grade's path over the date axis (NaN where no row): the training
    window's level, then the test blocks' on top of it. Beside them the
    MARKET BASELINE paths (beta — the same pooled construction over the
    market chords, ``market_block_pnl`` the underlying's own gap per
    test block): the alpha faces read
    ``levels − market_levels`` / ``test_levels − market_test_levels``."""

    __slots__ = ("conf", "levels", "train_bundle", "test_bundle",
                 "test_block_pnl", "test_dates", "test_levels",
                 "market_levels", "market_test_levels", "market_block_pnl")

    def __init__(self, conf: np.ndarray, levels: np.ndarray,
                 train_bundle: dict, test_bundle: dict,
                 test_block_pnl: List[float], test_dates: List[Any],
                 test_levels: np.ndarray, market_levels: np.ndarray,
                 market_test_levels: np.ndarray,
                 market_block_pnl: List[float]) -> None:
        self.conf = conf
        self.levels = levels
        self.train_bundle = train_bundle
        self.test_bundle = test_bundle
        self.test_block_pnl = test_block_pnl
        self.test_dates = test_dates
        self.test_levels = test_levels
        self.market_levels = market_levels
        self.market_test_levels = market_test_levels
        self.market_block_pnl = market_block_pnl


class WalkForwardEvaluator:
    """Grades kernel candidates on the walk-forward's folds — the
    trainer's training grade under the protocol (:class:`FoldPlan` over
    one full-series :class:`SegmentArrayCache`) — and builds the stitched
    test record and its decay-weighted grades.

    ``study.dfs`` / ``study.test_dfs`` are the FULL per-code frames and
    ``cache`` their packed arrays (segment ``"full"``). ``grade_train``
    grades ``[starts[k], ends[k])`` — the fold's trailing lookback
    window; the forced liquidation lands on the span's last bar at the
    engine's own projected price for THAT span. While a code's window
    start is unchanged from the previous fold (its history still under
    the 8-year cap) a later fold enters with the state the earlier one
    left and computes only its new rows; once any active code's window
    SLID the fold re-runs every code fresh from its own window start
    (the carried book and pooled path span forgotten rows). The memo:
    ``bundles`` (per kernel x fold, the whole-kernel hit), ``columns``
    (per kernel, its full-series confidence) and ``pooled`` (per kernel,
    the four scalars its drawdown recurrence left off at). The columns
    sit under their own budget (:attr:`COLUMN_MAX_CELLS`, the oldest
    evicted); the scalars and the per-code engine states are a few
    floats per kernel-fold."""

    #: The confidence-column cache's budget in float64 cells (one column
    #: of ``cache.n_rows`` per distinct kernel): 150M cells ≈ 1.2 GB.
    #: Past it the OLDEST column leaves — insertion order, so the
    #: earliest folds' kernels go first, the least likely to be graded
    #: again (a walk-forward grades ~11,000 distinct kernels where the
    #: single-split search graded ~1,300).
    COLUMN_MAX_CELLS: ClassVar[int] = 150_000_000

    #: Up to this many codes a search bundle carries its per-code
    #: breakdown; a larger scope drops it from the search grades (the
    #: test / full-series grades keep theirs) — the walk-forward memoizes
    #: every kernel-fold grade.
    PER_CODE_MAX: ClassVar[int] = 20

    def __init__(self, study: KernelStudy, cache: SegmentArrayCache,
                 cfg: WalkForwardCfg,
                 frames: Dict[str, Any]) -> None:
        self.study = study
        self.cache = cache
        self.cfg = cfg
        self.plan = FoldPlan(cfg, cache)
        self.frames = frames
        self.params: Dict[str, Any] = study.eval_params(KernelParams())
        self.bundles: Dict[Tuple[int, bytes, bool], Any] = {}
        self.columns: Dict[bytes, np.ndarray] = {}
        self.states: Dict[Tuple[bytes, int], _StateEntry] = {}
        self.pooled: Dict[bytes, _PooledCarry] = {}
        #: float64 cells held by ``columns`` (the report's memo record).
        self.memo_cells = 0
        #: What the evaluator did (the run report's incremental record).
        self.stats: Dict[str, int] = {
            "evaluations": 0, "bundle_hits": 0, "blend_calls": 0,
            "column_hits": 0, "column_evictions": 0, "extensions": 0,
            "fresh": 0, "rows_computed": 0, "rows_full_recompute": 0,
        }
        self._B = 0
        self._conf = np.zeros((0, 0), dtype=np.float64)
        self._confT = np.zeros((0, 0), dtype=np.float64)
        self._state = np.zeros((0, 0, WF_STATE_N), dtype=np.float64)
        self._pnl = np.zeros((0, 0), dtype=np.float64)
        self._cap = np.zeros((0, 0), dtype=np.float64)
        self._nd = np.zeros((0, 0), dtype=np.int64)
        self._nr = np.zeros((0, 0), dtype=np.int64)
        self._ret = np.zeros((0, 0), dtype=np.float64)
        self._dpnl = np.full((0, 0), np.float64)
        A = cache.axis_len
        self._win_levels = np.zeros((0, A), dtype=np.float64)
        self._win_has = np.zeros((0, A), dtype=np.uint8)
        self._in_peak = np.zeros(0, dtype=np.float64)
        self._in_dd = np.zeros(0, dtype=np.float64)
        self._in_trough = np.zeros(0, dtype=np.int64)
        self._in_n_days = np.zeros(0, dtype=np.int64)
        self._pre_peak = np.zeros(0, dtype=np.float64)
        self._pre_dd = np.zeros(0, dtype=np.float64)
        self._pre_trough = np.zeros(0, dtype=np.int64)
        self._pre_n_days = np.zeros(0, dtype=np.int64)
        self._peak = np.zeros(0, dtype=np.float64)
        self._dd = np.zeros(0, dtype=np.float64)
        self._trough = np.zeros(0, dtype=np.int64)
        self._n_days = np.zeros(0, dtype=np.int64)
        #: date → slot on the union date axis (the pooled paths'
        #: scatter).
        self._slot_of: Dict[Any, int] = {
            d: i for i, d in enumerate(cache.axis_dates)}
        self._test_frames: Dict[str, Any] = {}
        self.liq: np.ndarray = self._liquidation_prices(frames)
        self.test_liq: np.ndarray = self._test_segment()
        self._build_market_path()
        half = cfg.half_life_rows
        if half:
            age = np.arange(cache.axis_len - 1, -1, -1, dtype=np.float64)
            self.date_weights: Optional[np.ndarray] = np.exp2(-age / float(half))
        else:
            self.date_weights = None

    # ------------------------------------------------------------------
    # Set-up
    # ------------------------------------------------------------------
    def _liquidation_prices(self, frames: Dict[str, Any]) -> np.ndarray:
        """``liq[k, c]`` — the engine's projected last-day sell fill on
        the rows fold ``k``'s in-sample WINDOW holds for code ``c``
        (NaN when the engine's own rule finds too little history: the
        kernel's worst-case OHLC fallback, as the segment cache does)."""
        plan = self.plan
        liq = np.full((plan.n_folds + 1, self.cache.n_codes), np.nan,
                      dtype=np.float64)
        for c, code in enumerate(self.cache.codes):
            frame = frames.get(code)
            if frame is None:
                continue
            cd = frame.reset_index(drop=True)
            lo = int(self.cache.code_starts[c])
            for k in range(plan.n_folds + 1):
                if not plan.active[k, c]:
                    continue
                s = int(plan.starts[k, c]) - lo
                e = int(plan.ends[k, c]) - lo
                price = _last_day_sell_price(cd.iloc[s:e], e - s)
                if price is not None:
                    liq[k, c] = float(price)
        return liq

    def _test_segment(self) -> np.ndarray:
        """The TEST SEGMENT's per-code frames — the rows from the first
        boundary on — and the engine's own last-day sell price on them
        (what the reference engine computes on these frames)."""
        cache = self.cache
        liq = np.full(cache.n_codes, np.nan, dtype=np.float64)
        for c, code in enumerate(cache.codes):
            frame = self.frames.get(code)
            if frame is None:
                continue
            lo = int(cache.code_starts[c])
            start = int(self.plan.ends[0, c])
            end = int(cache.code_ends[c])
            cd = frame.reset_index(drop=True).iloc[start - lo:end - lo]
            cd = cd.reset_index(drop=True)
            self._test_frames[code] = cd
            n = len(cd)
            price = _last_day_sell_price(cd, n) if n else None
            if price is not None:
                liq[c] = float(price)
        return liq

    def _build_market_path(self) -> None:
        """The MARKET BASELINE (beta) — the underlying's buy-and-hold
        gap over the spans the grades read, the chord the alpha is
        measured against. The axis is tiled with consecutive
        ``block_rows``-row chords (the in-sample region's own chunks at
        the same cadence, then the test blocks); per code per chord the
        market buys one lot (100 normalized money) at the chord's first
        close and realizes ``100 × (close[last]/close[first] − 1)`` at
        its last — gross of fees, so the alpha a grade reads carries the
        strategy's own cost drag. Under the windowed plan a grade only
        reads a code's TRAILING LOOKBACK window (the fold's own), so a
        window that starts OFF the chord grid — the 8-year cap slid it —
        opens a PARTIAL head chord anchored at the window's own first
        close, and the rows before any window are forgotten: the
        whole-record path (``mkt_levels_axis``) is flat-start at the
        fold-0 windows — the same spans the strategy's own path starts
        at — and each fold's baseline (``mkt_fold_pnl_pc``) is the
        underlying's own chord total over THAT fold's window (0.0 where
        the fold is inactive for the code). The test chords always lie
        inside the graded span (the test blocks), giving the flat-start
        test path (``mkt_test_axis``), the per-block gaps
        (``mkt_block_pnl``) and the test totals.

        Host-numpy boundary (cudf-dtypes): pure numpy over the cache's
        packed close rows, scattered through ``pool_and_drawdown_njit``
        into private buffers — no frame ops."""
        cache = self.cache
        plan = self.plan
        block = int(self.cfg.block_rows)
        n_codes = cache.n_codes
        A = cache.axis_len
        head = list(range(block, int(plan.axis_bounds[0]), block))
        chord_bounds = [0] + head + [int(b) for b in plan.axis_bounds]
        n_ch = len(chord_bounds) - 1
        test_j = chord_bounds.index(int(plan.axis_bounds[0]))
        chord_ends = np.empty((n_ch + 1, n_codes), dtype=np.int64)
        for c in range(n_codes):
            lo = int(cache.code_starts[c])
            slots = cache.date_axis_idx[lo:int(cache.code_ends[c])]
            for j, a in enumerate(chord_bounds):
                chord_ends[j, c] = lo + int(np.searchsorted(slots, a,
                                                            side="left"))
        chord_pnl = np.zeros((n_ch, n_codes), dtype=np.float64)
        row_level = np.full(cache.n_rows, np.nan, dtype=np.float64)
        test_row_level = np.full(cache.n_rows, np.nan, dtype=np.float64)
        fold_pnl = np.zeros((plan.n_folds + 1, n_codes), dtype=np.float64)
        for c in range(n_codes):
            lo = int(cache.code_starts[c])
            hi = int(cache.code_ends[c])
            closes = cache.close[lo:hi]
            # the test chords (always inside the graded span): the
            # flat-start test path and the test totals
            test_cum = 0.0
            for j in range(test_j, n_ch):
                a = int(chord_ends[j, c]) - lo
                b = int(chord_ends[j + 1, c]) - lo
                if b <= a:
                    continue
                entry = float(closes[a])
                if entry <= 0.0:
                    continue
                seg = 100.0 * (float(closes[b - 1]) / entry - 1.0)
                chord_pnl[j, c] = seg
                test_row_level[lo + a:lo + b] = (
                    test_cum + (100.0 / entry) * closes[a:b] - 100.0)
                test_cum += seg
            # every fold's own window: the chord total over the rows the
            # fold grades — a partial head chord anchored at the window's
            # own first close when the window starts off-grid, then the
            # full chords
            for k in range(plan.n_folds + 1):
                if not plan.active[k, c]:
                    continue
                s = int(plan.starts[k, c]) - lo
                e = int(plan.ends[k, c]) - lo
                if e <= s:
                    continue
                total = 0.0
                for j in range(n_ch):
                    a = int(chord_ends[j, c]) - lo
                    b = int(chord_ends[j + 1, c]) - lo
                    ia = max(a, s)
                    ib = min(b, e)
                    if ib <= ia:
                        continue
                    entry = float(closes[ia])
                    if entry <= 0.0:
                        continue
                    total += 100.0 * (float(closes[ib - 1]) / entry - 1.0)
                fold_pnl[k, c] = total
            # the whole-record path: the fold-0 window's chords (a partial
            # head chord when the window starts off-grid) then the test
            # chords, cumulatively — the same spans the strategy's own
            # path covers, flat-start at the window
            if plan.active[0, c]:
                s0 = int(plan.starts[0, c]) - lo
                cum = 0.0
                for j in range(n_ch):
                    a = int(chord_ends[j, c]) - lo
                    b = int(chord_ends[j + 1, c]) - lo
                    ia = max(a, s0)
                    ib = min(b, hi - lo)
                    if ib <= ia:
                        continue
                    entry = float(closes[ia])
                    if entry <= 0.0:
                        continue
                    seg = 100.0 * (float(closes[ib - 1]) / entry - 1.0)
                    row_level[lo + ia:lo + ib] = (
                        cum + (100.0 / entry) * closes[ia:ib] - 100.0)
                    cum += seg
        levels = np.zeros(A)
        has = np.zeros(A, dtype=np.uint8)
        pool_and_drawdown_njit(row_level, cache.date_axis_idx, A, levels, has)
        self.mkt_levels_axis: np.ndarray = np.where(has > 0, levels, np.nan)
        levels_o = np.zeros(A)
        has_o = np.zeros(A, dtype=np.uint8)
        pool_and_drawdown_njit(test_row_level, cache.date_axis_idx, A,
                               levels_o, has_o)
        self.mkt_test_axis: np.ndarray = np.where(has_o > 0, levels_o, np.nan)
        # Per-code market totals: over fold k's training window (what a
        # fold grade's alpha subtracts — 0.0 where the fold is not
        # active for the code, the same set the engine computed), over
        # the test segment and over the whole graded record (the fold-0
        # window + the test chords).
        self.mkt_fold_pnl_pc: np.ndarray = fold_pnl
        self.mkt_test_pc: np.ndarray = chord_pnl[test_j:].sum(axis=0)
        self.mkt_full_pc: np.ndarray = (fold_pnl[0] + self.mkt_test_pc)
        #: The underlying's own gap per test block (the report's beta).
        self.mkt_block_pnl: List[float] = self._block_pnl(self.mkt_test_axis)

    def mkt_pnl_by_code(self, which: str) -> Dict[str, float]:
        """The market chord totals per code as a dict keyed by code —
        ``"fold<k>"`` the fold's training span (0.0 where the fold is
        inactive for the code), ``"test"`` the test segment, ``"full"``
        the whole record. The caller sums these over the STUDY's code
        order — the same compensated ``sum()`` the raw totals use."""
        cache = self.cache
        if which.startswith("fold"):
            k = int(which[4:])
            vals = self.mkt_fold_pnl_pc[k]
            act = self.plan.active[k]
        elif which == "test":
            vals = self.mkt_test_pc
            act = None
        elif which == "full":
            vals = self.mkt_full_pc
            act = None
        else:
            raise ValueError(f"unknown market span '{which}'")
        return {
            code: (float(vals[c]) if act is None or bool(act[c]) else 0.0)
            for c, code in enumerate(cache.codes)
        }

    def _ensure_batch(self, n: int) -> None:
        if n <= self._B:
            return
        self._B = max(n, 2 * self._B, 8)
        B, N = self._B, self.cache.n_rows
        n_codes, A = self.cache.n_codes, self.cache.axis_len
        self._conf = np.zeros((B, N), dtype=np.float64)
        self._confT = np.zeros((B, N), dtype=np.float64)
        self._state = np.zeros((B, n_codes, WF_STATE_N), dtype=np.float64)
        self._pnl = np.zeros((B, n_codes), dtype=np.float64)
        self._cap = np.zeros((B, n_codes), dtype=np.float64)
        self._nd = np.zeros((B, n_codes), dtype=np.int64)
        self._nr = np.zeros((B, n_codes), dtype=np.int64)
        self._ret = np.zeros((B, N), dtype=np.float64)
        self._dpnl = np.full((B, N), np.nan, dtype=np.float64)
        self._win_levels = np.zeros((B, A), dtype=np.float64)
        self._win_has = np.zeros((B, A), dtype=np.uint8)
        self._in_peak = np.zeros(B, dtype=np.float64)
        self._in_dd = np.zeros(B, dtype=np.float64)
        self._in_trough = np.zeros(B, dtype=np.int64)
        self._in_n_days = np.zeros(B, dtype=np.int64)
        self._pre_peak = np.zeros(B, dtype=np.float64)
        self._pre_dd = np.zeros(B, dtype=np.float64)
        self._pre_trough = np.zeros(B, dtype=np.int64)
        self._pre_n_days = np.zeros(B, dtype=np.int64)
        self._peak = np.zeros(B, dtype=np.float64)
        self._dd = np.zeros(B, dtype=np.float64)
        self._trough = np.zeros(B, dtype=np.int64)
        self._n_days = np.zeros(B, dtype=np.int64)

    # ------------------------------------------------------------------
    # The training grade of one fold
    # ------------------------------------------------------------------
    @staticmethod
    def kernel_key(cfg: KernelParams) -> bytes:
        """A kernel's identity — its parameters, canonically."""
        return hashlib.blake2b(
            json.dumps(cfg.model_dump(), sort_keys=True, separators=(",", ":"),
                       default=str).encode("utf-8"), digest_size=16).digest()

    def grade_train(self, cfg: KernelParams, fold: int,
                    capture_pooled: bool = False):
        memo = (fold, self.kernel_key(cfg), capture_pooled)
        hit = self.bundles.get(memo)
        if hit is not None:
            self.stats["bundle_hits"] += 1
            return hit
        res = self._evaluate_batch([cfg], fold, capture_pooled)[0]
        self.bundles[memo] = res
        return res

    def grade_train_batch(self, cfgs: Sequence[KernelParams], fold: int,
                          capture_pooled: bool = False) -> List[Any]:
        """``grade_train`` over several candidates in ONE batched kernel
        call (the alternatives of a coordinate) — the same bundles, in
        order."""
        keys = [self.kernel_key(c) for c in cfgs]
        memos = [(fold, k, capture_pooled) for k in keys]
        out: List[Any] = [None] * len(cfgs)
        todo: List[int] = []
        for i, memo in enumerate(memos):
            hit = self.bundles.get(memo)
            if hit is not None:
                out[i] = hit
                self.stats["bundle_hits"] += 1
            else:
                todo.append(i)
        if todo:
            res = self._evaluate_batch([cfgs[i] for i in todo], fold,
                                       capture_pooled)
            for i, r in zip(todo, res):
                out[i] = r
                self.bundles[memos[i]] = r
        return out

    def _store_column(self, key: bytes, column: np.ndarray) -> None:
        """Keep a kernel's whole-series confidence column for its later
        folds, under :attr:`COLUMN_MAX_CELLS` — the oldest stored column
        leaves first."""
        n = int(column.shape[0])
        while self.columns and self.memo_cells + n > self.COLUMN_MAX_CELLS:
            self.memo_cells -= int(
                self.columns.popitem(last=False)[1].shape[0])
            self.stats["column_evictions"] += 1
        if self.memo_cells + n > self.COLUMN_MAX_CELLS:
            return
        self.columns[key] = column.copy()
        self.memo_cells += n

    def _carry_ok(self, pre_fold: int, fold: int) -> bool:
        """Whether the state carry is valid from ``pre_fold`` to ``fold``:
        every code the fold trains must have trained at ``pre_fold`` with
        the SAME window start (its history still under the 8-year cap —
        no rows dropped between the spans). A slid window invalidates the
        carried book AND the pooled path (they span forgotten rows), so
        the whole fold re-runs fresh."""
        if pre_fold >= fold:
            return False
        starts = self.plan.starts
        active = self.plan.active
        for c in range(self.cache.n_codes):
            if active[fold, c]:
                if not active[pre_fold, c]:
                    return False
                if starts[fold, c] != starts[pre_fold, c]:
                    return False
        return True

    def _evaluate_batch(self, cfgs: Sequence[KernelParams], fold: int,
                        capture_pooled: bool) -> List[Any]:
        cache = self.cache
        n_codes = cache.n_codes
        ends = self.plan.ends[fold]
        bases = self.plan.starts[fold]
        B = len(cfgs)
        self._ensure_batch(B)
        self.stats["evaluations"] += B
        keys = [self.kernel_key(c) for c in cfgs]
        # A captured path is graded fresh from its window start: the
        # pooled path of the whole span is what the capture reads (the
        # chain parity makes it the extension's equal).
        code_lo = np.repeat(bases[None, :], B, axis=0)
        code_b = np.repeat(bases[None, :], B, axis=0)
        code_e = np.zeros((B, n_codes), dtype=np.int64)
        liq = np.full((B, n_codes), np.nan, dtype=np.float64)
        compute = np.zeros((B, n_codes), dtype=bool)
        win_lo = cache.axis_len - 1
        for b in range(B):
            pre = None if capture_pooled else self.pooled.get(keys[b])
            carry = pre is not None and self._carry_ok(pre.fold, fold)
            self._in_peak[b] = 0.0 if not carry else pre.peak
            self._in_dd[b] = 0.0 if not carry else pre.max_dd
            self._in_trough[b] = -1 if not carry else pre.trough
            self._in_n_days[b] = 0 if not carry else pre.n_days
            for c in range(n_codes):
                lo = int(bases[c])
                e = int(ends[c])
                if not self.plan.active[fold, c]:
                    code_e[b, c] = lo
                    continue
                code_e[b, c] = e
                liq[b, c] = self.liq[fold, c]
                compute[b, c] = True
                code_b[b, c] = lo
                ent = self.states.get((keys[b], c))
                if (carry and ent is not None
                        and 0 < ent.boundary <= e - 1
                        and ent.boundary == int(
                            self.plan.ends[pre.fold, c]) - 1):
                    # ENTER with the state the earlier boundary left
                    code_b[b, c] = ent.boundary
                    self._state[b, c] = ent.state
                    self._ret[b, lo:lo + ent.returns.shape[0]] = ent.returns
                    self.stats["extensions"] += 1
                else:
                    # fresh from the fold's window start (a slid window or
                    # a kernel never graded before)
                    self.stats["fresh"] += 1
                # the window of date slots the new rows scatter on
                win_lo = min(win_lo, int(cache.date_axis_idx[int(code_b[b, c])]))
                self.stats["rows_computed"] += e - int(code_b[b, c])
                self.stats["rows_full_recompute"] += e - lo
        if capture_pooled:
            win_lo = 0

        p = self.params
        min_hp = int(p["min_holding_period"])
        # (1) the blend: a kernel's confidence COLUMN over the whole
        # series, once per kernel (the blend is causal — every fold reads
        # the same column's prefix)
        need_blend = [b for b in range(B) if keys[b] not in self.columns]
        for b in range(B):
            if keys[b] in self.columns:
                self.stats["column_hits"] += 1
                np.copyto(self._conf[b], self.columns[keys[b]])
        if need_blend:
            ws = [cache.kernel_weights(cfgs[b]) for b in need_blend]
            n_b = len(need_blend)
            blend_walk_batch_njit(
                cache.sigs, cache.code_starts,
                np.repeat(cache.code_ends[None, :], n_b, axis=0),
                np.vstack([w.gate_w for w in ws]),
                np.vstack([w.pot_w for w in ws]),
                np.stack([w.hist_w for w in ws]),
                np.array([w.amplify for w in ws], dtype=np.float64),
                float(p["conf_threshold"]),
                cache.dim_scores,
                np.vstack([w.dim_w_all for w in ws]),
                np.array([w.w_pos for w in ws], dtype=np.float64),
                cache.tradable,
                np.array([w.position_window for w in ws], dtype=np.int64),
                min_hp,
                self._confT[:n_b],
            )
            self.stats["blend_calls"] += n_b
            for i, b in enumerate(need_blend):
                np.copyto(self._conf[b], self._confT[i])
                self._store_column(keys[b], self._confT[i])
        # (2) the engine: enter with the carried state, compute the new rows
        backtest_walk_batch_njit(
            cache.high, cache.low, cache.close, cache.ft_delta_abs,
            self._conf[:B],
            code_lo, code_b, np.where(compute, code_e, code_lo), liq,
            self._state[:B],
            min_hp,
            float(p["slippage_band"]), float(p["fee_rate"]),
            float(p["fault_tolerance"]),
            1 if p.get("skip_final_liquidation", False) else 0,
            self._pnl[:B], self._cap[:B], self._nd[:B],
            self._ret[:B], self._nr[:B], self._dpnl[:B],
        )
        # (3) book: the boundary state moves to the new boundary
        for b in range(B):
            for c in range(n_codes):
                if not compute[b, c]:
                    continue
                lo = int(bases[c])
                st = self._state[b, c]
                n_ret_b = int(st[_N_RET_SLOT])
                self.states[(keys[b], c)] = _StateEntry(
                    int(ends[c]) - 1, st.copy(),
                    self._ret[b, lo:lo + n_ret_b].copy())
        # (4) the pooled drawdown: each candidate's carried recurrence
        # continued over its new rows (a fresh candidate starts from zero)
        width = cache.axis_len - win_lo
        pool_walk_batch_njit(
            self._dpnl[:B], cache.date_axis_idx,
            np.where(compute, code_b, code_lo),
            np.where(compute, code_e, code_lo), win_lo,
            self._in_peak[:B], self._in_dd[:B], self._in_trough[:B],
            self._in_n_days[:B],
            self._win_levels[:B, :width], self._win_has[:B, :width],
            self._pre_peak[:B], self._pre_dd[:B], self._pre_trough[:B],
            self._pre_n_days[:B],
            self._peak[:B], self._dd[:B], self._trough[:B],
            self._n_days[:B],
        )
        for b in range(B):
            self.pooled[keys[b]] = _PooledCarry(
                fold, float(self._pre_peak[b]), float(self._pre_dd[b]),
                int(self._pre_trough[b]), int(self._pre_n_days[b]))
        # (5) one bundle per candidate — the ALPHA objective: the market
        # chords over the fold's training span are the baseline the
        # bundle's loss / calmar grade (bundle_from_buffers), the raw
        # faces stay beside them untouched
        strip = n_codes > self.PER_CODE_MAX
        mkt_by_code = self.mkt_pnl_by_code(f"fold{fold}")
        out: List[Any] = []
        for b in range(B):
            np.copyto(cache._buf_pnl, self._pnl[b])
            np.copyto(cache._buf_capital, self._cap[b])
            np.copyto(cache._buf_n_dec, self._nd[b])
            if capture_pooled:
                np.copyto(cache._buf_levels, self._win_levels[b])
                np.copyto(cache._buf_has_row, self._win_has[b])
            cached = {c: self._ret[b, int(bases[c]):
                              int(bases[c]) + int(self._nr[b, c])]
                      for c in range(n_codes)}
            bundle = cache.bundle_from_buffers(
                self.study, cached, float(self._dd[b]),
                int(self._trough[b]), int(self._n_days[b]), capture_pooled,
                market_pnl_by_code=mkt_by_code)
            if strip:
                (bundle[0] if capture_pooled else bundle).pop("per_code", None)
            out.append(bundle)
        return out

    # ------------------------------------------------------------------
    # The stitched test record and its grades
    # ------------------------------------------------------------------
    def blend_full(self, cfg: KernelParams, out: np.ndarray) -> None:
        """One kernel's confidence over the WHOLE series (the segment
        blend — the call the segment grade makes)."""
        w = self.cache.kernel_weights(cfg)
        p = self.params
        blend_segment_njit(
            self.cache.sigs, self.cache.code_starts, self.cache.code_ends,
            w.gate_w, w.pot_w, w.hist_w, w.amplify, float(p["conf_threshold"]),
            w.dim_scores, w.dim_w, w.w_pos, self.cache.tradable,
            w.position_window, int(p["min_holding_period"]), out)

    def stitch(self, fold_kernels: Sequence[KernelParams],
               final_cfg: KernelParams) -> np.ndarray:
        """The walk-forward confidence column: the FINAL kernel on the
        first block (the fold-0 lookback window — what it was fitted on)
        and fold ``k``'s kernel on test block ``k`` (the rows it had not
        seen when it was fitted)."""
        cache = self.cache
        conf = np.empty(cache.n_rows, dtype=np.float64)
        tmp = np.empty(cache.n_rows, dtype=np.float64)
        ends = self.plan.ends
        self.blend_full(final_cfg, conf)
        for k, cfg in enumerate(fold_kernels):
            self.blend_full(cfg, tmp)
            for c in range(cache.n_codes):
                a, b = int(ends[k, c]), int(ends[k + 1, c])
                if b > a:
                    conf[a:b] = tmp[a:b]
        return conf

    def _run_segment(self, conf: np.ndarray, starts: np.ndarray,
                     ends: np.ndarray, liq: np.ndarray,
                     daily: np.ndarray) -> Tuple[dict, np.ndarray]:
        """The segment engine over ``[starts, ends)`` per code on a
        confidence column (the reference twin's own kernel): the bundle
        and the pooled level path over the date axis (NaN where no row).
        The pooled path lands in the cache's level buffers."""
        cache = self.cache
        p = self.params
        n_codes = cache.n_codes
        out_pnl = np.zeros(n_codes, dtype=np.float64)
        out_cap = np.zeros(n_codes, dtype=np.float64)
        out_nd = np.zeros(n_codes, dtype=np.int64)
        out_nr = np.zeros(n_codes, dtype=np.int64)
        out_ret = np.zeros(cache.n_rows, dtype=np.float64)
        backtest_segment_njit(
            cache.high, cache.low, cache.close, cache.ft_delta_abs, conf,
            np.asarray(starts, dtype=np.int64),
            np.asarray(ends, dtype=np.int64),
            np.asarray(liq, dtype=np.float64),
            np.zeros(n_codes, dtype=np.uint8),
            int(p["min_holding_period"]), float(p["slippage_band"]),
            float(p["fee_rate"]), float(p["fault_tolerance"]),
            1 if p.get("skip_final_liquidation", False) else 0,
            out_pnl, out_cap, out_nd, out_ret, out_nr, daily)
        np.copyto(cache._buf_pnl, out_pnl)
        np.copyto(cache._buf_capital, out_cap)
        np.copyto(cache._buf_n_dec, out_nd)
        max_dd, _peak, trough_idx, n_days = pool_and_drawdown_njit(
            daily, cache.date_axis_idx, cache.axis_len,
            cache._buf_levels, cache._buf_has_row)
        cached = {c: out_ret[int(starts[c]): int(starts[c]) + int(out_nr[c])]
                  for c in range(n_codes)}
        bundle = cache.bundle_from_buffers(
            self.study, cached, float(max_dd), int(trough_idx),
            int(n_days), False)
        levels = np.where(cache._buf_has_row > 0, cache._buf_levels, np.nan)
        return bundle, levels

    def _block_pnl(self, levels: np.ndarray) -> List[float]:
        """The level change per test block of a pooled path (NaN where
        no row) — the block's last level less the level before it."""
        bounds = self.plan.axis_bounds
        valid = np.flatnonzero(~np.isnan(levels))
        out: List[float] = []
        prev = 0.0
        before = valid[valid < bounds[0]]
        if before.size:
            prev = float(levels[int(before[-1])])
        for k in range(self.plan.n_folds):
            inside = valid[(valid >= bounds[k]) & (valid < bounds[k + 1])]
            if inside.size == 0:
                out.append(0.0)
                continue
            last = float(levels[int(inside[-1])])
            out.append(round(last - prev, 4))
            prev = last
        return out

    def path_of(self, final_cfg: KernelParams,
                fold_kernels: Sequence[KernelParams]) -> WalkPath:
        """The walk-forward record of one training — see
        :class:`WalkPath`. The TRAINING SEGMENT is the final kernel's
        fold-0 grade (its trailing lookback window before the first
        boundary, a flat start, the forced liquidation on the window's
        last bar); the TEST SEGMENT starts flat at the first boundary
        under the stitched column (fold ``k``'s kernel on test block
        ``k``); ``levels`` is the decay grade's path: the training
        window's level, then the test blocks' on top of it."""
        cache = self.cache
        plan = self.plan
        train_bundle, train_pooled = self.grade_train(
            final_cfg, 0, capture_pooled=True)
        conf = self.stitch(fold_kernels, final_cfg)
        test_daily = np.full(cache.n_rows, np.nan, dtype=np.float64)
        test_fast, test_levels = self._run_segment(
            conf, plan.ends[0], cache.code_ends, self.test_liq, test_daily)
        levels = np.full(cache.axis_len, np.nan, dtype=np.float64)
        train_end = 0.0
        for date, value in zip(train_pooled["dates"], train_pooled["levels"]):
            levels[self._slot_of[date]] = value
            train_end = float(value)
        slots = np.flatnonzero(~np.isnan(test_levels))
        levels[slots] = train_end + test_levels[slots]
        return WalkPath(
            conf, levels, train_bundle, test_fast,
            self._block_pnl(test_levels),
            [cache.axis_dates[int(t)] for t in slots],
            test_levels[slots].copy(),
            self.mkt_levels_axis, self.mkt_test_axis[slots],
            self.mkt_block_pnl)

    def weighted_grade(self, path: WalkPath,
                       include_training: Optional[bool] = None) -> dict:
        """The EXPONENTIAL-DECAY grade of a walk-forward record, in
        ALPHA/BETA space: every graded date's PnL increment weighs
        ``2 ** (-age / half_life)`` from the latest date, and the loss /
        calmar grade the ALPHA equity — the strategy's weighted path
        less the market chords' (``alpha means extra profit from the
        fluctuation``) — by the Calmar loss against the UNSCALED peak
        capital the record deployed. The constraint stays on the
        strategy's REAL weighted drawdown (capital preservation) and the
        no-trade refusal on its own trade count; the raw faces (``pnl``
        / ``total_return`` / ``max_dd_pct`` / the annualized faces) are
        kept beside the alpha / beta faces, so a consumer of the former
        contract reads the same numbers it always did.

        With the training window (the default under ``grade_training``)
        the path is the whole record — the fold-0 lookback window under
        the final kernel at its lightest weights, the test blocks on top
        of their level — and the capital the larger of the two segments'
        peaks; without them it is the test segment alone (its own
        capital). Unweighted when the protocol runs without a half-life
        (the path IS the grade)."""
        if include_training is None:
            include_training = bool(self.cfg.grade_training)
        cache = self.cache
        train_b, test_b = path.train_bundle, path.test_bundle
        base = {
            "risk_score": None,
            "weighted": self.date_weights is not None,
            "includes_training": bool(include_training),
        }
        if include_training:
            valid = np.flatnonzero(~np.isnan(path.levels))
            series = path.levels[valid]
            market = path.market_levels[valid]
            capital = max(float(train_b.get("capital") or 0.0),
                          float(test_b.get("capital") or 0.0))
            n_trades = (int(train_b.get("n_trades") or 0)
                        + int(test_b.get("n_trades") or 0))
            n_decisions = (int(train_b.get("n_decisions") or 0)
                           + int(test_b.get("n_decisions") or 0))
            mkt_by_code = self.mkt_pnl_by_code("full")
            per_code: Dict[str, dict] = {}
            for code in cache.codes:
                rows = [((bundle.get("per_code") or {}).get(code) or {})
                        for bundle in (train_b, test_b)]
                pnl_c = round(sum(float(r.get("pnl") or 0.0)
                                  for r in rows), 4)
                per_code[code] = {
                    "pnl": pnl_c,
                    "alpha_pnl": round(pnl_c - mkt_by_code.get(code, 0.0),
                                       4),
                    "capital": round(max(float(r.get("capital") or 0.0)
                                         for r in rows), 4),
                    "n_decisions": sum(int(r.get("n_decisions") or 0)
                                       for r in rows),
                }
            dates = [cache.axis_dates[int(t)] for t in valid]
            liquidated = (float(train_b.get("pnl") or 0.0)
                          + float(test_b.get("pnl") or 0.0))
        else:
            series = path.test_levels
            market = path.market_test_levels
            valid = np.array([self._slot_of[d] for d in path.test_dates],
                             dtype=np.int64)
            capital = float(test_b.get("capital") or 0.0)
            n_trades = int(test_b.get("n_trades") or 0)
            n_decisions = int(test_b.get("n_decisions") or 0)
            mkt_by_code = self.mkt_pnl_by_code("test")
            per_code = {
                code: {**row, "alpha_pnl": round(
                    float(row.get("pnl") or 0.0)
                    - mkt_by_code.get(code, 0.0), 4)}
                for code, row in (test_b.get("per_code") or {}).items()}
            dates = path.test_dates
            liquidated = float(test_b.get("pnl") or 0.0)
        if valid.size == 0 or capital <= 0.0 or not n_trades:
            return {
                "loss": CALMAR_LOSS.NO_TRADE_LOSS, "calmar": 0.0,
                "n_trades": 0, "constraint_ok": False, "no_trades": True,
                "constraint_deficit": 1.0, "total_return": 0.0,
                "max_dd_pct": 0.0, "violation": False, "pnl": 0.0,
                "capital": round(capital, 4), "n_decisions": n_decisions,
                "dd_trough_date": None, "per_code": per_code, **base,
                **annualized_faces(0.0, capital, 0),
            }
        # The recorded path's last point of a segment is the mark BEFORE
        # its forced liquidation; the grade's PnL lands on the liquidated
        # total (what every other grade's PnL is), weighed like the last
        # date's own increment — unweighted the path IS the grade and
        # the test-only grade is the test segment's own, key for key. The
        # ALPHA side carries the same correction on the strategy's
        # increments only — the market chords realize at each block's
        # last close, their level needs none.
        if self.date_weights is None:
            equity = series
            pnl = liquidated
            alpha_eq = series - market
            alpha_pnl = liquidated - float(market[-1])
            beta_pnl = float(market[-1])
        else:
            weights = self.date_weights[valid]
            equity = np.cumsum(weights * np.diff(series, prepend=0.0))
            pnl = float(equity[-1]
                        + weights[-1] * (liquidated - series[-1]))
            alpha_eq = np.cumsum(
                weights * np.diff(series - market, prepend=0.0))
            alpha_pnl = float(alpha_eq[-1]
                              + weights[-1] * (liquidated - series[-1]))
            beta_pnl = float(np.cumsum(
                weights * np.diff(market, prepend=0.0))[-1])
        peak = np.maximum.accumulate(np.maximum(equity, 0.0))
        drawdowns = peak - equity
        j_trough = int(np.argmax(drawdowns))
        max_dd = float(drawdowns[j_trough])
        a_peak = np.maximum.accumulate(np.maximum(alpha_eq, 0.0))
        a_drawdowns = a_peak - alpha_eq
        a_j = int(np.argmax(a_drawdowns))
        a_dd = float(a_drawdowns[a_j])
        n_days = int(valid.size)
        bundle = CALMAR_LOSS.evaluate(LossEvaluation(
            returns=[0.0] * n_trades, max_dd_abs=max_dd,
            total_pnl=alpha_pnl, total_capital=capital,
            n_decisions=n_decisions))
        bundle.update({
            "pnl": round(pnl, 4),
            # the raw face (the loss above evaluated the alpha pnl)
            "total_return": (round(pnl / capital, 6)
                             if capital > 0.0 else 0.0),
            "capital": round(capital, 4),
            "n_decisions": n_decisions,
            "dd_trough_date": dates[j_trough],
            "per_code": per_code,
            "alpha_dd_abs": round(a_dd, 4),
            "alpha_dd_pct": (round(a_dd / capital, 6)
                             if capital > 0.0 else 0.0),
            "alpha_dd_trough_date": dates[a_j],
            **base,
            **annualized_faces(pnl, capital, n_days),
            **excess_faces(alpha_pnl, beta_pnl, capital, n_days),
        })
        return bundle

    def reference_test(self, path: WalkPath, cfg: KernelParams) -> dict:
        """The path's stitched column on its TEST SEGMENT through the
        REFERENCE engine (the collector's own blend frame with the column
        written over it — the engine reads nothing else off the signal
        layer): decisions with their reasons and the OFFICIAL RISK SCORE
        — the former protocol's holdout grade on the walk-forward's test
        rows. Written onto the path's ``test_bundle`` and returned."""
        cache = self.cache
        conf = path.conf
        columns = {
            code: np.ascontiguousarray(
                conf[int(self.plan.ends[0, c]):int(cache.code_ends[c])],
                dtype=np.float64)
            for c, code in enumerate(cache.codes)}
        study = self.study
        study.backtester.prepare("full")
        per_code = run_evaluation(study, cfg, segment="test",
                                  frames=self._test_frames, search=False,
                                  confidence=columns)
        agg = aggregate(per_code)
        bundle = CALMAR_LOSS.evaluate(LossEvaluation(
            returns=list(agg["returns"]),
            max_dd_abs=float(agg["dd"].get("max_dd") or 0.0),
            total_pnl=float(agg["total_pnl"]),
            total_capital=float(agg["total_capital"]),
            n_decisions=int(agg["n_decisions"]),
        ))
        mkt = self.mkt_pnl_by_code("test")
        beta_pnl = sum(mkt.get(code, 0.0) for code in self.study.codes)
        alpha_pnl = float(agg["total_pnl"]) - beta_pnl
        bundle.update({
            "pnl": round(agg["total_pnl"], 4),
            "capital": round(agg["total_capital"], 4),
            "dd_trough_date": agg["dd"].get("trough_date"),
            "n_decisions": agg["n_decisions"],
            "per_code": {
                c: {"pnl": round(r["pnl"], 4),
                    "alpha_pnl": round(r["pnl"] - mkt.get(c, 0.0), 4),
                    "capital": round(r["capital"], 4),
                    "n_decisions": len(r["decisions"])}
                for c, r in per_code.items()},
            **annualized_faces(
                float(agg["total_pnl"]), float(agg["total_capital"]),
                int(agg["dd"].get("n_days") or 0)),
            **excess_faces(alpha_pnl, beta_pnl, float(agg["total_capital"]),
                           int(agg["dd"].get("n_days") or 0)),
        })
        if not bundle.get("no_trades") and not bundle.get("violation"):
            bundle["risk_score"] = official_risk_score(
                per_code, self._test_frames)
        else:
            bundle["risk_score"] = None
        path.test_bundle = bundle
        return bundle

    def weight_shares(self) -> Dict[str, float]:
        """How the decay splits between the training window (the rows
        before the first boundary — from the earliest graded slot, the
        first fold-0 window start: the forgotten rows weigh nothing) and
        the test blocks (the report's record); unweighted → 0 / 1."""
        if self.date_weights is None:
            return {"training": 0.0, "test": 1.0}
        burnin = self.plan.axis_bounds[0]
        first_slot = burnin
        for c in range(self.cache.n_codes):
            if self.plan.active[0, c]:
                first_slot = min(first_slot, int(
                    self.cache.date_axis_idx[int(self.plan.starts[0, c])]))
        total = float(self.date_weights[first_slot:].sum())
        first = float(self.date_weights[first_slot:burnin].sum())
        if total <= 0.0:
            return {"training": 0.0, "test": 1.0}
        return {"training": round(first / total, 4),
                "test": round(1.0 - first / total, 4)}


__all__ = ["FoldPlan", "WalkForwardCfg", "WalkForwardEvaluator", "WalkPath"]
