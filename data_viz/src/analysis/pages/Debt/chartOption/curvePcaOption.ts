/**
 * Treasury-curve PCA options — two views of the level / slope /
 * curvature factorization (analysis.debt_curve_pca):
 *
 *   buildCurvePcaScoresOption   the cumulative factor scores in bp since
 *                               the curve's first date (one line each)
 *   buildCurvePcaSharesOption   the slope factor's explained-variance
 *                               share + the three factors' combined
 *                               (top-3) share (%) — the evidenced slice
 *                               (the near-constant level / curvature
 *                               shares were removed 2026-12-06, so the
 *                               shares no longer stack to 100: plain
 *                               lines)
 *
 * The two series charts ride the page's shared date axis; neither keeps
 * a dataZoom slider (the page's first chart owns it).
 */
import type { EChartsOption, LineSeriesOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import {
  CURVE_PCA_FACTOR_COLORS,
  MUTED_PALETTE,
  axisColors,
  commonDataZoom,
  commonGrid,
} from "@/theme/chart-palette";
import type { DebtCurvePcaRow } from "@shared/types";
import { fmtNum2, toBp } from "../constants";

/** Series names — must match the ui.debt.curve-pca docs seed. */
export const CURVE_PCA_SCORE_SERIES = ["Level", "Slope", "Curvature"] as const;
export const CURVE_PCA_SHARE_SERIES = ["Slope share", "Top-3 share"] as const;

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
  const shareKeys = ["var_share_slope", "var_share_top3"] as const;
  const shareColors: Record<(typeof shareKeys)[number], string> = {
    var_share_slope: CURVE_PCA_FACTOR_COLORS.slope,
    var_share_top3: MUTED_PALETTE[4],
  };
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
    series: shareKeys.map((key, i) =>
      pcaLine(CURVE_PCA_SHARE_SERIES[i], col(key), shareColors[key], {
        lineStyle: { width: i === 0 ? 1.8 : 1.2, color: shareColors[key] },
      })),
  });
}
