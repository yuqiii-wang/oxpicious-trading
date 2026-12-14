/**
 * Signals Valuation routes (/signals/valuation/*) — the Analysis Signals
 * "Valuation" page (2026-12-06; migrated to analysis_signals schema &
 * /api/analysis/signals/valuation/* 2026-12-08).
 *
 * Modelled on Short-Term Movs: the RULES sit ABOVE the chart, the
 * PERFORMANCE HISTORY BELOW it. Backed by analysis_signals.{valuation,
 * valuation_rules, valuation_performance} (populated by
 * analysis.analysis_signals.valuation).
 *
 *   GET /api/analysis/signals/valuation/rules?sec_type=index&code=000300
 *     Returns ValuationRulesResponse: every rule of the security (all
 *     valuation types) — the general document, the params in force and
 *     the newest evaluation evidence.
 *   GET /api/analysis/signals/valuation/curves?sec_type=index&code=000300&valuation_type=pe
 *     Returns ValuationCurvesResponse: ONE CURVE PER RULE of the
 *     valuation type (several rules under a type = several curves) plus
 *     the freshness pair (last_date, source_last_date).
 *   GET /api/analysis/signals/valuation/performance?sec_type=…&code=…&valuation_type=…
 *     Returns ValuationPerformanceResponse: the type's month-end dated
 *     forecast runs (1y / 2y / 3y / 5y forward highs and lows on both
 *     curve and underlying targets), newest first.
 */

import { Router, type Request, type Response } from "express";
import {
  getValuationCurves,
  getValuationRules,
  getValuationPerformance,
} from "@api/services/analysis/index";
import { wrapAsync } from "@api/lib/http";
import { parseSecType, parseCode } from "./_shared.js";

const router = Router();

/** A string query param (null when absent or empty). */
const queryText = (req: Request, name: string): string | null =>
  typeof req.query[name] === "string" && req.query[name] !== ""
    ? (req.query[name] as string)
    : null;

router.get("/signals/valuation/rules", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getValuationRules(parseSecType(req), parseCode(req)));
}));

router.get("/signals/valuation/curves", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getValuationCurves(
    parseSecType(req),
    parseCode(req),
    queryText(req, "valuation_type"),
  ));
}));

router.get("/signals/valuation/performance", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getValuationPerformance(
    parseSecType(req),
    parseCode(req),
    queryText(req, "valuation_type"),
  ));
}));

export default router;
