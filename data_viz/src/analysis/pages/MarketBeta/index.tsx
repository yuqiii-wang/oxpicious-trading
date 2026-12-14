/**
 * Market Beta analysis page (default export).
 *
 * FOUR top-level views (2026-12-12 consolidation of the former seven —
 * ETF contribution / stock attribution folded into Attribution, market
 * trend / participation folded into Market, per-index PerfAttr folded in
 * as Attribution's 4th tab):
 *
 *   Beta & Excess (default) — the page's namesake market-model view: rolling
 *   OLS β, full-window β/α/R²/capture/TE stats, the rebased-vs-benchmark /
 *   cumulative-excess chart and the daily-return scatter (BetaView).
 *
 *   Industry Correlation — the multi-line member close chart (rebased to 100
 *   at the visible window start) + PE / trading-amount sub-plots + pairwise
 *   correlation. Its chart fetch is BATCHED (one request per selection).
 *
 *   Attribution — sub-tabs: Shared-weight (benchmark price + shades +
 *   per-industry attribution bars), ETF contribution, Stock distribution,
 *   Per-index PerfAttr (paginated PerfAttrPanel cards).
 *
 *   Market — sub-tabs: Trend & Hypes (4 broad indices + Hypes & Drains) and
 *   Participation (whole-market turnover / breadth).
 *
 * Fetching is VIEW-SCOPED: the (batched) member chart fetch only runs for
 * the views that consume it (Industry Correlation + the PerfAttr tab), the
 * beta series only for Beta & Excess, and the Market / Attribution
 * components self-fetch on mount — no view warms another view's data.
 *
 * The member-index chart rebases lines to 100 at the start of the displayed
 * (zoom) window; the server-precomputed MEAN/±1σ overlay stays anchored at
 * history start. COMPOSITION-ONLY: the API only returns indices with at
 * least one stats.sec_composition snapshot.
 *
 * Built on the shared analysis nav kit (@/shared/components/sec-nav):
 *   • SecNavShell — header (sec_type toggle + CodeSearchBar rendered
 *     DISABLED — this page is index-only with no code search — plus Refresh)
 *     + loading/error + page content
 *   • SecClassificationNavMulti (navSlot) — the shared MULTI-SELECT preset
 *     over SecClassificationNav: multi-select L2 industries (across sectors),
 *     multi-select L3 index codes, and non-exclusive LEFT/RIGHT columns so
 *     industry + strategy selections merge into one view.
 */
import { useDocs } from "@/shared/docs";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Autocomplete,
  Box,
  CircularProgress,
  Stack,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
} from "@mui/material";
import { SecNavShell, useSecNav } from "@/shared/components/sec-nav";
import SecClassificationNav from "@/shared/components/sec-classification/SecClassificationNav";
import {
  fetchMarketBetaThemes,
  fetchMarketBetaCharts,
  fetchMarketBetaChartByCode,
  fetchMarketBetaBenchmarks,
  fetchIndustryAttributionBenchmarks,
  fetchMarketBetaStrategyThemes,
  invalidateCacheForPrefix,
} from "@/lib/api-client";
import type {
  MarketBetaIndustryChart,
  MarketBetaIndex,
  IndustryAttributionBenchmarkEntry,
} from "@shared/types";
import { MarketBetaPlot } from "./MarketBetaPlot";
import { BenchmarkPriceChart } from "./BenchmarkPriceChart";
import { IndustryBenchmarkAttributionChart } from "./IndustryBenchmarkAttributionChart";
import { IndustryEtfPriceChart } from "./IndustryEtfPriceChart";
import { IndustryEtfContributionChart } from "./IndustryEtfContributionChart";
import { MarketTrendChart } from "./MarketTrendChart";
import { IndexAllocationView } from "./IndexAllocationView";
import { StockAttributionView } from "./StockAttributionView";
import { MarketParticipationChart } from "./MarketParticipationChart";
import { BetaView } from "./BetaView";
import type { MergedChartData } from "./types";

/** Top-level views (see the module docstring). */
type ViewMode = "beta" | "correlation" | "attribution" | "market";
/** Attribution view's sub-tabs. */
type AttributionTab = "shared" | "etf" | "stock" | "perf";
/** Market view's sub-tabs. */
type MarketTab = "trend" | "participation";

