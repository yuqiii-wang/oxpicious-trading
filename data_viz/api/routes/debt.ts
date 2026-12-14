/**
 * Debt API routes.
 */
import { Router, type Request, type Response } from "express";
import { wrapAsync, strParam, dateParam } from "../lib/http.js";
import {
  getDebtDaily,
  getDebtCreditDaily,
  getDebtCdsDaily,
  getPbocOmaAnnouncements,
} from "../services/market/debt.service.js";

const router = Router();

router.get("/", wrapAsync(async (req: Request, res: Response) => {
  const query = {
    start_date: dateParam(req, "start_date", { strict: true }),
    end_date: dateParam(req, "end_date", { strict: true }),
  };
  const data = await getDebtDaily(query);
  res.json(data);
}));

/** ChinaBond credit curves (LONG grain) — one family x one tenor. */
router.get("/credit", wrapAsync(async (req: Request, res: Response) => {
  const query = {
    curve_family: strParam(req, "curve_family") ?? "mtn",
    tenor: strParam(req, "tenor"),
    start_date: dateParam(req, "start_date", { strict: true }),
    end_date: dateParam(req, "end_date", { strict: true }),
  };
  const data = await getDebtCreditDaily(query);
  res.json(data);
}));

/** ChinaMoney CDS indexes (LONG grain) — one index's full term structure. */
router.get("/cds", wrapAsync(async (req: Request, res: Response) => {
  const query = {
    index: strParam(req, "index") ?? "high_grade",
    start_date: dateParam(req, "start_date", { strict: true }),
    end_date: dateParam(req, "end_date", { strict: true }),
  };
  const data = await getDebtCdsDaily(query);
  res.json(data);
}));

/** PBoC Open Market Announcements (公开市场业务公告) — policy notices timeline. */
router.get("/oma", wrapAsync(async (_req: Request, res: Response) => {
  const data = await getPbocOmaAnnouncements();
  res.json(data);
}));

export default router;
