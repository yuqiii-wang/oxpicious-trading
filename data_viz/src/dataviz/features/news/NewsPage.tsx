/**
 * News page — browse the text-schema news corpus (loaded by builds.text).
 *
 * Layout (built on the shared analysis nav kit):
 *   • SecNavShell — header (title + Refresh) + loading/error + page content.
 *     The sec_type toggle and code search are OFF: news is not a security
 *     type (the old header keyword bar moved into the question bar's 本地).
 *   • navSlot — the shared SecClassificationNav in its TEXT corpus tree
 *     (2026-11-30; was the news mode) carrying the nav's Scope row PLUS
 *     the THREE filter blocks: the Scope row picks the FILTER FAMILY —
 *     All / Industry / News (2026-11-30, user-directed "do not fold
 *     sector nor strategy, but add scope to do filter"; 2026-12-05 the
 *     Strategy option dropped — user-directed "scope has strategy, it
 *     should not be there, remove it, there is only industry for index
 *     aggregated"; the trees are never folded). All composes every
 *     family's pick (the legacy tree ∧ origin behavior); a specific
 *     family makes ONLY that family's pick filter and clears the other
 *     families' picks. The blocks themselves stay rendered on every
 *     value: the Sector/Strategy tree over ARTICLE
 *     counts (LEFT sector → industry, RIGHT strategy → theme, mutually
 *     exclusive; each L1 row leads with an "All (N)" tag — the unscoped
 *     pick that clears both columns, so the feed returns to 全部行业),
 *     and the news classification as the third panel
 *     (NewsClassificationPanel — the origin cascade L1 cell
 *     (provider_type × news_type) → L2 provider → L3 author, migrated
 *     into the nav 2026-11-30; the page keeps the data fetches +
 *     pick-coupling effects). Directly beneath the nav the
 *     QuestionSearchBar with TWO buttons sharing one
 *     input: 本地 naive-tokenizes the question into taxonomy keywords and
 *     drives the SAME keyword-search API as the old bar (search_mode=any,
 *     composed with the scope/source/author filters); 在线 runs the live
 *     zhihu question search (source + author travel with the request;
 *     non-enabled source chips disable while the bar has input). Below it
 *     the shared DateEventStrip (the PBoC OMA date-event component): one
 *     dot per date that has news, co-filtered by scope + keyword + source.
 *     When the scope is a SINGLE industry, an industry curve card sits
 *     directly ABOVE the strip (IndustryCurveChart): the picked industry's
 *     composite curve — ONE line (its member indices' mean close, the
 *     stats.industry_basic_stats composite), not one line per member
 *     index — so the news dots read against the industry's price context.
 *   • NewsFeedPage (shared) — social-media-style post feed matching
 *     (classification scope ∧ keyword ∧ source ∧ picked date); click a post
 *     to expand its full content and its threaded comments. Swapped for
 *     NewsSearchResults while an online search result is displayed.
 *
 * Co-filtering contract: the SAME scope params drive the date strip and the
 * item list, so picking an industry re-draws the dots (only dates with news
 * for that scope show one) and picking a date narrows the list; the keyword
 * and source apply to both (and to the nav tree counts themselves).
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Box, Chip, Stack, Typography } from "@mui/material";
import { SecNavShell, useSecNav } from "@/shared/components/sec-nav";
import SecClassificationNav from "@/shared/components/sec-classification/SecClassificationNav";
import {
  SEC_TYPE_SHAPE,
  type NavScopeGroup,
} from "@/shared/components/sec-classification/navScope";
import NewsClassificationPanel from "@/shared/components/sec-classification/NewsClassificationPanel";
import {
  CELL_KEY,
  newsCellLabel,
  type NewsOriginChip,
  type OriginCell,
} from "@/shared/components/sec-classification/newsOrigin";
import DateEventStrip, { type DateEvent } from "@/shared/components/date-events/DateEventStrip";
import { fmtDate } from "@/shared/datetime";
import {
  NEWS_UNCLASSIFIED_ID,
  fetchNewsAuthors,
  fetchNewsCalendar,
  fetchNewsItems,
  fetchNewsProviders,
  fetchNewsStrategyThemes,
  fetchNewsThemes,
  fetchNewsSearchTokens,
  fetchNewsTokenize,
  invalidateCacheForPrefix,
  runNewsSearch,
  type NewsVerdictParams,
} from "@/lib/api-client";
import {
  NEWS_VERDICT_KEYS,
  type NewsCalendarResponse,
  type NewsDayCount,
  type NewsItemsResponse,
  type NewsSearchResponse,
  type NewsVerdictKey,
} from "@shared/types";
import NewsFeedPage, { PAGE_SIZE } from "@/shared/components/news/NewsFeedPage";
import { IndustryCurveChart } from "@/shared/charts/industry-curve";
import QuestionSearchBar, { QUESTION_SEARCH_ENABLED_SOURCES } from "./QuestionSearchBar";
import NewsSearchResults from "./NewsSearchResults";

/** The nav's Scope row values — WHICH FILTER FAMILY scopes the feed
 *  (2026-11-30, user-directed "do not fold sector nor strategy, but add
 *  scope to do filter"): "all" composes every family's pick (tree picks ∧
 *  origin pick — the legacy behavior); a specific family makes ONLY that
 *  family's pick filter, and switching clears the other families' picks
 *  (the chips always show what is applied). The trees + the origin cascade
 *  stay rendered on every value — the row drives the FILTER, not the
 *  layout. "strategy" was removed 2026-12-05 (user-directed "scope has
 *  strategy, it should not be there, remove it, there is only industry
 *  for index aggregated") — the RIGHT tree's picks still filter under
 *  "all", but there is no strategy-only family scope anymore. */
