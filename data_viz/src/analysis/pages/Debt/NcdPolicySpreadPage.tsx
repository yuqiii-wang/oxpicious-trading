/**
 * Debt — NCD vs Policy Rates page (/analysis/debt/ncd-policy-spread):
 * the 1Y NCD yield curves (AAA / AA+ / AA) against the MLF and 7D OMO
 * policy-rate steps, and the six spreads. The yields chart owns the
 * dataZoom slider; the spreads chart follows it through the page's zoom
 * broadcast; hover syncs the date across both.
 *
 * Nav (2026-11-29, user-directed "for debt … just for debt itself
 * analysis … should all add classification nav on debt mode"): the shared
 * debt-mode classification nav over the ChinaBond yield-curve tree,
 * scoped to the three 1Y NCD rating curves the page reads — every other
 * curve chip renders disabled with the reason. The pick is the rating
 * curve IN FOCUS: its lines thicken and draw on top in both plots, the
 * other two ratings dim to a trace (the ladder stays visible). The nav's
 * default lands on ncd_aaa. See ./navScope.
 */
import { useMemo } from "react";
import { Divider, Stack } from "@mui/material";
import ChartCard from "@/shared/components/ChartCard";
import { useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import { stripZoomSlider } from "@/shared/charts/dataZoom";
import { useDocs } from "@/shared/docs";
import { fetchDebtNcdPolicySpread } from "@/lib/api-client";
import type { DebtNcdPolicySpreadRow } from "@shared/types";
import { SecNavShell } from "@/shared/components/sec-nav";
import { NCD_INSTRUMENTS } from "./specs";
import { buildNcdSpreadsOption, buildNcdYieldsOption } from "./chartOption/ncdPolicySpreadOption";
import DebtSubChart from "./DebtSubChart";
import { useChartSync } from "./useChartSync";
import { NCD_CURVES, NCD_SCOPE_MESSAGE, curveScope, useDebtCurveNav } from "./navScope";

// Identity-stable memo input (a fresh [] per render dirties the memos).
const NO_ROWS: DebtNcdPolicySpreadRow[] = [];
// Module-level: the scope predicate's identity must stay stable (it rides
// the nav's default-pick effect deps).
const CURVE_SCOPE = curveScope(NCD_CURVES.map((c) => c.code));

export default function DebtNcdPolicySpreadPage() {
  const themeMode = useChartThemeMode();
  const docs = useDocs();
  // Debt-mode nav: the yield-curve tree, scoped to the NCD rating curves.
  // The panel's fetcher rides the page Refresh (refreshKey).
  const nav = useDebtCurveNav(CURVE_SCOPE, NCD_SCOPE_MESSAGE);
  const ncd = useChartData(fetchDebtNcdPolicySpread, [nav.refreshKey]);
  // The picked rating curve (the RATING_SPECS order = NCD_CURVES order).
  const focus = useMemo(() => {
    const idx = NCD_CURVES.findIndex((c) => c.code === nav.searchCode);
    return idx >= 0 ? idx : null;
  }, [nav.searchCode]);
  const focusLabel = focus != null ? `NCD ${NCD_CURVES[focus].label} 1Y` : null;
  const rows = useMemo(() => ncd.data?.rows ?? NO_ROWS, [ncd.data]);
  const axisDates = useMemo(() => rows.map((r) => r.date), [rows]);
  const yieldsOption = useMemo(
    () => (axisDates.length > 0
      ? buildNcdYieldsOption(axisDates, rows, themeMode, focus)
      : null),
    [axisDates, rows, themeMode, focus],
  );
  const spreadsOption = useMemo(
    () => (axisDates.length > 0
      ? stripZoomSlider(buildNcdSpreadsOption(axisDates, rows, themeMode, focus))
      : null),
    [axisDates, rows, themeMode, focus],
  );
  const { chartOnReady, chartEvents } = useChartSync(2);
  const spec = useMemo(() => ({
    intro: docs.text("ui.debt.ncd-policy-spread"),
    instruments: NCD_INSTRUMENTS,
    series: docs.series("ui.debt.ncd-policy-spread"),
    notes: docs.notes("ui.debt.ncd-policy-spread"),
    state: { curve_in_focus: focusLabel ?? "none (the three ratings equally)" },
  }), [docs, focusLabel]);
  const error = ncd.error ? `Failed to load NCD policy spread: ${ncd.error}` : null;

  return (
    <SecNavShell
      nav={nav}
      title="NCD vs Policy Rates (同业存单 vs 政策利率)"
      backPath="/analysis/debt"
      backLabel="Back to Debt analyses"
      subtitle="the bank term-funding liquidity gauge: the 1Y NCD curves by rating against the MLF and 7D OMO policy-rate steps — below zero vs MLF = 1Y money funded inside the central bank's window (ample long money); the MLF leg ends 2025-04-28 (multiple-price MLF since 2025-03) (analysis.debt_ncd_policy_spread). The classification nav is scoped to the three NCD rating curves — the pick is the curve in focus (thickened, the others dimmed)"
      refreshTooltip="Refresh the curve tree + the NCD panel (bypass cache)"
      errorPrefix="Debt analytics"
      // The panel fetches its own rows — keep it mounted (no spinner swap)
      // while the nav tree reloads.
      hideContentWhileLoading={false}
    >
      <ChartCard
        title="Rates & relative-value analytics"
        subtitle={axisDates.length > 0
          ? `${axisDates[0]} → ${axisDates[axisDates.length - 1]} · one synced time slider (yields chart) drives both · hover syncs the date${focusLabel ? ` · in focus: ${focusLabel}` : ""}`
          : undefined}
      >
        <Stack divider={<Divider />} spacing={1.5}>
          <DebtSubChart
            caption="NCD vs policy rates — yields"
            note="1Y NCD curves (AAA / AA+ / AA) against the MLF and 7D OMO steps (%) · the MLF leg ends 2025-04-28 — MLF is a multiple-price tender since 2025-03, no single rate after · the picked rating in focus · time slider here"
            option={yieldsOption}
            loading={ncd.loading}
            error={error}
            emptyText="No NCD-vs-policy rows — run analysis.debt_analytics"
            height={300}
            aiAskTitle="Debt — NCD vs policy rates"
            aiAskSubtitle="1Y NCD yields vs the MLF / 7D OMO policy rates + spreads"
            aiAskSpec={spec}
            extraOptions={[spreadsOption]}
            onReady={chartOnReady(0)}
            onEvents={chartEvents[0]}
          />
          <DebtSubChart
            caption="NCD vs policy rates — spreads"
            note="NCD yield − policy rate (bp) · below zero vs MLF = 1Y money funded inside the central bank's window (ample long money); above = banks paying up for term funding"
            option={spreadsOption}
            loading={ncd.loading}
            error={error}
            emptyText="No NCD-vs-policy rows — run analysis.debt_analytics"
            height={240}
            aiAskTitle="Debt — NCD vs policy rates"
            aiAskSubtitle="NCD − MLF / NCD − OMO 7D spreads (bp)"
            aiAskSpec={spec}
            extraOptions={[yieldsOption]}
            onReady={chartOnReady(1)}
            onEvents={chartEvents[1]}
          />
        </Stack>
      </ChartCard>
    </SecNavShell>
  );
}
