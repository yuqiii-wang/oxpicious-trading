/**
 * The forecast CURVES chart option — ONE LINE PER RULE of the picked
 * type (every rule has a curve; several rules under a type = several
 * curves). The merged builder of the forecast-rule pages (2026-12-14,
 * user-directed "refactor and simplify analysis signals risks to
 * reference valuation rules") — the Valuation and Risks option builders
 * were verbatim twins except for the family configuration below.
 *
 * All curves of a type read the same substrate rows, so the first
 * non-empty curve's dates are the shared category axis and every curve
 * is aligned onto it (a gap where it has no point).
 *
 * THE READ MODE (the shared Absolute / % toggle, OhlcMode): the % read —
 * the default — plots each point's OWN-HISTORY TRAILING PERCENTILE
 * (0..1) on one 0..100% axis, so where the reading sits against its own
 * history reads at a glance; the absolute read plots the curve's own
 * level on the left axis. On the % read the rule's two SIDE zones are
 * drawn — the family's `zoneEdges` config orients them (cheap /
 * expensive vs the positional high / low).
 *
 * AXIS PLACEMENT — the family config's `rightAxis`:
 *   • "absOnly" (valuation): a rule may place its curve on the right
 *     axis on the absolute read only (a percentile curve beside a level
 *     curve); the % read is one shared rank axis.
 *   • "banded" (risks, 2026-12-12, user-directed "move the slope y-axis
 *     to lower 20% to right y-axis that does not largely overlap main
 *     margin position curve"): the rules whose curve spec declares
 *     `axis: "right"` (the roof/floor slope family) ride a SECOND
 *     y-axis on the right in BOTH reads whose scale is PINNED so its
 *     whole data band occupies only the lower SLOPE_BAND_FRAC (20%) of
 *     the plot. In the percentage read the right axis is the same 0..1
 *     rank compressed into the band (max = 1 / frac, labels shown
 *     inside the band only); in the absolute read its min/max derive
 *     from the right curves' own values so the band hugs the data. The
 *     side-zone edges are left-axis geometry — never drawn against the
 *     pinned axis.
 *
 * THE YEAR PAGE (`page`, 2026-12-07 user-directed "add pagination that
 * one page show one year's all months"): a page narrows the dataZoom
 * window to one year — all the months of that year on one page; the
 * slider still shows the whole history with the page's slice lifted out
 * and dragging stays free. Pure builder; the base preamble carries the
 * theme.
 */
