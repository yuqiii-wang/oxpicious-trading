/**
 * Barrel re-export for the text service modules — the news-corpus /
 * news-text state readers behind the Text tab (the news/ai FEED services
 * themselves stay in services/market + services/ai: they are shared with
 * the DataViz News / AI pages).
 */
export {
  getNewsProviderAudit,
  getNewsContentAudit,
  getNewsCoverageAudit,
} from "./news-audit.js";
export {
  getNewsTextStatesChart,
  listNewsTextDisagreement,
  listNewsTextStatesEvents,
  listNewsTextStatesRecentLevels,
  listNewsTextStatesScopes,
  listNewsTextStrongNegEvents,
} from "./news-text-states/chart.js";
