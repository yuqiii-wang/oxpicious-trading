/**
 * MA-Spread panel routes (/mov-ave-spread/*) + /market-regimes.
 * Full route docs: see index.ts.
 */

import { Router, type Request, type Response } from "express";
import {
  listMovAveSpreadCodes,
  getMovAveSpreadChart,
  getMovAveSpreadChartPairs,
  getMovAveSpreadChartEma,
  getMovAveSpreadChartShared,
  getMovAveSpreadChartExtras,
  getMovAveSpreadRsiPeriods,
  getMarketRegimeSpans,
  getMarketRegimeWaitAudit,
  listMovAveSpreadThemes,
  listMovAveSpreadStrategyThemes,
} from "../../services/analysis/index.js";
import { parseSecType, parseCode, parseExchange } from "./_shared.js";
import { wrapAsync, strParam, HttpError } from "../../lib/http.js";

const router = Router();

router.get("/mov-ave-spread/codes", wrapAsync(async (req: Request, res: Response) => {
  res.json(await listMovAveSpreadCodes(
    parseSecType(req),
    undefined, undefined, undefined, undefined,
    parseExchange(req),
  ));
}));

router.get("/mov-ave-spread/chart", wrapAsync(async (req: Request, res: Response) => {
  const code = parseCode(req);
  if (!code) throw HttpError.missingParam("code");
  res.json(await getMovAveSpreadChart(code, parseSecType(req)));
}));

// ---- MA-Spread chart BLOCKS (per-table async loads) ----
// The panel fires all three in parallel and renders as soon as the REQUIRED
// pairs block lands; ema populates the EMA chip grid and shared feeds the
// tooltip metrics when they arrive (both best-effort).
// GET /api/analysis/mov-ave-spread/chart/pairs?sec_type=stock&code=600256
router.get("/mov-ave-spread/chart/pairs", wrapAsync(async (req: Request, res: Response) => {
  const code = parseCode(req);
  if (!code) throw HttpError.missingParam("code");
  res.json(await getMovAveSpreadChartPairs(code, parseSecType(req)));
}));

// GET /api/analysis/mov-ave-spread/chart/ema?sec_type=stock&code=600256
router.get("/mov-ave-spread/chart/ema", wrapAsync(async (req: Request, res: Response) => {
  const code = parseCode(req);
  if (!code) throw HttpError.missingParam("code");
  res.json(await getMovAveSpreadChartEma(code, parseSecType(req)));
}));

// GET /api/analysis/mov-ave-spread/chart/shared?sec_type=stock&code=600256
router.get("/mov-ave-spread/chart/shared", wrapAsync(async (req: Request, res: Response) => {
  const code = parseCode(req);
  if (!code) throw HttpError.missingParam("code");
  res.json(await getMovAveSpreadChartShared(code, parseSecType(req)));
}));

// ---- MA-Spread on-demand metric groups ----
// GET /api/analysis/mov-ave-spread/extras?sec_type=etf&code=510050&metrics=amt,ohlc
//   metrics = comma-separated subset of amt | ohlc | rfest | rfaudit |
//   streaks | pxvol | gaps | rsiranks | momentum | alignment | money_flow.
//   Only the requested groups are queried and present in the response. The
//   panel fetches a group the first time one of its control buttons is
//   picked (Amt/MA chips, Roof/Floor Trendlines + Est levels + the rebound
//   audit, High/Low Streaks, Px-Vol States, Top-10% OHLC Days, the RSI
//   Trends Top-% select) so the default page load carries just the pair
//   series. The money_flow group (the VWAP / MFI / CMF / A-D series over
//   analysis.mov_ave_money_flow + the per-family availability verdict)
//   serves the Short-Term Movs signals panel's money-flow picks.
router.get("/mov-ave-spread/extras", wrapAsync(async (req: Request, res: Response) => {
  const code = parseCode(req);
  if (!code) throw HttpError.missingParam("code");
  const metrics = strParam(req, "metrics") ?? "";
  res.json(await getMovAveSpreadChartExtras(code, parseSecType(req), metrics));
}));

