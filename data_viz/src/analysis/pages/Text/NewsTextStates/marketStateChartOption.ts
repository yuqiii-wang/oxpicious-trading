/**
 * News Text States chart options — the two semantic charts of the
 * consolidated panel (text.news_text_daily, one market scope × four
 * source classes; 2026-12-12; the source-classes / talk-cross-check /
 * mapping-quality charts demised 2026-12-12, user-directed — the class
 * comparison lives in the Scope pick, the mapping in the chips and the
 * readout):
 *   1 Mood ↔ market   the index close and the mood level — the
 *                     SAME-DAY mapping the panel measures
 *   2 Mood states     persistent ema10 / shock ema3 (σ) + the level,
 *                     the persistent line read against its OWN quantiles
 * Every builder returns a COMPLETE option (EChart applies notMerge).
 */
import type { EChartsOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
// The date / value axis builders live in the shared chart kit since
// 2026-12-13, when the Trending Topics panel became their second caller.
import { categoryAxis, valueAxis, type AxisColors } from "@/shared/charts/axes";
import {
  axisColors,
  commonDataZoom,
  commonGrid,
  MA20_COLOR,
  MA5_COLOR,
  MA60_COLOR,
  NEUTRAL_FILL,
} from "@/theme/chart-palette";
import type { NewsTextStatesChartRow } from "@shared/types";

/** 'news_source_class' codes (the static.label_dim mirror — the API
 *  validates the same set): 0 all, 1 social, 2 official, 3 web. */
export const SOURCE_CLASS = {
  all: "0",
  social: "1",
  official: "2",
  web: "3",
} as const;

/** The scored-article floor of a trustworthy daily reading (the
 *  2026-12-12 study: same-day r 0.02 on 1-3 scored articles, 0.17 at
 *  4-7, ~0.45 from 8). */
export const RELIABLE_MIN_SCORED = 8;

/** Perf flags for a dense line series (see the module perf contract). */
const LINE_PERF = {
  sampling: "lttb",
  triggerLineEvent: false,
} as const;

// Shared since 2026-11-28 (the Debt page's merged yield/spread card uses it
// too); re-exported so the page keeps the local path.
export { stripZoomSlider } from "@/shared/charts/dataZoom";

/** The finite values of the series' TRAILING 5y (5 x 365.25 days off
 *  the latest row — the _common/lookback.py mirror). */
function ema10Recent(values: number[], rows: NewsTextStatesChartRow[]):
    number[] {
  if (rows.length === 0) return [];
  const cutoffMs = Date.parse(rows[rows.length - 1].date) - 1826 * 86_400_000;
  const cutoff = new Date(cutoffMs).toISOString().slice(0, 10);
  return values.filter((_, i) => rows[i] != null && rows[i].date >= cutoff);
}

/** Linear-interpolated quantile of the finite values (null when empty). */
export function quantile(values: number[], q: number): number | null {
  const sorted = values.filter((v) => Number.isFinite(v)).sort((a, b) => a - b);
  if (sorted.length === 0) return null;
  const pos = (sorted.length - 1) * q;
  const lo = Math.floor(pos);
  const hi = Math.min(lo + 1, sorted.length - 1);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
}

/** A silent dashed reference line set on one y value, labelled mid-line
 *  (the line's ends sit on the axis labels). */
function refLines(
  c: AxisColors,
  items: Array<{ y: number | null; label: string }>,
): Record<string, unknown> {
  return {
    silent: true,
    symbol: "none",
    lineStyle: { type: "dashed", color: c.axisLineColor, width: 1 },
    label: { color: c.textColor, fontSize: 9, position: "insideMiddleTop" },
    data: items
      .filter((it) => it.y != null)
      .map((it) => ({ yAxis: it.y, label: { formatter: it.label } })),
  };
}

// ---------------------------------------------------------------------------
//  Chart 1 — MOOD ↔ MARKET (the same-day mapping; carries the time slider)
// ---------------------------------------------------------------------------

/** The index close against the PERSISTENT mood line (ema10, σ): the
 *  daily level is too noisy to read a mapping off, and on a shared canvas
 *  it collides with the price line (chart 2 keeps it). */
export function buildMoodMarketOption(
  rows: NewsTextStatesChartRow[],
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  return baseChartOption(mode, {
    legend: { data: ["Index close", "Mood · persistent (ema10)"], top: 0 },
    tooltip: commonTooltip(mode),
    // bottom: the date labels sit BETWEEN the plot and the slider (bottom 6,
    // height 18) — at the siblings' 30 they land under the slider's track
    grid: { ...commonGrid({ left: 64, right: 48 }), top: 40, bottom: 48 },
    dataZoom: commonDataZoom({ xAxisIndex: 0 }),
    xAxis: categoryAxis(rows.map((r) => r.date), c),
    yAxis: [
      { ...valueAxis(c, "close"), scale: true },
      { ...valueAxis(c, "σ"), scale: true },
    ],
    series: [
      {
        name: "Index close", type: "line", yAxisIndex: 0,
        data: rows.map((r) => r.close),
        symbol: "none", lineStyle: { color: NEUTRAL_FILL, width: 1.2 },
        ...LINE_PERF,
      },
      {
        name: "Mood · persistent (ema10)", type: "line", yAxisIndex: 1,
        data: rows.map((r) => r.sent_ema10),
        symbol: "none", lineStyle: { color: MA5_COLOR, width: 2 },
        connectNulls: true,
        ...LINE_PERF,
      },
    ],
  });
}

// ---------------------------------------------------------------------------
//  Chart 2 — MOOD STATES (persistent / shock in σ + the raw level)
// ---------------------------------------------------------------------------

export function buildMoodOption(
  rows: NewsTextStatesChartRow[],
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const ema10 = rows.map((r) => r.sent_ema10 ?? NaN);
  return baseChartOption(mode, {
    legend: {
      data: ["Mood · persistent (ema10)", "Mood · shock (ema3)", "Mood · level"],
      top: 0,
    },
    tooltip: commonTooltip(mode),
    grid: { ...commonGrid({ left: 56, right: 56 }), top: 40, bottom: 30 },
    dataZoom: commonDataZoom({ xAxisIndex: 0 }),
    xAxis: categoryAxis(rows.map((r) => r.date), c),
    yAxis: [
      { ...valueAxis(c, "σ"), scale: true },
      { ...valueAxis(c, "level"), scale: true, splitLine: { show: false } },
    ],
    series: [
      {
        name: "Mood · persistent (ema10)", type: "line", yAxisIndex: 0,
        data: rows.map((r) => r.sent_ema10),
        symbol: "none", lineStyle: { color: MA60_COLOR, width: 2.4 },
        connectNulls: true,
        // the persistent line is NARROW (sd ~0.3): its stretched / washed-out
        // tails are its own p95 / p5 over the TRAILING 5y (the 2026-12-15
        // lookback cap; was the loaded history) — the same cuts the mood
        // chip reads
        markLine: refLines(c, [
          { y: quantile(ema10Recent(ema10, rows), 0.95), label: "p95" },
          { y: quantile(ema10Recent(ema10, rows), 0.05), label: "p5" },
        ]),
        ...LINE_PERF,
      },
      {
        name: "Mood · shock (ema3)", type: "line", yAxisIndex: 0,
        data: rows.map((r) => r.sent_ema3),
        symbol: "none", lineStyle: { color: MA20_COLOR, width: 0.9, opacity: 0.85 },
        connectNulls: true,
        ...LINE_PERF,
      },
      {
        name: "Mood · level", type: "line", yAxisIndex: 1,
        data: rows.map((r) => r.sent_level),
        symbol: "none", lineStyle: { color: MA5_COLOR, width: 0.8, opacity: 0.55 },
        areaStyle: { color: MA5_COLOR, opacity: 0.07 },
        connectNulls: true,
        ...LINE_PERF,
      },
    ],
  });
}
