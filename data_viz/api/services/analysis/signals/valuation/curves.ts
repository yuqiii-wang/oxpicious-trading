/**
 * Valuation CURVES service — ONE VALUATION CURVE PER RULE: the series
 * the page's chart draws for every rule under the picked valuation type
 * (a type with several rules serves several curves). A rule's curve is
 * the analysis_signals.valuation column its document names (curve.source:
 * `value` = the level rule's curve, `pct_rank` = a rank rule's) — the
 * service reads the security's substrate rows of the type once and cuts
 * one curve per rule, so the page only maps and renders (the client
 * computes nothing). The family configuration of the shared forecast
 * serving core (`../_forecast.js`, 2026-12-14 user-directed "refactor
 * and simplify analysis signals risks to reference valuation rules").
 *
 * The response also carries the FRESHNESS pair the page's ad-hoc run
 * button reads (the AnalysisRunButton convention): `last_date` (the
 * curve's newest date) and `source_last_date` (the date the source
 * published through — the picked type's own source on equity:
 * analysis.pe for pe, analysis.pe_ratio for pe_ratio, the pe ⋈ treasury
 * join for the equity-bond premium; the dated spread for a debt series
 * (the reverse premium: the yield ⋈ benchmark-PE join frontier). The nightly computes only the IMPORTANT
 * codes; a security outside that scope shows no curve, or a curve that
 * ends before its source — either way the page offers the
 * single-security run (POST /api/analysis/run-analysis, module
 * `analysis_signals.valuation`).
 *
 * Views: sql_views/data_viz/api/services/analysis/signals/valuation/curves/
 * {history, source_frontier_equity, source_frontier_debt}.
 */
import { formatDate } from "@api/lib/db";
import { querySqlView, sqlFrag } from "@api/lib/sql-views";
import type {
  ValuationCurve,
  ValuationCurveSpec,
  ValuationCurvesResponse,
} from "@shared/types";
import {
  curvePoints,
  curveSpecOf,
  type ForecastCurveDbRow,
  type ForecastFrontierDbRow,
} from "../_forecast.js";
import {
  normalizeValuationSecKey,
  valuationTypeCode,
} from "./_key.js";
import { loadValuationRules } from "./rules.js";

const VIEW_ROOT = "data_viz/api/services/analysis/signals/valuation/curves/";

/** The equity-bond premium's risk-free leg column (type 4's frontier
 *  arm reads stats.debt_treasury through it) — the Python config's
 *  ERP_TREASURY_COL mirrored (analysis/analysis_signals/valuation/config.py, imported
 *  there from the debt-analytics erp_benchmark; keep the two in step,
 *  like the policy-bound band constants the debt panel mirrors). */
const ERP_TREASURY_COL = "cb_10y";

/** The debt code's CURVE label — the '<curve>_<tenor>' series key minus
 *  its last underscore token ('ncd_aaa_1y' -> 'ncd_aaa', 'cgb_10y' ->
 *  'cgb'). */
function debtCurveOf(code: string): string {
  const i = code.lastIndexOf("_");
  return i > 0 ? code.slice(0, i) : code;
}

/** GET /api/analysis/valuation/curves?sec_type=…&code=…&valuation_type=…
 *  — one curve per rule of the picked valuation type, each oldest
 *  first, plus the freshness pair. */
export async function getValuationCurves(
  rawSecType: string | undefined | null,
  rawCode: string | undefined | null,
  rawValuationType: string | undefined | null,
): Promise<ValuationCurvesResponse> {
  const key = normalizeValuationSecKey(rawSecType, rawCode);
  const { valuationType, typeCode } = valuationTypeCode(rawValuationType);
  const [rules, rows, frontier] = await Promise.all([
    loadValuationRules(key),
    querySqlView<ForecastCurveDbRow>(`${VIEW_ROOT}history`, {
      sec_type: key.secTypeCode,
      codes: key.codes,
      valuation_type: typeCode,
    }),
    key.secType === "debt"
      ? querySqlView<ForecastFrontierDbRow>(`${VIEW_ROOT}source_frontier_debt`, {
          curve: debtCurveOf(key.code),
          valuation_type: typeCode,
        })
      : querySqlView<ForecastFrontierDbRow>(`${VIEW_ROOT}source_frontier_equity`, {
          sec_type: key.secTypeCode,
          codes: key.codes,
          // the frontier is PER TYPE even on equity: pe reads
          // analysis.pe, pe_ratio reads analysis.pe_ratio (the
          // benchmark leg's weekly cadence — never the PE's frontier),
          // equity_bond_premium reads the pe ⋈ treasury join (the
          // risk-free leg names the column the type-4 arm joins)
          valuation_type: typeCode,
          benchmark: sqlFrag(ERP_TREASURY_COL),
        }),
  ]);
  const curves: ValuationCurve[] = rules
    .filter((rule) => rule.valuation_type === valuationType)
    .map((rule) => {
      const spec = curveSpecOf<ValuationCurveSpec>(
        rule.document?.curve,
        rule.valuation_sub_type,
        "ratio",
      );
      return {
        valuation_sub_type: rule.valuation_sub_type,
        label: spec.label,
        source: spec.source,
        unit: spec.unit,
        axis: spec.axis,
        points: curvePoints(rows, spec),
      };
    });
  const sourceDate = frontier[0]?.source_last_date;
  return {
    sec_type: key.secType,
    code: key.code,
    valuation_type: valuationType,
    curves,
    // the freshness read covers every history row (the substrate rows
    // exist wherever the LEVEL is defined — a level-null tail would be
    // a substrate bug, and last_date must not silently move because of
    // the points cut skipping one)
    last_date:
      rows.length > 0 ? formatDate(rows[rows.length - 1].date) : null,
    source_last_date: sourceDate == null ? null : formatDate(sourceDate),
  };
}
