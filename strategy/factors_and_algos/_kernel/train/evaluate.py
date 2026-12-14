"""The kernel trainer's in-memory evaluation seam.

One surface for every candidate grade: the ``AlgoSignalCollector``
(mixed mode) with its per-algo frames (``collector._mixed_dfs``) swapped
to the segment being evaluated — the same pattern the former Optuna
trainer's ``CollectorBacktester`` used, so IS / OOS / full-series
backtests run on segment-standalone data (the per-code positional split
``split_is_oos`` applies to the unified frames too).

Every evaluation runs purely in-memory against fetch-once data (no
strategy_identity / trade_decision rows are written) and forces
``skip_final_liquidation=False`` so PnL includes the mark-out of the
open position — clean and comparable across candidates.
"""
from __future__ import annotations

import hashlib
from typing import Any, ClassVar, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from _common.df_utils import host_array, py_date_array, safe_columns

from strategy._risks.compute import compute_risk_seq
from strategy._trading.constants import FEE_RATE, SLIPPAGE_BAND
from strategy._trading.engine import (
    _last_day_sell_price,
    compute_total_buy_cost,
)
from strategy.factors_and_algos._algo.tuning import SIGNAL_CONFIDENCE_THRESHOLD
from strategy.factors_and_algos.algo_signal_collector import FamilySignalCache
from strategy.factors_and_algos._kernel.config import KernelParams, coerce_kernel
from strategy.factors_and_algos._kernel.fetch import (
    RISK_RANK_COL,
    VALUATION_RANK_COL,
)
from strategy.factors_and_algos._kernel.numba_kernels import (
    backtest_segment_njit,
    blend_segment_njit,
    pool_and_drawdown_njit,
)
from strategy.factors_and_algos._kernel.position import PositionTrack
from strategy.factors_and_algos._kernel.train.bootstrap import pooled_levels
from strategy.factors_and_algos._kernel.train.loss import (
    CALMAR_LOSS,
    LossEvaluation,
    equity_max_drawdown,
    trade_returns,
)

#: The params the engine + the dust tuning read besides the blended
#: signal — the memo key's fixed part (a study holds them constant; a
#: changed value must never reuse a cached evaluation).
_ENGINE_KEYS: Tuple[str, ...] = (
    "conf_threshold", "min_holding_period", "fault_tolerance", "ft_annotate",
    "slippage_band", "fee_rate", "skip_final_liquidation",
)


def _no_reason(row, side: str, params: dict, confidence: float) -> str:
    """The search evaluation's reason builder — the reason text is
    per-decision JSON a search never reads."""
    return ""


# ---------------------------------------------------------------------------
# Segments — the positional IS/OOS split (the former _split_is_oos rule)
# ---------------------------------------------------------------------------
def split_is_oos(dfs: dict, oos_frac: float):
    """Split each code's series into IS (the search span) / OOS (the
    gate span) rows.

    Codes too short to split meaningfully (< 60 rows on either side)
    run BOTH segments on the full series (with a warning). Slices are
    materialized as COPIES: the collector's blend writes signal/kernel
    columns IN PLACE on the passed frame, and shared views would let
    overlapping segments bleed state into each other (the 2026-11-19
    contamination probe).
    """
    if oos_frac <= 0.0:
        return dfs, dfs
    is_dfs, oos_dfs = {}, {}
    for code, df in dfs.items():
        n = len(df)
        cut = int(round(n * (1.0 - oos_frac)))
        if cut < 60 or (n - cut) < 60:
            print(f"  warning: {code} too short to split ({n} rows) — "
                  f"both segments use the full series")
            is_dfs[code] = df
            oos_dfs[code] = df
            continue
        is_dfs[code] = df.iloc[:cut].copy()
        oos_dfs[code] = df.iloc[cut:].copy()
    return is_dfs, oos_dfs


def split_mixed_segments(
    collector, oos_frac: float,
) -> Dict[str, Dict[str, pd.DataFrame]]:
    """Positional IS/OOS split of the collector's per-algo frames.

    Mirrors ``split_is_oos``'s per-code positional rule applied to every
    algo's OWN frame (each family has its own date set; the unified
    frame is the union). Returns ``{"is": {algo: df}, "oos": {algo: df},
    "full": {algo: df}}`` — the study's segments swap through
    :class:`SegmentBacktester.prepare`. Codes too short to split keep
    the FULL frame in both segments.

    Vectorized whole-frame GPU path (``groupby.cumcount`` + ``transform``):
    replaces the former per-code Python slice + ``pd.concat`` loop that
    emitted ~30 ``[cudf fallback]`` lines per training run.
    """
    segments: dict = {"is": {}, "oos": {}, "full": {}}
    for algo_name, frame in collector._mixed_dfs.items():
        segments["full"][algo_name] = frame
        if frame.empty or oos_frac <= 0.0:
            segments["is"][algo_name] = frame
            segments["oos"][algo_name] = frame
            continue
        pos = frame.groupby("code", sort=False).cumcount()
        sizes = frame.groupby("code", sort=False)["code"].transform("size")
        cuts = (sizes * (1.0 - oos_frac)).round().astype("int64")
        too_short = (cuts < 60) | ((sizes - cuts) < 60)
        segments["is"][algo_name] = (
            frame.loc[too_short | (pos < cuts)].reset_index(drop=True)
        )
        segments["oos"][algo_name] = (
            frame.loc[too_short | (pos >= cuts)].reset_index(drop=True)
        )
    return segments


