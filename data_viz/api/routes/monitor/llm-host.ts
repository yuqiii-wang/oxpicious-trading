/**
 * Local-model-host admin — the llm area's model lifecycle surface
 * (server_cluster/llm on 8767) proxied for the Monitor area: the model
 * list with each model's GPU lifecycle state, the one-call save-memory
 * action (offload-all-to-disk: every loaded model's weights out of VRAM
 * and RAM — an operator freeing memory for the GPU-hungry pipelines),
 * and the per-model load / offload-to-disk actions. There is no CPU/RAM
 * route: offload always means to disk.
 * Full route docs: see index.ts.
 */

import { Router, type Request, type Response } from "express";
import { HttpError, wrapAsync } from "../../lib/http.js";
import {
  llmHostListModels,
  llmHostModelLifecycle,
  llmHostOffloadAllToDisk,
} from "../../services/infra/llm-host-client.service.js";

const router = Router();

/** GET /api/monitor/llm-host/models — every configured local model
 *  with its lifecycle state under `local` (`loaded` = weights on the
 *  GPU, `unloaded` = offloaded to disk, no weights in memory, next use
 *  cold-loads). */
router.get("/llm-host/models", wrapAsync(async (_req: Request, res: Response) => {
  const models = await llmHostListModels();
  res.json({ success: true, models });
}));

/** POST /api/monitor/llm-host/models/offload-all-to-disk — the manual
 *  save-memory action: every LOADED model's weights leave VRAM AND RAM
 *  right now (models holding nothing are skipped; a failing model is
 *  skipped so the rest still offload; the next request to each
 *  cold-loads from disk). The answer lists what got offloaded. */
router.post("/llm-host/models/offload-all-to-disk", wrapAsync(async (_req: Request, res: Response) => {
  const result = await llmHostOffloadAllToDisk();
  res.json({
    success: true,
    action: result.action,
    offloaded: result.offloaded,
    message: result.offloaded.length > 0
      ? `offloaded ${result.offloaded.length} model(s) to disk (dropped from GPU memory and RAM)`
      : "nothing to offload — no model currently holding weights",
  });
}));

/** POST /api/monitor/llm-host/models/:id/:action — one model's admin
 *  lifecycle action (load | offload-to-disk). */
router.post("/llm-host/models/:id/:action", wrapAsync(async (req: Request, res: Response) => {
  const id = String(req.params.id ?? "");
  const action = String(req.params.action ?? "");
  if (!/^[A-Za-z0-9._-]+$/.test(id)) {
    throw new HttpError(400, "INVALID_PARAM", `bad model id '${id}'`);
  }
  if (action !== "load" && action !== "offload-to-disk") {
    throw new HttpError(
      400,
      "INVALID_PARAM",
      `action must be load | offload-to-disk, got '${action}'`,
    );
  }
  const result = await llmHostModelLifecycle(id, action);
  res.json({ success: true, result });
}));

export default router;
