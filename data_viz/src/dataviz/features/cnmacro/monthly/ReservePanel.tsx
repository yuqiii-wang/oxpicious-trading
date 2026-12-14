/**
 * Reserve panel — 官方储备资产 (the PBoC's official reserve assets, 亿美元):
 * the foreign-exchange reserve (外汇储备) and the total (合计) as the two
 * dominant lines, gold at market value (黄金), and the small components —
 * IMF reserve position, SDR holdings, other reserve assets — which sit near
 * zero beside them: legend-toggle 外汇储备 / 合计 off and the axis rescales
 * to read them, OR pick the series in the classification nav — the panel
 * narrows to that one item on its own axis. The gold WEIGHT (万盎司) is the
 * same holding in ounces on the right axis — dashed, in gold's color: its
 * gap to the market-value line is the gold price.
 */
import { useMemo } from "react";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import { useDateTickGranularity } from "@/shared/charts/useDateTickGranularity";
import { MUTED_PALETTE, PBOC_RESERVE_SERIES, PBOC_RESERVE_TOTAL_SERIES } from "@/theme/chart-palette";
import type { ColoredPbocSeries } from "@/theme/chart-palette";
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
  totalLine,
  usePanelDocs,
} from "./shared";
import type { PbocMonthlyPanelProps } from "./types";

export default function ReservePanel({ data, chartWidth, focusCode }: PbocMonthlyPanelProps) {
  const themeMode = useChartThemeMode();
  // Zoom-aware tick granularity: re-densifies year → quarter → month as the
  // time slider zooms in (see shared/charts/useDateTickGranularity).
  const { granularity, onEvents } = useDateTickGranularity(data.dates, chartWidth);
  // the nav's series pick narrows the panel to that component
  const focused = focusSeries(focusCode, [...PBOC_RESERVE_SERIES, PBOC_RESERVE_TOTAL_SERIES]);
  const option = useMemo(() => {
    let lines: readonly ColoredPbocSeries[];
    if (!focused) lines = PBOC_RESERVE_SERIES;
    else if (isColored(focused)) lines = [onVisibleAxis(focused)];
    else lines = [];
    // the total line: the panel's own, or the focused total itself
    const totals = lines.length > 0 && focused ? [] : [totalLine(focused ?? PBOC_RESERVE_TOTAL_SERIES, data.rows, themeMode)];

    return buildBaseOption(data.dates, themeMode, granularity, {
      grid: focused ? SINGLE_AXIS_GRID : TWIN_AXIS_GRID,
      yAxis: focused
        ? singleAxis(themeMode, focused.axis === 1 ? "万盎司" : "亿美元", { color: focused.color })
        : [
            // 其他储备资产 runs a few 亿 below zero — floor the axis there
            // instead of letting the tick rounding open a −10,000 gutter
            leftAxis(themeMode, "亿美元", { min: ({ min }) => Math.min(0, min) }),
            rightAxis(themeMode, "万盎司", { color: MUTED_PALETTE[1] }),
          ],
      ...legendOverride(focused),
      series: [
        ...lines.map((s) =>
          s.col === "reserve_gold_10k_oz"
            ? lineOf(s, column(data.rows, s.col), { lineStyle: { type: "dashed" } })
            : lineOf(s, column(data.rows, s.col)),
        ),
        ...totals,
      ],
    });
  }, [data, themeMode, granularity, focused]);
  const aiAskSpec = usePanelDocs("ui.pboc.reserve");

  return (
    <BaseChart
      title="PBoC — Official reserve assets (官方储备资产)"
      subtitle={focused ? focusNote(focused) : "Month-end (亿美元) · gold weight in 万盎司 on the right (dashed) · the small components read once 外汇储备 / 合计 are toggled off in the legend"}
      height={320}
      option={option}
      group={CNMACRO_MONTHLY_CHART_GROUP}
      aiAsk={aiAskSpec}
      onEvents={onEvents}
    />
  );
}
