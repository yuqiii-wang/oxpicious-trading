/**
 * Overseas panel — 境外机构和个人持有境内人民币金融资产 (the RMB financial
 * assets held by overseas institutions and individuals, 亿元): the four
 * published holdings stacked — bonds (债券) · equities (股票) · loans (贷款)
 * · deposits (存款) — under their total (the build's exact sum, the line on
 * top). Published one month behind the other tables. The nav's series pick
 * narrows the panel to that one holding (or the total).
 */
import { useMemo } from "react";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import { useDateTickGranularity } from "@/shared/charts/useDateTickGranularity";
import { PBOC_OVERSEAS_SERIES, PBOC_OVERSEAS_TOTAL_SERIES } from "@/theme/chart-palette";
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

export default function OverseasPanel({ data, chartWidth, focusCode }: PbocMonthlyPanelProps) {
  const themeMode = useChartThemeMode();
  // Zoom-aware tick granularity: re-densifies year → quarter → month as the
  // time slider zooms in (see shared/charts/useDateTickGranularity).
  const { granularity, onEvents } = useDateTickGranularity(data.dates, chartWidth);
  // the nav's series pick narrows the panel to that holding / the total
  const focused = focusSeries(focusCode, [...PBOC_OVERSEAS_SERIES, PBOC_OVERSEAS_TOTAL_SERIES]);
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
                ? stackBars([focused], data.rows, "overseas")[0]
                : totalLine(focused, data.rows, themeMode),
            ]
          : [
              ...stackBars(PBOC_OVERSEAS_SERIES, data.rows, "overseas"),
              totalLine(PBOC_OVERSEAS_TOTAL_SERIES, data.rows, themeMode),
            ],
      }),
    [data, themeMode, granularity, focused],
  );
  const aiAskSpec = usePanelDocs("ui.pboc.overseas");

  return (
    <BaseChart
      title="PBoC — Overseas holdings of onshore RMB assets (境外机构和个人持有境内人民币金融资产)"
      subtitle={focused ? focusNote(focused) : "Month-end balances (亿元) · bonds · equities · loans · deposits stacked, the total on top"}
      height={300}
      option={option}
      group={CNMACRO_MONTHLY_CHART_GROUP}
      aiAsk={aiAskSpec}
      onEvents={onEvents}
    />
  );
}
