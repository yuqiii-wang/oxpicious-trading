/**
 * Trends & Regimes routes (/signals/trend-regimes/*) — the Analysis
 * Signals "Trends & Regimes" page (2026-12-14; user-directed "in analysis
 * signal add a new card metadata, which is to describe the day signal
 * meta ... both have existing data in DB, import them as the underlying
 * to display, no duplicate computation, but need to write rules
 * (reference valuation rules)"; the tier renamed from "metadata"
 * 2026-12-16).
 *
 * Modelled on Short-Term Movs (the Valuation / Risks twin): the RULES sit
 * ABOVE the chart, the STATE-RUN HISTORY BELOW it. The rule layer is
 * analysis_signals.trend_regimes_rules (populated by
 * analysis.analysis_signals.trend_regimes — documents only); the day
 * states are IMPORTED straight off the owning pipelines' existing tables
 * (analysis.trend_days, stats.market_regimes,
 * analysis.mov_ave_spreads_detail) — nothing is recomputed and the tier
 * owns no substrate table.
 *
 *   GET /api/analysis/signals/trend-regimes/rules?sec_type=index&code=000300
 *     Returns TrendRegimesRulesResponse: every rule of the security (all
 *     trend-regime types) — the general document, the params in force and
 *     the evidence read off the underlying's stored day states.
 *   GET /api/analysis/signals/trend-regimes/series?sec_type=index&code=000300&trend_regime_type=trend_regimes
 *     Returns TrendRegimesSeriesResponse: ONE SERIES PER RULE of the
 *     trend-regime type (the day states + their same-state runs) + the
 *     security's daily closes (the chart's close lane, off the sec_type's
 *     own bars source — the industry composite its pool-'all' mean close).
 *
 * The page's nav trees are the MA-Spread universe endpoints (GET
 * /api/analysis/mov-ave-spread/{themes,strategy-themes} — the codes with
 * rows in analysis.mov_ave_spreads_detail, the alignment rule's store), so
 * this router carries no themes routes of its own.
 */

import { Router, type Request, type Response } from "express";
import { getTrendRegimesRules, getTrendRegimesSeries } from "@api/services/analysis/index";
import { wrapAsync } from "@api/lib/http";
import { parseSecType, parseCode } from "./_shared.js";

const router = Router();

/** A string query param (null when absent or empty). */
const queryText = (req: Request, name: string): string | null =>
  typeof req.query[name] === "string" && req.query[name] !== ""
    ? (req.query[name] as string)
    : null;

router.get("/signals/trend-regimes/rules", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getTrendRegimesRules(parseSecType(req), parseCode(req)));
}));

router.get("/signals/trend-regimes/series", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getTrendRegimesSeries(
    parseSecType(req),
    parseCode(req),
    queryText(req, "trend_regime_type"),
  ));
}));

export default router;
