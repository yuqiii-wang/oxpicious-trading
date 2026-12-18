/**
 * The CANONICAL row shapes of the forecast-rule pages (2026-12-14,
 * user-directed "refactor and simplify analysis signals risks to
 * reference valuation rules"): the kit consumes ONLY these — each
 * family page (Signals/Valuation, Signals/Risks) maps its API payload
 * (whose key names are the family's own: `valuation_type` /
 * `valuation_sub_type` vs `risk_type` / `risk_sub_type`) into these
 * once at the fetch boundary, so one rules panel, one performance
 * panel, one curves chart and one host panel serve both pages. The
 * API payloads themselves are untouched.
 */
import type { AiAskInstrument, AiAskSpec } from "@/shared/ai-ask";

/** The rule document's curve spec — the series the chart draws. */
export interface ForecastCurveSpec {
  source: "value" | "pct_rank";
  unit: "yuan" | "ratio" | "bp" | "percentile" | "percent";
  axis: "left" | "right";
  label: string;
}

/** The rule document's reading — the two ends' anchor + the optional
 *  per-end words (the risks family) / the cheap end (valuation). */
export interface ForecastReading {
  cheap_end?: "low" | "high";
  leveraged_end?: "low" | "high";
  side_words?: Record<string, string> | null;
  note?: string;
}

/** The rule document's evaluation — the shared forward-extremes
 *  definition (the pydantic grammar of
 *  analysis.analysis_signals.valuation.rules). */
export interface ForecastEvaluation {
  kind: "forward_extremes";
  target: "curve";
  benchmark?: "treasury" | "policy" | "earnings_yield" | null;
  change_unit: "pct" | "bp" | "pp";
  stride: "month_end";
  horizons_rows: Record<string, number>;
  zone_frac: number;
  min_rows: number;
  underlying?: { change_unit: "pct" | "bp"; note?: string } | null;
}

/** The rule document's JSON. */
export interface ForecastRuleDocument {
  meaning?: string;
  curve?: ForecastCurveSpec | null;
  reading?: ForecastReading | null;
  evaluation?: ForecastEvaluation | null;
  window_days?: number | null;
}

/** One dated forecast run row (the performance history's grain). */
export interface ForecastPerfRow {
  date: string;
  sub_type: string;
  target: "curve" | "underlying";
  horizon: string;
  horizon_rows: number;
  side: string | null;
  unit: "pct" | "bp" | "pp";
  fwd_high: number | null;
  fwd_high_rows: number | null;
  fwd_low: number | null;
  fwd_low_rows: number | null;
  fwd_rows: number;
  rule_params: Record<string, unknown>;
  created_at: string | null;
}

/** One forecast RULE — a (type, sub type) pair with its document and
 *  its latest date's run. */
export interface ForecastRule {
  type: string;
  sub_type: string;
  rule_entry: string;
  document: ForecastRuleDocument | null;
  params: Record<string, unknown>;
  curve_last_date: string | null;
  performance: ForecastPerfRow[];
  updated_at: string | null;
}

/** One curve point — both reads (the level and its own-history
 *  trailing percentile) on the shared date axis. */
export interface ForecastCurvePoint {
  date: string;
  value: number | null;
  pct_rank: number | null;
}

/** One curve of the picked type — one per rule. */
export interface ForecastCurve {
  sub_type: string;
  label: string;
  source: ForecastCurveSpec["source"];
  unit: ForecastCurveSpec["unit"];
  axis: ForecastCurveSpec["axis"];
  points: ForecastCurvePoint[];
}

/** The curves response's family-agnostic content, carrying its guard
 *  key (the host panel reads only the response of THIS security +
 *  type). */
export interface ForecastCurvesData {
  sec_type: string;
  code: string;
  type: string;
  curves: ForecastCurve[];
  last_date: string | null;
  source_last_date: string | null;
  /** The SECOND chart's curves — a context chart of its OWN below the
   *  main one (the Risks industry margin view's two exchange balance
   *  curves, 2026-12-17 user-directed "migrate to set up a 2nd plot
   *  chart not in the same plot as the industry margin"), never a
   *  curve of the main plot; absent on every other scope / type. */
  reference?: ForecastCurve[];
}

/** The performance response's family-agnostic content (the same guard). */
export interface ForecastPerfData {
  sec_type: string;
  code: string;
  type: string;
  rows: ForecastPerfRow[];
}

/** The % read's side zones — the outer `zoneFrac` of the rank; the
 *  valuation family also carries which end is cheap. */
export interface ForecastZones {
  zoneFrac: number | null;
  cheapEnd?: "low" | "high" | null;
}

/** A forecast family's AI-ask builder — the family owns its spec (the
 *  security's name/code/scope, the picked type's rules and curves). */
export type ForecastAiAskBuilder = (args: {
  name: string;
  code: string;
  secType: string;
  type: string | null;
  hasRows: boolean;
  ruleRows: ForecastRule[];
  curves: ForecastCurve[];
}) => AiAskSpec | null;

export type { AiAskInstrument, AiAskSpec };
