/**
 * Option-wall + gamma-exposure chart builders — the options-walls
 * statistical guide (2026-12-09, analysis.options_wall_gex_stats): the
 * call / put open-interest walls and the gamma pin against spot, their
 * normalized distances and day-over-day OI change, and the chain's
 * dealer gamma exposure (GEX).
 *
 * One card, three plots on one shared date axis: the main plot carries
 * the only time slider; the companions keep the dataZoom pair with the
 * slider hidden (the vol-index card's convention) and join the same
 * echarts.connect group. Prices arrive in the RAW strike scale (CFFEX
 * index points; ETF venues the x1000 厘 scale) and are divided by
 * ``priceScale`` for display.
 */
import {
  baseChartOption,
  commonTooltip,
} from "@/shared/charts/base-chart";
import {
  DOWN_COLOR,
  MA60_COLOR,
  MUTED_INLINE_COLOR,
  MUTED_PALETTE,
  SPOT_COLOR,
  UP_COLOR,
  axisColors,
  commonDataZoom,
  commonLegend,
} from "@/theme/chart-palette";
import { fmtNum } from "@/lib/series";
import type { ThemeMode } from "@/store/filters";
import type { WallGexStatsRow } from "@shared/types";
import type { EChartsOption } from "echarts";
import {
  signalEventScatterSeries,
  type SignalEventPoint,
} from "@/shared/charts/signalMarker";

export const SPOT_NAME = "Spot";
export const CALL_WALL_NAME = "Call wall";
export const PUT_WALL_NAME = "Put wall";
export const GAMMA_WALL_NAME = "Gamma wall (pin)";
export const CALL_DIST_NAME = "Call wall dist %";
export const PUT_DIST_NAME = "Put wall dist %";
export const GAMMA_DIST_NAME = "Gamma wall dist %";
export const CALL_OI_CHG_NAME = "Call-wall OI Δ1d";
export const PUT_OI_CHG_NAME = "Put-wall OI Δ1d";
export const NET_GEX_NAME = "Net GEX (1% move)";
export const CALL_GEX_NAME = "Call GEX";
export const PUT_GEX_NAME = "Put GEX";

/** Colored series dot inside tooltip rows (repo ColoredDot convention). */
function tooltipDot(color: string): string {
  return (
    `<span style="display:inline-block;width:9px;height:9px;border-radius:50%;` +
    `background:${color};margin-right:5px;border:1px solid rgba(0,0,0,0.2);` +
    `vertical-align:middle;"></span>`
  );
}

function tooltipHeader(c: { splitLineColor: string }, text: string): string {
  return (
    `<div style="font-weight:600;border-bottom:1px solid ${c.splitLineColor};` +
    `margin-bottom:4px;padding-bottom:2px;">${text}</div>`
  );
}

function tooltipRow(
  color: string | null,
  label: string,
  value: number | null,
  unit: string,
): string {
  const dot = color != null ? tooltipDot(color) : "";
  const v = value != null ? fmtNum(value, 2) : "—";
  return `<div style="line-height:1.7;">${dot}${label}: <b>${v}${unit}</b></div>`;
}

const mkXAxis = (
  gridIndex: number,
  dates: string[],
  c: { axisLineColor: string; textColor: string },
  showLabel: boolean,
) => ({
  type: "category" as const,
  gridIndex,
  data: dates,
  axisLine: { lineStyle: { color: c.axisLineColor } },
  axisTick: { show: false },
  axisLabel: { show: showLabel, color: c.textColor, fontSize: 9 },
});

const mkYAxis = (
  gridIndex: number,
  name: string,
  c: { textColor: string; splitLineColor: string },
) => ({
  type: "value" as const,
  gridIndex,
  name,
  scale: true,
  nameTextStyle: { color: c.textColor, fontSize: 9 },
  axisLine: { show: false },
  axisLabel: { color: c.textColor, fontSize: 9 },
  splitLine: { lineStyle: { color: c.splitLineColor } },
});

/** One dense line series (the stacked-panel perf contract). */
const line = (
  name: string,
  color: string,
  data: (number | null)[],
  extra: Record<string, unknown> = {},
) => ({
  name,
  type: "line" as const,
  symbol: "none",
  connectNulls: false,
  sampling: "lttb" as const,
  triggerLineEvent: false,
  lineStyle: { color, width: 1.3 },
  itemStyle: { color },
  emphasis: { focus: "series" as const },
  data,
  ...extra,
});

