/**
 * Treasury-curve PCA options — three views of the same level / slope /
 * curvature factorization (analysis.debt_curve_pca + _loadings):
 *
 *   buildCurvePcaScoresOption   the cumulative factor scores in bp since
 *                               the curve's first date (one line each)
 *   buildCurvePcaSharesOption   the stacked explained-variance shares (%)
 *                               of the daily yield-change variance
 *   buildCurvePcaLoadingsOption the day's loadings per tenor (grouped
 *                               bars — the factor SHAPES; no time axis)
 *
 * The two series charts ride the page's shared date axis; neither keeps
 * a dataZoom slider (the page's first chart owns it).
 */
import type { BarSeriesOption, EChartsOption, LineSeriesOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import {
  CURVE_PCA_FACTOR_COLORS,
  axisColors,
  commonDataZoom,
  commonGrid,
} from "@/theme/chart-palette";
import type { DebtCurvePcaLoadingsRow, DebtCurvePcaRow } from "@shared/types";
import { fmtNum2, toBp } from "../constants";

/** Series names — must match the ui.debt.curve-pca docs seed. */
export const CURVE_PCA_SCORE_SERIES = ["Level", "Slope", "Curvature"] as const;
export const CURVE_PCA_SHARE_SERIES = [
  "Level share", "Slope share", "Curvature share",
] as const;
export const CURVE_PCA_LOADING_SERIES = [
  "Level loading", "Slope loading", "Curvature loading",
] as const;

const FACTOR_KEYS = ["level", "slope", "curvature"] as const;

function pcaLine(
  name: string,
  data: (number | null)[],
  color: string,
  extra: Partial<LineSeriesOption> = {},
): LineSeriesOption {
  return {
    type: "line",
    name,
    data,
    showSymbol: false,
    connectNulls: true,
    sampling: "lttb",
    triggerLineEvent: false,
    lineStyle: { width: 1.8, color },
    itemStyle: { color },
    ...extra,
  };
}

export function buildCurvePcaScoresOption(
  axisDates: string[],
  rows: DebtCurvePcaRow[],
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const byDate = new Map<string, DebtCurvePcaRow>();
  for (const r of rows) byDate.set(r.date, r);
  const col = (key: (typeof FACTOR_KEYS)[number]): (number | null)[] =>
    axisDates.map((d) => toBp(byDate.get(d)?.[key] ?? null));

  return baseChartOption(mode, {
    dataZoom: commonDataZoom(),
    grid: commonGrid({ bottom: 24 }),
    tooltip: commonTooltip(mode, { valueFormatter: fmtNum2 }),
    legend: { data: [...CURVE_PCA_SCORE_SERIES] },
    xAxis: {
      type: "category",
      data: axisDates,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9 },
    },
    yAxis: {
      type: "value",
      name: "score (bp)",
      nameTextStyle: { color: c.textColor, fontSize: 9 },
      scale: true,
      axisLabel: { color: c.textColor, fontSize: 9 },
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    series: FACTOR_KEYS.map((key, i) =>
      pcaLine(
        CURVE_PCA_SCORE_SERIES[i],
        col(key),
        CURVE_PCA_FACTOR_COLORS[key],
      )),
  });
}

export function buildCurvePcaSharesOption(
  axisDates: string[],
  rows: DebtCurvePcaRow[],
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const byDate = new Map<string, DebtCurvePcaRow>();
  for (const r of rows) byDate.set(r.date, r);
  const shareKeys = [
    "var_share_level",
    "var_share_slope",
    "var_share_curvature",
  ] as const;
  const col = (key: (typeof shareKeys)[number]): (number | null)[] =>
    axisDates.map((d) => byDate.get(d)?.[key] ?? null);

  return baseChartOption(mode, {
    dataZoom: commonDataZoom(),
    grid: commonGrid({ bottom: 24 }),
    tooltip: commonTooltip(mode, {
      valueFormatter: (v) => (v == null ? "—" : `${Number(v).toFixed(2)}%`),
    }),
    legend: { data: [...CURVE_PCA_SHARE_SERIES] },
    xAxis: {
      type: "category",
      data: axisDates,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9 },
    },
    yAxis: {
      type: "value",
      name: "share (%)",
      nameTextStyle: { color: c.textColor, fontSize: 9 },
      min: 0,
      max: 100,
      axisLabel: { color: c.textColor, fontSize: 9 },
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    series: shareKeys.map((key, i) => ({
      type: "line" as const,
      name: CURVE_PCA_SHARE_SERIES[i],
      data: col(key),
      showSymbol: false,
      connectNulls: true,
      sampling: "lttb" as const,
      triggerLineEvent: false,
      stack: "share",
      lineStyle: { width: 1, color: CURVE_PCA_FACTOR_COLORS[FACTOR_KEYS[i]] },
      itemStyle: { color: CURVE_PCA_FACTOR_COLORS[FACTOR_KEYS[i]], opacity: 0.32 },
      areaStyle: { color: CURVE_PCA_FACTOR_COLORS[FACTOR_KEYS[i]], opacity: 0.32 },
      emphasis: { focus: "series" as const },
    })),
  });
}

export function buildCurvePcaLoadingsOption(
  rows: DebtCurvePcaLoadingsRow[],
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const loadingKeys = ["level_load", "slope_load", "curvature_load"] as const;
  // The zero line rides the first series only (one axis baseline).
  const bar = (
    name: string,
    data: (number | null)[],
    color: string,
    zeroLine = false,
  ): BarSeriesOption => ({
    type: "bar",
    name,
    data,
    itemStyle: { color },
    emphasis: { focus: "series" },
    ...(zeroLine
      ? {
          markLine: {
            silent: true,
            symbol: "none",
            lineStyle: { color: c.axisLineColor, type: "solid", width: 1 },
            label: { show: false },
            data: [{ yAxis: 0 }],
          },
        }
      : {}),
  });

  return baseChartOption(mode, {
    grid: commonGrid({ bottom: 32 }),
    tooltip: commonTooltip(mode, {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      valueFormatter: fmtNum2,
    }),
    legend: { data: [...CURVE_PCA_LOADING_SERIES] },
    xAxis: {
      type: "category",
      data: rows.map((r) => r.tenor.toUpperCase()),
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9 },
    },
    yAxis: {
      type: "value",
      name: "loading",
      nameTextStyle: { color: c.textColor, fontSize: 9 },
      axisLabel: { color: c.textColor, fontSize: 9 },
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    series: loadingKeys.map((key, i) =>
      bar(
        CURVE_PCA_LOADING_SERIES[i],
        rows.map((r) => r[key]),
        CURVE_PCA_FACTOR_COLORS[FACTOR_KEYS[i]],
        i === 0,
      )),
  });
}
