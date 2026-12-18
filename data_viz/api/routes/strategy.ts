/**
 * Strategy API routes.
 *
 *  GET /api/strategy/singleton/backtest?sec_type=index&code=000970
 *    Reads pre-computed backtest results from the DB (strategy_identity +
 *    strategy_results + trade_decision) and pairs them with OHLC/MA series.
 *
 *  GET /api/strategy/singleton/risks?sec_type=index&code=000970
 *    Reads pre-computed risk metrics (concentration, drawdown, per-period
 *    gain/loss) from strategy.strategy_risks + strategy_risk_period.
 *    Computed by `python -m strategy._risks`.
 *
 *  GET /api/strategy/singleton/run-history?sec_type=index&code=000970&strategy_name=macd
 *    Lists the recent strategy_identity runs (newest first) with their
 *    stored params config — feeds the UI's run-history selector.
 *    Optional &seq_id= on /singleton/backtest + /singleton/risks displays
 *    one historical run instead of the latest/active one.
 *
 *  POST /api/strategy/singleton/run?sec_type=index&code=000970
 *    Submits the Python backtest (`strategy.singleton_trading`) to the
 *    server-cluster STRATEGIST (127.0.0.1:8772 via the shared py-runner
 *    service — no local spawn) and returns at the cluster ACCEPT
 *    ({accepted, already_running, pid, process_id_tag}) — the HTTP
 *    request does NOT wait for the job to exit (2026-11-18 async
 *    submit). The frontend polls GET /singleton/process-status for the
 *    running state and GET /singleton/process-result for the outcome +
 *    log tail under the same process-id-tag.
 *
 *  POST/DELETE /api/strategy/portfolio/watch-list
 *    Tick / un-tick one (sec_type, code) on the Portfolio page's watch
 *    list (strategy.watch_list). The READ side rides
 *    /portfolio/performance — every row carries the `watched` flag and
 *    `watched_only=true` serves the Watch List Selected mode.
 */
import { Router, type Request, type Response } from "express";
import { wrapAsync, strParam, HttpError } from "../lib/http.js";
import {
  runSingletonBacktest,
  fetchStrategyRisks,
  runStrategyScript,
  runTrainingScript,
  checkExistingStrategy,
  fetchTrainInfo,
  fetchSignalFamilies,
  fetchRunHistory,
  fetchForecast,
  runForecastScript,
  fetchImportantStockCodes,
  isImportantStock,
  fetchDebtTenorsRegistry,
  fetchPortfolioNav,
  fetchPortfolioPerformance,
  addPortfolioWatchItem,
  removePortfolioWatchItem,
  requireValidWatchCode,
  DEFAULT_STRATEGY_NAME,
  DEFAULT_FAULT_TOLERANCE,
} from "../services/strategy/index.js";
import type { PortfolioSecType } from "../services/strategy/index.js";
import {
  getPythonProcessDetails,
  getPythonProcessResult,
} from "../services/infra/py-runner.service.js";
import type { StrategySecType } from "../../shared/types.js";

const router = Router();

const VALID_SEC_TYPES = new Set(["etf", "index", "stock", "debt"]);

/** 400 — sec_type outside the etf/index/stock/debt vocabulary. */
function requireValidSecType(raw: string): void {
  if (!VALID_SEC_TYPES.has(raw)) {
    throw new HttpError(
      400,
      "INVALID_PARAM",
      `Invalid sec_type: ${raw}. Expected etf/index/stock/debt.`,
    );
  }
}

/** 403 — enforce important-stocks-only for stock strategy runs & training. */
async function requireImportantStockIfStock(
  secType: StrategySecType,
  code: string,
): Promise<void> {
  if (secType !== "stock") return;
  const ok = await isImportantStock(code);
  if (!ok) {
    throw new HttpError(
      403,
      "INVALID_PARAM",
      `Stock ${code} is not an important stock (importance_rank <= 1). Strategy runs and training are enabled for important stocks only.`,
    );
  }
}

