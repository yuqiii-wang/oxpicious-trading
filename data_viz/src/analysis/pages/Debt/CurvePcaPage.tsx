/**
 * Debt — Treasury-Curve PCA page (/analysis/debt/curve-pca): the level /
 * slope / curvature principal components of the CGB curve's daily
 * changes — the cumulative scores, the slope factor's variance share and
 * the three-factor share (the evidenced slice; the near-constant level /
 * curvature shares and the loadings panel were removed 2026-12-06, the
 * study measuring no content in them). The scores chart owns the
 * dataZoom slider; the shares chart follows it through the page's zoom
 * broadcast.
 *
 * Nav (2026-11-29, user-directed "for debt … just for debt itself
 * analysis … should all add classification nav on debt mode"): the
 * shared debt-mode classification nav over the ChinaBond yield-curve tree,
 * scoped to the treasury curve — the one curve the PCA is defined on.
 * Every other curve chip renders disabled with the reason; the pick names
 * the curve, there is nothing to switch. See ./navScope.
 */
import { useMemo } from "react";
import { Box, Stack } from "@mui/material";
import ChartCard from "@/shared/components/ChartCard";
import { useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import { stripZoomSlider } from "@/shared/charts/dataZoom";
import { useDocs } from "@/shared/docs";
import { fetchDebtCurvePca } from "@/lib/api-client";
import type { DebtCurvePcaRow } from "@shared/types";
import { SecNavShell } from "@/shared/components/sec-nav";
import { CGB_INSTRUMENTS } from "./specs";
import { buildCurvePcaScoresOption, buildCurvePcaSharesOption } from "./chartOption/curvePcaOption";
import DebtSubChart from "./DebtSubChart";
import { useChartSync } from "./useChartSync";
import { CGB_CURVE, CGB_SCOPE_MESSAGE, curveScope, useDebtCurveNav } from "./navScope";

// Identity-stable memo inputs (a fresh [] per render dirties the memos).
const NO_SCORE_ROWS: DebtCurvePcaRow[] = [];
// Module-level: the scope predicate's identity must stay stable (it rides
// the nav's default-pick effect deps).
const CURVE_SCOPE = curveScope([CGB_CURVE]);

export default function DebtCurvePcaPage() {
  const themeMode = useChartThemeMode();
  const docs = useDocs();
  // Debt-mode nav: the yield-curve tree, scoped to the treasury curve. The
  // panel's fetcher rides the page Refresh (refreshKey).
  const nav = useDebtCurveNav(CURVE_SCOPE, CGB_SCOPE_MESSAGE);
  const pca = useChartData(fetchDebtCurvePca, [nav.refreshKey]);
  const rows = useMemo(() => pca.data?.rows ?? NO_SCORE_ROWS, [pca.data]);
  const axisDates = useMemo(() => rows.map((r) => r.date), [rows]);
  const scoresOption = useMemo(
    () => (axisDates.length > 0
      ? buildCurvePcaScoresOption(axisDates, rows, themeMode)
      : null),
    [axisDates, rows, themeMode],
  );
  const sharesOption = useMemo(
    () => (axisDates.length > 0
      ? stripZoomSlider(buildCurvePcaSharesOption(axisDates, rows, themeMode))
      : null),
    [axisDates, rows, themeMode],
  );
  const { chartOnReady, chartEvents } = useChartSync(2);
  const spec = useMemo(() => ({
    intro: docs.text("ui.debt.curve-pca"),
    instruments: CGB_INSTRUMENTS,
    series: docs.series("ui.debt.curve-pca"),
    notes: docs.notes("ui.debt.curve-pca"),
  }), [docs]);
  const error = pca.error ? `Failed to load curve PCA: ${pca.error}` : null;

  return (
    <SecNavShell
      nav={nav}
      title="Treasury-Curve PCA (主成分)"
      backPath="/analysis/debt"
      backLabel="Back to Debt analyses"
      subtitle="level / slope / curvature principal components of the CGB curve's daily changes (1Y–30Y), point-in-time — the three factors rebuild ~93% of a day's variance; the slope share is the one per-factor share with measured regime content (analysis.debt_curve_pca). The classification nav is scoped to the treasury curve — the one curve the PCA is defined on"
      refreshTooltip="Refresh the curve tree + the PCA (bypass cache)"
      errorPrefix="Debt analytics"
      // The panel fetches its own rows — keep it mounted (no spinner swap)
      // while the nav tree reloads.
      hideContentWhileLoading={false}
    >
      <ChartCard
        title="Rates & relative-value analytics"
        subtitle={axisDates.length > 0
          ? `${axisDates[0]} → ${axisDates[axisDates.length - 1]} · one synced time slider (scores chart) drives the shares chart · hover syncs the date`
          : undefined}
      >
        <Stack divider={<Box sx={{ height: 1, bgcolor: "divider" }} />} spacing={1.5}>
          <DebtSubChart
            caption="Factor scores"
            note="cumulative bp since 2020-01-02 — level = the average yield's change, slope = the 30Y−1Y change, curvature = the 2Y−½(1Y+30Y) change · time slider here"
            option={scoresOption}
            loading={pca.loading}
            error={error}
            emptyText="No curve PCA rows — run analysis.debt_analytics"
            height={280}
            aiAskTitle="Debt — Treasury-curve PCA"
            aiAskSubtitle="level / slope / curvature · scores (bp), slope share, top-3 share"
            aiAskSpec={spec}
            extraOptions={[sharesOption]}
            onReady={chartOnReady(0)}
            onEvents={chartEvents[0]}
          />
          <DebtSubChart
            caption="Explained variance"
            note="the slope factor's share of the daily yield-change variance (%) — the one per-factor share kept (its beyond-calm regime ordering is the measured lead) — and the top-3 share, the part of a day's move the three factors rebuild (~93%)"
            option={sharesOption}
            loading={pca.loading}
            error={error}
            emptyText="No curve PCA rows — run analysis.debt_analytics"
            height={180}
            aiAskTitle="Debt — Treasury-curve PCA"
            aiAskSubtitle="slope share · top-3 share"
            aiAskSpec={spec}
            extraOptions={[scoresOption]}
            onReady={chartOnReady(1)}
            onEvents={chartEvents[1]}
          />
        </Stack>
      </ChartCard>
    </SecNavShell>
  );
}
