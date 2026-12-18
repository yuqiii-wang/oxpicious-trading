/**
 * Trending Topics routes (/news-topics/*).
 * Full route docs: see index.ts.
 */

import { Router, type Request, type Response } from "express";
import {
  getNewsTopicCalendar,
  getNewsTopicImplications,
  getNewsTopicKeywords,
  getNewsTopicLadder,
  getNewsTopics,
  getNewsTopicSeries,
  getNewsTopicUnderlyings,
  getNewsTrending,
} from "../../services/text/index.js";
import { wrapAsync } from "../../lib/http.js";

const router = Router();

// ---- Trending Topics (text.news_topics)
//   The keyword-presence panel per news TOPIC (text.news_topic_days /
//   text.news_topic_presence / text.news_topic_keywords, built by
//   text.news_topics): what the news corpus talked about each trading day
//   and by how much more than usual. A TOPIC is one category of the
//   seeded keyword vocabulary (static.keyword_maps — the explicit keyword
//   -> category map): an industry, a kw_market market-state word family or
//   a kw_theme macro theme. Every read joins the topic's underlying move
//   LIVE (never stored).
//
//   A SAME-DAY reader, verified on the built table 2026-12-13 (industry
//   topics vs their industry composite): the presence increment z tracks
//   the underlying's move SIZE — mean absolute move 1.16% below z 1 ->
//   2.43% at z >= 3, a >= 2% move on 34.2% of burst days against 13.8%
//   of the others (r 0.125 with |ret|, +0.04 with the sign) — with NO
//   forward relation (a talk-only burst is followed by a >= 2% move at
//   the 14% base rate). On burst days the sharp up / down words inside
//   the topic's articles read the move's direction (r 0.32). A trending
//   reading, never a forecast — the next-day return is served for display.
//
//   GET /api/text/news-topics/topics
//     Returns NewsTopicsResponse: every topic (kind + industry_id or
//     category_code + label + sector), its vocabulary size, its underlying
//     basis ('composite' / 'mapped_index' / 'mapped_etf' / 'market') and
//     its trailing-year mapping quality (corr(z, |ret|), the mean absolute
//     move on its burst days against its other days), plus the panel's
//     date span.
//   GET /api/text/news-topics/trending?date=YYYY-MM-DD&kinds=0,1,2&min_level=1
//     Returns NewsTrendingResponse: one trading day's (default: the
//     ledger's latest) topics at or above min_level ('news_trend_level'
//     code; default 1 elevated) inside the kinds — each with its panel
//     row, the underlying's same-day and next-day return, and the link
//     figures — beside the day ledger row (the corpus's attention volume
//     and the SSE Composite's return).
//   GET /api/text/news-topics/calendar?kinds=0,1,2&min_level=1[&topic_keys=BANKS,SEMI]
//     Returns NewsTopicCalendarResponse: the trading days that hold topics
//     at or above min_level inside the kinds — and inside topic_keys when
//     given (the nav's L1 pick; a topic key is its industry_id, or its
//     category code as text) — each with its topic count and highest rung.
//     The page's date strip: one dot per returned day.
//   GET /api/text/news-topics/keywords?topic_kind=0&industry_id=SEMI[&date=]
//     Returns NewsTopicKeywordsResponse: the topic's whole keyword
//     vocabulary (static.keyword_maps) with the day's counts where a word
//     fired, and every other topic each keyword also maps to (maps_to).
//     Market-state / theme topics are addressed by topic_kind + category_code.
//   GET /api/text/news-topics/series?topic_kind=&industry_id=|category_code=
//     Returns NewsTopicSeriesResponse: the topic's daily panel row over
//     the whole span, beside the underlying's same-day / next-day return.
//   GET /api/text/news-topics/ladder[?topic_kind=&industry_id=|category_code=][&big_move=0.02]
//     Returns NewsTopicLadderResponse: the evidence ladder — topic-days
//     bucketed by z on the trend cuts, each bucket's days, mean absolute
//     move and share of big moves. One topic; topic_kind alone pools the
//     kind; omitted pools the industry topics.
//   GET /api/text/news-topics/underlyings?industry_id=SEMI[&date=]
//     Returns NewsTopicUnderlyingsResponse: the industry's indices and
//     ETFs (stats.sec_classification — the explicit topic -> security
//     mapping) with the day's close and return, and its stock count.
//   GET /api/text/news-topics/implications?topic_kind=&industry_id=|
//     category_code=[&min_level=2]
//     Returns NewsTopicImplicationsResponse: the topic's trending days
//     aligned into EVENT-ALIGNED price paths — the underlying rebased to
//     100 at each trending day over -60 … +252 trading days (the four
//     mov_ave windows; the 60-day lookback is the read's fixed one — the
//     page's former 20d / 60d pick was removed 2026-12-14), averaged over
//     the events beside the same rebasing anchored at every measured day
//     (the all-days baseline), the most recent episodes' individual paths,
//     each day's close position inside its rolling 20/60/120/252-day
//     ranges (analysis.mov_ave_high_low), the per-horizon forward-return
//     stats (mean / median / hit rate / excess vs baseline) and the
//     underlying's own close trend (`trend` — the code-trend curve the
//     paths read off, the page draws it under the paths). A reading of
//     what trending days were followed by, never a forecast.
router.get("/news-topics/topics", wrapAsync(async (_req: Request, res: Response) => {
  res.json(await getNewsTopics());
}));

router.get("/news-topics/trending", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getNewsTrending(req));
}));

router.get("/news-topics/calendar", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getNewsTopicCalendar(req));
}));

router.get("/news-topics/keywords", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getNewsTopicKeywords(req));
}));

router.get("/news-topics/series", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getNewsTopicSeries(req));
}));

router.get("/news-topics/ladder", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getNewsTopicLadder(req));
}));

router.get("/news-topics/implications", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getNewsTopicImplications(req));
}));

router.get("/news-topics/underlyings", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getNewsTopicUnderlyings(req));
}));

export default router;
