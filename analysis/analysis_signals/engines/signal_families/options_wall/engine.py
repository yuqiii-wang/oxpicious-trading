"""options_wall — the strike-wall breach / reclaim flags plus the
corridor exit-class rules (analysis.analysis_signals.engines.
signal_families.options_wall.engine; 2026-12-15, widened 2026-12-17).

THE STRIKE WALLS: per (underlying, date) the largest near-term
(<= 45 DTE) open-interest strike on each side (analysis.
options_wall_gex_stats — the CALL wall above spot, the PUT wall
below), with their distance from spot in percent — POSITIVE while
spot sits inside the walls, NEGATIVE once breached. The breach is the
distance's sign flip: the close crossing BELOW the put wall
(ow_put_breach) or ABOVE the call wall (ow_call_breach); the 2026-12-17
study completed the lifecycle with the RECLAIM flags — the distance
flipping BACK inside the wall after a breach (ow_put_reclaim,
ow_call_relose).

THE CORRIDOR RULES (2026-12-17): the OI-mass corridor of
analysis.options_bands (the strikes enclosing the central half of
pooled chain OI) stamps a fresh-cross EVENT per session with an
exit-QUALITY class by the breach depth in sigma20 units (dev_z). The
2026-12-17 rule-design study
(docs/options_wall_rules_study_2026-12-17.md, user-approved trading
promotion) measured at the house contract:

  ow_exit_flush_low  BUY **the study's ONE TRADING graduate** — the
      corridor's EXIT_LOW day graded FLUSH (dev_z >= 1.5): the
      capitulation-grade breach snaps back. 15 index events +1.64%
      blend, 73% hit, t 2.34; clusters (<= 30 d) n=12 +1.28% t 2.04;
      both halves positive (+1.33 / +1.90); 5d +1.68 (t 2.08), 20d
      +4.39 (t 2.51), 60d +5.78 (t 2.06); ALL 15 events in the fall
      trend (the ATR-rule's fall-cell precedent). The exit-class split
      IS the signal: the unconditional EXIT_LOW reads -0.54% and the
      NOISE twin -0.90% (30% hit, t -2.34) — a shallow corridor exit
      CONTINUES, a flush snaps back. Re-measures, at the house
      contract, the options_bands table's own 2026-10-05 re-study
      reading (FLUSH 80% up, +2.0% 5-session). Depth = the breach
      depth past the FLUSH bar (dev_z / 1.5 - 1). Caveat recorded:
      the 1.5-year ETF sample reads the 3 events -1.66 (all inside
      2026's rolling decline — the regime that flattened every
      buy-the-panic rule in the 2026-12-15 study); the pooled tier's
      expanding-year legs keep judging it every run.
  ow_exit_noise_low  WAIT (sell-side window partner) — the EXIT_LOW
      day graded NOISE (dev_z < 0.5): the sub-fluctuation cross that
      continues (index sell-read +0.90% t 2.34, the continuation is a
      5-session effect — the 5d leg t -3.21; the 60d leg mean-reverts
      to +3.26 buy, so exit-timing context, never a trade; the ETF
      scope does not confirm). OBSERVATION_SIDE sell of the
      compounding pass.

  The high-side mirrors measured OUT (EXIT_HIGH & FLUSH n=5; EXIT_HIGH
  & NOISE inconsistent between scopes) — declared, measured, rejected
  (the study's §4 table).

WHAT THE OLDER STUDY MEASURED (docs/
options_to_underlying_signal_study_2026-12-15.md; index scope, house
blend, K=5 episode first days):

  WALL put breach            155 events  +0.07% blend, 48% hit, t 0.41
    & new 20-day low          60         -0.45%, 35%, t -1.42
    & the 2026-10 VRP gate    70 / 88     +0.07% gated vs -0.04% failed
    & a big wall (>= 6% OI)   45         +0.04%
  WALL call breach            93 events  +0.07% blend, 52% hit, t 0.35
  new 20-day low / high (price-only controls)  -0.09% / +0.41%

NO 2026-12-15 WALL EVENT CLEARS THE BAR — the breaches stay
OBSERVATIONAL: ungated wait rows (rule_base's ``ungated`` — every cell
with episodes emits, the measured evidence recorded as-is, flat
confidence), never a trading row. The 2026-12-17 study's reclaims read
better but below the bar (ow_put_reclaim +0.24% t 1.29, 5/7 years,
beats its 20-session-low control +0.03; INVERTED on the 1.5-year ETF
sample -1.13 t -2.41) — they join the wait rows too. The wait rows'
value: the context flags on the chart (breach + reclaim markers
beside the wall strikes and the close) and the recorded evidence that
keeps the verdict honest at every re-run — and, since 2026-12-16, the
compounding pass reads them as side-mapped PARTNER fires of the
options co-fire window (compounding.config OBSERVATION_SIDE: put-side
subs buy, call-side subs sell).

Cells POOLED on the regime axis (REGIME_FREE — the sparse options
families' precedent); the breach/reclaim flags pool the trend axis
too (USES_TREND_SPLIT False), the corridor entry splits it (the flush
population is a fall-trend population). K=5 absorb (the studies'
episode definition). OHLCV boost OFF. NOT live-wired.
"""
from __future__ import annotations

import pandas as pd

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.rule_base import Candidate, RuleEntry
from analysis.analysis_signals.fetch.inputs import fetch_options_inputs
from analysis.trends import REENTRY_EXIT_DAYS


