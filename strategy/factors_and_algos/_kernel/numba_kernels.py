"""Disk-cached Numba CPU (``@cached_njit``) and CUDA (``@cached_cuda_jit``)
kernels for singleton strategy kernel blending, search backtesting,
pooled drawdown, CSCV PBO, and paired block-bootstrap grading.

Every kernel here is decorated with :func:`_common.numba_cache.cached_njit`
or :func:`_common.numba_cache.cached_cuda_jit` (forcing ``cache=True`` under
``NUMBA_CACHE_DIR = <repo>/.cache/numba``) and registered with
:class:`_common.numba_cache.NumbaCache` so compiled machine code / cubins
persist on disk across processes and prewarm once before compute.

Backend selection (per ``cudf-dtypes`` FMA & bit-parity rules):

- **Family signal computation** (``algo.apply_signals`` across all families)
  stays on GPU via ``cudf.pandas`` (CUDA), run ONCE per segment and cached
  into contiguous host arrays by :class:`SegmentArrayCache`.
- **Kernel blend + search backtest + pooled DD** run via
  ``@cached_njit(parallel=True, nogil=True)`` across codes: preserves exact
  IEEE-754 float64 parity (no NVVM ``fmad=true`` contraction across
  ``|gate_raw| >= threshold`` or ``qty_sold < 0.01`` boundaries) with zero
  per-trial H2D/D2H round-trip latency — a whole search evaluation costs
  ~0.3 ms at 1 code, ~0.3 ms at 10, ~1.2 ms at 60 (2026-12-14), so the
  trial loop stays on the CPU where the arrays already are.
- **CSCV PBO** replays the reference span-Calmar loop op-for-op (carried
  cash / peak / drawdown / total state across the stitched blocks — the
  operation ORDER is what makes it bit-identical) with half-complement
  symmetry (6,435 pairs carry all 12,870 splits): one thread per (split,
  trial) in a ``@cached_cuda_jit`` kernel (GPU utilization 85% mean over a
  sustained loop; ~25 ms for 400 trials), a ``prange`` CPU twin (~230 ms)
  — the NumPy loop it replaced took ~32 s.
- **GateBootstrap** fuses the stationary-index recurrence and per-replicate
  path statistics (cumsum, running peak, max drawdown, annualized return,
  Calmar) into ``@cached_njit(parallel=True, nogil=True)`` kernels with zero
  ``(chunk, T)`` temporary matrices while consuming the exact
  ``np.random.default_rng`` draws for bit-identical CIs. CPU only on
  purpose: the CI bound is a ship-gate input and CUDA's ``pow`` is not
  libm's (an ulp there is a gate flip on a boundary).

EXACTNESS CONTRACT — every kernel here REPLACES a pandas / Python reference
that still exists (``KernelPipeline.blend`` + ``PositionTrack``,
``strategy._trading.engine``, ``TrialDiagnostics._span_calmar`` /
``cscv_pbo_reference``, ``GateBootstrap._stats``) and is verified
bit-identical against it (``temp_scripts/verify_fastpath_equiv_2026-12-14.py``,
``verify_cscv_exact_2026-12-14.py``). Change a reference's operation order
and its kernel must change with it. The four traps that bit on the way:

  1. divide — ``a / b`` is not ``a * (1 / b)``;
  2. Python 3.12's builtin ``sum()`` over floats is Neumaier-compensated —
     a kernel's running ``+=`` drifts an ulp on most lists
     (:func:`_sum_step` / :func:`_sum_close` replicate it);
  3. the daily rows normalize on the first BUY's STORED (6-dp) fill price,
     not the raw fill the trade loop used;
  4. a carried-state reduction (the CSCV span Calmar) has no bit-exact
     per-block shortcut — replay it.

Import-order contract: import ONLY AFTER ``bootstrap_runtime()`` /
``NumbaCache.ensure_cache_dir()`` has pinned ``NUMBA_CACHE_DIR`` and
activated ``cudf.pandas``; then call ``NumbaCache.prewarm()`` (incremental —
it warms only what is not warmed yet) so the disk cache is read up front.
"""
from __future__ import annotations

import itertools
import math
from typing import Tuple

import numpy as np
from numba import cuda, prange

from _common.numba_cache import (
    NumbaCache,
    cached_cuda_jit,
    cached_njit,
    cuda_is_available,
)
from strategy._trading.constants import TRADING_DAYS_PER_YEAR
from strategy.factors_and_algos._kernel.data_definitions import (
    DEFAULT_HISTORY_DESCRIPTOR,
    FULL_LOT,
    HISTORY_DESCRIPTORS,
    HISTORY_LAGS,
)

#: Dust SELL threshold (mirrors ``backtest_single_code`` and ``PositionTrack``).
_DUST_QTY: float = 0.01
#: History epsilon (mirrors ``KernelPipeline._HIST_EPS``).
_HIST_EPS: float = 1e-12
#: The history tensor's descriptor axis length and the ``total``
#: descriptor's registry position (the descriptor a pre-2026-12-15
#: 2-D day matrix names).
_N_HISTORY_DESCRIPTORS: int = len(HISTORY_DESCRIPTORS)
_IDX_HISTORY_TOTAL: int = next(
    spec.index for spec in HISTORY_DESCRIPTORS
    if spec.name == DEFAULT_HISTORY_DESCRIPTOR)
#: NUMERIC(18,6) overflow safety clamp (mirrors ``engine._round6``).
_ROUND6_LIMIT: float = 999_999_999_999.999999


# ---------------------------------------------------------------------------
# Rounding helpers (mirrors engine._round6 / engine._round2)
# ---------------------------------------------------------------------------
@cached_njit(inline="always")
def _r6(x: float) -> float:
    v = round(x, 6)
    if v > _ROUND6_LIMIT:
        return _ROUND6_LIMIT
    if v < -_ROUND6_LIMIT:
        return -_ROUND6_LIMIT
    return v


@cached_njit(inline="always")
def _r2(x: float) -> float:
    return round(x, 2)


@cached_njit(inline="always")
def _sum_step(s: float, c: float, x: float) -> Tuple[float, float]:
    """One step of CPython's builtin ``sum()`` over floats — Neumaier's
    compensated summation (Python 3.12+), with the ``x or 0.0`` the
    engine's generator applies. Returns the carried ``(sum, compensation)``
    so a kernel's total is bit-identical to the Python ``sum(...)`` it
    replaces (a naive running ``+=`` drifted one ulp on 3 of 60 trials)."""
    if x == 0.0:
        x = 0.0
    t = s + x
    if abs(s) >= abs(x):
        c += (s - t) + x
    else:
        c += (x - t) + s
    return t, c


@cached_njit(inline="always")
def _sum_close(s: float, c: float) -> float:
    """The closed total of :func:`_sum_step` (CPython folds the
    compensation in only when it is non-zero — the sign of a zero total
    is preserved)."""
    return (s + c) if c != 0.0 else s


@cached_njit(inline="always")
def _history_reading(kind: int, cnt: float, tot: float, mx: float,
                     pot_total: float) -> float:
    """One DESCRIPTOR's reading of a lag day's side measures — the
    registry position is the kind (0 ``any`` · 1 ``count`` · 2 ``total``
    · 3 ``mean`` · 4 ``max``), in the exact operation order of
    ``pipeline.DayReadings.of_descriptor``."""
    if kind == 0:
        return 100.0 if cnt > 0.0 else 0.0
    if kind == 1:
        return 100.0 * cnt / pot_total
    if kind == 2:
        return tot / pot_total
    if kind == 3:
        return tot / cnt if cnt > 0.0 else 0.0
    return mx


