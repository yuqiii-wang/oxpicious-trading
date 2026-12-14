/**
 * Shared plot pieces of the Macro page's CN-region monthly panels — the
 * PBoC monthly statistics (stats.v_pboc_monthly via GET /api/pboc/stats,
 * loaded by builds.pboc_stats). Every panel rides the debt feature's base
 * option (the zoom-aware month ticks, the time slider, the tooltip) and
 * builds its series from the palette's PBoC series constants
 * (theme/chart-palette — the plot declaration the panel registry's codes
 * derive from). The payload stores CNY amounts in yuan (元) since the
 * 2026-12-09 unit consolidation; `column()` converts them to the published
 * READING unit the axis names carry (亿元 ÷1e8, 万亿元 ÷1e12). Reserve
 * fields (亿美元 / 亿SDR / 万盎司) and the growth-% fields plot as stored.
 *
 * FOCUS: the classification nav's series pick reaches a panel as
 * `focusCode`; a panel plotting that code narrows to it (`focusSeries`) —
 * that one series on ONE visible axis carrying its own unit, the legend
 * dropped — so a small component reads without the dominant lines beside
 * it. Nothing focused plots the whole panel.
 */
import { useMemo } from "react";
import type { BarSeriesOption, LineSeriesOption, YAXisComponentOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import type { PbocMonthlyField, PbocMonthlyRow } from "@shared/types";
import type { ColoredPbocSeries, PbocMonthlySeries } from "@/theme/chart-palette";
import { MUTED_INLINE_COLOR, MUTED_PALETTE, axisColors, commonGrid } from "@/theme/chart-palette";
import type { AiAskSpec } from "@/shared/ai-ask";
import { useDocs } from "@/shared/docs";

/** Display divisors for the stored-yuan fields: ÷1e8 reads 亿元, ÷1e12
 *  reads 万亿元 — matching the axis names the panels already carry. The
 *  foreign-denominated reserve fields and the % fields are absent (stored
 *  value plotted). Keyed by the closed PbocMonthlyField union, so a field
 *  renamed in the payload type fails the build here. */
const YI = 1e8;
const WANYI = 1e12;
const FIELD_DISPLAY_DIVISOR: Partial<Record<PbocMonthlyField, number>> = {
  // AFRE flow — the PBoC publishes 亿元
  afre_flow: YI,
  afre_rmb_loans: YI,
  afre_fx_loans: YI,
  afre_entrusted_loans: YI,
  afre_trust_loans: YI,
  afre_undiscounted_ba: YI,
  afre_corporate_bonds: YI,
  afre_government_bonds: YI,
  afre_equity_financing: YI,
  afre_abs: YI,
  afre_loans_written_off: YI,
  // AFRE stock — the PBoC publishes 万亿元
  afre_stock: WANYI,
  afre_rmb_loans_stock: WANYI,
  afre_fx_loans_stock: WANYI,
  afre_entrusted_loans_stock: WANYI,
  afre_trust_loans_stock: WANYI,
  afre_undiscounted_ba_stock: WANYI,
  afre_corporate_bonds_stock: WANYI,
  afre_government_bonds_stock: WANYI,
  afre_equity_financing_stock: WANYI,
  afre_abs_stock: WANYI,
  afre_loans_written_off_stock: WANYI,
  // depository corporations survey — published 亿元
  net_foreign_assets: YI,
  domestic_credit: YI,
  claims_on_government: YI,
  claims_on_nonfin_sectors: YI,
  claims_on_other_fin_sectors: YI,
  m2: YI,
  m1: YI,
  m0: YI,
  corporate_demand_deposits: YI,
  demand_deposits: YI,
  payment_provisions: YI,
  quasi_money: YI,
  corporate_time_deposits: YI,
  time_deposits: YI,
  personal_deposits: YI,
  other_deposits: YI,
  deposits_excluded_m2: YI,
  bonds: YI,
  paid_in_capital: YI,
  other_items_net: YI,
  m1_comparable_balance: YI,
  // overseas RMB holdings — published 亿元
  overseas_equities: YI,
  overseas_bonds: YI,
  overseas_loans: YI,
  overseas_deposits: YI,
  overseas_total: YI,
};

/** A total line's color — the theme's text color, so the line reads over
 *  its muted stack on both themes. */
export function totalLineColor(mode: ThemeMode): string {
  return axisColors(mode).textColor;
}

/** Grids over the debt base option's axes: one visible axis needs no right
 *  margin; the money / credit aggregates (millions of 亿元) need a wider
 *  tick gutter. The left margins leave room for the tick labels AND the
 *  axis name beside them (see `leftAxis`). Module-level — a fresh object
 *  per render would dirty every panel's option memo. */
export const SINGLE_AXIS_GRID = commonGrid({ left: 80, right: 24, top: 28, bottom: 56 });
export const TWIN_AXIS_GRID = commonGrid({ left: 80, right: 64, top: 28, bottom: 56 });
export const WIDE_TICK_GRID = commonGrid({ left: 104, right: 64, top: 28, bottom: 56 });
export const WIDE_TICK_SINGLE_GRID = commonGrid({ left: 104, right: 24, top: 28, bottom: 56 });

export interface ValueAxisOpts {
  /** Tick-label formatter (the axis `name` carries the unit). */
  fmt?: (v: number) => string;
  /** The series color the axis belongs to (a right axis that owns a line). */
  color?: string;
  /** A stacked-composition axis: it starts at zero — a scaled (zero-less)
   *  axis would hide the stack's bottom segment. */
  fromZero?: boolean;
  /** An explicit axis floor over the data extent (ECharts `min`). */
  min?: (info: { min: number; max: number }) => number;
  /** The left-axis name gap for the million-scale tick gutter. */
  wideTick?: boolean;
}

function valueAxis(
  mode: ThemeMode,
  name: string,
  opts: ValueAxisOpts,
  nameGap: number,
): YAXisComponentOption {
  const c = axisColors(mode);
  const tint = opts.color ?? c.axisLineColor;
  return {
    type: "value",
    scale: !opts.fromZero,
    min: opts.min,
    name,
    nameLocation: "middle",
    nameGap,
    nameTextStyle: { color: opts.color ?? MUTED_INLINE_COLOR, fontSize: 10 },
    axisLine: { lineStyle: { color: tint } },
    axisLabel: { color: c.textColor, fontSize: 10, formatter: opts.fmt },
    splitLine: { lineStyle: { color: c.splitLineColor, type: "dashed", opacity: 0.5 } },
  };
}

/** The LEFT value axis — its name sits left of the tick gutter (`wideTick`
 *  widens the gap for the million-scale panels). */
export function leftAxis(
  mode: ThemeMode,
  name: string,
  opts: ValueAxisOpts = {},
): YAXisComponentOption {
  const { wideTick, ...axisOpts } = opts;
  return valueAxis(mode, name, axisOpts, wideTick ? 88 : 64);
}

/** The RIGHT value axis — its name sits in the right margin. */
export function rightAxis(
  mode: ThemeMode,
  name: string,
  opts: ValueAxisOpts = {},
): YAXisComponentOption {
  return valueAxis(mode, name, opts, 46);
}

/** The hidden second-axis slot the base option expects. */
export const HIDDEN_AXIS: YAXisComponentOption = { type: "value", show: false };

/** The axes of a FOCUSED panel: the one series on the visible axis, named
 *  in its own unit (whatever axis it usually rides). */
export function singleAxis(
  mode: ThemeMode,
  name: string,
  opts: ValueAxisOpts = {},
): YAXisComponentOption[] {
  return [leftAxis(mode, name, opts), HIDDEN_AXIS];
}

/** A payload column as a plot's data array (null where unpublished),
 *  converted from the stored yuan to the field's published reading unit
 *  (亿元 / 万亿元 — see FIELD_DISPLAY_DIVISOR). */
export function column(
  rows: readonly PbocMonthlyRow[],
  col: PbocMonthlyField,
): (number | null)[] {
  const d = FIELD_DISPLAY_DIVISOR[col] ?? 1;
  return rows.map((r) => (r[col] == null ? null : (r[col] as number) / d));
}

/** Stacked component bars — one series per constant, one common stack
 *  (ECharts stacks the positive and the negative legs apart). */
export function stackBars(
  series: readonly ColoredPbocSeries[],
  rows: readonly PbocMonthlyRow[],
  stack: string,
): BarSeriesOption[] {
  return series.map((s) => ({
    type: "bar",
    name: s.label,
    stack,
    yAxisIndex: s.axis ?? 0,
    data: column(rows, s.col),
    itemStyle: { color: s.color },
    barWidth: "90%",
    z: 1,
  }));
}

/** A line series of a series constant in its own color (`data` is passed
 *  in — a panel may hand a re-split column). */
export function lineOf(
  s: ColoredPbocSeries,
  data: (number | null)[],
  extra: LineSeriesOption = {},
): LineSeriesOption {
  // an extra lineStyle merges over the series' own color / width
  const { lineStyle, ...rest } = extra;
  return {
    type: "line",
    name: s.label,
    yAxisIndex: s.axis ?? 0,
    data,
    smooth: false,
    showSymbol: false,
    lineStyle: { color: s.color, width: 1.6, ...lineStyle },
    z: 3,
    ...rest,
  };
}

/** The panel's total line — the theme's text color, drawn over the stack. */
export function totalLine(
  s: PbocMonthlySeries,
  rows: readonly PbocMonthlyRow[],
  mode: ThemeMode,
): LineSeriesOption {
  const color = totalLineColor(mode);
  return {
    type: "line",
    name: s.label,
    data: column(rows, s.col),
    showSymbol: true,
    symbol: "circle",
    symbolSize: 3,
    lineStyle: { color, width: 1.8 },
    z: 5,
  };
}

/** The series constant the nav's focus selects among a panel's plotted
 *  series — null when nothing is focused or the panel does not plot it. */
export function focusSeries(
  focusCode: string | null | undefined,
  series: readonly PbocMonthlySeries[],
): PbocMonthlySeries | null {
  return focusCode ? series.find((s) => s.col === focusCode) ?? null : null;
}

/** Whether a series constant carries its own color (null-safe — a panel
 *  asks this of its `focused` series, which is null when nothing is). */
export function isColored(
  s: PbocMonthlySeries | null | undefined,
): s is ColoredPbocSeries {
  return typeof s?.color === "string";
}

/** A series moved onto the visible axis (a focused panel shows one axis). */
export function onVisibleAxis<T extends PbocMonthlySeries>(s: T): T {
  return { ...s, axis: 0 };
}

/** The legend override of a one-series panel — dropped (the title, the
 *  subtitle and the axis name already say what is plotted). */
export const NO_LEGEND: { legend?: null } = { legend: null };
export const FULL_LEGEND: { legend?: null } = {};

/** The panel's legend override: dropped when narrowed to one series. */
export function legendOverride(focused: PbocMonthlySeries | null): { legend?: null } {
  return focused ? NO_LEGEND : FULL_LEGEND;
}

/** The focused panel's subtitle. */
export function focusNote(focused: PbocMonthlySeries): string {
  return `Focused on ${focused.label} (${focused.col}) — pick the class to see the whole panel`;
}

/** The first month AFTER the last comparable-caliber M1 balance the PBoC
 *  published — where the revised definition (2025-01) takes over. 0 when
 *  the payload carries no appendix (nothing to split). */
export function m1RevisionIndex(rows: readonly PbocMonthlyRow[]): number {
  for (let i = rows.length - 1; i >= 0; i--) {
    if (rows[i].m1_comparable_balance != null) return i + 1;
  }
  return 0;
}

/** Whether the payload spans the M1 revision (a month after the appendix). */
export function hasM1Revision(dates: readonly string[], rows: readonly PbocMonthlyRow[]): boolean {
  const split = m1RevisionIndex(rows);
  return split > 0 && split < dates.length;
}

/** The vertical "M1 revision" markLine at the month the revised M1
 *  definition takes over (data-driven — call it under `hasM1Revision`). */
export function m1RevisionMarkLine(
  dates: readonly string[],
  rows: readonly PbocMonthlyRow[],
): LineSeriesOption["markLine"] {
  return {
    silent: true,
    animation: false,
    symbol: ["none", "none"],
    lineStyle: { color: MUTED_PALETTE[1], type: "dashed", width: 1, opacity: 0.55 },
    label: { formatter: "M1 revision", position: "insideEndTop", color: MUTED_PALETTE[1] },
    data: [{ xAxis: dates[m1RevisionIndex(rows)] }],
  };
}

/** The panel's AI-Ask spec from its docs seed (`ui.pboc.<panel>`). */
export function usePanelDocs(docId: string): AiAskSpec {
  const docs = useDocs();
  return useMemo<AiAskSpec>(
    () => ({ intro: docs.text(docId), series: docs.series(docId), notes: docs.notes(docId) }),
    [docs, docId],
  );
}
