"""Stock-bond see-saw signal step (股债跷跷板) — per ChinaBond yield
series, the see-saw rule classes the studies measured -> analysis.
debt_seesaw_signal.

2026-12-07, user-directed "study Stock-Bond See-Saw and implement it
to analysis signal short term tech to debt and reversely non-debt as
new signal rules": the EQUITY side of the see-saw is the
analysis_signals `seesaw` family (the flight-to-quality wash); THIS
step is the DEBT side — the bond's own signals on the Short-Term Movs
debt panel, the PolicyBoundStep precedent (the computation lives in
the pipeline, the UI renders). REFACTORED 2026-12-13 onto
temp_scripts/debt_seesaw_density_study_2026-12-13.py (the shipped
pair fired ~1.1 events/series/yr with the BUY structurally
once-per-cycle) — the rule classes per series (event_rule rides the
static.label_dim 'debt_ss_rule' codes):

  BUY  (action 0) high_turn — the yield back inside its point-in-time
       trailing-year band (the prior-252 10/90 pct, shifted one row —
       no look-ahead) after >= high_streak_run (3) rows above it
       (+0.134%/event t+19.8 hit 91.3%, 0.73 ev/y); high_turn_deep
       GRADES the same day when the ended streak was >= 5 rows above
       the 5/95 band (+0.177% hit 93.6% — the shipped rule's
       population as a subset); high_turn_120 — the same turn on the
       trailing-120 quarter band (+0.130% t+24.4, 1.53 ev/y, every
       year 2020-26 positive).
  SELL (action 1) blowoff_floor — the DRIVER's equity blow-off (the
       equity flagship's Wilder RSI past its own shifted trailing
       top-tail bar, config ``seesaw_signal_driver_code`` 沪深300)
       episode-first with ``seesaw_signal_sell_episode_k`` memory on
       the joint condition (per-event −0.180% t−9.2 vs the K=1
       restarts' −0.058) while ``yield_pos`` <= ``floor_pos`` (the
       bottom-third trailing-year zone) AND the see-saw gate is on
       (c120 > ``seesaw_signal_seesaw_gate`` — every tier measures
       stronger with it, the 2026-12-07 round-2 placebo reproduced).
  HONEST NEGATIVES (measured 2026-12-13, not shipped): the deep-floor
  SELL grade (dlo <= +10bp) is WEAKER than its parent under K=5 + the
  gate (−0.114% vs −0.180% — the sub-tier adds no information; the
  event's own yield_dlo_bp carries the floor context); the driver
  SURGE tier (20-row return >= 2σ x floor) is a 2026 loser (+0.128%
  per event — the bond rallies after); the c120 > +0.3 股债双牛 guard
  adds nothing on the composed stance (+1.98 vs +2.01); the
  flight-to-quality bond BUY stays rejected (the 2026-12-07 study).

stance = the last event's action (NULL before the first event — the
type makes no default claim; the axiom's low-yield sell is the SELL
rule's zone, never a standing short). The driver's RSI/bar/blow-off
state ride every row (the panel's live logic state line); the
``band_hi_pct`` column carries the REGULAR band's high (the prior-252
10/90 band's 90th pct — the rule's own bar).

Layout per cudf-dtypes: the registry + driver frames are unwrapped
ONCE into REAL DataFrames (the boundary); the driver's RSI rides the
shared analysis.trends kernel on its real frame; every series-level
gauge is a host-numpy pass over the series' own slices (rolling min/
max/quantile + the running-sum corr — cuDF has no rolling().corr());
the ONE per-series host core is the event machine (a causal scalar
loop — sequential state no kernel expresses). The output materializes
through the REAL DataFrame ctor; the (curve, tenor) strings join back
from the registry's key list.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import (
    grouped_rolling_quantile,
    grouped_shift,
    host_array,
)
from _common.labels import ACTION_CODE, SS_RULE_CODE

from analysis.debt_analytics import config
from analysis.debt_analytics.data_definitions import (
    SEESAW_SIGNAL_OUT_COLUMNS,
)
from analysis.debt_analytics.steps.roof_floor import (
    build_yield_observation_frame,
)
from analysis.trends.trend_state import _wilder_rsi

_DAY = "datetime64[D]"

_ACTION_BUY = int(ACTION_CODE["buy"])
_ACTION_SELL = int(ACTION_CODE["sell"])

_RULE_HIGH_TURN = int(SS_RULE_CODE["high_turn"])
_RULE_HIGH_TURN_DEEP = int(SS_RULE_CODE["high_turn_deep"])
_RULE_HIGH_TURN_120 = int(SS_RULE_CODE["high_turn_120"])
_RULE_BLOWOFF_FLOOR = int(SS_RULE_CODE["blowoff_floor"])


class SeesawSignalStep:
    """Builds the analysis.debt_seesaw_signal frame from the same
    series registry the roof/floor step uses (the treasury curve + the
    credit curves at every published tenor) plus the DRIVER index's
    close series (config ``seesaw_signal_driver_code``)."""

    def __init__(self, cfg: config.DebtAnalyticsConfig, curve: pd.DataFrame,
                 credit: pd.DataFrame, driver_close: pd.DataFrame) -> None:
        self.cfg = cfg
        self.curve = curve
        self.credit = credit
        self.driver_close = driver_close

    def build(self) -> pd.DataFrame:
        obs, keys = build_yield_observation_frame(self.cfg, self.curve,
                                                  self.credit)
        driver = self._driver_gauges()
        if obs.empty or not keys or driver is None:
            return pd.DataFrame(columns=SEESAW_SIGNAL_OUT_COLUMNS)
        cfg = self.cfg
        real_ctor = getattr(pd.DataFrame, "_fsproxy_slow", pd.DataFrame)

        # -- unwrap ONCE: the registry frame -> the real working frame ----
        s_code = host_array(obs["series_code"].to_numpy())
        s_days = host_array(obs["date"].to_numpy()).astype(_DAY)
        s_value = host_array(obs["value"].to_numpy(dtype=np.float64,
                                                   na_value=np.nan))
        work = real_ctor({
            "series_code": np.asarray(s_code, dtype=np.int64),
            "date": s_days,
            "value": s_value,
        }).sort_values(["series_code", "date"]).reset_index(drop=True)
        w_code = work["series_code"].to_numpy(dtype=np.int64)
        w_days = work["date"].to_numpy(dtype="datetime64[D]")
        w_value = work["value"].to_numpy(dtype=np.float64)

        out_curve: list[str] = []
        out_tenor: list[int] = []
        out_date: list[np.ndarray] = []
        out_yield: list[np.ndarray] = []
        out_driver_rsi: list[np.ndarray] = []
        out_driver_bar: list[np.ndarray] = []
        out_blowoff: list[np.ndarray] = []
        out_c60: list[np.ndarray] = []
        out_c120: list[np.ndarray] = []
        out_pos: list[np.ndarray] = []
        out_dlo: list[np.ndarray] = []
        out_band_hi: list[np.ndarray] = []
        out_hi_streak: list[np.ndarray] = []
        out_high_run: list[np.ndarray] = []
        out_hi_turn: list[np.ndarray] = []
        out_stance: list[np.ndarray] = []
        out_event: list[np.ndarray] = []
        out_rule: list[np.ndarray] = []

        n_series = len(keys)
        bounds = np.searchsorted(w_code, np.arange(n_series + 1))
        for code in range(n_series):
            lo, hi = bounds[code], bounds[code + 1]
            days_s = w_days[lo:hi]
            y = w_value[lo:hi]
            if days_s.size == 0:
                continue
            g = self._series_gauges(days_s, y, driver)
            stance, event, rule = self._event_machine(g, cfg)
            keep = np.isfinite(y)
            out_curve.extend([keys[code][0]] * int(keep.sum()))
            out_tenor.extend([keys[code][1]] * int(keep.sum()))
            out_date.append(days_s[keep])
            out_yield.append(y[keep])
            out_driver_rsi.append(g["rsi"][keep])
            out_driver_bar.append(g["bar"][keep])
            out_blowoff.append(g["blowoff"][keep])
            out_c60.append(g["c60"][keep])
            out_c120.append(g["c120"][keep])
            out_pos.append(g["pos"][keep])
            out_dlo.append(g["dlo"][keep])
            out_band_hi.append(g["band_hi"][keep])
            out_hi_streak.append(g["hi_streak"][keep])
            out_high_run.append(g["high_run"][keep])
            out_hi_turn.append(g["hi_turn"][keep])
            out_stance.append(stance[keep])
            out_event.append(event[keep])
            out_rule.append(rule[keep])

        frame = real_ctor({
            "curve": out_curve,
            "tenor": np.asarray(out_tenor, dtype=np.int64),
            "date": np.concatenate(out_date) if out_date else np.empty(0, dtype=_DAY),
            "yield_pct": np.concatenate(out_yield) if out_yield else np.empty(0),
            "driver_code": [cfg.seesaw_signal_driver_code] * int(
                sum(a.size for a in out_yield)) if out_yield else [],
            "driver_rsi": np.concatenate(out_driver_rsi) if out_driver_rsi else np.empty(0),
            "driver_rsi_bar": np.concatenate(out_driver_bar) if out_driver_bar else np.empty(0),
            "driver_blowoff": np.concatenate(out_blowoff).astype(np.int64)
            if out_blowoff else np.empty(0, dtype=np.int64),
            "seesaw_c60": np.concatenate(out_c60) if out_c60 else np.empty(0),
            "seesaw_c120": np.concatenate(out_c120) if out_c120 else np.empty(0),
            "yield_pos": np.concatenate(out_pos) if out_pos else np.empty(0),
            "yield_dlo_bp": np.concatenate(out_dlo) if out_dlo else np.empty(0),
            "band_hi_pct": np.concatenate(out_band_hi) if out_band_hi else np.empty(0),
            "hi_streak": np.concatenate(out_hi_streak).astype(np.int64)
            if out_hi_streak else np.empty(0, dtype=np.int64),
            "high_run": np.concatenate(out_high_run) if out_high_run else np.empty(0),
            "hi_turn": np.concatenate(out_hi_turn).astype(np.int64)
            if out_hi_turn else np.empty(0, dtype=np.int64),
            "stance": np.concatenate(out_stance) if out_stance else np.empty(0),
            "event_action": np.concatenate(out_event) if out_event else np.empty(0),
            "event_rule": np.concatenate(out_rule) if out_rule else np.empty(0),
        })
        return frame.sort_values(["curve", "tenor", "date"]) \
            .reset_index(drop=True)

    # -- the host cores ----------------------------------------------------

    def _driver_gauges(self) -> dict[str, np.ndarray] | None:
        """The DRIVER's (date, ret %, rsi, bar, blowoff) arrays on its
        own traded rows: the Wilder RSI through the shared
        analysis.trends kernel (ONE RSI construction in the repo) on
        its real frame, the top-tail bar the mov_rsi convention
        (trailing quantile, shifted one row), the blow-off the RSI
        past that bar. ``ret`` is the driver's own daily return in %
        (the see-saw gauge's equity leg)."""
        cfg = self.cfg
        if self.driver_close is None or self.driver_close.empty:
            return None
        df = self.driver_close.sort_values(["code", "date"]) \
            .reset_index(drop=True)
        df = df.rename(columns={"close": "price"})
        df["rsi"] = _wilder_rsi(df, cfg.seesaw_signal_rsi_window)
        if "_trend_delta" in df.columns:
            df = df.drop(columns=["_trend_delta"])
        df["_raw"] = grouped_rolling_quantile(
            df, ["code"], "rsi", cfg.seesaw_signal_bar_window,
            cfg.seesaw_signal_bar_min_periods,
            1.0 - cfg.seesaw_signal_blowoff_tail_pct / 100.0)
        df["bar"] = grouped_shift(
            df, ["code"], ["_raw"], out_names=["_s"], periods=1)["_s"]
        prev = grouped_shift(
            df, ["code"], ["price"], out_names=["_p"], periods=1)["_p"]
        df["ret"] = (df["price"] / prev - 1.0) * 100.0
        days = host_array(df["date"].to_numpy()).astype(_DAY)
        keep = np.isfinite(host_array(
            df["price"].to_numpy(dtype=np.float64, na_value=np.nan)))
        return {
            "days": days[keep],
            "ret": host_array(
                df["ret"].to_numpy(dtype=np.float64, na_value=np.nan))[keep],
            "rsi": host_array(
                df["rsi"].to_numpy(dtype=np.float64, na_value=np.nan))[keep],
            "bar": host_array(
                df["bar"].to_numpy(dtype=np.float64, na_value=np.nan))[keep],
        }

    def _series_gauges(self, days: np.ndarray, y: np.ndarray,
                       driver: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
        """One series' gauge arrays on its OWN calendar: the driver's
        state mapped by date (NULL where the driver did not trade),
        the trailing range/band level gauges (the regular 10/90 year
        band, the deep 5/95 year band and the 120-row quarter band —
        all point-in-time, shifted one row), the see-saw corr gauges
        (the driver return vs this series' yield change over the
        trailing windows), and the trigger booleans."""
        cfg = self.cfg
        n = days.size
        w = cfg.seesaw_signal_level_window
        # -- the driver mapped by date ------------------------------------
        pos_in_driver = np.searchsorted(driver["days"], days)
        ok_d = (pos_in_driver < driver["days"].size) & \
            (driver["days"][np.minimum(pos_in_driver, driver["days"].size - 1)]
             == days)
        idx = np.where(ok_d, np.minimum(pos_in_driver, driver["days"].size - 1), 0)
        rsi = np.where(ok_d, driver["rsi"][idx], np.nan)
        bar = np.where(ok_d, driver["bar"][idx], np.nan)
        ret = np.where(ok_d, driver["ret"][idx], np.nan)

        # -- the level gauges (trailing-year range / bands, shifted 1) ----
        lo = rolling_min(y, w)
        hi = rolling_max(y, w)
        rng = np.where(hi - lo > 0, hi - lo, np.nan)
        pos = (y - lo) / rng
        dlo = (y - lo) * 100.0
        band_hi = rolling_quantile_shifted(
            y, w, 1.0 - cfg.seesaw_signal_band_pct / 100.0)
        band_hi_deep = rolling_quantile_shifted(
            y, w, 1.0 - cfg.seesaw_signal_deep_band_pct / 100.0)
        band_hi_q = rolling_quantile_shifted(
            y, cfg.seesaw_signal_quarter_window,
            1.0 - cfg.seesaw_signal_quarter_band_pct / 100.0)
        # the regular turn: >= high_streak_run rows above the 10/90 band,
        # then the first row back inside it
        hi_streak = np.isfinite(band_hi) & (y > band_hi)
        high_run = run_prior(hi_streak, cfg.seesaw_signal_high_streak_run)
        hi_turn = (high_run >= cfg.seesaw_signal_high_streak_run) & ~hi_streak
        # the deep grade: the ended streak was a >= deep_high_streak_run
        # row run above the 5/95 band (a strictly hotter population)
        deep_streak = np.isfinite(band_hi_deep) & (y > band_hi_deep)
        deep_run = run_prior(deep_streak, cfg.seesaw_signal_deep_high_streak_run)
        turn_deep = hi_turn & (deep_run >= cfg.seesaw_signal_deep_high_streak_run)
        # the quarter-band turn: the same construction on the 120-row band
        q_streak = np.isfinite(band_hi_q) & (y > band_hi_q)
        q_run = run_prior(q_streak, cfg.seesaw_signal_high_streak_run)
        hi_turn_q = (q_run >= cfg.seesaw_signal_high_streak_run) & ~q_streak
        blowoff = np.isfinite(rsi) & np.isfinite(bar) & (rsi > bar)

        # -- the see-saw corr gauges ---------------------------------------
        dy = np.full(n, np.nan)
        dy[1:] = (y[1:] - y[:-1]) * 100.0
        both = np.isfinite(ret) & np.isfinite(dy)
        x = np.where(both, ret, np.nan)
        v = np.where(both, dy, np.nan)
        c60 = roll_corr(x, v, 60, max(30, cfg.seesaw_signal_min_pairs))
        c120 = roll_corr(x, v, 120, 60)

        floor = np.nan_to_num(pos, nan=1.0) <= cfg.seesaw_signal_floor_pos
        gate = np.nan_to_num(c120, nan=-1.0) > cfg.seesaw_signal_seesaw_gate
        blowoff_floor = blowoff & floor & gate
        return {
            "rsi": rsi, "bar": bar,
            "blowoff": blowoff,
            "blowoff_floor": blowoff_floor,
            "c60": c60, "c120": c120,
            "pos": pos, "dlo": dlo,
            "band_hi": band_hi, "band_hi_deep": band_hi_deep,
            "hi_streak": hi_streak, "high_run": high_run,
            "hi_turn": hi_turn,
            "turn_deep": turn_deep,
            "hi_turn_q": hi_turn_q,
        }

    @staticmethod
    def _event_machine(g: dict[str, np.ndarray],
                       cfg: config.DebtAnalyticsConfig
                       ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """The rule-class event machine (strictly causal — today's
        gauges only): BUY on the yield-high turn (a 0->1 entry edge by
        construction; graded high_turn_deep when the ended streak was
        the deep 5/95-band run) and on the quarter-band turn; SELL on
        the gated blow-off-floor joint condition with the
        ``seesaw_signal_sell_episode_k``-row episode memory (a
        re-qualification within K rows is the same episode — the
        density study's per-event strength −0.180% t−9.2). The stance
        is the LAST event's action and stays NULL until the first one
        (the type makes no default claim); a same-day both-side trigger
        reads SELL (the fresher risk-appetite state wins the stance)."""
        n = g["hi_turn"].size
        stance = np.full(n, np.nan)
        event = np.full(n, np.nan)
        rule = np.full(n, np.nan)
        cur: float | None = None
        last_joint = -10 ** 9
        k = cfg.seesaw_signal_sell_episode_k
        for i in range(n):
            joint = bool(g["blowoff_floor"][i])
            sell_fresh = joint and (i - last_joint > k)
            if joint:
                last_joint = i
            if sell_fresh:
                cur = float(_ACTION_SELL)
                event[i] = _ACTION_SELL
                rule[i] = _RULE_BLOWOFF_FLOOR
            elif g["hi_turn"][i]:
                cur = float(_ACTION_BUY)
                event[i] = _ACTION_BUY
                rule[i] = (_RULE_HIGH_TURN_DEEP if bool(g["turn_deep"][i])
                           else _RULE_HIGH_TURN)
            elif g["hi_turn_q"][i]:
                cur = float(_ACTION_BUY)
                event[i] = _ACTION_BUY
                rule[i] = _RULE_HIGH_TURN_120
            if cur is not None:
                stance[i] = cur
        return stance, event, rule


# -- rolling helpers (host numpy, each series' own slice) -------------------

def rolling_min(a: np.ndarray, w: int) -> np.ndarray:
    out = np.full(a.size, np.nan)
    if a.size >= w:
        out[w - 1:] = np.min(np.lib.stride_tricks.sliding_window_view(a, w), axis=1)
    return out


def rolling_max(a: np.ndarray, w: int) -> np.ndarray:
    out = np.full(a.size, np.nan)
    if a.size >= w:
        out[w - 1:] = np.max(np.lib.stride_tricks.sliding_window_view(a, w), axis=1)
    return out


def rolling_quantile_shifted(a: np.ndarray, w: int, q: float) -> np.ndarray:
    """The POINT-IN-TIME band leg: the q-quantile of the trailing w
    rows, SHIFTED one row (no look-ahead — the family bar convention)."""
    out = np.full(a.size, np.nan)
    if a.size > w:
        qs = np.quantile(
            np.lib.stride_tricks.sliding_window_view(a, w), q, axis=1)
        out[w:] = qs[:a.size - w]
    return out


def run_prior(streak: np.ndarray, run: int) -> np.ndarray:
    """The run of consecutive streak rows ending at the PRIOR row (a
    rolling sum of the lagged flag, NaN inside the warm-up — the
    hedge_pairs attach_yield_level machinery)."""
    n = streak.size
    lag = np.zeros(n, dtype=np.float64)
    lag[1:] = streak[:-1].astype(np.float64)
    out = np.full(n, np.nan)
    if n >= run:
        sums = np.sum(np.lib.stride_tricks.sliding_window_view(lag, run),
                      axis=1)
        out[run - 1:] = sums
    return out


def roll_corr(x: np.ndarray, v: np.ndarray, w: int, min_n: int) -> np.ndarray:
    """Pearson corr over the trailing w rows from running sums (both
    legs masked to NaN where either is missing — the
    corr_from_running_sums definition on the host arrays; NULL below
    ``min_n`` pairs or where a leg has no window variance)."""
    n_size = x.size
    out = np.full(n_size, np.nan)
    if n_size < w:
        return out
    ok = np.isfinite(x) & np.isfinite(v)
    xf = np.where(ok, x, 0.0)
    vf = np.where(ok, v, 0.0)
    of = ok.astype("float64")
    sw = np.lib.stride_tricks.sliding_window_view
    n = sw(of, w).sum(1)
    sx, sv = sw(xf, w).sum(1), sw(vf, w).sum(1)
    sxx, svv, sxv = (sw(xf * xf, w).sum(1), sw(vf * vf, w).sum(1),
                     sw(xf * vf, w).sum(1))
    with np.errstate(invalid="ignore", divide="ignore"):
        mx, mv = sx / n, sv / n
        cov = sxv / n - mx * mv
        vx = sxx / n - mx * mx
        vy = svv / n - mv * mv
        r = cov / np.sqrt(np.maximum(vx * vy, 0.0))
    good = (n >= min_n) & (vx > 0) & (vy > 0)
    out[w - 1:][good] = r[good]
    return out