# ---------------------------------------------------------------------------
# The evaluation adapter
# ---------------------------------------------------------------------------
class SegmentBacktester:
    """Swaps the collector's per-algo frames per segment, then delegates
    the backtest to the collector (the same fetch-once / blend / engine
    path a production mixed run takes — bit-comparable grades).

    Each segment gets its own :class:`FamilySignalCache` (2026-12-14): a
    study blends the SAME per-algo frames a few hundred times while only
    the kernel weights change, so each family's signal frame is computed
    once per segment by the collector's own code path and reused (39% of
    an evaluation, 2026-12-14 probe). The cache is keyed on the algo-param
    overrides too, so a changed override recomputes."""

    def __init__(self, collector, segments: Dict[str, Dict[str, pd.DataFrame]]):
        self.collector = collector
        self.segments = segments
        self._segment: Optional[str] = None

    def prepare(self, segment: str) -> None:
        if segment == self._segment:
            return
        frames = self.segments.get(segment)
        if frames is not None:
            self.collector._mixed_dfs = frames
        self.collector.set_family_signal_cache(FamilySignalCache())
        self._segment = segment

    def apply_signals(self, df: pd.DataFrame, params: dict) -> pd.DataFrame:
        """The blend alone — the frame carrying ``signal_confidence``."""
        return self.collector.apply_signals(df, params)

    def backtest_signals(
        self, df: pd.DataFrame, params: dict, sec_type: str, codes: list,
        *, search: bool = False,
    ) -> List[Dict[str, Any]]:
        """The engine half on an already-blended frame (the collector's
        own second half; a search passes the no-op reason builder)."""
        return self.collector.backtest_signals(
            df, params, sec_type, codes,
            signal_reason_fn=_no_reason if search else None)

    def run_backtest(
        self, df: pd.DataFrame, params: dict, sec_type: str, codes: list,
    ) -> List[Dict[str, Any]]:
        return self.collector.run_backtest(df, params, sec_type, codes)

    def compute_daily_rows(self, code_df, decisions, anchor_price) -> list:
        return self.collector.compute_daily_rows(code_df, decisions,
                                                 anchor_price)


