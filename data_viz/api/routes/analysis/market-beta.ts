/**
 * Market Beta routes (/market-beta/*).
 * Full route docs: see index.ts.
 */

import { Router, type Request, type Response } from "express";
import {
  getIndustryCurve,
  getMarketBetaBenchmarks,
  getMarketBetaBeta,
  getMarketBetaCharts,
  getMarketBetaChartByCode,
  getMarketBetaIndexSeries,
  getMarketParticipation,
  listMarketBetaThemes,
  listMarketBetaStrategyThemes,
} from "../../services/analysis/index.js";
import { wrapAsync, strParam, intParam } from "../../lib/http.js";

const router = Router();

// ---- Market Beta (member index values, rebased to 100 client-side)
//   NO per-code aggregation table — the per-index data is queried directly
//   from stats.index_basic_stats JOIN stats.sec_classification at request
//   time; the precomputed mean/var overlay comes from stats.industry_basic_stats
//   (renamed from analysis.industry_sentiments 2026-08-24, built by
//   builds.industry). The frontend rebases each member index to 100 at the
//   start of the displayed (zoom) window (scale-invariant comparison across
//   indices with different absolute price levels).
//
//   GET /api/analysis/market-beta/themes
//     Returns the L1 sector → L2 industry tree (SectorNode[]) built directly
//     from stats.sec_classification (type='index'). Each industry's chip
//     count = number of member indices in that industry.
//
//   GET /api/analysis/market-beta/chart?industry_ids=BANKS,AI
//     BATCHED chart fetch: one slice per requested industry — per-index
//     close time series (one entry per member index, raw daily closes; the
//     frontend rebases each to 100 at the start of the visible (zoom)
//     window) + the precomputed mean/var aggregation rows per pool_size
//     slice — plus the broad-market benchmark close series ONCE (they were
//     duplicated into every per-industry response until 2026-12-12).
//
//   GET /api/analysis/market-beta/benchmarks
//     The broad-market benchmark close series alone (the multi-select
//     overlay dropdown's data) — cached client-side per page.
//
//   GET /api/analysis/market-beta/industry-curve?industry_id=BROAD_SSE
//     Returns ONE industry's composite close series only (stats.industry_
//     basic_stats 'all' slice: the member indices' mean close rebased to 100
//     at history start) — for a page that needs just the industry's own
//     curve (the News page's trend card), not every member index's.
router.get("/market-beta/themes", wrapAsync(async (req: Request, res: Response) => {
  const exchange = strParam(req, "exchange");
  res.json(await listMarketBetaThemes(exchange));
}));

/** GET /api/analysis/market-beta/strategy-themes */
router.get("/market-beta/strategy-themes", wrapAsync(async (req: Request, res: Response) => {
  const exchange = strParam(req, "exchange");
  res.json(await listMarketBetaStrategyThemes(exchange));
}));

router.get("/market-beta/benchmarks", wrapAsync(async (_req: Request, res: Response) => {
  res.json({ benchmarks: await getMarketBetaBenchmarks() });
}));

/** GET /api/analysis/market-beta/index-series?codes=000001,399001
 *  The LIGHT close + trading_amount daily series for the given index codes
 *  — the shared read for panels that plot only close / turnover (the
 *  market-trend overview used to pull the full OHLC+MA baseline bundle per
 *  index). */
router.get("/market-beta/index-series", wrapAsync(async (req: Request, res: Response) => {
  const raw = strParam(req, "codes", { required: true });
  const codes = raw.split(",").map((s) => s.trim()).filter((s) => s.length > 0);
  res.json(await getMarketBetaIndexSeries(codes));
}));

/** GET /api/analysis/market-beta/beta
 *    ?benchmark_code=000300&industry_ids=BANKS,AI&pool_size=all
 *  The rolling OLS market beta (+ rolling correlation) for the selected
 *  industries vs ONE broad-market benchmark — computed at read time from
 *  the daily closes (industry composite 'all'-pool mean_close vs benchmark
 *  close), no pipeline table. Drives the Beta & Excess view. */
router.get("/market-beta/beta", wrapAsync(async (req: Request, res: Response) => {
  const benchmarkCode = strParam(req, "benchmark_code", { required: true });
  const rawIds = strParam(req, "industry_ids", { required: true });
  const industryIds = rawIds.split(",").map((s) => s.trim()).filter((s) => s.length > 0);
  const poolSize = strParam(req, "pool_size") ?? "all";
  res.json(await getMarketBetaBeta(benchmarkCode, industryIds, poolSize));
}));

router.get("/market-beta/chart", wrapAsync(async (req: Request, res: Response) => {
  const raw = strParam(req, "industry_ids", { required: true });
  const industryIds = raw.split(",").map((s) => s.trim()).filter((s) => s.length > 0);
  res.json(await getMarketBetaCharts(industryIds));
}));

/** GET /api/analysis/market-beta/industry-curve?industry_id=BROAD_SSE
 *  ONE industry's composite close series — the light read for the News
 *  page's trend card (one curve, no member-index series, no benchmarks). */
router.get("/market-beta/industry-curve", wrapAsync(async (req: Request, res: Response) => {
  const industryId = strParam(req, "industry_id", { required: true });
  res.json(await getIndustryCurve(industryId));
}));

/** GET /api/analysis/market-beta/chart-by-code?code=931696
 *  Returns the chart slice (close series + stock_num) for a single index
 *  code. Used when an L3 index chip is clicked under a strategy/theme —
 *  strategy-primary indices may lack an industry_id classification. */
router.get("/market-beta/chart-by-code", wrapAsync(async (req: Request, res: Response) => {
  const code = strParam(req, "code", { required: true });
  res.json(await getMarketBetaChartByCode(code));
}));

/** GET /api/analysis/market-beta/participation?days=260
 *  The Market Participation panel series: latest N trading days of
 *  analysis.market_participation (whole-market turnover / SSE share /
 *  advance-decline breadth), oldest first. */
router.get("/market-beta/participation", wrapAsync(async (req: Request, res: Response) => {
  const days = intParam(req, "days", { required: true, min: 1, max: 5000, strict: true });
  res.json(await getMarketParticipation(days));
}));

export default router;
