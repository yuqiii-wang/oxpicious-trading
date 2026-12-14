/**
 * Debt page — the MARKET side of the China money market, mirroring the
 * builds/bond pipeline: the market-determined fixings, curves and credit
 * (the `debt` head-tag vocabulary of the stats.debt_* DDL banners).
 *
 * Layout (vertical stack):
 *   1. SHIBOR — multi-line (O/N, 1W, 1M, 3M, 6M, 1Y)
 *   2. Repo fixing — 回购定盘利率 multi-line (FR/FDR × O/N, 1W, 2W)
 *   3. ChinaBond yield curves — ONE card, two stacked plots over one
 *      window (yield with the slider + a slider-less spread synced to
 *      it); the family toggle folds in the treasury curve (term spread)
 *      and the four credit families (credit spread) — see
 *      BondYieldCurvesPanel
 *   4. CDS indexes — CFETS-SHCH CDS指数 (stats.debt_cds, LONG grain): one
 *      picked index, every published tenor (3M..5Y, bp) as its own line
 *
 * The PBoC-side panels — what the PBoC DOES: the policy-notices strip, the
 * Outright Repo / MLF and OMO operations, LPR — live in the Macro page's CN
 * region (dataviz/features/cnmacro) since 2026-12-04 (user-directed "study
 * what is more for debt vs for cn macro, the split some into cn macro"):
 * the two pages split the money market by the policy-vs-market line.
 *
 * All charts share a connected group "debt" so the crosshair tooltip syncs
 * across panels (same x-axis date).
 *
 * PBoC operation dates (outright repo / MLF / overnight reverse repo) are
 * still shown in the tooltip on hover as CONTEXT — a fixing spike next to
 * a same-day tender reads differently (lib/debtMarkers.buildMarkerMap)
 * instead of dense vertical markLines.
 */
