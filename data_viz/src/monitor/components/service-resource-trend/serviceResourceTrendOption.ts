/**
 * Option builder for the per-service resource trend — the process's
 * self-sampled CPU over one window of heartbeat beats (LEFT axis, % of the
 * whole machine) against its RAM and VRAM (RIGHT axis, GiB), plus — only
 * on the host reporter's own row (server_cluster.monitor) — the
 * device-wide GPU memory on an axis of its own, fixed 0..the device total
 * (the line's height IS the GPU's fill level). monitor.service_resource_
 * audit via GET /api/monitor/stream/resources. `times` / `cpu` /
 * `rssGiB` / `vramGiB` / `gpuUsedGiB` are the index-aligned arrays the
 * parent ServiceResourceTrend pivots the samples into; `gpuUsedGiB` is
 * null when the service carries no host samples. Pure: option in, option
 * out; theme comes in as `mode` (never read from the store here).
 */
import React from "react";
import type {
  EChartsOption,
  LineSeriesOption,
  YAXisComponentOption,
} from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import { fmtDate, fmtDateTimeShanghai } from "@/shared/datetime";
// The zone constant is not re-exported from the datetime barrel.
import { SHANGHAI_TZ } from "@/shared/datetime/shanghai";
import { renderReactElement, tooltipComponents } from "@/lib/react-tooltip-renderer";
import { fmtPct } from "@/monitor/fmt";
import {
  axisColors,
  commonDataZoom,
  commonGrid,
  MA20_COLOR,
  MA60_COLOR,
  NEUTRAL_FILL,
  PALETTE_HI,
} from "@/theme/chart-palette";

const CPU = "CPU %";
const RAM = "RAM";
const VRAM = "VRAM";
const GPU_DEVICE = "GPU used (device)";

/** Shanghai "HH:mm:ss" of one instant — the shared datetime module stops
 *  at the minute; the seconds tell sub-minute ticks apart. */
const SHANGHAI_HMS = new Intl.DateTimeFormat("en-GB", {
  timeZone: SHANGHAI_TZ,
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});

/** One x tick (epoch ms) in Shanghai wall clock — "HH:mm", ":ss" only once
 *  ticks fall inside a minute; the FIRST tick and every midnight tick lead
 *  with the day ("Nov-27 18:00" / "Nov-28"), so a window crossing midnight
 *  still reads its days. */
function tickLabel(ms: number, index: number): string {
  const hms = SHANGHAI_HMS.format(new Date(ms));
  const day = fmtDate(ms).slice(5); // "Nov-27" — the display format, year dropped
  if (hms === "00:00:00") return day;
  const time = hms.endsWith(":00") ? hms.slice(0, 5) : hms;
  return index === 0 ? `${day} ${time}` : time;
}

/** The hover note: the sample's Shanghai time, then one row per series on
 *  the pointer — a null (a gap) is skipped. On a time axis `axisValue` is
 *  the snapped sample's epoch ms and each point its [time, value] pair,
 *  a missing figure arriving as null or NaN. Children pass as separate
 *  arguments, never one array: React's dev build asks an array for keys
 *  (the custom renderer flattens either shape the same way). */
function tooltipFormatter(params: unknown): string {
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
    rows.push(
      React.createElement(
        tooltipComponents.Row,
        null,
        p.marker ?? "",
        `${p.seriesName ?? ""} `,
        React.createElement(
          tooltipComponents.Bold,
          null,
          p.seriesName === CPU ? fmtPct(y, 1) : `${y.toFixed(2)} GiB`,
        ),
      ),
    );
  }
  return renderReactElement(React.createElement(React.Fragment, null, ...rows));
}

