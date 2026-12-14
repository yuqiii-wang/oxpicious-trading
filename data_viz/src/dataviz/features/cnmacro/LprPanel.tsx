/**
 * LPR panel — PBoC Loan Prime Rate monthly announcement (stats.debt_lpr).
 *
 * LPR is published once a month (on the 20th, or next business day if holiday).
 * The rate stays constant between announcements, so we render it as a STEP line
 * (visualising the policy hold/cut pattern) plus a symbol marker on each
 * announcement date so the user can see exactly when the rate changed.
 *
 * Moved verbatim from the Debt page (2026-12-04, user-directed "study what
 * is more for debt vs for cn macro, the split some into cn macro"): LPR is
 * the PBoC's administered lending benchmark — the `cn macro` head tag of
 * stats.debt_lpr, the policy side of the policy-vs-market split — so the
 * panel belongs to the Macro page's CN region, not the market-side Debt
 * page. Reads
 * the debt family's daily payload (GET /api/debt) and rides the debt
 * feature's marker-aware base option.
 */
import { useMemo } from "react";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import { useDateTickGranularity } from "@/shared/charts/useDateTickGranularity";
import type { AiAskSpec } from "@/shared/ai-ask";
import { useDocs } from "@/shared/docs";
import { LPR_SERIES, MUTED_INLINE_COLOR, axisColors } from "@/theme/chart-palette";
import { fmtPct } from "@/lib/series";
import { buildBaseOption } from "@/dataviz/features/debt/base-option";
import { CNMACRO_CHART_GROUP } from "./constants";
import type { PbocPanelProps } from "./types";

export default function LprPanel({ data, markerMap, chartWidth }: PbocPanelProps) {
  const themeMode = useChartThemeMode();
  // Zoom-aware tick granularity: re-densifies year → quarter → month as the
  // time slider zooms in (see shared/charts/useDateTickGranularity).
  const dates = useMemo(() => data.rows.map((r) => r.date), [data]);
  const { granularity, onEvents } = useDateTickGranularity(dates, chartWidth);
  const option = useMemo(() => {
    const rows = data.rows;

    return buildBaseOption(dates, themeMode, granularity, {
      yAxis: [
        {
          type: "value",
          scale: true,
          name: "LPR (%)",
          nameLocation: "middle",
          nameGap: 50,
          nameTextStyle: { color: MUTED_INLINE_COLOR, fontSize: 10 },
          axisLine: { lineStyle: { color: MUTED_INLINE_COLOR } },
          axisLabel: {
            color: axisColors(themeMode).textColor,
            fontSize: 10,
            formatter: (v: number) => fmtPct(v),
          },
          splitLine: {
            lineStyle: {
              color: axisColors(themeMode).splitLineColor,
              type: "dashed",
              opacity: 0.5,
            },
          },
        },
        { type: "value", scale: true, show: false },
      ],
      series: LPR_SERIES.map((s) => ({
        type: "line" as const,
        name: s.label,
        yAxisIndex: 0,
        // Step line: rate holds flat between monthly announcements, then jumps
        // at the next announcement. 'end' means the step happens at the start
        // of the next day (visually matches "rate effective from announcement").
        step: "end" as const,
        connectNulls: true,
        data: rows.map((r) => (r as unknown as Record<string, number | null>)[s.col]),
        smooth: false,
        // Show a small circle marker ONLY on dates where the rate value is
        // non-null (i.e. the announcement date). ECharts 'showSymbol: false'
        // hides the default per-point symbol; we then use a separate
        // symbol-size function to render only announcement-day markers.
        showSymbol: false,
        lineStyle: { color: s.color, width: 1.6 },
        // Render symbols only on announcement days (where value != null)
        symbol: "circle",
        symbolSize: (val: number | Array<number | string>) => {
          const v = Array.isArray(val) ? val[val.length - 1] : val;
          return v == null || Number.isNaN(v as number) ? 0 : 6;
        },
        z: 3,
      })),
    }, markerMap);
  }, [data, dates, themeMode, markerMap, granularity]);

  const docs = useDocs();
  const aiAskSpec = useMemo<AiAskSpec>(
    () => ({
      intro: docs.text("ui.debt.lpr"),
      instruments: [{ code: "LPR", name: "Loan Prime Rate" }],
      series: docs.series("ui.debt.lpr"),
      notes: docs.notes("ui.debt.lpr"),
    }),
    [docs],
  );

  return (
    <BaseChart
      title="PBoC LPR — Loan Prime Rate (monthly announcement)"
      subtitle="1Y · 5Y+ (step line; markers on announcement dates)"
      height={280}
      option={option}
      group={CNMACRO_CHART_GROUP}
      aiAsk={aiAskSpec}
      onEvents={onEvents}
    />
  );
}
