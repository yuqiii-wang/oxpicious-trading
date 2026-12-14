/**
 * PBoC Outright Repo / MLF — Capital Injection (Auction): the cumulative net
 * balance of the two medium-term facilities (line, left axis) against the
 * daily injections / withdrawals (bars, right axis) — the PBoC's outright
 * repo (买断式逆回购) and MLF (中期借贷便利) tenders of stats.debt_outright_repo
 * + stats.debt_mlf, legs computed UI-side by lib/lifecycle (the shared
 * pipeline ⇄ UI algorithm; pass the FULL history — never date-filtered).
 *
 * Moved verbatim from the Debt page (2026-12-04, user-directed "study what
 * is more for debt vs for cn macro, the split some into cn macro"): these
 * are what the PBoC DOES — the `cn macro` head tag of both tables — so the
 * panel belongs to the Macro page's CN region, not the market-side Debt
 * page. Reads
 * the debt family's daily payload (GET /api/debt) and rides the debt
 * feature's marker-aware base option (PBoC operations in the tooltip).
 */
import { useMemo } from "react";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import { useDateTickGranularity } from "@/shared/charts/useDateTickGranularity";
import type { AiAskSpec } from "@/shared/ai-ask";
import { useDocs } from "@/shared/docs";
import {
  CUMULATIVE_COLOR,
  MUTED_INLINE_COLOR,
  MUTED_PALETTE,
  REPO_END_COLOR,
  REPO_START_COLOR,
  axisColors,
} from "@/theme/chart-palette";
import { computeOutrightRepoLifecycle } from "@/lib/lifecycle";
import { fmtNum } from "@/lib/series";
import { buildBaseOption } from "@/dataviz/features/debt/base-option";
import { CNMACRO_CHART_GROUP } from "./constants";
import type { PbocPanelProps } from "./types";

const MLF_COLOR = MUTED_PALETTE[1]; // orange — same as markLine color in Python

// The outright-repo / MLF quantities are stored in yuan (元) since the
// 2026-12-09 unit consolidation — this panel plots 亿 (÷1e8).
const YI = 1e8;

export default function OutrightRepoPanel({ data, markerMap, chartWidth }: PbocPanelProps) {
  const themeMode = useChartThemeMode();
  // Zoom-aware tick granularity: re-densifies year → quarter → month as the
  // time slider zooms in (see shared/charts/useDateTickGranularity).
  const dates = useMemo(() => data.rows.map((r) => r.date), [data]);
  const { granularity, onEvents } = useDateTickGranularity(dates, chartWidth);
  const option = useMemo(() => {
    const rows = data.rows;
    const lifecycle = computeOutrightRepoLifecycle(rows);
    const cumArr = lifecycle.map((l) => l.outright_cumulative / YI);
    // Split into 4 series: outright injection, MLF injection, outright withdrawal, MLF withdrawal
    const outrightStart = lifecycle.map((l) => l.outright_start / YI);
    const mlfStart = lifecycle.map((l) => l.mlf_start / YI);
    const outrightEnd = lifecycle.map((l) => l.outright_end / YI);
    const mlfEnd = lifecycle.map((l) => l.mlf_end / YI);

    return buildBaseOption(dates, themeMode, granularity, {
      yAxis: [
        {
          type: "value",
          scale: true,
          name: "Cumulative (亿)",
          nameLocation: "middle",
          nameGap: 50,
          nameTextStyle: { color: CUMULATIVE_COLOR, fontSize: 10 },
          axisLine: { lineStyle: { color: CUMULATIVE_COLOR } },
          axisLabel: {
            color: axisColors(themeMode).textColor,
            fontSize: 10,
            formatter: (v: number) => fmtNum(v) + "亿",
          },
          splitLine: {
            lineStyle: {
              color: axisColors(themeMode).splitLineColor,
              type: "dashed",
              opacity: 0.5,
            },
          },
        },
        {
          type: "value",
          scale: true,
          name: "Injection / Withdrawal (亿)",
          nameLocation: "middle",
          nameGap: 50,
          nameTextStyle: { color: MUTED_INLINE_COLOR, fontSize: 10 },
          axisLine: { lineStyle: { color: MUTED_INLINE_COLOR } },
          axisLabel: { color: MUTED_INLINE_COLOR, fontSize: 10, formatter: (v: number) => fmtNum(v) + "亿" },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          type: "line",
          name: "Cumulative balance",
          yAxisIndex: 0,
          data: cumArr,
          smooth: false,
          symbol: "none",
          lineStyle: { color: CUMULATIVE_COLOR, width: 2 },
          z: 3,
        },
        {
          type: "bar",
          name: "Outright injection",
          yAxisIndex: 1,
          stack: "injection",
          data: outrightStart,
          itemStyle: { color: REPO_START_COLOR, opacity: 0.7 },
          barWidth: "90%",
          z: 1,
        },
        {
          type: "bar",
          name: "MLF injection",
          yAxisIndex: 1,
          stack: "injection",
          data: mlfStart,
          itemStyle: { color: MLF_COLOR, opacity: 0.7 },
          barWidth: "90%",
          z: 1,
        },
        {
          type: "bar",
          name: "Outright withdrawal",
          yAxisIndex: 1,
          stack: "withdrawal",
          data: outrightEnd,
          itemStyle: { color: REPO_END_COLOR, opacity: 0.7 },
          barWidth: "90%",
          z: 1,
        },
        {
          type: "bar",
          name: "MLF withdrawal",
          yAxisIndex: 1,
          stack: "withdrawal",
          data: mlfEnd,
          itemStyle: { color: MLF_COLOR, opacity: 0.7 },
          barWidth: "90%",
          z: 1,
        },
      ],
    }, markerMap);
  }, [data, dates, themeMode, markerMap, granularity]);

  const docs = useDocs();
  const aiAskSpec = useMemo<AiAskSpec>(
    () => ({
      intro: docs.text("ui.debt.oml"),
      series: docs.series("ui.debt.oml"),
    }),
    [docs],
  );

  return (
    <BaseChart
      title="PBoC Outright Repo / MLF — Capital Injection (Auction)"
      subtitle="Cumulative balance (line) · Outright injection/withdrawal (green/red bars) · MLF injection/withdrawal (orange bars)"
      height={320}
      option={option}
      group={CNMACRO_CHART_GROUP}
      aiAsk={aiAskSpec}
      onEvents={onEvents}
    />
  );
}
