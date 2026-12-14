/**
 * The risk CURVES chart option — ONE LINE PER RULE of the picked risk
 * type. Pure builder mirroring Signals/Valuation/valuationCurvesOption.ts.
 *
 * Read modes:
 *   • percentage (default): own-history trailing percentile (0..1) on a
 *     0..100% axis with the rule's dashed high / low side zone edges
 *     (the generic positional sides, user-directed 2026-12-11 "the side
 *     is only named high/low").
 *   • absolute: raw level on the left axis — yuan curves stay in raw
 *     yuan in the data and format in 亿 on the axis (the house Amt-axis
 *     convention).
 *
 * AXIS PLACEMENT (2026-12-12, user-directed "move the slope y-axis to
 * lower 20% to right y-axis that does not largely overlap main margin
 * position curve"): the rules whose curve spec declares `axis: "right"`
 * (the roof/floor slope family) ride a SECOND y-axis on the right whose
 * scale is PINNED so its whole data band occupies only the lower
 * SLOPE_BAND_FRAC (20%) of the plot — the steepness gauges read in
 * their own band instead of crowding the main range-position curve
 * (both read modes; the left axis keeps the full height). In the
 * percentage read the right axis is the same 0..1 rank compressed into
 * the band (max = 1 / frac, labels shown inside the band only); in the
 * absolute read its min/max derive from the right curves' own values
 * so the band hugs the data. The side-zone edges are left-axis
 * geometry — never drawn against the pinned axis.
 */
