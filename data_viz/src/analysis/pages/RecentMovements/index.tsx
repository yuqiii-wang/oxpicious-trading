/**
 * Recent Movements signal page (default export) — /analysis/signals/recent-movements.
 *
 * Built on the shared analysis nav kit (@/shared/components/sec-nav):
 *   • SecNavShell — header (sec_type toggle ETF/Index/Stock · CodeSearchBar ·
 *     Refresh) + SecClassificationNav (two-level cascade L1 sector → L2
 *     industry + parallel strategy column + exchange filter row + L3
 *     security-level chips), fully wired from useSecNav
 *   • Content — once a security is picked (code search or L3 chip), the
 *     SignalTrendPanel renders the shared population controls strip (the
 *     SIGNAL pick + the OHLCV variant), the RULES panel
 *     (the code's signal_rules cells — replaced the retired
 *     depth-response CURVE overlay 2026-10-15), the shared
 *     SignalCodeTrendChart (daily
 *     trend via the shared OhlcChart, per sec_type baseline endpoint,
 *     carrying the code's FULL signal history as buy (green ▲ below the
 *     low) / sell (red ▼ above the high) markers — the same treatment as
 *     the live Trading Signals row expansion) with the signal-history
 *     panel beneath it (SignalHistoryPanel over the shared
 *     SignalRecordsTable — the live table style): one row per signal
 *     date, and a chart marker click expands that date's signals.
 *
 * (The Forecast bucket table section — the shared ForecastCard over the
 * analysis_forecasts mov_* tables — was REMOVED 2026-10-05 with the
 * forecast layer: the tier's rsi-pct signal strategies are computed
 * in-engine now and surface on the Trading Signals pages.)
 *
 * Nav trees sources per sec_type (baseline registries):
 *   ETF   → /api/etf-margin/themes + /api/etf-margin/strategy-themes
 *   Index → /api/index/themes + /api/index/strategy-themes
 *   Stock → /api/stock/themes + /api/stock/strategy-themes
 *   Debt  → /api/analysis/debt/themes (the ChinaBond yield-curve tree —
 *     L1 risk class → L2 curve family → the rating curve): picking ONE CURVE
 *     in the debt scope runs the Roof/Floor Trendlines signal rules on it
 *     (DebtCurveSignalPanel — a toggle bar switches between Roof/Floor
 *     Rejection / Roof/Floor Touch / Trendline Rejection; every type obeys
 *     the debt axiom: the BUY marker sits at the yield HIGH (the roof), the
 *     SELL marker at the yield LOW (the floor)), replacing the equity
 *     branch's OHLC/trend panel (curves have no OHLC of their own). Bond
 *     indices / ETFs ride as ordinary index / etf items under sector 债券,
 *     as before.
 *
 * The OPTIONS scope (2026-12-15, user-directed "in short term movs
 * signals add a scope options"): the sec-nav's options-UNDERLYING scope
 * (the shared createOptionsThemesSource — the venue's underlyings as one
 * chip row: CFFEX = the index options, SSE / SZSE = the ETF options). The
 * pick is an option UNDERLYING and the panel reads it on the venue's own
 * kind (CFFEX -> index, SSE / SZSE -> etf) with `familyScope = "options"`:
 * the two options -> underlying families alone (options_vix /
 * options_wall), each plotting the Analysis Options page's own chart for
 * its signal type with the buy / sell markers ON THE UNDERLYING's CLOSE
 * CURVE (SignalTrendPanel's doc).
 */
import { useEffect, useMemo, useState } from "react";
import { Box, Chip, CircularProgress, Typography } from "@mui/material";
import { SecNavShell, useSecNav, DEBT_NAV_SOURCE, createOptionsThemesSource, defaultDebtTenor } from "@/shared/components/sec-nav";
import type { SecNavSecType, SecNavThemesSource } from "@/shared/components/sec-nav";
import { ChipRow } from "@/shared/components/sec-classification/ChipRow";
import { useChartData } from "@/shared/charts/base-chart";
import type { CodeTrendSecType } from "@/ui/OhlcChart/codeTrendTypes";
import SignalTrendPanel from "./SignalTrendPanel";
import DebtCurveSignalPanel from "./DebtCurveSignalPanel";
import {
  fetchThemes as fetchEtfThemes,
  fetchEtfStrategyThemes,
  fetchIndexThemes,
  fetchIndexStrategyThemes,
  fetchStockThemes,
  fetchStockStrategyThemes,
  fetchDebtRoofFloorRegistry,
  invalidateCacheForPrefix,
} from "@/lib/api-client";
import { DEBT_ANALYTICS_API_PREFIX } from "../Debt/constants";

/** Nav trees endpoints per sec_type (baseline classification registries).
 *  Industry is excluded — the registry endpoints are classification-tree
 *  sources and industry entities sit above that taxonomy; "all" has no
 *  tree either (locked exchange-only nav), and "text" is not offered here
 *  (Partial — the page lists etf / index / stock / debt / options). */
const THEMES_SOURCES: Partial<Record<SecNavSecType, SecNavThemesSource>> = {
  etf: {
    themes: (exchange) => fetchEtfThemes(exchange),
    strategyThemes: (exchange) => fetchEtfStrategyThemes(exchange),
  },
  index: {
    themes: (exchange) => fetchIndexThemes(exchange),
    strategyThemes: (exchange) => fetchIndexStrategyThemes(exchange),
  },
  stock: {
    themes: (exchange) => fetchStockThemes(exchange),
    strategyThemes: (exchange) => fetchStockStrategyThemes(exchange),
  },
  // The debt scope: the ChinaBond yield-curve tree (no strategy column,
  // no exchange row — the source ignores the exchange arg) — the pick
  // IS the curve the rule runs on.
  debt: DEBT_NAV_SOURCE,
  // The options scope: the venue's option underlyings as one chip row
  // (the shared options-UNDERLYING source the Options page's nav uses).
  options: createOptionsThemesSource(),
};

