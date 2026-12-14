"""Rolling aggregation helpers — single pandas path (cudf.pandas accelerated).

Consolidates two patterns that share the same ``groupby(keys)[col]
.rolling(W, min_periods=P).agg(...)`` shape:

  - ``compute_moving_averages``: compute MULTIPLE MA windows (ma5,
    ma20, ma60, ma120, ma252) on a single value column in one pass.
    Used by builds (stock_tech_stats, etf, index_daily) on the
    6.8M / 971K / 649K row source tables.

  - ``grouped_rolling_agg``: compute ONE window x ONE column with a
    configurable agg (mean / std / var / sum / count / min / max).
    Used by analyzes (mov_ave_spread std, sec_alloc_perf MA5,
    market_beta/etf_contribution MA5+MA20).

Also provides ``compute_emas`` for exponential moving averages
(ema6 / ema12 / ema20 / ema26 / ema60), computed via a shift-doubling
parallel-prefix discounted sum — pure multiplication/addition on whole
columns (no ewm primitive, no per-group loop), so it runs on GPU under
cudf.pandas (cuDF lacks grouped-ewm; pandas groupby.ewm falls back to
CPU — see analysis/mov_ave_spread/rsi.py for the same constraint on
Wilder EWM).

GPU ACCELERATION
================

When the process-level ``cudf.pandas`` hook is active (enabled at the
entry point via ``_common.df_utils._activate.activate()``), ALL pandas
operations transparently run on GPU via cuDF. There is NO manual
``import cudf`` / ``cudf.from_pandas()`` / ``to_pandas()`` branching
— the single pandas code path handles both CPU and GPU modes.

``should_use_gpu`` is called for LOGGING ONLY (awareness of whether
the data volume meets the GPU breakeven threshold). It does NOT
control code-path branching.

CALLER CONTRACT
===============

The caller MUST pre-sort ``df`` by ``[group_key, date_col]`` so that
rolling windows see correct temporal order within each group. Both
helpers preserve df's original index in their output alignment.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from _common.df_utils._router import should_use_gpu

import logging
logger = logging.getLogger(__name__)

# EMA truncation: window grows until d^window < 1e-12 (relative error bound)
_EMA_LOG_EPS: float = math.log(1e-12)


# ---------------------------------------------------------------------------
#  Multi-window moving averages (builds path)
# ---------------------------------------------------------------------------
def compute_moving_averages(
    df: pd.DataFrame,
    group_key: str,
    value_col: str,
    windows: list[int],
    *,
    min_periods: int = 1,
    round_to: int = 6,
    add_ratio: bool = True,
    ratio_window: int | None = None,
) -> pd.DataFrame:
    """Compute multiple rolling moving averages per group.

    Adds columns ``ma{window}`` for each window in ``windows``. When
    ``add_ratio`` is True, also adds ``ma{ratio_window}_ratio`` =
    ``(value_col / ma{ratio_window} - 1.0)``.

    Single pandas code path — when ``cudf.pandas`` is active, this
    runs on GPU transparently. The ``should_use_gpu`` router is
    consulted once for logging only (no branching).

    The caller MUST pre-sort ``df`` by ``[group_key, date_col]`` so
    that rolling windows see correct temporal order within each group.

    Args:
        df: DataFrame pre-sorted by [group_key, date]. Modified in
            place - MA columns are added directly.
        group_key: column to group by (e.g. "code").
        value_col: column to compute MAs on (e.g. "close",
            "adj_close").
        windows: list of window sizes (e.g. [5, 20, 60, 120, 252]).
        min_periods: minimum non-NaN values in the window for a
            result. Default 1 = partial MAs for the first W-1 rows
            (matches the build-script convention).
        round_to: decimal places to round MA values (default 6).
        add_ratio: if True, compute ``ma{ratio_window}_ratio``.
        ratio_window: which window to use for the ratio column.
            Default ``windows[0]`` (typically ma5_ratio).

    Returns:
        The same ``df`` with ``ma{window}`` columns (and optionally
        ``ma{ratio_window}_ratio``) added in place.

    USAGE
    =====

        from _common.df_utils import compute_moving_averages

        df = df.sort_values(["code", "date"]).reset_index(drop=True)
        df = compute_moving_averages(
            df, group_key="code", value_col="adj_close",
            windows=[5, 20, 60, 120, 252],
        )
        # df now has columns: ma5, ma20, ma60, ma120, ma252, ma5_ratio
    """
    if df.empty:
        for w in windows:
            df[f"ma{w}"] = pd.Series(dtype="float64")
        if add_ratio:
            rw = ratio_window or windows[0]
            df[f"ma{rw}_ratio"] = pd.Series(dtype="float64")
        return df

    rw = ratio_window or windows[0]

    # Log GPU decision for awareness (no branching — cudf.pandas
    # handles the actual GPU/CPU routing internally). The router prints
    # the decision once per unique (op_type, shape) — no extra line here
    # (it duplicated the router print on every call).
    should_use_gpu(df, op_type="rolling_mean")

    # Grouped rolling via the same cudf-native pattern as
    # grouped_rolling_agg — a lambda transform (x.rolling(...).mean())
    # falls back to CPU per window under cudf.pandas
    # (SeriesGroupBy.transform: Aggregation has no attribute rolling).
    # The result carries a group-key MultiIndex level; strip it so the
    # values align back to df's original index.
    g = df.groupby(group_key, sort=False)[value_col]
    for w in windows:
        df[f"ma{w}"] = (
            g.rolling(window=w, min_periods=min_periods)
            .mean()
            .reset_index(level=0, drop=True)
            .reindex(df.index)
        )

    # Round + ratio (elementwise — cheap on both CPU and GPU).
    for w in windows:
        df[f"ma{w}"] = df[f"ma{w}"].round(round_to)
    if add_ratio:
        df[f"ma{rw}_ratio"] = (
            (df[value_col] / df[f"ma{rw}"]) - 1.0
        ).round(round_to)

    return df


# ---------------------------------------------------------------------------
#  Multi-window exponential moving averages (builds path)
# ---------------------------------------------------------------------------
def compute_emas(
    df: pd.DataFrame,
    group_key: str,
    value_col: str,
    spans: list[int],
    *,
    adjust: bool = False,
    round_to: int = 6,
    out_prefix: str = "ema",
) -> pd.DataFrame:
    """Compute multiple exponential moving averages per group.

    Adds columns ``ema{span}`` for each span in ``spans``, matching
    ``close.ewm(span=N, adjust=False).mean()`` per group (``adjust=False``
    = the industry-standard "recursive" EMA where the first observation
    seeds the EMA; ``adjust=True`` would weight early observations
    differently to correct for the warm-up bias). ``out_prefix`` renames
    the output columns (default ``ema``; e.g. ``out_prefix="macd_ema"``
    yields ``macd_ema9`` — the MACD block uses it to EMA the macd_line
    series without touching the close EMAs).

    Implementation: fused CUDA kernel (builds/_algo_kernels/ema.cpp) —
    the exact recursion

        y_t = a*x_t + (1-a)*y_{t-1},   y_0 = x_0

    unrolled to  ``y_t = a*G_t + d^(t+1)*x0``  with  ``d = 1-a`` and the
    truncated discounted sum

        G_t = sum_{j=0}^{w-1} d^j * x_{t-j}

    computed in ONE kernel launch per span (each thread reduces its own
    ~w-term window, cache-resident). When the kernel bridge is
    unavailable (no cupy), falls back to the equivalent shift-doubling
    column path (log2(w) whole-column passes). Both match pandas
    ``ewm(adjust=False, min_periods=1)`` to <=1e-12 relative everywhere.
    Results are rounded to ``round_to`` decimals; the round is the only
    extra column pass.

    NaN-containing columns fall back to the pandas path (pandas skips
    NaN inside the recurrence; the discounted sum would propagate it).

    Args:
        df: DataFrame pre-sorted by [group_key, date]. Modified in
            place - EMA columns are added directly.
        group_key: column to group by (e.g. "code"). Values must form
            contiguous blocks (guaranteed by the caller pre-sort).
        value_col: column to compute EMAs on (e.g. "close",
            "adj_close"). Must be NaN-free (else pandas fallback).
        spans: list of EMA spans (e.g. [6, 10, 20, 60]). The span
            parameter maps to alpha = 2 / (span + 1).
        adjust: non-default adjust=True still routes to pandas ewm.
        round_to: decimal places to round EMA values (default 6).

    Returns:
        The same ``df`` with ``ema{span}`` columns added in place.

    USAGE
    =====

        from _common.df_utils import compute_emas

        df = df.sort_values(["code", "date"]).reset_index(drop=True)
        df = compute_emas(
            df, group_key="code", value_col="close",
            spans=[6, 12, 20, 26],
        )
        # df now has columns: ema6, ema12, ema20, ema26
    """
    if df.empty:
        for s in spans:
            df[f"ema{s}"] = pd.Series(dtype="float64")
        return df
    x_np = np.asarray(df[value_col], dtype=np.float64)
    if adjust or bool(np.isnan(x_np).any()):
        if adjust:
            logger.info(f"    [EMA] adjust=True → pandas ewm fallback ({len(x_np):,} rows)")
        else:
            n_nan = int(np.isnan(x_np).sum())
            logger.info(f"    [EMA] {n_nan} NaN in '{value_col}' → pandas ewm fallback "
                  f"(discounted sum would propagate NaN)")
        return _compute_emas_pandas(df, group_key, value_col, spans,
                                    adjust=adjust, round_to=round_to,
                                    out_prefix=out_prefix)

    x = df[value_col]
    codes = df[group_key]
    # 0-based position within each group + each group's first value.
    # ffill from the pos==0 row fills every later row of the (contiguous)
    # group with its own first value.
    pos = df.groupby(group_key, sort=False).cumcount()

    try:
        import cupy as cp

        from builds._algo_kernels import ema_adjust_false

        # zero-copy device views via __cuda_array_interface__ (cudf
        # proxies expose it; plain pandas Series does not -> TypeError
        # routes to the doubling fallback below). No host round-trip:
        # input stays device-resident, results are rounded on GPU and
        # assigned back as cupy arrays.
        if x.dtype != "float64":
            x = x.astype("float64")
        x_gpu = cp.asarray(x)
        pos_gpu = cp.asarray(pos)
        out_gpu = cp.empty(x_gpu.size, dtype=cp.float64)
        for s in spans:
            alpha = 2.0 / (s + 1.0)
            ema_adjust_false(x_gpu, pos_gpu, alpha=alpha, span=s,
                             out=out_gpu)
            df[f"{out_prefix}{s}"] = cp.round(out_gpu, round_to)
        del x_gpu, pos_gpu, out_gpu
    except (ImportError, TypeError):
        # no cupy / cudf.pandas inactive -> shift-doubling column path
        # (same closed form via whole-column ops).
        x0 = x.where(pos == 0).ffill()
        for s in spans:
            alpha = 2.0 / (s + 1.0)
            d = max(1.0 - alpha, 1e-300)     # decay (guards span=1 → d=0)
            log_d = math.log(d)
            # smallest power-of-two window with d^window < 1e-12
            w_needed = math.ceil(_EMA_LOG_EPS / log_d)
            g = x
            window = 1
            dstep = d                        # invariant: dstep == d ** window
            while window < w_needed:
                same = (codes == codes.shift(window)).fillna(False)
                g = g + (g.shift(window) * dstep).where(same, 0.0)
                window <<= 1
                dstep *= dstep
            # exact adjust=False warm-up: y_t = a*G_t + d^(t+1)*x0
            seed = np.exp((pos + 1) * log_d) * x0
            df[f"{out_prefix}{s}"] = (alpha * g + seed).round(round_to)

    return df


def compute_macd(
    df: pd.DataFrame,
    group_key: str,
    *,
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
    round_to: int = 6,
) -> pd.DataFrame:
    """MACD block from PRECOMPUTED EMA columns (run ``compute_emas`` first).

    Adds three columns in place:

    - ``macd_line``   = ``ema{fast} - ema{slow}`` (the DIF)
    - ``macd_signal`` = the ``signal``-span EMA (adjust=False) of the
      ``macd_line`` SERIES per group (the DEA) — path-dependent, so it
      rides the same EMA kernel/shift-doubling machinery as the close
      EMAs (``out_prefix`` keeps the group's ``ema{signal}`` untouched)
    - ``macd_hist``   = ``macd_line - macd_signal`` (the repo macd
      engine's plain difference — NOT the 2x Chinese-market variant;
      matches analysis_signals' macd family and the
      stats.*_tech_stats.macd_hist column comments)

    Requires the ``ema{fast}`` / ``ema{slow}`` columns to exist (compute
    them with ``compute_emas`` on the close column first). NaN in the
    fast/slow EMAs propagates into the block; the signal EMA falls back
    to the pandas path on NaN exactly like ``compute_emas``.
    """
    df["macd_line"] = (df[f"ema{fast}"] - df[f"ema{slow}"]).round(round_to)
    sig_col = f"macd_ema{signal}"
    df = compute_emas(df, group_key, value_col="macd_line", spans=[signal],
                      round_to=round_to, out_prefix="macd_ema")
    df["macd_signal"] = df[sig_col]
    df["macd_hist"] = (df["macd_line"] - df["macd_signal"]).round(round_to)
    return df.drop(columns=[sig_col])


def _compute_emas_pandas(
    df: pd.DataFrame,
    group_key: str,
    value_col: str,
    spans: list[int],
    *,
    adjust: bool = False,
    round_to: int = 6,
    out_prefix: str = "ema",
) -> pd.DataFrame:
    """Legacy pandas ``groupby.ewm`` path (NaN-tolerant, adjust-aware).

    Falls back to CPU under cudf.pandas — only used when the value
    column contains NaN or adjust=True is requested.
    """
    # pandas groupby.ewm returns a MultiIndex Series (group_key level +
    # original index). Strip the group-key level and reindex back to
    # df's original index so the result aligns with the caller's frame.
    grp = df.groupby(group_key, sort=False)[value_col]
    for s in spans:
        result = (
            grp.ewm(span=s, adjust=adjust, min_periods=1)
            .mean()
            .reset_index(level=0, drop=True)
        )
        df[f"{out_prefix}{s}"] = result.reindex(df.index).round(round_to)

    return df


# ---------------------------------------------------------------------------
#  Single-window grouped rolling aggregation (analyzes path)
# ---------------------------------------------------------------------------
def grouped_rolling_agg(
    df: pd.DataFrame,
    group_keys: str | list[str],
    col: str,
    window: int,
    *,
    min_periods: int | None = None,
    agg: str = "mean",
    ddof: int = 1,
    sort: bool = True,
) -> pd.Series:
    """Compute a grouped rolling aggregation, aligned to df's index.

    Consolidates the ``groupby(keys)[col].rolling(W, min_periods=P)
    .agg(...).reset_index(level=..., drop=True)`` pattern used across
    analysis scripts:

      - analysis.mov_ave_spread.helpers.compute_rolling_stds (std, ddof=0)
      - analysis.sec_alloc_perf_attribution.compute (MA5 mean)
      - analysis.market_beta.etf_contribution (MA5 + MA20 mean)

    The ``reset_index(level=..., drop=True)`` step strips the group-key
    levels from the resulting MultiIndex Series so it aligns back to the
    original DataFrame by the preserved original index.

    Single pandas code path — when ``cudf.pandas`` is active, this
    runs on GPU transparently. The ``should_use_gpu`` router is
    consulted once for logging only (no branching).

    Args:
        df: DataFrame sorted by ``group_keys + [date_col]`` (or will be
            sorted if ``sort=True``). The result aligns back to ``df``
            by the original index.
        group_keys: column name(s) defining the per-group partition.
            E.g. ``["sec_type", "code"]`` or ``"benchmark_code"``.
        col: column to aggregate.
        window: rolling window size (in rows).
        min_periods: minimum non-NaN values in the window for a result.
            Defaults to ``window`` (strict - NULL until full window).
        agg: aggregation name - "mean", "std", "var", "sum", "count",
            "median", "min", "max".
        ddof: delta degrees of freedom for std/var (0 = population,
            1 = sample). Ignored for other aggs.
        sort: if True, sort df by ``group_keys`` before groupby so
            rolling sees correct temporal order within each group. The
            sorted frame preserves df's original index labels (just
            reordered), so the result aligns back by index. Set False
            when df is already sorted by group_keys for a small speedup.

    Returns:
        pd.Series aligned to ``df``'s index (same length, same order
        after reindex). NaN where the window has insufficient non-NaN
        values.

    USAGE
    =====

        from _common.df_utils import grouped_rolling_agg

        std_5d = grouped_rolling_agg(
            df, ["sec_type", "code"], "price",
            window=5, min_periods=5, agg="std", ddof=0,
        )
        df["std_5days"] = std_5d
    """
    if isinstance(group_keys, str):
        group_keys = [group_keys]

    if min_periods is None:
        min_periods = window

    work = df.sort_values(group_keys) if sort else df

    # Log GPU decision for awareness (no branching — cudf.pandas
    # handles the actual GPU/CPU routing internally).
    op_type = {
        "mean": "rolling_mean", "sum": "rolling_sum",
        "std": "rolling_std", "var": "rolling_var",
        "median": "rolling_mean",
        "min": "rolling_mean", "max": "rolling_mean", "count": "rolling_mean",
    }.get(agg, "default")

    # Log GPU decision for awareness (no branching — cudf.pandas
    # handles the actual GPU/CPU routing internally). The router prints
    # the decision once per unique (op_type, shape) — no extra line here.
    should_use_gpu(work, op_type=op_type)

    # Single code path — cudf.pandas accelerates transparently when active.
    grp = work.groupby(group_keys, sort=False)[col]
    roller = grp.rolling(window=window, min_periods=min_periods)

    if agg in ("std", "var"):
        result = getattr(roller, agg)(ddof=ddof)
    else:
        result = getattr(roller, agg)()

    # Strip the group-key levels from the MultiIndex, leaving only the
    # original index. The result then aligns back to `df` by index.
    result = result.reset_index(
        level=list(range(len(group_keys))), drop=True
    )
    # Reindex back to df's original order (sort may have reordered).
    return result.reindex(df.index)


# ---------------------------------------------------------------------------
#  Grouped (optionally centered) rolling quantile (analysis path)
# ---------------------------------------------------------------------------

# Kernel route threshold. The _thresholds breakeven model is built for
# cuDF transfers (its fixed overhead = cudf JIT + H2D), not for these
# disk-cached numba kernels — after the prewarm the kernel path's fixed
# cost is one factorize + one stable argsort, far under the model's
# 800k-row breakeven for a quantile-like profile. 50k rows keeps tiny
# per-subject frames on the direct pandas path (instant there) and
# routes every production frame (the high_low_pct 692k-row frame, the
# signal-family engines) to the kernels.
_KERNEL_MIN_ROWS = 50_000

_kernel_route_logged = False


def _log_kernel_route_once(message: str) -> None:
    global _kernel_route_logged
    if _kernel_route_logged:
        return
    _kernel_route_logged = True
    logger.info("[rolling kernel] %s (logged once per run; later "
                "calls are silent)", message)


def _group_codes(df: pd.DataFrame, group_keys: list[str]) -> np.ndarray:
    """Composite int64 group code per row (HOST ndarray).

    Each key column is factorized (a cudf-native hash op under
    cudf.pandas) and unwrapped once; the rare multi-key case combines
    the codes with a host np.unique inverse. Any labeling works — the
    kernel bridge groups by equality only.
    """
    from _common.df_utils.sanitize import host_array

    keys: list[np.ndarray] = []
    for k in group_keys:
        codes = pd.factorize(df[k], sort=False)[0]
        keys.append(
            host_array(np.asarray(codes)).astype(np.int64, copy=False))
    if len(keys) == 1:
        return keys[0]
    combined, _ = np.unique(np.stack(keys, axis=1), axis=0,
                            return_inverse=True)
    return np.asarray(combined, dtype=np.int64).ravel()


def _rolling_kernel_result(
    kind: str,
    df: pd.DataFrame,
    group_keys: list[str],
    s: pd.Series,
    *,
    window: int,
    min_periods: int,
    q: float | None = None,
    center: bool = False,
) -> pd.Series:
    """Run the numba kernel bridge, wrap as a REAL pandas Series aligned
    to df.index (the ``_fsproxy_slow`` exit — a plain
    ``pd.Series(ndarray, index=...)`` is the banned mid-flow hybrid
    under cudf.pandas; same pattern as rsi.py ``_grouped_ewm_gpu``)."""
    from _common.df_utils.kernels.numba_rolling_quantile import (
        grouped_rolling_quantile_kernel,
        grouped_rolling_rank_pct_kernel,
    )
    from _common.df_utils.sanitize import host_array

    codes = _group_codes(df, group_keys)
    values = host_array(
        s.to_numpy(dtype=np.float64, na_value=np.nan)
    ).astype(np.float64, copy=False)
    if kind == "quantile":
        out = grouped_rolling_quantile_kernel(
            values, codes, window=window, min_periods=min_periods, q=q,
            center=center)
    else:
        out = grouped_rolling_rank_pct_kernel(
            values, codes, window=window, min_periods=min_periods)
    return getattr(pd.Series, "_fsproxy_slow", pd.Series)(
        out, index=host_array(df.index)
    )


def grouped_rolling_quantile(
    df: pd.DataFrame,
    group_keys: str | list[str],
    col: str,
    window: int,
    min_periods: int,
    q: float,
    *,
    center: bool = False,
) -> pd.Series:
    """(Optionally centered) grouped rolling quantile, aligned to df.index.

    ``groupby(keys)[col].rolling(window, min_periods, center=center)
    .quantile(q)`` with the MultiIndex group-key levels stripped and the
    result reindexed to df.index — the same alignment contract as
    ``grouped_rolling_agg``.

    ``center=True`` slides the window symmetrically around each row (odd
    ``window`` = exactly (window-1)/2 rows on each side); the grouping
    still isolates windows within one group, so centered windows never
    span two groups. Near group edges the window is naturally truncated
    on the missing side (counts against min_periods).

    ROUTING (2026-12-02): cuDF lacks rolling-quantile support entirely,
    so under cudf.pandas this op previously fell back to CPU pandas —
    ONE CPU PASS PER CALL (6,948 ``[cudf fallback]`` lines in the
    temp_scripts logs; 36 passes per high_low_pct frame). At or above
    ``_KERNEL_MIN_ROWS`` the call now routes to the disk-cached numba
    CUDA/njit kernel (``kernels.numba_rolling_quantile`` — bit-identical
    to the pandas result, per-case A/B verified); any kernel failure or
    a smaller frame keeps the pandas path below (unchanged behavior).
    NaN input values are skipped by the rolling window and count against
    min_periods (both paths).

    Relocated 2026-09 from builds.market_hypes.compute
    ._grouped_rolling_quantile (the build was retired by the
    market-regime refactor; the helper's consumers live in
    analysis.mov_ave_spread.high_low_pct and analysis.pe_and_dividends
    .pct_bands).
    """
    if isinstance(group_keys, str):
        group_keys = [group_keys]
    s = pd.to_numeric(df[col], errors="coerce")
    if s.shape[0] >= _KERNEL_MIN_ROWS:
        try:
            result = _rolling_kernel_result(
                "quantile", df, group_keys, s, window=window,
                min_periods=min_periods, q=q, center=center)
            _log_kernel_route_once(
                "numba rolling quantile/rank kernels active")
            return result
        except Exception as exc:
            _log_kernel_route_once(
                f"kernel path failed ({type(exc).__name__}: {exc}); "
                f"staying on the pandas fallback")
    res = (
        s.groupby([df[k] for k in group_keys], sort=False)
        .rolling(window=window, min_periods=min_periods, center=center)
        .quantile(q)
    )
    res = res.reset_index(
        level=list(range(len(group_keys))), drop=True
    )
    return res.reindex(df.index)


# ---------------------------------------------------------------------------
#  Single-window grouped rolling percentile rank (own-history anchoring)
# ---------------------------------------------------------------------------
def grouped_rolling_rank_pct(
    df: pd.DataFrame,
    group_keys: str | list[str],
    col: str,
    window: int,
    min_periods: int,
) -> pd.Series:
    """Grouped rolling percentile rank (0..1), aligned to df.index.

    ``groupby(keys)[col].rolling(window, min_periods).rank(pct=True)``
    with the MultiIndex group-key levels stripped and the result
    reindexed to df.index — the same alignment contract as
    ``grouped_rolling_agg``. The rank INCLUDES the current point in its
    own window (pandas convention): 1.0 = the highest value the group
    has seen in the window. This is the house own-history anchoring
    ("how unusual is today vs this security's own past year"), the
    semantics ``study_kit.studies.trailing_pct_rank`` and the
    mov_ave_spreads_detail ``{gap}_pct_rank`` columns share.

    ROUTING (2026-12-02): cuDF lacks rolling-rank support entirely, so
    under cudf.pandas this op previously fell back to CPU pandas (342
    ``[cudf fallback]`` lines). At or above ``_KERNEL_MIN_ROWS`` the
    call routes to the disk-cached numba kernel (bit-identical,
    A/B-verified); failure or a smaller frame keeps the pandas path
    below. NaN input values are skipped by the rolling window and count
    against min_periods (both paths).

    Added 2026-11-08 for analysis.mov_ave_spread
    ``compute_gap_trailing_stats`` (the trailing-252d spread stats).
    """
    if isinstance(group_keys, str):
        group_keys = [group_keys]
    s = pd.to_numeric(df[col], errors="coerce")
    if s.shape[0] >= _KERNEL_MIN_ROWS:
        try:
            result = _rolling_kernel_result(
                "rank_pct", df, group_keys, s, window=window,
                min_periods=min_periods)
            _log_kernel_route_once(
                "numba rolling quantile/rank kernels active")
            return result
        except Exception as exc:
            _log_kernel_route_once(
                f"kernel path failed ({type(exc).__name__}: {exc}); "
                f"staying on the pandas fallback")
    res = (
        s.groupby([df[k] for k in group_keys], sort=False)
        .rolling(window=window, min_periods=min_periods)
        .rank(pct=True)
    )
    res = res.reset_index(
        level=list(range(len(group_keys))), drop=True
    )
    return res.reindex(df.index)


def corr_from_running_sums(
    n: pd.Series,
    sx: pd.Series,
    sy: pd.Series,
    sxx: pd.Series,
    syy: pd.Series,
    sxy: pd.Series,
    min_n: int,
) -> pd.Series:
    """Pearson correlation of a rolling window from its running sums —
    the cuDF-safe replacement for ``rolling().corr()`` (not implemented
    under cudf.pandas). ``n`` / ``sx`` / ``sy`` / ``sxx`` / ``syy`` /
    ``sxy`` are the aligned ``grouped_rolling_agg(..., agg="count"/
    "sum")`` Series of a pairwise-complete pair (mask both legs to NaN
    wherever either is missing BEFORE the products, so every sum counts
    the same rows — the sums are then exact). NULL below ``min_n`` pairs
    and where a leg has no variance in the window (a flat leg has no
    correlation). The arithmetic is analysis.debt_analytics
    StockBondSeesawStep._restate's (2026-11-29) — factored here for the
    hedge_pairs DEBT mode's see-saw gauge (2026-11-30)."""
    enough = n >= min_n
    mx, my = sx / n, sy / n
    cov = sxy / n - mx * my
    vx = sxx / n - mx ** 2
    vy = syy / n - my ** 2
    positive = enough & (vx > 0) & (vy > 0)
    return (cov / np.sqrt(np.maximum(vx * vy, 0.0))).where(positive)
