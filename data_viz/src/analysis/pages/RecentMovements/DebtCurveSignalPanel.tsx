/**
 * DebtCurveSignalPanel — the Short-Term Movs page's DEBT branch: runs the
 * Roof/Floor Trendlines signal rules on ONE ChinaBond yield curve × tenor,
 * with a toggle bar switching between signal types.
 *
 * THE DEBT AXIOM (user-directed 2026-12-02): "yield curve HIGH to buy, LOW to
 * sell" — the BUY marker sits at the yield HIGH (the band's roof), the SELL
 * marker at the yield LOW (the band's floor). All toggleable types obey it:
 *   - Roof/Floor Rejection (压力支撑反转) [default]: BUY the roof-rejection
 *     day, SELL the floor-bounce day (60d OLS channel).
 *   - Roof/Floor Touch (压力支撑触线): BUY entering the roof zone (pos ≥ 85%),
 *     SELL entering the floor zone (pos ≤ 15%).
 *   - Trendline Rejection (趋势线反转): the same turn events on the 120d
 *     Roof/Floor TRENDLINES (the anchor-line method).
 *   - Policy Bound (政策利率边界): the band is the yield's SPREAD TO THE
 *     POLICY RATE (yield − P): P = the 7d OMO step, then the overnight
 *     reverse repo 1.25% (the 2026-11-02 re-anchor; MLF retired as a policy
 *     anchor 2025-03). BUY the first session the spread's trailing-504 rank
 *     enters the top zone (≥ 85%), SELL the first session it enters the
 *     bottom zone (≤ 15%). The band/rank/stance machine lives in the
 *     PIPELINE (analysis.debt_analytics -> analysis.debt_policy_bound,
 *     served by GET /api/analysis/debt/policy-bound — 2026-12-06
 *     user-directed "update py logic and sql, ui should do little
 *     computation"): the panel only maps and renders.
 *   - Stock-Bond See-Saw (股债跷跷板, 2026-12-07): the yield series' OWN
 *     see-saw rules, served by the pipeline (analysis.debt_seesaw_signal,
 *     the SeesawSignalStep — the PolicyBoundStep precedent). BUY the
 *     yield-high turn (back inside its trailing-year band after ≥ 5 rows
 *     above — the bond at its all-year low turning up); SELL the equity
 *     driver's blow-off (000300 RSI past its top-tail bar) while the yield
 *     sits in its bottom-third zone (the risk-appetite rotation). The
 *     see-saw corr gauges ride the rows as context; the flight-to-quality
 *     equity-driven bond BUY measured an honest negative (never shipped).
 *
 * Data source: a single `fetchDebtRoofFloor(curve, tenor)` request backed by
 * `analysis.debt_roof_floor_lines` + `analysis.debt_roof_floor_estimates`
 * (the Short-Term Movements / 短期高低位 substrate); tenor options come from
 * `GET /api/analysis/debt/roof-floor/registry` (the nav's Tenor row).
 *
 * Surfaces: signal-type toggle bar, Signal rules table (live ON/off per leg,
 * per type), yield + the active band's roof/mid/floor chart with shared
 * BUY/SELL markers, and Signal history table with bidirectional row ↔ marker
 * selection.
 */