class WallBreachFlagEntry(RuleEntry):
    """options_wall — the strike-wall breach + reclaim flags over the
    option underlyings (the data-driven universe of fetch/inputs/
    _options.resolve_options_universe). ALL OBSERVATIONAL wait rows."""

    FAMILY = "options_wall"
    PACKAGE = "options_wall"
    SUB_TYPES = ("ow_put_breach", "ow_call_breach",
                 "ow_put_reclaim", "ow_call_relose")
    REGIME_FREE = True
    # POOLED on the trend axis too — the sparse observational flags
    USES_TREND_SPLIT = False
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
            "depth_factor": cfg.OW_DEPTH_FACTOR,
            # the OBSERVATIONAL designation: ungated wait rows
            "ungated": True,
            "extra_params": {
                "depth_unit": "none",
                "value_unit": "wall distance, % (negative = breached)",
                "frame": "options_valid_subsequence",
            },
        }
        # the breach = the wall distance's sign flip to beyond (inside
        # -> beyond); the reclaim = the sign flip BACK inside (beyond
        # -> inside) — one options session to the next. Both directions
        # of the breach lifecycle record their evidence.
        for sub_type, dist, dist_prev, inside, leg in (
            ("ow_put_breach", "put_dist", "put_dist_prev", False,
             "close crosses BELOW the put wall"),
            ("ow_call_breach", "call_dist", "call_dist_prev", False,
             "close crosses ABOVE the call wall"),
            ("ow_put_reclaim", "put_dist", "put_dist_prev", True,
             "close returns ABOVE the put wall after a breach"),
            ("ow_call_relose", "call_dist", "call_dist_prev", True,
             "close returns BELOW the call wall after a breach"),
        ):
            value = frame[dist]
            if inside:
                mask = (value >= 0.0) & (frame[dist_prev] < 0.0)
                kind = "ow_reclaim"
            else:
                mask = (value < 0.0) & (frame[dist_prev] >= 0.0)
                kind = "ow_breach"
            r, h = self.run_cells(
                frame, sub_type, "wait",
                [Candidate(
                    key="sign_flip",
                    mask=mask.fillna(False),
                    reference=0.0,
                    depth=0.0,
                    params={"bar_def": {
                        "kind": kind,
                        "distance_col": dist,
                        "leg": leg,
                    }},
                )],
                value_col=dist, **common,
            )
            rules.extend(r)
            history.extend(h)
        return rules, history


class WallCorridorEntry(RuleEntry):
    """options_wall — the OI-mass corridor's exit-class rules
    (analysis.options_bands fresh-cross events graded by the breach
    depth in sigma20 units): ow_exit_flush_low the TRADING capitulation
    snap-back, ow_exit_noise_low the observational continuation flag."""

    FAMILY = "options_wall"
    PACKAGE = "options_wall"
    SUB_TYPES = ("ow_exit_flush_low", "ow_exit_noise_low")
    REGIME_FREE = True
    # the flush population is a FALL-trend population (all 15 index
    # events; the ovix_atr_vol fall-cell precedent) — split the trend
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
        # the corridor events exist only on the options-VALID
        # subsequence (the family's trigger-feature convention: the
        # has_vol gate keeps the trigger set exactly the study's frame)
        on_valid = frame["has_vol"].eq(1)
        ev = frame["band_event"]
        ec = frame["exit_class"]
        dev_z = frame["dev_z"]
        flush_z = cfg.OW_EXIT_FLUSH_DEV_Z
        noise_z = cfg.OW_EXIT_NOISE_DEV_Z
        exit_low = ev.eq("EXIT_LOW") & on_valid

        # 1) the TRADING graduate: the flush — the capitulation-grade
        #    corridor breach snaps back (the study's evidence above;
        #    the STANDARD gate + pooled path judges it every run)
        r, h = self.run_cells(
            frame, "ow_exit_flush_low", "buy",
            [Candidate(
                key="exit_flush",
                mask=(exit_low & ec.eq("FLUSH")).fillna(False),
                reference=flush_z,
                depth=(dev_z / flush_z) - 1.0,
                params={"bar_def": {
                    "kind": "ow_exit_flush",
                    "event_col": "band_event",
                    "event": "EXIT_LOW",
                    "class_col": "exit_class",
                    "exit_class": "FLUSH",
                    "dev_z_min": flush_z,
                }},
            )],
            value_col="dev_z", k=REENTRY_EXIT_DAYS,
            depth_factor=cfg.OW_EXIT_DEPTH_FACTOR,
            extra_params={
                "depth_unit": "bar_units",
                "value_unit": "breach depth, sigma20 z units",
                "frame": "options_valid_subsequence",
            },
        )
        rules.extend(r)
        history.extend(h)

        # 2) the noise twin: the sub-fluctuation cross that CONTINUES —
        #    OBSERVATIONAL wait rows (the sell-read carries only on the
        #    index scope and mean-reverts by 60d — exit-timing context,
        #    never a trade; a sell-side window partner of the
        #    compounding pass via OBSERVATION_SIDE)
        r, h = self.run_cells(
            frame, "ow_exit_noise_low", "wait",
            [Candidate(
                key="exit_noise",
                mask=(exit_low & ec.eq("NOISE")).fillna(False),
                reference=noise_z,
                depth=0.0,
                params={"bar_def": {
                    "kind": "ow_exit_noise",
                    "event_col": "band_event",
                    "event": "EXIT_LOW",
                    "class_col": "exit_class",
                    "exit_class": "NOISE",
                    "dev_z_max": noise_z,
                }},
            )],
            value_col="dev_z", k=REENTRY_EXIT_DAYS,
            depth_factor=0.0, ungated=True,
            extra_params={
                "depth_unit": "none",
                "value_unit": "breach depth, sigma20 z units",
                "frame": "options_valid_subsequence",
            },
        )
        rules.extend(r)
        history.extend(h)
        return rules, history
