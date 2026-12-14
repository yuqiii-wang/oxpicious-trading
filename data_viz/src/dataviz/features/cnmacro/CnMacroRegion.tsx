/**
 * CN region of the Macro page (/dataviz/macro) — the PBoC policy side of
 * the China money market (中国宏观, the macro classification's L1 `CN`):
 * what the PBoC DOES — its administered rates and its open-market
 * operations (the `cn macro` head-tag vocabulary of the stats.debt_* DDL
 * banners) — never a market-traded price. The market side (SHIBOR, the repo
 * fixings FR/FDR, the ChinaBond yield curves, CDS) is the Debt page: the
 * two split the money market by the policy-vs-market line (2026-12-04,
 * user-directed "study what is more for debt vs for cn macro, the split
 * some into cn macro") — the PBoC panels moved here from the Debt page
 * verbatim. The Macro page mounts the region with the panels its
 * classification-nav selection resolves to (`panelIds`, ./panels.ts): an
 * L1 pick mounts every panel, an L2 class the panels plotting that class's
 * series, an L3 (series) pick the panel plotting it — the monthly panels
 * NARROW to the picked series (`focusCode`).
 *
 * TWO SIDES, each mounted only when one of its panels is selected
 * (user-directed 2026-12-05 "put PBoC Open Market Announcements in a proper
 * place for it is always present regardless of what industry clicked") —
 * a 社会融资 / 官方储备 pick shows neither the operations strip nor the
 * daily payload's fetch:
 *
 *   POLICY side (`CnPolicyPanels`, the debt family's daily payload):
 *     0. PBoC OMA — date-based news-marker strip (公开市场业务公告), own
 *        fetch — the context of the open-market panels it sits above
 *     1. Outright Repo / MLF — cumulative balance (line) + injection/withdrawal
 *        (bars, twin axis)
 *     2. OMO — repo rate line (toggle: 7d = OMO policy rate / 1d = overnight
 *        reverse-repo policy rate 隔夜逆回购) + repo lifecycle volume (bars,
 *        twin axis)
 *     3. LPR — step-line (1Y, 5Y+) — PBoC monthly Loan Prime Rate announcement
 *   MONTHLY side (./monthly — the PBoC's monthly statistical tables,
 *   stats.v_pboc_monthly, builds.pboc_stats): 社会融资规模 flow + stock, money
 *   aggregates + their growth, credit, official reserve assets, overseas RMB
 *   holdings — its own fetch (GET /api/pboc/stats) and its own month-end
 *   chart group.
 *
 * The three daily charts share a connected group "cnmacro" so the
 * crosshair tooltip and the time window sync across panels (same x-axis
 * date; the Macro page's other regions ride their own groups — different
 * calendars).
 *
 * Data: the debt family's daily payload (GET /api/debt → stats.v_debt_daily;
 * the PBoC leaf columns ride in it) and GET /api/debt/oma for the policy
 * side — its series are the PBoC leaf tables of builds.bond, already served
 * and already daily-checked under the debt family (data_viz.debt);
 * GET /api/pboc/stats for the monthly side. Classification: these series
 * are the CN branch of stats.macro_classification (L1 CN 中国宏观 →
 * 政策利率 / 流动性投放 / 社会融资 / 货币信贷 / 官方储备 / 境外人民币资产;
 * stats.v_cn_macro_series) — type `macro` in the analysis macro scope.
 * Refresh rides the page: the nav's Refresh wipes the /api/debt + /api/pboc
 * caches (useSecNav onInvalidateCache) and bumps `refreshKey`, the fetches'
 * dep.
 */
import { useMemo } from "react";
import { Alert, Box, CircularProgress, Stack, Typography } from "@mui/material";
import { fetchDebtDaily } from "@/lib/api-client";
import { useChartData } from "@/shared/charts/base-chart";
import { fmtDate } from "@/shared/datetime";
import { buildMarkerMap } from "@/lib/debtMarkers";
import type { MacroRegionProps } from "../macro/types";
import OmaNewsPanel from "./OmaNewsPanel";
import OutrightRepoPanel from "./OutrightRepoPanel";
import OmoPanel from "./OmoPanel";
import LprPanel from "./LprPanel";
import { CN_MACRO_MONTHLY_PANELS } from "./panels";
import PbocMonthlySection from "./monthly/PbocMonthlySection";

/**
 * The POLICY side: the PBoC operations strip above the daily panels it
 * annotates. Mounted only with a policy panel selected, so its fetch of the
 * debt family's daily payload is not paid by a monthly-statistics pick.
 */
function CnPolicyPanels({ panelIds, chartWidth, refreshKey }: MacroRegionProps) {
  // Fetch all data (no date filter — slider handles windowing locally).
  // The shared kit hook owns the loading / error / stale-response lifecycle;
  // refreshKey = the Macro page's Refresh counter — the fetcher re-runs only
  // on it.
  const { data: fullData, loading, error } = useChartData(
    () => fetchDebtDaily(undefined, undefined),
    [refreshKey],
  );

  // Build marker map from ALL rows (so hover shows ops even if outside window)
  const markerMap = useMemo(() => {
    if (!fullData) return new Map<string, string[]>();
    return buildMarkerMap(fullData.rows);
  }, [fullData]);

  const show = (id: string): boolean => panelIds.includes(id);

  return (
    <Stack spacing={2}>
      {/* PBoC OMA news-marker strip — fetches its own data, independent of the
          region slider. x-axis range aligns with the full daily range. */}
      <OmaNewsPanel
        minDate={fullData?.minDate ?? ""}
        maxDate={fullData?.maxDate ?? ""}
      />

      {loading && (
        <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
          <CircularProgress size={32} />
        </Box>
      )}
      {error && (
        <Alert severity="error" variant="filled">
          Failed to load PBoC operations baseline: {error}
        </Alert>
      )}
      {!loading && !error && fullData && (
        <>
          {fullData.rows.length === 0 ? (
            <Alert severity="warning">No data available.</Alert>
          ) : (
            <>
              <Typography variant="caption" color="text.secondary">
                {fullData.rows.length} trading days · {fmtDate(fullData.dates[0])} → {fmtDate(fullData.dates[fullData.dates.length - 1])}
              </Typography>
              {show("outright") && (
                <OutrightRepoPanel data={fullData} markerMap={markerMap} chartWidth={chartWidth} />
              )}
              {show("omo") && (
                <OmoPanel data={fullData} markerMap={markerMap} chartWidth={chartWidth} />
              )}
              {show("lpr") && (
                <LprPanel data={fullData} markerMap={markerMap} chartWidth={chartWidth} />
              )}
            </>
          )}
        </>
      )}
    </Stack>
  );
}

export default function CnMacroRegion({
  panelIds,
  chartWidth,
  refreshKey,
  focusCode,
}: MacroRegionProps) {
  const isMonthly = (id: string): boolean =>
    CN_MACRO_MONTHLY_PANELS.some((p) => p.id === id);
  const monthlyIds = panelIds.filter(isMonthly);
  const policyIds = panelIds.filter((id) => !isMonthly(id));

  return (
    <Stack spacing={2}>
      {policyIds.length > 0 && (
        <CnPolicyPanels panelIds={policyIds} chartWidth={chartWidth} refreshKey={refreshKey} />
      )}
      {monthlyIds.length > 0 && (
        <PbocMonthlySection
          panelIds={monthlyIds}
          chartWidth={chartWidth}
          refreshKey={refreshKey}
          focusCode={focusCode}
        />
      )}
    </Stack>
  );
}
