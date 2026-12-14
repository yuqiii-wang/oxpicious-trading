/**
 * Hedge Pairs signal page (default export) — /analysis/signals/hedge-pairs.
 *
 * INDUSTRY-ONLY page on the SAME shared multi-select nav kit as the
 * Composites Opposite Industry Correlations page (useSecNav over the
 * market-beta trees + SecClassificationNavMulti; the per-industry
 * L3 index row is omitted — the pair is per-industry, not per-code).
 *
 * PAIR MODE (this page only — the nav feature is prop-gated): the "Mode ›
 * Pair" toggle in the classification nav constrains selection to exactly
 * TWO industries/themes (a 3rd pick auto-forgets the oldest). Pick order
 * defines the roles: pick 1 = subject (the hedging instrument), pick 2 =
 * benchmark (the position); the swap button flips the roles. Pair selection
 * off falls back to free multi-select (the page charts the two most recent
 * picks). Default pair: 红利 (DIV_GENERAL, strategy theme) vs 科技
 * (TECH_GENERAL, sector industry).
 *
 * Layout (top → bottom, the 2026-10-18 signals placement: the RULES
 * above the chart, the replayed history below the curve plots):
 *   1. Pair summary — subject × benchmark chips + role swap.
 *   2. Hedge Pair Signals header + Refresh — the signals section's
 *      one refresh (rules, markers and history together) and the
 *      sub-type focus dropdown: it lists the PAIR'S PORTFOLIO RULES
 *      (the roster rows' own portfolio_sub_type: trio wash / spread,
 *      one option per portfolio row; DEFAULTS to the trio wash, null
 *      = all) — choosing one narrows the rules roster to THAT
 *      portfolio row (selected + expanded; the other sub's row does
 *      not render) and narrows the curve markers + the history
 *      rows to its events; a roster-row click syncs the dropdown
 *      back.
 *   3. The pair's RULE GROUPS (the shared PortfolioSignalRulesPanel —
 *      it takes the pair's two industry codes; the server matches the
 *      managed 'A~B' portfolio whose legs sit in them and expands its
 *      signal_rule_ids arrays to rule rows).
 *   4. Upper plot — the PAIR PORTFOLIO chart: both industries'
 *      composite close curves (mean_close, pool "all") on TWO separate
 *      y-axes in one grid (the MA-Spread dual-axis chart style; x = the
 *      union of both calendars), an OPTIONAL broad-market benchmark
 *      curve (rebased to 100, dashed) with an in-chart dropdown, and
 *      the portfolio's signal-history events as PER-LEG action markers
 *      (each leg's own member action — the spread sub's sell leg
 *      renders sell ▼; the trio's both-legs buy) with the clicked
 *      history row's markers emphasized.
 *   5. Lower plot — the pair's industry × industry Pair hedge ratio
 *      (HedgeRatioPanel over the shared pairRatioChart kit).
 *   6. The pair's signal HISTORY (the shared PortfolioSignalHistoryPanel —
 *      the portfolio EVENT tier, ONE row per coordinated PORTFOLIO
 *      SIGNAL at the day its coordination completed; expanding a row
 *      reveals THAT signal's coordinated cell-level signals, each with
 *      its own date — different sub signals on different nearby days).
 *
 * DEBT SCOPE (2026-11-29, user-directed "in Hedge Pairs signals, set up a
 * new mode debt, in which yield curve and index curve and broadmarket
 * curve three curves are present", the universe then "only study about
 * broad market index such as 沪深300" + "in debt auto disable other codes";
 * 2026-11-30 the Industry | Debt switch moved into the nav's Scope row and
 * the nav STAYS in Debt — the earlier "remove classification nav on UI if
 * on debt" is superseded: the nav shows the INDEX tree with only the
 * flagship indices clickable, and the yield leg is a nav row). A
 * debt pair is '<flagship index>~<curve>_<tenor>': the equity leg is one of
 * the broad-market FLAGSHIP indices (the benchmark_broadmarket tag's members,
 * mirrored in ./debtScope — the nav's strategy tree assigns every index to
 * one theme, so the tag surfaces there as no theme of its own: 上证指数 /
 * 上证50 / 沪深300 / 科创50 / 深证成指; every OTHER index chip renders
 * DISABLED with the reason, the opt-in item gate), the yield leg one of the
 * ChinaBond YIELD LEGS (./debtScope HP_DEBT_YIELD_LEGS — the treasury curve
 * at 1Y/5Y/10Y/30Y or a credit curve at its tenor; picked in the chart's
 * Debt dropdown, default 国债 10Y). The chart draws the pair's TWO curves
 * only (2026-11-29, user-directed "only keep two curve, one Benchmark one
 * debt, remove others"): the index benchmark curve + the debt yield leg —
 * the broad-market benchmark overlay and its Benchmark dropdown are dropped
 * in the debt scope. The RULES are the same two legs under the LOGIC
 * ANCHOR (2026-11-30, user-directed "add a logic anchor that set one
 * curve as anchor, then another curve as next that should be anchor
 * signal date or in any next 5d to trigger"): the YIELD curve anchors —
 * its signal (a rally rung or the recently-high RSI entry) opens a 5-row
 * window for the INDEX leg's capitulation trigger, and the event (the
 * measured forecast) stamps on the index trigger day, the first day BOTH
 * signals have triggered — under the yield-level veto and the see-saw,
 * with the BOND leg's stance on the RECENT-HIGH determination
 * (user-directed "if debt yield is recently high should buy, otherwise
 * sell": the yield-level RSI(30) in the top 2% of its own trailing
 * 252-row history within the window — the bond at its all-year low price
 * — buys the bond; otherwise the stock-over-bond rotation),
 * user-directed "2026-10-16 should have no signal … on low yield consider
 * sell, high yield consider buy"): debt·wash — the index in its own RSI
 * capitulation tail within the anchor window of a yield-side signal
 * class (the yield leg rallying — its yield at or below kσ under its
 * trailing 20-row mean, the bond-native trend gauge — or the
 * recently-high entry; none the loosest at-least rung), only while the
 * yield is NOT approaching its all-year low (more than 10 → 5bp above
 * its trailing-year low — the bond at its all-year high is a sell
 * stance, never a hedge to buy) and the see-saw is on (the 120-row corr
 * of the index's return with the yield's change > 0 — the two legs
 * actually hedge); debt·yield hi — BUY the bond as the yield turns back
 * below its trailing-year band high after its HIGH streak;
 * debt·blowoff (2026-12-02, user-directed "try both direction that for
 * now only anchor debt curve sell only, also add buy as well, also do
 * opposite for index curve") — the MIRROR: SELL the index at its RSI
 * blow-off top tail within the anchor window of a yield-SPIKE signal
 * class (a selloff rung — its yield at or above +zσ over its trailing
 * 20-row mean — or the recently-low entry), only while the yield is NOT
 * pressing its all-year high (more than 10 → 5bp BELOW it) and the
 * see-saw is on, the bond by the same recent-high determination
 * (BOUGHT at the selloff events). No market curve in
 * either rule or its witnesses. Entering the debt scope
 * scopes the nav to the 宽基 strategy so the L3 Index row lists the
 * broad-base indices (the single picker; the gate disables the rest);
 * the upper plot draws the index close (rebased, LEFT) against the YIELD LEVEL (its own RIGHT
 * axis) with the debt-wash events; no lower plot — the index's
 * Equity-Bond Premium chart was removed from this page (2026-12-02,
 * user-directed; it lives on the Debt analytics page), and the
 * industry-only hedge ratio panel is hidden. The
 * sub-type focus defaults to the debt wash portfolio rule.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import {
  Box,
  Chip,
  IconButton,
  MenuItem,
  Paper,
  TextField,
  Tooltip,
  Typography,
} from "@mui/material";
import { SwapHoriz } from "@mui/icons-material";
import { SecNavShell, useSecNav } from "@/shared/components/sec-nav";
import SecClassificationNav, { type PairNavEntry } from "@/shared/components/sec-classification/SecClassificationNav";
import { ChipRow } from "@/shared/components/sec-classification/ChipRow";
import type { NavScopeGroup } from "@/shared/components/sec-classification/navScope";
import {
  fetchMarketBetaStrategyThemes,
  fetchMarketBetaThemes,
  fetchPortfolioSignalHistory,
  invalidateCacheForPrefix,
  type PortfolioHistorySignal,
} from "@/lib/api-client";
import { PortfolioSignalHistoryPanel, PortfolioSignalRulesPanel } from "@/shared/components/portfolio-signal";
import {
  portfolioEventRowKey,
  portfolioSubLabel,
} from "@/shared/components/portfolio-signal/common";
import RefreshButton from "@/components/RefreshButton";
import PairCurvesChart, { type PairIndustryRef } from "./PairCurvesChart";
import HedgeRatioPanel from "./HedgeRatioPanel";
import {
  debtLegCodes,
  debtLegLabel,
  debtLegLabelByCode,
  debtPairCode,
  debtYieldLeg,
  HP_DEBT_DEFAULT_INDEX,
  HP_DEBT_FLAGSHIPS,
  HP_DEBT_PORTFOLIO_SUB_TYPE,
  HP_DEBT_YIELD_LEG,
  HP_DEBT_YIELD_LEGS,
} from "./debtScope";

/** The page's scopes (the nav's Scope row): the industry-pair universe
 *  (default) or the DEBT pairs (a broad-market flagship index × a
 *  ChinaBond yield leg). */
