/**
 * The CN region's panels for the Macro page's classification-nav
 * resolution (features/macro/regions.ts): each panel declares the
 * classified macro series it plots (`stats.macro_classification.code`, L1
 * `CN` 中国宏观) — the nav narrows the page by these codes.
 *
 * A hand declaration, unlike the US / Global regions: a classified code is
 * the series' source column (stats.v_cn_macro_series), while a panel reads
 * the debt payload's lifecycle columns of the SAME PBoC table (the outright
 * repo panel draws the start / end / cumulative legs of
 * stats.debt_outright_repo + stats.debt_mlf, the OMO panel the rate and the
 * repo lifecycle of stats.debt_omo + stats.debt_repo). `mlf_quantity` is
 * declared although the classification hides it today (its record ends
 * 2024-08) — it becomes pickable the day its data returns.
 *
 * The monthly panels (./monthly — the PBoC monthly statistics,
 * stats.v_pboc_monthly) are listed apart: the region mounts them through
 * one section with its own fetch. Where the plotted column IS the
 * classification code the codes ride the palette's series constants (never
 * a second hand-typed copy).
 */
import {
  AFRE_FLOW_SERIES,
  AFRE_FLOW_TOTAL,
  AFRE_STOCK_GROWTH_SERIES,
  AFRE_STOCK_TOTAL,
  PBOC_CREDIT_SERIES,
  PBOC_DOMESTIC_CREDIT_SERIES,
  PBOC_M1_REVISED_SERIES,
  PBOC_MONEY_GROWTH_SERIES,
  PBOC_MONEY_SERIES,
  PBOC_NFA_SERIES,
  PBOC_OVERSEAS_SERIES,
  PBOC_OVERSEAS_TOTAL_SERIES,
  PBOC_RESERVE_SERIES,
  PBOC_RESERVE_TOTAL_SERIES,
} from "@/theme/chart-palette";
import type { MacroPanelSpec } from "../macro/types";

/** The policy-side panels (daily, the debt family's payload). */
const CN_POLICY_PANELS: readonly MacroPanelSpec[] = [
  { id: "outright", codes: ["outright_repo_quantity", "mlf_quantity"] },
  {
    id: "omo",
    codes: [
      "omo_rate",
      "omo_rate_1d",
      "omo_quantity",
      "omo_quantity_1d",
      "repo_net_injection",
      "repo_cumulative",
    ],
  },
  { id: "lpr", codes: ["lpr_1y", "lpr_5y"] },
];

/** The monthly-statistics panels (社会融资 / 货币信贷 / 官方储备 / 境外人民币资产). */
export const CN_MACRO_MONTHLY_PANELS: readonly MacroPanelSpec[] = [
  {
    id: "afre-flow",
    codes: [...AFRE_FLOW_SERIES.map((s) => s.col), AFRE_FLOW_TOTAL.col],
  },
  {
    id: "afre-stock",
    codes: [AFRE_STOCK_TOTAL.col, ...AFRE_STOCK_GROWTH_SERIES.map((s) => s.col)],
  },
  { id: "money", codes: PBOC_MONEY_SERIES.map((s) => s.col) },
  {
    id: "money-growth",
    codes: [...PBOC_MONEY_GROWTH_SERIES.map((s) => s.col), PBOC_M1_REVISED_SERIES.col],
  },
  {
    id: "credit",
    codes: [
      ...PBOC_CREDIT_SERIES.map((s) => s.col),
      PBOC_DOMESTIC_CREDIT_SERIES.col,
      PBOC_NFA_SERIES.col,
    ],
  },
  {
    id: "reserve",
    codes: [...PBOC_RESERVE_SERIES.map((s) => s.col), PBOC_RESERVE_TOTAL_SERIES.col],
  },
  {
    id: "overseas",
    codes: [...PBOC_OVERSEAS_SERIES.map((s) => s.col), PBOC_OVERSEAS_TOTAL_SERIES.col],
  },
];

export const CN_MACRO_PANELS: readonly MacroPanelSpec[] = [
  ...CN_POLICY_PANELS,
  ...CN_MACRO_MONTHLY_PANELS,
];
