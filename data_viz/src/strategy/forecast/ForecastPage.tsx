/**
 * ForecastPage — the Strategy → Forecast tab (/strategy/forecast).
 *
 * Next-day ±kσ scenario register browsed under the PORTFOLIO
 * classification nav — the Portfolio page's exact cascade (user-directed
 * 2026-12-14 "let forecast use the same classification nav as that in
 * portfolio"): ONE locked "Portfolio" scope chip, then the WATCH LIST
 * row (All | Selected — the Portfolio page's shared strategy.watch_list,
 * user-directed 2026-12-16 "in strategy forecast also reference
 * portfolio to implement watch list": Selected fetches the register with
 * watched_only=true and the table's Watch column ticks codes onto the
 * same list), then the CATEGORY row
 * (NO All — always one of the 4 buckets of strategy.portfolio_classification
 * — debt treasury / debt credit / equity defensive / equity high-vol),
 * then the CATEGORY-SCOPE row (All | Index | ETF | Stock, equity
 * categories only — the debt curves carry no sec_type so their
 * categories hide the row), then the SAME merged sector → industry /
 * strategy → theme cascade as the Portfolio page, restricted to the
 * scope's classified members (the debt curves join as their own 国债 /
 * 信用债 branches).
 *
 * The register underneath stays per-sec_type (strategy.forecast_next_day)
 * — and every row is the SINGLETON STRATEGY'S OWN verdict (2026-12-14,
 * user-directed "the signal is actual from strategy singleton"): each σ
 * scenario is decided by the strategy's nightly portfolio itself (the
 * picked-up family events of the synthetic day → its kernel blend with
 * the code's resolved kernels → the engine's execution gate), written by
 * the strategy run's own forecast hook or a Run Forecast pass:
 *   - A DEBT category reads the debt register — ChinaBond yield curves ×
 *     standard tenors, additive ±1σ/±2σ/±3σ next-day yields from 20d Δy σ
 *     decided over the three Roof/Floor Trendlines curve rules
 *     (debt_rf_reject, debt_rf_touch, debt_rf_trendline_reject); the
 *     nav Tenor row narrows it.
 *   - An EQUITY category reads the picked sec_type's register — or, on
 *     scope All, ALL THREE equity registers merged (±1σ/±2σ/±3σ next-day
 *     closes from 20d return σ; stock is gated to curated important
 *     stocks importance_rank <= 1). Every merged row carries its own
 *     sec_type.
 *   - Run Forecast submits ONE strategist run per RUNNABLE sec_type of
 *     the picked scope (the equity All scope runs index + stock
 *     concurrently, one process tag each) — the poll tracks the whole
 *     batch. The WATCH MODE decides the run's scope: Selected passes
 *     --codes watch (the user-curated strategy.watch_list rows — the
 *     daily forecast's own scope since 2026-12-16; the full universe
 *     re-forecasts in the Saturday strategy_weekend tier), All is the
 *     full-universe pass. ETF is browsable but never submitted: the
 *     forecast decides under the NIGHTLY singleton portfolio, and the
 *     strategy tier has no ETF step (RUNNABLE_EQUITY_SEC_TYPES).
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  ToggleButton,
  ToggleButtonGroup,
  Tooltip,
  Typography,
} from "@mui/material";
import PlayArrowIcon from "@mui/icons-material/PlayArrow";
import type { StrategySecType } from "@shared/types";
import { countLaggingDecisions } from "./inputsHorizon";
import {
  addPortfolioWatchItem,
  fetchForecast,
  fetchPortfolioNav,
  fetchStrategyDebtTenors,
  fetchStrategyProcessResult,
  forecastRunTag,
  invalidateCacheForPrefix,
  removePortfolioWatchItem,
  runForecast,
  DEBT_PORTFOLIO_CATEGORIES,
  PORTFOLIO_CATEGORIES,
  PORTFOLIO_CATEGORY_LABELS,
  PORTFOLIO_CATEGORY_SCOPES,
  type PortfolioCategory,
  type PortfolioCategoryScope,
} from "@/lib/api-client";
import {
  SecNavShell,
  useSecNav,
  type SecNavThemesSource,
} from "@/shared/components/sec-nav";
import { ChipRow } from "@/shared/components/sec-classification/ChipRow";
import { SEC_TYPE_LABELS } from "@/shared/components/sec-classification/navScope";
import { useChartData } from "@/shared/charts/base-chart";
import { fmtDateTime } from "@/shared/datetime";
import { ForecastSignalsTable, type ForecastRow } from "./ForecastSignalsTable";
import { useForecastRunPoll } from "./useForecastRunPoll";

const PORTFOLIO_CACHE_PREFIX = "/api/strategy/portfolio/";
const FORECAST_CACHE_PREFIX = "/api/strategy/forecast";
const SIGMA_RUNGS = [1, 2, 3] as const;

/** The equity sec_types Run Forecast submits — those with a NIGHTLY
 *  SINGLETON PORTFOLIO: a non-oracle strategy.singleton_trading step in
 *  scripts/orchestration/strategy_daily.json. The forecast decides under
 *  that portfolio (strategy.forecast_next_day.strategy_link.
 *  NightlyPortfolio is the contract and raises for any other sec_type),
 *  so a sec_type without a step has no strategy decision to forecast.
 *  ETF has none — its scope stays browsable but is not submitted. MIRROR
 *  THE TIER FILE when a step is added. */
