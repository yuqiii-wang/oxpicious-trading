/**
 * The Global region's sections — pure plot specs, no components. Each
 * asset-class section is ONE panel of the Macro page (an id + its header):
 * GlobalMacroRegion renders it as ONE parent box with the section's plots
 * stacked inside (the in-card multi-plot pattern), and ./panels.ts derives
 * the panel's classified series from the plot series — the plotted code IS
 * the classification code (`stats.macro_classification.code`, L1 `GLOBAL`
 * 全球宏观).
 */
import {
  MACRO_SGE_COLOR,
  MACRO_COMEX_COLOR,
  MACRO_ENERGY_COLOR,
  MACRO_CRYPTO_COLOR,
} from "@/theme/chart-palette";
import { MACRO_TWIN_AXES, macroSingleAxis, type MacroAxisSpec } from "./base-option";

export interface MacroSeriesSpec {
  code: string;
  label: string;
  color: string;
  yAxisIndex: number;
}

/** One plot inside a section box: [0] is the main plot (the card's own
 *  chart, the ONLY time slider); the rest render as slider-less footer
 *  plots that follow the main plot's window. */
export interface MacroPlotSpec {
  /** Main plot: the card title · footer plots: the caption title. */
  title: string;
  /** Main plot: the card subtitle · footer plots: the caption note. */
  subtitle: string;
  series: MacroSeriesSpec[];
  axes: MacroAxisSpec[];
}

/** One asset-class section = one Macro-page panel. */
export interface MacroSectionSpec {
  /** Panel id the Macro page's nav resolution mounts the section by. */
  id: string;
  /** The section header above the box. */
  title: string;
  caption: string;
  plots: MacroPlotSpec[];
}

/** Module-level constants — the option memos key on this identity
 *  (ui-charts: never a fresh array per render). */
export const GLOBAL_SECTIONS: readonly MacroSectionSpec[] = [
  {
    id: "metals",
    title: "Precious Metals 贵金属",
    caption: "SGE onshore spot (CNY) vs COMEX offshore main continuous (USD)",
    plots: [
      {
        title: "Gold 黄金 — SGE spot vs COMEX main continuous",
        subtitle: "Au99.99 (CNY/克, left) · GC (USD/ozt, right)",
        axes: MACRO_TWIN_AXES,
        series: [
          { code: "Au99.99", label: "SGE Au99.99 (CNY/克)", color: MACRO_SGE_COLOR, yAxisIndex: 0 },
          { code: "GC", label: "COMEX GC (USD/ozt)", color: MACRO_COMEX_COLOR, yAxisIndex: 1 },
        ],
      },
      {
        title: "Silver 白银 — SGE spot vs COMEX main continuous",
        subtitle: "Ag99.99 (CNY/kg, left) · SI (USD/ozt, right)",
        axes: MACRO_TWIN_AXES,
        series: [
          { code: "Ag99.99", label: "SGE Ag99.99 (CNY/kg)", color: MACRO_SGE_COLOR, yAxisIndex: 0 },
          { code: "SI", label: "COMEX SI (USD/ozt)", color: MACRO_COMEX_COLOR, yAxisIndex: 1 },
        ],
      },
    ],
  },
  {
    id: "energy",
    title: "Energy 能源",
    caption: "NYMEX main continuous — natural gas · WTI crude oil",
    plots: [
      {
        title: "Natural Gas 天然气 — NYMEX Henry Hub main continuous",
        subtitle: "NG (USD/MMBtu)",
        axes: macroSingleAxis("USD/MMBtu"),
        series: [
          { code: "NG", label: "NYMEX NG (USD/MMBtu)", color: MACRO_ENERGY_COLOR, yAxisIndex: 0 },
        ],
      },
      {
        title: "Crude Oil 原油 — NYMEX WTI main continuous",
        subtitle: "CL (USD/bbl)",
        axes: macroSingleAxis("USD/bbl"),
        series: [
          { code: "CL", label: "NYMEX CL (USD/bbl)", color: MACRO_ENERGY_COLOR, yAxisIndex: 0 },
        ],
      },
    ],
  },
  {
    id: "crypto",
    title: "Crypto 加密货币",
    caption: "Binance public-mirror daily bars (USDT pair as the USD proxy)",
    plots: [
      {
        title: "Bitcoin 比特币 — Binance daily",
        subtitle: "BTC (USD)",
        axes: macroSingleAxis("USD"),
        series: [
          { code: "BTC", label: "BTC (USD)", color: MACRO_CRYPTO_COLOR, yAxisIndex: 0 },
        ],
      },
      {
        title: "Ethereum 以太坊 — Binance daily",
        subtitle: "ETH (USD)",
        axes: macroSingleAxis("USD"),
        series: [
          { code: "ETH", label: "ETH (USD)", color: MACRO_CRYPTO_COLOR, yAxisIndex: 0 },
        ],
      },
    ],
  },
];
