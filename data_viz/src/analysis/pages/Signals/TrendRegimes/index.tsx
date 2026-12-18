/**
 * Trends & Regimes signal page (default export) — /analysis/signals/trend-regimes.
 *
 * The Analysis Signals "Trends & Regimes" page (2026-12-14, renamed from
 * "Metadata" 2026-12-16; user-directed "in
 * analysis signal add a new card metadata, which is to describe the day
 * signal meta ... both have existing data in DB, import them as the
 * underlying to display, no duplicate computation, but need to write rules
 * (reference valuation rules)"), modelled on Short-Term Movs and the
 * Valuation / Risks twins: built on the shared analysis nav kit
 * (@/shared/components/sec-nav). A pick (code search or an L3 chip)
 * renders that security's TrendRegimesPanel —
 *
 *   • the TREND-REGIME TYPE pick (Trend Regimes — the price trend + the market
 *     regime, the (trend, regime) day context every signal rule cell splits
 *     on; MA-Chain Alignment — the five-leg moving-average chain) — owned
 *     by the page, following the user across codes,
 *   • the RULES above the chart — one row per (trend-regime type · sub type),
 *   • the CHART — one day-state lane per rule (the rules' UNDERLYING rows,
 *     imported never recomputed; year pagination),
 *   • the HISTORY below the chart — the rules' same-state runs.
 *
 * The rules each scope carries are the pipeline's registry
 * (analysis.analysis_signals.trend_regimes): the equity scopes carry all three
 * rules (trend / regime / alignment); the industry scope carries regime +
 * alignment (analysis.trend_days holds no industry rows).
 *
 * Nav trees: the shared MA-Spread universe endpoints — the codes with rows
 * in analysis.mov_ave_spreads_detail, the alignment rule's own store (the
 * page lists what its data carries; a code whose trend / regime store holds
 * no rows still carries the alignment rule).
 */
import { useState } from "react";
import { Box, Typography } from "@mui/material";
import { SecNavShell, useSecNav } from "@/shared/components/sec-nav";
import type { SecNavSecType, SecNavThemesSource } from "@/shared/components/sec-nav";
import {
  fetchMovAveSpreadStrategyThemes,
  fetchMovAveSpreadThemes,
  invalidateCacheForPrefix,
} from "@/lib/api-client";
import type { TrendRegimesSecType } from "@shared/types";
import TrendRegimesPanel, {
  type TrendRegimeTypePick,
} from "./TrendRegimesPanel";
import { TREND_REGIMES_API_PREFIX } from "./trendRegimesMeta";

const THEMES_SOURCES: Partial<Record<SecNavSecType, SecNavThemesSource>> = {
  etf: {
    themes: (exchange) => fetchMovAveSpreadThemes("etf", exchange),
    strategyThemes: (exchange) => fetchMovAveSpreadStrategyThemes("etf", exchange),
  },
  index: {
    themes: (exchange) => fetchMovAveSpreadThemes("index", exchange),
    strategyThemes: (exchange) => fetchMovAveSpreadStrategyThemes("index", exchange),
  },
  stock: {
    themes: (exchange) => fetchMovAveSpreadThemes("stock", exchange),
    strategyThemes: (exchange) => fetchMovAveSpreadStrategyThemes("stock", exchange),
  },
  industry: {
    themes: (exchange) => fetchMovAveSpreadThemes("industry", exchange),
    strategyThemes: (exchange) => fetchMovAveSpreadStrategyThemes("industry", exchange),
  },
};

export default function TrendRegimesPage() {
  const nav = useSecNav({
    themesSources: THEMES_SOURCES,
    dataLabel: "security",
    onInvalidateCache: () => {
      invalidateCacheForPrefix(TREND_REGIMES_API_PREFIX);
      invalidateCacheForPrefix("/api/analysis/mov-ave-spread/themes");
      invalidateCacheForPrefix("/api/analysis/mov-ave-spread/strategy-themes");
    },
  });

  const code = nav.searchCode;
  const name = code ? (nav.findItemName(code) ?? code) : null;

  // the trend-regime TYPE pick lives HERE (not in the panel): the panel is
  // keyed by the code and remounts on every pick, and the user's type
  // pick follows them across codes
  const [pick, setPick] = useState<TrendRegimeTypePick | null>(null);

  return (
    <SecNavShell
      nav={nav}
      title="Trends & Regimes"
      backPath="/analysis/signals"
      backLabel="back to signals"
      subtitle="The day signal meta, modelled on Signals Valuation — a rule per
            day-context state store (Trend Regimes: the price trend + the
            market regime; MA-Chain Alignment) above the chart with the
            close curve shaded by the picked vocabulary's day states (the
            trend / regime toggle), its evidence lane under it and the
            same-state runs below, over the equity and industry scopes.
            The states are imported from their owning pipelines' tables —
            nothing is recomputed here."
      secTypes={["etf", "index", "stock", "industry"]}
      refreshTooltip="Refresh the classification trees + trend-regime rows (bypass cache)"
      errorPrefix="trend-regimes data"
    >
      {code ? (
        <TrendRegimesPanel
          key={`${nav.secType}:${code}`}
          secType={nav.secType as TrendRegimesSecType}
          code={code}
          name={name ?? code}
          refreshKey={nav.refreshKey}
          pick={pick}
          onPick={setPick}
        />
      ) : (
        <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
          <Typography variant="body2" color="text.secondary">
            Pick a security or an industry to see its day-context rules and
            state timeline.
          </Typography>
        </Box>
      )}
    </SecNavShell>
  );
}
