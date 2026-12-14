/**
 * Market breadth option (外盘传导的广度) — how far a US night carries
 * ACROSS the CN market: per size band of the overnight S&P 500 move, the
 * share of the table's indices that OPENED in the night's direction, the
 * share that CLOSED in it, and the share whose session (open → close) went
 * the OTHER way. The gap between the first two bars is the session's
 * fading; the night's sign flips the reading, so every share follows the
 * night (a down night's "opened with" = gapped down). Every value is the
 * stored one — nothing is derived here beyond the third bar's complement.
 */
import type { BarSeriesOption, EChartsOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import type { MacroMarketBreadthRow } from "@shared/types";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import {
  MUTED_PALETTE,
  PALETTE_HI,
  axisColors,
  commonGrid,
} from "@/theme/chart-palette";
import { SPX_BUCKET_LABELS } from "../constants";

export const BREADTH_OPEN_SERIES = "Opened with the night";
export const BREADTH_CLOSE_SERIES = "Closed with the night";
export const BREADTH_AGAINST_SERIES = "Session went the other way";

const toPct = (v: number | null): number | null => (v == null ? null : v * 100);

export function buildBreadthOption(
  rows: MacroMarketBreadthRow[],
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const ordered = [...rows].sort((a, b) => a.bucket_no - b.bucket_no);
  const labels = ordered.map((b) =>
    `${SPX_BUCKET_LABELS[b.bucket_no] ?? `band ${b.bucket_no}`} · ${b.n_days} d`);
  const against = ordered.map((b) => {
    const follow = toPct(b.intraday_follow_rate);
    return follow == null ? null : Math.max(0, Math.min(100, 100 - follow));
  });
  const bar = (name: string, data: (number | null)[], color: string): BarSeriesOption => ({
    type: "bar",
    name,
    data,
    barMaxWidth: 16,
    barGap: "15%",
    itemStyle: { color, opacity: 0.85 },
    emphasis: { focus: "series" },
  });

  return baseChartOption(mode, {
    grid: commonGrid({ bottom: 48, right: 64 }),
    tooltip: commonTooltip(mode, {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      formatter: (params: unknown) => {
        const list = Array.isArray(params) ? params : [params];
        const head = list[0] as { dataIndex?: number } | undefined;
        const b = head?.dataIndex == null ? undefined : ordered[head.dataIndex];
        if (b == null) return "";
        const idx = head.dataIndex;
        const pct = (v: number | null) => (v == null ? "—" : `${v.toFixed(1)}%`);
        return [
          `<b>S&amp;P 500 overnight ${SPX_BUCKET_LABELS[b.bucket_no] ?? `band ${b.bucket_no}`}`
            + ` · ${b.n_days} nights · ${b.mean_indices?.toFixed(0) ?? "—"} indices a night</b>`,
          `${BREADTH_OPEN_SERIES}: ${pct(toPct(b.open_follow_rate))}`,
          `${BREADTH_CLOSE_SERIES}: ${pct(toPct(b.close_follow_rate))}`,
          `${BREADTH_AGAINST_SERIES}: ${pct(against[idx] ?? null)}`,
        ].join("<br/>");
      },
    }),
    legend: { data: [BREADTH_OPEN_SERIES, BREADTH_CLOSE_SERIES, BREADTH_AGAINST_SERIES], right: 64 },
    xAxis: {
      type: "category",
      data: labels,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9, interval: 0, rotate: 20 },
    },
    yAxis: {
      type: "value",
      name: "share of indices (%)",
      nameTextStyle: { color: c.textColor, fontSize: 9 },
      min: 0,
      max: 100,
      axisLabel: { color: c.textColor, fontSize: 9 },
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    series: [
      bar(BREADTH_OPEN_SERIES, ordered.map((b) => toPct(b.open_follow_rate)), PALETTE_HI),
      bar(BREADTH_CLOSE_SERIES, ordered.map((b) => toPct(b.close_follow_rate)), MUTED_PALETTE[1]),
      bar(BREADTH_AGAINST_SERIES, against, MUTED_PALETTE[3]),
    ],
  });
}
