/**
 * Money-Flow Bases option (the "money_flow" extras group's BASE columns)
 * — the base statistics the four money-flow signal families (VWAP /
 * MFI / CMF / A-D) are computed from, one line per picked base:
 * TP (typical price, price axis), Turnover / Signed flow / MFV / A/D
 * line (the turnover-based flows, 亿 axis), MFM (the −1..+1 multiplier,
 * right axis). At most TWO bases plot at once (the section caps the
 * picks), so at most one right axis rides beside the price axis — and
 * when a flow base AND the MFM multiplier are picked together (the one
 * two-right-axis combination), the chart SPLITS: the flow bases keep
 * the main grid's right axis and the MFM drops to the chart's BOTTOM
 * 20% band with its own right axis there (no two right axes share one
 * grid — user-directed 2026-12-08).
 *
 * NO slider of its own: the chart's visible window is the panel's one
 * synced zoomRange state (see ../types.ChartZoomRange) — the main plot's
 * slider drives it and this chart's inside zoom follows (either chart's
 * pan/zoom feeds back through the same state). Its rows share the main
 * plot's full-window history (the money_flow group serves the whole
 * series), so the index-based window + hover sync (shared/charts/
 * tooltipSync) is exact. In the split layout BOTH grids' x axes ride the
 * same inside zoom and the date labels sit under the bottom band.
 *
 * The hover tooltip carries the picked bases' values + the day's OHLCV
 * input mode (the words the Short-Term Movs chart uses — the base NULLs
 * are exactly the input-mode gaps).
 */
