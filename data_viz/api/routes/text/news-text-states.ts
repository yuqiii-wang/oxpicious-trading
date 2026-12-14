/**
 * News Text States routes (/news-text-states/*).
 * Full route docs: see index.ts.
 */

import { Router, type Request, type Response } from "express";
import {
  getNewsTextMappingStats,
  getNewsTextStatesChart,
} from "../../services/text/index.js";
import { wrapAsync } from "../../lib/http.js";

const router = Router();

// ---- News Text States (text.news_text_daily)
//   The daily news-mood panel built by text.news_text_daily: per
//   (trading day, source class — all / social media / official / web)
//   the mean LLM sentiment of the digested articles ABOUT the market,
//   its trailing z, the ewm halflife-3 (shock) / halflife-10 (persistent)
//   lines, the day change, and the keyword tone cross-check. A COINCIDENT
//   reader of the index (same-day r 0.61 over all classes / 0.69 social,
//   2023+) with no forward relation — the readers serve no forward-return
//   statistic on purpose (the 2026-12-12 study retired the old page's
//   "validated" contrarian / flow-flag / industry-event readings: none
//   reproduced, and the industry / sector scopes carried no cross-section).
//
//   GET /api/text/news-text-states/chart?source_class=1
//     Returns NewsTextStatesChartResponse: daily (date, close, ret,
//     n_scored, sent_level, sent_z, sent_ema3, sent_ema10, sent_delta,
//     kw_tone_z, roll_n, roll_corr) rows for one 'news_source_class' code
//     (0 all / 1 social / 2 official / 3 web; default 0) — close and ret
//     read live from stats (the SSE Composite), roll_corr the trailing
//     120-trading-day same-day correlation of the level with the return.
//     Panel fields NULL on days the class has no reading.
//   (GET /api/text/news-text-states/source-classes was removed 2026-12-12
//     with the source-classes chart it served — user-directed.)
//   GET /api/text/news-text-states/mapping-stats?source_class=1&reliable_min=8
//     Returns NewsTextMappingStatsResponse: the level's correlation with
//     the same-day and the next day's return, on every day with a reading
//     and on the days with >= reliable_min scored articles.
router.get("/news-text-states/chart", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getNewsTextStatesChart(
    typeof req.query.source_class === "string"
      ? req.query.source_class
      : undefined,
  ));
}));

router.get("/news-text-states/mapping-stats", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getNewsTextMappingStats(
    typeof req.query.source_class === "string"
      ? req.query.source_class
      : undefined,
    typeof req.query.reliable_min === "string"
      ? req.query.reliable_min
      : undefined,
  ));
}));

export default router;
