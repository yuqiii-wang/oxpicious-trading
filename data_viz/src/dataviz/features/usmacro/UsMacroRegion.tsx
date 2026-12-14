/**
 * US region of the Macro page (/dataviz/macro) — the 4 US panels over the
 * macro classification's L1 `US` 美国宏观, mirroring the builds/us_macro
 * pipeline. The page mounts the region with the panels its
 * classification-nav selection resolves to (`panelIds`, declared in
 * ./panels.ts, resolved by features/macro/regions.ts): an L1 pick mounts
 * all four, an L2 (asset class) the panels plotting that class's series,
 * an L3 (series) pick the one panel plotting it.
 *
 * Layout (vertical stack):
 *   1. US Treasury Yield Curve — ONE parent box, two stacked plots over ONE
 *      shared time window (the BondYieldCurvesPanel in-card pattern):
 *        • top: key tenor yields (2Y / 5Y / 10Y / 30Y) — carries the ONLY
 *          time slider
 *          (both plots connectNulls: the identity axis carries every
 *          source's dates — the curve publishes nothing on weekends and
 *          bond-holiday/fx-only days, and unbridged lines render sparse)
 *        • bottom (footer slot): term spreads — 10Y−2Y + 10Y−3M (long −
 *          short, % points; negative = inversion, the zero line marks the
 *          threshold) — NO slider: it follows the yield plot's window
 *          through the manual dataZoom broadcast (chartRefs + zoomSyncing,
 *          the time-slider-dev stacked-panel pattern)
 *      The abs/% toggle (shared OhlcModeToggle) re-bases the YIELD plot as
 *      % change vs each tenor's first valid value in "percentage" mode;
 *      the spread plot keeps its native % pts (spreads cross zero, so a
 *      % change of a spread is meaningless).
 *   2. US equity indices — SPX / IXIC / DJI closes with the shared abs/%
 *      toggle (OhlcModeToggle, default "percentage"): "% Change" shows %
 *      change vs the visible window's start (re-based live as the slider
 *      window moves); "Absolute" shows raw index close levels.
 *   3. US Dollar Index — the DXY close as a raw level line (a level index,
 *      not rebased; the fx calendar carries bars on bond/equity holidays,
 *      bridged with connected nulls).
 *   4. US Overnight Rates — ONE parent box, two stacked plots over ONE
 *      shared time window (the treasury panel's in-card pattern, through
 *      the shared useZoomBroadcast hook):
 *        • top: SOFR (the NY Fed market overnight benchmark, line) beside
 *          IORB (the Fed's administered policy rate, STEP line —
 *          `step: "start"` because IORB is effective ON the date FRED
 *          records, unlike the Debt page's LPR "effective next day"
 *          `step: "end"`) — carries the ONLY time slider
 *        • bottom (footer slot): the SOFR−IORB spread (the corridor read;
 *          NULL before IORB's 2021-07-29 inception, the zero line marks
 *          the administered floor) — NO slider: it follows the rate
 *          plot's window through the dataZoom broadcast
 *      SOFR history reaches back to 2018-04 — before the curve/equity
 *      horizon (2020) — so the region computes zoomStart = the first curve
 *      date and every panel opens there (the slider reaches left to the
 *      SOFR-only era).
 *
 * All charts join a connected group "usmacro" so the crosshair
 * tooltip and the zoom window sync across the region's panels (the Debt
 * page's behaviour, same x-axis date; the Macro page's other regions ride
 * their own groups — different calendars). echarts.connect alone cannot
 * reach the slider-less spread plot — a slider dispatches its action with
 * the slider's component id, and the stripped chart has no component with
 * that id — hence the in-box manual broadcast.
 *
 * Data: stats.v_us_treasury_daily (date-grain — GET /api/usmacro),
 * stats.us_index ((code, date)-grain — GET /api/usmacro/index) and
 * stats.v_us_short_rate_daily (date-grain — GET /api/usmacro/rates),
 * loaded by builds.us_macro. Term spreads / change fields /
 * sofr_iorb_spread are computed in the pipeline; this region stays a pure
 * data surface. Refresh rides the page: the nav's Refresh wipes the panel
 * caches (useSecNav onInvalidateCache) and bumps `refreshKey`, the deps of
 * every fetch below.
 */
