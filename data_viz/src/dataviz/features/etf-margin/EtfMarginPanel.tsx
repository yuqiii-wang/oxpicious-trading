/**
 * Single-ETF panel — rebased close % + MA20/MA60/MA120 + dividend price
 * estimation curve (Div Est, the PE-curve replacement on the Dividends
 * page) + RZ/RQ margin fills + volume bars. Mirrors draw_etf_panel() in
 * plot_szse_sse_etf_and_margin.py.
 *
 * Layout:
 *   • Primary axis (left): rebased close % (start = 0%) + MA20/MA60/MA120
 *     For bond ETFs: line + neutral-gray fill to 0%.
 *     For equity ETFs: OHLC bars of rebased OHLC %.
 *     Plus the dashed Div Est line (analysis.dividend_est
 *     div_est_price, adjusted-space converted, same axis/units).
 *   • Twin axis (hidden): RZ green fill UP from middle (always ≥0) +
 *     RQ red fill DOWN from middle (always ≤0).
 *   • Twin axis (right, visible): trading-turnover bars colored by price-up/down
 *     (source: stats.etf_liquidity_margin.trading_amount = 成交金额(yuan) from
 *      build_szse_sse_etf_and_margin.py; displayed in 亿元, /1e8).
 *
 * Return badges shown in the panel header.
 */
import React, { useEffect, useMemo, useRef, useState } from "react";
import { renderReactElement, tooltipComponents } from "@/lib/react-tooltip-renderer";
import { Alert, Box, Button, Chip, Stack } from "@mui/material";
import { PieChart as PieChartIcon, Link as LinkIcon, People as PeopleIcon, Business as BusinessIcon } from "@mui/icons-material";
import ChartCard from "@/shared/components/ChartCard";
import RefreshButton from "@/components/RefreshButton";
import CompositionPieChart from "@/components/CompositionPieChart";
import LinkedEtfsFeedersTable from "@/components/LinkedEtfsFeedersTable";
import SecHoldersTable from "@/components/SecHoldersTable";
import SecIssuerPanel from "@/components/SecIssuerPanel";
import {
  invalidateCacheForPrefix,
  invalidateCacheForUrl,
  invalidateSecHoldersCache,
  invalidateSecIssuerCache,
} from "@/lib/api-client";
import EChart from "@/shared/charts/EChart";
import OhlcModeToggle from "@/shared/components/OhlcModeToggle";
import { baseChartOption, commonTooltip, useChartThemeMode } from "@/shared/charts/base-chart";
import { useAiAskAddon, INSIGHT_PAGES } from "@/shared/ai-ask";
import type { AiAskSpec } from "@/shared/ai-ask";
import { useDocs, compactDefined } from "@/shared/docs";
import { fmtDate, fmtMonth } from "@/shared/datetime";
import type { ThemeMode } from "@/store/filters";
import type { EtfBundle } from "@shared/types";
import {
  DOWN_COLOR,
  DIVIDEND_COLOR,
  DIV_EST_COLOR,
  MA120_COLOR,
  MA20_COLOR,
  MA60_COLOR,
  NEUTRAL_FILL,
  PALETTE_HI,
  PE_COLOR,
  SPLIT_COLOR,
  UP_COLOR,
  axisColors,
  commonLegend,
  commonGrid,
  commonDataZoom,
} from "@/theme/chart-palette";
import { breakArraysAtGaps, fmtNum, fmtPct, fmtMil, safeMa } from "@/lib/series";
import {
  ohlcSeries,
  rebasePriceArrays,
  formatPriceValue,
  type OhlcMode,
} from "@/lib/ohlc";
import { computeMarginScores } from "@/lib/margin-score";
import { useExclusiveOpen } from "@/hooks/useExclusiveOpen";
import type { ECharts, EChartsOption } from "echarts";

interface Props {
  etf: EtfBundle;
  /** Show the dividend price estimation curve (analysis.dividend_est
   *  "Div Est" dashed line + tooltip row + AI-ask series). Set ONLY by the
   *  Dividends page — the PE and ETF-margin pages keep the plain panel. */
  showDivEst?: boolean;
  /** Optional default window (inclusive date strings). When provided
   *  the dataZoom initializes to the range covering [defaultStartDate,
   *  defaultEndDate] inside this ETF's rows — used to align multiple panels
   *  to the shortest common time range. */
  defaultStartDate?: string;
  defaultEndDate?: string;
  /** Optional callback fired when the user clicks any date on the chart. */
  onDateClick?: (date: string) => void;
  /** Insight-registry item for the Ask AI metrics table — the Dividends
   *  page overrides the PE default. */
  insightPage?: { tab: string; page: string };
}

/** The panel's expansion panels under the chart — the button row's
 *  EXCLUSIVE accordion (useExclusiveOpen: one open at a time). */
type ExpansionPanel = "composition" | "issuer" | "holders" | "feeders";

