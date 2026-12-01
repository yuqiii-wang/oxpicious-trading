/**
 * Global Macro page — daily bars by asset class (precious metals / energy /
 * crypto), mirroring the builds.macro pipeline (downloads.macro.gold_silver
 * → stats.macro_*). The plotted history starts 2020-01-01
 * (MACRO_AXIS_START) — the date axis / ticks never reach further back.
 *
 * Layout — each asset-class section renders as ONE parent box with the
 * section's plots stacked inside (the in-card multi-plot pattern, the
 * time-slider-dev skill / shared useZoomBroadcast hook):
 *   Precious Metals 贵金属
 *     • Gold 黄金 — SGE Au99.99 (CNY/克, left axis) + COMEX GC (USD/ozt,
 *       right axis) — carries the ONLY time slider
 *     • Silver 白银 — SGE Ag99.99 (CNY/kg, left) + COMEX SI (USD/ozt,
 *       right) — footer plot, NO slider: follows the gold plot's window
 *       through the dataZoom broadcast
 *   Energy 能源
 *     • Natural Gas 天然气 — NYMEX NG (USD/MMBtu) — the slider
 *     • Crude Oil 原油 — NYMEX CL (USD/bbl) — footer, synced
 *   Crypto 加密货币
 *     • Bitcoin 比特币 — Binance BTC (USD) — the slider
 *     • Ethereum 以太坊 — Binance ETH (USD) — footer, synced
 *
 * Every plot joins the connected group "macro" so the crosshair tooltip
 * and the zoom window stay shared across sections (same x-axis date);
 * echarts.connect alone cannot reach the slider-less footer plots — the
 * in-box broadcast is the zoom carrier there. The metal plots ride twin
 * y-axes; the energy / crypto plots a single USD axis — quote units are
 * never placed on one scale, and units come from the data
 * (macro_identity.unit) without client-side conversion.
 */
