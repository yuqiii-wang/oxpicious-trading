/**
 * MA-Spread classification meta query — the sec_classification JOIN shared
 * by listMovAveSpreadCodes (filter maps), listMovAveSpreadThemes and
 * listMovAveSpreadStrategyThemes.
 * Split out of the former monolithic mov-ave-spreads.ts.
 */
import type { QueryResultRow } from "pg";
import type { MaSpreadSecType } from "@shared/types";

/** Whitelisted sec_type → sec_classification type discriminator (safe for
 *  string interpolation in the SQL). */
export const MA_SPREAD_META_TYPE: Record<MaSpreadSecType, string> = {
  etf: "etf",
  index: "index",
  stock: "stock",
  // Unused: industry codes have NO stats.sec_classification rows (the
  // industry IS the classification top) — the themes/codes functions
  // short-circuit before the meta query for 'industry'.
  industry: "industry",
  // Unused: macro codes classify through stats.macro_classification, not
  // sec_classification — the themes/codes functions short-circuit for
  // 'macro' (the macro branch reads macro_classified_rows instead).
  macro: "macro",
};

export interface DbMaSpreadMetaRow extends QueryResultRow {
  code: string;
  name: string;
  sector_id: string;
  sector_label: string;
  industry_id: string;
  industry_label: string;
  industry_slug: string;
  /** When TRUE, sector_id/industry_id hold INDUSTRY classification (industry-
   *  primary row). When FALSE, they hold STRATEGY classification (strategy-
   *  primary row). Used by the parallel strategy/theme selector. */
  is_industry_not_strategy: boolean;
  /** Exchange code from stats.sec_classification (SS/STAR/SZ/GEM/BJ/HK/OVERSEAS).
   *  Used by matchesExchange() to filter the tree by the UI exchange filter. */
  exchange: string;
}

/** Meta query shared by listMovAveSpreadCodes(), listMovAveSpreadThemes()
 *  and listMovAveSpreadStrategyThemes(). Returns one row per code WITH
 *  analysis rows (from the precomputed per-code summary table — the former
 *  `SELECT DISTINCT code` over the detail table scanned all ~6.8M stock
 *  rows per request) with its precomputed L1/L2 classification from
 *  stats.sec_classification. is_industry_not_strategy distinguishes
 *  industry-primary (TRUE) from strategy-primary (FALSE) rows.
 *  The SELECT lives in the sql view
 *  data_viz/api/services/analysis/mov-ave-spreads/meta/classified_rows. */
