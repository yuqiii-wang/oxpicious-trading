/**
 * Margin Trends analysis page (default export).
 *
 * Built on the shared classification nav kit (SecNavShell + useSecNav, `margin`
 * scope). Two attributions (user-directed 2026-12-12 "for risk and margin
 * data, only show industry and exchange scope" — the former index / etf
 * attributions are no longer offered):
 *   • Scope row:
 *       - Exchange (default): exchange-only nav (SSE 上交所 | SZSE 深交所)
 *         plus the broad-market proxy Underlying selector inside navRows.
 *       - Industry: Sector/Strategy trees (no Exchange row, no L3 row — the
 *         L2 industry/theme IS the curve), plus the Category toggle
 *         (2026-12-12, user-directed "on UI on two diff category ETF vs
 *         Stock to show margin"): All (combined SUM(stock+etf)) | ETF (the
 *         ETF-member side) | Stock (the composition-union stock side,
 *         analysis.margin_industry_stock_composition).
 *   • CodeSearchBar (industry) + RefreshButton in SecNavShell.
 *   • MarginTrendsCharts (components/) — the plot for the selected scope:
 *       TOP grid — margin lines (Balance | Buy; Industry also Raw | Normalized
 *       and the Category toggle), selected highlighted, rest muted. BOTTOM
 *       grid — volatility-amplification view: daily return bars saturated by
 *       margin-buy-share tercile (drained → hyped), trailing-20d vol line.
 *       Below it, one HypedVsDrained regime chart per selected security.
 *
 * RONGZI (融资 / cash-borrow) only — RONQIN (融券 / sec borrow) EXCLUDED.
 */
import { useEffect, useMemo, useState } from "react";
import { Alert, Autocomplete, TextField, Typography } from "@mui/material";
import {
  SecNavShell,
  useSecNav,
  createMarginThemesSource,
  type SecNavThemesSource,
} from "@/shared/components/sec-nav";
import { ChipRow } from "@/shared/components/sec-classification/ChipRow";
import {
  MARGIN_EXCHANGE_OPTIONS,
  type NavScopeGroup,
  type NavScopeOption,
} from "@/shared/components/sec-classification/navScope";
import {
  fetchMarginTrendUnderlyings,
  invalidateCacheForPrefix,
} from "@/lib/api-client";
import type { MarginUnderlyingEntry } from "@shared/types";
import { MarginTrendsCharts } from "./components/MarginTrendsCharts";
import type { MarginAttribution } from "./constants";

/** The attribution Scope options — Exchange loads the exchange-only tree with
 *  SSE/SZSE; Industry loads the Sector/Strategy classification trees with the
 *  equity Exchange row hidden (its data aggregates across venues). */
const ATTRIBUTION_SCOPE_OPTIONS: ReadonlyArray<
  NavScopeOption<MarginAttribution>
> = [
  { value: "industry", label: "Industry", tree: "full", hideExchange: true },
  {
    value: "exchange",
    label: "Exchange",
    tree: "exchange-only",
    hideExchange: false,
  },
];