/** GEX per 1% spot move in 亿元 — ``gex`` is the underlying value of delta
 *  change per 1-unit spot move, so a 1% move is gex x spot x 1% (spot in
 *  the same unit the GEX used: the RAW close over the price scale). */
export function gexPerOnePctYi(
  gex: number | null,
  spotRaw: number | null,
  priceScale: number,
): number | null {
  if (gex == null || spotRaw == null || spotRaw <= 0) return null;
  return (gex * (spotRaw / priceScale) * 0.01) / 1e8;
}

/** The SIGNAL context the Short-Term Movs options_wall family's chart
 *  adds (2026-12-15 — this page's main plot imported as the family's
 *  trigger-source chart): the family's signal events as the shared
 *  buy ▲ / sell ▼ / no-action markers anchored ON THE SPOT CLOSE
 *  CURVE (the actions read on the traded curve; the wall lines stay
 *  the trigger evidence beside them), plus the in-chart title the
 *  signal card names. Absent (the Options page) = the plain plot. */
export interface WallGexSignalOpts {
  signalEvents?: readonly SignalEventPoint[];
  selectedDate?: string | null;
  title?: string;
}

/**
 * Main plot — the wall strikes against the spot close. A wall line that
 * sits away from spot is a level price has not reached; one that touches
 * it is the guide's stall zone.
 */
export function buildWallGexMainOption(
  rows: WallGexStatsRow[],
  themeMode: ThemeMode,
  priceScale: number,
  /** Optional signal context (the Short-Term Movs options_wall chart):
   *  the event markers on the spot curve + the title override. */
  signal?: WallGexSignalOpts,
): EChartsOption {
  const c = axisColors(themeMode);
  const dates = rows.map((r) => r.date);
  const scaled = (pick: (r: WallGexStatsRow) => number | null) =>
    rows.map((r) => {
      const v = pick(r);
      return v != null ? v / priceScale : null;
    });
  // The signal markers ride the spot close curve (display scale); an
  // event on a date with no spot that day skips (the shared layer's
  // honest gap).
  const events = signal?.signalEvents ?? [];
  const markerSeries =
    events.length > 0
      ? signalEventScatterSeries(
          events,
          new Map<string, number | null | undefined>(
            rows.map((r) => [
              r.date,
              r.spot != null ? r.spot / priceScale : null,
            ]),
          ),
          { selectedDate: signal?.selectedDate ?? null, z: 12 },
        )
      : [];

  return baseChartOption(themeMode, {
    title: {
      text: signal?.title
        ?? "Option walls & gamma pin vs spot — near-term (≤ 45 DTE) max-OI strikes",
      left: 4,
      top: 0,
      textStyle: { color: c.textColor, fontSize: 11, fontWeight: 600 },
    },
    tooltip: commonTooltip(themeMode, {
      axisPointer: undefined,
      borderWidth: 1,
      padding: [6, 10],
      textStyle: { color: c.textColor, fontSize: 12 },
      formatter: (params: unknown) => {
        const list = params as Array<{ dataIndex: number }>;
        const idx = list[0]?.dataIndex ?? -1;
        const r = rows[idx];
        if (!r) return "";
        return (
          tooltipHeader(c, r.date) +
          tooltipRow(SPOT_COLOR, SPOT_NAME, r.spot != null ? r.spot / priceScale : null, "") +
          tooltipRow(UP_COLOR, CALL_WALL_NAME, r.call_wall_strike != null ? r.call_wall_strike / priceScale : null, "") +
          tooltipRow(UP_COLOR, "  call OI", r.call_wall_oi, "") +
          tooltipRow(DOWN_COLOR, PUT_WALL_NAME, r.put_wall_strike != null ? r.put_wall_strike / priceScale : null, "") +
          tooltipRow(DOWN_COLOR, "  put OI", r.put_wall_oi, "") +
          tooltipRow(MA60_COLOR, GAMMA_WALL_NAME, r.gamma_wall_strike != null ? r.gamma_wall_strike / priceScale : null, "")
        );
      },
    }),
    legend: commonLegend(themeMode, {
      data: [
        SPOT_NAME,
        CALL_WALL_NAME,
        PUT_WALL_NAME,
        GAMMA_WALL_NAME,
        ...markerSeries.map((s) => String(s.name)),
      ],
    }),
    dataZoom: commonDataZoom(),
    grid: { left: 64, right: 24, top: 48, bottom: 44 },
    xAxis: mkXAxis(0, dates, c, true),
    yAxis: mkYAxis(0, priceScale > 1 ? "price (yuan)" : "index points", c),
    series: [
      line(SPOT_NAME, SPOT_COLOR, scaled((r) => r.spot)),
      line(CALL_WALL_NAME, UP_COLOR, scaled((r) => r.call_wall_strike)),
      line(PUT_WALL_NAME, DOWN_COLOR, scaled((r) => r.put_wall_strike)),
      line(GAMMA_WALL_NAME, MA60_COLOR, scaled((r) => r.gamma_wall_strike), {
        lineStyle: { color: MA60_COLOR, width: 1.1, type: "dashed" },
      }),
      // The signal events ON the spot curve (the signal context only)
      ...markerSeries,
    ],
  });
}

