"""PositionTrack — the POSITION today kernel's rolling position state.

The strategy's own HELD POSITION, stored bar by bar as the engine's book
would hold it (2026-12-13, user-directed "one position kernel (store a
rolling position that on low position to encourage buy, otherwise
discourage buy but more sell)"):

  - the POSITION is the book entering the bar — the lots held after the
    previous bar's trade (one lot = one full-confidence BUY = 100 qty
    units). It is a stored state: a BUY adds its confidence / 100 lots,
    a SELL exits its confidence percent OF THE CURRENT POSITION;
  - LOW / HIGH is judged against the ROLLING REFERENCE — the larger of
    one full lot (:data:`FULL_LOT`) and the largest position the
    strategy held over the trailing ``window`` bars (the standard year).
    The position level is ``2 × lots / reference − 1`` clipped to
    [-1, 1]: empty reads -1, the reference reads +1;
  - the level is the kernel's tilt: ``tilt = -weight × level`` — a LOW
    position tilts towards buying (and away from selling), a HIGH one
    towards selling (and away from buying).

GATE-CONTROL / AMPLIFICATION-ONLY INVARIANT (2026-12-14):
  The gate kernel has ultimate control over whether a signal triggers.
  All today kernels (valuation / risk / position) sit BEHIND the gate as
  confidence scalers only:
    - inactive bars (``base == 0``) stay 0 — never triggered;
    - active bars (gate fired, ``|base| >= conf_threshold``) are scaled
      by ``1 + side * total_tilt`` and clamped to ``[conf_threshold,
      100.0]`` on ``base``'s own side — never flipped and never cancelled
      below the dust threshold into a veto.

THE BOOK MIRRORS THE ENGINE (``strategy/_trading/engine.py``,
``backtest_single_code``) rule for rule, so the state the kernel reads
is the position the engine itself holds when it replays the scaled
signals — no second pass, no approximation:

  - a bar trades only when its scaled confidence clears the blend's
    dust threshold (``tune_signals`` zeroes the rest before the engine);
  - a bar with a missing / non-positive high, low or close never trades,
    and neither does each code's LAST bar (reserved for the final
    liquidation);
  - a BUY always executes and stamps the last-BUY bar; a SELL executes
    only after ``min_holding_period`` bars since that stamp, only into
    a non-empty book, and never as dust (under 0.01 qty units).

The state is SELF-CONSISTENT: the book is updated with the confidence
AFTER this kernel's own scaling, so the position read at bar t is the
position the engine holds entering t.

THE ROLLING REFERENCE is the sliding-window maximum of a step function
(the position only changes on trade bars). Past values are kept in a
monotonic deque timestamped at their LAST holding bar — a value that
started before the window and ended inside it still counts, a value
whose last holding bar left the window does not; the current position
always counts. So the reference is exact at every trade bar while the
walk visits only the bars that carry a signal.

cudf / numba note (cudf-dtypes): ONE per-frame HOST core compiled with
``@cached_njit`` — a sequential state recursion has no GPU-native
formulation and CPU numba preserves exact IEEE-754 float64 parity. The
columns unwrap once via ``host_array`` at entry and the results
materialize as plain float64 ndarrays.
"""
from __future__ import annotations

from typing import Tuple

import numpy as np
import pandas as pd

from _common.df_utils import host_array, safe_columns
from _common.numba_cache import NumbaCache, cached_njit
from strategy.factors_and_algos._kernel.data_definitions import FULL_LOT

#: The engine's dust SELL skip: a SELL below this many qty units never
#: executes (``qty_sold < 0.01`` in ``backtest_single_code``).
_DUST_QTY: float = 0.01

#: The OHLC columns the engine requires for a bar to trade.
_OHLC_COLS: Tuple[str, ...] = ("high_price", "low_price", "close_price")