# ---------------------------------------------------------------------------
# 1. Fused multi-code kernel blend (gate + history descriptor tensor + amplify
#    + the continuous kernels)
# ---------------------------------------------------------------------------
@cached_njit(nogil=True)
def _blend_single_code_njit(
    sigs: np.ndarray,
    lo: int,
    hi: int,
    gate_w: np.ndarray,
    pot_w: np.ndarray,
    hist_w: np.ndarray,
    gate_total: float,
    pot_total: float,
    hist_total: float,
    amplify: float,
    threshold: float,
    conf_floor: float,
    has_today: bool,
    dim_scores: np.ndarray,
    dim_w: np.ndarray,
    w_pos: float,
    tradable: np.ndarray,
    pos_window: int,
    min_hp: int,
    out_conf: np.ndarray,
) -> None:
    """Single-code slice of :func:`blend_segment_njit`. Kept as a separate
    compiled helper so the outer ``prange`` loop has clean SSA form with no
    conditional-allocation parfor cycles."""
    n_fam = gate_w.shape[0]
    n_lags = hist_w.shape[0]
    n_desc = hist_w.shape[1]
    n_dims = dim_w.shape[0]
    n_c = hi - lo
    buf_n = n_c if (w_pos > 0.0 and n_c > 0) else 1
    peak_bar = np.empty(buf_n, dtype=np.int64)
    peak_val = np.empty(buf_n, dtype=np.float64)
    head = 0
    tail = 0
    lots = 0.0
    last_buy = -1

    for i in range(lo, hi):
        # (1) Gate kernel
        if gate_total > 0.0:
            g_sum = 0.0
            for f in range(n_fam):
                w = gate_w[f]
                if w != 0.0:
                    g_sum += w * sigs[f, i]
            # A division, not a multiply by the reciprocal — the exact
            # op KernelPipeline.blend performs (bit-identical conf).
            gate_raw = g_sum / gate_total
            if gate_raw > 100.0:
                gate_raw = 100.0
            elif gate_raw < -100.0:
                gate_raw = -100.0
        else:
            gate_raw = 0.0

        # I1: gate alone triggers
        if threshold > 0.0:
            fired = abs(gate_raw) >= threshold
        else:
            fired = gate_raw != 0.0

        if not fired:
            out_conf[i] = 0.0
            continue

        # (2) History kernel — the DESCRIPTOR TENSOR (computed only on
        # fired bars). A lag day's reading per descriptor and side comes
        # off that day's signals: the accumulated families' side measures
        # in family order, then ONE division — never a reciprocal
        # (pipeline.DayReadings.of_descriptor's chain) — and the cells
        # accumulate in (lag, descriptor) order exactly as
        # KernelPipeline._history_score does. A `total`-only tensor is
        # the former day matrix term for term.
        if hist_total > 0.0 and pot_total > 0.0:
            h_sum = 0.0
            first = True
            for l_idx in range(n_lags):
                has_w = False
                for k in range(n_desc):
                    if (hist_w[l_idx, k, 0] != 0.0
                            or hist_w[l_idx, k, 1] != 0.0):
                        has_w = True
                        break
                if not has_w:
                    continue
                src = i - (l_idx + 1)
                cnt_buy = 0.0
                tot_buy = 0.0
                mx_buy = 0.0
                cnt_sell = 0.0
                tot_sell = 0.0
                mx_sell = 0.0
                if src >= lo:
                    for f in range(n_fam):
                        w = pot_w[f]
                        if w != 0.0:
                            s = sigs[f, src]
                            if s > 0.0:
                                cnt_buy += w
                                tot_buy += w * s
                                if s > mx_buy:
                                    mx_buy = s
                            elif s < 0.0:
                                cnt_sell += w
                                tot_sell += w * (-s)
                                if (-s) > mx_sell:
                                    mx_sell = -s
                for k in range(n_desc):
                    w_buy = hist_w[l_idx, k, 0]
                    w_sell = hist_w[l_idx, k, 1]
                    if w_buy == 0.0 and w_sell == 0.0:
                        continue
                    if src >= lo:
                        buy_r = _history_reading(
                            k, cnt_buy, tot_buy, mx_buy, pot_total)
                        sell_r = _history_reading(
                            k, cnt_sell, tot_sell, mx_sell, pot_total)
                        term = w_buy * buy_r - w_sell * sell_r
                    else:
                        # The grouped shift's leading edge: a row without a
                        # same-code source reads 0 (the reference's zero
                        # term).
                        term = 0.0
                    if first:
                        h_sum = term
                        first = False
                    else:
                        h_sum = h_sum + term
            hist_raw = h_sum / hist_total
        else:
            hist_raw = 0.0

        # (3) Agree → amplify, disagree → nullify (gate alone)
        if abs(hist_raw) > _HIST_EPS:
            if (hist_raw > 0.0 and gate_raw > 0.0) or (
                hist_raw < 0.0 and gate_raw < 0.0
            ):
                base = gate_raw + amplify * hist_raw
                if base > 100.0:
                    base = 100.0
                elif base < -100.0:
                    base = -100.0
            else:
                base = gate_raw
        else:
            base = gate_raw

        # (4) The continuous kernels (inert at weight 0 → bit-identical base)
        if not has_today:
            out_conf[i] = base
            continue

        # The curve dims' tilts — a SIGNED weight (direction × weight)
        # per live dim in registry order, the same terms in the same
        # order ContinuousKernelBank accumulates them (a non-live dim
        # adds NO term, not a zero one).
        tilt = 0.0
        for d in range(n_dims):
            wd = dim_w[d]
            if wd != 0.0:
                tilt += wd * dim_scores[d, i]

        if w_pos > 0.0:
            if tradable[i] == 0:
                # Mirrors PositionTrack: non-tradable bars output 0.0
                out_conf[i] = 0.0
                continue
            first_kept = i - pos_window
            while head < tail and peak_bar[head] < first_kept:
                head += 1
            reference = lots
            if head < tail and peak_val[head] > reference:
                reference = peak_val[head]
            if reference < FULL_LOT:
                reference = FULL_LOT
            level = 2.0 * (lots / reference) - 1.0
            if level < -1.0:
                level = -1.0
            elif level > 1.0:
                level = 1.0

            side = 1.0 if base > 0.0 else -1.0
            # THE LIGHT SIDE ONLY (2026-12-15): the level counts where the
            # book is below the middle of its rolling range —
            # tilt + w_pos × min(level, 0), the exact chain of
            # ``position._position_walk_kernel``; a heavy book adds nothing.
            light = level if level < 0.0 else 0.0
            total_tilt = tilt + w_pos * light
            mag = abs(base) * (1.0 + side * total_tilt)
            if mag < conf_floor:
                mag = conf_floor
            elif mag > 100.0:
                mag = 100.0
            value = side * mag
            out_conf[i] = value

            # The REFERENCE book — the engine's rules on the UN-SCALED
            # decision (the curve dims' tilt only, never this dim's own
            # term): the level is read off the book this dim leaves
            # behind, so the walk is not fed its own scaling.
            book_mag = abs(base) * (1.0 + side * tilt)
            if book_mag < conf_floor:
                book_mag = conf_floor
            elif book_mag > 100.0:
                book_mag = 100.0
            book_value = side * book_mag
            new_lots = lots
            if book_mag >= threshold and book_mag > 0.0:
                if book_value > 0.0:
                    new_lots = lots + book_value / 100.0
                    last_buy = i
                elif (
                    last_buy >= 0
                    and (i - last_buy) >= min_hp
                    and lots > 0.0
                    and book_mag * lots >= _DUST_QTY
                ):
                    new_lots = lots * (1.0 - book_mag / 100.0)
                    if new_lots < 0.0:
                        new_lots = 0.0
            if new_lots != lots:
                while tail > head and peak_val[tail - 1] <= lots:
                    tail -= 1
                peak_bar[tail] = i - 1
                peak_val[tail] = lots
                tail += 1
                lots = new_lots
        else:
            side = 1.0 if base > 0.0 else -1.0
            scaled = base * (1.0 + side * tilt)
            if scaled > 100.0:
                scaled = 100.0
            elif scaled < -100.0:
                scaled = -100.0
            same_side = (scaled > 0.0 and base > 0.0) or (
                scaled < 0.0 and base < 0.0
            )
            mag = abs(scaled) if same_side else 0.0
            if mag < conf_floor:
                mag = conf_floor
            out_conf[i] = side * mag


@cached_njit(parallel=True, nogil=True)
def blend_segment_njit(
    sigs: np.ndarray,
    code_starts: np.ndarray,
    code_ends: np.ndarray,
    gate_w: np.ndarray,
    pot_w: np.ndarray,
    hist_w: np.ndarray,
    amplify: float,
    threshold: float,
    dim_scores: np.ndarray,
    dim_w: np.ndarray,
    w_pos: float,
    tradable: np.ndarray,
    pos_window: int,
    min_hp: int,
    out_conf: np.ndarray,
) -> None:
    """Fused kernel blend over a pre-aligned multi-code segment.

    Exact mirror of :meth:`KernelPipeline.blend` invariants I1–I4:
      - I1: gate alone triggers (``|gate_raw| >= threshold`` if
        ``threshold > 0`` else ``gate_raw != 0``).
      - I2: every fired gate trades — the continuous scaling clamps
        magnitude to ``[threshold, 100.0]`` on the gate's own side.
      - I3: no amplifier flips the side.
      - I4: magnitude-only amplification; the position kernel mirrors
        :class:`PositionTrack` bit-for-bit on tradable fired bars.

    ``sigs`` has shape ``(F, N)`` float64 (NaNs pre-filled to 0.0).
    ``gate_w`` has shape ``(F,)`` float64 — the gate's per-family weights.
    ``pot_w`` has shape ``(F,)`` float64 — the same weights with the
    today-only families zeroed (what a day's readings accumulate).
    ``hist_w`` has shape ``(L, K, 2)`` float64 — the history DESCRIPTOR
    TENSOR: row ``k`` = lag ``k + 1``, ``K`` the descriptor registry's
    order, column 0 the cell's BUY-reading weight, column 1 its
    SELL-reading weight. A 2-D ``(L, 2)`` array is the former day
    matrix — read as the ``total`` descriptor's slice.
    ``dim_scores`` has shape ``(K, N)`` float64, C order — one row per
    live curve dim, its score at each row — and ``dim_w`` shape ``(K,)``
    its SIGNED weights (direction × weight), both in registry order.
    ``w_pos`` is the position dim's weight (its level comes out of the
    book walk — THE LIGHT SIDE ONLY since 2026-12-15: the walk keeps the
    UN-SCALED book, the term is ``w_pos × min(level, 0)``).
    Writes ``out_conf`` (shape ``(N,)`` float64) in place.
    """
    n_codes = code_starts.shape[0]
    n_fam = gate_w.shape[0]
    n_lags = hist_w.shape[0]
    # The tensor the per-code kernel reads (always 3-D: a compiled
    # function cannot let one variable be both a 2-D and a 3-D array). A
    # 2-D day matrix (lag × side) is the former shape — the `total`
    # descriptor's slice.
    tensor = np.zeros(
        (n_lags, _N_HISTORY_DESCRIPTORS, 2), dtype=np.float64)
    if hist_w.ndim == 2:
        tensor[:, _IDX_HISTORY_TOTAL, :] = hist_w
    else:
        tensor[:] = hist_w

    gate_total = 0.0
    for f in range(n_fam):
        gate_total += gate_w[f]

    # The day readings' normalizer — the accumulated families' gate
    # total (DayReadings' running sum over the same order).
    pot_total = 0.0
    for f in range(n_fam):
        pot_total += pot_w[f]

    hist_total = 0.0
    for l_idx in range(n_lags):
        for k in range(_N_HISTORY_DESCRIPTORS):
            hist_total += tensor[l_idx, k, 0] + tensor[l_idx, k, 1]

    has_today = w_pos > 0.0
    for d in range(dim_w.shape[0]):
        if dim_w[d] != 0.0:
            has_today = True
    conf_floor = threshold if threshold > 0.0 else 0.0

    for c in prange(n_codes):
        _blend_single_code_njit(
            sigs,
            code_starts[c],
            code_ends[c],
            gate_w,
            pot_w,
            tensor,
            gate_total,
            pot_total,
            hist_total,
            amplify,
            threshold,
            conf_floor,
            has_today,
            dim_scores,
            dim_w,
            w_pos,
            tradable,
            pos_window,
            min_hp,
            out_conf,
        )


