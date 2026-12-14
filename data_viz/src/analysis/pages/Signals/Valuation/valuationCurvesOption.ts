/**
 * The valuation CURVES chart option — ONE LINE PER RULE of the picked
 * valuation type (every rule has a valuation curve; several rules under a
 * type = several curves). All curves of a type read the same substrate
 * rows, so the first non-empty curve's dates are the shared category axis
 * and every curve is aligned onto it (a gap where it has no point).
 *
 * THE READ MODE (the shared Absolute / % toggle, OhlcMode): the %
 * read — the default — plots each point's OWN-HISTORY TRAILING
 * PERCENTILE (analysis.valuation.pct_rank, 0..1) on one 0..100% axis, so
 * where the valuation sits against its own history reads at a glance;
 * the absolute read plots the curve's own level (PE, a spread in bp) on
 * the left axis, and a rule may place its curve on the right axis (a
 * percentile) so rules of different scales read together. On the % read
 * the rule's two SIDE zones are drawn — the cheap / expensive edges of
 * the rank (the rule document's evaluation.zone_frac) — so the sides the
 * rules panel states are the zones the plot shows.
 *
 * THE YEAR PAGE (`page`, 2026-12-07 user-directed "add pagination that one
 * page show one year's all months"): a page narrows the dataZoom window to
 * one year — all the months of that year on one page; the slider still
 * shows the whole history with the page's slice lifted out and dragging
 * stays free. Pure builder; the base preamble carries the theme.
 */
