/**
 * Portfolio Strategy page — the Strategy app's classification-scope view
 * over the singleton universe (route /strategy/portfolio).
 *
 * PORTFOLIO IS THE SCOPE (user-directed 2026-12-10 — no sec_type group in
 * parallel: the cascade beneath it is category → category-scope →
 * sector/strategy → industry): the nav shows ONE locked "Portfolio" scope
 * chip, then the WATCH LIST row — the page's mode (user-directed
 * 2026-12-15 "add strategy watch list … 1st in classification nav …
 * parallel to category, in 2nd col a mode all vs selected"): All renders
 * the classification cascade (category rows + trees) and the filtered
 * list with the Watch tick column; Selected renders ONLY the watch list
 * (strategy.watch_list — the ticked codes ranked as their own peer
 * group; the nav collapses to the treeless scope shape). Then the
 * CATEGORY row (NO All — always one of the 4 buckets of
 * strategy.portfolio_classification — debt treasury / debt credit /
 * equity defensive / equity high-vol), then the CATEGORY-SCOPE row
 * (user-directed 2026-12-10: the scope UNDER the category as its parent
 * filter — All | Index | ETF | Stock, equity categories only; the debt
 * curves carry no sec_type so their categories hide the row), then the
 * SAME sector → industry (left) and strategy → theme (right) cascade as
 * the Singleton page, restricted to the scope's classified members (the
 * debt curves join as their own 国债 / 信用债 branches).
 *
 * The content panel is the ORDERED performance list of the picked scope
 * (ranked by ½ PnL percentile + ½ negative risk percentile over the
 * filtered peer group, best-composite run per code) — clicking a row
 * opens that run's buy/sell chart BELOW the list, the exact composition
 * the Singleton page renders (SingletonStrategyCodeTrendChart /
 * DebtStrategyChart + RiskPanel) loaded by the row's own sec_type +
 * strategy_name + seq_id. The Watch column ticks a code onto the watch
 * list (POST/DELETE /api/strategy/portfolio/watch-list) — in All mode it
 * marks membership; in Selected mode it is the remove control.
 *
 * Substrate: strategy.portfolio_classification /
 * strategy.portfolio_performance / strategy.watch_list, the performance
 * view serving both modes (watched_only=true = Selected) — refreshed on
 * EVERY singleton run by strategy.portfolio (the run hook).
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Box,
  Checkbox,
  Chip,
  CircularProgress,
  Stack,
  Tooltip,
  Typography,
  useTheme,
} from "@mui/material";
import {
  fetchPortfolioNav,
  fetchPortfolioPerformance,
  invalidateCacheForPrefix,
  fetchSingletonBacktestByRun,
  fetchSingletonRisksByRun,
  addPortfolioWatchItem,
  removePortfolioWatchItem,
  DEBT_PORTFOLIO_CATEGORIES,
  PORTFOLIO_CATEGORIES,
  PORTFOLIO_CATEGORY_LABELS,
  PORTFOLIO_CATEGORY_SCOPES,
  type PortfolioCategory,
  type PortfolioCategoryScope,
  type PortfolioPerformanceRow,
  type PortfolioWatchSecType,
} from "@/lib/api-client";
import {
  SecNavShell,
  useSecNav,
  type SecNavThemesSource,
} from "@/shared/components/sec-nav";
import { ChipRow } from "@/shared/components/sec-classification/ChipRow";
import { SEC_TYPE_LABELS } from "@/shared/components/sec-classification/navScope";
import ExpandedTable, {
  type ExpandedTableColumn,
} from "@/shared/components/ExpandedTable";
import { useChartData } from "@/shared/charts/base-chart";
import type { CodeTrendSecType } from "@/ui/OhlcChart";
import { SummaryChip, RiskPanel } from "../_common";
import type { SelectedPeriod } from "../_common/types";
import {
  DebtStrategyChart,
  SingletonStrategyCodeTrendChart,
} from "../singleton";

const CACHE_PREFIX = "/api/strategy/portfolio/";

// The Watch List row's mode options (user-directed 2026-12-15): All = the
// existing classification nav + filtered contents; Selected = only the
// watch list items (strategy.watch_list).
const WATCH_MODES = ["all", "selected"] as const;
type WatchMode = (typeof WATCH_MODES)[number];
const WATCH_MODE_LABELS: Record<WatchMode, string> = {
  all: "All",
  selected: "Selected",
};

// The CATEGORY row's options, the Category-Scope row's options and the
// debt-category list live in the api-client (PORTFOLIO_CATEGORIES /
// PORTFOLIO_CATEGORY_LABELS / PORTFOLIO_CATEGORY_SCOPES /
// DEBT_PORTFOLIO_CATEGORIES) — shared with the Forecast page's identical
// classification nav.

function fmtSigned(v: number | null, suffix = ""): string {
  if (v === null) return "—";
  return `${v >= 0 ? "+" : ""}${v.toLocaleString()}${suffix}`;
}

export default function PortfolioStrategyPage() {
  // The Watch List row's mode (the nav's FIRST row, parallel to Category):
  // "all" renders the classification cascade + filtered list; "selected"
  // renders only the watch list items.
  const [mode, setMode] = useState<WatchMode>("all");

  // The Category row has NO All option (user-directed 2026-12-10): a
  // category is ALWAYS picked — the default is 低波低估值.
  const [category, setCategory] = useState<PortfolioCategory>(
    "equity_defensive",
  );

  // The CATEGORY-SCOPE pick (user-directed 2026-12-10): the sec_type
  // filter UNDER the category as its parent filter — All (default) |
  // Index | ETF | Stock. Debt curves carry no sec_type: their categories
  // hide the row and always read the whole category.
  const [scope, setScope] = useState<PortfolioCategoryScope>("all");
  const isEquityCategory = !DEBT_PORTFOLIO_CATEGORIES.includes(category);
  const effectiveScope: PortfolioCategoryScope = isEquityCategory ? scope : "all";

  // The themes closures read the CURRENT category + effective scope
  // through refs (the useSecNav tree effect re-runs on sourceKey — the
  // scope|category pair — so the refs are current whenever the fetch
  // fires).
  const categoryRef = useRef<PortfolioCategory | null>(category);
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
      invalidate: () => invalidateCacheForPrefix(CACHE_PREFIX),
    };
    // The Portfolio scope's ONLY sec_type value is "all" — the
    // Category-Scope filter rides the fetch params (the sourceKey), not
    // this key: the tree SHAPE stays the merged portfolio cascade.
    return { all: portfolioSource };
  }, []);

  const nav = useSecNav({
    themesSources,
    defaultSecType: "all",
    dataLabel: "portfolio",
    // The tree effect's dep: a category or category-scope switch reloads
    // both trees under the new parent filter.
    sourceKey: `${effectiveScope}|${category}`,
    onInvalidateCache: () => invalidateCacheForPrefix(CACHE_PREFIX),
  });

  // ---- The ordered performance list (the scope's content) ----------------
  // Selected mode reads the SAME view with watched_only=true — the watch
  // list is the peer group, so rank / composite re-rank over it.
  const perf = useChartData(
    () =>
      mode === "selected"
        ? fetchPortfolioPerformance("all", null, { watchedOnly: true })
        : fetchPortfolioPerformance(effectiveScope, category, {
            sectorId: nav.sectorId,
            industrySlug: nav.industrySlug,
            strategySector: nav.strategyId,
            themeSlug: nav.themeSlug,
          }),
    [
      mode,
      effectiveScope,
      category,
      nav.sectorId,
      nav.industrySlug,
      nav.strategyId,
      nav.themeSlug,
      nav.refreshKey,
    ],
  );

  // ---- The watch list tick (Watch column) ---------------------------------
  const [watchBusy, setWatchBusy] = useState<string | null>(null);
  const toggleWatch = useCallback(
    async (r: PortfolioPerformanceRow) => {
      const key = `${r.sec_type}|${r.code}`;
      setWatchBusy(key);
      try {
        if (r.watched) {
          await removePortfolioWatchItem(
            r.sec_type as PortfolioWatchSecType, r.code);
        } else {
          await addPortfolioWatchItem(
            r.sec_type as PortfolioWatchSecType, r.code);
        }
        invalidateCacheForPrefix(CACHE_PREFIX);
        perf.refresh();
      } catch (err) {
        console.error("watch-list toggle failed:", err);
      } finally {
        setWatchBusy(null);
      }
    },
    [perf],
  );

  // ---- The picked row's buy/sell chart ------------------------------------
  const [picked, setPicked] = useState<PortfolioPerformanceRow | null>(null);
  useEffect(() => {
    setPicked(null);
  }, [mode, category, effectiveScope, nav.sectorId, nav.industrySlug, nav.strategyId, nav.themeSlug]);

  const rowSecType = (picked?.sec_type ?? "index") as CodeTrendSecType;
  const backtest = useChartData(
    () =>
      picked
        ? fetchSingletonBacktestByRun(
            picked.code, rowSecType as Parameters<typeof fetchSingletonBacktestByRun>[1],
            picked.strategy_name, picked.seq_id)
        : Promise.resolve(null),
    [picked?.seq_id, picked?.code, picked?.strategy_name, picked?.sec_type],
  );
  const risks = useChartData(
    () =>
      picked
        ? fetchSingletonRisksByRun(
            picked.code, rowSecType as Parameters<typeof fetchSingletonRisksByRun>[1],
            picked.strategy_name, picked.seq_id)
        : Promise.resolve(null),
    [picked?.seq_id, picked?.code, picked?.strategy_name, picked?.sec_type],
  );

  const [selectedPeriod, setSelectedPeriod] = useState<SelectedPeriod | null>(
    null,
  );
  useEffect(() => {
    setSelectedPeriod(null);
  }, [backtest.data]);

  const theme = useTheme();
  const pnlUpColor = theme.palette.success.main;
  const pnlDownColor = theme.palette.error.main;

  const categoryLabel = PORTFOLIO_CATEGORY_LABELS[category];
  const scopeLabel = SEC_TYPE_LABELS[effectiveScope];

  // The WATCH LIST row — the classification nav's FIRST row (parallel to
  // the Category row), its chips column carrying the page's mode. All =
  // the existing classification nav + filtered contents; Selected = only
  // the watch list items (the cascade rows below hide — the treeless
  // scope shape).
  const watchListRow = (
    <ChipRow label="Watch List" chipSize="small">
      {WATCH_MODES.map((m) => (
        <Chip
          key={m}
          size="small"
          label={WATCH_MODE_LABELS[m]}
          color={mode === m ? "primary" : "default"}
          variant={mode === m ? "filled" : "outlined"}
          onClick={() => setMode(m)}
        />
      ))}
    </ChipRow>
  );

  // The CATEGORY row — its own independent row of the cascade (below the
  // Scope row, above the Sector/Strategy trees), always one of the 4. All
  // mode only — the Selected mode reads the whole watch list.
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
  // narrows the picked category to one sec_type (user-directed 2026-12-10
  // "add a new level below category … scope but under category as its
  // parent filter"). Equity categories only — the debt curves carry no
  // sec_type, so their categories hide the row.
  const categoryScopeRow = isEquityCategory ? (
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

  const columns: ExpandedTableColumn<PortfolioPerformanceRow>[] = [
    {
      // The watch-list tick (user-directed 2026-12-15 "add in UI a new col
      // tick to indicate the code is selected or not") — a controlled
      // checkbox: filled = on strategy.watch_list, click toggles (in
      // Selected mode it is the remove control). The click must not
      // select the row.
      key: "watch", label: "Watch", align: "center", width: 56,
      render: (r) => {
        const busy = watchBusy === `${r.sec_type}|${r.code}`;
        return (
          <Tooltip
            title={r.watched
              ? "on the watch list — click to un-tick"
              : "tick onto the watch list"}
          >
            <Checkbox
              size="small"
              checked={r.watched}
              disabled={busy}
              onClick={(e) => e.stopPropagation()}
              onChange={() => void toggleWatch(r)}
              sx={{ p: 0.25 }}
            />
          </Tooltip>
        );
      },
    },
    {
      key: "rank", label: "#", align: "right", width: 48,
      render: (r) => r.rank,
    },
    {
      key: "code", label: "Code / Name",
      render: (r) => (
        <Box>
          <Typography component="span" variant="body2" sx={{ fontWeight: 600 }}>
            {r.code}
          </Typography>
          <Typography
            component="span"
            variant="body2"
            color="text.secondary"
            sx={{ ml: 1 }}
          >
            {r.name ?? ""}
          </Typography>
        </Box>
      ),
    },
    {
      key: "industry", label: "Industry",
      render: (r) => r.industry_label || "—",
    },
    {
      // Every portfolio row IS the Singleton strategy's active comb (the
      // sync includes portfolio:<families> runs only) — the column shows
      // the surface name; the full comb rides the hover title and stays
      // on the payload for the run fetch.
      key: "strategy_name", label: "Strategy",
      render: (r) => (
        <Typography
          variant="body2"
          sx={{ fontSize: "0.75rem" }}
          title={r.strategy_name}
        >
          Singleton
        </Typography>
      ),
    },
    {
      key: "total_pnl", label: "Total PnL", align: "right",
      render: (r) => {
        const v = r.total_pnl;
        return v === null ? "—" : (
          <span style={{
            color: v >= 0 ? pnlUpColor : pnlDownColor,
            fontWeight: 600,
          }}>
            {fmtSigned(v)}
          </span>
        );
      },
    },
    {
      key: "return_pct", label: "Return", align: "right",
      render: (r) => {
        const v = r.return_pct;
        return v === null ? "—" : (
          <span style={{ color: v >= 0 ? pnlUpColor : pnlDownColor }}>
            {fmtSigned(v, "%")}
          </span>
        );
      },
    },
    {
      key: "risk_score", label: "Risk Score", align: "right",
      render: (r) => (r.risk_score === null ? "—" : r.risk_score.toLocaleString()),
    },
    {
      key: "risk_grade", label: "Grade",
      render: (r) => r.risk_grade ?? "—",
    },
    {
      key: "n_trades", label: "Trades", align: "right",
      render: (r) => (r.n_trades === null ? "—" : r.n_trades),
    },
    {
      key: "composite", label: "Score", align: "right",
      render: (r) => r.composite.toFixed(3),
    },
    {
      key: "as_of", label: "As of",
      render: (r) => r.as_of ?? "—",
    },
  ];

  const pickedChart = picked ? (
    <Stack spacing={1.5}>
      {backtest.loading && (
        <Box sx={{ display: "flex", justifyContent: "center", py: 3 }}>
          <CircularProgress size={28} />
        </Box>
      )}
      {backtest.error && (
        <Alert severity="error" variant="filled">
          Failed to load run {picked.strategy_name} for {picked.code}: {backtest.error}
        </Alert>
      )}
      {backtest.data && backtest.data.decisions.length > 0 && (
        <Box sx={{ display: "flex", gap: 2, flexWrap: "wrap" }}>
          <SummaryChip
            label="Annualized Return"
            value={`${backtest.data.summary.annualized_return_pct >= 0 ? "+" : ""}${backtest.data.summary.annualized_return_pct}%`}
            color={backtest.data.summary.annualized_return_pct >= 0 ? "success" : "error"}
          />
          <SummaryChip
            label="Realized P&L"
            value={`${backtest.data.summary.realized_pnl >= 0 ? "+" : ""}${backtest.data.summary.realized_pnl.toLocaleString()}`}
            color={backtest.data.summary.realized_pnl >= 0 ? "success" : "error"}
          />
          <SummaryChip
            label="Trades"
            value={`${backtest.data.summary.n_buys}B / ${backtest.data.summary.n_sells}S`}
          />
        </Box>
      )}
      {backtest.data &&
        (picked.sec_type === "debt" ? (
          <DebtStrategyChart
            code={picked.code}
            backtest={backtest.data}
            height={460}
          />
        ) : (
          <SingletonStrategyCodeTrendChart
            secType={rowSecType}
            code={picked.code}
            name={backtest.data?.name}
            backtest={backtest.data}
            height={460}
          />
        ))}
      {backtest.data && backtest.data.decisions.length === 0 && (
        <Alert severity="info">
          Run <b>{picked.strategy_name}</b> on <b>{picked.code}</b> recorded no
          decisions.
        </Alert>
      )}
      {risks.data?.risk_seq && (
        <RiskPanel
          risks={risks.data}
          selectedPeriod={selectedPeriod}
          onPeriodSelect={setSelectedPeriod}
        />
      )}
    </Stack>
  ) : null;

  return (
    <SecNavShell
      nav={nav}
      secTypes={["all"]}
      title="Portfolio"
      backPath="/strategy/singleton"
      backLabel="back to singleton strategy"
      subtitle={
        mode === "selected"
          ? "Watch list — the All list's ticked codes, ranked as their own peer group; click a row for its buy/sell chart."
          : `Singleton performance across the portfolio scope — category ${categoryLabel}${isEquityCategory ? `, scope ${scopeLabel}` : ""}. The list ranks ½ PnL percentile + ½ negative risk percentile over the filtered peer group; click a row for its buy/sell chart.`
      }
      refreshTooltip="Refresh portfolio classification + performance (bypass cache)"
      errorPrefix="portfolio data"
      searchPlaceholder="Code or industry"
      itemKind={null}
      extraScopeGroups={[
        // THE scope — Portfolio (locked; the page has no other universe).
        // The WATCH LIST row is preRows — its own independent cascade row
        // ABOVE the Category row; Selected mode collapses the tree body to
        // the treeless scope shape (the cascade rows hide with it).
        {
          key: "portfolioScope",
          options: [
            {
              value: "portfolio",
              label: "Portfolio",
              tree: mode === "selected" ? "none" : "full",
              hideExchange: true,
            },
          ],
          value: "portfolio",
          onChange: () => undefined,
          disabled: true,
        },
      ]}
      preRows={
        // The cascade's page rows: Watch List (the mode), then — All mode
        // only — Category and Category-Scope (its child filter, equity
        // categories only). The fragment dissolves into the nav's Stack —
        // each row spaces like the others.
        <>
          {watchListRow}
          {mode === "all" && categoryRow}
          {mode === "all" && categoryScopeRow}
        </>
      }
      hideContentWhileLoading={false}
    >
      <Stack spacing={2}>
        {perf.loading && (
          <Box sx={{ display: "flex", justifyContent: "center", py: 3 }}>
            <CircularProgress size={28} />
          </Box>
        )}
        {perf.error && (
          <Alert severity="error" variant="filled">
            Failed to load portfolio performance: {perf.error}
          </Alert>
        )}
        {!perf.loading && !perf.error && perf.data && perf.data.rows.length === 0 && (
          mode === "selected" ? (
            <Alert severity="info">Watch list is empty.</Alert>
          ) : (
            <Alert severity="info">
              No portfolio performance rows in this scope yet — run
              <b> Run Strategy</b> on the Singleton page; the portfolio sync
              refreshes on every singleton run.
            </Alert>
          )
        )}
        {!perf.loading && perf.data && perf.data.rows.length > 0 && (
          <ExpandedTable<PortfolioPerformanceRow>
            columns={columns}
            rows={perf.data.rows}
            rowKey={(r) => `${r.sec_type}|${r.code}|${r.strategy_name}|${r.seq_id}`}
            maxHeight={420}
            paginated
            defaultRowsPerPage={20}
            onRowClick={(r) => setPicked(r)}
            selectedRowKey={
              picked
                ? `${picked.sec_type}|${picked.code}|${picked.strategy_name}|${picked.seq_id}`
                : null
            }
            emptyState={<Alert severity="info">No rows in this scope.</Alert>}
          />
        )}
        {pickedChart}
      </Stack>
    </SecNavShell>
  );
}
