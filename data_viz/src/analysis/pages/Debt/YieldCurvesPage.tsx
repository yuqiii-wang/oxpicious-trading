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
 * The TENOR is the NAV's Tenor next-level row (2026-12-01, user-directed
 * "move Tenor to classification nav debt scope as the next level filter" —
 * the same move across every analysis debt chart): the page fetches the
 * picked curve's published tenors (GET /api/analysis/debt/yield-curve/
 * tenors), owns the pick (reset on a curve switch), renders the chips
 * under the nav's Debt row and passes the effective tenor to the chart —
 * the chart's in-card toggle is gone.
 *
 * Built on the shared analysis nav kit (@/shared/components/sec-nav):
 * SecNavShell (back + title + curve code search + Refresh) over
 * SecClassificationNav, driven by the one debt-mode tree
 * (DEBT_NAV_SOURCE → GET /api/analysis/debt/themes).
 */
import { useEffect, useMemo, useState } from "react";
import { Alert, Chip } from "@mui/material";
import { SecNavShell, useSecNav, DEBT_NAV_SOURCE, defaultDebtTenor } from "@/shared/components/sec-nav";
import { ChipRow } from "@/shared/components/sec-classification/ChipRow";
import { useChartData } from "@/shared/charts/base-chart";
import { invalidateCacheForPrefix, fetchDebtCurveTenors } from "@/lib/api-client";
import YieldCurveChart from "./YieldCurveChart";
import { DEBT_ANALYTICS_API_PREFIX } from "./constants";

// Identity-stable memo input (a fresh [] per render dirties the memos).
const NO_TENORS: string[] = [];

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

  // ---- The nav's TENOR next-level row (2026-12-01, user-directed "move
  //      Tenor to classification nav debt scope as the next level
  //      filter"): the picked curve's published tenors as chips UNDER the
  //      nav's Debt row; the picked tenor survives a curve switch while
  //      the new curve publishes it, else the default applies. ----
  const tenorsQ = useChartData(
    () => (code ? fetchDebtCurveTenors(code) : Promise.resolve(null)),
    [code, nav.refreshKey],
  );
  const tenors = useMemo(() => tenorsQ.data?.tenors ?? NO_TENORS, [tenorsQ.data]);
  const [pickedTenor, setPickedTenor] = useState<string | null>(null);
  // A curve switch invalidates the pick (a different published ladder).
  useEffect(() => {
    setPickedTenor(null);
  }, [code]);
  const effTenor = useMemo(
    () =>
      pickedTenor != null && tenors.includes(pickedTenor)
        ? pickedTenor
        : defaultDebtTenor(tenors),
    [pickedTenor, tenors],
  );
  const tenorRow =
    code && tenors.length > 0 ? (
      <ChipRow label="Tenor" chipSize="small">
        {tenors.map((t) => (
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
      </ChipRow>
    ) : undefined;

  return (
    <SecNavShell
      nav={nav}
      title="ChinaBond Yield Curves (中债收益率曲线)"
      backPath="/analysis/debt"
      backLabel="Back to Debt analyses"
      subtitle="one ChinaBond yield curve by debt type — 利率债 (the treasury curve) / 信用债 (中短期票据 · 城投债 · 二级资本债 · 同业存单, by rating): its yield to maturity and its spread at a standard tenor (stats.debt_treasury / stats.debt_credit_curve, read through static.debt_classification). Pick the curve family → rating curve in the classification nav; the tenor rides the nav's Tenor row"
      refreshTooltip="Refresh the curve tree + the yield series (bypass cache)"
      errorPrefix="Debt classification"
      searchPlaceholder="Curve code (e.g. cgb / mtn_aaa)"
      // The chart fetches its own series per curve — keep it mounted (no
      // spinner swap) while the nav tree reloads.
      hideContentWhileLoading={false}
      navRows={tenorRow}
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
          tenor={effTenor}
          refreshKey={nav.refreshKey}
        />
      )}
    </SecNavShell>
  );
}
