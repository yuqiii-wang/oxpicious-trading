/**
 * US Macro page — 2-panel multi-chart view mirroring the builds/us_macro
 * pipeline.
 *
 * Layout (vertical stack):
 *   1. US Treasury Yield Curve — ONE parent box, two stacked plots over ONE
 *      shared time window (the BondYieldCurvesPanel in-card pattern):
 *        • top: key tenor yields (2Y / 5Y / 10Y / 30Y) — carries the ONLY
 *          time slider
 *        • bottom (footer slot): term spreads — 2s10s + 3m10s (long −
 *          short, % points; negative = inversion, the zero line marks the
 *          threshold) — NO slider: it follows the yield plot's window
 *          through the manual dataZoom broadcast (chartRefs + zoomSyncing,
 *          the time-slider-dev stacked-panel pattern)
 *      The abs/% toggle (shared OhlcModeToggle) re-bases the YIELD plot as
 *      % change vs each tenor's first valid value in "percentage" mode;
 *      the spread plot keeps its native % pts (spreads cross zero, so a
 *      % change of a spread is meaningless).
 *   2. US equity indices — SPX / IXIC / DJI closes indexed to 100 at the
 *      visible window's start (re-based as the slider window moves).
 *
 * All three charts join a connected group "usmacro" so the crosshair
 * tooltip and the zoom window sync across panels (the Debt page's
 * behaviour, same x-axis date). echarts.connect alone cannot reach the
 * slider-less spread plot — a slider dispatches its action with the
 * slider's component id, and the stripped chart has no component with
 * that id — hence the in-box manual broadcast.
 *
 * Data: stats.v_us_treasury_daily (date-grain — GET /api/usmacro) and
 * stats.us_index ((code, date)-grain — GET /api/usmacro/index), loaded by
 * builds.us_macro. Term spreads / change fields are computed in the
 * pipeline; this page stays a pure data surface.
 */
