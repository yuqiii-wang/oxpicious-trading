"""The kernel trainer's in-memory evaluation seam.

One surface for every candidate grade: the ``AlgoSignalCollector``
(mixed mode) with its per-algo frames (``collector._mixed_dfs``) swapped
to the segment being evaluated — the same pattern the former Optuna
trainer's ``CollectorBacktester`` used, so training / test / full-series
backtests run on segment-standalone data (the per-code positional split
``split_train_test`` applies to the unified frames too).

Every evaluation runs purely in-memory against fetch-once data (no
strategy_identity / trade_decision rows are written) and forces
``skip_final_liquidation=False`` so PnL includes the mark-out of the
open position — clean and comparable across candidates.
"""
from __future__ import annotations

import hashlib
from typing import Any, ClassVar, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from _common.df_utils import host_array, py_date_array, safe_columns

from analysis.analysis_signals.compounding.config import MIN_FAMILIES

from strategy._risks.compute import compute_risk_seq
from strategy._trading.constants import FEE_RATE, SLIPPAGE_BAND
from strategy._trading.engine import (
    _last_day_sell_price,
    compute_total_buy_cost,
)
from strategy.factors_and_algos._algo.tuning import SIGNAL_CONFIDENCE_THRESHOLD
from strategy.factors_and_algos.algo_signal_collector import FamilySignalCache
from strategy.factors_and_algos._kernel.config import KernelParams, coerce_kernel
from strategy.factors_and_algos._kernel.continuous import dim_score
from strategy.factors_and_algos._kernel.data_definitions import (
    HISTORY_DESCRIPTORS,
    HISTORY_LAGS,
    POTENTIAL_SIDES,
    TODAY_ONLY_FAMILIES,
)
from strategy.factors_and_algos._kernel.gate_dims import (
    ADMITTED_RULE_SUB_TYPES,
    cofire_dim_values,
    is_detection_family,
    is_gate_family,
    rule_dim_of_column,
)
from strategy.factors_and_algos._kernel.sources import (
    dim_of,
    score_dims_for,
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
    annualized_faces,
    excess_faces,
    equity_max_drawdown,
    trade_returns,
)

#: The history descriptors' registry positions — the packed tensor's
#: descriptor axis.
_descriptor_index: Dict[str, int] = {
    spec.name: spec.index for spec in HISTORY_DESCRIPTORS}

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
# Segments — the positional training/test split (the former _split_is_oos rule)
# ---------------------------------------------------------------------------
def split_train_test(dfs: dict, test_frac: float):
    """Split each code's series into TRAINING (the search span) / TEST
    (the gate span) rows.

    Codes too short to split meaningfully (< 60 rows on either side)
    run BOTH segments on the full series (with a warning). Slices are
    materialized as COPIES: the collector's blend writes signal/kernel
    columns IN PLACE on the passed frame, and shared views would let
    overlapping segments bleed state into each other (the 2026-11-19
    contamination probe).
    """
    if test_frac <= 0.0:
        return dfs, dfs
    train_dfs, test_dfs = {}, {}
    for code, df in dfs.items():
        n = len(df)
        cut = int(round(n * (1.0 - test_frac)))
        if cut < 60 or (n - cut) < 60:
            print(f"  warning: {code} too short to split ({n} rows) — "
                  f"both segments use the full series")
            train_dfs[code] = df
            test_dfs[code] = df
            continue
        train_dfs[code] = df.iloc[:cut].copy()
        test_dfs[code] = df.iloc[cut:].copy()
    return train_dfs, test_dfs


