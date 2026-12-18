/**
 * The Trends & Regimes chart's option builders — pure, on the base-chart kit
 * (ui-charts).
 *
 * The MAIN plot (buildTrendRegimesPriceOption) is the merged day-states view:
 * the security's daily CLOSE curve over the picked vocabulary's day
 * states drawn as full-height BACKGROUND SHADES behind it (one heatmap
 * cell per underlying day under the line — the price reads through the
 * faint state color; without closes the shades stand alone). The picked
 * rule's EVIDENCE lines (the regime's vol_z / amt_z z-scores, the
 * alignment's 0..5 score) ride a footer lane (buildTrendRegimesLaneOption
 * with `strip: false`).
 *
 * The DURATION AUDIT lane (buildTrendRegimesDurationOption, 2026-12-16) is
 * the states' run-length distribution off the trailing-5y audit the API
 * folds: one row per state, the past runs as dots along a days axis over
 * the mean ± 1σ / ± 2σ bands and the top-20% cutoff tick, the CURRENT
 * run a diamond whose label reads its length (bordered red when it sits
 * in the longest fifth of its state's history). The lane keeps its own
 * days axis — it does not join the time lanes' useChartSync.
 *
 * ONE instance per lane (time-slider-dev: one small canvas per semantic
 * chart — the parent card's useChartSync carries the main lane's window
 * and hover crosshair to the footer lane). A two-grid lane (evidence plot
 * + strip) links its own two x-axes (axisPointer link) and zooms them
 * together (dataZoom xAxisIndex [0, 1]); the strip's y axis is a single
 * hidden category so its cells fill the strip's height.
 */