type NewsFilterFamily = "all" | "industry" | "news";

/** Pipeline providers produced by downloads.macro.* (mirrors
 *  builds/text/loaders.py) — the FALLBACK chip list for when the
 *  /api/news/providers fetch fails. The DB-driven list is the source of
 *  truth (every DISTINCT text.news.source, prestige-ordered); this also
 *  keeps the ONLINE-search enablement check decoupled from the fetch. */
const NEWS_SOURCES = ["gov", "ndrc", "pboc_lpr", "pboc_omo", "pboc_oma", "zhihu"] as const;

/** Default scope per product spec: zhihu answers for the 上证 broad theme.
 *  Applied once when the strategy tree first loads (user can change it). */
const DEFAULT_SOURCE = "zhihu";
const DEFAULT_STRATEGY_ID = "BROAD";
const DEFAULT_THEME_SLUG = "broad_sse";

/** The Filter row's jev-verdict toggles — ONE chip per registered verdict
 *  (NEWS_VERDICT_KEYS → text.news_digestions.is_<key>): Stimulus News =
 *  concrete content that could stimulate a market (vs ceremonial /
 *  event-free reporting), Market Relevant = about the market incl.
 *  investor discussions, Industry Relevant = a specific sector / 板块 or
 *  its companies is the subject, Funding Inflow = explicit new capital
 *  about to flow (state-backed funds investing an industry, central
 *  increases, market-entry arrangements — a keyword-gated read).
 *  Independent toggles that AND together when several are ON (Industry +
 *  Stimulus = sector-specific catalysts); each co-filters the date strip
 *  AND the list (the "On Big Fluctuations" contract). A verdict added to
 *  NEWS_VERDICT_KEYS needs its label here. */
const VERDICT_CHIP_LABELS: { readonly [K in NewsVerdictKey]: string } = {
  stimulus: "Stimulus News",
  market: "Market Relevant",
  industry: "Industry Relevant",
  funding: "Funding Inflow",
};
type NewsVerdictToggles = Partial<Record<NewsVerdictKey, boolean>>;

/** The toggles as the API's `is_<key>` params (OFF → null = unfiltered). */
function verdictQuery(on: NewsVerdictToggles): NewsVerdictParams {
  const params = {} as NewsVerdictParams;
  for (const key of NEWS_VERDICT_KEYS) {
    params[`is_${key}`] = on[key] || null;
  }
  return params;
}

