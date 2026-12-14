/**
 * moneyFlowSignalCurveOption — the four MONEY-FLOW families' chart on
 * the Short-Term Movs signals surface (vwap / mfi / cmf / ad,
 * 2026-12-07): the security's close with the picked family's own
 * TRIGGER axes from analysis.mov_ave_money_flow, and the family's signal
 * events as the shared buy ▲ / sell ▼ markers anchored ON THE CLOSE
 * CURVE (the crowdedness / volatility charts' treatment — the actions
 * read on the traded curve, the indicator curves stay the trigger
 * evidence beside them). One builder, one per-family spec: the four
 * families share a source table and a chart shape (close + indicator
 * curves + reference lines).
 *
 *   vwap  close + VWAP(20) + the month-to-date VWAP on ONE price axis,
 *         with the ±2σ stretch band around VWAP(20) (σ = the
 *         volume-weighted band sd; k = 2 is the middle stretch
 *         candidate — the engine's k grid is 1.5 / 2 / 2.5)
 *   mfi   close + MFI(14) / MFI(10) on a fixed 0..100 axis (the index's
 *         bounded range; the tail bars are the cells' own ADAPTIVE
 *         quantiles — no fixed threshold line is drawn)
 *   cmf   close + CMF(20) with the zero line and the ±0.10 cross buffers
 *   ad    close + the A/D oscillator (EMA3 − EMA10, zero line) and the
 *         A/D line (the running Σ money-flow volume) on its own offset
 *         axis — both in 亿元
 *
 * Data: the "money_flow" extras group (GET /api/analysis/mov-ave-spread/
 * extras?metrics=money_flow — fetchMovAveSpreadMoneyFlow); the parent
 * panel owns the response and feeds every family's chart. The tooltip
 * carries the day's OHLCV INPUT MODE — a NULL indicator on a close-only
 * / no-volume day reads as such, never as a missing value.
 *
 * Every series is a root-typed literal (the volSignalCurveOption
 * precedent: the shared signalMarker layer types through the root
 * SeriesOption).
 */