import type { EChartsOption, LineSeriesOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import type { OhlcMode } from "@/lib/ohlc";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import { axisColors, commonDataZoom, commonGrid } from "@/theme/chart-palette";
import type { ForecastCurve, ForecastZones } from "./types";
import { curveColor, formatCurveValue } from "./forecastMeta";

/** The share of the plot height the banded right-axis curves occupy
 *  (the slope family pinned to the lower fifth). */
const SLOPE_BAND_FRAC = 0.2;

/** The axis name of a curve unit (the family config may override). */
export const FORECAST_AXIS_NAME: Record<string, string> = {
  yuan: "余额 (亿)",
  ratio: "Ratio",
  bp: "bp",
  percentile: "Percentile",
  percent: "%",
};

/** The family configuration of the builder (see the header). */
export interface ForecastCurvesChartConfig {
  axisName?: Record<string, string>;
  defaultAxisUnit?: string;
  rightAxis: "absOnly" | "banded";
  zoneEdges?: (
    zones: ForecastZones | null,
  ) => { y: number; label: string }[] | null;
}

/** The value a curve point plots in a read mode: the % read the
 *  own-history trailing percentile (0..1), the absolute read the
 *  curve's own level. */
export function curveReadValue(
  point: { value: number | null; pct_rank: number | null },
  mode: OhlcMode,
): number | null {
  return mode === "percentage" ? point.pct_rank : point.value;
}

/** The percent form of a rank edge ("10%") — the zone-edge labels and
 *  the rank axis labels share it. */
export const rankPctWord = (rank: number): string =>
  `${Math.round(rank * 100)}%`;

/** A YEAR PAGE's dataZoom window, as percents of the shared axis (the
 *  chart's pagination: one page = one year, all its months). */
export interface CurveYearPage {
  startPct: number;
  endPct: number;
}

export function buildForecastCurvesOption(
  curves: readonly ForecastCurve[],
  mode: OhlcMode,
  themeMode: ThemeMode,
  config: ForecastCurvesChartConfig,
  zones: ForecastZones | null = null,
  page: CurveYearPage | null = null,
): EChartsOption {
  const c = axisColors(themeMode);
  const axisName = { ...FORECAST_AXIS_NAME, ...config.axisName };
  const pct = mode === "percentage";
  const dates = (curves.find((cv) => cv.points.length > 0)?.points ?? [])
    .map((p) => p.date);
  // each curve aligned onto the shared axis (null where it has no point)
  const aligned = new Map<string, Array<ForecastCurve["points"][number] | null>>(
    curves.map((cv) => {
      const byDate = new Map(cv.points.map((p) => [p.date, p] as const));
      return [cv.label, dates.map((d) => byDate.get(d) ?? null)];
    }),
  );
  const seriesOf = new Map(curves.map((cv) => [cv.label, cv] as const));
  const left = curves.find((cv) => cv.axis === "left");
  const rightCurves = curves.filter((cv) => cv.axis === "right");
  const hasRight = rightCurves.length > 0;
  const rightUnit = rightCurves[0]?.unit ?? config.defaultAxisUnit ?? "percent";

  // the banded right axis' data extent — the plotted values of the
  // right curves (the own-history rank in the percentage read, the raw
  // level in the absolute one)
  const bandValues = rightCurves.flatMap((cv) =>
    cv.points
      .map((p) => curveReadValue(p, mode))
      .filter((v): v is number => v != null),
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

  // the right axis rides BOTH reads when banded, the absolute read
  // only when absOnly (the % read is one shared rank axis)
  const showRight = hasRight && (config.rightAxis === "banded" || !pct);
  // the side-zone edges of the % read — the family's orientation
  const edges = pct && config.zoneEdges ? config.zoneEdges(zones) : null;
  // a right-axis series never carries the markLine when its axis maps
  // through a different scale (the banded pin)
  const markLeftOnly = config.rightAxis === "banded";

  const isYuanLeft = left?.unit === "yuan";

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
            name: axisName.percentile,
            min: 0,
            max: 1,
            axisLabel: {
              color: c.textColor,
              fontSize: 9,
              formatter: (v: number) => rankPctWord(v),
            },
            splitLine: { lineStyle: { color: c.splitLineColor } },
          },
          // the banded family's rank axis compressed into the lower
          // band: rank 1.0 sits at the band's top edge (max = 1/frac),
          // labels shown only inside the band
          ...(showRight && config.rightAxis === "banded"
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
                      v <= 1 ? rankPctWord(v) : "",
                  },
                  splitLine: { show: false },
                },
              ]
            : []),
        ]
      : [
          {
            type: "value" as const,
            name: axisName[left?.unit ?? config.defaultAxisUnit ?? ""] ?? "",
            scale: true,
            axisLabel: {
              color: c.textColor,
              fontSize: 9,
              // yuan curves stay in raw yuan in the data and format in
              // 亿 on the axis (the house Amt-axis convention)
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
          // the right axis: the banded family's level axis — its own
          // scale pinned into the lower band (labels inside the band
          // only); the absOnly family's percentile axis (0..1)
          ...(showRight
            ? [
                {
                  type: "value" as const,
                  ...(config.rightAxis === "banded"
                    ? { min: rightMin, max: rightMax }
                    : { min: 0, max: 1 }),
                  name: config.rightAxis === "banded"
                    ? axisName[rightUnit] ?? ""
                    : axisName.percentile,
                  axisLabel: {
                    color: c.textColor,
                    fontSize: 9,
                    formatter: config.rightAxis === "banded"
                      ? (v: number) =>
                          v <= bandHi ? formatCurveValue(rightUnit, v) : ""
                      : (v: number) => rankPctWord(v),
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
        yAxisIndex: showRight && cv.axis === "right" ? 1 : 0,
        data: (aligned.get(cv.label) ?? []).map((p) =>
          p == null ? null : curveReadValue(p, mode),
        ),
        showSymbol: false,
        connectNulls: false,
        lineStyle: { width: 1.5, color },
        itemStyle: { color },
      };
      if (edges != null && !(markLeftOnly && cv.axis === "right")) {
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
          data: edges.map((e) => zoneLine(e.y, e.label)),
        };
      }
      return series;
    }),
  });
}