# ---------------------------------------------------------------------------
# 2. Fused search-mode backtest + daily total_pnl (skips dicts & Sharpe)
# ---------------------------------------------------------------------------
@cached_njit(parallel=True, nogil=True)
def backtest_segment_njit(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    ft_delta_abs: np.ndarray,
    conf: np.ndarray,
    code_starts: np.ndarray,
    code_ends: np.ndarray,
    last_day_sell: np.ndarray,
    skip_code: np.ndarray,
    min_hp: int,
    band: float,
    fee_rate: float,
    ft: float,
    skip_final_liq: int,
    out_pnl: np.ndarray,
    out_capital: np.ndarray,
    out_n_decisions: np.ndarray,
    out_returns: np.ndarray,
    out_n_returns: np.ndarray,
    out_daily_pnl: np.ndarray,
) -> None:
    """Search-mode backtest + daily ``total_pnl`` across all codes.

    Mirrors ``strategy._trading.engine.backtest_single_code`` +
    ``compute_daily_rows`` (without building Python dicts, reason JSON, or
    rolling Sharpe ratios, which search never reads). Codes with
    ``skip_code[c] != 0`` (memo hits) are left untouched.
    """
    n_codes = code_starts.shape[0]
    use_ft = ft > 0.0
    ft_scale = ft / 100.0

    for c in prange(n_codes):
        if skip_code[c] != 0:
            continue
        lo = code_starts[c]
        hi = code_ends[c]
        n_c = hi - lo

        # Clear daily PnL slice to NaN (marks bars before first BUY or invalid close)
        for i in range(lo, hi):
            out_daily_pnl[i] = np.nan

        if n_c == 0:
            out_pnl[c] = 0.0
            out_capital[c] = 0.0
            out_n_decisions[c] = 0
            out_n_returns[c] = 0
            continue

        bar_dec_kind = np.zeros(n_c, dtype=np.int8)  # 0=none, 1=BUY, 2=SELL
        bar_tq = np.zeros(n_c, dtype=np.float64)
        bar_cb = np.zeros(n_c, dtype=np.float64)
        bar_real = np.zeros(n_c, dtype=np.float64)

        cash = 0.0
        total_qty = 0.0
        cost_basis_norm = 0.0
        last_buy_idx = -1
        first_buy_idx = -1
        anchor_price = -1.0

        # Per-code Σ realized_pnl over the SELL decisions, accumulated
        # exactly as ``sum(d["realized_pnl"] for d in SELLs)`` does.
        pnl_sum = 0.0
        pnl_comp = 0.0
        max_tq_after = -1.0
        cb_at_max = 0.0
        n_dec = 0
        n_ret = 0

        for i in range(lo, hi - 1):
            h = high[i]
            l_val = low[i]
            cl = close[i]
            if (
                h != h or l_val != l_val or cl != cl
                or h <= 0.0 or l_val <= 0.0 or cl <= 0.0
            ):
                continue

            sig = conf[i]
            if sig != sig or sig == 0.0:
                continue

            if sig > 0.0:
                rng_hl = h - l_val
                buy_fill = cl + band * rng_hl
                if h > buy_fill:
                    buy_fill = h
                fill_price = buy_fill
                if use_ft:
                    shift = ft_scale * ft_delta_abs[i]
                    if shift > 0.0:
                        hs = h + shift
                        ls = l_val + shift
                        cs = cl + shift
                        f2 = cs + band * (hs - ls)
                        fill_price = hs if hs > f2 else f2

                if anchor_price <= 0.0:
                    anchor_price = fill_price
                    first_buy_idx = i
                norm_price = fill_price / anchor_price * 100.0
                qty = sig
                fee = fee_rate * (qty / 100.0) * norm_price
                new_total_qty = total_qty + qty
                if new_total_qty > 0.0:
                    cost_basis_norm = (
                        total_qty * cost_basis_norm + qty * norm_price
                    ) / new_total_qty
                else:
                    cost_basis_norm = 0.0
                cash = cash + (-(qty / 100.0) * norm_price - fee)
                total_qty = new_total_qty
                last_buy_idx = i

                dec_tq_after = _r6(total_qty)
                dec_cb = _r6(cost_basis_norm)
                n_dec += 1
                if dec_tq_after > max_tq_after:
                    max_tq_after = dec_tq_after
                    cb_at_max = dec_cb
                rel = i - lo
                bar_dec_kind[rel] = 1
                bar_tq[rel] = dec_tq_after
                bar_cb[rel] = dec_cb
                bar_real[rel] = 0.0
                continue

            # SELL branch (sig < 0.0)
            if last_buy_idx >= 0:
                if (i - last_buy_idx) < min_hp:
                    continue
                if total_qty <= 0.0 or anchor_price <= 0.0:
                    continue
                confidence = -sig
                rng_hl = h - l_val
                sell_fill = cl - band * rng_hl
                if l_val < sell_fill:
                    sell_fill = l_val
                norm_price = sell_fill / anchor_price * 100.0
                qty_sold = (confidence / 100.0) * total_qty
                if qty_sold < _DUST_QTY:
                    continue

                realized = qty_sold * (norm_price - cost_basis_norm) / 100.0
                mean_buy_price = cost_basis_norm
                cash = cash + (qty_sold / 100.0) * norm_price
                total_qty_after = total_qty - qty_sold
                if total_qty_after <= 0.0:
                    cost_basis_norm = 0.0
                total_qty = total_qty_after

                dec_qty = _r2(qty_sold)
                dec_cb = _r6(mean_buy_price)
                dec_tq_after = _r6(total_qty_after)
                dec_real = _r6(realized)
                n_dec += 1
                pnl_sum, pnl_comp = _sum_step(pnl_sum, pnl_comp, dec_real)
                denom = (dec_qty / 100.0) * dec_cb
                if denom > 0.0:
                    out_returns[lo + n_ret] = dec_real / denom
                    n_ret += 1
                if dec_tq_after > max_tq_after:
                    max_tq_after = dec_tq_after
                    cb_at_max = dec_cb
                rel = i - lo
                bar_dec_kind[rel] = 2
                bar_tq[rel] = dec_tq_after
                bar_cb[rel] = dec_cb
                bar_real[rel] = dec_real

        # Final liquidation on last bar
        if (
            total_qty > 0.0
            and n_c > 0
            and anchor_price > 0.0
            and skip_final_liq == 0
        ):
            last_i = hi - 1
            lh = high[last_i]
            ll = low[last_i]
            lc = close[last_i]
            has_close = (lc == lc) and (lc > 0.0)
            if has_close:
                fill_price = last_day_sell[c]
                if fill_price != fill_price:
                    has_ohlc = (
                        (lh == lh) and (lh > 0.0)
                        and (ll == ll) and (ll > 0.0)
                    )
                    if has_ohlc:
                        f_sell = lc - band * (lh - ll)
                        fill_price = ll if ll < f_sell else f_sell
                    else:
                        fill_price = lc
                norm_price = fill_price / anchor_price * 100.0
                qty_sold = total_qty
                realized = qty_sold * (norm_price - cost_basis_norm) / 100.0
                mean_buy_price = cost_basis_norm
                dec_qty = _r2(qty_sold)
                dec_cb = _r6(mean_buy_price)
                dec_real = _r6(realized)
                n_dec += 1
                pnl_sum, pnl_comp = _sum_step(pnl_sum, pnl_comp, dec_real)
                denom = (dec_qty / 100.0) * dec_cb
                if denom > 0.0:
                    out_returns[lo + n_ret] = dec_real / denom
                    n_ret += 1
                if 0.0 > max_tq_after:
                    max_tq_after = 0.0
                    cb_at_max = dec_cb
                rel = last_i - lo
                bar_dec_kind[rel] = 2
                bar_tq[rel] = 0.0
                bar_cb[rel] = dec_cb
                bar_real[rel] = dec_real

        out_pnl[c] = _sum_close(pnl_sum, pnl_comp)
        out_capital[c] = (
            (max_tq_after / 100.0) * cb_at_max if n_dec > 0 and max_tq_after > 0.0
            else 0.0
        )
        out_n_decisions[c] = n_dec
        out_n_returns[c] = n_ret

        # Daily total_pnl pass from first_buy_idx to hi. The daily rows
        # normalize on the first BUY's STORED fill price — the engine
        # hands compute_daily_rows ``float(first_buy["fill_price"])``,
        # the 6-dp-rounded decision value (the trade loop above used the
        # raw fill) — so the daily pass divides by the rounded anchor.
        if first_buy_idx >= 0:
            d_tq = 0.0
            d_cb = 0.0
            d_real_cum = 0.0
            anchor_rounded = _r6(anchor_price)
            for i in range(first_buy_idx, hi):
                cp = close[i]
                if cp != cp or cp <= 0.0:
                    continue
                norm_close = cp / anchor_rounded * 100.0
                rel = i - lo
                kind = bar_dec_kind[rel]
                if kind != 0:
                    d_tq = bar_tq[rel]
                    d_cb = bar_cb[rel]
                    if kind == 2:
                        d_real_cum += bar_real[rel]
                unreal = d_tq * (norm_close - d_cb) / 100.0
                out_daily_pnl[i] = _r6(d_real_cum + unreal)


