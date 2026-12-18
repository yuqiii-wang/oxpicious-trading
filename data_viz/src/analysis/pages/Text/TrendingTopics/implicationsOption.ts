/**
 * The Trending Topics page's third and fourth charts: the EVENT-ALIGNED
 * price paths around one topic's trending days (the 2026-12-14 studies'
 * implications reading) and the underlying's own CLOSE TREND they read
 * off.
 *
 * CHART 3 — the paths. X = trading-day offset from the trending day
 * (T−60 … T0 … T+252 — the four mov_ave windows dotted on the axis), Y =
 * the underlying's close curve rebased to 100 on the trending day (a
 * value is the curve's close on the offset day over its close on that
 * day — never a chain of daily changes). Three layers: the trending
 * days' AVERAGE path (bold), the ALL-DAYS baseline (dashed — the same
 * rebasing anchored at every measured day: what the security does after
 * a day without a trending reading), and the individual EPISODES (thin,
 * page-toggled). The T0 column's tooltip lists the episodes (date ·
 * rung · z · position in the year range · forward return); the horizon
 * columns add the events-vs-all-days stats; every other column names
 * the DATES it aggregates — one per event, mapped here in the UI off
 * the trend axis.
 *
 * CHART 4 — the close trend. X = the trading day (the topic's first
 * measured day … the underlying's latest close), Y = the close (the
 * code-trend curve the paths read off), with every trending day dotted
 * on it by rung: where on the price's own history the episodes the
 * paths chart averages sit.
 *
 * TWO CHARTS, ONE MAPPED POINTER (user-directed 2026-12-14 "do tooltip
 * tick mapping … show both tooltip in both chart even on T+<num days>,
 * do UI calculation to show the mapped date tooltip"): the two x axes
 * measure different things (an offset against a date) and one ECharts
 * instance cannot hold two tooltips, so the grids are two sibling
 * charts and the page syncs their pointers through syncTipTo with the
 * index mapping built here (buildImpTipMaps): hovering a T±n column
 * shows the paths' tooltip AND the trend's at the mapped date (the
 * LATEST event's T±n day), and hovering a trend day shows the trend's
 * tooltip AND the paths' at the column that day sits at (its offset
 * from the latest trending day whose window covers it). One column
 * aggregates MANY dates (one per event) and one day sits at many
 * columns (one per event window) — the pointer picks the latest event,
 * the tooltips name the rest: the paths' tooltip lists every event's
 * mapped date, the trend's tooltip names its paths column and the
 * avg/baseline reading there. The mapping is pure UI arithmetic over
 * the response (no API change): event date → trend slot, slot ± offset.
 */