def split_mixed_segments(
    collector, test_frac: float,
) -> Dict[str, Dict[str, pd.DataFrame]]:
    """Positional training/test split of the collector's per-algo frames.

    Mirrors ``split_train_test``'s per-code positional rule applied to
    every algo's OWN frame (each family has its own date set; the unified
    frame is the union). Returns ``{"train": {algo: df}, "test": {algo: df},
    "full": {algo: df}}`` — the study's segments swap through
    :class:`SegmentBacktester.prepare`. Codes too short to split keep
    the FULL frame in both segments.

    Vectorized whole-frame GPU path (``groupby.cumcount`` + ``transform``):
    replaces the former per-code Python slice + ``pd.concat`` loop that
    emitted ~30 ``[cudf fallback]`` lines per training run.
    """
    segments: dict = {"train": {}, "test": {}, "full": {}}
    for algo_name, frame in collector._mixed_dfs.items():
        segments["full"][algo_name] = frame
        if frame.empty or test_frac <= 0.0:
            segments["train"][algo_name] = frame
            segments["test"][algo_name] = frame
            continue
        pos = frame.groupby("code", sort=False).cumcount()
        sizes = frame.groupby("code", sort=False)["code"].transform("size")
        cuts = (sizes * (1.0 - test_frac)).round().astype("int64")
        too_short = (cuts < 60) | ((sizes - cuts) < 60)
        segments["train"][algo_name] = (
            frame.loc[too_short | (pos < cuts)].reset_index(drop=True)
        )
        segments["test"][algo_name] = (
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
class KernelWeightArrays:
    """One kernel candidate's blend inputs over a :class:`SegmentArrayCache`
    (:meth:`SegmentArrayCache.kernel_weights`): the gate / day-reading
    weight vectors over ``cache.gate_dims``, the history descriptor
    tensor ``(L, K, 2)``, the amplification, the position dim's weight and
    window, and the continuous dims twice — the LIVE-dim view of the score
    bank with its signed weights (what the segment blend reads) and every
    dim's signed weight over the whole bank (what the batched blend
    reads; an inert dim carries 0 and is skipped)."""

    __slots__ = ("gate_w", "pot_w", "hist_w", "amplify", "w_pos",
                 "position_window", "dim_scores", "dim_w", "dim_w_all")

    def __init__(self, gate_w: np.ndarray, pot_w: np.ndarray,
                 hist_w: np.ndarray, amplify: float, w_pos: float,
                 position_window: int, dim_scores: np.ndarray,
                 dim_w: np.ndarray, dim_w_all: np.ndarray) -> None:
        self.gate_w = gate_w
        self.pot_w = pot_w
        self.hist_w = hist_w
        self.amplify = amplify
        self.w_pos = w_pos
        self.position_window = position_window
        self.dim_scores = dim_scores
        self.dim_w = dim_w
        self.dim_w_all = dim_w_all



class SegmentArrayCache:
    """Pre-aligned contiguous host arrays for one training segment.

    Built ONCE per segment (``"train"`` / ``"test"`` / ``"full"``):
      1. Runs each family's ``algo.apply_signals`` ONCE via the collector
         (on GPU under ``cudf.pandas``).
      2. Merges all family ``sig_<family>`` columns onto each code's
         unified OHLC frame ONCE (eliminating 15×N_codes DataFrame merges
         per trial).
      3. Packs OHLC, ``ft_delta_abs``, ``last_day_sell``, ``tradable``,
         the continuous dims' score rows (``dim_scores``) and pre-indexed
         ``date_axis_idx`` into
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
        dim_scores: np.ndarray,
        dims: List[str],
        date_axis_idx: np.ndarray,
        axis_dates: List[Any],
        empty_codes: List[str],
        gate_dims: Optional[List[str]] = None,
        no_action_masks: Optional[Dict[str, np.ndarray]] = None,
    ) -> None:
        self.segment = segment
        self.families = list(families)
        #: The GATE DIM keys the ``sigs`` rows pack — the selection's
        #: FAMILY dims (a rules-only family carries none: custom joins
        #: through its rule dims), then the extras (the custom rules, the
        #: co-fire dims) sorted by key (the canonical order a gate map's
        #: dim keys resolve in). A candidate's gate weights index THIS
        #: list; a dim the kernel's map does not name rides weight 0 (the
        #: twin skips it, the reference never resolves it — the same
        #: accumulation).
        self.gate_dims = list(gate_dims) if gate_dims is not None \
            else list(families)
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
        #: ``(K, N)`` — one score row per curve dim the frames carry a
        #: reading for (registry order), and ``dims`` their names.
        self.dim_scores = dim_scores
        self.dims = list(dims)
        #: Live-dim row views of ``dim_scores`` by the rows' index tuple
        #: (a fancy-indexed slice is a C-contiguous copy — cut once per
        #: distinct live set, not once per evaluation).
        self._dim_views: Dict[Tuple[int, ...], np.ndarray] = {}
        self.date_axis_idx = date_axis_idx
        self.axis_dates = axis_dates
        self.axis_len = len(axis_dates)
        self.n_rows = int(high.shape[0])
        self.n_codes = len(codes)
        #: The no-action ADMITTED marks' raw day-side flag arrays packed
        #: in the same row order as :attr:`sigs` (``na_<sub>_<side>`` ->
        #: ``(N,)`` 0/1) — the admission clone's suppression factors
        #: read them (absent on frames the custom algo did not fetch:
        #: no marks, every admission vector grades identically).
        self.no_action_masks: Dict[str, np.ndarray] = dict(
            no_action_masks or {})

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

        frames = study.dfs if segment == "train" else study.test_dfs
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
                data = {
                    "code": host_array(res["code"]),
                    "date": host_array(res["date"]),
                    col: host_array(res["signal_confidence"]),
                }
                # The algo's own gate DIM columns (the custom rules'
                # ``sig_custom_<sub_type>``) ride the same sig frame —
                # and the custom tier's raw ADMITTED-mark flags
                # (``na_<sub>_<side>``; never the derived ``na_scale_*``
                # factors) so the pack can carry the admission masks.
                for dim_col in getattr(algo, "SIGNAL_DIM_OUTPUTS", ()):
                    if dim_col in safe_columns(res):
                        data[dim_col] = host_array(res[dim_col])
                for mark_col in safe_columns(res):
                    if mark_col.startswith("na_") \
                            and not mark_col.startswith("na_scale"):
                        data[mark_col] = host_array(res[mark_col])
                return pd.DataFrame._fsproxy_slow(data)

            sig = (cache.get(algo_name, overrides, _compute)
                   if cache is not None else _compute())
            sig_frames.append(sig)
            families.append(algo_name)

        if not families:
            return None

        # Every curve dim of the study's scope, in registry order: a
        # dim's score rows pack when its rank column is on the frames
        # (the trainer's ONE fetch carries them all), scored by the same
        # helper the reference blend uses; a dim no frame carries a
        # reading for gets no row at all (every candidate would tie its
        # seed).
        score_dims = score_dims_for(study.sec_type)
        dim_parts: Dict[str, List[np.ndarray]] = {
            spec.name: [] for spec in score_dims}
        dim_has: Dict[str, bool] = {spec.name: False for spec in score_dims}

        # Merge sig_frames onto each code's unified frame ONCE, then
        # unwrap every column once into contiguous host arrays.
        active_codes: List[str] = []
        empty_codes: List[str] = []
        starts_list: List[int] = []
        ends_list: List[int] = []
        sigs_per_fam: List[List[np.ndarray]] = [[] for _ in families]
        # The algos' own gate DIM columns (the custom rules'
        # ``sig_custom_<sub_type>``), in their frame order — packed as
        # rows beside the families'.
        rule_cols: List[str] = []
        seen_rule_cols: set = set()
        for name, sig in zip(families, sig_frames):
            algo = collector._algos[name]
            for col in getattr(algo, "SIGNAL_DIM_OUTPUTS", ()):
                if col in safe_columns(sig) and col not in seen_rule_cols:
                    seen_rule_cols.add(col)
                    rule_cols.append(col)
        rule_sigs: List[List[np.ndarray]] = [[] for _ in rule_cols]
        # The custom tier's raw admitted-mark flags on the sig frames —
        # packed per code beside the rule rows (the admission clone's
        # masks; the derived ``na_scale_*`` factors are NOT packed).
        mask_cols: List[str] = sorted({
            col
            for sig in sig_frames
            for col in safe_columns(sig)
            if col.startswith("na_") and not col.startswith("na_scale")
        })
        mask_parts: Dict[str, List[np.ndarray]] = {
            col: [] for col in mask_cols}
        highs: List[np.ndarray] = []
        lows: List[np.ndarray] = []
        closes: List[np.ndarray] = []
        ft_deltas: List[np.ndarray] = []
        last_sells: List[float] = []
        tradables: List[np.ndarray] = []
        dates_list: List[np.ndarray] = []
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
            for ri, col in enumerate(rule_cols):
                if col in cols:
                    arr = host_array(cd[col]).astype(np.float64, copy=False)
                    arr = np.where(np.isnan(arr), 0.0, arr)
                else:
                    arr = np.zeros(n, dtype=np.float64)
                rule_sigs[ri].append(arr)
            for col in mask_cols:
                if col in cols:
                    arr = host_array(cd[col]).astype(np.float64, copy=False)
                    arr = np.where(np.isnan(arr), 0.0, arr)
                else:
                    arr = np.zeros(n, dtype=np.float64)
                mask_parts[col].append(arr)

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

            for spec in score_dims:
                parts = dim_parts[spec.name]
                if spec.rank_col in cols:
                    rank = host_array(cd[spec.rank_col]).astype(
                        np.float64, copy=False)
                    if not dim_has[spec.name] and bool(
                            np.any(~np.isnan(rank))):
                        dim_has[spec.name] = True
                    parts.append(dim_score(spec, rank))
                else:
                    parts.append(np.zeros(n, dtype=np.float64))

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

        # The GATE DIM rows beside the families' (``_kernel.gate_dims``):
        # the algos' own dim columns (the custom rules' per-side dims,
        # the key read through the SHARED grammar ``rule_dim_of_column``
        # — the same constructor ``available_gate_dims`` builds its
        # vocabulary from, so the two orders cannot drift), then the
        # COMPOUNDING dims — each accumulated family's co-fire signal
        # derived over the whole packed span (the same whole-frame rule
        # the collector's blend applies: the family's signal where
        # MIN_FAMILIES partners fire the same side, else 0 — the custom
        # family's NETTED signal stays a partner, counted before its row
        # leaves the pack). The extras pack SORTED BY KEY — the canonical
        # order a gate map's dim keys resolve in (the compiled twin
        # iterates the packed rows in order, the reference the sorted
        # dims — the two must match). A RULE_DIM_FAMILIES member (custom
        # since "remove custom (netted)", 2026-12-15) carries no gate
        # row: it joins the gate only through its rule dims.
        fam_rows = [np.concatenate(parts) for parts in sigs_per_fam]
        # name + row in LOCKSTEP — a column whose key does not parse
        # (never expected: SIGNAL_DIM_OUTPUTS carries only resolvable
        # dim columns) drops its row too, never shifts the pairing.
        named_rule_rows = [
            (rule_dim_of_column(col), ri)
            for ri, col in enumerate(rule_cols)
        ]
        rule_names = [d.key for d, _ri in named_rule_rows if d is not None]
        rule_rows = [
            np.concatenate(rule_sigs[ri])
            for d, ri in named_rule_rows if d is not None
        ]
        comp_names: List[str] = []
        comp_rows: List[np.ndarray] = []
        partners = [i for i, f in enumerate(families)
                    if is_detection_family(f)]
        bearers = [i for i in partners
                   if families[i] not in TODAY_ONLY_FAMILIES]
        if len(partners) >= 2 and bearers:
            comp = cofire_dim_values(
                np.vstack([fam_rows[i] for i in partners]),
                np.vstack([fam_rows[i] for i in bearers]),
                MIN_FAMILIES,
            )
            comp_names = [f"compounding:{families[i]}" for i in bearers]
            comp_rows = [comp[k] for k in range(comp.shape[0])]
        extras = sorted(
            zip(rule_names + comp_names, rule_rows + comp_rows),
            key=lambda kv: kv[0])
        gate_fam_idx = [i for i, f in enumerate(families)
                        if is_gate_family(f)]
        gate_dims = [families[i] for i in gate_fam_idx] + [
            key for key, _arr in extras]

        sigs = np.ascontiguousarray(
            np.vstack([fam_rows[i] for i in gate_fam_idx]
                      + [arr for _key, arr in extras]),
            dtype=np.float64,
        )
        all_dates = np.concatenate(dates_list)
        axis_dates = sorted(set(all_dates.tolist()))
        date_to_idx = {d: idx for idx, d in enumerate(axis_dates)}
        date_axis_idx = np.fromiter(
            (date_to_idx[d] for d in all_dates),
            dtype=np.int64, count=len(all_dates),
        )
        dims = [name for name, has in dim_has.items() if has]
        dim_scores = (
            np.ascontiguousarray(
                np.vstack([np.concatenate(dim_parts[name]) for name in dims]),
                dtype=np.float64)
            if dims
            else np.zeros((0, offset), dtype=np.float64))

        return cls(
            segment=segment,
            families=families,
            gate_dims=gate_dims,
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
            dim_scores=dim_scores,
            dims=dims,
            date_axis_idx=date_axis_idx,
            axis_dates=axis_dates,
            empty_codes=empty_codes,
            no_action_masks={
                col: np.ascontiguousarray(np.concatenate(parts),
                                          dtype=np.float64)
                for col, parts in mask_parts.items() if parts
            },
        )

    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    def admission_clone(
        self, rules: Dict[str, float],
    ) -> "SegmentArrayCache":
        """A shallow clone whose PER-SIDE CUSTOM RULE rows carry one
        admission vector's suppression — the pack-level twin of
        ``_custom/algo._suppress``'s weighted arithmetic, so a
        no-action weight vector grades without a pack rebuild: on a
        (rule, side) row, the pooled day-side weight W = the strongest
        enabled marking rule's weight there (the raw
        ``na_<sub>_<side>`` masks ride :attr:`no_action_masks`), and
        the row scales by ``1 - min(W, 1)`` — weight 0 = out of the
        pool (no scaling), >= 1 = the full drop. Everything else (the
        OHLC, the other dims, the buffers) shares the base cache — the
        grades are read-only on it, and the memo keys on the blended
        confidence's digest, so two vectors that blend identically
        share their engine result exactly (the memo's contract).

        No masks on these frames (no custom fetch) -> the base itself:
        every vector grades identically."""
        if not self.no_action_masks:
            return self
        import copy as _copy
        clone = _copy.copy(self)
        new_sigs = self.sigs.copy()
        for row, key in enumerate(self.gate_dims):
            if not key.startswith("custom:"):
                continue
            parts = key.split(":")
            if len(parts) != 3 or parts[2] not in ("buy", "sell"):
                continue
            mask = self.no_action_masks.get(f"na_{parts[1]}_{parts[2]}")
            if mask is None:
                continue
            w_row = np.zeros(self.n_rows, dtype=np.float64)
            for sub_key, weight in rules.items():
                if not weight:
                    continue
                m = self.no_action_masks.get(f"na_{sub_key}_{parts[2]}")
                if m is None:
                    continue
                np.maximum(w_row, m * float(weight), out=w_row)
            scale = 1.0 - np.minimum(w_row, 1.0)
            new_sigs[row] = self.sigs[row] * scale
        clone.sigs = new_sigs
        return clone

    def kernel_weights(self, cfg: KernelParams) -> "KernelWeightArrays":
        """The arrays the compiled blend reads for one kernel candidate —
        the exact per-dim weights :meth:`grade_search` always built: the
        gate's per-DIM weights (the map over ``self.gate_dims``), the day
        readings' weights (the gate's less the today-only families and
        every dim key — a custom-rule / co-fire fire is a day-0 trigger,
        so the twin skips them and the reference's readings iterate the
        bare families), the history DESCRIPTOR TENSOR (row k = lag k+1,
        the descriptor axis in registry order, column 0 the cell's
        BUY-reading weight, column 1 its SELL weight), and the continuous
        dims — one row per LIVE curve dim the cache carries (registry
        order) with its SIGNED weight (direction × weight, the exact
        chain the reference bank's tilt applies; a live dim the frames
        carry no reading for adds no row — it scores 0 in the reference)
        plus the position dim's weight for the book walk."""
        gate_map, _dim_keys = cfg.gate_dim_weights_of(self.families)
        family_set = set(self.families)
        gate_w = np.array(
            [float(gate_map.get(d, 0.0)) for d in self.gate_dims],
            dtype=np.float64)
        pot_w = np.array(
            [0.0
             if (d not in family_set or d in TODAY_ONLY_FAMILIES)
             else float(gate_map.get(d, 0.0))
             for d in self.gate_dims],
            dtype=np.float64,
        )
        hist_w = np.zeros(
            (len(HISTORY_LAGS), len(HISTORY_DESCRIPTORS), len(POTENTIAL_SIDES)),
            dtype=np.float64)
        for lag, desc, w_buy, w_sell in cfg.history_cells():
            if 1 <= lag <= max(HISTORY_LAGS):
                k = _descriptor_index[desc]
                hist_w[lag - 1, k, 0] = float(w_buy)
                hist_w[lag - 1, k, 1] = float(w_sell)
        live = cfg.live_dim_weights()
        row_of = {name: k for k, name in enumerate(self.dims)}
        rows: List[int] = []
        signed: List[float] = []
        for name in self.dims:
            weight = live.get(name, 0.0)
            if weight > 0.0:
                rows.append(row_of[name])
                signed.append(dim_of(name).direction * weight)
        dim_w = np.asarray(signed, dtype=np.float64)
        rows_key = tuple(rows)
        dim_scores = self._dim_views.get(rows_key)
        if dim_scores is None:
            dim_scores = self.dim_scores[list(rows_key)]
            self._dim_views[rows_key] = dim_scores
        # The whole-bank form the batched blend reads: every dim's
        # signed weight (an inert dim 0 — skipped, the same terms in the
        # same order the live view accumulates) over the full bank.
        dim_w_all = np.asarray(
            [dim_of(name).direction * live.get(name, 0.0) for name in self.dims],
            dtype=np.float64)
        return KernelWeightArrays(
            gate_w=gate_w, pot_w=pot_w, hist_w=hist_w,
            amplify=float(cfg.amplify), w_pos=float(live.get("position", 0.0)),
            position_window=int(cfg.position_window),
            dim_scores=dim_scores, dim_w=dim_w, dim_w_all=dim_w_all)

    def bundle_from_buffers(
        self,
        study: "KernelStudy",
        cached_returns: Dict[int, np.ndarray],
        max_dd: float,
        trough_idx: int,
        n_days: int,
        capture_pooled: bool,
        market_pnl_by_code: Optional[Dict[str, float]] = None,
    ):
        """Pool the per-code results sitting in ``self._buf_pnl`` /
        ``_buf_capital`` / ``_buf_n_dec`` into the loss bundle — the
        shared tail of every fast-path grade (the segment grade and the
        walk-forward's fold grades, so a fold's bundle is built by the
        code the segment grade always used).

        The cross-code totals are the BUILTIN sum() over the study's
        codes in order — the same Neumaier-compensated summation
        ``aggregate()`` performs (a naive running ``+=`` is one ulp off
        it and flips a 4-dp rounding on rare trials). Empty codes ride
        the list at their own position with 0.0, exactly as the
        reference's per-code dicts do.

        ``market_pnl_by_code`` (the walk-forward's fold grades pass it;
        the split's own grades never do) switches the loss to the ALPHA
        objective: the graded ``total_pnl`` becomes the strategy's less
        the market chords' over the same span (the extra profit from
        trading the fluctuation), with the raw faces and the
        alpha / beta faces kept beside it. The constraint still reads
        the strategy's real drawdown and ``n_trades`` its own trade
        count — the no-trade refusal is unchanged."""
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
            row = {
                "pnl": round(pnl_by_code.get(code, 0.0), 4),
                "capital": round(cap_by_code.get(code, 0.0), 4),
                "n_decisions": nd_by_code.get(code, 0),
            }
            if market_pnl_by_code is not None:
                row["alpha_pnl"] = round(
                    pnl_by_code.get(code, 0.0)
                    - float(market_pnl_by_code.get(code, 0.0)), 4)
            per_code_summary[code] = row

        alpha_pnl = total_pnl
        beta_pnl = 0.0
        if market_pnl_by_code is not None:
            beta_pnl = sum(float(market_pnl_by_code.get(code, 0.0))
                           for code in study_codes)
            alpha_pnl = total_pnl - beta_pnl
        bundle = CALMAR_LOSS.evaluate(LossEvaluation(
            returns=all_returns,
            max_dd_abs=float(max_dd),
            total_pnl=alpha_pnl,
            total_capital=total_capital,
            n_decisions=total_decisions,
        ))
        bundle.update({
            "pnl": round(total_pnl, 4),
            # the raw face (the loss above evaluated the alpha pnl)
            "total_return": (round(total_pnl / total_capital, 6)
                             if total_capital > 0.0 else 0.0),
            "capital": round(total_capital, 4),
            "dd_trough_date": (
                self.axis_dates[trough_idx] if trough_idx >= 0 else None
            ),
            "n_decisions": total_decisions,
            "per_code": per_code_summary,
            "risk_score": None,
            # The report-only annualized faces (loss.annualized_faces) —
            # the page's metric and the return on peak capital.
            **annualized_faces(total_pnl, total_capital, n_days),
        })
        if market_pnl_by_code is not None:
            bundle.update(**excess_faces(alpha_pnl, beta_pnl,
                                         total_capital, n_days))
        if capture_pooled:
            active = np.flatnonzero(self._buf_has_row)
            dates = [self.axis_dates[int(t)] for t in active]
            levels = self._buf_levels[active].copy()
            return bundle, {"dates": dates, "levels": levels}
        return bundle

    def grade_search(
        self,
        study: "KernelStudy",
        cfg: KernelParams,
        params: Dict[str, Any],
        capture_pooled: bool = False,
    ):
        """Evaluate one kernel candidate during the training coordinate
        search using the pre-aligned arrays + disk-cached ``@cached_njit``
        kernels."""
        threshold = float(
            params.get("conf_threshold", SIGNAL_CONFIDENCE_THRESHOLD)
            or SIGNAL_CONFIDENCE_THRESHOLD
        )
        min_hp = int(params["min_holding_period"])
        band = float(params.get("slippage_band", SLIPPAGE_BAND) or SLIPPAGE_BAND)
        fee_rate = float(params.get("fee_rate", FEE_RATE) or FEE_RATE)
        ft = float(params.get("fault_tolerance", 0.0) or 0.0)
        skip_final_liq = 1 if params.get("skip_final_liquidation", False) else 0

        w = self.kernel_weights(cfg)

        # (1) Fused multi-code @cached_njit kernel blend
        blend_segment_njit(
            self.sigs,
            self.code_starts,
            self.code_ends,
            w.gate_w,
            w.pot_w,
            w.hist_w,
            w.amplify,
            threshold,
            w.dim_scores,
            w.dim_w,
            w.w_pos,
            self.tradable,
            w.position_window,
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
        max_dd, _peak, trough_idx, n_days = pool_and_drawdown_njit(
            self._buf_daily_pnl,
            self.date_axis_idx,
            self.axis_len,
            self._buf_levels,
            self._buf_has_row,
        )

        return self.bundle_from_buffers(
            study, cached_returns, float(max_dd), int(trough_idx),
            int(n_days), capture_pooled)


# ---------------------------------------------------------------------------
# The study context + the evaluation runner
# ---------------------------------------------------------------------------
class KernelStudy:
    """Immutable per-study context: backtester + fetch-once data + statics.

    ``dfs``     — the training evaluation set (the search span); maps
                  code → DataFrame slice (fetched ONE time before the
                  study).
    ``test_dfs`` — the test set (the gate span).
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
        test_dfs: Dict[str, pd.DataFrame],
        statics: Dict[str, Any],
    ):
        self.backtester = backtester
        self.sec_type = sec_type
        self.codes = list(codes)
        self.dfs = dfs
        self.test_dfs = test_dfs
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
        #: segment name + the study's no-action ADMISSION vector — the
        #: flagged packs; ``None`` sentinel = not applicable / stub).
        self._array_caches: Dict[Tuple[str, str],
                                 Optional[SegmentArrayCache]] = {}
        #: The study's NO-ACTION ADMISSION vector (2026-12-17, the
        #: admission sweep's winner): the custom tier's admitted marks'
        #: per-rule WEIGHTS (0 = the rule's marks out of the pool,
        #: >= 1 = the full drop, in between a partial damp), fixed
        #: before every cache build and every evaluation — the
        #: input-stage decision the whole study (its stages, its folds)
        #: grades under. ``None`` = all-1 by absence (the shipped
        #: default; apply_signals' own default).
        self.admission: Optional[Dict[str, float]] = None
        #: The admission vocabulary — the custom tier's admitted rule
        #: subs (the sweep's coordinates, the base pack's zero vector).
        self._ADMITTED_SUBS = tuple(ADMITTED_RULE_SUB_TYPES)
        #: The walk-forward protocol's evaluator (``train.walkforward``),
        #: set by the run before the search: when present the search's
        #: training grade is :meth:`grade_train` — the current fold's
        #: lookback-window grade through the state-carrying engine.
        #: None = the positional split (the ``"train"`` segment grade).
        self.walkforward: Optional["WalkForwardEvaluator"] = None
        #: The fold the search is on (0 = the first fold — its lookback
        #: window before the first test block).
        self.fold: int = 0

    def grade_train(
        self, cfg: KernelParams, capture_pooled: bool = False,
    ):
        """The search's TRAINING grade of one candidate: under the
        walk-forward protocol the current fold's prefix grade
        (:meth:`WalkForwardEvaluator.grade_train` at ``self.fold``), else
        the ``"train"`` segment grade of the positional split."""
        if self.walkforward is not None:
            return self.walkforward.grade_train(cfg, self.fold, capture_pooled)
        return grade(self, cfg, segment="train", search=True,
                     capture_pooled=capture_pooled)

    def grade_train_batch(
        self, cfgs: Sequence[KernelParams], fold: int,
        capture_pooled: bool = False,
    ) -> List[Any]:
        """:meth:`grade_train` over the alternatives of one coordinate —
        ONE batched kernel call under the walk-forward (the candidates
        blend and backtest together); the positional split grades them
        one at a time, as it always did."""
        if self.walkforward is not None:
            return self.walkforward.grade_train_batch(cfgs, fold, capture_pooled)
        return [self.grade_train(cfg, capture_pooled) for cfg in cfgs]

    def _admission_key(
        self, admission: Optional[Dict[str, float]],
    ) -> str:
        """The cache key of an admission vector (the study's own when
        ``None``) — the weights sorted, ``sub:<weight>`` (0.5 and 1.0
        key apart); ``""`` = all-1 by absence."""
        eff = self.admission if admission is None else admission
        if not eff:
            return ""
        return ",".join(
            f"{key}:{float(value):g}"
            for key, value in sorted(eff.items(), key=lambda kv: str(kv[0])))

    @staticmethod
    def _admission_block(
        admission: Dict[str, float],
    ) -> Dict[str, Any]:
        """The ``no_action`` params block an admission vector builds."""
        return {
            "enabled": True,
            "rules": {str(sub): float(w) for sub, w in admission.items()},
        }

    def get_array_cache(
        self, segment: str, params: Dict[str, Any],
        admission: Optional[Dict[str, float]] = None,
    ) -> Optional[SegmentArrayCache]:
        """Return (building once) the pre-aligned :class:`SegmentArrayCache`
        for ``segment`` at an ADMISSION vector (the study's own when
        ``None`` — the flags ride the build's algo params so the custom
        family's suppressed frames derive per vector; the caches key on
        the vector), or ``None`` for stub/binary backtesters. Under the
        walk-forward protocol the search reads the ``"full"`` series
        cache (``walkforward.cache`` — every fold's span is a prefix of
        it); this stays the positional split's own segment cache."""
        key = (segment, self._admission_key(admission))
        if key not in self._array_caches:
            build_params = params
            eff = self.admission if admission is None else admission
            if eff:
                build_params = dict(params)
                build_params["no_action"] = self._admission_block(eff)
            self._array_caches[key] = SegmentArrayCache.build(
                self, segment, build_params)
        return self._array_caches[key]

    def grade_admission(
        self, rules: Dict[str, float], families: Sequence[str],
        capture_pooled: bool = False,
    ):
        """The NO-ACTION admission sweep's grade (``train.search``'s
        ``sweep_no_action_admission``): the naive gate-only kernel over
        the FULL-series pack at one admission WEIGHT vector. ONE base
        pack builds at the all-zero vector (no suppression — the raw
        rule-dim signals); the vector grades on
        :meth:`SegmentArrayCache.admission_clone`'s scaled rows, so a
        greedy sweep's ~100 vectors never rebuild the pack. Returns the
        fast-path bundle (the pooled path alongside when
        ``capture_pooled``)."""
        kernel = KernelParams(
            gate={f: 1.0 for f in families if is_gate_family(f)},
            history=[], amplify=1.0)
        params = self.eval_params(kernel)
        params["no_action"] = self._admission_block(rules)
        base = self.get_array_cache(
            "full", params,
            admission={str(sub): 0.0 for sub in self._ADMITTED_SUBS})
        if base is None:
            raise RuntimeError(
                "the no-action admission sweep needs the array cache — "
                "the study's backtester is not a mixed one")
        cache = base.admission_clone(rules)
        return cache.grade_search(
            self, kernel, params, capture_pooled=capture_pooled)

    def eval_params(self, cfg: KernelParams) -> Dict[str, Any]:
        """The params one kernel candidate is graded at: the kernel +
        the FIXED execution params (conf_threshold / min_holding_period
        at the production defaults, never searched — MEASURED
        2026-12-15: the training landscape is flat across
        conf_threshold 1.25 .. 20 and a per-code pick did not transfer
        out of sample, so they stay fixed; :data:`search.DEFAULT_SEED`'s
        note holds the study) + the study's no-action ADMISSION block
        (the collector's fallback path and the algo-param cache keying
        read the same vector the array caches were built at)."""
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
        if self.admission:
            params["no_action"] = self._admission_block(self.admission)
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
    study: KernelStudy, cfg: KernelParams, segment: str = "train",
    frames: Optional[Dict[str, pd.DataFrame]] = None,
    *, search: bool = False,
    confidence: Optional[Dict[str, np.ndarray]] = None,
) -> Dict[str, dict]:
    """Run one kernel candidate across all codes on an evaluation set.

    ``segment`` names the backtester segment to prepare ("train" / "test" /
    "full" — which per-algo frame map the collector blends from);
    ``frames`` overrides the per-code unified frames (default: the
    segment's own set). Returns per-code ``{"decisions", "daily_rows",
    "pnl", "capital"}``. Decisions are sorted + numbered (the
    daily-rows helper expects it); ``pnl`` = Σ SELL realized_pnl;
    ``capital`` = peak capital deployed.

    ``search=True`` (the coordinate sweep's training evaluations)
    drops what a search never reads — the per-decision reason text — and
    consults the study's evaluation memo: a candidate whose blend
    reproduces a ``signal_confidence`` column already evaluated for that
    code (same segment, same engine params) reuses that result. Every
    number the loss reads is identical to an unmemoized run.

    ``confidence`` (the walk-forward's stitched column,
    ``train.walkforward``) overrides the blend: per code, the
    ``signal_confidence`` values in the frame's row order are written
    over the blended frame — the engine reads nothing else off the
    signal layer (``signal_value`` is the column's absolute value)."""
    study.backtester.prepare(segment)
    if frames is None:
        frames = study.dfs if segment == "train" else study.test_dfs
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
        if confidence is not None:
            col = np.ascontiguousarray(confidence[code], dtype=np.float64)
            blended["signal_confidence"] = col
            blended["signal_value"] = np.abs(col)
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
    study: KernelStudy, cfg: KernelParams, segment: str = "train",
    frames: Optional[Dict[str, pd.DataFrame]] = None,
    capture_pooled: bool = False,
    *, search: bool = False,
):
    """Grade one kernel candidate on a segment: the Calmar loss bundle +
    the PnL context (the bundle the trial ledger stores). The test grade
    carries the official risk score (the gate's tiebreak); the
    full-series report passes ``frames`` = the full per-code set with
    ``segment="full"``.

    ``search=True`` marks a coordinate-sweep (training) evaluation:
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
        # The report-only annualized faces (loss.annualized_faces) — the
        # page's metric and the return on peak capital.
        **annualized_faces(
            float(agg["total_pnl"]), float(agg["total_capital"]),
            int(agg["dd"].get("n_days") or 0)),
    })
    risk_frames = frames if frames is not None else (
        study.dfs if segment == "train" else study.test_dfs)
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
    while Calmar alone barely separates them, so it rides the test grade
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
    "split_train_test",
    "split_mixed_segments",
]
