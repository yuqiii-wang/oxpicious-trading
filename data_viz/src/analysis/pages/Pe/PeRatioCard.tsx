/**
 * PeRatioCard — the PE-ratio-vs-benchmark card: ONE card, TWO plots over
 * ONE shared time window (the time-slider-dev in-card multi-plot parent
 * box). The main plot is the code's daily PE ratio against the SSE
 * Composite benchmark (analysis.pe_ratio — > 1 valued richer than the
 * market, < 1 cheaper, with the dashed "= benchmark" reference line at
 * 1.0); the footer plot is the benchmark's own daily PE level — the
 * ratio's denominator, drawn in the house PE pink so it reads as the PE
 * series itself.
 *
 * The main plot carries the ONLY zoom slider; the footer follows through
 * the shared useZoomBroadcast (connect alone cannot reach a slider-less
 * sibling for zoom). Both plots feed from ONE fetch — the response's rows
 * are one row per benchmark date carrying peRatio + benchmarkPe, so the
 * two plots share the exact same category axis.
 */
import { useEffect, useMemo, useState } from "react";
import { Alert, Box, CircularProgress } from "@mui/material";
import ChartCard from "@/shared/components/ChartCard";
import EChart from "@/shared/charts/EChart";
import { useChartThemeMode } from "@/shared/charts/base-chart";
import { useZoomBroadcast } from "@/shared/charts/useZoomBroadcast";
import { stripZoomSlider } from "@/shared/charts/dataZoom";
import { fetchPeRatio } from "@/lib/api-client";
import type { PeRatioResponse, PeSecType } from "@shared/types";
import {
  buildBenchmarkPeOption,
  buildPeRatioOption,
} from "./chartOption/peRatioChartOption";

interface Props {
  code: string;
  secType: PeSecType;
  /** Bumped by the per-security AnalysisRunButton after a rebuild run —
   *  retriggers the fetch (the cache entry is invalidated first, in
   *  PePanel's completion handler). */
  refreshKey?: number;
}

export function PeRatioCard({ code, secType, refreshKey = 0 }: Props) {
  // Reactive light/dark theme — feeds both option builders.
  const themeMode = useChartThemeMode();

  const [data, setData] = useState<PeRatioResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Fetch on mount and whenever code / sec_type changes or a rebuild run
  // completes (the stale-response cancellation is fetchJson's LRU + the
  // cancelled flag).
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchPeRatio(code, secType)
      .then((d) => {
        if (cancelled) return;
        setData(d);
        setLoading(false);
      })
      .catch((e: Error) => {
        if (cancelled) return;
        setError(e.message);
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [code, secType, refreshKey]);

  const rows = useMemo(() => data?.rows ?? [], [data]);
  const benchmarkLabel = useMemo(() => {
    if (data == null) return "000001";
    return data.benchmarkName
      ? `${data.benchmarkCode} (${data.benchmarkName})`
      : data.benchmarkCode;
  }, [data]);

  const ratioOption = useMemo(
    () =>
      rows.length > 0 ? buildPeRatioOption(rows, benchmarkLabel, themeMode) : null,
    [rows, benchmarkLabel, themeMode],
  );
  const benchOption = useMemo(
    () =>
      rows.length > 0
        ? stripZoomSlider(buildBenchmarkPeOption(rows, benchmarkLabel, themeMode))
        : null,
    [rows, benchmarkLabel, themeMode],
  );

  // The card's shared-window broadcast: plot 0 (main) is the slider
  // owner; plot 1 (footer) re-applies the live window on mount.
  const zoom = useZoomBroadcast(2);
  const mainEvents = useMemo(() => zoom.broadcastEvents(0), [zoom]);
  const footerEvents = useMemo(() => zoom.broadcastEvents(1), [zoom]);

  const hasData = rows.length > 0;

  return (
    <ChartCard
      title="PE Ratio vs SSE Composite"
      subtitle={
        hasData
          ? `PE / ${benchmarkLabel} — above 1.0 richer than the market, below cheaper`
          : undefined
      }
      height={undefined}
    >
      {loading && (
        <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
          <CircularProgress size={28} />
        </Box>
      )}
      {error && (
        <Alert severity="error" variant="filled">
          Failed to load PE ratio: {error}
        </Alert>
      )}
      {!loading && !error && !hasData && (
        <Alert severity="warning">
          No PE ratio data for {code} (analysis.pe_ratio — computed by the
          weekly PE process <code>analysis.pe_and_dividends.pe</code>; a row needs
          the benchmark&apos;s {benchmarkLabel} PE on the date).
        </Alert>
      )}
      {hasData && ratioOption != null && benchOption != null && (
        <>
          <EChart
            option={ratioOption}
            height={300}
            onReady={zoom.chartOnReady(0)}
            onEvents={mainEvents}
          />
          <EChart
            option={benchOption}
            height={150}
            onReady={zoom.chartOnReady(1)}
            onEvents={footerEvents}
          />
        </>
      )}
    </ChartCard>
  );
}

export default PeRatioCard;
