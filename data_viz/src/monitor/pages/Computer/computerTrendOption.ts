/**
 * Option builder for the Computer tab's trend panels — a generic
 * multi-series time-axis line chart over monitor.host_health samples
 * (one point per ~60s pass). Pure: option in, option out; theme comes
 * in as `mode` (never read from the store here). Each panel passes its
 * own series definitions (name, color, values, unit formatter) and an
 * optional right axis — the memory panel rides the non-free % line +
 * the watchdog's 75%/65% markLines on that right axis.
 */
import React from "react";
import type { EChartsOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import { fmtDate, fmtDateTimeShanghai } from "@/shared/datetime";
// The zone constant is not re-exported from the datetime barrel.
import { SHANGHAI_TZ } from "@/shared/datetime/shanghai";
import { renderReactElement, tooltipComponents } from "@/lib/react-tooltip-renderer";
import { axisColors, commonDataZoom, commonGrid } from "@/theme/chart-palette";

/** One line series of a panel — index-aligned to the panel's `times`. */
export interface TrendSeriesDef {
  name: string;
  color: string;
  values: Array<number | null>;
  /** Render on the RIGHT axis (the memory panel's % line rides there). */
  right?: boolean;
  dashed?: boolean;
  /** Value formatter for the tooltip + markLine labels ("58.1%"). */
  fmt?: (v: number) => string;
  /** Horizontal reference lines (the watchdog's high/low watermark). */
  markLines?: Array<{ label: string; value: number; color?: string }>;
}

/** Shanghai "HH:mm:ss" of one instant — the shared datetime module stops
 *  at the minute; the seconds tell sub-minute ticks apart. */
const SHANGHAI_HMS = new Intl.DateTimeFormat("en-GB", {
  timeZone: SHANGHAI_TZ,
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});

/** One x tick (epoch ms) in Shanghai wall clock — "HH:mm", ":ss" only
 *  once ticks fall inside a minute; the FIRST tick and every midnight
 *  tick lead with the day, so a window crossing midnight still reads. */
function tickLabel(ms: number, index: number): string {
  const hms = SHANGHAI_HMS.format(new Date(ms));
  const day = fmtDate(ms).slice(5); // "Nov-27" — the display format, year dropped
  if (hms === "00:00:00") return day;
  const time = hms.endsWith(":00") ? hms.slice(0, 5) : hms;
  return index === 0 ? `${day} ${time}` : time;
}

/** The hover note: the sample's Shanghai time, then one row per series
 *  on the pointer — a null (a gap) is skipped. On a time axis `axisValue`
 *  is the snapped sample's epoch ms and each point its [time, value]
 *  pair. Children pass as separate arguments, never one array (the
 *  custom renderer's key contract). */
function buildTooltipFormatter(
  fmtByName: Map<string, (v: number) => string>,
): (params: unknown) => string {
  return (params: unknown): string => {
    const arr = (Array.isArray(params) ? params : [params]) as Array<{
      axisValue?: string | number;
      marker?: string;
      seriesName?: string;
      value?: unknown;
    }>;
    const at = arr[0]?.axisValue;
    if (at == null || (typeof at === "number" && !Number.isFinite(at))) return "";
    const rows: React.ReactNode[] = [
      React.createElement(tooltipComponents.Header, null, fmtDateTimeShanghai(at)),
    ];
    for (const p of arr) {
      const y = Array.isArray(p.value) ? p.value[p.value.length - 1] : p.value;
      if (typeof y !== "number" || !Number.isFinite(y)) continue;
      const fmt = fmtByName.get(p.seriesName ?? "") ?? ((v: number) => String(v));
      rows.push(
        React.createElement(
          tooltipComponents.Row,
          null,
          p.marker ?? "",
          `${p.seriesName ?? ""} `,
          React.createElement(tooltipComponents.Bold, null, fmt(y)),
        ),
      );
    }
    return renderReactElement(React.createElement(React.Fragment, null, ...rows));
  };
}

export function buildComputerTrendOption(
  times: string[],
  series: TrendSeriesDef[],
  mode: ThemeMode,
  leftAxisName: string,
  rightAxisName: string | null,
): EChartsOption {
  const c = axisColors(mode);
  const hasRight = rightAxisName != null && series.some((s) => s.right);
  const fmtByName = new Map<string, (v: number) => string>();
  for (const s of series) fmtByName.set(s.name, s.fmt ?? ((v: number) => String(v)));

  const axisTime = {
    type: "time" as const,
    axisLine: { lineStyle: { color: c.axisLineColor } },
    axisLabel: {
      color: c.textColor,
      fontSize: 9,
      formatter: (v: number, index: number) => tickLabel(v, index),
      hideOverlap: true,
    },
    axisPointer: { label: { precision: 0 } },
  };
  const axisLeft = {
    type: "value" as const,
    name: leftAxisName,
    nameTextStyle: { color: c.textColor, fontSize: 9 },
    axisLabel: { color: c.textColor, fontSize: 9, hideOverlap: true },
    splitLine: { lineStyle: { color: c.axisLineColor, opacity: 0.4 } },
  };
  const axisRight = hasRight
    ? {
        type: "value" as const,
        name: rightAxisName,
        nameTextStyle: { color: c.textColor, fontSize: 9 },
        axisLabel: { color: c.textColor, fontSize: 9, formatter: "{value}%" },
        splitLine: { show: false },
        min: 0,
        max: 100,
      }
    : null;

  return baseChartOption(mode, {
    legend: { data: series.map((s) => s.name) },
    grid: commonGrid({ bottom: 50, top: 36 }),
    dataZoom: commonDataZoom(),
    tooltip: commonTooltip(mode, {
      formatter: buildTooltipFormatter(fmtByName),
    }),
    xAxis: axisTime,
    yAxis: hasRight && axisRight ? [axisLeft, axisRight] : axisLeft,
    series: series.map((s) => ({
      name: s.name,
      type: "line" as const,
      yAxisIndex: s.right && hasRight ? 1 : 0,
      showSymbol: false,
      connectNulls: false,
      lineStyle: {
        width: 1.5,
        color: s.color,
        type: s.dashed ? "dashed" : "solid",
      },
      itemStyle: { color: s.color },
      data: times.map((t, i) => [t, s.values[i] ?? null] as [string, number | null]),
      markLine: s.markLines
        ? {
            silent: true,
            symbol: "none",
            label: {
              position: "insideEndTop" as const,
              fontSize: 9,
              formatter: (p: { value?: number }) => {
                const fmt = s.fmt ?? ((v: number) => String(v));
                const ml = s.markLines?.find((m) => m.value === p.value);
                return ml ? `${ml.label} ${fmt(p.value ?? 0)}` : fmt(p.value ?? 0);
              },
            },
            lineStyle: { type: "dashed" as const, width: 1 },
            data: s.markLines.map((m) => ({
              yAxis: m.value,
              lineStyle: { color: m.color ?? s.color },
            })),
          }
        : undefined,
    })),
  });
}
