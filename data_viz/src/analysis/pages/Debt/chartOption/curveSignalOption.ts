/**
 * Roof/Floor Trendlines signal rules & chart builder for Short-Term Movs debt
 * (DebtCurveSignalPanel).
 *
 * THE DEBT AXIOM (user-directed 2026-12-02, twice): "yield curve HIGH to buy,
 * LOW to sell" — a HIGH yield = the bond cheap = the BUY side; a LOW yield =
 * the bond rich = the SELL side. The BUY marker sits at the yield HIGH (the
 * band's roof), the SELL marker at the yield LOW (the band's floor). Every
 * toggleable type obeys it; they differ only in WHICH band and WHEN at the
 * extreme the event fires. All triggers are strictly causal (prior-session
 * band levels) and computed off the Short-Term Movements (`短期高低位`)
 * estimates substrate (`analysis.debt_roof_floor_estimates` via
 * `GET /api/analysis/debt/roof-floor`, index-aligned with the yield spine).
 *
 * Toggleable signal types:
 *   reject         Roof/Floor Rejection (压力支撑反转) [default]
 *                  BUY on the ROOF-REJECTION day: the yield was at/above the
 *                  prior 60d OLS-channel roof (its high) and closes back
 *                  below it. SELL on the FLOOR-BOUNCE day: the yield was
 *                  at/below the prior floor (its low) and closes back above.
 *   touch          Roof/Floor Touch (压力支撑触线)
 *                  BUY the first session the yield ENTERS the roof zone
 *                  (pos ≥ 85% of the 60d channel); SELL the first session it
 *                  enters the floor zone (pos ≤ 15%). The earliest reading.
 *   trendline_reject Trendline Rejection (趋势线反转)
 *                  The same rejection/bounce events on the 120-session Roof/
 *                  Floor TRENDLINES (the anchor-line method) — the slower,
 *                  structural band.
 *   policy_bound   Policy Bound (政策利率边界)
 *                  The band is the yield's SPREAD TO THE POLICY RATE
 *                  (yield − P, bp): P = the 7d OMO policy-rate step through
 *                  2026-10-30, then the overnight reverse repo 1.25% (the
 *                  2026-11-02 re-anchor — 公开市场业务公告[2026]第13号; MLF
 *                  retired as a policy anchor 2025-03, multiple-price
 *                  tenders). BUY the first session the spread's trailing-504
 *                  rank enters the top zone (≥ 85% — the yield stretched to
 *                  its policy-band high = the cheap-bond extreme), SELL the
 *                  first session it enters the bottom zone (≤ 15%). ALL of
 *                  it is computed in the PIPELINE (analysis.debt_analytics's
 *                  PolicyBoundStep -> analysis.debt_policy_bound, served by
 *                  GET /api/analysis/debt/policy-bound; 2026-12-06
 *                  user-directed "update py logic and sql, ui should do
 *                  little computation" — the client band/rank/stance
 *                  evaluator was retired). Study: temp_scripts/
 *                  debt_policy_bounds_stage{1,2,2b}_2026-12-06.py — NCD
 *                  mean-reverts two ways around the policy band (2020-26
 *                  spread never below policy since 2024, 2026 min +0.3bp);
 *                  credit pays the BUY side; CGB reads as CONTEXT (its
 *                  stance spread is placebo-dominated).
 *   seesaw         Stock-Bond See-Saw (股债跷跷板, 2026-12-07)
 *                  The bond series' OWN see-saw rules, served by the
 *                  pipeline (analysis.debt_analytics's SeesawSignalStep ->
 *                  analysis.debt_seesaw_signal, GET /api/analysis/debt/
 *                  seesaw-signal — the PolicyBoundStep precedent). BUY the
 *                  YIELD-HIGH TURN: the yield back inside its point-in-time
 *                  trailing-year band after ≥ 5 rows above it (the bond at
 *                  its all-year low turning up — the hedge_pairs study's
 *                  strongest measured bond event, +0.204% t 6.45 hit 88%).
 *                  SELL the DRIVER's blow-off: the equity flagship (000300)
 *                  with its RSI past its own shifted top-tail bar, on the
 *                  run-first blow-off day, while the yield sits in its
 *                  bottom-third trailing-year zone (the risk-appetite
 *                  rotation lifting yields off the floor — −0.25..−0.36%/
 *                  event on the driver, t −3.5..−3.9). The see-saw corr
 *                  gauges ride the rows as CONTEXT (the study's placebo
 *                  showed the floor zone + blow-off are load-bearing).
 *                  The flight-to-quality equity-driven bond BUY measured
 *                  an honest negative — never shipped. Study:
 *                  temp_scripts/seesaw_signal_rules_study{,2}_
 *                  2026-12-07.py.
 *
 * Stance: the bond is held from a BUY (yield high) until the next SELL
 * (yield low); flat otherwise. Context gauges (never gate events): the 60d
 * channel midline 10-session slope; yield vs the 60d consensus roof/floor.
 */