/** ChartCard height with every expansion panel folded. */
const BASE_CARD_HEIGHT = 360;
/** How much each expansion panel grows the card (the open one only). */
const EXPANSION_PANEL_GROW: Record<ExpansionPanel, number> = {
  composition: 360,
  issuer: 180,
  holders: 440,
  feeders: 500,
};
/** Composition's per-stock OHLC sub-expansion grows the card further. */
const STOCK_OHLC_EXTRA_GROW = 340;

function retBadge(values: number[], idxFromEnd: number): number | null {
  if (values.length <= idxFromEnd) return null;
  const vnow = values[values.length - 1];
  const vthen = values[values.length - 1 - idxFromEnd];
  if (!Number.isFinite(vnow) || !Number.isFinite(vthen) || Math.abs(vthen) < 1e-9) return null;
  return (vnow / vthen - 1) * 100;
}

function buildOption(
  etf: EtfBundle,
  themeMode: ThemeMode,
  ohlcMode: OhlcMode,
  showDivEst: boolean,
  dataZoomStart = 0,
  dataZoomEnd = 100,
): EChartsOption {
  const c = axisColors(themeMode);
  const rows = etf.rows;
  const dates = rows.map((r) => r.date);
  // Use ADJUSTED OHLC (adj_*) so the curve stays continuous across dividends
  // and splits — raw OHLC shows a fake gap on corp-action days (e.g. a 3:1
  // split looks like a -67% crash). Fall back to raw when adj_* is missing.
  const close = rows.map((r) => r.adj_close ?? r.close);
  // Dividend price estimation curve (analysis.dividend_est), RAW
  // price units — convert to the candles' ADJUSTED space (× the row's
  // adj_close/close factor) so it overlays the adj_* series across
  // corp actions. Null before the code's first ex-dividend date.
  const divEstAdj = rows.map((r) =>
    r.div_est_price != null && r.close > 0
      ? r.div_est_price * ((r.adj_close ?? r.close) / r.close)
      : null,
  );
  const hasDivEst = divEstAdj.some((v) => v != null && Number.isFinite(v));
  // Trading turnover (成交金额) in yuan — sourced from stats.etf_liquidity_margin
  // .trading_amount (loaded by build_szse_sse_etf_and_margin.py from the CSV's
  // 成交金额 column, stored in yuan). Displayed in 亿元 (1 亿 = 1e8 yuan).
  const tradingAmount = rows.map((r) => r.trading_amount);
  const isBond = etf.is_bond;

  // Rebase close to % change in percentage mode; raw in absolute mode.
  // divEst rides the same rebase (same base close) so it overlays the
  // candles in BOTH modes.
  const { rebased: rebasedClose } = rebasePriceArrays(
    { close, divEst: divEstAdj },
    ohlcMode,
  );
  const closePct = rebasedClose.close;
  const divEstPct = rebasedClose.divEst;
  const ma20 = safeMa(closePct, 20);
  const ma60 = safeMa(closePct, 60);
  const ma120 = safeMa(closePct, 120);

  // date → raw (RAW-space) div-est diagnostics for the axis tooltip: the
  // curve's raw CNY value plus the segment's next ex-date / next dividend
  // (null next_* = open tail).
  const divEstByDate = new Map<string, {
    raw: number | null;
    nextEx: string | null;
    nextDiv: number | null;
  }>(
    rows.map((r) => [
      r.date,
      { raw: r.div_est_price, nextEx: r.seg_end_date, nextDiv: r.seg_next_div },
    ]),
  );

  // Corporate-action event markers (dividends / splits) — markers only, no
  // text labels (full detail is shown in the axis tooltip). Gold diamond =
  // dividend, teal diamond = split/conversion. coord uses the date category.
  const markPointData: Array<{
    name: string;
    coord: [string, number];
    itemStyle: { color: string };
    symbol: string;
    symbolSize: number;
  }> = [];
  // date → human-readable corp-action detail for the axis tooltip.
  const corpActionByDate = new Map<string, { type: string; text: string }>();
  let prevCumFactor: number | null = null;
  for (let i = 0; i < rows.length; i++) {
    const r = rows[i];
    const at = (r.action_type ?? "").trim();
    const curCum = r.cum_split_factor ?? 1;
    if (at) {
      const y = closePct[i];
      if (y != null && Number.isFinite(y)) {
        if (at === "dividend") {
          // stats.etf_adjustment.implied_dividend_per_share is already in
          // yuan (the ohlcv unit check enforces yuan close/prev_close), and
          // ETF dividends are one-tick small (min 0.001 yuan) — 3 decimals.
          const perShare = Math.abs(r.implied_dividend_per_share ?? 0);
          markPointData.push({
            name: "Dividend",
            coord: [r.date, y],
            itemStyle: { color: DIVIDEND_COLOR },
            symbol: "diamond",
            symbolSize: 12,
          });
          corpActionByDate.set(r.date, {
            type: at,
            text: `Dividend · ${fmtNum(perShare, 3)} yuan per share`,
          });
        } else {
          // split ratio = cum_factor[t] / cum_factor[t-1]
          const ratio = prevCumFactor && prevCumFactor > 0 ? curCum / prevCumFactor : null;
          markPointData.push({
            name: "Split",
            coord: [r.date, y],
            itemStyle: { color: SPLIT_COLOR },
            symbol: "diamond",
            symbolSize: 12,
          });
          corpActionByDate.set(r.date, {
            type: at,
            text: ratio != null && Number.isFinite(ratio) && ratio > 0
              ? `Split · 1 share split to ${fmtNum(ratio, 2)} shares`
              : "Split/Conversion",
          });
        }
      }
    }
    prevCumFactor = curCum;
  }
  const corpMarkPoint = markPointData.length
    ? { data: markPointData, label: { show: false } }
    : undefined;

  // Margin scores
  const marginRows = rows.map((r) => ({
    date: r.date,
    rz_balance: r.rz_balance,
    rq_balance_amt: r.rq_balance_amt,
  }));
  const marginScores = computeMarginScores(marginRows);
  const rzScore = marginScores.map((m) => m.rz_score);
  const rqScore = marginScores.map((m) => m.rq_score);

  // Date → raw balance (yuan) lookups for tooltip display. The plotted series
  // values are shifted/clipped scores (not raw yuan), so the tooltip must
  // re-resolve the actual balance by date to show a meaningful "mil" figure.
  const rzByDate = new Map<string, number | null>(
    rows.map((r) => [r.date, r.rz_balance]),
  );
  const rqByDate = new Map<string, number | null>(
    rows.map((r) => [r.date, r.rq_balance_amt]),
  );
  // Date → implied EPS (yuan/share) lookup for tooltip display. EPS is a
  // per-row attribute (close / harmonic-PE), not a plotted series, so the
  // tooltip resolves it by date — mirroring the rz/rq balance lookups above.
  const epsByDate = new Map<string, number | null>(
    rows.map((r) => [r.date, r.eps]),
  );

  // Dynamic axis limits for hidden margin axis — matches Python's
  // ax_rzrq.set_ylim(-max_of * 1.15, max_of * 1.15)
  const marginVals = [...rzScore, ...rqScore].filter(
    (v): v is number => v != null && Number.isFinite(v),
  );
  const maxAbs = marginVals.length > 0 ? Math.max(...marginVals.map(Math.abs)) : 0;
  const marginAxisRange = Math.max(1e-6, maxAbs) * 1.15;

  // Trading-turnover bar colors (price-up green / price-down red)
  // Compare intraday close vs open — not close vs previous day's close.
  // trading_amount is stored in yuan — convert to 亿元 (/1e8) for display.
  const open = rows.map((r) => r.adj_open ?? r.open);
  const amtData = tradingAmount.map((v, i) => {
    const up = close[i] >= open[i];
    return {
      value: v / 1e8,
      itemStyle: { color: up ? UP_COLOR : DOWN_COLOR, opacity: 0.4 },
    };
  });

  const series: EChartsOption["series"] = [];

  // Break arrays at gaps so lines don't interpolate across weekends/holidays
  if (isBond) {
    const broken = breakArraysAtGaps(dates, [closePct, ma20, ma60, ma120, divEstPct]);
    series.push({
      type: "line",
      name: ohlcMode === "percentage" ? "Rebased %" : "Close",
      yAxisIndex: 0,
      data: broken.arrays[0],
      smooth: false,
      symbol: "none",
      showSymbol: false,
      lineStyle: { color: PALETTE_HI, width: 1.35 },
      areaStyle: { color: NEUTRAL_FILL, opacity: 0.08 },
      z: 5,
      markPoint: corpMarkPoint,
    });
    series.push({
      type: "line",
      name: "MA20",
      yAxisIndex: 0,
      data: broken.arrays[1],
      smooth: false,
      symbol: "none",
      lineStyle: { color: MA20_COLOR, width: 0.9 },
      z: 4,
    });
    series.push({
      type: "line",
      name: "MA60",
      yAxisIndex: 0,
      data: broken.arrays[2],
      smooth: false,
      symbol: "none",
      lineStyle: { color: MA60_COLOR, width: 0.8, type: "dashed" },
      z: 4,
    });
    series.push({
      type: "line",
      name: "MA120",
      yAxisIndex: 0,
      data: broken.arrays[3],
      smooth: false,
      symbol: "none",
      lineStyle: { color: MA120_COLOR, width: 0.7, type: "dotted" },
      z: 4,
    });
    if (hasDivEst && showDivEst) {
      series.push({
        type: "line",
        name: "Div Est",
        yAxisIndex: 0,
        data: broken.arrays[4],
        smooth: false,
        symbol: "none",
        color: DIV_EST_COLOR,
        lineStyle: { color: DIV_EST_COLOR, width: 1.1, type: "dashed", opacity: 0.9 },
        z: 7,
      });
    }
  } else {
    // OHLC bars — rebased to % in percentage mode, raw prices in absolute mode.
    // Uses ADJUSTED OHLC so dividends/splits don't create artificial gaps.
    // All four components are scaled by the same base (first valid close) so
    // the relative shape of each candle is preserved (close-vs-open coloring
    // is invariant under uniform scaling).
    const opens = rows.map((r) => r.adj_open ?? r.open);
    const highs = rows.map((r) => r.adj_high ?? r.high);
    const lows = rows.map((r) => r.adj_low ?? r.low);
    const { rebased: rebasedOhlc } = rebasePriceArrays(
      { open: opens, high: highs, low: lows, close, divEst: divEstAdj },
      ohlcMode,
    );
    const broken = breakArraysAtGaps(dates, [
      rebasedOhlc.open, rebasedOhlc.high, rebasedOhlc.low, closePct,
      ma20, ma60, ma120, rebasedOhlc.divEst,
    ]);
    const candleData = broken.dates.map((_, i) => [
      broken.arrays[0][i],
      broken.arrays[3][i],
      broken.arrays[2][i],
      broken.arrays[1][i],
    ]);
    series.push(
      ohlcSeries(candleData, {
        name: ohlcMode === "percentage" ? "OHLC %" : "OHLC",
        yAxisIndex: 0,
        z: 3,
      }),
    );
    // Corp-action markers (dividend/split) ride on the MA20 line — the custom
    // OHLC series cannot host markPoint, so a standard line series carries it.
    series.push({
      type: "line",
      name: "MA20",
      yAxisIndex: 0,
      data: broken.arrays[4],
      smooth: false,
      symbol: "none",
      lineStyle: { color: MA20_COLOR, width: 0.9 },
      z: 6,
      markPoint: corpMarkPoint,
    });
    series.push({
      type: "line",
      name: "MA60",
      yAxisIndex: 0,
      data: broken.arrays[5],
      smooth: false,
      symbol: "none",
      lineStyle: { color: MA60_COLOR, width: 0.8, type: "dashed" },
      z: 6,
    });
    series.push({
      type: "line",
      name: "MA120",
      yAxisIndex: 0,
      data: broken.arrays[6],
      smooth: false,
      symbol: "none",
      lineStyle: { color: MA120_COLOR, width: 0.7, type: "dotted" },
      z: 6,
    });
    // Dividend price estimation curve — the PE-curve REPLACEMENT on the
    // Dividends page: same price axis as the candles (same units once
    // adjusted-space converted), dashed so it reads as a model line.
    if (hasDivEst && showDivEst) {
      series.push({
        type: "line",
        name: "Div Est",
        yAxisIndex: 0,
        data: broken.arrays[7],
        smooth: false,
        symbol: "none",
        color: DIV_EST_COLOR,
        lineStyle: { color: DIV_EST_COLOR, width: 1.1, type: "dashed", opacity: 0.9 },
        z: 7,
      });
    }
  }

  // RZ green fill UP from middle (always ≥0) on hidden twin axis
  const brokenM = breakArraysAtGaps(dates, [rzScore, rqScore]);
  series.push({
    type: "line",
    name: "cash borrow balance",
    yAxisIndex: 1,
    data: brokenM.arrays[0],
    smooth: false,
    symbol: "none",
    lineStyle: { color: UP_COLOR, width: 0.6, opacity: 0.7 },
    areaStyle: { color: UP_COLOR, opacity: 0.36 },
    z: 3,
  });
  series.push({
    type: "line",
    name: "sec borrow balance",
    yAxisIndex: 1,
    data: brokenM.arrays[1],
    smooth: false,
    symbol: "none",
    lineStyle: { color: DOWN_COLOR, width: 0.6, opacity: 0.7 },
    areaStyle: { color: DOWN_COLOR, opacity: 0.36 },
    z: 3,
  });

  // Trading-turnover bars (visible right axis)
  series.push({
    type: "bar",
    name: "Amount",
    yAxisIndex: 2,
    data: amtData,
    barWidth: "90%",
    z: 1,
  });

  return baseChartOption(themeMode, {
    grid: commonGrid({ left: 50, right: 50, bottom: 50 }),
    dataZoom: commonDataZoom({}, dataZoomStart, dataZoomEnd),
    tooltip: commonTooltip(themeMode, {
      formatter: (params: unknown) => {
        const arr = (Array.isArray(params) ? params : [params]) as Array<{
          axisValue?: string;
          marker?: string;
          seriesName?: string;
          value?: number | Array<number | null>;
        }>;
        if (arr.length === 0) return "";
        const dateStr = (arr[0].axisValue as string) || "";

        const makeHeader = (text: string) =>
          React.createElement(tooltipComponents.Header, null, text);
        const makeRow = (children: React.ReactNode, style?: React.CSSProperties) =>
          React.createElement(tooltipComponents.Row, { style }, children);
        const makeTextRow = (marker: string, name: string, text: React.ReactNode) =>
          makeRow([marker, " ", name, ": ", text]);
        const makeBoldRow = (marker: string, name: string, vstr: string) =>
          makeTextRow(marker, name, React.createElement(tooltipComponents.Bold, null, vstr));
        const makeOhlcRow = (marker: string, name: string, o: number | null, h: number | null, l: number | null, c: number | null) =>
          makeTextRow(marker, name,
            `O=${formatPriceValue(o, ohlcMode)} H=${formatPriceValue(h, ohlcMode)} L=${formatPriceValue(l, ohlcMode)} C=${formatPriceValue(c, ohlcMode)}`);

        const children: React.ReactNode[] = [];
        children.push(makeHeader(fmtDate(dateStr)));

        const corp = corpActionByDate.get(dateStr);
        if (corp) {
          const color = corp.type === "dividend" ? DIVIDEND_COLOR : SPLIT_COLOR;
          children.push(makeRow([
            React.createElement("span", { style: { color } }, "●"),
            " ",
            React.createElement(tooltipComponents.Bold, { style: { color } }, corp.text),
          ], { marginBottom: 4 }));
        }

        for (const p of arr) {
          if (p.value == null) continue;
          const name = p.seriesName ?? "";
          if (Array.isArray(p.value)) {
            const [o, cl, l, h] = p.value;
            if (o == null && cl == null && l == null && h == null) continue;
            children.push(makeOhlcRow(p.marker ?? "", name, o, h, l, cl));
          } else {
            const v = p.value as number;
            if (!Number.isFinite(v)) continue;
            let vstr: string;
            if (name === "Amount") {
              vstr = fmtNum(v) + " 亿";
            } else if (name === "cash borrow balance") {
              vstr = fmtMil(rzByDate.get(dateStr) ?? null);
            } else if (name === "sec borrow balance") {
              vstr = fmtMil(rqByDate.get(dateStr) ?? null);
            } else if (name.includes("remained")) {
              vstr = fmtMil(v);
            } else if (name.includes("RZ") || name.includes("RQ")) {
              vstr = fmtNum(v);
            } else {
              vstr = formatPriceValue(v, ohlcMode);
            }
            children.push(makeBoldRow(p.marker ?? "", name, vstr));
          }
        }

        const epsVal = epsByDate.get(dateStr);
        if (epsVal != null && Number.isFinite(epsVal)) {
          children.push(makeRow([
            React.createElement("span", { style: { color: PE_COLOR } }, "●"),
            " ",
            "EPS: ",
            React.createElement(tooltipComponents.Bold, null, `¥${fmtNum(epsVal, 4)}`),
          ]));
        }

        // Dividend price estimation curve — raw CNY value + the segment's
        // next ex-date / next dividend (the tooltip shows the RAW model
        // value even in percentage mode, where the plotted line is rebased).
        const de = divEstByDate.get(dateStr);
        if (showDivEst && de && de.raw != null && Number.isFinite(de.raw)) {
          const nextTxt = de.nextEx
            ? ` · next ex ${fmtDate(de.nextEx)}` +
              (de.nextDiv != null ? ` · D ${fmtNum(de.nextDiv, 3)}` : "")
            : " · open tail";
          children.push(makeRow([
            React.createElement("span", { style: { color: DIV_EST_COLOR } }, "●"),
            " ",
            "Div Est: ",
            React.createElement(tooltipComponents.Bold, null, `¥${fmtNum(de.raw, 3)}`),
            React.createElement("span", { style: { opacity: 0.75 } }, nextTxt),
          ]));
        }

        return renderReactElement(React.createElement(React.Fragment, null, children));
      },
    }),
    legend: commonLegend(themeMode, { type: "scroll" }),
    xAxis: {
      type: "category",
      data: dates,
      boundaryGap: true,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: {
        color: c.textColor,
        fontSize: 8,
        rotate: 0,
        formatter: (v: string) => fmtMonth(v), // monthly tick labels
        interval: Math.max(1, Math.floor(dates.length / 6)),
      },
      splitLine: { show: false },
    },
    yAxis: [
      {
        type: "value",
        scale: true,
        name: ohlcMode === "percentage" ? "%" : "Price",
        nameTextStyle: { color: c.textColor, fontSize: 9 },
        axisLine: { lineStyle: { color: c.axisLineColor } },
        axisLabel: {
          color: c.textColor,
          fontSize: 9,
          formatter: (v: number) => formatPriceValue(v, ohlcMode),
        },
        splitLine: { lineStyle: { color: c.splitLineColor, type: "dashed", opacity: 0.4 } },
      },
      {
        type: "value",
        scale: true,
        show: false,
        min: -marginAxisRange,
        max: marginAxisRange,
      },
      {
        type: "value",
        scale: true,
        name: "Amt (亿)",
        nameTextStyle: { color: c.textColor, fontSize: 9 },
        axisLine: { lineStyle: { color: c.axisLineColor } },
        axisLabel: {
          color: c.textColor,
          fontSize: 9,
          formatter: (v: number) => fmtNum(v) + " 亿",
        },
        splitLine: { show: false },
      },
    ],
    series,
  });
}

