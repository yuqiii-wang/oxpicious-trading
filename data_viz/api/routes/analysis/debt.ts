/**
 * Debt analytics routes (/debt/*).
 * Full route docs: see index.ts.
 */

import { Router, type Request, type Response } from "express";
import {
  listDebtThemes,
  listDebtBroadMarketFlagships,
  getDebtCurveTenors,
  getDebtCurveSeries,
  listDebtEquityPremiumCodes,
  getDebtEquityPremium,
  getDebtStockBondSeesaw,
  getDebtCurvePca,
  getDebtCarry,
  getDebtNcdPolicySpread,
  getDebtPolicyBound,
  getDebtSeesawSignal,
  getDebtCnUsSpread,
  getDebtYieldStreaks,
  getDebtRoofFloorRegistry,
  getDebtRoofFloor,
  getDebtRsiPeriods,
} from "../../services/analysis/index.js";
import { strParam, wrapAsync, HttpError } from "../../lib/http.js";

const router = Router();

/** A curve key as the yield-curve endpoints accept it — the shape of
 *  static.debt_classification.code ('cgb', 'mtn_aaa', …). Defense in depth
 *  on top of the parameterized queries. */
const CURVE_KEY_RE = /^[a-z0-9_]{1,32}$/;

/** The required `code` param, shape-checked (INVALID_PARAM otherwise). */
function curveCodeParam(req: Request): string {
  const code = strParam(req, "code", { required: true });
  if (code === undefined) throw HttpError.missingParam("code");
  if (!CURVE_KEY_RE.test(code)) {
    throw HttpError.invalidParam("code", "not a curve key");
  }
  return code;
}

