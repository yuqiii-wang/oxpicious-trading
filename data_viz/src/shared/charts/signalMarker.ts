/**
 * signalMarker — THE shared buy/sell triangle marker (the trade-signal
 * look everywhere in the app): a green up-triangle for buy, a red
 * down-triangle for sell. One spec builds the OHLC chart's tradeSignals
 * markPoints, the trigger overlay's action points, the Options Bands
 * corridor exit markers and the Singleton strategy chart's decision
 * markers, so every buy/sell marker in the app reads identically.
 *
 * The down triangle uses an explicit path instead of a rotated built-in:
 * ECharts legend icons do not inherit symbolRotate, so a rotated
 * triangle would point UP in the legend — the path renders
 * down-pointing in the marker AND the legend.
 *
 * The NEGATIVE-confidence REJECT tier (2026-11-16): a signal row whose
 * confidence is negative is advice AGAINST its action (a negative SELL
 * = "do not sell at this price", never "buy") and draws the VETO CROSS
 * instead — a SMALLER ✕ in the action's own color (green for no-buy,
 * red for no-sell; `crossedMarkerSpec`, user-directed 2026-12-13,
 * replacing the former action-triangle + white-✕ composite — the
 * colored cross on a same-colored triangle would vanish, so the cross
 * alone IS the marker). Distinct from the grey no-action diamond
 * (`rejectionMarkerSpec` — the gate-declined wait rows): a reject
 * negates a DIRECTION, a wait declines the trigger.
 *
 * `signalEventScatterSeries` (below) is the layer built ON the specs:
 * THE global action-marker scatter for a signal-history event list —
 * buy/sell triangles + the no-action diamond + the no-buy/no-sell
 * veto crosses, one series per class, the selected-day emphasis —
 * every chart that marks signal history draws it through here (the
 * vol-index and skew charts, the hedge-pair curves) instead of
 * hand-rolling the classes per builder.
 */
import type { SeriesOption } from "echarts";
import {
  DOWN_COLOR,
  NEUTRAL_FILL,
  UP_COLOR,
} from "@/theme/chart-palette";

/** Canonical marker box (px) at scale 1 — the OhlcChart markPoint look. */
const BASE_SIZE: [number, number] = [11, 10];
/** Canonical hug offset (px): buy sits below the bar, sell above. */
const BASE_HUG = 12;

/** Down-pointing triangle path in the BASE_SIZE box (base on top, apex
 *  at bottom) — legend-safe, see the module doc. */
const DOWN_TRIANGLE_PATH = "path://M0,0 L11,0 L5.5,10 Z";

/** One resolved marker's symbol geometry + fill — spread into a markPoint
 *  entry or a scatter series / per-point data item. */
export interface SignalMarkerSpec {
  symbol: string;
  symbolSize: [number, number];
  symbolOffset: [number, number];
  itemStyle: {
    color: string;
    shadowBlur?: number;
    shadowColor?: string;
    /** Alpha 0..1 — the faded variant (the turned-off signals). */
    opacity?: number;
  };
}

/** The canonical buy/sell marker for one action ("buy" | "sell"; any
 *  other action string draws nothing upstream).
 *  - scale      grows/shrinks the whole marker (1 = canonical).
 *  - color      hue override that keeps the shape (the Singleton
 *               last-day-sell purple; the strategy chart's top-3
 *               shading rides per-point itemStyle instead).
 *  - placement  "hug" (default): offset away from the bar (buy below,
 *               sell above) — the OhlcChart markPoint placement;
 *               "onPoint": centered on the data point (strategy fills). */
export function signalMarkerSpec(
  action: string,
  opts?: {
    scale?: number;
    color?: string;
    placement?: "hug" | "onPoint";
  },
): SignalMarkerSpec {
  const buy = action === "buy";
  const k = opts?.scale ?? 1;
  const hug = (opts?.placement ?? "hug") === "hug";
  return {
    symbol: buy ? "triangle" : DOWN_TRIANGLE_PATH,
    symbolSize: [BASE_SIZE[0] * k, BASE_SIZE[1] * k],
    symbolOffset: hug ? [0, (buy ? BASE_HUG : -BASE_HUG) * k] : [0, 0],
    itemStyle: { color: opts?.color ?? (buy ? UP_COLOR : DOWN_COLOR) },
  };
}