import type { EChartsOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import { fmtDate } from "@/shared/datetime";
import { fmtNum } from "@/lib/series";
import {
  axisColors,
  commonDataZoom,
  commonGrid,
} from "@/theme/chart-palette";
import { OHLCV_INPUT_MODE_WORDS } from "@/shared/components/signal-code-trend";
import type { MovAveSpreadMoneyFlowRow } from "@shared/types";
import type { ChartZoomRange } from "../types";
import {
  MONEY_FLOW_BASE_AXIS,
  MONEY_FLOW_BASE_COLORS,
  MONEY_FLOW_BASE_LABELS,
  MONEY_FLOW_BASE_VALUE_KEYS,
  type MoneyFlowBase,
} from "../constants";

/** The dense-line perf contract (time-slider-dev): lttb sampling, no
 *  per-segment hit-testing. */
function baseSeries(
  base: MoneyFlowBase,
  rows: MovAveSpreadMoneyFlowRow[],
  yAxisIndex: number,
  xAxisIndex: number,
) {
  return {
    name: MONEY_FLOW_BASE_LABELS[base],
    type: "line" as const,
    yAxisIndex,
    xAxisIndex,
    data: rows.map((r) => r[MONEY_FLOW_BASE_VALUE_KEYS[base]]),
    lineStyle: { width: 1.3, color: MONEY_FLOW_BASE_COLORS[base] },
    itemStyle: { color: MONEY_FLOW_BASE_COLORS[base] },
    symbol: "none" as const,
    sampling: "lttb" as const,
    triggerLineEvent: false,
    connectNulls: false,
  };
}

/** The layout's shape: the split is ON when a flow base and the MFM
 *  multiplier ride together (two right axes). */
export function moneyFlowBasesSplit(picks: readonly MoneyFlowBase[]): boolean {
  const flowPicked = picks.some((b) => MONEY_FLOW_BASE_AXIS[b] === "flow");
  return flowPicked && picks.includes("mfm");
}

export function buildMoneyFlowBasesOption(
  rows: MovAveSpreadMoneyFlowRow[],
  picks: readonly MoneyFlowBase[],
  mode: ThemeMode,
  zoom?: ChartZoomRange | null,
): EChartsOption {
  const c = axisColors(mode);
  const dates = rows.map((r) => r.date);
  const pricePicked = picks.includes("tp");
  const mfmPicked = picks.includes("mfm");
  const flowPicked = picks.some((b) => MONEY_FLOW_BASE_AXIS[b] === "flow");
  const split = moneyFlowBasesSplit(picks);

  // yAxis layout — no split: [price?] [flow?] [mfm offset]; split:
  // [price?] [flow] on grid 0 and the MFM axis alone on grid 1.
  const yAxis: EChartsOption["yAxis"] = [];
  const axisIndexOf = (base: MoneyFlowBase): number => {
    const kind = MONEY_FLOW_BASE_AXIS[base];
    if (split) {
      if (kind === "price") return 0;
      if (kind === "flow") return pricePicked ? 1 : 0;
      // mfm → grid 1's axis (after the picked grid-0 axes)
      return (pricePicked ? 1 : 0) + (flowPicked ? 1 : 0);
    }
    if (kind === "price") return 0;
    if (kind === "flow") return pricePicked ? 1 : 0;
    return (pricePicked ? 1 : 0) + (flowPicked ? 1 : 0);
  };
  if (pricePicked) {
    yAxis.push({
      type: "value",
      scale: true,
      gridIndex: 0,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9, formatter: (v: number) => fmtNum(v) },
      splitLine: { lineStyle: { color: c.splitLineColor } },
    });
  }
  if (flowPicked) {
    yAxis.push({
      type: "value",
      name: "亿",
      nameTextStyle: { color: c.textColor, fontSize: 9, padding: [0, 0, 0, -14] },
      gridIndex: 0,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      // the served flows are YUAN — the axis labels read 亿 (the page's
      // Amt axis convention: data stays raw, the formatter divides)
      axisLabel: { color: c.textColor, fontSize: 9, formatter: (v: number) => fmtNum(v / 1e8, 1) },
      splitLine: { show: !pricePicked, lineStyle: { color: c.splitLineColor } },
    });
  }
  if (mfmPicked) {
    yAxis.push({
      type: "value",
      min: -1.15,
      max: 1.15,
      interval: 0.5,
      gridIndex: split ? 1 : 0,
      position: "right",
      // the split keeps one right axis per grid — nothing to offset from
      offset: 0,
      axisLine: { show: true, lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9 },
      splitLine: { show: false },
    });
  }

  const xAxisBase = {
    type: "category" as const,
    data: dates,
    axisLine: { lineStyle: { color: c.axisLineColor } },
  };
  const xAxis: EChartsOption["xAxis"] = split
    ? [
        // the top grid hides its date labels — the bottom band carries them
        { ...xAxisBase, gridIndex: 0, axisLabel: { show: false } },
        { ...xAxisBase, gridIndex: 1, axisLabel: { color: c.textColor, fontSize: 9 } },
      ]
    : [{ ...xAxisBase, axisLabel: { color: c.textColor, fontSize: 9 } }];

  const grid: EChartsOption["grid"] = split
    ? [
        // The MFM band owns the chart's bottom 20% (user-directed); the
        // MAIN grid's y-axes EXTEND down to just above the band (user-
        // directed 2026-12-08 "extend y-axis ... to avoid overlap" — the
        // main grid spans top 18 → 70%, the band 72% → 92%, and the date
        // labels sit under the band).
        commonGrid({ left: 56, right: 44, top: 18, bottom: "30%" }),
        { left: 56, right: 44, bottom: 24, height: "20%" },
      ]
    : [
        commonGrid({
          left: 56,
          right: flowPicked || mfmPicked ? 44 : 16,
          bottom: 24,
          top: 18,
        }),
      ];

  return baseChartOption(mode, {
    grid,
    // Inside zoom only — no slider: the shared zoomRange state (the main
    // plot's slider) drives this window; the split drives BOTH grids' x
    // axes with one zoom.
    dataZoom: commonDataZoom(
      split ? { xAxisIndex: [0, 1] } : undefined,
      zoom?.start,
      zoom?.end,
    ).filter((dz) => dz.type === "inside"),
    legend: { data: picks.map((b) => MONEY_FLOW_BASE_LABELS[b]) },
    tooltip: commonTooltip(mode, {
      formatter: (params: unknown) => {
        const arr = Array.isArray(params) ? params : [params];
        const first = arr[0] as { dataIndex?: number; axisValueLabel?: string };
        const row = first?.dataIndex != null ? rows[first.dataIndex] : undefined;
        if (!row) return "";
        const lines = [first.axisValueLabel ?? fmtDate(row.date)];
        for (const p of arr) {
          const q = p as { seriesName?: string; marker?: string; dataIndex?: number };
          const r2 = q.dataIndex != null ? rows[q.dataIndex] : undefined;
          if (r2 == null) continue;
          const base = picks.find((b) => MONEY_FLOW_BASE_LABELS[b] === q.seriesName);
          if (base == null) continue;
          const v = r2[MONEY_FLOW_BASE_VALUE_KEYS[base]];
          // the flows read 亿 (the served values are yuan); MFM plain
          const isFlow = MONEY_FLOW_BASE_AXIS[base] === "flow";
          const unit = isFlow ? " 亿" : "";
          const shown = v == null ? null : isFlow ? v / 1e8 : v;
          lines.push(
            `${q.marker ?? ""}${q.seriesName} ${shown == null ? "—" : fmtNum(shown) + unit}`,
          );
        }
        lines.push(`input: ${OHLCV_INPUT_MODE_WORDS[row.input_mode]}`);
        return lines.join("<br/>");
      },
    }),
    xAxis,
    yAxis,
    series: picks.map((b) =>
      baseSeries(b, rows, axisIndexOf(b), split && MONEY_FLOW_BASE_AXIS[b] === "mfm" ? 1 : 0),
    ),
  });
}
