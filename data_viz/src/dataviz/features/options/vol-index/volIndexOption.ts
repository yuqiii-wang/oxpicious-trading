/**
 * Vol index chart builders — the daily 30-day model-free implied-volatility
 * index (analysis.options_vol_index, computed by
 * analysis/options/compute/vix.py with the CBOE VIX methodology on
 * settlement prices; see docs/options_vol_smile_study.md) plus its rolling
 * correlation against the underlying spot close
 * (analysis.options_vol_index_vs_spot_price_corr — Pearson ρ of daily spot
 * log-return vs vol-index log-change, CBOE's VIX-vs-spot convention).
 *
 * Series are aligned on the sorted union of dates (null where an
 * underlying has no value that day — honest gaps, no connecting).
 */
import {
  baseChartOption,
  commonTooltip,
} from "@/shared/charts/base-chart";
import {
  MUTED_PALETTE,
  SPOT_COLOR,
  UNDERLYING_LABELS,
  axisColors,
  commonDataZoom,
  commonGrid,
  commonLegend,
  windowBlueColor,
} from "@/theme/chart-palette";
import { fmtNum } from "@/lib/series";
import type { ThemeMode } from "@/store/filters";
import type { VolIndexCorrRow, VolIndexRow } from "@shared/types";
import type { EChartsOption } from "echarts";
import {
  signalEventScatterSeries,
  type SignalEventPoint,
} from "@/shared/charts/signalMarker";

export function volIndexUnderlyingLabel(code: string): string {
  return UNDERLYING_LABELS[code] ?? code;
}

/** The SIGNAL context the Short-Term Movs options_vix family's chart
 *  adds (2026-12-15 — this page's chart imported as the family's
 *  trigger-source plot): the family's signal events as the shared
 *  buy ▲ / sell ▼ / no-action markers anchored ON THE SPOT CLOSE
 *  CURVE (the right-hand axis — the actions read on the traded
 *  curve, the vol curves stay the trigger evidence beside them), plus
 *  the in-chart title the signal card names. Absent (the Options
 *  page) = the plain chart. */
export interface VolIndexSignalOpts {
  signalEvents?: readonly SignalEventPoint[];
  selectedDate?: string | null;
  title?: string;
}

/** Colored series dot inside tooltip rows (repo ColoredDot convention). */
function tooltipDot(color: string): string {
  return (
    `<span style="display:inline-block;width:9px;height:9px;border-radius:50%;` +
    `background:${color};margin-right:5px;border:1px solid rgba(0,0,0,0.2);` +
    `vertical-align:middle;"></span>`
  );
}

