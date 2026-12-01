/**
 * Text API routes — the news-corpus / news-text analysis readers behind
 * the Analysis "Text" tab (moved from routes/analysis 2026-11-29; the
 * old /api/analysis/<topic> paths are NOT kept — the moved clients point
 * at /api/text/<topic> directly).
 *
 *  GET /api/text/news-audit/providers?limit=8&source=
 *  GET /api/text/news-audit/content?limit=8&industry_id=
 *  GET /api/text/news-audit/coverage?limit_days=20
 *  POST /api/text/news-audit/run
 *    The 5-day provider/content/daily-coverage audits of the news corpus
 *    (text.news_provider_audit / news_content_audit / news_coverage_audit)
 *    + the run trigger spawning `python -m text.news_audit` — see
 *    news-audit.ts.
 *
 *  GET /api/text/news-text-states/scopes | /chart | /events |
 *      /disagreement | /strong-neg-events | /recent-levels
 *    The daily news-text state panel (text.news_text_daily) readers —
 *    see news-text-states.ts.
 */

import { Router } from "express";
import newsAuditRouter from "./news-audit.js";
import newsTextStatesRouter from "./news-text-states.js";

const router = Router();

router.use(newsAuditRouter);
router.use(newsTextStatesRouter);

export { NEWS_AUDIT_RUN_TAG } from "./news-audit.js";

export default router;
