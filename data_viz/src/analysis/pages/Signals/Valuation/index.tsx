/**
 * Valuation signal page (default export) — /analysis/signals/valuation.
 *
 * The Analysis Signals "Valuation" page (2026-12-06), modelled on
 * Short-Term Movs (the signals pages' template — the
 * analysis-signal-ui skill): built on the shared analysis nav kit
 * (@/shared/components/sec-nav) like RecentMovements, and like it the
 * page REACTS TO THE CLASSIFICATION NAV'S CHOSEN CODE: a pick (code
 * search or an L3 chip) renders that one security's ValuationPanel —
 *
 *   • the valuation TYPE pick (PE; in the Debt scope Spread vs treasury /
 *     Spread vs policy),
 *   • the RULES above the chart — one row per rule, a (valuation type,
 *     valuation sub type) pair,
 *   • the CHART — one valuation curve per rule (several rules under a
 *     type = several curves),
 *   • the PERFORMANCE HISTORY below the chart.
 *
 * No gradient, no trigger, no per-security parameter input: valuation
 * does not trigger buy/sell (a reading has two SIDES — cheap /
 * expensive), the rule document's forward-extremes EVALUATION forecasts
 * the highs and lows at 1y / 2y / 3y / 5y from each side, and the rules
 * ship none as a start.
 *
 * SCOPE: the nightly computes only the IMPORTANT codes (`--codes
 * important`); a security whose data is not found, or is missing its
 * latest date, offers the panel's ad-hoc run button (the single-security
 * recompute through the analyzer area server).
 *
 *   • Equity scopes (etf / index / stock / industry): valuation type PE —
 *     the raw PE off analysis.pe; the level rule's curve is the PE.
 *   • Debt scope (the ChinaBond yield-curve tree): the pick is a CURVE
 *     and the TENOR rides the nav's Tenor next-level row (the
 *     RecentMovements pattern); the series '<curve>_<tenor>' carries the
 *     two spread types (bp; the treasury curve itself has no spread to
 *     itself — spread vs policy only).
 *
 * Nav sources: the equity scopes reuse the shared valuation universe
 * trees (pages/shared/valuationNav — the PE / Dividends pages'
 * endpoints); the debt scope is DEBT_NAV_SOURCE.
 */
import { useEffect, useMemo, useState } from "react";
import { Box, Chip, CircularProgress, Typography } from "@mui/material";
import {
  SecNavShell,
  useSecNav,
  DEBT_NAV_SOURCE,
  defaultDebtTenor,
} from "@/shared/components/sec-nav";
import type { SecNavSecType, SecNavThemesSource } from "@/shared/components/sec-nav";
import { ChipRow } from "@/shared/components/sec-classification/ChipRow";
import { useChartData } from "@/shared/charts/base-chart";
import {
  fetchDebtRoofFloorRegistry,
  invalidateCacheForPrefix,
} from "@/lib/api-client";
import type { ValuationSecType } from "@shared/types";
import { VALUATION_THEMES_SOURCES } from "@/analysis/pages/shared/valuationNav";
import { DEBT_ANALYTICS_API_PREFIX } from "@/analysis/pages/Debt/constants";
import ValuationPanel from "./ValuationPanel";
import { VALUATION_API_PREFIX } from "./valuationFamily";

/** Nav trees endpoints per sec_type — the equity scopes ride the shared
 *  valuation universe (the PE / Dividends pages' classification trees);
 *  the debt scope is the ChinaBond yield-curve tree (the pick is a
 *  CURVE — its tenor series carry the valuation curves). */
const THEMES_SOURCES: Partial<Record<SecNavSecType, SecNavThemesSource>> = {
  ...VALUATION_THEMES_SOURCES,
  debt: DEBT_NAV_SOURCE,
};

const CACHE_PREFIXES: Partial<Record<SecNavSecType, string[]>> = {
  etf: [VALUATION_API_PREFIX, "/api/analysis/valuation/"],
  index: [VALUATION_API_PREFIX, "/api/analysis/valuation/"],
  stock: [VALUATION_API_PREFIX, "/api/analysis/valuation/"],
  industry: [VALUATION_API_PREFIX, "/api/analysis/valuation/"],
  debt: [VALUATION_API_PREFIX, DEBT_ANALYTICS_API_PREFIX],
};

export default function ValuationPage() {
  const nav = useSecNav({
    themesSources: THEMES_SOURCES,
    dataLabel: "security",
    onInvalidateCache: () => {
      for (const prefix of CACHE_PREFIXES[nav.secType] ?? []) {
        invalidateCacheForPrefix(prefix);
      }
    },
  });

  // ---- The debt scope's TENOR next-level row (the RecentMovements
  //      pattern): the picked curve's registry tenors as chips under the
  //      nav's Debt row; the effective tenor names the series the panel
  //      shows. The registry is a light fetch riding nav.refreshKey. ----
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

  // ---- The effective security: the nav's chosen code; in the debt scope
  //      the picked curve at the effective tenor ('cgb_10y'). ----
  const secType = nav.secType as ValuationSecType;
  const code = isDebt
    ? nav.searchCode && effTenor
      ? `${nav.searchCode}_${effTenor}`
      : null
    : nav.searchCode;
  const name = isDebt
    ? nav.searchCode
      ? `${nav.findItemName(nav.searchCode) ?? nav.searchCode} ${effTenor ?? ""}`.trim()
      : null
    : nav.searchCode
      ? nav.findItemName(nav.searchCode)
      : null;

  return (
    <SecNavShell
      nav={nav}
      title="Valuation"
      backPath="/analysis/signals"
      backLabel="back to signals"
      subtitle="Security valuation, modelled on Short-Term Movs — the picked security's
            valuation rules above the chart with a curve per rule and the
            performance history below (PE for equities; the spread to the
            treasury curve / OMO policy rate for the debt curves)."
      secTypes={["etf", "index", "stock", "industry", "debt"]}
      refreshTooltip="Refresh the classification trees + valuation rows (bypass cache)"
      errorPrefix="valuation data"
      navRows={tenorRow}
    >
      {code ? (
        // keyed by the security: another pick is a fresh panel (never the
        // previous security's curves under the new name)
        <ValuationPanel
          key={`${secType}:${code}`}
          secType={secType}
          code={code}
          name={name ?? code}
          refreshKey={nav.refreshKey}
        />
      ) : (
        <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
          <Typography variant="body2" color="text.secondary">
            Pick a security via the classification nav or code search to see
            its valuation rules and curves.
          </Typography>
        </Box>
      )}
    </SecNavShell>
  );
}
