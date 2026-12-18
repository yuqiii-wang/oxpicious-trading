"""options_vix — the options vol-index panic family (analysis.
analysis_signals.engines.signal_families.options_vix.engine; 2026-12-15).

WHAT THE OPTIONS DATA SAYS ABOUT THE UNDERLYING (the study
docs/options_to_underlying_signal_study_2026-12-15.md +
temp_scripts/options_signal_study_2026-12-15{,_part2}.py): the
derivative chain's 30-day model-free implied vol (analysis.
options_vol_index — the VIX methodology on the chain's settlement
prices) re-prices FASTER than the underlying settles, so a vol event
is a readable statement about the next sessions of the UNDERLYING —
but only the EVENT populations are; the persistent states (the
1-year vol rank, the VRP level, the term ratio) flip sign with the
year on non-overlapping 20-day windows and are NOT signals.

The four rules (index scope, CFFEX 000300 / 000852 / 000016, house
blend, K=5 episode first days; the numbers below are the 2026-12-15
study's; LOOSENED 2026-12-16 user-directed "loosen the options rules to
populate more signals" — each bar moved to the measured plateau edge of
temp_scripts/options_compound_study/p5_loosen{,b}.out.txt, every side's
pooled verdict intact: atr k 2.0 -> 1.5, spike's RV gate 0 -> -0.5 (the
+20% bar itself stays — a looser bar kills the ETF pooled verdict), zlo
-2.0 -> -1.5, peak excess 1.05 -> 1.02. The peak's ATH bar itself left
2026-12-17 for the z-extreme test below):

  ovix_atr_vol       BUY   the day move <= -1.5 x its ATR20 WITH a vol
      response (the 5-session vol change > +10%) — the proven leg: the
      SAME price break WITHOUT the vol response reads -0.42%, 41%,
      t -2.14 — the panic day that bounces is the one the options
      market re-prices.
  ovix_spike         BUY   the 5-session vol change >= +20% GATED by
      realized vol not depressed (rv_20's trailing-20 z > -0.5).
  ovix_zlo           SELL  the stored vol_z_20 < -1.5 — the vol
      collapse: exit timing.
  ovix_panic_peak    BUY   a STATISTICAL vol extreme reached by a
      significant rise, on a down leg — the stored vol_z_20 >= 2.0 with
      the vol change > +10% and the close below its 5-sessions-ago
      close (the 2026-12-17 peak reshape, user-directed "on significant
      rise of vix, it often signals underlying asset price local
      extreme ... study more how to measure VIX peaks": the former
      vol-ATH bar — prior-120 max x 1.02 — was an all-time-high LEVEL
      test that missed every spike below the ATH, e.g. the 2026-05
      euphoria peak 20.21 vs prior-max 24.13; the z-extreme population
      measures +1.15% blend t 3.37 n=124 7/7 years, the ATH form a
      near-subset).

Measured OUT (never candidates): the self-adaptive spike bar, the
corr20 axis of the 2026-10 family, "spike while spot is up", the term-
structure crosses, the euphoria-peak mirror, the realized-vol z as a
BUY (a price-only control reads +1.34% — the vol event's edge is
NOT the options leg's alone), and every persistent state.

The confidence depth is the event's size past its own bar in bar
units (a 3 x ATR break at 2 x reads 0.5; a 40% spike at 20% reads 1.0).

TRIGGER features compute at the fetch boundary on the options-VALID
subsequence (fetch/inputs/_options.attach_options_session_features —
the study's frame); the response and the trend context are the base
close grid. REGIME-FREE (the sparse options families POOL at the
gate — the retired family's precedent) with the TREND split (the
study's cell shape: the ATR rule needs its fall-trend cell, the spike
trades both). Plain K=5 absorb. OHLCV boost OFF. NOT live-wired.
"""
from __future__ import annotations

import pandas as pd

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.rule_base import Candidate, RuleEntry
from analysis.analysis_signals.fetch.inputs import fetch_options_inputs
from analysis.trends import REENTRY_EXIT_DAYS


