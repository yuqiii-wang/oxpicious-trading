/**
 * GET /api/monitor/maintainer/jobs + POST /api/monitor/maintainer/jobs/:name/run
 * — the maintainer area's (port 8775) schedule, DB-backed last-run
 * progress, past-due status, live queue snapshot, and on-demand run face.
 * GET/POST /maintainer/stage-completeness — the run-order data-
 * completeness reading (missing dates / missing codes per stage; the
 * nightly chain's stage gates persist theirs; POST re-reads live).
 */

import { Router, type Request, type Response } from "express";
import { wrapAsync } from "@api/lib/http";
import {
  maintainerJobs,
  maintainerRunJob,
  maintainerStageCompleteness,
  maintainerStageCompletenessCheck,
} from "@api/services/infra/monitor-client.service";

const router = Router();

router.get(
  "/maintainer/jobs",
  wrapAsync(async (_req: Request, res: Response) => {
    const payload = await maintainerJobs();
    res.json({
      success: true,
      generatedAt: new Date().toISOString(),
      jobs: payload.jobs,
      queue: payload.queue,
    });
  }),
);

router.get(
  "/maintainer/stage-completeness",
  wrapAsync(async (_req: Request, res: Response) => {
    const payload = await maintainerStageCompleteness();
    res.json({
      success: true,
      generatedAt: new Date().toISOString(),
      ...payload,
    });
  }),
);

router.post(
  "/maintainer/stage-completeness/check",
  wrapAsync(async (_req: Request, res: Response) => {
    const payload = await maintainerStageCompletenessCheck();
    res.json({
      success: true,
      generatedAt: new Date().toISOString(),
      ...payload,
    });
  }),
);

router.post(
  "/maintainer/jobs/:name/run",
  wrapAsync(async (req: Request, res: Response) => {
    const { name } = req.params;
    const body = (req.body ?? {}) as {
      force?: boolean;
      tiers?: string[];
      gates?: boolean;
    };
    const result = await maintainerRunJob(name, body);
    res.json({
      success: true,
      generatedAt: new Date().toISOString(),
      result,
    });
  }),
);

export default router;