function parseParams(req: Request) {
  const code = typeof req.query.code === "string" ? req.query.code.trim() : "";
  const rawSecType = typeof req.query.sec_type === "string"
    ? req.query.sec_type.trim().toLowerCase() : "index";
  // strategy_name query param: the DB strategy_name to filter on. This is
  // EITHER an algo name (macd — binary mode)
  // OR a portfolio name (portfolio:macd*0.5 — mixed mode). Falls back
  // to the legacy `algo` query param for backward compat, then to the default
  // (macd). No validation — any string the frontend resolved is passed
  // through to SQL as the strategy_name filter.
  const rawStrategyName = typeof req.query.strategy_name === "string"
    ? req.query.strategy_name.trim()
    : (typeof req.query.algo === "string" ? req.query.algo.trim().toLowerCase() : "");
  const strategyName = rawStrategyName || DEFAULT_STRATEGY_NAME;
  // seq_id query param (optional): load THIS run instead of the latest/
  // active one — the run-history selector. Absent/invalid → latest.
  const seqIdRaw = typeof req.query.seq_id === "string" ? req.query.seq_id.trim() : "";
  const seqId = seqIdRaw ? Number(seqIdRaw) || null : null;
  return { code, rawSecType, strategyName, seqId };
}

// Curated important stock codes (importance_rank <= 1 in
// stats.sec_importance_ranks) — gates stock chips on Strategy pages.
// GET /api/strategy/important-stocks -> { codes: string[] }
router.get("/important-stocks", wrapAsync(async (_req: Request, res: Response) => {
  const codes = await fetchImportantStockCodes();
  res.json({ codes });
}));

// Standard ChinaBond curve × tenor registry for Strategy Singleton & Forecast.
// GET /api/strategy/debt-tenors -> { tenors_by_curve: Record<string, string[]> }
router.get("/debt-tenors", wrapAsync(async (_req: Request, res: Response) => {
  const tenorsByCurve = await fetchDebtTenorsRegistry();
  res.json({ tenors_by_curve: tenorsByCurve });
}));

// The SIGNAL TAGS menu — the analysis signal families with recorded
// standalone-tier events for the sec_type (data-driven; the strategy
// tier picks up analysis_signals.history_signals events by family).
// GET /api/strategy/singleton/signal-families?sec_type=index
// Returns { sec_type, families: [{name, n_events, n_codes, latest_date}] }.
router.get("/singleton/signal-families", wrapAsync(async (req: Request, res: Response) => {
  const rawSecType = typeof req.query.sec_type === "string"
    ? req.query.sec_type.trim().toLowerCase() : "index";
  requireValidSecType(rawSecType);
  const families = await fetchSignalFamilies(rawSecType as StrategySecType);
  res.json({ sec_type: rawSecType, families });
}));

router.get("/singleton/backtest", wrapAsync(async (req: Request, res: Response) => {
  const { code, rawSecType, strategyName, seqId } = parseParams(req);
  if (!code) throw HttpError.missingParam("code");
  requireValidSecType(rawSecType);
  const result = await runSingletonBacktest(code, rawSecType as StrategySecType, strategyName, seqId);
  res.json(result);
}));

router.get("/singleton/risks", wrapAsync(async (req: Request, res: Response) => {
  const { code, rawSecType, strategyName, seqId } = parseParams(req);
  if (!code) throw HttpError.missingParam("code");
  requireValidSecType(rawSecType);
  const result = await fetchStrategyRisks(code, rawSecType as StrategySecType, strategyName, seqId);
  res.json(result);
}));

// Run history — the recent strategy_identity runs for one
// (sec_type, code, strategy_name), newest first, each with its stored
// params config. Feeds the UI's run-history selector; pair with
// ?seq_id= on /singleton/backtest + /singleton/risks to display a run.
// GET /api/strategy/singleton/run-history?sec_type=index&code=000970&strategy_name=macd
router.get("/singleton/run-history", wrapAsync(async (req: Request, res: Response) => {
  const { code, rawSecType, strategyName } = parseParams(req);
  if (!code) throw HttpError.missingParam("code");
  requireValidSecType(rawSecType);
  const result = await fetchRunHistory(code, rawSecType as StrategySecType, strategyName);
  res.json(result);
}));

// Check if a strategy run already exists for the natural key.
// GET /api/strategy/singleton/check?sec_type=index&code=000970&strategy_name=macd
// Returns { exists: true, seq_id, seq_no, start_date, end_date, status,
//           analysis_latest_date, stale }
// or { exists: false } if no run exists yet. stale = the run's end_date
// ends before the code's analysis horizon (a rerun extends it) — the UI
// force-reruns it without asking; a fresh run still confirms first.
router.get("/singleton/check", wrapAsync(async (req: Request, res: Response) => {
  const { code, rawSecType, strategyName } = parseParams(req);
  if (!code) throw HttpError.missingParam("code");
  requireValidSecType(rawSecType);
  const existing = await checkExistingStrategy(code, rawSecType as StrategySecType, strategyName);
  if (existing) {
    res.json({ exists: true, ...existing });
  } else {
    res.json({ exists: false });
  }
}));