# ---------------------------------------------------------------------------
# Pre-aligned contiguous segment arrays — ONE merge + ONE GPU family pass
# per segment, then disk-cached @cached_njit blend + backtest + pool/DD
# ---------------------------------------------------------------------------
class SegmentArrayCache:
    """Pre-aligned contiguous host arrays for one training segment.

    Built ONCE per segment (``"is"`` / ``"oos"`` / ``"full"``):
      1. Runs each family's ``algo.apply_signals`` ONCE via the collector
         (on GPU under ``cudf.pandas``).
      2. Merges all family ``sig_<family>`` columns onto each code's
         unified OHLC frame ONCE (eliminating 15×N_codes DataFrame merges
         per trial).
      3. Packs OHLC, ``ft_delta_abs``, ``last_day_sell``, ``tradable``,
         ``cheapness``, ``risk``, and pre-indexed ``date_axis_idx`` into
         contiguous NumPy buffers consumed directly by the disk-cached
         ``@cached_njit`` kernels in :mod:`_kernel.numba_kernels`.

    Search evaluations (``search=True``) reuse the same exact per-code
    ``blake2b(signal_confidence)`` memo on ``study.memo`` (separate
    namespace tag ``"fast"`` so fast compact entries never collide with
    full dict entries).
    """

    def __init__(
        self,
        segment: str,
        families: List[str],
        codes: List[str],
        code_starts: np.ndarray,
        code_ends: np.ndarray,
        sigs: np.ndarray,
        high: np.ndarray,
        low: np.ndarray,
        close: np.ndarray,
        ft_delta_abs: np.ndarray,
        last_day_sell: np.ndarray,
        tradable: np.ndarray,
        cheapness: np.ndarray,
        risk: np.ndarray,
        has_val: bool,
        has_risk: bool,
        sources: Any,
        date_axis_idx: np.ndarray,
        axis_dates: List[Any],
        empty_codes: List[str],
    ) -> None:
        self.segment = segment
        self.families = list(families)
        self.codes = list(codes)
        self.empty_codes = list(empty_codes)
        self.code_starts = code_starts
        self.code_ends = code_ends
        self.sigs = sigs
        self.high = high
        self.low = low
        self.close = close
        self.ft_delta_abs = ft_delta_abs
        self.last_day_sell = last_day_sell
        self.tradable = tradable
        self.cheapness = cheapness
        self.risk = risk
        self.has_val = has_val
        self.has_risk = has_risk
        self.sources = sources
        self.date_axis_idx = date_axis_idx
        self.axis_dates = axis_dates
        self.axis_len = len(axis_dates)
        self.n_rows = int(high.shape[0])
        self.n_codes = len(codes)

        # Reusable output buffers (single-threaded search loop)
        self._buf_conf = np.empty(self.n_rows, dtype=np.float64)
        self._buf_pnl = np.empty(self.n_codes, dtype=np.float64)
        self._buf_capital = np.empty(self.n_codes, dtype=np.float64)
        self._buf_n_dec = np.empty(self.n_codes, dtype=np.int64)
        self._buf_returns = np.empty(self.n_rows, dtype=np.float64)
        self._buf_n_ret = np.empty(self.n_codes, dtype=np.int64)
        self._buf_daily_pnl = np.empty(self.n_rows, dtype=np.float64)
        self._buf_skip = np.zeros(self.n_codes, dtype=np.uint8)
        self._buf_levels = np.empty(self.axis_len, dtype=np.float64)
        self._buf_has_row = np.empty(self.axis_len, dtype=np.uint8)

    # ------------------------------------------------------------------
    @classmethod
    def build(
        cls,
        study: "KernelStudy",
        segment: str,
        params: Dict[str, Any],
    ) -> Optional["SegmentArrayCache"]:
        """Build the pre-aligned segment arrays from a live
        :class:`SegmentBacktester` + mixed :class:`AlgoSignalCollector`.
        Returns ``None`` for stub/non-mixed backtesters so callers fall
        back cleanly to the collector path."""
        bt = study.backtester
        if not isinstance(bt, SegmentBacktester):
            return None
        collector = bt.collector
        if getattr(collector, "is_binary", True):
            return None
        bt.prepare(segment)
        mixed_dfs = getattr(collector, "_mixed_dfs", None)
        if not mixed_dfs:
            return None

        frames = study.dfs if segment == "is" else study.oos_dfs
        cache = collector._family_signal_cache
        sig_frames: List[pd.DataFrame] = []
        families: List[str] = []
        for algo_name, df_algo in mixed_dfs.items():
            algo = collector._algos[algo_name]
            param_keys = getattr(algo, "ALGO_PARAM_KEYS", ())
            overrides = {k: v for k, v in params.items() if k in param_keys}
            algo_params = algo.build_params(overrides)

            def _compute(df_algo=df_algo, algo=algo,
                         algo_params=algo_params, algo_name=algo_name):
                res = algo.apply_signals(df_algo.copy(), algo_params)
                col = f"sig_{algo_name}"
                return pd.DataFrame._fsproxy_slow({
                    "code": host_array(res["code"]),
                    "date": host_array(res["date"]),
                    col: host_array(res["signal_confidence"]),
                })

            sig = (cache.get(algo_name, overrides, _compute)
                   if cache is not None else _compute())
            sig_frames.append(sig)
            families.append(algo_name)

        if not families:
            return None

        sources = getattr(collector, "_kernel_sources", None)
        high_is_cheap = (
            sources.high_is_cheap(sources.valuation_type)
            if sources is not None and sources.valuation_type is not None
            else False
        )

        # Merge sig_frames onto each code's unified frame ONCE, then
        # unwrap every column once into contiguous host arrays.
        active_codes: List[str] = []
        empty_codes: List[str] = []
        starts_list: List[int] = []
        ends_list: List[int] = []
        sigs_per_fam: List[List[np.ndarray]] = [[] for _ in families]
        highs: List[np.ndarray] = []
        lows: List[np.ndarray] = []
        closes: List[np.ndarray] = []
        ft_deltas: List[np.ndarray] = []
        last_sells: List[float] = []
        tradables: List[np.ndarray] = []
        cheap_list: List[np.ndarray] = []
        risk_list: List[np.ndarray] = []
        dates_list: List[np.ndarray] = []
        has_val = False
        has_risk = False
        offset = 0

        for code in study.codes:
            df = frames.get(code)
            if df is None or df.empty:
                empty_codes.append(code)
                continue

            cd = df.reset_index(drop=True)
            # Drop stale columns if any (same hygiene as _blend_signals)
            stale = [c for c in safe_columns(cd)
                     if c.startswith(("algo_conf_", "algo_w_", "adhoc_", "sig_"))]
            if stale:
                cd = cd.drop(columns=stale)
            for sig in sig_frames:
                cd = cd.merge(sig, on=["code", "date"], how="left")

            n = len(cd)
            cols = frozenset(safe_columns(cd))
            for fi, fam in enumerate(families):
                col = f"sig_{fam}"
                if col in cols:
                    arr = host_array(cd[col]).astype(np.float64, copy=False)
                    arr = np.where(np.isnan(arr), 0.0, arr)
                else:
                    arr = np.zeros(n, dtype=np.float64)
                sigs_per_fam[fi].append(arr)

            h_arr = (
                host_array(cd["high_price"]).astype(np.float64, copy=False)
                if "high_price" in cols else np.full(n, np.nan, dtype=np.float64)
            )
            l_arr = (
                host_array(cd["low_price"]).astype(np.float64, copy=False)
                if "low_price" in cols else np.full(n, np.nan, dtype=np.float64)
            )
            c_arr = (
                host_array(cd["close_price"]).astype(np.float64, copy=False)
                if "close_price" in cols else np.full(n, np.nan, dtype=np.float64)
            )
            ft_arr = (
                host_array(cd["close_price"].diff().abs().fillna(0.0))
                .astype(np.float64, copy=False)
                if "close_price" in cols else np.zeros(n, dtype=np.float64)
            )
            lds = _last_day_sell_price(cd, n)
            last_sells.append(float(lds) if lds is not None else np.nan)
            tradables.append(
                PositionTrack.tradable_mask(cd).astype(np.uint8, copy=False)
            )

            if VALUATION_RANK_COL in cols:
                vr = host_array(cd[VALUATION_RANK_COL]).astype(
                    np.float64, copy=False)
                sc = (2.0 * vr - 1.0) if high_is_cheap else (1.0 - 2.0 * vr)
                sc = np.clip(np.where(np.isnan(sc), 0.0, sc), -1.0, 1.0)
                if bool(np.any(~np.isnan(vr))):
                    has_val = True
                cheap_list.append(sc)
            else:
                cheap_list.append(np.zeros(n, dtype=np.float64))

            if RISK_RANK_COL in cols:
                rr = host_array(cd[RISK_RANK_COL]).astype(
                    np.float64, copy=False)
                sc = np.clip(
                    np.where(np.isnan(rr), 0.0, 2.0 * rr - 1.0), -1.0, 1.0)
                if bool(np.any(~np.isnan(rr))):
                    has_risk = True
                risk_list.append(sc)
            else:
                risk_list.append(np.zeros(n, dtype=np.float64))

            dates_list.append(py_date_array(host_array(cd["date"])))
            highs.append(h_arr)
            lows.append(l_arr)
            closes.append(c_arr)
            ft_deltas.append(ft_arr)
            active_codes.append(code)
            starts_list.append(offset)
            offset += n
            ends_list.append(offset)

        if not active_codes:
            return None

        sigs = np.ascontiguousarray(
            np.vstack([np.concatenate(parts) for parts in sigs_per_fam]),
            dtype=np.float64,
        )
        all_dates = np.concatenate(dates_list)
        axis_dates = sorted(set(all_dates.tolist()))
        date_to_idx = {d: idx for idx, d in enumerate(axis_dates)}
        date_axis_idx = np.fromiter(
            (date_to_idx[d] for d in all_dates),
            dtype=np.int64, count=len(all_dates),
        )

        return cls(
            segment=segment,
            families=families,
            codes=active_codes,
            code_starts=np.asarray(starts_list, dtype=np.int64),
            code_ends=np.asarray(ends_list, dtype=np.int64),
            sigs=sigs,
            high=np.ascontiguousarray(np.concatenate(highs), dtype=np.float64),
            low=np.ascontiguousarray(np.concatenate(lows), dtype=np.float64),
            close=np.ascontiguousarray(np.concatenate(closes), dtype=np.float64),
            ft_delta_abs=np.ascontiguousarray(
                np.concatenate(ft_deltas), dtype=np.float64),
            last_day_sell=np.asarray(last_sells, dtype=np.float64),
            tradable=np.ascontiguousarray(
                np.concatenate(tradables), dtype=np.uint8),
            cheapness=np.ascontiguousarray(
                np.concatenate(cheap_list), dtype=np.float64),
            risk=np.ascontiguousarray(
                np.concatenate(risk_list), dtype=np.float64),
            has_val=has_val,
            has_risk=has_risk,
            sources=sources,
            date_axis_idx=date_axis_idx,
            axis_dates=axis_dates,
            empty_codes=empty_codes,
        )

    # ------------------------------------------------------------------
    def grade_search(
        self,
        study: "KernelStudy",
        cfg: KernelParams,
        params: Dict[str, Any],
        capture_pooled: bool = False,
    ):
        """Evaluate one kernel candidate during IS coordinate search using
        the pre-aligned arrays + disk-cached ``@cached_njit`` kernels."""
        threshold = float(
            params.get("conf_threshold", SIGNAL_CONFIDENCE_THRESHOLD)
            or SIGNAL_CONFIDENCE_THRESHOLD
        )
        min_hp = int(params["min_holding_period"])
        band = float(params.get("slippage_band", SLIPPAGE_BAND) or SLIPPAGE_BAND)
        fee_rate = float(params.get("fee_rate", FEE_RATE) or FEE_RATE)
        ft = float(params.get("fault_tolerance", 0.0) or 0.0)
        skip_final_liq = 1 if params.get("skip_final_liquidation", False) else 0

        gate_map = cfg.gate_weights_of(self.families)
        gate_w = np.array(
            [float(gate_map[f]) for f in self.families], dtype=np.float64)
        lag_w = np.zeros((5, len(self.families)), dtype=np.float64)
        fam_idx = {f: i for i, f in enumerate(self.families)}
        for lag, weights in cfg.lag_weights_of(self.families).items():
            if 1 <= lag <= 5:
                for f, w in weights.items():
                    lag_w[lag - 1, fam_idx[f]] = float(w)

        sources = self.sources
        w_val = (
            float(cfg.valuation.weight)
            if (cfg.valuation.weight > 0.0 and self.has_val
                and sources is not None
                and sources.valuation_is(cfg, sources.sec_type))
            else 0.0
        )
        w_risk = (
            float(cfg.risk.weight)
            if (cfg.risk.weight > 0.0 and self.has_risk
                and sources is not None
                and sources.risk_is(cfg, sources.sec_type))
            else 0.0
        )
        w_pos = float(cfg.position.weight)

        # (1) Fused multi-code @cached_njit kernel blend
        blend_segment_njit(
            self.sigs,
            self.code_starts,
            self.code_ends,
            gate_w,
            lag_w,
            float(cfg.amplify),
            threshold,
            self.cheapness,
            self.risk,
            w_val,
            w_risk,
            w_pos,
            self.tradable,
            int(cfg.position.window),
            min_hp,
            self._buf_conf,
        )

        # (2) Exact per-code decision signature memo check
        engine_key = tuple((k, params.get(k)) for k in _ENGINE_KEYS)
        miss_keys: Dict[int, Tuple] = {}
        cached_returns: Dict[int, np.ndarray] = {}
        any_miss = False
        for c in range(self.n_codes):
            lo = int(self.code_starts[c])
            hi = int(self.code_ends[c])
            code = self.codes[c]
            sig_bytes = hashlib.blake2b(
                self._buf_conf[lo:hi].tobytes(), digest_size=16).digest()
            key = ("fast", self.segment, engine_key, code, sig_bytes)
            hit = study.memo.get(key)
            if hit is not None:
                self._buf_skip[c] = 1
                self._buf_pnl[c] = hit["pnl"]
                self._buf_capital[c] = hit["capital"]
                self._buf_n_dec[c] = hit["n_decisions"]
                self._buf_daily_pnl[lo:hi] = hit["daily_pnl"]
                cached_returns[c] = hit["returns"]
                study.memo_hits += 1
            else:
                self._buf_skip[c] = 0
                miss_keys[c] = key
                study.memo_misses += 1
                any_miss = True

        # (3) Fused @cached_njit backtest + daily total_pnl on cache misses
        if any_miss:
            backtest_segment_njit(
                self.high,
                self.low,
                self.close,
                self.ft_delta_abs,
                self._buf_conf,
                self.code_starts,
                self.code_ends,
                self.last_day_sell,
                self._buf_skip,
                min_hp,
                band,
                fee_rate,
                ft,
                skip_final_liq,
                self._buf_pnl,
                self._buf_capital,
                self._buf_n_dec,
                self._buf_returns,
                self._buf_n_ret,
                self._buf_daily_pnl,
            )
            for c, key in miss_keys.items():
                lo = int(self.code_starts[c])
                hi = int(self.code_ends[c])
                nr = int(self._buf_n_ret[c])
                rets = self._buf_returns[lo:lo + nr].copy()
                cached_returns[c] = rets
                # The entry keeps the code's daily total_pnl slice (the
                # pooled drawdown of a later identical decision column
                # reads it) — bounded by the study's memo cell budget, so
                # a large scope degrades to plain re-evaluation instead of
                # growing without limit (10 codes x 400 trials ≈ 43 MB).
                n_cells = hi - lo
                if study.memo_cells + n_cells <= study.MEMO_MAX_CELLS:
                    study.memo_cells += n_cells
                    study.memo[key] = {
                        "pnl": float(self._buf_pnl[c]),
                        "capital": float(self._buf_capital[c]),
                        "n_decisions": int(self._buf_n_dec[c]),
                        "returns": rets,
                        "daily_pnl": self._buf_daily_pnl[lo:hi].copy(),
                    }

        # (4) Single-pass pooled equity + max drawdown (zero Python dicts)
        max_dd, _peak, trough_idx, _n_days = pool_and_drawdown_njit(
            self._buf_daily_pnl,
            self.date_axis_idx,
            self.axis_len,
            self._buf_levels,
            self._buf_has_row,
        )

        # The cross-code totals are the BUILTIN sum() over the study's
        # codes in order — the same Neumaier-compensated summation
        # ``aggregate()`` performs (a naive running ``+=`` is one ulp
        # off it and flips a 4-dp rounding on rare trials). Empty codes
        # ride the list at their own position with 0.0, exactly as the
        # reference's per-code dicts do.
        all_returns: List[float] = []
        per_code_summary: Dict[str, dict] = {}
        pnl_by_code: Dict[str, float] = {}
        cap_by_code: Dict[str, float] = {}
        nd_by_code: Dict[str, int] = {}
        for c, code in enumerate(self.codes):
            pnl_c = float(self._buf_pnl[c])
            cap_c = float(self._buf_capital[c])
            pnl_by_code[code] = pnl_c
            cap_by_code[code] = cap_c
            nd_by_code[code] = int(self._buf_n_dec[c])
            rets = cached_returns[c]
            if rets.size:
                all_returns.extend(rets.tolist())
        study_codes = list(study.codes)
        total_pnl = sum(pnl_by_code.get(code, 0.0) for code in study_codes)
        total_capital = sum(cap_by_code.get(code, 0.0) for code in study_codes)
        total_decisions = sum(nd_by_code.get(code, 0) for code in study_codes)
        for code in study_codes:
            per_code_summary[code] = {
                "pnl": round(pnl_by_code.get(code, 0.0), 4),
                "capital": round(cap_by_code.get(code, 0.0), 4),
                "n_decisions": nd_by_code.get(code, 0),
            }

        bundle = CALMAR_LOSS.evaluate(LossEvaluation(
            returns=all_returns,
            max_dd_abs=float(max_dd),
            total_pnl=total_pnl,
            total_capital=total_capital,
            n_decisions=total_decisions,
        ))
        bundle.update({
            "pnl": round(total_pnl, 4),
            "capital": round(total_capital, 4),
            "dd_trough_date": (
                self.axis_dates[trough_idx] if trough_idx >= 0 else None
            ),
            "n_decisions": total_decisions,
            "per_code": per_code_summary,
            "risk_score": None,
        })
        if capture_pooled:
            active = np.flatnonzero(self._buf_has_row)
            dates = [self.axis_dates[int(t)] for t in active]
            levels = self._buf_levels[active].copy()
            return bundle, {"dates": dates, "levels": levels}
        return bundle


