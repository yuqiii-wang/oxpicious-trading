/**
 * Option builders for the Market Crowdedness page's 中小盘 (small-cap)
 * rotation study panel — every time-series plot occupies ONE WHOLE ROW
 * (2026-12-17, user-directed "every time series plot should occupy one
 * whole row"):
 *
 *   performance — the composite vs BOTH comparators (2026-12-17 study,
 *     user-directed "should study small cap vs large cap, and small cap
 *     vs broadmarket index"): the 中小盘 theme composite, the large-cap
 *     index 沪深300 and the broadmarket leg (the picked 宽基 family's
 *     composite leg_ret, else the stored 上证指数), all rebased to 100
 *     at the series start, with the large-cap crowd events shaded. The
 *     rotation is a SIZE rotation — vs large cap the crowd-event excess
 *     holds, vs the whole market it inverts at long horizons; the two
 *     curves make that visible. The main plot owns the ONLY dataZoom
 *     slider.
 *
 *   spread — the crowd x shock card's spread plot: the STORED ROLLING
 *     spreads vs BOTH comparators (theme curve − comparator curve, both
 *     rebased to 100 at the start of the trailing 120-row window —
 *     2026-12-17 user-directed "the spread should be rolling days not
 *     aggregated") with the crowd shading + the zero baseline. Full-row,
 *     slider-less (follows the main window through the connect group).
 *
 * The former crowd-gauge footer plot is GONE (2026-12-17, user-directed
 * "replace large-cap crowd gauge with a table of the stats") — the
 * gauge reads as the crowd stats table instead.
 */
