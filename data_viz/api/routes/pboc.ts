/**
 * PBoC monthly statistics API routes — the Macro page CN region's monthly
 * panels (社会融资规模, money & credit, official reserve assets, overseas
 * RMB asset holdings).
 */
import { Router, type Request, type Response } from "express";
import { wrapAsync, dateParam } from "../lib/http.js";
import { getPbocStats } from "../services/market/pboc.service.js";

const router = Router();

/** Monthly PBoC statistics (month-end grain, stats.v_pboc_monthly). */
router.get("/stats", wrapAsync(async (req: Request, res: Response) => {
  const query = {
    start_date: dateParam(req, "start_date", { strict: true }),
    end_date: dateParam(req, "end_date", { strict: true }),
  };
  const data = await getPbocStats(query);
  res.json(data);
}));

export default router;
