/**
 * Global region of the Macro page (/dataviz/macro) — daily bars by asset
 * class (precious metals / energy / crypto) over the macro classification's
 * L1 `GLOBAL` 全球宏观, mirroring the builds.macro pipeline
 * (downloads.macro.gold_silver → stats.macro_*). The page mounts the
 * region with the panels its classification-nav selection resolves to
 * (`panelIds`, ./panels.ts): an L1 pick mounts all three sections, an L2
 * (asset class) its section, an L3 (series) pick the section plotting it.
 * The plotted history starts 2020-01-01 (MACRO_AXIS_START) — the date
 * axis / ticks never reach further back.
 *
 * Layout — each asset-class section (ONE Macro-page panel, ./plots.ts
 * GLOBAL_SECTIONS) renders as ONE parent box with the section's plots
 * stacked inside (the in-card multi-plot pattern, the time-slider-dev skill
 * / shared useZoomBroadcast hook):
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
 * in-box broadcast is the zoom carrier there (the Macro page's other
 * regions ride their own groups — different calendars). The metal plots
 * ride twin y-axes; the energy / crypto plots a single USD axis — quote
 * units are never placed on one scale, and units come from the data
 * (macro_identity.unit) without client-side conversion.
 *
 * Refresh rides the page: the nav's Refresh wipes the /api/macro cache
 * (useSecNav onInvalidateCache) and bumps `refreshKey`, the fetch's dep.
 */
import { useMemo } from "react";
import { Alert, Box, CircularProgress, Stack, Typography } from "@mui/material";
import { fetchMacroDaily } from "@/lib/api-client";
import { BaseChart, useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import { stripZoomSlider } from "@/shared/charts/dataZoom";
import { useZoomBroadcast } from "@/shared/charts/useZoomBroadcast";
import { useDateTickGranularity } from "@/shared/charts/useDateTickGranularity";
import type { MacroDailyResponse } from "@shared/types";
import { commonGrid } from "@/theme/chart-palette";
import { buildBaseOption } from "./base-option";
import { GLOBAL_SECTIONS, type MacroPlotSpec } from "./plots";
import type { MacroRegionProps } from "./types";

const CHART_GROUP = "macro";

/** The region's date axis (and every panel's ticks) starts here — pre-2020
 *  history stays in stats.macro_* but is not plotted here. */
const MACRO_AXIS_START = "2020-01-01";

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

// ----------------------------------------------------------------------------
// Region — the Macro page mounts it with the sections its nav selection
// resolves to (./panels.ts)
// ----------------------------------------------------------------------------
export default function GlobalMacroRegion({ panelIds, chartWidth, refreshKey }: MacroRegionProps) {
  // Fetch all data, then slice to MACRO_AXIS_START below (the plotted
  // history starts 2020-01-01; the slider handles windowing within it).
  // The shared kit hook owns the loading / error / stale-response lifecycle;
  // refreshKey = the Macro page's Refresh counter — the fetcher re-runs only
  // on it.
  const { data: fullData, loading, error } = useChartData(
    () => fetchMacroDaily(),
    [refreshKey],
  );

  // The region plots from MACRO_AXIS_START — the shared date axis and every
  // panel's ticks start there (ISO dates compare lexicographically).
  const data = useMemo(() => {
    if (!fullData) return fullData; // pre-fetch — the JSX empty-state guards handle the rest
    const dates = fullData.dates.filter((d) => d >= MACRO_AXIS_START);
    const rows = fullData.rows.filter((r) => r.date >= MACRO_AXIS_START);
    return { ...fullData, dates, rows };
  }, [fullData]);

  // The page's resolved panels, in the sections' display order.
  const sections = useMemo(
    () => GLOBAL_SECTIONS.filter((section) => panelIds.includes(section.id)),
    [panelIds],
  );

  return (
    <Stack spacing={2}>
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
            {sections.map((section) => (
              <Box key={section.id}>
                <SectionHeader title={section.title} caption={section.caption} />
                <MacroSectionBox plots={section.plots} data={data} chartWidth={chartWidth} />
              </Box>
            ))}
          </>
        )
      )}
    </Stack>
  );
}