import type { EChartsOption, LineSeriesOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import type { YearWindow } from "@/shared/components/useYearPage";
import { withAlpha } from "@/shared/components/signal-code-trend/cellContext";
import {
  axisColors,
  commonDataZoom,
  commonGrid,
  DOWN_COLOR,
  PALETTE_HI,
} from "@/theme/chart-palette";
import {
  evidenceColor,
  fmtEvidence,
  stateDotColor,
  stateShadeColor,
  stateStripColor,
} from "./trendRegimesMeta";

/** One evidence column of a lane: its display label, unit and value per
 *  axis date (null where the underlying carries none). */
export interface LaneEvidence {
  label: string;
  unit: string;
  values: ReadonlyArray<number | null>;
}

export interface LaneInput {
  /** The lane's title (the rule's underlying.label — the legend / strip
   *  title). */
  label: string;
  /** The state vocabulary's static.label_dim domain. */
  labelDomain: string;
  /** The shared date axis (every lane of the type rides the same dates). */
  dates: readonly string[];
  /** The day's state label per axis date (null = no row / the NULL state). */
  states: ReadonlyArray<string | null>;
  /** The evidence lines above the strip, in the rule document's
   *  evidence-column order (empty = a strip-only lane). */
  evidence: ReadonlyArray<LaneEvidence>;
  /** The evidence lines' y range (a bounded count such as the alignment's
   *  0..5 score); null = a free-scaled axis. */
  yRange: { min: number; max: number } | null;
  /** The evidence lines as steps (a day-state level such as the alignment
   *  score) rather than plain lines (continuous z-scores). */
  step: boolean;
  /** The state strip under the evidence lines (default true). The merged
   *  day-states card draws the states as the price plot's shades instead —
   *  pass false for an evidence-only footer lane. */
  strip?: boolean;
}

const LEFT = 52;
const RIGHT = 16;
const EVIDENCE_HEIGHT = 150;
const STRIP_HEIGHT = 26;
const STRIP_ONLY_HEIGHT = 44;
const EVIDENCE_TOP = 26;
const STRIP_TOP = 22;
const LANE_GAP = 16;
/** The merged price plot's height — the card's one main plot. */
const PRICE_HEIGHT = 210;
/** The x-axis label band + the dataZoom slider band under the last grid. */
const LABEL_BAND = 24;
const SLIDER_BAND = 30;
/** The duration-audit lane: title band + per-state row height. */
const DURATION_TOP = 26;
const DURATION_ROW = 30;

const hasEvidence = (lane: LaneInput): boolean => lane.evidence.length > 0;

/** The chart height a lane needs for its grids + the axis label band (+ the
 *  slider band when the lane carries the time slider). */
export function laneHeight(lane: LaneInput, withSlider: boolean): number {
  const withStrip = lane.strip !== false;
  const top = hasEvidence(lane)
    ? withStrip
      ? EVIDENCE_TOP + EVIDENCE_HEIGHT + LANE_GAP + STRIP_HEIGHT
      : EVIDENCE_TOP + EVIDENCE_HEIGHT
    : STRIP_TOP + STRIP_ONLY_HEIGHT;
  return top + LABEL_BAND + (withSlider ? SLIDER_BAND : 0);
}

export function buildTrendRegimesLaneOption(
  lane: LaneInput,
  mode: ThemeMode,
  page: YearWindow | null,
): EChartsOption {
  const c = axisColors(mode);
  const withStrip = lane.strip !== false;
  const withPlot = hasEvidence(lane);
  // every grid takes top + height; below the last grid sit the axis label
  // band and (on the main lane) the time slider band
  const grids = withPlot
    ? withStrip
      ? [
          commonGrid({ left: LEFT, right: RIGHT, top: EVIDENCE_TOP, height: EVIDENCE_HEIGHT }),
          commonGrid({
            left: LEFT,
            right: RIGHT,
            top: EVIDENCE_TOP + EVIDENCE_HEIGHT + LANE_GAP,
            height: STRIP_HEIGHT,
          }),
        ]
      : [
          commonGrid({ left: LEFT, right: RIGHT, top: EVIDENCE_TOP, height: EVIDENCE_HEIGHT }),
        ]
    : [
        commonGrid({ left: LEFT, right: RIGHT, top: STRIP_TOP, height: STRIP_ONLY_HEIGHT }),
      ];
  const stripGrid = withStrip ? grids.length - 1 : -1;
  // the zoom lists BOTH x-axes of a two-grid lane so the strip follows
  // the evidence plot's window
  const zoomAxes = grids.length > 1 ? [0, 1] : 0;

  const evidenceSeries: LineSeriesOption[] = lane.evidence.map(
    (e, i): LineSeriesOption => {
      const color = evidenceColor(i);
      return {
        name: e.label,
        type: "line",
        xAxisIndex: 0,
        yAxisIndex: 0,
        step: lane.step ? "middle" : false,
        data: e.values as (number | null)[],
        showSymbol: false,
        connectNulls: false,
        sampling: "lttb",
        triggerLineEvent: false,
        silent: true,
        lineStyle: { width: 1.4, color },
        itemStyle: { color },
      };
    },
  );

  return baseChartOption(mode, {
    title: {
      text: lane.label,
      left: 8,
      top: 4,
      textStyle: { color: c.textColor, fontSize: 11, fontWeight: 600 },
    },
    grid: grids,
    dataZoom: commonDataZoom({ xAxisIndex: zoomAxes }, page?.startPct ?? 0, page?.endPct ?? 100),
    legend: lane.evidence.length > 1
      ? { data: lane.evidence.map((e) => e.label) }
      : null,
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    tooltip: commonTooltip(mode, {
      formatter: (params: unknown) => {
        const arr = Array.isArray(params) ? params : [params];
        const first = arr[0] as { dataIndex?: number } | undefined;
        const i = first?.dataIndex;
        if (i == null) return "";
        const lines = [lane.dates[i]];
        lines.push(`state: <b>${lane.states[i] ?? "—"}</b>`);
        for (const e of lane.evidence) {
          lines.push(`${e.label}: ${fmtEvidence(e.values[i] ?? null, e.unit)}`);
        }
        return lines.join("<br/>");
      },
    }),
    xAxis: grids.map((_, i) => ({
      type: "category" as const,
      gridIndex: i,
      // boundaryGap on BOTH grids: the strip's cells tile around each
      // category, and the evidence plot keeps the same x geometry so the
      // two stay aligned
      boundaryGap: true,
      data: lane.dates as string[],
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisTick: { show: false },
      axisLabel: i === grids.length - 1
        ? { color: c.textColor, fontSize: 9 }
        : { show: false },
      splitLine: { show: false },
    })),
    yAxis: [
      // grid 0 — the evidence plot's value axis (or, on a strip-only lane,
      // the strip's own single hidden category)
      ...(withPlot
        ? [
            {
              type: "value" as const,
              gridIndex: 0,
              scale: true,
              axisLabel: { color: c.textColor, fontSize: 9 },
              splitLine: { lineStyle: { color: c.splitLineColor } },
              ...(lane.yRange ?? {}),
            },
            ...(stripGrid >= 0
              ? [
                  {
                    type: "category" as const,
                    gridIndex: stripGrid,
                    data: [lane.label],
                    show: false,
                  },
                ]
              : []),
          ]
        : [
            {
              type: "category" as const,
              gridIndex: 0,
              data: [lane.label],
              show: false,
            },
          ]),
    ],
    // ECharts requires a visualMap to target a heatmap series (a dev-mode
    // throw otherwise). Hidden and unmapped: the cells' colors are their
    // own itemStyle, which ECharts merges after the visualMap mapping.
    ...(stripGrid >= 0
      ? {
          visualMap: {
            show: false,
            seriesIndex: lane.evidence.length,
            dimension: 2,
            min: 0,
            max: 1,
          },
        }
      : {}),
    series: [
      ...evidenceSeries,
      // the state strip — one cell per axis date (a day with no state
      // draws a transparent cell, keeping dataIndex == the axis index).
      // The third value dim is a constant: the heatmap renderer skips a
      // cell whose value dim is NaN
      ...(stripGrid >= 0
        ? [
            {
              type: "heatmap" as const,
              xAxisIndex: stripGrid,
              yAxisIndex: withPlot ? 1 : 0,
              silent: true,
              itemStyle: { borderWidth: 0, borderColor: "transparent" },
              data: lane.states.map((state, i) => ({
                value: [i, 0, 1],
                itemStyle: {
                  color: stateStripColor(lane.labelDomain, state) ?? "transparent",
                },
              })),
            },
          ]
        : []),
    ],
  });
}

/** The merged price plot's chart height — the plot + the axis label band
 *  (+ the slider band when it carries the time slider). */
export function priceLaneHeight(withSlider: boolean): number {
  return EVIDENCE_TOP + PRICE_HEIGHT + LABEL_BAND
    + (withSlider ? SLIDER_BAND : 0);
}

/** The MAIN plot's option — the merged day-states view: the security's
 *  daily close line (the Volatility page's close-line blue) over the
 *  picked vocabulary's day states, drawn as full-height background SHADES
 *  behind the line (one heatmap cell per day, the state's faint shade —
 *  the price reads through). `closes` empty = the bars source holds none:
 *  the shades stand alone (a taller state strip). Free-scaled value axis,
 *  the shared date axis (boundaryGap on — the hover day matches the
 *  footer lane's). Pure builder on the base-chart kit (ui-charts). */
export function buildTrendRegimesPriceOption(
  shadeLabel: string,
  labelDomain: string,
  dates: readonly string[],
  states: ReadonlyArray<string | null>,
  closes: ReadonlyArray<number | null>,
  mode: ThemeMode,
  page: YearWindow | null,
): EChartsOption {
  const c = axisColors(mode);
  const hasClose = closes.length > 0;
  const title = hasClose ? `Close · ${shadeLabel}` : `${shadeLabel} states`;
  return baseChartOption(mode, {
    title: {
      text: title,
      left: 8,
      top: 4,
      textStyle: { color: c.textColor, fontSize: 11, fontWeight: 600 },
    },
    grid: commonGrid({
      left: LEFT,
      right: RIGHT,
      top: EVIDENCE_TOP,
      height: PRICE_HEIGHT,
    }),
    dataZoom: commonDataZoom({}, page?.startPct ?? 0, page?.endPct ?? 100),
    legend: null,
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    tooltip: commonTooltip(mode, {
      formatter: (params: unknown) => {
        const arr = Array.isArray(params) ? params : [params];
        const p = arr[0] as { dataIndex?: number } | undefined;
        const i = p?.dataIndex;
        if (i == null) return "";
        const lines = [dates[i]];
        lines.push(`state: <b>${states[i] ?? "—"}</b>`);
        if (hasClose) {
          const v = closes[i];
          lines.push(`close: ${v == null ? "—" : v.toFixed(2)}`);
        }
        return lines.join("<br/>");
      },
    }),
    xAxis: {
      type: "category" as const,
      boundaryGap: true,
      data: dates as string[],
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisTick: { show: false },
      axisLabel: { color: c.textColor, fontSize: 9 },
      splitLine: { show: false },
    },
    yAxis: [
      // the close line's value axis (dropped when the shades stand alone)
      ...(hasClose
        ? [
            {
              type: "value" as const,
              gridIndex: 0,
              scale: true,
              axisLabel: { color: c.textColor, fontSize: 9 },
              splitLine: { lineStyle: { color: c.splitLineColor } },
            },
          ]
        : []),
      // the shades' single hidden category — its cells span the plot
      {
        type: "category" as const,
        gridIndex: 0,
        data: [shadeLabel],
        show: false,
      },
    ],
    // the hidden visualMap targets the heatmap series (series 0 — the
    // ECharts requirement; the cells' colors are their own itemStyle)
    visualMap: {
      show: false,
      seriesIndex: 0,
      dimension: 2,
      min: 0,
      max: 1,
    },
    series: [
      // the state shades BEHIND the line — one cell per axis date (a day
      // with no state draws a transparent cell, keeping dataIndex ==
      // the axis index)
      {
        type: "heatmap",
        xAxisIndex: 0,
        yAxisIndex: hasClose ? 1 : 0,
        silent: true,
        z: 1,
        itemStyle: { borderWidth: 0, borderColor: "transparent" },
        data: states.map((state, i) => ({
          value: [i, 0, 1],
          itemStyle: {
            color: stateShadeColor(labelDomain, state) ?? "transparent",
          },
        })),
      },
      // the close curve on top
      ...(hasClose
        ? [
            {
              name: "Close",
              type: "line",
              xAxisIndex: 0,
              yAxisIndex: 0,
              data: closes as (number | null)[],
              showSymbol: false,
              connectNulls: false,
              sampling: "lttb",
              triggerLineEvent: false,
              silent: true,
              lineStyle: { width: 1.2, color: PALETTE_HI },
              itemStyle: { color: PALETTE_HI },
              z: 3,
            },
          ]
        : []),
    ],
  });
}

// --- the duration-audit lane -------------------------------------------------

/** One completed run of a state, as the audit lane draws it. */
export interface DurationRunDot {
  days: number;
  start: string;
  end: string;
  /** Length percentile vs its state's completed runs (0..1). */
  pct: number | null;
  top20: boolean;
}

/** One state's audit block + its past runs (the lane's row). */
export interface DurationStateInput {
  state: string;
  /** Completed runs of the state in the audit window. */
  n: number;
  mean: number | null;
  std: number | null;
  top20Min: number | null;
  /** The longest completed run in the window (the axis sizing). */
  maxDays: number | null;
  /** The CURRENT run (the one holding the newest row): its length,
   *  percentile and top-20% flag. */
  liveDays: number | null;
  livePct: number | null;
  liveTop20: boolean;
  pastRuns: DurationRunDot[];
}

export interface DurationLaneInput {
  /** The lane's title (the rule's underlying.label). */
  label: string;
  /** The state vocabulary's static.label_dim domain (the accents). */
  labelDomain: string;
  /** The audit window's calendar length ("1826d window"). */
  windowDays: number;
  /** One row per state, in the document's state order. */
  states: DurationStateInput[];
}

/** The chart height the duration lane needs (title + one row per state
 *  + the axis label band; states always present). */
export function durationLaneHeight(stateCount: number): number {
  return DURATION_TOP + Math.max(stateCount, 1) * DURATION_ROW + LABEL_BAND;
}

/** Deterministic per-run vertical jitter inside its state's row — the
 *  dots of coincident lengths separate without moving between reloads. */
function runJitter(i: number): number {
  const h = ((i + 1) * 2654435761 >>> 0) % 1000;
  return (h / 1000 - 0.5) * 0.44;
}

/** The DURATION AUDIT lane — one row per state on a shared days axis:
 *  the past runs as dots, the mean ± 1σ / ± 2σ bands and mean line under
 *  them, the top-20% cutoff as a dash, the CURRENT run a labelled
 *  diamond (red border when it sits in the longest fifth). Pure builder
 *  on the base-chart kit (ui-charts); its own days axis — never synced
 *  to the time lanes. */
export function buildTrendRegimesDurationOption(
  lane: DurationLaneInput,
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  // the category axis reads top-down in the document order when the
  // data lists the states bottom-up (data[0] renders at the bottom) —
  // the mark/live coordinates use the AXIS index of the reversed array
  const rows = [...lane.states].reverse();
  const posOf = new Map(rows.map((s, i) => [s.state, i] as const));
  const maxDays = Math.max(
    1,
    ...lane.states.flatMap((s) => [
      s.maxDays ?? 0,
      s.mean != null && s.std != null ? s.mean + 2 * s.std : 0,
      s.liveDays ?? 0,
    ]),
  );
  const xMax = Math.ceil(maxDays * 1.08) + 1;

  // the bands / mean / cutoff ride ONE custom series of rect primitives —
  // markArea / markLine silently refuse fractional category-index
  // coordinates (measured on the live instance 2026-12-16: the pair-form
  // option sits in getOption() but never reaches the canvas), while the
  // custom series resolves both axes through api.coord exactly like the
  // Macro / options-trend bands idiom
  interface MarkDatum {
    kind: "band2" | "band1" | "mean" | "top20";
    state: string;
    x1: number;
    x2: number;
    color: string;
  }
  const markData: MarkDatum[] = [];
  for (const s of lane.states) {
    const accent = stateDotColor(lane.labelDomain, s.state) ?? c.textColor;
    if (s.mean != null && s.std != null) {
      markData.push({
        kind: "band2", state: s.state,
        x1: Math.max(0, s.mean - 2 * s.std), x2: s.mean + 2 * s.std,
        color: withAlpha(accent, 0.12),
      });
      markData.push({
        kind: "band1", state: s.state,
        x1: Math.max(0, s.mean - s.std), x2: s.mean + s.std,
        color: withAlpha(accent, 0.2),
      });
    }
    if (s.mean != null) {
      markData.push({ kind: "mean", state: s.state, x1: s.mean, x2: s.mean, color: accent });
    }
    if (s.top20Min != null) {
      markData.push({
        kind: "top20", state: s.state, x1: s.top20Min, x2: s.top20Min,
        color: withAlpha(c.textColor, 0.55),
      });
    }
  }
  const markSeries = {
    name: "duration marks",
    type: "custom" as const,
    silent: true,
    z: 1,
    data: markData,
    renderItem: (params: { dataIndex?: number }, api: {
      coord: (v: [number, number]) => [number, number];
      size: (v: [number, number]) => [number, number];
    }) => {
      // params.data is undefined in the data-differ's add pass — the
      // item comes off the closure's own array by dataIndex
      const d = markData[params.dataIndex ?? -1] as MarkDatum | undefined;
      if (d == null) return;
      const cp = posOf.get(d.state) ?? 0;
      const [x1, yc] = api.coord([d.x1, cp]);
      const x2 = d.x2 === d.x1 ? x1 : api.coord([d.x2, cp])[0];
      const slot = api.size([0, 1])[1];
      const top = yc - slot * 0.42;
      const h = slot * 0.84;
      if (d.kind === "band2" || d.kind === "band1") {
        return {
          type: "rect" as const,
          shape: { x: x1, y: top, width: Math.max(x2 - x1, 1), height: h },
          style: { fill: d.color },
        };
      }
      const w = d.kind === "mean" ? 1.6 : 1;
      return {
        type: "rect" as const,
        shape: { x: x1 - w / 2, y: top, width: w, height: h },
        style: { fill: d.color },
      };
    },
  };

  const stateSeries = lane.states.map((s) => {
    const catPos = posOf.get(s.state) ?? 0;
    const accent = stateDotColor(lane.labelDomain, s.state) ?? c.textColor;
    return {
      name: s.state,
      type: "scatter" as const,
      data: s.pastRuns.map((r, i) => ({
        value: [r.days, catPos + runJitter(i)],
        meta: { ...r, state: s.state },
      })),
      symbolSize: 5,
      itemStyle: { color: withAlpha(accent, 0.7) },
    };
  });

  // the current run — one labelled diamond per state that has one
  const liveDots = lane.states.flatMap((s) => {
    if (s.liveDays == null) return [];
    const catPos = posOf.get(s.state) ?? 0;
    return [
      {
        value: [s.liveDays, catPos],
        meta: {
          live: true,
          state: s.state,
          days: s.liveDays,
          pct: s.livePct,
          top20: s.liveTop20,
        },
        itemStyle: {
          color: stateDotColor(lane.labelDomain, s.state) ?? c.textColor,
          borderColor: s.liveTop20 ? DOWN_COLOR : "transparent",
          borderWidth: s.liveTop20 ? 2 : 0,
        },
        label: {
          show: true,
          position: "right" as const,
          distance: 4,
          formatter: `${s.liveDays}d`,
          color: c.textColor,
          fontSize: 9,
        },
      },
    ];
  });

  return baseChartOption(mode, {
    title: {
      text: `${lane.label} run durations · ${lane.windowDays}d window`,
      left: 8,
      top: 4,
      textStyle: { color: c.textColor, fontSize: 11, fontWeight: 600 },
    },
    grid: commonGrid({
      left: LEFT,
      right: 64,
      top: DURATION_TOP,
      bottom: LABEL_BAND,
    }),
    legend: null,
    tooltip: commonTooltip(mode, {
      trigger: "item",
      axisPointer: undefined,
      formatter: (params: unknown) => {
        const p = (Array.isArray(params) ? params[0] : params) as {
          data?: { meta?: Record<string, unknown> };
        } | undefined;
        const m = p?.data?.meta;
        if (m == null) return "";
        const days = Number(m.days);
        const pct = m.pct == null ? null : Number(m.pct);
        const lines = [String(m.state)];
        if (m.live) {
          lines.push(`current run: ${days}d`);
          lines.push(`length percentile: ${pct == null ? "—" : `${Math.round(pct * 100)}%`}`);
          if (m.top20) lines.push("top 20% — past the typical end");
        } else {
          lines.push(`${String(m.start)} → ${String(m.end)} · ${days}d`);
          lines.push(`length percentile: ${pct == null ? "—" : `${Math.round(pct * 100)}%`}`);
        }
        return lines.join("<br/>");
      },
    }),
    xAxis: {
      type: "value" as const,
      min: 0,
      max: xMax,
      name: "days",
      nameTextStyle: { color: c.textColor, fontSize: 9 },
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisTick: { show: false },
      axisLabel: { color: c.textColor, fontSize: 9 },
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    yAxis: {
      type: "category" as const,
      data: rows.map((s) => s.state),
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisTick: { show: false },
      axisLabel: {
        color: c.textColor,
        fontSize: 9,
        formatter: (state: string) => {
          const s = lane.states.find((x) => x.state === state);
          return `{w|${state}}{n| (${s?.n ?? 0})}`;
        },
        rich: {
          w: { color: c.textColor, fontSize: 10, fontWeight: 600 },
          n: { color: c.textColor, fontSize: 9, opacity: 0.65 },
        },
      },
    },
    series: [
      markSeries,
      ...stateSeries,
      {
        name: "current run",
        type: "scatter" as const,
        symbol: "diamond" as const,
        symbolSize: 11,
        data: liveDots,
        z: 5,
      },
    ],
  });
}