/** Emphasis scale of the SELECTED signal day's marker (the clicked
 *  date — Recent Movements marker clicks). */
export const SIGNAL_MARKER_EMPHASIS_SCALE = 1.6;

/** Alpha of the TURNED-OFF marker — a fired signal whose trained kernel
 *  gave its gate dim weight 0 (confidence 0): the action's own triangle
 *  at a low alpha, so the off signal reads as the same marker gone
 *  faint, never as an action (user-directed 2026-12-17, the singleton
 *  plot's "what did training switch off" layer). */
export const OFF_MARKER_OPACITY = 0.3;

/** The TURNED-OFF marker — the action's OWN triangle at
 *  `OFF_MARKER_OPACITY`, same geometry and anchor as the plain
 *  `signalMarkerSpec`: a signal that fired but carries zero confidence
 *  because the run's trained kernel switched its family / custom rule
 *  off. Distinct from the veto ✕ (`crossedMarkerSpec` — the
 *  negative-confidence no-action advice) and from the grey diamond
 *  (`rejectionMarkerSpec` — the gate-declined wait). */
export function offMarkerSpec(
  action: string,
  opts?: { scale?: number; placement?: "hug" | "onPoint" },
): SignalMarkerSpec {
  const spec = signalMarkerSpec(action, opts);
  spec.itemStyle.opacity = OFF_MARKER_OPACITY;
  return spec;
}

/** markPoint name of the NO-ACTION (rejected) diamond — the emphasis
 *  effect skips it exactly like the dividend markers (a rejected day
 *  is documentation, never a decision to spotlight). */
export const REJECTION_MARK_NAME = "Rejection";

/** The NO-ACTION (rejected) marker — a GREY diamond centered on the
 *  day's bar: the condition fired but the owning strategy's gate
 *  explicitly declined it (is_rejection — options_wall's VRP-rejected
 *  put breaches). Draws INSTEAD of any buy/sell triangle, in the
 *  chart's neutral grey, so an inaction reads unmistakably different
 *  from an actionable signal. Same box as the triangles. */
export function rejectionMarkerSpec(
  opts?: { scale?: number },
): SignalMarkerSpec {
  const k = opts?.scale ?? 1;
  return {
    symbol: "diamond",
    symbolSize: [BASE_SIZE[0] * k, BASE_SIZE[0] * k],
    symbolOffset: [0, 0],
    itemStyle: { color: NEUTRAL_FILL },
  };
}

// ---------------------------------------------------------------------------
// The VETO CROSS — the negative-confidence REJECT markers
// ---------------------------------------------------------------------------

/** The ✕ glyph in a 10×10 box — two crossing bars with a chunky ~26%
 * relative stroke so it stays legible at the small standalone size
 * (no triangle underneath anymore, so nothing hides the thin ends). */
const VETO_CROSS_PATH =
  "path://M0.92,-0.92 L10.92,9.08 L9.08,10.92 L-0.92,0.92 Z " +
  "M9.08,-0.92 L10.92,0.92 L0.92,10.92 L-0.92,9.08 Z";

/** Canonical veto-cross box (px) at scale 1 — SMALLER than the
 * triangles (11×10) and the old white-✕ composite (~14px, retired
 * 2026-12-13): a veto is an annotation on a day, not a trade. */
const CROSS_SIZE = 9;

/** The veto-cross marker for one action ("buy" | "sell") — the
 * NEGATIVE-confidence REJECT marker: a SMALL ✕ in the action's OWN
 * color (green — the buy hue — for no-buy, red — the sell hue — for
 * no-sell) at the action's usual anchor. "Do NOT buy/sell at this
 * price", never the inverse action; visually lighter than any
 * actionable mark. Draw INSTEAD of the plain triangle for a
 * negative-confidence event.
 *  - scale      grows/shrinks the whole marker (1 = canonical).
 *  - placement  "hug" (default): offset away from the bar (buy below,
 *               sell above) — the OhlcChart markPoint placement;
 *               "onPoint": centered on the data point. */
export function crossedMarkerSpec(
  action: string,
  opts?: { scale?: number; placement?: "hug" | "onPoint" },
): SignalMarkerSpec {
  const buy = action === "buy";
  const k = opts?.scale ?? 1;
  const hug = (opts?.placement ?? "hug") === "hug";
  return {
    symbol: VETO_CROSS_PATH,
    symbolSize: [CROSS_SIZE * k, CROSS_SIZE * k],
    symbolOffset: hug ? [0, (buy ? BASE_HUG : -BASE_HUG) * k] : [0, 0],
    itemStyle: { color: buy ? UP_COLOR : DOWN_COLOR },
  };
}

