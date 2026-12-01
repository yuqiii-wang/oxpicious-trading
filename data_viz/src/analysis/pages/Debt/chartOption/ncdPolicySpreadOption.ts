/**
 * NCD-vs-policy-rate options (analysis.debt_ncd_policy_spread) — the
 * bank term-funding liquidity gauge in two stacked plots over the
 * shared date axis:
 *
 *   buildNcdYieldsOption    the 1Y NCD yield curves by rating with the
 *                           two PBoC policy-rate steps (MLF, 7D OMO) — %
 *   buildNcdSpreadsOption   each curve's spread over each policy rate —
 *                           bp (a policy-rate step meets a daily NCD
 *                           yield, so the spreads are plain lines)
 *
 * The policy rates are STEP series (a rate holds until the next
 * operation; the MLF leg ends 2025-04-28 — MLF is a multiple-price
 * tender since 2025-03, no single rate exists after). Neither plot
 * keeps a dataZoom slider (the page's first chart owns it).
 *
 * `focus` — the classification nav's picked rating curve (the RATING_SPECS
 * index, null = none): its lines thicken and draw on top while the other
 * two ratings dim to a trace, so the picked curve reads off the ladder
 * without the ladder disappearing. Styling only — the data is unchanged.
 */
import type {
  EChartsOption,
  LineSeriesOption,
  XAXisComponentOption,
  YAXisComponentOption,
} from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import {
  MUTED_PALETTE,
  OMO_RATE_COLOR,
  axisColors,
  commonDataZoom,
  commonGrid,
  creditRatingColor,
} from "@/theme/chart-palette";
import type { DebtNcdPolicySpreadRow } from "@shared/types";
import { fmtNum2, toBp } from "../constants";

/** Series names — must match the ui.debt.ncd-policy-spread docs seed. */
export const NCD_YIELD_SERIES = [
  "NCD AAA 1Y", "NCD AA+ 1Y", "NCD AA 1Y", "MLF rate", "OMO 7D rate",
] as const;
export const NCD_SPREAD_SERIES = [
  "AAA − MLF", "AA+ − MLF", "AA − MLF",
  "AAA − OMO 7D", "AA+ − OMO 7D", "AA − OMO 7D",
] as const;

/** The MLF leg keeps the Debt page's MLF orange; the OMO leg its policy blue. */
const MLF_RATE_COLOR = MUTED_PALETTE[1];

type NumberKey = {
  [K in keyof DebtNcdPolicySpreadRow]: DebtNcdPolicySpreadRow[K] extends number | null ? K : never;
}[keyof DebtNcdPolicySpreadRow];

const RATING_SPECS: ReadonlyArray<{
  idx: number;
  label: string;
  yieldKey: NumberKey;
  spreadMlf: NumberKey;
  spreadOmo: NumberKey;
  // The spread plot colors by ANCHOR (MLF orange vs OMO blue), so the
  // three ratings tell apart by dash pattern and width instead.
  width: number;
  type: "solid" | "dashed" | "dotted";
}> = [
  {
    idx: 0, label: "AAA",
    yieldKey: "ncd_aaa_1y", spreadMlf: "ncd_spread_mlf_aaa", spreadOmo: "ncd_spread_omo_aaa",
    width: 1.8, type: "solid",
  },
  {
    idx: 1, label: "AA+",
    yieldKey: "ncd_aa_plus_1y", spreadMlf: "ncd_spread_mlf_aa_plus", spreadOmo: "ncd_spread_omo_aa_plus",
    width: 1.2, type: "dashed",
  },
  {
    idx: 2, label: "AA",
    yieldKey: "ncd_aa_1y", spreadMlf: "ncd_spread_mlf_aa", spreadOmo: "ncd_spread_omo_aa",
    width: 1.0, type: "dotted",
  },
];

/** The focus styling — the picked rating's line width multiplier, and the
 *  trace opacity the other ratings dim to. */
const FOCUS_WIDTH_SCALE = 1.7;
const FOCUS_DIM_OPACITY = 0.25;

type LineStyle = { width: number; type: "solid" | "dashed" | "dotted"; opacity?: number };

/** One rating's line style under the nav's focus: the focused curve
 *  thickens, the others dim, no focus leaves every curve as drawn. */