// ---- Debt analytics (analysis.debt_analytics)
//   The panels behind the Analysis app's "Debt" tab (/analysis/debt),
//   read from the analysis.debt_* tables the analysis.debt_analytics
//   pipeline builds off the stats.debt_* family, plus ONE ChinaBond
//   curve's yield series read through its debt-type classification.
//   Every series endpoint returns the WHOLE history (the UI slices via
//   dataZoom). Rates / spreads in percentage points.
//
//   GET /api/analysis/debt/themes
//     Returns SectorNode[]: the classification nav's debt-mode tree — the
//     ChinaBond yield curves' debt-type classification: L1 risk class
//     (利率债 / 信用债) → L2 curve family (国债 / 中短期票据 / 城投债 /
//     二级资本债 / 同业存单) → the curve as the item (code = the curve key,
//     e.g. cgb / mtn_aaa). Not a series: the nav tree the debt-mode pages
//     plug in (DEBT_NAV_SOURCE on the UI).
//   GET /api/analysis/debt/themes/broad-market-flagships
//     Returns DebtBroadMarketFlagshipsResponse: the broad-market FLAGSHIP
//     indices (the benchmark_broadmarket tag — 宽基基准: 上证指数 / 上证50 /
//     沪深300 / 科创50 / 深证成指) with their display names. The nav SCOPE
//     of the debt-equity pages (Equity-Bond Premium, Stock-Bond See-Saw):
//     only these index items are enabled in their classification nav,
//     every other index chip renders disabled.
//   GET /api/analysis/debt/yield-curve/tenors?code=cgb
//     Returns DebtCurveTenorsResponse: the standard tenors one curve
//     publishes (bond_tenor labels, ascending maturity).
//   GET /api/analysis/debt/yield-curve?code=cgb&tenor=10y
//     Returns DebtCurveSeriesResponse: one curve's yield + spread series
//     at one tenor, following the classification's link to the curve's
//     rows (a credit_curve key → stats.debt_credit_curve; no key → the
//     wide stats.debt_treasury). spread_kind names what the spread is
//     (credit vs term). 404 on an unknown curve, 400 on an unknown tenor.
//   GET /api/analysis/debt/equity-premium/codes
//     Returns DebtEquityPremiumCodesResponse: the indices with
//     equity-premium rows (the 10 study indices) + display names.
//   GET /api/analysis/debt/equity-premium?code=000001
//     Returns DebtEquityPremiumResponse: one index's premium series
//     (earnings yield − 10Y CGB yield, rolling channel, percentile) plus
//     its two frontiers — last_date (the series' last row) and
//     source_last_date (the latest date the index's PE source could
//     build). No rows, or last_date < source_last_date, = the index is
//     not built / not up to date: the page shows its on-demand build
//     button (POST /api/analysis/run-analysis, module debt_analytics —
//     the nightly run builds the 10 study indices only).
//   GET /api/analysis/debt/stock-bond-seesaw?code=000001
//     Returns DebtStockBondSeesawResponse: one index's stock-bond see-saw
//     series (股债跷跷板 — its daily return against the CGB yield change:
//     rolling correlation / beta per tenor per window, expanding and
//     calendar-year correlation) plus the same two frontiers off its close
//     source (last_date, source_last_date) and the index's display name.
//     Same on-demand build contract as the equity premium.
//   GET /api/analysis/debt/curve-pca
//     Returns DebtCurvePcaResponse: the treasury curve's level / slope /
//     curvature factor scores + the slope factor's variance share and
//     the three-factor share, per trading day.
//   GET /api/analysis/debt/carry
//     Returns DebtCarryResponse: the CGB tenor carry / roll-down panel.
//   GET /api/analysis/debt/ncd-policy-spread
//     Returns DebtNcdPolicySpreadResponse: the 1Y NCD vs MLF / 7D OMO
//     policy-rate steps and spreads.
//   GET /api/analysis/debt/cn-us-spread
//     Returns DebtCnUsSpreadResponse: the matched CGB / US Treasury
//     yields (2Y/5Y/10Y/30Y) and the CGB−UST spreads (中美利差).
//   GET /api/analysis/debt/yield-streaks
//     Returns DebtYieldStreaksResponse: every ChinaBond yield series'
//     band-break excursion streaks (treasury + credit curves): the
//     episodes where the yield stayed above (side "high" — yields
//     historically HIGH) or below ("low") its own trailing percentile
//     band, per window / tightness combo. The UI filters client-side.
//   GET /api/analysis/debt/roof-floor/registry
//     Returns DebtRoofFloorRegistryResponse: every (curve, tenor) series
//     the roof/floor stack builds (the yield-streaks registry) with the
//     curve's display name + family — the Short-Term Movements page's
//     nav scope + the curve signal panel's tenor chips.
//   GET /api/analysis/debt/roof-floor?code=&tenor=[&metrics=]
//     Returns DebtRoofFloorResponse: the picked series' roof/floor
//     trendlines panels — the anchor LINES per window (the window's
//     top + 2nd yield highs/lows, slopes, the move from the last
//     anchor) carrying the PERIOD-INVARIANT short-term signal rule
//     columns (range_pos_252 / the bp distances / the RSI 30+25
//     levels, bars and recent-high states) + the read-time in-high-
//     streak flag, and the LEVEL ESTIMATES per method × window (the
//     shared 'roof_floor_method' registry), both pivoted per date off
//     the lines table's own dates (index-aligned). `metrics` — comma
//     subset of {lines, estimates}, default both. Every level is a
//     YIELD level. (The former /debt/short-term-movements and
//     /debt/short-term-movements/series endpoints and the movements
//     table behind them were removed 2026-12-01 — the rule rides the
//     roof/floor lines.)
//   GET /api/analysis/debt/rsi-periods?code=&tenor=&pct=[&windows=]
//     Returns DebtRsiPeriodsResponse: the picked series' RSI history-
//     rank periods under the INCREMENTAL PERIOD COUNTER — the Movements
//     card's RSI "periods" unit mode. The pct is a target in PERIOD
//     units against the series' business-day count N: 10% asks for
//     ceil(5% x N) rise + ceil(5% x N) drop periods; the counter starts
//     at the chip's own DAY threshold and widens it 5% at a time until
//     BOTH sides reach the target, so a trend that pins the yield RSI
//     in a tail is shaded far more widely than the date mode. A period
//     is a maximal run of consecutive same-side qualifying days, at most
//     5 days. `windows` = the RSI windows in FILL order (default 30,25,6
//     — the active window leads). pct and fill order refetch.
//   GET /api/analysis/debt/seesaw-signal?code=&tenor=
//     Returns DebtSeesawSignalResponse: the picked series' Stock-Bond
//     See-Saw signal rows (analysis.debt_seesaw_signal — the Short-Term
//     Tech debt panel's Stock-Bond See-Saw type): the yield, the equity
//     driver's state (RSI / its top-tail bar / the blow-off flag), the
//     see-saw corr gauges, the trailing-year level gauges and the
//     two-rule event machine (BUY the yield-high turn, SELL the driver
//     blow-off in the bottom-third zone); stance / event decode through
//     the 'action' index.
router.get("/debt/themes", wrapAsync(async (_req: Request, res: Response) => {
  res.json(await listDebtThemes());
}));

