/**
 * Securities Holdings analysis page (default export).
 *
 * Built on the shared analysis nav kit (@/shared/components/sec-nav):
 *   • SecNavShell — header (CodeSearchBar + Refresh) + SecClassificationNav
 *     with TWO scopes (ETF + Stock — the Scope row un-hides itself once a
 *     second sec type exists): L1 sector → L2 industry + parallel strategy →
 *     theme + exchange filter row + L3 chips, fully wired from useSecNav.
 *   • View toggle (ETF scope only — stock scope is holders-only, the
 *     composition endpoints serve ETF/index compositions): NavToggleGroup
 *     switching the body between
 *       – industry: QuarterlyCompositionBars (per-quarter 100%-stacked
 *         holdings-by-industry bars, tracking-index fallback server-side);
 *       – holders: HoldersPanel (前十大股东 / 前十名份额持有人 per periodic
 *         report — holder-class mix bars + the printed top-10 table).
 *
 * Backed by /api/{etf-margin,stock}/themes* + /api/sec-composition/quarterly
 * + /api/sec-composition + /api/sec-holders*.
 */
import { Alert, Box, Typography } from "@mui/material";
import { SecNavShell, useSecNav } from "@/shared/components/sec-nav";
import NavToggleGroup from "@/shared/components/sec-classification/NavToggleGroup";
import type { NavToggleOption } from "@/shared/components/sec-classification/NavToggleGroup";
import { useDocs } from "@/shared/docs";
import {
  fetchThemes,
  fetchEtfStrategyThemes,
  fetchStockThemes,
  fetchStockStrategyThemes,
  invalidateCacheForPrefix,
} from "@/lib/api-client";
import { useEffect, useState } from "react";
import QuarterlyCompositionBars from "./QuarterlyCompositionBars";
import HoldersPanel from "./HoldersPanel";

type HoldingsView = "industry" | "holders";

/** Nav trees endpoints (ETF + Stock scopes). */
const THEMES_SOURCES = {
  etf: {
    themes: (exchange: string | null) => fetchThemes(exchange),
    strategyThemes: (exchange: string | null) => fetchEtfStrategyThemes(exchange),
  },
  stock: {
    themes: (exchange: string | null) => fetchStockThemes(exchange),
    strategyThemes: (exchange: string | null) => fetchStockStrategyThemes(exchange),
  },
};

const VIEW_OPTIONS: NavToggleOption<HoldingsView>[] = [
  { value: "industry", label: "Industry" },
  { value: "holders", label: "Holders" },
];

export default function EtfHoldingsPage() {
  // Shared nav: code search + classification selection. TWO sec types →
  // the Scope row renders the ETF | Stock toggle (setSecType resets the
  // trees + selection so no stale cross-scope data leaks through).
  const nav = useSecNav({
    themesSources: THEMES_SOURCES,
    defaultSecType: "etf",
    dataLabel: "classification",
    onInvalidateCache: () => {
      invalidateCacheForPrefix("/api/etf-margin/themes");
      invalidateCacheForPrefix("/api/etf-margin/strategy-themes");
      invalidateCacheForPrefix("/api/stock/themes");
      invalidateCacheForPrefix("/api/stock/strategy-themes");
    },
  });

  // The industry|holders body view. Stock scope is HOLDERS-ONLY (the
  // composition endpoints serve ETF/index compositions) — switching to
  // stock forces holders; the toggle shows only on the ETF scope.
  const [view, setView] = useState<HoldingsView>("industry");
  useEffect(() => {
    if (nav.secType !== "etf" && view !== "holders") setView("holders");
  }, [nav.secType, view]);

  // Resolve the selected security's display name from either classification
  // tree (industry LEFT column first, then strategy RIGHT column).
  const selectedName = nav.searchCode ? nav.findItemName(nav.searchCode) : undefined;

  const docs = useDocs();
  return (
    <SecNavShell
      nav={nav}
      secTypes={["etf", "stock"]}
      title="Securities Holdings"
      backPath="/analysis/commons"
      backLabel="back to commons"
      subtitle={docs.text("ui.etf-holdings.page", { label: nav.headerLabel })}
      refreshTooltip="Refresh classification tree (bypass cache)"
      errorPrefix="Securities classification"
      headerExtra={
        nav.secType === "etf" ? (
          <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
            <Typography variant="caption" color="text.secondary">
              View
            </Typography>
            <NavToggleGroup<HoldingsView>
              value={view}
              options={VIEW_OPTIONS}
              onChange={setView}
              ariaLabel="holdings view"
            />
          </Box>
        ) : null
      }
      // The body panels fetch their own data per code — keep them mounted
      // (no spinner swap) while the nav trees reload.
      hideContentWhileLoading={false}
    >
      {!nav.searchCode && (
        <Alert severity="info" icon={false}>
          Pick a security from the classification nav above (L3 chips) or
          search for a code — its industry composition (ETF) or holder
          tables (stock / ETF holders view) load here.
        </Alert>
      )}
      {nav.searchCode && view === "industry" && nav.secType === "etf" && (
        <QuarterlyCompositionBars
          key={`industry-${nav.searchCode}`}
          code={nav.searchCode}
          name={selectedName}
        />
      )}
      {nav.searchCode && view === "holders" && (
        <HoldersPanel
          key={`holders-${nav.secType}-${nav.searchCode}`}
          code={nav.searchCode}
          name={selectedName}
          secType={nav.secType}
        />
      )}
    </SecNavShell>
  );
}