const RUNNABLE_EQUITY_SEC_TYPES: StrategySecType[] = ["index", "stock"];

// The Watch List row's mode options — the Portfolio page's shared
// strategy.watch_list (2026-12-15), read and ticked from this page too:
// All = every code of the browsed scope; Selected = only the ticked
// codes' forecasts (the fetch's watched_only arg).
const WATCH_MODES = ["all", "selected"] as const;
type WatchMode = (typeof WATCH_MODES)[number];
const WATCH_MODE_LABELS: Record<WatchMode, string> = {
  all: "All",
  selected: "Selected",
};

function normCode(code: string): string {
  return code.toUpperCase().replace(/\.(SS|SZ|SH|BJ|HK)$/i, "");
}

/** Extract curve prefix and tenor suffix from `<curve>_<tenor>`. */
function splitDebtKey(code: string): { curve: string; tenor: string } {
  const sep = code.lastIndexOf("_");
  if (sep <= 0) return { curve: code, tenor: "" };
  return { curve: code.slice(0, sep), tenor: code.slice(sep + 1) };
}

export default function ForecastPage() {
  // ---- The portfolio classification picks (the Portfolio page's model) ----
  // The Category row has NO All option: a category is ALWAYS picked — the
  // default is 低波低估值. The Category-Scope pick (equity categories only)
  // defaults to All. Debt categories hide the scope row and always read
  // the whole category.
  const [category, setCategory] = useState<PortfolioCategory>(
    "equity_defensive",
  );
  const [scope, setScope] = useState<PortfolioCategoryScope>("all");
  const isDebt = DEBT_PORTFOLIO_CATEGORIES.includes(category);
  const effectiveScope: PortfolioCategoryScope = isDebt ? "all" : scope;

  // The themes closures read the CURRENT category + effective scope
  // through refs (the useSecNav tree effect re-runs on sourceKey — the
  // scope|category pair — so the refs are current whenever the fetch
  // fires).
  const categoryRef = useRef<PortfolioCategory>(category);
  const scopeRef = useRef<PortfolioCategoryScope>("all");
  useEffect(() => {
    categoryRef.current = category;
    scopeRef.current = effectiveScope;
  }, [category, effectiveScope]);

  const themesSources = useMemo((): Record<string, SecNavThemesSource> => {
    const portfolioSource: SecNavThemesSource = {
      themes: (exchange) =>
        fetchPortfolioNav(scopeRef.current, categoryRef.current, exchange).then((r) => r.sectors),
      strategyThemes: (exchange) =>
        fetchPortfolioNav(scopeRef.current, categoryRef.current, exchange).then((r) => r.strategies),
      invalidate: () => invalidateCacheForPrefix(PORTFOLIO_CACHE_PREFIX),
    };
    // The Portfolio scope's ONLY sec_type value is "all" — the
    // Category-Scope filter rides the fetch params (the sourceKey), not
    // this key: the tree SHAPE stays the merged portfolio cascade.
    return { all: portfolioSource };
  }, []);

  const nav = useSecNav({
    themesSources,
    defaultSecType: "all",
    dataLabel: "forecast",
    // The tree effect's dep: a category or category-scope switch reloads
    // both trees under the new parent filter.
    sourceKey: `${effectiveScope}|${category}`,
    onInvalidateCache: () => {
      invalidateCacheForPrefix(PORTFOLIO_CACHE_PREFIX);
      invalidateCacheForPrefix(FORECAST_CACHE_PREFIX);
    },
  });

  // ---- The register's sec_type scope (driven by the nav picks) ------------
  // Debt categories read the debt register; an equity category reads the
  // picked sec_type — scope All merges ALL THREE equity registers.
  const forecastSecTypes = useMemo((): StrategySecType[] => {
    if (isDebt) return ["debt"];
    return effectiveScope === "all" ? ["index", "etf", "stock"] : [effectiveScope];
  }, [isDebt, effectiveScope]);
  // The sec_types Run Forecast SUBMITS — the browsed ones that have a
  // nightly singleton portfolio (ETF has none: browsable, never run).
  const runSecTypes = useMemo((): StrategySecType[] => {
    if (isDebt) return ["debt"];
    return effectiveScope === "all"
      ? RUNNABLE_EQUITY_SEC_TYPES
      : RUNNABLE_EQUITY_SEC_TYPES.filter((st) => st === effectiveScope);
  }, [isDebt, effectiveScope]);
  const noRunnableScope = !isDebt && runSecTypes.length === 0;
  const runTags = useMemo(
    () => runSecTypes.map((st) => forecastRunTag(st)),
    [runSecTypes],
  );

  // ---- The register rows --------------------------------------------------
  // The Watch List row's mode (the cascade's FIRST row — the Portfolio
  // page's shared watch list): "selected" fetches the register with
  // watched_only=true (only the ticked codes' forecasts).
  const [watchMode, setWatchMode] = useState<WatchMode>("all");
  // The tick in flight ("sec_type|code") — the checkbox disabled while
  // its write resolves (the Portfolio page's guard).
  const [watchBusy, setWatchBusy] = useState<string | null>(null);
  const [rows, setRows] = useState<ForecastRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  // Which scenarios the list keeps: ACTION = the strategy decides a
  // buy / sell (the default); SIGNALS = at least one family event fired
  // (also the ones whose gate stayed under the threshold); ALL.
  const [rowFilter, setRowFilter] = useState<"action" | "signals" | "all">(
    "action",
  );
  const [sigmaFilter, setSigmaFilter] = useState<number[]>([SIGMA_RUNGS[0]]);
  const [pickedTenor, setPickedTenor] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [failureTail, setFailureTail] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const watchedOnly = watchMode === "selected";
      const responses = await Promise.all(
        forecastSecTypes.map((st) => fetchForecast(st, null, null, watchedOnly)),
      );
      setRows(
        responses.flatMap((res, i) =>
          res.rows.map((r) => ({ ...r, sec_type: forecastSecTypes[i] })),
        ),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setRows([]);
    } finally {
      setLoading(false);
    }
  }, [forecastSecTypes, watchMode]);

  useEffect(() => {
    void load();
  }, [load, nav.refreshKey]);

  // The debt Tenor row applies to a debt category's register only.
  const debtTenorsData = useChartData(
    () => (isDebt ? fetchStrategyDebtTenors() : Promise.resolve(null)),
    [isDebt],
  );
  useEffect(() => {
    setPickedTenor(null);
  }, [category]);

  // Available debt tenors (narrowed to picked curve when set).
  const availableDebtTenors = useMemo(() => {
    if (!isDebt) return [];
    const map: Record<string, string[]> = debtTenorsData.data ?? {};
    if (nav.searchCode) return map[nav.searchCode] ?? [];
    const seen = new Set<string>();
    const ordered = ["1y", "3y", "5y", "10y", "30y", "short", "long", "all"];
    for (const list of Object.values(map)) {
      for (const t of list) seen.add(t);
    }
    return [
      ...ordered.filter((t) => seen.has(t)),
      ...[...seen].filter((t) => !ordered.includes(t)),
    ];
  }, [isDebt, debtTenorsData.data, nav.searchCode]);

  const tenorRow =
    isDebt && availableDebtTenors.length > 0 ? (
      <ChipRow label="Tenor" chipSize="small">
        <Chip
          size="small"
          label="All"
          color={pickedTenor == null ? "primary" : "default"}
          variant={pickedTenor == null ? "filled" : "outlined"}
          onClick={() => setPickedTenor(null)}
        />
        {availableDebtTenors.map((t) => (
          <Chip
            key={t}
            size="small"
            label={t}
            color={t === pickedTenor ? "primary" : "default"}
            variant={t === pickedTenor ? "filled" : "outlined"}
            onClick={() => setPickedTenor(t === pickedTenor ? null : t)}
          />
        ))}
      </ChipRow>
    ) : null;

  // The picked tree nodes' member codes — the register's filter inside the
  // picked scope. NO tree pick = the WHOLE CASCADE's members: the category
  // nav's trees ARE the picked category's members (the debt curves for a
  // debt category, the classified equity codes otherwise), so the rows
  // stay inside the category either way. Debt rows match by their
  // `<curve>` prefix (the tree items are the curves). Both trees empty
  // (the nav still loading) = unfiltered.
  const navCodeSet = useMemo<Set<string> | null>(() => {
    if (nav.sectorId) {
      const set = new Set<string>();
      const sec = nav.sectors.find((s) => s.sector_id === nav.sectorId);
      if (sec) {
        for (const ind of sec.industries) {
          if (
            !nav.industrySlug ||
            ind.industry_slug === nav.industrySlug ||
            ind.industry_id === nav.industrySlug
          ) {
            for (const it of ind.items) set.add(normCode(it.code));
          }
        }
      }
      return set;
    }
    if (nav.strategyId) {
      const set = new Set<string>();
      const strat = nav.strategies.find((s) => s.sector_id === nav.strategyId);
      if (strat) {
        for (const th of strat.industries) {
          if (
            !nav.themeSlug ||
            th.industry_slug === nav.themeSlug ||
            th.industry_id === nav.themeSlug
          ) {
            for (const it of th.items) set.add(normCode(it.code));
          }
        }
      }
      return set;
    }
    if (nav.sectors.length === 0 && nav.strategies.length === 0) return null;
    const set = new Set<string>();
    for (const sec of nav.sectors) {
      for (const ind of sec.industries) {
        for (const it of ind.items) set.add(normCode(it.code));
      }
    }
    for (const strat of nav.strategies) {
      for (const th of strat.industries) {
        for (const it of th.items) set.add(normCode(it.code));
      }
    }
    return set;
  }, [nav.sectorId, nav.industrySlug, nav.strategyId, nav.themeSlug, nav.sectors, nav.strategies]);

  const scopeRows = useMemo(
    () =>
      rows.filter((r) => {
        if (!sigmaFilter.includes(Number(r.sigma_mult))) return false;
        if (r.sec_type === "debt") {
          const { curve, tenor } = splitDebtKey(r.code);
          if (pickedTenor && tenor !== pickedTenor) return false;
          if (navCodeSet && !navCodeSet.has(curve.toUpperCase())) return false;
          return true;
        }
        if (navCodeSet && !navCodeSet.has(normCode(r.code))) return false;
        return true;
      }),
    [rows, sigmaFilter, navCodeSet, pickedTenor],
  );

  // The list keeps WHOLE (scenario, code) groups: the decision row rides
  // with its constituent events, whichever of the two the filter keys on.
  const filtered = useMemo(() => {
    if (rowFilter === "all") return scopeRows;
    const flags = new Map<string, { action: boolean; signal: boolean }>();
    for (const r of scopeRows) {
      const key = `${r.anchor_date}|${r.direction}|${r.sigma_mult}|${r.code}`;
      const f = flags.get(key) ?? { action: false, signal: false };
      if (r.trigger_no === 0 && r.action != null) f.action = true;
      if (r.trigger_no > 0) f.signal = true;
      flags.set(key, f);
    }
    return scopeRows.filter((r) => {
      const f = flags.get(
        `${r.anchor_date}|${r.direction}|${r.sigma_mult}|${r.code}`,
      );
      return rowFilter === "action" ? f?.action === true : f?.signal === true;
    });
  }, [scopeRows, rowFilter]);

  // Scenario groups still holding rows of the retired rule-cell forecast
  // (a decision row carries the model config it was made under; a
  // legacy group's does not).
  const legacyCount = useMemo(
    () =>
      new Set(
        scopeRows
          .filter((r) => r.trigger_no === 0 && (r.model_config ?? null) == null)
          .map((r) => `${r.anchor_date}|${r.direction}|${r.sigma_mult}|${r.code}`),
      ).size,
    [scopeRows],
  );

  // Decisions made while the analysis signals tier sat a bar behind
  // their anchor (a run between the bar's landing and the tier's nightly
  // pass) — provisional until the tier catches up.
  const laggingCount = useMemo(() => countLaggingDecisions(scopeRows), [scopeRows]);

  const runAt = useMemo(() => {
    if (rows.length === 0) return null;
    return rows.reduce<string | null>(
      (max, r) => (max == null || r.updated_at > max ? r.updated_at : max),
      null,
    );
  }, [rows]);

  // ---- Run Forecast — one strategist run per picked sec_type --------------
  const onSettled = useCallback(
    async (exitCodes: Record<string, number | null>) => {
      const failed = Object.entries(exitCodes).filter(
        ([, c]) => c !== 0 && c !== null,
      );
      if (failed.length === 0) {
        invalidateCacheForPrefix(FORECAST_CACHE_PREFIX);
        await load();
        return;
      }
      const tails = await Promise.all(
        failed.map(async ([tag, code]) => {
          try {
            const result = await fetchStrategyProcessResult(tag);
            const lines = (result.stderr || result.stdout || "").trim();
            return lines
              ? `${tag}\n${lines.split("\n").slice(-5).join("\n")}`
              : `${tag}: exit ${code}`;
          } catch {
            return `${tag}: exit ${code}`;
          }
        }),
      );
      setFailureTail(tails.join("\n\n"));
    },
    [load],
  );

  const poll = useForecastRunPoll({ tags: runTags, onSettled });

  const handleRun = useCallback(async () => {
    setSubmitError(null);
    setFailureTail(null);
    // The Selected watch mode runs the WATCH LIST (--codes watch, the
    // user-curated strategy.watch_list rows — the daily forecast's own
    // scope since 2026-12-16); the All mode is the full-universe pass
    // (index: every code; stock: curated important).
    const runScope = watchMode === "selected" ? "watch" : "all";
    const outcomes = await Promise.allSettled(
      runSecTypes.map((st) =>
        runForecast(st, forecastRunTag(st), runScope),
      ),
    );
    const messages: string[] = [];
    for (let i = 0; i < runSecTypes.length; i++) {
      const o = outcomes[i];
      if (o.status === "rejected") {
        messages.push(
          `${runSecTypes[i]}: ${o.reason instanceof Error ? o.reason.message : String(o.reason)}`,
        );
      } else if (!o.value.accepted && !o.value.already_running) {
        messages.push(
          `${runSecTypes[i]}: ${o.value.error ?? "the strategist refused the run"}`,
        );
      }
    }
    if (messages.length) setSubmitError(messages.join(" · "));
    poll.refresh();
  }, [runSecTypes, poll, watchMode]);

  // ---- The watch-list tick (the Portfolio page's shared list) -------------
  const handleToggleWatch = useCallback(
    async (secType: StrategySecType, code: string, watch: boolean) => {
      if (watchBusy) return;
      setWatchBusy(`${secType}|${code}`);
      try {
        if (watch) await addPortfolioWatchItem(secType, code);
        else await removePortfolioWatchItem(secType, code);
        // the register read is URL-cached — the write must invalidate it
        // or the reload replays the pre-toggle rows
        invalidateCacheForPrefix(FORECAST_CACHE_PREFIX);
        if (!watch && watchMode === "selected") {
          await load(); // the un-ticked code leaves the Selected list
        } else {
          setRows((rs) =>
            rs.map((r) =>
              r.sec_type === secType && r.code === code
                ? { ...r, watched: watch }
                : r,
            ),
          );
        }
      } catch (err) {
        console.error("watch-list toggle failed:", err);
      } finally {
        setWatchBusy(null);
      }
    },
    [watchBusy, watchMode, load],
  );

  // ---- Labels --------------------------------------------------------------
  const categoryLabel = PORTFOLIO_CATEGORY_LABELS[category];
  const scopeLabel = SEC_TYPE_LABELS[effectiveScope];
  const scopePhrase =
    `${categoryLabel}${!isDebt ? ` · ${scopeLabel}` : ""}` +
    `${isDebt && pickedTenor ? ` · ${pickedTenor}` : ""}`;

  const modelPhrase = isDebt
    ? "±1σ/±2σ/±3σ next-day yields from 20d Δy σ · what the singleton strategy would decide under each yield (its kernel blend + engine gate over the Roof/Floor rules)"
    : "±1σ/±2σ/±3σ next-day closes from 20d return σ · what the singleton strategy would decide under each close (its kernel blend + engine gate)";

  const runScopePhrase = watchMode === "selected"
    ? isDebt
      ? "the watch-list yield curves (strategy.watch_list — Selected)"
      : noRunnableScope
        ? "nothing — this scope has no nightly singleton portfolio"
        : "the watch-list codes (strategy.watch_list — Selected), one run per sec_type"
    : isDebt
      ? "the ChinaBond yield curves"
      : noRunnableScope
        ? "nothing — this scope has no nightly singleton portfolio"
        : effectiveScope === "all"
          ? "all indices and curated important stocks — one run per sec_type (ETF has no nightly strategy step and is not forecast)"
          : effectiveScope === "stock"
            ? "curated important stocks (importance_rank <= 1)"
            : `every ${effectiveScope}`;

  // The WATCH LIST row — the cascade's FIRST row (the Portfolio page's
  // parallel): All = every code of the browsed scope; Selected = only the
  // watch list's codes (strategy.watch_list — shared with the Portfolio
  // page, tickable from either).
  const watchListRow = (
    <ChipRow label="Watch List" chipSize="small">
      {WATCH_MODES.map((m) => (
        <Chip
          key={m}
          size="small"
          label={WATCH_MODE_LABELS[m]}
          color={watchMode === m ? "primary" : "default"}
          variant={watchMode === m ? "filled" : "outlined"}
          onClick={() => setWatchMode(m)}
        />
      ))}
    </ChipRow>
  );

  // The CATEGORY row — its own independent row of the cascade (below the
  // Scope row, above the Sector/Strategy trees), always one of the 4.
  const categoryRow = (
    <ChipRow label="Category" chipSize="small">
      {PORTFOLIO_CATEGORIES.map((c) => (
        <Chip
          key={c}
          size="small"
          label={PORTFOLIO_CATEGORY_LABELS[c]}
          color={category === c ? "primary" : "default"}
          variant={category === c ? "filled" : "outlined"}
          onClick={() => setCategory(c)}
        />
      ))}
    </ChipRow>
  );

  // The CATEGORY-SCOPE row — BELOW the Category row (its parent filter):
  // narrows the picked category to one sec_type. Equity categories only —
  // the debt curves carry no sec_type, so their categories hide the row.
  const categoryScopeRow = !isDebt ? (
    <ChipRow label="Category-Scope" chipSize="small">
      {PORTFOLIO_CATEGORY_SCOPES.map((o) => (
        <Chip
          key={o}
          size="small"
          label={SEC_TYPE_LABELS[o]}
          color={scope === o ? "primary" : "default"}
          variant={scope === o ? "filled" : "outlined"}
          onClick={() => setScope(o)}
        />
      ))}
    </ChipRow>
  ) : null;

  return (
    <SecNavShell
      nav={nav}
      secTypes={["all"]}
      title="Forecast — next-day σ scenarios"
      backPath="/strategy/singleton"
      backLabel="back to strategy singleton"
      subtitle={
        <>
          {scopePhrase}
          {nav.sectorId || nav.strategyId ? ` · ${nav.headerLabel}` : ""}
          {" · "}
          {modelPhrase}
          {" · "}
          <Tooltip
            title="When the forecast register last wrote these rows (strategy.forecast_next_day.updated_at — the nightly run, a Run Strategy of the nightly portfolio (its run hook re-forecasts the codes it wrote), or the last Run Forecast)"
            arrow
          >
            <span>run at {fmtDateTime(runAt)}</span>
          </Tooltip>
        </>
      }
      refreshTooltip="Refresh portfolio classification and the forecast register (bypass cache)"
      errorPrefix="portfolio classification"
      navRows={tenorRow}
      itemKind={null}
      hideContentWhileLoading={false}
      extraScopeGroups={[
        // THE scope — Portfolio (locked; the page has no other universe).
        // The CATEGORY row is preRows — its own independent cascade row
        // BELOW this one, never a parallel scope toggle.
        {
          key: "portfolioScope",
          options: [
            {
              value: "portfolio",
              label: "Portfolio",
              tree: "full",
              hideExchange: true,
            },
          ],
          value: "portfolio",
          onChange: () => undefined,
          disabled: true,
        },
      ]}
      preRows={
        // The cascade's page rows: Watch List, then Category, then
        // Category-Scope (its child filter, equity categories only). The
        // fragment dissolves into the nav's Stack — each row spaces like
        // the others.
        <>
          {watchListRow}
          {categoryRow}
          {categoryScopeRow}
        </>
      }
      headerExtra={
        <>
          {loading || poll.refreshing ? (
            <Tooltip title="loading">
              <CircularProgress size={20} />
            </Tooltip>
          ) : null}
          <Tooltip title="Action shows only the scenarios the singleton strategy decides a buy / sell on (default); Signals also keeps the scenarios whose family events fired without an action; All lists every scenario">
            <ToggleButtonGroup
              size="small"
              exclusive
              value={rowFilter}
              onChange={(_, v: "action" | "signals" | "all" | null) => {
                if (v !== null) setRowFilter(v);
              }}
              aria-label="scenario filter"
            >
              <ToggleButton value="action" sx={{ px: 1.25, py: 0.25 }}>
                Action
              </ToggleButton>
              <ToggleButton value="signals" sx={{ px: 1.25, py: 0.25 }}>
                Signals
              </ToggleButton>
              <ToggleButton value="all" sx={{ px: 1.25, py: 0.25 }}>
                All
              </ToggleButton>
            </ToggleButtonGroup>
          </Tooltip>
          <Tooltip title="Which σ rungs of the ladder to show (1σ / 2σ / 3σ next-day scenarios)">
            <ToggleButtonGroup
              size="small"
              value={sigmaFilter}
              onChange={(_, v: number[]) => {
                if (v.length) setSigmaFilter(v);
              }}
              aria-label="sigma filter"
            >
              {SIGMA_RUNGS.map((k) => (
                <ToggleButton key={k} value={k} sx={{ px: 1.5, py: 0.25 }}>
                  {k}σ
                </ToggleButton>
              ))}
            </ToggleButtonGroup>
          </Tooltip>
          <Tooltip
            title={
              noRunnableScope
                ? "No Run Forecast for this scope: the forecast records what the NIGHTLY singleton portfolio would decide, and the strategy tier (scripts/orchestration/strategy_daily.json) has no ETF step — there is no strategy decision to forecast for ETFs until one is added"
                : `Runs strategy.forecast_next_day for ${runScopePhrase}`
            }
          >
            <span>
              <Button
                variant="contained"
                color="primary"
                onClick={handleRun}
                disabled={poll.active || noRunnableScope}
                startIcon={
                  poll.active ? (
                    <CircularProgress size={16} color="inherit" />
                  ) : (
                    <PlayArrowIcon />
                  )
                }
              >
                {poll.active ? "Running…" : "Run Forecast"}
              </Button>
            </span>
          </Tooltip>
        </>
      }
    >
      {poll.active ? (
        <Alert severity="info" sx={{ mb: 1.5 }}>
          The forecast pipeline ({runSecTypes.join(" + ")}){" "}
          {runSecTypes.length > 1 ? "runs are" : "run is"} running on the
          strategist — the table reloads when they finish.
        </Alert>
      ) : null}
      {noRunnableScope ? (
        <Alert severity="info" sx={{ mb: 1.5 }}>
          ETF has no nightly singleton portfolio — the strategy tier runs
          no ETF step — so there is no strategy decision to forecast for
          it yet. The other equity scopes (Index, Stock) hold the
          register; an ETF step in the nightly strategy tier would bring
          ETFs under the same forecast.
        </Alert>
      ) : null}
      {error ? (
        <Alert severity="error" sx={{ mb: 1.5 }}>
          {error}
        </Alert>
      ) : null}
      {submitError ? (
        <Alert severity="error" sx={{ mb: 1.5 }}>
          {submitError}
        </Alert>
      ) : null}
      {legacyCount > 0 ? (
        <Alert severity="warning" sx={{ mb: 1.5 }}>
          {legacyCount} scenario group(s) in this scope still hold rows of
          the retired rule-cell forecast (which cells would trigger, not
          what the strategy decides) — Run Forecast re-registers them
          under the singleton strategy&apos;s decision.
        </Alert>
      ) : null}
      {laggingCount > 0 ? (
        <Alert severity="warning" sx={{ mb: 1.5 }}>
          {laggingCount} decision(s) here were made while the analysis
          signals tier was a bar behind their anchor — the strategy&apos;s
          frame carried no event for the anchor bar yet. Each one&apos;s
          model config shows the date its inputs reach; the next forecast
          pass after the tier catches up re-registers them.
        </Alert>
      ) : null}
      {failureTail ? (
        <Alert severity="error" sx={{ mb: 1.5 }}>
          Forecast run failed — stderr tail:
          <Box component="pre" sx={{ m: 0.5, whiteSpace: "pre-wrap" }}>
            {failureTail}
          </Box>
        </Alert>
      ) : null}

      <Box>
        {rows.length > 0 && filtered.length === 0 ? (
          <Typography
            variant="body2"
            color="text.secondary"
            sx={{ py: 6, textAlign: "center" }}
          >
            {rowFilter === "action" && scopeRows.length > 0
              ? "The strategy takes no action on the selected scope's shown σ rungs — switch to Signals to see the scenarios whose events fired without an action, or enable 2σ/3σ."
              : rowFilter === "signals" && scopeRows.length > 0
                ? "No family event fires on the selected scope's shown σ rungs — switch to All or enable 2σ/3σ."
                : "No forecast scenarios match the selected classification and σ rungs."}
          </Typography>
        ) : (
          <ForecastSignalsTable
            rows={filtered}
            loading={loading}
            onToggleWatch={handleToggleWatch}
            watchBusy={watchBusy}
            emptyHint={
              noRunnableScope
                ? "No forecast for this scope — ETF has no nightly singleton portfolio to decide under."
                : undefined
            }
          />
        )}
      </Box>
    </SecNavShell>
  );
}
