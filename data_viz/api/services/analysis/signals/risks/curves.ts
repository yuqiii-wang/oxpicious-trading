/**
 * Signals Risks CURVES service — ONE RISK CURVE PER RULE, the family
 * configuration of the shared forecast serving core (`../_forecast.js`,
 * 2026-12-14 user-directed "refactor and simplify analysis signals
 * risks to reference valuation rules").
 *
 * THE CURVE GRAIN IS THE RULE GRAIN (2026-12-12): analysis_signals.risk
 * keys its rows by (code, sec_type, date, risk_type, risk_sub_type), so
 * one history + frontier fetch per RULE of the picked type (every point
 * carries both `value` and `pct_rank`, so the page's shared Absolute /
 * % toggle never refetches), plus the freshness pair (`last_date`,
 * `source_last_date`) driving the ad-hoc AnalysisRunButton.
 *
 * Views: sql_views/data_viz/api/services/analysis/signals/risks/curves/
 * {history, source_frontier}.
 */
import { formatDate } from "@api/lib/db";
import { HttpError } from "@api/lib/http";
import { querySqlView, sqlFrag } from "@api/lib/sql-views";
import { LABEL_CODE } from "@api/services/infra/label-codes";
import type {
  RiskCurve,
  RiskCurveSpec,
  RiskCurvesResponse,
} from "@shared/types";
import {
  curvePoints,
  curveSpecOf,
  type ForecastCurveDbRow,
  type ForecastFrontierDbRow,
} from "../_forecast.js";
import { normalizeRiskSecKey, riskTypeCode } from "./_key.js";
import { loadRiskRules } from "./rules.js";

const VIEW_ROOT = "data_viz/api/services/analysis/signals/risks/curves/";

/** The trend risk type's (2, 2026-12-16) frontier close table per
 *  scope — the trend-days ⋈ closes admission the source_frontier view's
 *  trend arm reads (a fragment arg; the other arms ignore it). */
const RISK_TREND_CLOSE_TABLE: Record<string, string> = {
  index: "stats.index_basic_stats",
  etf: "stats.etf_basic_stats",
  stock: "stats.stock_basic_stats",
};

/** The INDUSTRY margin charts' SECOND-CHART curves (2026-12-17,
 *  user-directed "revert to plot as two exchange curve, no mean curve;
 *  then migrate to set up a 2nd plot chart not in the same plot as the
 *  industry margin"): the two VENUES' own margin balance curves — the
 *  exchange scope's balance rule at codes 'SS' / 'SZ' (the same
 *  substrate the exchange scope's charts read, the venue-published
 *  official market-wide rz_balance totals, EMA6 + own-history rank).
 *  They ride the response's `exchange_curves` field and the panel
 *  renders them as a chart of their OWN below the industry's — never a
 *  curve of the industry's plot. The codes mirror
 *  analysis.exchange_margin_summary's CHECK vocabulary. */
const MARGIN_EXCHANGE_CODES = ["SS", "SZ"] as const;
const MARGIN_EXCHANGE_LABELS: Record<string, string> = {
  SS: "SSE margin (EMA6)",
  SZ: "SZSE margin (EMA6)",
};

