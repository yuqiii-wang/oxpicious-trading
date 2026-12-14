/**
 * Vol-index statistics chart builder — the VIX statistical guide
 * (analysis.options_vol_index_stats, 2026-12-09): four small multiples on
 * one shared date axis —
 *
 *   term structure  vol_index_30d / vol_index_90d (the guide's contango /
 *                   backwardation ratio: < 0.95 contango, > 1.00
 *                   backwardation — the two dashed references),
 *   z-scores        (VIX - rolling mean) / rolling std over 20 / 60
 *                   sessions, today included,
 *   percentile rank share of the PRIOR 252 sessions sitting below today's
 *                   VIX (0-100; null until the year is full),
 *   VRP             VIX - 20-session realized vol, in vol points (bars:
 *                   green = implied rich to realized, red = cheap).
 *
 * The tooltip is UNIFIED across grids (axis trigger reports only the
 * hovered grid's series), synthesized from the shared date index. The
 * slider entry stays in the option but hidden — the embedding card's main
 * chart carries the ONE slider and the echarts.connect group relays its
 * window here (the vol-index corr companion's convention).
 */
import {
  baseChartOption,
  commonTooltip,
} from "@/shared/charts/base-chart";
import {
  ATM_GRAY,
  DOWN_COLOR,
  IV_BLUE,
  MUTED_PALETTE,
  UP_COLOR,
  axisColors,
  commonDataZoom,
  commonLegend,
  windowBlueColor,
} from "@/theme/chart-palette";
import { fmtNum } from "@/lib/series";
import type { ThemeMode } from "@/store/filters";
import type { VolIndexStatsRow } from "@shared/types";
import type { EChartsOption } from "echarts";

export const TERM_RATIO_NAME = "Term 30/90";
export const Z20_NAME = "Z 20d";
export const Z60_NAME = "Z 60d";
export const PCT_RANK_NAME = "Pct rank 252d";
export const VRP_NAME = "VRP 20d";

/** Colored series dot inside tooltip rows (repo ColoredDot convention). */
function tooltipDot(color: string): string {
  return (
    `<span style="display:inline-block;width:9px;height:9px;border-radius:50%;` +
    `background:${color};margin-right:5px;border:1px solid rgba(0,0,0,0.2);` +
    `vertical-align:middle;"></span>`
  );
}

function tooltipRow(
  color: string | null,
  label: string,
  value: number | null,
  unit: string,
  valueColor?: string,
): string {
  const dot = color != null ? tooltipDot(color) : "";
  const v = value != null ? fmtNum(value, 2) : "—";
  const styled =
    valueColor != null && value != null
      ? `<b style="color:${valueColor}">${v}${unit}</b>`
      : `<b>${v}${unit}</b>`;
  return `<div style="line-height:1.7;">${dot}${label}: ${styled}</div>`;
}

/**
 * Build the four-grid statistics option. `dates` is the embedding card's
 * main-chart date axis (sorted), so the connect group keeps hover + zoom
 * index-aligned; `statsByDate` maps a date to its statistics row.
 */