import type { EChartsOption, LineSeriesOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import type { OhlcMode } from "@/lib/ohlc";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import { axisColors, commonDataZoom, commonGrid } from "@/theme/chart-palette";
import type { ValuationCurve, ValuationCurvePoint } from "@shared/types";
import { curveColor, formatCurveValue } from "./valuationMeta";

/** The axis name of a curve unit. */
const AXIS_NAME: Record<string, string> = {
  ratio: "Ratio",
  bp: "bp",
  percentile: "Percentile",
};

/** The side zones of the % read, as the rule document states them. */
export interface SideZones {
  /** Each side is the outer `zoneFrac` of the rank (0.10 = the outer
   *  10%); null when the rule document carries no evaluation zones. */
  zoneFrac: number | null;
  /** Which end of the curve is cheap (PE: low; the debt spreads: high). */
  cheapEnd: "low" | "high" | null;
}

/** The value a curve point plots in a read mode: the % read the
 *  own-history trailing percentile (0..1), the absolute read the
 *  curve's own level. */
export function curveReadValue(
  point: ValuationCurvePoint,
  mode: OhlcMode,
): number | null {
  return mode === "percentage" ? point.pct_rank : point.value;
}

/** The two side-zone edges of the rank (0..1), cheap and expensive. */
export function sideZoneEdges(
  zoneFrac: number,
  cheapEnd: "low" | "high",
): { cheap: number; expensive: number } {
  return cheapEnd === "high"
    ? { cheap: 1 - zoneFrac, expensive: zoneFrac }
    : { cheap: zoneFrac, expensive: 1 - zoneFrac };
}

/** The percent form of a rank edge ("10%"). */
const pctWord = (rank: number): string => `${Math.round(rank * 100)}%`;

/** A YEAR PAGE's dataZoom window, as percents of the shared axis (the
 *  chart's pagination: one page = one year, all its months). */
export interface CurveYearPage {
  startPct: number;
  endPct: number;
}

export function buildValuationCurvesOption(
  curves: readonly ValuationCurve[],
  mode: OhlcMode,
  themeMode: ThemeMode,
  zones: SideZones | null = null,
  page: CurveYearPage | null = null,
): EChartsOption {
  const c = axisColors(themeMode);
  const pct = mode === "percentage";
  const dates = (curves.find((cv) => cv.points.length > 0)?.points ?? [])
    .map((p) => p.date);
  // each curve aligned onto the shared axis (null where it has no point)
  const aligned = new Map<string, Array<ValuationCurvePoint | null>>(
    curves.map((cv) => {
      const byDate = new Map(cv.points.map((p) => [p.date, p] as const));
      return [cv.label, dates.map((d) => byDate.get(d) ?? null)];
    }),
  );
  const seriesOf = new Map(curves.map((cv) => [cv.label, cv] as const));
  const left = curves.find((cv) => cv.axis === "left");
  const right = curves.find((cv) => cv.axis === "right");

  const showZones = pct && zones != null && zones.zoneFrac != null &&
    zones.cheapEnd != null;
  const edges = showZones
    ? sideZoneEdges(zones.zoneFrac as number, zones.cheapEnd as "low" | "high")
    : null;

  return baseChartOption(themeMode, {
    grid: commonGrid({ bottom: 50 }),
    // a year page narrows the window to that year (the slider shows the
    // whole history with the page's slice lifted out; dragging stays free)
    dataZoom: commonDataZoom(
      undefined,
      page ? page.startPct : 0,
      page ? page.endPct : 100,
    ),
    // a single curve needs no legend (its name is in the title / tooltip)
    legend: curves.length > 1 ? { data: curves.map((cv) => cv.label) } : null,
    tooltip: commonTooltip(themeMode, {
      formatter: (params: unknown) => {
        const arr = Array.isArray(params) ? params : [params];
        const lines: string[] = [];
        for (const p of arr as {
          seriesName?: string;
          axisValueLabel?: string;
          dataIndex?: number;
          marker?: string;
        }[]) {
          if (p.axisValueLabel != null) lines.unshift(String(p.axisValueLabel));
          const cv = p.seriesName ? seriesOf.get(p.seriesName) : undefined;
          const point = cv && p.dataIndex != null
            ? aligned.get(cv.label)?.[p.dataIndex]
            : undefined;
          if (!cv || !point) continue;
          // both reads in the tooltip: the picked one first
          const rank = point.pct_rank == null
            ? ""
            : `${formatCurveValue("percentile", point.pct_rank)} pct`;
          const level = formatCurveValue(cv.unit, point.value);
          lines.push(
            `${p.marker ?? ""}${cv.label}: ${pct && rank ? `${rank} · ${level}` : `${level}${rank ? ` · ${rank}` : ""}`}`,
          );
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
    yAxis: pct
      ? [
          {
            type: "value" as const,
            name: AXIS_NAME.percentile,
            min: 0,
            max: 1,
            axisLabel: {
              color: c.textColor,
              fontSize: 9,
              formatter: (v: number) => pctWord(v),
            },
            splitLine: { lineStyle: { color: c.splitLineColor } },
          },
        ]
      : [
          {
            type: "value" as const,
            name: AXIS_NAME[left?.unit ?? "ratio"] ?? "",
            scale: true,
            axisLabel: { color: c.textColor, fontSize: 9 },
            splitLine: { lineStyle: { color: c.splitLineColor } },
          },
          ...(right != null
            ? [
                {
                  type: "value" as const,
                  name: AXIS_NAME[right.unit] ?? "",
                  min: 0,
                  max: 1,
                  axisLabel: {
                    color: c.textColor,
                    fontSize: 9,
                    formatter: (v: number) => pctWord(v),
                  },
                  splitLine: { show: false },
                },
              ]
            : []),
        ],
    series: curves.map((cv, i): LineSeriesOption => {
      const color = curveColor(i);
      const series: LineSeriesOption = {
        name: cv.label,
        type: "line",
        yAxisIndex: pct ? 0 : cv.axis === "right" ? 1 : 0,
        data: (aligned.get(cv.label) ?? []).map((p) =>
          p == null ? null : curveReadValue(p, mode),
        ),
        showSymbol: false,
        connectNulls: false,
        lineStyle: { width: 1.5, color },
        itemStyle: { color },
      };
      // the rule's two side zones — on the % read only (the zones are
      // edges of the rank, not of the level)
      if (edges != null && zones != null) {
        const cheapHigh = zones.cheapEnd === "high";
        const zoneLine = (y: number, label: string) => ({
          yAxis: y,
          lineStyle: {
            type: "dashed" as const,
            color: c.textColor,
            width: 1,
            opacity: 0.55,
          },
          label: {
            show: true,
            position: "insideEndTop" as const,
            color: c.textColor,
            fontSize: 9,
            formatter: label,
          },
        });
        series.markLine = {
          silent: true,
          symbol: "none",
          animation: false,
          data: [
            zoneLine(
              edges.cheap,
              `cheap ${cheapHigh ? "≥" : "≤"} ${pctWord(edges.cheap)}`,
            ),
            zoneLine(
              edges.expensive,
              `expensive ${cheapHigh ? "≤" : "≥"} ${pctWord(edges.expensive)}`,
            ),
          ],
        };
      }
      return series;
    }),
  });
}