import type { EChartsOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import type { SmallCapRotationRow } from "@shared/types";
import {
  MUTED_PALETTE,
  PALETTE_HI,
  axisColors,
  commonGrid,
  commonDataZoom,
} from "@/theme/chart-palette";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import {
  dateTickFilter,
  type DateTickGranularity,
} from "@/shared/charts/dateTicks";

/** The crowd-event shading runs — one contiguous is_crowd_event run per
 *  markArea (shared by both plots so the trigger periods align). */
export function crowdEventAreas(rows: SmallCapRotationRow[]): {
  startDate: string;
  endDate: string;
}[] {
  const areas: { startDate: string; endDate: string }[] = [];
  let open: string | null = null;
  let prev: string | null = null;
  for (const r of rows) {
    if (r.is_crowd_event === true) {
      if (open === null) open = r.date;
      prev = r.date;
    } else if (open !== null) {
      areas.push({ startDate: open, endDate: prev ?? open });
      open = null;
      prev = null;
    }
  }
  if (open !== null) areas.push({ startDate: open, endDate: prev ?? open });
  return areas;
}

/** Rebase a return series to 100 at the series start (the UI's
 *  performance read; the curves stay stable while the dataZoom window
 *  moves — the rebase anchors at the series, not the window). */
function rebase(rets: (number | null)[]): (number | null)[] {
  const out: (number | null)[] = [];
  let level = 100;
  for (const r of rets) {
    if (r != null && Number.isFinite(r)) level *= 1 + r;
    out.push(level);
  }
  return out;
}

const lineSeries = (
  name: string,
  data: (number | null)[],
  color: string,
  width: number,
) => ({
  type: "line" as const,
  name,
  data,
  showSymbol: false,
  lineStyle: { width, color },
  itemStyle: { color },
  sampling: "lttb" as const,
  triggerLineEvent: false,
  // Hover must never restyle the curves (2026-12-17, user-directed "on
  // mouse hover in plot one of curve is hidden, fix it"): ECharts' hover
  // pipeline applies emphasis/blur states on the series (legend hover and
  // the axis-pointer's snapped-point highlight both dispatch it) and a
  // blurred frame can stick — so the states are DISABLED outright. The
  // axis tooltip + crosshair are component-level and unaffected.
  emphasis: { disabled: true },
  blur: { lineStyle: { opacity: 1 }, itemStyle: { opacity: 1 } },
});

function eventMarkAreas(mode: ThemeMode, rows: SmallCapRotationRow[]) {
  const areas = crowdEventAreas(rows);
  if (areas.length === 0) return undefined;
  return {
    silent: true,
    data: areas.map((a) => [
      { xAxis: a.startDate },
      { xAxis: a.endDate },
    ]),
    itemStyle: {
      color:
        mode === "dark" ? "rgba(255, 170, 60, 0.10)" : "rgba(220, 120, 20, 0.10)",
    },
  };
}

/** The width-aware category date axis (the dateTicks ladder — labels
 *  re-densify year -> quarter -> month as the window widens). */
function dateAxis(
  dates: string[],
  c: ReturnType<typeof axisColors>,
  tickGranularity: DateTickGranularity,
) {
  const ticks = dateTickFilter(dates, tickGranularity);
  return {
    type: "category" as const,
    data: dates,
    axisLine: { lineStyle: { color: c.axisLineColor } },
    axisLabel: {
      color: c.textColor,
      fontSize: 9,
      interval: (_idx: number, value: string) => ticks.has(value),
    },
  };
}

/** The main (slider) plot: the rebased performance THREE-WAY — the
 *  composite vs BOTH comparators. The broadmarket leg carries the label
 *  of the nav's picked pair leg (the 宽基 family composite / picked
 *  index) when overridden, else the stored 上证指数. */
export function buildSmallCapPerformanceOption(
  rows: SmallCapRotationRow[],
  mode: ThemeMode,
  tickGranularity: DateTickGranularity,
  labels?: { theme?: string; large?: string; market?: string },
): EChartsOption {
  const themeLabel = labels?.theme ?? "中小盘";
  const largeLabel = labels?.large ?? "沪深300";
  const marketLabel = labels?.market ?? "上证指数";
  const c = axisColors(mode);
  const dates = rows.map((r) => r.date);
  const themeLevel = rebase(rows.map((r) => r.theme_ret));
  const hasLeg = rows.some((r) => r.leg_ret != null);
  const marketLevel = rebase(
    rows.map((r) => (hasLeg ? r.leg_ret : r.market_ret)),
  );
  return baseChartOption(mode, {
    grid: commonGrid({ bottom: 50 }),
    dataZoom: commonDataZoom(),
    tooltip: commonTooltip(mode, {
      valueFormatter: (v: unknown) =>
        typeof v === "number" ? v.toFixed(2) : "—",
    }),
    xAxis: dateAxis(dates, c, tickGranularity),
    yAxis: {
      type: "value",
      scale: true,
      axisLabel: { color: c.textColor, fontSize: 9 },
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    legend: { data: [themeLabel, largeLabel, marketLabel] },
    series: [
      {
        ...lineSeries(themeLabel, themeLevel, PALETTE_HI[0], 1.6),
        markArea: eventMarkAreas(mode, rows),
      },
      lineSeries(largeLabel, rebase(rows.map((r) => r.large_ret)), MUTED_PALETTE[0], 1.2),
      lineSeries(marketLabel, marketLevel, PALETTE_HI[2], 1.2),
    ],
  });
}

/** The crowd x shock card's SPREAD plot (2026-12-17, user-directed
 *  "study spread between two curve" then "the spread should be rolling
 *  days not aggregated"; TWO series since the two-comparator study):
 *  the stored ROLLING spreads — theme curve minus each comparator
 *  curve, both rebased to 100 at the start of the trailing 120-row
 *  window (exp of the trailing log-return sums; the responsive,
 *  two-sided read of recent relative performance) — with the
 *  crowd-event shading and the zero baseline. */
export function buildSmallCapSpreadOption(
  rows: SmallCapRotationRow[],
  mode: ThemeMode,
  labels?: { large?: string; market?: string },
): EChartsOption {
  const largeLabel = labels?.large ?? "沪深300";
  const marketLabel = labels?.market ?? "上证指数";
  const c = axisColors(mode);
  return baseChartOption(mode, {
    grid: commonGrid({ bottom: 24, left: 44 }),
    tooltip: commonTooltip(mode, {
      valueFormatter: (v: unknown) =>
        typeof v === "number" ? v.toFixed(2) : "—",
    }),
    xAxis: {
      type: "category",
      data: rows.map((r) => r.date),
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9 },
    },
    yAxis: {
      type: "value",
      scale: true,
      axisLabel: { color: c.textColor, fontSize: 9 },
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    legend: { data: [`vs ${largeLabel}`, `vs ${marketLabel}`] },
    series: [
      {
        ...lineSeries(
          `vs ${largeLabel}`,
          rows.map((r) => r.spread_large),
          PALETTE_HI[2],
          1.2,
        ),
        markArea: eventMarkAreas(mode, rows),
        markLine: {
          silent: true,
          symbol: "none",
          label: { show: false },
          lineStyle: { color: c.axisLineColor, width: 1, type: "dashed" },
          data: [{ yAxis: 0 }],
        },
        emphasis: { disabled: true },
        blur: { itemStyle: { opacity: 1 } },
      },
      {
        ...lineSeries(
          `vs ${marketLabel}`,
          rows.map((r) => r.spread_market),
          MUTED_PALETTE[1],
          1.2,
        ),
        emphasis: { disabled: true },
        blur: { itemStyle: { opacity: 1 } },
      },
    ],
  });
}