# ---------------------------------------------------------------------------
# 2b. THE WALK-FORWARD ENGINE — backtest_segment_njit's loop op for op, with
#     the ENGINE STATE carried across a span boundary (2026-12-15)
#
# A fold's in-sample span is a PREFIX of the full series, and the folds
# nest: fold k's span [lo, e_k) = fold k-1's [lo, e_{k-1}) plus the new
# rows. The engine is a closed state machine, so a later fold evaluates
# a kernel by entering with the state the earlier fold left at the
# boundary and processing ONLY the new rows — bit-identical to a run from
# ``lo`` (the carried-state rule of the cudf-dtypes bit-parity traps:
# replay the loop op for op; no per-block shortcut).
#
# THE BOUNDARY STATE is the loop's variables after the NORMAL processing
# of rows [lo, b) — taken before the forced liquidation, which every
# span applies on its own last bar. A span [b, e) therefore processes
# row b normally (the earlier span had reserved it for its liquidation),
# rows [b, e-1) as normal bars and row e-1 as ITS liquidation bar; the
# daily pass re-enters with the running (qty, basis, realized) it had
# before row b. The state row leaves as the boundary state at e-1.
#
# One row per (candidate, code) — WF_STATE_N float64 (the integers it
# holds are exact in float64):
#   0 total_qty · 1 cost_basis_norm · 2 last_buy_idx · 3 first_buy_idx ·
#   4 anchor_price · 5 pnl_sum · 6 pnl_comp · 7 max_tq_after ·
#   8 cb_at_max · 9 n_dec · 10 n_ret · 11 d_tq · 12 d_cb ·
#   13 d_real_cum · 14 anchor_rounded
# ``state[b, c]`` ENTERS as the state at ``code_b[b, c]`` (live when
# code_b > code_lo) and LEAVES as the state at ``code_e - 1``. An item
# with ``code_e <= code_lo`` is out of the span: zero outputs, a flat
# state. ``liq_price`` is the span's forced-sell price (the engine's
# projected last-day fill on the span's own last 252 bars); NaN falls
# back to the bar's worst-case OHLC fill exactly as the segment kernel.
# CPU njit only: the loop is recursive float chains with multiplies
# feeding adds (the FMA rule — ``a + b*c`` contracts on the CUDA target).
# ---------------------------------------------------------------------------
WF_STATE_N: int = 15
_WF_TOTAL_QTY = 0
_WF_COST_BASIS = 1
_WF_LAST_BUY = 2
_WF_FIRST_BUY = 3
_WF_ANCHOR = 4
_WF_PNL_SUM = 5
_WF_PNL_COMP = 6
_WF_MAX_TQ = 7
_WF_CB_AT_MAX = 8
_WF_N_DEC = 9
_WF_N_RET = 10
_WF_D_TQ = 11
_WF_D_CB = 12
_WF_D_REAL_CUM = 13
_WF_ANCHOR_ROUNDED = 14


@cached_njit(nogil=True)
def backtest_walk_one_njit(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    ft_delta_abs: np.ndarray,
    conf: np.ndarray,
    lo: int,
    b: int,
    e: int,
    liq: float,
    state: np.ndarray,
    min_hp: int,
    band: float,
    fee_rate: float,
    ft: float,
    skip_final_liq: int,
    out_pnl: np.ndarray,
    out_capital: np.ndarray,
    out_n_decisions: np.ndarray,
    out_returns: np.ndarray,
    out_n_returns: np.ndarray,
    out_daily_pnl: np.ndarray,
    c: int,
) -> None:
    """One (candidate, code) span of the walk-forward engine — see the
    section note. ``conf`` / ``out_*`` are the candidate's own rows,
    ``c`` the code's slot in the per-code outputs."""
    use_ft = ft > 0.0
    ft_scale = ft / 100.0
    n_c = e - b if e > b else 0
    for i in range(b, e):
        out_daily_pnl[i] = np.nan

    if e <= lo:
        out_pnl[c] = 0.0
        out_capital[c] = 0.0
        out_n_decisions[c] = 0
        out_n_returns[c] = 0
        for s in range(WF_STATE_N):
            state[s] = 0.0
        state[_WF_LAST_BUY] = -1.0
        state[_WF_FIRST_BUY] = -1.0
        state[_WF_ANCHOR] = -1.0
        state[_WF_MAX_TQ] = -1.0
        state[_WF_ANCHOR_ROUNDED] = -1.0
        return

    if b > lo:
        total_qty = state[_WF_TOTAL_QTY]
        cost_basis_norm = state[_WF_COST_BASIS]
        last_buy_idx = int(state[_WF_LAST_BUY])
        first_buy_idx = int(state[_WF_FIRST_BUY])
        anchor_price = state[_WF_ANCHOR]
        pnl_sum = state[_WF_PNL_SUM]
        pnl_comp = state[_WF_PNL_COMP]
        max_tq_after = state[_WF_MAX_TQ]
        cb_at_max = state[_WF_CB_AT_MAX]
        n_dec = int(state[_WF_N_DEC])
        n_ret = int(state[_WF_N_RET])
        d_tq = state[_WF_D_TQ]
        d_cb = state[_WF_D_CB]
        d_real_cum = state[_WF_D_REAL_CUM]
        anchor_rounded = state[_WF_ANCHOR_ROUNDED]
    else:
        total_qty = 0.0
        cost_basis_norm = 0.0
        last_buy_idx = -1
        first_buy_idx = -1
        anchor_price = -1.0
        pnl_sum = 0.0
        pnl_comp = 0.0
        max_tq_after = -1.0
        cb_at_max = 0.0
        n_dec = 0
        n_ret = 0
        d_tq = 0.0
        d_cb = 0.0
        d_real_cum = 0.0
        anchor_rounded = -1.0
    # The segment kernel's cash book — no output reads it, so it is not
    # part of the boundary state; kept so the loop stays op for op.
    cash = 0.0

    bar_dec_kind = np.zeros(n_c if n_c > 0 else 1, dtype=np.int8)
    bar_tq = np.zeros(n_c if n_c > 0 else 1, dtype=np.float64)
    bar_cb = np.zeros(n_c if n_c > 0 else 1, dtype=np.float64)
    bar_real = np.zeros(n_c if n_c > 0 else 1, dtype=np.float64)

    for i in range(b, e - 1):
        h = high[i]
        l_val = low[i]
        cl = close[i]
        if (
            h != h or l_val != l_val or cl != cl
            or h <= 0.0 or l_val <= 0.0 or cl <= 0.0
        ):
            continue

        sig = conf[i]
        if sig != sig or sig == 0.0:
            continue

        if sig > 0.0:
            rng_hl = h - l_val
            buy_fill = cl + band * rng_hl
            if h > buy_fill:
                buy_fill = h
            fill_price = buy_fill
            if use_ft:
                shift = ft_scale * ft_delta_abs[i]
                if shift > 0.0:
                    hs = h + shift
                    ls = l_val + shift
                    cs = cl + shift
                    f2 = cs + band * (hs - ls)
                    fill_price = hs if hs > f2 else f2

            if anchor_price <= 0.0:
                anchor_price = fill_price
                first_buy_idx = i
            norm_price = fill_price / anchor_price * 100.0
            qty = sig
            fee = fee_rate * (qty / 100.0) * norm_price
            new_total_qty = total_qty + qty
            if new_total_qty > 0.0:
                cost_basis_norm = (
                    total_qty * cost_basis_norm + qty * norm_price
                ) / new_total_qty
            else:
                cost_basis_norm = 0.0
            cash = cash + (-(qty / 100.0) * norm_price - fee)
            total_qty = new_total_qty
            last_buy_idx = i

            dec_tq_after = _r6(total_qty)
            dec_cb = _r6(cost_basis_norm)
            n_dec += 1
            if dec_tq_after > max_tq_after:
                max_tq_after = dec_tq_after
                cb_at_max = dec_cb
            rel = i - b
            bar_dec_kind[rel] = 1
            bar_tq[rel] = dec_tq_after
            bar_cb[rel] = dec_cb
            bar_real[rel] = 0.0
            continue

        # SELL branch (sig < 0.0)
        if last_buy_idx >= 0:
            if (i - last_buy_idx) < min_hp:
                continue
            if total_qty <= 0.0 or anchor_price <= 0.0:
                continue
            confidence = -sig
            rng_hl = h - l_val
            sell_fill = cl - band * rng_hl
            if l_val < sell_fill:
                sell_fill = l_val
            norm_price = sell_fill / anchor_price * 100.0
            qty_sold = (confidence / 100.0) * total_qty
            if qty_sold < _DUST_QTY:
                continue

            realized = qty_sold * (norm_price - cost_basis_norm) / 100.0
            mean_buy_price = cost_basis_norm
            cash = cash + (qty_sold / 100.0) * norm_price
            total_qty_after = total_qty - qty_sold
            if total_qty_after <= 0.0:
                cost_basis_norm = 0.0
            total_qty = total_qty_after

            dec_qty = _r2(qty_sold)
            dec_cb = _r6(mean_buy_price)
            dec_tq_after = _r6(total_qty_after)
            dec_real = _r6(realized)
            n_dec += 1
            pnl_sum, pnl_comp = _sum_step(pnl_sum, pnl_comp, dec_real)
            denom = (dec_qty / 100.0) * dec_cb
            if denom > 0.0:
                out_returns[lo + n_ret] = dec_real / denom
                n_ret += 1
            if dec_tq_after > max_tq_after:
                max_tq_after = dec_tq_after
                cb_at_max = dec_cb
            rel = i - b
            bar_dec_kind[rel] = 2
            bar_tq[rel] = dec_tq_after
            bar_cb[rel] = dec_cb
            bar_real[rel] = dec_real

    # The BOUNDARY state at e-1: the loop after the normal bars
    # [lo, e-1), BEFORE this span's forced liquidation.
    state[_WF_TOTAL_QTY] = total_qty
    state[_WF_COST_BASIS] = cost_basis_norm
    state[_WF_LAST_BUY] = float(last_buy_idx)
    state[_WF_FIRST_BUY] = float(first_buy_idx)
    state[_WF_ANCHOR] = anchor_price
    state[_WF_PNL_SUM] = pnl_sum
    state[_WF_PNL_COMP] = pnl_comp
    state[_WF_MAX_TQ] = max_tq_after
    state[_WF_CB_AT_MAX] = cb_at_max
    state[_WF_N_DEC] = float(n_dec)
    state[_WF_N_RET] = float(n_ret)

    # Final liquidation on the span's last bar
    if (
        total_qty > 0.0
        and n_c > 0
        and anchor_price > 0.0
        and skip_final_liq == 0
    ):
        last_i = e - 1
        lh = high[last_i]
        ll = low[last_i]
        lc = close[last_i]
        has_close = (lc == lc) and (lc > 0.0)
        if has_close:
            fill_price = liq
            if fill_price != fill_price:
                has_ohlc = (
                    (lh == lh) and (lh > 0.0)
                    and (ll == ll) and (ll > 0.0)
                )
                if has_ohlc:
                    f_sell = lc - band * (lh - ll)
                    fill_price = ll if ll < f_sell else f_sell
                else:
                    fill_price = lc
            norm_price = fill_price / anchor_price * 100.0
            qty_sold = total_qty
            realized = qty_sold * (norm_price - cost_basis_norm) / 100.0
            mean_buy_price = cost_basis_norm
            dec_qty = _r2(qty_sold)
            dec_cb = _r6(mean_buy_price)
            dec_real = _r6(realized)
            n_dec += 1
            pnl_sum, pnl_comp = _sum_step(pnl_sum, pnl_comp, dec_real)
            denom = (dec_qty / 100.0) * dec_cb
            if denom > 0.0:
                out_returns[lo + n_ret] = dec_real / denom
                n_ret += 1
            if 0.0 > max_tq_after:
                max_tq_after = 0.0
                cb_at_max = dec_cb
            rel = last_i - b
            bar_dec_kind[rel] = 2
            bar_tq[rel] = 0.0
            bar_cb[rel] = dec_cb
            bar_real[rel] = dec_real

    out_pnl[c] = _sum_close(pnl_sum, pnl_comp)
    out_capital[c] = (
        (max_tq_after / 100.0) * cb_at_max if n_dec > 0 and max_tq_after > 0.0
        else 0.0
    )
    out_n_decisions[c] = n_dec
    out_n_returns[c] = n_ret

    # Daily pass over the NEW rows [b, e) (rows before b are the earlier
    # span's stored values): re-entering with the running qty / basis /
    # realized the pass had before row b, or starting at this span's own
    # first BUY. The daily part of the boundary state is captured at the
    # top of the last row — before that row's own liquidation bar.
    if first_buy_idx >= 0:
        start = b
        if first_buy_idx >= b:
            start = first_buy_idx
            d_tq = 0.0
            d_cb = 0.0
            d_real_cum = 0.0
            anchor_rounded = _r6(anchor_price)
        for i in range(start, e):
            if i == e - 1:
                state[_WF_D_TQ] = d_tq
                state[_WF_D_CB] = d_cb
                state[_WF_D_REAL_CUM] = d_real_cum
                state[_WF_ANCHOR_ROUNDED] = anchor_rounded
            cp = close[i]
            if cp != cp or cp <= 0.0:
                continue
            norm_close = cp / anchor_rounded * 100.0
            rel = i - b
            kind = bar_dec_kind[rel]
            if kind != 0:
                d_tq = bar_tq[rel]
                d_cb = bar_cb[rel]
                if kind == 2:
                    d_real_cum += bar_real[rel]
            unreal = d_tq * (norm_close - d_cb) / 100.0
            out_daily_pnl[i] = _r6(d_real_cum + unreal)