@cached_njit
def _position_walk_kernel(
    base_h: np.ndarray,
    tilt_h: np.ndarray,
    candidates: np.ndarray,
    code_ids: np.ndarray,
    weight: float,
    window: int,
    floor_lot: float,
    threshold: float,
    min_hp: int,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Sequential rolling-position walk over ``candidates`` (the tradable
    gate-fired bar indices). Ring-buffer monotonic deque matches the
    Python ``collections.deque`` walk bit-for-bit."""
    n = base_h.shape[0]
    tilt_out = np.zeros(n, dtype=np.float64)
    level_out = np.full(n, np.nan, dtype=np.float64)
    confidence = np.zeros(n, dtype=np.float64)
    m = candidates.shape[0]
    if m == 0:
        return tilt_out, level_out, confidence

    # Monotonic deque backed by pre-allocated arrays of size m (at most
    # one push per candidate bar).
    peak_bar = np.empty(m, dtype=np.int64)
    peak_val = np.empty(m, dtype=np.float64)
    head = 0
    tail = 0

    cur_code = -1
    lots = 0.0
    last_buy = -1
    conf_floor = threshold if threshold > 0.0 else 0.0

    for idx in range(m):
        i = candidates[idx]
        rc = code_ids[i]
        if rc != cur_code:
            cur_code = rc
            lots = 0.0
            last_buy = -1
            head = 0
            tail = 0

        first_kept = i - window
        while head < tail and peak_bar[head] < first_kept:
            head += 1
        reference = lots
        if head < tail and peak_val[head] > reference:
            reference = peak_val[head]
        if reference < floor_lot:
            reference = floor_lot
        level = 2.0 * (lots / reference) - 1.0
        if level < -1.0:
            level = -1.0
        elif level > 1.0:
            level = 1.0

        decision = base_h[i]
        side = 1.0 if decision > 0.0 else -1.0
        total = tilt_h[i] - weight * level
        mag = abs(decision) * (1.0 + side * total)
        # Gate-control / amplification-only clamp: a today kernel scales
        # a gate-fired decision within [conf_floor, 100.0] on its own
        # side — never flips the side and never cancels below threshold.
        if mag < conf_floor:
            mag = conf_floor
        elif mag > 100.0:
            mag = 100.0
        value = side * mag

        tilt_out[i] = total
        level_out[i] = level
        confidence[i] = value

        # ---- the book: the engine's rules on the scaled confidence
        new_lots = lots
        if mag >= threshold and mag > 0.0:
            if value > 0.0:
                new_lots = lots + value / 100.0
                last_buy = i
            elif (
                last_buy >= 0
                and (i - last_buy) >= min_hp
                and lots > 0.0
                and mag * lots >= _DUST_QTY
            ):
                new_lots = lots * (1.0 - mag / 100.0)
                if new_lots < 0.0:
                    new_lots = 0.0
        if new_lots != lots:
            while tail > head and peak_val[tail - 1] <= lots:
                tail -= 1
            peak_bar[tail] = i - 1
            peak_val[tail] = lots
            tail += 1
            lots = new_lots

    return tilt_out, level_out, confidence


def _encode_code_ids(codes: np.ndarray) -> np.ndarray:
    """Map a sorted per-row code array to contiguous int32 group ids
    (0, 0, ..., 1, 1, ...) without hashing or pandas proxy overhead."""
    n = codes.shape[0]
    out = np.zeros(n, dtype=np.int32)
    if n <= 1:
        return out
    changes = codes[1:] != codes[:-1]
    np.cumsum(changes, dtype=np.int32, out=out[1:])
    return out


class PositionTrack:
    """Tracks the rolling position and applies the today kernels' tilt.

    One instance per blend call (stateless between calls). ``weight`` is
    the position kernel's weight, ``window`` its rolling reference's
    length in bars."""

    def __init__(self, weight: float, window: int) -> None:
        self.weight = float(weight)
        self.window = int(window)

    # ------------------------------------------------------------------
    @staticmethod
    def tradable_mask(df: pd.DataFrame) -> np.ndarray:
        """Per-row mask of the bars the engine would trade: a valid
        high / low / close, and not the code's last bar (reserved for
        the final liquidation)."""
        n = len(df)
        valid = np.ones(n, dtype=bool)
        columns = safe_columns(df)
        for col in _OHLC_COLS:
            if col not in columns:
                valid[:] = False
                break
            values = host_array(df[col]).astype(np.float64, copy=False)
            # NaN (v != v) and non-positive readings never trade.
            valid &= (values == values) & (values > 0.0)
        if n == 0:
            return valid
        codes = host_array(df["code"])
        is_last = np.empty(n, dtype=bool)
        is_last[:-1] = codes[1:] != codes[:-1]
        is_last[-1] = True
        return valid & ~is_last

    @staticmethod
    def code_ids_of(df: pd.DataFrame) -> np.ndarray:
        """Contiguous int32 code-group ids for a (code, date)-sorted frame."""
        if len(df) == 0:
            return np.zeros(0, dtype=np.int32)
        return _encode_code_ids(host_array(df["code"]))

    # ------------------------------------------------------------------
    def run_arrays(
        self,
        base_h: np.ndarray,
        tilt_h: np.ndarray,
        tradable: np.ndarray,
        code_ids: np.ndarray,
        *,
        conf_threshold: float,
        min_holding_period: int,
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Array-level entry point shared by ``run()`` and the GPU
        :class:`KernelDeviceCache` — avoids redundant DataFrame unwraps."""
        n = base_h.shape[0]
        if n == 0:
            return (
                np.zeros(0, dtype=np.float64),
                np.zeros(0, dtype=np.float64),
                np.zeros(0, dtype=np.float64),
            )
        candidates = np.flatnonzero((base_h != 0.0) & tradable).astype(
            np.int64, copy=False,
        )
        return _position_walk_kernel(
            np.ascontiguousarray(base_h, dtype=np.float64),
            np.ascontiguousarray(tilt_h, dtype=np.float64),
            candidates,
            np.ascontiguousarray(code_ids, dtype=np.int32),
            self.weight,
            self.window,
            FULL_LOT,
            float(conf_threshold),
            int(min_holding_period),
        )

    def run(
        self,
        df: pd.DataFrame,
        base: pd.Series,
        tilt: pd.Series,
        *,
        conf_threshold: float,
        min_holding_period: int,
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Walk the frame's signal bars and return, one entry per frame
        row, ``(tilt, level, confidence)``:

          - ``tilt``   — the TOTAL today tilt (the valuation / risk tilt
            ``tilt`` plus this kernel's own), 0 where no signal fires;
          - ``level``  — the position level read at the bar [-1, 1],
            NaN where no signal fires;
          - ``confidence`` — the scaled consolidated confidence: the
            gate/history decision ``base`` × (1 + tilt) for a BUY and ×
            (1 − tilt) for a SELL, clamped to ``[conf_threshold, 100]``
            on its own side (a today kernel only scales a decision the
            gate already fired — it never triggers, never flips, and
            never cancels a gate-fired signal below the dust threshold).

        The frame must be sorted by (code, date).
        """
        if len(df) == 0:
            return (
                np.zeros(0, dtype=np.float64),
                np.zeros(0, dtype=np.float64),
                np.zeros(0, dtype=np.float64),
            )
        base_h = host_array(base).astype(np.float64, copy=False)
        tilt_h = host_array(tilt).astype(np.float64, copy=False)
        return self.run_arrays(
            base_h, tilt_h, self.tradable_mask(df), self.code_ids_of(df),
            conf_threshold=conf_threshold,
            min_holding_period=min_holding_period,
        )


def _prewarm_position_kernel() -> None:
    _position_walk_kernel(
        np.array([20.0, -20.0, 0.0], dtype=np.float64),
        np.zeros(3, dtype=np.float64),
        np.array([0, 1], dtype=np.int64),
        np.zeros(3, dtype=np.int32),
        0.5, 252, FULL_LOT, 5.0, 1,
    )


NumbaCache.register("_kernel.position._position_walk_kernel", _prewarm_position_kernel)

__all__ = ["PositionTrack"]
