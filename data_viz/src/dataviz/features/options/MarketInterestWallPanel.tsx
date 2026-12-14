/**
 * Market Interest Wall — single horizontal stacked bar chart with date selector.
 *
 * Per-strike OI stacked by expiry month, calls to the right (positive) and puts
 * to the left (negative). Spot/max-pain/OI-weighted strike lines overlaid as
 * horizontal markLines.
 *
 * Mirrors plot_market_interest_evolution() in plot_szse_options.py.
 */

import { useMemo } from "react";
import {
  BaseChart,
  baseChartOption,
  commonTooltip,
  emptyChartOption,
  useChartThemeMode,
} from "@/shared/charts/base-chart";
import type { AiAskSpec } from "@/shared/ai-ask";
import { useDocs } from "@/shared/docs";
import { INSIGHT_PAGES } from "@/shared/ai-ask";
import type { ThemeMode } from "@/store/filters";
import type { OptionsRow } from "@shared/types";
import {
  DOWN_COLOR,
  MA20_COLOR,
  MA60_COLOR,
  MUTED_INLINE_COLOR,
  PRICE_SCALE,
  SPOT_COLOR,
  UP_COLOR,
  axisColors,
  commonLegend,
  commonGrid,
  expiryBlueColor,
} from "@/theme/chart-palette";
import { computeSnapshotStats } from "@/lib/options-stats";
import { fmtPct, fmtMil, fmtNum } from "@/lib/series";
import { fmtDate } from "@/shared/datetime";
import { makeWallTooltipFormatter } from "./marketInterestTooltip";
import type { EChartsOption } from "echarts";

interface Props {
  /** Snapshot rows for the selected date (per-plot /snapshot endpoint or
   *  page-level filter of the combined blob). */
  rows: OptionsRow[];
  selectedDate: string;
  /** History-wide distinct strikes (unified y-axis) — from /snapshot meta. */
  unifiedStrikes: number[];
  /** History-wide distinct expiry-month labels (stable color map). */
  expiryMonths: string[];
  /** Underlying code for AI Ask (rows may be empty while loading). */
  underlyingCode?: string;
  /** The session's stored net GEX per 1% spot move in 亿元
   *  (analysis.options_wall_gex_stats — the venue's contract multiplier).
   *  When provided the title reads it instead of the client-side estimate,
   *  which assumes the 10,000-share ETF unit and mis-scales index chains. */
  netGexOnePctYi?: number | null;
}

function expirySortKey(em: string): number {
  return parseInt(em.replace("月", ""));
}