/**
 * Companion A — the normalized wall distances (signed away from spot:
 * negative once spot closed beyond the wall) and the wall strikes'
 * day-over-day OI change. Two grids on the shared date axis.
 */
export function buildWallGexDistanceOption(
  rows: WallGexStatsRow[],
  themeMode: ThemeMode,
): EChartsOption {
  const c = axisColors(themeMode);
  const dates = rows.map((r) => r.date);
  const col = (pick: (r: WallGexStatsRow) => number | null) => rows.map(pick);
  const zeroMark = {
    silent: true,
    symbol: "none",
    label: { show: false },
    lineStyle: { color: MUTED_INLINE_COLOR, type: "dashed" as const, width: 1 },
    data: [{ yAxis: 0 }],
  };
  const gridOf = (i: number) => ({ left: 64, right: 24, top: i === 0 ? 48 : 198, height: i === 0 ? 114 : 116 });

  return baseChartOption(themeMode, {
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    tooltip: commonTooltip(themeMode, {
      axisPointer: { type: "line", lineStyle: { color: "#999999" } },
      borderWidth: 1,
      padding: [6, 10],
      textStyle: { color: c.textColor, fontSize: 12 },
      formatter: (params: unknown) => {
        const list = params as Array<{ dataIndex: number }>;
        const r = rows[list[0]?.dataIndex ?? -1];
        if (!r) return "";
        return (
          tooltipHeader(c, r.date) +
          tooltipRow(UP_COLOR, CALL_DIST_NAME, r.call_wall_dist_pct, "%") +
          tooltipRow(DOWN_COLOR, PUT_DIST_NAME, r.put_wall_dist_pct, "%") +
          tooltipRow(MA60_COLOR, GAMMA_DIST_NAME, r.gamma_wall_dist_pct, "%") +
          tooltipRow(UP_COLOR, CALL_OI_CHG_NAME, r.call_wall_oi_delta_1d, "") +
          tooltipRow(DOWN_COLOR, PUT_OI_CHG_NAME, r.put_wall_oi_delta_1d, "")
        );
      },
    }),
    legend: commonLegend(themeMode, {
      data: [CALL_DIST_NAME, PUT_DIST_NAME, GAMMA_DIST_NAME, CALL_OI_CHG_NAME, PUT_OI_CHG_NAME],
    }),
    dataZoom: commonDataZoom({ xAxisIndex: [0, 1] }).map((d, i) =>
      i === 1 ? { ...d, show: false } : d,
    ),
    grid: [gridOf(0), gridOf(1)],
    xAxis: [mkXAxis(0, dates, c, false), mkXAxis(1, dates, c, true)],
    yAxis: [mkYAxis(0, "dist %", c), mkYAxis(1, "Δ OI (contracts)", c)],
    series: [
      line(CALL_DIST_NAME, UP_COLOR, col((r) => r.call_wall_dist_pct), { markLine: zeroMark }),
      line(PUT_DIST_NAME, DOWN_COLOR, col((r) => r.put_wall_dist_pct)),
      line(GAMMA_DIST_NAME, MA60_COLOR, col((r) => r.gamma_wall_dist_pct)),
      {
        name: CALL_OI_CHG_NAME,
        type: "bar",
        xAxisIndex: 1,
        yAxisIndex: 1,
        barMaxWidth: 3,
        itemStyle: { color: UP_COLOR, opacity: 0.75 },
        data: col((r) => r.call_wall_oi_delta_1d),
        markLine: zeroMark,
      },
      {
        name: PUT_OI_CHG_NAME,
        type: "bar",
        xAxisIndex: 1,
        yAxisIndex: 1,
        barMaxWidth: 3,
        itemStyle: { color: DOWN_COLOR, opacity: 0.75 },
        data: col((r) => r.put_wall_oi_delta_1d),
      },
    ],
  });
}

