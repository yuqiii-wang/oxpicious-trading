/**
 * SZSE Options page — interactive mirror of plot_szse_options.py.
 *
 * Per-plot loading (one plot, one SQL — see api/services/market/options.service.ts
 * "Per-plot queries"): the page loads the light /dates index (date picker +
 * caption), the selected date's /snapshot-rows (wall / smile), the
 * history-wide /snapshot-axes (wall axes) and ONE batched /snapshot-rows
 * fetch for the StatTable's 4 derived dates; the trend, skew, vol-index
 * and chronology panels fetch their own aggregates. No full-history
 * /combined blob (the biggest CFFEX underlying ships ~200MB of JSON
 * through it).
 *
 *   • SnapshotControls — underlying ETF selector + snapshot date picker
 *   • StatTable — 4 auto-derived snapshot columns (Q4 Start / Last Quarter / Last Month / Latest)
 *   • VolSmilePanel — IV smile snapshot for the selected date
 *   • SpotSkewTrendPanel — smile chronology: spot vs ATM IV level vs
 *     25Δ/10Δ risk-reversal skew over time (see docs/options_vol_smile_study.md)
 *   • VolIndexPanel — 30d model-free vol index for the selected underlying
 *     (VIX-style) + the underlying spot close on a right-hand axis
 *   • SharedSkewPanel (oi_moneyness) — OI-wtd moneyness skew over time
 *   • MarketInterestWallPanel — OI wall by expiry for the selected snapshot date
 *   • OptionsTrendPanel — OI bands + P/C Ratio + Total OI (merged card)
 *   • AnnualSentimentPanel — ETF OHLC price & volume (separate card)
 */
import { useEffect, useState } from "react";
import {
  Alert,
  Box,
  CircularProgress,
  Stack,
  Typography,
} from "@mui/material";
import { autoDeriveSnapshots } from "@/components/SnapshotControls";
import StatTable from "@/components/StatTable";
import { DateSelector } from "@/shared/components/date-selector";
import {
  SecNavShell,
  useSecNav,
  createOptionsThemesSource,
  type SecNavThemesSource,
} from "@/shared/components/sec-nav";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import VolSmilePanel from "@/dataviz/features/options/VolSmilePanel";
import SpotSkewTrendPanel from "@/dataviz/features/options/spot-skew/SpotSkewTrendPanel";
import VolIndexPanel from "@/dataviz/features/options/vol-index/VolIndexPanel";
import SharedSkewPanel from "@/dataviz/features/options/skew-shared/SharedSkewPanel";
import MarketInterestWallPanel from "@/dataviz/features/options/MarketInterestWallPanel";
import { OptionsTrendPanel } from "@/dataviz/features/options/options-trend";
import { buildOhlcOption } from "@/dataviz/features/options/annual-sentiment";
import OhlcModeToggle from "@/shared/components/OhlcModeToggle";
import {
  fetchEtfOhlcv,
  fetchOptionsSnapshotRows,
  fetchOptionsWalls,
  invalidateCacheForPrefix,
  venueToTargetType,
  type OptionsVenue,
} from "@/lib/api-client";
import { useStore } from "@/store/filters";
import type {
  EtfOhlcvResponse,
  OptionsWallsResponse,
} from "@shared/types";
import { UNDERLYING_LABELS } from "@/theme/chart-palette";
import { computeSnapshotStats } from "@/lib/options-stats";
import type { OhlcMode } from "@/lib/ohlc";
import {
  useOptionsDates,
  useOptionsSnapshotAxes,
  useOptionsSnapshotRows,
} from "@/dataviz/features/options/data-hooks";

const OPTIONS_THEMES_SOURCES: { options: SecNavThemesSource } = {
  options: createOptionsThemesSource(),
};

