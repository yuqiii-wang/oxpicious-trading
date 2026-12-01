/**
 * Debt — Equity-Bond Premium page (/analysis/debt/equity-premium): WHICH
 * index's earnings yield is compared against the 10Y CGB yield (股债性价比).
 *
 * Built on the shared analysis nav kit (@/shared/components/sec-nav):
 * SecNavShell (back + title + index code search + Refresh) over the
 * classification nav bar (SecClassificationNav — L1 sector → L2 industry,
 * the parallel L1 strategy → L2 theme, the exchange filter and the L3
 * Index chips), driven by the INDEX valuation themes tree, i.e. the
 * indices that carry analysis.pe rows — the premium's source. The chart
 * (EquityPremiumChart) follows the selected index.
 *
 * Nav scope (2026-11-29, user-directed "for ui classification nav … only
 * broadmarket indexes are included, disable other index"): the debt-equity
 * analysis covers the broad-market FLAGSHIP indices alone (the
 * benchmark_broadmarket tag, useDebtEquityScope) — every other index chip
 * renders disabled with the reason, a typed / jumped out-of-scope code is
 * refused. See ./navScope.
 *
 * Run scope: the nightly analysis.debt_analytics builds the premium for
 * EVERY index (the conventions skill's "Run scope"); a pick with no rows
 * yet — or one lagging its PE source — is built on demand from the
 * chart's build button. The nav scope narrows what can be PICKED here,
 * never what the table holds.
 */
import { useState } from "react";
import { Alert } from "@mui/material";
import { SecNavShell, useSecNav } from "@/shared/components/sec-nav";
import { invalidateCacheForPrefix } from "@/lib/api-client";
import {
  VALUATION_THEMES_SOURCES,
  invalidateValuationCache,
} from "@/analysis/pages/shared/valuationNav";
import EquityPremiumChart from "./EquityPremiumChart";
import { DEBT_ANALYTICS_API_PREFIX } from "./constants";
import { BROAD_MARKET_SCOPE_MESSAGE, useDebtEquityScope } from "./navScope";

export default function DebtEquityPremiumPage() {
  // Index only (no sec_type toggle): the premium compares an index's
  // earnings yield with the bond yield.
  // The nav scope reloads with the page Refresh — the page owns that key,
  // so the scope and the trees drop their cache on the same cycle.
  const [scopeKey, setScopeKey] = useState(0);
  const scope = useDebtEquityScope(scopeKey);
  const nav = useSecNav({
    themesSources: { index: VALUATION_THEMES_SOURCES.index },
    defaultSecType: "index",
    dataLabel: "classification",
    isCodeAllowed: scope.isCodeAllowed,
    codeRefusedMessage: BROAD_MARKET_SCOPE_MESSAGE,
    onInvalidateCache: () => {
      invalidateCacheForPrefix(DEBT_ANALYTICS_API_PREFIX);
      invalidateValuationCache();
      setScopeKey((k) => k + 1);
    },
  });
  const code = nav.searchCode;
  return (
    <SecNavShell
      nav={nav}
      title="Equity-Bond Premium (股债性价比)"
      backPath="/analysis/debt"
      backLabel="Back to Debt analyses"
      subtitle="earnings yield (100/PE) − 10Y CGB yield per index — high = equities cheap vs bonds; the channel is the premium's own rolling 3 years (analysis.debt_equity_premium). Nav scope: the broad-market benchmark indices only (宽基基准) — other indices are disabled. Built nightly for every index; a pick not built yet or lagging its PE source builds on demand."
      refreshTooltip="Refresh the index tree + the premium series (bypass cache)"
      errorPrefix="Debt analytics"
      // The chart fetches its own series per code — keep it mounted (no
      // spinner swap) while the nav trees reload.
      hideContentWhileLoading={false}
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
          or search for its code — its premium against the 10Y CGB yield
          loads here. Other indices are outside this analysis&apos;s scope.
        </Alert>
      )}
      {code && (
        <EquityPremiumChart
          key={code}
          code={code}
          name={nav.findItemName(code)}
          refreshKey={nav.refreshKey}
        />
      )}
    </SecNavShell>
  );
}