function findClosestStrikeIdx(unifiedStrikes: number[], target: number): number {
  return unifiedStrikes.reduce(
    (best, k, i) => (Math.abs(k - target) < Math.abs(unifiedStrikes[best] - target) ? i : best),
    0,
  );
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type MarkLineDataItem = any;

function buildWallOption(
  snap: OptionsRow[],
  unifiedStrikes: number[],
  expiryColorMap: Map<string, string>,
  label: string,
  dateStr: string,
  mode: ThemeMode,
  netGexOnePctYi?: number | null,
): EChartsOption {
  const c = axisColors(mode);
  const textColor = c.textColor;
  const splitColor = c.splitLineColor;

  const stats = computeSnapshotStats(snap);
  if (!stats) {
    return emptyChartOption(mode, `${label}\n[No data]`);
  }

  // Per-expiry OI by strike
  const expiryMonths = Array.from(new Set(snap.map((r) => r.expiry_month))).sort(
    (a, b) => expirySortKey(a) - expirySortKey(b),
  );

  const series: EChartsOption["series"] = [];
  expiryMonths.forEach((em) => {
    const emSnap = snap.filter((r) => r.expiry_month === em);
    const callOiByK = new Map<number, number>();
    const putOiByK = new Map<number, number>();
    for (const r of emSnap) {
      if (r.option_type === "CALL") {
        callOiByK.set(r.strike_price, (callOiByK.get(r.strike_price) ?? 0) + r.open_interest);
      } else {
        putOiByK.set(r.strike_price, (putOiByK.get(r.strike_price) ?? 0) + r.open_interest);
      }
    }
    const color = expiryColorMap.get(em) ?? MUTED_INLINE_COLOR;

    // Call OI to the right (positive) — all call series share stack "call"
    series.push({
      type: "bar",
      name: `${em} C`,
      stack: "call",
      data: unifiedStrikes.map((k) => callOiByK.get(k) ?? 0),
      itemStyle: { color, opacity: 0.78 },
      emphasis: { focus: "series" },
    });
    // Put OI to the left (negative) — all put series share stack "put"
    series.push({
      type: "bar",
      name: `${em} P`,
      stack: "put",
      data: unifiedStrikes.map((k) => -(putOiByK.get(k) ?? 0)),
      itemStyle: { color, opacity: 0.78 },
      emphasis: { focus: "series" },
    });
  });

  // MarkLines for Call Wall / Put Wall / Max Pain / OI-weighted.
  // Using markLine (not separate line series) avoids distorting the value xAxis.
  const markLineData: MarkLineDataItem[] = [];

  // Spot: scatter series with single dot at 0 OI x-axis position
  const spotIdx = findClosestStrikeIdx(unifiedStrikes, stats.S_raw);
  const spotStrike = fmtNum(unifiedStrikes[spotIdx] / PRICE_SCALE);
  series.push({
    type: "scatter",
    name: "Spot",
    data: [{ value: [0, spotStrike] }],
    symbol: "circle",
    symbolSize: 6,
    itemStyle: { color: SPOT_COLOR, opacity: 0.8 },
    zlevel: 10,
    silent: true,
  });

  // Wall dominance: only display the dominant wall when one side's wall OI is
  // more than 33% larger than the other (ratio > 1.33). When both walls are
  // comparable (within 33%), display both — the market is balanced.
  const WALL_DOMINANCE_RATIO = 1.33;
  let showCallWall = stats.callWall != null;
  let showPutWall = stats.putWall != null;
  if (showCallWall && showPutWall) {
    if (stats.callWallOi >= stats.putWallOi * WALL_DOMINANCE_RATIO) {
      showPutWall = false; // call wall dominates
    } else if (stats.putWallOi >= stats.callWallOi * WALL_DOMINANCE_RATIO) {
      showCallWall = false; // put wall dominates
    }
  }

  if (showCallWall && stats.callWall != null) {
    const cwIdx = findClosestStrikeIdx(unifiedStrikes, stats.callWall);
    markLineData.push({
      yAxis: cwIdx,
      label: {
        show: true,
        position: "middle",
        formatter: "Call Wall",
        color: UP_COLOR,
        fontSize: 8,
      },
      lineStyle: { color: UP_COLOR, type: "dashed" as const, width: 1.0, opacity: 0.35 },
    });
  }
  if (showPutWall && stats.putWall != null) {
    const pwIdx = findClosestStrikeIdx(unifiedStrikes, stats.putWall);
    markLineData.push({
      yAxis: pwIdx,
      label: {
        show: true,
        position: "middle",
        formatter: "Put Wall",
        color: DOWN_COLOR,
        fontSize: 8,
      },
      lineStyle: { color: DOWN_COLOR, type: "dashed" as const, width: 1.0, opacity: 0.35 },
    });
  }
  if (stats.maxPain != null) {
    const mpIdx = findClosestStrikeIdx(unifiedStrikes, stats.maxPain);
    markLineData.push({
      yAxis: mpIdx,
      label: { show: false },
      lineStyle: { color: MA60_COLOR, type: "dashed" as const, width: 0.9, opacity: 0.28 },
    });
  }
  if (stats.oiWeighted != null) {
    const owIdx = findClosestStrikeIdx(unifiedStrikes, stats.oiWeighted);
    markLineData.push({
      yAxis: owIdx,
      label: { show: false },
      lineStyle: { color: MA20_COLOR, type: "dotted" as const, width: 0.9, opacity: 0.28 },
    });
  }

  if (series.length > 0 && markLineData.length > 0) {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    (series[series.length - 1] as any).markLine = {
      symbol: ["none", "none"],
      silent: true,
      data: markLineData,
    };
  }

  // The stored figure (venue multiplier, whole chain) when the page supplies
  // it; else the client-side estimate (yuan per 1% at the 10,000-share unit).
  const gexStr =
    netGexOnePctYi != null
      ? `${fmtNum(netGexOnePctYi, 2)}亿 (1% move)`
      : (stats.netGex >= 0 ? "+" : "") + fmtMil(stats.netGex);
  const ivStr = stats.atmIv != null ? fmtPct(stats.atmIv * 100) : "—";
  const skStr =
    stats.ivSkew != null && Number.isFinite(stats.ivSkew)
      ? (stats.ivSkew * 100 >= 0 ? "+" : "") + fmtPct(stats.ivSkew * 100)
      : "—";
  const cwStr = stats.callWall != null ? fmtNum(stats.callWall / PRICE_SCALE) : "—";
  const pwStr = stats.putWall != null ? fmtNum(stats.putWall / PRICE_SCALE) : "—";

  return baseChartOption(mode, {
    grid: commonGrid({ left: 70, right: 20, top: 50, bottom: 36 }),
    title: {
      text: `${label}  (${fmtDate(dateStr)})  Spot=${fmtNum(stats.S)}  CW=${cwStr}  PW=${pwStr}  P/C=${fmtNum(stats.pcRatio)}  IV=${ivStr}  Skew=${skStr}  GEX=${gexStr}`,
      left: "left",
      textStyle: { color: textColor, fontSize: 10, fontFamily: "monospace" },
    },
    tooltip: commonTooltip(mode, {
      axisPointer: { type: "shadow" },
      textStyle: { color: textColor, fontSize: 10 },
      formatter: makeWallTooltipFormatter(unifiedStrikes),
    }),
    legend: commonLegend(mode, { top: 22, type: "scroll" }),
    xAxis: {
      type: "value",
      name: "OI (contracts)  Call→ | ←Put",
      nameLocation: "middle",
      nameGap: 24,
      nameTextStyle: { color: textColor, fontSize: 9 },
      axisLine: { lineStyle: { color: textColor } },
      axisLabel: {
        color: textColor,
        fontSize: 9,
        formatter: (v: number) => {
          const a = Math.abs(v);
          if (a >= 1e6) return fmtMil(v);
          if (a >= 1000) return fmtNum(v / 1000) + "K";
          return fmtNum(v);
        },
      },
      splitLine: { lineStyle: { color: splitColor, type: "dashed", opacity: 0.4 } },
    },
    yAxis: {
      type: "category",
      data: unifiedStrikes.map((k) => fmtNum(k / PRICE_SCALE)),
      inverse: true,
      axisLine: { lineStyle: { color: textColor } },
      axisLabel: { color: textColor, fontSize: 8 },
      splitLine: { show: false },
    },
    series,
  });
}

export default function MarketInterestWallPanel({
  rows,
  selectedDate,
  unifiedStrikes,
  expiryMonths,
  underlyingCode,
  netGexOnePctYi,
}: Props) {
  const themeMode = useChartThemeMode();
  // Unified strikes + expiry color map come from the history-wide meta the
  // snapshot endpoint ships, so the y-axis and colors stay stable as the
  // user changes the selected date.
  const expiryColorMap = useMemo(() => {
    const sorted = [...expiryMonths].sort((a, b) => expirySortKey(a) - expirySortKey(b));
    const n = sorted.length;
    const map = new Map<string, string>();
    sorted.forEach((em, i) => {
      map.set(em, expiryBlueColor(i, n));
    });
    return map;
  }, [expiryMonths]);
  const snap = rows.filter((r) => r.date === selectedDate);
  const selectedOption = buildWallOption(
    snap,
    unifiedStrikes,
    expiryColorMap,
    "Market Interest Wall",
    selectedDate,
    themeMode,
    netGexOnePctYi,
  );

  const code = underlyingCode ?? rows[0]?.underlying_code ?? "";
  // AI Ask — the full wall-decoding guide (former card subtitle) lives in
  // the intro; the card shows only the concise identity line.
  const docs = useDocs();
  const aiAskSpec = useMemo<AiAskSpec>(
    () => ({
      insight: INSIGHT_PAGES.interestWall,
      intro: docs.text("ui.options.interest-wall"),
      instruments: code ? [{ code }] : [],
      state: { selectedDate },
      notes: docs.notes("ui.options.interest-wall"),
    }),
    [docs, code, selectedDate],
  );

  return (
    <BaseChart
      title="Market Interest Wall (by Expiry)"
      subtitle="Per-strike OI stacked by expiry · Call → / Put ← · blue: dark=near expiry · spot + wall mark lines"
      aiAsk={aiAskSpec}
      height={400}
      option={selectedOption}
    />
  );
}