# ---------------------------------------------------------------------------
# The study context + the evaluation runner
# ---------------------------------------------------------------------------
class KernelStudy:
    """Immutable per-study context: backtester + fetch-once data + statics.

    ``dfs``     — the in-sample evaluation set (the search span); maps
                  code → DataFrame slice (fetched ONE time before the
                  study).
    ``oos_dfs`` — the out-of-sample set (the gate span).
    ``statics`` — the fixed execution assumptions (fee_rate,
                  slippage_band, buy_notional, fault_tolerance) merged
                  into every evaluation's params.
    """

    #: The fast search path's memo budget in float64 cells (one daily
    #: total_pnl value per frame row of a memoized (trial, code)): 50M
    #: cells ≈ 400 MB. Past it a new entry is simply not stored — the
    #: study keeps going, later duplicates re-evaluate (a millisecond
    #: each on the compiled kernels) instead of the memo growing without
    #: limit on a large scope.
    MEMO_MAX_CELLS: ClassVar[int] = 50_000_000

    def __init__(
        self,
        backtester: SegmentBacktester,
        sec_type: str,
        codes: List[str],
        dfs: Dict[str, pd.DataFrame],
        oos_dfs: Dict[str, pd.DataFrame],
        statics: Dict[str, Any],
    ):
        self.backtester = backtester
        self.sec_type = sec_type
        self.codes = list(codes)
        self.dfs = dfs
        self.oos_dfs = oos_dfs
        self.statics = dict(statics)
        #: The search evaluations' memo (2026-12-14): decision column →
        #: per-code result. Two candidates whose blend writes the SAME
        #: ``signal_confidence`` column for a code produce the SAME
        #: engine path, so the second one reuses the first's result
        #: instead of re-running the engine + daily rows — exact, not an
        #: approximation (the engine reads nothing else). Counted for
        #: the run report.
        self.memo: Dict[Tuple, Dict[str, Any]] = {}
        self.memo_hits = 0
        self.memo_misses = 0
        #: Cells stored by the fast path's memo entries (see
        #: :attr:`MEMO_MAX_CELLS`).
        self.memo_cells = 0
        #: Lazily-built pre-aligned segment array caches (keyed by
        #: segment name; ``None`` sentinel = not applicable / stub).
        self._array_caches: Dict[str, Optional[SegmentArrayCache]] = {}

    def get_array_cache(
        self, segment: str, params: Dict[str, Any],
    ) -> Optional[SegmentArrayCache]:
        """Return (building once) the pre-aligned :class:`SegmentArrayCache`
        for ``segment``, or ``None`` for stub/binary backtesters."""
        if segment not in self._array_caches:
            self._array_caches[segment] = SegmentArrayCache.build(
                self, segment, params)
        return self._array_caches[segment]

    def eval_params(self, cfg: KernelParams) -> Dict[str, Any]:
        """The params one kernel candidate is graded at: the kernel +
        the FIXED execution params (conf_threshold / min_holding_period
        at the production defaults, never searched)."""
        from strategy.factors_and_algos._algo.tuning import (
            SIGNAL_CONFIDENCE_THRESHOLD,
        )
        from strategy.singleton_trading import STRATEGY_PARAMS

        params: Dict[str, Any] = dict(self.statics)
        params["kernel"] = cfg.model_dump()
        params["conf_threshold"] = SIGNAL_CONFIDENCE_THRESHOLD
        params["min_holding_period"] = STRATEGY_PARAMS["min_holding_period"]
        # Optimization-only execution setting: force the final
        # liquidation so every evaluation's PnL includes the mark-out of
        # the open position.
        params["skip_final_liquidation"] = False
        return params


