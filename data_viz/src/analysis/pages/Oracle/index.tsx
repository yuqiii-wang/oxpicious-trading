/**
 * Oracle analysis page (default export).
 *
 * Thin wrapper over the shared codes-page shell
 * (@/analysis/pages/shared/SecCodesPageShell — the PE / Volatility /
 * Market Crowdedness page shape): the shell owns the SecNavShell
 * chrome (sec_type toggle · CodeSearchBar · Refresh +
 * SecClassificationNav), the codes-list fetch, the classification
 * filtering, and the pagination.
 *
 *   • sec_type toggle: INDEX (the pipeline's security run scope —
 *     every index code with closes) and DEBT (2026-11-30 — the
 *     ChinaBond yield-curve tree via DEBT_NAV_SOURCE; the pipeline's
 *     debt run computes every curve x standard tenor with published
 *     rows, code 'cgb_10y' shape). The debt pick is the CURVE — the
 *     TENOR rides the nav's Tenor next-level row (2026-12-01,
 *     user-directed "move Tenor to classification nav debt scope as the
 *     next level filter"; the shell — SecCodesPageShell — owns the pick
 *     and passes the effective tenor into the panel); the
 *     debt chart renders the YIELD with the bond-polarity actions
 *     (buy at a yield local high — the bond cheap; sell at a yield
 *     local low — the bond rich; the pipeline feeds the engine the
 *     inverted 1/y yield).
 *   • One panel per code (OracleCodeGroup / OracleDebtCurveGroup): the
 *     hindsight-oracle decision chart (the close/yield curve + the
 *     shared buy/sell marker layer at the forward-window extremum
 *     dates), the action-mix chips, and the latest decisions table —
 *     ONE fetchOracleSeries call per code/tenor.
 *
 * The oracle is the HINDSIGHT tier (analysis.oracle_signals, DECOUPLED
 * from the analysis_signals rule tier): v7 grammar — local extremes of
 * the 5-bar window [date-2, date+2] scanned daily (stride 1d), ONE
 * action per side per 5-consecutive-row window (the first candidate
 * claims the side's unit; a more extreme same-side candidate within it
 * upgrades the placement): buy at a local min, sell at a local max;
 * then the GENUINE-EXTREME gate on both sides — a BUY passing the
 * genuine-deep-min test (the drawdown into the pivot from the prior
 * 20 rows' high is 5%+ — a genuine deep min always buys, even when a
 * deeper local min follows within 20 days; a shallower min is a small
 * fluctuation that omits only when a materially deeper level is
 * imminent within those 20 rows), a SELL only at a genuine high
 * (no 5%+ fall from the prior 20 rows' ceiling: a weak bounce is not
 * a high; and no close 5%+ above within the next 20 rows: a higher
 * exit is imminent); then the
 * FAVORABLE-MOVE GRADING — each surviving pivot graded 0-100 by its
 * favorable move on EITHER side (the weighted sum 0.3 x the
 * backward-20-row move into it + 0.7 x the forward-20-row move after
 * it (all windows 20, both directions — user-directed 2026-11-20 "let
 * future look only be 20d not 60d" + 2026-11-21 "also only look back
 * 20d not 60d");
 * each leg ramped 2% no-action floor / 10% full; a zero weighted grade
 * — both legs below the floor — emits nothing), each kept row carrying
 * the next opposite placed pivot as its hindsight swing target. The
 * trail ends 2 bars before the data frontier.
 */
import { invalidateCacheForPrefix } from "@/lib/api-client";
import type { OracleSecType } from "@/lib/api-client";
import SecCodesPageShell from "@/analysis/pages/shared/SecCodesPageShell";
import {
  ORACLE_THEMES_SOURCES,
  fetchOraclePageCodes,
  fetchOracleDebtPageCodes,
} from "./navSources";
import OracleCodeGroup from "./OracleCodeGroup";
import OracleDebtCurveGroup from "./OracleDebtCurveGroup";

export default function OraclePage() {
  return (
    <SecCodesPageShell
      title="Oracle"
      dataLabel="Oracle"
      backPath="/analysis/signals"
      backLabel="back to signals"
      subtitle={(headerLabel) =>
        `${headerLabel} — the hindsight oracle (analysis.oracle_signals, decoupled from the rule tier): a perfect-foresight buy-at-min / sell-at-max action, graded 0-100 by its favorable move, at every genuine local extreme of the 5-bar window.`}
      themesSources={ORACLE_THEMES_SOURCES}
      secTypes={["index", "debt"]}
      defaultSecType="index"
      onInvalidateCache={() => {
        invalidateCacheForPrefix("/api/analysis/oracle/");
      }}
      fetchCodes={fetchOraclePageCodes}
      fetchDebtCodes={fetchOracleDebtPageCodes}
      emptyNoun="oracle decisions"
      refreshTooltip="Refresh Oracle themes + codes + chart data (bypass cache)"
      errorPrefix="Oracle data"
      renderCode={(c) => (
        <OracleCodeGroup
          code={c.code}
          name={c.name}
          secType={c.secType as OracleSecType}
        />
      )}
      renderDebtCode={(c) => (
        <OracleDebtCurveGroup
          code={c.code}
          name={c.name}
          tenors={c.tenors}
          tenor={c.tenor}
        />
      )}
    />
  );
}
