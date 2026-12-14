"""KernelPipeline — the ONLY orchestrator of the convolution-kernel comb.

Stage order on the unified mixed frame's ``sig_<family>`` columns
(the frame MUST be sorted by (code, date) — the collector's merge
guarantees it):

    (1) GATE KERNEL   — ``gate_raw = Σ_f g_f·sig_f[t] / Σ_f g_f`` (the
                        families' weighted AVERAGE, NaN→0 — the engine
                        sizes a BUY by the confidence, so the average
                        keeps a 1-of-N event small and the neutral gate
                        reproduces the equal-weight blend). A TODAY-ONLY
                        family (the custom rules) rides the gate like
                        any family.
    (2) HISTORY       — the five 1-D lag kernels (t-1 .. t-5):
        KERNELS         ``hist_raw = Σ_lag Σ_f h·sig_f[t-lag] / Σ h``
                        (normalized the same way; the first ``lag`` bars
                        of each code read 0). The history may carry a
                        value on any bar but NEVER triggers an action
                        alone. A today-only family is never a lag input.
    (3) THE DECISION  — THE GATE ALONE TRIGGERS: a bar fires iff
                        ``|gate_raw| >= conf_threshold`` (the blend's
                        dust threshold — the gate's own verdict, taken
                        BEFORE any amplification). On a fired bar the
                        history AMPLIFIES when it agrees with the gate's
                        side (or is 0):
                        ``conf = clip(gate_raw + amplify·hist_raw,
                        -100, 100)``
                        and the gate NULLIFIES it when it disagrees:
                        ``conf = gate_raw``. A non-fired bar carries
                        ``conf = 0`` whatever the history says (its
                        value is still on the evidence columns).
    (4) TODAY KERNELS — valuation, risk, position (2026-12-13,
        KERNELS         user-directed "only Today"): each reads TODAY
                        only and turns its own state into a signed TILT
                        scaled by its weight — positive = favours
                        holding. A FIRED decision is scaled by
                        ``1 + tilt`` for a BUY and ``1 - tilt`` for a
                        SELL, clamped to ``[conf_threshold, 100]`` on
                        the gate's own side.

GATE CONTROL / AMPLIFICATION-ONLY (2026-12-14, user-directed "the gate
kernel has the ultimate control over if a signal should be triggered, so
that all valuation, risk and position new kernel sit behind the gate
more as signal amplification rather than trigger"). The comb keeps four
invariants on every bar:

  I1  the trigger is the gate's own — a signal fires iff
      ``|gate_raw| >= conf_threshold``; no history weight, amplification
      or today kernel can create a trigger on a bar the gate did not
      fire (the pre-2026-12-14 blend tested ``gate_raw != 0`` and left
      the dust threshold to ``tune_signals`` on the FINAL confidence, so
      an agreeing history or a cheap/risk-free reading could lift a
      sub-threshold gate into a trade);
  I2  a fired gate always trades — the amplifiers never cancel one (the
      today kernels' clamp keeps the confidence at or above
      ``conf_threshold``; they used to floor at 0 and veto);
  I3  no amplifier flips the side — the confidence keeps the gate's
      sign;
  I4  amplification is magnitude only — every kernel's whole effect is
      the size of a decision the gate already made.

The three tilts:

    valuation  ``+ w · cheapness`` — the valuation curve's own-history
               rank mapped to [-1, 1] (+1 = cheapest): cheap encourages
               the BUY, discourages the SELL; dear the other way.
    risk       ``- w · risk`` — the risk curve's own-history rank mapped
               to [-1, 1] (+1 = the curve's risk end): higher risk
               discourages the BUY, encourages the SELL.
    position   ``- w · level`` — the strategy's own rolling position
               (``_kernel.position.PositionTrack``) mapped to [-1, 1]
               (-1 = empty, +1 = full): a low position encourages the
               BUY and discourages the SELL; a high one discourages the
               BUY and encourages the SELL.

All three at weight 0 (the default) = inert: stage (4) does not run and
the blend is bit-identical to the pre-2026-12-13 kernel comb.

Evidence columns written for the reason builder / UI (the engine never
reads them): ``kernel_gate`` / ``kernel_hist`` (the two raw scores) and
``kernel_state`` (smallint: 0 inactive / 1 gate-only / 2 amplify /
3 nullify — the ``_kernel.data_definitions`` codes); on the today path
also ``kernel_val`` / ``kernel_risk`` / ``kernel_pos`` (each kernel's
score at the bar), ``kernel_tilt`` (their weighted sum) and
``kernel_scale`` (the factor ACTUALLY applied to the fired decision —
``|conf| / |base|``, after the clamp). The per-family ``algo_w_<family>``
share columns carry each family's gate share for the collector's
``__MIX__`` reason.

This module imports siblings only — never the engine, never the DB.
The collector calls :meth:`KernelPipeline.blend`.

cudf note (cudf-dtypes): ONE whole-frame HOST core. The inputs unwrap
once via ``host_array`` (:class:`_SignalColumns`), the gate / history /
decision / today arithmetic runs as plain float64 numpy in the SAME
operation order the former per-column pandas expressions used (IEEE
elementwise ops — bit-identical to the pandas path on either backend),
and each result column materializes once. Why host: the trainer blends
the SAME small frames a few hundred times per study, and under the
cudf.pandas proxy every one of the ~200 small column operations paid a
dispatch + a fallback log line (234 ms per blend on a 1,350-row frame,
2026-12-14 probe) — the frames sit far below the router's GPU breakeven
(``groupby_shift`` 318k rows), so nothing of it ran on the GPU anyway.
The position kernel's sequential state recursion is a ``@cached_njit``
core (``position.py`` documents the boundary — the FMA rule keeps
recursive float chains off the CUDA target).
"""
from __future__ import annotations