/** markPoint names of the two REJECT classes (the OhlcChart emphasis
 * effect's name checks; a reject negates a direction — it IS a decision
 * to spotlight, unlike the wait diamond). */
export const NO_BUY_MARK_NAME = "No-Buy";
export const NO_SELL_MARK_NAME = "No-Sell";

/** A bigger copy of one resolved marker with a soft glow in its own
 *  color — the selected-day emphasis. */
export function emphasizeSignalMarker(
  spec: SignalMarkerSpec,
  scale: number = SIGNAL_MARKER_EMPHASIS_SCALE,
): SignalMarkerSpec {
  return {
    ...spec,
    symbolSize: [spec.symbolSize[0] * scale, spec.symbolSize[1] * scale],
    symbolOffset: [spec.symbolOffset[0] * scale, spec.symbolOffset[1] * scale],
    itemStyle: {
      ...spec.itemStyle,
      shadowBlur: 9,
      shadowColor: spec.itemStyle.color,
    },
  };
}

/** One trade-signal markPoint entry — the shared spec plus the name /
 *  coord fields the markPoint data carries (dividend entries share the
 *  host; their shape stays local to the option builder). */
export interface SignalMarkPointData extends SignalMarkerSpec {
  name: string;
  coord: [string, number];
}

// ---------------------------------------------------------------------------
// THE shared action-marker EVENT LAYER — signal history as scatter series
// ---------------------------------------------------------------------------

/** One signal-history event for the shared marker layer (a row of
 *  analysis_signals.history_signals as the API delivers it):
 *  actionable events draw the buy/sell triangles, a no-action record
 *  (is_rejection — the owning strategy's gate declined — or the
 *  literal "wait" action) draws the grey diamond instead, and a
 *  NEGATIVE-confidence event (the REJECT tier) draws the veto cross
 *  of its action — a small ✕ in the action's own color. An inaction
 *  must never read as a trade. */
export interface SignalEventPoint {
  date: string;
  /** "buy" / "sell" — the event's recorded action. */
  action: string;
  /** TRUE = the gate-declined no-action record (the grey diamond). */
  is_rejection?: boolean;
  /** The event's confidence in PERCENT — NEGATIVE = the REJECT tier
   *  (the cross-triangle of the event's own action: do NOT buy/sell at
   *  this price). */
  confidence?: number;
  /** Optional identity of the owning event row (the portfolio history
   *  panel's row key) — the selected-EVENT emphasis matches it before
   *  the date (a clicked portfolio row highlights its own markers even
   *  when another event shares the day). */
  key?: string;
}

/** The five marker classes, in class order (buy / sell / no-action /
 * no-buy / no-sell). */
export type SignalEventClass =
  | "buy"
  | "sell"
  | "noAction"
  | "noBuy"
  | "noSell";

/** Classify one event into its marker class — the single decision
 * every marker surface (the scatter layer, the OhlcChart markPoints)
 * shares: wait / is_rejection → the grey no-action diamond; a
 * buy/sell event with NEGATIVE confidence → the veto cross of its
 * own action (REJECT the action at this price); otherwise the plain
 * action triangle. Unknown action strings classify to null (nothing
 * draws). */
export function signalEventClass(ev: SignalEventPoint): SignalEventClass | null {
  if (ev.is_rejection === true || ev.action === "wait") return "noAction";
  const negative = (ev.confidence ?? 0) < 0;
  if (ev.action === "buy") return negative ? "noBuy" : "buy";
  if (ev.action === "sell") return negative ? "noSell" : "sell";
  return null;
}

/** Legend names of the five marker classes, in class order (buy /
 * sell / no-action / no-buy / no-sell) — the series names every
 * chart's marker layer shares, so the legend reads identically
 * everywhere. */
export const SIGNAL_EVENT_SERIES_NAMES = [
  "Signal Buy",
  "Signal Sell",
  "Signal No-Action",
  "Signal No-Buy",
  "Signal No-Sell",
] as const;

