/**
 * The security key every trend-regimes reader addresses — the sec_type as
 * a label code (the static.label_dim mirror), the code as its underlying
 * stores key it, and the trend-regime type as a label code. The page's
 * nav picks a code by its BARE form (a stock's exchange suffix is matched
 * insensitively), while the underlying stores key STOCKS with their
 * suffix (600519.SS, as analysis.trend_days / stats.market_regimes /
 * analysis.mov_ave_spreads_detail carry them) and ETFs / indices /
 * industries bare — so every reader addresses the code through its STORED
 * FORMS (`codes`, the `code = ANY(...)` set — the Valuation page's
 * valuationCodeForms, the shared codeVariants idiom) and never a bare
 * equality. Shared by the rules / series services of the Analysis Signals
 * "Trends & Regimes" page.
 */
import { HttpError } from "@api/lib/http";
import { LABEL_CODE } from "@api/services/infra/label-codes";
import type { TrendRegimesSecType } from "@shared/types";
import { valuationCodeForms } from "../valuation/_key.js";

const VALID_SEC_TYPES: ReadonlySet<string> = new Set([
  "etf",
  "index",
  "stock",
  "industry",
]);

export function normalizeTrendRegimesSecType(
  raw: string | undefined | null,
): TrendRegimesSecType {
  const v = (raw ?? "").trim().toLowerCase();
  if (!VALID_SEC_TYPES.has(v)) {
    throw HttpError.invalidParam(
      "sec_type",
      `"${raw}" is not a trend-regimes sec_type (expected one of ` +
        `${[...VALID_SEC_TYPES].join(", ")})`,
    );
  }
  return v as TrendRegimesSecType;
}

export function trendRegimesSecTypeCode(secType: TrendRegimesSecType): number {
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
export interface TrendRegimesSecKey {
  secType: TrendRegimesSecType;
  secTypeCode: number;
  /** The code as requested (the page's pick — a stock's may be bare). */
  code: string;
  /** The stored forms to match (`code = ANY(codes)`): a stock's bare
   *  6-digit pick expands to its exchange-suffix variants (an already
   *  suffixed one is itself); ETF codes are bare by convention (a typed
   *  suffix is stripped); index / industry keys are verbatim. */
  codes: string[];
}

export function normalizeTrendRegimesSecKey(
  rawSecType: string | undefined | null,
  rawCode: string | undefined | null,
): TrendRegimesSecKey {
  const secType = normalizeTrendRegimesSecType(rawSecType);
  const code = (rawCode ?? "").trim();
  if (!code) throw HttpError.missingParam("code");
  return {
    secType,
    secTypeCode: trendRegimesSecTypeCode(secType),
    code,
    // the same stored forms the Valuation readers address (one idiom for
    // the equity scopes — a stock's suffix variants, a bare ETF code)
    codes: valuationCodeForms(secType, code),
  };
}

/** The 'trend_regime_type' label of a request's trend_regime_type param. */
export function trendRegimeTypeCode(
  raw: string | undefined | null,
): { trendRegimeType: string; typeCode: number } {
  const trendRegimeType = (raw ?? "").trim().toLowerCase();
  const typeCode =
    (LABEL_CODE.trend_regime_type as Record<string, number>)[
      trendRegimeType
    ];
  if (typeCode === undefined) {
    throw HttpError.invalidParam(
      "trend_regime_type",
      `"${trendRegimeType}" is not a 'trend_regime_type' label`,
    );
  }
  return { trendRegimeType, typeCode };
}
