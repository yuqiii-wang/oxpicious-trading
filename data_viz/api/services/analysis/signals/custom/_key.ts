/**
 * The security key every Signals Custom reader addresses — the
 * valuation/risks _key shape at the tier's own scope: sec_type as a
 * label code (static.label_dim mirror), code expanded into its STORED
 * FORMS (stocks carry exchange suffixes, ETFs/indices bare — every
 * reader matches `code = ANY(codes)` and never a bare equality). The
 * CUSTOM tier is EQUITY-ONLY (the open_close_gap rule reads open/close)
 * — industry/debt are not valid scopes here.
 */
import { HttpError } from "@api/lib/http";
import { codeVariants, stripExchangeSuffix } from "@api/lib/classify-etf";
import { LABEL_CODE } from "@api/services/infra/label-codes";
import type { CustomSecType } from "@shared/types";

const VALID_SEC_TYPES: ReadonlySet<string> = new Set([
  "etf",
  "index",
  "stock",
]);

export function normalizeCustomSecType(
  raw: string | undefined | null,
): CustomSecType {
  const v = (raw ?? "").trim().toLowerCase();
  if (!VALID_SEC_TYPES.has(v)) {
    throw HttpError.invalidParam(
      "sec_type",
      `"${raw}" is not a custom sec_type (expected one of ` +
        `${[...VALID_SEC_TYPES].join(", ")})`,
    );
  }
  return v as CustomSecType;
}

export function customSecTypeCode(secType: CustomSecType): number {
  const code = (LABEL_CODE.sec_type as Record<string, number>)[secType];
  if (code === undefined) {
    throw HttpError.invalidParam(
      "sec_type",
      `"${secType}" has no 'sec_type' label code`,
    );
  }
  return code;
}

export interface CustomSecKey {
  secType: CustomSecType;
  secTypeCode: number;
  code: string;
  codes: string[];
}

export function customCodeForms(
  secType: CustomSecType,
  code: string,
): string[] {
  if (secType === "stock") return codeVariants(code);
  if (secType === "etf") return [stripExchangeSuffix(code)];
  return [code];
}

export function normalizeCustomSecKey(
  rawSecType: string | undefined | null,
  rawCode: string | undefined | null,
): CustomSecKey {
  const secType = normalizeCustomSecType(rawSecType);
  const code = (rawCode ?? "").trim();
  if (!code) throw HttpError.missingParam("code");
  return {
    secType,
    secTypeCode: customSecTypeCode(secType),
    code,
    codes: customCodeForms(secType, code),
  };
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
