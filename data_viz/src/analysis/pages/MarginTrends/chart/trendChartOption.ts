/**
 * chart/trendChartOption — the main composite Margin Trends option builder.
 *
 * Two synced grids:
 *   TOP    — margin series (Balance | Buy, in 亿), one line per security;
 *            muted for unselected, highlighted for selected.
 *   BOTTOM — the volatility-amplification view: DAILY RETURN bars per
 *            selected security, colored up/down by sign and SATURATED by
 *            the margin-buy share of turnover (buyShare per-code rank
 *            tercile: drained ≈ 25% opacity → hyped = full). A thin dashed
 *            trailing-20d return-vol line rides a right % axis.
 *
 * Bar colors are the GLOBAL shared CSS red/green scheme (UP_COLOR /
 * DOWN_COLOR → --chart-up / --chart-down in theme/colors.css).
 *
 * Study grounding: see chart/derive.ts header.
 */
import type { EChartsOption } from "echarts";
import type {
  MarginIndustrySeriesResponse,
  MarginSecurity,
} from "@shared/types";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption } from "@/shared/charts/base-chart";
import {
  GROUP_MAJOR_COLORS,
  MA20_COLOR,
  MARKER_EDGE_GRAY,
  MUTED_PALETTE,
  TRIGGER_DATE_COLOR,
  UP_COLOR,
  DOWN_COLOR,
  axisColors,
  commonDataZoom,
} from "@/theme/chart-palette";
import { fmtNum } from "@/lib/series";
import { fmtMonth } from "@/shared/datetime";
import type { MarginAnalytics, PivotResult } from "./types";
import { EMA6_NAME, MEMBERS_SUFFIX, RET_SUFFIX, VOL_SUFFIX } from "./types";
import type { MarginAttribution, MarginSeries, RfMode } from "../constants";
import { buildTrendTooltip } from "./trendTooltip";
import {
  buildMarginGapAxis,
  buildMarginGapSeries,
  buildRoofFloorSeries,
  gapMaxAbsOf,
  gapSeriesNames,
  rfSeriesNames,
} from "./gapLines";
import type { MarginGapPair } from "@shared/types";

const MUTED_GRAY = MUTED_PALETTE[7] ?? "#999999";

/** Return-bar opacity by buyShare tercile: 0 drained / 1 mid / 2 hyped,
 *  -1 unknown (null share day or no tercile history). */
const TERCILE_OPACITY = [0.25, 0.6, 1.0] as const;
const UNKNOWN_OPACITY = 0.35;

/** All inputs of the composite option, grouped (decoupled from fetch/state). */
export interface TrendChartArgs {
  seriesData: MarginIndustrySeriesResponse;
  pivot: PivotResult;
  analytics: MarginAnalytics;
  displaySecurities: MarginSecurity[];
  selectedCodes: string[];
  attribution: MarginAttribution;
  series: MarginSeries;
  themeMode: ThemeMode;
  /** Industry attribution: the pivot carries the NORMALIZED curve (SUM of
   *  the per-side member averages) — switches the y-axis unit label. The
   *  analytics are raw-based regardless. */
  normalized?: boolean;
  /** The Roof/Floor + EMA6 overlay group is available: industry with the
   *  Normalized toggle on (the member-average curve) OR the exchange
   *  scope directly (the official totals curve — no normalized mode).
   *  Gates the rows' gaps + ema6 consumption. */
  overlaysOn?: boolean;
  /** The Roof/Floor overlay's window (trading rows) — null/undefined when
   *  the Roof/Floor overlay is off. Meaningful only with normalized (the
   *  gaps payload rides the member-average curve's response). */
  rfWindow?: number | null;
  /** Which Roof/Floor rendering owns the window — the trendlines (the
   *  rolling max/min lines on the curve's axis) or the gaps band plot. */
  rfMode?: RfMode;
  /** The EMA6 overlay on (normalized only) — the displayed curve's 6-day
   *  EMA line, member-change dates skipped. */
  ema6On?: boolean;
}

