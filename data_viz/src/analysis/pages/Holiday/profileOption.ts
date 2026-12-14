/**
 * buildProfileOption — the closure-profile chart: how each closure class's
 * cross-section trades BY SESSION OFFSET around the closure (T-1 = the
 * eve, T+1 = the first session back), as grouped bars — one color per
 * class, so the weekend / short-holiday / long-holiday readings sit side
 * by side at every offset. TOP grid: the picked return-side metric (the
 * cross-sectional median return, its win rate, or the share of codes
 * up); BOTTOM grid: the turnover gap to the prior-20-session mean. The
 * closure itself is the blank category between T-1 and T+1.
 *
 * Every figure is the MEDIAN over the bucket's sessions — single events
 * are outlier-driven (the 2020 春节 COVID crash, the 2024-09-30 stimulus
 * rally), so the page never shows a mean without its median beside it.
 */
import React from "react";
import type { EChartsOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import type { HolidayKind, HolidayProfileCell } from "@shared/types";
import {
  baseChartOption,
  commonTooltip,
  emptyChartOption,
} from "@/shared/charts/base-chart";
import { MUTED_PALETTE, axisColors, commonGrid } from "@/theme/chart-palette";
import { renderReactElement, tooltipComponents } from "@/lib/react-tooltip-renderer";
import { fmtNum } from "@/lib/series";
import {
  HOLIDAY_KIND_LABEL,
  fmtGapPct,
  fmtSessions,
  fmtShare,
  fmtSignedPct,
} from "./constants";

/** The top grid's metric (the profile cells' columns; the two shares
 *  are drawn in percent with their 50% no-effect baseline). */
export type ProfileMetric = "ret_median" | "ret_up_rate" | "up_ratio_median";

export const PROFILE_METRICS: ReadonlyArray<{ value: ProfileMetric; label: string }> = [
  { value: "ret_median", label: "Median return" },
  { value: "ret_up_rate", label: "Win rate" },
  { value: "up_ratio_median", label: "Codes up" },
];

const METRIC_AXIS_NAME: Record<ProfileMetric, string> = {
  ret_median: "Median return",
  ret_up_rate: "Sessions with a positive median",
  up_ratio_median: "Share of codes up",
};

/** The classes in legend / bar order. */
export const PROFILE_KINDS: readonly HolidayKind[] = [
  "weekend",
  "short_holiday",
  "long_holiday",
];

/** One color per class — the long holiday (the class the leave-bridging
 *  rule is about) carries the warm red. */
export const PROFILE_KIND_COLOR: Record<HolidayKind, string> = {
  weekend: MUTED_PALETTE[0],
  short_holiday: MUTED_PALETTE[1],
  long_holiday: MUTED_PALETTE[3],
};

interface AxisSlot {
  label: string;
  side: "pre" | "closure" | "post";
  offset: number;
}

const cellKey = (kind: HolidayKind, side: string, offset: number): string =>
  `${kind}|${side}|${offset}`;

export function buildProfileOption(
  cells: readonly HolidayProfileCell[],
  mode: ThemeMode,
  metric: ProfileMetric,
): EChartsOption {
  const c = axisColors(mode);
  const maxOffset = cells.reduce((max, cell) => Math.max(max, cell.offset), 0);
  if (maxOffset === 0) return emptyChartOption(mode, "No profile for this slice");

  const lookup = new Map<string, HolidayProfileCell>();
  for (const cell of cells) lookup.set(cellKey(cell.kind, cell.side, cell.offset), cell);

  // T-max … T-1 | the closure | T+1 … T+max
  const axis: AxisSlot[] = [];
  for (let o = maxOffset; o >= 1; o--) axis.push({ label: `T-${o}`, side: "pre", offset: o });
  const closureIdx = axis.length;
  axis.push({ label: " ", side: "closure", offset: 0 });
  for (let o = 1; o <= maxOffset; o++) axis.push({ label: `T+${o}`, side: "post", offset: o });
  const categories = axis.map((slot) => slot.label);

  const isShare = metric !== "ret_median";
  const pct = (v: number | null): number | null =>
    v == null || !Number.isFinite(v) ? null : v * 100;
  const read = (
    kind: HolidayKind,
    slot: AxisSlot,
    pick: (cell: HolidayProfileCell) => number | null,
  ): number | null => {
    if (slot.side === "closure") return null;
    const cell = lookup.get(cellKey(kind, slot.side, slot.offset));
    if (!cell) return null;
    const v = pick(cell);
    return v == null || !Number.isFinite(v) ? null : v;
  };

  const zeroLine = {
    silent: true,
    symbol: "none",
    lineStyle: { color: c.axisLineColor, type: "dashed" as const },
    label: { show: false },
    data: [{ yAxis: isShare ? 50 : 0 }],
  };
  const closureBand = {
    silent: true,
    itemStyle: { color: c.splitLineColor, opacity: 0.7 },
    label: {
      show: true,
      position: "insideTop" as const,
      color: c.textColor,
      fontSize: 9,
      formatter: "closure",
    },
    data: [[{ xAxis: closureIdx }, { xAxis: closureIdx }]] as [
      [{ xAxis: number }, { xAxis: number }],
    ],
  };

  const series: EChartsOption["series"] = [];
  for (const kind of PROFILE_KINDS) {
    const color = PROFILE_KIND_COLOR[kind];
    series.push({
      type: "bar",
      name: HOLIDAY_KIND_LABEL[kind],
      xAxisIndex: 0,
      yAxisIndex: 0,
      data: axis.map((slot) =>
        read(kind, slot, (cell) => (isShare ? pct(cell[metric]) : cell[metric])),
      ),
      itemStyle: { color },
      ...(kind === PROFILE_KINDS[0] ? { markLine: zeroLine, markArea: closureBand } : {}),
    });
  }
  for (const kind of PROFILE_KINDS) {
    const color = PROFILE_KIND_COLOR[kind];
    series.push({
      type: "bar",
      name: `${HOLIDAY_KIND_LABEL[kind]} turnover`,
      xAxisIndex: 1,
      yAxisIndex: 1,
      data: axis.map((slot) =>
        read(kind, slot, (cell) => pct(cell.amt_vs_ma20_median)),
      ),
      itemStyle: { color, opacity: 0.5 },
      ...(kind === PROFILE_KINDS[0] ? { markLine: { ...zeroLine, data: [{ yAxis: 0 }] } } : {}),
    });
  }

  const valueAxis = (gridIndex: number, name: string, digits: number): Record<string, unknown> => ({
    type: "value",
    gridIndex,
    scale: true,
    name,
    nameTextStyle: { color: c.textColor, fontSize: 9, align: "left" },
    axisLine: { lineStyle: { color: c.axisLineColor } },
    axisLabel: {
      color: c.textColor,
      fontSize: 9,
      formatter: (v: number) => `${fmtNum(v, digits)}%`,
    },
    splitLine: { lineStyle: { color: c.splitLineColor, type: "dashed", opacity: 0.4 } },
  });
  const categoryAxis = (gridIndex: number, showLabel: boolean): Record<string, unknown> => ({
    type: "category",
    gridIndex,
    data: categories,
    axisLine: { lineStyle: { color: c.axisLineColor } },
    axisTick: { show: false },
    axisLabel: { show: showLabel, color: c.textColor, fontSize: 9, interval: 0 },
    splitLine: { show: false },
    axisPointer: { label: { show: false } },
  });

  return baseChartOption(mode, {
    grid: [
      commonGrid({ left: 72, right: 24, top: 48, height: "34%" }),
      commonGrid({ left: 72, right: 24, top: "58%", bottom: 36 }),
    ],
    // no ECharts legend — the card's caption row names the classes and
    // states each class's rule beside its color swatch
    legend: null,
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    tooltip: commonTooltip(mode, {
      axisPointer: { type: "shadow", crossStyle: { opacity: 0 } },
      formatter: (params: unknown) => {
        const arr = (Array.isArray(params) ? params : [params]) as Array<{
          dataIndex?: number;
        }>;
        const slot = axis[arr[0]?.dataIndex ?? -1];
        if (!slot) return "";
        if (slot.side === "closure") {
          return renderReactElement(
            React.createElement(
              "div",
              null,
              "The closure — no session trades here. Left: the sessions before it; right: the sessions after it.",
            ),
          );
        }
        const rows: React.ReactNode[] = [
          React.createElement(
            tooltipComponents.Header,
            null,
            `${slot.label} — ${fmtSessions(slot.offset, slot.side === "pre" ? "before the closure" : "after it")}`,
          ),
        ];
        for (const kind of PROFILE_KINDS) {
          const cell = lookup.get(cellKey(kind, slot.side, slot.offset));
          if (!cell) continue;
          rows.push(
            React.createElement(
              "div",
              { style: { marginTop: 4 } },
              React.createElement(
                tooltipComponents.Bold,
                { style: { color: PROFILE_KIND_COLOR[kind] } },
                HOLIDAY_KIND_LABEL[kind],
              ),
              `  median ${fmtSignedPct(cell.ret_median)} · up ${fmtShare(cell.ret_up_rate)}`,
            ),
            React.createElement(
              "div",
              { style: { opacity: 0.85, paddingLeft: 4 } },
              `codes up ${fmtShare(cell.up_ratio_median)} · mean ${fmtSignedPct(cell.ret_mean)} · `
                + `${fmtSessions(cell.n_sessions)} · ${fmtNum(cell.codes_median, 0)} codes`,
            ),
            React.createElement(
              "div",
              { style: { opacity: 0.85, paddingLeft: 4 } },
              `turnover ${fmtGapPct(cell.amt_vs_ma20_median)} vs prior-20 mean · thin ${fmtShare(cell.amt_thin_rate)}`,
            ),
          );
        }
        return renderReactElement(React.createElement("div", null, rows));
      },
    }),
    xAxis: [categoryAxis(0, false), categoryAxis(1, true)],
    yAxis: [
      valueAxis(0, METRIC_AXIS_NAME[metric], isShare ? 0 : 2),
      valueAxis(1, "Turnover vs prior-20-session mean", 1),
    ],
    series,
  });
}