type PageScope = "industry" | "debt";

/** The Debt scope's L3 gate reason — every non-flagship index chip renders
 *  disabled with this tooltip (user-directed "in debt auto disable other
 *  codes": a debt pair's equity leg must be a broad-market flagship). */
const DEBT_ITEM_DISABLED_REASON =
  "Debt pairs pair a broad-market flagship index with a yield leg — other indices are out of this scope";

/** Nav trees endpoints (index classification — same as Composites). */
const THEMES_SOURCES = {
  index: {
    themes: (exchange: string | null) => fetchMarketBetaThemes(exchange),
    strategyThemes: (exchange: string | null) =>
      fetchMarketBetaStrategyThemes(exchange),
  },
};

/** Cache prefixes invalidated on Refresh. */
const CACHE_PREFIXES = [
  "/api/analysis/market-beta/themes",
  "/api/analysis/market-beta/strategy-themes",
];

/** The default pair — 红利 (strategy theme) vs 科技 (sector industry),
 *  the showcase hedge pair (offset-mode h* ≈ 0..1.1, non-degenerate). */
const DEFAULT_SUBJECT_ID = "DIV_GENERAL";
const DEFAULT_BENCHMARK_ID = "TECH_GENERAL";

/** The hedge_pairs family runs the pipeline's default INDEX scope — its
 *  rows (composite pair codes) carry the index sec_type stamp. */
