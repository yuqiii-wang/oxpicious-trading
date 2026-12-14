/**
 * Live Data — Market Movements page (1st tab on /live).
 *
 * Per-5-min-tick % change vs previous trading day's close, decomposed to
 * industry + individual-index level. Data is populated by
 * python -m live.sec_alloc_live_attribution (Python) into
 * live.sec_alloc_live_attribution (per-tick values); industry identity and
 * the trading-amount weights are joined/computed at query time
 * (stats.sec_classification / stats.index_basic_stats / stats.cross_stats).
 *
 * Layout (three plots, reactive to clicks):
 *   • Top plot    — Benchmark intraday 5-min % line + per-industry SHADED
 *                   AREAS (industry_price_pct). Click anywhere on the
 *                   plot to pick a 5-min tick → drives the middle plot.
 *   • Middle plot — Bar chart of industry_price_pct at the selected tick
 *                   (ALL industries, sorted by signed value, green = +,
 *                   red = −). Click a bar → pick that industry → drives
 *                   the bottom plot.
 *   • Bottom plot — Bar chart of code_price_pct for the selected
 *                   industry's member indices at the selected tick (sorted
 *                   by signed value).
 *
 * Weighting toggle on the middle plot: "By Trading Amt" aggregates members
 * by their PREVIOUS trading day's trading amount (live.sec_alloc_live_
 * prev_ref weights via live.sec_alloc_live_attribution); "Equal" is the
 * plain member average. While the prev-date ref is not ready (only
 * fallback is_without_trading_amt rows exist), the By Trading Amt button
 * is DISABLED and Equal is rendered. No forced
 * "latest tick" attribution — the middle plot is reactive to the clicked
 * 5-min tick (anchored to latest_time on load AND re-anchored whenever a
 * refresh brings new data; the x-axis stays the static full-day range
 * 09:30–15:30 — no zoom/slider). A DATE SELECTOR in the control bar lists
 * every available date (raw intraday ∪ live tick dates, newest first);
 * picking a historical date freezes all fetches to that day and pauses the
 * 5-min live pipeline runs (selecting the newest entry returns to live
 * mode). Auto-refreshes every 5
 * minutes during Asia/Shanghai trading hours (09:30–11:30, 13:00–15:00);
 * the refresh is SILENT — charts stay mounted and identical payloads are
 * dropped, so only genuinely new data triggers a repaint. Each refresh
 * FIRST triggers one incremental run of the live pipeline
 * (python -m live.sec_alloc_live_attribution) via POST
 * /api/live-data/sec-alloc-live/run so the data never lags the raw bars.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Autocomplete,
  Box,
  Button,
  CircularProgress,
  Stack,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
} from "@mui/material";
import RefreshButton from "@/components/RefreshButton";
import { DateSelector } from "@/shared/components/date-selector";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import IndexPanel from "@/dataviz/features/index/IndexPanel";
import {
  fetchIntradayMovements,
  fetchIntradayMovementsBenchmarks,
  fetchIntradayMovementsDates,
  fetchIntradayMovementsPrevDayOhlc,
  fetchSecBaseline,
  fetchSecAllocLiveAttribution,
  fetchSecAllocLiveRunStatus,
  invalidateCacheForPrefix,
  runSecAllocLivePipeline,
  SEC_ALLOC_LIVE_REF_TAG,
  SEC_ALLOC_LIVE_REF_DL_TAG,
  SEC_ALLOC_LIVE_REF_BASE_TAG,
} from "@/lib/api-client";
import { formatFetchError } from "@/lib/api-client/_retry";
import type {
  IndexBundle,
  IntradayMovementsIndustryTick,
  IntradayMovementsResponse,
  PrevDayOhlcResponse,
  SecAllocLiveAttributionResponse,
} from "@shared/types";
import {
  buildMarketMovementsTopOption,
  buildIndustryBarsOption,
  buildMemberBarsOption,
  FULL_DAY_TICKS,
  type IndustryFilter,
} from "@/live/features/market-movements/marketMovementsOption";
import { resolvePrevDayBar } from "@/live/features/market-movements/prevDayOhlc";
import { isWithinTradingHours, fmtDate } from "@/shared/datetime";

/** One benchmark option in the dropdown. */
interface BenchmarkOption {
  benchmark_code: string;
  benchmark_name: string;
  is_broad_market: boolean | null;
}

const DEFAULT_BENCHMARK = "000300";
const AUTO_REFRESH_MS = 5 * 60_000; // 5 minutes

// Cheap change signature for the movements payload — JSON.stringify of the
// multi-MB member series on every refresh cycle is pure serialization
// waste. Structural identity (date, latest tick, series lengths) plus the
// LAST benchmark pct and the LAST member tick pct: the yday-ref rebuild
// rewrites tick values in place WITHOUT changing dates/lengths, and those
// two tail probes move with any prev-close-basis change.
function movementsSig(r: IntradayMovementsResponse): string {
  const b = r.benchmark_series;
  const m = r.member_series;
  return [
    r.date,
    r.latest_time,
    b.length,
    m.length,
    b.length ? b[b.length - 1].benchmark_price_pct : "",
    m.length ? m[m.length - 1].code_price_pct : "",
  ].join("|");
}

