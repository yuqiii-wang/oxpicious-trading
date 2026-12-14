/**
 * Side-balance ladder option builder — the Signal Rules Audit page's
 * buy/sell bias chart. One SERIES (a family's window | axis) at a time:
 * the x-axis is the ladder's RUNGS (every bar step either side sweeps,
 * tight → loose; the real param distances are collapsed so the rungs
 * read evenly), the bars are each side's FIRES with its bar at that
 * rung, the lines are each side's WALK-FORWARD edge on the right axis,
 * and a dashed level marks each side's SHIPPED total — the even bar is
 * where the thin side's ladder crosses the other side's dashed level.
 * Follows the ui-charts contract: `baseChartOption` preamble, theme via
 * the `mode` argument, colors from the chart-palette tokens.
 */
import type { EChartsOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import type { SignalSideBalanceRow } from "@shared/types";
import {
  axisColors,
  commonGrid,
  DOWN_COLOR,
  IV_BLUE,
  MA20_COLOR,
  UP_COLOR,
} from "@/theme/chart-palette";
import { barStepWord, fmtBp, fmtInt } from "./format";
import { loosenessKey, type SeriesLadder } from "./sideBalance";

export const BUY_FIRES = "Buy fires";
export const SELL_FIRES = "Sell fires";
export const BUY_EDGE = "Buy edge (walk-fwd)";
export const SELL_EDGE = "Sell edge (walk-fwd)";

/** A rung's standing — solid on the shipped grid, faded beyond it. */
type RungKind = "shipped" | "loosened" | "even";

export interface LadderRungs {
  /** Category per rung — the bar-step word ("3%", "2.5σ"). */
  words: string[];
  kinds: RungKind[];
  /** Per rung: that side's ladder row at the step, null when absent. */
  buy: Array<SignalSideBalanceRow | null>;
  sell: Array<SignalSideBalanceRow | null>;
  /** The rung index of the EVEN row, null when the sides never meet. */
  evenIndex: number | null;
}

/** The union of both sides' steps, tight → loose (the chart's rungs). */
export function ladderRungs(ladder: SeriesLadder): LadderRungs {
  const steps = [...new Set(ladder.rows.map((r) => r.bar_step))].sort(
    (a, b) => loosenessKey(a, ladder.loosen) - loosenessKey(b, ladder.loosen),
  );
  const pick = (rows: SignalSideBalanceRow[], step: number) =>
    rows.find((r) => r.bar_step === step) ?? null;
  const buy = steps.map((s) => pick(ladder.buy, s));
  const sell = steps.map((s) => pick(ladder.sell, s));
  const kinds = steps.map((_, i) => {
    const r = buy[i] ?? sell[i];
    return r?.is_even ? "even" : r?.is_shipped ? "shipped" : "loosened";
  });
  const evenIndex = kinds.indexOf("even");
  return {
    words: steps.map((s) => barStepWord(s, ladder.kind)),
    kinds,
    buy,
    sell,
    evenIndex: evenIndex >= 0 ? evenIndex : null,
  };
}

const fireBars = (
  rows: Array<SignalSideBalanceRow | null>,
  kinds: RungKind[],
  color: string,
  edgeColor: string,
): Array<{ value: number; itemStyle: Record<string, unknown> } | null> =>
  rows.map((r, i) =>
    r == null
      ? null
      : {
          value: r.n_fires_at_bar,
          itemStyle: {
            color,
            opacity: kinds[i] === "loosened" ? 0.28 : 0.85,
            ...(kinds[i] === "even"
              ? { borderColor: edgeColor, borderWidth: 1.5, borderType: "dashed" }
              : {}),
          },
        },
  );

const edgeLine = (
  rows: Array<SignalSideBalanceRow | null>,
): Array<number | null> =>
  rows.map((r) => (r == null ? null : r.edge_wf_at_bar_bp));

function sideLine(
  word: string,
  color: string,
  r: SignalSideBalanceRow | null,
): string {
  if (r == null) return `${word} — no rung here`;
  const standing = r.is_even
    ? "even bar (interpolated)"
    : r.is_shipped
      ? "shipped"
      : "loosened";
  return [
    `<b style='color:${color}'>${word}</b> ${fmtInt(r.n_fires_at_bar)} fires`
      + ` with this bar · ${standing}`,
    `&nbsp;&nbsp;this rung's own band — ${fmtInt(r.n_episodes)} episodes,`
      + ` ${fmtInt(r.n_cells_pass)}/${fmtInt(r.n_cells)} cells pass the gate`
      + ` · its walk-fwd edge ${fmtBp(r.edge_wf_bp)} (n ${fmtInt(r.n_wf)})`,
    `&nbsp;&nbsp;the side with its bar here — in-sample ${fmtBp(r.edge_at_bar_bp)}`
      + ` · ungated ${fmtBp(r.edge_ungated_at_bar_bp)}`
      + ` · walk-fwd ${fmtBp(r.edge_wf_at_bar_bp)}`
      + ` · beyond drift ${fmtBp(r.excess_wf_at_bar_bp)}`,
  ].join("<br/>");
}

export function buildSideBalanceOption(
  ladder: SeriesLadder,
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const rungs = ladderRungs(ladder);
  const buyLevel = ladder.shippedBuy?.n_fires_at_bar ?? null;
  const sellLevel = ladder.shippedSell?.n_fires_at_bar ?? null;

  return baseChartOption(mode, {
    legend: {
      data: [
        { name: BUY_FIRES, icon: "roundRect" },
        { name: SELL_FIRES, icon: "roundRect" },
        { name: BUY_EDGE, icon: "circle" },
        { name: SELL_EDGE, icon: "diamond" },
      ],
      top: 0,
      left: 0,
      itemWidth: 12,
      itemHeight: 8,
      textStyle: { fontSize: 10 },
    },
    grid: commonGrid({ left: 8, right: 8, top: 30, bottom: 4, containLabel: true }),
    tooltip: commonTooltip(mode, {
      trigger: "axis",
      axisPointer: { type: "line", lineStyle: { color: c.axisLineColor } },
      formatter: (params) => {
        const list = (Array.isArray(params) ? params : [params]) as {
          dataIndex?: number;
        }[];
        const i = list[0]?.dataIndex ?? 0;
        if (list.length === 0 || rungs.buy[i] == null && rungs.sell[i] == null) {
          return "";
        }
        return [
          `<b>bar ${rungs.words[i]}</b>${rungs.kinds[i] === "even" ? " — the even bar" : ""}`,
          sideLine("Buy", UP_COLOR, rungs.buy[i]),
          sideLine("Sell", DOWN_COLOR, rungs.sell[i]),
        ].join("<br/>");
      },
    }),
    xAxis: {
      type: "category",
      data: rungs.words,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisTick: { show: false },
      axisLabel: {
        interval: 0,
        fontSize: 10,
        color: c.textColor,
        formatter: (_v: string, i: number) =>
          i === rungs.evenIndex ? `{e|${rungs.words[i]}}` : `{n|${rungs.words[i]}}`,
        rich: {
          e: { color: c.textColor, fontWeight: 700, fontSize: 10 },
          n: { color: c.textColor, fontSize: 10 },
        },
      },
      splitLine: { show: false },
    },
    yAxis: [
      {
        type: "value",
        name: "fires",
        nameTextStyle: { color: c.textColor, fontSize: 9, align: "right" },
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: c.textColor, fontSize: 9 },
        splitLine: { lineStyle: { color: c.splitLineColor } },
      },
      {
        type: "value",
        name: "walk-fwd edge (bp)",
        nameTextStyle: { color: c.textColor, fontSize: 9, align: "right" },
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: c.textColor, fontSize: 9 },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        type: "bar",
        name: BUY_FIRES,
        data: fireBars(rungs.buy, rungs.kinds, UP_COLOR, c.textColor),
        // the SERIES color feeds the legend swatch (the per-rung items
        // carry the same color plus the shipped / faded / even styling)
        itemStyle: { color: UP_COLOR },
        barMaxWidth: 22,
        barGap: "25%",
        markLine: {
          silent: true,
          symbol: "none",
          data:
            buyLevel == null
              ? []
              : [
                  {
                    yAxis: buyLevel,
                    lineStyle: { color: UP_COLOR, type: "dashed", width: 1 },
                    label: {
                      formatter: `buy shipped ${fmtInt(buyLevel)}`,
                      position: "insideStartTop",
                      color: UP_COLOR,
                      fontSize: 9,
                    },
                  },
                ],
        },
      },
      {
        type: "bar",
        name: SELL_FIRES,
        data: fireBars(rungs.sell, rungs.kinds, DOWN_COLOR, c.textColor),
        itemStyle: { color: DOWN_COLOR },
        barMaxWidth: 22,
        markLine: {
          silent: true,
          symbol: "none",
          data:
            sellLevel == null
              ? []
              : [
                  {
                    yAxis: sellLevel,
                    lineStyle: { color: DOWN_COLOR, type: "dashed", width: 1 },
                    label: {
                      formatter: `sell shipped ${fmtInt(sellLevel)}`,
                      position: "insideStartBottom",
                      color: DOWN_COLOR,
                      fontSize: 9,
                    },
                  },
                ],
        },
      },
      {
        type: "line",
        name: BUY_EDGE,
        yAxisIndex: 1,
        data: edgeLine(rungs.buy),
        showSymbol: true,
        symbolSize: 5,
        symbol: "circle",
        lineStyle: { color: IV_BLUE, width: 1.5 },
        itemStyle: { color: IV_BLUE },
        markLine: {
          silent: true,
          symbol: "none",
          data: [
            {
              yAxis: 0,
              lineStyle: { color: c.axisLineColor, width: 1 },
              label: { show: false },
            },
          ],
        },
      },
      {
        type: "line",
        name: SELL_EDGE,
        yAxisIndex: 1,
        data: edgeLine(rungs.sell),
        showSymbol: true,
        symbolSize: 5,
        symbol: "diamond",
        lineStyle: { color: MA20_COLOR, width: 1.5 },
        itemStyle: { color: MA20_COLOR },
      },
    ],
  });
}
