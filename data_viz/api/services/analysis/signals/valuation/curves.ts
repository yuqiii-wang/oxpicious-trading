/**
 * Valuation CURVES service — ONE VALUATION CURVE PER RULE: the series
 * the page's chart draws for every rule under the picked valuation type
 * (a type with several rules serves several curves). A rule's curve is
 * the analysis_signals.valuation column its document names (curve.source:
 * `value` = the level rule's curve, `pct_rank` = a rank rule's) — the
 * service reads the security's substrate rows of the type once and cuts
 * one curve per rule, so the page only maps and renders (the client
 * computes nothing). Every point carries BOTH reads — the level and
 * its own-history trailing percentile (analysis_signals.valuation.pct_rank) —
 * which the page's shared Absolute / % toggle switches between (the %
 * read is the default, user-directed 2026-12-06). NUMERIC columns arrive as strings and are converted
 * here (toNum); a NULL (the rank inside the warm-up head) is skipped.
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
import { formatDate, toNum } from "@api/lib/db";
import { querySqlView, sqlFrag } from "@api/lib/sql-views";
import type { QueryResultRow } from "pg";
import type {
  ValuationCurve,
  ValuationCurveSpec,
  ValuationCurvesResponse,
} from "@shared/types";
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

interface DbCurveRow extends QueryResultRow {
  date: string;
  value: string | number | null;
  pct_rank: string | number | null;
}

interface DbFrontierRow extends QueryResultRow {
  source_last_date: string | Date | null;
}

/** The rule document's curve spec, shape-checked (a malformed document
 *  yields no curve rather than a guessed one). */
function curveSpecOf(rule: {
  document: { curve?: unknown } | null;
  valuation_sub_type: string;
}): ValuationCurveSpec {
  const c = rule.document?.curve as Partial<ValuationCurveSpec> | undefined;
  return {
    source: c?.source === "pct_rank" ? "pct_rank" : "value",
    unit:
      c?.unit === "bp" || c?.unit === "percentile" ? c.unit : "ratio",
    axis: c?.axis === "right" ? "right" : "left",
    label: typeof c?.label === "string" && c.label !== "" ? c.label : rule.valuation_sub_type,
  };
}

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
    querySqlView<DbCurveRow>(`${VIEW_ROOT}history`, {
      sec_type: key.secTypeCode,
      codes: key.codes,
      valuation_type: typeCode,
    }),
    key.secType === "debt"
      ? querySqlView<DbFrontierRow>(`${VIEW_ROOT}source_frontier_debt`, {
          curve: debtCurveOf(key.code),
          valuation_type: typeCode,
        })
      : querySqlView<DbFrontierRow>(`${VIEW_ROOT}source_frontier_equity`, {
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
  const byDate = rows.map((r) => ({
    date: formatDate(r.date),
    value: toNum(r.value),
    pct_rank: toNum(r.pct_rank),
  }));
  const curves: ValuationCurve[] = rules
    .filter((rule) => rule.valuation_type === valuationType)
    .map((rule) => {
      const spec = curveSpecOf(rule);
      return {
        valuation_sub_type: rule.valuation_sub_type,
        label: spec.label,
        source: spec.source,
        unit: spec.unit,
        axis: spec.axis,
        // a point exists wherever the curve's own source is defined; it
        // carries BOTH reads — the level and the own-history trailing
        // percentile (null inside the rank window's warm-up head), so the
        // page's Absolute / % toggle never refetches
        points: byDate.flatMap((p) => {
          const v = p[spec.source];
          return v == null
            ? []
            : [{ date: p.date, value: p.value ?? v, pct_rank: p.pct_rank }];
        }),
      };
    });
  const sourceDate = frontier[0]?.source_last_date;
  return {
    sec_type: key.secType,
    code: key.code,
    valuation_type: valuationType,
    curves,
    last_date: byDate.length > 0 ? byDate[byDate.length - 1].date : null,
    source_last_date: sourceDate == null ? null : formatDate(sourceDate),
  };
}