def _decision_signature(blended: pd.DataFrame) -> bytes:
    """The blended frame's DECISION signature: the exact bytes of its
    ``signal_confidence`` column. The engine + the dust tuning read
    nothing else off the signal layer (``signal_value`` is its
    absolute value), so equal signatures mean equal backtests."""
    conf = np.ascontiguousarray(
        host_array(blended["signal_confidence"]), dtype=np.float64)
    return hashlib.blake2b(conf.tobytes(), digest_size=16).digest()


def run_evaluation(
    study: KernelStudy, cfg: KernelParams, segment: str = "is",
    frames: Optional[Dict[str, pd.DataFrame]] = None,
    *, search: bool = False,
) -> Dict[str, dict]:
    """Run one kernel candidate across all codes on an evaluation set.

    ``segment`` names the backtester segment to prepare ("is" / "oos" /
    "full" — which per-algo frame map the collector blends from);
    ``frames`` overrides the per-code unified frames (default: the
    segment's own set). Returns per-code ``{"decisions", "daily_rows",
    "pnl", "capital"}``. Decisions are sorted + numbered (the
    daily-rows helper expects it); ``pnl`` = Σ SELL realized_pnl;
    ``capital`` = peak capital deployed.

    ``search=True`` (the coordinate sweep's in-sample evaluations)
    drops what a search never reads — the per-decision reason text — and
    consults the study's evaluation memo: a candidate whose blend
    reproduces a ``signal_confidence`` column already evaluated for that
    code (same segment, same engine params) reuses that result. Every
    number the loss reads is identical to an unmemoized run."""
    study.backtester.prepare(segment)
    if frames is None:
        frames = study.dfs if segment == "is" else study.oos_dfs
    params = study.eval_params(cfg)
    engine_key = (tuple((k, params.get(k)) for k in _ENGINE_KEYS)
                  if search else None)
    per_code: Dict[str, dict] = {}
    for code in study.codes:
        df = frames.get(code)
        if df is None or df.empty:
            per_code[code] = {"decisions": [], "daily_rows": [],
                              "pnl": 0.0, "capital": 0.0}
            continue

        blended = study.backtester.apply_signals(df, params)
        key = None
        if search:
            key = (segment, engine_key, code, _decision_signature(blended))
            hit = study.memo.get(key)
            if hit is not None:
                per_code[code] = hit
                study.memo_hits += 1
                continue
            study.memo_misses += 1

        decisions = study.backtester.backtest_signals(
            blended, params, study.sec_type, [code], search=search)
        decisions.sort(key=lambda d: d["exec_date"])
        for i, d in enumerate(decisions, start=1):
            d["decision_no"] = i

        if not decisions:
            per_code[code] = {"decisions": [], "daily_rows": [],
                              "pnl": 0.0, "capital": 0.0}
            if key is not None:
                study.memo[key] = per_code[code]
            continue

        first_buy = next(
            (d for d in decisions if d["side"] == "BUY"), None,
        )
        anchor = float(first_buy["fill_price"]) if first_buy else None
        daily_rows: List[dict] = []
        if anchor is not None:
            daily_rows = study.backtester.compute_daily_rows(
                df, decisions, anchor,
            )

        per_code[code] = {
            "decisions": decisions,
            "daily_rows": daily_rows,
            "pnl": sum(float(d.get("realized_pnl") or 0.0)
                       for d in decisions if d["side"] == "SELL"),
            "capital": compute_total_buy_cost(decisions),
        }
        if key is not None:
            study.memo[key] = per_code[code]
    return per_code