function ReturnBadges({ etf }: { etf: EtfBundle }) {
  // Use adjusted close so return badges reflect true total return (dividends
  // and splits folded in) rather than the raw price gap on corp-action days.
  const close = etf.rows.map((r) => r.adj_close ?? r.close);
  const r1m = retBadge(close, Math.min(21, close.length - 1));
  const r3m = retBadge(close, Math.min(63, close.length - 1));
  const r6m = retBadge(close, Math.min(126, close.length - 1));
  const rtot = retBadge(close, close.length - 1);

  const fmt = (v: number | null, label: string) => {
    if (v == null) return null;
    const color = v >= 0 ? UP_COLOR : DOWN_COLOR;
    return (
      <Chip
        key={label}
        label={`${label} ${v >= 0 ? "+" : ""}${fmtPct(v)}`}
        size="small"
        variant="outlined"
        sx={{
          fontSize: "0.65rem",
          height: 18,
          borderColor: color,
          color,
          fontWeight: 600,
        }}
      />
    );
  };

  return (
    <Stack direction="row" spacing={0.5} alignItems="center" flexWrap="wrap" useFlexGap>
      {fmt(r1m, "1M")}
      {fmt(r3m, "3M")}
      {fmt(r6m, "6M")}
      {fmt(rtot, "Tot")}
    </Stack>
  );
}

