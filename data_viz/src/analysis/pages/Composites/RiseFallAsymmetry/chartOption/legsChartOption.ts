/**
 * The Rise/Fall legs chart option — the close line SEGMENTED by the
 * zigzag legs (rise green / fall red, `connectNulls: false` so each leg
 * is its own colored span) with the relief moves plotted as markers on
 * their extreme dates (fall-side relief rallies = the "multiple
 * rebounds in falling" events; rise-side pullbacks the mirror).
 *
 * nature: time series (close) + events (legs/reliefs) — one price axis,
 * markers keep their sparseness (no interpolation between them).
 */
import type { EChartsOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import {
  axisColors,
  commonDataZoom,
  commonGrid,
  DOWN_COLOR,
  UP_COLOR,
} from "@/theme/chart-palette";
import type {
  RiseFallClosePoint,
  RiseFallLegRow,
  RiseFallReliefRow,
} from "@shared/types";

export function buildRiseFallLegsChartOption(
  close: RiseFallClosePoint[],
  legs: RiseFallLegRow[],
  reliefs: RiseFallReliefRow[],
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const dates = close.map((p) => p.date);
  const closeByKey = new Map(close.map((p) => [p.date, p.close]));

  // Date -> the leg side(s) covering it: a leg spans [start_date ..
  // end_date] INCLUSIVE of both pivots (the shared pivot date belongs
  // to both neighbours so the colored segments connect).
  const inRise = new Set<string>();
  const inFall = new Set<string>();
  for (const leg of legs) {
    const target = leg.side === 0 ? inRise : inFall;
    for (const p of close) {
      if (p.date >= leg.start_date && p.date <= leg.end_date) {
        target.add(p.date);
      }
    }
  }
  const riseVals = close.map((p) => (inRise.has(p.date) ? p.close : null));
  const fallVals = close.map((p) => (inFall.has(p.date) ? p.close : null));

  // Relief markers at their extreme dates, sized by the move; only
  // reliefs whose date is on this chart's axis render.
  const reboundMarkers: [string, number, number][] = [];
  const pullbackMarkers: [string, number, number][] = [];
  for (const r of reliefs) {
    const px = closeByKey.get(r.end_date);
    if (px == null) continue;
    const entry: [string, number, number] = [r.end_date, px, r.size_pct];
    (r.side === 1 ? reboundMarkers : pullbackMarkers).push(entry);
  }

  return baseChartOption(mode, {
    legend: { data: ["Rise", "Fall", "Rebound", "Pullback"] },
    grid: commonGrid({ bottom: 50 }),
    dataZoom: commonDataZoom(),
    tooltip: commonTooltip(mode, {
      formatter: (params: unknown) => {
        const list = Array.isArray(params) ? params : [params];
        const lines: string[] = [];
        for (const p of list) {
          const d = p as {
            seriesName?: string;
            name?: string;
            value?: number | [string, number, number];
            data?: unknown;
          };
          if (d.seriesName === "Rebound" || d.seriesName === "Pullback") {
            const v = d.data as [string, number, number];
            lines.push(
              `${v[0]} · ${d.seriesName} ${v[2]?.toFixed(1)}% ` +
                `→ close ${v[1]?.toFixed(2)}`,
            );
          } else if (typeof d.value === "number") {
            lines.push(`${d.name} · close ${d.value.toFixed(2)}`);
          }
        }
        return lines.join("<br/>");
      },
    }),
    xAxis: {
      type: "category",
      data: dates,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9 },
    },
    yAxis: {
      type: "value",
      scale: true,
      axisLabel: { color: c.textColor, fontSize: 9 },
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    series: [
      {
        name: "Rise",
        type: "line",
        data: riseVals,
        connectNulls: false,
        showSymbol: false,
        lineStyle: { color: UP_COLOR, width: 1.4 },
        itemStyle: { color: UP_COLOR },
      },
      {
        name: "Fall",
        type: "line",
        data: fallVals,
        connectNulls: false,
        showSymbol: false,
        lineStyle: { color: DOWN_COLOR, width: 1.4 },
        itemStyle: { color: DOWN_COLOR },
      },
      {
        name: "Rebound",
        type: "scatter",
        data: reboundMarkers,
        symbol: "triangle",
        symbolSize: (_v: unknown, params: unknown) =>
          6 + Math.min(14, ((params as { data: [string, number, number] }).data[2] ?? 0) * 2),
        itemStyle: { color: DOWN_COLOR, opacity: 0.85 },
      },
      {
        name: "Pullback",
        type: "scatter",
        data: pullbackMarkers,
        symbol: "triangle",
        symbolRotate: 180,
        symbolSize: (_v: unknown, params: unknown) =>
          6 + Math.min(14, ((params as { data: [string, number, number] }).data[2] ?? 0) * 2),
        itemStyle: { color: UP_COLOR, opacity: 0.85 },
      },
    ],
  });
}
