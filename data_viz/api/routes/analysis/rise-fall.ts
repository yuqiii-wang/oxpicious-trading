/**
 * Rise/Fall Asymmetry routes (/api/analysis/rise-fall*), including the
 * fixed process-id-tag constant for the run endpoint.
 * Full route docs: see index.ts.
 */

import { Router, type Request, type Response } from "express";
import {
  getRiseFallClose,
  getRiseFallCodes,
  getRiseFallDaily,
  getRiseFallLegs,
  getRiseFallReliefs,
} from "../../services/analysis/index.js";
import { runPythonModule } from "../../services/infra/py-runner.service.js";
import { wrapAsync, strParam, HttpError } from "../../lib/http.js";

const router = Router();

// ---- Rise/Fall Asymmetry (the composite analysis card):
//   GET /api/analysis/rise-fall/daily?sec_type=index&code=000001&days=504
//     One security's per-day trailing-window gauges
//     (analysis_composites.rise_fall_daily): speed_ratio / dur_ratio /
//     relief_rate / retracement_frac over the legs confirmed in-window
//     beside the daily-move shape and the gap/jump asymmetry, each with
//     its own-history percentile; the speed_state / relief_state codes
//     decode to labels in the view.
//   GET /api/analysis/rise-fall/legs — the zigzag legs in the window
//     (analysis_composites.rise_fall_legs; confirm_date NULL = the
//     provisional tail leg).
//   GET /api/analysis/rise-fall/reliefs — the >=2% relief moves inside
//     legs (analysis_composites.rise_fall_reliefs; the chart's rebound
//     markers).
//   GET /api/analysis/rise-fall/close — the sec_type's own close series
//     for the legs chart (ETF adjusted close, index/stock raw).
//   GET /api/analysis/rise-fall/codes?sec_type=index&page=1&page_size=20
//     The cross-code snapshot: each code's LATEST gauge row of the
//     sec_type, paginated server-side (20/page default).
//   POST /api/analysis/rise-fall/run   body:
//     { sec_type?: string, codes?: string[] }
//     Spawns `python -m analysis.analysis_composites --rf-only
//     --sec-type <st> [--codes <c1,c2>]` via the shared py-runner and
//     WAITS for it to exit. Deduped by a fixed process-id-tag, so a
//     second click while a refresh is in flight resolves with
//     already_running=true. Running-state is polled via
//     GET /api/analysis/run-analysis/status with RISE_FALL_RUN_TAG.
router.get("/rise-fall/daily", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getRiseFallDaily(
    strParam(req, "sec_type"),
    strParam(req, "code"),
    strParam(req, "days"),
  ));
}));

router.get("/rise-fall/legs", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getRiseFallLegs(
    strParam(req, "sec_type"),
    strParam(req, "code"),
    strParam(req, "days"),
  ));
}));

router.get("/rise-fall/reliefs", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getRiseFallReliefs(
    strParam(req, "sec_type"),
    strParam(req, "code"),
    strParam(req, "days"),
  ));
}));

router.get("/rise-fall/close", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getRiseFallClose(
    strParam(req, "sec_type"),
    strParam(req, "code"),
    strParam(req, "days"),
  ));
}));

router.get("/rise-fall/codes", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getRiseFallCodes(
    strParam(req, "sec_type"),
    strParam(req, "page"),
    strParam(req, "page_size"),
  ));
}));

/** Parse a string[] body field (codes) — accepts arrays or
 *  comma-separated strings, drops empties. */
function parseBodyList(v: unknown): string[] {
  if (Array.isArray(v)) {
    return v.filter((x): x is string => typeof x === "string" && x.trim().length > 0);
  }
  if (typeof v === "string" && v.length > 0) {
    return v.split(",").map((s) => s.trim()).filter((s) => s.length > 0);
  }
  return [];
}

/** Fixed process-id-tag for UI-triggered rise/fall refresh runs — one
 *  refresh at a time globally (the status endpoint + button spinner
 *  poll this tag; must match the tag built client-side). */
export const RISE_FALL_RUN_TAG = "analysis-run:rise_fall";

router.post("/rise-fall/run", wrapAsync(async (req: Request, res: Response) => {
  const codes = parseBodyList(req.body?.codes);
  const secTypeRaw = typeof req.body?.sec_type === "string"
    ? req.body.sec_type.trim().toLowerCase()
    : "index";
  if (!["index", "etf", "stock"].includes(secTypeRaw)) {
    throw new HttpError(400, "INVALID_PARAM", `Invalid sec_type '${secTypeRaw}' — expected index / etf / stock`);
  }
  const args = ["--rf-only", "--sec-type", secTypeRaw];
  if (codes.length > 0) args.push("--codes", ...codes);
  console.log(
    `[analysis/rise-fall/run] python -m analysis.analysis_composites ${args.join(" ")}`,
  );
  const result = await runPythonModule(
    "analysis.analysis_composites",
    args,
    { processIdTag: RISE_FALL_RUN_TAG },
  );
  res.json({
    success: result.success,
    already_running: result.already_running === true,
    process_id_tag: RISE_FALL_RUN_TAG,
    stdout_tail: result.stdout.slice(-2000),
    stderr_tail: result.stderr.slice(-2000),
  });
}));

export default router;
