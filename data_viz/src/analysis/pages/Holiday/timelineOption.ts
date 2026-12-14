/**
 * buildTimelineOption — the per-session timeline: the slice's whole
 * session series with TOP grid the cross-section's median return per
 * session as sign-colored bars, BOTTOM grid its turnover gap to the
 * prior-20-session mean. Every public holiday is shaded off — a short
 * holiday light, a long holiday (a bridged one's WHOLE span) darker — so
 * each event's run-up and return can be read against its closure;
 * `focusStart` (the event picked in the events table) outlines one
 * closure AND moves the time window onto it (a changed dataZoom
 * start/end is an intentional window change for the EChart wrapper).
 */
import React from "react";
import type { EChartsOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import type { HolidayEventRow, HolidaySessionRow } from "@shared/types";
import {
  baseChartOption,
  commonTooltip,
  emptyChartOption,
} from "@/shared/charts/base-chart";
import {
  DOWN_COLOR,
  MUTED_PALETTE,
  UP_COLOR,
  axisColors,
  commonDataZoom,
} from "@/theme/chart-palette";
import { fmtDate, fmtMonth } from "@/shared/datetime/display";
import { renderReactElement, tooltipComponents } from "@/lib/react-tooltip-renderer";
import { fmtNum } from "@/lib/series";
import {
  HOLIDAY_KIND_LABEL,
  WEEKDAY_SHORT,
  closureLabel,
  festivalLabel,
  fmtGapPct,
  fmtShare,
  fmtSignedPct,
} from "./constants";

/** Sessions the window opens on without a focused event (≈ one year). */
const DEFAULT_WINDOW = 250;

/** Sessions shown on each side of a focused event. */
const FOCUS_PAD = 70;

/** The share of a series a timeline axis spans: its |values| up to this
 *  percentile, so a few extreme sessions (a +400% turnover flood, the
 *  2024-09-30 rally) do not flatten every other bar — the outliers read
 *  in the tooltip. */
const AXIS_PERCENTILE = 0.98;

/** The symmetric axis bound of a series: its 98th-percentile |value| with
 *  a quarter of headroom, never below `floor`. */
function axisBound(values: readonly number[], floor: number): number {
  const magnitudes = values
    .map((v) => Math.abs(v))
    .filter((v) => Number.isFinite(v))
    .sort((a, b) => a - b);
  if (magnitudes.length === 0) return floor;
  const at = Math.min(
    magnitudes.length - 1,
    Math.floor(AXIS_PERCENTILE * (magnitudes.length - 1)),
  );
  return Math.max(floor, magnitudes[at] * 1.25);
}

/** A class's shade over its closures. */
const BAND_STYLE: Record<"short_holiday" | "long_holiday", { color: string; opacity: number }> = {
  short_holiday: { color: MUTED_PALETTE[1], opacity: 0.18 },
  long_holiday: { color: MUTED_PALETTE[3], opacity: 0.3 },
};

export function buildTimelineOption(
  rows: readonly HolidaySessionRow[],
  events: readonly HolidayEventRow[],
  mode: ThemeMode,
  focusStart: string | null,
): EChartsOption {
  const c = axisColors(mode);
  const n = rows.length;
  if (n === 0) return emptyChartOption(mode, "No sessions for this slice");

  const dates = rows.map((r) => r.date);

  // A slice can lack a calendar session (a day no scoped code carried a
  // return — 2021-04-06 in the important-stocks slice), so edges snap to
  // the nearest session the slice holds rather than to its data edge.
  /** The last session index on or before `date` (-1 = none). */
  const lastLe = (date: string): number => {
    let lo = 0;
    let hi = n - 1;
    let ans = -1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (dates[mid] <= date) {
        ans = mid;
        lo = mid + 1;
      } else {
        hi = mid - 1;
      }
    }
    return ans;
  };
  /** The first session index on or after `date` (n = none). */
  const firstGe = (date: string): number => {
    let lo = 0;
    let hi = n - 1;
    let ans = n;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (dates[mid] >= date) {
        ans = mid;
        hi = mid - 1;
      } else {
        lo = mid + 1;
      }
    }
    return ans;
  };
  /** The closure band of one event: its eve → the first session back. */
  const bandOf = (e: HolidayEventRow): [{ xAxis: string }, { xAxis: string }] | null => {
    const eveIdx = lastLe(e.prev_session);
    // no band for an event before the slice's first session, nor for one
    // still ahead of its last (the holidays the data has not reached)
    if (eveIdx < 0 || e.prev_session > dates[n - 1]) return null;
    return [
      { xAxis: dates[eveIdx] },
      { xAxis: dates[Math.min(firstGe(e.next_session), n - 1)] },
    ];
  };

  // One tick label at each month's first session.
  const monthStarts = new Set<string>();
  for (let i = 0; i < n; i++) {
    if (i === 0 || dates[i].slice(0, 7) !== dates[i - 1].slice(0, 7)) {
      monthStarts.add(dates[i]);
    }
  }

  /** The closure bands of the public-holiday events of one class. */
  const bandsOf = (kind: "short_holiday" | "long_holiday"): Array<
    [{ xAxis: string }, { xAxis: string }]
  > =>
    events.flatMap((e) => {
      const band = e.kind === kind ? bandOf(e) : null;
      return band ? [band] : [];
    });

  const focus = focusStart
    ? events.find((e) => e.start_date === focusStart) ?? null
    : null;
  const focusBand = focus ? bandOf(focus) : null;
  const focusEveIdx = focusBand ? lastLe(focusBand[0].xAxis) : -1;

  // The time window: onto the focused event, else the newest sessions.
  const lo = focusBand
    ? Math.max(0, focusEveIdx - FOCUS_PAD)
    : Math.max(0, n - DEFAULT_WINDOW);
  const hi = focusBand
    ? Math.min(n - 1, lastLe(focusBand[1].xAxis) + FOCUS_PAD)
    : n - 1;
  const span = Math.max(1, n - 1);
  const zoomStart = (lo / span) * 100;
  const zoomEnd = (hi / span) * 100;

  /** The session's position line(s) for the tooltip: "T-3 → 国庆 (long
   *  holiday)" before a closure, "T+2 ← 春节 (long holiday)" after one. */
  const positionOf = (r: HolidaySessionRow): string[] => {
    const lines: string[] = [];
    if (r.to_kind && r.to_offset != null) {
      lines.push(
        `T-${r.to_offset} → ${festivalLabel(r.to_name)} (${HOLIDAY_KIND_LABEL[r.to_kind].toLowerCase()})`,
      );
    }
    if (r.from_kind && r.from_offset != null) {
      lines.push(
        `T+${r.from_offset} ← ${festivalLabel(r.from_name)} (${HOLIDAY_KIND_LABEL[r.from_kind].toLowerCase()}) ended`,
      );
    }
    if (r.in_long_span) {
      lines.push("inside a bridged long holiday's span — left out of the profiles");
    }
    return lines;
  };

  const valueAxis = (
    gridIndex: number,
    name: string,
    digits: number,
    bound: number,
  ): Record<string, unknown> => ({
    type: "value",
    gridIndex,
    min: -bound,
    max: bound,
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
    data: dates,
    axisLine: { lineStyle: { color: c.axisLineColor } },
    axisTick: { show: false },
    axisLabel: {
      show: showLabel,
      color: c.textColor,
      fontSize: 9,
      // a label at each month's first session only — through `interval`
      // (a formatter returning "" lets the auto interval land on
      // non-month-start sessions and drop every label)
      interval: (_index: number, value: string) => monthStarts.has(value),
      formatter: (v: string) => fmtMonth(v),
    },
    splitLine: { show: false },
    axisPointer: { label: { show: false } },
  });

  const medianSeries = {
    name: "Median return",
    type: "bar" as const,
    xAxisIndex: 0,
    yAxisIndex: 0,
    data: rows.map((r) => {
      const v = r.median_ret;
      if (v == null || !Number.isFinite(v)) return null;
      return { value: v, itemStyle: { color: v >= 0 ? UP_COLOR : DOWN_COLOR } };
    }),
    barWidth: "60%",
    markArea: {
      silent: true,
      data: [
        ...bandsOf("short_holiday").map((pair) => [
          { ...pair[0], itemStyle: { color: BAND_STYLE.short_holiday.color, opacity: BAND_STYLE.short_holiday.opacity } },
          pair[1],
        ]),
        ...bandsOf("long_holiday").map((pair) => [
          { ...pair[0], itemStyle: { color: BAND_STYLE.long_holiday.color, opacity: BAND_STYLE.long_holiday.opacity } },
          pair[1],
        ]),
      ],
    },
  };
  const turnoverSeries = {
    name: "Turnover vs prior-20-session mean",
    type: "bar" as const,
    xAxisIndex: 1,
    yAxisIndex: 1,
    data: rows.map((r) => {
      const v = r.amt_vs_ma20;
      return v == null || !Number.isFinite(v) ? null : v * 100;
    }),
    barWidth: "60%",
    itemStyle: { color: MUTED_PALETTE[0], opacity: 0.6 },
  };

  // the focused closure's outline over the same band
  const focusOutline = focus && focusBand
    ? {
        silent: true,
        itemStyle: { color: "transparent", borderColor: c.textColor, borderWidth: 1.5 },
        label: {
          show: true,
          position: "insideTop" as const,
          color: c.textColor,
          fontSize: 10,
          formatter: closureLabel(focus.kind, focus.name, focus.name_to),
        },
        data: [focusBand],
      }
    : null;

  return baseChartOption(mode, {
    grid: [
      { left: 72, right: 24, top: 32, height: "44%" },
      // the bottom leaves room for the x-labels AND the dataZoom slider
      { left: 72, right: 24, top: "64%", bottom: 48 },
    ],
    dataZoom: commonDataZoom({ xAxisIndex: [0, 1] }, zoomStart, zoomEnd),
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    legend: null,
    tooltip: commonTooltip(mode, {
      axisPointer: { type: "shadow", crossStyle: { opacity: 0 } },
      formatter: (params: unknown) => {
        const arr = (Array.isArray(params) ? params : [params]) as Array<{
          dataIndex?: number;
        }>;
        const r = rows[arr[0]?.dataIndex ?? -1];
        if (!r) return "";
        const line = (text: string, muted = false) =>
          React.createElement(
            "div",
            { style: { ...(muted ? { opacity: 0.8 } : {}), marginTop: 1 } },
            text,
          );
        return renderReactElement(
          React.createElement(
            "div",
            null,
            React.createElement(
              tooltipComponents.Header,
              null,
              `${WEEKDAY_SHORT[r.weekday] ?? ""} ${fmtDate(r.date)}`,
            ),
            positionOf(r).map((t) => line(t, true)),
            line(
              `Median ${fmtSignedPct(r.median_ret)} · mean ${fmtSignedPct(r.mean_ret)} `
                + `· codes up ${fmtShare(r.up_ratio)}`,
            ),
            line(
              `Turnover ${fmtGapPct(r.amt_vs_ma20)} vs prior-20 mean · ${fmtNum(r.n_codes, 0)} codes`,
            ),
          ),
        );
      },
    }),
    xAxis: [categoryAxis(0, false), categoryAxis(1, true)],
    yAxis: [
      valueAxis(
        0,
        "Cross-section median return",
        2,
        axisBound(
          rows.map((r) => r.median_ret ?? NaN),
          1.5,
        ),
      ),
      valueAxis(
        1,
        "Turnover vs prior-20-session mean",
        1,
        axisBound(
          rows.map((r) => (r.amt_vs_ma20 ?? NaN) * 100),
          10,
        ),
      ),
    ],
    series: [
      medianSeries,
      turnoverSeries,
      // the focused closure's outline rides its own empty series so the
      // shading bands and the outline never share one markArea
      ...(focusOutline
        ? [
            {
              name: "Focused holiday",
              type: "line" as const,
              xAxisIndex: 0,
              yAxisIndex: 0,
              data: [],
              silent: true,
              markArea: focusOutline,
            },
          ]
        : []),
    ],
  });
}