export function buildVolIndexOption(
  rows: VolIndexRow[],
  themeMode: ThemeMode,
  /** date → underlying spot close (yuan / index points) — optional context
   *  overlay on a second right-hand axis; absent → vol-only chart. */
  spotByDate?: Map<string, number | null>,
  /** Optional VIX3M twin per underlying (analysis.options_vol_index_stats
   *  .vol_index_90d — the constant-90d model-free index): underlying code →
   *  date → value. Drawn as a dashed line in its VIX's own hue; absent →
   *  no VIX3M series. */
  vix3mByUnderlying?: Map<string, Map<string, number | null>>,
  /** Optional signal context (the Short-Term Movs options_vix chart):
   *  the event markers on the spot curve + the title override. */
  signal?: VolIndexSignalOpts,
): EChartsOption {
  const c = axisColors(themeMode);

  const byUnderlying = new Map<string, Map<string, number | null>>();
  const dateSet = new Set<string>();
  for (const r of rows) {
    let series = byUnderlying.get(r.underlying_code);
    if (!series) {
      series = new Map();
      byUnderlying.set(r.underlying_code, series);
    }
    series.set(r.date, r.vol_index_30d);
    dateSet.add(r.date);
  }
  const dates = Array.from(dateSet).sort();
  const codes = Array.from(byUnderlying.keys()).sort();

  const hasSpot = spotByDate != null && spotByDate.size > 0;
  const hasVix3m = vix3mByUnderlying != null && vix3mByUnderlying.size > 0;

  // Series naming: the vol line carries the " VIX" suffix (a bare code
  // name would read as the price), the spot line takes the code name
  // itself — tooltip rows and legend read unambiguously side by side.
  const volName = (code: string) => `${volIndexUnderlyingLabel(code)} VIX`;
  const vix3mName = (code: string) => `${volIndexUnderlyingLabel(code)} VIX3M`;
  const spotName =
    codes.length === 1 ? volIndexUnderlyingLabel(codes[0]) : "Spot";

  // The signal markers ride the spot close curve (the right-hand axis);
  // an event on a date with no close that day skips (the shared layer's
  // honest gap).
  const events = signal?.signalEvents ?? [];
  const markerSeries =
    hasSpot && events.length > 0
      ? signalEventScatterSeries(
          events,
          new Map<string, number | null | undefined>(spotByDate!),
          {
            selectedDate: signal?.selectedDate ?? null,
            axisIndices: { xAxisIndex: 0, yAxisIndex: 1 },
            z: 12,
          },
        )
      : [];

  return baseChartOption(themeMode, {
    title: {
      text: signal?.title ?? "Vol Index (vol pts) — smile LEVEL per underlying",
      left: 4,
      top: 0,
      textStyle: { color: c.textColor, fontSize: 11, fontWeight: 600 },
    },
    tooltip: commonTooltip(themeMode, {
      // The original tooltip block had no axisPointer — keep the default
      // line pointer (dropping the kit's cross/snap default).
      axisPointer: undefined,
      borderWidth: 1,
      padding: [6, 10],
      textStyle: { color: c.textColor, fontSize: 12 },
      formatter: (params: unknown) => {
        const list = params as Array<{
          dataIndex: number;
          seriesName: string;
          value: number | null;
          color?: string;
        }>;
        const idx = list[0]?.dataIndex ?? -1;
        const date = idx >= 0 && idx < dates.length ? dates[idx] : "";
        const lines = list
          .filter((p) => p.value != null)
          .map((p) => {
            const dot = p.color != null ? tooltipDot(p.color) : "";
            return (
              `<div style="line-height:1.7;">${dot}${p.seriesName}: ` +
              `<b>${fmtNum(p.value as number, 2)}</b></div>`
            );
          })
          .join("");
        return (
          `<div style="font-weight:600;border-bottom:1px solid ${c.splitLineColor};` +
          `margin-bottom:4px;padding-bottom:2px;">${date}</div>` +
          (lines || "<div>—</div>")
        );
      },
    }),
    legend: commonLegend(themeMode, {
      data: [
        ...codes.map((code) => volName(code)),
        ...(hasVix3m ? codes.filter((code) => vix3mByUnderlying!.has(code)).map((code) => vix3mName(code)) : []),
        ...(hasSpot ? [spotName] : []),
        ...markerSeries.map((s) => String(s.name)),
      ],
    }),
    dataZoom: commonDataZoom(),
    grid: commonGrid({ top: 40, bottom: 44 }),
    xAxis: {
      type: "category",
      data: dates,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisTick: { show: false },
      axisLabel: { color: c.textColor, fontSize: 9 },
    },
    yAxis: [
      {
        type: "value",
        name: "vol pts",
        scale: true,
        nameTextStyle: { color: c.textColor, fontSize: 9 },
        axisLine: { show: false },
        axisLabel: { color: c.textColor, fontSize: 9 },
        splitLine: { lineStyle: { color: c.splitLineColor } },
      },
      // Right-hand price axis — only when the spot overlay is present
      // (no series binds to it otherwise).
      ...(hasSpot
        ? [
            {
              type: "value" as const,
              name: "spot close",
              scale: true,
              nameTextStyle: { color: c.textColor, fontSize: 9 },
              axisLine: { show: false },
              axisLabel: { color: c.textColor, fontSize: 9 },
              splitLine: { show: false },
            },
          ]
        : []),
    ],
    series: [
      ...codes.map((code, i) => {
        const series = byUnderlying.get(code)!;
        return {
          name: volName(code),
          type: "line" as const,
          symbol: "none",
          connectNulls: false,
          lineStyle: {
            color: MUTED_PALETTE[i % MUTED_PALETTE.length],
            width: 1.4,
          },
          itemStyle: { color: MUTED_PALETTE[i % MUTED_PALETTE.length] },
          emphasis: { focus: "series" as const },
          data: dates.map((d) => series.get(d) ?? null),
        };
      }),
      // The constant-90d VIX3M twin — dashed, in its VIX's own hue (the
      // 30/90 term structure reads as the gap between the two lines).
      ...(hasVix3m
        ? codes
            .filter((code) => vix3mByUnderlying!.has(code))
            .map((code) => {
              const series = vix3mByUnderlying!.get(code)!;
              const order = codes.indexOf(code);
              return {
                name: vix3mName(code),
                type: "line" as const,
                symbol: "none",
                connectNulls: false,
                sampling: "lttb" as const,
                lineStyle: {
                  color: MUTED_PALETTE[order % MUTED_PALETTE.length],
                  width: 1.2,
                  type: "dashed" as const,
                },
                itemStyle: { color: MUTED_PALETTE[order % MUTED_PALETTE.length] },
                emphasis: { focus: "series" as const },
                data: dates.map((d) => series.get(d) ?? null),
              };
            })
        : []),
      // Underlying spot close on the right axis (null where the OHLCV
      // source has no row that day — honest gaps, same as the vol series).
      ...(hasSpot
        ? [
            {
              name: spotName,
              type: "line" as const,
              yAxisIndex: 1,
              symbol: "none",
              connectNulls: false,
              lineStyle: { color: SPOT_COLOR, width: 1.2 },
              itemStyle: { color: SPOT_COLOR },
              emphasis: { focus: "series" as const },
              data: dates.map((d) => spotByDate!.get(d) ?? null),
            },
          ]
        : []),
      // The signal events ON the spot curve (the signal context only)
      ...markerSeries,
    ],
  });
}

