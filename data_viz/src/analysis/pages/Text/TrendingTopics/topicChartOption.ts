/**
 * Trending Topics chart options — the two charts of the page's panel
 * (text.news_topic_presence, built by text.news_topics; 2026-12-13):
 *   1 Topic presence ↔ underlying move
 *                     one topic's daily article count as bars colored by
 *                     its trend level, the trailing-60d baseline, and the
 *                     underlying's LIVE same-day return — the SAME-DAY
 *                     mapping the panel measures (the slider rides here)
 *   2 Evidence ladder  what an increment of a given size meant for the
 *                     underlying's move (buckets of z; the mean absolute
 *                     move and how often it reached the big-move size)
 * Every builder returns a COMPLETE option (EChart applies notMerge).
 */
import React from "react";
import type { EChartsOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import { categoryAxis, valueAxis } from "@/shared/charts/axes";
import {
  DIVIDEND_COLOR,
  MA5_COLOR,
  MA20_COLOR,
  NEUTRAL_FILL,
  PALETTE_HI,
  SPOT_COLOR,
  TRIGGER_STREAK_COLOR,
  axisColors,
  commonDataZoom,
  commonGrid,
} from "@/theme/chart-palette";
import {
  escapeTooltipText,
  renderReactElement,
  tooltipComponents,
} from "@/lib/react-tooltip-renderer";
import type {
  NewsTopicLadderRow,
  NewsTopicSeriesRow,
} from "@shared/types";
import {
  BIG_MOVE,
  LEVEL_LABEL,
  TREND_LEVEL,
  fmtNum,
  fmtPct,
  fmtVersusBaseline,
  ladderBinLabel,
  talkLean,
} from "./topicFormat";

/** Perf flags for a dense line series (see the module perf contract). */
const LINE_PERF = {
  sampling: "lttb",
  triggerLineEvent: false,
} as const;

/** The bar color of a trend level — gray for an ordinary day, then
 *  gold → orange → purple across the panel's three trending rungs (three
 *  hues apart: an amber next to an orange does not separate at bar width).
 *  The page's ONE rung color: chart 1's bars and chart 3's trending-day
 *  dots on the close trend. */
export function levelColor(level: number): string {
  switch (level) {
    case TREND_LEVEL.elevated: return DIVIDEND_COLOR;
    case TREND_LEVEL.burst: return SPOT_COLOR;
    case TREND_LEVEL.strong: return TRIGGER_STREAK_COLOR;
    default: return NEUTRAL_FILL;
  }
}

interface TipParam {
  dataIndex?: number;
  axisValue?: string | number;
}

const Header = tooltipComponents.Header;

/** One tooltip line; every child of the tooltip list carries a key (the
 *  renderer walks the children array like React does). */
function tipRow(
  key: string,
  label: string,
  value: string,
  valueStyle?: React.CSSProperties,
) {
  return React.createElement(
    "div",
    { key, style: { display: "flex", justifyContent: "space-between", gap: 12 } },
    React.createElement("span", { style: { opacity: 0.75 } }, label),
    React.createElement("b", { style: valueStyle }, value),
  );
}

// ---------------------------------------------------------------------------
// Chart 1 — TOPIC PRESENCE ↔ UNDERLYING MOVE (carries the time slider)
// ---------------------------------------------------------------------------

export const ARTICLES_SERIES = "Articles";
export const BASELINE_SERIES = "Baseline (60d)";
// short: the legend shares its top-right corner with the right axis's name,
// and a long label wraps onto a second line over it
export const MOVE_SERIES = "Same-day move";

export function buildTopicOption(
  rows: NewsTopicSeriesRow[],
  mode: ThemeMode,
  /** The day the trending table speaks for — a silent marker line. */
  pinnedDate: string | null = null,
): EChartsOption {
  const c = axisColors(mode);
  // the tooltip reads its row by the hovered DATE (the category axis's
  // value) — never by dataIndex: the zoom filters the series, which shifts
  // a series index, while the axis keeps the whole day list
  const rowByDate = new Map(rows.map((r) => [r.date, r]));
  // the default window: the trailing half-year of trading days — narrow
  // enough that the date strip below (one dot per trading day with
  // trending topics, windowed by this slider) shows its days apart
  // (EChart keeps the live viewport across later rebuilds)
  const WINDOW_ROWS = 130;
  const zoomStart = rows.length > WINDOW_ROWS
    ? 100 * (1 - WINDOW_ROWS / rows.length)
    : 0;
  return baseChartOption(mode, {
    legend: { data: [ARTICLES_SERIES, BASELINE_SERIES, MOVE_SERIES], top: 0 },
    tooltip: commonTooltip(mode, {
      formatter: (params: unknown) => {
        const arr = (Array.isArray(params) ? params : [params]) as TipParam[];
        const r = arr[0]?.axisValue != null
          ? rowByDate.get(String(arr[0].axisValue))
          : undefined;
        if (r == null) return "";
        const lean = talkLean(r.n_up_articles, r.n_dn_articles);
        // a zero row without an increment = an UNCOVERED day (the ledger
        // holds every trading day; no digested articles arrived)
        const uncovered = r.n_articles === 0 && r.z == null && r.base_articles != null;
        const children: React.ReactNode[] = [
          React.createElement(Header, { key: "date" }, r.date),
          uncovered
            ? tipRow("articles", "uncovered day", "no digested articles arrived")
            : tipRow(
                "articles",
                // an ordinary day carries no rung prefix ("None ·" reads like a state)
                `${r.trend_level === TREND_LEVEL.none ? "" : `${LEVEL_LABEL[r.trend_level] ?? ""} · `}articles`,
                escapeTooltipText(fmtVersusBaseline(r.n_articles, r.base_articles)),
              ),
          tipRow("z", "presence increment z", uncovered ? "—" : fmtNum(r.z, 2)),
          tipRow("move", "underlying · same-day move", fmtPct(r.ret)),
          tipRow("next", "next-day move", fmtPct(r.ret_next)),
        ];
        if (r.n_up_articles != null && r.n_dn_articles != null) {
          children.push(tipRow(
            "talk",
            "talk ↑ sharp-up · ↓ sharp-down",
            `${r.n_up_articles} · ${r.n_dn_articles}`
              + (lean === "mixed" ? " · mixed" : lean == null ? "" : ` · leans ${lean}`),
          ));
        }
        return renderReactElement(
          React.createElement(React.Fragment, null, children));
      },
    }),
    // bottom: the date labels sit BETWEEN the plot and the slider (bottom 6,
    // height 18) — at the siblings' 30 they land under the slider's track
    // top: the legend row and the right axis's name each need their own line
    grid: { ...commonGrid({ left: 52, right: 56 }), top: 54, bottom: 48 },
    // filterMode "filter" (the kit default is "none"): BOTH axes follow the
    // window — a whole-history axis would stretch to the 2020 crashes and
    // the 2024 attention spikes, flattening the year on screen
    dataZoom: commonDataZoom({ xAxisIndex: 0, filterMode: "filter" }, zoomStart, 100),
    xAxis: categoryAxis(rows.map((r) => r.date), c),
    yAxis: [
      { ...valueAxis(c, "articles"), minInterval: 1 },
      { ...valueAxis(c, "move %"), scale: true, splitLine: { show: false } },
    ],
    series: [
      {
        name: ARTICLES_SERIES, type: "bar", yAxisIndex: 0,
        color: NEUTRAL_FILL,
        data: rows.map((r) => ({
          value: r.n_articles,
          itemStyle: { color: levelColor(r.trend_level) },
        })),
        barMaxWidth: 6,
        ...(pinnedDate != null && rows.some((r) => r.date === pinnedDate)
          ? {
              markLine: {
                silent: true,
                symbol: "none",
                data: [{ xAxis: pinnedDate }],
                lineStyle: { color: c.axisLineColor, type: "dotted", width: 1.5 },
                label: {
                  show: true, position: "insideEndTop", color: c.textColor, fontSize: 9,
                  formatter: "table day",
                },
              },
            }
          : {}),
      },
      {
        name: BASELINE_SERIES, type: "line", yAxisIndex: 0,
        data: rows.map((r) => r.base_articles),
        symbol: "none",
        lineStyle: { type: "dashed", color: MA5_COLOR, width: 1 },
        silent: true,
        ...LINE_PERF,
      },
      {
        name: MOVE_SERIES, type: "line", yAxisIndex: 1,
        data: rows.map((r) => (r.ret == null ? null : r.ret * 100)),
        symbol: "none", lineStyle: { color: PALETTE_HI, width: 1.2 },
        connectNulls: true,
        ...LINE_PERF,
      },
    ],
  });
}

// ---------------------------------------------------------------------------
// Chart 2 — EVIDENCE LADDER
// ---------------------------------------------------------------------------

export const LADDER_MOVE_SERIES = "Mean |move|";
export const LADDER_BIG_SERIES = `Moves ≥ ${Math.round(BIG_MOVE * 100)}%`;

export function buildLadderOption(
  rows: NewsTopicLadderRow[],
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const tipRows = rows;
  return baseChartOption(mode, {
    legend: { data: [LADDER_MOVE_SERIES, LADDER_BIG_SERIES], top: 0 },
    tooltip: commonTooltip(mode, {
      axisPointer: { type: "shadow" },
      formatter: (params: unknown) => {
        const arr = (Array.isArray(params) ? params : [params]) as TipParam[];
        const r = tipRows[arr[0]?.dataIndex ?? -1];
        if (r == null) return "";
        return renderReactElement(React.createElement(React.Fragment, null, [
          React.createElement(Header, { key: "bin" },
            `presence increment ${ladderBinLabel(r.bin)}`),
          tipRow("n", "topic-days", r.n.toLocaleString("en-US")),
          tipRow("abs", "mean |move|", `${fmtNum(r.mean_abs_ret, 2)}%`),
          tipRow("big", `moves ≥ ${Math.round(BIG_MOVE * 100)}%`,
            `${fmtNum(r.p_big, 1)}% of days`),
          tipRow("signed", "mean signed move",
            r.mean_ret == null ? "—"
              : `${r.mean_ret > 0 ? "+" : ""}${r.mean_ret.toFixed(2)}%`),
        ]));
      },
    }),
    grid: { ...commonGrid({ left: 52, right: 56 }), top: 46, bottom: 30 },
    xAxis: categoryAxis(rows.map((r) => ladderBinLabel(r.bin)), c, {
      axisLabel: { color: c.textColor, fontSize: 9, interval: 0 },
    }),
    yAxis: [
      { ...valueAxis(c, "move %"), min: 0 },
      { ...valueAxis(c, "% of days"), min: 0, max: 100, splitLine: { show: false } },
    ],
    series: [
      {
        name: LADDER_MOVE_SERIES, type: "bar", yAxisIndex: 0,
        data: rows.map((r) => r.mean_abs_ret),
        itemStyle: { color: PALETTE_HI },
        barMaxWidth: 36,
        label: {
          show: true, position: "top", color: c.textColor, fontSize: 9,
          formatter: (p: { value: unknown }) =>
            (typeof p.value === "number" ? `${p.value.toFixed(2)}%` : ""),
        },
      },
      {
        name: LADDER_BIG_SERIES, type: "line", yAxisIndex: 1,
        data: rows.map((r) => r.p_big),
        symbol: "circle", symbolSize: 6,
        lineStyle: { color: MA20_COLOR, width: 1.6 },
        itemStyle: { color: MA20_COLOR },
      },
    ],
  });
}
