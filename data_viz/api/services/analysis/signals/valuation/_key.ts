/**
 * The security key every valuation reader addresses — the family
 * configuration of the shared forecast serving core
 * (`../_forecast.js`, 2026-12-14 user-directed "refactor and simplify
 * analysis signals risks to reference valuation rules"): the sec_type
 * and the valuation type as label codes (the static.label_dim mirror),
 * the code as an analysis.valuation key. The page's nav picks a code by
 * its BARE form (a stock's exchange suffix is matched insensitively),
 * while the tables key STOCKS with their suffix (301638.SZ, as in
 * analysis.pe) and ETFs / indices bare — so every reader addresses the
 * code through its STORED FORMS (`codes`, the `code = ANY(...)` set —
 * codeVariants, the sibling analysis services' idiom) and never a bare
 * equality. Shared by the rules / curves / performance services of the
 * Analysis Signals "Valuation" page.
 */
import type { ValuationSecType } from "@shared/types";
import {
  codeFormsOf,
  isPlainObject,
  labelTypeCode,
  newest,
  normalizeForecastSecKey,
  normalizeForecastSecType,
  secTypeCodeOf,
  toIso,
  toJsonObject,
} from "../_forecast.js";

const VALID_SEC_TYPES: ReadonlySet<string> = new Set([
  "etf",
  "index",
  "stock",
  "industry",
  "debt",
]);

export function normalizeValuationSecType(
  raw: string | undefined | null,
): ValuationSecType {
  return normalizeForecastSecType<ValuationSecType>(
    raw,
    VALID_SEC_TYPES,
    "valuation",
  );
}

export function valuationSecTypeCode(secType: ValuationSecType): number {
  return secTypeCodeOf(secType);
}

/** The security key: the sec_type as a label code, the code as
 *  requested, and every STORED form it may take. */
export interface ValuationSecKey {
  secType: ValuationSecType;
  secTypeCode: number;
  /** The code as requested (the page's pick — a stock's may be bare). */
  code: string;
  /** The stored forms to match (`code = ANY(codes)`): a stock's bare
   *  6-digit pick expands to its exchange-suffix variants (an already
   *  suffixed one is itself); ETF codes are bare by convention (a typed
   *  suffix is stripped); index / industry / debt keys are verbatim. */
  codes: string[];
}

/** The stored forms of one scope's code (see ValuationSecKey.codes). */
export function valuationCodeForms(
  secType: ValuationSecType,
  code: string,
): string[] {
  return codeFormsOf(secType, code);
}

export function normalizeValuationSecKey(
  rawSecType: string | undefined | null,
  rawCode: string | undefined | null,
): ValuationSecKey {
  return normalizeForecastSecKey<ValuationSecType>(
    rawSecType,
    rawCode,
    VALID_SEC_TYPES,
    "valuation",
  );
}

/** The 'valuation_type' label of a request's valuation_type param. */
export function valuationTypeCode(
  raw: string | undefined | null,
): { valuationType: string; typeCode: number } {
  const { label, typeCode } = labelTypeCode(
    "valuation_type",
    "valuation_type",
    raw,
  );
  return { valuationType: label, typeCode };
}

export { isPlainObject, newest, toIso, toJsonObject };