export async function getRiskCurves(
  rawSecType: string | undefined | null,
  rawCode: string | undefined | null,
  rawRiskType: string | undefined | null,
): Promise<RiskCurvesResponse> {
  const key = normalizeRiskSecKey(rawSecType, rawCode);
  const { riskType, typeCode } = riskTypeCode(rawRiskType);
  const rules = await loadRiskRules(key);
  const typeRules = rules.filter((rule) => rule.risk_type === riskType);
  // THE CURVE GRAIN IS THE RULE GRAIN (2026-12-12): one history fetch
  // per rule's (risk_type, risk_sub_type) curve + one frontier read
  // per rule (both roof_floor_gap sub types share the source, the
  // frontiers coincide — each rule still reads its own).
  const subCodeOf = (label: string): number => {
    const code = (LABEL_CODE.risk_sub_type as Record<string, number>)[label];
    if (code === undefined) {
      throw HttpError.invalidParam(
        "risk_sub_type",
        `"${label}" has no 'risk_sub_type' label code`,
      );
    }
    return code;
  };
  // the industry margin charts' second chart reads the VENUES' own
  // curves — the same per-rule history view at the exchange scope's
  // balance rule, one fetch per venue (the view carries no code column,
  // so a venue is one call)
  const wantsExchangeCurves =
    key.secType === "industry" && riskType === "margin";
  const [byRule, frontiers, byVenue] = await Promise.all([
    Promise.all(
      typeRules.map((rule) =>
        querySqlView<ForecastCurveDbRow>(`${VIEW_ROOT}history`, {
          sec_type: key.secTypeCode,
          codes: key.codes,
          risk_type: typeCode,
          risk_sub_type: subCodeOf(rule.risk_sub_type),
        }),
      ),
    ),
    Promise.all(
      typeRules.map((rule) =>
        querySqlView<ForecastFrontierDbRow>(`${VIEW_ROOT}source_frontier`, {
          sec_type: key.secTypeCode,
          codes: key.codes,
          risk_type: typeCode,
          risk_sub_type: subCodeOf(rule.risk_sub_type),
          source_window: rule.document?.window_days ?? 0,
          // the trend arm's per-scope close table (a fragment — the
          // trend frontier reads trend_days ⋈ the sec_type's base
          // stats; every other arm's text never renders it)
          close_table: sqlFrag(
            RISK_TREND_CLOSE_TABLE[key.secType] ?? "stats.index_basic_stats",
          ),
        }),
      ),
    ),
    wantsExchangeCurves
      ? Promise.all(
          MARGIN_EXCHANGE_CODES.map((venue) =>
            querySqlView<ForecastCurveDbRow>(`${VIEW_ROOT}history`, {
              sec_type: LABEL_CODE.sec_type.exchange,
              codes: [venue],
              risk_type: typeCode,
              risk_sub_type: subCodeOf("balance"),
            }),
          ),
        )
      : Promise.resolve([] as ForecastCurveDbRow[][]),
  ]);
  const curves: RiskCurve[] = typeRules.map((rule, i) => {
    const spec = curveSpecOf<RiskCurveSpec>(
      rule.document?.curve,
      rule.risk_sub_type,
      "yuan",
    );
    return {
      risk_sub_type: rule.risk_sub_type,
      label: spec.label,
      source: spec.source,
      unit: spec.unit,
      axis: spec.axis,
      points: byRule[i] ? curvePoints(byRule[i], spec) : [],
    };
  });
  // the SECOND CHART's curves (the two venues' own balance curves) —
  // the industry margin charts' exchange context, a chart of its own
  // below the industry's plot; null on every other scope / type
  const exchangeCurves: RiskCurve[] | null = wantsExchangeCurves
    ? MARGIN_EXCHANGE_CODES.map((venue, i) => ({
        risk_sub_type: "balance",
        label: MARGIN_EXCHANGE_LABELS[venue],
        source: "value",
        unit: "yuan",
        axis: "left",
        points:
          byVenue[i] != null
            ? curvePoints(byVenue[i], { source: "value" })
            : [],
      }))
    : null;
  // the response-level freshness pair = the freshest rule's pair (the
  // ad-hoc run button reads it; every sub type's source is the same)
  const dates = curves
    .flatMap((cv) => cv.points.map((p) => p.date))
    .sort();
  const sources = frontiers
    .map((f) => f[0]?.source_last_date)
    .filter((d): d is NonNullable<typeof d> => d != null)
    .map((d) => formatDate(d))
    .sort();
  return {
    sec_type: key.secType,
    code: key.code,
    risk_type: riskType,
    curves,
    exchange_curves: exchangeCurves,
    last_date: dates.length > 0 ? dates[dates.length - 1] : null,
    source_last_date:
      sources.length > 0 ? sources[sources.length - 1] : null,
  };
}