from typing import Dict, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from _common.df_utils import host_array, safe_columns

from strategy.factors_and_algos._algo.tuning import (
    SIGNAL_CONFIDENCE_THRESHOLD,
)
from strategy.factors_and_algos._kernel.config import KernelParams
from strategy.factors_and_algos._kernel.data_definitions import (
    STATE_AMPLIFY,
    STATE_GATE,
    STATE_NULLIFY,
)
from strategy.factors_and_algos._kernel.fetch import (
    RISK_RANK_COL,
    VALUATION_RANK_COL,
)
from strategy.factors_and_algos._kernel.position import PositionTrack
from strategy.factors_and_algos._kernel.sources import KernelSources

#: History scores below this magnitude read as zero (float dust around
#: an exactly-empty history).
_HIST_EPS: float = 1e-12

#: Evidence rounding of the today-kernel columns (the reason JSON reads
#: them at 2 dp).
_EVIDENCE_DP: int = 4


def _default_min_holding_period() -> int:
    """The strategy's own SELL gate when a caller names none (the
    collector always passes the run's value; the default is the
    trading-layer constant)."""
    from strategy.singleton_trading import STRATEGY_PARAMS

    return int(STRATEGY_PARAMS["min_holding_period"])


def _lagged(x: np.ndarray, lag: int, code_ids: np.ndarray) -> np.ndarray:
    """``x`` shifted ``lag`` rows down WITHIN each code (the per-code
    grouped shift the lag kernels read): the first ``lag`` bars of a
    code read 0 (a NaN shift filled with 0). ``code_ids`` is the
    frame's contiguous int group id per row — a lagged row counts only
    when its source row belongs to the same code."""
    n = x.shape[0]
    out = np.zeros(n, dtype=np.float64)
    if lag < n:
        same = code_ids[lag:] == code_ids[:-lag]
        out[lag:][same] = x[:-lag][same]
    return out


class _SignalColumns:
    """The blend's inputs unwrapped ONCE (the pandas → numpy boundary):
    each family's ``sig_<family>`` column as a raw float64 host array
    with NaN → 0 (the ``fillna(0.0)`` the former pandas terms applied),
    plus the frame's contiguous per-code group ids."""

    __slots__ = ("_df", "_columns", "_cache", "code_ids")

    def __init__(self, df: pd.DataFrame, columns) -> None:
        self._df = df
        self._columns = columns
        self._cache: Dict[str, np.ndarray] = {}
        self.code_ids = (
            PositionTrack.code_ids_of(df) if len(df) else np.zeros(0, np.int32))

    def sig(self, family: str) -> np.ndarray:
        arr = self._cache.get(family)
        if arr is None:
            raw = host_array(self._df[f"sig_{family}"]).astype(
                np.float64, copy=False)
            arr = np.where(np.isnan(raw), 0.0, raw)
            self._cache[family] = arr
        return arr


