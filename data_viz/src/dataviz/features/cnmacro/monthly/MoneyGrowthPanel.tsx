/**
 * Money growth panel — the year-on-year growth of M2 / M0 / M1 (%,
 * computed in builds.pboc_stats) around the PBoC's M1 REDEFINITION of
 * 2025-01 (personal demand deposits + non-bank payment institutions'
 * provisions joined M1 — the level jumps ~68% with no economic meaning).
 * M1 is drawn in two calibers so the break never reads as a surge:
 *
 *   · pre-revision caliber (dashed) — m1_yoy_pct on the OLD definition
 *     through the last month the PBoC published a comparable balance;
 *   · revised caliber (solid) — the PBoC's own comparable-caliber growth
 *     for those same months (the survey's appendix), then m1_yoy_pct, which
 *     the build measures against the comparable base.
 *
 * The split month is DATA-DRIVEN — the first month after the last non-null
 * m1_comparable_balance (./shared `m1RevisionIndex`) — and the vertical
 * markLine names it. The nav's series pick narrows the panel to that
 * growth rate (the M1 pick keeps both of its calibers).
 */
import { useMemo } from "react";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import { useDateTickGranularity } from "@/shared/charts/useDateTickGranularity";
import {
  PBOC_M1_PREREVISION_SERIES,
  PBOC_M1_REVISED_SERIES,
  PBOC_MONEY_GROWTH_SERIES,
} from "@/theme/chart-palette";
import { fmtPct } from "@/lib/series";
import { buildBaseOption } from "@/dataviz/features/debt/base-option";
import { CNMACRO_MONTHLY_CHART_GROUP } from "../constants";
import {
  FULL_LEGEND,
  HIDDEN_AXIS,
  NO_LEGEND,
  SINGLE_AXIS_GRID,
  column,
  focusNote,
  focusSeries,
  hasM1Revision,
  leftAxis,
  lineOf,
  m1RevisionIndex,
  m1RevisionMarkLine,
  usePanelDocs,
} from "./shared";
import type { PbocMonthlyPanelProps } from "./types";

export default function MoneyGrowthPanel({ data, chartWidth, focusCode }: PbocMonthlyPanelProps) {
  const themeMode = useChartThemeMode();
  // Zoom-aware tick granularity: re-densifies year → quarter → month as the
  // time slider zooms in (see shared/charts/useDateTickGranularity).
  const { granularity, onEvents } = useDateTickGranularity(data.dates, chartWidth);
  // the nav's series pick narrows the panel to that growth rate
  const focused = focusSeries(focusCode, [...PBOC_MONEY_GROWTH_SERIES, PBOC_M1_REVISED_SERIES]);
  const option = useMemo(() => {
    const rows = data.rows;
    const split = m1RevisionIndex(rows);
    // the pre-revision line stops where the revised definition takes over
    const preRevision = rows.map((r, i) => (i < split ? r.m1_yoy_pct : null));
    // before the split the revised line IS the PBoC's appendix growth
    const revised = rows.map((r, i) =>
      i < split ? r.m1_comparable_yoy_pct : r.m1_yoy_pct,
    );
    const onM1 = focused?.col === PBOC_M1_REVISED_SERIES.col;

    return buildBaseOption(data.dates, themeMode, granularity, {
      grid: SINGLE_AXIS_GRID,
      yAxis: [
        leftAxis(themeMode, "% YoY", { fmt: (v) => fmtPct(v), color: focused?.color }),
        HIDDEN_AXIS,
      ],
      ...(focused && !onM1 ? NO_LEGEND : FULL_LEGEND),
      series: [
        // M2 / M0 drop out unless they are — or nothing is — the focus
        ...PBOC_MONEY_GROWTH_SERIES.filter((s) => !focused || s === focused).map((s) =>
          lineOf(s, column(rows, s.col)),
        ),
        ...(onM1 || !focused
          ? [
              lineOf(PBOC_M1_PREREVISION_SERIES, preRevision, { lineStyle: { type: "dashed" } }),
              lineOf(PBOC_M1_REVISED_SERIES, revised, {
                lineStyle: { width: 1.8 },
                markLine: hasM1Revision(data.dates, rows) ? m1RevisionMarkLine(data.dates, rows) : undefined,
              }),
            ]
          : []),
      ],
    });
  }, [data, themeMode, granularity, focused]);
  const aiAskSpec = usePanelDocs("ui.pboc.money-growth");

  return (
    <BaseChart
      title="PBoC — Money growth (M2 · M1 · M0 year on year)"
      subtitle={focused ? focusNote(focused) : "Year-on-year growth (%) · M1 in two calibers around its 2025-01 redefinition — dashed = pre-revision, solid = the PBoC's comparable caliber (measured against the comparable base)"}
      height={300}
      option={option}
      group={CNMACRO_MONTHLY_CHART_GROUP}
      aiAsk={aiAskSpec}
      onEvents={onEvents}
    />
  );
}
