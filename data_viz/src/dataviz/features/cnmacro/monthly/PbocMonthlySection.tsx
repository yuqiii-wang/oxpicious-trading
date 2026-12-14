/**
 * The monthly-statistics section of the Macro page's CN region — the PBoC's
 * monthly statistical tables (stats.v_pboc_monthly, loaded by
 * builds.pboc_stats from downloads.macro.pboc.stats), one panel per table
 * facet. The region mounts it with the monthly panels its
 * classification-nav selection resolves to (`panelIds`, ./panels.ts) and
 * ONLY when at least one is selected; a SERIES pick arrives as
 * `focusCode` and narrows the panel plotting it to that one item. The
 * section owns its fetch
 * (GET /api/pboc/stats, full history; the time slider windows it locally),
 * so the policy-side panels never pay for it.
 *
 * The panels join their own connected group "cnmacro-monthly": a month-end
 * calendar, distinct from the region's daily "cnmacro" group (the slider
 * and the crosshair sync stay inside a calendar).
 */
import { Alert, Box, CircularProgress, Stack, Typography } from "@mui/material";
import { fetchPbocStats } from "@/lib/api-client";
import { useChartData } from "@/shared/charts/base-chart";
import { fmtDate } from "@/shared/datetime";
import type { MacroRegionProps } from "../../macro/types";
import AfreFlowPanel from "./AfreFlowPanel";
import AfreStockPanel from "./AfreStockPanel";
import CreditPanel from "./CreditPanel";
import MoneyGrowthPanel from "./MoneyGrowthPanel";
import MoneyPanel from "./MoneyPanel";
import OverseasPanel from "./OverseasPanel";
import ReservePanel from "./ReservePanel";

export default function PbocMonthlySection(
  { panelIds, chartWidth, refreshKey, focusCode }: MacroRegionProps,
) {
  // Full history — the slider handles windowing locally. refreshKey = the
  // Macro page's Refresh counter — the fetcher re-runs only on it.
  const { data, loading, error } = useChartData(
    () => fetchPbocStats(undefined, undefined),
    [refreshKey],
  );
  const show = (id: string): boolean => panelIds.includes(id);

  return (
    <Stack spacing={2}>
      <Typography variant="caption" color="text.secondary" sx={{ display: "block", mt: 2 }}>
        PBoC monthly statistics (月度)
        {data && data.dates.length > 0
          ? ` — ${data.dates.length} month-ends · ${fmtDate(data.minDate)} → ${fmtDate(data.maxDate)}`
          : ""}
      </Typography>

      {loading && (
        <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
          <CircularProgress size={32} />
        </Box>
      )}
      {error && (
        <Alert severity="error" variant="filled">
          Failed to load PBoC monthly statistics: {error}
        </Alert>
      )}
      {!loading && !error && data && data.dates.length === 0 && (
        <Alert severity="warning">No PBoC monthly statistics available.</Alert>
      )}
      {!loading && !error && data && data.dates.length > 0 && (
        <>
          {show("afre-flow") && <AfreFlowPanel data={data} chartWidth={chartWidth} focusCode={focusCode} />}
          {show("afre-stock") && <AfreStockPanel data={data} chartWidth={chartWidth} focusCode={focusCode} />}
          {show("money") && <MoneyPanel data={data} chartWidth={chartWidth} focusCode={focusCode} />}
          {show("money-growth") && <MoneyGrowthPanel data={data} chartWidth={chartWidth} focusCode={focusCode} />}
          {show("credit") && <CreditPanel data={data} chartWidth={chartWidth} focusCode={focusCode} />}
          {show("reserve") && <ReservePanel data={data} chartWidth={chartWidth} focusCode={focusCode} />}
          {show("overseas") && <OverseasPanel data={data} chartWidth={chartWidth} focusCode={focusCode} />}
        </>
      )}
    </Stack>
  );
}