@cached_njit(parallel=True, nogil=True)
def backtest_walk_batch_njit(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    ft_delta_abs: np.ndarray,
    conf: np.ndarray,
    code_lo: np.ndarray,
    code_b: np.ndarray,
    code_e: np.ndarray,
    liq_price: np.ndarray,
    state: np.ndarray,
    min_hp: int,
    band: float,
    fee_rate: float,
    ft: float,
    skip_final_liq: int,
    out_pnl: np.ndarray,
    out_capital: np.ndarray,
    out_n_decisions: np.ndarray,
    out_returns: np.ndarray,
    out_n_returns: np.ndarray,
    out_daily_pnl: np.ndarray,
) -> None:
    """``B`` candidates x ``n_codes`` codes of :func:`backtest_walk_one_njit`
    (one prange pair each — the candidates of one coordinate's
    alternatives, so the parallel wake-up is paid once per batch).
    ``conf`` is ``(B, N)``; the per-code arrays ``(B, n_codes)``;
    ``state`` ``(B, n_codes, WF_STATE_N)``; the ``out_*`` arrays the
    candidate's rows of ``(B, n_codes)`` / ``(B, N)`` buffers."""
    n_b = conf.shape[0]
    n_codes = code_lo.shape[1]
    for bc in prange(n_b * n_codes):
        b = bc // n_codes
        c = bc - b * n_codes
        backtest_walk_one_njit(
            high, low, close, ft_delta_abs, conf[b],
            code_lo[b, c], code_b[b, c], code_e[b, c], liq_price[b, c],
            state[b, c],
            min_hp, band, fee_rate, ft, skip_final_liq,
            out_pnl[b], out_capital[b], out_n_decisions[b],
            out_returns[b], out_n_returns[b], out_daily_pnl[b], c,
        )


@cached_njit(parallel=True, nogil=True)
def blend_walk_batch_njit(
    sigs: np.ndarray,
    code_starts: np.ndarray,
    code_ends: np.ndarray,
    gate_w: np.ndarray,
    pot_w: np.ndarray,
    hist_w: np.ndarray,
    amplify: np.ndarray,
    threshold: float,
    dim_scores: np.ndarray,
    dim_w: np.ndarray,
    w_pos: np.ndarray,
    tradable: np.ndarray,
    pos_window: np.ndarray,
    min_hp: int,
    out_conf: np.ndarray,
) -> None:
    """``B`` kernel candidates blended over their own per-code spans —
    :func:`blend_segment_njit` candidate for candidate, one prange pair
    per (candidate, code). ``gate_w`` / ``pot_w`` are ``(B, F)``,
    ``hist_w`` ``(B, L, K, 2)`` (the full descriptor tensor),
    ``dim_scores`` the cache's WHOLE ``(K, N)`` score bank with
    ``dim_w`` ``(B, K)`` — an inert dim carries weight 0 and is skipped,
    the same terms in the same order the segment kernel's live-dim view
    accumulates. ``code_ends`` is ``(B, n_codes)`` (a per-candidate,
    per-code span) and ``pos_window`` ``(B,)`` the candidates' position
    windows."""
    n_b = amplify.shape[0]
    n_codes = code_starts.shape[0]
    n_fam = gate_w.shape[1]
    n_lags = hist_w.shape[1]
    n_desc = hist_w.shape[2]
    conf_floor = threshold if threshold > 0.0 else 0.0
    for bc in prange(n_b * n_codes):
        b = bc // n_codes
        c = bc - b * n_codes
        gate_total = 0.0
        for f in range(n_fam):
            gate_total += gate_w[b, f]
        pot_total = 0.0
        for f in range(n_fam):
            pot_total += pot_w[b, f]
        hist_total = 0.0
        for l_idx in range(n_lags):
            for k in range(n_desc):
                hist_total += hist_w[b, l_idx, k, 0] + hist_w[b, l_idx, k, 1]
        has_today = w_pos[b] > 0.0
        for d in range(dim_w.shape[1]):
            if dim_w[b, d] != 0.0:
                has_today = True
        _blend_single_code_njit(
            sigs,
            code_starts[c],
            code_ends[b, c],
            gate_w[b],
            pot_w[b],
            hist_w[b],
            gate_total,
            pot_total,
            hist_total,
            amplify[b],
            threshold,
            conf_floor,
            has_today,
            dim_scores,
            dim_w[b],
            w_pos[b],
            tradable,
            pos_window[b],
            min_hp,
            out_conf[b],
        )


# ---------------------------------------------------------------------------
# 3. Pooled daily equity + max drawdown (zero Python dicts)
# ---------------------------------------------------------------------------
@cached_njit(nogil=True)
def pool_and_drawdown_njit(
    daily_pnl: np.ndarray,
    date_axis_idx: np.ndarray,
    axis_len: int,
    out_levels: np.ndarray,
    out_has_row: np.ndarray,
) -> Tuple[float, float, int, int]:
    """Scatter per-bar ``daily_pnl`` onto the segment's union date axis and
    compute ``(max_dd, peak_equity, trough_axis_idx, n_days)`` in one pass.

    Exact match to ``loss.equity_max_drawdown`` and ``bootstrap.pooled_levels``.
    """
    for t in range(axis_len):
        out_levels[t] = 0.0
        out_has_row[t] = 0

    n = daily_pnl.shape[0]
    for i in range(n):
        v = daily_pnl[i]
        if v == v:  # not NaN
            t = date_axis_idx[i]
            out_levels[t] += v
            out_has_row[t] = 1

    peak = 0.0
    max_dd = 0.0
    trough_idx = -1
    n_days = 0
    for t in range(axis_len):
        if out_has_row[t] == 0:
            continue
        n_days += 1
        v = out_levels[t]
        if v > peak:
            peak = v
        dd = peak - v
        if dd > max_dd:
            max_dd = dd
            trough_idx = t
    return max_dd, peak, trough_idx, n_days