import React, { useCallback, useMemo, useRef, useState } from "react";
import { Alert, Box, CircularProgress, Stack, ToggleButton, ToggleButtonGroup, Typography } from "@mui/material";
import RefreshButton from "@/components/RefreshButton";
import {
  fetchDebtCds,
  fetchDebtDaily,
  invalidateCacheForPrefix,
  invalidateCacheForUrl,
} from "@/lib/api-client";
import { BaseChart, useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import { useChartWidth } from "@/shared/charts/useChartWidth";
import { useDateTickGranularity } from "@/shared/charts/useDateTickGranularity";
import type { AiAskSpec } from "@/shared/ai-ask";
import { useDocs } from "@/shared/docs";
import { fmtDate } from "@/shared/datetime";
import type { DebtCdsResponse, DebtDailyResponse } from "@shared/types";
import {
  CDS_TENOR_SERIES,
  MUTED_INLINE_COLOR,
  REPO_FIXING_SERIES,
  SHIBOR_SERIES,
  axisColors,
} from "@/theme/chart-palette";
import { fmtNum, fmtPct } from "@/lib/series";
import { buildMarkerMap } from "@/lib/debtMarkers";
import { buildBaseOption, DEBT_CHART_GROUP as CHART_GROUP } from "./base-option";
import BondYieldCurvesPanel from "./BondYieldCurvesPanel";

function ShiborPanel({ data, markerMap, chartWidth }: { data: DebtDailyResponse; markerMap: Map<string, string[]>; chartWidth?: number }) {
  const themeMode = useChartThemeMode();
  // Zoom-aware tick granularity: re-densifies year → quarter → month as the
  // time slider zooms in (see shared/charts/useDateTickGranularity).
  const dates = useMemo(() => data.rows.map((r) => r.date), [data]);
  const { granularity, onEvents } = useDateTickGranularity(dates, chartWidth);
  const option = useMemo(() => {
    const rows = data.rows;

    return buildBaseOption(dates, themeMode, granularity, {
      yAxis: [
        {
          type: "value",
          scale: true,
          name: "SHIBOR (%)",
          nameLocation: "middle",
          nameGap: 50,
          nameTextStyle: { color: MUTED_INLINE_COLOR, fontSize: 10 },
          axisLine: { lineStyle: { color: MUTED_INLINE_COLOR } },
          axisLabel: {
            color: axisColors(themeMode).textColor,
            fontSize: 10,
            formatter: (v: number) => fmtPct(v),
          },
          splitLine: {
            lineStyle: {
              color: axisColors(themeMode).splitLineColor,
              type: "dashed",
              opacity: 0.5,
            },
          },
        },
        { type: "value", scale: true, show: false },
      ],
      series: SHIBOR_SERIES.map((s) => ({
        type: "line" as const,
        name: s.label,
        yAxisIndex: 0,
        data: rows.map((r) => (r as unknown as Record<string, number | null>)[s.col]),
        smooth: false,
        symbol: "none",
        lineStyle: { color: s.color, width: 1.1 },
        z: 3,
      })),
    }, markerMap);
  }, [data, dates, themeMode, markerMap, granularity]);

  const docs = useDocs();
  const aiAskSpec = useMemo<AiAskSpec>(
    () => ({
      intro: docs.text("ui.debt.shibor"),
      instruments: [{ code: "SHIBOR" }],
      series: docs.series("ui.debt.shibor"),
      notes: docs.notes("ui.debt.shibor"),
    }),
    [docs],
  );

  return (
    <BaseChart
      title="SHIBOR — Interbank Offered Rate Fixings"
      subtitle="O/N · 1W · 1M · 3M · 6M · 1Y"
      height={300}
      option={option}
      group={CHART_GROUP}
      aiAsk={aiAskSpec}
      onEvents={onEvents}
    />
  );
}

/**
 * Repo fixing panel — ChinaMoney 回购定盘利率 (CFETS 11:30 fixings).
 *
 * FR = 银行间回购定盘利率 (whole interbank market incl. non-bank — the R-side
 * gauge; FR007 is the IRS floating-leg benchmark), FDR = 银银间回购定盘利率
 * (depositary institutions only — the DR-side gauge). FDR007 is the PBoC
 * operational-target reading: it should sit around the 7d OMO policy rate
 * (the OMO panel's rate line), with the FR007−FDR007 gap pricing non-bank
 * funding friction.
 */
function RepoFixingPanel({ data, markerMap, chartWidth }: { data: DebtDailyResponse; markerMap: Map<string, string[]>; chartWidth?: number }) {
  const themeMode = useChartThemeMode();
  // Zoom-aware tick granularity: re-densifies year → quarter → month as the
  // time slider zooms in (see shared/charts/useDateTickGranularity).
  const dates = useMemo(() => data.rows.map((r) => r.date), [data]);
  const { granularity, onEvents } = useDateTickGranularity(dates, chartWidth);
  const option = useMemo(() => {
    const rows = data.rows;

    return buildBaseOption(dates, themeMode, granularity, {
      yAxis: [
        {
          type: "value",
          scale: true,
          name: "Repo fixing (%)",
          nameLocation: "middle",
          nameGap: 50,
          nameTextStyle: { color: MUTED_INLINE_COLOR, fontSize: 10 },
          axisLine: { lineStyle: { color: MUTED_INLINE_COLOR } },
          axisLabel: {
            color: axisColors(themeMode).textColor,
            fontSize: 10,
            formatter: (v: number) => fmtPct(v),
          },
          splitLine: {
            lineStyle: {
              color: axisColors(themeMode).splitLineColor,
              type: "dashed",
              opacity: 0.5,
            },
          },
        },
        { type: "value", scale: true, show: false },
      ],
      series: REPO_FIXING_SERIES.map((s) => ({
        type: "line" as const,
        name: s.label,
        yAxisIndex: 0,
        data: rows.map((r) => (r as unknown as Record<string, number | null>)[s.col]),
        smooth: false,
        symbol: "none",
        lineStyle: { color: s.color, width: 1.1 },
        z: 3,
      })),
    }, markerMap);
  }, [data, dates, themeMode, markerMap, granularity]);

  const docs = useDocs();
  const aiAskSpec = useMemo<AiAskSpec>(
    () => ({
      intro: docs.text("ui.debt.frr"),
      instruments: [{ code: "REPO-FIXING" }],
      series: docs.series("ui.debt.frr"),
      notes: docs.notes("ui.debt.frr"),
    }),
    [docs],
  );

  return (
    <BaseChart
      title="Repo Fixing — 回购定盘利率 (CFETS FR/FDR)"
      subtitle="FR 银行间 · FDR 银银间 · O/N · 1W · 2W"
      height={300}
      option={option}
      group={CHART_GROUP}
      aiAsk={aiAskSpec}
      onEvents={onEvents}
    />
  );
}

// ----------------------------------------------------------------------------
// ChinaMoney CDS indexes (CFETS-SHCH CDS指数) — the credit default swap
// index family chinamoney.com.cn publishes (stats.debt_cds, LONG grain).
// One index picked per render; every published tenor of that index draws
// as its own line (3M..5Y quoted in bp — a rising quote = widening
// perceived credit risk of the index basket). Its own fetch + cache key
// (/api/debt/cds?index=…), like the credit curves panel.
// ----------------------------------------------------------------------------
const CDS_INDEX_META: Record<string, { toggle: string; zh: string }> = {
  high_grade:     { toggle: "高等级", zh: "CFETS-SHCH-GTHT高等级CDS指数" },
  private_ent:    { toggle: "民企",   zh: "CFETS-SHCH民企CDS指数" },
  yrd:            { toggle: "长三角", zh: "CFETS-SHCH-CBR长三角区域CDS指数" },
  sci_tech:       { toggle: "科创",   zh: "CFETS-SHCH-CBR科创CDS指数" },
  carbon_neutral: { toggle: "碳中和", zh: "CFETS-SHCH-CBR碳中和CDS指数" },
};
const CDS_INDEX_ORDER = ["high_grade", "private_ent", "yrd", "sci_tech", "carbon_neutral"] as const;

interface CdsPanelProps {
  /** The page payload — only its shared date axis (data.dates) is used:
   *  CDS sessions are stats.debt_calendar sessions, so the lookup against
   *  the page dates keeps every panel's crosshair on the same date. */
  data: DebtDailyResponse;
  markerMap: Map<string, string[]>;
  chartWidth?: number;
  /** Bumped by the page's refresh so the CDS fetch re-runs with it. */
  refreshKey: number;
  /** The page-level refresh — the card's own refresh button delegates to it. */
  onRefresh: () => void;
}

function CdsPanel({ data, markerMap, chartWidth, refreshKey, onRefresh }: CdsPanelProps) {
  const themeMode = useChartThemeMode();
  const [index, setIndex] = useState<string>("high_grade");
  const meta = CDS_INDEX_META[index];

  const { data: cdsData, loading, error } = useChartData<DebtCdsResponse>(
    () => fetchDebtCds(index),
    [index, refreshKey],
  );
  // Stale-response guard: keep the rows only while they still match the
  // picked index (the fetch re-runs on every index toggle).
  const cdsRows = useMemo(
    () => (cdsData && cdsData.rows.length > 0
      && cdsData.rows[0].cds_index === index
      ? cdsData.rows
      : []),
    [cdsData, index],
  );

  // Pivot the long rows onto the page's shared date axis: (date, tenor) →
  // index_bp. Only tenors the picked index actually publishes become series.
  const byKey = useMemo(() => {
    const m = new Map<string, number | null>();
    for (const r of cdsRows) m.set(`${r.date}|${r.tenor}`, r.index_bp);
    return m;
  }, [cdsRows]);
  const presentTenors = useMemo(
    () => new Set(cdsRows.map((r) => r.tenor)),
    [cdsRows],
  );

  const dates = data.dates;
  // Zoom-aware tick granularity: re-densifies year → quarter → month as the
  // time slider zooms in (see shared/charts/useDateTickGranularity).
  const { granularity, onEvents } = useDateTickGranularity(dates, chartWidth);
  const option = useMemo(() => {
    if (dates.length === 0 || presentTenors.size === 0) return null;
    return buildBaseOption(dates, themeMode, granularity, {
      yAxis: [
        {
          type: "value",
          scale: true,
          name: "CDS index (bp)",
          nameLocation: "middle",
          nameGap: 50,
          nameTextStyle: { color: MUTED_INLINE_COLOR, fontSize: 10 },
          axisLine: { lineStyle: { color: MUTED_INLINE_COLOR } },
          axisLabel: {
            color: axisColors(themeMode).textColor,
            fontSize: 10,
            formatter: (v: number) => fmtNum(v),
          },
          splitLine: {
            lineStyle: {
              color: axisColors(themeMode).splitLineColor,
              type: "dashed",
              opacity: 0.5,
            },
          },
        },
        { type: "value", scale: true, show: false },
      ],
      series: CDS_TENOR_SERIES
        .filter((s) => presentTenors.has(s.tenor))
        .map((s) => ({
          type: "line" as const,
          name: s.label,
          yAxisIndex: 0,
          data: dates.map((d) => byKey.get(`${d}|${s.tenor}`) ?? null),
          smooth: false,
          symbol: "none",
          lineStyle: { color: s.color, width: 1.1 },
          z: 3,
        })),
    }, markerMap);
  }, [dates, presentTenors, byKey, themeMode, granularity, markerMap]);

  const docs = useDocs();
  const aiAskSpec = useMemo<AiAskSpec>(
    () => ({
      intro: docs.text("ui.debt.cds"),
      instruments: [{ code: "CDS", name: meta.zh }],
      series: docs.series("ui.debt.cds"),
      notes: docs.notes("ui.debt.cds"),
    }),
    [docs, meta.zh],
  );

  const toggleSx = { px: 1, py: 0.25, fontSize: "0.7rem" } as const;
  const tenorLabels = CDS_TENOR_SERIES
    .filter((s) => presentTenors.has(s.tenor))
    .map((s) => s.label)
    .join(" · ");
  return (
    <BaseChart
      title="CDS Indexes (CFETS-SHCH CDS指数)"
      subtitle={tenorLabels ? `${meta.zh} — ${tenorLabels} (bp)` : meta.zh}
      height={300}
      headerAction={
        <RefreshButton
          onClick={onRefresh}
          loading={loading}
          size="tiny"
          tooltip="Refresh CDS index rows (bypass cache)"
        />
      }
      option={option}
      loading={loading}
      error={error ? `Failed to load CDS index rows: ${error}` : null}
      emptyText="No CDS index rows for this index"
      group={CHART_GROUP}
      aiAsk={aiAskSpec}
      onEvents={onEvents}
    >
      <ToggleButtonGroup
        size="small"
        exclusive
        value={index}
        onChange={(_, v: string | null) => v && setIndex(v)}
        title="CDS index (the site's index tab order)"
        sx={{ mb: 0.5 }}
      >
        {CDS_INDEX_ORDER.map((slug) => (
          <ToggleButton
            key={slug}
            value={slug}
            title={CDS_INDEX_META[slug].zh}
            sx={toggleSx}
          >
            {CDS_INDEX_META[slug].toggle}
          </ToggleButton>
        ))}
      </ToggleButtonGroup>
    </BaseChart>
  );
}

export default function DebtPage() {
  // Fetch all data (no date filter — slider handles windowing locally).
  // The shared kit hook owns the loading / error / stale-response lifecycle;
  // the fetcher has no deps, so it re-runs only on refresh().
  const { data: fullData, loading, error, refresh } = useChartData(
    () => fetchDebtDaily(undefined, undefined),
    [],
  );
  // Page content width → the panels' width-adaptive date ticks (quarter
  // by default, loosened to year-start on a narrower chart).
  const rootRef = useRef<HTMLDivElement>(null);
  const chartWidth = useChartWidth(rootRef);
  // Bumped on refresh so the merged yield-curve card re-fetches its
  // credit-family rows (they have their own useChartData lifecycle).
  const [bondRefreshKey, setBondRefreshKey] = useState(0);
  // Same for the CDS panel's per-index fetch.
  const [cdsRefreshKey, setCdsRefreshKey] = useState(0);

  const handleRefresh = useCallback(() => {
    // The rate panels all derive from one fetch: /api/debt (no query
    // string when called with no date filter). Removing that single
    // cache entry + refresh() forces a fresh DB read.
    // The credit families' and CDS panels' fetches key on their index
    // query strings — the prefix wipe covers every variant; the key
    // bumps re-run them.
    invalidateCacheForUrl("/api/debt");
    invalidateCacheForPrefix("/api/debt/credit");
    invalidateCacheForPrefix("/api/debt/cds");
    setBondRefreshKey((k) => k + 1);
    setCdsRefreshKey((k) => k + 1);
    refresh();
  }, [refresh]);

  // Build marker map from ALL rows (so hover shows ops even if outside window)
  // — the PBoC operations are tooltip CONTEXT on the market panels here
  // (their own panels live in the Macro page's CN region).
  const markerMap = useMemo(() => {
    if (!fullData) return new Map<string, string[]>();
    return buildMarkerMap(fullData.rows);
  }, [fullData]);

  return (
    <Stack spacing={2} ref={rootRef}>
      <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 1, flexWrap: "wrap" }}>
        <Box>
          <Typography variant="h5" sx={{ fontWeight: 700 }}>
            Debt Market
          </Typography>
          <Typography variant="body2" color="text.secondary">
            SHIBOR · Repo Fixing (FR/FDR) · ChinaBond Yield Curves · CDS Indexes — the market side, interactive mirror of the builds/bond pipeline; the PBoC side (OMO · Outright Repo / MLF · LPR · policy notices) lives under Macro (CN 中国宏观)
          </Typography>
        </Box>
        <RefreshButton
          onClick={handleRefresh}
          loading={loading}
          label="Refresh"
          tooltip="Refresh all debt panels (bypass cache)"
        />
      </Box>

      {loading && (
        <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
          <CircularProgress size={32} />
        </Box>
      )}
      {error && (
        <Alert severity="error" variant="filled">
          Failed to load debt baseline: {error}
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
              <ShiborPanel data={fullData} markerMap={markerMap} chartWidth={chartWidth} />
              <RepoFixingPanel data={fullData} markerMap={markerMap} chartWidth={chartWidth} />
              <BondYieldCurvesPanel
                data={fullData}
                markerMap={markerMap}
                chartWidth={chartWidth}
                refreshKey={bondRefreshKey}
                onRefresh={handleRefresh}
              />
              <CdsPanel
                data={fullData}
                markerMap={markerMap}
                chartWidth={chartWidth}
                refreshKey={cdsRefreshKey}
                onRefresh={handleRefresh}
              />
            </>
          )}
        </>
      )}
    </Stack>
  );
}
