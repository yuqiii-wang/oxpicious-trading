/**
 * The security key every valuation reader addresses — the sec_type and
 * the valuation type as label codes (the static.label_dim mirror), the
 * code as an analysis.valuation key. The page's nav picks a code by its
 * BARE form (a stock's exchange suffix is matched insensitively), while
 * the tables key STOCKS with their suffix (301638.SZ, as in analysis.pe)
 * and ETFs / indices bare — so every reader addresses the code through
 * its STORED FORMS (`codes`, the `code = ANY(...)` set — codeVariants,
 * the sibling analysis services' idiom) and never a bare equality.
 * Shared by the rules / curves / performance services of the Analysis
 * Signals "Valuation" page.
 */
import { HttpError } from "@api/lib/http";
import { codeVariants, stripExchangeSuffix } from "@api/lib/classify-etf";
import { LABEL_CODE } from "@api/services/infra/label-codes";
import type { ValuationSecType } from "@shared/types";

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
  const v = (raw ?? "").trim().toLowerCase();
  if (!VALID_SEC_TYPES.has(v)) {
    throw HttpError.invalidParam(
      "sec_type",
      `"${raw}" is not a valuation sec_type (expected one of ` +
        `${[...VALID_SEC_TYPES].join(", ")})`,
    );
  }
  return v as ValuationSecType;
}

export function valuationSecTypeCode(secType: ValuationSecType): number {
  const code = (LABEL_CODE.sec_type as Record<string, number>)[secType];
  if (code === undefined) {
    throw HttpError.invalidParam(
      "sec_type",
      `"${secType}" has no 'sec_type' label code`,
    );
  }
  return code;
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
  if (secType === "stock") return codeVariants(code);
  if (secType === "etf") return [stripExchangeSuffix(code)];
  return [code];
}

export function normalizeValuationSecKey(
  rawSecType: string | undefined | null,
  rawCode: string | undefined | null,
): ValuationSecKey {
  const secType = normalizeValuationSecType(rawSecType);
  const code = (rawCode ?? "").trim();
  if (!code) throw HttpError.missingParam("code");
  return {
    secType,
    secTypeCode: valuationSecTypeCode(secType),
    code,
    codes: valuationCodeForms(secType, code),
  };
}

/** The 'valuation_type' label of a request's valuation_type param. */
export function valuationTypeCode(
  raw: string | undefined | null,
): { valuationType: string; typeCode: number } {
  const valuationType = (raw ?? "").trim().toLowerCase();
  const typeCode = (LABEL_CODE.valuation_type as Record<string, number>)[
    valuationType
  ];
  if (typeCode === undefined) {
    throw HttpError.invalidParam(
      "valuation_type",
      `"${valuationType}" is not a 'valuation_type' label`,
    );
  }
  return { valuationType, typeCode };
}

/** A JSONB value as node-postgres hands it over: parsed already, or a
 *  text fallback; anything but a plain object reads as null. */
export function toJsonObject(v: unknown): Record<string, unknown> | null {
  if (v == null) return null;
  let obj: unknown = v;
  if (typeof v === "string") {
    try {
      obj = JSON.parse(v);
    } catch {
      return null;
    }
  }
  return isPlainObject(obj) ? obj : null;
}

export function isPlainObject(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

/** A DB timestamp as an ISO string (null-safe). */
export function toIso(v: unknown): string | null {
  if (v == null) return null;
  if (v instanceof Date) {
    return Number.isNaN(v.getTime()) ? null : v.toISOString();
  }
  return String(v);
}

/** ISO strings order lexicographically — the newer of two writes. */
export function newest(a: string | null, b: string | null): string | null {
  if (a == null) return b;
  if (b == null) return a;
  return a >= b ? a : b;
}
