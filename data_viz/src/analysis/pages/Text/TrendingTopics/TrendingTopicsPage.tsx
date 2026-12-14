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
 * trending list under a date strip.
 *
 *   Scope      News — the news corpus, the page's one universe (locked).
 *   Category   All topics | Industry | Market state | Theme, and the
 *              minimum rung of the trending list (the page's former Scope
 *              row, moved and renamed).
 *   Sector →   EVERY topic is an Industry chip (./topicTree — the Topic
 *   Industry   picker merged into the row, user-directed): the news
 *              classification's own groups, then 未分类 for the keyword
 *              industries outside it, then the market-state and theme
 *              topics. An L1 pick scopes the trending list; an L2 chip
 *              reads that topic in the panel. A Category pick drops the
 *              groups outside it, so the nav can never lead the list
 *              into an empty scope.
 *
 * TIME — the topic chart's slider is the page's ONE time control. The
 * date strip above the trending list has no slider of its own: its
 * visible window IS the chart's window (read with the chart kit's
 * readVisibleRange on every zoom event and series rebuild, so dragging the
 * slider re-windows the dots in lockstep — the Sentiments pages' chart ↔
 * strip idiom). A dot is a trading day holding topics at the picked rung
 * in scope (its color the day's highest rung, its size the topic count);
 * clicking one — or a day on the chart — reads that day's list. No
 * single-date selector.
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
  NewsTopicCalendarDay,
  NewsTopicDay,
  NewsTopicLadderResponse,
  NewsTopicLadderRow,
  NewsTopicSeriesResponse,
  NewsTopicSeriesRow,
  NewsTrendingRow,
} from "@shared/types";
import {
  DIVIDEND_COLOR,
  NEUTRAL_FILL,
  SPOT_COLOR,
  TRIGGER_STREAK_COLOR,
} from "@/theme/chart-palette";
import { useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import DateEventStrip, {
  type DateEvent,
  type DateEventTypeMeta,
} from "@/shared/components/date-events/DateEventStrip";
import ExpandedTable from "@/shared/components/ExpandedTable";
import { ChipRow } from "@/shared/components/sec-classification/ChipRow";
import NavToggleGroup, {
  type NavToggleOption,
} from "@/shared/components/sec-classification/NavToggleGroup";
import SecClassificationNav from "@/shared/components/sec-classification/SecClassificationNav";
import type { NavScopeGroup } from "@/shared/components/sec-classification/navScope";
import { SecNavShell, useSecNav } from "@/shared/components/sec-nav";
import type { SecNavThemesSource } from "@/shared/components/sec-nav/types";
import {
  readVisibleRange,
  type VisibleRange,
} from "@/ui/OhlcChart/useVisibleRange";
import AnalysisSubChart from "@/analysis/pages/shared/AnalysisSubChart";
import {
  fetchNewsStrategyThemes,
  fetchNewsThemes,
  invalidateCacheForPrefix,
} from "@/lib/api-client";
import {
  fetchNewsTopicCalendar,
  fetchNewsTopicLadder,
  fetchNewsTopics,
  fetchNewsTopicSeries,
  fetchNewsTrending,
  type NewsTopicRef,
} from "@/lib/api-client/text-news-topics";
import TopicMapping from "./TopicMapping";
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
  topicKeyOf,
} from "./topicFormat";
import { buildTopicTree, type TopicTree } from "./topicTree";

const NOOP = () => undefined;

/** The nav's trees — the news corpus's own classification (the AI Market
 *  Sentiments QA page's News scope), delivered as ONE list of L1 groups:
 *  the sector column, then the strategy column (a group id the sector
 *  column already holds is the same fallback bucket — kept once). The
 *  shared nav hook prunes an L1 pick missing from its tree on every
 *  reload, so the page's flattened tree must be the hook's own. */
