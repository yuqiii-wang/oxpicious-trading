/**
 * Signals Custom routes (/signals/custom/*) — the Analysis Signals
 * "Custom" page (2026-12-10), the valuation/risks tier shape.
 *
 * Modelled on Short-Term Movs: the RULES sit ABOVE the chart, the
 * HISTORY BELOW it. Backed by analysis_signals.{custom_rules,
 * custom_signals} (populated by analysis.analysis_signals.custom; the
 * first rule open_close_gap, sub type 6600 — fired as defined, no
 * trend/regime cells, no measured gate).
 *
 *   GET /api/analysis/signals/custom/rules?sec_type=index&code=000001
 *     Returns CustomRulesResponse: every rule row of the security
 *     (both actions) with the constant rule_params (constants +
 *     informational evidence) and the freshness pair (last_date,
 *     source_last_date) for the ad-hoc run button.
 *   GET /api/analysis/signals/custom/history?sec_type=index&code=000001
 *     Returns CustomHistoryResponse: the fired events, newest first —
 *     each with the qualifying stretch's cutoff_date.
 */

import { Router, type Request, type Response } from "express";
import {
  getCustomHistory,
  getCustomRules,
} from "@api/services/analysis/signals/custom/rules.js";
import { wrapAsync } from "@api/lib/http";
import { parseCode, parseSecType } from "./_shared.js";

const router = Router();

router.get(
  "/signals/custom/rules",
  wrapAsync(async (req: Request, res: Response) => {
    res.json(await getCustomRules(parseSecType(req), parseCode(req)));
  }),
);

router.get(
  "/signals/custom/history",
  wrapAsync(async (req: Request, res: Response) => {
    res.json(await getCustomHistory(parseSecType(req), parseCode(req)));
  }),
);

export default router;