/** Nav trees endpoints (index-only — market beta merges member indices). */
const THEMES_SOURCES = {
  index: {
    themes: (exchange: string | null) => fetchMarketBetaThemes(exchange),
    strategyThemes: (exchange: string | null) => fetchMarketBetaStrategyThemes(exchange),
  },
};

export default function MarketBetaPage() {
  // Shared nav: trees loading + exchange filter + sector/strategy selection.
  // Non-exclusive selection: the LEFT (sector/industry) and RIGHT (strategy/theme)
  // columns can be active simultaneously — both contribute to the merged plot.
  // The sec_type toggle and code search are rendered DISABLED in the shell
  // (index-only page, no code search in the multi-select model).
  const nav = useSecNav({
    themesSources: THEMES_SOURCES,
    defaultSecType: "index",
    dataLabel: "market-beta",
    selection: "multi",
    pick: "both",
    onInvalidateCache: () => {
      invalidateCacheForPrefix("/api/analysis/market-beta/");
      invalidateCacheForPrefix("/api/analysis/industry-correlations");
      invalidateCacheForPrefix("/api/analysis/industry-benchmark-attribution");
      invalidateCacheForPrefix("/api/analysis/industry-attribution");
      invalidateCacheForPrefix("/api/analysis/industry-etf-contribution");
      invalidateCacheForPrefix("/api/analysis/industry-stock-attribution");
      // The PerfAttr tab fetches per-code attribution + charts from the
      // perf-attr endpoints — invalidate those too so Refresh covers all tabs.
      invalidateCacheForPrefix("/api/analysis/perf-attr/");
    },
  });

  // Multi-select state (page-local — the shared nav's selection model is
  // single-select): multi industries + multi L3 index codes.
  // Multi-select industries: list of selected industry slugs. Persists across
  // sector switches so the user can pick industries from multiple sectors.
  const [selectedIndustrySlugs, setSelectedIndustrySlugs] = useState<string[]>([]);
  // L3 security-level selection: a list of selected index codes. When non-
  // empty, the chart narrows to show ONLY these individual index codes
  // (filtering on top of the multi-industry view). Cleared by clicking the
  // "All" chip in the L3 row or by switching industry. Multi-select: tick
  // multiple L3 chips (across the picked industries) to merge specific
  // member indices into one plot.
  const [selectedItemCodes, setSelectedItemCodes] = useState<string[]>([]);

  const [chartDataList, setChartDataList] = useState<MarketBetaIndustryChart[]>([]);
  const [chartLoading, setChartLoading] = useState(false);
  const [chartError, setChartError] = useState<string | null>(null);

  // Top-level view mode toggle (default: the page's namesake beta view).
  const [view, setView] = useState<ViewMode>("beta");
  // Sub-tabs.
  const [attrTab, setAttrTab] = useState<AttributionTab>("shared");
  const [marketTab, setMarketTab] = useState<MarketTab>("trend");

  // Benchmark dropdown list (shared by the Beta & Attribution views;
  // fetched once per refresh cycle when either is active).
  const [attributionBenchmarks, setAttributionBenchmarks] = useState<IndustryAttributionBenchmarkEntry[]>([]);
  // The fetch can take tens of seconds on a cold cache — surfaced on the
  // benchmark Autocomplete (loading dropdown row), never silent.
  const [benchmarksLoading, setBenchmarksLoading] = useState(false);
  // The selected benchmark code. Defaults to 000300 (沪深300 — the most
  // common broad-market index).
  const [selectedBenchmarkCode, setSelectedBenchmarkCode] = useState<string | null>("000300");
  // The as-of date for the attribution plots — set by clicking a date on the
  // benchmark price chart (1st plot). Null → latest available.
  const [selectedDate, setSelectedDate] = useState<string | null>(null);

  // The correlation view's benchmark overlay series (fetched ONCE per
  // selection/refresh when that view is active — they used to ride inside
  // every per-industry chart response).
  const [benchmarkSeries, setBenchmarkSeries] = useState<MarketBetaIndex[]>([]);

  const slugToIndustryId = useMemo(() => {
    const m = new Map<string, string>();
    for (const s of nav.sectors) {
      for (const ind of s.industries) {
        m.set(ind.industry_slug, ind.industry_id);
      }
    }
    return m;
  }, [nav.sectors]);

  // Map selected slugs → industry IDs (dropping any slug that no longer maps,
  // e.g. if the taxonomy was refreshed and the industry disappeared).
  const selectedIndustryIds = useMemo(
    () =>
      selectedIndustrySlugs
        .map((slug) => slugToIndustryId.get(slug))
        .filter((id): id is string => Boolean(id)),
    [selectedIndustrySlugs, slugToIndustryId],
  );

  // Snapshot of which industry_id each slug maps to (for the merged-chart
  // industry-label lookup). Kept in sync with selectedIndustrySlugs so the
  // chart can prefix each index with its source industry.
  const slugToIndustryLabel = useMemo(() => {
    const m = new Map<string, string>();
    for (const s of nav.sectors) {
      for (const ind of s.industries) {
        m.set(ind.industry_slug, ind.industry_label);
      }
    }
    return m;
  }, [nav.sectors]);

  // Map strategy theme industry_id → display label (for the merged-chart
  // label lookup when strategy themes are fetched by industry_id). Built from
  // the strategies tree (RIGHT column).
  const strategyThemeIdToLabel = useMemo(() => {
    const m = new Map<string, string>();
    for (const s of nav.strategies) {
      for (const th of s.industries) {
        m.set(th.industry_id, th.industry_label);
      }
    }
    return m;
  }, [nav.strategies]);

  // Compute strategy theme industry_ids from strategyId/themeSlug. When a
  // strategy is selected, its themes' industry_ids are fetched the SAME way
  // as industry IDs (the chart queries by industry_id, and strategy-primary
  // indices carry their theme as industry_id). When no theme is selected,
  // ALL themes under the strategy are included.
  const selectedStrategyThemeIds = useMemo(() => {
    if (!nav.strategyId) return [];
    const strat = nav.strategies.find((s) => s.sector_id === nav.strategyId);
    if (!strat) return [];
    if (nav.themeSlug) {
      const th = strat.industries.find((t) => t.industry_slug === nav.themeSlug);
      return th ? [th.industry_id] : [];
    }
    return strat.industries.map((t) => t.industry_id);
  }, [nav.strategyId, nav.themeSlug, nav.strategies]);

  // Array of { id, label } for the BenchmarkPriceChart / BetaView /
  // StockAttributionView selectedIndustries props. Resolves each selected
  // industry_id to its display label. Includes BOTH industry IDs (LEFT
  // column) and strategy theme IDs (RIGHT column).
  const selectedIndustries = useMemo(() => {
    const result = selectedIndustryIds.map((id) => {
      const slugEntry = Array.from(slugToIndustryId.entries()).find(
        ([, i]) => i === id,
      );
      const label = slugEntry
        ? (slugToIndustryLabel.get(slugEntry[0]) ?? id)
        : id;
      return { id, label };
    });
    for (const id of selectedStrategyThemeIds) {
      result.push({
        id,
        label: strategyThemeIdToLabel.get(id) ?? id,
      });
    }
    return result;
  }, [selectedIndustryIds, slugToIndustryId, slugToIndustryLabel, selectedStrategyThemeIds, strategyThemeIdToLabel]);

  // Prune multi-select slugs that no longer exist in the (re)loaded tree
  // (e.g. switching to HK drops mainland-only industries), then seed the
  // multi-select with the first industry of the first sector so the page
  // shows data immediately on FIRST load only. On subsequent tree reloads
  // (exchange changes / refresh) the pruned selection is kept — the user may
  // have picked cross-border industries deliberately.
  const seededRef = useRef(false);
  useEffect(() => {
    if (nav.sectors.length === 0) return;
    const validSlugs = new Set<string>();
    for (const s of nav.sectors) {
      for (const ind of s.industries) validSlugs.add(ind.industry_slug);
    }
    setSelectedIndustrySlugs((prev) => {
      const next = prev.filter((slug) => validSlugs.has(slug));
      return next.length === prev.length ? prev : next;
    });
    if (!seededRef.current && nav.sectorId == null && selectedIndustrySlugs.length === 0) {
      seededRef.current = true;
      nav.handleSectorChange(nav.sectors[0].sector_id);
      const firstSlug = nav.sectors[0].industries[0]?.industry_slug ?? null;
      if (firstSlug) setSelectedIndustrySlugs([firstSlug]);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nav.sectors, nav.sectorId, selectedIndustrySlugs]);

  // Combined set of industry IDs to fetch: selected industries (LEFT column)
  // PLUS selected strategy theme IDs (RIGHT column). Strategy themes are
  // fetched the SAME way as industries — the chart queries by industry_id,
  // and strategy-primary indices carry their theme as industry_id. When
  // neither is selected, fall back to finding industries from L3-selected
  // codes.
  const effectiveIndustryIds = useMemo(() => {
    const ids = new Set<string>();
    for (const id of selectedIndustryIds) ids.add(id);
    for (const id of selectedStrategyThemeIds) ids.add(id);
    if (ids.size === 0 && selectedItemCodes.length > 0) {
      const targetCodes = new Set(
        selectedItemCodes.map((c) => c.toUpperCase()),
      );
      for (const sector of nav.sectors) {
        for (const ind of sector.industries) {
          if (ind.items.some((it) => targetCodes.has(it.code.toUpperCase()))) {
            ids.add(ind.industry_id);
          }
        }
      }
    }
    return Array.from(ids);
  }, [selectedIndustryIds, selectedStrategyThemeIds, selectedItemCodes, nav.sectors]);

  // Codes from `selectedItemCodes` that are NOT in any industry in the
  // sectors tree (strategy-primary only). These must be fetched via the
  // code-based endpoint. When strategy themes are already being fetched by
  // ID (selectedStrategyThemeIds non-empty), strategy codes are in the
  // response — no need to fetch them by code, so return [].
  const strategyOnlyCodes = useMemo(() => {
    if (selectedItemCodes.length === 0) return [];
    if (selectedStrategyThemeIds.length > 0) return [];
    const inSectors = new Set<string>();
    for (const sector of nav.sectors) {
      for (const ind of sector.industries) {
        for (const it of ind.items) {
          inSectors.add(it.code.toUpperCase());
        }
      }
    }
    return selectedItemCodes.filter(
      (c) => !inSectors.has(c.toUpperCase()),
    );
  }, [selectedItemCodes, nav.sectors, selectedStrategyThemeIds]);

  // VIEW-SCOPED member chart fetch: the BATCHED chart endpoint (one request,
  // one benchmark payload — formerly one request per industry, each carrying
  // duplicate benchmark series) runs ONLY for the views that consume it —
  // Industry Correlation and the Attribution view's Per-index PerfAttr tab
  // (its top plot + panel list resolve from these slices). Kept when the
  // user switches away so returning to the view is instant.
  const needsChartFetch =
    view === "correlation" || (view === "attribution" && attrTab === "perf");
  const effectiveIdsKey = effectiveIndustryIds.join(",");
  const strategyCodesKey = strategyOnlyCodes.join(",");
  useEffect(() => {
    if (!needsChartFetch) return;
    if (effectiveIndustryIds.length === 0 && strategyOnlyCodes.length === 0) {
      setChartDataList([]);
      return;
    }
    let cancelled = false;
    setChartLoading(true);
    setChartError(null);
    const byIndustry = effectiveIndustryIds.length > 0
      ? fetchMarketBetaCharts(effectiveIndustryIds)
      : Promise.resolve<MarketBetaIndustryChart[]>([]);
    const byCode = strategyOnlyCodes.map((code) =>
      fetchMarketBetaChartByCode(code),
    );
    Promise.all([byIndustry, ...byCode])
      .then(([industries, ...codeSlices]) => {
        if (cancelled) return;
        setChartDataList([...industries, ...codeSlices]);
        setChartLoading(false);
      })
      .catch((e: Error) => {
        if (cancelled) return;
        setChartError(e.message);
        setChartLoading(false);
      });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [needsChartFetch, effectiveIdsKey, strategyCodesKey, nav.refreshKey]);

  // The correlation view's benchmark overlay series — fetched once per
  // selection/refresh while that view is active.
  useEffect(() => {
    if (view !== "correlation") return;
    let cancelled = false;
    fetchMarketBetaBenchmarks()
      .then((benchmarks) => {
        if (!cancelled) setBenchmarkSeries(benchmarks);
      })
      .catch(() => {
        // Non-fatal — the overlay dropdown just stays empty.
      });
    return () => { cancelled = true; };
  }, [view, nav.refreshKey]);

  // Merge the industry slices + the benchmark overlay series into a single
  // MergedChartData. When only one industry is selected, the merge is a
  // passthrough (preserves the mean/var overlay). When multiple are selected:
  //   • indices are concatenated (de-duplicated by code — an index may carry
  //     multiple industry tags and would otherwise appear once per tag).
  //   • Each index's name is prefixed with "[industry_short] " so the legend
  //     and tooltip identify which industry it came from.
  //   • The merged `aggregation` is empty (per-industry means can't be combined
  //     across industries), BUT the un-merged `chartDataList` is passed
  //     through to the plot, which builds per-industry mean curves from it.
  //   • industry_label lists all source industries joined by " + ".
  // L3 individual-index selection narrows the DISPLAYED LINES only; the
  // per-industry mean/±σ aggregation always aggregates ALL member indices.
  const mergedChartData = useMemo<MergedChartData | null>(() => {
    if (chartDataList.length === 0) return null;
    // Set of selected L3 codes (uppercased) for filtering. Empty = no filter.
    const selectedCodeSet = new Set(
      selectedItemCodes.map((c) => c.toUpperCase()),
    );
    const hasCodeFilter = selectedCodeSet.size > 0;
    if (chartDataList.length === 1) {
      const base = chartDataList[0];
      // Narrow displayed lines to the L3-selected codes, but KEEP aggregation
      // (mean/±σ still aggregates every member index of the industry).
      const indices = hasCodeFilter
        ? base.indices.filter((idx) =>
            selectedCodeSet.has(idx.code.toUpperCase()),
          )
        : base.indices;
      return { ...base, indices, benchmarks: benchmarkSeries };
    }

    const multi = true;
    const seenCodes = new Set<string>();
    const mergedIndices: MarketBetaIndex[] = [];
    for (const d of chartDataList) {
      // Resolve the short industry label for the prefix. Match by industry_id
      // (the chart response carries industry_id, not slug). Check BOTH the
      // industry tree (sectors) and the strategy tree (strategies).
      const slugEntry = Array.from(slugToIndustryId.entries()).find(
        ([, id]) => id === d.industry_id,
      );
      const fullLabel = slugEntry
        ? (slugToIndustryLabel.get(slugEntry[0]) ?? d.industry_label)
        : (strategyThemeIdToLabel.get(d.industry_id) ?? d.industry_label);
      const shortLabel = (fullLabel || d.industry_id).split("  ")[0] || d.industry_id;
      for (const idx of d.indices) {
        if (seenCodes.has(idx.code)) continue;
        seenCodes.add(idx.code);
        mergedIndices.push(
          multi
            ? { ...idx, name: `[${shortLabel}] ${idx.name}` }
            : idx,
        );
      }
    }
    // When L3 codes are selected, narrow to just them.
    const finalIndices = hasCodeFilter
      ? mergedIndices.filter((idx) =>
          selectedCodeSet.has(idx.code.toUpperCase()),
        )
      : mergedIndices;
    return {
      industry_id: chartDataList.map((d) => d.industry_id).join(","),
      industry_label: chartDataList
        .map((d) => {
          const slugEntry = Array.from(slugToIndustryId.entries()).find(
            ([, id]) => id === d.industry_id,
          );
          return slugEntry
            ? (slugToIndustryLabel.get(slugEntry[0]) ?? d.industry_label)
            : (strategyThemeIdToLabel.get(d.industry_id) ?? d.industry_label);
        })
        .join(" + "),
      indices: finalIndices,
      aggregation: [], // dropped — see comment above
      benchmarks: benchmarkSeries,
    };
  }, [chartDataList, benchmarkSeries, slugToIndustryId, slugToIndustryLabel, strategyThemeIdToLabel, selectedItemCodes]);

  const multiIndustry = chartDataList.length > 1;

  // Fetch the benchmark list for the Beta / Attribution dropdown once per
  // refresh cycle when either view is active (the list is small and stable).
  useEffect(() => {
    if ((view !== "attribution" && view !== "beta") || attributionBenchmarks.length > 0) return;
    let cancelled = false;
    setBenchmarksLoading(true);
    fetchIndustryAttributionBenchmarks()
      .then((resp) => {
        if (cancelled) return;
        setAttributionBenchmarks(resp.benchmarks);
      })
      .catch(() => {
        // Non-fatal — the dropdown will be empty but the default
        // selectedBenchmarkCode (000300) still works via the price endpoint.
      })
      .finally(() => {
        if (!cancelled) setBenchmarksLoading(false);
      });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view, nav.refreshKey]);

  // Sector change only updates the row-2 browsing context — it does NOT clear
  // the multi-select selection (industries picked from other sectors persist).
  // Non-exclusive mode (nav handlers): engaging the LEFT column does NOT clear
  // the RIGHT column — both can be active at once.
  const handleSectorChange = (id: string | null) => {
    nav.handleSectorChange(id);
    setSelectedItemCodes([]);
  };
  const handleMultiIndustryChange = (slugs: string[]) => {
    setSelectedIndustrySlugs(slugs);
    // Prune any selected L3 codes that no longer belong to a selected
    // industry — keeps the L3 filter consistent with the active selection.
    if (slugs.length === 0) {
      setSelectedItemCodes([]);
    } else {
      const slugSet = new Set(slugs);
      const validCodes = new Set<string>();
      for (const s of nav.sectors) {
        for (const ind of s.industries) {
          if (!slugSet.has(ind.industry_slug)) continue;
          for (const it of ind.items) validCodes.add(it.code.toUpperCase());
        }
      }
      setSelectedItemCodes((prev) =>
        prev.filter((c) => validCodes.has(c.toUpperCase())),
      );
    }
  };
  // Clicking a strategy/theme chip engages the RIGHT column. Non-exclusive
  // selection: selecting in the RIGHT column does NOT clear the LEFT column
  // (sector + industry multi-select) — both contribute to the merged plot.
  const handleStrategyChange = (id: string | null) => {
    if (!id) nav.handleThemeChange(null);
    nav.handleStrategyChange(id);
    setSelectedItemCodes([]);
  };
  const handleThemeChange = (slug: string | null) => {
    nav.handleThemeChange(slug);
    setSelectedItemCodes([]);
  };

  // Header label: reflects BOTH industry (LEFT) and strategy (RIGHT) selections.
  // When 0 selected → "Select industries"; when 1 → the full path; when >1 →
  // "N selected". Strategy selection is appended when active.
  const headerLabel = (() => {
    const indPart =
      selectedIndustrySlugs.length === 0
        ? null
        : selectedIndustrySlugs.length === 1
          ? (() => {
              const slug = selectedIndustrySlugs[0];
              const sector = nav.sectors.find((s) =>
                s.industries.some((i) => i.industry_slug === slug),
              );
              const ind = sector?.industries.find((i) => i.industry_slug === slug);
              return ind
                ? `${sector?.sector_label ?? ""} / ${ind.industry_label}`
                : "1 industry";
            })()
          : `${selectedIndustrySlugs.length} industries`;
    const strat = nav.strategyId
      ? nav.strategies.find((s) => s.sector_id === nav.strategyId)
      : null;
    const stratPart = strat
      ? nav.themeSlug
        ? `${strat.sector_label} / ${strat.industries.find((t) => t.industry_slug === nav.themeSlug)?.industry_label ?? strat.sector_label}`
        : strat.sector_label
      : null;
    if (indPart && stratPart) return `${indPart} + ${stratPart}`;
    if (indPart) return indPart;
    if (stratPart) return stratPart;
    return "Select industries";
  })();

  const docs = useDocs();
  return (
    <SecNavShell
      nav={nav}
      title="Market Beta"
      backPath="/analysis/commons"
      backLabel="back to commons"
      subtitle={docs.text("ui.market-beta.page", { label: headerLabel })}
      // Index-only page with no code search and no Scope row: the universe
      // is fixed (all indices, multi-select industries).
      disableSearch
      refreshTooltip="Refresh market-beta data (bypass cache)"
      errorPrefix="market-beta data"
      navSlot={
        <SecClassificationNav
          selection="multi"
          pick="both"
          sectors={nav.sectors}
          sectorId={nav.sectorId}
          onSectorChange={handleSectorChange}
          industrySlug={selectedIndustrySlugs[0] ?? null}
          onIndustryChange={() => { /* multi mode — L2 ticks ride onMultiIndustryChange */ }}
          selectedIndustrySlugs={selectedIndustrySlugs}
          onMultiIndustryChange={handleMultiIndustryChange}
          exchange={nav.exchange}
          onExchangeChange={nav.handleExchangeChange}
          strategies={nav.strategies}
          strategyId={nav.strategyId}
          themeSlug={nav.themeSlug}
          onStrategyChange={handleStrategyChange}
          onThemeChange={handleThemeChange}
          itemKind="Index"
          selectedItemCodes={selectedItemCodes}
          onMultiItemSelected={setSelectedItemCodes}
          loading={nav.loading}
        />
      }
    >
      {/* Top-level view toggle + the shared benchmark dropdown (Beta &
          Attribution both pick the benchmark). The Market view ignores the
          selection (whole-market panels) but keeps the nav usable. */}
      <Box
        sx={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          gap: 2,
          flexWrap: "wrap",
          mb: 1,
          mt: 0.5,
        }}
      >
        <ToggleButtonGroup
          value={view}
          exclusive
          size="small"
          onChange={(_, v: ViewMode | null) => {
            if (v) setView(v);
          }}
        >
          <ToggleButton value="beta">Beta &amp; Excess</ToggleButton>
          <ToggleButton value="correlation">Industry Correlation</ToggleButton>
          <ToggleButton value="attribution">Attribution</ToggleButton>
          <ToggleButton value="market">Market</ToggleButton>
        </ToggleButtonGroup>
        {/* The batched member-chart fetch can take tens of seconds on a cold
            cache — surface it beside the toggle so no view refetches
            silently. */}
        {chartLoading && (
          <Box sx={{ display: "flex", alignItems: "center" }}>
            <CircularProgress size={18} />
          </Box>
        )}
        {(view === "beta" || view === "attribution") && (
          <Autocomplete
            size="small"
            options={attributionBenchmarks}
            loading={benchmarksLoading}
            loadingText="Loading benchmarks…"
            getOptionLabel={(b) =>
              `${b.benchmark_name} (${b.benchmark_code})${b.is_broad_market === true ? " ★" : ""}`
            }
            isOptionEqualToValue={(a, b) => a.benchmark_code === b.benchmark_code}
            value={
              attributionBenchmarks.find(
                (b) => b.benchmark_code === selectedBenchmarkCode,
              ) ?? null
            }
            onChange={(_, newValue) => {
              if (newValue) setSelectedBenchmarkCode(newValue.benchmark_code);
            }}
            renderInput={(params) => (
              <TextField
                {...params}
                size="small"
                label="Benchmark (★ = broad-market)"
                sx={{ minWidth: 240, "& .MuiOutlinedInput-root": { py: 0.25 } }}
              />
            )}
            sx={{ minWidth: 240, maxWidth: 340 }}
          />
        )}
      </Box>

      {/* ---- Beta & Excess (default view) ---- */}
      {view === "beta" && (
        <BetaView
          benchmarkCode={selectedBenchmarkCode}
          selectedIndustries={selectedIndustries}
          refreshKey={nav.refreshKey}
        />
      )}

      {/* ---- Industry Correlation ---- */}
      {view === "correlation" && (
        <>
          {effectiveIndustryIds.length === 0 && selectedItemCodes.length === 0 && (
            <Alert severity="warning">Select one or more industries to see the member indices.</Alert>
          )}
          {(effectiveIndustryIds.length > 0 || selectedItemCodes.length > 0) && (
            <>
              {chartLoading && (
                <Box sx={{ display: "flex", justifyContent: "center", py: 3 }}>
                  <CircularProgress size={28} />
                </Box>
              )}
              {chartError && (
                <Alert severity="error" sx={{ py: 0.5 }}>{chartError}</Alert>
              )}
              {!chartLoading && !chartError && mergedChartData && (
                <MarketBetaPlot
                  data={mergedChartData}
                  multiIndustry={multiIndustry}
                  numIndustries={chartDataList.length}
                  chartDataList={chartDataList}
                  selectedIndustryIds={effectiveIndustryIds}
                  selectedItemCodes={selectedItemCodes}
                />
              )}
            </>
          )}
        </>
      )}

      {/* ---- Attribution (4 sub-tabs) ---- */}
      {view === "attribution" && (
        <>
          <ToggleButtonGroup
            value={attrTab}
            exclusive
            size="small"
            sx={{ mb: 1 }}
            onChange={(_, v: AttributionTab | null) => {
              if (v) setAttrTab(v);
            }}
          >
            <ToggleButton value="shared">Shared-weight</ToggleButton>
            <ToggleButton value="etf">ETF Contribution</ToggleButton>
            <ToggleButton value="stock">Stock Distribution</ToggleButton>
            <ToggleButton value="perf">Per-index PerfAttr</ToggleButton>
          </ToggleButtonGroup>
          {effectiveIndustryIds.length === 0 && selectedItemCodes.length === 0 && attrTab !== "perf" && (
            <Alert severity="warning">Select one or more industries to see the attribution panels.</Alert>
          )}
          <Stack spacing={1.5}>
            {attrTab === "shared" && (effectiveIndustryIds.length > 0 || selectedItemCodes.length > 0) && (
              <>
                {/* 1st plot: Benchmark price chart with non-this-industry green/red
                    shades + per-industry attribution bar charts (one per selected
                    industry). Clicking a date on the price chart sets the as-of
                    date for the bars below. */}
                <BenchmarkPriceChart
                  benchmarkCode={selectedBenchmarkCode}
                  selectedDate={selectedDate}
                  onDateSelect={(d) => setSelectedDate(d)}
                  selectedIndustries={selectedIndustries}
                />
                {selectedIndustries.map((ind) => (
                  <IndustryBenchmarkAttributionChart
                    key={ind.id}
                    industryId={ind.id}
                    industryLabel={ind.label}
                    date={selectedDate}
                    selectedBenchmarkCode={selectedBenchmarkCode}
                  />
                ))}
              </>
            )}
            {attrTab === "etf" && selectedIndustryIds.length > 0 && (
              <>
                {/* Multi-ETF price chart with cascading rebase + per-industry
                    ETF contribution bar charts. */}
                <IndustryEtfPriceChart
                  industryIds={selectedIndustryIds}
                  selectedDate={selectedDate}
                  onDateSelect={(d) => setSelectedDate(d)}
                />
                {selectedIndustries.map((ind) => (
                  <IndustryEtfContributionChart
                    key={ind.id}
                    industryId={ind.id}
                    industryLabel={ind.label}
                    date={selectedDate}
                  />
                ))}
              </>
            )}
            {attrTab === "stock" && selectedIndustries.length > 0 && (
              <StockAttributionView
                industries={selectedIndustries}
                refreshKey={nav.refreshKey}
              />
            )}
            {attrTab === "perf" && (effectiveIndustryIds.length > 0 || selectedItemCodes.length > 0) && (
              <IndexAllocationView
                chartDataList={chartDataList}
                selectedItemCodes={selectedItemCodes}
              />
            )}
          </Stack>
        </>
      )}

      {/* ---- Market (2 sub-tabs; whole-market — no selection gate) ---- */}
      {view === "market" && (
        <>
          <ToggleButtonGroup
            value={marketTab}
            exclusive
            size="small"
            sx={{ mb: 1 }}
            onChange={(_, v: MarketTab | null) => {
              if (v) setMarketTab(v);
            }}
          >
            <ToggleButton value="trend">Trend &amp; Hypes</ToggleButton>
            <ToggleButton value="participation">Participation</ToggleButton>
          </ToggleButtonGroup>
          {marketTab === "trend" && <MarketTrendChart />}
          {marketTab === "participation" && <MarketParticipationChart />}
        </>
      )}
    </SecNavShell>
  );
}