export function buildServiceResourceTrendOption(
  times: string[],
  cpu: Array<number | null>,
  rssGiB: Array<number | null>,
  vramGiB: Array<number | null>,
  gpuUsedGiB: Array<number | null> | null,
  gpuTotalGiB: number | null,
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  // A time axis plots [time, value] pairs — the ISO stamps ride in as each
  // point's x (ECharts parses them itself).
  const points = (
    values: Array<number | null>,
  ): Array<[string, number | null]> =>
    times.map((t, i) => [t, values[i] ?? null]);
  // The device line only on the host reporter's row, and only when the
  // host has a GPU (a CPU-only host reports nulls throughout).
  const hasDevice = gpuUsedGiB != null && gpuUsedGiB.some((v) => v != null);
  const series: LineSeriesOption[] = [
    {
      name: CPU,
      type: "line",
      yAxisIndex: 0,
      data: points(cpu),
      showSymbol: false,
      lineStyle: { color: PALETTE_HI, width: 1.5 },
      itemStyle: { color: PALETTE_HI },
      z: 5,
    },
    {
      name: RAM,
      type: "line",
      yAxisIndex: 1,
      data: points(rssGiB),
      showSymbol: false,
      lineStyle: { color: MA20_COLOR, width: 1.5 },
      itemStyle: { color: MA20_COLOR },
    },
    {
      name: VRAM,
      type: "line",
      yAxisIndex: 1,
      data: points(vramGiB),
      showSymbol: false,
      connectNulls: false, // a null = no allocator reported — a gap
      lineStyle: { color: MA60_COLOR, width: 1.5 },
      itemStyle: { color: MA60_COLOR },
    },
  ];
  if (hasDevice && gpuUsedGiB != null) {
    series.push({
      name: GPU_DEVICE,
      type: "line",
      yAxisIndex: 2, // the device axis — see yAxis below
      data: points(gpuUsedGiB),
      showSymbol: false,
      connectNulls: false,
      // Dashed neutral: the DEVICE's memory, every process and Windows
      // app included — on a 0..device-total axis, so its height is the
      // GPU's fill level.
      lineStyle: { color: NEUTRAL_FILL, width: 1.2, type: "dashed" },
      itemStyle: { color: NEUTRAL_FILL },
    });
  }
  const yAxis: YAXisComponentOption[] = [
    {
      type: "value",
      name: CPU,
      nameTextStyle: { color: c.textColor, fontSize: 9 },
      min: 0,
      max: 100,
      axisLabel: { color: c.textColor, fontSize: 9 },
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    {
      type: "value",
      name: "GiB",
      nameTextStyle: { color: c.textColor, fontSize: 9 },
      // Memory reads from ZERO: an axis scaled to the data's own min..max
      // turns a ±9 MiB RSS wobble into a dramatic curve.
      min: 0,
      axisLabel: { color: c.textColor, fontSize: 9 },
      splitLine: { show: false }, // the left axis alone grids the canvas
    },
  ];
  if (hasDevice) {
    // The device line's OWN axis, fixed 0..the GPU total. It cannot share
    // the process's GiB axis: auto-scaled to the data, a "GPU total"
    // markLine sat ABOVE the axis and was clipped away whenever the GPU
    // was not nearly full — and a ~150 MiB process beside a ~14 GiB
    // device line was squashed flat against the bottom. The top is the
    // total rounded UP to a whole GiB, so no tick prints the byte-exact
    // figure (31842773472 B → "31.8427734").
    yAxis.push({
      type: "value",
      name: "GPU",
      nameTextStyle: { color: c.textColor, fontSize: 9 },
      position: "right",
      offset: 44,
      min: 0,
      splitNumber: 4,
      axisLabel: {
        color: c.textColor,
        fontSize: 9,
        formatter: (v: number) => String(Math.round(v)),
      },
      splitLine: { show: false },
      // Two axes share the right edge: their crosshair value bubbles would
      // land on the same spot — the tooltip already carries this value.
      axisPointer: { label: { show: false } },
      ...(gpuTotalGiB != null ? { max: Math.ceil(gpuTotalGiB) } : {}),
    });
  }
  return baseChartOption(mode, {
    legend: { data: [CPU, RAM, VRAM, ...(hasDevice ? [GPU_DEVICE] : [])] },
    // Two top rows: the shared legend sits in the top-right corner, where
    // ECharts also draws a RIGHT axis's name — the taller top band keeps
    // the axis names below the legend instead of under it. A wider right
    // margin makes room for the device axis's offset labels.
    grid: commonGrid({ top: 48, bottom: 56, ...(hasDevice ? { right: 100 } : {}) }),
    dataZoom: commonDataZoom(),
    tooltip: commonTooltip(mode, { formatter: tooltipFormatter }),
    xAxis: {
      type: "time",
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: {
        color: c.textColor,
        fontSize: 9,
        hideOverlap: true,
        formatter: tickLabel,
      },
      splitLine: { show: false },
    },
    yAxis,
    series,
  });
}