import type { EChartsOption, LineSeriesOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import type { OhlcMode } from "@/lib/ohlc";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import { axisColors, commonDataZoom, commonGrid } from "@/theme/chart-palette";
import type { RiskCurve, RiskCurvePoint } from "@shared/types";
import { curveColor, formatCurveValue } from "./risksMeta";

const AXIS_NAME: Record<string, string> = {
  yuan: "余额 (亿)",
  ratio: "Ratio",
  bp: "bp",
  percentile: "Percentile",
  // percent covers both percent-level curves: the roof/floor range
  // position (0..100) and the roof/floor-gap risk verdict's signed
  // state gauge (-100 / 0 / +100)
  percent: "%",
};

/** The share of the plot height the right-axis curves' band occupies
 *  (the slope family pinned to the lower fifth — see the header). */
const SLOPE_BAND_FRAC = 0.2;

export interface RiskSideZones {
  zoneFrac: number | null;
}

export function curveReadValue(
  point: RiskCurvePoint,
  mode: OhlcMode,
): number | null {
  return mode === "percentage" ? point.pct_rank : point.value;
}

export function riskSideZoneEdges(
  zoneFrac: number,
): { high: number; low: number } {
  return { high: 1 - zoneFrac, low: zoneFrac };
}

const pctWord = (rank: number): string => `${Math.round(rank * 100)}%`;

export interface CurveYearPage {
  startPct: number;
  endPct: number;
}

export function buildRisksCurvesOption(
  curves: readonly RiskCurve[],
  mode: OhlcMode,
  themeMode: ThemeMode,
  zones: RiskSideZones | null = null,
  page: CurveYearPage | null = null,
): EChartsOption {
  const c = axisColors(themeMode);
  const pct = mode === "percentage";
  const dates = (curves.find((cv) => cv.points.length > 0)?.points ?? [])
    .map((p) => p.date);
  const aligned = new Map<string, Array<RiskCurvePoint | null>>(
    curves.map((cv) => {
      const byDate = new Map(cv.points.map((p) => [p.date, p] as const));
      return [cv.label, dates.map((d) => byDate.get(d) ?? null)];
    }),
  );
  const seriesOf = new Map(curves.map((cv) => [cv.label, cv] as const));
  const left = curves.find((cv) => cv.axis === "left");
  const rightCurves = curves.filter((cv) => cv.axis === "right");
  const hasRight = rightCurves.length > 0;
  const rightUnit = rightCurves[0]?.unit ?? "percent";

  // The right-axis curves' pinned band: their plotted values' extent —
  // the own-history rank in the percentage read, the raw level in the
  // absolute one.
  const bandRead = (p: RiskCurvePoint): number | null =>
    curveReadValue(p, mode);
  const bandValues = rightCurves.flatMap((cv) =>
    cv.points.map(bandRead).filter((v): v is number => v != null),
  );
  const bandLo = bandValues.length > 0 ? Math.min(...bandValues) : 0;
  const bandHi = bandValues.length > 0 ? Math.max(...bandValues) : 1;
  const bandSpan = bandHi - bandLo;
  // a 5% pad each side keeps the band's extremes off the grid edges;
  // the domain is then inflated 1/frac so the padded band fills exactly
  // the lower SLOPE_BAND_FRAC of the plot
  const bandPad =
    bandSpan > 0 ? bandSpan * 0.05 : Math.max(Math.abs(bandHi) * 0.05, 1);
  const rightMin = bandLo - bandPad;
  const rightMax = rightMin + (bandSpan + 2 * bandPad) / SLOPE_BAND_FRAC;

  const showZones = pct && zones != null && zones.zoneFrac != null;
  const edges = showZones ? riskSideZoneEdges(zones.zoneFrac as number) : null;

  const isYuanLeft = left?.unit === "yuan";

  return baseChartOption(themeMode, {
    grid: commonGrid({ bottom: 50 }),
    dataZoom: commonDataZoom(
      undefined,
      page ? page.startPct : 0,
      page ? page.endPct : 100,
    ),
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
          // the slope family's rank axis compressed into the lower
          // band: rank 1.0 sits at the band's top edge (max = 1/frac),
          // labels shown only inside the band
          ...(hasRight
            ? [
                {
                  type: "value" as const,
                  min: 0,
                  max: 1 / SLOPE_BAND_FRAC,
                  interval: 0.5,
                  axisLabel: {
                    color: c.textColor,
                    fontSize: 9,
                    formatter: (v: number) =>
                      v <= 1 ? pctWord(v) : "",
                  },
                  splitLine: { show: false },
                },
              ]
            : []),
        ]
      : [
          {
            type: "value" as const,
            name: AXIS_NAME[left?.unit ?? "yuan"] ?? "",
            scale: true,
            axisLabel: {
              color: c.textColor,
              fontSize: 9,
              ...(isYuanLeft
                ? {
                    formatter: (v: number) =>
                      Math.abs(v) >= 1e9
                        ? (v / 1e8).toFixed(0)
                        : (v / 1e8).toFixed(2),
                  }
                : {}),
            },
            splitLine: { lineStyle: { color: c.splitLineColor } },
          },
          // the slope family's level axis — its own scale pinned into
          // the lower band (see the header); labels inside the band only
          ...(hasRight
            ? [
                {
                  type: "value" as const,
                  name: AXIS_NAME[rightUnit] ?? "",
                  min: rightMin,
                  max: rightMax,
                  axisLabel: {
                    color: c.textColor,
                    fontSize: 9,
                    formatter: (v: number) =>
                      v <= bandHi ? formatCurveValue(rightUnit, v) : "",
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
        yAxisIndex: cv.axis === "right" ? 1 : 0,
        data: (aligned.get(cv.label) ?? []).map((p) =>
          p == null ? null : curveReadValue(p, mode),
        ),
        showSymbol: false,
        connectNulls: false,
        lineStyle: { width: 1.5, color },
        itemStyle: { color },
      };
      if (edges != null && zones != null && cv.axis !== "right") {
        // the side zones are the LEFT rank axis' geometry — a
        // right-axis series must not carry them (its y maps through
        // the pinned band scale)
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
            zoneLine(edges.high, `high ≥ ${pctWord(edges.high)}`),
            zoneLine(edges.low, `low ≤ ${pctWord(edges.low)}`),
          ],
        };
      }
      return series;
    }),
  });
}
