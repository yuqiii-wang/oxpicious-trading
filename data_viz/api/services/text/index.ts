/**
 * Barrel re-export for the text service modules — the news-corpus /
 * news-text state readers behind the Text tab (the news/ai FEED services
 * themselves stay in services/market + services/ai: they are shared with
 * the DataViz News / AI pages).
 */
export {
  getNewsTextMappingStats,
  getNewsTextStatesChart,
} from "./news-text-states/chart.js";
export {
  getNewsTopics,
  getNewsTrending,
  getNewsTopicCalendar,
  getNewsTopicKeywords,
} from "./news-topics/panel.js";
export {
  getNewsTopicSeries,
  getNewsTopicLadder,
} from "./news-topics/evidence.js";
export { getNewsTopicImplications } from "./news-topics/implications.js";
export { getNewsTopicUnderlyings } from "./news-topics/underlyings.js";
