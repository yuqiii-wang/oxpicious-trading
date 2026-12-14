/**
 * Options statistical guide routes (/options/*) — the Analysis app's
 * Options page readers over the 2026-12-09 options statistical-guide
 * tables. The tables are built by analysis.options (the py pipeline) into
 * the analysis schema and surface HERE, not under /api/szse-options —
 * analysis-built data belongs to the Analysis app (see the
 * dataviz-vs-analysis skill).
 * Full route docs: see index.ts.
 */

import { Router, type Request, type Response } from "express";
import {
  getOptionsVolIndexStats,
  getOptionsWallGexStats,
  getOptionsStrikeProfile,
} from "../../services/analysis/index.js";
import { wrapAsync, strParam } from "../../lib/http.js";

const router = Router();

router.get("/options/vol-index-stats", wrapAsync(async (req: Request, res: Response) => {
  // underlying optional — omitting it returns every underlying's series.
  const underlying = strParam(req, "underlying");
  res.json(await getOptionsVolIndexStats(
    underlying,
    strParam(req, "start_date"),
    strParam(req, "end_date"),
  ));
}));

router.get("/options/wall-gex-stats", wrapAsync(async (req: Request, res: Response) => {
  // underlying optional — omitting it returns every underlying's series.
  const underlying = strParam(req, "underlying");
  res.json(await getOptionsWallGexStats(
    underlying,
    strParam(req, "start_date"),
    strParam(req, "end_date"),
  ));
}));

router.get("/options/strike-profile", wrapAsync(async (req: Request, res: Response) => {
  // one underlying on one session (the page's selected snapshot date).
  const underlying = strParam(req, "underlying");
  const date = strParam(req, "date");
  if (!underlying || !date) {
    res.status(400).json({ error: "underlying and date are required" });
    return;
  }
  res.json(await getOptionsStrikeProfile(underlying, date));
}));

export default router;