@cached_njit(parallel=True, nogil=True)
def pool_walk_batch_njit(
    daily: np.ndarray,
    date_axis_idx: np.ndarray,
    code_b: np.ndarray,
    code_e: np.ndarray,
    win_lo: int,
    in_peak: np.ndarray,
    in_dd: np.ndarray,
    in_trough: np.ndarray,
    in_n_days: np.ndarray,
    win_levels: np.ndarray,
    win_has: np.ndarray,
    out_prefix_peak: np.ndarray,
    out_prefix_dd: np.ndarray,
    out_prefix_trough: np.ndarray,
    out_prefix_n_days: np.ndarray,
    out_peak: np.ndarray,
    out_dd: np.ndarray,
    out_trough: np.ndarray,
    out_n_days: np.ndarray,
) -> None:
    """The pooled drawdown of ``B`` walk-forward candidates, each
    EXTENDING the state its earlier boundary left —
    :func:`pool_and_drawdown_njit` carried in FOUR SCALARS.

    The drawdown pass is a recurrence over the date slots,
    ``peak = max(peak, level[t]); dd = peak - level[t]``, so a prefix of
    it is fully summarized by where it left off: the running peak, the
    max drawdown and its slot, the day count (``in_*`` — zeros for a
    fresh candidate). This call scatters the span's rows onto the window
    of slots ``[win_lo, axis_len)`` only, continues the recurrence from
    the carried state and leaves the state at two points: after the
    span's normal rows ``[code_b, code_e)`` minus the last (``out_prefix_*``
    — what the next extension enters with; those rows' values never
    change later) and after each code's last row — the span's
    liquidation bar, whose daily value is the mark before the
    liquidation — lands on top (``out_*``, the span's grade).

    Bit-identical to a from-scratch :func:`pool_and_drawdown_njit` over
    the whole span: one date holds at most one row per code, the normal
    rows and the last rows are sums taken in code order, and the
    recurrence continued from the carried state is the same sequence of
    comparisons (``temp_scripts/verify_walk_forward_parity_2026-12-16.py``)."""
    n_b = daily.shape[0]
    n_codes = code_b.shape[1]
    axis_len = win_levels.shape[1]
    for b in prange(n_b):
        for t in range(axis_len):
            win_levels[b, t] = 0.0
            win_has[b, t] = 0
        for c in range(n_codes):
            b0 = code_b[b, c]
            e0 = code_e[b, c]
            last = e0 - 1 if e0 - 1 > b0 else b0
            for i in range(b0, last):
                v = daily[b, i]
                if v == v:
                    t = date_axis_idx[i] - win_lo
                    win_levels[b, t] += v
                    win_has[b, t] = 1
        peak = in_peak[b]
        max_dd = in_dd[b]
        trough = in_trough[b]
        n_days = in_n_days[b]
        for t in range(axis_len):
            if win_has[b, t] == 0:
                continue
            n_days += 1
            v = win_levels[b, t]
            if v > peak:
                peak = v
            dd = peak - v
            if dd > max_dd:
                max_dd = dd
                trough = t + win_lo
        out_prefix_peak[b] = peak
        out_prefix_dd[b] = max_dd
        out_prefix_trough[b] = trough
        out_prefix_n_days[b] = n_days
        for c in range(n_codes):
            e0 = code_e[b, c]
            if e0 > code_b[b, c]:
                v = daily[b, e0 - 1]
                if v == v:
                    t = date_axis_idx[e0 - 1] - win_lo
                    win_levels[b, t] += v
                    win_has[b, t] = 1
        # The whole window again from the carried state (idempotent on the
        # slots the liquidation rows did not touch; the last date itself
        # only now carries a row).
        peak = in_peak[b]
        max_dd = in_dd[b]
        trough = in_trough[b]
        n_days = in_n_days[b]
        for t in range(axis_len):
            if win_has[b, t] == 0:
                continue
            n_days += 1
            v = win_levels[b, t]
            if v > peak:
                peak = v
            dd = peak - v
            if dd > max_dd:
                max_dd = dd
                trough = t + win_lo
        out_peak[b] = peak
        out_dd[b] = max_dd
        out_trough[b] = trough
        out_n_days[b] = n_days


# ---------------------------------------------------------------------------
# 4. CSCV PBO — an op-for-op replay of the reference span-Calmar loop
# ---------------------------------------------------------------------------
# The span Calmar of a stitched block sequence is CARRIED state (cash, the
# running peak, the max drawdown, the total) — each block enters with the
# previous block's exit state, so it cannot be collapsed into per-block
# scalars bit-exactly: ``(peak - cash) - C`` and ``peak - (C + cash)`` agree
# only in real arithmetic (a first 4-scalar form here differed from the
# reference loop by rounding order and is gone). Instead each (split, trial)
# pair REPLAYS the reference's own operations in the reference's own order —
# ``cum = block_cum[t] + cash`` -> running max -> max with the entering peak
# -> ``running_peak - cum`` -> max — so every Calmar value is bit-identical
# to ``TrialDiagnostics._span_calmar`` and the below-median count cannot
# drift on a near-tie. The work is 1.7e9 element steps for 400 trials x
# 12,870 splits: one thread per (split, trial) on the GPU, a ``prange``
# over the same pairs on the CPU. No multiplication appears anywhere in the
# kernel — nothing for NVVM's ``fmad=true`` to contract (the cudf-dtypes FMA
# rule), and division keeps NVVM's default IEEE ``prec-div``.


@cached_njit(inline="always")
def _span_calmar_one(
    block_cum: np.ndarray,
    block_len: np.ndarray,
    blocks: np.ndarray,
    k: int,
    j: int,
    cap: float,
) -> float:
    """Calmar of trial ``j`` over the stitched span ``blocks[k, :]`` — the
    exact operation sequence of ``TrialDiagnostics._span_calmar``."""
    cash = 0.0
    peak_last = 0.0
    dd_max = 0.0
    total = 0.0
    for idx in range(blocks.shape[1]):
        b = blocks[k, idx]
        n_t = block_len[b]
        cum = block_cum[b, 0, j] + cash
        rp = cum
        if peak_last > rp:
            rp = peak_last
        dd_blk = rp - cum
        for t in range(1, n_t):
            cum = block_cum[b, t, j] + cash
            if cum > rp:
                rp = cum
            if peak_last > rp:
                rp = peak_last
            dd = rp - cum
            if dd > dd_blk:
                dd_blk = dd
        if dd_blk > dd_max:
            dd_max = dd_blk
        peak_last = rp
        cash = cum
        total += block_cum[b, n_t - 1, j]
    if dd_max > 0.0:
        return total / dd_max
    if total > 0.0:
        return cap
    if total < 0.0:
        return -cap
    return 0.0


@cached_njit(parallel=True, nogil=True)
def cscv_span_calmar_cpu(
    block_cum: np.ndarray,
    block_len: np.ndarray,
    halves_a: np.ndarray,
    halves_b: np.ndarray,
    cap: float,
) -> Tuple[np.ndarray, np.ndarray]:
    """``(cal_a, cal_b)`` — each ``(K, N)``: every split pair's span-A and
    span-B Calmar per trial (the CPU twin of :func:`cscv_span_calmar_cuda`;
    both are bit-identical to the reference loop)."""
    K = halves_a.shape[0]
    N = block_cum.shape[2]
    cal_a = np.empty((K, N), dtype=np.float64)
    cal_b = np.empty((K, N), dtype=np.float64)
    for kj in prange(K * N):
        k = kj // N
        j = kj - k * N
        cal_a[k, j] = _span_calmar_one(
            block_cum, block_len, halves_a, k, j, cap)
        cal_b[k, j] = _span_calmar_one(
            block_cum, block_len, halves_b, k, j, cap)
    return cal_a, cal_b


@cached_cuda_jit
def cscv_span_calmar_cuda(
    block_cum, block_len, halves_a, halves_b, cap, cal_a, cal_b,
):
    """One thread per (split pair, trial): both spans' Calmar."""
    kj = cuda.grid(1)
    N = block_cum.shape[2]
    if kj >= halves_a.shape[0] * N:
        return
    k = kj // N
    j = kj - k * N
    half = halves_a.shape[1]

    cash = 0.0
    peak_last = 0.0
    dd_max = 0.0
    total = 0.0
    for idx in range(half):
        b = halves_a[k, idx]
        n_t = block_len[b]
        cum = block_cum[b, 0, j] + cash
        rp = cum
        if peak_last > rp:
            rp = peak_last
        dd_blk = rp - cum
        for t in range(1, n_t):
            cum = block_cum[b, t, j] + cash
            if cum > rp:
                rp = cum
            if peak_last > rp:
                rp = peak_last
            dd = rp - cum
            if dd > dd_blk:
                dd_blk = dd
        if dd_blk > dd_max:
            dd_max = dd_blk
        peak_last = rp
        cash = cum
        total += block_cum[b, n_t - 1, j]
    if dd_max > 0.0:
        cal_a[k, j] = total / dd_max
    elif total > 0.0:
        cal_a[k, j] = cap
    elif total < 0.0:
        cal_a[k, j] = -cap
    else:
        cal_a[k, j] = 0.0

    cash = 0.0
    peak_last = 0.0
    dd_max = 0.0
    total = 0.0
    for idx in range(half):
        b = halves_b[k, idx]
        n_t = block_len[b]
        cum = block_cum[b, 0, j] + cash
        rp = cum
        if peak_last > rp:
            rp = peak_last
        dd_blk = rp - cum
        for t in range(1, n_t):
            cum = block_cum[b, t, j] + cash
            if cum > rp:
                rp = cum
            if peak_last > rp:
                rp = peak_last
            dd = rp - cum
            if dd > dd_blk:
                dd_blk = dd
        if dd_blk > dd_max:
            dd_max = dd_blk
        peak_last = rp
        cash = cum
        total += block_cum[b, n_t - 1, j]
    if dd_max > 0.0:
        cal_b[k, j] = total / dd_max
    elif total > 0.0:
        cal_b[k, j] = cap
    elif total < 0.0:
        cal_b[k, j] = -cap
    else:
        cal_b[k, j] = 0.0


