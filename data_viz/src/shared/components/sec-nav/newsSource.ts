/**
 * NEWS_NAV_SOURCE — the ready-made themes source for the nav kit's "text"
 * sec_type when the page's corpus is the NEWS corpus: the news
 * classification's TWO columns off the dataviz news endpoints —
 *   LEFT  GET /api/news/themes           sector → industry (the
 *                                        industry-primary catalog rows + the
 *                                        未分类 bucket)
 *   RIGHT GET /api/news/strategy-themes  strategy → theme (the
 *                                        strategy-primary rows — the
 *                                        宽基/策略/红利-class groups)
 * with chip counts = article counts (the text tree: chips count corpus
 * rows, no exchange row — an article has no listing venue). A page opts in
 * with one line:
 *   const themesSources = { text: NEWS_NAV_SOURCE };
 *
 * A page whose trees must ride its OWN origin filters (the News page's
 * source / author / registry-type chips narrow the counts) keeps a
 * page-local source instead — the endpoints take those as query params.
 */
import { fetchNewsStrategyThemes, fetchNewsThemes } from "@/lib/api-client";
import type { SecNavThemesSource } from "./types";

export const NEWS_NAV_SOURCE: SecNavThemesSource = {
  themes: () => fetchNewsThemes(),
  strategyThemes: () => fetchNewsStrategyThemes(),
};