import { useCallback, useMemo, useRef } from "react";
import { Alert, Box, CircularProgress, Stack, Typography } from "@mui/material";
import RefreshButton from "@/components/RefreshButton";
import { fetchMacroDaily, invalidateCacheForUrl } from "@/lib/api-client";
import { BaseChart, useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import { stripZoomSlider } from "@/shared/charts/dataZoom";
import { useZoomBroadcast } from "@/shared/charts/useZoomBroadcast";
import { useChartWidth } from "@/shared/charts/useChartWidth";
import { useDateTickGranularity } from "@/shared/charts/useDateTickGranularity";
import type { MacroDailyResponse } from "@shared/types";
import {
  MACRO_SGE_COLOR,
  MACRO_COMEX_COLOR,
  MACRO_ENERGY_COLOR,
  MACRO_CRYPTO_COLOR,
  commonGrid,
} from "@/theme/chart-palette";
import { buildBaseOption, MACRO_TWIN_AXES, macroSingleAxis, type MacroAxisSpec } from "./base-option";

const CHART_GROUP = "macro";

/** The page's date axis (and every panel's ticks) starts here — pre-2020
 *  history stays in stats.macro_* but is not plotted on this page. */
const MACRO_AXIS_START = "2020-01-01";

interface MacroSeriesSpec {
  code: string;
  label: string;
  color: string;
  yAxisIndex: number;
}

/** One plot inside a section box: [0] is the main plot (the card's own
 *  chart, the ONLY time slider); the rest render as slider-less footer
 *  plots that follow the main plot's window. Module-level constants — the
 *  option memos key on this identity (ui-charts: never a fresh array per
 *  render). */
interface MacroPlotSpec {
  /** Main plot: the card title · footer plots: the caption title. */
  title: string;
  /** Main plot: the card subtitle · footer plots: the caption note. */
  subtitle: string;
  series: MacroSeriesSpec[];
  axes: MacroAxisSpec[];
}

const METALS_PLOTS: MacroPlotSpec[] = [
  {
    title: "Gold 黄金 — SGE spot vs COMEX main continuous",
    subtitle: "Au99.99 (CNY/克, left) · GC (USD/ozt, right)",
    axes: MACRO_TWIN_AXES,
    series: [
      { code: "Au99.99", label: "SGE Au99.99 (CNY/克)", color: MACRO_SGE_COLOR, yAxisIndex: 0 },
      { code: "GC", label: "COMEX GC (USD/ozt)", color: MACRO_COMEX_COLOR, yAxisIndex: 1 },
    ],
  },
  {
    title: "Silver 白银 — SGE spot vs COMEX main continuous",
    subtitle: "Ag99.99 (CNY/kg, left) · SI (USD/ozt, right)",
    axes: MACRO_TWIN_AXES,
    series: [
      { code: "Ag99.99", label: "SGE Ag99.99 (CNY/kg)", color: MACRO_SGE_COLOR, yAxisIndex: 0 },
      { code: "SI", label: "COMEX SI (USD/ozt)", color: MACRO_COMEX_COLOR, yAxisIndex: 1 },
    ],
  },
];

const ENERGY_PLOTS: MacroPlotSpec[] = [
  {
    title: "Natural Gas 天然气 — NYMEX Henry Hub main continuous",
    subtitle: "NG (USD/MMBtu)",
    axes: macroSingleAxis("USD/MMBtu"),
    series: [
      { code: "NG", label: "NYMEX NG (USD/MMBtu)", color: MACRO_ENERGY_COLOR, yAxisIndex: 0 },
    ],
  },
  {
    title: "Crude Oil 原油 — NYMEX WTI main continuous",
    subtitle: "CL (USD/bbl)",
    axes: macroSingleAxis("USD/bbl"),
    series: [
      { code: "CL", label: "NYMEX CL (USD/bbl)", color: MACRO_ENERGY_COLOR, yAxisIndex: 0 },
    ],
  },
];

const CRYPTO_PLOTS: MacroPlotSpec[] = [
  {
    title: "Bitcoin 比特币 — Binance daily",
    subtitle: "BTC (USD)",
    axes: macroSingleAxis("USD"),
    series: [
      { code: "BTC", label: "BTC (USD)", color: MACRO_CRYPTO_COLOR, yAxisIndex: 0 },
    ],
  },
  {
    title: "Ethereum 以太坊 — Binance daily",
    subtitle: "ETH (USD)",
    axes: macroSingleAxis("USD"),
    series: [
      { code: "ETH", label: "ETH (USD)", color: MACRO_CRYPTO_COLOR, yAxisIndex: 0 },
    ],
  },
];

/** One asset-class section: ONE parent box, the section's plots stacked —
 *  the main plot carries the ONLY time slider, the footer plots strip it
 *  and follow through the dataZoom broadcast (useZoomBroadcast). */
function MacroSectionBox(
  { plots, data, chartWidth }:
  { plots: MacroPlotSpec[]; data: MacroDailyResponse; chartWidth?: number },
) {
  const themeMode = useChartThemeMode();
  const dates = data.dates;
  // All plots share the date axis and the width → ONE zoom-aware tick
  // granularity (re-densifies year → quarter → month as the window narrows).
  const ticks = useDateTickGranularity(dates, chartWidth);
  const { chartOnReady, broadcastEvents } = useZoomBroadcast(plots.length);

  const options = useMemo(() => {
    // The union date axis bridges the different calendars (SGE follows the
    // China calendar, COMEX the US one, crypto trades 7 UTC days a week):
    // each series is null on the other markets' days and connectNulls
    // bridges its own gaps.
    const closeByDate = (code: string): Map<string, number | null> => {
      const out = new Map<string, number | null>();
      for (const r of data.rows) {
        if (r.code === code) out.set(r.date, r.close);
      }
      return out;
    };
    return plots.map((plot, i) => {
      const series = plot.series.map((s) => {
        const close = closeByDate(s.code);
        return {
          type: "line" as const,
          name: s.label,
          yAxisIndex: s.yAxisIndex,
          data: dates.map((d) => close.get(d) ?? null),
          connectNulls: true,
          smooth: false,
          symbol: "none",
          lineStyle: { color: s.color, width: 1.1 },
          z: 3,
        };
      });
      const base = buildBaseOption(dates, themeMode, ticks.granularity, {
        // No slider under a footer plot → a tighter bottom margin.
        ...(i > 0 ? { grid: commonGrid({ left: 64, right: 64, top: 28, bottom: 34 }) } : {}),
        series,
      }, plot.axes);
      return i > 0 ? stripZoomSlider(base) : base;
    });
  }, [plots, data, dates, themeMode, ticks.granularity]);

  const events = useMemo(
    () => plots.map((_, i) => broadcastEvents(i, ticks.onEvents.datazoom)),
    [broadcastEvents, ticks.onEvents, plots],
  );

  const [main, ...footers] = plots;
  return (
    <BaseChart
      title={main.title}
      subtitle={main.subtitle}
      height={320}
      option={options[0]}
      group={CHART_GROUP}
      onReady={chartOnReady(0)}
      onEvents={events[0]}
      footer={
        <Box sx={{ mt: 0.75 }}>
          {footers.map((plot, k) => (
            <Box key={plot.title} sx={k > 0 ? { mt: 1.5 } : undefined}>
              <Box sx={{ display: "flex", alignItems: "baseline", gap: 1, flexWrap: "wrap", mb: 0.25 }}>
                <Typography variant="caption" sx={{ fontWeight: 700, fontSize: "0.8rem" }}>
                  {plot.title}
                </Typography>
                <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.75rem" }}>
                  {plot.subtitle}
                </Typography>
              </Box>
              <BaseChart
                variant="bare"
                height={260}
                option={options[k + 1]}
                group={CHART_GROUP}
                onReady={chartOnReady(k + 1)}
                onEvents={events[k + 1]}
              />
            </Box>
          ))}
        </Box>
      }
    />
  );
}

function SectionHeader({ title, caption }: { title: string; caption: string }) {
  return (
    <Box sx={{ mt: 1 }}>
      <Typography variant="h6" sx={{ fontWeight: 700 }}>
        {title}
      </Typography>
      <Typography variant="body2" color="text.secondary">
        {caption}
      </Typography>
    </Box>
  );
}

export default function MacroPage() {
  // Fetch all data, then slice to MACRO_AXIS_START below (the plotted
  // history starts 2020-01-01; the slider handles windowing within it).
  // The shared kit hook owns the loading / error / stale-response lifecycle;
  // the fetcher has no deps, so it re-runs only on refresh().
  const { data: fullData, loading, error, refresh } = useChartData(
    () => fetchMacroDaily(),
    [],
  );
  // Page content width → the panels' width-adaptive date ticks (quarter
  // by default, loosened to year-start on a narrower chart).
  const rootRef = useRef<HTMLDivElement>(null);
  const chartWidth = useChartWidth(rootRef);

  const handleRefresh = useCallback(() => {
    // One fetch covers all panels: removing the /api/macro cache entry +
    // refresh() forces a fresh DB read.
    invalidateCacheForUrl("/api/macro");
    refresh();
  }, [refresh]);

  // The page plots from MACRO_AXIS_START — the shared date axis and every
  // panel's ticks start there (ISO dates compare lexicographically).
  const data = useMemo(() => {
    if (!fullData) return fullData; // pre-fetch — the JSX empty-state guards handle the rest
    const dates = fullData.dates.filter((d) => d >= MACRO_AXIS_START);
    const rows = fullData.rows.filter((r) => r.date >= MACRO_AXIS_START);
    return { ...fullData, dates, rows };
  }, [fullData]);

  return (
    <Stack spacing={2} ref={rootRef}>
      <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 1, flexWrap: "wrap" }}>
        <Box>
          <Typography variant="h5" sx={{ fontWeight: 700 }}>
            Global Macro
          </Typography>
          <Typography variant="body2" color="text.secondary">
            Precious metals 贵金属 · Energy 能源 · Crypto 加密货币 — grouped daily bars (SGE onshore spot CNY, offshore main continuous USD, crypto USD), interactive mirror of the builds/macro pipeline
          </Typography>
        </Box>
        <RefreshButton
          onClick={handleRefresh}
          loading={loading}
          label="Refresh"
          tooltip="Refresh all macro panels (bypass cache)"
        />
      </Box>

      {loading && (
        <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
          <CircularProgress size={32} />
        </Box>
      )}
      {error && (
        <Alert severity="error" variant="filled">
          Failed to load macro data: {error}
        </Alert>
      )}
      {!loading && !error && data && (
        data.rows.length === 0 ? (
          <Alert severity="warning">No data available.</Alert>
        ) : (
          <>
            <Typography variant="caption" color="text.secondary">
              {data.rows.length} rows · {data.dates[0]} → {data.dates[data.dates.length - 1]}
            </Typography>

            <SectionHeader
              title="Precious Metals 贵金属"
              caption="SGE onshore spot (CNY) vs COMEX offshore main continuous (USD)"
            />
            <MacroSectionBox plots={METALS_PLOTS} data={data} chartWidth={chartWidth} />

            <SectionHeader
              title="Energy 能源"
              caption="NYMEX main continuous — natural gas · WTI crude oil"
            />
            <MacroSectionBox plots={ENERGY_PLOTS} data={data} chartWidth={chartWidth} />

            <SectionHeader
              title="Crypto 加密货币"
              caption="Binance public-mirror daily bars (USDT pair as the USD proxy)"
            />
            <MacroSectionBox plots={CRYPTO_PLOTS} data={data} chartWidth={chartWidth} />
          </>
        )
      )}
    </Stack>
  );
}
