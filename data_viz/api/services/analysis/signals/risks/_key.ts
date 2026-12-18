/**
 * The security key every Signals Risks reader addresses — the family
 * configuration of the shared forecast serving core
 * (`../_forecast.js`, 2026-12-14 user-directed "refactor and simplify
 * analysis signals risks to reference valuation rules"): sec_type and
 * risk_type as label codes (static.label_dim mirror), code expanded
 * into its STORED FORMS (stocks carry exchange suffixes,
 * ETFs/indices/industries bare, the exchange venues verbatim — every
 * reader matches `code = ANY(codes)` and never a bare equality).
 */
import type { RiskSecType } from "@shared/types";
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
  // the margin-exchange scope (2026-12-12, the margin type's second
  // scope) — the picked venue code 'SS' / 'SZ' rides verbatim
  "exchange",
]);

export function normalizeRiskSecType(
  raw: string | undefined | null,
): RiskSecType {
  return normalizeForecastSecType<RiskSecType>(raw, VALID_SEC_TYPES, "risk");
}

export function riskSecTypeCode(secType: RiskSecType): number {
  return secTypeCodeOf(secType);
}

export interface RiskSecKey {
  secType: RiskSecType;
  secTypeCode: number;
  code: string;
  codes: string[];
}

export function riskCodeForms(secType: RiskSecType, code: string): string[] {
  return codeFormsOf(secType, code);
}

export function normalizeRiskSecKey(
  rawSecType: string | undefined | null,
  rawCode: string | undefined | null,
): RiskSecKey {
  return normalizeForecastSecKey<RiskSecType>(
    rawSecType,
    rawCode,
    VALID_SEC_TYPES,
    "risk",
  );
}

export function riskTypeCode(
  raw: string | undefined | null,
): { riskType: string; typeCode: number } {
  const { label, typeCode } = labelTypeCode("risk_type", "risk_type", raw);
  return { riskType: label, typeCode };
}

export { isPlainObject, newest, toIso, toJsonObject };