const HP_SEC_TYPE = "index";

/** The DEFAULT sub-type focus (the header dropdown): the TRIO WASH
 *  portfolio rule. The dropdown lists the PAIR'S PORTFOLIO RULES (the
 *  roster rows' own portfolio_sub_type: trio_wash / spread — one
 *  option per portfolio row); choosing one SELECTS + EXPANDS that
 *  portfolio row in the rules roster (the dropdown choosing the
 *  portfolio; a roster-row click syncs the dropdown back) and
 *  narrows the curve markers + the history rows to ITS events; a
 *  pair whose reported subs lack it falls back to all. */
const DEFAULT_PORTFOLIO_SUB_TYPE = "trio_wash";

export default function HedgePairsPage() {
  const nav = useSecNav({
    themesSources: THEMES_SOURCES,
    dataLabel: "classification",
    // multi + both: the Industry scope's pair/multi picks merge BOTH
    // columns (was mutuallyExclusive: false).
    selection: "multi",
    pick: "both",
    onInvalidateCache: () => {
      for (const prefix of CACHE_PREFIXES) {
        invalidateCacheForPrefix(prefix);
      }
    },
  });

  // ---- Pair / multi selection grain (the nav's Selection row) + the
  //      controlled pair ----------------------------------------------
  const [isPairSelection, setIsPairSelection] = useState(true);
  const [pairEntries, setPairEntries] = useState<PairNavEntry[]>([]);
  // Role flip: false = pick 1 is the subject, pick 2 the benchmark.
  const [swapped, setSwapped] = useState(false);

  // Free multi-select state (multi grain fallback — the page charts the
  // two most recent picks of the merged LEFT slugs + RIGHT theme selection).
  const [selectedIndustrySlugs, setSelectedIndustrySlugs] = useState<string[]>([]);

  // ---- The page scope (industry pairs | DEBT pairs — the nav's Scope
  //      row; 2026-11-30, was a toggle above the nav) ----------------------
  const [scope, setScope] = useState<PageScope>("industry");
  const isDebt = scope === "debt";
  // the debt pair's equity leg (a broad-market flagship index); the yield
  // leg is fixed (the treasury curve at the premium's benchmark tenor)
  const [debtIndex, setDebtIndex] = useState<string | null>(HP_DEBT_DEFAULT_INDEX);
  // the debt pair's YIELD leg (the chart's Debt dropdown beside
  // Benchmark) — the benchmark 国债 10Y by default
  const [debtLegCode, setDebtLegCode] = useState<string>(HP_DEBT_YIELD_LEG);

  // the flagship indices the debt scope ALLOWS (the UI mirror of the
  // benchmark_broadmarket tag — the same tag the pipeline's debt
  // universe resolves from): the code set the nav gate admits + a
  // display-name map (the mirror's names, the nav tree's where present)
  const flagship = useMemo(() => {
    const names = new Map<string, string>();
    for (const f of HP_DEBT_FLAGSHIPS) names.set(f.code, f.name);
    for (const s of nav.strategies) {
      for (const th of s.industries) {
        for (const it of th.items) {
          if (names.has(it.code)) names.set(it.code, it.name);
        }
      }
    }
    return { codes: new Set(HP_DEBT_FLAGSHIPS.map((f) => f.code)), names };
  }, [nav.strategies]);

  // Entering the DEBT scope: browse to the strategy that holds the
  // flagship indices with NO theme picked, and CLEAR the LEFT column —
  // the nav's L3 row prefers an active sector over the strategy, so a
  // stale industry browse (e.g. the seeded 科技) would otherwise keep the
  // row on non-flagship chips (all disabled by the gate). The item gate
  // disables every non-flagship chip (DEBT_ITEM_DISABLED_REASON); allowed
  // chips surface to page 1 (the nav's gate ordering). Leaving Debt leaves
  // the browsing context as-is (the Industry scope's multi tick persists).
  useEffect(() => {
    if (!isDebt) return;
    const holder = nav.strategies.find((s) =>
      s.industries.some((th) =>
        th.items.some((it) => flagship.codes.has(it.code))));
    if (!holder) return;
    nav.handleSectorChange(null);
    nav.handleIndustryChange(null);
    nav.handleStrategyChange(holder.sector_id);
    nav.handleThemeChange(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isDebt, nav.strategies]);

  // ---- Tree lookups (LEFT industries + RIGHT themes share industry_id) ----
  const industryBySlug = useMemo(() => {
    const m = new Map<string, { id: string; label: string; sectorId: string; isStrategy: boolean }>();
    for (const s of nav.sectors) {
      for (const ind of s.industries) {
        if (!m.has(ind.industry_slug)) {
          m.set(ind.industry_slug, {
            id: ind.industry_id, label: ind.industry_label,
            sectorId: s.sector_id, isStrategy: false,
          });
        }
      }
    }
    for (const s of nav.strategies) {
      for (const ind of s.industries) {
        if (!m.has(ind.industry_slug)) {
          m.set(ind.industry_slug, {
            id: ind.industry_id, label: ind.industry_label,
            sectorId: s.sector_id, isStrategy: true,
          });
        }
      }
    }
    return m;
  }, [nav.sectors, nav.strategies]);

  const industryById = useMemo(() => {
    const m = new Map<string, string>();
    for (const s of nav.sectors) {
      for (const ind of s.industries) {
        if (!m.has(ind.industry_id)) m.set(ind.industry_id, ind.industry_label);
      }
    }
    for (const s of nav.strategies) {
      for (const ind of s.industries) {
        if (!m.has(ind.industry_id)) m.set(ind.industry_id, ind.industry_label);
      }
    }
    return m;
  }, [nav.sectors, nav.strategies]);

  // ---- One-time seed: the default pair + its browsing context -------------
  // Resolved through whichever column holds each default (红利 is a RIGHT
  // strategy theme, 科技 a LEFT sector industry — same split as the
  // Composites page's seed). Sets the pair entries so the chips highlight
  // and the charts have data on first paint.
  const seededRef = useRef(false);
  useEffect(() => {
    if (seededRef.current) return;
    if (nav.sectors.length === 0 && nav.strategies.length === 0) return;
    const byId = new Map<string, { slug: string; label: string; sectorId: string; isStrategy: boolean }>();
    for (const s of nav.sectors) {
      for (const ind of s.industries) {
        if (!byId.has(ind.industry_id)) {
          byId.set(ind.industry_id, {
            slug: ind.industry_slug, label: ind.industry_label,
            sectorId: s.sector_id, isStrategy: false,
          });
        }
      }
    }
    for (const s of nav.strategies) {
      for (const ind of s.industries) {
        if (!byId.has(ind.industry_id)) {
          byId.set(ind.industry_id, {
            slug: ind.industry_slug, label: ind.industry_label,
            sectorId: s.sector_id, isStrategy: true,
          });
        }
      }
    }
    const subj = byId.get(DEFAULT_SUBJECT_ID);
    const bench = byId.get(DEFAULT_BENCHMARK_ID);
    if (!subj || !bench) return;
    seededRef.current = true;
    const toEntry = (e: { slug: string; label: string; sectorId: string; isStrategy: boolean }, id: string): PairNavEntry => ({
      industryId: id, label: e.label, slug: e.slug, isStrategy: e.isStrategy,
    });
    setPairEntries([toEntry(subj, DEFAULT_SUBJECT_ID), toEntry(bench, DEFAULT_BENCHMARK_ID)]);
    // Browsing context so both default chips are visible in their columns.
    nav.handleSectorChange(bench.isStrategy ? null : bench.sectorId);
    nav.handleStrategyChange(subj.isStrategy ? subj.sectorId : null);
    if (subj.isStrategy) nav.handleThemeChange(subj.slug);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nav.sectors, nav.strategies]);

  // ---- Effective pair ------------------------------------------------------
  // Pair selection ON: the nav's FIFO entries (pick 1 = subject, pick 2 =
  // benchmark). OFF: the two most recent picks of the merged multi-select
  // (LEFT slugs in tick order, then the RIGHT theme).
  const pair: [PairIndustryRef | null, PairIndustryRef | null] = useMemo(() => {
    if (isPairSelection) {
      const toRef = (e: PairNavEntry | undefined): PairIndustryRef | null =>
        e ? { code: e.industryId, label: e.label } : null;
      return [toRef(pairEntries[0]), toRef(pairEntries[1])];
    }
    const ids: string[] = [];
    for (const slug of selectedIndustrySlugs) {
      const hit = industryBySlug.get(slug);
      if (hit) ids.push(hit.id);
    }
    const theme = nav.themeSlug ? industryBySlug.get(nav.themeSlug) : undefined;
    if (theme) ids.push(theme.id);
    const last2 = ids.slice(-2);
    const toRef = (id: string | undefined): PairIndustryRef | null =>
      id ? { code: id, label: industryById.get(id) ?? id } : null;
    return [toRef(last2[0]), toRef(last2[1])];
  }, [isPairSelection, pairEntries, selectedIndustrySlugs, nav.themeSlug, industryBySlug, industryById]);

  const [pick1, pick2] = pair;

  const refLabel = (r: PairIndustryRef): string =>
    r.label === r.code ? r.code : `${r.label} (${r.code})`;

  // ---- The EFFECTIVE pair: the industry pair, or — the DEBT scope — the
  // picked flagship index × the picked yield leg (the chart's Debt
  // dropdown; the benchmark 国债 10Y by default) -----------------------
  const debtLeg = useMemo(() => debtYieldLeg(debtLegCode), [debtLegCode]);
  const debtSubject: PairIndustryRef | null = debtIndex
    ? { code: debtIndex, label: flagship.names.get(debtIndex) ?? debtIndex }
    : null;
  const debtYieldRef: PairIndustryRef | null = debtIndex
    ? { code: debtLeg.code, label: debtLegLabel(debtLeg) }
    : null;
  const subject = isDebt ? debtSubject : (swapped ? pick2 : pick1);
  const benchmark = isDebt ? debtYieldRef : (swapped ? pick1 : pick2);
  // Self-pair guard (a duplicated id would 400 the ratios endpoint).
  const safeBenchmark =
    benchmark && subject && benchmark.code === subject.code ? null : benchmark;

  // ---- The pair portfolio's SIGNAL tier (2026-10-18 placement: the
  // rule groups ABOVE the chart, the replayed history BELOW the plots;
  // the events also mark the chart) -------------------------------------
  // The canonical composite pair id — lexicographic 'A~B' (mirrors the
  // pipeline's fetch/inputs/_hedge_pairs.pair_code); the debt pair's
  // '<index>~<curve>_<tenor>' (debtPairCode). null when the pair is
  // incomplete or degenerate.
  const pairCode = useMemo(
    () =>
      isDebt
        ? (debtIndex ? debtPairCode(debtIndex, debtLegCode) : null)
        : subject && safeBenchmark && subject.code !== safeBenchmark.code
          ? `${[subject.code, safeBenchmark.code].sort().join("~")}`
          : null,
    [isDebt, debtIndex, debtLegCode, subject, safeBenchmark],
  );
  const industryCodes = useMemo(
    () => (isDebt
      ? (debtIndex ? debtLegCodes(debtIndex, debtLegCode) : [])
      : pairCode && subject && safeBenchmark
        ? [...new Set([subject.code, safeBenchmark.code])]
        : []),
    [isDebt, debtIndex, debtLegCode, pairCode, subject, safeBenchmark],
  );
  const [refreshKey, setRefreshKey] = useState(0);
  const [signalHistory, setSignalHistory] = useState<PortfolioHistorySignal[]>([]);
  const [historyLoading, setHistoryLoading] = useState(true);
  // the expanded PORTFOLIO SIGNAL row (the event's row key — one at a
  // time): the row's own coordinated cell signals render under it
  const [expandedRow, setExpandedRow] = useState<string | null>(null);
  // the PORTFOLIO SUB TYPE focus (the header dropdown): null = all;
  // the value is the roster rows' own portfolio_sub_type (trio_wash /
  // spread) — choosing one selects + expands that portfolio row in
  // the rules roster (the dropdown choosing the portfolio; the panel
  // reports a row click back through onRowSelect) and narrows the
  // curve markers + the history rows to ITS events — defaults to the
  // trio wash (DEFAULT_PORTFOLIO_SUB_TYPE); the DEBT scope to its debt
  // wash rule
  const [subType, setSubType] = useState<string | null>(
    DEFAULT_PORTFOLIO_SUB_TYPE);
  const [subTypes, setSubTypes] = useState<string[]>([]);

  // a pair switch changes the whole scope — reset the expansion and
  // re-seed the sub-type focus at the default (the new portfolio may
  // not carry it; the reported options then fall back to all) and drop
  // the stale options so the fallback below never fires on them
  useEffect(() => {
    setExpandedRow(null);
    setSubType(isDebt ? HP_DEBT_PORTFOLIO_SUB_TYPE : DEFAULT_PORTFOLIO_SUB_TYPE);
    setSubTypes([]);
  }, [pairCode, isDebt]);

  // (No classification nav in the DEBT scope — removed 2026-11-29,
  //  user-directed
  //  "remove classification nav on UI if on debt": the equity leg is picked
  //  from the page's own flagship row below, so the nav-scoping seed the
  //  gated nav needed is gone with it.)

  // the reported sub types no longer carrying the selection (e.g. the
  // refresh dropped a sub) — fall back to all; only judged once the
  // options have actually been reported (the empty pre-fetch state
  // would void the default on mount)
  useEffect(() => {
    if (subTypes.length === 0) return;
    if (subType != null && !subTypes.includes(subType)) setSubType(null);
  }, [subType, subTypes]);

  useEffect(() => {
    if (!pairCode) {
      setSignalHistory([]);
      setHistoryLoading(false);
      return;
    }
    let cancelled = false;
    setHistoryLoading(true);
    // the PORTFOLIO EVENT history (2026-10-21): every coordinated
    // event of the pair with its member cell-level signals — the
    // orchestrating family's rows ride the one table (hedge_pairs
    // pair-native; the retired hp_rsi tier still decodes from old
    // rows), so the sub-type dropdown spans them all through this
    // single fetch
    fetchPortfolioSignalHistory(HP_SEC_TYPE, pairCode)
      .then((resp) => {
        if (cancelled) return;
        setSignalHistory(resp.events);
      })
      .catch(() => {
        if (!cancelled) setSignalHistory([]);
      })
      .finally(() => {
        if (!cancelled) setHistoryLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [pairCode, refreshKey]);

  // the portfolio sub-type focus narrows everything downstream: the
  // curve markers and the history table read the events of THAT
  // portfolio rule (the events carry the same portfolio_sub_type the
  // roster rows and the dropdown value use)
  const visibleHistory = useMemo(
    () =>
      subType == null
        ? signalHistory
        : signalHistory.filter((s) => s.portfolio_sub_type === subType),
    [signalHistory, subType],
  );

  const handleSignalsRefresh = () => {
    // the portfolio/rules/history fetches ride the live-data prefix —
    // without this the client LRU would serve them stale on the very
    // refresh that promises "bypass cache"
    invalidateCacheForPrefix("/api/live-data/trading-signals/");
    setRefreshKey((k) => k + 1);
  };

  // the chart's marker payload (identity-stable — the option memo keys
  // on it): the sub-type-filtered coordinated events, each leg's marker
  // action resolved from the event's OWN member records (the spread
  // sub's one-buy-one-sell renders its SELL leg's ▼ from the member —
  // the portfolio event's own action is the orchestrating buy; the
  // trio's both-legs-buy unchanged), buy/sell/wait through the shared
  // marker language (wait = the grey diamond). ``key`` is the history
  // row's identity — a clicked row emphasizes its markers on the chart.
  const signalEvents = useMemo(
    () =>
      visibleHistory.map((s) => ({
        date: s.date,
        action: s.action,
        is_rejection: s.action === "wait",
        key: portfolioEventRowKey(s),
        members: s.members.map((m) => ({ code: m.code, action: m.action })),
      })),
    [visibleHistory],
  );

  // ---- The nav's Scope row group + the Debt scope's yield-leg nav row ----
  const pageScopeGroup: NavScopeGroup<PageScope> = {
    key: "page",
    options: [
      { value: "industry", label: "Industry" },
      { value: "debt", label: "Debt" },
    ],
    value: scope,
    onChange: setScope,
  };
  // The Debt scope's YIELD leg (the chart's second leg; was the chart's
  // Debt dropdown) — a nav row, so both legs of a debt pair are picked in
  // one place.
  const debtLegRow = isDebt ? (
    <ChipRow label="Yield leg" chipSize="small">
      {HP_DEBT_YIELD_LEGS.map((l) => (
        <Chip
          key={l.code}
          label={debtLegLabel(l)}
          size="small"
          color={debtLegCode === l.code ? "primary" : "default"}
          variant={debtLegCode === l.code ? "filled" : "outlined"}
          onClick={() => setDebtLegCode(l.code)}
          sx={{ fontSize: "0.7rem" }}
        />
      ))}
    </ChipRow>
  ) : undefined;

  return (
    <SecNavShell
      nav={nav}
      title="Hedge Pairs"
      backPath="/analysis/signals"
      backLabel="back to signals"
      subtitle={isDebt
        ? `${nav.headerLabel} — DEBT scope: a broad-market flagship index against a ChinaBond yield leg, with the pair's debt·wash, debt·yield-hi and debt·blowoff events marked on the two curves.`
        : `${nav.headerLabel} — pick an industry pair in the nav (default 红利 vs 科技): both composite curves above, the pair's hedge ratio and the pair portfolio's signal rules + history below.`}
      showSearch={false}
      refreshTooltip="Refresh the classification trees (bypass cache)"
      errorPrefix="classification data"
      navSlot={
        // ONE nav for both scopes: the Scope row carries Industry | Debt;
        // the Selection row carries Pair | Multi (Industry only). Debt:
        // single grain, the INDEX tree with the flagship item gate (every
        // non-flagship chip disabled with the reason) and the Yield-leg
        // row beneath.
        <SecClassificationNav
          scope={[pageScopeGroup]}
          selection={isDebt ? "single" : isPairSelection ? "pair" : "multi"}
          selectionOptions={isDebt ? undefined : ["pair", "multi"]}
          onSelectionChange={(s) => setIsPairSelection(s === "pair")}
          isItemAllowed={isDebt ? (code) => flagship.codes.has(code) : undefined}
          itemDisabledReason={DEBT_ITEM_DISABLED_REASON}
          itemKind={isDebt ? "Index" : undefined}
          selectedItemCode={isDebt ? debtIndex : null}
          onItemSelected={isDebt ? (code) => setDebtIndex(code) : undefined}
          onClearItemSelection={isDebt ? () => setDebtIndex(HP_DEBT_DEFAULT_INDEX) : undefined}
          sectors={nav.sectors}
          sectorId={nav.sectorId}
          onSectorChange={nav.handleSectorChange}
          industrySlug={isDebt ? null : (selectedIndustrySlugs[0] ?? null)}
          onIndustryChange={() => { /* multi/pair grain — L2 picks ride the dedicated channels */ }}
          selectedIndustrySlugs={isDebt ? [] : selectedIndustrySlugs}
          onMultiIndustryChange={isDebt ? () => {} : setSelectedIndustrySlugs}
          exchange={nav.exchange}
          onExchangeChange={nav.handleExchangeChange}
          strategies={nav.strategies}
          strategyId={nav.strategyId}
          themeSlug={nav.themeSlug}
          onStrategyChange={nav.handleStrategyChange}
          onThemeChange={nav.handleThemeChange}
          navRows={debtLegRow}
          loading={nav.loading}
        />
      }
    >
      {/* ---- Pair summary: roles + swap (the Industry | Debt scope and
              the Pair | Multi grain live in the nav's Scope/Selection
              rows) ---- */}
      <Box sx={{ display: "flex", flexWrap: "wrap", gap: 1.5, alignItems: "center", mb: 1.5 }}>
        <Typography variant="body2" sx={{ fontWeight: 600 }}>
          Pair
        </Typography>
        <Typography variant="body2" color="text.secondary">
          {subject ? `subject ${refLabel(subject)}` : (isDebt ? "index — pick a flagship in the nav's Index row" : "subject — pick 1")}
        </Typography>
        {!isDebt && (
          <Tooltip title="Swap subject / benchmark roles">
            <IconButton
              size="small"
              aria-label="swap roles"
              onClick={() => setSwapped((v) => !v)}
            >
              <SwapHoriz fontSize="small" />
            </IconButton>
          </Tooltip>
        )}
        <Typography variant="body2" color="text.secondary">
          {safeBenchmark ? `benchmark ${refLabel(safeBenchmark)}` : (isDebt ? "yield leg — pick in the nav's Yield-leg row" : "benchmark — pick 2")}
        </Typography>
        <Typography variant="body2" color="text.secondary">
          {isDebt
            ? "debt scope — the broad-market flagship index curve × the ChinaBond yield leg (the pair's two curves, and the rules' two legs). The yield curve ANCHORS the pair: its signal — a rally rung or the recently-high RSI entry — opens a 5-trading-row window for the index's capitulation trigger, and the event (and the measured forecast) stamps on the index trigger day, the first day BOTH signals have triggered. The BOND's stance follows the RECENT-HIGH determination: the yield-level RSI(30) in the top 2% of its own trailing 252-row history within the window — the bond at its all-year LOW price — the bond is BOUGHT; otherwise SOLD (BUY index / SELL bond, the stock-over-bond rotation). The index wash buys the index: the index washed out to its own RSI capitulation tail, the yield leg's signal class in the window (its yield at or below kσ under its trailing 20-row mean — the bond's own trend gauge — or the recently-high entry; none the loosest at-least rung), the yield more than 10 → 5bp above its trailing-year low, the see-saw on. The MIRROR direction (debt·blowoff, 2026-12-02) fires the same anchor machinery on the pair's other side: the index in its own RSI blow-off TOP tail within the window of a yield-SPIKE signal class (a selloff rung — the yield at or above +zσ over its trailing 20-row mean — or the recently-low level-RSI entry), only while the yield is NOT pressing its all-year high (more than 10 → 5bp below it — the turn rule's territory) and the see-saw on — SELL the index, and the BOND leg by the same recent-high determination (BOUGHT at the selloff events — the yield high = the bond cheap)"
            : isPairSelection
              ? "pair selection — a 3rd industry pick drops the oldest; pick order sets the roles"
              : "free multi-select — the two most recent picks chart"}
        </Typography>
      </Box>


      {/* ---- Hedge Pair Signals header + the section's one Refresh ---- */}
      <Paper variant="outlined" sx={{ px: 1.5, py: 1 }}>
        <Box
          sx={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "flex-start",
            gap: 1.5,
            flexWrap: "wrap",
          }}
        >
          <Box sx={{ minWidth: 260 }}>
            <Typography variant="subtitle2">
              Hedge Pair Signals — the pair portfolio&apos;s rule groups + history
            </Typography>
            <Typography variant="caption" color="text.secondary">
              {isDebt
                ? (pairCode
                  ? `${pairCode} — the debt portfolio's rules: debt·wash (the index in its own RSI capitulation tail within 5 trading rows of the yield's signal — the yield curve ANCHORS: a rally rung (its yield at or below kσ under its trailing 20-row mean) or the recently-high RSI(30) top-2% entry, none the loosest at-least rung — and the event (and the measured forecast) stamps on the index trigger day, the first day BOTH signals have triggered; only while the yield is more than 10 → 5bp above its trailing-year low and the see-saw is on; the index is bought, and the BOND leg's action follows the RECENT-HIGH determination: BOUGHT when the yield-level RSI(30) reads its top-2% state within the window — the bond at its all-year low price — SOLD otherwise (the stock-over-bond rotation); every event carries the index witness with the day's Equity-Bond Premium + the bond leg's witness with its trend, level, see-saw, recent-high reading and stance) and debt·yield hi (BUY the bond as the yield turns back below its year-high band; every event carries the yield leg's turn witness + the index leg's state) and debt·blowoff (the MIRROR, 2026-12-02: the index in its own RSI blow-off TOP tail within 5 trading rows of a yield-SPIKE signal — a selloff rung (its yield at or above +zσ over its trailing 20-row mean) or the recently-low level-RSI entry, none the loosest at-least rung — SELL the index; the bond leg by the SAME recent-high determination, BOUGHT at the selloff events; only while the yield is more than 10 → 5bp BELOW its trailing-year high and the see-saw is on)`
                  : "pick a broad-market flagship index in the nav's Index row to load its debt portfolio's signals")
                : (pairCode
                  ? `${pairCode} — the pair portfolio's coordinated entries: trio·wash (both legs + the broad market in their own RSI capitulation tails, bought through the inverse-vol pair) and spread·conv (the long-short spread's RSI tail — one buy one sell); every event carries >= 2 cell signals`
                  : "pick two industries in the nav to load a pair portfolio's signals")}
            </Typography>
          </Box>
          <Box
            sx={{
              display: "flex",
              alignItems: "center",
              gap: 1,
              flexWrap: "wrap",
            }}
          >
            <TextField
              select
              size="small"
              label="Sub type"
              value={subType ?? ""}
              onChange={(e) => setSubType(e.target.value || null)}
              sx={{ minWidth: 220, "& .MuiOutlinedInput-input": { fontSize: "0.75rem", py: 0.5 } }}
            >
              <MenuItem value="">All sub types</MenuItem>
              {subTypes.map((s) => (
                <MenuItem key={s} value={s} sx={{ fontSize: "0.75rem" }}>
                  {portfolioSubLabel(s)}
                  <Box
                    component="span"
                    sx={{ ml: 1, fontSize: "0.6rem", color: "text.secondary" }}
                  >
                    {s}
                  </Box>
                </MenuItem>
              ))}
            </TextField>
            <RefreshButton
              onClick={handleSignalsRefresh}
              loading={historyLoading}
              label="Refresh"
              tooltip="Refresh the pair's portfolio signals + history (bypass cache)"
            />
          </Box>
        </Box>
      </Paper>

      {/* ---- The RULE GROUPS (above the chart) — ONE ROW PER
              PORTFOLIO RULE since the portfolio_sub_type split (trio
              wash / spread each expand to their own cells + the mapped
              registered rsi signals); the sub-type dropdown lists the
              portfolio rows 1:1, choosing one narrows the roster to
              that sub's row — selected + expanded, the other sub's
              row hidden (a row click syncs the dropdown back) — and
              narrows the chart markers + the history rows to its
              events ---- */}
      <PortfolioSignalRulesPanel
        codes={industryCodes}
        secType={HP_SEC_TYPE}
        reloadKey={refreshKey}
        subTypeFocus={subType}
        onRowSelect={setSubType}
        onPortfolioSubTypes={setSubTypes}
      />

      {/* the DEBT scope's no-portfolio state: a flagship without a PE source
          (深证成指 — no premium can be built, so no pair exists) or an
          index x yield-leg pair whose debt-wash cell the engine's gate
          did not emit — try another leg in the nav's Yield-leg row */}
      {isDebt && debtIndex && !historyLoading && signalHistory.length === 0 && (
        <Typography variant="caption" color="text.secondary" sx={{ display: "block", px: 0.5 }}>
          No debt portfolio on record for {pairCode} — the index has no PE source on record (深证成指: the equity-bond premium cannot be built), or the engine&apos;s gate emitted no debt·wash cell for this index × yield leg (try another leg in the nav&apos;s Yield-leg row). Re-run analysis_signals (the hedge_pairs family) after the premium is built.
        </Typography>
      )}

      {/* ---- Upper plot: the PAIR PORTFOLIO chart — both legs'
              composite curves on two y-axes + the portfolio's signal
              events as buy/sell/wait markers (the DEBT scope: the pair's
              two curves only — the index close rebased on the left, the
              yield leg's level on the right, no benchmark overlay; the
              Debt dropdown picks the leg) ---- */}
      <PairCurvesChart
        industryA={subject}
        industryB={safeBenchmark}
        signalEvents={signalEvents}
        selectedEventKey={expandedRow}
        scope={isDebt ? "debt" : "industry"}
        debtLeg={isDebt ? debtLeg : undefined}
      />

      {/* ---- Lower plot: the pair's industry × industry hedge ratio (the
              DEBT scope renders no lower plot — the index's Equity-Bond
              Premium chart was removed 2026-12-02, user-directed; it
              lives on the Debt analytics page) ---- */}
      {!isDebt && (
        <HedgeRatioPanel subject={subject} benchmark={safeBenchmark} />
      )}

      {/* ---- The replayed HISTORY (below the curve plots) — the
              sub-type-filtered PORTFOLIO signals (one row per
              coordinated portfolio signal; ITS triggering cell-level
              signals, each on its own day, nested under the row in the
              expansion) ---- */}
      <PortfolioSignalHistoryPanel
        events={visibleHistory}
        expandedRow={expandedRow}
        onExpandedRowChange={setExpandedRow}
        // the debt yield legs by their display name in the Cell-signals
        // tooltip ("城投债 AAA · 5Y"), the raw code everywhere else
        codeLabel={debtLegLabelByCode}
      />
    </SecNavShell>
  );
}