// The yday-ref chain's process-id tags — the remote spinner recovery poll
// watches all three (module-scope constant: static across renders).
const REF_CHAIN_TAGS = [
  SEC_ALLOC_LIVE_REF_TAG,
  SEC_ALLOC_LIVE_REF_DL_TAG,
  SEC_ALLOC_LIVE_REF_BASE_TAG,
] as const;

export default function LiveDataMarketMovementsPage() {
  const themeMode = useChartThemeMode();
  const [benchmarks, setBenchmarks] = useState<BenchmarkOption[]>([]);
  const [benchmarkCode, setBenchmarkCode] = useState<string>(DEFAULT_BENCHMARK);
  // Date selector: null = LATEST available date (server resolves it on every
  // fetch, so day rollover is picked up automatically). A concrete date
  // freezes the page on that historical day.
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  const [availableDates, setAvailableDates] = useState<string[]>([]);
  const [data, setData] = useState<IntradayMovementsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  // The SILENT-refresh half of `loading`: true while a NON-blocking fetch
  // (stale charts stay mounted — manual Refresh, 5-min auto-refresh, date
  // change) is in flight. Surfaced as the BaseChart corner spinner over the
  // still-painted charts — a refetch is never a silent reload.
  const [refreshing, setRefreshing] = useState(false);
  const [benchmarksLoading, setBenchmarksLoading] = useState(false);
  const [datesLoading, setDatesLoading] = useState(false);
  const [prevDayLoading, setPrevDayLoading] = useState(false);
  const [attrLoading, setAttrLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  // Mirror of `data` readable inside fetch effects without adding `data`
  // to their deps (keeps [benchmarkCode, refreshKey] as the only triggers).
  const dataRef = useRef<IntradayMovementsResponse | null>(null);
  // JSON signatures of the last APPLIED payload for each fetch. A 5-min
  // auto-refresh that returns IDENTICAL data is dropped here (no setState)
  // so a no-op cycle does not ripple fresh object identities through every
  // memo → chart option → ECharts setOption on the whole page.
  const lastDataSigRef = useRef<string | null>(null);
  const lastOhlcSigRef = useRef<string | null>(null);
  const lastAttrSigRef = useRef<string | null>(null);

  // Click-driven selection state.
  const [selectedTick, setSelectedTick] = useState<string>("");
  const [selectedIndustryId, setSelectedIndustryId] = useState<string | null>(null);
  // Industry/strategy filter for the middle and bottom plots.
  const [industryFilter, setIndustryFilter] = useState<IndustryFilter>("all");
  // No-benchmark mode: shows raw % vs prev close with a flat 0.0% baseline
  // instead of the selected benchmark line + relative shades. Entering this
  // mode forces attributionMode to "equal" and disables the "By Trading Amt"
  // toggle, since weighted comparison is meaningless against a zero line.
  const [noBenchmark, setNoBenchmark] = useState(false);
  // Weighting mode for the middle (Intraday Attribution) plot:
  //  • "amt"  — trading-amount-weighted (prev-day amounts, read-time weights)
  //  • "equal"— plain member average
  // "amt" is DISABLED when:
  //   - noBenchmark is true (zero-baseline mode — comparison is against 0%)
  //   - prev-day trading amounts are not computable (weighted_available
  //     === false — prev-day basic_stats lagging)
  const [attributionMode, setAttributionMode] = useState<"equal" | "amt">("equal");
  const [attribution, setAttribution] = useState<SecAllocLiveAttributionResponse | null>(null);
  // Clicked member index code (bottom plot bar click) → drives the IndexPanel
  // history chart below. Fetched on demand via fetchSecBaseline.
  const [selectedMemberCode, setSelectedMemberCode] = useState<string | null>(null);
  const [memberIndex, setMemberIndex] = useState<IndexBundle | null>(null);
  const [memberIndexLoading, setMemberIndexLoading] = useState(false);
  const [memberIndexError, setMemberIndexError] = useState<string | null>(null);
  // Raw prev-trading-day OHLC of the benchmark + every member index —
  // resolved client-side into the single prev-day OHLC bar on the top
  // plot (clicked member > clicked industry mean-of-% > benchmark).
  const [prevDayOhlc, setPrevDayOhlc] = useState<PrevDayOhlcResponse | null>(null);

  // Fetch benchmark list on mount.
  useEffect(() => {
    let cancelled = false;
    setBenchmarksLoading(true);
    fetchIntradayMovementsBenchmarks()
      .then((resp) => {
        if (cancelled) return;
        setBenchmarks(resp.benchmarks);
        if (
          resp.benchmarks.length > 0 &&
          !resp.benchmarks.some((b) => b.benchmark_code === DEFAULT_BENCHMARK)
        ) {
          // The dropdown is already restricted to the curated
          // benchmark_broadmarket industry (flagship broad-market indices),
          // so the first broad-market entry is the right default.
          const firstBroad = resp.benchmarks.find((b) => b.is_broad_market);
          setBenchmarkCode(
            firstBroad?.benchmark_code ?? resp.benchmarks[0].benchmark_code,
          );
        }
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setBenchmarksLoading(false);
      });
    return () => { cancelled = true; };
  }, []);

  // "Latest" view = no explicit date picked (or the picked one IS the newest
  // roster entry). In that mode fetches pass date=null so the SERVER
  // re-resolves the newest date on every fetch/refresh (day rollover-safe),
  // and the 5-min auto-refresh + pipeline run are allowed. A historical
  // date freezes all fetches to that exact day and skips the pipeline run.
  const isLatestView = selectedDate === null || selectedDate === availableDates[0];
  const fetchDate = isLatestView ? null : selectedDate;
  const isLatestViewRef = useRef(isLatestView);
  isLatestViewRef.current = isLatestView;

  // Fetch intraday movements on mount, on benchmark/date change, on refresh.
  // SILENT refresh (with a visible signal): the blocking spinner (which
  // unmounts the charts) only happens when there is nothing to paint yet
  // (first load) or the benchmark switched. The 5-min auto-refresh, manual
  // Refresh and date change keep the current charts mounted and swap the new
  // payload in-place when it arrives — `refreshing` shows the corner spinner
  // over the still-painted charts so the refetch is never silent, while no
  // component on the page flickers or remounts.
  useEffect(() => {
    if (!benchmarkCode) {
      dataRef.current = null;
      lastDataSigRef.current = null;
      setData(null);
      return;
    }
    let cancelled = false;
    const needsBlockingLoad =
      dataRef.current === null || dataRef.current.benchmark_code !== benchmarkCode;
    if (needsBlockingLoad) setLoading(true);
    else setRefreshing(true);
    setError(null);
    fetchIntradayMovements(benchmarkCode, fetchDate)
      .then((resp) => {
        if (cancelled) return;
        // Drop identical payloads (e.g. refresh fired but the pipeline has
        // not appended any new tick yet) — no state update, no rerender.
        const sig = movementsSig(resp);
        if (sig !== lastDataSigRef.current) {
          lastDataSigRef.current = sig;
          dataRef.current = resp;
          setData(resp);
          // Anchor the selected tick at the LATEST time on load and on
          // every refresh that brings NEW data (identical payloads are
          // dropped above, so a manual click survives no-op cycles).
          // The markLine on the top plot, the middle/bottom bar plots and
          // the attribution fetch all re-key off this tick.
          setSelectedTick(resp.latest_time);
        }
        setLoading(false);
        setRefreshing(false);
      })
      .catch((e: Error) => {
        if (cancelled) return;
        setError(formatFetchError(e));
        setLoading(false);
        setRefreshing(false);
      });
    return () => { cancelled = true; };
  }, [benchmarkCode, fetchDate, refreshKey]);

  // Reset the industry drill-down + date selection when the benchmark
  // changes — the new benchmark may not cover the previously clicked
  // industry, and its date roster differs (backfill gaps). The bottom plot
  // should be empty until an industry bar is clicked, and the page returns
  // to the LATEST date of the new benchmark.
  useEffect(() => {
    setSelectedIndustryId(null);
    setSelectedMemberCode(null);
    setSelectedDate(null);
    setAvailableDates([]);
  }, [benchmarkCode]);

  // Fetch the date roster (raw intraday dates UNION live tick dates, newest
  // first) for the selected benchmark — drives the date selector dropdown.
  useEffect(() => {
    let cancelled = false;
    setDatesLoading(true);
    fetchIntradayMovementsDates(benchmarkCode)
      .then((resp) => {
        if (!cancelled) setAvailableDates(resp.dates);
      })
      .catch(() => {
        if (!cancelled) setAvailableDates([]);
      })
      .finally(() => {
        if (!cancelled) setDatesLoading(false);
      });
    return () => { cancelled = true; };
  }, [benchmarkCode]);

  // Fetch the raw prev-trading-day OHLC of the benchmark + all member
  // indices (same date resolution as the intraday payload — date=null picks
  // the latest for the benchmark on both endpoints). Refetches on
  // benchmark/date change and on every refresh cycle.
  useEffect(() => {
    if (!benchmarkCode) {
      lastOhlcSigRef.current = null;
      setPrevDayOhlc(null);
      return;
    }
    let cancelled = false;
    setPrevDayLoading(true);
    fetchIntradayMovementsPrevDayOhlc(benchmarkCode, fetchDate)
      .then((resp) => {
        if (cancelled) return;
        // Signature guard — skip setState on identical payloads so the
        // prev-day bar memo (and the top option that depends on it) keeps
        // its identity across no-op refresh cycles.
        const sig = JSON.stringify(resp);
        if (sig === lastOhlcSigRef.current) return;
        lastOhlcSigRef.current = sig;
        setPrevDayOhlc(resp);
      })
      .catch(() => {
        if (!cancelled) setPrevDayOhlc(null);
      })
      .finally(() => {
        if (!cancelled) setPrevDayLoading(false);
      });
    return () => { cancelled = true; };
  }, [benchmarkCode, fetchDate, refreshKey]);

  // Fetch live attribution aggregates (weighted/equal per industry) for the
  // selected tick. Refetches on benchmark/date/tick change and on every
  // refresh cycle (the 5-min pipeline run may have appended new ticks or
  // built the ref since the last fetch).
  useEffect(() => {
    if (!benchmarkCode || !data?.date || !selectedTick) {
      lastAttrSigRef.current = null;
      setAttribution(null);
      return;
    }
    let cancelled = false;
    setAttrLoading(true);
    fetchSecAllocLiveAttribution(benchmarkCode, data.date, selectedTick)
      .then((resp) => {
        if (cancelled) return;
        // Signature guard — skip setState on identical payloads (see
        // lastDataSigRef above).
        const sig = JSON.stringify(resp);
        if (sig === lastAttrSigRef.current) return;
        lastAttrSigRef.current = sig;
        setAttribution(resp);
      })
      .catch(() => {
        if (!cancelled) setAttribution(null);
      })
      .finally(() => {
        if (!cancelled) setAttrLoading(false);
      });
    return () => { cancelled = true; };
  }, [benchmarkCode, data?.date, selectedTick, refreshKey]);

  // Refresh flow: FIRST invalidate caches and refetch so the page paints
  // the CURRENT DB state immediately (never stalled behind a slow pipeline
  // run — e.g. the first-of-day heavy ref pass), THEN trigger one
  // incremental run of the live pipeline (`python -m
  //  live.sec_alloc_live_attribution` via POST /api/live-data/sec-alloc-
  //  live/run — heavy prev-date ref built once per date and skipped when
  //  present, light 5-min ticks appended for new bars only; in-flight
  //  guard on the server prevents overlapping spawns), and refetch AGAIN
  // when it finishes so whatever it just appended shows up right away.
  // Runs before every 5-min auto-refresh (trading hours) and every manual
  // Refresh click. The App-root useSecAllocLivePipeline() hook also fires
  // the pipeline every 5 min on any route — extra fires are harmless
  // (server-side in-flight guard + PK upserts).
  const triggerRefresh = useCallback(async () => {
    invalidateCacheForPrefix("/api/live-data/intraday-movements");
    invalidateCacheForPrefix("/api/live-data/sec-alloc-live/attribution");
    setRefreshKey((k) => k + 1);
    // Historical-date view: the pipeline appends LIVE ticks for the newest
    // date only — running it for a frozen historical day is pointless.
    if (isLatestViewRef.current) {
      await runSecAllocLivePipeline();
    }
    invalidateCacheForPrefix("/api/live-data/intraday-movements");
    invalidateCacheForPrefix("/api/live-data/sec-alloc-live/attribution");
    setRefreshKey((k) => k + 1);
  }, []);

  // Auto-refresh every 5 minutes, but only during Asia/Shanghai trading
  // hours AND while viewing the LATEST date (a frozen historical day must
  // not trigger pipeline runs). Re-checks on every fire so the interval can
  // stay armed outside trading hours without doing unnecessary work.
  useEffect(() => {
    const timer = setInterval(() => {
      if (isWithinTradingHours() && isLatestViewRef.current) void triggerRefresh();
    }, AUTO_REFRESH_MS);
    return () => clearInterval(timer);
  }, [triggerRefresh]);

  const handleRefresh = useCallback(() => { void triggerRefresh(); }, [triggerRefresh]);

  // ---- Yday Ref (heavy prev-day reference) manual build -----------------
  // Runs the FULL chain server-side (deduped by process-id-tag across all
  // phases — a second click / page refresh / second tab while ANY phase
  // runs resolves immediately with already_running):
  //   1. downloads.index.csindex.quote --ensure-prev-trading-day —
  //      targeted: codes whose local CSVs already contain the prev
  //      trading day are skipped entirely; only laggards fetch.
  //   2. builds.index.daily --refresh-estimated-days 10 — rebuild
  //      recent ESTIMATED daily rows from the fresh CSVs so prev-day
  //      OHLC is real (own process-id-tag …:ref:base).
  //   3. live.sec_alloc_live_attribution --mode ref --rebuild-latest-date
  //      — invalidate this date's tick rows (may have been computed from
  //      stale/estimated closes), then rebuild daily-close-basis
  //      (weighted) tick rows with prev closes computed at tick time from
  //      stats.index_basic_stats.
  // May take minutes on the first run of a date → spinner via
  // handleBuildRef while in flight, and via the status poll below after a
  // page refresh, then invalidate + refetch so weighted aggregates and
  // the prev-day OHLC bar appear.
  const [refRunning, setRefRunning] = useState(false);
  const [refMessage, setRefMessage] = useState<string | null>(null);
  const handleBuildRef = useCallback(async () => {
    if (refRunning) return;
    setRefRunning(true);
    setRefMessage(null);
    try {
      const resp = await runSecAllocLivePipeline("ref", SEC_ALLOC_LIVE_REF_TAG);
      if (resp.already_running) {
        setRefMessage("Yday ref process already running — waiting for it to finish…");
      } else if (resp.success) {
        setRefMessage("Yday ref built.");
      } else {
        setRefMessage(`Yday ref failed: ${resp.stderr_tail ?? "unknown error"}`);
      }
    } finally {
      setRefRunning(false);
      invalidateCacheForPrefix("/api/live-data/intraday-movements");
      invalidateCacheForPrefix("/api/live-data/sec-alloc-live/attribution");
      setRefreshKey((k) => k + 1);
    }
  }, [refRunning]);

  // Remote-ref spinner recovery: poll ALL chain tags (CSV downloads,
  // baseline rebuild, ref process) on mount, then adaptively — every 5s
  // while a chain process is (or was just) running so the spinner state
  // tracks it closely, every 30s when idle (an idle poll only guards a
  // chain started in ANOTHER tab/window, which does not need second-level
  // pickup — 5s forever was 12 status requests/minute for nothing). A page
  // refresh during ANY phase of the chain puts the button straight back
  // into spinning + notified state, and the plots refresh when the whole
  // chain finishes.
  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let wasRunning = false;
    let delayMs = 5_000;
    const poll = async () => {
      try {
        const status = await fetchSecAllocLiveRunStatus([...REF_CHAIN_TAGS]);
        if (cancelled) return;
        const running = REF_CHAIN_TAGS.some((t) => status[t] === true);
        if (running) {
          wasRunning = true;
          delayMs = 5_000;
          setRefRunning(true);
          setRefMessage("Yday ref chain already running — waiting for it to finish…");
        } else if (wasRunning) {
          // Remote process just finished → clear spinner + refetch.
          wasRunning = false;
          delayMs = 5_000;
          setRefRunning(false);
          setRefMessage("Yday ref finished — refreshed.");
          invalidateCacheForPrefix("/api/live-data/intraday-movements");
          invalidateCacheForPrefix("/api/live-data/sec-alloc-live/attribution");
          setRefreshKey((k) => k + 1);
        } else {
          delayMs = 30_000;
        }
      } catch {
        /* status poll is best-effort */
      }
      if (!cancelled) timer = setTimeout(poll, delayMs);
    };
    void poll();
    return () => { cancelled = true; clearTimeout(timer); };
  }, []);

  // ---- Prev-day OHLC bar resolution ----------------------------------------
  // Resolve the ACTIVE prev-day OHLC bar (rendered at the prepended x
  // category 0 on the top plot) by selection hierarchy: clicked member
  // index > clicked industry (equal-weight mean-of-%) > benchmark default.
  const industryLabelById = useMemo(
    () =>
      new Map(
        (data?.industries ?? []).map((i) => [i.industry_id, i.industry_label]),
      ),
    [data],
  );
  const prevDayBar = useMemo(
    () =>
      resolvePrevDayBar(prevDayOhlc, {
        benchmarkName: data?.benchmark_name ?? benchmarkCode,
        selectedMemberCode,
        selectedIndustryId,
        industryLabelById,
      }),
    [
      prevDayOhlc,
      data?.benchmark_name,
      benchmarkCode,
      selectedMemberCode,
      selectedIndustryId,
      industryLabelById,
    ],
  );

  // ---- Click handlers ------------------------------------------------------
  // Top plot: any click inside the grid → pick the nearest 5-min tick.
  // The x-axis is frozen to the full trading-day tick range (FULL_DAY_TICKS)
  // with ONE prepended prev-day OHLC category at index 0 (when a prev-day
  // bar is shown), so clicks on that slot are ignored and the remaining
  // dataIndex maps to FULL_DAY_TICKS with an offset of 1.
  const handleTopCanvasClick = useCallback(
    (dataIndex: number) => {
      const offset = prevDayBar ? 1 : 0;
      if (offset > 0 && dataIndex === 0) return;
      const tick = FULL_DAY_TICKS[dataIndex - offset];
      if (tick) setSelectedTick(tick);
    },
    [prevDayBar],
  );

  // Middle plot: click a bar → pick that industry.
  const handleIndustryClick = useCallback((params: unknown) => {
    const p = params as { data?: { industry_id?: string } };
    const ind = p.data?.industry_id;
    if (ind) {
      setSelectedIndustryId(ind);
      setSelectedMemberCode(null);
    }
  }, []);

  // Bottom plot: click a member bar → pick that index code → fetch its full
  // baseline (OHLC + MAs + trading_amount + PE) and render an IndexPanel
  // history chart below (same plot as the /dataviz/index page).
  // The industry selection is KEPT — the bottom plot needs it to stay
  // mounted; the prev-day bar / top-plot highlight already prefer the
  // clicked member over the industry when both are set.
  const handleMemberClick = useCallback((params: unknown) => {
    const p = params as { data?: { code?: string } };
    const code = p.data?.code;
    if (code) setSelectedMemberCode(code);
  }, []);

  // Fetch the IndexBundle for the clicked member index code through the
  // shared per-code baseline endpoint (rows: OHLC, MAs, trading_amount, PE,
  // has_intraday_5mins) — the same path every other code-trend consumer
  // uses (useSecBaselineBundle, CodeTrendChart, MarketTrendChart).
  useEffect(() => {
    if (!selectedMemberCode) {
      setMemberIndex(null);
      setMemberIndexError(null);
      return;
    }
    let cancelled = false;
    setMemberIndexLoading(true);
    setMemberIndexError(null);
    fetchSecBaseline("index", selectedMemberCode)
      .then((resp) => {
        if (cancelled) return;
        setMemberIndex(resp.bundle as IndexBundle | null);
        setMemberIndexLoading(false);
      })
      .catch((e: Error) => {
        if (cancelled) return;
        setMemberIndexError(e.message);
        setMemberIndexLoading(false);
      });
    return () => { cancelled = true; };
  }, [selectedMemberCode]);

  // Memoized IndexPanel ELEMENT — React bails out of re-rendering a subtree
  // when the element reference is unchanged, so the (heavy) member history
  // panel (its own charts + internal state) only re-renders when the member
  // bundle changes — never on 5-min auto-refresh cycles or other unrelated
  // page state updates. Theme is resolved reactively INSIDE IndexPanel.
  const memberPanel = useMemo(
    () => (memberIndex ? <IndexPanel index={memberIndex} /> : null),
    [memberIndex],
  );

  // ---- Chart options -------------------------------------------------------
  const topOption = useMemo(
    () => (data ? buildMarketMovementsTopOption(data, selectedTick, themeMode, noBenchmark, prevDayBar, selectedIndustryId, selectedMemberCode) : null),
    [data, selectedTick, themeMode, noBenchmark, prevDayBar, selectedIndustryId, selectedMemberCode],
  );

  // Weighted mode is effective only while the prev-day weights are
  // computable AND we are NOT in no-benchmark mode (which forces
  // zero-baseline equal).
  const weightedAvailable = attribution?.weighted_available === true;
  const effectiveAttributionMode: "equal" | "amt" =
    noBenchmark
      ? "equal"
      : attributionMode === "amt" && weightedAvailable
        ? "amt"
        : "equal";

  // In "amt" mode the middle plot renders the trading-amount-weighted
  // per-industry aggregates (from the live schema tables) instead of the
  // equal-weighted analysis-table values. We only override the rows the
  // middle builder reads (industry_series at the selected tick).
  const middleData = useMemo(() => {
    if (!data) return null;
    if (effectiveAttributionMode !== "amt" || !attribution || !selectedTick) {
      return data;
    }
    const labelById = new Map(
      data.industries.map((i) => [i.industry_id, i.industry_label]),
    );
    const rows: IntradayMovementsIndustryTick[] = attribution.industries
      .filter((r) => r.weighted_pct != null)
      .map((r) => ({
        time: selectedTick,
        industry_id: r.industry_id,
        industry_label: labelById.get(r.industry_id) ?? r.industry_id,
        is_strategy: r.is_strategy,
        industry_price_pct: r.weighted_pct,
        industry_price_pct_vs_benchmark: null,
      }));
    return { ...data, industry_series: rows };
  }, [data, attribution, effectiveAttributionMode, selectedTick]);

  const middleOption = useMemo(
    () =>
      middleData && selectedTick
        ? buildIndustryBarsOption(middleData, selectedTick, themeMode, industryFilter)
        : null,
    [middleData, selectedTick, themeMode, industryFilter],
  );
  const bottomOption = useMemo(
    () =>
      data && selectedTick && selectedIndustryId
        ? buildMemberBarsOption(data, selectedTick, selectedIndustryId, themeMode)
        : null,
    [data, selectedTick, selectedIndustryId, themeMode],
  );

  // ---- Subtitles -----------------------------------------------------------
  const selectedIndustryLabel = useMemo(() => {
    if (!data || !selectedIndustryId) return null;
    const ind = data.industries.find((i) => i.industry_id === selectedIndustryId);
    return ind?.industry_label ?? selectedIndustryId;
  }, [data, selectedIndustryId]);

  const topSubtitle = data
    ? (noBenchmark
        ? `No Benchmark (0.0%) · ${fmtDate(data.date)} ${data.latest_time}`
        : `${data.benchmark_name} (${data.benchmark_code}) · ${fmtDate(data.date)} ${data.latest_time}`) +
      (prevDayBar ? ` · prev-day OHLC: ${prevDayBar.label}` : "") +
      (selectedTick && selectedTick !== data.latest_time
        ? ` · selected tick ${selectedTick}`
        : "")
    : "Select a benchmark to see intraday market movements";

  const middleSubtitle = data && selectedTick
    ? `Tick ${selectedTick} · ${industryFilter === "all" ? "ALL" : industryFilter === "industry" ? "Industries" : "Strategies"} · ${
        effectiveAttributionMode === "amt"
          ? "weighted by prev-day trading amt"
          : weightedAvailable
            ? "equal-weighted"
            : "equal-weighted (prev-day trading-amt weights not ready)"
      } · green = +, red = − · click a bar to drill into its member indices` +
      (noBenchmark ? " · no-benchmark mode" : "")
    : "Click anywhere on the top plot to pick a 5-min tick";

  const bottomSubtitle = data && selectedTick && selectedIndustryLabel
    ? `Tick ${selectedTick} · ${selectedIndustryLabel} member indices`
    : "";

  const selectedBenchmark = benchmarks.find((b) => b.benchmark_code === benchmarkCode);

  const hasBars = !!data && data.benchmark_series.length > 0;

  // Industry vs Strategy toggle — placed as ChartCard action.
  const industryFilterToggle = (
    <ToggleButtonGroup
      size="small"
      exclusive
      value={industryFilter}
      onChange={(_, v: IndustryFilter | null) => {
        if (v) setIndustryFilter(v);
      }}
      sx={{ height: 22 }}
    >
      <ToggleButton value="all" sx={{ px: 1, py: 0.25, fontSize: "0.7rem" }}>
        All
      </ToggleButton>
      <ToggleButton value="industry" sx={{ px: 1, py: 0.25, fontSize: "0.7rem" }}>
        Industry
      </ToggleButton>
      <ToggleButton value="strategy" sx={{ px: 1, py: 0.25, fontSize: "0.7rem" }}>
        Strategy
      </ToggleButton>
    </ToggleButtonGroup>
  );

  // Weighting toggle (By Trading Amt / Equal) for the middle plot. "By
  // Trading Amt" is DISABLED while the prev-date trading-amount reference
  // is not ready for the current benchmark+date (only fallback
  // is_without_trading_amt rows exist — e.g. basic_stats lagging or the
  // heavy ref pass still running under the advisory lock).
  const weightingToggle = (
    <ToggleButtonGroup
      size="small"
      exclusive
      value={effectiveAttributionMode}
      onChange={(_, v: "equal" | "amt" | null) => {
        if (v) setAttributionMode(v);
      }}
      sx={{ height: 22 }}
    >
      <ToggleButton value="equal" sx={{ px: 1, py: 0.25, fontSize: "0.7rem" }}>
        Equal
      </ToggleButton>
      <ToggleButton
        value="amt"
        disabled={noBenchmark || !weightedAvailable}
        sx={{ px: 1, py: 0.25, fontSize: "0.7rem" }}
      >
        By Trading Amt
      </ToggleButton>
    </ToggleButtonGroup>
  );

  return (
    <Stack spacing={2}>
      {/* Control bar: benchmark dropdown + No Benchmark toggle + refresh */}
      <Stack
        direction="row"
        spacing={2}
        alignItems="center"
        flexWrap="wrap"
        useFlexGap
      >
        <Autocomplete
          size="small"
          sx={{ minWidth: 240 }}
          options={benchmarks}
          loading={benchmarksLoading}
          loadingText="Loading benchmarks…"
          getOptionLabel={(b) =>
            `${b.benchmark_name} (${b.benchmark_code})${b.is_broad_market ? " ★" : ""}`
          }
          isOptionEqualToValue={(a, b) => a.benchmark_code === b.benchmark_code}
          value={selectedBenchmark ?? null}
          onChange={(_e, v) => {
            if (v) setBenchmarkCode(v.benchmark_code);
          }}
          disabled={noBenchmark}
          renderInput={(params) => (
            <TextField
              {...params}
              label={noBenchmark ? "Benchmark (disabled — No Benchmark mode)" : "Benchmark (broad-market only ★)"}
              variant="outlined"
              size="small"
            />
          )}
        />
        {benchmarksLoading && <CircularProgress size={16} />}
        <DateSelector
          dates={availableDates}
          value={selectedDate}
          defaultDate={availableDates[0]}
          label={
            isLatestView
              ? "Date (latest)"
              : "Date (historical — live refresh paused)"
          }
          onChange={(v) => setSelectedDate(v)}
        />
        {datesLoading && <CircularProgress size={16} />}
        <ToggleButtonGroup
          size="small"
          exclusive
          value={noBenchmark ? "none" : "bench"}
          onChange={(_, v: "bench" | "none" | null) => {
            if (v) {
              const isNoBench = v === "none";
              setNoBenchmark(isNoBench);
              if (isNoBench) setAttributionMode("equal");
            }
          }}
          sx={{ height: 32 }}
        >
          <ToggleButton value="bench" sx={{ px: 1.5, fontSize: "0.75rem" }}>
            Benchmark
          </ToggleButton>
          <ToggleButton value="none" sx={{ px: 1.5, fontSize: "0.75rem" }}>
            No Benchmark
          </ToggleButton>
        </ToggleButtonGroup>
        <RefreshButton onClick={handleRefresh} />
      </Stack>

      {/* Top plot: Benchmark % line + per-industry shaded areas.
          States map onto BaseChart: blocking first load / benchmark switch →
          full spinner (option nulled); silent 5-min refresh / date change →
          chart stays mounted with the `refreshing` corner spinner over it.
          The error Alert lives in the children slot (NOT the error
          prop) on purpose — a failed SILENT refresh keeps the last painted
          data visible; the alert banner is the only visible change. */}
      <BaseChart
        title={noBenchmark
          ? "Market Movements — 0.0% Baseline & Per-Industry Shades"
          : "Market Movements — Benchmark % & Per-Industry Shades"}
        subtitle={refRunning
          ? "Building yday ref (daily-close-basis weighted ticks) — equal-weight ticks keep flowing..."
          : refMessage
            ? `${topSubtitle} · ${refMessage}`
            : topSubtitle}
        headerAction={(
          <Button
            size="small"
            variant="outlined"
            disabled={refRunning || !isLatestView}
            onClick={() => { void handleBuildRef(); }}
            startIcon={refRunning ? <CircularProgress size={12} /> : null}
            sx={{ height: 26, minWidth: 0, px: 1, fontSize: "0.7rem" }}
            title={isLatestView
              ? "Runs the full yday-ref chain: (1) targeted downloads — only codes whose CSVs lack the prev trading day are fetched; (2) builds.index.daily --refresh-estimated-days — rebuild estimated daily rows; (3) live.sec_alloc_live_attribution --mode ref — invalidate this date's ticks and rebuild daily-close-basis weighted tick rows. Deduped by process-id-tag. The 5-min equal-weight refresh runs independently."
              : "Only available on the latest date — switch the date selector back to the newest entry."}
          >
            {refRunning ? "Building Yday Ref…" : "Build Yday Ref"}
          </Button>
        )}
        height={460}
        option={loading ? null : hasBars ? topOption : null}
        loading={loading || refreshing || prevDayLoading}
        emptyText={
          data && data.benchmark_series.length === 0
            ? `No intraday bars for benchmark ${benchmarkCode} on ${fmtDate(data.date)}.`
            : "No data"
        }
        onCanvasClick={handleTopCanvasClick}
      >
        {error && (
          <Alert severity="error" sx={{ py: 0.5 }}>
            Failed to load intraday movements: {error}
          </Alert>
        )}
      </BaseChart>

      {/* Middle plot: ALL industries at selected tick */}
      <BaseChart
        title="Intraday Attribution — All Industries at Selected Tick"
        subtitle={middleSubtitle}
        headerAction={(
          <Stack direction="row" spacing={1} alignItems="center">
            {weightingToggle}
            {industryFilterToggle}
          </Stack>
        )}
        height={320}
        option={loading ? null : middleOption}
        loading={loading || refreshing || attrLoading}
        emptyText="Click anywhere on the top plot to pick a 5-min tick."
        onEvents={{ click: handleIndustryClick }}
      />

      {/* Bottom plot: member indices for clicked industry at selected tick.
          Click a bar → fetch that index's full baseline (OHLC + MAs +
          trading_amount + PE) and render an IndexPanel history chart below. */}
      <BaseChart
        title="Member Indices — Selected Industry at Selected Tick"
        subtitle={
          bottomSubtitle
            ? `${bottomSubtitle} · click a bar to see its full price history`
            : ""
        }
        height={320}
        option={loading ? null : bottomOption}
        loading={loading || refreshing || attrLoading}
        emptyText={
          selectedTick
            ? "Click an industry bar above to see its member indices."
            : "Click anywhere on the top plot to pick a 5-min tick."
        }
        onEvents={{ click: handleMemberClick }}
      />

      {/* Index history chart for the clicked member index — same plot as
          /dataviz/index (OHLC + MA5/MA20/MA60/MA120 + Trading Amt +
          PE, with dataZoom and intraday 5-min expansion on date click). */}
      {selectedMemberCode && (
        <>
          {memberIndexLoading && (
            <Box sx={{ display: "flex", justifyContent: "center", py: 3 }}>
              <CircularProgress size={28} />
            </Box>
          )}
          {memberIndexError && (
            <Alert severity="error" sx={{ py: 0.5 }}>
              Failed to load index history for {selectedMemberCode}: {memberIndexError}
            </Alert>
          )}
          {!memberIndexLoading && !memberIndexError &&
            (memberPanel ?? (
              <Alert severity="info" sx={{ py: 0.5 }}>
                No daily history rows for index {selectedMemberCode} — nothing
                to plot.
              </Alert>
            ))}
        </>
      )}
    </Stack>
  );
}
