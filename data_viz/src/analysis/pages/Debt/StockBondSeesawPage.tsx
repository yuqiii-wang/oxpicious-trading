/**
 * Debt — Stock-Bond See-Saw page (/analysis/debt/stock-bond-seesaw): WHICH
 * index's daily return is read against the ChinaBond treasury yield's
 * change (股债跷跷板).
 *
 * Built on the shared analysis nav kit (@/shared/components/sec-nav):
 * SecNavShell (back + title + index code search + Refresh) over the
 * classification nav bar (SecClassificationNav — L1 sector → L2 industry,
 * the parallel L1 strategy → L2 theme, the exchange filter and the L3
 * Index chips), driven by the INDEX themes tree — every index with daily
 * bars, the see-saw's source (it needs a close, not a PE). The panel
 * (StockBondSeesawChart) follows the selected index.
 *
 * Nav scope (2026-11-29, user-directed "for all debt-equity related
 * analysis plots … only broadmarket indexes are included, disable other
 * index; implement for other cards as well"): the same broad-market
 * FLAGSHIP scope as the Equity-Bond Premium page (useDebtEquityScope) —
 * every other index chip renders disabled. See ./navScope.
 *
 * Run scope: the nightly analysis.debt_analytics builds the see-saw for
 * EVERY index (the conventions skill's "Run scope"); a pick with no rows
 * yet — or one lagging its close source — is built on demand from the
 * panel's build button (the same --code run also refreshes the index's
 * equity-bond premium). The nav scope narrows what can be PICKED here,
 * never what the table holds.
 *
 * The CGB YIELD TENOR is the NAV's Tenor next-level row (2026-12-01,
 * user-directed "move Tenor to classification nav debt scope as the next
 * level filter" — the same move across every analysis debt chart): the
 * page owns the pick and passes it to the panel — the card's in-card
 * toggle is gone.
 */
import { useState } from "react";
import { Alert, Chip } from "@mui/material";
import { SecNavShell, useSecNav } from "@/shared/components/sec-nav";
import { ChipRow } from "@/shared/components/sec-classification/ChipRow";
import { SEESAW_TENOR_SERIES } from "@/theme/chart-palette";
import type { DebtSeesawTenor } from "@shared/types";
import {
  fetchIndexStrategyThemes,
  fetchIndexThemes,
  invalidateCacheForPrefix,
} from "@/lib/api-client";
import StockBondSeesawChart from "./StockBondSeesawChart";
import { DEBT_ANALYTICS_API_PREFIX } from "./constants";
import { BROAD_MARKET_SCOPE_MESSAGE, useDebtEquityScope } from "./navScope";

// The index tree's two endpoints (the cache a Refresh drops) — the same
// sources the Short-Term Movs page's Index mode reads.
const INDEX_THEMES_SOURCE = {
  themes: (exchange: string | null) => fetchIndexThemes(exchange),
  strategyThemes: (exchange: string | null) => fetchIndexStrategyThemes(exchange),
};
const INDEX_TREE_CACHE_PREFIXES = ["/api/index/themes", "/api/index/strategy-themes"];

export default function DebtStockBondSeesawPage() {
  // Index only (no sec_type toggle): the see-saw reads an index's return.
  // The nav scope reloads with the page Refresh (see the premium page).
  const [scopeKey, setScopeKey] = useState(0);
  const scope = useDebtEquityScope(scopeKey);
  const nav = useSecNav({
    themesSources: { index: INDEX_THEMES_SOURCE },
    defaultSecType: "index",
    dataLabel: "classification",
    isCodeAllowed: scope.isCodeAllowed,
    codeRefusedMessage: BROAD_MARKET_SCOPE_MESSAGE,
    onInvalidateCache: () => {
      invalidateCacheForPrefix(DEBT_ANALYTICS_API_PREFIX);
      for (const prefix of INDEX_TREE_CACHE_PREFIXES) {
        invalidateCacheForPrefix(prefix);
      }
      setScopeKey((k) => k + 1);
    },
  });
  const code = nav.searchCode;

  // ---- The nav's TENOR next-level row: the CGB yield tenor the panel
  //      reads (the see-saw's debt axis). Always exactly one pick — the
  //      table's columns are keyed per tenor (a click on the picked chip
  //      keeps it). ----
  const [tenor, setTenor] = useState<DebtSeesawTenor>("10y");
  const tenorRow = (
    <ChipRow label="Tenor" chipSize="small">
      {SEESAW_TENOR_SERIES.map((s) => (
        <Chip
          key={s.tenor}
          label={s.label}
          size="small"
          clickable
          color={tenor === s.tenor ? "primary" : "default"}
          variant={tenor === s.tenor ? "filled" : "outlined"}
          onClick={() => setTenor(s.tenor)}
          sx={{ fontSize: "0.7rem", height: 22 }}
        />
      ))}
    </ChipRow>
  );
  return (
    <SecNavShell
      nav={nav}
      title="Stock-Bond See-Saw (股债跷跷板)"
      backPath="/analysis/debt"
      backLabel="Back to Debt analyses"
      subtitle="the index's daily return against the ChinaBond treasury yield's change (1Y / 5Y / 10Y / 30Y): rolling correlation / beta, the calendar-year and the since-2020 correlation (analysis.debt_stock_bond_seesaw). Positive = the see-saw (stocks up → yields up); negative = stocks and bonds up together. Nav scope: the broad-market benchmark indices only (宽基基准) — other indices are disabled; a pick not built yet or lagging its close source builds on demand. The CGB tenor rides the nav's Tenor row"
      refreshTooltip="Refresh the index tree + the see-saw series (bypass cache)"
      errorPrefix="Debt analytics"
      // The chart fetches its own series per code — keep it mounted (no
      // spinner swap) while the nav trees reload.
      hideContentWhileLoading={false}
      navRows={tenorRow}
    >
      {scope.error && (
        <Alert severity="error" variant="filled">
          Failed to load the nav&apos;s broad-market scope: {scope.error}
        </Alert>
      )}
      {!code && !scope.error && (
        <Alert severity="info" icon={false}>
          Pick a broad-market benchmark index from the classification nav
          above (L3 Index chips — 上证指数 / 上证50 / 沪深300 / 科创50 / 深证成指)
          or search for its code — its see-saw against the CGB yields loads
          here. Other indices are outside this analysis&apos;s scope.
        </Alert>
      )}
      {code && (
        <StockBondSeesawChart
          key={code}
          code={code}
          name={nav.findItemName(code)}
          tenor={tenor}
          refreshKey={nav.refreshKey}
        />
      )}
    </SecNavShell>
  );
}
