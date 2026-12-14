/**
 * The security key every Signals Risks reader addresses — mirrors
 * signals/valuation/_key.ts: sec_type and risk_type as label codes
 * (static.label_dim mirror), code expanded into its STORED FORMS
 * (stocks carry exchange suffixes, ETFs/indices/industries bare — every
 * reader matches `code = ANY(codes)` and never a bare equality).
 */
import { HttpError } from "@api/lib/http";
import { codeVariants, stripExchangeSuffix } from "@api/lib/classify-etf";
import { LABEL_CODE } from "@api/services/infra/label-codes";
import type { RiskSecType } from "@shared/types";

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
  const v = (raw ?? "").trim().toLowerCase();
  if (!VALID_SEC_TYPES.has(v)) {
    throw HttpError.invalidParam(
      "sec_type",
      `"${raw}" is not a risk sec_type (expected one of ` +
        `${[...VALID_SEC_TYPES].join(", ")})`,
    );
  }
  return v as RiskSecType;
}

export function riskSecTypeCode(secType: RiskSecType): number {
  const code = (LABEL_CODE.sec_type as Record<string, number>)[secType];
  if (code === undefined) {
    throw HttpError.invalidParam(
      "sec_type",
      `"${secType}" has no 'sec_type' label code`,
    );
  }
  return code;
}

export interface RiskSecKey {
  secType: RiskSecType;
  secTypeCode: number;
  code: string;
  codes: string[];
}

export function riskCodeForms(secType: RiskSecType, code: string): string[] {
  if (secType === "stock") return codeVariants(code);
  if (secType === "etf") return [stripExchangeSuffix(code)];
  return [code];
}

export function normalizeRiskSecKey(
  rawSecType: string | undefined | null,
  rawCode: string | undefined | null,
): RiskSecKey {
  const secType = normalizeRiskSecType(rawSecType);
  const code = (rawCode ?? "").trim();
  if (!code) throw HttpError.missingParam("code");
  return {
    secType,
    secTypeCode: riskSecTypeCode(secType),
    code,
    codes: riskCodeForms(secType, code),
  };
}

export function riskTypeCode(
  raw: string | undefined | null,
): { riskType: string; typeCode: number } {
  const riskType = (raw ?? "").trim().toLowerCase();
  const typeCode = (LABEL_CODE.risk_type as Record<string, number>)[riskType];
  if (typeCode === undefined) {
    throw HttpError.invalidParam(
      "risk_type",
      `"${riskType}" is not a 'risk_type' label`,
    );
  }
  return { riskType, typeCode };
}

export function isPlainObject(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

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

export function toIso(v: unknown): string | null {
  if (v == null) return null;
  if (v instanceof Date) {
    return Number.isNaN(v.getTime()) ? null : v.toISOString();
  }
  return String(v);
}

export function newest(a: string | null, b: string | null): string | null {
  if (a == null) return b;
  if (b == null) return a;
  return a >= b ? a : b;
}