export function buildVolIndexStatsOption(
  dates: string[],
  statsByDate: Map<string, VolIndexStatsRow>,
  themeMode: ThemeMode,
): EChartsOption {
  const c = axisColors(themeMode);

  const at = (d: string, pick: (r: VolIndexStatsRow) => number | null) => {
    const r = statsByDate.get(d);
    return r ? pick(r) : null;
  };
  const term = dates.map((d) => at(d, (r) => r.term_ratio_30_90));
  const z20 = dates.map((d) => at(d, (r) => r.vol_z_20));
  const z60 = dates.map((d) => at(d, (r) => r.vol_z_60));
  // percentile rank stored 0..1 — plotted 0..100
  const pct = dates.map((d) => at(d, (r) => (r.vol_pct_rank_252 != null ? r.vol_pct_rank_252 * 100 : null)));
  const vrp = dates.map((d) => at(d, (r) => r.vrp_20));

  const mkXAxis = (gridIndex: number, showLabel: boolean) => ({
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
    extra: Record<string, unknown> = {},
  ) => ({
    type: "value" as const,
    gridIndex,
    name,
    scale: true,
    nameTextStyle: { color: c.textColor, fontSize: 9 },
    axisLine: { show: false },
    axisLabel: { color: c.textColor, fontSize: 9 },
    splitLine: { lineStyle: { color: c.splitLineColor } },
    ...extra,
  });
  const line = (
    name: string,
    gridIndex: number,
    color: string,
    data: (number | null)[],
    extra: Record<string, unknown> = {},
  ) => ({
    name,
    type: "line" as const,
    xAxisIndex: gridIndex,
    yAxisIndex: gridIndex,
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
  const zeroMark = {
    silent: true,
    symbol: "none",
    label: { show: false },
    lineStyle: { color: ATM_GRAY, type: "dashed" as const, width: 1 },
    data: [{ yAxis: 0 }],
  };

  return baseChartOption(themeMode, {
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    tooltip: commonTooltip(themeMode, {
      axisPointer: { type: "line", lineStyle: { color: "#999999" } },
      borderWidth: 1,
      padding: [6, 10],
      textStyle: { color: c.textColor, fontSize: 12 },
      formatter: (params: unknown) => {
        const list = params as Array<{ dataIndex: number }>;
        const idx = list[0]?.dataIndex ?? -1;
        const d = idx >= 0 && idx < dates.length ? dates[idx] : "";
        const r = statsByDate.get(d);
        if (!r) return "";
        return (
          `<div style="font-weight:600;border-bottom:1px solid ${c.splitLineColor};` +
          `margin-bottom:4px;padding-bottom:2px;">${d}</div>` +
          tooltipRow(MUTED_PALETTE[0], TERM_RATIO_NAME, r.term_ratio_30_90, "") +
          tooltipRow(windowBlueColor(0, 2), Z20_NAME, r.vol_z_20, "σ") +
          tooltipRow(windowBlueColor(1, 2), Z60_NAME, r.vol_z_60, "σ") +
          tooltipRow(
            IV_BLUE,
            PCT_RANK_NAME,
            r.vol_pct_rank_252 != null ? r.vol_pct_rank_252 * 100 : null,
            "%",
          ) +
          tooltipRow(
            r.vrp_20 != null && r.vrp_20 >= 0 ? UP_COLOR : DOWN_COLOR,
            VRP_NAME,
            r.vrp_20,
            " vp",
            r.vrp_20 != null && r.vrp_20 >= 0 ? UP_COLOR : DOWN_COLOR,
          )
        );
      },
    }),
    legend: commonLegend(themeMode, {
      data: [TERM_RATIO_NAME, Z20_NAME, Z60_NAME, PCT_RANK_NAME, VRP_NAME],
    }),
    // The embedding card's main chart carries the visible slider (same
    // echarts.connect group) — keep the pair so the relayed actions zoom
    // this chart, hide the slider (one slider per card).
    dataZoom: [
      commonDataZoom({ xAxisIndex: [0, 1, 2, 3] })[0],
      { ...commonDataZoom({ xAxisIndex: [0, 1, 2, 3] })[1], show: false },
    ],
    // 2 x 2 small multiples
    grid: [
      { left: 56, right: "53%", top: 34, height: 108 },
      { left: "53%", right: 24, top: 34, height: 108 },
      { left: 56, right: "53%", top: 178, height: 108 },
      { left: "53%", right: 24, top: 178, height: 108 },
    ],
    xAxis: [mkXAxis(0, false), mkXAxis(1, false), mkXAxis(2, true), mkXAxis(3, true)],
    yAxis: [
      mkYAxis(0, "30/90"),
      mkYAxis(1, "z"),
      mkYAxis(2, "%", { min: 0, max: 100, scale: false }),
      mkYAxis(3, "VRP vp"),
    ],
    series: [
      line(TERM_RATIO_NAME, 0, MUTED_PALETTE[0], term, {
        // the guide's thresholds: contango below 0.95, backwardation above 1.00
        markLine: {
          silent: true,
          symbol: "none",
          label: { show: false },
          lineStyle: { color: ATM_GRAY, type: "dashed", width: 1 },
          data: [{ yAxis: 1 }, { yAxis: 0.95 }],
        },
      }),
      line(Z20_NAME, 1, windowBlueColor(0, 2), z20, { markLine: zeroMark }),
      line(Z60_NAME, 1, windowBlueColor(1, 2), z60),
      line(PCT_RANK_NAME, 2, IV_BLUE, pct, {
        areaStyle: { color: "rgba(31,119,180,0.08)" },
      }),
      {
        name: VRP_NAME,
        type: "bar",
        xAxisIndex: 3,
        yAxisIndex: 3,
        barMaxWidth: 3,
        data: vrp.map((v) =>
          v != null ? { value: v, itemStyle: { color: v >= 0 ? UP_COLOR : DOWN_COLOR } } : null,
        ),
        markLine: zeroMark,
      },
    ],
  });
}
