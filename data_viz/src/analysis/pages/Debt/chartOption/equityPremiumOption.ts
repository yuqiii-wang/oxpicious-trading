/**
 * Equity-bond premium option (股债性价比) — one index's earnings-yield-minus-
 * 10Y-CGB-yield premium over the shared date axis, inside its rolling
 * 3-year channel (mean, ±1σ, ±2σ), with the two legs of the premium —
 * the index earnings yield and the 10Y CGB yield — on the right-hand
 * axis so a premium move reads as equity- or rates-driven.
 *
 * This is the page's FIRST chart — the only one that keeps the
 * commonDataZoom time slider; the sibling charts strip it and follow
 * this one through the page's zoom broadcast.
 */
import type { EChartsOption, LineSeriesOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import {
  ATM_GRAY,
  MA120_COLOR,
  MUTED_PALETTE,
  PALETTE_HI,
  axisColors,
  commonDataZoom,
  commonGrid,
} from "@/theme/chart-palette";
import type { DebtEquityPremiumRow } from "@shared/types";
import { fmtNum2 } from "../constants";

export const ERP_COLOR = PALETTE_HI;

/** Series names — must match the ui.debt.equity-premium docs seed. */
export const EQUITY_PREMIUM_SERIES = [
  "+2σ", "−2σ", "+1σ", "−1σ", "3Y mean",
  "ERP (E/P − 10Y)", "Earnings yield", "10Y CGB yield",
] as const;

export function buildEquityPremiumOption(
  axisDates: string[],
  rows: DebtEquityPremiumRow[],
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const byDate = new Map<string, DebtEquityPremiumRow>();
  for (const r of rows) byDate.set(r.date, r);
  const col = (
    f: (r: DebtEquityPremiumRow) => number | null,
  ): (number | null)[] =>
    axisDates.map((d) => {
      const r = byDate.get(d);
      return r == null ? null : f(r);
    });
  const band = (k: number): (number | null)[] =>
    col((r) =>
      r.erp_mean_756 == null || r.erp_std_756 == null
        ? null
        : r.erp_mean_756 + k * r.erp_std_756,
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
  const channelLine = (width: number, opacity: number): LineSeriesOption["lineStyle"] => ({
    width,
    type: "dashed",
    color: ATM_GRAY,
    opacity,
  });

  return baseChartOption(mode, {
    grid: commonGrid({ bottom: 50 }),
    dataZoom: commonDataZoom(),
    tooltip: commonTooltip(mode, { valueFormatter: fmtNum2 }),
    legend: { data: [...EQUITY_PREMIUM_SERIES], right: 76 },
    xAxis: {
      type: "category",
      data: axisDates,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9 },
    },
    yAxis: [
      {
        type: "value",
        name: "ERP (pp)",
        nameTextStyle: { color: c.textColor, fontSize: 9 },
        scale: true,
        axisLabel: { color: c.textColor, fontSize: 9 },
        splitLine: { lineStyle: { color: c.splitLineColor } },
      },
      {
        type: "value",
        name: "yield (%)",
        nameTextStyle: { color: c.textColor, fontSize: 9 },
        scale: true,
        axisLabel: { color: c.textColor, fontSize: 9 },
        splitLine: { show: false },
      },
    ],
    series: [
      line("+2σ", band(2), { lineStyle: channelLine(1, 0.45) }),
      line("−2σ", band(-2), { lineStyle: channelLine(1, 0.45) }),
      line("+1σ", band(1), { lineStyle: channelLine(1.2, 0.8) }),
      line("−1σ", band(-1), { lineStyle: channelLine(1.2, 0.8) }),
      line("3Y mean", col((r) => r.erp_mean_756), {
        lineStyle: { width: 1.2, color: MA120_COLOR },
      }),
      line("ERP (E/P − 10Y)", col((r) => r.erp), {
        lineStyle: { width: 2, color: ERP_COLOR },
        itemStyle: { color: ERP_COLOR },
        emphasis: { focus: "series" },
      }),
      line("Earnings yield", col((r) => r.earnings_yield), {
        yAxisIndex: 1,
        lineStyle: { width: 1.2, type: "dashed", color: MUTED_PALETTE[0] },
        itemStyle: { color: MUTED_PALETTE[0] },
      }),
      line("10Y CGB yield", col((r) => r.cb_10y), {
        yAxisIndex: 1,
        lineStyle: { width: 1.2, type: "dashed", color: MUTED_PALETTE[4] },
        itemStyle: { color: MUTED_PALETTE[4] },
      }),
    ],
  });
}
