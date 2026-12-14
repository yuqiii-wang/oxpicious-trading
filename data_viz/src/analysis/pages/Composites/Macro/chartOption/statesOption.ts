/**
 * State dependence option (外盘传导的状态依赖) — when the overnight S&P 500
 * move passes through one index: the corr of the move with the index's
 * OPEN gap and with its close-to-close return inside each CN-side state
 * known at the open (trend, 20-session run, turnover, volatility). One row
 * per state, the dimensions separated by a blank row and named on an outer
 * axis; ECharts draws the first category at the BOTTOM — the rows are
 * reversed so the first state reads at the top. Every value is the stored
 * one — nothing is derived here.
 */
import type { BarSeriesOption, EChartsOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import type { MacroStateRow } from "@shared/types";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import {
  MUTED_PALETTE,
  PALETTE_HI,
  axisColors,
  commonGrid,
} from "@/theme/chart-palette";
import { STATE_DIMENSIONS, fmtCorr, fmtSigned } from "../constants";

export const STATE_OPEN_SERIES = "Corr with the open gap";
export const STATE_CLOSE_SERIES = "Corr with the close";

export function buildStatesOption(
  rows: MacroStateRow[],
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  // top-down: the state labels, the dimension names on their centre row,
  // and the two correlations; a blank row between the dimensions
  const stateLabels: string[] = [];
  const dimLabels: string[] = [];
  const openVals: (number | null)[] = [];
  const closeVals: (number | null)[] = [];
  const found: (MacroStateRow | undefined)[] = [];
  for (const dim of STATE_DIMENSIONS) {
    const first = stateLabels.length;
    for (const st of dim.states) {
      const r = rows.find((x) => x.dimension === dim.id && x.state === st.key);
      stateLabels.push(r ? `${st.label} · n ${r.n}` : st.label);
      openVals.push(r ? r.gap_corr : null);
      closeVals.push(r ? r.close_corr : null);
      found.push(r);
    }
    const centre = first + Math.floor((dim.states.length - 1) / 2);
    for (let i = first; i < stateLabels.length; i += 1) dimLabels.push("");
    dimLabels[centre] = dim.label;
    stateLabels.push("");
    dimLabels.push("");
    openVals.push(null);
    closeVals.push(null);
    found.push(undefined);
  }
  stateLabels.pop();
  dimLabels.pop();
  openVals.pop();
  closeVals.pop();
  found.pop();
  // ECharts puts category 0 at the BOTTOM: reverse to read top-down
  stateLabels.reverse();
  dimLabels.reverse();
  openVals.reverse();
  closeVals.reverse();
  found.reverse();

  const bar = (name: string, color: string, data: (number | null)[]): BarSeriesOption => ({
    type: "bar",
    name,
    data,
    barMaxWidth: 9,
    itemStyle: { color, opacity: 0.85 },
    emphasis: { focus: "series" },
    tooltip: { valueFormatter: (v: unknown) => fmtCorr(v) },
  });
  return baseChartOption(mode, {
    grid: commonGrid({ bottom: 24, right: 24, left: 172 }),
    tooltip: commonTooltip(mode, {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      formatter: (params: unknown) => {
        const list = Array.isArray(params) ? params : [params];
        const head = list[0] as { dataIndex?: number } | undefined;
        const r = head?.dataIndex == null ? undefined : found[head.dataIndex];
        if (r == null) return "";
        const dim = STATE_DIMENSIONS.find((d) => d.id === r.dimension);
        return [
          `<b>${dim?.label ?? r.dimension} · ${r.state} · ${r.n} nights</b>`,
          `${STATE_OPEN_SERIES}: ${fmtCorr(r.gap_corr)} (slope ${fmtSigned(r.gap_beta, 3)})`,
          `${STATE_CLOSE_SERIES}: ${fmtCorr(r.close_corr)} (slope ${fmtSigned(r.close_beta, 3)})`,
        ].join("<br/>");
      },
    }),
    legend: { data: [STATE_OPEN_SERIES, STATE_CLOSE_SERIES], right: 64 },
    xAxis: {
      type: "value",
      scale: true,
      axisLabel: { color: c.textColor, fontSize: 9 },
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    yAxis: [
      {
        type: "category",
        data: stateLabels,
        axisLine: { lineStyle: { color: c.axisLineColor } },
        axisLabel: { color: c.textColor, fontSize: 9 },
      },
      {
        // the dimension names, on the axis outside the state labels
        type: "category",
        data: dimLabels,
        position: "left",
        offset: 104,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: c.textColor, fontSize: 9, fontWeight: 700 },
      },
    ],
    series: [
      {
        ...bar(STATE_OPEN_SERIES, PALETTE_HI, openVals),
        markLine: {
          silent: true,
          symbol: "none",
          lineStyle: { color: c.axisLineColor, type: "solid", width: 1 },
          label: { show: false },
          data: [{ xAxis: 0 }],
        },
      },
      bar(STATE_CLOSE_SERIES, MUTED_PALETTE[1], closeVals),
    ],
  });
}
