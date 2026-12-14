/**
 * Custom signals page (default export) — /analysis/signals/custom.
 *
 * The CUSTOM rules tier (2026-12-10; CELL MIGRATION 2026-12-11): a
 * lightweight signal family with its OWN table pair
 * (analysis_signals.{custom_rules, custom_signals}, modelled on the
 * signal tier's pair), FIRED AS DEFINED — no measured gate; the rules
 * rows are the CELL grammar of the Short-Term Movs rules panel (one
 * per sub signal · trend · pooled regime · action; the fire-day trend
 * via the shared trend classification, is_valid the informational
 * side-bar reading). Rules: open_close_gap (BUY on a
 * small-body day closing a ≥5-day ≥60%-down stretch — the cutoff is
 * the stretch's first day; SELL the up mirror, exit timing),
 * ema6_slope_gap (SELL the narrow-gap day — the shared gap reading
 * below 0.4σ — inside a ≥5-day consistent rising-EMA6-slope stretch
 * ending the day before the trigger; BUY the falling mirror) and
 * ema6_slope_deacceleration (2026-12-12 as the SELL-ONLY
 * ema6_slope_drop; renamed + given the BUY mirror the same day — the
 * turn sub rule ema6_slope_turn removed the same day: after a ≥2-day
 * stretch of EMA6 slope ABOVE (sell) / BELOW (buy) its own trailing
 * 255-row average — shifted 1, the day's own slope never enters its
 * own average — the day whose gap reading exceeds 1.0σ and whose
 * curvature (the slope's own one-row change) has turned AGAINST the
 * stretch beyond a noise floor fires — SELL the climb's rollover
 * (exit timing), BUY the decline's deacceleration (reversal)). The
 * NO-ACTION rule no_jump (2026-12-13, sub type 6604): the day whose
 * CLOSE-TO-CLOSE gap reads beyond 4.5σ of the gauge's own trailing
 * 2-year (510-row) std records a NO BUY and a NO SELL row at a fixed
 * negative confidence — neither buy nor sell on a jump day (the bar
 * set by a 2-year audit: the smallest bar whose jump days stay rare in
 * every scope AND whose next jump day comes within 5 traded rows at
 * least twice as often as on the other days — the extremes cluster).
 * The FIVE ONE-SIDED no-action rules (2026-12-13, sub types
 * 6605..6609) resolve the jump day by its PRIOR KNOWLEDGE — the
 * prior-5-traded-row EMA6 move, the day's turnover against the code's
 * own normal, the ETF universe's jump breadth — into ONE row, the
 * action they advise against (no_climax_buy, no_breakout_sell,
 * no_capitulation_sell, no_lone_jump_buy; no_panic_sell reads a
 * NON-jump day's distance below its EMA6), and No Jump keeps the
 * direction-neutral remainder.
 * The pick strip groups the EMA6-slope rules under the ONE EMA6 Slope
 * family pick (2026-12-12, user-directed — a client-side grouping in
 * customMeta.ts; the DB/API rows keep their own sub types and the
 * rules/history panels show the per-rule sub types); the six no-action
 * rules ride the ONE No Action family pick.
 *
 * Modelled on the RecentMovements page shell (the § 0 template): the
 * shared SecNavShell (sec_type toggle ETF/Index/Stock + code search +
 * classification trees — the equity scopes only; the rule reads
 * open/close, so no debt scope) and the CustomPanel content — the pick
 * strip, the RULES above the chart, the OHLC code-trend chart with the
 * fired events as buy/sell markers, and the HISTORY (cutoff-date rows)
 * below.
 */
import { Box, Typography } from "@mui/material";
import { SecNavShell, useSecNav } from "@/shared/components/sec-nav";
import type { SecNavSecType, SecNavThemesSource } from "@/shared/components/sec-nav";
import type { CustomSecType } from "@shared/types";
import CustomPanel from "./CustomPanel";
import {
  fetchThemes as fetchEtfThemes,
  fetchEtfStrategyThemes,
  fetchIndexThemes,
  fetchIndexStrategyThemes,
  fetchStockThemes,
  fetchStockStrategyThemes,
  invalidateCacheForPrefix,
} from "@/lib/api-client";

/** Nav trees endpoints per sec_type (the equity registries — the CUSTOM
 *  tier's scopes; industry/debt are out — the rule reads open/close). */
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
};

const CACHE_PREFIXES: Partial<Record<SecNavSecType, string[]>> = {
  etf: ["/api/etf-margin/themes", "/api/etf-margin/strategy-themes"],
  index: ["/api/index/themes", "/api/index/strategy-themes"],
  stock: ["/api/stock/themes", "/api/stock/strategy-themes"],
};

export default function CustomSignalsPage() {
  const nav = useSecNav({
    themesSources: THEMES_SOURCES,
    dataLabel: "classification",
    onInvalidateCache: () => {
      for (const prefix of CACHE_PREFIXES[nav.secType]) {
        invalidateCacheForPrefix(prefix);
      }
    },
  });

  return (
    <SecNavShell
      nav={nav}
      title="Custom"
      backPath="/analysis/signals"
      backLabel="back to signals"
      subtitle="The CUSTOM rules tier — lightweight signal rules fired as defined
            (no measured gate; the Short-Term Movs cell grammar): the
            Open-Close Gap / EMA6-slope / No Action rule families above the
            chart, the fired events below — each rule row's knowledge
            carries its full trigger conditions."
      secTypes={["etf", "index", "stock"]}
      refreshTooltip="Refresh the classification trees (bypass cache)"
      errorPrefix="classification data"
    >
      {nav.searchCode ? (
        <CustomPanel
          secType={nav.secType as CustomSecType}
          code={nav.searchCode}
          name={nav.findItemName(nav.searchCode)}
        />
      ) : (
        <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
          <Typography variant="body2" color="text.secondary">
            Pick a security via the classification nav or code search to see
            its custom rules and fired signals.
          </Typography>
        </Box>
      )}
    </SecNavShell>
  );
}
