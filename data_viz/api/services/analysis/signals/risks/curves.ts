/**
 * Signals Risks CURVES service — ONE RISK CURVE PER RULE, mirroring
 * signals/valuation/curves.ts.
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
import { formatDate, toNum } from "@api/lib/db";
import { HttpError } from "@api/lib/http";
import { querySqlView } from "@api/lib/sql-views";
import { LABEL_CODE } from "@api/services/infra/label-codes";
import type { QueryResultRow } from "pg";
import type {
  RiskCurve,
  RiskCurveSpec,
  RiskCurvesResponse,
} from "@shared/types";
import { normalizeRiskSecKey, riskTypeCode } from "./_key.js";
import { loadRiskRules } from "./rules.js";

const VIEW_ROOT = "data_viz/api/services/analysis/signals/risks/curves/";

interface DbCurveRow extends QueryResultRow {
  date: string;
  value: string | number | null;
  pct_rank: string | number | null;
}

interface DbFrontierRow extends QueryResultRow {
  source_last_date: string | Date | null;
}

function curveSpecOf(rule: {
  document: { curve?: unknown } | null;
  risk_sub_type: string;
}): RiskCurveSpec {
  const c = rule.document?.curve as Partial<RiskCurveSpec> | undefined;
  const unit: RiskCurveSpec["unit"] =
    c?.unit === "yuan" ||
    c?.unit === "bp" ||
    c?.unit === "percentile" ||
    c?.unit === "ratio" ||
    c?.unit === "percent"
      ? c.unit
      : "yuan";
  return {
    source: c?.source === "pct_rank" ? "pct_rank" : "value",
    unit,
    axis: c?.axis === "right" ? "right" : "left",
    label:
      typeof c?.label === "string" && c.label !== ""
        ? c.label
        : rule.risk_sub_type,
  };
}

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
  const [byRule, frontiers] = await Promise.all([
    Promise.all(
      typeRules.map((rule) =>
        querySqlView<DbCurveRow>(`${VIEW_ROOT}history`, {
          sec_type: key.secTypeCode,
          codes: key.codes,
          risk_type: typeCode,
          risk_sub_type: subCodeOf(rule.risk_sub_type),
        }),
      ),
    ),
    Promise.all(
      typeRules.map((rule) =>
        querySqlView<DbFrontierRow>(`${VIEW_ROOT}source_frontier`, {
          sec_type: key.secTypeCode,
          codes: key.codes,
          risk_type: typeCode,
          risk_sub_type: subCodeOf(rule.risk_sub_type),
          source_window: rule.document?.window_days ?? 0,
        }),
      ),
    ),
  ]);
  const curves: RiskCurve[] = typeRules.map((rule, i) => {
    const spec = curveSpecOf(rule);
    const byDate = (byRule[i] ?? []).map((r) => ({
      date: formatDate(r.date),
      value: toNum(r.value),
      pct_rank: toNum(r.pct_rank),
    }));
    return {
      risk_sub_type: rule.risk_sub_type,
      label: spec.label,
      source: spec.source,
      unit: spec.unit,
      axis: spec.axis,
      points: byDate.flatMap((p) => {
        const v = p[spec.source];
        return v == null
          ? []
          : [{ date: p.date, value: p.value ?? v, pct_rank: p.pct_rank }];
      }),
    };
  });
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
    last_date: dates.length > 0 ? dates[dates.length - 1] : null,
    source_last_date:
      sources.length > 0 ? sources[sources.length - 1] : null,
  };
}
