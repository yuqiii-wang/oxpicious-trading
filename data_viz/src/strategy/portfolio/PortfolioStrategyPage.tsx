/**
 * Portfolio Strategy page — the Strategy app's classification-scope view
 * over the singleton universe (route /strategy/portfolio).
 *
 * PORTFOLIO IS THE SCOPE (user-directed 2026-12-10 — no sec_type group in
 * parallel: the cascade beneath it is category → category-scope →
 * sector/strategy → industry): the nav shows ONE locked "Portfolio" scope
 * chip, then the CATEGORY row (NO All — always one of the 4 buckets of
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
 * strategy_name + seq_id.
 *
 * Substrate: strategy.portfolio_classification /
 * strategy.portfolio_performance, refreshed on EVERY singleton run by
 * strategy.portfolio (the run hook).
 */
import { useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Box,
  CircularProgress,
  Stack,
  Typography,
  useTheme,
} from "@mui/material";
import {
  fetchPortfolioNav,
  fetchPortfolioPerformance,
  invalidateCacheForPrefix,
  fetchSingletonBacktestByRun,
  fetchSingletonRisksByRun,
  type PortfolioCategory,
  type PortfolioPerformanceRow,
  type PortfolioSecType,
} from "@/lib/api-client";
import {
  SecNavShell,
  useSecNav,
  type SecNavThemesSource,
} from "@/shared/components/sec-nav";
import { ChipRow } from "@/shared/components/sec-classification/ChipRow";
import { SEC_TYPE_LABELS } from "@/shared/components/sec-classification/navScope";
import { Chip } from "@mui/material";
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

/** The CATEGORY row's options (All is the default). */
const CATEGORY_OPTIONS: ReadonlyArray<{
  value: PortfolioCategory;
  label: string;
}> = [
  { value: "debt_treasury", label: "国债" },
  { value: "debt_credit", label: "信用债" },
  { value: "equity_defensive", label: "低波低估值" },
  { value: "equity_high_vol", label: "高波动" },
];

/** The Category-Scope row's options — the sec_type filter UNDER the
 *  category (its parent filter): All | Index | ETF | Stock. The labels
 *  come from the shared SEC_TYPE_LABELS map. */
type CategoryScope = Exclude<PortfolioSecType, "debt">;
const CATEGORY_SCOPE_OPTIONS: ReadonlyArray<CategoryScope> = [
  "all",
  "index",
  "etf",
  "stock",
];

/** The categories whose members carry NO sec_type (the ChinaBond curves)
 *  — they hide the Category-Scope row and always read the whole category. */
const DEBT_CATEGORIES: ReadonlyArray<PortfolioCategory> = [
  "debt_treasury",
  "debt_credit",
];

function fmtSigned(v: number | null, suffix = ""): string {
  if (v === null) return "—";
  return `${v >= 0 ? "+" : ""}${v.toLocaleString()}${suffix}`;
}

export default function PortfolioStrategyPage() {
  // The Category row has NO All option (user-directed 2026-12-10): a
  // category is ALWAYS picked — the default is 低波低估值.
  const [category, setCategory] = useState<PortfolioCategory>(
    "equity_defensive",
  );

  // The CATEGORY-SCOPE pick (user-directed 2026-12-10): the sec_type
  // filter UNDER the category as its parent filter — All (default) |
  // Index | ETF | Stock. Debt curves carry no sec_type: their categories
  // hide the row and always read the whole category.
  const [scope, setScope] = useState<CategoryScope>("all");
  const isEquityCategory = !DEBT_CATEGORIES.includes(category);
  const effectiveScope: CategoryScope = isEquityCategory ? scope : "all";

  // The themes closures read the CURRENT category + effective scope
  // through refs (the useSecNav tree effect re-runs on sourceKey — the
  // scope|category pair — so the refs are current whenever the fetch
  // fires).
  const categoryRef = useRef<PortfolioCategory | null>(category);
  const scopeRef = useRef<CategoryScope>("all");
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
  const perf = useChartData(
    () =>
      fetchPortfolioPerformance(effectiveScope, category, {
        sectorId: nav.sectorId,
        industrySlug: nav.industrySlug,
        strategySector: nav.strategyId,
        themeSlug: nav.themeSlug,
      }),
    [
      effectiveScope,
      category,
      nav.sectorId,
      nav.industrySlug,
      nav.strategyId,
      nav.themeSlug,
      nav.refreshKey,
    ],
  );

  // ---- The picked row's buy/sell chart ------------------------------------
  const [picked, setPicked] = useState<PortfolioPerformanceRow | null>(null);
  useEffect(() => {
    setPicked(null);
  }, [category, effectiveScope, nav.sectorId, nav.industrySlug, nav.strategyId, nav.themeSlug]);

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

  const categoryLabel =
    CATEGORY_OPTIONS.find((o) => o.value === category)?.label ?? category;
  const scopeLabel = SEC_TYPE_LABELS[effectiveScope];

  // The CATEGORY row — its own independent row of the cascade (below the
  // Scope row, above the Sector/Strategy trees), always one of the 4.
  const categoryRow = (
    <ChipRow label="Category" chipSize="small">
      {CATEGORY_OPTIONS.map((o) => (
        <Chip
          key={o.value}
          size="small"
          label={o.label}
          color={category === o.value ? "primary" : "default"}
          variant={category === o.value ? "filled" : "outlined"}
          onClick={() => setCategory(o.value)}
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
      {CATEGORY_SCOPE_OPTIONS.map((o) => (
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
            label="Total Return"
            value={`${backtest.data.summary.total_return_pct >= 0 ? "+" : ""}${backtest.data.summary.total_return_pct}%`}
            color={backtest.data.summary.total_return_pct >= 0 ? "success" : "error"}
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
      subtitle={`Singleton performance across the portfolio scope — category ${categoryLabel}${isEquityCategory ? `, scope ${scopeLabel}` : ""}. The list ranks ½ PnL percentile + ½ negative risk percentile over the filtered peer group; click a row for its buy/sell chart.`}
      refreshTooltip="Refresh portfolio classification + performance (bypass cache)"
      errorPrefix="portfolio data"
      searchPlaceholder="Code or industry"
      itemKind={null}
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
        // The cascade's page rows: Category, then Category-Scope (its
        // child filter, equity categories only). The fragment dissolves
        // into the nav's Stack — each row spaces like the others.
        <>
          {categoryRow}
          {categoryScopeRow}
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
          <Alert severity="info">
            No portfolio performance rows in this scope yet — run
            <b> Run Strategy</b> on the Singleton page; the portfolio sync
            refreshes on every singleton run.
          </Alert>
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