def _under_one_pair_impl(cal_a, cal_b, k):
    """Both orientations of split pair ``k``: the train-best (FIRST maximal
    — ``np.argmax``'s rule) is located on the test span; strictly below the
    median rank (``rank > N // 2``) is the overfit event. Comparisons and
    integer counts only — no float arithmetic, so the one implementation
    serves the CPU and the CUDA target (the shelf's impl/cpu/dev pattern)."""
    N = cal_a.shape[1]
    best_a = 0
    best_va = cal_a[k, 0]
    for j in range(1, N):
        if cal_a[k, j] > best_va:
            best_va = cal_a[k, j]
            best_a = j
    tb = cal_b[k, best_a]
    rank_a = 1
    for j in range(N):
        if cal_b[k, j] > tb:
            rank_a += 1

    best_b = 0
    best_vb = cal_b[k, 0]
    for j in range(1, N):
        if cal_b[k, j] > best_vb:
            best_vb = cal_b[k, j]
            best_b = j
    ta = cal_a[k, best_b]
    rank_b = 1
    for j in range(N):
        if cal_a[k, j] > ta:
            rank_b += 1

    u = 0
    if rank_a > (N // 2):
        u += 1
    if rank_b > (N // 2):
        u += 1
    return u


#: The same implementation for both targets — an inlined CPU njit and an
#: inlined CUDA device function (a CUDA kernel cannot call an njit one).
_under_one_pair_cpu = cached_njit(inline="always")(_under_one_pair_impl)
_under_one_pair_dev = cuda.jit(device=True, inline="always")(_under_one_pair_impl)


@cached_njit(parallel=True, nogil=True)
def cscv_under_count_cpu(cal_a: np.ndarray, cal_b: np.ndarray) -> int:
    """Below-median events over every split pair, both orientations."""
    K = cal_a.shape[0]
    under = 0
    for k in prange(K):
        under += _under_one_pair_cpu(cal_a, cal_b, k)
    return under


@cached_cuda_jit
def _cscv_under_one_cuda(cal_a, cal_b, out_under):
    k = cuda.grid(1)
    if k >= cal_a.shape[0]:
        return
    out_under[k] = _under_one_pair_dev(cal_a, cal_b, k)


def _half_splits(s_blocks: int) -> Tuple[np.ndarray, np.ndarray]:
    """Half-complement split pairs: every combination containing block 0
    paired with its complement — covers all C(S, S/2) splits in half the
    iterations (each pair carries both orientations)."""
    half_a = []
    half_b = []
    for rest in itertools.combinations(range(1, s_blocks), s_blocks // 2 - 1):
        a = (0,) + rest
        b = tuple(x for x in range(s_blocks) if x not in a)
        half_a.append(a)
        half_b.append(b)
    return np.asarray(half_a, dtype=np.int32), np.asarray(half_b, dtype=np.int32)


_HALF_SPLITS_CACHE: dict[int, Tuple[np.ndarray, np.ndarray]] = {}


def get_half_splits(s_blocks: int) -> Tuple[np.ndarray, np.ndarray]:
    cached = _HALF_SPLITS_CACHE.get(s_blocks)
    if cached is None:
        cached = _half_splits(s_blocks)
        _HALF_SPLITS_CACHE[s_blocks] = cached
    return cached


_CUDA_FALLBACK_WARNED: list[bool] = [False]


def _warn_cuda_fallback_once(exc: BaseException) -> None:
    """One-shot log line: the CUDA path failed and the CPU twin ran (never
    a silent switch)."""
    if not _CUDA_FALLBACK_WARNED[0]:
        _CUDA_FALLBACK_WARNED[0] = True
        import logging

        logging.getLogger(__name__).warning(
            "[numba] CSCV PBO CUDA kernel failed (%s: %s) — ran the CPU "
            "njit twin (bit-identical result)", type(exc).__name__, exc)


def cscv_pbo_under_count(
    block_cum: np.ndarray,
    block_len: np.ndarray,
    s_blocks: int,
    cap: float,
) -> Tuple[int, int]:
    """Below-median events across ALL C(S, S/2) CSCV splits of
    ``block_cum`` — ``(S, L, N)`` per-block cumulative sums (padded to the
    longest block; ``block_len[b]`` is block b's own length), exactly as
    ``np.cumsum(matrix[lo:hi], axis=0)`` builds them.

    CUDA (``@cached_cuda_jit``) when numba reports the GPU — one thread per
    (split, trial) — else the ``@cached_njit(parallel=True)`` CPU twin; both
    replay the reference loop's operations in its order, so the Calmar
    vectors and the count are bit-identical to
    ``TrialDiagnostics.cscv_pbo_reference``. Returns
    ``(under_count, total_combos)``.
    """
    halves_a, halves_b = get_half_splits(s_blocks)
    n_trials = int(block_cum.shape[2])
    n_pairs = int(halves_a.shape[0])
    total_combos = 2 * n_pairs
    block_cum = np.ascontiguousarray(block_cum, dtype=np.float64)
    block_len = np.ascontiguousarray(block_len, dtype=np.int64)
    if cuda_is_available():
        try:
            d_cum = cuda.to_device(block_cum)
            d_len = cuda.to_device(block_len)
            d_a = cuda.to_device(halves_a)
            d_b = cuda.to_device(halves_b)
            cal_a = cuda.device_array((n_pairs, n_trials), dtype=np.float64)
            cal_b = cuda.device_array((n_pairs, n_trials), dtype=np.float64)
            tpb = 128
            n_jobs = n_pairs * n_trials
            cscv_span_calmar_cuda[(n_jobs + tpb - 1) // tpb, tpb](
                d_cum, d_len, d_a, d_b, float(cap), cal_a, cal_b)
            out_under = cuda.device_array(n_pairs, dtype=np.int32)
            _cscv_under_one_cuda[(n_pairs + tpb - 1) // tpb, tpb](
                cal_a, cal_b, out_under)
            cuda.synchronize()
            return int(out_under.copy_to_host().sum()), total_combos
        except Exception as exc:  # noqa: BLE001 — CPU twin is bit-identical
            _warn_cuda_fallback_once(exc)
    cal_a, cal_b = cscv_span_calmar_cpu(
        block_cum, block_len, halves_a, halves_b, float(cap))
    return int(cscv_under_count_cpu(cal_a, cal_b)), total_combos


def cscv_span_calmar(
    block_cum: np.ndarray,
    block_len: np.ndarray,
    s_blocks: int,
    cap: float,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """``(halves_a, halves_b, cal_a, cal_b)`` — every split pair's two span
    Calmar vectors (the A/B harness reads them; the production path only
    needs the count)."""
    halves_a, halves_b = get_half_splits(s_blocks)
    cal_a, cal_b = cscv_span_calmar_cpu(
        np.ascontiguousarray(block_cum, dtype=np.float64),
        np.ascontiguousarray(block_len, dtype=np.int64),
        halves_a, halves_b, float(cap))
    return halves_a, halves_b, cal_a, cal_b


# ---------------------------------------------------------------------------
# 5. Paired GateBootstrap — fused stationary indices + path stats
# ---------------------------------------------------------------------------
@cached_njit(parallel=True, nogil=True)
def stationary_indices_njit(
    fresh: np.ndarray,
    restart: np.ndarray,
    T: int,
) -> np.ndarray:
    """Politis–Romano stationary bootstrap index recurrence parallelized
    over replicates (bit-identical to the NumPy loop for the same RNG
    draws ``fresh`` and ``restart``)."""
    reps = fresh.shape[0]
    out = np.empty((reps, T), dtype=np.int64)
    for r in prange(reps):
        cur = fresh[r, 0]
        out[r, 0] = cur
        for t in range(1, T):
            if restart[r, t]:
                cur = fresh[r, t]
            else:
                cur += 1
                if cur == T:
                    cur = 0
            out[r, t] = cur
    return out


@cached_njit(parallel=True, nogil=True)
def bootstrap_delta_stats_njit(
    inc_c: np.ndarray,
    inc_b: np.ndarray,
    idx: np.ndarray,
    calmar_cap: float,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Fused paired-bootstrap replicate statistics over ``idx (reps, T)``.

    Computes ``(d_cum, d_ann, d_dd, d_calmar, dd_valid, ann_valid)`` in one
    pass per replicate with zero ``(reps, T)`` temporary matrices.
    """
    reps = idx.shape[0]
    T = idx.shape[1]
    ann_exp = float(TRADING_DAYS_PER_YEAR) / float(T)

    d_cum = np.empty(reps, dtype=np.float64)
    d_ann = np.empty(reps, dtype=np.float64)
    d_dd = np.empty(reps, dtype=np.float64)
    d_cal = np.empty(reps, dtype=np.float64)
    dd_valid = np.empty(reps, dtype=np.bool_)
    ann_valid = np.empty(reps, dtype=np.bool_)

    for r in prange(reps):
        cc = 0.0
        pc = 0.0
        ddc = 0.0
        cb = 0.0
        pb = 0.0
        ddb = 0.0
        for t in range(T):
            j = idx[r, t]
            cc += inc_c[j]
            if cc > pc:
                pc = cc
            dc = pc - cc
            if dc > ddc:
                ddc = dc

            cb += inc_b[j]
            if cb > pb:
                pb = cb
            db = pb - cb
            if db > ddb:
                ddb = db

        if cc > -1.0:
            base_c = 1.0 + cc
            if base_c < 1e-12:
                base_c = 1e-12
            ann_c = math.pow(base_c, ann_exp) - 1.0
        else:
            ann_c = np.nan

        if cb > -1.0:
            base_b = 1.0 + cb
            if base_b < 1e-12:
                base_b = 1e-12
            ann_b = math.pow(base_b, ann_exp) - 1.0
        else:
            ann_b = np.nan

        if ddc > 0.0:
            cal_c = cc / ddc
        elif cc > 0.0:
            cal_c = calmar_cap
        elif cc < 0.0:
            cal_c = -calmar_cap
        else:
            cal_c = 0.0

        if ddb > 0.0:
            cal_b = cb / ddb
        elif cb > 0.0:
            cal_b = calmar_cap
        elif cb < 0.0:
            cal_b = -calmar_cap
        else:
            cal_b = 0.0

        d_cum[r] = cc - cb
        da = ann_c - ann_b
        d_ann[r] = da
        d_dd[r] = ddc - ddb
        d_cal[r] = cal_c - cal_b
        dd_valid[r] = (ddc > 0.0) and (ddb > 0.0)
        ann_valid[r] = math.isfinite(da)

    return d_cum, d_ann, d_dd, d_cal, dd_valid, ann_valid


# ---------------------------------------------------------------------------
# NumbaCache prewarm registrations (loaded from <repo>/.cache/numba)
# ---------------------------------------------------------------------------
def _warm_blend() -> None:
    sigs = np.zeros((2, 6), dtype=np.float64)
    sigs[0, 1] = 20.0
    out = np.zeros(6, dtype=np.float64)
    hist_w = np.zeros(
        (len(HISTORY_LAGS), _N_HISTORY_DESCRIPTORS, 2), dtype=np.float64)
    hist_w[:, _IDX_HISTORY_TOTAL, :] = 1.0
    blend_segment_njit(
        sigs,
        np.array([0], dtype=np.int64),
        np.array([6], dtype=np.int64),
        np.ones(2, dtype=np.float64),
        np.array([1.0, 0.0], dtype=np.float64),
        hist_w,
        1.0, 5.0,
        np.zeros((1, 6), dtype=np.float64),
        np.array([0.5], dtype=np.float64),
        0.5,
        np.ones(6, dtype=np.uint8),
        252, 1, out,
    )


def _warm_backtest() -> None:
    n = 6
    out_pnl = np.zeros(1, dtype=np.float64)
    out_cap = np.zeros(1, dtype=np.float64)
    out_nd = np.zeros(1, dtype=np.int64)
    out_ret = np.zeros(n, dtype=np.float64)
    out_nr = np.zeros(1, dtype=np.int64)
    out_dpnl = np.full(n, np.nan, dtype=np.float64)
    backtest_segment_njit(
        np.full(n, 10.5, dtype=np.float64),
        np.full(n, 9.5, dtype=np.float64),
        np.full(n, 10.0, dtype=np.float64),
        np.zeros(n, dtype=np.float64),
        np.array([20.0, 0.0, -20.0, 0.0, 0.0, 0.0], dtype=np.float64),
        np.array([0], dtype=np.int64),
        np.array([n], dtype=np.int64),
        np.array([np.nan], dtype=np.float64),
        np.zeros(1, dtype=np.uint8),
        1, 0.03, 0.001, 10.0, 0,
        out_pnl, out_cap, out_nd, out_ret, out_nr, out_dpnl,
    )


def _warm_pool() -> None:
    pool_and_drawdown_njit(
        np.array([0.0, 1.0, -0.5], dtype=np.float64),
        np.array([0, 1, 2], dtype=np.int64),
        3,
        np.zeros(3, dtype=np.float64),
        np.zeros(3, dtype=np.uint8),
    )


def _warm_walk() -> None:
    """The walk-forward pair: one candidate over one 6-row code, split
    at row 3 so both the fresh and the carried entry compile."""
    n = 6
    sigs = np.zeros((2, n), dtype=np.float64)
    sigs[0, 1] = 20.0
    sigs[1, 4] = -15.0
    ones = np.ones(2, dtype=np.float64)
    tensor = np.zeros(
        (1, len(HISTORY_LAGS), _N_HISTORY_DESCRIPTORS, 2), dtype=np.float64)
    conf = np.zeros((1, n), dtype=np.float64)
    blend_walk_batch_njit(
        sigs, np.array([0], dtype=np.int64), np.array([[n]], dtype=np.int64),
        ones.reshape(1, 2), np.array([[1.0, 0.0]], dtype=np.float64), tensor,
        np.array([1.0]), 5.0,
        np.zeros((0, n), dtype=np.float64), np.zeros((1, 0), dtype=np.float64),
        np.array([0.0]), np.ones(n, dtype=np.uint8),
        np.array([252], dtype=np.int64), 1, conf,
    )
    conf[0, 2] = -10.0
    conf[0, 3] = 25.0
    out_pnl = np.zeros((1, 1), dtype=np.float64)
    out_cap = np.zeros((1, 1), dtype=np.float64)
    out_nd = np.zeros((1, 1), dtype=np.int64)
    out_ret = np.zeros((1, n), dtype=np.float64)
    out_nr = np.zeros((1, 1), dtype=np.int64)
    out_dpnl = np.full((1, n), np.nan, dtype=np.float64)
    state = np.zeros((1, 1, WF_STATE_N), dtype=np.float64)
    backtest_walk_batch_njit(
        np.full(n, 10.5, dtype=np.float64),
        np.full(n, 9.5, dtype=np.float64),
        np.full(n, 10.0, dtype=np.float64),
        np.zeros(n, dtype=np.float64),
        conf,
        np.array([[0]], dtype=np.int64),
        np.array([[0]], dtype=np.int64),
        np.array([[3]], dtype=np.int64),
        np.array([[np.nan]], dtype=np.float64),
        state, 1, 0.03, 0.001, 10.0, 0,
        out_pnl, out_cap, out_nd, out_ret, out_nr, out_dpnl,
    )
    backtest_walk_batch_njit(
        np.full(n, 10.5, dtype=np.float64),
        np.full(n, 9.5, dtype=np.float64),
        np.full(n, 10.0, dtype=np.float64),
        np.zeros(n, dtype=np.float64),
        conf,
        np.array([[0]], dtype=np.int64),
        np.array([[2]], dtype=np.int64),
        np.array([[n]], dtype=np.int64),
        np.array([[np.nan]], dtype=np.float64),
        state, 1, 0.03, 0.001, 10.0, 0,
        out_pnl, out_cap, out_nd, out_ret, out_nr, out_dpnl,
    )
    pool_walk_batch_njit(
        out_dpnl, np.arange(n, dtype=np.int64),
        np.array([[0]], dtype=np.int64), np.array([[3]], dtype=np.int64), 0,
        np.zeros(1, dtype=np.float64), np.zeros(1, dtype=np.float64),
        np.zeros(1, dtype=np.int64), np.zeros(1, dtype=np.int64),
        np.zeros((1, n), dtype=np.float64), np.zeros((1, n), dtype=np.uint8),
        np.zeros(1, dtype=np.float64), np.zeros(1, dtype=np.float64),
        np.zeros(1, dtype=np.int64), np.zeros(1, dtype=np.int64),
        np.zeros(1, dtype=np.float64), np.zeros(1, dtype=np.float64),
        np.zeros(1, dtype=np.int64), np.zeros(1, dtype=np.int64),
    )


def _warm_cscv_cpu() -> None:
    halves_a, halves_b = get_half_splits(4)
    z = np.zeros((4, 3, 3), dtype=np.float64)
    lens = np.array([3, 3, 3, 3], dtype=np.int64)
    cal_a, cal_b = cscv_span_calmar_cpu(z, lens, halves_a, halves_b, 1e6)
    cscv_under_count_cpu(cal_a, cal_b)


def _warm_cscv_cuda() -> None:
    if not cuda_is_available():
        return
    halves_a, halves_b = get_half_splits(4)
    n_pairs = int(halves_a.shape[0])
    cal_a = cuda.device_array((n_pairs, 3), dtype=np.float64)
    cal_b = cuda.device_array((n_pairs, 3), dtype=np.float64)
    cscv_span_calmar_cuda[1, 32](
        cuda.to_device(np.zeros((4, 3, 3), dtype=np.float64)),
        cuda.to_device(np.array([3, 3, 3, 3], dtype=np.int64)),
        cuda.to_device(halves_a), cuda.to_device(halves_b), 1e6, cal_a, cal_b)
    out = cuda.device_array(n_pairs, dtype=np.int32)
    _cscv_under_one_cuda[1, 32](cal_a, cal_b, out)
    cuda.synchronize()


def _warm_bootstrap() -> None:
    idx = stationary_indices_njit(
        np.zeros((4, 6), dtype=np.int64),
        np.zeros((4, 6), dtype=np.bool_),
        6,
    )
    bootstrap_delta_stats_njit(
        np.zeros(6, dtype=np.float64),
        np.zeros(6, dtype=np.float64),
        idx,
        1e6,
    )


NumbaCache.register("_kernel.numba_kernels.blend_segment", _warm_blend)
NumbaCache.register("_kernel.numba_kernels.backtest_segment", _warm_backtest)
NumbaCache.register("_kernel.numba_kernels.pool_and_drawdown", _warm_pool)
NumbaCache.register("_kernel.numba_kernels.walk_forward", _warm_walk)
NumbaCache.register("_kernel.numba_kernels.cscv_pbo.cpu", _warm_cscv_cpu)
NumbaCache.register("_kernel.numba_kernels.cscv_pbo.cuda", _warm_cscv_cuda)
NumbaCache.register("_kernel.numba_kernels.bootstrap", _warm_bootstrap)


__all__ = [
    "WF_STATE_N",
    "backtest_segment_njit",
    "backtest_walk_batch_njit",
    "backtest_walk_one_njit",
    "blend_segment_njit",
    "blend_walk_batch_njit",
    "bootstrap_delta_stats_njit",
    "cscv_pbo_under_count",
    "cscv_span_calmar",
    "cscv_span_calmar_cpu",
    "cscv_under_count_cpu",
    "get_half_splits",
    "pool_and_drawdown_njit",
    "pool_walk_batch_njit",
    "stationary_indices_njit",
]
