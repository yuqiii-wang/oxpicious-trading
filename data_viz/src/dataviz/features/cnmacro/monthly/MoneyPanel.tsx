/**
 * Money panel — the 存款性公司概览 money aggregates (亿元): M2 (货币和准货币)
 * with its two parts M1 (货币) and 准货币 (quasi money = M2 − M1) on the
 * left axis, and M0 (流通中货币, cash in circulation — two orders of
 * magnitude smaller) on the right axis. The markLine names the month of the
 * PBoC's M1 REDEFINITION (2025-01 — the M1 level jumps ~68% with no
 * economic meaning; data-driven, see ./shared `m1RevisionMarkLine`). The
 * nav's series pick narrows the panel to that aggregate.
 */
import { useMemo } from "react";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import { useDateTickGranularity } from "@/shared/charts/useDateTickGranularity";
import { MUTED_PALETTE, PBOC_MONEY_SERIES } from "@/theme/chart-palette";
import { buildBaseOption } from "@/dataviz/features/debt/base-option";
import { CNMACRO_MONTHLY_CHART_GROUP } from "../constants";
import {
  SINGLE_AXIS_GRID,
  WIDE_TICK_GRID,
  WIDE_TICK_SINGLE_GRID,
  column,
  focusNote,
  focusSeries,
  hasM1Revision,
  isColored,
  leftAxis,
  legendOverride,
  lineOf,
  m1RevisionMarkLine,
  onVisibleAxis,
  rightAxis,
  singleAxis,
  usePanelDocs,
} from "./shared";
import type { PbocMonthlyPanelProps } from "./types";

export default function MoneyPanel({ data, chartWidth, focusCode }: PbocMonthlyPanelProps) {
  const themeMode = useChartThemeMode();
  // Zoom-aware tick granularity: re-densifies year → quarter → month as the
  // time slider zooms in (see shared/charts/useDateTickGranularity).
  const { granularity, onEvents } = useDateTickGranularity(data.dates, chartWidth);
  // the nav's series pick narrows the panel to that aggregate
  const focused = focusSeries(focusCode, PBOC_MONEY_SERIES);
  const option = useMemo(() => {
    // the level jump of the 2025-01 M1 redefinition carries its marker
    const mark = hasM1Revision(data.dates, data.rows)
      ? m1RevisionMarkLine(data.dates, data.rows)
      : undefined;
    const lines = focused && isColored(focused) ? [onVisibleAxis(focused)] : PBOC_MONEY_SERIES;
    return buildBaseOption(data.dates, themeMode, granularity, {
      grid: focused?.axis === 1 ? SINGLE_AXIS_GRID : focused ? WIDE_TICK_SINGLE_GRID : WIDE_TICK_GRID,
      yAxis: focused
        ? singleAxis(themeMode, focused.axis === 1 ? "M0 (亿元)" : "亿元", {
            color: focused.color,
            wideTick: focused.axis === 0,
          })
        : [
            leftAxis(themeMode, "亿元", { wideTick: true }),
            rightAxis(themeMode, "M0 (亿元)", { color: MUTED_PALETTE[1] }),
          ],
      ...legendOverride(focused),
      series: lines.map((s) =>
        lineOf(s, column(data.rows, s.col), s.col === "m1" ? { markLine: mark } : {}),
      ),
    });
  }, [data, themeMode, granularity, focused]);
  const aiAskSpec = usePanelDocs("ui.pboc.money");

  return (
    <BaseChart
      title="PBoC — Money aggregates (存款性公司概览: M2 · M1 · 准货币 · M0)"
      subtitle={focused ? focusNote(focused) : "Month-end balances (亿元) · M2 = M1 + quasi money on the left · M0 on the right · the markLine = the 2025-01 M1 redefinition"}
      height={300}
      option={option}
      group={CNMACRO_MONTHLY_CHART_GROUP}
      aiAsk={aiAskSpec}
      onEvents={onEvents}
    />
  );
}
