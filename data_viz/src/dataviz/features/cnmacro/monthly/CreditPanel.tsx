/**
 * Credit panel — the claims side of the 存款性公司概览 (亿元): what the
 * depository corporations hold, stacked — claims on government (对政府债权
 * (净)), on non-financial sectors (对非金融部门债权) and on the other
 * financial sectors (对其他金融部门债权); their sum IS 国内信贷 (the total
 * line) — beside 国外净资产 (net foreign assets, the external side of the
 * balance sheet, right axis). The nav's series pick narrows the panel to
 * that one claim, the total or the net foreign assets.
 */
import { useMemo } from "react";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import { useDateTickGranularity } from "@/shared/charts/useDateTickGranularity";
import { MA5_COLOR, PBOC_CREDIT_SERIES, PBOC_DOMESTIC_CREDIT_SERIES, PBOC_NFA_SERIES } from "@/theme/chart-palette";
import { buildBaseOption } from "@/dataviz/features/debt/base-option";
import { CNMACRO_MONTHLY_CHART_GROUP } from "../constants";
import {
  WIDE_TICK_GRID,
  WIDE_TICK_SINGLE_GRID,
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

export default function CreditPanel({ data, chartWidth, focusCode }: PbocMonthlyPanelProps) {
  const themeMode = useChartThemeMode();
  // Zoom-aware tick granularity: re-densifies year → quarter → month as the
  // time slider zooms in (see shared/charts/useDateTickGranularity).
  const { granularity, onEvents } = useDateTickGranularity(data.dates, chartWidth);
  // the nav's series pick narrows the panel to that claim / total / NFA
  const focused = focusSeries(focusCode, [...PBOC_CREDIT_SERIES, PBOC_DOMESTIC_CREDIT_SERIES, PBOC_NFA_SERIES]);
  const isNfa = focused?.col === PBOC_NFA_SERIES.col;
  const option = useMemo(
    () =>
      buildBaseOption(data.dates, themeMode, granularity, {
        grid: focused ? WIDE_TICK_SINGLE_GRID : WIDE_TICK_GRID,
        yAxis: focused
          ? singleAxis(themeMode, isNfa ? "Net foreign assets (亿元)" : "亿元", {
              color: focused.color,
              fromZero: !isNfa && isColored(focused),
            })
          : [
              leftAxis(themeMode, "亿元", { fromZero: true, wideTick: true }),
              rightAxis(themeMode, "Net foreign assets (亿元)", { color: MA5_COLOR }),
            ],
        ...legendOverride(focused),
        series: focused
          ? [
              isNfa && isColored(focused)
                ? lineOf(onVisibleAxis(focused), column(data.rows, focused.col), {
                    lineStyle: { width: 1.8, type: "dashed" },
                  })
                : isColored(focused)
                  ? stackBars([focused], data.rows, "credit")[0]
                  : totalLine(focused, data.rows, themeMode),
            ]
          : [
              ...stackBars(PBOC_CREDIT_SERIES, data.rows, "credit"),
              totalLine(PBOC_DOMESTIC_CREDIT_SERIES, data.rows, themeMode),
              lineOf(PBOC_NFA_SERIES, column(data.rows, PBOC_NFA_SERIES.col), {
                lineStyle: { width: 1.8, type: "dashed" },
              }),
            ],
      }),
    [data, themeMode, granularity, focused, isNfa],
  );
  const aiAskSpec = usePanelDocs("ui.pboc.credit");

  return (
    <BaseChart
      title="PBoC — Credit (存款性公司概览: claims on government · non-financial · other financial sectors)"
      subtitle={focused ? focusNote(focused) : "Month-end balances (亿元) · the three claims stacked sum to domestic credit (total line) · net foreign assets on the right (dashed)"}
      height={320}
      option={option}
      group={CNMACRO_MONTHLY_CHART_GROUP}
      aiAsk={aiAskSpec}
      onEvents={onEvents}
    />
  );
}