class OvixPanicEntry(RuleEntry):
    """options_vix — one entry, the four vol-index panic rules over the
    option underlyings (the data-driven universe of fetch/inputs/
    _options.resolve_options_universe: the CFFEX index options at
    index, the SZSE ETF options at etf)."""

    FAMILY = "options_vix"
    PACKAGE = "options_vix"
    SUB_TYPES = ("ovix_atr_vol", "ovix_spike", "ovix_zlo",
                 "ovix_panic_peak", "ovix_euphoria_peak")
    REGIME_FREE = True
    USES_TREND_SPLIT = True
    TREND_AWARE_REENTRY = False
    OHLCV_BOOST = False

    async def fetch_frame(self) -> pd.DataFrame:
        return await fetch_options_inputs(self.read_conn, self.sec_type,
                                          self.codes)

    def run(self, frame: pd.DataFrame) -> tuple[list[dict], list[dict]]:
        rules: list[dict] = []
        history: list[dict] = []
        if frame.empty:
            return rules, history
        common = {
            "k": REENTRY_EXIT_DAYS,
            "depth_factor": cfg.OVIX_DEPTH_FACTOR,
            "extra_params": {
                "depth_unit": "bar_units",
                "vol_chg_window": cfg.OVIX_VOL_CHG_WINDOW,
                "frame": "options_valid_subsequence",
            },
        }

        # 1) the ATR break WITH the vol response (the proven leg)
        k = cfg.OVIX_ATR_BREAK_K
        day_atr = frame["day_atr"]
        r, h = self.run_cells(
            frame, "ovix_atr_vol", "buy",
            [Candidate(
                key="atr_break_vol",
                mask=((day_atr <= -k)
                      & (frame["vol_chg"] > cfg.OVIX_ATR_VOL_CHG_MIN)
                      ).fillna(False),
                reference=-k,
                depth=(-day_atr / k) - 1.0,
                params={"bar_def": {
                    "kind": "ovix_atr_vol",
                    "atr_window": cfg.OVIX_ATR_WINDOW,
                    "atr_break_k": k,
                    "vol_chg_window": cfg.OVIX_VOL_CHG_WINDOW,
                    "vol_chg_min_pct": cfg.OVIX_ATR_VOL_CHG_MIN,
                }},
            )],
            value_col="day_atr", **common,
        )
        rules.extend(r)
        history.extend(h)

        # 2) the vol spike gated by realized vol not depressed
        #    (2026-12-16: the RV gate 0.0 -> cfg.OVIX_RV_Z_MIN -0.5, the
        #    measured free loosening — the +20% bar itself stays: a
        #    looser bar kills the ETF pooled verdict)
        spike = cfg.OVIX_SPIKE_PCT
        rv_min = cfg.OVIX_RV_Z_MIN
        vol_chg = frame["vol_chg"]
        r, h = self.run_cells(
            frame, "ovix_spike", "buy",
            [Candidate(
                key="spike_rv_elevated",
                mask=((vol_chg >= spike) & (frame["rv_z"] > rv_min))
                .fillna(False),
                reference=spike,
                depth=(vol_chg / spike) - 1.0,
                params={"bar_def": {
                    "kind": "ovix_spike",
                    "vol_chg_window": cfg.OVIX_VOL_CHG_WINDOW,
                    "vol_chg_min_pct": spike,
                    "rv_z_window": cfg.OVIX_RV_Z_WINDOW,
                    "rv_z_min": rv_min,
                }},
            )],
            value_col="vol_chg", **common,
        )
        rules.extend(r)
        history.extend(h)

        # 3) the vol collapse — exit timing
        zlo = cfg.OVIX_ZLO_BAR
        vol_z = frame["vol_z20"]
        r, h = self.run_cells(
            frame, "ovix_zlo", "sell",
            [Candidate(
                key="vol_collapse",
                mask=(vol_z < zlo).fillna(False),
                reference=zlo,
                depth=((zlo - vol_z) / abs(zlo)),
                params={"bar_def": {
                    "kind": "ovix_zlo",
                    "vol_z_window": cfg.OVIX_VOL_Z_WINDOW,
                    "vol_z_max": zlo,
                }},
            )],
            value_col="vol_z20", **common,
        )
        rules.extend(r)
        history.extend(h)

        # 4) the panic peak — a STATISTICAL vol extreme reached by a
        #    significant rise, on a down leg (2026-12-17 peak reshape,
        #    user-directed "on significant rise of vix, it often signals
        #    underlying asset price local extreme ... study more how to
        #    measure VIX peaks": the former vol-ATH level bar — prior-120
        #    max x 1.02 — is an all-time-high LEVEL test that missed
        #    every spike below the ATH, e.g. the 2026-05 euphoria peak
        #    20.21 vs prior-max 24.13; the measured forms
        #    temp_scripts/vix_peak_study_2026-12-17/p2_forms.out.txt —
        #    this population +1.15% blend t 3.37 n=124 hit 60% 7/7 years,
        #    the ATH form's 33 events a near-subset, the OR adds only 3)
        z_min = cfg.OVIX_PEAK_Z_MIN
        vol_z = frame["vol_z20"]
        r, h = self.run_cells(
            frame, "ovix_panic_peak", "buy",
            [Candidate(
                key="vol_z_peak",
                mask=((vol_z >= z_min)
                      & (vol_chg > cfg.OVIX_PEAK_SLOPE_MIN)
                      & (frame["close_chg"] < 0.0)).fillna(False),
                reference=z_min,
                depth=(vol_z / z_min) - 1.0,
                params={"bar_def": {
                    "kind": "ovix_panic_peak",
                    "peak_z_window": cfg.OVIX_VOL_Z_WINDOW,
                    "peak_z_min": z_min,
                    "vol_chg_window": cfg.OVIX_VOL_CHG_WINDOW,
                    "vol_chg_min_pct": cfg.OVIX_PEAK_SLOPE_MIN,
                    "leg": "close_below_w_ago",
                }},
            )],
            value_col="vol_z20", **common,
        )
        rules.extend(r)
        history.extend(h)

        # 5) the EUPHORIA peak — the panic peak's mirror (2026-12-16,
        # user-directed "on vix peak must consider buy or sell if
        # underlying observed significant rise or fall"): the SAME
        # z-extreme escalation bar with the close ABOVE its level 5
        # options sessions ago. OBSERVATIONAL — the standalone SELL
        # measured out AGAIN on the reshaped population (2026-12-17
        # study: -1.31%/event as a sell, hit 52% — tops continue; the
        # 2026-10 ATH mirror read -9.12%, hit 0%), so the flag emits the
        # wall family's way: ungated WAIT rows (rule_base's ``ungated`` —
        # is_valid FALSE, flat confidence), excluded from the live and
        # strategy tiers by action and from compounding as a bearer, and
        # read as a sell-side WINDOW PARTNER of the pass
        # (compounding.config OBSERVATION_SIDE — regular SELL cells
        # firing within the options window compound with it). Its value
        # is the consider-sell context on the chart and the recorded
        # evidence that keeps the verdict honest at every re-run.
        r, h = self.run_cells(
            frame, "ovix_euphoria_peak", "wait",
            [Candidate(
                key="euphoria_z_peak",
                mask=((vol_z >= z_min)
                      & (vol_chg > cfg.OVIX_PEAK_SLOPE_MIN)
                      & (frame["close_chg"] > 0.0)).fillna(False),
                reference=z_min,
                depth=(vol_z / z_min) - 1.0,
                params={"bar_def": {
                    "kind": "ovix_euphoria_peak",
                    "peak_z_window": cfg.OVIX_VOL_Z_WINDOW,
                    "peak_z_min": z_min,
                    "vol_chg_window": cfg.OVIX_VOL_CHG_WINDOW,
                    "vol_chg_min_pct": cfg.OVIX_PEAK_SLOPE_MIN,
                    "leg": "close_above_w_ago",
                }},
            )],
            value_col="vol_z20", k=REENTRY_EXIT_DAYS,
            depth_factor=cfg.OVIX_EUPHORIA_DEPTH_FACTOR, ungated=True,
            extra_params={"depth_unit": "bar_units",
                          "vol_chg_window": cfg.OVIX_VOL_CHG_WINDOW,
                          "frame": "options_valid_subsequence"},
        )
        rules.extend(r)
        history.extend(h)
        return rules, history
