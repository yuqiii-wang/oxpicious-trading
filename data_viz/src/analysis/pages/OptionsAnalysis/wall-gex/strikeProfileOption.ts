/**
 * Strike-profile chart builder — one session's per-strike option
 * positioning (analysis.options_strike_oi_gex, the options-walls statistical
 * guide 2026-12-09): near-term (≤ 45 DTE) call / put open interest per
 * strike — calls up, puts down — with the whole-chain net gamma exposure
 * per strike on a right-hand axis, and the session's spot / call wall /
 * put wall / gamma pin as reference lines (from the day's
 * analysis.options_wall_gex_stats headline).
 *
 * Strikes arrive in the RAW scale (CFFEX index points; ETF venues the x1000
 * 厘 scale) and are divided by ``priceScale`` for display.
 */
import {
  baseChartOption,
  commonTooltip,
} from "@/shared/charts/base-chart";
import {
  DOWN_COLOR,
  MA60_COLOR,
  SPOT_COLOR,
  UP_COLOR,
  axisColors,
  commonGrid,
} from "@/theme/chart-palette";
import { fmtNum } from "@/lib/series";
import { fmtDate } from "@/shared/datetime";
import type { ThemeMode } from "@/store/filters";
import type { StrikeProfileRow, WallGexStatsRow } from "@shared/types";
import type { EChartsOption } from "echarts";
import { gexPerOnePctYi } from "./wallGexOption";

export const CALL_OI_NAME = "Call OI ≤45d";
export const PUT_OI_NAME = "Put OI ≤45d";
export const NET_GEX_STRIKE_NAME = "Net GEX / strike";

export interface StrikeProfileData {
  rows: StrikeProfileRow[];
  /** The same session's wall / GEX headline (null when the date has none). */
  headline: WallGexStatsRow | null;
}

/** Colored series dot inside tooltip rows (repo ColoredDot convention). */
function tooltipDot(color: string): string {
  return (
    `<span style="display:inline-block;width:9px;height:9px;border-radius:50%;` +
    `background:${color};margin-right:5px;border:1px solid rgba(0,0,0,0.2);` +
    `vertical-align:middle;"></span>`
  );
}