import { useCallback, useMemo, useRef, useState } from "react";
import type * as echarts from "echarts";
import type { LineSeriesOption } from "echarts";
import { Alert, Box, CircularProgress, Stack, Typography } from "@mui/material";
import OhlcModeToggle from "@/shared/components/OhlcModeToggle";
import {
  fetchUsIndexDaily,
  fetchUsShortRateDaily,
  fetchUsTreasuryDaily,
} from "@/lib/api-client";
import { BaseChart, useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import { stripZoomSlider } from "@/shared/charts/dataZoom";
import { pctBaseOf } from "@/shared/charts/pctBase";
import { useDateTickGranularity } from "@/shared/charts/useDateTickGranularity";
import { showsZoomWindow, useZoomBroadcast } from "@/shared/charts/useZoomBroadcast";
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
  US_DOLLAR_SERIES,
  US_INDEX_SERIES,
  US_SHORT_RATE_SERIES,
  US_SHORT_RATE_SPREAD_SERIES,
  US_TERM_SPREAD_SERIES,
  US_TREASURY_SERIES,
  axisColors,
  commonDataZoom,
  commonGrid,
} from "@/theme/chart-palette";
import type { MacroRegionProps } from "../macro/types";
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
  { data, zoomStart, chartWidth }:
  { data: UsTreasuryDailyResponse; zoomStart: number; chartWidth?: number },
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
  // first valid value (the shared pct-base semantics). connectNulls bridges
  // the identity axis's market-closed slots (weekends + bond-holiday/fx-only
  // days where the curve publishes nothing) — the equity/DXY/rates panels'
  // bridging behaviour, without which the lines render as sparse fragments.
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
        connectNulls: true,
        itemStyle: { color: s.color },
        lineStyle: { color: s.color, width: 1.1 },
      };
    });
  }, [data, mode]);

  const yieldOption = useMemo(
    () =>
      buildBaseOption(dates, themeMode, ticks.granularity, {
        // Open on the curve era (the identity axis now reaches back to
        // SOFR's 2018-04; the slider reaches the SOFR-only years).
        dataZoom: commonDataZoom({}, zoomStart, 100),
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
    [dates, themeMode, ticks.granularity, yieldLines, mode, zoomStart],
  );

  const spreadOption = useMemo(
    () =>
      stripZoomSlider(
        buildBaseOption(dates, themeMode, ticks.granularity, {
          // Open on the curve era, matching the yield plot's window.
          dataZoom: commonDataZoom({}, zoomStart, 100),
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
          series: US_TERM_SPREAD_SERIES.map((s, i) =>
            lineSeries({
              name: s.label,
              data: data.rows.map((r) => (r as unknown as Record<string, number | null>)[s.col]),
              connectNulls: true, // bridge the market-closed identity slots
              itemStyle: { color: s.color },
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
            }),
          ),
        }),
      ),
    [data, dates, themeMode, ticks.granularity, zoomStart],
  );

  // ---- Shared window: the yield plot's slider drives the slider-less
  // spread plot. A dataZoom event on either plot re-dispatches {start, end}
  // to the other (escapeConnect: the window already reached the page group
  // from its source); the zoomSyncing flag stops the echo loop, and a
  // sibling already showing the window gets no re-send (a connect-forwarded
  // window echoed back to its source recurses — showsZoomWindow). windowRef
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
          if (
            j !== idx &&
            inst != null &&
            !inst.isDisposed() &&
            !showsZoomWindow(inst, dz.start, dz.end)
          ) {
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
              US Term Spreads — 10Y−2Y · 10Y−3M
            </Typography>
            <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.75rem" }}>
              % pts · below zero = inverted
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
// US equity indices panel — SPX / IXIC / DJI with the shared abs/% toggle
// (OhlcModeToggle): "% Change" re-bases each index to 0% at the visible
// window's start (live as the group-synced slider moves); "Absolute" plots
// the raw index close levels.
// ----------------------------------------------------------------------------
function UsEquityIndicesPanel(
  { dates, refreshKey, zoomStart, chartWidth }:
  { dates: string[]; refreshKey: number; zoomStart: number; chartWidth?: number },
) {
  const themeMode = useChartThemeMode();
  // Default "percentage" (the shared OhlcModeToggle convention) so the three
  // differently scaled indices (SPX / IXIC / DJI) compare on one % axis.
  const [mode, setMode] = useState<OhlcMode>("percentage");
  const { granularity, onEvents: tickEvents } = useDateTickGranularity(dates, chartWidth);
  // The (group-synced) visible window as percentages over the shared date
  // axis — the re-base anchor in "percentage" mode. Opens on the curve era
  // (zoomStart = the first curve date; the identity axis reaches back to
  // SOFR's 2018-04). [0, 100] = full history.
  const [zoomRange, setZoomRange] = useState<[number, number]>(() => [zoomStart, 100]);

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
  // refreshKey bumps it alongside the Macro page's Refresh.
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
      let plotted: Array<number | null> = vals;
      if (mode === "percentage") {
        // Base = the first finite non-zero close inside the visible window —
        // the re-base anchor every series shares, so 0% = the window start.
        let base: number | null = null;
        for (let i = lo; i <= hi && base === null; i++) {
          const v = vals[i];
          if (v != null && Number.isFinite(v) && Math.abs(v) >= 1e-9) {
            base = v;
            anchor = dates[i] ?? anchor;
          }
        }
        plotted = base != null
          ? vals.map((v) => (v != null ? (v / base - 1) * 100 : null))
          : vals.map(() => null);
      }
      return {
        type: "line" as const,
        name: s.label,
        data: plotted,
        smooth: false,
        symbol: "none",
        connectNulls: true, // bridge the bond-only days (Columbus/Veterans)
        itemStyle: { color: s.color },
        lineStyle: { color: s.color, width: 1.1 },
        z: 3,
      };
    });

    const opt = buildBaseOption(dates, themeMode, granularity, {
      // Open on the curve era, matching the yield plot's initial window.
      dataZoom: commonDataZoom({}, zoomStart, 100),
      yAxis: {
        type: "value",
        scale: true,
        name: mode === "percentage" ? "% change (0% = window start)" : "Index level",
        nameLocation: "middle",
        nameGap: 50,
        nameTextStyle: { color: MUTED_INLINE_COLOR, fontSize: 10 },
        axisLine: { lineStyle: { color: MUTED_INLINE_COLOR } },
        axisLabel: {
          color: axisColors(themeMode).textColor,
          fontSize: 10,
          formatter: (v: number) => (mode === "percentage" ? fmtPct(v) : fmtNum(v)),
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
    }, mode === "percentage" ? (v: number) => fmtPct(v, 2) : fmtNum);
    return { option: opt, anchorDate: anchor };
  }, [data, dates, themeMode, granularity, zoomRange, mode, zoomStart]);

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

  const subtitle = mode === "percentage"
    ? (anchorDate
      ? `S&P 500 · NASDAQ Comp · Dow — % change vs ${fmtDate(anchorDate)}`
      : "S&P 500 · NASDAQ Comp · Dow — % change vs window start")
    : "S&P 500 · NASDAQ Comp · Dow — raw close levels";

  return (
    <BaseChart
      title="US Equity Indices — Re-based Comparison"
      subtitle={subtitle}
      height={300}
      option={option}
      loading={loading}
      error={error ? `Failed to load US index bars: ${error}` : null}
      emptyText="No US index rows"
      group={CHART_GROUP}
      aiAsk={aiAskSpec}
      onEvents={onEvents}
    >
      <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap sx={{ mb: 0.5 }}>
        <Box
          component="span"
          title="Absolute = raw index close levels · % Change = each index rebased to 0% at the visible window's start"
        >
          <OhlcModeToggle value={mode} onChange={setMode} />
        </Box>
      </Stack>
    </BaseChart>
  );
}

// ----------------------------------------------------------------------------
// US Dollar Index panel — the DXY close as a RAW LEVEL line (the index is
// already a comparable level; rebasing a single line adds nothing). The
// series is the ICE-formula reconstruction from the six basket pairs' daily
// closes (downloads.macro.usd_index; validated to ±0.02 vs the ICE quote).
// The fx calendar carries bars on bond/equity holidays (Thanksgiving, Good
// Friday) — the identity date axis is the union of the calendars,
// connectNulls bridges the equity-only gaps.
// ----------------------------------------------------------------------------
function UsDollarIndexPanel(
  { dates, refreshKey, zoomStart, chartWidth }:
  { dates: string[]; refreshKey: number; zoomStart: number; chartWidth?: number },
) {
  const themeMode = useChartThemeMode();
  const { granularity, onEvents: tickEvents } = useDateTickGranularity(dates, chartWidth);

  // The dollar fetch rides the same /api/usmacro/index endpoint (one code);
  // refreshKey bumps it alongside the Macro page's Refresh.
  const { data, loading, error } = useChartData(
    () => fetchUsIndexDaily("DXY"),
    [refreshKey],
  );

  const { option, lastClose } = useMemo(() => {
    const closeByDate = new Map<string, number | null>();
    let last: { date: string; close: number; changePct: number | null } | null = null;
    for (const row of data?.rows ?? []) {
      if (row.code !== "DXY") continue;
      closeByDate.set(row.date, row.close);
      if (row.close != null) {
        last = { date: row.date, close: row.close, changePct: row.change_pct };
      }
    }
    const series = US_DOLLAR_SERIES.map((s) => ({
      type: "line" as const,
      name: s.label,
      data: dates.map((d) => closeByDate.get(d) ?? null),
      smooth: false,
      symbol: "none",
      connectNulls: true,
      sampling: "lttb",
      triggerLineEvent: false,
      itemStyle: { color: s.color },
      lineStyle: { color: s.color, width: 1.2 },
      z: 3,
    }));

    const opt = buildBaseOption(dates, themeMode, granularity, {
      // Open on the curve era, matching the yield plot's initial window.
      dataZoom: commonDataZoom({}, zoomStart, 100),
      yAxis: {
        type: "value",
        scale: true,
        name: "Index level",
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
    return { option: opt, lastClose: last };
  }, [data, dates, themeMode, granularity, zoomStart]);

  const docs = useDocs();
  const aiAskSpec = useMemo<AiAskSpec>(
    () => ({
      intro: docs.text("ui.usmacro.usd"),
      instruments: [{ code: "DXY" }],
      series: docs.series("ui.usmacro.usd"),
      notes: docs.notes("ui.usmacro.usd"),
    }),
    [docs],
  );

  return (
    <BaseChart
      title="US Dollar Index — USD vs Major Currencies"
      subtitle={lastClose
        ? `6-currency basket level — last close ${fmtNum(lastClose.close)} (${fmtPct(lastClose.changePct)} · ${fmtDate(lastClose.date)})`
        : "6-currency basket level"}
      height={300}
      option={option}
      loading={loading}
      error={error ? `Failed to load US Dollar Index bars: ${error}` : null}
      emptyText="No US Dollar Index rows"
      group={CHART_GROUP}
      aiAsk={aiAskSpec}
      onEvents={tickEvents}
    />
  );
}

// ----------------------------------------------------------------------------
// US Overnight Rates panel — ONE parent box, two stacked plots (the
// treasury panel's in-card pattern through the shared useZoomBroadcast
// hook): TOP = SOFR (the NY Fed market overnight benchmark, line) beside
// IORB (the Fed's administered policy rate, STEP line — `step: "start"`
// because the rate FRED records on date D is in effect FROM D; the Debt
// page's LPR uses `step: "end"` for the opposite "effective next day"
// semantics), carrying the ONLY time slider. FOOTER = the SOFR−IORB
// spread (the corridor read; NULL before IORB's 2021-07-29 inception —
// connectNulls bridges only interior gaps so the line starts at the
// IORB era; the dashed zero line marks the administered floor:
// persistent positive = reserve scarcity) — slider-less, follows the
// rate plot's window through the manual broadcast.
// ----------------------------------------------------------------------------
function UsShortRatePanel(
  { dates, refreshKey, zoomStart, chartWidth }:
  { dates: string[]; refreshKey: number; zoomStart: number; chartWidth?: number },
) {
  const themeMode = useChartThemeMode();
  // Both plots share the date axis and the width → ONE zoom-aware tick
  // granularity (re-densifies year → quarter → month as the window narrows).
  const ticks = useDateTickGranularity(dates, chartWidth);
  // The box's shared-window machinery (main plot's slider → footer plot).
  const { chartOnReady, broadcastEvents } = useZoomBroadcast(2);

  // The rates fetch rides its own /api/usmacro/rates endpoint;
  // refreshKey bumps it alongside the Macro page's Refresh.
  const { data, loading, error } = useChartData(
    () => fetchUsShortRateDaily(),
    [refreshKey],
  );

  const { rateLines, lastReading } = useMemo(() => {
    const rateByDate = new Map<string, Record<"sofr" | "iorb", number | null>>();
    let last: { date: string; sofr: number; iorb: number | null; spread: number | null } | null = null;
    for (const row of data?.rows ?? []) {
      rateByDate.set(row.date, { sofr: row.sofr, iorb: row.iorb });
      if (row.sofr != null) {
        last = { date: row.date, sofr: row.sofr, iorb: row.iorb, spread: row.sofr_iorb_spread };
      }
    }
    const lines = US_SHORT_RATE_SERIES.map((s) =>
      lineSeries({
        name: s.label,
        data: dates.map((d) => rateByDate.get(d)?.[s.col] ?? null),
        connectNulls: true, // bridge the curve-only days (SOFR lands T+1)
        ...(s.col === "iorb"
          ? { step: "start" as const, lineStyle: { color: s.color, width: 1.4, type: "solid" as const } }
          : { lineStyle: { color: s.color, width: 1.2 } }),
        itemStyle: { color: s.color },
      }),
    );
    return { rateLines: lines, lastReading: last };
  }, [data, dates]);

  const rateOption = useMemo(
    () =>
      buildBaseOption(dates, themeMode, ticks.granularity, {
        // Open on the curve era (the identity axis now reaches back to
        // SOFR's 2018-04; the slider reaches the SOFR-only years). This
        // plot carries the box's ONLY time slider.
        dataZoom: commonDataZoom({}, zoomStart, 100),
        yAxis: {
          type: "value",
          scale: true,
          name: "Rate (%)",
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
        series: rateLines,
      }, (v: number) => fmtPct(v, 2)),
    [dates, themeMode, ticks.granularity, rateLines, zoomStart],
  );

  const spreadOption = useMemo(() => {
    const spreadByDate = new Map<string, number | null>();
    for (const row of data?.rows ?? []) {
      spreadByDate.set(row.date, row.sofr_iorb_spread);
    }
    return stripZoomSlider(
      buildBaseOption(dates, themeMode, ticks.granularity, {
        // Follows the rate plot's window through the manual broadcast —
        // the window ships in the option so a mount before the first
        // zoom event still opens on the curve era.
        dataZoom: commonDataZoom({}, zoomStart, 100),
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
        series: US_SHORT_RATE_SPREAD_SERIES.map((s) =>
          lineSeries({
            name: s.label,
            data: dates.map((d) => spreadByDate.get(d) ?? null),
            connectNulls: true, // bridge frontier days where SOFR lags IORB
            itemStyle: { color: s.color },
            lineStyle: { color: s.color, width: 1.1 },
            // The zero line rides the single series — positive = the
            // market rate sitting at/above the administered floor.
            markLine: {
              symbol: ["none", "none"],
              silent: true,
              animation: false,
              label: { show: false },
              lineStyle: { color: MUTED_INLINE_COLOR, type: "dashed", width: 1, opacity: 0.7 },
              data: [{ yAxis: 0 }],
            },
          }),
        ),
      }),
    );
  }, [data, dates, themeMode, ticks.granularity, zoomStart]);

  const rateEvents = useMemo(
    () => broadcastEvents(0, ticks.onEvents.datazoom),
    [broadcastEvents, ticks.onEvents],
  );
  const spreadEvents = useMemo(
    () => broadcastEvents(1, ticks.onEvents.datazoom),
    [broadcastEvents, ticks.onEvents],
  );

  const docs = useDocs();
  // One AI-Ask spec for the box — the series catalogs of BOTH plots
  // (names stay byte-identical to the plotted series).
  const aiAskSpec = useMemo<AiAskSpec>(
    () => ({
      intro: docs.text("ui.usmacro.rates"),
      instruments: [{ code: "SOFR-IORB" }],
      series: [...docs.series("ui.usmacro.rates"), ...docs.series("ui.usmacro.rates-spread")],
      notes: [...docs.notes("ui.usmacro.rates"), ...docs.notes("ui.usmacro.rates-spread")],
    }),
    [docs],
  );

  return (
    <BaseChart
      title="US Overnight Rates — SOFR · IORB"
      subtitle={lastReading
        ? `Market overnight vs the Fed's administered rate — last SOFR ${fmtPct(lastReading.sofr, 2)} · IORB ${lastReading.iorb != null ? fmtPct(lastReading.iorb, 2) : "n/a"} · spread ${lastReading.spread != null ? fmtNum(lastReading.spread) : "n/a"} (% pts · ${fmtDate(lastReading.date)})`
        : "Market overnight vs the Fed's administered rate"}
      height={300}
      option={rateOption}
      loading={loading}
      error={error ? `Failed to load US overnight rates: ${error}` : null}
      emptyText="No US overnight-rate rows"
      group={CHART_GROUP}
      aiAsk={aiAskSpec}
      onReady={chartOnReady(0)}
      onEvents={rateEvents}
      footer={
        <Box sx={{ mt: 0.75 }}>
          <Box sx={{ display: "flex", alignItems: "baseline", gap: 1, flexWrap: "wrap", mb: 0.25 }}>
            <Typography variant="caption" sx={{ fontWeight: 700, fontSize: "0.8rem" }}>
              SOFR − IORB Spread
            </Typography>
            <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.75rem" }}>
              % pts · above zero = market rate over the administered floor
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
    />
  );
}

// ----------------------------------------------------------------------------
// Region — the Macro page mounts it with the panels its nav selection
// resolves to (./panels.ts), all over the treasury identity date axis
// ----------------------------------------------------------------------------
export default function UsMacroRegion({ panelIds, chartWidth, refreshKey }: MacroRegionProps) {
  // Treasury fetch = the region's date axis (the identity dates — the union
  // of the curve, equity and short-rate calendars); the indices and
  // short-rate fetches ride in their own panels (separate endpoints /
  // cache keys). refreshKey = the Macro page's Refresh counter.
  const { data: treasuryData, loading, error } = useChartData(
    () => fetchUsTreasuryDaily(undefined, undefined),
    [refreshKey],
  );

  // The identity axis now reaches back to SOFR's 2018-04 inception (the
  // curve/equity horizon stays 2020+), so every panel opens on the FIRST
  // CURVE DATE (zoomStart) — the slider reaches left to the SOFR-only era.
  const zoomStart = useMemo(() => {
    const rows = treasuryData?.rows ?? [];
    const n = rows.length;
    if (n < 2) return 0;
    let idx = 0;
    for (let i = 0; i < n; i++) {
      const r = rows[i] as unknown as Record<string, number | null>;
      if (US_TREASURY_SERIES.some((s) => r[s.col] != null)) {
        idx = i;
        break;
      }
    }
    return (idx / (n - 1)) * 100;
  }, [treasuryData]);

  const show = (id: string): boolean => panelIds.includes(id);

  return (
    <Stack spacing={2}>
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
              {show("treasury") && (
                <UsTreasuryCurvePanel data={treasuryData} zoomStart={zoomStart} chartWidth={chartWidth} />
              )}
              {show("equity") && (
                <UsEquityIndicesPanel
                  dates={treasuryData.dates}
                  refreshKey={refreshKey}
                  zoomStart={zoomStart}
                  chartWidth={chartWidth}
                />
              )}
              {show("dollar") && (
                <UsDollarIndexPanel
                  dates={treasuryData.dates}
                  refreshKey={refreshKey}
                  zoomStart={zoomStart}
                  chartWidth={chartWidth}
                />
              )}
              {show("rates") && (
                <UsShortRatePanel
                  dates={treasuryData.dates}
                  refreshKey={refreshKey}
                  zoomStart={zoomStart}
                  chartWidth={chartWidth}
                />
              )}
            </>
          )}
        </>
      )}
    </Stack>
  );
}
