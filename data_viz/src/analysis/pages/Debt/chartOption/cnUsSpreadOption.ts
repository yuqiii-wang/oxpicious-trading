/**
 * CN-US treasury spread option (中美利差, analysis.debt_cn_us_spread) —
 * the four matched tenors' CGB−UST spreads in bp (10Y, the headline,
 * thicker) over the shared date axis, with the two 10Y yield legs (CGB
 * vs UST, %) on the right axis so a spread move reads as which side
 * drove it. Negative = the CGB yields less than the UST (the standing
 * state since 2022). The page's only time chart — it keeps the
 * commonDataZoom slider.
 */
import type { EChartsOption, LineSeriesOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import {
  CNUS_CGB_COLOR,
  CNUS_SPREAD_SERIES,
  CNUS_UST_COLOR,
  axisColors,
  commonDataZoom,
  commonGrid,
} from "@/theme/chart-palette";
import type { DebtCnUsSpreadRow } from "@shared/types";
import { fmtNum2, toBp } from "../constants";

/** Series names — must match the ui.debt.cn-us-spread docs seed. */
export const CNUS_SERIES_NAMES = [
  "2Y", "5Y", "10Y", "30Y", "CGB 10Y", "UST 10Y",
] as const;

export function buildCnUsSpreadOption(
  axisDates: string[],
  rows: DebtCnUsSpreadRow[],
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const byDate = new Map<string, DebtCnUsSpreadRow>();
  for (const r of rows) byDate.set(r.date, r);
  const spread = (col: string): (number | null)[] =>
    axisDates.map((d) => toBp(byDate.get(d)?.[col as keyof DebtCnUsSpreadRow] as number | null ?? null));
  const yieldLeg = (col: string): (number | null)[] =>
    axisDates.map((d) => (byDate.get(d)?.[col as keyof DebtCnUsSpreadRow] as number | null) ?? null);

  const line = (
    name: string,
    data: (number | null)[],
    extra: Partial<LineSeriesOption> = {},
  ): LineSeriesOption => ({
    type: "line",
    name,
    data,
    showSymbol: false,
    connectNulls: true,
    sampling: "lttb",
    triggerLineEvent: false,
    ...extra,
  });

  return baseChartOption(mode, {
    dataZoom: commonDataZoom(),
    grid: commonGrid({ bottom: 24, right: 64 }),
    tooltip: commonTooltip(mode, { valueFormatter: fmtNum2 }),
    legend: { data: [...CNUS_SERIES_NAMES], right: 96 },
    xAxis: {
      type: "category",
      data: axisDates,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9 },
    },
    yAxis: [
      {
        type: "value",
        name: "spread (bp)",
        nameTextStyle: { color: c.textColor, fontSize: 9 },
        scale: true,
        axisLabel: { color: c.textColor, fontSize: 9 },
        splitLine: { lineStyle: { color: c.splitLineColor } },
      },
      {
        type: "value",
        name: "10Y yield (%)",
        nameTextStyle: { color: c.textColor, fontSize: 9 },
        scale: true,
        axisLabel: { color: c.textColor, fontSize: 9 },
        splitLine: { show: false },
      },
    ],
    series: [
      ...CNUS_SPREAD_SERIES.map((s) =>
        line(s.label, spread(s.col), {
          lineStyle: { width: s.label === "10Y" ? 2.2 : 1.2, color: s.color },
          itemStyle: { color: s.color },
          emphasis: { focus: "series" },
        })),
      line("CGB 10Y", yieldLeg("cb_10y"), {
        yAxisIndex: 1,
        lineStyle: { width: 1.2, type: "dashed", color: CNUS_CGB_COLOR },
        itemStyle: { color: CNUS_CGB_COLOR },
      }),
      line("UST 10Y", yieldLeg("us_10y"), {
        yAxisIndex: 1,
        lineStyle: { width: 1.2, type: "dashed", color: CNUS_UST_COLOR },
        itemStyle: { color: CNUS_UST_COLOR },
      }),
    ],
  });
}
