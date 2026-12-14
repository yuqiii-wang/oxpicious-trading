/**
 * VolIndexPanel — "Vol Index · 30d Model-Free (VIX-style)".
 *
 * The analysis pages' own chart: the daily 30-day constant-maturity
 * model-free implied-volatility index (100·√variance of the OTM-strip
 * replication off settlement prices — the smile LEVEL, per
 * docs/options_vol_smile_study.md §9) for the SELECTED underlying,
 * with the spot close overlaid on a second right-hand axis, driven
 * by the store's Underlying selector.
 *
 * Inside the SAME card (BaseChart `footer` slot), a hover-synced chart
 * plots the rolling correlation of the vol index against that spot
 * (analysis.options_vol_index_vs_spot_price_corr — Pearson ρ of daily
 * log-changes over 20/60/252-session windows; the stored table
 * samples a 5-session stride grid + the daily tail, and the API
 * LINEARLY INTERPOLATES it onto every vol-index session — the same
 * convention the stored corr series carries; nothing is written
 * back to the DB): the CBOE VIX-vs-spot "fear gauge" relation,
 * conventionally measured on RETURNS vs CHANGES (never the trending
 * levels). Both charts share the "vol-index" echarts.connect group —
 * identical date axes, so hover tooltips and dataZoom stay
 * index-aligned between them.
 *
 * The VIX statistical guide (2026-12-09 — analysis.options_vol_index_stats)
 * rides the same card WHEN `showGuide` is set: the constant-90d VIX3M twin
 * joins the main chart as a dashed line (the 30/90 term structure is the
 * gap between the two), and a third hover-synced plot shows the guide's
 * normalized statistics — the term-structure ratio, the 20d / 60d
 * z-scores, the trailing-year percentile rank and the volatility risk
 * premium (VIX - realized vol). The guide tables are analysis-built, so
 * only the ANALYSIS app's Options page passes the prop (the
 * dataviz-vs-analysis skill): the dataviz page renders the plain
 * vol-index + correlation card.
 */
import { useEffect, useMemo, useState } from "react";
import { Box, Typography } from "@mui/material";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import type { AiAskSpec } from "@/shared/ai-ask";
import { INSIGHT_PAGES } from "@/shared/ai-ask";
import { useDocs, compactDefined } from "@/shared/docs";
import { useStore } from "@/store/filters";
import {
  fetchEtfOhlcv,
  fetchOptionsVolIndex,
  fetchOptionsVolIndexCorr,
  venueToTargetType,
} from "@/lib/api-client/options";
import { fetchOptionsVolIndexStats } from "@/lib/api-client/analysis-options";
import type {
  EtfOhlcvResponse,
  VolIndexCorrRow,
  VolIndexRow,
  VolIndexStatsRow,
} from "@shared/types";
import {
  buildVolIndexCorrOption,
  buildVolIndexOption,
  volIndexUnderlyingLabel,
} from "./volIndexOption";
import { buildVolIndexStatsOption } from "./volIndexStatsOption";

/** echarts.connect group shared by the two charts (registered once in
 *  main.tsx) — hover tooltips + dataZoom sync by index. */
const CONNECT_GROUP = "vol-index";

export interface VolIndexPanelProps {
  /** Underlying override — defaults to the shared store's underlyingCode. */
  underlying?: string;
  /** The VIX statistical-guide additions (VIX3M line + the normalized
   *  statistics plot). Default false — the guide tables are analysis-built
   *  and surface on the Analysis app's Options page only. */
  showGuide?: boolean;
}

