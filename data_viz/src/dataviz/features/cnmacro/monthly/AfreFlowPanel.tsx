/**
 * AFRE flow panel — 社会融资规模增量 (Aggregate Financing to the Real
 * Economy, the monthly increment): the PBoC's ten published items stacked
 * (人民币贷款 · 外币贷款 · 委托贷款 · 信托贷款 · 未贴现银行承兑汇票 · 企业债券 ·
 * 政府债券 · 股票融资 · 资产支持证券 · 贷款核销, 亿元) under the official
 * total line. The table heads its items 其中 ("of which") — a PARTIAL
 * breakdown — so the gap between the stack top and the total line is the
 * financing the table does not itemize. The nav's series pick narrows the
 * panel to that one item (or the total line).
 */
import { useMemo } from "react";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import { useDateTickGranularity } from "@/shared/charts/useDateTickGranularity";
import { AFRE_FLOW_SERIES, AFRE_FLOW_TOTAL } from "@/theme/chart-palette";
import { buildBaseOption } from "@/dataviz/features/debt/base-option";
import { CNMACRO_MONTHLY_CHART_GROUP } from "../constants";
import {
  HIDDEN_AXIS,
  SINGLE_AXIS_GRID,
  focusNote,
  focusSeries,
  isColored,
  leftAxis,
  legendOverride,
  stackBars,
  totalLine,
  usePanelDocs,
} from "./shared";
import type { PbocMonthlyPanelProps } from "./types";

export default function AfreFlowPanel({ data, chartWidth, focusCode }: PbocMonthlyPanelProps) {
  const themeMode = useChartThemeMode();
  // Zoom-aware tick granularity: re-densifies year → quarter → month as the
  // time slider zooms in (see shared/charts/useDateTickGranularity).
  const { granularity, onEvents } = useDateTickGranularity(data.dates, chartWidth);
  // the nav's series pick narrows the panel to that item / the total
  const focused = focusSeries(focusCode, [...AFRE_FLOW_SERIES, AFRE_FLOW_TOTAL]);
  const option = useMemo(
    () =>
      buildBaseOption(data.dates, themeMode, granularity, {
        grid: SINGLE_AXIS_GRID,
        yAxis: [
          leftAxis(themeMode, "亿元", { fromZero: true, color: isColored(focused) ? focused.color : undefined }),
          HIDDEN_AXIS,
        ],
        ...legendOverride(focused),
        series: focused
          ? [
              isColored(focused)
                ? stackBars([focused], data.rows, "afreFlow")[0]
                : totalLine(focused, data.rows, themeMode),
            ]
          : [
              ...stackBars(AFRE_FLOW_SERIES, data.rows, "afreFlow"),
              totalLine(AFRE_FLOW_TOTAL, data.rows, themeMode),
            ],
      }),
    [data, themeMode, granularity, focused],
  );
  const aiAskSpec = usePanelDocs("ui.pboc.afre-flow");

  return (
    <BaseChart
      title="PBoC — 社会融资规模增量 (AFRE monthly flow)"
      subtitle={focused ? focusNote(focused) : "Ten published items stacked (亿元) · total line = the official increment — the items are 其中 (of which), so the gap to the stack top is financing the table does not itemize"}
      height={320}
      option={option}
      group={CNMACRO_MONTHLY_CHART_GROUP}
      aiAsk={aiAskSpec}
      onEvents={onEvents}
    />
  );
}