class KernelPipeline:
    """Applies the configured kernels and writes the consolidated
    ``signal_confidence``. One instance per blend call (stateless).

    ``sources`` names the valuation / risk curves the fetched frame
    carries (the collector's fetch — ``_kernel.sources.KernelSources``);
    a today kernel whose curve was not fetched, or is not the one it
    names, reads neutral for the whole blend."""

    def __init__(self, cfg: KernelParams,
                 sources: Optional[KernelSources] = None) -> None:
        self.cfg = cfg
        self.sources = sources

    # ------------------------------------------------------------------
    def blend(
        self,
        df: pd.DataFrame,
        families: Sequence[str],
        *,
        conf_threshold: float = SIGNAL_CONFIDENCE_THRESHOLD,
        min_holding_period: Optional[int] = None,
    ) -> pd.DataFrame:
        """Blend the per-family columns through the kernels and return
        the frame carrying ``signal_confidence`` / ``signal_value`` /
        ``kernel_*`` evidence / ``algo_w_<family>`` (the raw
        ``sig_<family>`` columns stay on the frame — the collector
        renames them to ``algo_conf_<family>`` for the reason builder).

        The frame must be sorted by (code, date): the lag kernels read
        ``sig_<family>`` at t-lag through per-code shifts.
        ``conf_threshold`` / ``min_holding_period`` are the engine's
        own gates — the threshold is the TRIGGER test on the gate (and
        the floor the amplifiers keep), and the position kernel's book
        mirrors both, so the state it reads is the position the engine
        holds."""
        families = list(families)
        threshold = float(conf_threshold)
        columns = safe_columns(df)
        n = len(df)
        signals = _SignalColumns(df, columns)

        # (1) the gate kernel — today's weighted signal, NORMALIZED by the
        # gate's own weight total (a weighted AVERAGE of the families'
        # signals — the comb blend's semantics: the engine sizes a BUY by
        # the confidence, so an unnormalized sum would fire a 1-of-N
        # families event at full size; the neutral kernel must reproduce
        # the equal-weight blend exactly).
        gate_weights = self.cfg.gate_weights_of(families)
        gate_total = float(sum(gate_weights.values()))
        gate_raw = None
        for fam in families:
            w = gate_weights[fam]
            if w != 0.0:
                term = w * signals.sig(fam)
                gate_raw = term if gate_raw is None else gate_raw + term
        if gate_raw is None or gate_total <= 0.0:
            gate_raw = np.zeros(n, dtype=np.float64)
        else:
            gate_raw = np.clip(gate_raw / gate_total, -100.0, 100.0)

        # (2) the history kernels — per-code lagged signals, normalized
        # by the history's own weight total the same way.
        hist_raw = None
        hist_total = 0.0
        for lag, lag_weights in sorted(
                self.cfg.lag_weights_of(families).items()):
            for fam, w in lag_weights.items():
                hist_total += w
                term = w * _lagged(signals.sig(fam), lag, signals.code_ids)
                hist_raw = term if hist_raw is None else hist_raw + term
        if hist_raw is None or hist_total <= 0.0:
            hist_raw = np.zeros(n, dtype=np.float64)
        else:
            hist_raw = hist_raw / hist_total

        # (3) the decision — the gate alone triggers (I1); on a fired
        # bar the history amplifies / is nullified.
        fired = (
            (np.abs(gate_raw) >= threshold) if threshold > 0.0
            else (gate_raw != 0.0)
        )
        hist_nonzero = np.abs(hist_raw) > _HIST_EPS
        agree = (
            (((hist_raw > 0.0) & (gate_raw > 0.0))
             | ((hist_raw < 0.0) & (gate_raw < 0.0)))
            & hist_nonzero
        ) | ~hist_nonzero
        amplified = np.clip(
            gate_raw + self.cfg.amplify * hist_raw, -100.0, 100.0)
        conf = np.where(agree, amplified, gate_raw)   # disagree → gate alone
        conf = np.where(fired, conf, 0.0)             # not fired → no action

        state = (fired.astype(float) * float(STATE_GATE)
                 + (fired & hist_nonzero & agree).astype(float)
                 * float(STATE_AMPLIFY - STATE_GATE)
                 + (fired & hist_nonzero & ~agree).astype(float)
                 * float(STATE_NULLIFY - STATE_GATE))

        # (4) the today kernels — inert at weight 0 (the default): the
        # confidence above is the final one, bit-identical to the kernel
        # comb before the today kernels landed.
        if self.cfg.has_today_kernels():
            conf, scale = self._scale_today(
                df, columns, signals, conf, threshold=threshold,
                min_holding_period=min_holding_period)
            df["kernel_scale"] = scale

        df["signal_confidence"] = conf
        df["signal_value"] = np.abs(conf)
        df["kernel_gate"] = np.round(gate_raw, _EVIDENCE_DP)
        df["kernel_hist"] = np.round(hist_raw, _EVIDENCE_DP)
        df["kernel_state"] = state

        # The gate share per family — the __MIX__ contribution weights.
        total = float(sum(gate_weights.values()))
        for fam in families:
            df[f"algo_w_{fam}"] = (
                gate_weights[fam] / total) if total > 0.0 else 0.0
        return df

    # ------------------------------------------------------------------
    def _cheapness(self, df: pd.DataFrame, columns) -> Optional[np.ndarray]:
        """The valuation score at the bar, [-1, 1] (+1 = cheapest): the
        fetched curve's own-history rank with its cheap end mapped high.
        None when the valuation kernel is inert or its curve was not
        fetched (neutral)."""
        cfg = self.cfg
        sources = self.sources
        if (cfg.valuation.weight <= 0.0 or sources is None
                or not sources.valuation_is(cfg, sources.sec_type)
                or VALUATION_RANK_COL not in columns):
            return None
        rank = host_array(df[VALUATION_RANK_COL]).astype(np.float64, copy=False)
        score = (2.0 * rank - 1.0) if sources.high_is_cheap(
            sources.valuation_type) else (1.0 - 2.0 * rank)
        return np.clip(np.where(np.isnan(score), 0.0, score), -1.0, 1.0)

    def _risk(self, df: pd.DataFrame, columns) -> Optional[np.ndarray]:
        """The risk score at the bar, [-1, 1] (+1 = the curve's risk
        end): the fetched risk curve's own-history rank. None when the
        risk kernel is inert or its curve was not fetched (neutral)."""
        cfg = self.cfg
        sources = self.sources
        if (cfg.risk.weight <= 0.0 or sources is None
                or not sources.risk_is(cfg, sources.sec_type)
                or RISK_RANK_COL not in columns):
            return None
        score = 2.0 * host_array(df[RISK_RANK_COL]).astype(
            np.float64, copy=False) - 1.0
        return np.clip(np.where(np.isnan(score), 0.0, score), -1.0, 1.0)

    @staticmethod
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

    def _scale_today(
        self,
        df: pd.DataFrame,
        columns,
        signals: _SignalColumns,
        base: np.ndarray,
        *,
        threshold: float,
        min_holding_period: Optional[int],
    ) -> Tuple[np.ndarray, np.ndarray]:
        """Stage (4): apply the today kernels to the gate/history
        decision ``base`` (non-zero on the fired bars only) and write
        their evidence columns. Returns ``(confidence, scale)`` — the
        scaled confidence per row and the factor actually applied to
        each fired decision (0 elsewhere)."""
        cfg = self.cfg
        n = base.shape[0]
        cheapness = self._cheapness(df, columns)
        risk = self._risk(df, columns)

        tilt = None
        if cheapness is not None:
            tilt = cfg.valuation.weight * cheapness
        if risk is not None:
            risk_tilt = -cfg.risk.weight * risk
            tilt = risk_tilt if tilt is None else tilt + risk_tilt
        if tilt is None:
            tilt = np.zeros(n, dtype=np.float64)
        df["kernel_val"] = np.round(
            cheapness if cheapness is not None else np.zeros(n), _EVIDENCE_DP)
        df["kernel_risk"] = np.round(
            risk if risk is not None else np.zeros(n), _EVIDENCE_DP)

        if cfg.position.weight > 0.0:
            if min_holding_period is None:
                min_holding_period = _default_min_holding_period()
            tilt, level, confidence = PositionTrack(
                cfg.position.weight, cfg.position.window,
            ).run_arrays(
                base, tilt,
                PositionTrack.tradable_mask(df), signals.code_ids,
                conf_threshold=threshold,
                min_holding_period=min_holding_period,
            )
            df["kernel_pos"] = level
        else:
            scaled = np.clip(base * (1.0 + self._sign(base) * tilt),
                             -100.0, 100.0)
            confidence = self._clamp_to_gate(base, scaled, threshold)
        df["kernel_tilt"] = np.round(tilt, _EVIDENCE_DP)

        fired = base != 0.0
        scale = np.zeros(n, dtype=np.float64)
        scale[fired] = np.abs(confidence[fired]) / np.abs(base[fired])
        return confidence, np.round(scale, _EVIDENCE_DP)

    @staticmethod
    def _sign(base: np.ndarray) -> np.ndarray:
        """+1 / -1 / 0 per row — the gate's side of a fired decision."""
        return (base > 0.0).astype(np.float64) - (base < 0.0).astype(np.float64)


__all__ = ["KernelPipeline"]