import { useEffect, useMemo, useState } from "react";
import {
  Alert,
  Box,
  Chip,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from "@mui/material";
import { useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import { defaultDebtTenor } from "@/shared/components/sec-nav";
import { SignalActionChip } from "@/shared/components/signal-action";
import { SignalPopulationToggles } from "@/shared/components/signal-code-trend";
import {
  fetchDebtPolicyBound,
  fetchDebtRoofFloor,
  fetchDebtRoofFloorRegistry,
  fetchDebtSeesawSignal,
} from "@/lib/api-client";
import { fmtNum } from "@/lib/series";
import { DOWN_COLOR, UP_COLOR } from "@/theme/chart-palette";
import type {
  DebtRoofFloorLinesRow,
  MovAveSpreadRoofFloorEstimateRow,
} from "@shared/types";
import DebtSubChart from "../Debt/DebtSubChart";
import {
  buildCurveSignalOption,
  CURVE_RULE_TYPES,
  curveRuleEvaluationFromPolicyBound,
  curveRuleEvaluationFromSeesaw,
  evaluateCurveRoofFloorRule,
  PB_BAND_WINDOW,
  PB_DEEP_RANK,
  PB_ENTRY_RANK,
  PB_EXIT_RANK,
  PB_LOWER_EXTREME,
  PB_UPPER_EXTREME,
  RF_RULE_FLOOR_ZONE,
  RF_RULE_ROOF_ZONE,
  RF_RULE_SLOPE_LOOKBACK,
  RF_RULE_SLOPE_WINDOW,
  type CurveRuleDayState,
  type CurveRuleTypeDef,
  type CurveRuleTypeId,
} from "../Debt/chartOption/curveSignalOption";
import type { DebtPolicyBoundRow, DebtSeesawSignalRow } from "@shared/types";

/** Identity-stable memo defaults (avoid fresh [] per render). */
const NO_ROWS: DebtRoofFloorLinesRow[] = [];
const NO_RF_EST: MovAveSpreadRoofFloorEstimateRow[] = [];
const NO_POLICY_ROWS: Array<DebtPolicyBoundRow | null> = [];
const NO_SEESAW_ROWS: Array<DebtSeesawSignalRow | null> = [];

/** The curve-rule types ride the SHARED signal-pick strip
 *  (SignalPopulationToggles — the equity Signal picker's exact style):
 *  id → the CurveRuleTypeDef label. */
const DEBT_TYPE_LABELS: Record<string, string> = Object.fromEntries(
  CURVE_RULE_TYPES.map((t) => [t.id, t.label]),
);

/** Short / sub-1Y money-market tenors (e.g. 0d, 7d, 3m, 6m, 9m, short)
 *  where carry dominates duration price swings. */
function isSubYearTenor(tenor: string | undefined): boolean {
  if (!tenor) return false;
  return tenor === "short" || tenor.endsWith("d") || tenor.endsWith("m");
}

const pct = (v: number | null | undefined): string =>
  v == null ? "—" : `${Math.round(v * 100)}%`;

interface CurveRuleRow {
  action: "buy" | "sell" | "sharpen";
  name: string;
  trigger: string;
  params: string;
  evidence: string;
  on: boolean | null;
}

/** Per-type Signal-rules rows — evidence: temp_scripts/
 *  debt_rf_extreme_markers_2026-12-02.py + _ctx_ (all 221 series, strict
 *  T+1 lag, min_idx 120; CGB 9 tenors / Credit ≥1Y 155 series); the
 *  policy_bound type: temp_scripts/debt_policy_bounds_stage{1,2,2b}_
 *  2026-12-06.py (touch W=504 zones 85/15 on the yield−policy spread;
 *  placebo = circular time-shift 137d). */
function ruleRowsForType(
  t: CurveRuleTypeDef,
  latest: CurveRuleDayState | null,
): CurveRuleRow[] {
  const buyOn = latest?.stance != null ? latest.stance === "buy" : null;
  const sellOn = latest?.stance != null ? latest.stance === "sell" : null;
  const slopeRows: CurveRuleRow[] = [
    {
      action: "sharpen",
      name: "Sharpener — 60d channel slope falling (BUY conviction)",
      trigger:
        "The 60d channel midline slopes down over the last 10 sessions — a yield spike inside a falling channel (the high tends to revert down → the bond rallies)",
      params: `Channel(${RF_RULE_SLOPE_WINDOW}d) mid[t] ≤ mid[t−${RF_RULE_SLOPE_LOOKBACK}]`,
      evidence:
        t.id === "reject"
          ? "Inside BUY (T+1): CGB +5.80%/yr falling vs +3.97% rising · Credit +5.93% vs +2.63% (conviction gauge only)"
          : t.id === "touch"
            ? "Inside BUY (T+1): CGB +7.17%/yr falling vs +4.05% rising · Credit +3.08% vs +1.24% (conviction gauge only)"
            : "Inside BUY (T+1): CGB +4.44%/yr falling vs +4.19% rising · Credit +6.76% vs +3.53% (conviction gauge only)",
      on: latest?.stance === "buy" ? (latest.slopeFalling ?? null) : null,
    },
    {
      action: "sharpen",
      name: "Sharpener — 60d channel slope rising (SELL confirmation)",
      trigger:
        "The 60d channel midline slopes up over the last 10 sessions while the yield climbs off its low — the bond is getting more expensive",
      params: `Channel(${RF_RULE_SLOPE_WINDOW}d) mid[t] > mid[t−${RF_RULE_SLOPE_LOOKBACK}]`,
      evidence:
        t.id === "reject"
          ? "Inside SELL (T+1): CGB −1.03%/yr rising vs +4.91% falling — the climbing yield confirms the exit"
          : t.id === "touch"
            ? "Inside SELL (T+1): CGB −0.71%/yr rising vs +4.39% falling"
            : "Inside SELL (T+1): Credit +1.48%/yr rising vs +6.46% falling",
      on: latest?.stance === "sell" ? (latest.slopeFalling == null ? null : !latest.slopeFalling) : null,
    },
  ];

  if (t.id === "seesaw") {
    return [
      {
        action: "buy",
        name: "BUY — yield-high turn (the year-band turn ladder)",
        trigger:
          "The yield turns back INSIDE its point-in-time trailing-year band (the prior-252-row 10/90 percentiles, shifted one row) after >= 3 consecutive rows above it — the high streak ends: the bond at its all-year LOW price turning up, buy (the debt axiom's high-yield BUY on the year band)",
        params: "band = the prior 252 rows' 10/90 pct (shifted 1) · turn = back inside after >= 3 rows above (first session) · graded DEEP when the ended streak was >= 5 rows above the 5/95 band",
        evidence:
          "The 2026-12-13 density study (all 221 ChinaBond series x the 000300 driver, bond total-return blend, strict T+1): the regular turn +0.134%/event (t +19.8, hit 91.3%, 0.73 ev/series/yr — 2.4x the old 5-row/5% rule's 0.30) · the DEEP grade +0.177% hit 93.6% · positive in every measurable year 2021-26. The old rule (+0.204% t 6.45 hit 88% over the hedge_pairs legs) rides INSIDE this ladder as the deep grade",
        on: buyOn,
      },
      {
        action: "buy",
        name: "BUY — quarter-band turn (the trailing-120 band)",
        trigger:
          "The same turn construction on the trailing-120-row quarter band (the prior-120 rows' 5/95 percentiles, shifted): back inside after >= 3 rows above — the yield's local high turning over INSIDE the year (denser than the year-band ladder and covering the stretches the year band never flags)",
        params: "band = the prior 120 rows' 5/95 pct (shifted 1) · turn = back inside after >= 3 rows above",
        evidence:
          "+0.130%/event (t +24.4, hit 90.4%) at 1.53 ev/series/yr — POSITIVE in every year 2020-2026 (2020 +0.11, 2024 +0.20, 2026 +0.37): fills the old rule's 2024 hole (the year-band ladder fired only 9 events there)",
        on: buyOn,
      },
      {
        action: "sell",
        name: "SELL — driver blow-off in the gated floor zone (the risk-appetite rotation)",
        trigger:
          "The equity driver (000300) blows off — its Wilder RSI(10) past its own shifted trailing top-2% bar — episode-first (a re-fire within 5 sessions is the same episode), while the yield sits in its bottom-third trailing-year zone (pos <= 1/3 — the bond at its all-year HIGH price) AND the see-saw gate is on (c120 > 0.05): risk appetite lifts the yield off the floor, sell",
        params: "driver = RSI(10) > its top-2% bar (episode-first K=5) · gate: yield pos <= 1/3 AND seesaw_c120 > 0.05",
        evidence:
          "The 2026-12-13 study: -0.180%/event (t -9.2, 0.52 ev/series/yr) — the K=5 episode memory + the c120>0.05 gate both STRENGTHEN the sell (the K=1 restarts measured -0.058; the ungated -0.084); 2024 -0.54%/event, negative years 2024/2025. The placebo (driver masks shifted +60 rows) flips POSITIVE (+0.173) — the driver timing is real. The deep-floor grade measured WEAKER than its parent (-0.114 vs -0.180) and is not shipped — the event's dlo bp carries the floor depth",
        on: sellOn,
      },
      {
        action: "sharpen",
        name: "Sharpener — driver blow-off state (the SELL arm armed)",
        trigger:
          "The driver's RSI(10) sits past its own top-2% bar on the latest row (the blow-off state in force — the equity market stretched) — the SELL rule's driver leg is armed wherever the yield also sits in its floor zone with the see-saw gate on",
        params: "driver RSI(10) > its shifted trailing-1260d top-2% bar",
        evidence:
          "Blow-off alone (no floor gate) measured roughly half the gated sell's edge — the floor zone + the see-saw gate are what make the sell pay; the armed state alone is context, never an event",
        on: latest?.atRoof ?? null,
      },
      {
        action: "sharpen",
        name: "Sharpener — yield at its year low (the SELL zone)",
        trigger:
          "The yield presses its trailing-year LOW (dlo <= 0 — a new 252-row low; the bond at its all-year HIGH price): the axiom's low-yield sell ZONE — as a stance and as the SELL rule's gate, never a naked short (the bond still drifts up there in 5 of 6 years)",
        params: "yield dlo(252) <= 0 bp (the bottom of its trailing-year range)",
        evidence:
          "The axiom as a RANKING (the hedge_pairs level matrix, 60d): at/near the year low +0.58..0.60% (hit 81-83%) vs mid +1.06% vs the year-high side +1.21..1.49% — the weakest state, but a standing short LOSES there (the seller's win rate 11-40% at every horizon); it sells only under the equity blow-off driver",
        on: latest?.atFloor ?? null,
      },
      {
        action: "sharpen",
        name: "Note — the honest negatives (measured, not shipped)",
        trigger:
          "The driver SURGE tier (the 20-row return >= 2σ of its own trailing year, in the floor zone) measured -0.056% overall but +0.128% in 2026 — the bond RALLIES after surge sells there; the c120 > +0.3 股债双牛 guard adds nothing on the composed stance (+1.98 vs +2.01); the flight-to-quality bond BUY stays rejected (the 2026-12-07 study)",
        params: "recorded in the study's honest-negative log — none of these fire",
        evidence:
          "temp_scripts/debt_seesaw_density_study_2026-12-13.py SECTION 2-4 · the ship set (SECTION 5): BUY ladder ~2.2 ev/series/yr combined + SELL 0.52 — ~2.5x the shipped pair's ~1.1 with a stronger composed stance SP (+2.44% vs +1.99%/yr)",
        on: null,
      },
    ];
  }
  if (t.id === "policy_bound") {
    return [
      {
        action: "buy",
        name: "BUY — band entry (the top-zone entry, episode-first)",
        trigger:
          "The first session the yield − policy-rate spread's rank enters the trailing-504 top zone (rank ≥ 85%) while flat — ONE signal per episode (a re-touch within 5 sessions of the last top-zone day is the same episode): the yield stretched to its high AGAINST THE POLICY ANCHOR = the cheap-bond extreme (the axiom's BUY, measured against the policy rate)",
        params: `P = 7d OMO step → overnight 1.25% (2026-11-02 re-anchor; MLF retired as an anchor 2025-03) · band = P + q05/q95 of the prior ${PB_BAND_WINDOW} sessions · entry rank ≥ ${Math.round(PB_ENTRY_RANK * 100)}% episode-first (K=5) · fires on credit / NCD / money-market legs ONLY — the treasury legs fire nothing (their machine cells measured placebo-grade)`,
        evidence:
          "The 2026-12-13 density study's measured winner (strict T+1, circular-shift placebo): the hysteresis machine BEATS the old Touch on both edge and frequency — Credit ≥1Y SP +4.09%/yr (IS +4.00 / OOS +4.54, 4/5y, placebo +0.16) at 0.32 ev/y vs the Touch's +3.14% at 0.25 · NCD +0.79%/yr at 1.46 ev/y (was 0.42) · MM-short credit +0.93%/yr at 1.41 ev/y, 5/5 positive years · entry per-event (credit): dy20 −10.1bp, dy60 −25.5bp tr60 +2.08%",
        on: buyOn,
      },
      {
        action: "buy",
        name: "BUY deep tier — the entry opening at the deep extreme (rank ≥ 95%)",
        trigger:
          "The same top-zone entry when it OPENS at the trailing band's top 5% — the bound is being tested at its extreme on the entry day itself; the deeper grade carries the stronger measured reversion (graded on the event, one rule row per tier)",
        params: `entry rank ≥ ${Math.round(PB_DEEP_RANK * 100)}% of the trailing ${PB_BAND_WINDOW} (the band_entry_deep tier)`,
        evidence:
          "Deep entries pooled over all non-treasury series: dy60 −26.7bp, excess +0.20%, marker audit median local-pct 86 (share ≥ 80th: 0.63) — the placement is a true local high · Stage-1 state reads agree (NCD hi≥.95 dy20 −14.6bp hit 100%, dy60 −25.5bp; Credit ≥1Y ex20 +0.38% hit 100%)",
        on: latest?.atRoof ?? null,
      },
      {
        action: "sell",
        name: "SELL — hysteresis exit (the stretch normalized)",
        trigger:
          "While held, the first session the spread rank falls back to ≤ 60% — the hysteresis gap (enter ≥ 85%, exit ≤ 60%) kills the boundary whipsaw: the yield has given back its policy-band stretch and the bond's cheap extreme is gone (exit to the flat stance)",
        params: `exit rank ≤ ${Math.round(PB_EXIT_RANK * 100)}% while held · P as above`,
        evidence:
          "The exit is DELIBERATELY early by design — the machine's edge is the held-period spread (Credit SP +4.09% vs the Touch's +3.14%; NCD +0.79% at 3.5× the frequency), and credit per-event ex60 stays positive after the exit (+0.83%: the bond keeps drifting up) — exit timing, never a short · NCD exits read the right direction (dy60 +10.3bp: the compressed spread re-widens) · the OLD floor-touch sell (rank ≤ 15%) measured credit sells NEGATIVE (ex60 −0.6…−0.8%) and is gone",
        on: sellOn,
      },
      {
        action: "sharpen",
        name: "Sharpener — deep test while held (context marker)",
        trigger:
          "While ALREADY held, a fresh press into the top 5% (episode-first, K=5) — the bound being tested deeper inside the same episode; a context marker, the stance is unchanged",
        params: `rank ≥ ${Math.round(PB_UPPER_EXTREME * 100)}% of the trailing ${PB_BAND_WINDOW} while held, episode-first`,
        evidence:
          "Context gauge only — the deep-test markers ride the history as BUY-grade readings (the measured deep-state reversion dy60 −26.7bp hit ~100% on NCD) without flipping the stance · the floor-extreme (rank ≤ 5%) state measured WEAK (dy60 +1.0bp, marker placement poor) and fires nothing — honest negative",
        on: latest?.atRoof ?? null,
      },
      {
        action: "sharpen",
        name: "Note — treasury legs carry context only",
        trigger:
          "On the CGB curves this type renders the band / rank / peak-trough context but fires NO events: the CGB spread to a 7-day policy rate is a duration premium, not a mean-reverting bound — every machine cell measured placebo-grade (e.g. the Touch W=504 spread +1.35%/yr ≡ placebo +1.35%)",
        params: `events fire on curve families ncd_* / mtn_* / lgbv_* / t2_* (all tenors) · treasury (cgb) rows: stance / event NULL`,
        evidence:
          "The density study's honest negative — the old build fired ~10 near-placebo CGB events in 7 years; they are gone by measurement, not by design taste · the treasury curve's bound readings live on the other debt types (Roof/Floor Touch reads the yield's own channel at any tenor)",
        on: null,
      },
    ];
  }
  if (t.id === "reject") {
    return [
      {
        action: "buy",
        name: "BUY — roof rejection (yield high)",
        trigger:
          "The yield was at/above the prior session's 60d OLS-channel roof — its high — and closes back below it: the high-yield extreme turns down → buy the cheap bond",
        params: "Channel(60d) roof · pos ≥ 100% → closes < 100% (prior-day roof)",
        evidence:
          "T+1, all ≥1Y (n=1,644): 60d dy −4.7bp · ex −0.18% · spread CGB +0.66%/yr (3/7y), Credit −2.36%/yr (2/7y) · marker audit (CGB 10y): BUY sits at the 76th pct of its ±10-session range",
        on: buyOn,
      },
      {
        action: "sell",
        name: "SELL — floor bounce (yield low)",
        trigger:
          "The yield was at/below the prior 60d channel floor — its low — and closes back above it: the low-yield extreme turns up → sell the rich bond (exit to no-buy stance)",
        params: "Channel(60d) floor · pos ≤ 0% → closes > 0% (prior-day floor)",
        evidence:
          "T+1 (n=1,642): 60d dy −11.2bp · ex +0.22% · exits at the yield low; through the 2020–26 yield downtrend the flat stance forgoes the later rally (honest negative on Credit)",
        on: sellOn,
      },
      ...slopeRows,
    ];
  }
  if (t.id === "touch") {
    return [
      {
        action: "buy",
        name: "BUY — entered roof zone (yield high)",
        trigger:
          "The first session the yield enters the 60d channel roof zone (pos ≥ 85%) — the yield at its high → buy. The earliest reading, with no turn confirmation",
        params: `Channel(60d) pos ≥ ${Math.round(RF_RULE_ROOF_ZONE * 100)}% (first entry)`,
        evidence:
          "T+1, all ≥1Y (n=2,281): 20d dy +0.1bp · 60d ex −0.32% · spread CGB +1.74%/yr (4/7y), Credit −5.86%/yr (1/7y) · marker audit: BUY at the 79th pct",
        on: buyOn,
      },
      {
        action: "sell",
        name: "SELL — entered floor zone (yield low)",
        trigger:
          "The first session the yield enters the floor zone (pos ≤ 15%) — the yield at its low → sell",
        params: `Channel(60d) pos ≤ ${Math.round(RF_RULE_FLOOR_ZONE * 100)}% (first entry)`,
        evidence:
          "T+1 (n=2,176): 60d dy −13.2bp · ex +0.37% — the yield often keeps falling after the first floor touch (the flat stance misses it on Credit)",
        on: sellOn,
      },
      ...slopeRows,
    ];
  }
  return [
    {
      action: "buy",
      name: "BUY — trendline roof rejection (yield high)",
      trigger:
        "The yield was at/above the prior 120-session Roof/Floor TRENDLINE roof (the anchor line) and closes back below it — the structural high turns down → buy",
      params: "Trendline(120d) roof · pos ≥ 100% → closes < 100% (prior-day line)",
      evidence:
        "T+1, all ≥1Y (n=1,170): 60d dy −7.7bp · ex +0.09% · spread CGB +0.22%/yr (6/7y), Credit −0.23%/yr (4/7y) · win 89.1% · Sharpe 2.21 vs 3.61 B&H — the most balanced of the three",
      on: buyOn,
    },
    {
      action: "sell",
      name: "SELL — trendline floor bounce (yield low)",
      trigger:
        "The yield was at/below the prior 120d trendline floor and closes back above it — the structural low turns up → sell",
      params: "Trendline(120d) floor · pos ≤ 0% → closes > 0% (prior-day line)",
      evidence: "T+1 (n=1,167): 60d dy −9.6bp · ex +0.11% · exits at the structural yield low",
      on: sellOn,
    },
    ...slopeRows,
  ];
}

export default function DebtCurveSignalPanel({
  curve,
  tenor,
}: {
  curve: string;
  /** Picked tenor owned by the nav's Tenor row; falls back to 10y where published. */
  tenor?: string | null;
}) {
  const themeMode = useChartThemeMode();
  const registry = useChartData(fetchDebtRoofFloorRegistry, []);
  const registryRows = useMemo(
    () => registry.data?.rows.filter((r) => r.curve === curve) ?? [],
    [registry.data, curve],
  );
  const curveName = registryRows[0]?.curve_name ?? curve;

  const tenors = useMemo(
    () => [...new Set(registryRows.map((r) => r.tenor))],
    [registryRows],
  );
  const effTenor = tenor ?? defaultDebtTenor(tenors) ?? undefined;
  const tenorReady = registryRows.some((r) => r.tenor === effTenor);

  const rf = useChartData(
    () =>
      tenorReady
        ? fetchDebtRoofFloor(curve, effTenor)
        : Promise.resolve(null),
    [curve, effTenor, tenorReady],
  );
  const rows = useMemo(() => rf.data?.lines ?? NO_ROWS, [rf.data]);
  const estimates = useMemo(
    () =>
      rf.data != null && rf.data.estimates.length === rows.length
        ? rf.data.estimates
        : NO_RF_EST,
    [rf.data, rows.length],
  );
  // The SERVED policy-bound rows (analysis.debt_policy_bound via
  // analysis.debt_analytics — the band/rank/stance machine lives in the
  // pipeline), joined onto this series' date axis for the Policy Bound type.
  const policy = useChartData(
    () =>
      tenorReady
        ? fetchDebtPolicyBound(curve, effTenor)
        : Promise.resolve(null),
    [curve, effTenor, tenorReady],
  );
  const policyAligned = useMemo(() => {
    const served = policy.data?.rows;
    if (!served || served.length === 0) return NO_POLICY_ROWS;
    const byDate = new Map(served.map((r) => [r.date, r]));
    return rows.map((r) => byDate.get(r.date) ?? null);
  }, [policy.data, rows]);
  // The SERVED see-saw rows (analysis.debt_seesaw_signal via
  // analysis.debt_analytics — the Stock-Bond See-Saw type's rule
  // machine lives in the pipeline, the PolicyBoundStep precedent),
  // joined onto this series' date axis.
  const seesaw = useChartData(
    () =>
      tenorReady
        ? fetchDebtSeesawSignal(curve, effTenor)
        : Promise.resolve(null),
    [curve, effTenor, tenorReady],
  );
  const seesawAligned = useMemo(() => {
    const served = seesaw.data?.rows;
    if (!served || served.length === 0) return NO_SEESAW_ROWS;
    const byDate = new Map(served.map((r) => [r.date, r]));
    return rows.map((r) => byDate.get(r.date) ?? null);
  }, [seesaw.data, rows]);

  // ---- The signal-type toggle bar (all types: yield HIGH → BUY at the roof,
  //      yield LOW → SELL at the floor). ----
  const [signalType, setSignalType] = useState<CurveRuleTypeId>("reject");

  const [selectedEventDate, setSelectedEventDate] = useState<string | null>(null);
  // Clear row/marker selection whenever the picked series or type changes.
  useEffect(() => {
    setSelectedEventDate(null);
  }, [curve, effTenor, signalType]);

  const activeType = CURVE_RULE_TYPES.find((t) => t.id === signalType) ?? CURVE_RULE_TYPES[0];
  const evaluation = useMemo(
    () =>
      activeType.id === "policy_bound"
        ? curveRuleEvaluationFromPolicyBound(
            policyAligned,
            policy.data?.events ?? [],
            policy.data?.latest ?? null,
          )
        : activeType.id === "seesaw"
          ? curveRuleEvaluationFromSeesaw(
              seesawAligned,
              seesaw.data?.events ?? [],
              seesaw.data?.latest ?? null,
            )
          : evaluateCurveRoofFloorRule(rows, estimates, signalType),
    // activeType is derived from signalType (the constant CURVE_RULE_TYPES table)
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [rows, estimates, policyAligned, policy.data, seesawAligned, seesaw.data, signalType],
  );
  const eventByDate = useMemo(
    () => new Map(evaluation.events.map((e) => [e.date, e])),
    [evaluation.events],
  );
  const isSeesaw = activeType.id === "seesaw";
  const chart = useMemo(
    () =>
      rows.length > 0 &&
      (activeType.id === "policy_bound" ||
        activeType.id === "seesaw" ||
        estimates.length === rows.length)
        ? buildCurveSignalOption(
            rows,
            estimates,
            evaluation,
            activeType,
            themeMode,
            selectedEventDate,
            activeType.id === "seesaw" ? seesawAligned : policyAligned,
          )
        : null,
    // activeType is derived from signalType (the constant CURVE_RULE_TYPES table)
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [rows, estimates, policyAligned, seesawAligned, evaluation, signalType, themeMode, selectedEventDate],
  );

  const latest = evaluation.latest;
  const subYear = isSubYearTenor(effTenor);
  const ruleRows = useMemo(
    () => ruleRowsForType(activeType, latest),
    [activeType, latest],
  );
  const isPolicy = activeType.id === "policy_bound";
  const isSeesawType = activeType.id === "seesaw";
  const seesawLatest = seesaw.data?.latest ?? null;
  const seesawNote =
    isSeesawType && seesawLatest != null
      ? [
          `driver ${seesawLatest.driverCode}`,
          seesawLatest.driverRsi != null && seesawLatest.driverRsiBar != null
            ? `RSI ${seesawLatest.driverRsi.toFixed(1)} / bar ${seesawLatest.driverRsiBar.toFixed(1)}`
            : null,
          seesawLatest.yieldPos != null
            ? `pos ${Math.round(seesawLatest.yieldPos * 100)}%`
            : null,
          seesawLatest.seesawC120 != null
            ? `corr120 ${seesawLatest.seesawC120 >= 0 ? "+" : ""}${seesawLatest.seesawC120.toFixed(2)}`
            : null,
          seesawLatest.hiStreak === 1 ? "high streak" : null,
          seesawLatest.hiTurn === 1 ? "TURN" : null,
          seesawLatest.stance != null ? `stance ${seesawLatest.stance}` : null,
        ]
          .filter((x): x is string => x != null)
          .join(" · ")
      : null;
  const policyNote =
    isPolicy && latest != null
      ? [
          latest.policyRate != null ? `P ${latest.policyRate.toFixed(2)}%` : null,
          latest.policySpreadBp != null
            ? `spread ${latest.policySpreadBp >= 0 ? "+" : ""}${latest.policySpreadBp.toFixed(1)}bp`
            : null,
          latest.bandPos != null ? `rank ${Math.round(latest.bandPos * 100)}%` : null,
          latest.stance === "buy" ? "held" : latest.stance === "sell" ? "flat" : null,
          latest.inRoofZone ? "top zone" : null,
          latest.stance === "buy" && latest.bandPos != null && latest.bandPos <= PB_EXIT_RANK
            ? "exit zone" : null,
          latest.inFloorZone ? "floor zone" : null,
        ]
          .filter((s): s is string => s != null)
          .join(" · ")
      : null;

  const error = rf.error
    ? `Failed to load the curve's roof/floor rows: ${rf.error}`
    : null;

  const handleChartClick = (dataIndex: number | undefined) => {
    if (typeof dataIndex !== "number") return;
    const date = rows[dataIndex]?.date;
    if (date == null || !eventByDate.has(date)) return;
    setSelectedEventDate((cur) => (cur === date ? null : date));
  };

  return (
    <Box>
      {/* ---- Signal-type pick — the SHARED strip (the equity Signal
              picker's exact style; the count is the active type's
              events) + the stance axiom caption ---- */}
      <Box sx={{ display: "flex", alignItems: "center", flexWrap: "wrap", gap: 1.5, mb: 1.5 }}>
        <SignalPopulationToggles<CurveRuleTypeId>
          count={evaluation.events.length}
          signalType={signalType}
          signalTypeOptions={CURVE_RULE_TYPES.map((t) => t.id)}
          onSignalTypeChange={setSignalType}
          signalTypeLabels={DEBT_TYPE_LABELS}
        />
        <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.68rem", fontStyle: "italic" }}>
          debt axiom: yield curve HIGH → buy (▲ at the roof) · LOW → sell (▼ at the floor)
        </Typography>
      </Box>

      {/* ---- Signal rules table ---- */}
      <Paper variant="outlined" sx={{ px: 1.5, py: 1, mb: 2 }}>
        <Typography variant="subtitle2" sx={{ mb: 0.5 }}>
          {isPolicy
            ? "Signal rules — Policy Bound 政策利率边界"
            : isSeesawType
              ? "Signal rules — Stock-Bond See-Saw 股债跷跷板"
              : "Signal rules — Roof/Floor Trendlines"}
        </Typography>
        <TableContainer>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell sx={{ fontWeight: 700 }}>Action</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Rule</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Trigger</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Params</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Evidence</TableCell>
                <TableCell sx={{ fontWeight: 700 }} align="right">
                  Now
                </TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {ruleRows.map((r) => (
                <TableRow key={r.name}>
                  <TableCell>
                    {r.action === "sharpen" ? (
                      <Chip
                        label="SHARPEN"
                        size="small"
                        variant="outlined"
                        sx={{ fontSize: "0.65rem", height: 20, color: "text.secondary" }}
                      />
                    ) : (
                      <SignalActionChip action={r.action} size="small" />
                    )}
                  </TableCell>
                  <TableCell sx={{ fontSize: "0.72rem", fontWeight: 600 }}>
                    {r.name}
                  </TableCell>
                  <TableCell sx={{ fontSize: "0.7rem" }}>{r.trigger}</TableCell>
                  <TableCell sx={{ fontSize: "0.7rem", color: "text.secondary" }}>
                    {r.params}
                  </TableCell>
                  <TableCell sx={{ fontSize: "0.7rem", color: "text.secondary" }}>
                    {r.evidence}
                  </TableCell>
                  <TableCell align="right">
                    {r.on == null ? (
                      <Typography
                        variant="caption"
                        color="text.secondary"
                        sx={{ fontSize: "0.65rem" }}
                      >
                        —
                      </Typography>
                    ) : (
                      <Typography
                        variant="caption"
                        sx={{
                          fontSize: "0.65rem",
                          fontWeight: 700,
                          color: r.on ? UP_COLOR : DOWN_COLOR,
                        }}
                      >
                        {r.on ? "ON" : "off"}
                      </Typography>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      </Paper>

      {/* ---- Roof/Floor Trendlines signal chart ---- */}
      <DebtSubChart
        caption={`${curveName} (${effTenor ?? "—"})`}
        note={
          chart != null
            ? [
                selectedEventDate != null ? `selected ${selectedEventDate}` : null,
                isSeesawType ? seesawNote : policyNote,
                subYear ? "sub-1Y tenor — carry dominates duration timing" : null,
              ]
                .filter((s): s is string => s != null)
                .join(" · ")
            : "loading the curve's rows…"
        }
        option={chart?.option ?? null}
        loading={
          rf.loading ||
          registry.loading ||
          (isPolicy && policy.loading) ||
          (isSeesawType && seesaw.loading)
        }
        error={error}
        emptyText={
          !rf.loading && !error && tenors.length === 0
            ? `No roof/floor rows for ${curveName} — run python -m analysis.debt_analytics to build analysis.debt_roof_floor_estimates`
            : rows.length === 0
              ? "No rows for this tenor"
              : undefined
        }
        height={420}
        aiAskTitle="Debt — Roof/Floor Trendlines signal rules"
        aiAskSpec={null}
        onEvents={{
          click: (params: unknown) => {
            const idx = (params as { dataIndex?: number }).dataIndex;
            handleChartClick(idx);
          },
        }}
      />

      {/* ---- Signal history table ---- */}
      <Paper variant="outlined" sx={{ px: 1.5, py: 1, mt: 2 }}>
        <Typography variant="subtitle2" sx={{ mb: 0.5 }}>
          Signal history — replayed from the rules; click a row to grow its chart marker
        </Typography>
        {evaluation.events.length === 0 ? (
          <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.7rem" }}>
            no rule events on record for this series
          </Typography>
        ) : (
          <TableContainer sx={{ maxHeight: 320 }}>
            <Table size="small" stickyHeader>
              <TableHead>
                <TableRow>
                  <TableCell sx={{ fontWeight: 700 }}>Action</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Date</TableCell>
                  <TableCell sx={{ fontWeight: 700 }} align="right">Yield %</TableCell>
                  <TableCell sx={{ fontWeight: 700 }} align="right">Band Pos</TableCell>
                  <TableCell sx={{ fontWeight: 700 }} align="right">Extreme</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Context</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {[...evaluation.events].reverse().map((ev) => {
                  const sel = selectedEventDate === ev.date;
                  return (
                    <TableRow
                      key={`${ev.date}-${ev.action}`}
                      onClick={() =>
                        setSelectedEventDate((cur) => (cur === ev.date ? null : ev.date))}
                      sx={{
                        cursor: "pointer",
                        ...(sel ? { bgcolor: "action.selected" } : {}),
                      }}
                    >
                      <TableCell>
                        <SignalActionChip action={ev.action} size="small" />
                      </TableCell>
                      <TableCell sx={{ fontSize: "0.72rem" }}>{ev.date}</TableCell>
                      <TableCell align="right" sx={{ fontSize: "0.72rem" }}>
                        {fmtNum(ev.yieldPct, 3)}
                      </TableCell>
                      <TableCell align="right" sx={{ fontSize: "0.72rem" }}>
                        {pct(ev.bandPos)}
                      </TableCell>
                      <TableCell align="right" sx={{ fontSize: "0.7rem", color: "text.secondary" }}>
                        {ev.extremePos == null
                          ? "—"
                          : `${ev.action === "buy" ? "peak" : "trough"} ${pct(ev.extremePos)}`}
                      </TableCell>
                      <TableCell sx={{ fontSize: "0.68rem" }}>
                        <Typography
                          variant="caption"
                          component="span"
                          sx={{
                            fontSize: "0.68rem",
                            fontWeight: 700,
                            color: ev.action === "buy" ? UP_COLOR : DOWN_COLOR,
                          }}
                        >
                          {ev.contextLabel}
                        </Typography>
                        {ev.slopeFalling != null && (
                          <>
                            {" · "}
                            <Typography
                              variant="caption"
                              component="span"
                              sx={{ fontSize: "0.68rem", color: "text.secondary" }}
                            >
                              {ev.slopeFalling ? "slope falling" : "slope rising"}
                            </Typography>
                          </>
                        )}
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </Paper>
      {error && (
        <Alert severity="error" variant="filled" sx={{ mt: 1 }}>
          {error}
        </Alert>
      )}
    </Box>
  );
}
