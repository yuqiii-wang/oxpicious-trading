/**
 * chart/trendTooltip — the rich axis tooltip for the composite Margin
 * Trends chart (extracted from the old monolithic chartOptions.ts).
 *
 * Sections, in order:
 *   date header
 *   margin values (top grid, 亿) — selected + muted lines, top 8 by value
 *   margin intensity — per selected code: 买入占比 (buyShare ‱) + tercile
 *                     regime tag (LOW/MID/HIGH = drained/mid/hyped)
 *   price action   — per selected code: close · 日涨跌% · fwd1/fwd5/fwd20%
 *                     (forward close→close FROM the hovered date) ·
 *                     20日波动%
 *
 * Renders React elements via renderReactElement + tooltipComponents
 * (the repo's tooltip convention — no ad-hoc HTML strings).
 */
import React from "react";
import type { MarginAnalytics } from "./types";
import { MEMBERS_SUFFIX, RET_SUFFIX, VOL_SUFFIX, fmtShare } from "./types";
import { fmtNum } from "@/lib/series";
import { fmtDate } from "@/shared/datetime";
import { renderReactElement, tooltipComponents } from "@/lib/react-tooltip-renderer";
import { MA20_COLOR, UP_COLOR, DOWN_COLOR, axisColors } from "@/theme/chart-palette";
import { FLOOR_COLOR, ROOF_COLOR } from "@/shared/charts/roofFloor/colors";
import type { MarginGapPair } from "@shared/types";
import type { ThemeMode } from "@/store/filters";
import { EMA6_NAME } from "./types";
import { rfRoofName, rfFloorName } from "./gapLines";

const CLOSE_SUFFIX = " · Close";
/** buyShare tercile display tags (index = tercile code, -1 → "—"). */
const TERCILE_TAGS = ["LOW", "MID", "HIGH"] as const;

export interface TrendTooltipArgs {
  dates: string[];
  analytics: MarginAnalytics;
  codeToLabel: Map<string, string>;
  effectiveSelectedSet: Set<string>;
  unit: string;
  themeMode: ThemeMode;
  /** Normalized mode only: "code|date" → the number of member securities
   *  behind the per-side averages on that date (rows' n_members). When
   *  given, each margin row appends "· N members". */
  membersByCodeDate?: Map<string, number | null>;
  /** Gap overlay on (normalized + window picked): the two gap series'
   *  legend names — excluded from the margin-value rows. */
  gapSeriesNames?: string[];
  /** Gap overlay on: date → the picked window's gap pair (亿). Rendered
   *  as one row under the margin values (null legs on member-change
   *  dates — the exclusion the SQL applies). */
  gapByDate?: Map<string, MarginGapPair>;
  /** The picked gap window (trading rows) — labels the gap row. */
  gapWindow?: number | null;
  /** Roof/Floor-Trendlines overlay on (normalized mode only): the two
   *  trendline series' legend names — excluded from the margin-value
   *  rows (they ARE 亿 amounts on the main axis, but the dedicated row
   *  carries them). */
  roofFloorNames?: string[];
  /** Trendlines overlay on: date → the window's roof/floor levels (亿 —
   *  curve − the gaps payload's signed distance). Null on member-change
   *  dates / null-curve days — the lines break there. */
  roofFloorByDate?: Map<string, { roof: number | null; floor: number | null }>;
  /** The picked trendline window (trading rows) — labels the row. */
  roofFloorWindow?: number | null;
  /** EMA6 overlay on: renders the DISPLAYED curve's 6-day EMA (it rides
   *  the main curve's own y-axis — follows the Balance | Buy toggle) as
   *  one row under the trendlines/gap rows. */
  ema6On?: boolean;
  /** EMA6 overlay on: date → the displayed curve's EMA6 value (yuan — the
   *  rows' ema6 field for the active series; the row scales /1e8 like the
   *  line does). Null on member-change dates / null-curve days (excluded
   *  from the walk). */
  ema6ByDate?: Map<string, number | null>;
}

