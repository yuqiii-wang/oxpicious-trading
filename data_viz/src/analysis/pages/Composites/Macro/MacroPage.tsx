/**
 * Analysis Composites — Macro page (/analysis/composites/macro, moved from
 * the Commons tab 2026-12-06): the US / global → CN macro transmission
 * analytics of the 2026-12-05 macro regions study
 * (docs/macro_regions_knowledge_guide_2026-12-05.md), built by
 * analysis.macro_analytics into the analysis.macro_* tables.
 *
 * Built on the shared analysis nav kit (@/shared/components/sec-nav):
 * SecNavShell (back + title + index code search + Refresh) over the
 * classification nav bar (the INDEX themes tree — every index). The page
 * reads along the transmission chain (the guide's section 8):
 *
 *   MacroPassthroughChart  the picked index: the chain OPEN → SESSION →
 *                         CLOSE → NEXT DAY as tiles, which channel carries
 *                         it, the nightly evidence over time, the CN-side
 *                         state, the size bands + the next day
 *   MacroExposureCard     across the market: who carries the US night —
 *                         every index's exposure, the breadth per band
 *   MacroRegimeChart      whether the pass-through worked, per half-year
 *   MacroMarketDailyChart the daily rates & commodities pass-through
 *   MacroPolicyEventsCard the 7D OMO policy-rate steps
 *
 * Only the first card follows the pick; the market-level cards below it
 * need none (the exposure card rings the pick when there is one).
 *
 * Run scope: the nightly analysis.macro_analytics builds the pass-through
 * for EVERY index (the conventions skill's "Run scope"); a pick with no
 * rows yet — or one lagging its bar source — is built on demand from the
 * panel's build button. THE TIMING RULE of everything here: the overnight
 * window of a CN date is the US / global sessions labelled in [prev bar
 * date, date) — the information known at the CN open.
 */
import { Alert, Stack } from "@mui/material";
import { SecNavShell, useSecNav } from "@/shared/components/sec-nav";
import {
  fetchIndexStrategyThemes,
  fetchIndexThemes,
  invalidateCacheForPrefix,
} from "@/lib/api-client";
import MacroExposureCard from "./MacroExposureCard";
import MacroMarketDailyChart from "./MacroMarketDailyChart";
import MacroPassthroughChart from "./MacroPassthroughChart";
import MacroPolicyEventsCard from "./MacroPolicyEventsCard";
import MacroRegimeChart from "./MacroRegimeChart";
import { MACRO_ANALYTICS_API_PREFIX } from "./constants";

// The index tree's two endpoints (the cache a Refresh drops).
const INDEX_THEMES_SOURCE = {
  themes: (exchange: string | null) => fetchIndexThemes(exchange),
  strategyThemes: (exchange: string | null) => fetchIndexStrategyThemes(exchange),
};
const INDEX_TREE_CACHE_PREFIXES = ["/api/index/themes", "/api/index/strategy-themes"];

export default function MacroPage() {
  // Index only (no sec_type toggle): the pass-through reads an index's
  // return against the US / global overnight sessions. Every index is in
  // scope (the study covers the whole universe).
  const nav = useSecNav({
    themesSources: { index: INDEX_THEMES_SOURCE },
    defaultSecType: "index",
    dataLabel: "classification",
    onInvalidateCache: () => {
      invalidateCacheForPrefix(MACRO_ANALYTICS_API_PREFIX);
      for (const prefix of INDEX_TREE_CACHE_PREFIXES) {
        invalidateCacheForPrefix(prefix);
      }
    },
  });
  const code = nav.searchCode;

  return (
    <SecNavShell
      nav={nav}
      title="Macro — US / global → CN transmission (外盘传导)"
      backPath="/analysis/composites"
      backLabel="Back to Composites analyses"
      subtitle="how the US / global overnight session passes into the CN market. Per index, the transmission chain: which channel carries it (the S&P 500 night, priced at the open), what the session gives back, what survives into the close, what carries into the next day — over time, by CN-side state and by the night's size. Across the market: who carries the night (every index's exposure, the breadth per band), the half-year transmission regime, the daily rates & commodities pass-through and the 7D OMO policy-rate steps (analysis.macro_*). Timing rule: the overnight window of a CN date is the US / global sessions labelled in [prev bar date, date) — the information known at the CN open. Every index is in scope; a pick not built yet or lagging its bar source builds on demand"
      refreshTooltip="Refresh the index tree + the macro analytics series (bypass cache)"
      errorPrefix="Macro analytics"
      // The cards fetch their own series — keep them mounted (no spinner
      // swap) while the nav trees reload.
      hideContentWhileLoading={false}
    >
      <Stack spacing={2}>
        {!code && (
          <Alert severity="info" icon={false}>
            Pick an index from the classification nav above (L3 Index chips)
            or search for its code — its transmission chain against the
            US / global session loads here. The market-level cards below
            need no pick; the exposure card rings the pick once there is one.
          </Alert>
        )}
        {code && (
          <MacroPassthroughChart
            key={code}
            code={code}
            name={nav.findItemName(code)}
            refreshKey={nav.refreshKey}
          />
        )}
        <MacroExposureCard refreshKey={nav.refreshKey} pickedCode={code} />
        <MacroRegimeChart refreshKey={nav.refreshKey} />
        <MacroMarketDailyChart refreshKey={nav.refreshKey} />
        <MacroPolicyEventsCard refreshKey={nav.refreshKey} />
      </Stack>
    </SecNavShell>
  );
}
