/**
 * Carry & roll-down option (analysis.debt_carry) — one reading of the
 * CGB tenor panel over the shared date axis, in bp per year:
 *
 *   carry          each tenor's yield − the DR007 fixing (FDR007)
 *   rolldown       the one-year ageing gain on the day's curve
 *   excess_return  carry + roll-down — the ride-the-curve payoff
 *
 * one line per tenor on the ordinal tenor ramp, with the funding rate
 * itself on the right-hand axis for context. No dataZoom slider of its
 * own (the page's first chart owns it). 1Y has no roll-down (a one-year
 * bond has no 0Y curve point to roll to), so it leaves the roll-down
 * reading.
 */
import type { EChartsOption, LineSeriesOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import {
  CARRY_TENOR_SERIES,
  MA120_COLOR,
  axisColors,
  commonDataZoom,
  commonGrid,
} from "@/theme/chart-palette";
import type { DebtCarryRow } from "@shared/types";
import { carryColumn, fmtNum2, toBp, type CarryMetric } from "../constants";

/** The funding-rate context line's name — must match the ui.debt.carry docs seed. */
export const FUNDING_SERIES_NAME = "FDR007 (funding)";

export function buildCarryOption(
  axisDates: string[],
  rows: DebtCarryRow[],
  metric: CarryMetric,
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const byDate = new Map<string, DebtCarryRow>();
  for (const r of rows) byDate.set(r.date, r);
  // 1Y has no roll-down column — it leaves that reading.
  const tenors = CARRY_TENOR_SERIES.filter(
    (t) => !(metric === "rolldown" && t.tenor === "1y"),
  );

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
    // Ten legend entries — keep the tail clear of the right-hand axis name.
    legend: { data: [...tenors.map((t) => t.label), FUNDING_SERIES_NAME], right: 112 },
    xAxis: {
      type: "category",
      data: axisDates,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9 },
    },
    yAxis: [
      {
        type: "value",
        name: "bp / yr",
        nameTextStyle: { color: c.textColor, fontSize: 9 },
        scale: true,
        axisLabel: { color: c.textColor, fontSize: 9 },
        splitLine: { lineStyle: { color: c.splitLineColor } },
      },
      {
        type: "value",
        name: "funding (%)",
        nameTextStyle: { color: c.textColor, fontSize: 9 },
        scale: true,
        axisLabel: { color: c.textColor, fontSize: 9 },
        splitLine: { show: false },
      },
    ],
    series: [
      ...tenors.map((t) =>
        line(t.label, axisDates.map((d) => toBp(byDate.get(d)?.[carryColumn(metric, t.tenor)] ?? null)), {
          lineStyle: { width: t.tenor === "10y" ? 2 : 1.2, color: t.color },
          itemStyle: { color: t.color },
          emphasis: { focus: "series" },
        })),
      line(FUNDING_SERIES_NAME, axisDates.map((d) => byDate.get(d)?.funding_rate ?? null), {
        yAxisIndex: 1,
        lineStyle: { width: 1.2, type: "dashed", color: MA120_COLOR },
        itemStyle: { color: MA120_COLOR },
      }),
    ],
  });
}
