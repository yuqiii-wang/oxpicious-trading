/**
 * Macro API routes (precious metals — gold/silver daily bars).
 */
import { Router, type Request, type Response } from "express";
import { wrapAsync, dateParam } from "../lib/http.js";
import { getMacroDaily, listMacroThemes } from "../services/market/macro.service.js";

const router = Router();

router.get("/", wrapAsync(async (req: Request, res: Response) => {
  const query = {
    start_date: dateParam(req, "start_date", { strict: true }),
    end_date: dateParam(req, "end_date", { strict: true }),
  };
  const data = await getMacroDaily(query);
  res.json(data);
}));

/** GET /api/macro/themes — the classification nav's macro-mode tree
 *  (L1 macro scope → L2 asset class → the series items), off
 *  stats.macro_classification. */
router.get("/themes", wrapAsync(async (_req: Request, res: Response) => {
  res.json(await listMacroThemes());
}));

export default router;