import { useCallback, useMemo, useRef, useState } from "react";
import type * as echarts from "echarts";
import type { LineSeriesOption } from "echarts";
import { Alert, Box, CircularProgress, Stack, Typography } from "@mui/material";
import RefreshButton from "@/components/RefreshButton";
import OhlcModeToggle from "@/shared/components/OhlcModeToggle";
import {
  fetchUsIndexDaily,
  fetchUsTreasuryDaily,
  invalidateCacheForPrefix,
  invalidateCacheForUrl,
} from "@/lib/api-client";
import { BaseChart, useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import { stripZoomSlider } from "@/shared/charts/dataZoom";
import { pctBaseOf } from "@/shared/charts/pctBase";
import { useChartWidth } from "@/shared/charts/useChartWidth";
import { useDateTickGranularity } from "@/shared/charts/useDateTickGranularity";
import type { AiAskSpec } from "@/shared/ai-ask";
import { useDocs } from "@/shared/docs";
import { fmtDate } from "@/shared/datetime";
import { fmtNum, fmtPct } from "@/lib/series";
import type { OhlcMode } from "@/lib/ohlc";
import type {
  UsTreasuryDailyResponse,
} from "@shared/types";
import {
  MUTED_INLINE_COLOR,
  US_INDEX_SERIES,
  US_TERM_SPREAD_SERIES,
  US_TREASURY_SERIES,
  axisColors,
  commonGrid,
} from "@/theme/chart-palette";
import { buildBaseOption, USMACRO_CHART_GROUP as CHART_GROUP } from "./base-option";

/** Dense daily line — the stacked-panel perf contract (time-slider-dev):
 *  lttb downsampling + no per-segment hit-testing on multi-k-point lines. */
function lineSeries(series: LineSeriesOption): LineSeriesOption {
  return {
    type: "line",
    smooth: false,
    symbol: "none",
    sampling: "lttb",
    triggerLineEvent: false,
    z: 3,
    ...series,
  };
}

// ----------------------------------------------------------------------------
// US Treasury Yield Curve panel — ONE parent box: yield plot (the ONLY time
// slider) + term-spread footer plot that follows through the dataZoom
// broadcast; the abs/% toggle re-bases the yield lines
// ----------------------------------------------------------------------------
function UsTreasuryCurvePanel(
  { data, chartWidth }:
  { data: UsTreasuryDailyResponse; chartWidth?: number },
) {
  const themeMode = useChartThemeMode();
  // "absolute" keeps the page's established presentation (par yields, %);
  // the shared toggle's "percentage" default is the OHLC price panels'
  // convention, not a rate-level panel's.
  const [mode, setMode] = useState<OhlcMode>("absolute");
  const dates = useMemo(() => data.rows.map((r) => r.date), [data]);
  // Both plots share the date axis and the width → ONE zoom-aware tick
  // granularity (re-densifies year → quarter → month as the window narrows).
  const ticks = useDateTickGranularity(dates, chartWidth);

  // Yield lines: absolute = par %; percentage = % change vs the tenor's
  // first valid value (the shared pct-base semantics).
  const yieldLines = useMemo<LineSeriesOption[]>(() => {
    const rows = data.rows;
    return US_TREASURY_SERIES.map((s) => {
      const raw = rows.map((r) => (r as unknown as Record<string, number | null>)[s.col]);
      let vals: Array<number | null> = raw;
      if (mode === "percentage") {
        const base = pctBaseOf(raw);
        vals = base.hasBase && base.baseVal != null
          ? raw.map((v) => (v != null ? (v / base.baseVal - 1) * 100 : null))
          : raw.map(() => null);
      }
      return {
        type: "line" as const,
        name: s.label,
        data: vals,
        lineStyle: { color: s.color, width: 1.1 },
      };
    });
  }, [data, mode]);

  const yieldOption = useMemo(
    () =>
      buildBaseOption(dates, themeMode, ticks.granularity, {
        yAxis: {
          type: "value",
          scale: true,
          name: mode === "absolute" ? "UST yield (%)" : "Yield % chg",
          nameLocation: "middle",
          nameGap: 50,
          nameTextStyle: { color: MUTED_INLINE_COLOR, fontSize: 10 },
          axisLine: { lineStyle: { color: MUTED_INLINE_COLOR } },
          axisLabel: {
            color: axisColors(themeMode).textColor,
            fontSize: 10,
            formatter: (v: number) => (mode === "absolute" ? fmtPct(v) : fmtNum(v)),
          },
          splitLine: {
            lineStyle: {
              color: axisColors(themeMode).splitLineColor,
              type: "dashed",
              opacity: 0.5,
            },
          },
        },
        series: yieldLines.map(lineSeries),
      }, mode === "percentage" ? (v: number) => fmtPct(v, 2) : fmtNum),
    [dates, themeMode, ticks.granularity, yieldLines, mode],
  );

  const spreadOption = useMemo(
    () =>
      stripZoomSlider(
        buildBaseOption(dates, themeMode, ticks.granularity, {
          // No slider under this plot → a tighter bottom margin.
          grid: commonGrid({ left: 64, right: 32, top: 28, bottom: 34 }),
          yAxis: {
            type: "value",
            scale: true,
            name: "Spread (% pts)",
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
          series: US_TERM_SPREAD_SERIES.map((s, i) => ({
            type: "line" as const,
            name: s.label,
            data: data.rows.map((r) => (r as unknown as Record<string, number | null>)[s.col]),
            lineStyle: { color: s.color, width: 1.1 },
            // The zero line rides the first series — negative = the curve
            // is inverted (the recession-watch threshold).
            markLine: i === 0 ? {
              symbol: ["none", "none"],
              silent: true,
              animation: false,
              label: { show: false },
              lineStyle: { color: MUTED_INLINE_COLOR, type: "dashed", width: 1, opacity: 0.7 },
              data: [{ yAxis: 0 }],
            } : undefined,
          })),
        }),
      ),
    [data, dates, themeMode, ticks.granularity],
  );

  // ---- Shared window: the yield plot's slider drives the slider-less
  // spread plot. A dataZoom event on either plot re-dispatches {start, end}
  // to the other (escapeConnect: the window already reached the page group
  // from its source); the zoomSyncing flag stops the echo loop. windowRef
  // re-applies the live window when the spread plot mounts (it has no
  // slider state of its own to restore).
  const chartRefs = useRef<Array<echarts.ECharts | null>>([null, null]);
  const zoomSyncing = useRef(false);
  const windowRef = useRef<{ start: number; end: number } | null>(null);
  const handleDataZoom = useCallback(
    (idx: number) => (params: unknown) => {
      if (zoomSyncing.current) return;
      const p = params as {
        start?: number;
        end?: number;
        batch?: Array<{ start?: number; end?: number }>;
      };
      const dz = p.batch?.[0] ?? p;
      if (dz.start == null || dz.end == null) return;
      windowRef.current = { start: dz.start, end: dz.end };
      zoomSyncing.current = true;
      try {
        chartRefs.current.forEach((inst, j) => {
          if (j !== idx && inst != null && !inst.isDisposed()) {
            inst.dispatchAction({
              type: "dataZoom",
              start: dz.start,
              end: dz.end,
              escapeConnect: true,
            });
          }
        });
      } finally {
        zoomSyncing.current = false;
      }
    },
    [],
  );
  const chartOnReady = useCallback(
    (idx: number) => (inst: echarts.ECharts) => {
      chartRefs.current[idx] = inst;
      const win = windowRef.current;
      if (idx === 1 && win) {
        inst.dispatchAction({ type: "dataZoom", start: win.start, end: win.end, escapeConnect: true });
      }
    },
    [],
  );
  const yieldEvents = useMemo(
    () => ({
      dataZoom: (params: unknown) => {
        ticks.onEvents.datazoom?.(params);
        handleDataZoom(0)(params);
      },
    }),
    [ticks.onEvents, handleDataZoom],
  );
  const spreadEvents = useMemo(
    () => ({
      dataZoom: (params: unknown) => {
        ticks.onEvents.datazoom?.(params);
        handleDataZoom(1)(params);
      },
    }),
    [ticks.onEvents, handleDataZoom],
  );

  const docs = useDocs();
  // One AI-Ask spec for the box — the series catalogs of BOTH plots
  // (names stay byte-identical to the plotted series).
  const aiAskSpec = useMemo<AiAskSpec>(
    () => ({
      intro: docs.text("ui.usmacro.ust"),
      instruments: [{ code: "UST" }],
      series: [...docs.series("ui.usmacro.ust"), ...docs.series("ui.usmacro.spread")],
      notes: [...docs.notes("ui.usmacro.ust"), ...docs.notes("ui.usmacro.spread")],
    }),
    [docs],
  );

  return (
    <BaseChart
      title="US Treasury Yield Curve — Key Tenors"
      subtitle="2Y · 5Y · 10Y · 30Y — top: yield · bottom: term spreads"
      height={300}
      option={yieldOption}
      group={CHART_GROUP}
      aiAsk={aiAskSpec}
      onReady={chartOnReady(0)}
      onEvents={yieldEvents}
      footer={
        <Box sx={{ mt: 0.75 }}>
          <Box sx={{ display: "flex", alignItems: "baseline", gap: 1, flexWrap: "wrap", mb: 0.25 }}>
            <Typography variant="caption" sx={{ fontWeight: 700, fontSize: "0.8rem" }}>
              US Term Spreads — 2s10s · 3m10s
            </Typography>
            <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.75rem" }}>
              10Y−2Y · 10Y−3M (% pts; below zero = inverted)
            </Typography>
          </Box>
          <BaseChart
            variant="bare"
            height={230}
            option={spreadOption}
            group={CHART_GROUP}
            onReady={chartOnReady(1)}
            onEvents={spreadEvents}
          />
        </Box>
      }
    >
      <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap sx={{ mb: 0.5 }}>
        <Box
          component="span"
          title="Absolute = par yields (%) · % Change = each tenor rebased to its first valid value"
        >
          <OhlcModeToggle value={mode} onChange={setMode} />
        </Box>
      </Stack>
    </BaseChart>
  );
}

// ----------------------------------------------------------------------------
// US equity indices panel — closes indexed to 100 at the visible window's
// start; re-based live as the (group-synced) slider window moves
// ----------------------------------------------------------------------------
function UsEquityIndicesPanel(
  { dates, refreshKey, chartWidth }:
  { dates: string[]; refreshKey: number; chartWidth?: number },
) {
  const themeMode = useChartThemeMode();
  const { granularity, onEvents: tickEvents } = useDateTickGranularity(dates, chartWidth);
  // The (group-synced) visible window as percentages over the shared date
  // axis — the re-base anchor. [0, 100] = full history.
  const [zoomRange, setZoomRange] = useState<[number, number]>([0, 100]);

  const handleDataZoom = useCallback((params: unknown) => {
    const p = (params as { batch?: Array<{ start?: number; end?: number }> } & { start?: number; end?: number });
    const z = p.batch?.[0] ?? p;
    if (typeof z.start === "number" && typeof z.end === "number") {
      setZoomRange([z.start, z.end]);
    }
  }, []);

  const onEvents = useMemo(
    () => ({ ...tickEvents, dataZoom: handleDataZoom }),
    [tickEvents, handleDataZoom],
  );

  // The indices fetch has its own lifecycle (separate endpoint);
  // refreshKey bumps it alongside the page-level refresh.
  const { data, loading, error } = useChartData(
    () => fetchUsIndexDaily(),
    [refreshKey],
  );

  const { option, anchorDate } = useMemo(() => {
    // Union date axis (the identity dates — both panels share it).
    const n = dates.length;
    const lo = n > 1 ? Math.round((zoomRange[0] / 100) * (n - 1)) : 0;
    const hi = n > 1 ? Math.round((zoomRange[1] / 100) * (n - 1)) : Math.max(n - 1, 0);
    // close map: date → (code → close)
    const closeMap = new Map<string, Record<string, number | null>>();
    for (const row of data?.rows ?? []) {
      let slot = closeMap.get(row.date);
      if (!slot) {
        slot = {};
        closeMap.set(row.date, slot);
      }
      slot[row.code] = row.close;
    }
    let anchor = dates[lo] ?? "";
    const series = US_INDEX_SERIES.map((s) => {
      const vals = dates.map((d) => closeMap.get(d)?.[s.col] ?? null);
      // Base = the first non-null close inside the visible window — the
      // re-base anchor every series shares, so 100 = the window start.
      let base: number | null = null;
      for (let i = lo; i <= hi && base === null; i++) {
        if (vals[i] != null) base = vals[i];
      }
      if (base != null) {
        const d0 = dates.find((_, i) => vals[i] != null && i >= lo && i <= hi);
        if (d0) anchor = d0;
      }
      return {
        type: "line" as const,
        name: s.label,
        data: vals.map((v) => (v != null && base != null ? (v / base) * 100 : null)),
        smooth: false,
        symbol: "none",
        connectNulls: true, // bridge the bond-only days (Columbus/Veterans)
        lineStyle: { color: s.color, width: 1.1 },
        z: 3,
      };
    });

    const opt = buildBaseOption(dates, themeMode, granularity, {
      yAxis: {
        type: "value",
        scale: true,
        name: "Indexed (100 = window start)",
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
      series,
    });
    return { option: opt, anchorDate: anchor };
  }, [data, dates, themeMode, granularity, zoomRange]);

  const docs = useDocs();
  const aiAskSpec = useMemo<AiAskSpec>(
    () => ({
      intro: docs.text("ui.usmacro.indices"),
      instruments: [{ code: "US-INDICES" }],
      series: docs.series("ui.usmacro.indices"),
      notes: docs.notes("ui.usmacro.indices"),
    }),
    [docs],
  );

  return (
    <BaseChart
      title="US Equity Indices — Re-based Comparison"
      subtitle={anchorDate ? `S&P 500 · NASDAQ Comp · Dow — 100 = close at ${fmtDate(anchorDate)}` : "S&P 500 · NASDAQ Comp · Dow — 100 = window start"}
      height={300}
      option={option}
      loading={loading}
      error={error ? `Failed to load US index bars: ${error}` : null}
      emptyText="No US index rows"
      group={CHART_GROUP}
      aiAsk={aiAskSpec}
      onEvents={onEvents}
    />
  );
}

// ----------------------------------------------------------------------------
// Page
// ----------------------------------------------------------------------------
export default function UsMacroPage() {
  // Treasury fetch = the page's date axis (the identity dates — the union
  // of the curve and equity calendars); the indices fetch rides in its own
  // panel (separate endpoint / cache key).
  const { data: treasuryData, loading, error, refresh } = useChartData(
    () => fetchUsTreasuryDaily(undefined, undefined),
    [],
  );
  // Page content width → the panels' width-adaptive date ticks.
  const rootRef = useRef<HTMLDivElement>(null);
  const chartWidth = useChartWidth(rootRef);
  // Bumped on refresh so the indices panel re-fetches its own endpoint.
  const [indexRefreshKey, setIndexRefreshKey] = useState(0);

  const handleRefresh = useCallback(() => {
    // The treasury panels derive from /api/usmacro (no query string);
    // the indices fetch keys on /api/usmacro/index — the prefix wipe
    // covers every variant; the key bump re-runs it.
    invalidateCacheForUrl("/api/usmacro");
    invalidateCacheForPrefix("/api/usmacro/index");
    setIndexRefreshKey((k) => k + 1);
    refresh();
  }, [refresh]);

  return (
    <Stack spacing={2} ref={rootRef}>
      <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 1, flexWrap: "wrap" }}>
        <Box>
          <Typography variant="h5" sx={{ fontWeight: 700 }}>
            US Macro
          </Typography>
          <Typography variant="body2" color="text.secondary">
            US Treasury Yield Curve (top: tenor yields · bottom: 2s10s / 3m10s term spreads) · S&P 500 / NASDAQ Composite / Dow Jones — interactive mirror of the builds/us_macro pipeline
          </Typography>
        </Box>
        <RefreshButton
          onClick={handleRefresh}
          loading={loading}
          label="Refresh"
          tooltip="Refresh all US macro panels (bypass cache)"
        />
      </Box>

      {loading && (
        <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
          <CircularProgress size={32} />
        </Box>
      )}
      {error && (
        <Alert severity="error" variant="filled">
          Failed to load US treasury curve: {error}
        </Alert>
      )}
      {!loading && !error && treasuryData && (
        <>
          {treasuryData.rows.length === 0 ? (
            <Alert severity="warning">No data available.</Alert>
          ) : (
            <>
              <Typography variant="caption" color="text.secondary">
                {treasuryData.rows.length} US business days · {fmtDate(treasuryData.dates[0])} → {fmtDate(treasuryData.dates[treasuryData.dates.length - 1])}
              </Typography>
              <UsTreasuryCurvePanel data={treasuryData} chartWidth={chartWidth} />
              <UsEquityIndicesPanel
                dates={treasuryData.dates}
                refreshKey={indexRefreshKey}
                chartWidth={chartWidth}
              />
            </>
          )}
        </>
      )}
    </Stack>
  );
}
