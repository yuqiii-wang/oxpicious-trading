"""Algo signal collector — consolidate weighted signals from one or more
algos into a single ``signal_confidence``.

This is the weighted-consolidation seam above the pluggable algos in
``strategy.factors_and_algos``. Each algo produces its own signed
``signal_confidence`` ∈ [-100, 100] (BUY > 0, SELL < 0); the collector
FETCHES each algo's data, APPLIES its signals, and WEIGHTS them into one
consolidated signal that the execution engine (``strategy._trading``)
consumes.

Two modes
---------
BINARY: exactly one algo at weight 1.0. The collector delegates fetch /
apply_signals / build_signal_reason to that algo, so behavior is identical
to running the algo directly. ``selection = {"macd": 1.0}``
selects MACD.

MIXED: multiple algos with non-zero weights. The collector fetches each
algo's data INDEPENDENTLY (each owns its table joins), applies each algo's
signals on its own DataFrame, then combines the per-algo
``signal_confidence`` through the CONVOLUTION KERNELS
(``_kernel.pipeline.KernelPipeline``): one gate kernel over the families
at t, five history 1-D kernels at t-1..t-5, amplification on agreement,
nullification on disagreement — combined into one signed value clipped to
[-100, 100]. The gate is the ONLY action source: a bar with no weighted
gate signal triggers nothing. This is the kernel comb (2026-12-12,
user-directed — the former weight-matrix blend is removed).

THE TODAY KERNELS (2026-12-13, user-directed "only Today"): valuation,
risk and position SCALE the gate/history decision's confidence at today
only — cheap valuation, low risk and a low position encourage the BUY
and discourage the SELL, the opposite states the other way. Each has a
kernel weight and is inert at 0 (the default). The valuation and risk
curves are fetched with the frame when the run's kernel reads them
(``_fetch_mixed`` → ``_kernel.fetch``); the position is the strategy's
own rolling book (``_kernel.position``). The CUSTOM rules join the gate
as a today-only family: never a history lag input.

THE SIGNAL NORMALIZATION (2026-12-14, user-directed "for constituent
signals, before loading, let do normalization that signal need to
reference itself to normalize confidence so that all signal types have
the same weight from the beginning") is the kernels' INPUT stage:
``_fetch_mixed`` sizes every family's events by their recorded
confidence's own-history percentile rank (``_kernel.normalize``) BEFORE
they are loaded into the blend — the same fetch serves the strategy run
and the kernel trainer, so the trainer's search starts on the same
normalized signals the run blends. The stage is part of the kernel the
fetch is prepared for (:meth:`set_kernel_sources_cfg`); a binary run
fetches through the family's own algo and stays the flat replay.

Per-algo contribution visibility
-------------------------------
In MIXED mode, the per-algo ``signal_confidence`` columns (``sig_<algo>``)
are KEPT on the DataFrame (not dropped) so :meth:`build_signal_reason` can
read them from the row and encode a per-algo breakdown into
``signal_reason`` as a JSON prefix:

    ``__MIX__<json>__<human-readable>``

The JSON carries ``{algos: [{a, algo, w, c, n}], blended, netted}`` so the
UI can render a structured tooltip showing each algo's weight (w), raw
signal_confidence (c), and net contribution (n = w × c). On a bar a
NORMALIZED family fired, its entry also carries ``r`` — the own-history
percentile rank its event was sized by (``c`` is that rank mapped onto
the band). ``netted=True``
when some algos fired BUY (c>0) and others SELL (c<0) on the same bar —
the composite signal is the net.

The blend is only valid for NON-POSITION-AWARE algos (POSITION_AWARE =
False); see :func:`strategy.factors_and_algos.portfolio.check_position_aware`.

The collector exposes the same surface a single algo does
(``fetch_signal_data`` / ``apply_signals`` / ``build_signal_reason`` /
``run_backtest`` / ``compute_daily_rows``), so the runner in
``strategy._common.runner`` can treat a collector and a bare algo
interchangeably.

Mixed-mode orchestration
------------------------
The portfolio module (:mod:`strategy.factors_and_algos.portfolio`) drives
the two-phase mixed flow:
  1. ``run_sub_algos`` — each sub-algo runs INDEPENDENTLY (its own
     strategy_identity, skip-if-already-found).
  2. ``build_algo_portfolio`` — the collector (mixed mode) runs the blended
     portfolio backtest under a new ``portfolio:<...>`` strategy_name.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Callable, Dict, List, Optional

import numpy as np
import pandas as pd

from _common.df_utils import host_array, safe_columns

from analysis.analysis_signals.compounding.config import MIN_FAMILIES

from strategy._trading.engine import (
    run_backtest as _run_backtest_engine,
    compute_daily_rows as _compute_daily_rows,
)
from strategy.factors_and_algos import get_algo
from strategy.factors_and_algos._algo.analysis_source import AnalysisSignalAlgoBase
from strategy.factors_and_algos._algo.tuning import (
    SIGNAL_CONFIDENCE_THRESHOLD,
    tune_signals,
)
from strategy.factors_and_algos._algo.registry import short_name
from strategy.factors_and_algos._custom.algo import CustomSignalAlgo
from strategy.factors_and_algos._kernel import (
    DEFAULT_HISTORY_DESCRIPTOR,
    DEFAULT_KERNEL,
    ContinuousDimSpec,
    KernelParams,
    coerce_kernel,
    dim_of,
    legacy_day_mean,
)
from strategy.factors_and_algos._kernel.continuous import dim_tilt, score_col
from strategy.factors_and_algos._kernel.sources import CONTINUOUS_DIMS
from strategy.factors_and_algos._kernel.data_definitions import (
    HISTORY_LAGS,
    STATE_AMPLIFY,
    STATE_GATE,
    STATE_INACTIVE,
    STATE_NULLIFY,
    TODAY_ONLY_FAMILIES,
)
from strategy.factors_and_algos._kernel.fetch import KernelSourceFetcher
from strategy.factors_and_algos._kernel.gate_dims import (
    dim_share_col,
    dim_signal_col,
    is_detection_family,
    is_gate_family,
    parse_gate_dim,
)
from strategy.factors_and_algos._kernel.normalize import SignalNormalizer
from strategy.factors_and_algos._kernel.pipeline import KernelPipeline, pot_col

logger = logging.getLogger(__name__)


class FamilySignalCache:
    """Per-segment cache of the families' signal frames (2026-12-14).

    A mixed blend recomputes every family's ``apply_signals`` on its own
    frame each call — right for a strategy run (two passes: the baseline
    and the FT stress), pure spend for the kernel trainer, which blends
    the SAME segment frames a few hundred times while only the kernel
    weights change (39% of a study evaluation, 2026-12-14 probe). The
    trainer installs one cache per segment; a family's ``(code, date,
    sig)`` frame is computed once by the collector's own code path (so
    the cached frame IS the frame an uncached blend would build — no
    second implementation) and reused while the algo-param overrides the
    blend passes stay the same.

    The FT stress pass never goes through here (``run_ft_stress`` calls
    the algo's ``apply_signals`` on the stressed OHLC directly), and
    production runs install no cache.
    """

    def __init__(self) -> None:
        self._frames: Dict[str, pd.DataFrame] = {}
        self._overrides: Dict[str, dict] = {}

    def get(self, algo_name: str, overrides: dict,
            compute: Callable[[], pd.DataFrame]) -> pd.DataFrame:
        """The family's signal frame — cached when ``overrides`` match the
        ones it was built with, else ``compute()`` (and cache that)."""
        cached = self._frames.get(algo_name)
        if cached is not None and self._overrides.get(algo_name) == overrides:
            return cached
        frame = compute()
        self._frames[algo_name] = frame
        self._overrides[algo_name] = dict(overrides)
        return frame

    def clear(self) -> None:
        self._frames.clear()
        self._overrides.clear()


class AlgoSignalCollector:
    """Collect + weight signals from one or more algos.

    Parameters
    ----------
    selection:
        ``{algo_name: weight}``. Weights should be non-negative. Algos with
        weight 0 are skipped. In BINARY mode (exactly one algo), weight is
        ignored (treated as 1.0). In MIXED mode, weights are normalized so
        they sum to 1.0 (a non-normalized map like ``{a: 2, b: 3}`` is
        treated as ``{a: 0.4, b: 0.6}``).

    The resolved algo modules are cached on construction (also validates the
    algo names early via :func:`get_algo`). MIXED mode also validates
    position-awareness (all algos must have ``POSITION_AWARE = False``).
    """

    def __init__(self, selection: Dict[str, float]):
        if not selection:
            raise ValueError("selection must contain at least one algo")
        self.selection: Dict[str, float] = {
            name: float(w) for name, w in selection.items()
        }
        # Resolve + cache algo modules (validates names early).
        self._algos = {name: get_algo(name) for name in self.selection}

        # Active algos = those with non-zero weight.
        self._active = {
            name: w for name, w in self.selection.items() if w != 0
        }
        if not self._active:
            raise ValueError("selection must have at least one algo with non-zero weight")

        # Binary mode: exactly one active algo.
        self._binary_algo_name: Optional[str] = None
        if len(self._active) == 1:
            self._binary_algo_name = next(iter(self._active))

        # Normalized weights for MIXED mode (sum to 1.0).
        total_w = sum(self._active.values())
        self._norm_weights: Dict[str, float] = {
            name: w / total_w for name, w in self._active.items()
        } if total_w > 0 else dict(self._active)

        # Per-algo fetched dfs (MIXED mode only, populated by _fetch_mixed).
        self._mixed_dfs: Dict[str, pd.DataFrame] = {}

        # The kernel comb's SOURCE curves (MIXED mode, 2026-12-13): the
        # curve dims the next mixed fetch reads are the ones
        # ``_kernel_sources_cfg`` names — set by the run before the fetch
        # (PortfolioRunner hands it the resolved kernel; the trainer
        # turns it on). None, or a kernel whose continuous dims are all
        # inert, fetches no source at all: the default path pays nothing
        # for the continuous kernels. Each curve rides its own
        # ``kernel_rank_<dim>`` column — a blend reads the columns its
        # live dims name.
        self._kernel_sources_cfg: Optional[KernelParams] = None
        #: The SIGNAL NORMALIZATION the next mixed fetch runs on each
        #: family's events (``_kernel.normalize``) — set together with
        #: the source curves, from the same kernel, so the frames a
        #: fetch hands the blend are always prepared for that kernel.
        #: The neutral kernel's stage (on) until a run names its kernel.
        self._normalizer = SignalNormalizer(DEFAULT_KERNEL.normalize)
        #: The families the LAST mixed fetch normalized (their frames
        #: carry the normalized magnitude) — the only ones whose
        #: ``algo_conf_`` column encodes an own-history rank.
        self._normalized_families: frozenset = frozenset()
        #: Optional per-segment family-signal cache (the kernel trainer
        #: installs one — ``FamilySignalCache``); None on a strategy run,
        #: where every blend recomputes the families' signals.
        self._family_signal_cache: Optional[FamilySignalCache] = None

    def set_kernel_sources_cfg(self, cfg: KernelParams) -> None:
        """Name the kernel the next mixed fetch is PREPARED FOR — call
        it BEFORE the fetch (the runner's fetch callable carries no
        params): the valuation / risk curves its today kernels read, and
        the signal normalization its input stage runs (``cfg.normalize``
        — the event sizing every blend of those frames reads, the
        trainer's search included)."""
        self._kernel_sources_cfg = cfg
        self._normalizer = SignalNormalizer(cfg.normalize)

    def set_family_signal_cache(
        self, cache: Optional[FamilySignalCache],
    ) -> None:
        """Install (``None`` removes) the blend's family-signal cache —
        the kernel trainer's per-segment reuse of the families' signal
        frames."""
        self._family_signal_cache = cache

    # ------------------------------------------------------------------
    # Mode helpers
    # ------------------------------------------------------------------
    @property
    def is_binary(self) -> bool:
        """True when exactly one algo is selected (binary mode)."""
        return self._binary_algo_name is not None

    @property
    def primary_algo(self):
        """The single selected algo module (binary mode only)."""
        if self._binary_algo_name is None:
            raise NotImplementedError(
                "primary_algo is only available in binary mode "
                "(single algo, weight 1.0)"
            )
        return self._algos[self._binary_algo_name]

    @property
    def DUST_FILTER(self) -> bool:
        """Binary-mode fidelity passthrough: the single wrapped algo's
        dust-filter flag. Read by ``run_ft_stress`` (which receives the
        collector as its ``algo`` argument) so the stressed re-run skips
        the tuning for algos that consume no threshold (the oracle
        full-fidelity replay). Mixed mode keeps the production blend
        tuning (True)."""
        if not self.is_binary:
            return True
        return bool(getattr(self.primary_algo, "DUST_FILTER", True))

    @property
    def FT_CONFIDENCE_COLUMN(self):
        """Binary-mode passthrough: the single wrapped algo's own
        confidence column for the FT annotation (``AlgoBase
        .FT_CONFIDENCE_COLUMN`` — an algo whose engine confidence is a
        quantity declares one). Read by ``run_ft_stress`` (which
        receives the collector as its ``algo`` argument). Mixed mode and
        every signal family carry None — the annotation reads
        ``signal_confidence``, as it always did."""
        if not self.is_binary:
            return None
        return getattr(self.primary_algo, "FT_CONFIDENCE_COLUMN", None)

    # ------------------------------------------------------------------
    # Fetch — each algo fetches what data it needs
    # ------------------------------------------------------------------
    async def fetch_signal_data(self, conn, sec_type: str, codes: list) -> pd.DataFrame:
        """Fetch the data the selected algo(s) need.

        Binary: delegate to the selected algo's ``fetch_signal_data`` — each
        algo owns its table joins (MACD reads OHLC straight from basic_stats).

        Mixed: fetch each algo's data INDEPENDENTLY + merge OHLC on
        (code, date). Per-algo REQUIRED_COLUMNS stay on each algo's own df
        (stored in ``self._mixed_dfs``) — the returned unified df carries
        only OHLC + keys; ``apply_signals`` re-joins the blended signal.
        """
        if self.is_binary:
            return await self.primary_algo.fetch_signal_data(conn, sec_type, codes)
        return await self._fetch_mixed(conn, sec_type, codes)

    async def _fetch_mixed(self, conn, sec_type: str, codes: list) -> pd.DataFrame:
        """Mixed-mode fetch: fetch each algo's df, return a unified OHLC df.

        Each active algo's full df (OHLC + its REQUIRED_COLUMNS) is stored
        in ``self._mixed_dfs`` so ``_blend_signals`` can apply the algo on
        its own column slice. The returned df is a UNION of all algos' dates
        with OHLC coalesced (algos that lack a date contribute NaN columns
        -> their signal on that date is 0 in the blend).
        """
        self._mixed_dfs = {}
        ohlc_frames: List[pd.DataFrame] = []
        ohlc_cols = ["open_price", "high_price", "low_price", "close_price"]
        key_cols = ["sec_type", "code", "date"]
        # Shared bars for the analysis-signal algos: every
        # AnalysisSignalAlgoBase reads the SAME basic_stats OHLC for the
        # same scope, so the first fetch's bars frame is passed to the
        # rest (their event legs merge onto it client-side) instead of
        # re-fetching the identical bars block once per algo per pass
        # (monitor.sql_audit: 1,424 duplicate bars calls, 3.3s each).
        # Debt/oracle algos own their sources and fetch as before.
        shared_bars: Optional[pd.DataFrame] = None
        # The families whose events the signal normalization sized on
        # this fetch (with their event counts), and the ones it passed
        # through (no recorded confidence, or the stage off).
        sized: List[str] = []
        unsized: List[str] = []

        for algo_name, weight in self._active.items():
            algo = self._algos[algo_name]
            if shared_bars is not None and isinstance(algo, AnalysisSignalAlgoBase):
                df = await algo.fetch_signal_data(
                    conn, sec_type, codes, bars=shared_bars)
            else:
                df = await algo.fetch_signal_data(conn, sec_type, codes)
            if df.empty:
                continue
            # THE SIGNAL NORMALIZATION — before loading: the family's
            # events are sized by their recorded confidence's own-history
            # rank on the WHOLE fetched frame (never per blend or per
            # segment: the rank must read the code's full history, so a
            # later slice — the trainer's IS/OOS split — carries it).
            # A no-op for a family without event evidence (the debt
            # roof/floor algos) and when the kernel's stage is off.
            self._normalizer.annotate(df)
            if isinstance(algo, CustomSignalAlgo):
                # The custom family's RULE dims are their own signal
                # types: each rule's fires size against the rule's own
                # earlier fires of the side (the same stage, per rule
                # series).
                rule_sized = algo.annotate_rule_dims(df, self._normalizer)
                if rule_sized:
                    sized.append(f"custom rules({rule_sized})")
            if self._normalizer.last_sized:
                sized.append(f"{algo_name}({self._normalizer.last_sized})")
            else:
                unsized.append(algo_name)
            if shared_bars is None and isinstance(algo, AnalysisSignalAlgoBase):
                shared_bars = df[
                    [c for c in key_cols if c in df.columns] + ohlc_cols
                ].copy()
            self._mixed_dfs[algo_name] = df
            # Extract OHLC + keys for the merge frame.
            keep = [c for c in key_cols if c in df.columns] + ohlc_cols
            ohlc_frames.append(df[keep].copy())

        if sized or unsized:
            logger.info(
                f"    [normalize] {self._normalizer.cfg.describe()}: "
                f"sized {len(sized)} of {len(sized) + len(unsized)} "
                f"family(ies) by own-history rank "
                f"[{', '.join(sized) or 'none'}]"
                + (f" · flat replay [{', '.join(unsized)}]" if unsized else ""))
        # The families whose signal columns the reason builder may
        # decode a rank from (a flat family's ±100 is no rank).
        self._normalized_families = frozenset(
            name.split("(", 1)[0] for name in sized)

        if not ohlc_frames:
            return pd.DataFrame()

        # Outer-merge all OHLC frames on (sec_type, code, date). All algos
        # read the same basic_stats table for OHLC, so values match on
        # overlapping dates; the outer join unions the date sets.
        merged = ohlc_frames[0]
        for f in ohlc_frames[1:]:
            merged = merged.merge(
                f, on=[c for c in key_cols if c in merged.columns],
                how="outer", suffixes=("", "_dup"),
            )
            # Coalesce OHLC columns (prefer non-NaN from either side).
            for col in ohlc_cols:
                dup = f"{col}_dup"
                if dup in merged.columns:
                    merged[col] = merged[col].fillna(merged[dup])
                    merged = merged.drop(columns=[dup])
        merged = merged.sort_values(["code", "date"]).reset_index(drop=True)
        return await self._attach_kernel_sources(conn, sec_type, codes, merged)

    async def _attach_kernel_sources(
        self, conn, sec_type: str, codes: list, df: pd.DataFrame,
    ) -> pd.DataFrame:
        """Carry the continuous dims' source curves on the unified frame
        (each curve's as-of own-history rank in its own
        ``kernel_rank_<dim>`` column, ``_kernel.fetch``) — EVERY registry
        dim of the security type, not only the kernel's live dims (the
        trigger UI renders the reference reading per dim, 2026-12-15);
        otherwise the frame passes through and no source query runs. A
        blend reads the columns the kernel's live dims name, so an extra
        fetched dim costs nothing to it — the forecast's trigger stamps
        them (``forecast_next_day.decision``)."""
        cfg = self._kernel_sources_cfg
        if cfg is None:
            return df
        specs: List[ContinuousDimSpec] = [
            spec for spec in CONTINUOUS_DIMS
            if spec.rank_col is not None and sec_type in spec.sec_types]
        if not specs:
            return df
        ranks = await KernelSourceFetcher().fetch(conn, sec_type, codes, specs)
        return KernelSourceFetcher.attach(
            df, ranks, [spec.rank_col for spec in specs])

    # ------------------------------------------------------------------
    # The compounding dims — the families' co-fire signals
    # ------------------------------------------------------------------
    @staticmethod
    def _derive_compounding_dims(
        df: pd.DataFrame, algo_names: List[str],
    ) -> pd.DataFrame:
        """Write the COMPOUNDING dims' signal columns on the merged frame
        (the gate's ``compounding:<family>`` dims, ``_kernel.gate_dims``):
        each accumulated family's signal on the (code, date) day-sides
        where at least ``MIN_FAMILIES`` detection families fire the SAME
        side (the co-fire twin's population — the partners are the
        selected detection families ∪ the custom family's netted fires),
        else 0. Whole-frame where-chains (cudf-dtypes: elementwise ops
        run on GPU); NaN signals compare False, so a family that carried
        no row that day co-fires nothing."""
        partners = [f for f in algo_names if is_detection_family(f)]
        bearers = [f for f in partners if f not in TODAY_ONLY_FAMILIES]
        if len(partners) < 2 or not bearers:
            return df
        cnt_buy = 0.0
        cnt_sell = 0.0
        for name in partners:
            s = df[f"sig_{name}"]
            cnt_buy = cnt_buy + (s > 0.0).astype(np.float64)
            cnt_sell = cnt_sell + (s < 0.0).astype(np.float64)
        for name in bearers:
            s = df[f"sig_{name}"]
            cond = (
                ((s > 0.0) & (cnt_buy >= MIN_FAMILIES))
                | ((s < 0.0) & (cnt_sell >= MIN_FAMILIES))
            )
            df[f"sig_compounding_{name}"] = s.where(cond, 0.0).fillna(0.0)
        return df

    # ------------------------------------------------------------------
    # Apply + consolidate — weight the per-algo signal_confidence
    # ------------------------------------------------------------------
    def apply_signals(self, df: pd.DataFrame, params: dict) -> pd.DataFrame:
        """Apply the selected algo(s) + consolidate into ``signal_confidence``.

        Binary: delegate to the selected algo's ``apply_signals`` (the algo
        adds ``signal_confidence`` + ``signal_value`` itself).

        Mixed: apply each algo on its OWN stored df (from ``_fetch_mixed``),
        extract per-algo ``signal_confidence``, merge into the unified df,
        and weight-blend into one signed value clipped to [-100, 100]. BUY
        takes priority when both sides fire on the same bar (net positive ->
        BUY, mirroring the binary consolidate rule). Each algo uses its
        own DEFAULT_PARAMS (merged with any matching keys from ``params``).
        """
        if self.is_binary:
            return self.primary_algo.apply_signals(df, params)
        return self._blend_signals(df, params)

    def _blend_signals(self, df: pd.DataFrame, params: dict) -> pd.DataFrame:
        """Combine per-algo signal_confidence through the kernels (mixed).

        Each algo's ``signal_confidence`` is computed on its own stored df
        (from ``_fetch_mixed``) using its DEFAULT_PARAMS merged with any
        matching keys from ``params`` (so trading-layer overrides propagate
        if the algo reads them). The per-algo signals are merged on
        (code, date) into the unified OHLC df, then the kernel comb
        (``KernelPipeline``: the gate kernel + the history descriptor
        tensor + amplify / nullify) writes ``signal_confidence``
        (clipped to [-100, 100]). With the kernel disabled the plain
        equal-weight blend runs (the neutral fallback — same as the
        default kernel's gate).
        """
        if df.empty or not self._mixed_dfs:
            # No per-algo data (all algos returned empty) — emit zero signal.
            df["signal_confidence"] = 0.0
            df["signal_value"] = 0.0
            return df

        # Re-entry hygiene (FT stress re-runs apply_signals on the FINAL
        # blended frame): drop stale contribution columns so the fresh
        # sig_<algo> merge and the algo_conf_<algo> rename below never
        # collide with suffixed duplicates.
        stale = [c for c in safe_columns(df)
                 if c.startswith(("algo_conf_", "algo_w_", "adhoc_"))]
        if stale:
            df = df.drop(columns=stale)

        # Build per-algo signal frames: (code, date, sig_<algo>).
        sig_frames: List[pd.DataFrame] = []
        algo_names: List[str] = []
        cache = self._family_signal_cache
        for algo_name, df_algo in self._mixed_dfs.items():
            algo = self._algos[algo_name]
            # Merge the algo's DEFAULT_PARAMS with any matching keys from the
            # passed params (so trading-layer overrides propagate if the
            # algo reads them — most algos don't, but this is safe).
            param_keys = getattr(algo, "ALGO_PARAM_KEYS", ())
            overrides = {k: v for k, v in params.items() if k in param_keys}
            algo_params = algo.build_params(overrides)

            def _compute(df_algo=df_algo, algo=algo,
                         algo_params=algo_params, algo_name=algo_name):
                df_algo = algo.apply_signals(df_algo.copy(), algo_params)
                col = f"sig_{algo_name}"
                data = {
                    "code": host_array(df_algo["code"]),
                    "date": host_array(df_algo["date"]),
                    col: host_array(df_algo["signal_confidence"]),
                }
                # The algo's own GATE DIM columns (the custom rules'
                # ``sig_custom_<sub_type>`` — the gate's
                # ``custom:<sub_type>`` dims, ``_kernel.gate_dims``)
                # ride the same sig frame.
                for dim_col in getattr(algo, "SIGNAL_DIM_OUTPUTS", ()):
                    if dim_col in safe_columns(df_algo):
                        data[dim_col] = host_array(df_algo[dim_col])
                # The sig frame materializes through the REAL pandas ctor
                # (host boundary — the rows_to_df convention). The former
                # slice+rename kept a cudf.pandas proxy whose axes re-unwrap
                # to raw cudf indexes inside the merge's slow path, and
                # pandas' concat then rejected them with
                # "TypeError: all inputs must be Index" (000015, 2026-11-26).
                # A real-pandas sig keeps the merge on the host fast path for
                # both real-pandas and proxy left sides (3 columns, one host
                # pass per family — negligible next to the backtest compute).
                return pd.DataFrame._fsproxy_slow(data)

            sig = (cache.get(algo_name, overrides, _compute)
                   if cache is not None else _compute())
            sig_frames.append(sig)
            algo_names.append(algo_name)

        if not sig_frames:
            df["signal_confidence"] = 0.0
            df["signal_value"] = 0.0
            return df

        # Merge per-algo signals into the unified OHLC df on (code, date).
        for sig in sig_frames:
            df = df.merge(sig, on=["code", "date"], how="left")

        # The kernel comb (2026-12-12, user-directed): the gate kernel +
        # the history descriptor tensor + amplify / nullify — the
        # ONLY combiner. ``coerce_kernel`` tolerates a stale/missing
        # block (the neutral kernel: the naive gate, history off). The
        # CONTINUOUS kernels (valuation / risk / position, 2026-12-13)
        # scale the result at weight > 0 — inert at the default 0. The
        # blend reads the engine's own gates (the blend dust threshold +
        # the SELL holding gate): the position kernel's book mirrors them.
        kernel: KernelParams = coerce_kernel(params.get("kernel"))
        if kernel.enabled:
            df = self._derive_compounding_dims(df, list(algo_names))
            threshold = float(
                params.get("conf_threshold", SIGNAL_CONFIDENCE_THRESHOLD)
                or SIGNAL_CONFIDENCE_THRESHOLD
            )
            min_hp = params.get("min_holding_period")
            df = KernelPipeline(kernel).blend(
                df, algo_names,
                conf_threshold=threshold,
                min_holding_period=(
                    int(min_hp) if min_hp is not None else None),
            )
            # Same rename as the disabled path — build_signal_reason
            # reads algo_conf_<algo> (+ the pipeline's algo_w_<algo>
            # gate shares + kernel_* evidence) from the row.
            for name in algo_names:
                df = df.rename(columns={f"sig_{name}": f"algo_conf_{name}"})
            return df

        # Kernel disabled: the plain equal-weight fallback. Missing
        # (NaN) per-algo signals -> 0. Derived from df so real-pandas
        # vs cudf.pandas proxy alignment always stays in the same realm.
        blended = df[f"sig_{algo_names[0]}"].fillna(0.0) * 0.0
        for name in algo_names:
            w = self._norm_weights.get(name, 0.0)
            if w == 0:
                continue
            blended = blended + w * df[f"sig_{name}"].fillna(0.0)
        blended = blended.clip(-100.0, 100.0)

        df["signal_confidence"] = blended
        # signal_value: auxiliary magnitude (abs of the blended signal).
        df["signal_value"] = blended.abs()

        # KEEP the per-algo signal columns (sig_<algo>) on the df so
        # build_signal_reason can read them from the row and encode a
        # per-algo contribution breakdown into signal_reason. The engine
        # ignores these extra columns (it only reads signal_confidence +
        # signal_value). Renamed to algo_conf_<algo> for clarity in the df.
        for name in algo_names:
            df = df.rename(columns={f"sig_{name}": f"algo_conf_{name}"})
        return df

    # ------------------------------------------------------------------
    # Reason — human-readable text for trade_decision.signal_reason
    # ------------------------------------------------------------------
    def build_signal_reason(
        self, row, side: str, params: dict, confidence: float,
    ) -> str:
        """Build the ``signal_reason`` text.

        Binary: delegate to the selected algo's reason builder (algo-specific
        phrasing — e.g. MACD crossover).

        Mixed: build a per-algo contribution breakdown encoded as a JSON
        prefix (``__MIX__<json>__``) followed by a human-readable summary.
        The JSON carries each algo's weight (w), raw signal_confidence (c),
        and net contribution (n = w × c), plus the blended total and whether
        netting occurred (some algos BUY, some SELL on this bar). The UI
        parses the prefix to render a structured tooltip; the human-readable
        part shows in the cell.
        """
        if self.is_binary:
            return self.primary_algo.build_signal_reason(row, side, params, confidence)

        # Read per-algo signal_confidence from the row (columns algo_conf_<algo>
        # kept by _blend_signals). Compute per-algo contribution = w × c.
        # The weight is the PER-BAR adaptive weight (algo_w_<algo>, written
        # by the comb pipeline) when present, falling back to the static
        # normalized weights — so the __MIX__ contributions always sum to
        # the actual blended signal_confidence.
        # A RULE_DIM_FAMILIES member (custom — "remove custom (netted)",
        # 2026-12-15) rides the kernel gate ONLY through its individual
        # rule dims (the loop below): under the kernel comb its netted
        # signal has no gate share, so it gets no family entry here.
        kernel_raw = params.get("kernel")
        kernel_on = (
            bool((kernel_raw or {}).get("enabled", True))
            if isinstance(kernel_raw, dict) else kernel_raw is not None)
        contributions = []
        for algo_name in sorted(self._active):
            if kernel_on and not is_gate_family(algo_name):
                continue
            weight = self._norm_weights.get(algo_name, 0.0)
            raw_w = row.get(f"algo_w_{algo_name}") if hasattr(row, "get") else None
            try:
                w_val = float(raw_w) if raw_w is not None else weight
            except (TypeError, ValueError):
                w_val = weight
            if w_val != w_val:  # NaN guard
                w_val = weight
            weight = w_val
            col = f"algo_conf_{algo_name}"
            raw = row.get(col) if hasattr(row, "get") else None
            if raw is None and isinstance(row, dict):
                raw = row.get(col)
            try:
                raw_c = float(raw) if raw is not None else 0.0
            except (TypeError, ValueError):
                raw_c = 0.0
            if raw_c != raw_c:  # NaN guard
                raw_c = 0.0
            contrib = weight * raw_c
            entry = {
                "a": short_name(algo_name),   # abbreviation (macd)
                "algo": algo_name,              # full name
                "w": round(weight, 4),
                "c": round(raw_c, 2),
                "n": round(contrib, 2),
            }
            # The signal normalization's evidence: the own-history
            # percentile rank the family's event was sized by (``c`` is
            # the rank mapped onto the band) — only for a family the
            # fetch normalized, and only on a bar it fired.
            if algo_name in self._normalized_families and raw_c != 0.0:
                rank = self._normalizer.rank_of(abs(raw_c))
                if rank is not None:
                    entry["r"] = round(min(max(rank, 0.0), 1.0), 4)
            contributions.append(entry)

        # The gate's DIM contributions (2026-12-15): the dim keys the
        # kernel's gate map names — the individual custom rules
        # (``custom:<sub_type>``) and the co-fire dims
        # (``compounding:<family>``) — beside the families', same entry
        # shape (``algo`` the dim key, ``a`` its display label). The
        # shares ride the blend's per-dim ``algo_w_<safe>`` columns, the
        # raw signal the dim's own ``sig_`` column; with them the
        # contributions sum to the gate score exactly as the families'
        # alone did.
        gate_map = (
            params.get("kernel").get("gate")
            if isinstance(params.get("kernel"), dict) else None)
        if isinstance(gate_map, dict):
            for key in sorted(gate_map):
                if ":" not in key:
                    continue
                dim = parse_gate_dim(key)
                if dim is None:
                    continue

                def _row_float(col: str) -> float:
                    raw_v = row.get(col) if hasattr(row, "get") else None
                    try:
                        v = float(raw_v) if raw_v is not None else 0.0
                    except (TypeError, ValueError):
                        v = 0.0
                    return v if v == v else 0.0

                w_val = _row_float(dim_share_col(dim))
                raw_c = _row_float(dim_signal_col(dim))
                contributions.append({
                    "a": dim.label,
                    "algo": key,
                    "w": round(w_val, 4),
                    "c": round(raw_c, 2),
                    "n": round(w_val * raw_c, 2),
                })

        blended = round(sum(c["n"] for c in contributions), 2)
        # Netting: some algos BUY (c>0) and some SELL (c<0) on this bar.
        has_buy = any(c["c"] > 0 for c in contributions)
        has_sell = any(c["c"] < 0 for c in contributions)
        netted = has_buy and has_sell

        # The kernel comb's decision state (evidence columns written by
        # the KernelPipeline; absent on the disabled-kernel fallback).
        _STATE_LABELS = {
            STATE_INACTIVE: "inactive",
            STATE_GATE: "gate",
            STATE_AMPLIFY: "amplify",
            STATE_NULLIFY: "nullify",
        }
        kernel_data: dict = {}
        kernel_note = ""
        # The amplification factor rides the run's params (the resolved
        # kernel dump — the config sourcing wrote it whole).
        kernel_amplify = 1.0
        k_raw = params.get("kernel")
        if isinstance(k_raw, dict):
            try:
                kernel_amplify = float(k_raw.get("amplify", 1.0))
            except (TypeError, ValueError):
                kernel_amplify = 1.0
        raw_state = row.get("kernel_state") if hasattr(row, "get") else None
        if raw_state is not None:
            try:
                state_code = int(float(raw_state))
            except (TypeError, ValueError):
                state_code = None
            if state_code is not None and state_code in _STATE_LABELS:
                def _ev_opt(col):
                    """An evidence column as a float — None when the
                    column is absent or NaN (an optional reading)."""
                    try:
                        v = float(row.get(col))
                    except (TypeError, ValueError):
                        return None
                    return v if v == v else None

                def _ev(col):
                    v = _ev_opt(col)
                    return 0.0 if v is None else round(v, 2)

                def _weight(raw) -> float:
                    """A stored kernel weight — 0.0 when absent / invalid
                    (an inert kernel carries no block on a neutral
                    payload)."""
                    try:
                        w = float(raw)
                    except (TypeError, ValueError):
                        return 0.0
                    return w if w == w else 0.0

                def _fmt_pot(v) -> str:
                    return "–" if v is None else f"{v:.1f}"

                gate_v = _ev("kernel_gate")
                hist_v = _ev("kernel_hist")
                kernel_data = {
                    "state": _STATE_LABELS[state_code],
                    "gate": gate_v,
                    "hist": hist_v,
                    "amplify": kernel_amplify,
                }
                kernel_note = (
                    f" | gate {gate_v:+.1f} · hist {hist_v:+.1f} → "
                    f"{_STATE_LABELS[state_code]}")
                # The history kernel's cell-by-cell evidence: the lagged
                # readings it read (written only when the history is on)
                # with the tensor's weights — one entry per cell that
                # carries weight, ``[lag, desc, buy_reading, w_buy,
                # sell_reading, w_sell]``. A stored row that names no
                # descriptor is the ``total`` one (the former day
                # potential); a stored legacy per-family row (no ``buy``
                # key) blends through its projection onto it — the
                # evidence shows THAT weight, never the absent key's 0.
                raw_cells = (
                    k_raw.get("history") if isinstance(k_raw, dict) else None) or []
                cells = [
                    c for c in raw_cells
                    if isinstance(c, dict) and isinstance(c.get("lag"), int)
                    and 1 <= c["lag"] <= max(HISTORY_LAGS)
                ]
                pot_entries = []
                for cell in cells:
                    lag = cell["lag"]
                    desc = (cell.get("desc")
                            if isinstance(cell.get("desc"), str)
                            else DEFAULT_HISTORY_DESCRIPTOR)
                    buy_pot = _ev_opt(pot_col("buy", lag, desc))
                    sell_pot = _ev_opt(pot_col("sell", lag, desc))
                    if buy_pot is None and sell_pot is None:
                        continue
                    if "weights" in cell and "buy" not in cell:
                        w_buy = w_sell = legacy_day_mean(cell.get("weights"))
                    else:
                        w_buy = _weight(cell.get("buy"))
                        w_sell = _weight(cell.get("sell"))
                    pot_entries.append([
                        lag,
                        desc,
                        None if buy_pot is None else round(buy_pot, 1),
                        w_buy,
                        None if sell_pot is None else round(sell_pot, 1),
                        w_sell,
                    ])
                if pot_entries:
                    kernel_data["pot"] = pot_entries
                    kernel_note += " · pot " + " ".join(
                        f"t-{lag}:{desc}[b {_fmt_pot(b)}×{wb:g} · s "
                        f"{_fmt_pot(s)}×{ws:g}]"
                        for lag, desc, b, wb, s, ws in pot_entries)
                # The continuous dims' evidence (written only when the
                # blend ran its continuous stage): one explicit entry per
                # LIVE dim — its score at the bar, its weight and the tilt
                # it added — then their weighted tilt and the factor it
                # applied to this decision's confidence. The dim list and
                # the weights come off the run's resolved kernel (the
                # config sourcing wrote it whole), the tilt off the dim's
                # OWN rule (``continuous.dim_tilt``: a curve dim
                # ``direction × weight × score``, the position dim its
                # LIGHT side only — ``weight × min(level, 0)``, a heavy
                # book adds nothing); the rounded score feeds both the
                # entry's score and its tilt — the evidence stays
                # self-consistent. The position dim's score is its level
                # at the fired bar only (None elsewhere); a curve dim with
                # no reading scores 0.
                # ``kernel_scale`` is the factor ACTUALLY applied (after
                # the gate-control clamp kept the fired decision inside
                # [threshold, 100]); the 1 ± tilt form is the fallback
                # for a frame blended before that column existed.
                tilt = _ev_opt("kernel_tilt")
                if tilt is not None:
                    scale = _ev_opt("kernel_scale")
                    if scale is None:
                        scale = 1.0 + (tilt if side == "BUY" else -tilt)
                    dims_raw = (
                        k_raw.get("continuous") if isinstance(k_raw, dict)
                        else None)
                    entries = []
                    if isinstance(dims_raw, list):
                        for dim in dims_raw:
                            if not isinstance(dim, dict) or not isinstance(
                                    dim.get("name"), str):
                                continue
                            spec = dim_of(dim["name"])
                            weight = _weight(dim.get("weight"))
                            if spec is None or weight <= 0.0:
                                continue
                            score = _ev_opt(score_col(dim["name"]))
                            no_reading = (
                                score is None and spec.rank_col is None)
                            shown = 0.0 if score is None else round(score, 2)
                            entries.append({
                                "name": dim["name"],
                                "score": None if no_reading else shown,
                                "weight": weight,
                                "tilt": (None if no_reading else round(
                                    dim_tilt(spec, weight, shown), 4)),
                            })
                    if entries:
                        kernel_data["continuous"] = entries
                    # The factor ACTUALLY applied to this decision's
                    # confidence — the evidence's own key since the
                    # per-dim entries replaced the former `today` face.
                    kernel_data["scale"] = round(scale, 4)
                    kernel_note += (f" · continuous tilt {tilt:+.2f} "
                                    f"×{scale:.2f}")

        mix_data = {
            "algos": contributions,
            "blended": blended,
            "netted": netted,
            "side": side,
        }
        if kernel_data:
            mix_data["kernel"] = kernel_data
        json_prefix = f"__MIX__{json.dumps(mix_data, ensure_ascii=False)}__"

        # Human-readable summary (shown in the cell, truncated with ellipsis).
        parts = []
        for c in contributions:
            parts.append(
                f"{c['a']} w={c['w']:.0%} c={c['c']:+.1f}→{c['n']:+.1f}"
            )
        label = f"MIXED {side}" + (" (netted)" if netted else "")
        human = (f"{label}: {', '.join(parts)} | Σ={blended:+.1f}"
                 f"{kernel_note}")
        return f"{json_prefix}{human}"

    # ------------------------------------------------------------------
    # Backtest — apply consolidated signals + run the execution engine
    # ------------------------------------------------------------------
    def run_backtest(
        self, df: pd.DataFrame, params: dict, sec_type: str, codes: list,
    ) -> List[Dict[str, Any]]:
        """Apply the consolidated signal, then run the signal-agnostic engine.

        The engine reads only ``signal_confidence`` (+ ``signal_value``) and
        the trading-layer keys in ``params``; it never reaches into
        algo-specific columns. ``signal_reason_fn`` is the collector's
        :meth:`build_signal_reason` so the reason text matches whatever
        algo(s) produced the signal.

        When ``params["fault_tolerance"] > 0``, a post-hoc stress pass runs
        after the baseline backtest (see :func:`run_ft_stress`). The baseline
        decisions are returned unchanged with ``ft_stressed_conf`` annotated.

        The two halves are public on their own — :meth:`apply_signals`
        then :meth:`backtest_signals` — so a study can read the blended
        ``signal_confidence`` between them (the kernel trainer keys its
        evaluation memo on it); this method is exactly their sum.
        """
        if not df.empty:
            df = self.apply_signals(df, params)
        return self.backtest_signals(df, params, sec_type, codes)

    def backtest_signals(
        self,
        df: pd.DataFrame,
        params: dict,
        sec_type: str,
        codes: list,
        *,
        signal_reason_fn: Optional[Callable] = None,
    ) -> List[Dict[str, Any]]:
        """The second half of :meth:`run_backtest`: dust-tune the blended
        ``signal_confidence`` the frame already carries, run the engine,
        and annotate the FT stress. ``signal_reason_fn`` defaults to this
        collector's :meth:`build_signal_reason`; a study passes its own
        (the reason text is per-decision overhead a search never reads)."""
        if not df.empty:
            # Base signal tuning (inherited by the mixed-mode collector):
            # zero out sub-threshold |signal_confidence| so dust trades
            # are ignored by the engine. Applied AFTER the kernel comb so
            # the threshold gates the FINAL consolidated signal
            # (param-driven, matching AlgoBase.run_backtest). BINARY algos
            # that consume no dust threshold (``DUST_FILTER`` False — the
            # oracle full-fidelity replay) skip the filter entirely; a
            # params ``conf_threshold`` is then inert.
            threshold = float(
                params.get("conf_threshold", SIGNAL_CONFIDENCE_THRESHOLD)
                or SIGNAL_CONFIDENCE_THRESHOLD
            )
            if getattr(self, "DUST_FILTER", True):
                df = tune_signals(df, threshold=threshold)
        reason_fn = signal_reason_fn or self.build_signal_reason
        # Engine params — binary algos that pin the holding gate
        # (``TUNES_MIN_HOLDING`` False — the oracle full-fidelity replay)
        # run the engine with ``min_holding_period`` = 1 so the SELL gate
        # never blocks a pivot exit; a stale trained row's tuned value is
        # overridden here. The copy keeps the caller's params dict
        # untouched. Mixed mode is unchanged.
        engine_params = params
        if self.is_binary and not getattr(
                self.primary_algo, "TUNES_MIN_HOLDING", True):
            engine_params = {**params, "min_holding_period": 1}
        decisions = _run_backtest_engine(
            df, engine_params, sec_type, codes,
            signal_reason_fn=reason_fn,
        )

        ft = float(params.get("fault_tolerance", 0) or 0)
        # ft_annotate=False (the trainer's statics) skips the post-hoc
        # stressed-conf ANNOTATION — per-trial overhead only in studies;
        # the engine's BUY-fill stress stays on regardless.
        if ft > 0 and decisions and params.get("ft_annotate", True):
            from strategy.factors_and_algos._algo.fault_tolerance import run_ft_stress
            decisions = run_ft_stress(
                self, df, params, sec_type, codes,
                baseline_decisions=decisions,
                signal_reason_fn=reason_fn,
            )
        return decisions

    def compute_daily_rows(self, code_df, decisions, anchor_price):
        """Delegate to the signal-agnostic engine helper."""
        return _compute_daily_rows(code_df, decisions, anchor_price)


__all__ = ["AlgoSignalCollector", "FamilySignalCache"]