export default function VolIndexPanel({
  underlying,
  showGuide = false,
}: VolIndexPanelProps) {
  const themeMode = useChartThemeMode();
  const storeUnderlying = useStore((s) => s.underlyingCode);
  const underlyingCode = underlying ?? storeUnderlying;
  const optionsVenue = useStore((s) => s.optionsVenue);
  const [rows, setRows] = useState<VolIndexRow[] | null>(null);
  const [corrRows, setCorrRows] = useState<VolIndexCorrRow[] | null>(null);
  const [statsRows, setStatsRows] = useState<VolIndexStatsRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [corrError, setCorrError] = useState<string | null>(null);
  const [statsError, setStatsError] = useState<string | null>(null);
  const [ohlcv, setOhlcv] = useState<EtfOhlcvResponse | null>(null);

  useEffect(() => {
    // resets BEFORE the guard — an empty-scope pass (mid underlying
    // switch) drops the stale curves
    setRows(null);
    setCorrRows(null);
    setStatsRows(null);
    setError(null);
    setCorrError(null);
    setStatsError(null);
    if (!underlyingCode) return;
    let cancelled = false;
    fetchOptionsVolIndex(underlyingCode)
      .then((resp) => {
        if (!cancelled) setRows(resp.rows);
      })
      .catch((e: Error) => {
        if (!cancelled) setError(e.message);
      });
    fetchOptionsVolIndexCorr(underlyingCode)
      .then((resp) => {
        if (!cancelled) setCorrRows(resp.rows);
      })
      .catch((e: Error) => {
        if (!cancelled) setCorrError(e.message);
      });
    if (showGuide) {
      fetchOptionsVolIndexStats(underlyingCode)
        .then((resp) => {
          if (!cancelled) setStatsRows(resp.rows);
        })
        .catch((e: Error) => {
          if (!cancelled) setStatsError(e.message);
        });
    }
    return () => {
      cancelled = true;
    };
  }, [underlyingCode, showGuide]);

  // Spot-close overlay source (v_etf_margin / v_index_daily — closes in
  // display units). Optional context: a failure just drops the overlay.
  useEffect(() => {
    if (!underlyingCode) {
      setOhlcv(null);
      return;
    }
    let cancelled = false;
    setOhlcv(null);
    fetchEtfOhlcv(underlyingCode, null, null, venueToTargetType(optionsVenue))
      .then((resp) => {
        if (!cancelled) setOhlcv(resp);
      })
      .catch(() => {
        if (!cancelled) setOhlcv(null);
      });
    return () => {
      cancelled = true;
    };
  }, [underlyingCode, optionsVenue]);

  const hasSpot = ohlcv != null && ohlcv.rows.length > 0;
  const spotByDate = useMemo(() => {
    if (!hasSpot) return undefined;
    // close <= 0 is the loaders' "no spot" convention (unclosed session,
    // v_etf_margin fallback 0) — same treatment as bandData/skewSeries.
    return new Map<string, number | null>(
      ohlcv!.rows.map((r) => [r.date, r.close != null && r.close > 0 ? r.close : null]),
    );
  }, [hasSpot, ohlcv]);

  // VIX3M twin per underlying for the main chart's dashed line (guide only).
  const vix3mByUnderlying = useMemo(() => {
    const m = new Map<string, Map<string, number | null>>();
    if (!showGuide) return m;
    for (const r of statsRows ?? []) {
      let series = m.get(r.underlying_code);
      if (!series) {
        series = new Map();
        m.set(r.underlying_code, series);
      }
      series.set(r.date, r.vol_index_90d);
    }
    return m;
  }, [statsRows, showGuide]);

  const option = useMemo(
    () =>
      rows && rows.length > 0
        ? buildVolIndexOption(rows, themeMode, spotByDate, vix3mByUnderlying)
        : null,
    [rows, themeMode, spotByDate, vix3mByUnderlying],
  );

  // Guide statistics plot — rides the main chart's date axis.
  const volDates = useMemo(
    () => (rows ? Array.from(new Set(rows.map((r) => r.date))).sort() : []),
    [rows],
  );
  const statsByDate = useMemo(
    () => new Map<string, VolIndexStatsRow>((statsRows ?? []).map((r) => [r.date, r])),
    [statsRows],
  );
  const statsOption = useMemo(
    () =>
      volDates.length > 0 && statsRows && statsRows.length > 0
        ? buildVolIndexStatsOption(volDates, statsByDate, themeMode)
        : null,
    [volDates, statsRows, statsByDate, themeMode],
  );

  // Corr chart — only meaningful once the vol rows give the shared date
  // axis; absent corr rows just leave the three curves unsampled (null).
  const corrOption = useMemo(
    () =>
      rows && rows.length > 0 && corrRows && corrRows.length > 0
        ? buildVolIndexCorrOption(corrRows, rows, themeMode)
        : null,
    [rows, corrRows, themeMode],
  );

  // AI Ask — concise formula + pointer; the card shows only the identity.
  const docs = useDocs();
  const aiAskSpec = useMemo<AiAskSpec>(
    () => ({
      insight: INSIGHT_PAGES.volIndex,
      intro: docs.text("ui.options.vol-index"),
      instruments: underlyingCode ? [{ code: underlyingCode }] : [],
      series: compactDefined([
        docs.seriesEntry("ui.options.vol-index", "vix", {
          label: volIndexUnderlyingLabel(underlyingCode),
        }),
        ...(hasSpot
          ? [
              docs.seriesEntry("ui.options.vol-index", "spot", {
                spotName: underlyingCode
                  ? volIndexUnderlyingLabel(underlyingCode)
                  : "Spot",
              }),
            ]
          : []),
        ...(corrRows != null && corrRows.length > 0
          ? [docs.seriesEntry("ui.options.vol-index", "corr")]
          : []),
      ]),
      notes: docs.notes("ui.options.vol-index"),
    }),
    [docs, underlyingCode, hasSpot, corrRows],
  );

  return (
    <BaseChart
      title="Vol Index · 30d Model-Free (VIX-style)"
      subtitle={
        hasSpot
          ? "30-day model-free vol index (VIX-style) · the smile LEVEL · vol pts · spot close on the right axis"
          : "30-day model-free vol index (VIX-style) · the smile LEVEL · vol pts"
      }
      aiAsk={aiAskSpec}
      height={340}
      group={CONNECT_GROUP}
      option={option}
      // rows still null and no error → the fetch is in flight (or no
      // underlying selected) — keep the prior centered-spinner behavior.
      loading={rows == null && error == null}
      error={error ? `Failed to load vol index: ${error}` : null}
      emptyText="No vol-index rows for this underlying — the 30-day model-free replication needs settle-priced OTM strips on expiries bracketing 30 days."
      footer={
        // Two hover-synced companions — bare bodies inside the same card,
        // below the vol chart (each with its own loading/error/empty
        // state); the caption carries the identity (bare renders no chrome).
        <>
        <Box sx={{ borderTop: 1, borderColor: "divider", mt: 1.5, pt: 1 }}>
          <Typography
            variant="caption"
            sx={{ color: "var(--chart-subtitle)", fontSize: "0.75rem" }}
          >
            Vol Index vs Spot · Rolling Correlation — Pearson ρ of daily
            spot log-return vs vol-index log-change · 20d / 60d /
            252d windows · stride samples interpolated to daily ·
            hover-synced with the chart above
          </Typography>
          <BaseChart
            variant="bare"
            height={280}
            group={CONNECT_GROUP}
            option={corrOption}
            loading={
              corrRows == null &&
              corrError == null &&
              rows != null &&
              rows.length > 0
            }
            error={corrError ? `Failed to load vol-vs-spot corr: ${corrError}` : null}
            emptyText="No vol-vs-spot correlation rows for this underlying yet — the table fills once the vol index has joint-valid sessions with the spot close (corr_20d first, corr_252d last)."
          />
        </Box>
        {/* The guide's normalized statistics — hover-synced through the
            connect group, below the two vol plots. Analysis-app only
            (showGuide; the guide tables are analysis-built). */}
        {showGuide && (
        <Box sx={{ borderTop: 1, borderColor: "divider", mt: 1.5, pt: 1 }}>
          <Typography
            variant="caption"
            sx={{ color: "var(--chart-subtitle)", fontSize: "0.75rem" }}
          >
            VIX Statistics (the guide) · Term 30/90: &lt; 0.95 contango /
            &gt; 1.00 backwardation · Z-score: (VIX − mean) / σ over 20d /
            60d · Pct rank: share of the prior 252 sessions below today ·
            VRP: VIX − 20d realized vol · hover-synced with the charts above
          </Typography>
          <BaseChart
            variant="bare"
            height={310}
            group={CONNECT_GROUP}
            option={statsOption}
            loading={statsRows == null && statsError == null && rows != null && rows.length > 0}
            error={statsError ? `Failed to load vol-index statistics: ${statsError}` : null}
            emptyText="No vol-index statistics for this underlying yet — z-scores need 20 sessions, the percentile rank a full year (252 sessions)."
          />
        </Box>
        )}
        </>
      }
    />
  );
}