export default function OptionsPage() {
  const storeVenue = useStore((s) => s.optionsVenue);
  const setOptionsVenue = useStore((s) => s.setOptionsVenue);
  const setUnderlyingCode = useStore((s) => s.setUnderlyingCode);
  const themeMode = useChartThemeMode();
  const snapshotDates = useStore((s) => s.snapshotDates);
  const setSnapshotDates = useStore((s) => s.setSnapshotDates);

  const nav = useSecNav({
    themesSources: OPTIONS_THEMES_SOURCES,
    defaultSecType: "options",
    defaultExchange: storeVenue,
    dataLabel: "options",
    onInvalidateCache: () => invalidateCacheForPrefix("/api/szse-options/"),
  });

  const optionsVenue = (nav.exchange ?? storeVenue) as OptionsVenue;
  const underlyingCode = nav.searchCode ?? "";
  const optionsTargetType = venueToTargetType(optionsVenue);
  const refreshKey = nav.refreshKey;

  // Keep shared store in sync for child panels (VolIndexPanel / SpotSkewTrendPanel)
  // and cross-page navigation.
  useEffect(() => {
    setOptionsVenue(optionsVenue);
  }, [optionsVenue, setOptionsVenue]);
  useEffect(() => {
    if (underlyingCode) setUnderlyingCode(underlyingCode);
  }, [underlyingCode, setUnderlyingCode]);

  const [wallsData, setWallsData] = useState<OptionsWallsResponse | null>(null);
  const [ohlcv, setOhlcv] = useState<EtfOhlcvResponse | null>(null);
  const [selectedDate, setSelectedDate] = useState<string>("");
  const [ohlcMode, setOhlcMode] = useState<OhlcMode>("percentage");

  // Per-plot #1: the trading-date index (date picker + caption). Default
  // the selected date to the latest session once it arrives.
  const datesInfo = useOptionsDates(underlyingCode, optionsTargetType, optionsVenue, refreshKey);
  useEffect(() => {
    setSelectedDate((cur) =>
      cur && datesInfo.dates.includes(cur)
        ? cur
        : datesInfo.dates.length > 0
          ? datesInfo.dates[datesInfo.dates.length - 1]
          : "",
    );
  }, [datesInfo.dates]);

  // Per-plot #2: the selected date's snapshot rows (wall / smile panels).
  const { rows: snapshotRows, loading: snapshotLoading } = useOptionsSnapshotRows(
    underlyingCode,
    selectedDate ? [selectedDate] : [],
    optionsTargetType,
    optionsVenue,
    refreshKey,
  );

  // Per-plot #3: history-wide wall-panel axes — fetched once per
  // underlying/venue (it never varies with the selected date).
  const { axes, loading: axesLoading } = useOptionsSnapshotAxes(underlyingCode, optionsTargetType, optionsVenue, refreshKey);

  // Underlying OHLCV + zone walls — light fetches, optional context for
  // their panels (walls missing ≠ page failure).
  const [ohlcvLoading, setOhlcvLoading] = useState(false);
  useEffect(() => {
    if (!underlyingCode) {
      setOhlcv(null);
      setWallsData(null);
      setOhlcvLoading(false);
      return;
    }
    let cancelled = false;
    setOhlcv(null);
    setWallsData(null);
    setOhlcvLoading(true);
    fetchEtfOhlcv(underlyingCode, null, null, optionsTargetType)
      .then((ohlc) => {
        if (!cancelled) setOhlcv(ohlc);
      })
      .catch(() => {
        if (!cancelled) setOhlcv(null);
      })
      .finally(() => {
        if (!cancelled) setOhlcvLoading(false);
      });
    fetchOptionsWalls(underlyingCode)
      .then((walls) => {
        if (!cancelled) setWallsData(walls);
      })
      .catch(() => {
        if (!cancelled) setWallsData(null);
      });
    return () => {
      cancelled = true;
    };
  }, [underlyingCode, optionsTargetType, refreshKey]);

  // Auto-derive snapshot dates once the date index arrives (only if all 4 are blank)
  useEffect(() => {
    if (datesInfo.dates.length === 0) return;
    const allBlank = snapshotDates.every((sd) => !sd.date);
    if (allBlank) {
      setSnapshotDates(autoDeriveSnapshots(datesInfo.dates));
    }
  }, [datesInfo.dates, snapshotDates, setSnapshotDates]);

  // Per-plot #4: StatTable's auto-derived snapshot columns — ONE batched
  // snapshot-rows fetch (all 4 dates in a single index-narrow query).
  const [snapshotStats, setSnapshotStats] = useState<
    { label: string; date: string; stats: ReturnType<typeof computeSnapshotStats> }[]
  >([]);
  useEffect(() => {
    if (datesInfo.dates.length === 0 || !underlyingCode) {
      setSnapshotStats([]);
      return;
    }
    let cancelled = false;
    const snaps = autoDeriveSnapshots(datesInfo.dates);
    const statDates = snaps.map((sd) => sd.date).filter(Boolean);
    fetchOptionsSnapshotRows(underlyingCode, statDates, optionsTargetType, optionsVenue, {
      fresh: refreshKey > 0,
    })
      .then((resp) => {
        if (cancelled) return;
        setSnapshotStats(
          snaps.map((sd) => ({
            label: sd.label,
            date: sd.date,
            stats: sd.date
              ? computeSnapshotStats(resp.rows.filter((r) => r.date === sd.date))
              : null,
          })),
        );
      })
      .catch(() => {
        if (!cancelled) setSnapshotStats([]);
      });
    return () => {
      cancelled = true;
    };
  }, [underlyingCode, datesInfo.dates, optionsTargetType, optionsVenue, refreshKey]);

  const underlyingName =
    UNDERLYING_LABELS[underlyingCode] ??
    nav.findItemName(underlyingCode) ??
    underlyingCode;

  const loading = datesInfo.loading;

  const subtitle = (
    <>
      {underlyingName} ({underlyingCode || "—"}) —{" "}
      {optionsVenue === "CFFEX"
        ? "CFFEX index options"
        : optionsVenue === "SSE"
          ? "SSE ETF options"
          : "SZSE ETF options"}{" "}
      analytics dashboard
    </>
  );

  const snapshotDateBar = (
    <Box
      sx={{
        display: "flex",
        alignItems: "center",
        gap: 1.5,
        flexWrap: "wrap",
        p: 1.5,
        bgcolor: "background.paper",
        border: "1px solid",
        borderColor: "divider",
        borderRadius: 1.5,
      }}
    >
      <Typography variant="subtitle2" sx={{ fontWeight: 600, minWidth: 110 }}>
        Snapshot Date
      </Typography>
      <DateSelector
        dates={datesInfo.dates}
        value={selectedDate || null}
        label="Select date"
        minWidth={180}
        onChange={(v) => setSelectedDate(v ?? "")}
      />
      <Typography variant="caption" color="text.secondary">
        Controls Volatility Smile + Market Interest Wall only — trend plots use full history
      </Typography>
    </Box>
  );

  return (
    <SecNavShell
      nav={nav}
      title="Options"
      subtitle={subtitle}
      secTypes={["options"]}
      refreshTooltip="Refresh options + OHLCV + underlyings (bypass cache)"
      hideContentWhileLoading={false}
    >
      <Stack spacing={2}>
        {snapshotDateBar}
        {loading && (
          <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
            <CircularProgress size={32} />
          </Box>
        )}
        {datesInfo.error && (
          <Alert severity="error" variant="filled">
            Failed to load options dates: {datesInfo.error}
          </Alert>
        )}
        {!loading && underlyingCode && (
          <>
            {datesInfo.dates.length === 0 ? (
              <Alert severity="warning">No options data available.</Alert>
            ) : (
              <>
                <Typography variant="caption" color="text.secondary">
                  {datesInfo.rowCount} option contracts · {datesInfo.dates.length} trading days ·{" "}
                  {snapshotDates.filter((sd) => sd.date).length}/{snapshotDates.length} snapshots in table ·{" "}
                  {datesInfo.dates[0] ?? "—"} → {datesInfo.dates[datesInfo.dates.length - 1] ?? "—"}
                </Typography>

                <StatTable statsList={snapshotStats} />

                {snapshotLoading && (
                  <Box sx={{ display: "flex", justifyContent: "center", py: 2 }}>
                    <CircularProgress size={24} />
                  </Box>
                )}
                {axesLoading && (
                  <Box sx={{ display: "flex", justifyContent: "center", py: 2 }}>
                    <CircularProgress size={24} />
                  </Box>
                )}

                <VolSmilePanel
                  rows={snapshotRows}
                  selectedDate={selectedDate}
                />
                <SpotSkewTrendPanel
                  selectedDate={selectedDate}
                  onDateChange={setSelectedDate}
                  underlyingCode={underlyingCode}
                />
                <VolIndexPanel />
                <SharedSkewPanel
                  mode="oi_moneyness"
                  underlying={underlyingCode}
                  targetType={optionsTargetType}
                  exchange={optionsVenue}
                  selectedDate={selectedDate}
                  onDateChange={setSelectedDate}
                  reloadKey={refreshKey}
                />
                <MarketInterestWallPanel
                  rows={snapshotRows}
                  selectedDate={selectedDate}
                  unifiedStrikes={axes?.strikes ?? []}
                  expiryMonths={axes?.expiry_months ?? []}
                  underlyingCode={underlyingCode}
                />
                <OptionsTrendPanel
                  underlying={underlyingCode}
                  targetType={optionsTargetType}
                  exchange={optionsVenue}
                  walls={wallsData?.rows ?? []}
                  reloadKey={refreshKey}
                />

                <BaseChart
                  title="ETF Price & Volume"
                  subtitle="OHLC + volume (price-up green / price-down red)"
                  height={340}
                  headerAction={<OhlcModeToggle value={ohlcMode} onChange={setOhlcMode} />}
                  loading={ohlcvLoading}
                  option={
                    ohlcv && ohlcv.rows.length > 0
                      ? buildOhlcOption(ohlcv, themeMode, ohlcMode)
                      : null
                  }
                  emptyText="No ETF OHLCV data available for this underlying."
                />
              </>
            )}
          </>
        )}
      </Stack>
    </SecNavShell>
  );
}