import React from "react";
import type { EChartsOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import { valueAxis } from "@/shared/charts/axes";
import {
  MA5_COLOR,
  MA252_COLOR,
  NEUTRAL_FILL,
  PALETTE_HI,
  axisColors,
  commonDataZoom,
  commonGrid,
} from "@/theme/chart-palette";
import {
  renderReactElement,
  tooltipComponents,
} from "@/lib/react-tooltip-renderer";
import type { NewsTopicImplicationsResponse } from "@shared/types";
import { LEVEL_LABEL, fmtNum, fmtPct } from "./topicFormat";
import { levelColor } from "./topicChartOption";

/** Perf flags for a dense line series (see topicChartOption). */
const LINE_PERF = {
  sampling: "lttb",
  triggerLineEvent: false,
} as const;

export const IMP_AVG_SERIES = "Trending days (avg)";
export const IMP_BASE_SERIES = "All days (baseline)";
export const IMP_EPISODE_SERIES = "Episodes";
/** The underlying's close trend — the code-trend curve (chart 4). */
export const IMP_CLOSE_SERIES = "Close trend";
/** The trending days dotted ON the close trend (off the legend: the dots
 *  ride the curve, never toggled apart from it). */
export const IMP_CLOSE_DAYS_SERIES = "Trending days";

/** Episode roster lines in the T0 tooltip before it folds. */
const ROSTER_MAX = 12;

/** Dates named per T±n column before the row folds ("+k more"). */
const MAPPED_MAX = 4;

/** The two charts' px geometry — pairs with the page's heights (paths
 *  280: legend row, paths grid, the x labels above the kit's slider at
 *  bottom 6/height 18; trend 210). */
const GRID_LEFT = 52;
const GRID_RIGHT = 24;
const PATHS_TOP = 34;
const PATHS_BOTTOM = 46;
const TREND_TOP = 24;
const TREND_BOTTOM = 34;

interface TipParam {
  dataIndex?: number;
  seriesName?: string;
  axisValue?: string | number;
}

const Header = tooltipComponents.Header;

/** One tooltip line; every child carries a key (the renderer walks the
 *  children array like React does). */
function tipRow(key: string, label: string, value: string) {
  return React.createElement(
    "div",
    { key, style: { display: "flex", justifyContent: "space-between", gap: 12 } },
    React.createElement("span", { style: { opacity: 0.75 } }, label),
    React.createElement("b", null, value),
  );
}

/** A close price with its thousands separators ("3,912.35"); "—" when
 *  the day has no bar. */
function fmtClose(v: number | null | undefined): string {
  if (v == null || !Number.isFinite(v)) return "—";
  return v.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

/** The offset column's word: T0 / T−n / T+n. */
function offsetWord(o: number): string {
  return o === 0 ? "T0" : o < 0 ? `T${o}` : `T+${o}`;
}

/** An event with its slot on the trend axis (only days the underlying
 *  prices — an event off the trend axis carries no mapped date). */
interface TrendEventSlot {
  date: string;
  slot: number;
  trend_level: number;
}

/** The events' slots on the trend axis, ascending (data.events already
 *  is). Shared by the pointer mapping and the tooltips' mapped rows so
 *  both name the same dates. */
function eventsOnTrend(data: NewsTopicImplicationsResponse): TrendEventSlot[] {
  const slotByDate = new Map(data.trend.dates.map((d, i) => [d, i] as const));
  const out: TrendEventSlot[] = [];
  for (const e of data.events) {
    const slot = slotByDate.get(e.date);
    if (slot != null) out.push({ date: e.date, slot, trend_level: e.trend_level });
  }
  return out;
}

/** Every event's date at the hovered offset — the T±n column's dates
 *  (a column aggregates one point per event; days off the trend axis
 *  drop). Ascending. */
function mappedDatesAtOffset(
  data: NewsTopicImplicationsResponse,
  offset: number,
): string[] {
  const slotByDate = new Map(data.trend.dates.map((d, i) => [d, i] as const));
  const dates: string[] = [];
  for (const e of data.events) {
    const slot = slotByDate.get(e.date);
    const idx = slot == null ? null : slot + offset;
    if (idx != null && idx >= 0 && idx < data.trend.dates.length) {
      dates.push(data.trend.dates[idx]);
    }
  }
  return dates;
}

/** The pointer mapping the page feeds syncTipTo: a category index of
 *  one chart → the category index of the other. NULL = no counterpart
 *  at that position (syncTipTo hides the sibling). */
export interface ImpTipMaps {
  /** A paths column (the offsets array's index) → the trend index of
   *  the mapped date: the LATEST event's T±n day (a column aggregates
   *  one point per event; the paths tooltip names the rest). */
  slotToTrendIndex: (slot: number) => number | null;
  /** A trend index (a trading day) → the paths column that day sits
   *  at: its offset from the LATEST trending day whose window covers
   *  it (−lookback … +max horizon; the trend tooltip names the event). */
  trendIndexToSlot: (index: number) => number | null;
}

export function buildImpTipMaps(
  data: NewsTopicImplicationsResponse,
): ImpTipMaps {
  const evts = eventsOnTrend(data);
  const nDates = data.trend.dates.length;
  const { lookback } = data;
  const maxOffset = data.offsets[data.offsets.length - 1] ?? 0;
  return {
    slotToTrendIndex: (slot) => {
      if (!Number.isInteger(slot) || slot < 0 || slot >= data.offsets.length) {
        return null;
      }
      const n = data.offsets[slot];
      for (let k = evts.length - 1; k >= 0; k--) {
        const idx = evts[k].slot + n;
        if (idx >= 0 && idx < nDates) return idx;
      }
      return null;
    },
    trendIndexToSlot: (index) => {
      if (!Number.isInteger(index) || index < 0 || index >= nDates) return null;
      for (let k = evts.length - 1; k >= 0; k--) {
        const n = index - evts[k].slot;
        if (n >= -lookback && n <= maxOffset) return n + lookback;
      }
      return null;
    },
  };
}

/** buildImpPathsOption — chart 3, the event-aligned paths (the T±n
 *  columns, the avg + baseline + episodes layers, the T0 roster and the
 *  horizon stats, the horizons' dotted verticals and the lookback
 *  shading). Carries the page's ONE dataZoom slider of the pair. */
export function buildImpPathsOption(
  data: NewsTopicImplicationsResponse,
  mode: ThemeMode,
  showEpisodes: boolean,
): EChartsOption {
  const c = axisColors(mode);
  const { offsets, average, baseline, n_at_offset: nAt } = data;
  const lookback = data.lookback;
  const slotOf = (o: number): number => o + lookback;

  const categories = offsets.map((o) => offsetWord(o));
  const labelSet = new Set([-lookback, 0, ...data.horizons]);

  // one series carries every episode: the paths concatenated with null
  // separators (the line breaks at each null — separate polylines)
  const episodeData: Array<number | null> = [];
  if (showEpisodes) {
    for (const ep of data.episodes) episodeData.push(...ep.values, null);
  }

  const statsByHorizon = new Map(data.stats.map((s) => [s.horizon, s]));

  return baseChartOption(mode, {
    legend: { data: [IMP_AVG_SERIES, IMP_BASE_SERIES], top: 0 },
    tooltip: commonTooltip(mode, {
      formatter: (params: unknown) => {
        const arr = (Array.isArray(params) ? params : [params]) as TipParam[];
        const head = arr[0];
        if (head == null) return "";
        const slot = head.dataIndex ?? -1;
        if (slot < 0 || slot >= offsets.length) return "";
        const offset = offsets[slot];
        const children: React.ReactNode[] = [
          React.createElement(Header, { key: "offset" },
            offset === 0
              ? `T0 — the trending day (${data.events.length} events)`
              : offset < 0
                ? `T${offset} · ${-offset} trading days before`
                : `T+${offset} · ${offset} trading days after`),
          tipRow("avg", IMP_AVG_SERIES, fmtNum(average[slot], 2)),
          tipRow("base", IMP_BASE_SERIES, fmtNum(baseline[slot], 2)),
          tipRow("n", "events contributing", String(nAt[slot] ?? 0)),
        ];
        // the column's dates — one per event, the mapped tooltip's
        // arithmetic (T0's roster below names them with their stats)
        if (offset !== 0) {
          const dates = mappedDatesAtOffset(data, offset);
          if (dates.length > 0) {
            children.push(tipRow(
              "maps",
              "maps to",
              dates.slice(0, MAPPED_MAX).join(" · ")
                + (dates.length > MAPPED_MAX
                  ? ` +${dates.length - MAPPED_MAX} more`
                  : ""),
            ));
          }
        }
        const stat = statsByHorizon.get(offset);
        if (stat != null) {
          children.push(tipRow(
            "stat",
            "events vs all days (mean)",
            `${fmtPct(stat.mean_event_ret)} vs ${fmtPct(stat.mean_baseline_ret)}`,
          ));
          children.push(tipRow(
            "excess", "excess",
            `${fmtPct(stat.excess)} · up ${fmtNum(stat.hit_up_event, 0)}% vs `
              + `${fmtNum(stat.hit_up_baseline, 0)}% · n ${stat.n_events}`,
          ));
        }
        if (offset === 0) {
          const roster = data.events.slice(0, ROSTER_MAX);
          for (const e of roster) {
            children.push(React.createElement(
              "div",
              { key: `ev-${e.date}`, style: {
                marginTop: 3, fontSize: 11, opacity: 0.9,
                borderTop: "1px solid rgba(128,128,128,0.25)", paddingTop: 3,
              } },
              React.createElement("b", null, e.date),
              ` · ${LEVEL_LABEL[e.trend_level] ?? e.trend_level}`
                + ` · z ${fmtNum(e.z, 1)}`
                + ` · year-range ${fmtNum(
                    e.range_pos_252d == null ? null : e.range_pos_252d * 100, 0)}%`
                + ` · fwd 20d ${fmtPct(e.fwd_20d)}`,
            ));
          }
          if (data.events.length > roster.length) {
            children.push(React.createElement(
              "div",
              { key: "ev-more", style: { marginTop: 2, opacity: 0.7 } },
              `+${data.events.length - roster.length} earlier events`,
            ));
          }
        }
        return renderReactElement(React.createElement(React.Fragment, null, children));
      },
    }),
    grid: commonGrid({ left: GRID_LEFT, right: GRID_RIGHT, top: PATHS_TOP, bottom: PATHS_BOTTOM }),
    dataZoom: commonDataZoom(),
    xAxis: {
      type: "category",
      data: categories,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisTick: { show: false },
      axisLabel: {
        color: c.textColor,
        fontSize: 9,
        interval: (index: number) => labelSet.has(offsets[index]),
      },
      splitLine: { show: false },
    },
    yAxis: { ...valueAxis(c, "rebased close"), scale: true },
    series: [
      {
        name: IMP_BASE_SERIES, type: "line",
        data: baseline,
        symbol: "none",
        lineStyle: { type: "dashed", color: MA5_COLOR, width: 1 },
        silent: true,
        ...LINE_PERF,
      },
      {
        name: IMP_EPISODE_SERIES, type: "line",
        data: episodeData,
        symbol: "none",
        lineStyle: { color: NEUTRAL_FILL, width: 0.8, opacity: 0.45 },
        silent: true,
        tooltip: { show: false },
        ...LINE_PERF,
      },
      {
        name: IMP_AVG_SERIES, type: "line",
        data: average,
        symbol: "none",
        lineStyle: { color: PALETTE_HI, width: 2.2 },
        itemStyle: { color: PALETTE_HI },
        emphasis: { focus: "series" },
        z: 3,
        ...LINE_PERF,
        markLine: {
          silent: true,
          symbol: "none",
          data: [
            // the trending day itself — the paths' hinge
            {
              xAxis: slotOf(0),
              lineStyle: { color: c.axisLineColor, type: "dotted", width: 1.5 },
              label: { show: false },
            },
            // the four forward horizons
            ...data.horizons.map((h) => ({
              xAxis: slotOf(h),
              lineStyle: { color: c.axisLineColor, type: "dotted", width: 1 },
              label: {
                show: true, position: "insideEndTop" as const,
                color: c.textColor, fontSize: 9,
                // a markLine label turns to follow its line — a vertical
                // line would stack "20d" sideways
                rotate: 0,
                formatter: `${h}d`,
              },
            })),
            // the rebasing level
            {
              yAxis: 100,
              lineStyle: { color: c.axisLineColor, type: "dashed", width: 1 },
              label: { show: false },
            },
          ],
        },
        markArea: {
          silent: true,
          itemStyle: { color: c.splitLineColor, opacity: 0.55 },
          label: {
            show: true, position: "insideTop", color: c.textColor, fontSize: 9,
            formatter: "lookback",
          },
          data: [[
            { xAxis: slotOf(-lookback) },
            { xAxis: slotOf(0) },
          ]] as [[{ xAxis: number }, { xAxis: number }]],
        },
      },
    ],
  });
}

/** buildImpTrendOption — chart 4, the underlying's own close trend by
 *  trading day (the code-trend curve the paths read off) with every
 *  trending day dotted on it by rung. No slider of its own: the pair's
 *  window is the paths chart's. The tooltip names the hovered day's
 *  paths column (its offset from the latest trending day covering it)
 *  and the avg/baseline reading there. */
export function buildImpTrendOption(
  data: NewsTopicImplicationsResponse,
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const trend = data.trend;
  const slotByDate = new Map(trend.dates.map((d, i) => [d, i] as const));
  const eventByDate = new Map(data.events.map((e) => [e.date, e]));
  const evts = eventsOnTrend(data);
  const maxOffset = data.offsets[data.offsets.length - 1] ?? 0;
  const dayDots = data.events.flatMap((e) => {
    const slot = slotByDate.get(e.date);
    const close = slot == null ? null : trend.close[slot];
    return slot == null || close == null
      ? []
      : [{ value: [slot, close], itemStyle: { color: levelColor(e.trend_level) } }];
  });

  /** The trend's tooltip: the trading day's close, its trending-day
   *  reading when one sits there, and the day's paths column — the
   *  mapped tick the paths chart's tooltip rides to. */
  const trendTip = (date: string): string => {
    const slot = slotByDate.get(date);
    if (slot == null) return "";
    const event = eventByDate.get(date);
    const children: React.ReactNode[] = [
      React.createElement(Header, { key: "date" }, date),
      tipRow(
        "close",
        trend.rebased ? `close · mean of ${trend.n_curves} (first day = 100)` : "close",
        fmtClose(trend.close[slot]),
      ),
    ];
    if (event != null) {
      children.push(tipRow(
        "day",
        "trending day",
        `${LEVEL_LABEL[event.trend_level] ?? event.trend_level} · z ${fmtNum(event.z, 1)}`,
      ));
      children.push(tipRow("fwd", "fwd 20d", fmtPct(event.fwd_20d)));
    } else {
      // the mapped paths column: this day's offset from the latest
      // trending day whose window covers it (T0 days already carry the
      // trending-day row above)
      for (let k = evts.length - 1; k >= 0; k--) {
        const ev = evts[k];
        const n = slot - ev.slot;
        if (n >= -data.lookback && n <= maxOffset) {
          if (n !== 0) {
            children.push(tipRow(
              "col",
              "paths column",
              `${offsetWord(n)} · ${n < 0 ? "before" : "after"} ${ev.date}`
                + ` (${LEVEL_LABEL[ev.trend_level] ?? ev.trend_level})`,
            ));
            const pathSlot = n + data.lookback;
            const avg = data.average[pathSlot];
            const base = data.baseline[pathSlot];
            if (avg != null || base != null) {
              children.push(tipRow(
                "pathavg",
                "avg / baseline path",
                `${fmtNum(avg, 2)} / ${fmtNum(base, 2)}`,
              ));
            }
          }
          break;
        }
      }
    }
    return renderReactElement(React.createElement(React.Fragment, null, children));
  };

  return baseChartOption(mode, {
    legend: null,
    tooltip: commonTooltip(mode, {
      formatter: (params: unknown) => {
        const arr = (Array.isArray(params) ? params : [params]) as TipParam[];
        const head = arr[0];
        if (head == null) return "";
        // the day reads off the hovered DATE (the category axis's value)
        // — the dot series' dataIndex is its own, not the day's
        if (head.seriesName === IMP_CLOSE_SERIES
          || head.seriesName === IMP_CLOSE_DAYS_SERIES) {
          return trendTip(String(head.axisValue));
        }
        return "";
      },
    }),
    grid: commonGrid({ left: GRID_LEFT, right: GRID_RIGHT, top: TREND_TOP, bottom: TREND_BOTTOM }),
    xAxis: {
      type: "category",
      data: trend.dates,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisTick: { show: false },
      axisLabel: { color: c.textColor, fontSize: 9 },
      splitLine: { show: false },
    },
    yAxis: { ...valueAxis(c, ""), scale: true, splitNumber: 3 },
    series: [
      {
        // the code-trend curve: the underlying's close by trading day —
        // teal, apart from the paths' blue and the rung colors of the dots
        name: IMP_CLOSE_SERIES, type: "line",
        data: trend.close,
        symbol: "none",
        lineStyle: { color: MA252_COLOR, width: 1.2 },
        itemStyle: { color: MA252_COLOR },
        connectNulls: true,
        ...LINE_PERF,
      },
      {
        name: IMP_CLOSE_DAYS_SERIES, type: "scatter",
        data: dayDots,
        symbolSize: 5,
        z: 5,
        // decoration on the curve: no hover target (the close line's axis
        // tooltip covers the day) and out of the axis tooltip — either
        // would snap the pointer's dataIndex off the trend axis
        silent: true,
        tooltip: { show: false },
      },
    ],
  });
}