import type { EChartsOption, LineSeriesOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import { FLOOR_COLOR, ROOF_COLOR } from "@/shared/charts/roofFloor/colors";
import { signalEventScatterSeries } from "@/shared/charts/signalMarker";
import {
  axisColors,
  commonDataZoom,
  commonGrid,
  MUTED_PALETTE,
} from "@/theme/chart-palette";
import type {
  DebtPolicyBoundEvent,
  DebtPolicyBoundRow,
  DebtRoofFloorLinesRow,
  DebtSeesawSignalEvent,
  DebtSeesawSignalRow,
  MovAveSpreadRoofFloorEstimateRow,
  RoofFloorEstimateMethod,
  RoofFloorEstimateWindow,
} from "@shared/types";

/** Identity-stable memo default for the optional policy-bound alignment. */
const NO_POLICY_ROWS: Array<DebtPolicyBoundRow | null> = [];

/** Roof-zone entry threshold (share of the band's height, 0 = floor, 1 = roof). */
export const RF_RULE_ROOF_ZONE = 0.85;
/** Floor-zone threshold. */
export const RF_RULE_FLOOR_ZONE = 0.15;
/** Mature-row threshold (both compute windows full; the evidence min_idx). */
export const RF_RULE_WARMUP_ROWS = 120;
/** The slope gauge's channel window. */
export const RF_RULE_SLOPE_WINDOW = 60;
/** Session lookback of the 60d channel midline slope gauge. */
export const RF_RULE_SLOPE_LOOKBACK = 10;
/** The consensus-mid reference line's window. */
export const RF_RULE_CONSENSUS_WINDOW = 120;

/** Policy-bound band: the trailing window of (yield − policy) spreads.
 *  The band / rank / machine COMPUTATION lives in the pipeline
 *  (analysis.debt_analytics PolicyBoundStep — these constants mirror its
 *  config; keep the two in step). The machine is the episode-first
 *  HYSTERESIS (2026-12-13 density study): BUY the top-zone entry
 *  (PB_ENTRY_RANK, episode-first), graded deep at PB_DEEP_RANK; SELL the
 *  hysteresis exit at PB_EXIT_RANK while held; the treasury legs fire
 *  nothing (their machine cells measured placebo-grade). */
export const PB_BAND_WINDOW = 504;
export const PB_ENTRY_RANK = 0.85;
export const PB_EXIT_RANK = 0.6;
export const PB_DEEP_RANK = 0.95;
export const PB_UPPER_EXTREME = 0.95;
export const PB_LOWER_EXTREME = 0.05;
/** The re-anchor date (公告[2026]第13号): the overnight reverse repo became
 *  the main policy rate at a fixed 1.25% — informational caption only; the
 *  served rows already carry it. */
export const PB_REANCHOR_DATE = "2026-11-02";

/** Stock-Bond See-Saw (股债跷跷板): the trailing-year band window + the
 *  floor-zone gate the SELL rule reads (the served rows already carry
 *  every gauge — these constants mirror analysis.debt_analytics'
 *  SeesawSignalStep config; keep the two in step). The turn ladder
 *  (2026-12-13 density study): the REGULAR turn reads the 10/90 year
 *  band after a 3-row streak; the DEEP grade the 5/95 band after 5
 *  rows; the quarter-band turn the 120-row band; the SELL gate c120 >
 *  0.05 with the K=5 episode memory. */
export const SS_BAND_WINDOW = 252;
export const SS_BAND_PCT = 10;
export const SS_TURN_RUN = 3;
export const SS_DEEP_BAND_PCT = 5;
export const SS_DEEP_TURN_RUN = 5;
export const SS_QUARTER_WINDOW = 120;
export const SS_FLOOR_POS = 1 / 3;
export const SS_SEESAW_GATE = 0.05;
export const SS_SELL_EPISODE_K = 5;

/** The band a type reads: an estimate method + its window. */
export type CurveRuleBandMethod = "channel" | "trendline";
export type CurveRuleBandWindow = 60 | 120;
export type CurveRuleMode = "reject" | "touch";
export type CurveRuleTypeId =
  | "reject"
  | "touch"
  | "trendline_reject"
  | "policy_bound"
  | "seesaw";

export interface CurveRuleTypeDef {
  id: CurveRuleTypeId;
  /** Toggle-bar label. */
  label: string;
  /** The roof/floor estimate band a type reads ("channel"/"trendline").
   *  Unused by policy_bound (its band is the policy spread) — placeholders. */
  method: CurveRuleBandMethod;
  window: CurveRuleBandWindow;
  mode: CurveRuleMode;
  /** Short band name for chart legends / captions. */
  bandName: string;
  /** One-line mechanism summary for captions. */
  summary: string;
}

export const CURVE_RULE_TYPES: CurveRuleTypeDef[] = [
  {
    id: "reject",
    label: "Roof/Floor Rejection 压力支撑反转",
    method: "channel",
    window: 60,
    mode: "reject",
    bandName: "Channel(60d)",
    summary:
      "BUY the roof-rejection day (yield high turns back below the 60d channel roof) · SELL the floor-bounce day (yield low turns back above the floor)",
  },
  {
    id: "touch",
    label: "Roof/Floor Touch 压力支撑触线",
    method: "channel",
    window: 60,
    mode: "touch",
    bandName: "Channel(60d)",
    summary:
      "BUY the first session the yield enters the 60d channel roof zone (pos ≥ 85% — yield high) · SELL the first session it enters the floor zone (pos ≤ 15% — yield low)",
  },
  {
    id: "trendline_reject",
    label: "Trendline Rejection 趋势线反转",
    method: "trendline",
    window: 120,
    mode: "reject",
    bandName: "Trendline(120d)",
    summary:
      "BUY the rejection at the 120d Roof/Floor Trendline (yield high turns back below the trendline roof) · SELL the bounce off the trendline floor (yield low turns back above)",
  },
  {
    id: "policy_bound",
    label: "Policy Bound 政策利率边界",
    // The roof/floor estimate band is not read here — the band is the
    // yield's spread to the policy rate (see the module docstring).
    method: "channel",
    window: 60,
    mode: "touch",
    bandName: "Policy band(504d)",
    summary:
      "BUY the episode-first entry of the yield−policy spread into its trailing-504 top zone (rank ≥ 85% — yield stretched vs policy = cheap; graded DEEP at ≥ 95%) · SELL the hysteresis exit (the rank falls back to ≤ 60% while held). Credit / NCD / money-market legs only — the treasury legs fire nothing (their machine cells measured placebo-grade)",
  },
  {
    id: "seesaw",
    label: "Stock-Bond See-Saw 股债跷跷板",
    // The roof/floor estimate band is not read here — the band is the
    // trailing-year point-in-time band the served rows carry (see the
    // module docstring).
    method: "channel",
    window: 60,
    mode: "touch",
    bandName: "Year band(252d)",
    summary:
      "BUY the yield-high turn ladder (back inside its trailing-year band after a high streak — the bond at its all-year low turning up; the tier rides the event) · SELL the equity driver's blow-off / surge tiers inside the yield's floor zone (the risk-appetite rotation)",
  },
];

export type CurveRuleStance = "buy" | "sell";

/** The policy-bound event classes ('debt_pb_rule' decode) and their
 *  history-panel context lines. */
export const PB_EVENT_CONTEXT: Record<string, string> = {
  band_entry: "policy-spread rank entered the top zone (≥ 85%) — yield stretched vs policy, the cheap extreme",
  band_entry_deep: "DEEP entry — the spread opened at its trailing top 5% (≥ 95%): the bound tested at its extreme",
  hyst_exit: "hysteresis exit — the spread rank fell back to ≤ 60%: the stretch normalized, stance flat",
  deep_test: "deep test — a fresh press into the top 5% while held (context marker, stance unchanged)",
};

/** The see-saw event classes ('debt_ss_rule' decode) and their
 *  history-panel context lines ({run} = the ended streak's run — the
 *  REGULAR band's stored high_run; the 120-band class cites its own
 *  ≥3-row construction instead, its quarter streak is not a column). */
export const SS_EVENT_CONTEXT: Record<string, string> = {
  high_turn: "yield-high turn — back inside the year band (10/90) after a {run}-row high streak",
  high_turn_deep: "DEEP yield-high turn — the ended streak ran ≥ 5 rows above the 5/95 band ({run}-row regular streak)",
  high_turn_120: "quarter-band yield-high turn — back inside the trailing-120 band after a ≥3-row high streak",
  blowoff_floor: "driver blow-off in the gated floor zone — risk appetite lifting the yield off its floor (see-saw on)",
};

/** Chart series legend names. */
export const YIELD_SERIES_NAME = "Yield";
export const RULE_BUY_SERIES_NAME = "Rule buy — yield high";
export const RULE_SELL_SERIES_NAME = "Rule sell — yield low";

/** Per-session strictly causal rule state (1:1 index-aligned with `rows`). */
export interface CurveRuleDayState {
  date: string;
  index: number;
  yieldPct: number;
  /** Active stance once past the warm-up (`null` before it). */
  stance: CurveRuleStance | null;
  /** Yield position inside the PRIOR session's active band (0 = floor, 1 = roof). */
  bandPos: number | null;
  /** Whether the yield sits at/above the prior roof (pos ≥ 1). */
  atRoof: boolean;
  /** Whether the yield sits at/below the prior floor (pos ≤ 0). */
  atFloor: boolean;
  /** In the roof zone (pos ≥ 0.85). */
  inRoofZone: boolean;
  /** In the floor zone (pos ≤ 0.15). */
  inFloorZone: boolean;
  /** Depth of the current/last roof run (max pos while at/above the roof). */
  roofRunPeak: number | null;
  /** Depth of the current/last floor run (min pos while at/below the floor). */
  floorRunTrough: number | null;
  buyTrigger: boolean;
  sellTrigger: boolean;
  /** Context gauge: 60d channel midline falling over the last 10 sessions. */
  slopeFalling: boolean | null;
  /** Context gauge: same-day yield at/above the 60d consensus roof. */
  aboveMed60Roof: boolean | null;
  /** Context gauge: same-day yield at/below the 60d consensus floor. */
  belowMed60Floor: boolean | null;
  /** Policy-bound only: the day's policy-rate level P (null on the other types). */
  policyRate: number | null;
  /** Policy-bound only: yield − P in bp (null on the other types). */
  policySpreadBp: number | null;
}

/** One emitted BUY or SELL state-transition event. */
export interface CurveRuleEvent {
  date: string;
  index: number;
  action: CurveRuleStance;
  yieldPct: number;
  bandPos: number | null;
  /** BUY: the roof run's peak pos; SELL: the floor run's trough pos. */
  extremePos: number | null;
  slopeFalling: boolean | null;
  /** Human-readable trigger context for the history table. */
  contextLabel: string;
}

export interface CurveRuleEvaluation {
  states: CurveRuleDayState[];
  events: CurveRuleEvent[];
  latest: CurveRuleDayState | null;
}

type BandMethod = RoofFloorEstimateMethod;
type BandWindow = RoofFloorEstimateWindow;

/** The (roof, floor) estimate levels of one band on one estimates row. */
function bandLevels(
  e: MovAveSpreadRoofFloorEstimateRow,
  method: BandMethod,
  window: BandWindow,
): { roof: number | null; floor: number | null } {
  const roof = e[`roof_${method}_${window}d`];
  const floor = e[`floor_${method}_${window}d`];
  return {
    roof: typeof roof === "number" && Number.isFinite(roof) ? roof : null,
    floor: typeof floor === "number" && Number.isFinite(floor) ? floor : null,
  };
}

/** The yield's position inside a band: 0 = floor, 1 = roof (null on a flat band). */
function bandPosition(
  y: number,
  roof: number | null,
  floor: number | null,
): number | null {
  if (roof == null || floor == null) return null;
  const span = roof - floor;
  if (span <= 1e-6) return null;
  return (y - floor) / span;
}

/** The 60d-channel midline slope gauge per row (null during warm-up). */
function slopeFallingSeries(
  estimates: MovAveSpreadRoofFloorEstimateRow[],
): Array<boolean | null> {
  const mids = estimates.map((e) => {
    const { roof, floor } = bandLevels(e, "channel", RF_RULE_SLOPE_WINDOW);
    if (roof == null || floor == null) return null;
    return 0.5 * (roof + floor);
  });
  return estimates.map((_, i) => {
    if (i < RF_RULE_SLOPE_LOOKBACK) return null;
    const cur = mids[i];
    const past = mids[i - RF_RULE_SLOPE_LOOKBACK];
    return cur != null && past != null ? cur <= past : null;
  });
}

/**
 * Evaluate one signal type of the Roof/Floor Trendlines rule family over one
 * index-aligned `(rows, estimates)` series (BUY at the yield high, SELL at
 * the yield low).
 */
export function evaluateCurveRoofFloorRule(
  rows: DebtRoofFloorLinesRow[],
  estimates: MovAveSpreadRoofFloorEstimateRow[],
  typeId: CurveRuleTypeId,
): CurveRuleEvaluation {
  const typeDef = CURVE_RULE_TYPES.find((t) => t.id === typeId) ?? CURVE_RULE_TYPES[0];
  const n = rows.length;
  if (n === 0 || estimates.length !== n) {
    return { states: [], events: [], latest: null };
  }

  const { method, window, mode } = typeDef;
  const warmup = RF_RULE_WARMUP_ROWS;
  const slopeSeries = slopeFallingSeries(estimates);
  const states: CurveRuleDayState[] = new Array(n);
  const events: CurveRuleEvent[] = [];

  let stance: CurveRuleStance | null = null;
  let prevAtRoof = false;
  let prevAtFloor = false;
  let prevInRoofZone = false;
  let prevInFloorZone = false;
  let runPeak: number | null = null;
  let runTrough: number | null = null;

  for (let i = 0; i < n; i++) {
    const r = rows[i];
    const y = r.yield_pct;

    // ---- The yield vs the PRIOR session's band (strictly causal) ----
    const prev = i > 0 ? estimates[i - 1] : null;
    let bandPos: number | null = null;
    if (prev != null) {
      const { roof, floor } = bandLevels(prev, method, window);
      bandPos = bandPosition(y, roof, floor);
    }
    const atRoof = bandPos != null && bandPos >= 1.0;
    const atFloor = bandPos != null && bandPos <= 0.0;
    const inRoofZone = bandPos != null && bandPos >= RF_RULE_ROOF_ZONE;
    const inFloorZone = bandPos != null && bandPos <= RF_RULE_FLOOR_ZONE;

    // Run depth: the peak of the current/last roof run, the trough of the
    // floor run — kept through the rejection/bounce day, reset the day after.
    if (atRoof && bandPos != null) {
      runPeak = runPeak == null ? bandPos : Math.max(runPeak, bandPos);
    } else if (!prevAtRoof) {
      runPeak = null;
    }
    if (atFloor && bandPos != null) {
      runTrough = runTrough == null ? bandPos : Math.min(runTrough, bandPos);
    } else if (!prevAtFloor) {
      runTrough = null;
    }

    // ---- Per-mode triggers (all at the extreme) ----
    let buyTrigger = false;
    let sellTrigger = false;
    let contextLabel = "";
    if (mode === "reject") {
      buyTrigger = atRoof === false && prevAtRoof && bandPos != null;
      sellTrigger = atFloor === false && prevAtFloor && bandPos != null;
      if (buyTrigger) contextLabel = "roof rejection — yield high turned down";
      else if (sellTrigger) contextLabel = "floor bounce — yield low turned up";
    } else {
      buyTrigger = inRoofZone && !prevInRoofZone;
      sellTrigger = inFloorZone && !prevInFloorZone;
      if (buyTrigger) contextLabel = "entered roof zone — yield high";
      else if (sellTrigger) contextLabel = "entered floor zone — yield low";
    }

    const slopeFalling = slopeSeries[i];
    const est = estimates[i];
    const med60 = bandLevels(est, "median", RF_RULE_SLOPE_WINDOW);
    const aboveMed60Roof = med60.roof != null ? y >= med60.roof : null;
    const belowMed60Floor = med60.floor != null ? y <= med60.floor : null;

    const dayState: CurveRuleDayState = {
      date: r.date,
      index: i,
      yieldPct: y,
      stance,
      bandPos,
      atRoof,
      atFloor,
      inRoofZone,
      inFloorZone,
      roofRunPeak: runPeak,
      floorRunTrough: runTrough,
      buyTrigger,
      sellTrigger,
      slopeFalling,
      aboveMed60Roof,
      belowMed60Floor,
      policyRate: null,
      policySpreadBp: null,
    };
    states[i] = dayState;

    // ---- Stance machine: flat until a BUY at the yield high; held until the SELL at the yield low ----
    if (i === warmup) {
      stance = "sell";
      dayState.stance = stance;
    } else if (i > warmup && stance != null) {
      if (stance === "sell" && buyTrigger && !sellTrigger) {
        stance = "buy";
        dayState.stance = stance;
        events.push({
          date: r.date,
          index: i,
          action: "buy",
          yieldPct: y,
          bandPos,
          extremePos: runPeak,
          slopeFalling,
          contextLabel,
        });
      } else if (stance === "buy" && sellTrigger) {
        stance = "sell";
        dayState.stance = stance;
        events.push({
          date: r.date,
          index: i,
          action: "sell",
          yieldPct: y,
          bandPos,
          extremePos: runTrough,
          slopeFalling,
          contextLabel,
        });
      }
    }

    prevAtRoof = atRoof;
    prevAtFloor = atFloor;
    prevInRoofZone = inRoofZone;
    prevInFloorZone = inFloorZone;
  }

  return { states, events, latest: n > 0 ? states[n - 1] : null };
}

/** Chart legend names of the policy-bound band. */
export const POLICY_RATE_SERIES_NAME = "Policy rate P";
export const POLICY_UPPER_SERIES_NAME = "Policy band top (P + q95)";
export const POLICY_LOWER_SERIES_NAME = "Policy band floor (P + q05)";

/**
 * Shape the SERVED policy-bound rows (analysis.debt_policy_bound via
 * GET /api/analysis/debt/policy-bound — the band/rank/stance machine
 * lives in analysis.debt_analytics; 2026-12-06 user-directed "update py
 * logic and sql, ui should do little computation") into the panel's
 * evaluation contract. `policyRows` is the response's rows joined onto
 * the yield axis by date (null where the served frontier lags a
 * session); events/latest come from the response (server-derived).
 */
export function curveRuleEvaluationFromPolicyBound(
  policyRows: Array<DebtPolicyBoundRow | null>,
  events: DebtPolicyBoundEvent[],
  latestRow: DebtPolicyBoundRow | null,
): CurveRuleEvaluation {
  const byDate = new Map<string, number>(
    policyRows
      .map((r, i) => [r?.date ?? null, i] as const)
      .filter((p): p is [string, number] => p[0] != null),
  );
  const states: CurveRuleDayState[] = policyRows.map((r, i) =>
    r != null ? policyBoundDayState(r, i) : emptyPolicyState(i),
  );
  const mappedEvents: CurveRuleEvent[] = events
    .map((e) => {
      const index = byDate.get(e.date);
      if (index === undefined) return null;
      return {
        date: e.date,
        index,
        action: e.action,
        yieldPct: e.yieldPct,
        bandPos: e.rank,
        extremePos: e.extremeRank,
        slopeFalling: null,
        contextLabel: PB_EVENT_CONTEXT[e.rule ?? "band_entry"] ??
          (e.action === "buy"
            ? "policy spread entered top zone — yield stretched vs policy"
            : "policy hysteresis exit — the stretch normalized"),
      };
    })
    .filter((e): e is CurveRuleEvent => e != null);
  const latest =
    latestRow != null
      ? policyBoundDayState(
          latestRow,
          byDate.get(latestRow.date) ?? Math.max(policyRows.length - 1, 0),
        )
      : null;
  return { states, events: mappedEvents, latest };
}

function policyBoundDayState(
  r: DebtPolicyBoundRow,
  i: number,
): CurveRuleDayState {
  const rank = r.spreadRank;
  return {
    date: r.date,
    index: i,
    yieldPct: r.yieldPct,
    stance: r.stance,
    bandPos: rank,
    atRoof: rank != null && rank >= PB_UPPER_EXTREME,
    atFloor: rank != null && rank <= PB_LOWER_EXTREME,
    inRoofZone: rank != null && rank >= RF_RULE_ROOF_ZONE,
    inFloorZone: rank != null && rank <= RF_RULE_FLOOR_ZONE,
    roofRunPeak: r.zoneTopPeakRank,
    floorRunTrough: r.zoneFloorTroughRank,
    buyTrigger: r.eventAction === "buy",
    sellTrigger: r.eventAction === "sell",
    slopeFalling: null,
    aboveMed60Roof: null,
    belowMed60Floor: null,
    policyRate: r.policyRate,
    policySpreadBp: r.spreadBp,
  };
}

function emptyPolicyState(i: number): CurveRuleDayState {
  return {
    date: "",
    index: i,
    yieldPct: Number.NaN,
    stance: null,
    bandPos: null,
    atRoof: false,
    atFloor: false,
    inRoofZone: false,
    inFloorZone: false,
    roofRunPeak: null,
    floorRunTrough: null,
    buyTrigger: false,
    sellTrigger: false,
    slopeFalling: null,
    aboveMed60Roof: null,
    belowMed60Floor: null,
    policyRate: null,
    policySpreadBp: null,
  };
}

/** The served see-saw rows aligned onto the yield spine: the SAME day
 *  join as the policy-bound mapper (both tables key on the series'
 *  own yield date; null where the series has no row). */
export function curveRuleEvaluationFromSeesaw(
  seesawRows: Array<DebtSeesawSignalRow | null>,
  events: DebtSeesawSignalEvent[],
  latestRow: DebtSeesawSignalRow | null,
): CurveRuleEvaluation {
  const byDate = new Map<string, number>(
    seesawRows
      .map((r, i) => [r?.date ?? null, i] as const)
      .filter((p): p is [string, number] => p[0] != null),
  );
  const states: CurveRuleDayState[] = seesawRows.map((r, i) =>
    r != null ? seesawDayState(r, i) : emptyPolicyState(i),
  );
  const mappedEvents: CurveRuleEvent[] = events
    .map((e) => {
      const index = byDate.get(e.date);
      if (index === undefined) return null;
      return {
        date: e.date,
        index,
        action: e.action,
        yieldPct: e.yieldPct,
        bandPos: e.yieldPos,
        extremePos: null,
        slopeFalling: null,
        contextLabel: SS_EVENT_CONTEXT[e.rule ?? "high_turn"]?.replace(
          "{run}", String(e.evidence ?? "—"),
        ) ??
          (e.action === "buy"
            ? `yield-high turn — back inside the year band after a ${e.evidence ?? "—"}-row high streak`
            : "driver blow-off in the floor zone — risk appetite lifting the yield off its floor"),
      };
    })
    .filter((e): e is CurveRuleEvent => e != null);
  const latest =
    latestRow != null
      ? seesawDayState(
          latestRow,
          byDate.get(latestRow.date) ?? Math.max(seesawRows.length - 1, 0),
        )
      : null;
  return { states, events: mappedEvents, latest };
}

function seesawDayState(
  r: DebtSeesawSignalRow,
  i: number,
): CurveRuleDayState {
  const pos = r.yieldPos;
  return {
    date: r.date,
    index: i,
    yieldPct: r.yieldPct,
    stance: r.stance,
    bandPos: pos,
    atRoof: r.driverBlowoff === 1,
    atFloor: r.yieldDloBp != null && r.yieldDloBp <= 0,
    inRoofZone: pos != null && pos >= RF_RULE_ROOF_ZONE,
    inFloorZone: pos != null && pos <= RF_RULE_FLOOR_ZONE,
    roofRunPeak: null,
    floorRunTrough: null,
    buyTrigger: r.eventAction === "buy",
    sellTrigger: r.eventAction === "sell",
    slopeFalling: null,
    aboveMed60Roof: null,
    belowMed60Floor: null,
    policyRate: null,
    policySpreadBp: null,
  };
}

function guideLine(
  name: string,
  data: Array<number | null>,
  color: string,
  lineStyle: { width: number; type?: "solid" | "dashed" | "dotted"; opacity: number },
  z = 2,
): LineSeriesOption {
  return {
    type: "line",
    name,
    data,
    symbol: "none",
    lineStyle: { color, ...lineStyle },
    itemStyle: { color },
    emphasis: { disabled: true },
    z,
  };
}

export interface CurveSignalChart {
  option: EChartsOption;
  buys: number;
  sells: number;
}

/**
 * Build the ECharts option for the single-curve Roof/Floor Trendlines signal
 * chart: Yield + the ACTIVE type's band (roof / mid / floor) + the 120d
 * consensus mid reference + shared BUY/SELL markers (BUY at the yield high,
 * SELL at the yield low) with bidirectional date selection.
 */
export function buildCurveSignalOption(
  rows: DebtRoofFloorLinesRow[],
  estimates: MovAveSpreadRoofFloorEstimateRow[],
  evaluation: CurveRuleEvaluation,
  typeDef: CurveRuleTypeDef,
  mode: ThemeMode,
  selectedDate?: string | null,
  servedRows:
    | Array<DebtPolicyBoundRow | null>
    | Array<DebtSeesawSignalRow | null> = NO_POLICY_ROWS,
): CurveSignalChart {
  const c = axisColors(mode);
  const n = rows.length;
  const dates = rows.map((r) => r.date);
  const yields = rows.map((r) => r.yield_pct);
  const { method, window, bandName } = typeDef;
  const isPolicy = typeDef.id === "policy_bound";
  const isSeesaw = typeDef.id === "seesaw";

  const bandRoof: Array<number | null> = [];
  const bandFloor: Array<number | null> = [];
  const bandMid: Array<number | null> = [];
  const med120Mid: Array<number | null> = [];
  for (let i = 0; i < n; i++) {
    if (isPolicy) {
      // The SERVED band: P + q05/q95 of the prior window's spreads,
      // computed in the pipeline (analysis.debt_policy_bound).
      bandRoof.push(
        (servedRows[i] as DebtPolicyBoundRow | null)?.bandUpperPct ?? null,
      );
      bandFloor.push(
        (servedRows[i] as DebtPolicyBoundRow | null)?.bandLowerPct ?? null,
      );
      bandMid.push(
        (servedRows[i] as DebtPolicyBoundRow | null)?.policyRate ?? null,
      );
      med120Mid.push(null);
      continue;
    }
    if (isSeesaw) {
      // The SERVED band high: the trailing-year point-in-time band
      // (the prior-252-row 95th pct, shifted 1), computed in the
      // pipeline (analysis.debt_seesaw_signal). The see-saw type draws
      // the yield + the band high only (the BUY rule's turn line) —
      // no mid/floor the rule does not read.
      bandRoof.push(
        (servedRows[i] as DebtSeesawSignalRow | null)?.bandHiPct ?? null,
      );
      bandFloor.push(null);
      bandMid.push(null);
      med120Mid.push(null);
      continue;
    }
    if (i < window) {
      bandRoof.push(null);
      bandFloor.push(null);
      bandMid.push(null);
    } else {
      const { roof, floor } = bandLevels(estimates[i], method, window);
      bandRoof.push(roof);
      bandFloor.push(floor);
      bandMid.push(
        roof != null && floor != null ? 0.5 * (roof + floor) : null,
      );
    }
    if (i < RF_RULE_CONSENSUS_WINDOW) {
      med120Mid.push(null);
    } else {
      const { roof, floor } = bandLevels(estimates[i], "median", RF_RULE_CONSENSUS_WINDOW);
      med120Mid.push(roof != null && floor != null ? 0.5 * (roof + floor) : null);
    }
  }

  const yByDate = new Map<string, number | null | undefined>(
    rows.map((r) => [r.date, r.yield_pct]),
  );
  const markerSeries = signalEventScatterSeries(evaluation.events, yByDate, {
    names: [
      RULE_BUY_SERIES_NAME,
      RULE_SELL_SERIES_NAME,
      "No-Action",
      "No-Buy",
      "No-Sell",
    ],
    selectedDate: selectedDate ?? null,
    z: 6,
  });
  const buys = evaluation.events.filter((e) => e.action === "buy").length;
  const sells = evaluation.events.filter((e) => e.action === "sell").length;

  const legendData = [
    YIELD_SERIES_NAME,
    isPolicy
      ? `${POLICY_UPPER_SERIES_NAME}`
      : isSeesaw
        ? `${bandName} high`
        : `${bandName} roof`,
    ...(isPolicy
      ? [`${POLICY_RATE_SERIES_NAME}`]
      : isSeesaw
        ? []
        : [`${bandName} mid`]),
    ...(isPolicy
      ? [`${POLICY_LOWER_SERIES_NAME}`]
      : isSeesaw
        ? []
        : [`${bandName} floor`]),
    ...(isPolicy || isSeesaw ? [] : ["Median(120d) mid"]),
    ...(buys > 0 ? [RULE_BUY_SERIES_NAME] : []),
    ...(sells > 0 ? [RULE_SELL_SERIES_NAME] : []),
  ];

  const option = baseChartOption(mode, {
    legend: { data: legendData, type: "scroll" },
    grid: commonGrid({ bottom: 50 }),
    dataZoom: commonDataZoom(),
    tooltip: commonTooltip(mode, {
      valueFormatter: (v: unknown) =>
        typeof v === "number" ? `${v.toFixed(3)}%` : "—",
    }),
    xAxis: {
      type: "category",
      data: dates,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9 },
    },
    yAxis: {
      type: "value",
      scale: true,
      axisLabel: {
        color: c.textColor,
        fontSize: 9,
        formatter: (v: number) => `${v.toFixed(2)}%`,
      },
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    series: [
      {
        type: "line",
        name: YIELD_SERIES_NAME,
        data: yields,
        symbol: "none",
        lineStyle: { width: 1.5, color: MUTED_PALETTE[0] },
        itemStyle: { color: MUTED_PALETTE[0] },
        z: 4,
      },
      guideLine(
        isPolicy
          ? POLICY_UPPER_SERIES_NAME
          : isSeesaw
            ? `${bandName} high`
            : `${bandName} roof`,
        bandRoof,
        ROOF_COLOR,
        { width: 1.1, type: "dashed", opacity: 0.85 },
      ),
      ...(isSeesaw
        ? []
        : [
            guideLine(
              isPolicy ? POLICY_RATE_SERIES_NAME : `${bandName} mid`,
              bandMid,
              MUTED_PALETTE[1],
              isPolicy
                ? { width: 1.4, type: "solid", opacity: 0.9 }
                : { width: 1, type: "dotted", opacity: 0.8 },
            ),
            guideLine(
              isPolicy ? POLICY_LOWER_SERIES_NAME : `${bandName} floor`,
              bandFloor,
              FLOOR_COLOR,
              { width: 1, type: "dashed", opacity: 0.55 },
            ),
          ]),
      ...(isPolicy || isSeesaw
        ? []
        : [guideLine("Median(120d) mid", med120Mid, MUTED_PALETTE[4], {
            width: 1.2,
            type: "dashed",
            opacity: 0.85,
          }, 3)]),
      ...markerSeries,
    ],
  });

  return { option, buys, sells };
}
