/**
 * US Macro API routes.
 */
import { Router, type Request, type Response } from "express";
import { wrapAsync, strParam, dateParam } from "../lib/http.js";
import {
  getUsTreasuryDaily,
  getUsIndexDaily,
  getUsShortRateDaily,
} from "../services/market/usmacro.service.js";

const router = Router();

/** US Treasury daily par yield curve (date-grain, v_us_treasury_daily). */
router.get("/", wrapAsync(async (req: Request, res: Response) => {
  const query = {
    start_date: dateParam(req, "start_date", { strict: true }),
    end_date: dateParam(req, "end_date", { strict: true }),
  };
  const data = await getUsTreasuryDaily(query);
  res.json(data);
}));

/** US equity index daily bars ((code, date)-grain, stats.us_index). */
router.get("/index", wrapAsync(async (req: Request, res: Response) => {
  const query = {
    code: strParam(req, "code"),
    start_date: dateParam(req, "start_date", { strict: true }),
    end_date: dateParam(req, "end_date", { strict: true }),
  };
  const data = await getUsIndexDaily(query);
  res.json(data);
}));

/** US overnight rates — SOFR + IORB (date-grain, v_us_short_rate_daily). */
router.get("/rates", wrapAsync(async (req: Request, res: Response) => {
  const query = {
    start_date: dateParam(req, "start_date", { strict: true }),
    end_date: dateParam(req, "end_date", { strict: true }),
  };
  const data = await getUsShortRateDaily(query);
  res.json(data);
}));

export default router;
