/**
 * Signals Risks routes (/signals/risks/*) — the Analysis Signals "Risks"
 * page (2026-12-08), structural twin of /signals/valuation/*.
 *
 * Modelled on Short-Term Movs: the RULES sit ABOVE the chart, the
 * PERFORMANCE HISTORY BELOW it. Backed by analysis_signals.{risk,
 * risk_rules, risk_performance} (populated by
 * analysis.analysis_signals.risks; v1 type 0 = margin).
 *
 *   GET /api/analysis/signals/risks/themes?sec_type=index&exchange=
 *     L1 sector -> L2 industry -> items tree over the margin universe.
 *   GET /api/analysis/signals/risks/strategy-themes?sec_type=index&exchange=
 *     Parallel L1 strategy -> L2 theme -> items tree.
 *   GET /api/analysis/signals/risks/rules?sec_type=index&code=000300
 *     Returns RiskRulesResponse: every rule of the security (all risk
 *     types) — general document, params in force and latest evaluation.
 *   GET /api/analysis/signals/risks/curves?sec_type=index&code=000300&risk_type=margin
 *     Returns RiskCurvesResponse: ONE CURVE PER RULE of the risk type
 *     plus the freshness pair (last_date, source_last_date).
 *   GET /api/analysis/signals/risks/performance?sec_type=…&code=…&risk_type=…
 *     Returns RiskPerformanceResponse: the type's month-end dated
 *     forecast runs (1y / 2y / 3y / 5y forward highs and lows on both
 *     curve and underlying targets), newest first.
 */

import { Router, type Request, type Response } from "express";
import {
  getRiskCurves,
  getRiskPerformance,
  getRiskRules,
  listRiskStrategyThemes,
  listRiskThemes,
} from "@api/services/analysis/index";
import { wrapAsync } from "@api/lib/http";
import { parseCode, parseExchange, parseSecType } from "./_shared.js";

const router = Router();

const queryText = (req: Request, name: string): string | null =>
  typeof req.query[name] === "string" && req.query[name] !== ""
    ? (req.query[name] as string)
    : null;

router.get(
  "/signals/risks/themes",
  wrapAsync(async (req: Request, res: Response) => {
    res.json(await listRiskThemes(parseSecType(req), parseExchange(req)));
  }),
);

router.get(
  "/signals/risks/strategy-themes",
  wrapAsync(async (req: Request, res: Response) => {
    res.json(
      await listRiskStrategyThemes(parseSecType(req), parseExchange(req)),
    );
  }),
);

router.get(
  "/signals/risks/rules",
  wrapAsync(async (req: Request, res: Response) => {
    res.json(await getRiskRules(parseSecType(req), parseCode(req)));
  }),
);

router.get(
  "/signals/risks/curves",
  wrapAsync(async (req: Request, res: Response) => {
    res.json(
      await getRiskCurves(
        parseSecType(req),
        parseCode(req),
        queryText(req, "risk_type"),
      ),
    );
  }),
);

router.get(
  "/signals/risks/performance",
  wrapAsync(async (req: Request, res: Response) => {
    res.json(
      await getRiskPerformance(
        parseSecType(req),
        parseCode(req),
        queryText(req, "risk_type"),
      ),
    );
  }),
);

export default router;