// Submit the strategy run — resolves at the cluster accept (already_
// running dedupe included); the outcome is polled via process-status /
// process-result below.
router.post("/singleton/run", wrapAsync(async (req: Request, res: Response) => {
  const { code, rawSecType } = parseParams(req);
  if (!code) throw HttpError.missingParam("code");
  requireValidSecType(rawSecType);
  await requireImportantStockIfStock(rawSecType as StrategySecType, code);
  // algo query param: serialized selection like "macd,mov_rsi"
  // (understood by Python's _parse_algo_arg). Falls back to the default
  // binary algo (macd) when absent.
  const algo = typeof req.query.algo === "string" && req.query.algo.trim()
    ? req.query.algo.trim() : DEFAULT_STRATEGY_NAME;
  // fault_tolerance query param: 0-20, pinned to the production default
  // 10 (see strategy/_trading/constants.py DEFAULT_FAULT_TOLERANCE —
  // the UI no longer varies it). >0 shifts BUY fills adversely
  // (engine stress), runs the two-pass stress annotation, and appends
  // the _ft{N} suffix to the RUN identity (config keys stay ft-less).
  const ftRaw = typeof req.query.fault_tolerance === "string"
    ? req.query.fault_tolerance.trim() : "";
  const faultTolerance = ftRaw
    ? Math.max(0, Math.min(20, Number(ftRaw) || 0))
    : DEFAULT_FAULT_TOLERANCE;
  // force query param: default true. When false, Python runs the code's
  // live run incrementally (only missing / changed dates are written).
  // Frontend typically passes force=true after user confirms re-run.
  const force = req.query.force !== "false";
  // process_id_tag query param: optional dedupe tag for the py-runner
  // registry (defaults to singleton-run:<sec_type>:<code>:<algo>:<ft>).
  // A POST racing an already-running process with the SAME tag resolves
  // immediately with already_running=true instead of spawning a
  // duplicate.
  const processIdTag = typeof req.query.process_id_tag === "string"
    ? req.query.process_id_tag.trim() : undefined;
  const result = await runStrategyScript(
    code, rawSecType as StrategySecType, algo, faultTolerance, force,
    processIdTag,
  );
  res.json(result);
}));

// Train Model — the kernel trainer (`_kernel.train`), submitted to
// the server-cluster strategist. Trains the convolution kernels (gate incl.
// custom, 5 history lags, amplification, valuation/risk/position today
// kernels) → OOS grade → strict OOS + block-bootstrap CI ship gate (upserts
// trained kernels on PASS, keeps active config on FAIL) → chains the final
// `strategy.singleton_trading --force` run through the code trend with the
// finished active model config params. One job covers train + final run
// under the train tag; the UI Refresh button triggers the separate
// incremental strategy run (`POST /singleton/run?force=false`).
// A SOLO mode selected alone (`algo=oracle` — the Oracle mode's Train
// Model) is routed to its OWN trainer instead (`_oracle.train`, the
// exhaustive search over the oracle's confidence models for the highest
// PNL / return; see runTrainingScript) — never to the kernel trainer.
router.post("/singleton/train", wrapAsync(async (req: Request, res: Response) => {
  const { code, rawSecType } = parseParams(req);
  if (!code) throw HttpError.missingParam("code");
  requireValidSecType(rawSecType);
  await requireImportantStockIfStock(rawSecType as StrategySecType, code);
  // algo query param: a serialized ≥2-family selection ("macd,mov_rsi")
  // — passed through verbatim; Python's trainer parses it (the weight
  // matrix needs at least two families; it rejects a single family and
  // oracle). A selection that is exactly the solo "oracle" is routed to
  // the oracle's own trainer by runTrainingScript.
  const algo = typeof req.query.algo === "string" && req.query.algo.trim()
    ? req.query.algo.trim() : DEFAULT_STRATEGY_NAME;
  // process_id_tag query param: optional dedupe tag for the py-runner
  // registry (defaults to singleton-train:<sec_type>:<code>:<algo>).
  const processIdTag = typeof req.query.process_id_tag === "string"
    ? req.query.process_id_tag.trim() : undefined;
  const result = await runTrainingScript(
    code, rawSecType as StrategySecType, algo,
    processIdTag,
  );
  res.json(result);
}));

