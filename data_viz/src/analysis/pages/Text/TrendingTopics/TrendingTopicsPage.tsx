/**
 * Trending Topics (热门话题) — Text detail page
 * (/analysis/text/trending-topics): the daily keyword-presence panel
 * (text.news_topic_presence, built by text.news_topics; 2026-12-13).
 *
 * A TOPIC is one category of the seeded keyword vocabulary
 * (static.keyword_maps — 129 industries, 20 market states, 13 themes).
 * Its daily reading is how many digested articles mention any of its
 * keywords against the topic's own trailing 60-trading-day baseline —
 * the presence increment (sqrt-count z), rung'd elevated ≥ 1.5 / burst
 * ≥ 2 / strong ≥ 3. The page sets every increment beside its
 * underlying's SAME-DAY move: an industry topic reads its composite (the
 * industries without one the mean return of their mapped indices /
 * ETFs), a market-state or theme topic the SSE Composite.
 *
 * WHAT THE INCREMENT MEANS (measured on the built table 2026-12-13 — the
 * figures live in the DDL banners of database/sql/text/news_topic_*.sql):
 * it tracks the SIZE of the same-day move (industry topics: a burst day
 * averages a 2.25% absolute move against 1.20% on the other days, and
 * 34% of them reach 2% against 14%), barely its sign, and nothing of the
 * next day's. A same-day reading — the news follows the tape; the human
 * decides. The talk direction (the sharp up / down price words) leans
 * with the day's sign on burst days.
 *
 * LAYOUT — the AI Market Sentiments QA page's composition (2026-12-13,
 * user-directed "reference AI Market Sentiments QA for UI layout"): the
 * shared shell over the classification nav, then the panel, then the
 * trending list.
 *
 *   Scope      News — the news corpus, the page's one universe (locked).
 *   Category   All topics | Industry | Market state | Theme, and the
 *              minimum rung of the trending list (the page's former Scope
 *              row, moved and renamed).
 *   Sector →   EVERY topic is an L2 chip (./topicTree — the Topic picker
 *   Industry   merged into the L2 row, user-directed), across the news
 *              classification's TWO columns (2026-12-15, user-directed: the
 *              two columns had been merged into one Sector column — split
 *              again): LEFT Sector → Industry holds the industry
 *              classification's groups then 未分类 for the keyword
 *              industries outside it; RIGHT Strategy → Theme holds the
 *              strategy classification's groups (宽基, 策略, …) then the
 *              market-state and theme topics. An L1 pick in EITHER column
 *              scopes the trending list; an L2 chip reads that topic in the
 *              panel. A Category pick drops the groups outside it, so the
 *              nav can never lead the list into an empty scope.
 *
 * THE PANEL READS A PICKED TOPIC (user-directed 2026-12-14 "why by
 * default it is on consumption while classification nav on all"): it
 * opens EMPTY on the nav's All — nothing is read until the user picks a
 * topic (an L2 chip, a trending row). It used to follow the scoped
 * list's first row, which put a topic nobody picked on screen under an
 * All nav. A scope change that leaves the picked topic behind empties
 * the panel again.
 *
 * TIME — the topic chart's slider is the page's ONE time control. Clicking
 * a day on the chart reads that day's list. No single-date selector.
 * Chart 3's 60-trading-day run-up is the read's fixed lookback
 * (user-directed 2026-12-14 "by default use lookback 60d, remove the
 * lookback filter"). Charts 3 + 4 are the implications pair (2026-12-14,
 * user-directed "do tooltip tick mapping … show both tooltip in both
 * chart even on T+<num days>, do UI calculation to show the mapped date
 * tooltip"): the event-aligned paths (3) and the underlying's close
 * trend they read off (4) — the two x axes measure different things (an
 * offset against a date) and one ECharts instance cannot hold two
 * tooltips, so the grids are two sibling charts whose pointers sync
 * through syncTipTo with the offset↔date index mapping built over the
 * response in the UI (buildImpTipMaps): hovering a T±n column raises
 * both tooltips — the paths' stats and the trend's at the mapped date —
 * and hovering a trend day raises the paths' at the column that day
 * sits at (./implicationsOption).
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ECharts } from "echarts";
import {
  Box,
  CircularProgress,
  Paper,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from "@mui/material";
import type {
  NewsTopic,
  NewsTopicDay,
  NewsTopicImplicationsResponse,
  NewsTopicLadderResponse,
  NewsTopicLadderRow,
  NewsTopicSeriesResponse,
  NewsTopicSeriesRow,
  NewsTrendingRow,
} from "@shared/types";
import { useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import ExpandedTable from "@/shared/components/ExpandedTable";
import { ChipRow } from "@/shared/components/sec-classification/ChipRow";
import NavToggleGroup, {
  type NavToggleOption,
} from "@/shared/components/sec-classification/NavToggleGroup";
import SecClassificationNav from "@/shared/components/sec-classification/SecClassificationNav";
import type { NavScopeGroup } from "@/shared/components/sec-classification/navScope";
import { SecNavShell, useSecNav, NEWS_NAV_SOURCE } from "@/shared/components/sec-nav";
import type {
  SecNavSecType,
  SecNavThemesSource,
} from "@/shared/components/sec-nav/types";
import { syncTipTo } from "@/shared/charts/tooltipSync";
import AnalysisSubChart from "@/analysis/pages/shared/AnalysisSubChart";
import { invalidateCacheForPrefix } from "@/lib/api-client";
import {
  fetchNewsTopicImplications,
  fetchNewsTopicLadder,
  fetchNewsTopics,
  fetchNewsTopicSeries,
  fetchNewsTrending,
  type NewsTopicRef,
} from "@/lib/api-client/text-news-topics";
import TopicMapping from "./TopicMapping";
import {
  buildImpPathsOption,
  buildImpTipMaps,
  buildImpTrendOption,
} from "./implicationsOption";
import { buildLadderOption, buildTopicOption } from "./topicChartOption";
import { tableColumns, type TopicRow } from "./trendTable";
import {
  BIG_MOVE,
  KIND_LABEL,
  TOPIC_KIND,
  TREND_LEVEL,
  basisLabel,
  fmtNum,
  fmtPct,
  refKey,
  refOf,
} from "./topicFormat";
import { buildTopicTree, type TopicTree } from "./topicTree";

const NOOP = () => undefined;

/** The nav's trees — the news corpus's own classification (the AI Market
 *  Sentiments QA page's News scope), its TWO columns served by the shared
 *  news source: LEFT sector → industry, RIGHT strategy → theme. The page
 *  rebuilds them into its topic tree (./topicTree) — every topic an L2
 *  chip under its L1 group — and the shared nav hook prunes an L1 pick
 *  missing from the rebuilt tree. */