export function buildStrikeProfileOption(
  data: StrikeProfileData,
  themeMode: ThemeMode,
  priceScale: number,
): EChartsOption {
  const c = axisColors(themeMode);
  const { rows, headline } = data;
  const labels = rows.map((r) => fmtNum(r.strike_price / priceScale, 3));
  const spotYuan = headline?.spot != null ? headline.spot / priceScale : null;

  // Reference lines on the category axis — a strike label of THIS session
  // (the wall strikes always are; spot snaps to the nearest listed strike).
  const idxOf = (raw: number | null) => {
    if (raw == null) return -1;
    const exact = rows.findIndex((r) => r.strike_price === raw);
    if (exact >= 0) return exact;
    let best = -1;
    let bestDist = Infinity;
    rows.forEach((r, i) => {
      const d = Math.abs(r.strike_price - raw);
      if (d < bestDist) {
        bestDist = d;
        best = i;
      }
    });
    return best;
  };
  // two references on one strike (spot snapping onto the gamma pin's
  // strike) would overprint — send the second to the bottom of the line
  const seenAt = new Map<number, number>();
  const refLines = [
    { name: "Spot", raw: headline?.spot ?? null, color: SPOT_COLOR, type: "solid" as const },
    { name: "Call wall", raw: headline?.call_wall_strike ?? null, color: UP_COLOR, type: "dashed" as const },
    { name: "Put wall", raw: headline?.put_wall_strike ?? null, color: DOWN_COLOR, type: "dashed" as const },
    { name: "Gamma pin", raw: headline?.gamma_wall_strike ?? null, color: MA60_COLOR, type: "dotted" as const },
  ]
    .map((ref) => ({ ...ref, idx: idxOf(ref.raw) }))
    .filter((ref) => ref.idx >= 0)
    .map((ref) => {
      const rank = seenAt.get(ref.idx) ?? 0;
      seenAt.set(ref.idx, rank + 1);
      return {
        ...ref,
        labelPosition: rank % 2 === 0 ? "insideEndTop" : "insideStartBottom",
      };
    });

  const maxOi = Math.max(1, ...rows.map((r) => Math.max(r.call_oi_45d ?? 0, r.put_oi_45d ?? 0)));

  return baseChartOption(themeMode, {
    title: {
      text: `${fmtDate(rows[0]?.date ?? "")} · spot ${spotYuan != null ? fmtNum(spotYuan, 3) : "—"} · ` +
        `call wall ${headline?.call_wall_strike != null ? fmtNum(headline.call_wall_strike / priceScale, 3) : "—"} ` +
        `(${fmtNum(headline?.call_wall_oi ?? null, 0)}) · ` +
        `put wall ${headline?.put_wall_strike != null ? fmtNum(headline.put_wall_strike / priceScale, 3) : "—"} ` +
        `(${fmtNum(headline?.put_wall_oi ?? null, 0)}) · ` +
        `gamma pin ${headline?.gamma_wall_strike != null ? fmtNum(headline.gamma_wall_strike / priceScale, 3) : "—"}`,
      left: 4,
      top: 0,
      textStyle: { color: c.textColor, fontSize: 10, fontFamily: "monospace" },
    },
    tooltip: commonTooltip(themeMode, {
      axisPointer: { type: "shadow" },
      borderWidth: 1,
      padding: [6, 10],
      textStyle: { color: c.textColor, fontSize: 11 },
      formatter: (params: unknown) => {
        const list = params as Array<{ dataIndex: number }>;
        const r = rows[list[0]?.dataIndex ?? -1];
        if (!r) return "";
        const row = (color: string, label: string, value: string) =>
          `<div style="line-height:1.7;">${tooltipDot(color)}${label}: <b>${value}</b></div>`;
        const oi = (v: number | null) => (v != null ? fmtNum(v, 0) : "—");
        return (
          `<div style="font-weight:600;border-bottom:1px solid ${c.splitLineColor};` +
          `margin-bottom:4px;padding-bottom:2px;">Strike ${fmtNum(r.strike_price / priceScale, 3)}</div>` +
          row(UP_COLOR, CALL_OI_NAME, oi(r.call_oi_45d)) +
          row(UP_COLOR, "  Δ1d", oi(r.call_oi_45d_delta_1d)) +
          row(DOWN_COLOR, PUT_OI_NAME, oi(r.put_oi_45d)) +
          row(DOWN_COLOR, "  Δ1d", oi(r.put_oi_45d_delta_1d)) +
          row(MA60_COLOR, NET_GEX_STRIKE_NAME, `${fmtNum(gexPerOnePctYi(r.net_gex, headline?.spot ?? null, priceScale), 2)} 亿`)
        );
      },
    }),
    legend: null,
    grid: commonGrid({ left: 72, right: 72, top: 44, bottom: 36 }),
    xAxis: {
      type: "category",
      data: labels,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisTick: { show: false },
      axisLabel: { color: c.textColor, fontSize: 8, interval: "auto" },
    },
    yAxis: [
      {
        type: "value",
        name: "OI (contracts)  Call↑ | Put↓",
        nameLocation: "middle",
        nameGap: 50,
        nameTextStyle: { color: c.textColor, fontSize: 9 },
        axisLine: { show: false },
        axisLabel: {
          color: c.textColor,
          fontSize: 9,
          formatter: (v: number) => {
            const a = Math.abs(v);
            if (a >= 1e6) return fmtNum(v / 1e6, 1) + "M";
            if (a >= 1000) return fmtNum(v / 1000, 0) + "K";
            return fmtNum(v, 0);
          },
        },
        splitLine: { lineStyle: { color: c.splitLineColor } },
        min: -maxOi * 1.05,
        max: maxOi * 1.05,
      },
      {
        type: "value",
        name: "net GEX (亿 / 1% move)",
        scale: true,
        nameTextStyle: { color: c.textColor, fontSize: 9 },
        axisLine: { show: false },
        axisLabel: { color: c.textColor, fontSize: 9 },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: CALL_OI_NAME,
        type: "bar",
        stack: "oi",
        barMaxWidth: 18,
        itemStyle: { color: UP_COLOR, opacity: 0.8 },
        emphasis: { focus: "series" },
        data: rows.map((r) => r.call_oi_45d),
      },
      {
        name: PUT_OI_NAME,
        type: "bar",
        stack: "oi",
        barMaxWidth: 18,
        itemStyle: { color: DOWN_COLOR, opacity: 0.8 },
        emphasis: { focus: "series" },
        data: rows.map((r) => (r.put_oi_45d != null ? -r.put_oi_45d : null)),
        markLine: {
          silent: true,
          symbol: ["none", "none"],
          label: {
            show: true,
            position: "insideEndTop",
            fontSize: 8,
            color: c.textColor,
            formatter: (p: { name: string }) => p.name,
          },
          data: refLines.map((ref) => ({
            name: ref.name,
            xAxis: ref.idx,
            label: { position: ref.labelPosition },
            lineStyle: { color: ref.color, type: ref.type, width: 1.1 },
          })),
        },
      },
      {
        name: NET_GEX_STRIKE_NAME,
        type: "line",
        yAxisIndex: 1,
        symbol: "circle",
        symbolSize: 3,
        connectNulls: false,
        triggerLineEvent: false,
        lineStyle: { color: MA60_COLOR, width: 1.3 },
        itemStyle: { color: MA60_COLOR },
        data: rows.map((r) =>
          gexPerOnePctYi(r.net_gex, headline?.spot ?? null, priceScale),
        ),
      },
    ],
  });
}