export interface SignalEventSeriesOpts {
  /** Legend-name override (hedge-pairs' no-action word is "Wait").
   *  [buy, sell, noAction, noBuy, noSell]. */
  names?: readonly [string, string, string, string, string];
  /** The chart's selected day — that day's marker(s) draw with
   *  `emphasizeSignalMarker` (grow + glow, the Recent Movements
   *  marker-click feedback), per point. */
  selectedDate?: string | null;
  /** The selected EVENT's identity — when set it wins over
   *  ``selectedDate`` for the points carrying a matching ``key`` (the
   *  hedge-pairs page's clicked portfolio row), the date match still
   *  applying to keyless points. */
  selectedKey?: string | null;
  /** Scatter z (the hedge-pair curves ride 6, the options charts 5). */
  z?: number;
  /** Axis indices the scatter series bind to (both default 0 — the
   *  multi-axis charts whose host curve is NOT on axis 0 pass theirs
   *  here; the crowdedness curve chart's markers ride its OFFSET
   *  crowdedness axis). */
  axisIndices?: { xAxisIndex?: number; yAxisIndex?: number };
}

/** THE global action-marker scatter layer for a signal-history event
 *  list on ONE value series: classifies the events into buy / sell /
 *  no-action / no-buy / no-sell (`signalEventClass`) via the shared
 *  specs and emits one scatter series per non-empty class (legend
 *  toggles classes individually). The REJECT classes draw the veto
 *  cross (a small ✕ in the action's own color) exactly like the other
 *  classes — series symbol and points share the one glyph.
 *  `yByDate` resolves each event's marker y (the host curve's value
 *  that day); events without a finite value that day skip (honest
 *  gaps). The selected day's points grow + glow (see
 *  `SignalEventSeriesOpts`). No border anywhere — the flat spec fill
 *  as Short-Term Movs renders it (the ringed variant was removed
 *  2026-10-19, user-directed: the boundary read as noise on the dense
 *  option charts). */
export function signalEventScatterSeries(
  events: readonly SignalEventPoint[],
  yByDate: Map<string, number | null | undefined>,
  opts?: SignalEventSeriesOpts,
): SeriesOption[] {
  const names = opts?.names ?? SIGNAL_EVENT_SERIES_NAMES;
  const selected = opts?.selectedDate ?? null;
  const selectedKey = opts?.selectedKey ?? null;
  const z = opts?.z ?? 5;
  const classes: Array<{
    key: SignalEventClass;
    name: string;
    spec: SignalMarkerSpec;
  }> = [
    { key: "buy", name: names[0], spec: signalMarkerSpec("buy") },
    { key: "sell", name: names[1], spec: signalMarkerSpec("sell") },
    { key: "noAction", name: names[2], spec: rejectionMarkerSpec() },
    { key: "noBuy", name: names[3], spec: crossedMarkerSpec("buy") },
    { key: "noSell", name: names[4], spec: crossedMarkerSpec("sell") },
  ];
  const out: SeriesOption[] = [];
  for (const cls of classes) {
    const data: Array<
      [string, number]
      | {
          value: [string, number];
          symbolSize: [number, number];
          symbolOffset: [number, number];
          itemStyle: SignalMarkerSpec["itemStyle"];
        }
    > = [];
    for (const ev of events) {
      if (signalEventClass(ev) !== cls.key) continue;
      const y = yByDate.get(ev.date);
      if (y == null || !Number.isFinite(y)) continue;
      const isSel = (selected != null && ev.date === selected)
        || (selectedKey != null && ev.key != null
          && ev.key === selectedKey);
      if (isSel) {
        const em = emphasizeSignalMarker(cls.spec);
        data.push({
          value: [ev.date, y],
          symbolSize: em.symbolSize,
          symbolOffset: em.symbolOffset,
          itemStyle: em.itemStyle,
        });
      } else {
        data.push([ev.date, y]);
      }
    }
    if (data.length === 0) continue;
    out.push({
      type: "scatter" as const,
      name: cls.name,
      data,
      symbol: cls.spec.symbol,
      symbolSize: cls.spec.symbolSize,
      symbolOffset: cls.spec.symbolOffset,
      itemStyle: { color: cls.spec.itemStyle.color },
      z,
      xAxisIndex: opts?.axisIndices?.xAxisIndex,
      yAxisIndex: opts?.axisIndices?.yAxisIndex,
      tooltip: { show: false },
    });
  }
  return out;
}