const THEMES_SOURCES: Partial<Record<SecNavSecType, SecNavThemesSource>> = {
  text: NEWS_NAV_SOURCE,
};

/** The nav's Scope row — the page's ONE universe, locked: the news corpus
 *  (the text tree: chips count corpus rows; no exchange row). */
const SCOPE_GROUP: NavScopeGroup<string> = {
  key: "corpus",
  options: [{ value: "text", label: "News", tree: "text", hideExchange: true }],
  value: "text",
  onChange: NOOP,
};

/** The nav's Category row — the topic families the list and the tree
 *  cover (the 'news_topic_kind' codes as strings; "all" = every kind). */
const ALL_TOPICS = "all";
const CATEGORY_OPTIONS: readonly NavToggleOption<string>[] = [
  { value: ALL_TOPICS, label: "All topics" },
  { value: String(TOPIC_KIND.industry), label: "Industry" },
  { value: String(TOPIC_KIND.market_state), label: "Market state" },
  { value: String(TOPIC_KIND.theme), label: "Theme" },
];

/** The Category row's second group — the minimum rung of the trending
 *  list ('news_trend_level' codes). */
const LEVEL_OPTIONS: readonly NavToggleOption<string>[] = [
  { value: String(TREND_LEVEL.elevated), label: "Elevated +" },
  { value: String(TREND_LEVEL.burst), label: "Burst +" },
  { value: String(TREND_LEVEL.none), label: "All levels" },
];

type LadderScope = "topic" | "kind";

/** The rung word of the implications chart (the minimum rung its events
 *  counted from — the study's event definition is burst+). */
const IMP_RUNG_LABEL: Record<number, string> = {
  [TREND_LEVEL.elevated]: "elevated+",
  [TREND_LEVEL.burst]: "burst+",
  [TREND_LEVEL.strong]: "strong",
};

/** How long the pointer must rest on a day before the peek reads it. */
const PEEK_DEBOUNCE_MS = 260;

/** The peek line names this many of the hovered day's trending topics. */
const PEEK_TOPICS = 3;

const toggleSx = { px: 1, py: 0.25, fontSize: "0.7rem" } as const;

const EMPTY_TOPICS: NewsTopic[] = [];
const EMPTY_TREND: NewsTrendingRow[] = [];
const EMPTY_SERIES: NewsTopicSeriesRow[] = [];
const EMPTY_LADDER_ROWS: NewsTopicLadderRow[] = [];
const EMPTY_DAYS: string[] = [];
const EMPTY_LADDER: NewsTopicLadderResponse = {
  topic_kind: null, industry_id: null, category_code: null,
  big_move: BIG_MOVE, rows: [],
};

