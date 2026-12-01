/**
 * Debt — Carry & Roll-down page (/analysis/debt/carry): each CGB tenor's
 * carry over the DR007 fixing (FDR007), its one-year roll-down on the
 * day's curve, and their sum — the metric toggle picks the reading.
 * The page's only time chart — it keeps the dataZoom slider.
 *
 * Nav (2026-11-29, user-directed "for debt … just for debt itself
 * analysis … should all add classification nav on debt mode"): the
 * shared debt-mode classification nav over the ChinaBond yield-curve tree,
 * scoped to the treasury curve — the one curve the carry is defined on.
 * Every other curve chip renders disabled with the reason; the pick names
 * the curve, there is nothing to switch. See ./navScope.
 */
import { useMemo, useState } from "react";
import { Stack, ToggleButton, ToggleButtonGroup } from "@mui/material";
import ChartCard from "@/shared/components/ChartCard";
import { useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import { useDocs } from "@/shared/docs";
import { fetchDebtCarry } from "@/lib/api-client";
import type { DebtCarryRow } from "@shared/types";
import { SecNavShell } from "@/shared/components/sec-nav";
import { CGB_INSTRUMENTS } from "./specs";
import { buildCarryOption } from "./chartOption/carryOption";
import DebtSubChart from "./DebtSubChart";
import { CARRY_METRICS, type CarryMetric } from "./constants";
import { CGB_CURVE, CGB_SCOPE_MESSAGE, curveScope, useDebtCurveNav } from "./navScope";

// Identity-stable memo input (a fresh [] per render dirties the memos).
const NO_ROWS: DebtCarryRow[] = [];
// Module-level: the scope predicate's identity must stay stable (it rides
// the nav's default-pick effect deps).
const CURVE_SCOPE = curveScope([CGB_CURVE]);

export default function DebtCarryPage() {
  const themeMode = useChartThemeMode();
  const docs = useDocs();
  const [metric, setMetric] = useState<CarryMetric>("excess_return");
  // Debt-mode nav: the yield-curve tree, scoped to the treasury curve. The
  // panel's fetcher rides the page Refresh (refreshKey).
  const nav = useDebtCurveNav(CURVE_SCOPE, CGB_SCOPE_MESSAGE);
  const carry = useChartData(fetchDebtCarry, [nav.refreshKey]);
  const rows = useMemo(() => carry.data?.rows ?? NO_ROWS, [carry.data]);
  const axisDates = useMemo(() => rows.map((r) => r.date), [rows]);
  const option = useMemo(
    () => (axisDates.length > 0
      ? buildCarryOption(axisDates, rows, metric, themeMode)
      : null),
    [axisDates, rows, metric, themeMode],
  );
  const metricLabel = CARRY_METRICS.find((m) => m.id === metric);
  const spec = useMemo(() => ({
    intro: docs.text("ui.debt.carry"),
    instruments: CGB_INSTRUMENTS,
    series: docs.series("ui.debt.carry"),
    notes: docs.notes("ui.debt.carry"),
    state: { metric: metricLabel?.label ?? metric },
  }), [docs, metricLabel, metric]);
  const error = carry.error ? `Failed to load carry: ${carry.error}` : null;
  const toggleSx = { px: 1, py: 0.25, fontSize: "0.7rem" } as const;

  return (
    <SecNavShell
      nav={nav}
      title="Carry & Roll-down (骑乘)"
      backPath="/analysis/debt"
      backLabel="Back to Debt analyses"
      subtitle="each CGB tenor's carry over the DR007 fixing (FDR007) + its one-year roll-down on the day's curve + the sum — the expected annual return over funding under an unchanged curve; a parallel ~1bp up-move costs the tenor's duration in bp of it (analysis.debt_carry). The classification nav is scoped to the treasury curve — the one curve the carry is defined on"
      refreshTooltip="Refresh the curve tree + the carry panel (bypass cache)"
      errorPrefix="Debt analytics"
      // The panel fetches its own rows — keep it mounted (no spinner swap)
      // while the nav tree reloads.
      hideContentWhileLoading={false}
    >
      <ChartCard
        title="Rates & relative-value analytics"
        subtitle={axisDates.length > 0
          ? `${axisDates[0]} → ${axisDates[axisDates.length - 1]} · ${rows.length} daily rows`
          : undefined}
      >
        <Stack spacing={1.5}>
          <DebtSubChart
            caption="Carry & roll-down"
            note={`${metricLabel?.note ?? ""} · bp per year · right axis: FDR007 funding (%) · time slider here`}
            option={option}
            loading={carry.loading}
            error={error}
            emptyText="No carry rows — run analysis.debt_analytics"
            height={340}
            aiAskTitle="Debt — Carry & roll-down"
            aiAskSubtitle={`${metricLabel?.label ?? metric} · bp per year · FDR007 on the right axis`}
            aiAskSpec={spec}
            controls={(
              <ToggleButtonGroup
                exclusive
                size="small"
                value={metric}
                onChange={(_, v: CarryMetric | null) => { if (v) setMetric(v); }}
              >
                {CARRY_METRICS.map((m) => (
                  <ToggleButton key={m.id} value={m.id} sx={toggleSx}>
                    {m.label}
                  </ToggleButton>
                ))}
              </ToggleButtonGroup>
            )}
          />
        </Stack>
      </ChartCard>
    </SecNavShell>
  );
}