export default function EtfMarginPanel({ etf, showDivEst = false, defaultStartDate, defaultEndDate, onDateClick, insightPage = INSIGHT_PAGES.peBaseline }: Props) {
  const themeMode = useChartThemeMode();
  const allRows = etf.rows;
  // Chart x-axis dates (with gap-break inserts) — used by the onCanvasClick
  // handler to map a click index back to a date string. Computed once per
  // ETF; the buildOption function recomputes the same broken dates internally
  // for the series data.
  const chartDates = useMemo(
    () => breakArraysAtGaps(allRows.map((r) => r.date), [allRows.map(() => null)]).dates,
    [allRows],
  );
  // OHLC display mode — "percentage" (default) rebases OHLC + MAs to % change
  // from the first valid close; "absolute" shows raw prices.
  const [ohlcMode, setOhlcMode] = useState<OhlcMode>("percentage");
  // The button row's expansion panels are EXCLUSIVE (useExclusiveOpen):
  // at most one of Composition / Issuer / Holders / Feeder Funds is open —
  // clicking a button opens that panel and folds the others. The open
  // panel's content sets the ChartCard height (EXPANSION_PANEL_GROW). The
  // feeder-funds section renders the unified index→ETF→feeder table scoped
  // to this ETF's tracking index, with this ETF highlighted.
  const [openPanel, togglePanel, closePanels] = useExclusiveOpen<ExpansionPanel>();
  const compositionOpen = openPanel === "composition";
  const issuerOpen = openPanel === "issuer";
  const holdersOpen = openPanel === "holders";
  const feedersOpen = openPanel === "feeders";
  // Per-stock OHLC expansion open state (inside Composition) — when true
  // the card grows further to fit the stock chart below the pie charts.
  const [stockOhlcOpen, setStockOhlcOpen] = useState(false);
  // Shared button row (Composition + Issuer + Holders + Linked Feeder ETFs):
  // parent-owned refresh keys + loading spinners — all child panels run in
  // hideButton mode and render only their content (same contract as IndexPanel).
  const [compositionRefreshKey, setCompositionRefreshKey] = useState(0);
  const [compositionLoading, setCompositionLoading] = useState(false);
  const [holdersRefreshKey, setHoldersRefreshKey] = useState(0);
  const [holdersLoading, setHoldersLoading] = useState(false);
  const [issuerRefreshKey, setIssuerRefreshKey] = useState(0);
  const [issuerLoading, setIssuerLoading] = useState(false);
  const [feederRefreshKey, setFeederRefreshKey] = useState(0);
  const [feederLoading, setFeederLoading] = useState(false);

  const handleCompositionRefresh = () => {
    invalidateCacheForUrl(`/api/sec-composition?code=${etf.code}`);
    setCompositionRefreshKey((k) => k + 1);
  };
  const handleHoldersRefresh = () => {
    invalidateSecHoldersCache(etf.code);
    setHoldersRefreshKey((k) => k + 1);
  };
  const handleIssuerRefresh = () => {
    invalidateSecIssuerCache(etf.code);
    setIssuerRefreshKey((k) => k + 1);
  };
  const handleFeederRefresh = () => {
    if (etf.index_code) {
      invalidateCacheForUrl(`/api/sec-composition/linked-etfs?code=${etf.index_code}`);
    }
    invalidateCacheForPrefix("/api/sec-composition/linked-feeders");
    setFeederRefreshKey((k) => k + 1);
  };

  // Initial dataZoom window. When defaultStartDate/defaultEndDate are
  // provided (aligned to the shortest common time range across sibling
  // panels), the dataZoom initializes to the percentage covering that window
  // inside this ETF's full rows; otherwise the full range is shown.
  const dataZoomRange = useMemo<{ start: number; end: number }>(() => {
    let startIdx = 0;
    let endIdx = allRows.length - 1;
    if (defaultStartDate) {
      const idx = allRows.findIndex((r) => r.date >= defaultStartDate);
      if (idx >= 0) startIdx = idx;
    }
    if (defaultEndDate) {
      for (let i = allRows.length - 1; i >= 0; i--) {
        if (allRows[i].date <= defaultEndDate) {
          endIdx = i;
          break;
        }
      }
    }
    if (startIdx > endIdx) {
      startIdx = 0;
      endIdx = allRows.length - 1;
    }
    const n = allRows.length;
    if (n <= 1) return { start: 0, end: 100 };
    return {
      start: (startIdx / (n - 1)) * 100,
      end: (endIdx / (n - 1)) * 100,
    };
  }, [allRows, defaultStartDate, defaultEndDate]);

  // Collapse the open expansion panel (and the per-stock OHLC
  // sub-expansion) when the data changes (e.g., ETF switch or page change).
  useEffect(() => {
    closePanels();
    setStockOhlcOpen(false);
  }, [etf.code, allRows.length, defaultStartDate, defaultEndDate, closePanels]);

  const option = useMemo(
    () => buildOption(etf, themeMode, ohlcMode, showDivEst, dataZoomRange.start, dataZoomRange.end),
    [etf, themeMode, ohlcMode, showDivEst, dataZoomRange],
  );

  // Chart instance for the AI Ask screenshot.
  const aiAskChartRef = useRef<ECharts | null>(null);

  // AI Ask — reading guide lifted from the panel header doc; state carries
  // the CURRENT OHLC mode so the modal / LLM describe the view on screen.
  const docs = useDocs();
  const aiAskSpec = useMemo<AiAskSpec>(
    () => ({
      insight: insightPage,
      intro: docs.text("ui.etf-margin.panel", {
        code: etf.code,
        name: etf.name,
        isBond: etf.is_bond,
        divEst: showDivEst,
      }),
      instruments: [{ code: etf.code, name: etf.name, assetClass: "etf" }],
      series: compactDefined([
        docs.seriesEntry("ui.etf-margin.panel", etf.is_bond ? "bondClose" : "ohlc", {
          priceName: ohlcMode === "percentage"
            ? (etf.is_bond ? "Rebased %" : "OHLC %")
            : (etf.is_bond ? "Close" : "OHLC"),
          unit: ohlcMode === "percentage" ? "%" : "元",
        }),
        docs.seriesEntry("ui.etf-margin.panel", "ma20", { unit: ohlcMode === "percentage" ? "%" : "元" }),
        docs.seriesEntry("ui.etf-margin.panel", "ma60", { unit: ohlcMode === "percentage" ? "%" : "元" }),
        docs.seriesEntry("ui.etf-margin.panel", "ma120", { unit: ohlcMode === "percentage" ? "%" : "元" }),
        ...(showDivEst
          ? [docs.seriesEntry("ui.etf-margin.panel", "divEst", { unit: ohlcMode === "percentage" ? "%" : "元" })]
          : []),
        docs.seriesEntry("ui.etf-margin.panel", "rz"),
        docs.seriesEntry("ui.etf-margin.panel", "rq"),
        docs.seriesEntry("ui.etf-margin.panel", "amount"),
      ]),
      state: { ohlcMode },
      notes: [
        ...docs.notes("ui.etf-margin.panel", ["rebase", "scores"]),
        ...(showDivEst ? docs.notes("ui.etf-margin.panel", ["divEstAdjusted"]) : []),
      ],
    }),
    [docs, etf.code, etf.name, etf.is_bond, ohlcMode, showDivEst, insightPage],
  );
  const aiAskAddon = useAiAskAddon({
    title: `${etf.code} · ${etf.name}`,
    subtitle: `${etf.sector_label} / ${etf.industry_label}${etf.is_bond ? " · Bond ETF" : " · Equity ETF"}${etf.index_code ? ` · → ${etf.index_code} ${etf.index_name}` : ""}`,
    option,
    spec: aiAskSpec,
    getInstance: () => aiAskChartRef.current,
  });

  // Dynamic card height: the ONE open expansion panel grows the card so
  // its content fits inside the parent box (the panels are exclusive —
  // never summed); Composition grows further while its per-stock OHLC
  // sub-expansion is open.
  const cardHeight =
    BASE_CARD_HEIGHT +
    (openPanel ? EXPANSION_PANEL_GROW[openPanel] : 0) +
    (compositionOpen && stockOhlcOpen ? STOCK_OHLC_EXTRA_GROW : 0);

  return (
    <ChartCard
      title={`${etf.code} · ${etf.name}`}
      subtitle={`${etf.sector_label} / ${etf.industry_label}${etf.is_bond ? " · Bond ETF" : " · Equity ETF"}${etf.index_code ? ` · → ${etf.index_code} ${etf.index_name}` : ""}`}
      titleAddon={aiAskAddon}
      action={
        <Stack direction="row" spacing={0.5} alignItems="center" flexWrap="wrap" useFlexGap>
          <OhlcModeToggle value={ohlcMode} onChange={setOhlcMode} />
          <ReturnBadges etf={etf} />
        </Stack>
      }
      height={cardHeight}
    >
      <Box sx={{ width: "100%" }}>
        <EChart
          option={option}
          height={250}
          onReady={(c) => {
            aiAskChartRef.current = c;
          }}
          onCanvasClick={onDateClick ? (idx) => {
            const date = chartDates[idx];
            if (date) onDateClick(date);
          } : undefined}
        />
        {/* Shared button row — Composition, Issuer, Holders, and Linked
         * Feeder Funds toggles sit on the same horizontal line. EXCLUSIVE:
         * opening one folds the others (togglePanel). Child panels render
         * only their content; the buttons + refresh spinners are owned here
         * via hideButton + lifted refresh/loading state. */}
        <Box sx={{ display: "flex", alignItems: "center", gap: 0.5, flexWrap: "wrap" }}>
          <Button
            size="small"
            variant="outlined"
            startIcon={<PieChartIcon />}
            onClick={() => togglePanel("composition")}
            sx={{ fontSize: "0.7rem", textTransform: "none", mt: 0.5 }}
          >
            {compositionOpen ? "Hide Composition" : "Composition"}
          </Button>
          {compositionOpen && (
            <RefreshButton
              onClick={handleCompositionRefresh}
              loading={compositionLoading}
              size="tiny"
              tooltip={`Refresh composition for ${etf.code}`}
            />
          )}
          <Button
            size="small"
            variant="outlined"
            startIcon={<BusinessIcon />}
            onClick={() => togglePanel("issuer")}
            sx={{ fontSize: "0.7rem", textTransform: "none", mt: 0.5 }}
          >
            {issuerOpen ? "Hide Issuer" : "Issuer"}
          </Button>
          {issuerOpen && (
            <RefreshButton
              onClick={handleIssuerRefresh}
              loading={issuerLoading}
              size="tiny"
              tooltip={`Refresh issuer for ${etf.code}`}
            />
          )}
          <Button
            size="small"
            variant="outlined"
            startIcon={<PeopleIcon />}
            onClick={() => togglePanel("holders")}
            sx={{ fontSize: "0.7rem", textTransform: "none", mt: 0.5 }}
          >
            {holdersOpen ? "Hide Holders" : "Holders"}
          </Button>
          {holdersOpen && (
            <RefreshButton
              onClick={handleHoldersRefresh}
              loading={holdersLoading}
              size="tiny"
              tooltip={`Refresh holders for ${etf.code}`}
            />
          )}
          <Button
            size="small"
            variant="outlined"
            startIcon={<LinkIcon />}
            onClick={() => togglePanel("feeders")}
            sx={{ fontSize: "0.7rem", textTransform: "none", mt: 0.5 }}
          >
            {feedersOpen ? "Hide Index → ETF → Feeder Fund" : "Index → ETF → Feeder Fund"}
          </Button>
          {feedersOpen && (
            <RefreshButton
              onClick={handleFeederRefresh}
              loading={feederLoading}
              size="tiny"
              tooltip={`Refresh the tracking index → ETF → feeder fund chain for ${etf.code}`}
            />
          )}
        </Box>

        <CompositionPieChart
          code={etf.code}
          open={compositionOpen}
          onToggle={() => togglePanel("composition")}
          onStockOhlcOpenChange={setStockOhlcOpen}
          hideButton
          refreshKey={compositionRefreshKey}
          onLoadingChange={setCompositionLoading}
        />

        <SecIssuerPanel
          code={etf.code}
          open={issuerOpen}
          onToggle={() => togglePanel("issuer")}
          hideButton
          refreshKey={issuerRefreshKey}
          onLoadingChange={setIssuerLoading}
        />

        <SecHoldersTable
          code={etf.code}
          secType="etf"
          open={holdersOpen}
          onToggle={() => togglePanel("holders")}
          hideButton
          refreshKey={holdersRefreshKey}
          onLoadingChange={setHoldersLoading}
        />

        <LinkedEtfsFeedersTable
          code={etf.index_code}
          focusCode={etf.code}
          open={feedersOpen}
          onToggle={() => togglePanel("feeders")}
          hideButton
          refreshKey={feederRefreshKey}
          onLoadingChange={setFeederLoading}
        />
        {allRows.length < 40 && (
          <Alert severity="info" sx={{ mt: 0.5, py: 0.25 }} icon={false}>
            Insufficient data ({allRows.length} rows).
          </Alert>
        )}
      </Box>
    </ChartCard>
  );
}
