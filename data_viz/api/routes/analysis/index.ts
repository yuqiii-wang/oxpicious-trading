/**
 * Analysis Commons API routes.
 *
 *  GET /api/analysis/mov-ave-spread/codes?sec_type=etf
 *    Returns the list of asset codes (ETF or index) that have analysis rows,
 *    with first/last date, n_dates, and the latest snapshot of all 9 gap
 *    values. `sec_type` must be 'etf' or 'index'.
 *
 *  GET /api/analysis/mov-ave-spread/chart?sec_type=etf&code=510050
 *    Returns all 9 pair time series for one asset (drives the 3×3 grid of
 *    small charts).
 *
 *  GET /api/analysis/mov-ave-spread/themes?sec_type=etf
 *    Returns the L1 sector → L2 industry → items tree for the ThemeSelector,
 *    filtered to codes that have rows in analysis.mov_ave_spreads_detail.
 *
 *  GET /api/analysis/market-beta/benchmarks
 *  GET /api/analysis/market-beta/chart?industry_ids=A,B,C
 *  GET /api/analysis/market-beta/chart-by-code?code= | /industry-curve?industry_id=
 *  GET /api/analysis/market-beta/index-series?codes=000001,399001
 *  GET /api/analysis/market-beta/beta?benchmark_code=&industry_ids=&pool_size=
 *    The Market Beta page's readers — the benchmark overlay series (once per
 *    page), the BATCHED per-industry member close + pool-slice aggregation
 *    slices, the single-code slice (strategy-primary indices), ONE industry's
 *    composite curve (News page trend card), the light close + trading_amount
 *    series for arbitrary index codes, and the rolling OLS market beta +
 *    correlation vs one benchmark computed at read time (the Beta & Excess
 *    view) — see market-beta.ts.
 *
 *  GET /api/analysis/debt/themes
 *    The classification nav's debt-mode tree — the ChinaBond yield curves'
 *    debt-type classification: L1 risk class (利率债 / 信用债) → L2 curve
 *    family → the curve as the item (see debt.ts).
 *
 *  GET /api/analysis/debt/yield-curve/tenors?code= | /debt/yield-curve?code=&tenor=
 *    One ChinaBond curve's published tenors and its yield + spread series
 *    at one tenor, read through the classification's link to the curve
 *    tables — see debt.ts.
 *
 *  GET /api/analysis/debt/equity-premium/codes | /debt/equity-premium?code=
 *  GET /api/analysis/debt/stock-bond-seesaw?code=
 *    The Analysis "Debt" tab's equity-bond premium and stock-bond see-saw
 *    readers (plus /debt/curve-pca, /debt/carry
 *    and /debt/ncd-policy-spread) — see debt.ts.
 *
 *  GET /api/analysis/macro/overnight-passthrough?code= | /macro/overnight-buckets?code=
 *  GET /api/analysis/macro/market-regime | /macro/market-daily | /macro/policy-events
 *    The Analysis Commons "Macro" card's readers — the US / global → CN
 *    macro transmission analytics (the overnight pass-through per index,
 *    its S&P 500 size bands, the half-year regime, the market daily
 *    pass-through, the 7D OMO policy events) — see macro.ts.
 *
 *  GET /api/analysis/options/vol-index-stats?underlying= | /options/wall-gex-stats?underlying=
 *  GET /api/analysis/options/strike-profile?underlying=&date=
 *    The Analysis "Options" page's options statistical-guide readers (the
 *    VIX guide's normalized vol-index statistics, the option-wall + GEX
 *    headline, the per-strike profile — built by analysis.options into the
 *    analysis schema, 2026-12-09) — see options.ts.
 *
 *  GET /api/analysis/holiday/scopes | /holiday/overview | /holiday/profile
 *  GET /api/analysis/holiday/events | /holiday/sessions   [?sec_type=&scope=]
 *    The Commons "Holiday" page's readers — the holiday / weekend study
 *    built weekly by analysis.holiday_study into analysis.holiday_events /
 *    holiday_days / holiday_study_days (every market closure categorized
 *    weekend / short holiday / long holiday, each session's holiday
 *    position, and per run scope the cross-section's return / breadth /
 *    turnover per session) — see holiday.ts.
 */

// Split verbatim out of routes/analysis.ts into per-topic subfiles in this
// directory; this file composes the sub-routers in the original section order.

import { Router } from "express";
import runRouter from "./run.js";
import movAveSpreadRouter from "./mov-ave-spread.js";
import perfAttrRouter from "./perf-attr.js";
import marketBetaRouter from "./market-beta.js";
import industryCorrRouter from "./industry-corr.js";
import industryAttributionRouter from "./industry-attribution.js";
import valuationRouter from "./valuation.js";
import signalsValuationRouter from "./signals-valuation.js";
import signalsRisksRouter from "./signals-risks.js";
import signalsCustomRouter from "./signals-custom.js";
import trendRegimesRouter from "./trend-regimes.js";
import crowdednessRouter from "./crowdedness.js";
import marginTrendsRouter from "./margin-trends.js";
import volatilityRouter from "./volatility.js";
import oracleRouter from "./oracle.js";
import signalRulesAuditRouter from "./signal-rules-audit.js";
import debtRouter from "./debt.js";
import macroRouter from "./macro.js";
import optionsRouter from "./options.js";
import holidayRouter from "./holiday.js";
import riseFallRouter from "./rise-fall.js";

const router = Router();

router.use(runRouter);
router.use(movAveSpreadRouter);
router.use(perfAttrRouter);
router.use(marketBetaRouter);
router.use(industryCorrRouter);
router.use(industryAttributionRouter);
router.use(valuationRouter);
router.use(signalsValuationRouter);
router.use(signalsRisksRouter);
router.use(signalsCustomRouter);
router.use(trendRegimesRouter);
router.use(crowdednessRouter);
router.use(marginTrendsRouter);
router.use(volatilityRouter);
router.use(oracleRouter);
router.use(signalRulesAuditRouter);
router.use(debtRouter);
router.use(macroRouter);
router.use(optionsRouter);
router.use(holidayRouter);
router.use(riseFallRouter);

// Re-exported for parity with the old routes/analysis.ts module surface.
export { INDUSTRY_CORR_RUN_TAG, INDUSTRY_CORR_OFFSET_RUN_TAG } from "./industry-corr.js";
export { RISE_FALL_RUN_TAG } from "./rise-fall.js";
export { SIGNAL_RULES_AUDIT_RUN_TAG } from "./signal-rules-audit.js";

export default router;