// Running-state of UI-triggered cluster jobs, keyed by process-id-tag —
// the cluster registry's ENRICHED entry per tag (running / known / pid /
// started_at / ended_at / exit_code / adopted), not just a boolean. The
// UI polls this on mount and on an adaptive cadence (60s idle, faster
// while a job runs) so a page refresh puts the Run/Train buttons
// straight back into their spinning state and reloads data when the job
// exits; exit_code drives the failure-tail display.
// GET /api/strategy/singleton/process-status?process_id_tag=a,b
//   → { status: { [tag]: { running, known, pid, started_at, ended_at,
//                           exit_code, adopted } } }
router.get("/singleton/process-status", wrapAsync(async (req: Request, res: Response) => {
  const raw = strParam(req, "process_id_tag") ?? "";
  const tags = raw.split(",").map((t) => t.trim()).filter(Boolean);
  res.json({ status: await getPythonProcessDetails(tags) });
}));

// One submitted job's outcome + log tail, keyed by process-id-tag —
// the strategy UI fetches this when the status poll sees a job exit
// with a non-zero exit code, to surface the process's own stderr tail
// (the blocking-POST era returned the same tail in the POST response).
// GET /api/strategy/singleton/process-result?process_id_tag=tag
//   → { result: { known, running, exit_code, stdout, stderr } }
router.get("/singleton/process-result", wrapAsync(async (req: Request, res: Response) => {
  const tag = (strParam(req, "process_id_tag") ?? "").trim();
  if (!tag) throw HttpError.missingParam("process_id_tag");
  res.json({ result: await getPythonProcessResult(tag) });
}));

// Train Model history — default + trained algo_configs rows, training run
// headers, and the evaluated kernels (one row per evaluated kernel) for
// the latest (or ?run_id) run.
// GET /api/strategy/singleton/train-info?sec_type=index&code=000001&strategy_name=macd,mov_rsi[&run_id=1]
router.get("/singleton/train-info", wrapAsync(async (req: Request, res: Response) => {
  const { code, rawSecType, strategyName } = parseParams(req);
  if (!code) throw HttpError.missingParam("code");
  requireValidSecType(rawSecType);
  const runIdRaw = typeof req.query.run_id === "string" ? req.query.run_id.trim() : "";
  const runId = runIdRaw ? Number(runIdRaw) || null : null;
  const result = await fetchTrainInfo(
    code, rawSecType as StrategySecType, strategyName, runId,
  );
  res.json(result);
}));

// ---------------------------------------------------------------------------
//  Forecast next day — the σ-ladder scenario register (Strategy → Forecast)
// ---------------------------------------------------------------------------

// The forecast register read — strategy.forecast_next_day rows with
// labels decoded SQL-side. One code's ladder when &code= is given,
// else every code's LATEST anchor (the page's default view).
// &watched_only=true = the Watch List Selected mode (only the reader's
// strategy.watch_list codes); every row carries the `watched` flag.
// GET /api/strategy/forecast?sec_type=index[&code=000001][&anchor_date=…]
//   [&watched_only=true]
router.get("/forecast", wrapAsync(async (req: Request, res: Response) => {
  const rawSecType = typeof req.query.sec_type === "string"
    ? req.query.sec_type.trim().toLowerCase() : "index";
  requireValidSecType(rawSecType);
  const code = typeof req.query.code === "string" && req.query.code.trim()
    ? req.query.code.trim() : null;
  const anchorDate = typeof req.query.anchor_date === "string"
    && req.query.anchor_date.trim() ? req.query.anchor_date.trim() : null;
  const watchedOnly = req.query.watched_only === "true" ? true : null;
  const result = await fetchForecast(
    rawSecType as StrategySecType, code, anchorDate, watchedOnly,
  );
  res.json(result);
}));

// Run Forecast — submit the forecast pipeline (strategy.forecast_
// next_day) to the cluster strategist. The module is incremental and
// decides under the nightly portfolio's own signal path. Resolves
// at the cluster accept; poll /singleton/process-status under the
// forecast tag for the outcome.
// POST /api/strategy/forecast/run?sec_type=index[&scope=watch][&process_id_tag=…]
// scope=watch passes --codes watch (the user-curated strategy.watch_list
// rows — the page's Selected watch mode); the default is the full pass
// (index: every code; stock: curated important stocks).
router.post("/forecast/run", wrapAsync(async (req: Request, res: Response) => {
  const rawSecType = typeof req.query.sec_type === "string"
    ? req.query.sec_type.trim().toLowerCase() : "index";
  requireValidSecType(rawSecType);
  const scope = req.query.scope === "watch" ? "watch" : "all";
  const processIdTag = typeof req.query.process_id_tag === "string"
    ? req.query.process_id_tag.trim() : undefined;
  const result = await runForecastScript(
    rawSecType as StrategySecType, processIdTag, scope,
  );
  res.json(result);
}));