const CACHE_PREFIXES: Partial<Record<SecNavSecType, string[]>> = {
  etf: ["/api/etf-margin/themes", "/api/etf-margin/strategy-themes"],
  index: ["/api/index/themes", "/api/index/strategy-themes"],
  stock: ["/api/stock/themes", "/api/stock/strategy-themes"],
  debt: [DEBT_ANALYTICS_API_PREFIX],
  options: ["/api/szse-options/underlyings"],
};

/** The options scope's picked venue -> the underlying's kind (CFFEX lists
 *  the INDEX options; SSE / SZSE the ETF options — the same split the
 *  options api-client's venueToTargetType reads). */
const optionsTargetSecType = (exchange: string | null): CodeTrendSecType =>
  exchange === "CFFEX" ? "index" : "etf";

export default function RecentMovementsPage() {
  // Shared nav: sec_type toggle + code search + classification selection.
  // (onInvalidateCache's closure only fires on a later Refresh click, so
  // reading nav.secType inside it is safe.)
  const nav = useSecNav({
    themesSources: THEMES_SOURCES,
    dataLabel: "classification",
    onInvalidateCache: () => {
      for (const prefix of CACHE_PREFIXES[nav.secType]) {
        invalidateCacheForPrefix(prefix);
      }
    },
  });

  // ---- The debt scope's TENOR next-level row (2026-12-01, user-directed
  //      "move Tenor to classification nav debt scope as the next level
  //      filter"): the picked curve's registry tenors as chips under the
  //      nav's Debt row; the picked tenor drives the curve signal panel
  //      (the panel's own chip row is gone). The registry is a light
  //      fetch; the page Refresh's debt-prefix invalidation drops its
  //      cache entry, so it rides nav.refreshKey. ----
  const isDebt = nav.secType === "debt";
  const registry = useChartData(
    () => (isDebt ? fetchDebtRoofFloorRegistry() : Promise.resolve(null)),
    [isDebt, nav.refreshKey],
  );
  const curveTenors = useMemo(() => {
    if (!isDebt || nav.searchCode == null) return [];
    const seen: string[] = [];
    for (const r of registry.data?.rows ?? []) {
      if (r.curve === nav.searchCode && !seen.includes(r.tenor)) {
        seen.push(r.tenor);
      }
    }
    return seen;
  }, [isDebt, nav.searchCode, registry.data]);
  const [pickedTenor, setPickedTenor] = useState<string | null>(null);
  // A curve switch invalidates the pick (a different registry axis).
  useEffect(() => {
    setPickedTenor(null);
  }, [nav.searchCode]);
  const effTenor = pickedTenor ?? defaultDebtTenor(curveTenors);
  const tenorRow =
    isDebt &&
    nav.searchCode != null &&
    (curveTenors.length > 0 || registry.loading) ? (
      <ChipRow label="Tenor" chipSize="small">
        {curveTenors.map((t) => (
          <Chip
            key={t}
            label={t}
            size="small"
            clickable
            color={effTenor === t ? "primary" : "default"}
            variant={effTenor === t ? "filled" : "outlined"}
            onClick={() => setPickedTenor(effTenor === t ? null : t)}
            sx={{ fontSize: "0.7rem", height: 22 }}
          />
        ))}
        {registry.loading && (
          <CircularProgress size={16} sx={{ alignSelf: "center", ml: 0.5 }} />
        )}
      </ChipRow>
    ) : undefined;

  return (
    <SecNavShell
      nav={nav}
      title="Short-Term Movs"
      backPath="/analysis/signals"
      backLabel="back to signals"
      subtitle="Per-security recent price-movement signals — pick a security via
            the classification nav or code search to see its signal-marked
            price trend (buy/sell markers over the full signal history).
            In the Debt scope the pick is a yield CURVE: the curve signal
            rules run on it with a signal-type toggle bar (Roof/Floor
            Rejection / Roof/Floor Touch / Trendline Rejection / Policy
            Bound / Stock-Bond See-Saw — each type's own BUY/SELL triggers
            are the RULES above the chart); the tenor rides the nav's
            Tenor row."
      secTypes={["etf", "index", "stock", "debt", "options"]}
      refreshTooltip="Refresh the classification trees (bypass cache)"
      errorPrefix="classification data"
      navRows={tenorRow}
    >
      {nav.searchCode ? (
        nav.secType === "debt" ? (
          <DebtCurveSignalPanel curve={nav.searchCode} tenor={effTenor} />
        ) : nav.secType === "options" ? (
          // The options scope: the underlying read on its venue's kind,
          // the two options families alone
          <SignalTrendPanel
            secType={optionsTargetSecType(nav.exchange)}
            code={nav.searchCode}
            name={nav.findItemName(nav.searchCode)}
            familyScope="options"
          />
        ) : (
          <SignalTrendPanel
            // The toggle above offers etf/index/stock for the code-trend
            // panel — industry never reaches it (no OHLC source there),
            // and the debt scope branches to the curve signal rule above.
            secType={nav.secType as CodeTrendSecType}
            code={nav.searchCode}
            name={nav.findItemName(nav.searchCode)}
          />
        )
      ) : (
        <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
          <Typography variant="body2" color="text.secondary">
            Pick a security via the classification nav or code search to see
            its signal-marked price trend.
          </Typography>
        </Box>
      )}
    </SecNavShell>
  );
}