export default function NewsPage() {
  // Source / author filters — narrow the nav counts, the date strip AND the
  // list. Both chip rows render in the classification nav's third panel
  // (the news classification, NewsClassificationPanel).
  const [source, setSource] = useState<string | null>(DEFAULT_SOURCE);
  const [author, setAuthor] = useState<string | null>(null);
  // Big-market-move only (text.news.is_big_fluctuation): keep only articles
  // whose mapped industry had a big move on the article's date. Same
  // co-filtering contract as source/author (strip + list, not the nav
  // counts). Toggle chip renders in its own Filter row below the nav.
  const [bigMvOnly, setBigMvOnly] = useState(false);
  // Important-news only (text.news_digestions.importance_rank >= 1): keep
  // only the articles the policy-importance read ranked ministry or
  // central — the top-tier official meetings (中央经济工作会议-class) and
  // the ministries' policy moves. Same co-filtering contract as
  // bigMvOnly; its chip renders beside it in the Filter row.
  const [importantOnly, setImportantOnly] = useState(false);
  // Jev-verdict toggles (text.news_digestions.is_<key> — one chip per
  // registered verdict, see VERDICT_CHIP_LABELS): keep only the articles
  // the ON verdicts flagged. Same co-filtering contract as bigMvOnly
  // (strip + list, not the nav counts); render after "On Big Fluctuations"
  // in the Filter row. verdictsKey = the ON set's identity for the
  // dependency lists.
  const [verdicts, setVerdicts] = useState<NewsVerdictToggles>({});
  const verdictsKey = NEWS_VERDICT_KEYS.filter((key) => verdicts[key]).join(",");
  // Origin menu — the merged cell cascade (the nav's third panel; the UI
  // lives in NewsClassificationPanel, the page owns the state): L1 =
  // (provider_type × news_type) cell chips (a cell click filters the corpus
  // to the family AND expands its providers, dropping a picked source
  // outside the cell), L2 = the cell's provider chips (a provider click
  // loads only that provider and re-anchors the cell), L3 = the Author row
  // under the picked provider (registry-type narrowed + server-side author
  // search). The cell level is the cascade's own axis — it is NOT sent to
  // the providers fetch (which must return every provider to group); the
  // other fetches receive both codes through scopeParams.
  const [activeCell, setActiveCell] = useState<OriginCell | null>(null);

  // The nav's Scope row — the active FILTER FAMILY (see NewsFilterFamily).
  // "all" composes every family's pick; a specific family makes ONLY that
  // family's pick filter (the switch clears the other families' picks, so
  // a cross-family pick made while focused stays dormant until All).
  const [family, setFamily] = useState<NewsFilterFamily>("all");

  // ---- Question bar (beneath the classification nav): two search paths ----
  // • ONLINE — live zhihu content search; the page's source + author are sent
  //   with the request. Source chips outside QUESTION_SEARCH_ENABLED_SOURCES
  //   render disabled only while the Online button is hovered or an online
  //   search is running / its results are shown — TYPING does not touch them
  //   (an unsupported source resolves to the first enabled one at submit).
  // • LOCAL — taxonomy keyword search with a full-text fallback: the
  //   question is naive-tokenized into taxonomy keywords (WSL python) and
  //   the token list drives the same search param as the old header bar
  //   (search_mode=any: OR across tokens); when NO keyword matched (or the
  //   tokenizer is down) the raw question drives the search instead — the
  //   items API now also hits the GIN-indexed search_tsv full-text vector,
  //   so free Chinese text finds articles by content. Composed with the
  //   active scope/source/author filters on every fetch below.
  const [questionInput, setQuestionInput] = useState("");
  const [searchRunning, setSearchRunning] = useState(false);
  const [searchResult, setSearchResult] = useState<NewsSearchResponse | null>(null);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [onlineHover, setOnlineHover] = useState(false);
  // Online-search active: a run is in flight or its results are displayed.
  const onlineActive = searchRunning || searchResult !== null;

  // Local-search state: searchTerm/searchMode feed scopeParams (calendar +
  // authors + items); localTokens only labels the bar's active chip.
  const [searchTerm, setSearchTerm] = useState<string | null>(null);
  const [searchMode, setSearchMode] = useState<"any" | "all">("any");
  const [localRunning, setLocalRunning] = useState(false);
  const [localEmpty, setLocalEmpty] = useState(false);

  const runOnlineSearch = useCallback(async () => {
    const question = questionInput.trim();
    if (!question || searchRunning) return;
    setSearchRunning(true);
    setSearchError(null);
    // "All" (null) resolves to the first enabled source for the request.
    const searchSource =
      source && QUESTION_SEARCH_ENABLED_SOURCES.includes(source)
        ? source
        : QUESTION_SEARCH_ENABLED_SOURCES[0];
    const resp = await runNewsSearch({ question, source: searchSource, author });
    setSearchRunning(false);
    setSearchResult(resp);
    if (!resp.success && !resp.already_running) {
      setSearchError(resp.stderr_tail ?? "未知错误");
    }
  }, [questionInput, searchRunning, source, author]);

  const runLocalSearch = useCallback(async () => {
    const question = questionInput.trim();
    if (!question || localRunning) return;
    setLocalRunning(true);
    setLocalEmpty(false);
    const { tokens, error } = await fetchNewsTokenize(question);
    if (!error && tokens.length > 0) {
      setLocalRunning(false);
      setSearchMode("any");
      setSearchTerm(tokens.join(" "));
      return;
    }
    // No taxonomy keyword matched (or the tokenizer is down): search the
    // question's segmented WORDS instead — the items API's GIN search_tsv
    // full-text search covers free text where the taxonomy could not. The
    // words ride as separate OR-ed terms (a raw sentence as one term would
    // AND all its words and match nothing); a segmentation failure degrades
    // to the raw question (substring search only).
    const segmented = await fetchNewsSearchTokens(question);
    setLocalRunning(false);
    if (!error) setLocalEmpty(true);
    setSearchMode("any");
    setSearchTerm(
      segmented.tokens.length > 0 ? segmented.tokens.join(" ") : question,
    );
  }, [questionInput, localRunning]);

  const clearLocalSearch = useCallback(() => {
    setSearchTerm(null);
    setSearchMode("any"); // moot while searchTerm is null
    setLocalEmpty(false);
  }, []);

  const clearQuestionSearch = useCallback(() => {
    setQuestionInput("");
    setSearchResult(null);
    setSearchError(null);
    setSearchTerm(null);
    setLocalEmpty(false);
  }, []);

  // Nav trees: both columns, counts scoped to the active source + author +
  // registry-type filters — the TEXT corpus scope (2026-11-30 rename; the
  // tree was previously served under the borrowed "index" key).
  // themesSources is rebuilt per render so a filter change is picked up by
  // the reload that nav.refresh() below triggers.
  const themesSources = useMemo(
    () => ({
      text: {
        themes: () => fetchNewsThemes(source, author, activeCell?.ptype ?? null, activeCell?.ntype ?? null),
        strategyThemes: () => fetchNewsStrategyThemes(source, author, activeCell?.ptype ?? null, activeCell?.ntype ?? null),
      },
    }),
    [source, author, activeCell],
  );

  const nav = useSecNav({
    themesSources,
    defaultSecType: "text",
    dataLabel: "news",
    onInvalidateCache: () => invalidateCacheForPrefix("/api/news/"),
  });

  // Source / author / origin-type changes → reload the trees (and, via
  // refreshKey, strip + list). Skipped on mount — the hook's initial load
  // already covers the default.
  const mountedRef = useRef(false);
  useEffect(() => {
    if (!mountedRef.current) {
      mountedRef.current = true;
      return;
    }
    nav.refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [source, author, activeCell]);

  // Default scope (zhihu / 宽基 / 上证): applied ONCE when the strategy tree
  // first loads, so the page opens on the same view the product defaults to.
  // Only fills an untouched selection — changing filters afterwards is free.
  // Held back while a non-All filter family holds (the auto-default is an
  // "all families" view; an explicit family switch consumes it below).
  const defaultAppliedRef = useRef(false);
  useEffect(() => {
    if (defaultAppliedRef.current) return;
    if (family !== "all") return;
    if (nav.strategies.length === 0) return;
    if (nav.strategyId || nav.themeSlug) {
      defaultAppliedRef.current = true; // user (or a restore) picked already
      return;
    }
    const strategy = nav.strategies.find((s) => s.sector_id === DEFAULT_STRATEGY_ID);
    const theme = strategy?.industries.find((i) => i.industry_slug === DEFAULT_THEME_SLUG);
    if (!strategy || !theme) {
      defaultAppliedRef.current = true; // tree shape changed — don't retry
      return;
    }
    defaultAppliedRef.current = true;
    nav.handleStrategyChange(DEFAULT_STRATEGY_ID);
    nav.handleThemeChange(DEFAULT_THEME_SLUG);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nav.strategies, family]);

  // Filter-family switch: ONLY the active family's pick filters — clear the
  // other families' picks so the chips always show what is applied (family
  // "all" keeps every pick; a switch also consumes the auto-applied default
  // scope — an explicit family interaction, like any other pick).
  useEffect(() => {
    if (family === "all") return;
    defaultAppliedRef.current = true;
    // The trees: "industry" keeps the LEFT picks and clears the RIGHT;
    // "news" clears both columns.
    if (family === "industry") {
      nav.handleStrategyChange(null); // clears the theme too
    }
    if (family === "news") {
      nav.handleSectorChange(null);
      nav.handleIndustryChange(null);
      nav.handleStrategyChange(null); // clears the theme too
    }
    // The origin cascade (cell/provider/author) filters only under
    // "news" (and "all") — cleared when a tree family holds.
    if (family === "industry") {
      setActiveCell(null);
      setSource(null);
      setAuthor(null);
      setAuthorSearch(null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [family]);

  // Selected date + pagination for the corpus list (local search state lives
  // with the question-bar block above).
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  const [page, setPage] = useState(1);

  // Classification scope across BOTH columns: L2 chip → its canonical
  // industry_id; L1-only → the whole sector (the API expands sector_id → its
  // industry_ids via the catalog); none → unscoped (the initial state, and
  // the state the news-mode nav's All tag returns to).
  const slugToIndustryId = useMemo(() => {
    const m = new Map<string, string>();
    for (const tree of [nav.sectors, nav.strategies]) {
      for (const s of tree) {
        for (const ind of s.industries) m.set(ind.industry_slug, ind.industry_id);
      }
    }
    return m;
  }, [nav.sectors, nav.strategies]);
  const scope = useMemo(() => {
    // Family "news": the origin cascade (cell/provider/author, riding in
    // scopeParams below) IS the filter — the trees contribute nothing.
    if (family === "news") return {};
    // Family "industry": only the LEFT tree pick applies; "all": both trees
    // compose (the legacy behavior — the last pick wins through the nav's
    // mutual exclusivity).
    // (The family switch usually cleared the excluded picks already — this
    // guard keeps the composition correct if any pick survived.)
    const industrySlug = nav.industrySlug;
    const themeSlug = family === "industry" ? null : nav.themeSlug;
    const sectorId = nav.sectorId;
    const strategyId = family === "industry" ? null : nav.strategyId;
    if (industrySlug || themeSlug) {
      const industryId =
        slugToIndustryId.get(industrySlug ?? "") ??
        slugToIndustryId.get(themeSlug ?? "") ??
        null;
      if (industryId) return { industry_id: industryId };
    }
    if (sectorId) return { sector_id: sectorId };
    if (strategyId) return { sector_id: strategyId };
    return {};
  }, [family, nav.industrySlug, nav.themeSlug, nav.sectorId, nav.strategyId, slugToIndustryId]);
  const scopeKey = JSON.stringify(scope);
  /** The picked industry's id when the scope is a SINGLE industry (L2 chip
   *  or strategy theme) — null for sector-only / unscoped picks, and for the
   *  tree's Unclassified bucket (not a real industry: no composite curve).
   *  Drives the industry trend chart above the date strip. */
  const industryScopeId =
    "industry_id" in scope && scope.industry_id !== NEWS_UNCLASSIFIED_ID
      ? scope.industry_id
      : null;
  const scopeParams = useMemo(
    () => ({
      ...scope,
      search: searchTerm,
      search_mode: searchTerm ? searchMode : null,
      source,
      author,
      is_big_fluctuation: bigMvOnly || null,
      important: importantOnly || null,
      ...verdictQuery(verdicts),
      // The active cell's two registry codes filter the corpus (validated
      // against label_dim by the route); null = unfiltered.
      provider_type: activeCell?.ptype ?? null,
      news_type: activeCell?.ntype ?? null,
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- scopeKey is the canonical scope identity
    [scopeKey, searchTerm, searchMode, source, author, bigMvOnly, importantOnly, verdictsKey, activeCell],
  );

  // Scope/search/origin-filter changes reset the day pick + pagination +
  // author pick + the chip expanders (the provider/author lists themselves
  // are scoped by everything except their own pick).
  useEffect(() => {
    setSelectedDate(null);
    setPage(1);
    setAuthor(null);
    setAuthorsExpanded(false);
    setAuthorSearch(null);
    setProvidersExpanded(false);
  }, [scopeKey, searchTerm, source, bigMvOnly, importantOnly, verdictsKey, activeCell]);

  // ---- Origin-menu pick handlers ------------------------------------------
  // The page's AUTO-applied default scope (BROAD / broad_sse) hides every
  // gov-family row (none carry the theme tag) — drop it the moment an
  // origin filter becomes active and the user has not picked a scope of
  // their own yet. Picking/clearing back to the zhihu default is a no-op
  // and keeps the default scope.
  const resetDefaultScopeIfUntouched = useCallback(() => {
    if (nav.strategyId === DEFAULT_STRATEGY_ID && nav.themeSlug === DEFAULT_THEME_SLUG) {
      nav.handleStrategyChange(null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nav.strategyId, nav.themeSlug]);

  const pickCell = useCallback((cell: OriginCell) => {
    setActiveCell((cur) => (cur !== null && CELL_KEY(cur) === CELL_KEY(cell) ? null : cell));
    resetDefaultScopeIfUntouched();
  }, [resetDefaultScopeIfUntouched]);

  const pickProvider = useCallback((name: string | null) => {
    setSource(name);
    if (name && name !== DEFAULT_SOURCE) resetDefaultScopeIfUntouched();
  }, [resetDefaultScopeIfUntouched]);

  const clearOriginFilters = useCallback(() => {
    setSource(null);
    setAuthor(null);
    setActiveCell(null);
    setAuthorSearch(null);
  }, []);

  // Provider chips — DB-driven: every DISTINCT text.news.source with its
  // count, ordered by the curated static.news_prestige rank then count
  // (the pipeline six are just the curated head; the LLM-query reference
  // downloads' media names rank after). Scoped by everything EXCEPT the
  // source itself; a fetch failure falls back to the pipeline list.
  const [providers, setProviders] = useState<NewsOriginChip[]>([]);
  const [providersExpanded, setProvidersExpanded] = useState(false);
  // The provider chips fetch (up to ~9s on a cold cache) surfaces as the
  // classification panel's chip-row spinner — never a silent refetch.
  const [providersLoading, setProvidersLoading] = useState(false);
  useEffect(() => {
    let cancelled = false;
    setProvidersLoading(true);
    fetchNewsProviders({
      ...scope,
      search: searchTerm,
      search_mode: searchTerm ? searchMode : null,
      author,
      // Deliberately NO registry-type filter: this fetch must return every
      // provider for the menu's L1 grouping (the cell level is the menu's
      // own axis, not a fetch scope).
    })
      .then((p) => {
        if (!cancelled) {
          setProviders(p.map((d) => ({
            name: d.provider,
            count: d.count,
            prestige: d.prestige,
            ptype: d.provider_type_label ?? "web",
            ntype: d.news_type_label ?? "news_article",
          })));
        }
      })
      .catch(() => {
        if (!cancelled) setProviders([]);
      })
      .finally(() => {
        if (!cancelled) setProvidersLoading(false);
      });
    return () => { cancelled = true; };
  }, [scopeKey, searchTerm, searchMode, author]); // eslint-disable-line react-hooks/exhaustive-deps

  // A cell pick drops a picked source OUTSIDE the new cell (its family AND
  // the source would intersect to an empty corpus); a provider inside the
  // cell re-anchors the cell from the provider's own registry codes.
  useEffect(() => {
    if (!activeCell || !source) return;
    const inCell = providers.some(
      (p) => p.name === source && p.ptype === activeCell.ptype && p.ntype === activeCell.ntype,
    );
    if (!inCell && providers.length > 0) setSource(null);
  }, [activeCell, source, providers]);

  // Top authors for the filter chips (scoped by everything except author,
  // plus the active cell's registry codes + the author-search box),
  // prestige-ordered the same way as the providers.
  const [authors, setAuthors] = useState<NewsOriginChip[]>([]);
  const [authorsExpanded, setAuthorsExpanded] = useState(false);
  const [authorSearch, setAuthorSearch] = useState<string | null>(null);
  const [authorsLoading, setAuthorsLoading] = useState(false);
  useEffect(() => {
    let cancelled = false;
    setAuthorsLoading(true);
    fetchNewsAuthors({
      ...scope,
      search: searchTerm,
      search_mode: searchTerm ? searchMode : null,
      source,
      provider_type: activeCell?.ptype ?? null,
      news_type: activeCell?.ntype ?? null,
      author_search: authorSearch,
    })
      .then((a) => {
        if (!cancelled) {
          setAuthors(a.map((d) => ({ name: d.author, count: d.count, prestige: d.prestige })));
        }
      })
      .catch(() => {
        if (!cancelled) setAuthors([]);
      })
      .finally(() => {
        if (!cancelled) setAuthorsLoading(false);
      });
    return () => { cancelled = true; };
  }, [scopeKey, searchTerm, searchMode, source, activeCell, authorSearch]); // eslint-disable-line react-hooks/exhaustive-deps

  const [calendar, setCalendar] = useState<NewsCalendarResponse | null>(null);
  const [calendarLoading, setCalendarLoading] = useState(false);
  const [calendarError, setCalendarError] = useState<string | null>(null);
  useEffect(() => {
    let cancelled = false;
    setCalendarLoading(true);
    setCalendarError(null);
    fetchNewsCalendar(scopeParams)
      .then((d) => {
        if (cancelled) return;
        setCalendar(d);
        setCalendarLoading(false);
      })
      .catch((e: Error) => {
        if (cancelled) return;
        setCalendarError(e.message);
        setCalendarLoading(false);
      });
    return () => { cancelled = true; };
  }, [scopeParams, nav.refreshKey]);

  const [itemsData, setItemsData] = useState<NewsItemsResponse | null>(null);
  const [itemsLoading, setItemsLoading] = useState(false);
  const [itemsError, setItemsError] = useState<string | null>(null);
  useEffect(() => {
    let cancelled = false;
    setItemsLoading(true);
    setItemsError(null);
    fetchNewsItems({
      ...scopeParams,
      date: selectedDate,
      limit: PAGE_SIZE,
      offset: (page - 1) * PAGE_SIZE,
    })
      .then((d) => {
        if (cancelled) return;
        setItemsData(d);
        setItemsLoading(false);
      })
      .catch((e: Error) => {
        if (cancelled) return;
        setItemsError(e.message);
        setItemsLoading(false);
      });
    return () => { cancelled = true; };
  }, [scopeParams, selectedDate, page, nav.refreshKey]);

  // Date-strip events: one dot per date with news (dot size ~ count).
  const stripEvents = useMemo<DateEvent[]>(
    () =>
      (calendar?.days ?? []).map((d: NewsDayCount) => ({
        date: d.date,
        id: d.date, // the date string IS the selection id
        type: "news",
        title: `${d.count} 篇新闻`,
      })),
    [calendar],
  );

  // headerLabel already appends "(All)" for sector-only / strategy-only picks.
  const scopeLabel =
    nav.industrySlug || nav.themeSlug || nav.sectorId || nav.strategyId
      ? nav.headerLabel
      : "全部行业";

  // Chip rows: providers from the DB (fetch failure → the pipeline six,
  // no counts), authors from the DB — the display-side derivations (cell
  // totals, collapse splits, prestige tooltips) live in the nav's
  // NewsClassificationPanel.
  const providerChips: NewsOriginChip[] =
    providers.length > 0
      ? providers
      : NEWS_SOURCES.map((s) => ({ name: s, count: 0, prestige: null, ptype: "web", ntype: "news_article" }));
  const authorChips: NewsOriginChip[] = authors;

  // ---- The nav's Scope row — the FILTER FAMILY (2026-11-30, user-directed
  //      "do not fold sector nor strategy, but add scope to do filter";
  //      2026-12-05 the Strategy option dropped — user-directed "scope has
  //      strategy, it should not be there, remove it, there is only
  //      industry for index aggregated") ----
  // All composes every family's pick; a specific family makes ONLY that
  // family's pick filter (the switch clears the other families' picks).
  // Every option loads the SAME TEXT corpus tree — the row drives the
  // filter, not the tree shape: the trees + the origin cascade stay
  // rendered on every value.
  const filterFamilyScopeGroup: NavScopeGroup<NewsFilterFamily> = {
    key: "family",
    options: (
      [
        { value: "all", label: "All" },
        { value: "industry", label: "Industry" },
        { value: "news", label: "News" },
      ] as const
    ).map((o) => ({
      value: o.value,
      label: o.label,
      tree: SEC_TYPE_SHAPE.text.tree,
      hideExchange: SEC_TYPE_SHAPE.text.hideExchange,
    })),
    value: family,
    onChange: setFamily,
  };

  return (
    <SecNavShell
      nav={nav}
      title="News"
      backPath="/dataviz"
      subtitle={`${scopeLabel}${selectedDate ? ` · ${fmtDate(selectedDate)}` : " · 全部日期"} — 点选日期圆点筛选当日新闻`}
      showSearch={false}
      // Replace the shell's default security nav with the news variant:
      // the Scope row (the filter family All/Industry/Strategy/News) plus
      // the three filter blocks — the ALWAYS-VISIBLE Sector/Strategy trees
      // (over article counts, the L1 rows' All tag = unscoped; never
      // folded) and the news classification (NewsClassificationPanel:
      // cell → provider → author origin cascade, migrated into the nav
      // 2026-11-30) — plus the question search bar and the shared
      // date-event strip underneath.
      navSlot={
        <Box sx={{ mb: 1.5 }}>
          <SecClassificationNav
            // The Scope row: the filter family (see filterFamilyScopeGroup).
            // Every option carries the TEXT tree shape, so the nav stays on
            // the corpus tree (no exchange row) on every value.
            scope={[filterFamilyScopeGroup]}
            sectors={nav.sectors}
            sectorId={nav.sectorId}
            industrySlug={nav.industrySlug}
            onSectorChange={nav.handleSectorChange}
            onIndustryChange={nav.handleIndustryChange}
            onExchangeChange={nav.handleExchangeChange}
            strategies={nav.strategies}
            strategyId={nav.strategyId}
            themeSlug={nav.themeSlug}
            onStrategyChange={nav.handleStrategyChange}
            onThemeChange={nav.handleThemeChange}
            // The text tree renders no exchange row — the value is never read.
            exchange={nav.exchange}
            loading={nav.loading}
            // The news classification (origin cascade) as the nav's third
            // panel — the page owns its data + pick-coupling effects, the
            // panel owns the rows.
            corpusPanel={
              <NewsClassificationPanel
                providerChips={providerChips}
                authorChips={authorChips}
                loading={providersLoading || authorsLoading}
                activeCell={activeCell}
                source={source}
                author={author}
                authorSearch={authorSearch}
                providersExpanded={providersExpanded}
                authorsExpanded={authorsExpanded}
                disableUnsearchable={onlineHover || onlineActive}
                isSearchEnabled={(name) => QUESTION_SEARCH_ENABLED_SOURCES.includes(name)}
                onAllOrigin={clearOriginFilters}
                onCellPick={pickCell}
                onProviderPick={pickProvider}
                onAuthorPick={setAuthor}
                onProvidersExpandedChange={setProvidersExpanded}
                onAuthorsExpandedChange={setAuthorsExpanded}
                onAuthorSearchChange={setAuthorSearch}
              />
            }
            sx={{ mb: 1 }}
          />
          {/* Question search bar — directly beneath the classification nav.
              本地 tokenizes the question and drives the keyword search API
              (with the scope/source/author filters below), falling back to
              the raw question's full-text search when no keyword matched;
              在线 runs the live source search (zhihu for now). The old
              header keyword bar is merged into this bar's 本地 button. */}
          <QuestionSearchBar
            value={questionInput}
            onChange={setQuestionInput}
            onLocalSearch={runLocalSearch}
            onOnlineSearch={runOnlineSearch}
            onClearLocal={clearLocalSearch}
            onClear={clearQuestionSearch}
            onOnlineHoverChange={setOnlineHover}
            localRunning={localRunning}
            onlineRunning={searchRunning}
            localTerms={searchTerm}
            localEmpty={localEmpty}
            active={searchResult !== null}
          />
          {/* Filter row — toggle chips (same chip idiom as the nav's
              Provider/Author rows). "On Big Fluctuations" ON keeps only
              articles whose mapped industry had a big market move that day
              (is_big_fluctuation); "Important News" ON keeps only the
              articles the policy-importance read ranked ministry/central
              (importance_rank >= 1 — the top-tier official meetings and
              the ministries' policy moves); the jev-verdict chips (one per
              NEWS_VERDICT_KEYS) keep only the articles their verdict
              flagged (news_digestions.is_<key>). All co-filter the date
              strip AND the list, and AND together when several are ON. */}
          <Stack direction="row" spacing={0.5} sx={{ alignItems: "center", mb: 0.75 }}>
            <Typography variant="subtitle2" sx={{ fontWeight: 600, minWidth: 56, fontSize: "0.75rem" }}>
              Filter
            </Typography>
            <Chip
              label="On Big Fluctuations"
              size="small"
              color={bigMvOnly ? "primary" : "default"}
              variant={bigMvOnly ? "filled" : "outlined"}
              onClick={() => setBigMvOnly((v) => !v)}
              sx={{ fontSize: "0.7rem" }}
            />
            <Chip
              label="Important News"
              size="small"
              color={importantOnly ? "primary" : "default"}
              variant={importantOnly ? "filled" : "outlined"}
              onClick={() => setImportantOnly((v) => !v)}
              sx={{ fontSize: "0.7rem" }}
            />
            {NEWS_VERDICT_KEYS.map((key) => (
              <Chip
                key={key}
                label={VERDICT_CHIP_LABELS[key]}
                size="small"
                color={verdicts[key] ? "primary" : "default"}
                variant={verdicts[key] ? "filled" : "outlined"}
                onClick={() => setVerdicts((on) => ({ ...on, [key]: !on[key] }))}
                sx={{ fontSize: "0.7rem" }}
              />
            ))}
          </Stack>
          {/* Industry curve — the picked industry's (L2 industry chip or
              strategy theme) composite close as ONE line, above the date
              strip so the news dots read against the industry's price
              context. Sector-only / unscoped picks have no single industry,
              so no chart. Its own light endpoint returns only the industry's
              composite (the stats.industry_basic_stats mean close) — not
              every member index's series, which the old CodeTrendChart
              industry mode loaded. */}
          {industryScopeId && (
            <Box sx={{ mb: 1 }}>
              <IndustryCurveChart industryId={industryScopeId} height={280} />
            </Box>
          )}
          <DateEventStrip
            events={stripEvents}
            typeMeta={{ news: { label: "新闻", color: "#5470c6" } }}
            minDate={calendar?.min_date ?? null}
            maxDate={calendar?.max_date ?? null}
            selectedId={selectedDate}
            onEventClick={(e) =>
              setSelectedDate((cur) => (String(e.id) === String(cur) ? null : String(e.id)))
            }
            height={72}
            showLegend={false}
            emptyText={calendarLoading ? "加载中…" : "无新闻记录"}
            enableZoom
            defaultWindowDays={92}
          />
          {calendarError && (
            <Box component="pre" sx={{ color: "error.main", fontSize: "0.75rem", whiteSpace: "pre-wrap" }}>
              Failed to load calendar: {calendarError}
            </Box>
          )}
        </Box>
      }
    >
      {searchResult ? (
        // Live question-search results (raw zhihu items) replace the feed
        // until the search is cleared. The date strip + nav above keep their
        // corpus state untouched.
        <NewsSearchResults
          result={searchResult}
          error={searchError}
          onDismiss={clearQuestionSearch}
        />
      ) : (
        <NewsFeedPage
          items={itemsData?.items ?? []}
          total={itemsData?.total ?? 0}
          page={page}
          onPageChange={setPage}
          loading={itemsLoading}
          error={itemsError}
          scopeLabel={`${scopeLabel}${selectedDate ? ` · ${fmtDate(selectedDate)}` : ""}${searchTerm ? ` · “${searchTerm}”` : ""}${source ? ` · ${source}` : ""}${author ? ` · ${author}` : ""}${activeCell ? ` · ${newsCellLabel(activeCell)}` : ""}${bigMvOnly ? " · On Big Fluctuations" : ""}${importantOnly ? " · Important News" : ""}${NEWS_VERDICT_KEYS.filter((key) => verdicts[key]).map((key) => ` · ${VERDICT_CHIP_LABELS[key]}`).join("")}`}
        />
      )}
    </SecNavShell>
  );
}