// ---- MA-Spread RSI history-rank PERIODS (the incremental period counter)
// GET /api/analysis/mov-ave-spread/rsi-periods?sec_type=etf&code=510050&pct=0.02&windows=14,3
//   The RSI Trends section's "periods" unit mode. The picked pct is a
//   target in PERIOD units against the code's business-day count N
//   ("a period counts as one unit"): 10% asks for ceil(5% x N) rise +
//   ceil(5% x N) drop periods. The counter starts at the chip's own DAY
//   threshold (the date mode's cutoff) and widens it 5% at a time until
//   BOTH sides reach the target — so a trend that pins the RSI in a
//   tail (few periods at the chip's threshold) is shaded far more
//   widely than in the date mode. A period is a maximal run of
//   consecutive same-side qualifying days, at most 5 days. `windows` is
//   the RSI windows in FILL order (the first window's periods take
//   their dates, the later ones fill the others); default = the
//   registry order 3,6,10,14,20,60. pct and fill order are part of the
//   count — either change refetches. Returns MovAveSpreadRsiPeriodsResponse.
router.get("/mov-ave-spread/rsi-periods", wrapAsync(async (req: Request, res: Response) => {
  const code = parseCode(req);
  if (!code) throw HttpError.missingParam("code");
  res.json(await getMovAveSpreadRsiPeriods(
    code, parseSecType(req), strParam(req, "pct"), strParam(req, "windows")));
}));

// ---- Market-regime SPANS (stats.market_regime_spans table) ----
// GET /api/analysis/market-regimes?sec_type=etf&code=510050
//   One (sec_type, code)'s contiguous same-regime spans (calm/hot/
//   panic/quiet), grouped per regime — the shading source for the
//   shared CodeTrendChart's Regimes toggle and the MA-Spread panel's
//   regime chip group. Pure row read — spans are materialized by
//   builds.market_regimes alongside the daily registry. Replaces the
//   retired /market-hypes episodes endpoint (stats.mov_ave_market_hypes
//   — dropped).
router.get("/market-regimes", wrapAsync(async (req: Request, res: Response) => {
  const code = parseCode(req);
  if (!code) throw HttpError.missingParam("code");
  res.json(await getMarketRegimeSpans(code, parseSecType(req)));
}));

// GET /api/analysis/market-regimes/wait-audit?sec_type=&code=
//   The same spans' 100% / 80%-train / 20%-test WAIT AUDIT
//   (getMarketRegimeWaitAudit): the change-wait cells (regime x
//   maturity, train medians + the test split's realization), the
//   per-day transition matrix, the target-event waits (alarm /
//   de-escalation) and the live span's reading - the MA-Spread Market
//   Regimes row's "how long until the regime changes" numbers.
//   Read-time fold off the spans table; no storage.
router.get("/market-regimes/wait-audit", wrapAsync(async (req: Request, res: Response) => {
  const code = parseCode(req);
  if (!code) throw HttpError.missingParam("code");
  res.json(await getMarketRegimeWaitAudit(code, parseSecType(req)));
}));

// ---- MA-Spread themes tree (L1 sector → L2 industry → items)
// Mirrors /api/analysis/perf-attr/themes but only includes codes that have
// rows in analysis.mov_ave_spreads_detail for the requested sec_type. Used
// by the ThemeSelector on the MA-Spread page.
router.get("/mov-ave-spread/themes", wrapAsync(async (req: Request, res: Response) => {
  res.json(await listMovAveSpreadThemes(parseSecType(req), parseExchange(req)));
}));

/** GET /api/analysis/mov-ave-spread/strategy-themes?sec_type=etf */
router.get("/mov-ave-spread/strategy-themes", wrapAsync(async (req: Request, res: Response) => {
  res.json(await listMovAveSpreadStrategyThemes(parseSecType(req), parseExchange(req)));
}));

export default router;
