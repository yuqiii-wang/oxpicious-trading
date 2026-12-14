/**
 * Channel exposure option (外盘传导渠道) — WHICH US / global overnight move
 * carries into one index: each driver's corr with the index's OPEN gap,
 * its OWN link with the gap beyond the S&P 500 (the partial corr: what is
 * left of the simple corr once the S&P 500 night is partialed out — the
 * S&P 500 row has none, it is the reference), and its corr with the
 * close-to-close return. The row label carries the own link and in how
 * many of the index's half-years it tested significant at the right sign
 * ("13/14 sig."): a channel keeps a significant link nearly everywhere,
 * an episode in a few — the sign alone does not separate them (an own
 * link this small flips on noise). ECharts draws the first category at
 * the BOTTOM — the order is reversed for a top-down read, the S&P 500
 * first. Every value is the stored one — nothing is derived here.
 */
import type { BarSeriesOption, EChartsOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import type { MacroChannelExposure } from "@shared/types";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import {
  MUTED_PALETTE,
  PALETTE_HI,
  axisColors,
  commonGrid,
} from "@/theme/chart-palette";
import { CHANNEL_LABELS, fmtCorr, fmtSigned, type ChannelDriver } from "../constants";

const ORDER: readonly ChannelDriver[] = ["spx", "ixic", "dxy", "us10", "gc", "btc"];

export const CHANNEL_OPEN_SERIES = "Corr with the open gap";
export const CHANNEL_OWN_SERIES = "… beyond the S&P 500";
export const CHANNEL_CLOSE_SERIES = "Corr with the close";

/** The driver's own link with the open gap: the partial corr beyond the
 *  S&P 500; the S&P 500 row's own link is its simple corr. */
export function ownGapLink(c: MacroChannelExposure): number | null {
  return c.gap_corr_own ?? c.gap_corr;
}

/** The row label: the driver, its own link with the open gap, and the
 *  half-years in which that link was significant at the right sign. */
export function channelRowLabel(c: MacroChannelExposure): string {
  const name = CHANNEL_LABELS[c.driver] ?? c.driver;
  if (c.halves == null || c.halves_sig == null || c.halves <= 0) return name;
  const own = c.driver === "spx" ? "" : ` · ${fmtCorr(ownGapLink(c))}`;
  return `${name}${own} · ${c.halves_sig}/${c.halves} sig.`;
}

export function buildChannelsOption(
  channels: MacroChannelExposure[],
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const ordered = ORDER
    .map((driver) => channels.find((ch) => ch.driver === driver))
    .filter((ch): ch is MacroChannelExposure => ch != null)
    .reverse();
  const bar = (
    name: string,
    color: string,
    opacity: number,
    data: (number | null)[],
  ): BarSeriesOption => ({
    type: "bar",
    name,
    data,
    barMaxWidth: 9,
    itemStyle: { color, opacity },
    emphasis: { focus: "series" },
    tooltip: { valueFormatter: (v: unknown) => fmtCorr(v) },
  });
  return baseChartOption(mode, {
    grid: commonGrid({ bottom: 24, right: 24, left: 196 }),
    tooltip: commonTooltip(mode, {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      formatter: (params: unknown) => {
        const list = Array.isArray(params) ? params : [params];
        const head = list[0] as { dataIndex?: number } | undefined;
        const ch = head?.dataIndex == null ? undefined : ordered[head.dataIndex];
        if (ch == null) return "";
        const own = ch.driver === "spx"
          ? "— (the reference night)"
          : `${fmtCorr(ch.gap_corr_own)} of ${fmtCorr(ch.gap_corr)}`;
        const tally = ch.halves == null || ch.halves_sig == null || ch.halves_same_sign == null
          ? "—"
          : `significant at the right sign in ${ch.halves_sig} of ${ch.halves} half-years`
            + ` · same sign in ${ch.halves_same_sign}`;
        return [
          `<b>${CHANNEL_LABELS[ch.driver]} · ${ch.n} nights</b>`,
          `${CHANNEL_OPEN_SERIES}: ${fmtCorr(ch.gap_corr)} (slope ${fmtSigned(ch.gap_beta, 3)})`,
          `own link beyond the S&P 500: ${own}`,
          `${CHANNEL_CLOSE_SERIES}: ${fmtCorr(ch.close_corr)}`,
          `own link: ${tally}`,
        ].join("<br/>");
      },
    }),
    legend: { data: [CHANNEL_OPEN_SERIES, CHANNEL_OWN_SERIES, CHANNEL_CLOSE_SERIES], right: 64 },
    xAxis: {
      type: "value",
      scale: true,
      axisLabel: { color: c.textColor, fontSize: 9 },
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    yAxis: {
      type: "category",
      data: ordered.map((ch) => channelRowLabel(ch)),
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9 },
    },
    series: [
      {
        ...bar(CHANNEL_OPEN_SERIES, PALETTE_HI, 0.85,
          ordered.map((ch) => ch.gap_corr)),
        markLine: {
          silent: true,
          symbol: "none",
          lineStyle: { color: c.axisLineColor, type: "solid", width: 1 },
          label: { show: false },
          data: [{ xAxis: 0 }],
        },
      },
      // the S&P 500 row is the reference: no own link beyond itself
      bar(CHANNEL_OWN_SERIES, PALETTE_HI, 0.38, ordered.map((ch) => ch.gap_corr_own)),
      bar(CHANNEL_CLOSE_SERIES, MUTED_PALETTE[1], 0.85, ordered.map((ch) => ch.close_corr)),
    ],
  });
}