def aggregate(per_code: Dict[str, dict]) -> dict:
    """Pool per-code backtest outputs into the loss's evaluation input."""
    returns: List[float] = []
    max_dd_abs = 0.0
    for res in per_code.values():
        returns.extend(trade_returns(res["decisions"]))
    dd = equity_max_drawdown(
        [res["daily_rows"] for res in per_code.values()],
    )
    max_dd_abs = float(dd.get("max_dd") or 0.0)
    return {
        "returns": returns,
        "dd": dd,
        "total_pnl": sum(res["pnl"] for res in per_code.values()),
        "total_capital": sum(res["capital"] for res in per_code.values()),
        "n_decisions": sum(len(res["decisions"]) for res in per_code.values()),
    }


def grade(
    study: KernelStudy, cfg: KernelParams, segment: str = "is",
    frames: Optional[Dict[str, pd.DataFrame]] = None,
    capture_pooled: bool = False,
    *, search: bool = False,
):
    """Grade one kernel candidate on a segment: the Calmar loss bundle +
    the PnL context (the bundle the trial ledger stores). The OOS grade
    carries the official risk score (the gate's tiebreak); the
    full-series report passes ``frames`` = the full per-code set with
    ``segment="full"``.

    ``search=True`` marks a coordinate-sweep (in-sample) evaluation:
    no official risk score (the search commits on the loss alone — the
    score was 18% of an evaluation) and the evaluation memo is consulted
    (see :func:`run_evaluation`).

    ``capture_pooled=True`` additionally returns the pooled cumulative
    level path (``{"dates": [...], "levels": ndarray}``, the
    bootstrap's input — plain host numpy, never persisted) — the
    return becomes ``(bundle, pooled)``. Default callers get the bare
    bundle exactly as before, so nothing the ledger serializes changes
    shape.
    """
    if search and frames is None:
        params = study.eval_params(cfg)
        kernel = coerce_kernel(params.get("kernel"))
        if kernel.enabled:
            array_cache = study.get_array_cache(segment, params)
            if array_cache is not None:
                return array_cache.grade_search(
                    study, kernel, params, capture_pooled=capture_pooled)

    per_code = run_evaluation(study, cfg, segment, frames, search=search)
    agg = aggregate(per_code)
    bundle = CALMAR_LOSS.evaluate(LossEvaluation(
        returns=list(agg["returns"]),
        max_dd_abs=float(agg["dd"].get("max_dd") or 0.0),
        total_pnl=float(agg["total_pnl"]),
        total_capital=float(agg["total_capital"]),
        n_decisions=int(agg["n_decisions"]),
    ))
    bundle.update({
        "pnl": round(agg["total_pnl"], 4),
        "capital": round(agg["total_capital"], 4),
        "dd_trough_date": agg["dd"].get("trough_date"),
        "n_decisions": agg["n_decisions"],
        "per_code": {
            c: {"pnl": round(r["pnl"], 4),
                "capital": round(r["capital"], 4),
                "n_decisions": len(r["decisions"])}
            for c, r in per_code.items()
        },
    })
    risk_frames = frames if frames is not None else (
        study.dfs if segment == "is" else study.oos_dfs)
    if (not search and not bundle.get("no_trades")
            and not bundle.get("violation")):
        bundle["risk_score"] = official_risk_score(per_code, risk_frames)
    else:
        bundle["risk_score"] = None
    if capture_pooled:
        dates, levels = pooled_levels(
            [res["daily_rows"] for res in per_code.values()])
        return bundle, {"dates": dates, "levels": levels}
    return bundle


