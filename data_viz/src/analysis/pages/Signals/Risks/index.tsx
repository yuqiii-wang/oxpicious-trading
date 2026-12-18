/**
 * Risks signal page (default export) — /analysis/signals/risks.
 *
 * The Analysis Signals "Risks" page (2026-12-08), structural twin of
 * Signals/Valuation/index.tsx and modelled on Short-Term Movs: built on
 * the shared analysis nav kit (@/shared/components/sec-nav). A pick
 * (code search or an L3 chip) renders that security's RisksPanel —
 *
 *   • the risk TYPE pick (Margin — margin financing balance 融资余额;
 *     Roof/Floor Gaps — the MA-Spread Roof/Floor Gaps import, the
 *     close's range position, 2026-12-12),
 *   • the RULES above the chart — one row per (risk type · sub type),
 *   • the CHART — one risk curve per rule (default % own-history rank
 *     with high / low side zones — the generic positional sides,
 *     user-directed 2026-12-11, plus year pagination and ad-hoc
 *     Build / Update button),
 *   • the PERFORMANCE HISTORY below the chart (1y / 2y / 3y / 5y highs
 *     and lows across both the risk curve and the underlying price).
 *
 * The risk TYPE each scope carries is the pipeline's rules registry:
 *   • ETF / Index / Stock — the Roof/Floor Gaps family (2026-12-12,
 *     user-directed "add for all etf/index/stock the Roof/Floor Gaps as
 *     a new risk rule"; the equity scopes had been dropped 2026-12-12
 *     and return carrying the gap rule);
 *   • Industry — BOTH types (2026-12-12, user-directed "update for
 *     industry as well"): the MARGIN rule (the per-member-NORMALIZED
 *     STOCK margin balance curve — user-directed "for industry, let
 *     use stock margin, not etf"; the ETF side stays out) AND the
 *     Roof/Floor Gaps family over the industry composites the
 *     ma-spread roof/floor lines cover. The Sector/Strategy trees (the
 *     L2 industry/theme IS the pick) list the union of the two
 *     carriers.
 *   • Exchange — the MARGIN rule only, on the two venues' OFFICIAL
 *     market-wide totals (2026-12-12, user-directed "for analysis
 *     signals risk margin, only industry and exchange are included,
 *     remove other scopes" — margin's second scope; the picked venue
 *     'SS' / 'SZ' rides the nav's Exchange row — the exchange-only
 *     tree, the Margin Trends attribution's shape).
 */
import { Box, Typography } from "@mui/material";
import { SecNavShell, useSecNav } from "@/shared/components/sec-nav";
import type { SecNavSecType, SecNavThemesSource } from "@/shared/components/sec-nav";
import { MARGIN_EXCHANGE_OPTIONS } from "@/shared/components/sec-classification/navScope";
import {
  fetchRiskStrategyThemes,
  fetchRiskThemes,
  invalidateCacheForPrefix,
} from "@/lib/api-client";
import type { RiskSecType } from "@shared/types";
import RisksPanel from "./RisksPanel";
import { RISKS_API_PREFIX } from "./risksFamily";

const THEMES_SOURCES: Partial<Record<SecNavSecType, SecNavThemesSource>> = {
  etf: {
    themes: (exchange) => fetchRiskThemes("etf", exchange),
    strategyThemes: (exchange) => fetchRiskStrategyThemes("etf", exchange),
  },
  index: {
    themes: (exchange) => fetchRiskThemes("index", exchange),
    strategyThemes: (exchange) => fetchRiskStrategyThemes("index", exchange),
  },
  stock: {
    themes: (exchange) => fetchRiskThemes("stock", exchange),
    strategyThemes: (exchange) => fetchRiskStrategyThemes("stock", exchange),
  },
  industry: {
    themes: (exchange) => fetchRiskThemes("industry", exchange),
    strategyThemes: (exchange) => fetchRiskStrategyThemes("industry", exchange),
  },
  // NO exchange entry — the exchange-only tree uses the nav's Exchange
  // row alone (useSecNav loads no trees for it)
};

export default function RisksPage() {
  const nav = useSecNav({
    themesSources: THEMES_SOURCES,
    // Industry is the page's landing scope (the margin rule's home; the
    // nav kit's defaultSecType "index" would land on the gap rule).
    defaultSecType: "industry",
    dataLabel: "security",
    onInvalidateCache: () => {
      invalidateCacheForPrefix(RISKS_API_PREFIX);
    },
  });

  const secType = nav.secType as RiskSecType;
  // the EXCHANGE scope's pick is the venue itself — it rides the nav's
  // Exchange row ('SS' / 'SZ'), not a code search
  const isExchange = secType === "exchange";
  const code = isExchange ? nav.exchange : nav.searchCode;
  const name = code
    ? isExchange
      ? (MARGIN_EXCHANGE_OPTIONS.find((o) => o.value === code)?.label ?? code)
      : (nav.findItemName(code) ?? code)
    : null;

  return (
    <SecNavShell
      nav={nav}
      title="Risks"
      backPath="/analysis/signals"
      backLabel="back to signals"
      subtitle="Risk gauges modelled on Signals Valuation — a risk curve per rule
            (Margin 融资余额, Roof/Floor Gaps) above the chart and the
            month-end forecast performance history below, over the equity,
            industry and exchange scopes."
      secTypes={["etf", "index", "stock", "industry", "exchange"]}
      exchangeOptions={MARGIN_EXCHANGE_OPTIONS}
      refreshTooltip="Refresh the classification trees + risk rows (bypass cache)"
      errorPrefix="risk data"
    >
      {code ? (
        <RisksPanel
          key={`${secType}:${code}`}
          secType={secType}
          code={code}
          name={name ?? code}
          refreshKey={nav.refreshKey}
        />
      ) : (
        <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
          <Typography variant="body2" color="text.secondary">
            Pick a security, an industry or an exchange venue to see its
            risk rules and curves.
          </Typography>
        </Box>
      )}
    </SecNavShell>
  );
}
