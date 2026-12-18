/**
 * Signal Rules Audit routes (/signals-audit*) — the per-family census,
 * the pairwise family overlap, the COMPOUNDING axis census (+ per-pair
 * rows) and the CONTINUOUS valuation / risk per-year audits of the
 * signal rules history, plus the fixed process-id-tag for the run
 * endpoint. Full route docs: see index.ts.
 */

import { Router, type Request, type Response } from "express";
import {
  getSignalAuditMeta,
  getSignalCompoundingAudit,
  getSignalCompoundingPairs,
  getSignalContinuousAudit,
  getSignalOverlap,
  getSignalSideBalance,
  getSignalSideSplits,
  getSignalTypeSummary,
} from "../../services/analysis/index.js";
import {
  runPythonModule,
  submitPythonModule,
} from "../../services/infra/py-runner.service.js";
import { wrapAsync, strParam } from "../../lib/http.js";

const router = Router();

// ---- Signal Rules Audit (analysis signals — drives the Signals page).
//   GET /api/analysis/signals-audit/meta?sec_type=index
//     Returns SignalAuditMetaResponse: the YEAR periods present in the
//     audit at the scope with bounds / signal universe / family + event
//     totals — the page's period selector basis.
//   GET /api/analysis/signals-audit/summary?sec_type=index&period=<year|all>
//     Returns SignalTypeAuditResponse: one row per family — trigger-day
//     counts, buy/sell split, each side's mean confidence, universe share.
//   GET /api/analysis/signals-audit/overlap?sec_type=index&period=<year|all>
//     Returns SignalOverlapAuditResponse: one row per ORDERED family pair
//     (A = base row, B = other column) — overlap_pct / expected_pct /
//     lift / jaccard / same-vs-opposite action splits. "all" sums the
//     stored years (counts additive, ratios re-derived).
//   GET /api/analysis/signals-audit/sides?sec_type=index&period=<year|all>
//     Returns SignalSideSplitResponse: one row per standalone SUB TYPE —
//     its buy / sell event rows in the period beside the current rule
//     cells per side (trading + reject).
//   GET /api/analysis/signals-audit/compounding?sec_type=index
//     Returns SignalCompoundingAuditResponse: the COMPOUNDING axis
//     census (CURRENT-STATE, no period) — one row per family: co-fire
//     twins beside the plain bearer cells, the twins' latest snapshots
//     and the pair-rule aggregates (2026-12-16 widening).
//   GET /api/analysis/signals-audit/compounding-pairs?sec_type=index
//     Returns SignalCompoundingPairsResponse: one row per ORDERED
//     bearer × partner family pair — the "<signal-1> + <signal-2>"
//     pair rules with their with/without populations and lifts (the
//     compounding table's row-expansion feed).
//   GET /api/analysis/signals-audit/continuous?sec_type=index&kind=valuation|risks&period=<year|all>
//     Returns SignalContinuousAuditResponse: the CONTINUOUS valuation
//     / risk rules' per-year audit — one row per rule per target ×
//     horizon (the census side balance + the separation over complete
//     windows). Period-scoped: "all" resolves to the newest run-date
//     year of the picked kind.
//   GET /api/analysis/signals-audit/balance?sec_type=index
//     Returns SignalSideBalanceResponse: the buy/sell side-balance
//     LADDER (whole history, as of the last balance run) — one row per
//     (series anchor, side, bar step) with the band + at-bar measures
//     and the EVEN row.
//   POST /api/analysis/signals-audit/run   body: { balance?: boolean }
//     balance false / absent: spawns `python -m analysis.signal_rules_audit`
//     (incremental: missing + trailing + grace years) via the shared WSL
//     py-runner and WAITS for it to exit. Deduped by a fixed
//     process-id-tag (SIGNAL_RULES_AUDIT_RUN_TAG).
//     balance true: SUBMITS `python -m analysis.signal_rules_audit
//     --balance` (the census pass + the side-balance sweep — minutes, so
//     the request returns the receipt at the accept) under its own tag
//     SIGNAL_SIDE_BALANCE_RUN_TAG; running state polled via
//     GET /api/analysis/run-analysis/status.
router.get("/signals-audit/meta", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getSignalAuditMeta(strParam(req, "sec_type")));
}));

router.get("/signals-audit/summary", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getSignalTypeSummary(strParam(req, "sec_type"), strParam(req, "period")));
}));

router.get("/signals-audit/overlap", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getSignalOverlap(strParam(req, "sec_type"), strParam(req, "period")));
}));

router.get("/signals-audit/sides", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getSignalSideSplits(strParam(req, "sec_type"), strParam(req, "period")));
}));

router.get("/signals-audit/compounding", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getSignalCompoundingAudit(strParam(req, "sec_type")));
}));

router.get("/signals-audit/compounding-pairs", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getSignalCompoundingPairs(strParam(req, "sec_type")));
}));

router.get("/signals-audit/continuous", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getSignalContinuousAudit(
    strParam(req, "sec_type"),
    strParam(req, "kind"),
    strParam(req, "period"),
  ));
}));

router.get("/signals-audit/balance", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getSignalSideBalance(strParam(req, "sec_type")));
}));

/** Fixed process-id-tag for UI-triggered signal-rules-audit runs — one
 *  refresh at a time globally (must match the tag built client-side). */
export const SIGNAL_RULES_AUDIT_RUN_TAG = "analysis-run:signal_rules_audit";

/** The side-balance sweep's own tag (a separate, longer run — the
 *  census refresh never dedupes against it and vice versa). */
export const SIGNAL_SIDE_BALANCE_RUN_TAG = "analysis-run:signal_rules_audit:balance";

router.post("/signals-audit/run", wrapAsync(async (req: Request, res: Response) => {
  const wantBalance = (req.body as { balance?: unknown } | undefined)?.balance === true;
  if (wantBalance) {
    console.log("[analysis/signals-audit/run] python -m analysis.signal_rules_audit --balance");
    const submit = await submitPythonModule(
      "analysis.signal_rules_audit", ["--balance"],
      { processIdTag: SIGNAL_SIDE_BALANCE_RUN_TAG },
    );
    res.json({
      accepted: submit.accepted,
      already_running: submit.already_running,
      process_id_tag: SIGNAL_SIDE_BALANCE_RUN_TAG,
      error: submit.error ?? null,
    });
    return;
  }
  console.log("[analysis/signals-audit/run] python -m analysis.signal_rules_audit");
  const result = await runPythonModule("analysis.signal_rules_audit", [], {
    processIdTag: SIGNAL_RULES_AUDIT_RUN_TAG,
  });
  res.json({
    success: result.success,
    already_running: result.already_running === true,
    process_id_tag: SIGNAL_RULES_AUDIT_RUN_TAG,
    stdout_tail: result.stdout.slice(-2000),
    stderr_tail: result.stderr.slice(-2000),
  });
}));

export default router;