const fail = (what: string) => (e: string | null): string | null =>
  e ? `Failed to load ${what}: ${e}` : null;

/** The readout of the viewed day: the corpus's attention volume against
 *  its baseline, beside the SSE Composite's return. */
function dayLine(date: string | null, day: NewsTopicDay | null): string {
  if (date == null) return "";
  if (day == null) return `${date} · the ledger holds no row for this day`;
  if (day.n_articles === 0) {
    return `${date} · uncovered day — no digested articles arrived, nothing to read`;
  }
  const base = day.base_articles == null || day.base_articles <= 0
    ? "—"
    : `${day.base_articles.toFixed(0)} (×${(day.n_articles / day.base_articles).toFixed(1)})`;
  return `${date} · ${day.n_articles} articles vs ${base} · attention z ${fmtNum(day.day_z, 2)}`
    + ` · ${day.n_topics} topics talked`
    + ` · SSE ${fmtPct(day.index_ret)} · next ${fmtPct(day.index_ret_next)}`;
}

/** The peek line of a hovered day: its attention and index move, then
 *  the day's leading trending topics. */
function peekLine(
  date: string,
  day: NewsTopicDay | null,
  top: NewsTrendingRow[],
): string {
  const head = day == null || day.n_articles === 0
    ? `${date} · uncovered day`
    : `${date} · ${day.n_articles} articles (z ${fmtNum(day.day_z, 2)})`
      + ` · SSE ${fmtPct(day.index_ret)}`;
  const lead = top.slice(0, PEEK_TOPICS)
    .map((r) => `${r.label} z ${fmtNum(r.z, 1)}`)
    .join(", ");
  if (lead === "") return `${head} · nothing elevated`;
  return `${head} · ${lead}${top.length > PEEK_TOPICS ? ` +${top.length - PEEK_TOPICS}` : ""}`;
}

interface Peek {
  date: string;
  text: string;
}

