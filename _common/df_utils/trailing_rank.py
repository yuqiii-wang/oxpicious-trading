"""Trailing-window ORDINAL rank — the own-history rank at the 5y cap.

The dense ordinal rank (1 = the highest value, ties break to the
EARLIER row) of each value within its group's TRAILING ``window``
frame rows ending at it — the 2026-12-15 lookback cap's conversion of
the whole-history rank convention (analysis.mov_ave_rsi_ranks /
analysis.debt_rsi_ranks: the rank used to run over the code's full
history; every consumer reads it through ``rank`` and the group's
``MAX(rank)``, so a trailing window narrows the distribution without
touching any reader).

HOST-NUMPY BOUNDARY per cudf-dtypes (a per-row sliding rank has no
cuDF-native form): per group the valid values unwrap once and the
counts come off a (t-block × window-slice) boolean comparison grid —
``rank_t = 1 + #{j in window, v_j > v_t} + #{j in window, v_j == v_t,
j earlier than t}``. NaN values contribute nothing (they occupy window
space, mirroring the shared rolling helpers' NaN-skip semantics) and
stay NULL.
"""
from __future__ import annotations

import numpy as np

#: Rows per block on the t axis — bounds the comparison grid at
#: block x (block + window) cells.
_BLOCK: int = 2048


def trailing_ordinal_rank(values: np.ndarray, group_starts: np.ndarray,
                          window: int) -> np.ndarray:
    """The trailing-window dense ordinal rank (float64, NaN = unranked)
    of a (code, date)-sorted frame's ``values`` column.

    ``values``: float64 host array, the column to rank.
    ``group_starts``: int64 host array, the frame position each group
    starts at (one group = one code; rows contiguous and date-ascending
    — the frames this serves are sorted by (sec_type, code, date)).
    ``window``: the trailing frame-row window (the 5y cap = 1260).
    """
    values = np.asarray(values, dtype=np.float64)
    starts = np.asarray(group_starts, dtype=np.int64)
    n = values.shape[0]
    out = np.full(n, np.nan)
    if n == 0:
        return out
    bounds = np.append(starts, n)
    for lo, hi in zip(bounds[:-1].tolist(), bounds[1:].tolist()):
        out[lo:hi] = _block_rank(values[lo:hi], window)
    return out


def _block_rank(v: np.ndarray, window: int) -> np.ndarray:
    """One group's ranks (``v`` is the group's contiguous slice)."""
    m = v.shape[0]
    out = np.full(m, np.nan)
    pos_all = np.flatnonzero(~np.isnan(v)).astype(np.int64)
    if pos_all.size == 0:
        return out
    vv_all = v[pos_all]
    for start in range(0, pos_all.size, _BLOCK):
        stop = min(start + _BLOCK, pos_all.size)
        t_pos = pos_all[start:stop]
        # the window's first valid-row candidate per t (positions are
        # ascending, so each j range is a contiguous slice)
        j_from = int(np.searchsorted(pos_all, t_pos[0] - (window - 1),
                                     side="left"))
        j_pos = pos_all[j_from:stop]
        j_val = vv_all[j_from:stop]
        in_window = (j_pos[None, :] <= t_pos[:, None]) \
            & (j_pos[None, :] >= t_pos[:, None] - (window - 1))
        t_val = vv_all[start:stop]
        greater = j_val[None, :] > t_val[:, None]
        ties_earlier = (j_val[None, :] == t_val[:, None]) \
            & (j_pos[None, :] < t_pos[:, None])
        counts = ((greater | ties_earlier) & in_window).sum(axis=1)
        out[t_pos] = counts + 1.0
    return out


__all__ = ["trailing_ordinal_rank"]
