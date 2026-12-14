/**
 * AFRE stock panel — 社会融资规模存量 (the outstanding stock of social
 * financing, 万亿元): the same ten items as a stacked stock (the structure
 * of the outstanding stock — e.g. government bonds' rising share as
 * corporate borrowing slows) under the official total line, with the
 * published year-on-year growth of the total on the right axis. The items
 * are 其中 (of which): the stack tops out just under the total. The nav's
 * series pick narrows the panel to the total or its growth.
 */
import { useMemo } from "react";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import { useDateTickGranularity } from "@/shared/charts/useDateTickGranularity";
import {
  AFRE_STOCK_GROWTH_SERIES,
  AFRE_STOCK_SERIES,
  AFRE_STOCK_TOTAL,
  MA5_COLOR,
} from "@/theme/chart-palette";
import { fmtPct } from "@/lib/series";
import { buildBaseOption } from "@/dataviz/features/debt/base-option";
import { CNMACRO_MONTHLY_CHART_GROUP } from "../constants";
import {
  SINGLE_AXIS_GRID,
  TWIN_AXIS_GRID,
  column,
  focusNote,
  focusSeries,
  isColored,
  leftAxis,
  legendOverride,
  lineOf,
  onVisibleAxis,
  rightAxis,
  singleAxis,
  stackBars,
  totalLine,
  usePanelDocs,
} from "./shared";
import type { PbocMonthlyPanelProps } from "./types";

export default function AfreStockPanel({ data, chartWidth, focusCode }: PbocMonthlyPanelProps) {
  const themeMode = useChartThemeMode();
  // Zoom-aware tick granularity: re-densifies year → quarter → month as the
  // time slider zooms in (see shared/charts/useDateTickGranularity).
  const { granularity, onEvents } = useDateTickGranularity(data.dates, chartWidth);
  // the nav's series pick narrows the panel to the total / its growth
  const focused = focusSeries(focusCode, [...AFRE_STOCK_SERIES, AFRE_STOCK_TOTAL, ...AFRE_STOCK_GROWTH_SERIES]);
  const isGrowth = focused?.col === AFRE_STOCK_GROWTH_SERIES[0].col;
  const option = useMemo(
    () =>
      buildBaseOption(data.dates, themeMode, granularity, {
        grid: focused ? SINGLE_AXIS_GRID : TWIN_AXIS_GRID,
        yAxis: focused
          ? singleAxis(themeMode, isGrowth ? "% YoY" : "万亿元", {
              color: focused.color,
              fmt: isGrowth ? (v) => fmtPct(v) : undefined,
              fromZero: !isGrowth && isColored(focused),
            })
          : [
              leftAxis(themeMode, "万亿元", { fromZero: true }),
              rightAxis(themeMode, "% YoY", { color: MA5_COLOR, fmt: (v) => fmtPct(v) }),
            ],
        ...legendOverride(focused),
        series: focused
          ? [
              isColored(focused)
                ? lineOf(onVisibleAxis(focused), column(data.rows, focused.col), isGrowth ? { lineStyle: { width: 1.8, type: "dashed" } } : {})
                : totalLine(focused, data.rows, themeMode),
            ]
          : [
              ...stackBars(AFRE_STOCK_SERIES, data.rows, "afreStock"),
              totalLine(AFRE_STOCK_TOTAL, data.rows, themeMode),
              ...AFRE_STOCK_GROWTH_SERIES.map((s) =>
                lineOf(s, column(data.rows, s.col), { lineStyle: { width: 1.8, type: "dashed" } }),
              ),
            ],
      }),
    [data, themeMode, granularity, focused, isGrowth],
  );
  const aiAskSpec = usePanelDocs("ui.pboc.afre-stock");

  return (
    <BaseChart
      title="PBoC — 社会融资规模存量 (AFRE outstanding stock)"
      subtitle={focused ? focusNote(focused) : "Ten items stacked + the official total (万亿元, left) · year-on-year growth of the stock (dashed, right)"}
      height={320}
      option={option}
      group={CNMACRO_MONTHLY_CHART_GROUP}
      aiAsk={aiAskSpec}
      onEvents={onEvents}
    />
  );
}