export default function TrendingTopicsPage() {
  const themeMode = useChartThemeMode();

  // ---- The nav (the Sentiments pages' shell) ----------------------------
  const nav = useSecNav({
    themesSources: THEMES_SOURCES,
    defaultSecType: "text",
    dataLabel: "trending-topics",
    onInvalidateCache: () => {
      invalidateCacheForPrefix("/api/news/");
      invalidateCacheForPrefix("/api/text/news-topics/");
    },
  });
  const [categoryPick, setCategoryPick] = useState(ALL_TOPICS);
  const [levelPick, setLevelPick] = useState(String(TREND_LEVEL.elevated));
  /** null = the latest covered day. */
  const [pinnedDate, setPinnedDate] = useState<string | null>(null);
  const [focus, setFocus] = useState<NewsTopicRef | null>(null);
  const [expandedKey, setExpandedKey] = useState<string | null>(null);
  const [ladderScope, setLadderScope] = useState<LadderScope>("topic");
  // Chart 3's controls — the minimum rung its events count from (the
  // studies' event definition is burst+) and whether the single episodes
  // draw; its 60-day lookback is the read's fixed one (no pick).
  const [impRung, setImpRung] = useState<number>(TREND_LEVEL.burst);
  const [impShowEpisodes, setImpShowEpisodes] = useState(true);
  const [peek, setPeek] = useState<Peek | null>(null);

  // The scope is ALWAYS a passed argument: the kinds and the minimum rung
  // ride the request (no topic list lives on the page).
  const kinds = useMemo<number[] | null>(
    () => (categoryPick === ALL_TOPICS ? null : [Number(categoryPick)]),
    [categoryPick],
  );
  const minLevel = Number(levelPick);

  const registry = useChartData(() => fetchNewsTopics(), [nav.refreshKey]);
  const topics = useMemo<NewsTopic[]>(
    () => registry.data?.topics ?? EMPTY_TOPICS,
    [registry.data],
  );
  const registryByKey = useMemo(
    () => new Map(topics.map((t) => [refKey(t), t])),
    [topics],
  );
  // The two-column tree: every topic an L2 chip under its L1 group (LEFT:
  // the industry classification + 未分类; RIGHT: the strategy
  // classification + Market state / Theme).
  const tree = useMemo<TopicTree>(
    () => buildTopicTree(nav.sectors, nav.strategies, topics, kinds),
    [nav.sectors, nav.strategies, topics, kinds],
  );

  // --- The nav pick's scope ------------------------------------------------
  /** The L1 pick's group in EITHER column (NULL = the unscoped All view);
   *  the columns are mutually exclusive, so at most one is non-null. */
  const activeSector = useMemo(
    () => tree.sectors.find((s) => s.sector_id === nav.sectorId) ?? null,
    [tree, nav.sectorId],
  );
  const activeStrategy = useMemo(
    () => tree.strategies.find((s) => s.sector_id === nav.strategyId) ?? null,
    [tree, nav.strategyId],
  );
  const activeGroup = activeSector ?? activeStrategy;
  const { handleSectorChange, handleStrategyChange } = nav;

  // A Category pick can drop the group an L1 pick sits in — the pick goes
  // with it (the All tag is the unscoped view again). Waits for a loaded
  // tree: an empty one is a load in flight, never a vanished group.
  useEffect(() => {
    if (nav.sectorId == null || tree.sectors.length === 0 || activeSector != null) return;
    handleSectorChange(null);
  }, [tree.sectors, nav.sectorId, activeSector, handleSectorChange]);
  useEffect(() => {
    if (nav.strategyId == null || tree.strategies.length === 0 || activeStrategy != null) return;
    handleStrategyChange(null);
  }, [tree.strategies, nav.strategyId, activeStrategy, handleStrategyChange]);

  /** The L1 pick's topics — the trending list's scope (NULL = unscoped). */
  const scopeKeys = useMemo<Set<string> | null>(
    () => (activeGroup == null
      ? null
      : new Set(activeGroup.industries.flatMap((i) => {
          const t = tree.topicByNodeId.get(i.industry_id);
          return t ? [refKey(t)] : [];
        }))),
    [activeGroup, tree.topicByNodeId],
  );

  const trend = useChartData(
    () => fetchNewsTrending(pinnedDate, kinds ?? undefined, minLevel),
    [pinnedDate, kinds, minLevel, nav.refreshKey],
  );
  const focusKey = refKey(focus);
  const series = useChartData<NewsTopicSeriesResponse | null>(
    () => (focus == null ? Promise.resolve(null) : fetchNewsTopicSeries(focus)),
    [focusKey, nav.refreshKey],
  );
  const ladderRef: NewsTopicRef | null = focus == null
    ? null
    : ladderScope === "kind"
      ? { topic_kind: focus.topic_kind }
      : focus;
  // no focused topic yet -> an empty ladder (the pooled industry ladder is
  // the page's one slow read; it waits for the explicit scope toggle)
  const ladder = useChartData(
    () => (ladderRef == null
      ? Promise.resolve(EMPTY_LADDER)
      : fetchNewsTopicLadder(ladderRef)),
    [focusKey, ladderScope, nav.refreshKey],
  );
  const implications = useChartData<NewsTopicImplicationsResponse | null>(
    () => (focus == null
      ? Promise.resolve(null)
      : fetchNewsTopicImplications(focus, impRung)),
    [focusKey, impRung, nav.refreshKey],
  );

  const trendRows = useMemo<NewsTrendingRow[]>(
    () => trend.data?.rows ?? EMPTY_TREND,
    [trend.data],
  );
  const tableRows = useMemo<TopicRow[]>(
    () => trendRows.map((r) => {
      const t = registryByKey.get(refKey(r));
      return {
        ...r,
        burst_move: t?.burst_abs_move ?? null,
        other_move: t?.other_abs_move ?? null,
        n_bursts: t?.n_bursts ?? null,
      };
    }),
    [trendRows, registryByKey],
  );
  /** The trending list rides the L1 pick's scope. */
  const scopedTableRows = useMemo<TopicRow[]>(
    () => tableRows.filter((r) => scopeKeys == null || scopeKeys.has(refKey(r))),
    [tableRows, scopeKeys],
  );

  // ---- The Industry row IS the topic picker -------------------------------
  /** Read a topic in the panel (its chart and its own ladder) — the
   *  user's pick: an L2 chip or a trending row. */
  const readTopic = (topic: Parameters<typeof refOf>[0]) => {
    setFocus(refOf(topic));
    setLadderScope("topic");
  };
  // An L2 chip reads its topic; the row's All chip only clears the
  // highlight (the panel keeps reading the last topic). Both columns'
  // L2 rows are topic pickers — the LEFT row is labeled Industry, the
  // RIGHT row Theme.
  const handleIndustryChange = (slug: string | null) => {
    nav.handleIndustryChange(slug);
    const picked = slug == null
      ? undefined
      : activeSector?.industries.find((i) => i.industry_slug === slug);
    const topic = picked && tree.topicByNodeId.get(picked.industry_id);
    if (topic) readTopic(topic);
  };
  const handleThemeChange = (slug: string | null) => {
    nav.handleThemeChange(slug);
    const picked = slug == null
      ? undefined
      : activeStrategy?.industries.find((t) => t.industry_slug === slug);
    const topic = picked && tree.topicByNodeId.get(picked.industry_id);
    if (topic) readTopic(topic);
  };
  const onRowClick = (r: TopicRow) => {
    const key = refKey(r);
    readTopic(r);
    setExpandedKey((prev) => (prev === key ? null : key));
    // the L2 rows highlight the topic when it sits in the active group
    const node = tree.nodeByKey.get(key);
    if (node && activeSector?.industries.includes(node)) {
      nav.handleIndustryChange(node.industry_slug);
    } else if (node && activeStrategy?.industries.includes(node)) {
      nav.handleThemeChange(node.industry_slug);
    }
  };

  // The panel never keeps reading a topic of a scope the user has left: a
  // scope change that leaves the picked topic behind (another L1 group, a
  // Category without its kind) clears the pick — the panel empties and
  // waits for the next pick.
  useEffect(() => {
    const inScope = focusKey !== ""
      && (scopeKeys == null || scopeKeys.has(focusKey))
      && (kinds == null || (focus != null && kinds.includes(focus.topic_kind)));
    if (focus != null && !inScope) setFocus(null);
  }, [scopeKeys, kinds, focusKey, focus]);

  const seriesRows = useMemo<NewsTopicSeriesRow[]>(
    () => series.data?.rows ?? EMPTY_SERIES,
    [series.data],
  );

  const coveredDays = useMemo<string[]>(
    () => registry.data?.days ?? EMPTY_DAYS,
    [registry.data],
  );
  const latestCovered = coveredDays.length > 0
    ? coveredDays[coveredDays.length - 1]
    : (trend.data?.latest_date ?? null);
  /** The day the table speaks for (the resolved pinned date). */
  const tableDate = trend.data?.date || null;
  const day: NewsTopicDay | null = trend.data?.day ?? null;

  const focusTopic = focus == null ? undefined : registryByKey.get(focusKey);
  const topicName = series.data?.label
    ?? focusTopic?.label
    ?? (trendRows.find((r) => refKey(r) === focusKey)?.label);
  const topicGroup = focus == null
    ? null
    : (tree.groupLabelByKey.get(focusKey)
      ?? (focus.topic_kind === TOPIC_KIND.industry
        ? (focusTopic?.sector_label ?? null)
        : `${KIND_LABEL[focus.topic_kind] ?? ""} topic`));
  const kindWord = focus == null
    ? "industry"
    : (KIND_LABEL[focus.topic_kind] ?? "").toLowerCase();
  const scopeLabel = activeGroup ? `${activeGroup.sector_label} (All)` : null;

  const hasSeries = seriesRows.length > 0;
  // the marker rides the table's day: an incidental rebuild (a filter
  // change) keeps the same [start, end], so the live viewport is kept
  const topicOption = useMemo(
    () => (hasSeries ? buildTopicOption(seriesRows, themeMode, tableDate) : null),
    [hasSeries, seriesRows, themeMode, tableDate],
  );
  const ladderRows = ladder.data?.rows ?? EMPTY_LADDER_ROWS;
  const ladderOption = useMemo(
    () => (ladderRows.length > 0
      ? buildLadderOption(ladderRows, themeMode)
      : null),
    [ladderRows, themeMode],
  );
  const impData = implications.data;
  const impRungWord = IMP_RUNG_LABEL[impRung] ?? "burst+";
  const impOption = useMemo(
    () => (impData != null && impData.events.length > 0
      ? buildImpPathsOption(impData, themeMode, impShowEpisodes)
      : null),
    [impData, themeMode, impShowEpisodes],
  );
  const impTrendOption = useMemo(
    () => (impData != null && impData.trend.dates.length > 0
      ? buildImpTrendOption(impData, themeMode)
      : null),
    [impData, themeMode],
  );

  // CHARTS 3 + 4, ONE MAPPED POINTER (see the header): the two siblings
  // sync their tooltips through syncTipTo with the offset↔date index
  // mapping built over the response — hovering a T±n column shows the
  // trend chart's tooltip at the mapped date (the latest event's T±n
  // day) even where no single date exists, and hovering a trend day
  // shows the paths' tooltip at the column that day sits at.
  const impChartRefs = useRef<[ECharts | null, ECharts | null]>([null, null]);
  const impTipSyncing = useRef(false);
  const impTipMaps = useMemo(
    () => (impData != null ? buildImpTipMaps(impData) : null),
    [impData],
  );
  const impChartOnReady = useCallback((idx: 0 | 1) => (inst: ECharts) => {
    impChartRefs.current[idx] = inst;
  }, []);
  const impEvents = useMemo(() => {
    const pairEvent = (idx: 0 | 1) => (params: unknown) => {
      const to = impChartRefs.current[idx === 0 ? 1 : 0];
      if (to == null || impTipMaps == null) return;
      syncTipTo(
        to,
        params,
        impTipSyncing,
        impChartRefs.current[idx],
        idx === 0 ? impTipMaps.slotToTrendIndex : impTipMaps.trendIndexToSlot,
      );
    };
    return [{ updateAxisPointer: pairEvent(0) }, { updateAxisPointer: pairEvent(1) }];
  }, [impTipMaps]);

  /** A day on the topic chart pins the list's day. */
  const pin = useCallback((date: string) => {
    setPinnedDate(date === latestCovered ? null : date);
  }, [latestCovered]);

  // HOVER PEEK: the topic chart's crosshair names a day; after a rest the
  // page reads that day's attention and leading topics into one line. The
  // pinned day clears it. (The fetch is best-effort — a late answer for a
  // day the pointer already left is dropped by its sequence number.)
  const peekTimer = useRef<number | null>(null);
  const peekSeq = useRef(0);
  const tableDateRef = useRef(tableDate);
  tableDateRef.current = tableDate;
  const kindsRef = useRef(kinds);
  kindsRef.current = kinds;
  const scopeKeysRef = useRef(scopeKeys);
  scopeKeysRef.current = scopeKeys;
  const seriesRowsRef = useRef(seriesRows);
  seriesRowsRef.current = seriesRows;

  const clearPeek = useCallback(() => {
    if (peekTimer.current != null) {
      window.clearTimeout(peekTimer.current);
      peekTimer.current = null;
    }
    peekSeq.current += 1;
    setPeek(null);
  }, []);

  const schedulePeek = useCallback((date: string) => {
    if (date === tableDateRef.current) {
      clearPeek();
      return;
    }
    if (peekTimer.current != null) window.clearTimeout(peekTimer.current);
    peekTimer.current = window.setTimeout(() => {
      peekTimer.current = null;
      const seq = ++peekSeq.current;
      const inScope = scopeKeysRef.current;
      fetchNewsTrending(date, kindsRef.current ?? undefined, TREND_LEVEL.elevated)
        .then((res) => {
          if (seq !== peekSeq.current) return;
          setPeek({
            date,
            text: peekLine(date, res.day, res.rows.filter((r) => inScope == null || inScope.has(refKey(r)))),
          });
        })
        .catch(() => undefined);
    }, PEEK_DEBOUNCE_MS);
  }, [clearPeek]);

  useEffect(() => () => {
    if (peekTimer.current != null) window.clearTimeout(peekTimer.current);
  }, []);

  // a peek of the day that just got PINNED (the pointer rested there when
  // it was clicked) steps aside for the day's own readout
  useEffect(() => {
    setPeek((p) => (p != null && p.date === tableDate ? null : p));
  }, [tableDate]);

  const chartEvents = useMemo(() => ({
    updateAxisPointer: (params: unknown) => {
      const p = params as {
        axesInfo?: Array<{ axisDim?: string; axisIndex?: number; value?: unknown }>;
      };
      const info = p.axesInfo?.find((a) => a.axisDim === "x" && a.axisIndex === 0);
      if (info == null || !Number.isFinite(info.value)) return;
      const row = seriesRowsRef.current[info.value as number];
      if (row != null) schedulePeek(row.date);
    },
    globalout: () => clearPeek(),
  }), [schedulePeek, clearPeek]);

  const onCanvasClick = useCallback((dataIndex: number) => {
    const row = seriesRowsRef.current[dataIndex];
    if (row != null) pin(row.date);
  }, [pin]);

  const categoryLabel = CATEGORY_OPTIONS.find((o) => o.value === categoryPick)?.label;
  const levelLabel = LEVEL_OPTIONS.find((o) => o.value === levelPick)?.label;
  const navLoading = nav.loading || registry.loading;

  return (
    <SecNavShell
      nav={nav}
      title="Trending Topics (热门话题)"
      backPath="/analysis/text"
      backLabel="back to text"
      subtitle={`News — what the news talked about each trading day, and by how much more than usual — each increment beside its underlying's same-day move; a same-day reading, not a forecast. Category picks the topic families (Industry / Market state / Theme) and the minimum rung of the trending list; the topic tree rides the news classification's two columns — Sector → Industry holds the industry groups then 未分类, Strategy → Theme holds the strategy groups (宽基, 策略, …) then the market-state and theme topics; chip counts are the articles that mentioned the topic's keywords. An L1 pick in either column scopes the trending list; an L2 chip reads that topic in the panel. Clicking a chart day reads that day's list.`}
      // No code search — the page has no per-code trend; its topics are
      // the Industry row's chips.
      showSearch={false}
      refreshTooltip="Refresh the classification + the topic panel (bypass cache)"
      errorPrefix="trending-topics data"
      navSlot={
        <SecClassificationNav
          // The Scope row stays on screen with its single, locked option.
          showSingleScope
          scope={[SCOPE_GROUP]}
          // The Category row sits between the toggle rows and the trees —
          // a page cascade row above the Sector / Industry columns.
          preRows={(
            <ChipRow label="Category" chipSize="small">
              <NavToggleGroup
                value={categoryPick}
                options={CATEGORY_OPTIONS}
                onChange={setCategoryPick}
                ariaLabel="category"
              />
              <NavToggleGroup
                value={levelPick}
                options={LEVEL_OPTIONS}
                onChange={setLevelPick}
                ariaLabel="minimum level"
              />
            </ChipRow>
          )}
          sectors={tree.sectors}
          sectorId={nav.sectorId}
          industrySlug={nav.industrySlug}
          onSectorChange={nav.handleSectorChange}
          onIndustryChange={handleIndustryChange}
          strategies={tree.strategies}
          strategyId={nav.strategyId}
          themeSlug={nav.themeSlug}
          onStrategyChange={nav.handleStrategyChange}
          onThemeChange={handleThemeChange}
          exchange={nav.exchange}
          onExchangeChange={nav.handleExchangeChange}
          loading={navLoading}
        />
      }
    >
      {registry.error && (
        <Typography variant="caption" color="error" sx={{ display: "block", mb: 1 }}>
          {fail("the topic registry")(registry.error)}
        </Typography>
      )}

      <Paper variant="outlined" sx={{ p: 1.5, display: "flex", flexDirection: "column", gap: 1.5 }}>
        <Box>
          <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>
            Trending topics panel{topicName ? ` · ${topicName}` : ""}
          </Typography>
          <Typography variant="caption" color="text.secondary">
            {topicGroup ? `${topicGroup} · ` : ""}
            {series.data
              ? `underlying: ${basisLabel(series.data.underlying_basis)} · pick a topic chip (or click a trending row) to read another topic here`
              : "pick a topic chip (or click a trending row) to read a topic here"}
          </Typography>
        </Box>
        <AnalysisSubChart
          caption={`1 · ${topicName ?? "Topic"} — presence ↔ underlying's same-day move`}
          note="bars: articles mentioning the topic's keywords against the trailing-60d baseline (dashed), colored by rung — gray none · gold elevated · orange burst · purple strong; line: the underlying's same-day return — a same-day reading, not a forecast; hover peeks a day, click pins it"
          option={topicOption}
          loading={series.loading}
          error={fail("the topic series")(series.error)}
          emptyText="Pick a trending topic below"
          height={280}
          aiAskTitle="Text — Trending Topics"
          aiAskSpec={null}
          onEvents={chartEvents}
          onCanvasClick={onCanvasClick}
        />
        <AnalysisSubChart
          caption={`2 · Evidence ladder — ${ladderScope === "topic" ? (topicName ?? "topic") : `all ${kindWord} topics`}`}
          note={`topic-days bucketed by the presence increment z over the topic's whole history: the mean absolute underlying move (bars) and how often the move reached ${Math.round(BIG_MOVE * 100)}% (line)`}
          option={ladderOption}
          loading={ladder.loading}
          error={fail("the evidence ladder")(ladder.error)}
          emptyText={focus == null
            ? "Pick a trending topic below"
            : "No ladder for this scope yet"}
          height={210}
          aiAskTitle="Text — Trending Topics"
          aiAskSpec={null}
          controls={(
            <ToggleButtonGroup
              exclusive
              size="small"
              // no picked topic — nothing to pool yet
              disabled={focus == null}
              value={ladderScope}
              onChange={(_, v: string | null) => {
                if (v === "topic" || v === "kind") setLadderScope(v);
              }}
            >
              <ToggleButton value="topic" sx={toggleSx}>This topic</ToggleButton>
              <ToggleButton value="kind" sx={toggleSx}>All {kindWord} topics</ToggleButton>
            </ToggleButtonGroup>
          )}
        />
        <AnalysisSubChart
          caption={`3 · ${topicName ?? "Topic"} — price path around its ${impRungWord} days`
            + (impData != null && impData.events.length > 0
              ? ` (${impData.events.length} events)`
              : "")}
          note="the underlying's close ÷ its close on the trending day (×100), by trading-day offset — bold: the trending days' average · dashed: all measured days' average (the no-trending reference) · thin: single episodes; dotted verticals mark +20/60/120/252d, shading the 60d lookback; hover the T0 column for the day list (rung · z · year-range position · forward return), a horizon column for the events-vs-all-days stats, any T±n column for the dates it aggregates — the close-trend chart below maps the hovered column onto the curve"
          option={impOption}
          loading={implications.loading}
          error={fail("the implications paths")(implications.error)}
          emptyText={impData == null
            ? "Pick a trending topic below"
            : impData.underlying_basis == null
              ? "No priced underlying for this topic — no close curve to rebase"
              : impData.events.length === 0
                ? `No ${impRungWord} day for this topic yet`
                : ""}
          // 280 = the paths grid of ./implicationsOption (buildImpPathsOption
          // geometry) above the kit's slider
          height={280}
          aiAskTitle="Text — Trending Topics"
          aiAskSpec={null}
          onReady={impChartOnReady(0)}
          onEvents={impEvents[0]}
          controls={(
            <>
              <ToggleButtonGroup
                exclusive
                size="small"
                value={impRung}
                onChange={(_, v: number | null) => {
                  if (v != null) setImpRung(v);
                }}
              >
                <ToggleButton value={TREND_LEVEL.elevated} sx={toggleSx}>Elevated +</ToggleButton>
                <ToggleButton value={TREND_LEVEL.burst} sx={toggleSx}>Burst +</ToggleButton>
                <ToggleButton value={TREND_LEVEL.strong} sx={toggleSx}>Strong</ToggleButton>
              </ToggleButtonGroup>
              <ToggleButton
                size="small"
                value="episodes"
                selected={impShowEpisodes}
                onChange={() => setImpShowEpisodes((v) => !v)}
                sx={toggleSx}
              >
                Episodes
              </ToggleButton>
            </>
          )}
        />
        <AnalysisSubChart
          caption={`4 · ${topicName ?? "Topic"} — the underlying's close trend`}
          note="the underlying's own close trend by trading day (the code-trend curve, teal) with the trending days dotted on it by rung — where the episodes sit on the price's own history; hover a day for its close and its paths column (T±n from the latest trending day covering it) — the paths chart above maps the day onto its columns"
          option={impTrendOption}
          loading={implications.loading}
          error={fail("the close trend")(implications.error)}
          emptyText={impData == null
            ? "Pick a trending topic below"
            : impData.underlying_basis == null
              ? "No priced underlying for this topic — no close curve"
              : ""}
          // 210 = the trend grid of ./implicationsOption
          // (buildImpTrendOption geometry)
          height={210}
          aiAskTitle="Text — Trending Topics"
          aiAskSpec={null}
          onReady={impChartOnReady(1)}
          onEvents={impEvents[1]}
        />
      </Paper>

      {/* ---- The trending list — the Sentiments pages' feed section: heading
            + readout, then the list. ---- */}
      <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, mt: 2.5, mb: 0.5, flexWrap: "wrap" }}>
        <Typography variant="h6" sx={{ fontWeight: 700 }}>
          Trending topics{tableDate ? ` · ${tableDate}` : ""}
        </Typography>
        <Typography variant="caption" color="text.secondary">
          {categoryLabel ?? "All topics"} · {levelLabel ?? ""} rung
          {scopeLabel ? ` · scoped to ${scopeLabel}` : ""}
        </Typography>
        {trend.loading && <CircularProgress size={14} />}
        {trend.error && (
          <Typography variant="caption" color="error">
            {fail("the trending topics")(trend.error)}
          </Typography>
        )}
      </Box>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 0.5 }}>
        {peek ? (
          <Box component="span" sx={{ fontStyle: "italic" }}>peeking {peek.text}</Box>
        ) : (
          dayLine(tableDate, day)
        )}
      </Typography>
      <Typography variant="caption" color="text.secondary" sx={{ display: "block", mb: 0.5 }}>
        list — sorted by rung, then the increment; click a row to read the topic in the
        panel and open its mapping (keywords → topic → securities)
      </Typography>
      <ExpandedTable<TopicRow>
        columns={tableColumns}
        rows={scopedTableRows}
        rowKey={(r) => refKey(r)}
        maxHeight={520}
        onRowClick={onRowClick}
        selectedRowKey={focusKey}
        expandedRowKey={expandedKey}
        expandedContent={(r) => (
          <TopicMapping row={r} date={tableDate} basis={r.underlying_basis} />
        )}
        emptyState={
          <Typography variant="body2" color="text.secondary" sx={{ p: 1.5 }}>
            {trend.loading
              ? "Loading the day's topics…"
              : day != null && day.n_articles === 0
                ? "An uncovered day — no digested articles arrived, nothing to read"
                : scopeLabel != null
                  ? "No topic of this classification reached the picked rung on this day"
                  : "No topic reached the picked rung on this day"}
          </Typography>
        }
      />
    </SecNavShell>
  );
}
