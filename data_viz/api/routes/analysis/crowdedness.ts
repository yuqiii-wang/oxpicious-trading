/**
 * Market Crowdedness routes (/market-crowdedness/*).
 * Full route docs: see index.ts.
 */

import { Router, type Request, type Response } from "express";
import {
  listMarketCrowdednessCodes,
  getMarketCrowdednessChart,
  getMarketCrowdednessHotTech,
  listMarketCrowdednessHotYears,
  listMarketCrowdednessThemes,
  listMarketCrowdednessStrategyThemes,
  getMarketCrowdednessSmallCap,
} from "../../services/analysis/index.js";
import { parseSecType, parseCode, parseExchange } from "./_shared.js";
import { wrapAsync, HttpError } from "../../lib/http.js";

const router = Router();

// ---- Market Crowdedness (analysis.market_crowdedness)
//   Per-(code, sec_type, date) crowdedness curve for indices and
//   composite industries, built by analysis.market_crowdedness — the
//   percentile-normalized multi-pillar score (0.30 concentration /
//   0.30 flow / 0.25 co-movement / 0.15 valuation vs the pool's own
//   250-day history) over the pool's stable hot set (top 10% by
//   60-active-day mean amount, re-ranked daily). The nav/codes
//   universe is the FULL classification (stats.sec_classification
//   type='index' + stats.industry_identity entities) — deliberately NOT
//   restricted to codes with rows; other codes plot close + amount
//   only.
//
//   GET /api/analysis/market-crowdedness/codes?sec_type=index&exchange=SS
//     Returns MarketCrowdednessCodesResponse: the flat (code, name)
//     universe for the page's codes shell (index | industry).
//   GET /api/analysis/market-crowdedness/themes?sec_type=index
//     L1 sector → L2 industry → items tree for SecClassificationNav.
//   GET /api/analysis/market-crowdedness/strategy-themes?sec_type=index
//     Parallel L1 strategy → L2 theme tree (RIGHT column).
//   GET /api/analysis/market-crowdedness/chart?sec_type=index&code=000001
//                                                          [&hot_year=2025]
//     Returns MarketCrowdednessChartResponse: daily (date, close,
//     trading_amount, crowdedness_score, the raw pillars + percentiles,
//     evidence, top_stocks) rows for one security — metric fields NULL
//     on dates with no defined crowdedness row. Optional hot_year (a
//     calendar year) swaps in the YEAR-PINNED variant from
//     analysis.market_crowdedness_year: the hot basket frozen to that
//     year's roster, applied across the whole history (a member
//     contributes only on dates it traded).
//   GET /api/analysis/market-crowdedness/hot-years?sec_type=index&code=000001
//     Returns MarketCrowdednessHotYearsResponse: the pinned variants
//     available for the code (years, newest first) — the dropdown
//     source.
//   GET /api/analysis/market-crowdedness/hot-tech?sec_type=index&code=000001
//     Returns MarketCrowdednessHotTechResponse: daily (date, close,
//     hot_n, mean/median + mean_pct/median_pct of the eight hot-tech
//     metrics) rows for one security — the hot stocks' typical
//     technical profile from analysis.market_crowdedness_hot_tech over
//     the day's rolling hot set; metric fields NULL on dates with no
//     hot-tech row (rolling only — no hot_year param).
//   GET /api/analysis/market-crowdedness/small-cap[&industry=BROAD_CSI300]
//     Returns SmallCapRotationResponse: the full rotation study series
//     (theme, benchmark, rows, shock) from
//     analysis.smallcap_rotation — the 中小盘 theme composite vs the
//     broad benchmark beside the large-cap crowd gauge, the page's
//     中小盘 mode panel data. Optional `industry` names the pair's
//     broad leg — a 宽基/BROAD classification industry_id whose
//     equal-weight member-return composite rides back as leg_ret
//     (2026-12-17 pair selection; default BROAD_CSI300 沪深300, the
//     stored benchmark's own family). Each row carries the ROLLING
//     two-curve spread (the trailing 120-row rebase gap), rot20 and
//     the broad day's shock z; `shock` carries the CROWD x SHOCK study
//     cells (significant broad rise/fall x crowd ON/OFF → the 中小盘
//     composite's forward performance, 5y pooled).
router.get("/market-crowdedness/codes", wrapAsync(async (req: Request, res: Response) => {
  res.json(await listMarketCrowdednessCodes(
    parseSecType(req),
    parseExchange(req),
  ));
}));

router.get("/market-crowdedness/themes", wrapAsync(async (req: Request, res: Response) => {
  res.json(await listMarketCrowdednessThemes(
    parseSecType(req),
    parseExchange(req),
  ));
}));

router.get("/market-crowdedness/strategy-themes", wrapAsync(async (req: Request, res: Response) => {
  res.json(await listMarketCrowdednessStrategyThemes(
    parseSecType(req),
    parseExchange(req),
  ));
}));

router.get("/market-crowdedness/chart", wrapAsync(async (req: Request, res: Response) => {
  const code = parseCode(req);
  if (!code) throw HttpError.missingParam("code");
  const hotYear = typeof req.query.hot_year === "string"
    ? req.query.hot_year
    : undefined;
  res.json(await getMarketCrowdednessChart(
    code, parseSecType(req), hotYear,
  ));
}));

router.get("/market-crowdedness/hot-years", wrapAsync(async (req: Request, res: Response) => {
  const code = parseCode(req);
  if (!code) throw HttpError.missingParam("code");
  res.json(await listMarketCrowdednessHotYears(
    code, parseSecType(req),
  ));
}));

router.get("/market-crowdedness/hot-tech", wrapAsync(async (req: Request, res: Response) => {
  const code = parseCode(req);
  if (!code) throw HttpError.missingParam("code");
  res.json(await getMarketCrowdednessHotTech(
    code, parseSecType(req),
  ));
}));

router.get("/market-crowdedness/small-cap", wrapAsync(async (req: Request, res: Response) => {
  const industry = typeof req.query.industry === "string"
    ? req.query.industry
    : undefined;
  const subjectCode = typeof req.query.subject_code === "string"
    ? req.query.subject_code
    : undefined;
  const benchmarkCode = typeof req.query.benchmark_code === "string"
    ? req.query.benchmark_code
    : undefined;
  res.json(await getMarketCrowdednessSmallCap(industry, subjectCode, benchmarkCode));
}));

export default router;
