"""Policy-bound signal step (政策利率边界) — per ChinaBond yield series,
the yield's SPREAD TO THE POLICY LABEL rate, its trailing band state and
the episode-first hysteresis machine -> analysis.debt_policy_bound.

The band answers "upper/lower bound of the yields vs the policy rate"
(2026-12-06, user-directed NCD-vs-policy study after the MLF
retirement): P = the 7D OMO reverse-repo policy-rate step — the same
step construction the NCD-vs-policy gauge uses (the 7D operation days'
rate carried forward at most ``tender_carry_days``); from 2026-11-02
the PBoC's daily OVERNIGHT reverse repo (a fixed 1.25%, 公告[2026]第13号)
feeds the same observations, so P continues through the re-anchor. The
bound lines are P + q05/q95 of the PRIOR ``policy_bound_window``
sessions' spreads (point-in-time, % yield units — the FULL prior window
per the shipped rule, not the min_periods-truncated one);
``spread_rank`` is the spread's percentile rank inside the trailing
window (inclusive — the pandas rolling-rank semantics the study
measured, min 404 observed spreads).

THE MACHINE (refactored 2026-12-13 onto
temp_scripts/debt_policy_bound_density_study_2026-12-13.py — the
shipped Touch machine's stance alternation put 1.5 years between events
at 0.25-0.45 events/series/yr): the EPISODE-FIRST HYSTERESIS on the
rank — BUY the entry into the top zone (``policy_bound_entry_rank``,
one signal per episode with ``policy_bound_episode_k``-row memory),
graded DEEP when the entry opens at >= ``policy_bound_deep_rank``; SELL
the hysteresis exit when the rank falls back to
``policy_bound_exit_rank`` while held; the deep-test context marker
while held (a fresh press into the deep tier that is not an entry).
Measured: credit SP +4.09% (IS +4.00 / OOS +4.54, 4/5y, placebo +0.16)
vs the Touch's +3.14%; NCD 1.46 ev/y (was 0.42); MM-short credit 1.41
ev/y 5/5y positive years. TREASURY LEGS (curve 'cgb') FIRE NO EVENTS —
every CGB machine cell measured placebo-grade (the CGB spread to a
7-day policy rate is a duration premium, not a bound); their rows carry
the band/rank context only (stance/event NULL). ``event_rule`` rides
the static.label_dim 'debt_pb_rule' codes.

Study + ground truth: temp_scripts/debt_policy_bounds_stage{1,2,2b}_
2026-12-06.py (the anchor) + the density study (the machine). The
served UI renders THESE rows (2026-12-06 user-directed "update py
logic and sql, ui should do little computation").

Layout per cudf-dtypes: the registry frame is unwrapped ONCE into a
REAL DataFrame (the boundary), and everything downstream stays real
pandas/numba — the rank and the prior-window band quantiles are
WHOLE-FRAME grouped passes through the shared kernels
(``grouped_rolling_rank_pct`` / ``grouped_shift`` /
``grouped_rolling_quantile`` — both route to the disk-cached numba
CUDA/njit kernel at this frame size, bit-identical to pandas). The
policy step is ONE searchsorted gather over the sorted observation
days. The ONE per-series host core is the event machine (a causal
scalar loop — sequential state no kernel expresses) on arrays read off
the real frame; the output materializes through the REAL DataFrame ctor
and the (curve, tenor) strings join back from the registry's key list.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import (
    grouped_rolling_quantile,
    grouped_rolling_rank_pct,
    grouped_shift,
    host_array,
)
from _common.labels import ACTION_CODE, PB_RULE_CODE

from analysis.debt_analytics import config
from analysis.debt_analytics.data_definitions import POLICY_BOUND_OUT_COLUMNS
from analysis.debt_analytics.steps.roof_floor import build_yield_observation_frame

_DAY = "datetime64[D]"

_STANCE_BUY = int(ACTION_CODE["buy"])
_STANCE_SELL = int(ACTION_CODE["sell"])

_RULE_ENTRY = int(PB_RULE_CODE["band_entry"])
_RULE_ENTRY_DEEP = int(PB_RULE_CODE["band_entry_deep"])
_RULE_HYST_EXIT = int(PB_RULE_CODE["hyst_exit"])
_RULE_DEEP_TEST = int(PB_RULE_CODE["deep_test"])

_TREASURY_CURVE = "cgb"


class PolicyBoundStep:
    """Builds the analysis.debt_policy_bound frame from the same series
    registry the roof/floor step uses (the treasury curve + the 12
    credit curves at every published tenor) plus the 7D OMO observation
    frame."""

    def __init__(self, cfg: config.DebtAnalyticsConfig, curve: pd.DataFrame,
                 credit: pd.DataFrame, omo_7d: pd.DataFrame) -> None:
        self.cfg = cfg
        self.curve = curve
        self.credit = credit
        self.omo_7d = omo_7d

    def build(self) -> pd.DataFrame:
        obs, keys = build_yield_observation_frame(self.cfg, self.curve, self.credit)
        if obs.empty or not keys:
            return pd.DataFrame(columns=POLICY_BOUND_OUT_COLUMNS)
        cfg = self.cfg
        real_ctor = getattr(pd.DataFrame, "_fsproxy_slow", pd.DataFrame)

        # -- unwrap ONCE: the registry frame -> the real working frame ----
        s_code = host_array(obs["series_code"].to_numpy())
        s_days = host_array(obs["date"].to_numpy()).astype(_DAY)
        s_value = host_array(obs["value"].to_numpy(dtype=np.float64, na_value=np.nan))
        work = real_ctor({
            "series_code": np.asarray(s_code, dtype=np.int64),
            "date": s_days,
            "value": s_value,
        }).sort_values(["series_code", "date"]).reset_index(drop=True)

        # -- the policy step + the spread (one gather + elementwise) ------
        obs_days, obs_rates = self._observations()
        work_days = work["date"].to_numpy(dtype="datetime64[D]")
        work["_policy"] = self._step_rate(
            work_days, obs_days, obs_rates,
            np.timedelta64(cfg.tender_carry_days, "D"))
        work["spread_bp"] = (work["value"] - work["_policy"]) * 100.0

        # -- the rank + the PRIOR-window band quantiles (shared kernels) --
        w = cfg.policy_bound_window
        min_obs = cfg.policy_bound_min_obs
        work["spread_rank"] = grouped_rolling_rank_pct(
            work, "series_code", "spread_bp", w, min_obs)
        grouped_shift(work, "series_code", "spread_bp", "_spread_prev")
        work["_q05"] = grouped_rolling_quantile(
            work, "series_code", "_spread_prev", w, min_obs, 0.05)
        work["_q95"] = grouped_rolling_quantile(
            work, "series_code", "_spread_prev", w, min_obs, 0.95)

        # -- read the kernel outputs back (real frame -> host arrays) -----
        w_days = work["date"].to_numpy(dtype="datetime64[D]")
        w_code = work["series_code"].to_numpy(dtype=np.int64)
        w_value = work["value"].to_numpy(dtype=np.float64)
        w_policy = work["_policy"].to_numpy(dtype=np.float64)
        w_spread = work["spread_bp"].to_numpy(dtype=np.float64)
        w_rank = work["spread_rank"].to_numpy(dtype=np.float64)
        w_q05 = work["_q05"].to_numpy(dtype=np.float64)
        w_q95 = work["_q95"].to_numpy(dtype=np.float64)

        out_curve: list[str] = []
        out_tenor: list[int] = []
        out_date: list[np.ndarray] = []
        out_yield: list[np.ndarray] = []
        out_policy: list[np.ndarray] = []
        out_spread: list[np.ndarray] = []
        out_lower: list[np.ndarray] = []
        out_upper: list[np.ndarray] = []
        out_rank: list[np.ndarray] = []
        out_peak: list[np.ndarray] = []
        out_trough: list[np.ndarray] = []
        out_stance: list[np.ndarray] = []
        out_event: list[np.ndarray] = []
        out_rule: list[np.ndarray] = []

        n_series = len(keys)
        bounds = np.searchsorted(w_code, np.arange(n_series + 1))
        for code in range(n_series):
            lo, hi = bounds[code], bounds[code + 1]
            days_s = w_days[lo:hi]
            y = w_value[lo:hi]
            n = days_s.size
            if n == 0:
                continue
            p = w_policy[lo:hi]
            spread = w_spread[lo:hi]
            rank = w_rank[lo:hi]
            # The band reads the FULL prior window (504 slots, >= min_obs
            # finite spreads) — the kernels' min_periods alone would start
            # it at the first truncated window with enough observations;
            # mask the head off (the shipped rule).
            full = np.arange(n) >= w
            lower = np.where(full & np.isfinite(w_q05[lo:hi]) & np.isfinite(p),
                             p + w_q05[lo:hi] / 100.0, np.nan)
            upper = np.where(full & np.isfinite(w_q95[lo:hi]) & np.isfinite(p),
                             p + w_q95[lo:hi] / 100.0, np.nan)
            # The treasury legs carry the band/rank CONTEXT only — the
            # CGB machines measured placebo-grade in every grid cell (the
            # density study); the money-market / credit legs run the
            # episode-first hysteresis machine.
            fires_events = keys[code][0] != _TREASURY_CURVE
            peak, trough = self._context_gauges(
                rank, cfg.policy_bound_top_zone, cfg.policy_bound_floor_zone)
            if fires_events:
                stance, event, rule = self._event_machine(rank, cfg)
            else:
                stance = np.full(n, np.nan)
                event = np.full(n, np.nan)
                rule = np.full(n, np.nan)

            keep = np.isfinite(y)
            out_curve.extend([keys[code][0]] * int(keep.sum()))
            out_tenor.extend([keys[code][1]] * int(keep.sum()))
            out_date.append(days_s[keep])
            out_yield.append(y[keep])
            out_policy.append(p[keep])
            out_spread.append(spread[keep])
            out_lower.append(lower[keep])
            out_upper.append(upper[keep])
            out_rank.append(rank[keep])
            out_peak.append(peak[keep])
            out_trough.append(trough[keep])
            out_stance.append(stance[keep])
            out_event.append(event[keep])
            out_rule.append(rule[keep])

        frame = real_ctor({
            "curve": out_curve,
            "tenor": np.asarray(out_tenor, dtype=np.int64),
            "date": np.concatenate(out_date) if out_date else np.empty(0, dtype=_DAY),
            "yield_pct": np.concatenate(out_yield) if out_yield else np.empty(0),
            "policy_rate": np.concatenate(out_policy) if out_policy else np.empty(0),
            "spread_bp": np.concatenate(out_spread) if out_spread else np.empty(0),
            "band_lower_pct": np.concatenate(out_lower) if out_lower else np.empty(0),
            "band_upper_pct": np.concatenate(out_upper) if out_upper else np.empty(0),
            "spread_rank": np.concatenate(out_rank) if out_rank else np.empty(0),
            "zone_top_peak_rank": np.concatenate(out_peak) if out_peak else np.empty(0),
            "zone_floor_trough_rank": np.concatenate(out_trough) if out_trough else np.empty(0),
            "stance": np.concatenate(out_stance) if out_stance else np.empty(0),
            "event_action": np.concatenate(out_event) if out_event else np.empty(0),
            "event_rule": np.concatenate(out_rule) if out_rule else np.empty(0),
        })
        return frame.sort_values(["curve", "tenor", "date"]).reset_index(drop=True)

    # -- the host cores ----------------------------------------------------

    def _observations(self) -> tuple[np.ndarray, np.ndarray]:
        """The 7D OMO policy rate's observation days and rates (sorted,
        NaN rates dropped) — the same observation set the NCD-vs-policy
        gauge steps over (the 7D leg; from 2026-11-02 the daily overnight
        operation's fixed rate rides the same columns)."""
        if self.omo_7d.empty:
            return np.empty(0, dtype=_DAY), np.empty(0, dtype=np.float64)
        days = host_array(self.omo_7d["date"].to_numpy()).astype(_DAY)
        rates = host_array(
            self.omo_7d["omo_rate_7d"].to_numpy(dtype=np.float64, na_value=np.nan))
        keep = np.isfinite(rates)
        days, rates = days[keep], rates[keep]
        order = np.argsort(days, kind="stable")
        return days[order], rates[order]

    @staticmethod
    def _step_rate(days: np.ndarray, obs_days: np.ndarray, obs_rates: np.ndarray,
                   carry: np.timedelta64) -> np.ndarray:
        """The latest observation on or before each session day, NULL
        where there is none or it is older than the carry horizon (the
        NCD-vs-policy gauge's step semantics)."""
        if obs_days.size == 0:
            return np.full(days.size, np.nan)
        last = np.searchsorted(obs_days, days, side="right") - 1
        has = last >= 0
        picked = np.where(has, last, 0)
        age = days - obs_days[picked]
        return np.where(has & (age <= carry), obs_rates[picked], np.nan)

    @staticmethod
    def _context_gauges(rank: np.ndarray, top_zone: float,
                        floor_zone: float) -> tuple[np.ndarray, np.ndarray]:
        """The zone-run context gauges every series carries (the panel's
        Extreme evidence): each top-zone run's peak rank and each floor
        run's trough rank. Purely descriptive — no machine state."""
        n = rank.size
        peak = np.full(n, np.nan)
        trough = np.full(n, np.nan)
        prev_top = False
        prev_floor = False
        run_peak: float | None = None
        run_trough: float | None = None
        for i in range(n):
            rk = rank[i]
            finite = np.isfinite(rk)
            in_top = finite and rk >= top_zone
            in_floor = finite and rk <= floor_zone
            if in_top:
                run_peak = float(rk) if run_peak is None else max(run_peak, float(rk))
            elif not prev_top:
                run_peak = None
            if in_floor:
                run_trough = float(rk) if run_trough is None else min(run_trough, float(rk))
            elif not prev_floor:
                run_trough = None
            if run_peak is not None:
                peak[i] = run_peak
            if run_trough is not None:
                trough[i] = run_trough
            prev_top = in_top
            prev_floor = in_floor
        return peak, trough

    @staticmethod
    def _event_machine(rank: np.ndarray, cfg: config.DebtAnalyticsConfig
                       ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """The episode-first HYSTERESIS machine on the rank (the density
        study's measured winner): BUY the entry into the top zone
        (``policy_bound_entry_rank``, one signal per episode — a
        re-qualification within ``policy_bound_episode_k`` rows of the
        previous top-zone day is the same episode), graded
        ``band_entry_deep`` when the entry opens at >=
        ``policy_bound_deep_rank``; SELL the hysteresis exit when the
        rank falls back to ``policy_bound_exit_rank`` while held; the
        ``deep_test`` context marker fires on a fresh press into the
        deep tier while ALREADY held (never on an entry day — the entry's
        own tier records that). The stance is the machine state
        (buy = held / sell = flat) from ``policy_bound_warmup_rows``.
        Strictly causal — the triggers read today's rank only."""
        n = rank.size
        stance = np.full(n, np.nan)
        event = np.full(n, np.nan)
        rule = np.full(n, np.nan)
        entry_rank = cfg.policy_bound_entry_rank
        exit_rank = cfg.policy_bound_exit_rank
        deep_rank = cfg.policy_bound_deep_rank
        k = cfg.policy_bound_episode_k
        warmup = cfg.policy_bound_warmup_rows
        cur = _STANCE_SELL
        held = False
        last_top = -10 ** 9   # the entry mask's episode memory
        last_deep = -10 ** 9
        for i in range(n):
            rk = rank[i]
            finite = np.isfinite(rk)
            if i == warmup:
                cur = _STANCE_SELL
            if i >= warmup and finite:
                if held and rk <= exit_rank:
                    held = False
                    cur = _STANCE_SELL
                    event[i] = _STANCE_SELL
                    rule[i] = _RULE_HYST_EXIT
                elif not held and rk >= entry_rank and i - last_top > k:
                    held = True
                    cur = _STANCE_BUY
                    event[i] = _STANCE_BUY
                    rule[i] = _RULE_ENTRY_DEEP if rk >= deep_rank else _RULE_ENTRY
                elif held and rk >= deep_rank and i - last_deep > k:
                    event[i] = _STANCE_BUY
                    rule[i] = _RULE_DEEP_TEST
            # today's mask days join the episode memories AFTER the
            # triggers (a re-touch tomorrow is within K of today)
            if finite and rk >= entry_rank:
                last_top = i
            if finite and rk >= deep_rank:
                last_deep = i
            if i >= warmup:
                stance[i] = cur
        return stance, event, rule