/**
 * Companion B — the chain's gamma exposure per 1% spot move: net GEX
 * (bars, green = dealers dampen moves, red = hedging amplifies them) with
 * the call and put legs.
 */
export function buildNetGexOption(
  rows: WallGexStatsRow[],
  themeMode: ThemeMode,
  priceScale: number,
): EChartsOption {
  const c = axisColors(themeMode);
  const dates = rows.map((r) => r.date);
  const onePct = (pick: (r: WallGexStatsRow) => number | null) =>
    rows.map((r) => gexPerOnePctYi(pick(r), r.spot, priceScale));
  const net = onePct((r) => r.net_gex);

  return baseChartOption(themeMode, {
    tooltip: commonTooltip(themeMode, {
      axisPointer: { type: "line", lineStyle: { color: "#999999" } },
      borderWidth: 1,
      padding: [6, 10],
      textStyle: { color: c.textColor, fontSize: 12 },
      formatter: (params: unknown) => {
        const list = params as Array<{ dataIndex: number }>;
        const r = rows[list[0]?.dataIndex ?? -1];
        if (!r) return "";
        // gexPerOnePctYi already returns 亿元 (the templates append the unit)
        const yi = (v: number | null) => (v != null ? fmtNum(v, 2) : "—");
        const dot = (color: string) => tooltipDot(color);
        return (
          tooltipHeader(c, r.date) +
          `<div style="line-height:1.7;">${dot(MUTED_PALETTE[4])}${CALL_GEX_NAME}: ` +
          `<b>${yi(gexPerOnePctYi(r.call_gex, r.spot, priceScale))} 亿</b></div>` +
          `<div style="line-height:1.7;">${dot(MUTED_PALETTE[3])}${PUT_GEX_NAME}: ` +
          `<b>${yi(gexPerOnePctYi(r.put_gex, r.spot, priceScale))} 亿</b></div>` +
          `<div style="line-height:1.7;">${dot(r.net_gex != null && r.net_gex >= 0 ? UP_COLOR : DOWN_COLOR)}` +
          `${NET_GEX_NAME}: <b>${yi(gexPerOnePctYi(r.net_gex, r.spot, priceScale))} 亿</b></div>`
        );
      },
    }),
    legend: commonLegend(themeMode, {
      data: [NET_GEX_NAME, CALL_GEX_NAME, PUT_GEX_NAME],
    }),
    dataZoom: commonDataZoom().map((d, i) => (i === 1 ? { ...d, show: false } : d)),
    grid: { left: 64, right: 24, top: 48, bottom: 28 },
    xAxis: mkXAxis(0, dates, c, true),
    yAxis: mkYAxis(0, "GEX per 1% move (亿元)", c),
    series: [
      {
        name: NET_GEX_NAME,
        type: "bar",
        barMaxWidth: 3,
        data: net.map((v) => ({
          value: v,
          itemStyle: {
            color: v != null && v >= 0 ? UP_COLOR : DOWN_COLOR,
            opacity: 0.6,
          },
        })),
      },
      line(CALL_GEX_NAME, MUTED_PALETTE[4], onePct((r) => r.call_gex), {
        silent: true,
      }),
      line(PUT_GEX_NAME, MUTED_PALETTE[3], onePct((r) => r.put_gex), {
        silent: true,
      }),
    ],
  });
}
