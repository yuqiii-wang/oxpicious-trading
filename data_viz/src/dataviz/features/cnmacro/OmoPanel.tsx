/**
 * PBoC Open Market Operations — the reverse-repo policy rate (line, left
 * axis) against the reverse-repo lifecycle volume (bars) and the cumulative
 * balance (line) on the right axis: the PBoC's daily OMO of stats.debt_omo +
 * the injected-liquidity stock of stats.debt_repo.
 *
 * Repo-rate mode — both are PBoC POLICY rates from the same daily bulletins
 * (公开市场业务交易公告):
 *   "7d" — the OMO 7-day reverse-repo auction rate (default)
 *   "1d" — the overnight reverse-repo variety (隔夜逆回购, tool since
 *          2026-06-29; fixed rate = 7d rate + 25bp, quantity-only bulletins)
 * The bars + cumulative balance (repo lifecycle) are mode-independent.
 *
 * Moved verbatim from the Debt page (2026-12-04, user-directed "study what
 * is more for debt vs for cn macro, the split some into cn macro"): the
 * OMO rate and the repo stock are what the PBoC DOES — the `cn macro` head
 * tag of both tables — so the panel belongs to the Macro page's CN region,
 * not the market-side Debt page. Reads the debt family's daily payload (GET
 * /api/debt) and rides the debt feature's marker-aware base option.
 */
import { useMemo, useState } from "react";
import { ToggleButton, ToggleButtonGroup } from "@mui/material";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import { useDateTickGranularity } from "@/shared/charts/useDateTickGranularity";
import type { AiAskSpec } from "@/shared/ai-ask";
import { useDocs } from "@/shared/docs";
import {
  CUMULATIVE_COLOR,
  MUTED_INLINE_COLOR,
  OMO_RATE_COLOR,
  REPO_END_COLOR,
  REPO_START_COLOR,
  axisColors,
} from "@/theme/chart-palette";
import { fmtNum, fmtPct } from "@/lib/series";
import { buildBaseOption } from "@/dataviz/features/debt/base-option";
import { CNMACRO_CHART_GROUP } from "./constants";
import type { PbocPanelProps } from "./types";

type OmoRateMode = "1d" | "7d";

// The repo quantities are stored in yuan (元) since the 2026-12-09 unit
// consolidation — this panel plots 亿 (÷1e8), the trader's reading unit.
const YI = 1e8;