// ---------------------------------------------------------------------------
// Portfolio tab — the 4-category classification nav + the ordered
// performance list (strategy.portfolio_classification /
// strategy.portfolio_performance, written by strategy.portfolio on every
// singleton run).
// ---------------------------------------------------------------------------

const PORTFOLIO_SEC_TYPES: readonly string[] = ["all", "index", "etf", "stock", "debt"];

function requireValidPortfolioSecType(raw: string): void {
  if (!PORTFOLIO_SEC_TYPES.includes(raw)) {
    throw HttpError.invalidParam(
      "sec_type", `must be one of ${PORTFOLIO_SEC_TYPES.join(", ")}`);
  }
}

// The classification trees of one (mode, sec_type, category) scope —
// equity scopes return the sector/industry (left) + strategy/theme
// (right) trees restricted to the classified members; debt returns the
// ChinaBond curve tree (the page's Tenor chip row expands curve → codes).
// GET /api/strategy/portfolio/nav?sec_type=index&category=2[&exchange=…]
router.get("/portfolio/nav", wrapAsync(async (req: Request, res: Response) => {
  const rawSecType = typeof req.query.sec_type === "string"
    ? req.query.sec_type.trim().toLowerCase() : "index";
  requireValidPortfolioSecType(rawSecType);
  const result = await fetchPortfolioNav(
    rawSecType,
    req.query.category,
    typeof req.query.exchange === "string" ? req.query.exchange : null,
  );
  res.json(result);
}));

// The ordered performance list of one (mode, sec_type, category[,
// strategy_name][, nav picks]) scope — ranked by ½ PnL percentile + ½
// negative risk percentile over the FILTERED peer group; best-composite
// run per code when no strategy_name filter is set.
// GET /api/strategy/portfolio/performance?sec_type=index&category=2
//   [&sector_id=…&industry_slug=…&strategy_sector=…&theme_slug=…&strategy_name=…]
router.get("/portfolio/performance", wrapAsync(async (req: Request, res: Response) => {
  const rawSecType = typeof req.query.sec_type === "string"
    ? req.query.sec_type.trim().toLowerCase() : "index";
  requireValidPortfolioSecType(rawSecType);
  const q = (name: string): string | null =>
    typeof req.query[name] === "string" && (req.query[name] as string).trim()
      ? (req.query[name] as string).trim() : null;
  const category = req.query.category;
  const result = await fetchPortfolioPerformance({
    sec_type: rawSecType as PortfolioSecType,
    category: category === undefined || category === null || category === "" || category === "all"
      ? null : Number(category),
    strategy_name: q("strategy_name"),
    sector_id: q("sector_id"),
    industry_slug: q("industry_slug"),
    strategy_sector: q("strategy_sector"),
    theme_slug: q("theme_slug"),
    // The Watch List Selected mode — only watch-listed codes, ranked as
    // their own peer group.
    watched_only: q("watched_only") === "true" ? true : null,
  });
  res.json(result);
}));

// ---------------------------------------------------------------------------
// Portfolio watch list (strategy.watch_list) — the reader's ticked codes.
// The READ side rides /portfolio/performance (every row carries the
// `watched` flag; `watched_only=true` serves the Watch List Selected mode
// with the watch list as its own peer group) — only the two writes live
// here.
// ---------------------------------------------------------------------------

// POST /api/strategy/portfolio/watch-list  body {sec_type, code}
//   Tick one code onto the list (re-ticking refreshes added_at).
router.post("/portfolio/watch-list", wrapAsync(async (req: Request, res: Response) => {
  const secType = typeof req.body?.sec_type === "string"
    ? req.body.sec_type.trim().toLowerCase() : "";
  const code = typeof req.body?.code === "string" ? req.body.code.trim() : "";
  requireValidWatchCode(secType, code);
  await addPortfolioWatchItem(secType, code);
  res.json({ ok: true, watched: true });
}));

// DELETE /api/strategy/portfolio/watch-list?sec_type=index&code=000001
//   Un-tick one code. `removed: false` = it was not on the list.
router.delete("/portfolio/watch-list", wrapAsync(async (req: Request, res: Response) => {
  const secType = typeof req.query.sec_type === "string"
    ? req.query.sec_type.trim().toLowerCase() : "";
  const code = typeof req.query.code === "string" ? req.query.code.trim() : "";
  requireValidWatchCode(secType, code);
  const removed = await removePortfolioWatchItem(secType, code);
  res.json({ ok: true, watched: false, removed });
}));

export default router;