import type { EChartsOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import type {
  MoneyFlowFamily,
  MovAveSpreadMoneyFlowRow,
} from "@shared/types";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import {
  BOLL_BAND_COLOR,
  BOLL_BAND_FILL,
  MA20_COLOR,
  MA252_COLOR,
  MA60_COLOR,
  PALETTE_HI,
  axisColors,
  commonDataZoom,
  commonGrid,
  type AxisColors,
} from "@/theme/chart-palette";
import { fmtDate } from "@/shared/datetime/display";
import { fmtNum, fmtYi } from "@/lib/series";
import {
  signalEventScatterSeries,
  type SignalEventPoint,
} from "@/shared/charts/signalMarker";
import { OHLCV_INPUT_MODE_WORDS } from "@/shared/components/signal-code-trend/moneyFlow";

type ValueAxis = import("echarts").YAXisComponentOption;

/** The σ multiple of the drawn VWAP(20) band — the middle stretch
 *  candidate of the engine's k grid (1.5 / 2 / 2.5). */
const VWAP_BAND_K = 2;

/** One plotted indicator curve (the indicator axis index — the close
 *  owns axis 0). */
interface CurveSpec {
  name: string;
  col: "vwap_20" | "vwap_month" | "mfi_14" | "mfi_10" | "cmf_20"
    | "ad_osc" | "ad_line";
  color: string;
  width: number;
  dashed?: boolean;
  axis: number;
  /** tooltip digits; "yi" = a yuan amount worded in 亿元 */
  digits: number | "yi";
}

interface IndicatorAxisSpec {
  name: string;
  fmt: (v: number) => string;
  min?: number;
  max?: number;
  /** offset further left of the right edge (a second same-side axis —
   *  ECharts does not auto-offset same-side axes) */
  offset?: number;
}

interface FamilySpec {
  curves: CurveSpec[];
  /** the right-side indicator axes in order (axis 1..) — more than one
   *  widens the grid's right margin (their label columns stack) */
  axes: IndicatorAxisSpec[];
  /** horizontal guide levels on the FIRST indicator axis (the zero
   *  line, the cross buffers); 0 draws solid, the rest dashed */
  guides?: readonly number[];
  /** the grid's right margin — wider when a second axis offsets */
  right?: number;
}

/** The plotted TRIGGER axes per family — the rule cells' own inputs. */
const FAMILY_SPECS: Record<MoneyFlowFamily, FamilySpec> = {
  vwap: {
    curves: [
      { name: "VWAP(20)", col: "vwap_20", color: MA20_COLOR, width: 1.4, axis: 0, digits: 2 },
      {
        name: "VWAP month-to-date", col: "vwap_month", color: MA252_COLOR,
        width: 1.2, dashed: true, axis: 0, digits: 2,
      },
    ],
    axes: [],
  },
  mfi: {
    curves: [
      { name: "MFI(14)", col: "mfi_14", color: MA20_COLOR, width: 1.4, axis: 1, digits: 1 },
      { name: "MFI(10)", col: "mfi_10", color: MA60_COLOR, width: 1.2, axis: 1, digits: 1 },
    ],
    axes: [{ name: "MFI", fmt: (v) => String(Math.round(v)), min: 0, max: 100 }],
  },
  cmf: {
    curves: [
      { name: "CMF(20)", col: "cmf_20", color: MA20_COLOR, width: 1.4, axis: 1, digits: 3 },
    ],
    axes: [{ name: "CMF(20)", fmt: (v) => fmtNum(v, 2) }],
    guides: [0, 0.1, -0.1],
  },
  ad: {
    curves: [
      { name: "A/D oscillator", col: "ad_osc", color: MA20_COLOR, width: 1.4, axis: 1, digits: "yi" },
      { name: "A/D line", col: "ad_line", color: MA60_COLOR, width: 1.2, axis: 2, digits: "yi" },
    ],
    axes: [
      { name: "osc (亿)", fmt: fmtYiAxis },
      { name: "A/D line (亿)", fmt: fmtYiAxis, offset: 56 },
    ],
    guides: [0],
    right: 150,
  },
};

function fmtYiAxis(v: number): string {
  return `${Math.round(v / 1e8)}亿`;
}

function fmtValue(v: number | null, digits: number | "yi"): string {
  return digits === "yi" ? fmtYi(v, 1)
    : v == null || !Number.isFinite(v) ? "—" : fmtNum(v, digits);
}

/** The left-hand price axis (the close; the vwap family's VWAP lines
 *  share it — one price scale). */
function priceAxis(c: AxisColors, name: string): ValueAxis {
  return {
    type: "value",
    scale: true,
    name,
    nameTextStyle: { color: c.textColor, fontSize: 9 },
    axisLabel: {
      color: c.textColor,
      fontSize: 9,
      formatter: (v: number) => Math.round(v).toLocaleString("en-US"),
    },
    splitLine: { lineStyle: { color: c.splitLineColor, type: "dashed", opacity: 0.4 } },
  };
}

/** A right-hand indicator axis (no split lines — the price axis's grid
 *  is the one grid). */
function indicatorAxis(c: AxisColors, a: IndicatorAxisSpec): ValueAxis {
  return {
    type: "value",
    position: "right",
    scale: true,
    name: a.name,
    nameTextStyle: { color: c.textColor, fontSize: 9 },
    axisLine: { show: false },
    axisTick: { show: false },
    splitLine: { show: false },
    axisLabel: { color: c.textColor, fontSize: 9, formatter: a.fmt },
    ...(a.min != null ? { min: a.min } : {}),
    ...(a.max != null ? { max: a.max } : {}),
    ...(a.offset != null ? { offset: a.offset } : {}),
  };
}

/** Horizontal guide levels on the indicator axis — the zero line
 *  solid, the buffered cross levels dashed. */
function guideMarkLine(
  c: AxisColors,
  levels: readonly number[],
): import("echarts").MarkLineComponentOption {
  return {
    silent: true,
    symbol: "none",
    label: { show: false },
    data: levels.map((y) => ({
      yAxis: y,
      lineStyle: {
        color: c.axisLineColor,
        width: 1,
        type: y === 0 ? "solid" : "dashed",
        opacity: y === 0 ? 0.9 : 0.6,
      },
    })),
  };
}

export interface MoneyFlowSignalCurveOpts {
  /** The signal-history events marked on the chart (the picked
   *  family's population), anchored per date on the close curve. */
  signalEvents?: readonly SignalEventPoint[];
  /** The SELECTED signal date — its marker(s) draw enlarged with a
   *  glow (the expanded date's emphasis). Null = none. */
  selectedDate?: string | null;
}

export function buildMoneyFlowSignalCurveOption(
  family: MoneyFlowFamily,
  rows: MovAveSpreadMoneyFlowRow[],
  mode: ThemeMode,
  opts?: MoneyFlowSignalCurveOpts,
): EChartsOption {
  const c = axisColors(mode);
  const spec = FAMILY_SPECS[family];
  const dates = rows.map((r) => r.date);
  const series: EChartsOption["series"] = [];

  // 1. the close line FIRST (the family's markers anchor on it; the
  //    indicator curves paint on top)
  series.push({
    name: "Close",
    type: "line",
    yAxisIndex: 0,
    data: rows.map((r) => r.close),
    showSymbol: false,
    lineStyle: { width: 1.5, color: PALETTE_HI, opacity: 0.9 },
    itemStyle: { color: PALETTE_HI },
    emphasis: { focus: "series" },
  });

  // 2. the vwap family's ±kσ stretch band around VWAP(20) — the
  //    between-two-levels stack idiom (the MA-Spread Bollinger band's):
  //    an invisible base + the delta area, then the two dashed edges
  if (family === "vwap") {
    const k = VWAP_BAND_K;
    const lower = rows.map((r) =>
      r.vwap_20 != null && r.vwap_20_sd != null ? r.vwap_20 - k * r.vwap_20_sd : null);
    const upper = rows.map((r) =>
      r.vwap_20 != null && r.vwap_20_sd != null ? r.vwap_20 + k * r.vwap_20_sd : null);
    const delta = upper.map((u, i) => {
      const lo = lower[i];
      return u != null && lo != null ? u - lo : null;
    });
    series.push(
      {
        name: "_vwapBandBase",
        type: "line",
        yAxisIndex: 0,
        data: lower,
        stack: "vwapBand",
        showSymbol: false,
        lineStyle: { opacity: 0 },
        areaStyle: { opacity: 0 },
        tooltip: { show: false },
        z: 1,
      },
      {
        name: "_vwapBandDelta",
        type: "line",
        yAxisIndex: 0,
        data: delta,
        stack: "vwapBand",
        showSymbol: false,
        lineStyle: { opacity: 0 },
        areaStyle: { color: BOLL_BAND_FILL, opacity: 0.08 },
        tooltip: { show: false },
        z: 1,
      },
      {
        name: `VWAP(20) +${k}σ`,
        type: "line",
        yAxisIndex: 0,
        data: upper,
        showSymbol: false,
        lineStyle: { color: BOLL_BAND_COLOR, width: 1, type: "dashed", opacity: 0.7 },
        itemStyle: { color: BOLL_BAND_COLOR },
        z: 4,
      },
      {
        name: `VWAP(20) −${k}σ`,
        type: "line",
        yAxisIndex: 0,
        data: lower,
        showSymbol: false,
        lineStyle: { color: BOLL_BAND_COLOR, width: 1, type: "dashed", opacity: 0.7 },
        itemStyle: { color: BOLL_BAND_COLOR },
        z: 4,
      },
    );
  }

  // 3. the family's indicator curves (the first carries the guide lines)
  spec.curves.forEach((cv, i) => {
    series.push({
      name: cv.name,
      type: "line",
      yAxisIndex: cv.axis,
      data: rows.map((r) => r[cv.col]),
      showSymbol: false,
      connectNulls: false,
      lineStyle: { width: cv.width, color: cv.color, type: cv.dashed ? "dashed" : "solid" },
      itemStyle: { color: cv.color },
      emphasis: { focus: "series" },
      ...(i === 0 && spec.guides ? { markLine: guideMarkLine(c, spec.guides) } : {}),
    });
  });

  // 4. the family's events as the shared marker layer's points,
  //    anchored on the close curve (axis 0)
  const events = opts?.signalEvents ?? [];
  if (events.length > 0) {
    const yByDate = new Map<string, number | null | undefined>();
    rows.forEach((r) => {
      yByDate.set(r.date, r.close);
    });
    const markerSeries = signalEventScatterSeries(events, yByDate, {
      selectedDate: opts?.selectedDate ?? null,
      axisIndices: { xAxisIndex: 0, yAxisIndex: 0 },
      z: 12,
    });
    series.push(...markerSeries);
  }

  return baseChartOption(mode, {
    // a right-hand indicator axis names itself at its top end — below
    // the legend band (the shared top=32 puts the name into the legend)
    grid: commonGrid({
      bottom: 50,
      // an explicit undefined would UNSET the kit's default right margin
      ...(spec.right != null ? { right: spec.right } : {}),
      top: spec.axes.length > 0 ? 46 : 32,
    }),
    dataZoom: commonDataZoom(),
    tooltip: commonTooltip(mode, {
      formatter: (params: unknown) => {
        const arr = (Array.isArray(params) ? params : [params]) as Array<{
          dataIndex?: number;
        }>;
        const idx = arr[0]?.dataIndex ?? 0;
        const r = rows[idx];
        if (!r) return "";
        const lines = [
          fmtDate(r.date),
          `Input: ${OHLCV_INPUT_MODE_WORDS[r.input_mode]}`,
          `Close: ${fmtValue(r.close, 2)}`,
        ];
        for (const cv of spec.curves) {
          lines.push(`${cv.name}: ${fmtValue(r[cv.col], cv.digits)}`);
        }
        if (family === "vwap") {
          const sd = r.vwap_20_sd;
          const dev = r.vwap_20_dev;
          lines.push(`VWAP(20) σ: ${fmtValue(sd, 2)}`
            + (dev != null && Number.isFinite(dev) ? ` · close ${fmtNum(dev, 2)}σ` : ""));
        }
        return lines.join("<br/>");
      },
    }),
    legend: {
      data: series
        .map((s) => (s != null && "name" in s ? String(s.name) : null))
        .filter((n): n is string => n != null && !n.startsWith("_")),
    },
    xAxis: {
      type: "category",
      data: dates,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9, formatter: (v: string) => fmtDate(v) },
    },
    yAxis: [
      priceAxis(c, family === "vwap" ? "Price" : "Close"),
      ...spec.axes.map((a) => indicatorAxis(c, a)),
    ],
    series,
  });
}
