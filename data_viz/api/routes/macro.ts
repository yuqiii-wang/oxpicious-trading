/**
 * Macro API routes (precious metals — gold/silver daily bars).
 */
import { Router, type Request, type Response } from "express";
import { wrapAsync, dateParam } from "../lib/http.js";
import { getMacroDaily } from "../services/market/macro.service.js";

const router = Router();

router.get("/", wrapAsync(async (req: Request, res: Response) => {
  const query = {
    start_date: dateParam(req, "start_date", { strict: true }),
    end_date: dateParam(req, "end_date", { strict: true }),
  };
  const data = await getMacroDaily(query);
  res.json(data);
}));

export default router;
