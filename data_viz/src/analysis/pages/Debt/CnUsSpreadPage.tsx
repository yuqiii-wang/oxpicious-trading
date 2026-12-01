/**
 * Debt — CN–US Spread page (/analysis/debt/cn-us-spread): the matched
 * CGB / US Treasury yields at 2Y / 5Y / 10Y / 30Y and the CGB−UST
 * spreads (中美利差), the two 10Y legs on a right axis. Rows exist only
 * where both curves are published (the US side rides the US banking-day
 * calendar). The page's only time chart — it keeps the dataZoom slider.
 *
 * Nav (2026-11-29, user-directed "for debt … just for debt itself
 * analysis … should all add classification nav on debt mode"): the
 * shared debt-mode classification nav over the ChinaBond yield-curve tree,
 * scoped to the treasury curve — the China leg of the spread (the US leg
 * is stats.us_treasury, not a classified curve). Every other curve chip
 * renders disabled with the reason; the pick names the curve, there is
 * nothing to switch. See ./navScope.
 */
import { useMemo } from "react";
import { Stack } from "@mui/material";
import ChartCard from "@/shared/components/ChartCard";
import { useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import { fetchDebtCnUsSpread } from "@/lib/api-client";
import type { DebtCnUsSpreadRow } from "@shared/types";
import { SecNavShell } from "@/shared/components/sec-nav";
import { CN_US_INSTRUMENTS, useDebtDocSpec } from "./specs";
import { buildCnUsSpreadOption } from "./chartOption/cnUsSpreadOption";
import DebtSubChart from "./DebtSubChart";
import { CGB_CURVE, CGB_SCOPE_MESSAGE, curveScope, useDebtCurveNav } from "./navScope";

// Identity-stable memo input (a fresh [] per render dirties the memos).
const NO_ROWS: DebtCnUsSpreadRow[] = [];
// Module-level: the scope predicate's identity must stay stable (it rides
// the nav's default-pick effect deps).
const CURVE_SCOPE = curveScope([CGB_CURVE]);

export default function DebtCnUsSpreadPage() {
  const themeMode = useChartThemeMode();
  // Debt-mode nav: the yield-curve tree, scoped to the treasury curve. The
  // panel's fetcher rides the page Refresh (refreshKey).
  const nav = useDebtCurveNav(CURVE_SCOPE, CGB_SCOPE_MESSAGE);
  const cnus = useChartData(fetchDebtCnUsSpread, [nav.refreshKey]);
  const rows = useMemo(() => cnus.data?.rows ?? NO_ROWS, [cnus.data]);
  const axisDates = useMemo(() => rows.map((r) => r.date), [rows]);
  const option = useMemo(
    () => (axisDates.length > 0
      ? buildCnUsSpreadOption(axisDates, rows, themeMode)
      : null),
    [axisDates, rows, themeMode],
  );
  const spec = useDebtDocSpec("ui.debt.cn-us-spread", CN_US_INSTRUMENTS);
  const error = cnus.error ? `Failed to load CN-US spread: ${cnus.error}` : null;

  return (
    <SecNavShell
      nav={nav}
      title="CN–US Spread (中美利差)"
      backPath="/analysis/debt"
      backLabel="Back to Debt analyses"
      subtitle="the matched CGB and US Treasury yields (2Y / 5Y / 10Y / 30Y, stats.debt_treasury x stats.us_treasury) and the CGB−UST spreads — negative = the CGB yields less than the UST (standing since 2022); a narrowing swing is the foreign-flow / CNY-pressure relief reading (analysis.debt_cn_us_spread). The classification nav is scoped to the treasury curve — the spread's China leg"
      refreshTooltip="Refresh the curve tree + the CN–US spread (bypass cache)"
      errorPrefix="Debt analytics"
      // The panel fetches its own rows — keep it mounted (no spinner swap)
      // while the nav tree reloads.
      hideContentWhileLoading={false}
    >
      <ChartCard
        title="Rates & relative-value analytics"
        subtitle={axisDates.length > 0
          ? `${axisDates[0]} → ${axisDates[axisDates.length - 1]} · ${rows.length} common CGB×UST days · time slider here`
          : undefined}
      >
        <Stack spacing={1.5}>
          <DebtSubChart
            caption="CN–US treasury spread (中美利差)"
            note="CGB − UST at 2Y / 5Y / 10Y / 30Y (bp; 10Y = the headline) · right axis: the two 10Y legs (%) · rows only on days both curves are published"
            option={option}
            loading={cnus.loading}
            error={error}
            emptyText="No CN-US spread rows — run analysis.debt_analytics"
            height={360}
            aiAskTitle="Debt — CN–US spread"
            aiAskSubtitle="CGB − UST at 2Y / 5Y / 10Y / 30Y (bp) · the two 10Y legs on the right axis"
            aiAskSpec={spec}
          />
        </Stack>
      </ChartCard>
    </SecNavShell>
  );
}
