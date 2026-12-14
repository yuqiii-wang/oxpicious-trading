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
from strategy.factors_and_algos._kernel.data_definitions import FULL_LOT

#: Dust SELL threshold (mirrors ``backtest_single_code`` and ``PositionTrack``).
_DUST_QTY: float = 0.01
#: History epsilon (mirrors ``KernelPipeline._HIST_EPS``).
_HIST_EPS: float = 1e-12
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


# ---------------------------------------------------------------------------
# 1. Fused multi-code kernel blend (gate + 5 lags + amplify + today + position)
# ---------------------------------------------------------------------------
@cached_njit(nogil=True)
def _blend_single_code_njit(
    sigs: np.ndarray,
    lo: int,
    hi: int,
    gate_w: np.ndarray,
    lag_w: np.ndarray,
    gate_total: float,
    hist_total: float,
    amplify: float,
    threshold: float,
    conf_floor: float,
    has_today: bool,
    cheapness: np.ndarray,
    risk: np.ndarray,
    w_val: float,
    w_risk: float,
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

        # (2) History kernels (computed only on fired bars)
        if hist_total > 0.0:
            h_sum = 0.0
            for l_idx in range(5):
                src = i - (l_idx + 1)
                if src >= lo:
                    for f in range(n_fam):
                        w = lag_w[l_idx, f]
                        if w != 0.0:
                            h_sum += w * sigs[f, src]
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

        # (4) Today kernels (inert at weight 0 → bit-identical base)
        if not has_today:
            out_conf[i] = base
            continue

        tilt = 0.0
        if w_val > 0.0:
            tilt += w_val * cheapness[i]
        if w_risk > 0.0:
            tilt -= w_risk * risk[i]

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
            total_tilt = tilt - w_pos * level
            mag = abs(base) * (1.0 + side * total_tilt)
            if mag < conf_floor:
                mag = conf_floor
            elif mag > 100.0:
                mag = 100.0
            value = side * mag
            out_conf[i] = value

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
    lag_w: np.ndarray,
    amplify: float,
    threshold: float,
    cheapness: np.ndarray,
    risk: np.ndarray,
    w_val: float,
    w_risk: float,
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
      - I2: every fired gate trades — today scaling clamps magnitude to
        ``[threshold, 100.0]`` on the gate's own side.
      - I3: no amplifier flips the side.
      - I4: magnitude-only amplification; position kernel mirrors
        :class:`PositionTrack` bit-for-bit on tradable fired bars.

    ``sigs`` has shape ``(F, N)`` float64 (NaNs pre-filled to 0.0).
    ``lag_w`` has shape ``(5, F)`` float64 (row ``k`` = lag ``k + 1``).
    Writes ``out_conf`` (shape ``(N,)`` float64) in place.
    """
    n_codes = code_starts.shape[0]
    n_fam = gate_w.shape[0]

    gate_total = 0.0
    for f in range(n_fam):
        gate_total += gate_w[f]

    hist_total = 0.0
    for l_idx in range(5):
        for f in range(n_fam):
            hist_total += lag_w[l_idx, f]

    has_today = (w_val > 0.0) or (w_risk > 0.0) or (w_pos > 0.0)
    conf_floor = threshold if threshold > 0.0 else 0.0

    for c in prange(n_codes):
        _blend_single_code_njit(
            sigs,
            code_starts[c],
            code_ends[c],
            gate_w,
            lag_w,
            gate_total,
            hist_total,
            amplify,
            threshold,
            conf_floor,
            has_today,
            cheapness,
            risk,
            w_val,
            w_risk,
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
    blend_segment_njit(
        sigs,
        np.array([0], dtype=np.int64),
        np.array([6], dtype=np.int64),
        np.ones(2, dtype=np.float64),
        np.zeros((5, 2), dtype=np.float64),
        1.0, 5.0,
        np.zeros(6, dtype=np.float64),
        np.zeros(6, dtype=np.float64),
        0.5, 0.5, 0.5,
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
NumbaCache.register("_kernel.numba_kernels.cscv_pbo.cpu", _warm_cscv_cpu)
NumbaCache.register("_kernel.numba_kernels.cscv_pbo.cuda", _warm_cscv_cuda)
NumbaCache.register("_kernel.numba_kernels.bootstrap", _warm_bootstrap)


__all__ = [
    "backtest_segment_njit",
    "blend_segment_njit",
    "bootstrap_delta_stats_njit",
    "cscv_pbo_under_count",
    "cscv_span_calmar",
    "cscv_span_calmar_cpu",
    "cscv_under_count_cpu",
    "get_half_splits",
    "pool_and_drawdown_njit",
    "stationary_indices_njit",
]