export function buildTrendChartOption(args: TrendChartArgs): EChartsOption | null {
  const {
    seriesData, pivot, analytics, displaySecurities, selectedCodes,
    attribution, series, themeMode, normalized, overlaysOn,
    rfWindow, rfMode, ema6On,
  } = args;
  if (!seriesData || seriesData.rows.length === 0 || displaySecurities.length === 0) {
    return null;
  }

  const { dates, codeMargin } = pivot;
  const effectiveSelectedSet = new Set(selectedCodes);
  const selectedList = displaySecurities.filter((s) => effectiveSelectedSet.has(s.code));

  const c = axisColors(themeMode);
  const seriesLabel = series === "balance" ? "RZ Balance" : "RZ Buy";
  const unit =
    attribution === "industry"
      ? (normalized ? "100M yuan (member-avg stock+ETF)" : "100M yuan (SUM stock+ETF)")
      : "100M yuan";

  const codeToLabel = new Map<string, string>();
  for (const sec of displaySecurities) {
    codeToLabel.set(sec.code, sec.label || sec.code);
  }
  const colorOf = (code: string): string => {
    const idx = displaySecurities.findIndex((s) => s.code === code);
    return GROUP_MAJOR_COLORS[(idx < 0 ? 0 : idx) % GROUP_MAJOR_COLORS.length];
  };

  // ---- TOP grid: margin lines --------------------------------------------
  const marginSeries = displaySecurities.map((sec) => {
    const dm = codeMargin.get(sec.code);
    const data = dates.map((d) => {
      const v = dm?.get(d) ?? null;
      return v != null && Number.isFinite(v) ? v : null;
    });
    const isSelected = effectiveSelectedSet.has(sec.code);
    const color = colorOf(sec.code);
    return {
      name: sec.label || sec.code,
      type: "line" as const,
      xAxisIndex: 0,
      yAxisIndex: 0,
      smooth: false,
      showSymbol: false,
      connectNulls: false,
      data,
      lineStyle: {
        width: isSelected ? 2.0 : 0.8,
        color: isSelected ? color : MUTED_GRAY,
        opacity: isSelected ? 1.0 : 0.25,
      },
      itemStyle: { color },
      emphasis: { focus: "series" as const },
      z: isSelected ? 5 : 1,
    };
  });

  // ---- Member-change dots (industry rows carry n_members) -----------------
  // One dot on the margin line per date whose n_members differs from the
  // previous row of that code — the population behind the industry's
  // averages shifted, so the curve moved for composition reasons, not
  // margin reasons. Rendered in BOTH raw and normalized modes (whenever
  // the rows carry member counts). Dates where the line itself is null
  // are skipped (nothing to anchor a dot to).
  const hasMemberData = seriesData.rows.some((r) => r.n_members != null);
  const memberChangeData = new Map<string, Array<[string, number]>>();
  if (hasMemberData) {
    const prevByCode = new Map<string, number | null>();
    for (const r of seriesData.rows) {
      const n = r.n_members ?? null;
      const prev = prevByCode.get(r.code);
      if (prev != null && n != null && n !== prev) {
        const v = codeMargin.get(r.code)?.get(r.date) ?? null;
        if (v != null) {
          let arr = memberChangeData.get(r.code);
          if (!arr) {
            arr = [];
            memberChangeData.set(r.code, arr);
          }
          arr.push([r.date, v]);
        }
      }
      prevByCode.set(r.code, n);
    }
  }
  const memberChangeSeries = displaySecurities
    .map((sec) => ({ sec, data: memberChangeData.get(sec.code) ?? [] }))
    .filter((m) => m.data.length > 0)
    .map(({ sec, data }) => ({
      name: `${sec.label || sec.code}${MEMBERS_SUFFIX}`,
      type: "scatter" as const,
      xAxisIndex: 0,
      yAxisIndex: 0,
      data,
      // Pinpoint style (the signal-trigger convention): the marker must
      // read against ANY line color — line-colored dots are invisible on
      // the line itself.
      symbolSize: 7,
      itemStyle: {
        color: TRIGGER_DATE_COLOR,
        borderColor: MARKER_EDGE_GRAY,
        borderWidth: 1,
      },
      z: 6,
      emphasis: { focus: "series" as const },
    }));

  // ---- TOP grid: Roof/Floor-Gaps overlay (overlaysOn + gaps mode) ---------
  // The displayed curve's gap from its trailing window's rolling MIN/MAX
  // (the ma-spread Roof/Floor Gaps logic, served by the
  // industry_series_gaps / exchange_series_gaps sql view — the industry
  // one with member-delta change dates excluded, the lines break there
  // where the member-change dots mark the jump). Drawn as two band-offset
  // lines on a fixed right axis (gapLines.ts), following the ACTIVE
  // series toggle (balance | buy).
  const gapPairsByDate = new Map<string, MarginGapPair>();
  if (overlaysOn && rfMode === "gaps" && rfWindow != null) {
    for (const r of seriesData.rows) {
      const pair = r.gaps?.[series]?.[rfWindow];
      if (pair) gapPairsByDate.set(r.date, pair);
    }
  }
  const gapLow = dates.map((d) => {
    const v = gapPairsByDate.get(d)?.low;
    return v != null && Number.isFinite(v) ? v / 1e8 : null;
  });
  const gapHigh = dates.map((d) => {
    const v = gapPairsByDate.get(d)?.high;
    return v != null && Number.isFinite(v) ? v / 1e8 : null;
  });
  const hasGap =
    overlaysOn && rfMode === "gaps" && rfWindow != null
    && (gapLow.some((v) => v != null) || gapHigh.some((v) => v != null));
  const gapMaxAbs = gapMaxAbsOf([gapLow, gapHigh]);
  const gapNames = rfWindow != null ? gapSeriesNames(rfWindow) : [];

  // ---- TOP grid: Roof/Floor-Trendlines overlay (overlaysOn + trend mode) --
  // The window's rolling extreme LINES themselves on the curve's own axis:
  // derived client-side from the same gaps payload (roof = curve − gap
  // high, floor = curve − gap low — the DB serves the signed distances),
  // so the member-change exclusion rides along on industry (the lines
  // break at the dots). Roof in the roof orange, floor in the floor blue,
  // dashed.
  const rfByDate = new Map<string, { roof: number | null; floor: number | null }>();
  if (overlaysOn && rfMode === "trend" && rfWindow != null) {
    for (const r of seriesData.rows) {
      const pair = r.gaps?.[series]?.[rfWindow];
      const curve = series === "balance" ? r.balance : r.buy;
      if (!pair || curve == null) continue;
      rfByDate.set(r.date, {
        roof: pair.high != null ? curve - pair.high : null,
        floor: pair.low != null ? curve - pair.low : null,
      });
    }
  }
  const rfRoof = dates.map((d) => {
    const v = rfByDate.get(d)?.roof;
    return v != null && Number.isFinite(v) ? v / 1e8 : null;
  });
  const rfFloor = dates.map((d) => {
    const v = rfByDate.get(d)?.floor;
    return v != null && Number.isFinite(v) ? v / 1e8 : null;
  });
  const hasRfLines =
    overlaysOn && rfMode === "trend" && rfWindow != null
    && (rfRoof.some((v) => v != null) || rfFloor.some((v) => v != null));
  const rfNames = rfWindow != null ? rfSeriesNames(rfWindow) : [];

  // ---- TOP grid: EMA6 overlay (overlaysOn + button on + BALANCE only) ------
  // The DISPLAYED curve's 6-day EMA (the adjust=False recursion, alpha =
  // 2/7), served by the industry_series_ema / exchange_series_ema sql view;
  // it rides the MAIN CURVE'S OWN y-axis and renders TOGETHER WITH the main
  // curve (an overlay, never a replacement). BALANCE ONLY (user-directed
  // 2026-12-12 "only work on balance"): the Buy flow's EMA6 is noise, so
  // the button disables on the Buy view and the line only draws for the
  // balance series. Industry member-delta change dates are EXCLUDED from
  // the walk (no input, NULL value on the day — the line breaks at the
  // member-change dots; "skip member change date", user-directed
  // 2026-12-12); exchange has no members, only null-curve days break.
  // Toggled by the group's EMA6 button (exclusive with the Roof/Floor
  // overlays).
  const ema6ByDate = new Map<string, number | null>();
  if (overlaysOn && ema6On && series === "balance") {
    for (const r of seriesData.rows) {
      if (r.ema6) ema6ByDate.set(r.date, r.ema6[series] ?? null);
    }
  }
  const ema6Data = dates.map((d) => {
    const v = ema6ByDate.get(d);
    return v != null && Number.isFinite(v) ? v / 1e8 : null;
  });
  const hasEma6 =
    overlaysOn && ema6On && series === "balance"
    && ema6Data.some((v) => v != null);
  const ema6Series = hasEma6
    ? [{
        name: EMA6_NAME,
        type: "line" as const,
        xAxisIndex: 0,
        yAxisIndex: 0,
        data: ema6Data,
        showSymbol: false,
        connectNulls: false,
        // Dashed ORANGE + drawn ABOVE the selected main line (z 6 > the
        // main curve's 5): a span-6 EMA of the slow balance curve nearly
        // coincides with it, and magenta-on-red was invisible — the dash
        // texture in the distinct MA orange keeps the two curves visibly
        // distinct (user-directed 2026-12-12 "should show two curves").
        lineStyle: { color: MA20_COLOR, width: 2, type: "dashed" as const, opacity: 1.0 },
        z: 6,
        emphasis: { focus: "series" as const },
      }]
    : [];

  // ---- BOTTOM grid: daily return bars, saturation = margin intensity ----
  // Bar color: sign → global CSS red/green (UP_COLOR/DOWN_COLOR); opacity:
  // buyShare rank tercile of the code (drained → hyped). The visual claim
  // rendered: margin-heavy days carry bigger, one-sided swings.
  const retBarSeries = selectedList.map((sec) => {
    const color = colorOf(sec.code);
    const derived = analytics.byCode.get(sec.code);
    const data = dates.map((d) => {
      const p = derived?.points.get(d);
      const r = p?.ret;
      if (r == null || !Number.isFinite(r)) return null;
      const base = r >= 0 ? UP_COLOR : DOWN_COLOR;
      const opacity =
        p != null && p.tercile >= 0
          ? TERCILE_OPACITY[p.tercile]
          : UNKNOWN_OPACITY;
      return { value: r, itemStyle: { color: base, opacity } };
    });
    return {
      name: `${sec.label || sec.code}${RET_SUFFIX}`,
      type: "bar" as const,
      xAxisIndex: 1,
      yAxisIndex: 1,
      data,
      barWidth: "60%",
      itemStyle: { color },
      emphasis: { focus: "series" as const },
      z: 3,
    };
  });

  // ---- BOTTOM grid: trailing-20d return vol (right % axis) --------------
  // Axis order: [0]=margin (grid 0), [1]=ret (grid 1), [2]=vol (grid 1,
  // right). Bind by computed index, never a literal.
  const volSeries = selectedList.map((sec) => {
    const color = colorOf(sec.code);
    const derived = analytics.byCode.get(sec.code);
    const data = dates.map((d) => derived?.points.get(d)?.vol20 ?? null);
    return {
      name: `${sec.label || sec.code}${VOL_SUFFIX}`,
      type: "line" as const,
      xAxisIndex: 1,
      yAxisIndex: 2,
      smooth: true,
      showSymbol: false,
      connectNulls: false,
      data,
      lineStyle: { width: 1.0, color, type: "dashed" as const, opacity: 0.8 },
      itemStyle: { color },
      emphasis: { focus: "series" as const },
      z: 4,
    };
  }).filter((s) => s.data.some((v) => v != null));
  const hasVol = volSeries.length > 0;

  // ---- TOP grid Roof/Floor series (axis indices bound here — the
  // gaps band-offset right axis sits AFTER the vol axis when that one
  // exists; the trendlines ride the curve's own left axis) -----------------
  const gapAxisIndex = hasVol ? 3 : 2;
  const gapSeriesList = hasGap && rfWindow != null
    ? buildMarginGapSeries(
        {
          gapLow, gapHigh, window: rfWindow, maxAbs: gapMaxAbs,
          xAxisIndex: 0, yAxisIndex: gapAxisIndex,
        },
        c.axisLineColor,
      )
    : [];
  const rfSeriesList = hasRfLines && rfWindow != null
    ? buildRoofFloorSeries({
        roof: rfRoof, floor: rfFloor, window: rfWindow,
        xAxisIndex: 0, yAxisIndex: 0,
      })
    : [];

  // date×code member count behind the averages (rows carry n_members) —
  // the tooltip appends "· N members (Δ ±k)" to margin rows.
  const membersByCodeDate = hasMemberData
    ? new Map(
        seriesData.rows.map((r) => [`${r.code}|${r.date}`, r.n_members ?? null]),
      )
    : undefined;

  const tooltip = buildTrendTooltip({
    dates,
    analytics,
    codeToLabel,
    effectiveSelectedSet,
    unit,
    themeMode,
    membersByCodeDate,
    gapSeriesNames: hasGap ? gapNames : undefined,
    gapByDate: hasGap ? gapPairsByDate : undefined,
    gapWindow: hasGap && rfWindow != null ? rfWindow : null,
    roofFloorNames: hasRfLines ? rfNames : undefined,
    roofFloorByDate: hasRfLines ? rfByDate : undefined,
    roofFloorWindow: hasRfLines && rfWindow != null ? rfWindow : null,
    ema6On: hasEma6,
    ema6ByDate: hasEma6 ? ema6ByDate : undefined,
  });

  return baseChartOption(themeMode, {
    grid: [
      // The gap overlay's band-offset right axis widens the top grid's
      // right inset (same convention as the bottom grid's vol axis).
      { left: 64, right: hasGap ? 56 : 24, top: 32, height: "38%" },
      // bottom leaves room for the x-labels AND the dataZoom slider below
      { left: 64, right: hasVol ? 56 : 24, top: "54%", bottom: 44 },
    ],
    // Time slider + wheel zoom — both grids stay windowed together.
    dataZoom: commonDataZoom({ xAxisIndex: [0, 1] }),
    axisPointer: {
      link: [{ xAxisIndex: "all" }],
    },
    legend: {
      data: [
        ...selectedList.map((s) => s.label || s.code),
        ...retBarSeries.map((s) => s.name),
        ...volSeries.map((s) => s.name),
        ...(hasGap ? gapNames : []),
        ...(hasRfLines ? rfNames : []),
        ...(hasEma6 ? [EMA6_NAME] : []),
      ],
      textStyle: { fontSize: 10 }, // colors inherit from commonLegend
      top: 0,
      type: "scroll",
    },
    tooltip,
    xAxis: [
      {
        type: "category",
        data: dates,
        gridIndex: 0,
        axisLine: { show: false },
        axisLabel: { show: false },
        axisTick: { show: false },
        splitLine: { show: false },
      },
      {
        type: "category",
        data: dates,
        gridIndex: 1,
        axisLine: { lineStyle: { color: c.axisLineColor } },
        axisLabel: { color: c.textColor, fontSize: 9, formatter: (v: string) => fmtMonth(v) },
        splitLine: { show: false },
      },
    ],
    yAxis: [
      {
        type: "value",
        gridIndex: 0,
        name: `${seriesLabel} (${unit})`,
        nameTextStyle: { color: c.textColor, fontSize: 9 },
        axisLine: { lineStyle: { color: c.axisLineColor } },
        // 1 decimal: Buy-mode values are ~0.01-0.2 亿 — 0 decimals would
        // round every tick to "0".
        axisLabel: { color: c.textColor, fontSize: 9, formatter: (v: number) => fmtNum(v, 1) },
        splitLine: { lineStyle: { color: c.splitLineColor, type: "dashed", opacity: 0.4 } },
      },
      {
        type: "value",
        gridIndex: 1,
        name: "Daily Ret (%)",
        nameTextStyle: { color: c.textColor, fontSize: 9 },
        axisLine: { lineStyle: { color: c.axisLineColor } },
        axisLabel: { color: c.textColor, fontSize: 9, formatter: (v: number) => fmtNum(v, 0) },
        splitLine: { lineStyle: { color: c.splitLineColor, type: "dashed", opacity: 0.4 } },
      },
      ...(hasVol
        ? [{
            type: "value" as const,
            gridIndex: 1,
            position: "right" as const,
            scale: true,
            name: "20d Vol (%)",
            nameTextStyle: { color: c.textColor, fontSize: 9 },
            axisLine: { lineStyle: { color: c.axisLineColor } },
            axisLabel: { color: c.textColor, fontSize: 9, formatter: (v: number) => `${v.toFixed(1)}%` },
            splitLine: { show: false },
          }]
        : []),
      // The Roof/Floor-Gaps band-offset right axis (top grid) — appended
      // LAST so the gap series' computed yAxisIndex stays in sync.
      ...(hasGap
        ? [buildMarginGapAxis(c, gapMaxAbs)]
        : []),
    ],
    series: [
      ...marginSeries,
      ...memberChangeSeries,
      ...ema6Series,
      ...rfSeriesList,
      ...gapSeriesList,
      ...retBarSeries,
      ...volSeries,
    ],
  });
}
