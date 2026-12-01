/**
 * Debt — ChinaBond Yield Curves page (/analysis/debt/yield-curves): the
 * host of the classification nav's DEBT MODE. The nav tree is the yield
 * curves' debt-type classification (static.debt_classification): L1 risk
 * class 利率债 / 信用债 → L2 curve family 国债 / 中短期票据 / 城投债 /
 * 二级资本债 / 同业存单 → the curve (by rating) as the L3 item. Picking a
 * curve shows its yield + spread at a chosen standard tenor (YieldCurveChart)
 * — the link classification → the curve's rows.
 *
 * Bond SECURITIES (bond indices / ETFs, sector 债券) are not here: they are
 * ordinary index / etf items of the other nav modes.
 *
 * Built on the shared analysis nav kit (@/shared/components/sec-nav):
 * SecNavShell (back + title + curve code search + Refresh) over
 * SecClassificationNav, driven by the one debt-mode tree
 * (DEBT_NAV_SOURCE → GET /api/analysis/debt/themes).
 */
import { Alert } from "@mui/material";
import { SecNavShell, useSecNav, DEBT_NAV_SOURCE } from "@/shared/components/sec-nav";
import { invalidateCacheForPrefix } from "@/lib/api-client";
import YieldCurveChart from "./YieldCurveChart";
import { DEBT_ANALYTICS_API_PREFIX } from "./constants";

export default function DebtYieldCurvesPage() {
  // Debt mode only (no sec_type toggle): the tree is the yield curves'.
  const nav = useSecNav({
    themesSources: { debt: DEBT_NAV_SOURCE },
    defaultSecType: "debt",
    dataLabel: "classification",
    onInvalidateCache: () => {
      invalidateCacheForPrefix(DEBT_ANALYTICS_API_PREFIX);
    },
  });
  const code = nav.searchCode;
  return (
    <SecNavShell
      nav={nav}
      title="ChinaBond Yield Curves (中债收益率曲线)"
      backPath="/analysis/debt"
      backLabel="Back to Debt analyses"
      subtitle="one ChinaBond yield curve by debt type — 利率债 (the treasury curve) / 信用债 (中短期票据 · 城投债 · 二级资本债 · 同业存单, by rating): its yield to maturity and its spread at a standard tenor (stats.debt_treasury / stats.debt_credit_curve, read through static.debt_classification)"
      refreshTooltip="Refresh the curve tree + the yield series (bypass cache)"
      errorPrefix="Debt classification"
      searchPlaceholder="Curve code (e.g. cgb / mtn_aaa)"
      // The chart fetches its own series per curve — keep it mounted (no
      // spinner swap) while the nav tree reloads.
      hideContentWhileLoading={false}
    >
      {!code && (
        <Alert severity="info" icon={false}>
          Pick a curve from the classification nav above (L3 Debt chips) or
          search for a curve key — its yield and spread load here.
        </Alert>
      )}
      {code && (
        <YieldCurveChart
          key={code}
          code={code}
          name={nav.findItemName(code)}
          refreshKey={nav.refreshKey}
        />
      )}
    </SecNavShell>
  );
}