function focusStyle(style: LineStyle, idx: number, focus: number | null): LineStyle {
  if (focus == null) return style;
  if (idx === focus) return { ...style, width: style.width * FOCUS_WIDTH_SCALE };
  return { ...style, opacity: FOCUS_DIM_OPACITY };
}

function ncdLine(
  name: string,
  data: (number | null)[],
  color: string,
  style: LineStyle,
  extra: Partial<LineSeriesOption> = {},
): LineSeriesOption {
  return {
    type: "line",
    name,
    data,
    showSymbol: false,
    connectNulls: true,
    sampling: "lttb",
    triggerLineEvent: false,
    lineStyle: { color, ...style },
    itemStyle: { color },
    ...extra,
  };
}

/** The shared category axis + one scaled value axis. */
function axes(
  axisDates: string[],
  mode: ThemeMode,
  leftName: string,
): { xAxis: XAXisComponentOption; yAxis: YAXisComponentOption } {
  const c = axisColors(mode);
  return {
    xAxis: {
      type: "category",
      data: axisDates,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9 },
    },
    yAxis: {
      type: "value",
      name: leftName,
      nameTextStyle: { color: c.textColor, fontSize: 9 },
      scale: true,
      axisLabel: { color: c.textColor, fontSize: 9 },
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
  };
}

export function buildNcdYieldsOption(
  axisDates: string[],
  rows: DebtNcdPolicySpreadRow[],
  mode: ThemeMode,
  focus: number | null = null,
): EChartsOption {
  const byDate = new Map<string, DebtNcdPolicySpreadRow>();
  for (const r of rows) byDate.set(r.date, r);
  const col = (key: NumberKey): (number | null)[] =>
    axisDates.map((d) => byDate.get(d)?.[key] ?? null);

  return baseChartOption(mode, {
    dataZoom: commonDataZoom(),
    grid: commonGrid({ bottom: 24 }),
    tooltip: commonTooltip(mode, { valueFormatter: fmtNum2 }),
    legend: { data: [...NCD_YIELD_SERIES] },
    ...axes(axisDates, mode, "rate (%)"),
    series: [
      ...RATING_SPECS.map((r) =>
        // the focused rating draws above its dimmed siblings
        ncdLine(`NCD ${r.label} 1Y`, col(r.yieldKey), creditRatingColor("ncd", r.idx),
          focusStyle({ width: 1.6, type: "solid" }, r.idx, focus),
          r.idx === focus ? { z: 10 } : {})),
      // A policy rate holds until the next operation — step lines.
      ncdLine("MLF rate", col("mlf_rate"), MLF_RATE_COLOR, { width: 1.8, type: "dashed" }, { step: "end" }),
      ncdLine("OMO 7D rate", col("omo_rate_7d"), OMO_RATE_COLOR, { width: 1.6, type: "dashed" }, { step: "end" }),
    ],
  });
}

export function buildNcdSpreadsOption(
  axisDates: string[],
  rows: DebtNcdPolicySpreadRow[],
  mode: ThemeMode,
  focus: number | null = null,
): EChartsOption {
  const byDate = new Map<string, DebtNcdPolicySpreadRow>();
  for (const r of rows) byDate.set(r.date, r);
  const bp = (key: NumberKey): (number | null)[] =>
    axisDates.map((d) => toBp(byDate.get(d)?.[key] ?? null));

  return baseChartOption(mode, {
    dataZoom: commonDataZoom(),
    grid: commonGrid({ bottom: 24 }),
    tooltip: commonTooltip(mode, { valueFormatter: fmtNum2 }),
    legend: { data: [...NCD_SPREAD_SERIES] },
    ...axes(axisDates, mode, "spread (bp)"),
    series: [
      ...RATING_SPECS.map((r) =>
        ncdLine(`${r.label} − MLF`, bp(r.spreadMlf), MLF_RATE_COLOR,
          focusStyle(r, r.idx, focus), r.idx === focus ? { z: 10 } : {})),
      ...RATING_SPECS.map((r) =>
        ncdLine(`${r.label} − OMO 7D`, bp(r.spreadOmo), OMO_RATE_COLOR,
          focusStyle(r, r.idx, focus), r.idx === focus ? { z: 10 } : {})),
    ],
  });
}
