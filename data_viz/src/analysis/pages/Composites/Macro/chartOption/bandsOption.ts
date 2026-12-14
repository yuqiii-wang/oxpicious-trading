/**
 * Size-band option (外盘隔夜分档) — what one index does after a US night,
 * band by band of the overnight S&P 500 move: the chain open gap → session
 * → close drawn as a two-segment waterfall (the open segment from zero to
 * the mean open gap, the session segment from the gap to the mean
 * close-to-close return: gap + session = close), the share of up closes
 * on the right axis, and the NEXT day's mean return as a neutral diamond
 * (the carry-over test — it sits on zero). The segments are custom-series
 * rects between their two levels: a bar series always grows from zero, so
 * it cannot float a session that runs from the gap to the day. Every value
 * is the stored one (the API's expanding means) — nothing is derived here
 * beyond the segments' levels.
 */
import type { CustomSeriesOption, EChartsOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import type { MacroOvernightBucket } from "@shared/types";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import {
  MA120_COLOR,
  MUTED_PALETTE,
  PALETTE_HI,
  UP_COLOR,
  axisColors,
  commonGrid,
} from "@/theme/chart-palette";
import { SPX_BUCKET_LABELS, fmtRate, fmtSigned } from "../constants";

export const BAND_OPEN_SERIES = "Open gap";
export const BAND_SESSION_SERIES = "Session (open → close)";
export const BAND_NEXT_SERIES = "Next day";
export const BAND_UP_SERIES = "Close > 0 (%)";

/** One floating column per band between two levels (the options-trend
 *  bands' custom-series idiom). */
function floatingColumns(
  name: string,
  color: string,
  from: (number | null)[],
  to: (number | null)[],
): CustomSeriesOption {
  return {
    type: "custom",
    name,
    // the series color drives the legend swatch — the rect styles itself
    color,
    data: from.map((lo, i) => [i, lo, to[i]]),
    encode: { x: 0, y: [1, 2] },
    clip: true,
    progressive: 0,
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    renderItem: (params: any, api: any) => {
      const i = Number(params.dataIndex);
      const lo = from[i];
      const hi = to[i];
      if (lo == null || hi == null) return null;
      const cx = api.coord([i, 0])[0] as number;
      const y0 = api.coord([i, lo])[1] as number;
      const y1 = api.coord([i, hi])[1] as number;
      const height = Math.abs(y1 - y0);
      if (!Number.isFinite(cx) || height < 0.5) return null;
      const width = Math.min(api.size([1, 0])[0] * 0.62, 26);
      return {
        type: "rect",
        shape: { x: cx - width / 2, y: Math.min(y0, y1), width, height },
        style: { fill: color, opacity: 0.85 },
      };
    },
  };
}

export function buildBandsOption(
  buckets: MacroOvernightBucket[],
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const ordered = [...buckets].sort((a, b) => a.bucket_no - b.bucket_no);
  const band = (i: number) => SPX_BUCKET_LABELS[i] ?? `band ${i}`;
  const labels = ordered.map((b) => `${band(b.bucket_no)} · n ${b.n_sessions}`);
  const gap = ordered.map((b) => b.mean_open_gap_pct);
  const day = ordered.map((b) => b.mean_ret_pct);
  const next = ordered.map((b) => b.mean_next_ret_pct);
  const upRate = ordered.map((b) => (b.up_rate == null ? null : b.up_rate * 100));

  // the axis span: every level and the next day inside, at a 0.25 step
  let lo = 0;
  let hi = 0;
  for (const v of [...gap, ...day, ...next]) {
    if (v == null) continue;
    lo = Math.min(lo, v);
    hi = Math.max(hi, v);
  }
  const loBound = Math.floor(lo * 4) / 4 - 0.25;
  const hiBound = Math.ceil(hi * 4) / 4 + 0.25;

  return baseChartOption(mode, {
    grid: commonGrid({ bottom: 48, right: 64 }),
    tooltip: commonTooltip(mode, {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      formatter: (params: unknown) => {
        const list = Array.isArray(params) ? params : [params];
        const head = list[0] as { dataIndex?: number } | undefined;
        const i = head?.dataIndex;
        const b = i == null ? undefined : ordered[i];
        if (b == null) return "";
        return [
          `<b>${band(b.bucket_no)} · ${b.n_sessions} nights</b>`,
          `${BAND_OPEN_SERIES}: ${fmtSigned(b.mean_open_gap_pct)}%`,
          `${BAND_SESSION_SERIES}: ${fmtSigned(b.mean_intraday_pct)}%`,
          `close-to-close: ${fmtSigned(b.mean_ret_pct)}% · close &gt; 0: ${fmtRate(b.up_rate)}`,
          `${BAND_NEXT_SERIES}: ${fmtSigned(b.mean_next_ret_pct)}% · close &gt; 0: ${fmtRate(b.next_up_rate)}`,
        ].join("<br/>");
      },
    }),
    // the legend's tail stays clear of the right-hand axis name (the Debt
    // charts' pattern)
    legend: {
      data: [BAND_OPEN_SERIES, BAND_SESSION_SERIES, BAND_NEXT_SERIES, BAND_UP_SERIES],
      right: 112,
    },
    xAxis: {
      type: "category",
      data: labels,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9, interval: 0, rotate: 20 },
    },
    yAxis: [
      {
        type: "value",
        name: "log %",
        nameTextStyle: { color: c.textColor, fontSize: 9 },
        min: loBound,
        max: hiBound,
        axisLabel: { color: c.textColor, fontSize: 9 },
        splitLine: { lineStyle: { color: c.splitLineColor } },
      },
      {
        type: "value",
        name: "close > 0 (%)",
        nameTextStyle: { color: c.textColor, fontSize: 9 },
        min: 0,
        max: 100,
        axisLabel: { color: c.textColor, fontSize: 9 },
        splitLine: { show: false },
      },
    ],
    series: [
      // the open gap from zero to the gap, the session from the gap to the
      // day (they share the gap level: the two columns join into one)
      floatingColumns(BAND_OPEN_SERIES, PALETTE_HI, gap.map(() => 0), gap),
      floatingColumns(BAND_SESSION_SERIES, MUTED_PALETTE[1], gap, day),
      {
        type: "scatter",
        name: BAND_NEXT_SERIES,
        data: next,
        symbol: "diamond",
        symbolSize: 8,
        itemStyle: { color: MA120_COLOR, borderColor: c.textColor, borderWidth: 0.5 },
        tooltip: { valueFormatter: (v: unknown) => `${fmtSigned(v)}%` },
        z: 10,
        markLine: {
          silent: true,
          symbol: "none",
          lineStyle: { color: c.axisLineColor, type: "solid", width: 1 },
          label: { show: false },
          data: [{ yAxis: 0 }],
        },
      },
      {
        type: "line",
        name: BAND_UP_SERIES,
        data: upRate,
        yAxisIndex: 1,
        showSymbol: true,
        symbolSize: 5,
        connectNulls: true,
        lineStyle: { width: 1.4, type: "dashed", color: UP_COLOR },
        itemStyle: { color: UP_COLOR },
        tooltip: { valueFormatter: (v: unknown) => `${Number(v).toFixed(0)}%` },
        z: 9,
      },
    ],
  });
}