export default function OmoPanel({ data, markerMap, chartWidth }: PbocPanelProps) {
  const themeMode = useChartThemeMode();
  const [rateMode, setRateMode] = useState<OmoRateMode>("7d");
  // Zoom-aware tick granularity: re-densifies year → quarter → month as the
  // time slider zooms in (see shared/charts/useDateTickGranularity).
  const dates = useMemo(() => data.rows.map((r) => r.date), [data]);
  const { granularity, onEvents } = useDateTickGranularity(dates, chartWidth);
  const option = useMemo(() => {
    const rows = data.rows;
    const isOvernight = rateMode === "1d";
    const rate = rows.map((r) => (isOvernight ? r.omo_rate_1d : r.omo_rate));
    const repoStart = rows.map((r) => (r.repo_start_quantity == null ? null : r.repo_start_quantity / YI));
    const repoEnd = rows.map((r) => (r.repo_end_quantity == null ? null : Math.abs(r.repo_end_quantity) / YI));
    const repoCum = rows.map((r) => (r.repo_cumulative == null ? null : r.repo_cumulative / YI));

    // Freeze the rate axis across the 1d/7d toggle: one scale computed from
    // the UNION of both rate series, pinned as explicit min/max in either
    // mode (the sparse flat 1.65 overnight line would otherwise rescale the
    // axis on every switch).
    const rateVals = rows
      .flatMap((r) => [r.omo_rate, r.omo_rate_1d])
      .filter((v): v is number => v != null && !Number.isNaN(v));
    const rateMin = rateVals.length ? Math.min(...rateVals) : null;
    const rateMax = rateVals.length ? Math.max(...rateVals) : null;
    const ratePad = rateVals.length ? Math.max((rateMax - rateMin) * 0.05, 0.05) : 0;

    return buildBaseOption(dates, themeMode, granularity, {
      yAxis: [
        {
          type: "value",
          scale: true,
          ...(rateMin != null && rateMax != null
            ? { min: rateMin - ratePad, max: rateMax + ratePad }
            : {}),
          name: isOvernight ? "Overnight OMO rate (%)" : "OMO rate (%)",
          nameLocation: "middle",
          nameGap: 50,
          nameTextStyle: { color: OMO_RATE_COLOR, fontSize: 10 },
          axisLine: { lineStyle: { color: OMO_RATE_COLOR } },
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
        {
          type: "value",
          scale: true,
          name: "Repo volume / Cumulative (亿)",
          nameLocation: "middle",
          nameGap: 50,
          nameTextStyle: { color: MUTED_INLINE_COLOR, fontSize: 10 },
          axisLine: { lineStyle: { color: MUTED_INLINE_COLOR } },
          axisLabel: { color: MUTED_INLINE_COLOR, fontSize: 10, formatter: (v: number) => fmtNum(v) + "亿" },
          splitLine: { show: false },
        },
      ],
      series: [
        isOvernight
          ? {
              // Overnight ops are sparse (tool since 2026-06-29) and the rate
              // is fixed between ops — LPR-panel treatment: step line that
              // bridges non-op days, symbols only on op days.
              type: "line",
              name: "Overnight OMO rev-repo rate (%)",
              yAxisIndex: 0,
              data: rate,
              step: "end" as const,
              connectNulls: true,
              showSymbol: false,
              symbol: "circle",
              symbolSize: (val: number | Array<number | string>) => {
                const v = Array.isArray(val) ? val[val.length - 1] : val;
                return v == null || Number.isNaN(v as number) ? 0 : 6;
              },
              lineStyle: { color: OMO_RATE_COLOR, width: 1.4 },
              z: 3,
            }
          : {
              type: "line",
              name: "OMO 7D rev-repo rate (%)",
              yAxisIndex: 0,
              data: rate,
              smooth: false,
              symbol: "none",
              lineStyle: { color: OMO_RATE_COLOR, width: 1.4 },
              z: 3,
            },
        {
          type: "bar",
          name: "Repo start (injection)",
          yAxisIndex: 1,
          data: repoStart,
          itemStyle: { color: REPO_START_COLOR, opacity: 0.7 },
          barWidth: "90%",
          z: 1,
        },
        {
          type: "bar",
          name: "Repo end (withdrawal)",
          yAxisIndex: 1,
          data: repoEnd,
          itemStyle: { color: REPO_END_COLOR, opacity: 0.7 },
          barWidth: "90%",
          z: 1,
        },
        {
          type: "line",
          name: "Cumulative balance",
          yAxisIndex: 1,
          data: repoCum,
          smooth: false,
          symbol: "none",
          lineStyle: { color: CUMULATIVE_COLOR, width: 2 },
          z: 4,
        },
      ],
    }, markerMap);
  }, [data, dates, themeMode, markerMap, rateMode, granularity]);

  const docs = useDocs();
  const aiAskSpec = useMemo<AiAskSpec>(() => {
    const docId = rateMode === "1d" ? "ui.debt.omo-1d" : "ui.debt.omo-7d";
    return {
      intro: docs.text(docId),
      series: docs.series(docId),
      notes: docs.notes(docId),
    };
  }, [docs, rateMode]);

  return (
    <BaseChart
      title={rateMode === "1d"
        ? "PBoC Open Market Operations — Overnight Reverse Repo"
        : "PBoC Open Market Operations — 7-day Reverse Repo"}
      subtitle={rateMode === "1d"
        ? "Overnight OMO policy rate (step line, left axis; markers on op days) · 7d repo lifecycle volume + cumulative (bars/line, right axis)"
        : "OMO rate (line, left axis) · Repo lifecycle volume + cumulative (bars/line, right axis)"}
      headerAction={
        <ToggleButtonGroup
          size="small"
          exclusive
          value={rateMode}
          onChange={(_, v: OmoRateMode | null) => v && setRateMode(v)}
          title="Switch the rate line: 1d = overnight reverse-repo policy rate (PBoC, since 2026-06-29), 7d = OMO 7-day reverse repo"
        >
          <ToggleButton value="1d" sx={{ px: 1, py: 0.25, fontSize: "0.7rem" }}>1d</ToggleButton>
          <ToggleButton value="7d" sx={{ px: 1, py: 0.25, fontSize: "0.7rem" }}>7d</ToggleButton>
        </ToggleButtonGroup>
      }
      height={320}
      option={option}
      group={CNMACRO_CHART_GROUP}
      aiAsk={aiAskSpec}
      onEvents={onEvents}
    />
  );
}