/** Corr chart series spec — one curve per rolling window. The three
 *  windows are horizons of ONE metric (the vol-vs-spot rolling corr of
 *  the SAME underlying), so they share one blue hue at graded darkness
 *  (windowBlueColor: dark = 20d, light = 252d) — the futures dark-near /
 *  light-far ramp convention, not MUTED_PALETTE's hue-per-series. */
const CORR_SERIES: Array<{
  key: "corr_20d" | "corr_60d" | "corr_252d";
  name: string;
}> = [
  { key: "corr_20d", name: "Corr 20d" },
  { key: "corr_60d", name: "Corr 60d" },
  { key: "corr_252d", name: "Corr 252d" },
];

export function buildVolIndexCorrOption(
  corrRows: VolIndexCorrRow[],
  volRows: VolIndexRow[],
  themeMode: ThemeMode,
): EChartsOption {
  const c = axisColors(themeMode);

  // SAME date axis as the vol chart (sorted union of the vol rows' dates)
  // so the echarts.connect group syncs hover + dataZoom by index exactly;
  // the API returns the corr series linearly interpolated onto every
  // vol-index session (the stored 5-session stride samples + daily tail
  // are interpolated server-side; sessions outside the stored span stay
  // null and connectNulls joins them).
  // No in-chart title — the embedding card's footer caption labels it.
  const dates = Array.from(new Set(volRows.map((r) => r.date))).sort();
  const byDate = new Map(corrRows.map((r) => [r.date, r]));

  return baseChartOption(themeMode, {
    tooltip: commonTooltip(themeMode, {
      axisPointer: undefined,
      borderWidth: 1,
      padding: [6, 10],
      textStyle: { color: c.textColor, fontSize: 12 },
      formatter: (params: unknown) => {
        const list = params as Array<{
          dataIndex: number;
          seriesName: string;
          value: number | null;
          color?: string;
        }>;
        const idx = list[0]?.dataIndex ?? -1;
        const date = idx >= 0 && idx < dates.length ? dates[idx] : "";
        const lines = list
          .filter((p) => p.value != null)
          .map((p) => {
            const dot = p.color != null ? tooltipDot(p.color) : "";
            return (
              `<div style="line-height:1.7;">${dot}${p.seriesName}: ` +
              `<b>${fmtNum(p.value as number, 2)}</b></div>`
            );
          })
          .join("");
        return (
          `<div style="font-weight:600;border-bottom:1px solid ${c.splitLineColor};` +
          `margin-bottom:4px;padding-bottom:2px;">${date}</div>` +
          (lines || "<div>— (no corr sample that day)</div>")
        );
      },
    }),
    legend: commonLegend(themeMode, {
      data: CORR_SERIES.map((s) => s.name),
    }),
    // The vol chart's slider (same echarts.connect group) drives this
    // chart — keep the dataZoom pair so the relayed actions zoom it, but
    // hide the slider (one slider per card, no duplicated time scrubber).
    dataZoom: commonDataZoom().map((d, i) =>
      i === 1 ? { ...d, show: false } : d,
    ),
    grid: commonGrid({ top: 30, bottom: 28 }),
    xAxis: {
      type: "category",
      data: dates,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisTick: { show: false },
      axisLabel: { color: c.textColor, fontSize: 9 },
    },
    yAxis: {
      type: "value",
      min: -1,
      max: 1,
      interval: 0.5,
      name: "ρ",
      nameTextStyle: { color: c.textColor, fontSize: 9 },
      axisLine: { show: false },
      axisLabel: { color: c.textColor, fontSize: 9 },
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    series: CORR_SERIES.map((s, i) => {
      // One blue family at graded darkness (dark = 20d … light = 252d) —
      // the same ramp convention as the pair hedge-ratio windows.
      const ramp = windowBlueColor(i, CORR_SERIES.length);
      return {
        name: s.name,
        type: "line" as const,
        symbol: "none",
        connectNulls: true,
        lineStyle: { color: ramp, width: 1.4 },
        itemStyle: { color: ramp },
        emphasis: { focus: "series" as const },
        data: dates.map((d) => byDate.get(d)?.[s.key] ?? null),
      };
    }),
  });
}