export default function MarginTrendsPage() {
  // Default view: Exchange attribution with 上交所 (SSE) selected.
  const [attribution, setAttribution] = useState<MarginAttribution>("exchange");
  // Exchange-attribution mapped underlying (broad-market index feeding the
  // daily-return / hyped-vs-drained views). Defaults to 沪深300 (000300).
  const [underlyingCode, setUnderlyingCode] = useState<string>("000300");
  const [underlyings, setUnderlyings] = useState<MarginUnderlyingEntry[]>([]);

  const isExchangeAttribution = attribution === "exchange";

  const themesSources = useMemo<{ margin: SecNavThemesSource }>(
    () => ({ margin: createMarginThemesSource(attribution) }),
    [attribution],
  );

  const nav = useSecNav({
    themesSources,
    defaultSecType: "margin",
    defaultExchange: "SS",
    sourceKey: attribution,
    dataLabel: "margin",
    partialSearch: true,
    onInvalidateCache: () =>
      invalidateCacheForPrefix("/api/analysis/margin-trends/"),
  });

  // Switching attribution drops any single-item pick from the prior grain
  // (e.g. an index code is invalid under ETF attribution).
  const handleAttributionChange = (next: MarginAttribution) => {
    if (next === attribution) return;
    nav.handleClearSearch();
    setAttribution(next);
  };

  // Keep exchange anchored on SS/SZ when in exchange attribution.
  const exchangeCode = nav.exchange === "SZ" ? "SZ" : "SS";

  // Default start when switching into a tree attribution while the nav is
  // pristine: 沪深300 (BROAD / broad_csi300 in the Strategy column), leaving
  // L3 on "All" so the industry-wide multi-security comparison opens first.
  const {
    loading: navLoading,
    sectors: navSectors,
    strategies: navStrategies,
    sectorId: navSectorId,
    industrySlug: navIndustrySlug,
    strategyId: navStrategyId,
    themeSlug: navThemeSlug,
    handleStrategyChange,
    handleThemeChange,
    handleSectorChange,
    handleIndustryChange,
  } = nav;
  useEffect(() => {
    if (isExchangeAttribution || navLoading) return;
    if (navSectorId || navIndustrySlug || navStrategyId || navThemeSlug) {
      return;
    }
    for (const strat of navStrategies) {
      const hit = strat.industries.find(
        (th) =>
          th.industry_slug === "broad_csi300" ||
          th.industry_label === "沪深300",
      );
      if (hit) {
        handleStrategyChange(strat.sector_id);
        handleThemeChange(hit.industry_slug);
        return;
      }
    }
    const firstSector = navSectors[0];
    const firstInd = firstSector?.industries[0];
    if (firstSector && firstInd) {
      handleSectorChange(firstSector.sector_id);
      handleIndustryChange(firstInd.industry_slug);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    isExchangeAttribution,
    navLoading,
    navSectors,
    navStrategies,
    navSectorId,
    navIndustrySlug,
    navStrategyId,
    navThemeSlug,
  ]);

  // Load the broad-market underlying options for the Exchange navRows row.
  useEffect(() => {
    if (!isExchangeAttribution) return;
    let cancelled = false;
    fetchMarginTrendUnderlyings()
      .then((opts) => {
        if (cancelled) return;
        setUnderlyings(opts);
        setUnderlyingCode((cur) =>
          opts.some((o) => o.code === cur) ? cur : (opts[0]?.code ?? cur),
        );
      })
      .catch(() => {
        // Non-fatal — default 000300 still works server-side.
      });
    return () => {
      cancelled = true;
    };
  }, [isExchangeAttribution, nav.refreshKey]);

  // Resolve the active industry_id from the selected Sector/Industry (LEFT)
  // or Strategy/Theme (RIGHT), or the exchange code ('SS'/'SZ') in Exchange
  // attribution.
  const effectiveIndustryId = useMemo(() => {
    if (isExchangeAttribution) return exchangeCode;
    if (nav.strategyId && nav.themeSlug) {
      const strat = nav.strategies.find((s) => s.sector_id === nav.strategyId);
      const theme = strat?.industries.find(
        (t) => t.industry_slug === nav.themeSlug,
      );
      return theme?.industry_id ?? null;
    }
    if (nav.sectorId && nav.industrySlug) {
      const sec = nav.sectors.find((s) => s.sector_id === nav.sectorId);
      const ind = sec?.industries.find(
        (i) => i.industry_slug === nav.industrySlug,
      );
      return ind?.industry_id ?? null;
    }
    return null;
  }, [
    isExchangeAttribution,
    exchangeCode,
    nav.sectors,
    nav.strategies,
    nav.sectorId,
    nav.industrySlug,
    nav.strategyId,
    nav.themeSlug,
  ]);

  const attributionScopeGroup: NavScopeGroup<MarginAttribution> = {
    key: "attribution",
    options: ATTRIBUTION_SCOPE_OPTIONS,
    value: attribution,
    onChange: handleAttributionChange,
  };

  const selectedUnderlying =
    underlyings.find((o) => o.code === underlyingCode) ?? null;

  const underlyingNavRow = isExchangeAttribution ? (
    <ChipRow label="Underlying" chipSize="small">
      <Autocomplete
        size="small"
        sx={{ minWidth: 240, maxWidth: 340 }}
        options={underlyings}
        value={selectedUnderlying}
        getOptionLabel={(opt) => `${opt.name} (${opt.code})`}
        isOptionEqualToValue={(opt, val) => opt.code === val.code}
        onChange={(_, val) => val && setUnderlyingCode(val.code)}
        renderInput={(params) => (
          <TextField {...params} placeholder="Broad-market proxy index" />
        )}
      />
      <Typography variant="caption" color="text.secondary">
        broad-market proxy for daily returns &amp; hyped-vs-drained regimes
      </Typography>
    </ChipRow>
  ) : undefined;

  const searchPlaceholder = "Industry (e.g. BANKS / 银行)";

  return (
    <SecNavShell
      nav={nav}
      title="Margin Trends"
      backPath="/analysis/derivatives"
      backLabel="back to derivatives"
      secTypes={["margin"]}
      extraScopeGroups={[attributionScopeGroup]}
      exchangeOptions={MARGIN_EXCHANGE_OPTIONS}
      skipDefaults
      showSearch={!isExchangeAttribution}
      searchPlaceholder={searchPlaceholder}
      navRows={underlyingNavRow}
      refreshTooltip="Refresh margin trends themes and series (bypass cache)"
      errorPrefix="Margin Trends data"
      hideContentWhileLoading={false}
      subtitle="Single-industry RONGZI (融资 / cash-borrow) margin flows: margin trends (toggle Industry | Exchange, Balance | Buy; Industry also Raw | Normalized = member-total vs per-member-average curve, and the Category toggle All | ETF | Stock = the combined SUM(stock+etf) curve vs the ETF-member side vs the composition-union stock side) with daily returns shaded by margin-buy-share intensity. The MA-Spread-style overlay group — Roof/Floor Trendlines (the window's rolling max/min lines), Roof/Floor Gaps (curve − trailing-window rolling min/max, band-offset right axis) and an EMA6 button (the balance curve's 6-day EMA drawn together with the main curve on the same y-axis; balance only) — rides Normalized industry mode (the combined All curve — the overlay views are computed on it only) and the Exchange scope directly; the three are exclusive, and on industry the member-change dates are skipped throughout (the lines break at the dots). Industry All/ETF = analysis.margin_industry_stats; Industry Stock = analysis.margin_industry_stock_composition (the member-index composition pattern); Exchange = official market-wide totals (analysis.exchange_margin_summary). RONQIN (融券) is excluded."
    >
      {!nav.loading && !effectiveIndustryId && (
        <Alert severity="warning">
          {isExchangeAttribution
            ? "Select an exchange to see its market-wide margin trends."
            : "Select an industry or theme to see its margin trends."}
        </Alert>
      )}
      {effectiveIndustryId && (
        <MarginTrendsCharts
          industryId={effectiveIndustryId}
          attribution={attribution}
          underlyingCode={isExchangeAttribution ? underlyingCode : null}
          refreshKey={nav.refreshKey}
        />
      )}
    </SecNavShell>
  );
}