# ---------------------------------------------------------------------------
# The official risk score (the former risk_score.py, carried over)
# ---------------------------------------------------------------------------
def _close_price_records(df: pd.DataFrame) -> list:
    """``[{"date", "close_price"}, ...]`` records for compute_risk_seq."""
    dates = host_array(df["date"])
    closes = host_array(df["close_price"])
    out = []
    for d, c in zip(dates, closes):
        day = d.item() if hasattr(d, "item") else d
        out.append({"date": day, "close_price": float(c)})
    return out


def official_risk_score(
    per_code: Dict[str, dict],
    dfs: Dict[str, pd.DataFrame],
) -> Optional[float]:
    """Mean official ``risk_score`` across codes (lower is better).

    The repo's own risk pipeline (``strategy._risks.compute
    .compute_risk_seq``) run in-memory per code: the 2026-11 study
    measured the official score separating good combs from naive 8-12x
    while Calmar alone barely separates them, so it rides the OOS grade
    as the gate's tiebreak.
    """
    scores = []
    for code, res in per_code.items():
        decisions = res.get("decisions") or []
        if not decisions:
            continue
        df = dfs.get(code)
        if df is None or df.empty:
            continue
        row = compute_risk_seq(
            seq_id=0,
            code=code,
            decisions=decisions,
            close_prices=_close_price_records(df),
            daily_rows=res.get("daily_rows") or [],
            total_buy_cost=res.get("capital") or 0.0,
        )
        if row is not None:
            scores.append(float(row["risk_score"]))
    if not scores:
        return None
    return round(sum(scores) / len(scores), 4)


__all__ = [
    "KernelStudy",
    "SegmentArrayCache",
    "SegmentBacktester",
    "aggregate",
    "grade",
    "official_risk_score",
    "run_evaluation",
    "split_is_oos",
    "split_mixed_segments",
]