const TOPIC_THEMES_SOURCES: Record<"text", SecNavThemesSource> = {
  text: {
    themes: async () => {
      const [sectors, strategies] = await Promise.all([
        fetchNewsThemes(),
        fetchNewsStrategyThemes(),
      ]);
      const sectorIds = new Set(sectors.map((s) => s.sector_id));
      return [
        ...sectors,
        ...strategies.filter((s) => !sectorIds.has(s.sector_id)),
      ];
    },
    strategyThemes: async () => [],
  },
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

/** The date strip's dot types — a day's highest rung in scope, in the
 *  topic chart's own rung colors (gold elevated · orange burst · purple
 *  strong; the gray "none" only under "All levels"). Module-level: the
 *  strip's option memo reads the map's identity. */
const STRIP_TYPES: Record<string, DateEventTypeMeta> = {
  [TREND_LEVEL.none]: { label: "None", color: NEUTRAL_FILL },
  [TREND_LEVEL.elevated]: { label: "Elevated", color: DIVIDEND_COLOR },
  [TREND_LEVEL.burst]: { label: "Burst", color: SPOT_COLOR },
  [TREND_LEVEL.strong]: { label: "Strong", color: TRIGGER_STREAK_COLOR },
};

/** A day's dot grows with its trending topics: 4px for one, 8px from
 *  seventeen (the roster is dense — a trading day every ~11px at the
 *  chart's default half-year window). */
function stripSize(nTopics: number): number {
  return Math.min(8, 3 + Math.ceil(Math.sqrt(nTopics)));
}

type LadderScope = "topic" | "kind";

/** How long the pointer must rest on a day before the peek reads it. */
const PEEK_DEBOUNCE_MS = 260;

/** The peek line names this many of the hovered day's trending topics. */
const PEEK_TOPICS = 3;

const toggleSx = { px: 1, py: 0.25, fontSize: "0.7rem" } as const;

const EMPTY_TOPICS: NewsTopic[] = [];
const EMPTY_TREND: NewsTrendingRow[] = [];
const EMPTY_SERIES: NewsTopicSeriesRow[] = [];
const EMPTY_LADDER_ROWS: NewsTopicLadderRow[] = [];
const EMPTY_CALENDAR: NewsTopicCalendarDay[] = [];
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
    themesSources: TOPIC_THEMES_SOURCES,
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
  const [peek, setPeek] = useState<Peek | null>(null);
  /** The topic chart's visible window — the date strip's axis. */
  const [chartRange, setChartRange] = useState<VisibleRange>(null);
  const topicChartRef = useRef<ECharts | null>(null);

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
  // The unified tree: every topic an Industry chip under its L1 group.
  const tree = useMemo<TopicTree>(
    () => buildTopicTree(nav.sectors, topics, kinds),
    [nav.sectors, topics, kinds],
  );

  // --- The nav pick's scope ------------------------------------------------
  /** The L1 pick's group (NULL = the unscoped All view). */
  const activeSector = useMemo(
    () => tree.sectors.find((s) => s.sector_id === nav.sectorId) ?? null,
    [tree, nav.sectorId],
  );
  const { handleSectorChange } = nav;

  // A Category pick can drop the group an L1 pick sits in — the pick goes
  // with it (the All tag is the unscoped view again). Waits for a loaded
  // tree: an empty one is a load in flight, never a vanished group.
  useEffect(() => {
    if (nav.sectorId == null || tree.sectors.length === 0 || activeSector != null) return;
    handleSectorChange(null);
  }, [tree.sectors, nav.sectorId, activeSector, handleSectorChange]);

  /** The L1 pick's topics — the trending list's scope (NULL = unscoped). */
  const scopeKeys = useMemo<Set<string> | null>(
    () => (activeSector == null
      ? null
      : new Set(activeSector.industries.flatMap((i) => {
          const t = tree.topicByNodeId.get(i.industry_id);
          return t ? [refKey(t)] : [];
        }))),
    [activeSector, tree.topicByNodeId],
  );
  /** The same scope on the panel's flattened identity — the day
   *  calendar's topic set. */
  const scopeTopicKeys = useMemo<string[] | null>(
    () => (activeSector == null
      ? null
      : activeSector.industries.flatMap((i) => {
          const t = tree.topicByNodeId.get(i.industry_id);
          return t ? [topicKeyOf(t)] : [];
        })),
    [activeSector, tree.topicByNodeId],
  );

  const trend = useChartData(
    () => fetchNewsTrending(pinnedDate, kinds ?? undefined, minLevel),
    [pinnedDate, kinds, minLevel, nav.refreshKey],
  );
  // The day calendar rides the trending list's scope (kinds, rung, L1
  // pick) without its date — the strip's dots.
  const calendar = useChartData(
    () => fetchNewsTopicCalendar(kinds, minLevel, scopeTopicKeys),
    [kinds, minLevel, scopeTopicKeys, nav.refreshKey],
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
  /** FALSE once the user picks a topic — the panel then stays on it;
   *  re-armed when the scope moves off the focused topic. */
  const followList = useRef(true);
  /** Read a topic in the panel (its chart and its own ladder) — the
   *  user's pick: the panel stops following the list. */
  const readTopic = (topic: Parameters<typeof refOf>[0]) => {
    followList.current = false;
    setFocus(refOf(topic));
    setLadderScope("topic");
  };
  // An L2 chip reads its topic; the row's All chip only clears the
  // highlight (the panel keeps reading the last topic).
  const handleIndustryChange = (slug: string | null) => {
    nav.handleIndustryChange(slug);
    const picked = slug == null
      ? undefined
      : activeSector?.industries.find((i) => i.industry_slug === slug);
    const topic = picked && tree.topicByNodeId.get(picked.industry_id);
    if (topic) readTopic(topic);
  };
  const onRowClick = (r: TopicRow) => {
    const key = refKey(r);
    readTopic(r);
    setExpandedKey((prev) => (prev === key ? null : key));
    // the Industry row highlights the topic when it sits in the active group
    const node = tree.nodeByKey.get(key);
    if (node && activeSector?.industries.includes(node)) {
      nav.handleIndustryChange(node.industry_slug);
    }
  };

  // The panel follows the scoped list's first topic until the user picks
  // one. A scope change that leaves the focused topic behind (another L1
  // group, a Category without its kind) re-arms the follow, so the panel
  // never keeps reading a topic of a scope the user has left.
  useEffect(() => {
    const inScope = focusKey !== ""
      && (scopeKeys == null || scopeKeys.has(focusKey))
      && (kinds == null || (focus != null && kinds.includes(focus.topic_kind)));
    if (!inScope) followList.current = true;
  }, [scopeKeys, kinds, focusKey, focus]);
  useEffect(() => {
    if (!followList.current) return;
    const first = scopedTableRows[0];
    if (first == null) return;
    followList.current = false;
    setFocus(refOf(first));
  }, [scopedTableRows]);

  const seriesRows = useMemo<NewsTopicSeriesRow[]>(
    () => series.data?.rows ?? EMPTY_SERIES,
    [series.data],
  );
  const chartDates = useMemo<string[]>(
    () => seriesRows.map((r) => r.date),
    [seriesRows],
  );
  /** The chart's visible window → the date strip's axis (the shared
   *  visible-range reading of the chart kit). */
  const reportVisibleRange = useCallback(() => {
    setChartRange(readVisibleRange(topicChartRef.current, chartDates));
  }, [chartDates]);
  // Reported after every series rebuild (the chart wrapper has applied
  // the option by then — child effects run first) and on every zoom event.
  // The zoom event rides the chart's OWN onEvents binding: that one
  // follows the live instance through React StrictMode's dev remount of
  // the wrapper's effects, where a chart.on binding made in this
  // component's effect stays on the disposed first instance (this chart's
  // mount and its dates land in one commit — useVisibleRange.ts).
  useEffect(() => {
    reportVisibleRange();
  }, [reportVisibleRange]);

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
  const scopeLabel = activeSector ? `${activeSector.sector_label} (All)` : null;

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

  /** The date strip: one dot per trading day holding topics at the picked
   *  rung in scope. */
  const stripEvents = useMemo<DateEvent[]>(
    () => (calendar.data?.days ?? EMPTY_CALENDAR).map((d) => ({
      date: d.date,
      id: d.date, // the date string IS the selection id
      type: String(d.max_level),
      size: stripSize(d.n_topics),
      title: `${d.n_topics} topic${d.n_topics === 1 ? "" : "s"} at or above the picked rung`,
    })),
    [calendar.data],
  );
  // The strip has NO slider of its own — its visible window IS the topic
  // chart's window (null pins while the chart holds no series: the strip
  // falls back to the calendar's own range).
  const stripRange = hasSeries ? chartRange : null;

  /** A day on the topic chart pins the list's day. */
  const pin = useCallback((date: string) => {
    setPinnedDate(date === latestCovered ? null : date);
  }, [latestCovered]);
  /** A strip dot toggles: the viewed day's dot returns to the latest. */
  const pinFromStrip = useCallback((date: string) => {
    setPinnedDate((cur) => (cur === date || date === latestCovered ? null : date));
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
    // the time slider: the date strip re-windows with the chart
    datazoom: reportVisibleRange,
  }), [schedulePeek, clearPeek, reportVisibleRange]);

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
      subtitle={`News — what the news talked about each trading day, and by how much more than usual — each increment beside its underlying's same-day move; a same-day reading, not a forecast. Category picks the topic families (Industry / Market state / Theme) and the minimum rung of the trending list; Sector → Industry is the merged topic tree: the news classification's own groups, 未分类 for the keyword industries outside it, then the market-state and theme topics — chip counts are the articles that mentioned the topic's keywords. An L1 pick scopes the trending list; an Industry chip reads that topic in the panel. The topic chart's slider is the time control — the date strip above the list follows its window, a dot is a day with topics at the picked rung in scope, and clicking a dot (or a chart day) reads that day's list.`}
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
            underlying: {basisLabel(series.data?.underlying_basis ?? null)} · pick an
            Industry chip (or click a trending row) to read a topic here
          </Typography>
        </Box>
        <AnalysisSubChart
          caption={`1 · ${topicName ?? "Topic"} — presence ↔ underlying's same-day move`}
          note="bars: articles mentioning the topic's keywords against the trailing-60d baseline (dashed), colored by rung — gray none · gold elevated · orange burst · purple strong; line: the underlying's same-day return — a same-day reading, not a forecast; time slider here — it windows the date strip below; hover peeks a day, click pins it"
          option={topicOption}
          loading={series.loading}
          error={fail("the topic series")(series.error)}
          emptyText="Pick a trending topic below"
          height={280}
          aiAskTitle="Text — Trending Topics"
          aiAskSpec={null}
          onReady={(inst) => {
            topicChartRef.current = inst;
          }}
          onEvents={chartEvents}
          onCanvasClick={onCanvasClick}
        />
        <AnalysisSubChart
          caption={`2 · Evidence ladder — ${ladderScope === "topic" ? (topicName ?? "topic") : `all ${kindWord} topics`}`}
          note={`topic-days bucketed by the presence increment z over the topic's whole history: the mean absolute underlying move (bars) and how often the move reached ${Math.round(BIG_MOVE * 100)}% (line)`}
          option={ladderOption}
          loading={ladder.loading}
          error={fail("the evidence ladder")(ladder.error)}
          emptyText="No ladder for this scope yet"
          height={210}
          aiAskTitle="Text — Trending Topics"
          aiAskSpec={null}
          controls={(
            <ToggleButtonGroup
              exclusive
              size="small"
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
      </Paper>

      {/* ---- The trending list — the Sentiments pages' feed section: heading
            + readout, the date strip, then the list. ---- */}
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
      <DateEventStrip
        events={stripEvents}
        typeMeta={STRIP_TYPES}
        minDate={stripRange?.start ?? null}
        maxDate={stripRange?.end ?? null}
        selectedId={tableDate}
        onEventClick={(e) => pinFromStrip(e.date)}
        height={64}
        // the legend is the strip's color key — a chip per rung on it
        countNoun="days"
        emptyText={calendar.loading ? "Loading the day calendar…" : "No trading day holds a topic at the picked rung in this scope"}
      />
      {calendar.error && (
        <Typography variant="caption" color="error">
          {fail("the day calendar")(calendar.error)}
        </Typography>
      )}
      <Typography variant="caption" color="text.secondary" sx={{ display: "block", mb: 0.5 }}>
        date strip — a dot is a trading day with topics at the picked rung: its color the
        day&apos;s highest rung, its size the topic count; it follows the chart&apos;s time
        slider — click a dot to read that day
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