router.get("/debt/themes/broad-market-flagships", wrapAsync(async (_req: Request, res: Response) => {
  res.json(await listDebtBroadMarketFlagships());
}));

router.get("/debt/yield-curve/tenors", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getDebtCurveTenors(curveCodeParam(req)));
}));

router.get("/debt/yield-curve", wrapAsync(async (req: Request, res: Response) => {
  const tenor = strParam(req, "tenor", { required: true });
  if (tenor === undefined) throw HttpError.missingParam("tenor");
  res.json(await getDebtCurveSeries({ code: curveCodeParam(req), tenor }));
}));

router.get("/debt/equity-premium/codes", wrapAsync(async (_req: Request, res: Response) => {
  res.json(await listDebtEquityPremiumCodes());
}));

router.get("/debt/equity-premium", wrapAsync(async (req: Request, res: Response) => {
  const code = strParam(req, "code", { required: true });
  if (!code) throw HttpError.missingParam("code");
  res.json(await getDebtEquityPremium(code));
}));

router.get("/debt/stock-bond-seesaw", wrapAsync(async (req: Request, res: Response) => {
  const code = strParam(req, "code", { required: true });
  if (!code) throw HttpError.missingParam("code");
  res.json(await getDebtStockBondSeesaw(code));
}));

router.get("/debt/curve-pca", wrapAsync(async (_req: Request, res: Response) => {
  res.json(await getDebtCurvePca());
}));

router.get("/debt/carry", wrapAsync(async (_req: Request, res: Response) => {
  res.json(await getDebtCarry());
}));

router.get("/debt/ncd-policy-spread", wrapAsync(async (_req: Request, res: Response) => {
  res.json(await getDebtNcdPolicySpread());
}));

router.get("/debt/policy-bound", wrapAsync(async (req: Request, res: Response) => {
  const code = strParam(req, "code", { required: true });
  if (!code) throw HttpError.missingParam("code");
  const tenor = strParam(req, "tenor", { required: true });
  if (!tenor) throw HttpError.missingParam("tenor");
  res.json(await getDebtPolicyBound(code, tenor));
}));

// GET /api/analysis/debt/seesaw-signal?code=&tenor=
//   Returns DebtSeesawSignalResponse: the picked series' Stock-Bond
//   See-Saw signal rows (the Short-Term Movs debt panel's 5th type —
//   the pipeline-served rule rows: BUY the yield-high turn, SELL the
//   equity driver's blow-off in the bottom-third zone, the corr gauges
//   + driver state as context).
router.get("/debt/seesaw-signal", wrapAsync(async (req: Request, res: Response) => {
  const code = strParam(req, "code", { required: true });
  if (!code) throw HttpError.missingParam("code");
  const tenor = strParam(req, "tenor", { required: true });
  if (!tenor) throw HttpError.missingParam("tenor");
  res.json(await getDebtSeesawSignal(code, tenor));
}));

router.get("/debt/cn-us-spread", wrapAsync(async (_req: Request, res: Response) => {
  res.json(await getDebtCnUsSpread());
}));

router.get("/debt/yield-streaks", wrapAsync(async (_req: Request, res: Response) => {
  res.json(await getDebtYieldStreaks());
}));

router.get("/debt/roof-floor/registry", wrapAsync(async (_req: Request, res: Response) => {
  res.json(await getDebtRoofFloorRegistry());
}));

router.get("/debt/roof-floor", wrapAsync(async (req: Request, res: Response) => {
  const code = strParam(req, "code", { required: true });
  if (!code) throw HttpError.missingParam("code");
  const tenor = strParam(req, "tenor", { required: true });
  if (!tenor) throw HttpError.missingParam("tenor");
  res.json(await getDebtRoofFloor(
    code, tenor, strParam(req, "metrics") ?? "lines,estimates"));
}));

// The incremental period counter (see the header docblock).
router.get("/debt/rsi-periods", wrapAsync(async (req: Request, res: Response) => {
  const code = strParam(req, "code", { required: true });
  if (!code) throw HttpError.missingParam("code");
  const tenor = strParam(req, "tenor", { required: true });
  if (!tenor) throw HttpError.missingParam("tenor");
  res.json(await getDebtRsiPeriods(
    code, tenor, strParam(req, "pct"), strParam(req, "windows")));
}));

export default router;