export function buildTrendTooltip(args: TrendTooltipArgs) {
  const {
    dates, analytics, codeToLabel, effectiveSelectedSet, unit,
    membersByCodeDate, gapSeriesNames, gapByDate, gapWindow,
    roofFloorNames, roofFloorByDate, roofFloorWindow,
    ema6On, ema6ByDate,
  } = args;
  const c = axisColors(args.themeMode);

  return {
    trigger: "axis" as const,
    backgroundColor: c.tooltipBg,
    borderColor: c.splitLineColor,
    textStyle: { color: c.textColor, fontSize: 11 },
    formatter: (params: unknown) => {
      const arr = (Array.isArray(params) ? params : [params]) as Array<{
        dataIndex?: number;
        seriesName?: string;
        value?: number | null | Array<number | string>;
        color?: string;
      }>;
      if (arr.length === 0) return "";
      const idx = arr[0].dataIndex ?? 0;
      const dateStr = dates[idx] ?? "";
      const label = (code: string) => codeToLabel.get(code) ?? code;
      const selectedCodes = Array.from(effectiveSelectedSet);
      // Reverse lookup — ECharts params carry the display label.
      const labelToCode = new Map(
        Array.from(codeToLabel.entries(), ([code, l]) => [l, code] as const),
      );

      // -- margin rows (top grid values; return/vol/members/gap series
      // excluded — the band-mapped gap values are not 亿 amounts)
      const marginRows = arr.filter(
        (p) => p.seriesName
          && !p.seriesName.endsWith(CLOSE_SUFFIX)
          && !p.seriesName.endsWith(RET_SUFFIX)
          && !p.seriesName.endsWith(VOL_SUFFIX)
          && !p.seriesName.endsWith(MEMBERS_SUFFIX)
          && !(gapSeriesNames?.includes(p.seriesName) ?? false)
          && !(roofFloorNames?.includes(p.seriesName) ?? false)
          && p.seriesName !== EMA6_NAME
          && typeof p.value === "number",
      )
        .filter((p) => p.value != null && Number.isFinite(p.value as number))
        .sort((a, b) => (b.value as number) - (a.value as number))
        .slice(0, 8);

      const children: React.ReactNode[] = [];
      children.push(React.createElement(tooltipComponents.Header, null, fmtDate(dateStr)));
      for (const p of marginRows) {
        const v = p.value as number;
        const code = labelToCode.get(p.seriesName ?? "");
        const members = membersByCodeDate
          ?.get(`${code}|${dateStr}`) ?? null;
        // Member-count delta vs the previous date — non-null exactly where
        // the chart draws a member-change dot.
        const prevMembers = membersByCodeDate
          ?.get(`${code}|${dates[idx - 1] ?? ""}`) ?? null;
        const membersDelta =
          members != null && prevMembers != null && members !== prevMembers
            ? members - prevMembers
            : null;
        children.push(React.createElement(tooltipComponents.Row, null, [
          React.createElement("span", { style: { color: p.color ?? "" } }, "●"),
          ` ${p.seriesName}: `,
          React.createElement(tooltipComponents.Bold, null, fmtNum(v, 2)),
          ` ${unit}`,
          ...(members != null
            ? [` · ${members} members${membersDelta != null ? ` (Δ ${membersDelta > 0 ? "+" : ""}${membersDelta})` : ""}`]
            : []),
        ]));
      }

      // -- gap overlay row (normalized + window picked): the displayed
      // curve's signed distance from its window's rolling extremes (亿 —
      // the rows' raw yuan gaps / 1e8, the same scaling the lines use).
      // NULL legs = member-change date (excluded from the gap) or a null
      // curve day — the line breaks there on the chart.
      if (gapByDate && gapWindow != null) {
        const pair = gapByDate.get(dateStr);
        if (pair) {
          const leg = (v: number | null) =>
            v != null && Number.isFinite(v)
              ? React.createElement(
                  tooltipComponents.Bold,
                  null,
                  `${v > 0 ? "+" : ""}${fmtNum(v / 1e8, 2)}`,
                )
              : "—";
          children.push(React.createElement(tooltipComponents.Row, null, [
            "● ",
            React.createElement(
              "span",
              { style: { color: FLOOR_COLOR } },
              `Gap Low(${gapWindow}d): `,
            ),
            leg(pair.low),
            " / ",
            React.createElement(
              "span",
              { style: { color: ROOF_COLOR } },
              `Gap High(${gapWindow}d): `,
            ),
            leg(pair.high),
            " · 100M yuan",
          ]));
        }
      }

      // -- Roof/Floor-Trendlines overlay row (normalized + trend mode): the
      // window's rolling extreme LEVELS of the displayed curve (亿 — curve
      // − the gaps payload's signed distance, the same scaling the lines
      // use). "—" legs on member-change dates / null-curve days (excluded
      // from the windows — the lines break there).
      if (roofFloorByDate && roofFloorWindow != null) {
        const pair = roofFloorByDate.get(dateStr);
        if (pair) {
          const leg = (v: number | null) =>
            v != null && Number.isFinite(v)
              ? React.createElement(tooltipComponents.Bold, null, fmtNum(v / 1e8, 2))
              : "—";
          children.push(React.createElement(tooltipComponents.Row, null, [
            "● ",
            React.createElement(
              "span",
              { style: { color: ROOF_COLOR } },
              `${rfRoofName(roofFloorWindow)}: `,
            ),
            leg(pair.roof),
            " / ",
            React.createElement(
              "span",
              { style: { color: FLOOR_COLOR } },
              `${rfFloorName(roofFloorWindow)}: `,
            ),
            leg(pair.floor),
            " · 100M yuan",
          ]));
        }
      }

      // -- EMA6 overlay row: the DISPLAYED curve's 6-day EMA (亿 — the
      // rows' raw yuan value / 1e8, the same scaling the line uses; it
      // rides the main curve's own y-axis). "—" on member-change dates /
      // null-curve days (excluded from the walk — the line breaks there).
      if (ema6On) {
        const v = ema6ByDate?.get(dateStr);
        children.push(React.createElement(tooltipComponents.Row, null, [
          "● ",
          React.createElement(
            "span",
            { style: { color: MA20_COLOR } },
            `${EMA6_NAME}: `,
          ),
          v != null && Number.isFinite(v)
            ? React.createElement(tooltipComponents.Bold, null, fmtNum(v / 1e8, 2))
            : "—",
          " · 100M yuan",
        ]));
      }

      // -- margin intensity + price action per selected code --------------
      const intensityRows: React.ReactNode[] = [];
      const priceRows: React.ReactNode[] = [];
      for (const code of selectedCodes) {
        const derived = analytics.byCode.get(code);
        const p = derived?.points.get(dateStr);
        const closeVal = derived?.close.get(dateStr) ?? null;
        if (p) {
          const tag = p.tercile >= 0 ? TERCILE_TAGS[p.tercile] : "—";
          intensityRows.push(React.createElement(tooltipComponents.Row, null, [
            ` ${label(code)} buy share: `,
            p.buyShare != null
              ? React.createElement(tooltipComponents.Bold, null, fmtShare(p.buyShare))
              : "—",
            React.createElement(
              "span",
              { style: { opacity: 0.7 } },
              ` (${tag})`,
            ),
          ]));
          priceRows.push(React.createElement(tooltipComponents.Row, null, [
            ` ${label(code)}: `,
            closeVal != null ? fmtNum(closeVal, 2) : "—",
            " · ret ",
            p.ret != null
              ? React.createElement(
                  "span",
                  { style: { color: p.ret >= 0 ? UP_COLOR : DOWN_COLOR, fontWeight: 600 } },
                  `${p.ret >= 0 ? "+" : ""}${p.ret.toFixed(2)}%`,
                )
              : "—",
            ...([["fwd1", p.fwd1], ["fwd5", p.fwd5], ["fwd20", p.fwd20]] as const).flatMap(
              ([tag, v]) => [
                ` · ${tag} `,
                v != null
                  ? React.createElement(
                      "span",
                      { style: { color: v >= 0 ? UP_COLOR : DOWN_COLOR } },
                      `${v >= 0 ? "+" : ""}${v.toFixed(2)}%`,
                    )
                  : "—",
              ],
            ),
            " · vol20d ",
            p.vol20 != null ? `${p.vol20.toFixed(2)}%` : "—",
          ]));
        }
      }

      const divider = React.createElement("div", {
        style: { borderTop: `1px solid ${c.splitLineColor}`, margin: "3px 0" },
      });
      if (marginRows.length > 0 && (intensityRows.length > 0 || priceRows.length > 0)) {
        children.push(divider);
      }
      if (intensityRows.length > 0) {
        children.push(React.createElement(
          "div",
          { style: { opacity: 0.8, fontSize: 10 } },
          "Margin Intensity (RZ-buy share · tercile)",
        ));
        children.push(...intensityRows);
      }
      if (intensityRows.length > 0 && priceRows.length > 0) children.push(divider);
      if (priceRows.length > 0) {
        children.push(React.createElement(
          "div",
          { style: { opacity: 0.8, fontSize: 10 } },
          "Price Action",
        ));
        children.push(...priceRows);
      }

      return renderReactElement(React.createElement(React.Fragment, null, children));
    },
  };
}
