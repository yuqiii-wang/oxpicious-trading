/**
 * Text API routes — the news-corpus / news-text analysis readers behind
 * the Analysis "Text" tab (moved from routes/analysis 2026-11-29; the
 * old /api/analysis/<topic> paths are NOT kept — the moved clients point
 * at /api/text/<topic> directly).
 *
 *  GET /api/text/news-text-states/chart | /mapping-stats
 *    The daily news-mood panel (text.news_text_daily — one row per
 *    trading day and source class) readers — see news-text-states.ts.
 *    (The scopes / events / disagreement / strong-neg-events /
 *    recent-levels readers were removed 2026-12-12 with the industry /
 *    sector scopes they served; /source-classes followed the same day,
 *    with the chart it served.)
 *
 *  GET /api/text/news-topics/topics | /trending | /calendar | /keywords |
 *      /series | /ladder | /underlyings
 *    The keyword-presence panel per news topic (text.news_topic_* —
 *    built by text.news_topics): what the corpus talked about each
 *    trading day and by how much more than usual, each topic beside its
 *    underlying's live same-day move — see news-topics.ts.
 *
 *  (The News Audit endpoints — /api/text/news-audit/* — were removed
 *  2026-12-05 with the News Audit page; the text.news_audit pipeline and
 *  its tables remain, serving the news feed's blocklist.)
 */

import { Router } from "express";
import newsTextStatesRouter from "./news-text-states.js";
import newsTopicsRouter from "./news-topics.js";

const router = Router();

router.use(newsTextStatesRouter);
router.use(newsTopicsRouter);

export default router;
