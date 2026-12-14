/**
 * GET + POST /api/monitor/workload[+/scan] — the continuous
 * high-workload watch (2026-12-08) via the monitor area's
 * GET /workload + POST /workload/scan.
 * Full route docs: see index.ts.
 */

import { Router, type Request, type Response } from "express";
import { HttpError, wrapAsync } from "../../lib/http.js";
import {
  maintainerRecycle,
  monitorWorkload,
  monitorWorkloadScan,
  type MaintainerRecycleResponse,
} from "../../services/infra/monitor-client.service.js";

const router = Router();

/** GET /api/monitor/workload — the last detector pass's streak table:
 *  every monitored life's continuous-high clock (0 when not high — one
 *  low sample resets it), which signal is high (cpu / gpu / cpu+gpu),
 *  the thresholds, and the per-service recycle cooldown state. */
router.get("/workload", wrapAsync(async (_req: Request, res: Response) => {
  const status = await monitorWorkload();
  res.json({ success: true, generatedAt: new Date().toISOString(), status });
}));

/** POST /api/monitor/workload/scan — one detector pass NOW (firing
 *  included): recompute the streaks from the resource audit and, for
 *  any life past the one-hour continuous mark, file the warning caution
 *  and ask the maintainer's recycle face (kill → two minutes →
 *  restart). */
router.post("/workload/scan",
  wrapAsync(async (_req: Request, res: Response) => {
    const status = await monitorWorkloadScan();
    res.json({ success: true, generatedAt: new Date().toISOString(), status });
  }));

/** POST /api/monitor/workload/recycle/:service — the manual recycle
 *  trigger (the same face the detector drives): the maintainer kills
 *  the service's process, rests it two minutes and brings it back. A
 *  maintainer refusal (a forbidden life, a chain pass in flight,
 *  nothing running) surfaces as a 502 carrying its detail. */
router.post("/workload/recycle/:service",
  wrapAsync(async (req: Request, res: Response) => {
    const { service } = req.params;
    const body = (req.body ?? {}) as {
      reason?: string; pid?: number;
    };
    const recycle: MaintainerRecycleResponse = await maintainerRecycle(
      service,
      {
        reason: body.reason || "manual recycle (UI)",
        source: "ui",
        pid: typeof body.pid === "number" ? body.pid : undefined,
      },
    );
    res.json({
      success: true, generatedAt: new Date().toISOString(), recycle,
    });
  }));

export default router;
