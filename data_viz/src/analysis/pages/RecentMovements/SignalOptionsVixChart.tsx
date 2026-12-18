/**
 * SignalOptionsVixChart — the options_vix FAMILY's chart on the
 * Short-Term Movs page's OPTIONS scope (2026-12-15): the Analysis
 * Options page's Vol Index chart (buildVolIndexOption — the 30-day
 * model-free implied-vol index with the guide's VIX3M 90d twin, vol pts
 * on the left axis, the UNDERLYING's close on the right) imported AS the
 * family's trigger-source plot — the family's events read the vol index's
 * 5-options-session change, its 20-session z and the realized-vol z beside
 * the close's own ATR break — with the family's signal events as the
 * shared buy ▲ / sell ▼ / no-action markers anchored ON THE CLOSE CURVE
 * (the crowdedness / volatility charts' treatment: the actions read on the
 * traded curve, the options curves stay the trigger evidence beside them).
 * The chart is the plain Options-page chart plus the marker layer — one
 * builder extended by an optional prop, no fork.
 *
 * Data — the same three reads the Options page's card makes for one
 * underlying: /api/szse-options/vol-index (analysis.options_vol_index —
 * vol_index_30d), /api/analysis/options/vol-index-stats (the VIX3M twin)
 * and /api/szse-options/etf-ohlcv (the close overlay — the marker host; a
 * failure surfaces as the chart's error: the chart IS the marked close
 * curve). A click anywhere in the grid resolves to its date through the
 * same onDateClick contract the OHLC chart uses.
 */
import { useMemo } from "react";
import {
  BaseChart,
  useChartThemeMode,
  useChartData,
} from "@/shared/charts/base-chart";
import type { SignalEventPoint } from "@/shared/charts/signalMarker";
import { stripCodeSuffix } from "@/ui/OhlcChart/codeTrendSources";
import {
  fetchEtfOhlcv,
  fetchOptionsVolIndex,
} from "@/lib/api-client/options";
import { fetchOptionsVolIndexStats } from "@/lib/api-client/analysis-options";
import type {
  EtfOhlcvResponse,
  VolIndexRow,
  VolIndexStatsRow,
} from "@shared/types";
import type { OptionsTargetType, TradingSignal } from "@/lib/api-client";
import { buildVolIndexOption } from "@/dataviz/features/options/vol-index";

/** Stable empty default for the events memo (a fresh [] per render
 * would dirty it every render — the notMerge rebuild tax). */
const NO_SIGNALS: TradingSignal[] = [];

export interface SignalOptionsVixChartProps {
  /** The option UNDERLYING's code (an index or an ETF — the family
   *  trades the underlying, never the option); suffixed or bare — the
   *  options APIs take the bare code. */
  code: string;
  /** Display name; falls back to the code. */
  name?: string;
  /** The underlying's kind — picks the close source (v_index_daily /
   *  v_etf_margin). */
  targetType: OptionsTargetType;
  /** The marker POPULATION — the parent's family-filtered subset of
   * the trading-signal history (the options_vix pick's events). */
  population?: TradingSignal[];
  /** The SELECTED signal date — its marker(s) render enlarged with a
   * glow (the expanded date's emphasis). Null = none. */
  selectedSignalDate?: string | null;
  /** Grid-click → that date (the shared date-click contract — the
   * parent keeps only dates that carry signal records). */
  onDateClick?: (date: string) => void;
  /** Content height in px. Default 380 — the signals chart height. */
  height?: number;
}

interface VixSource {
  vol: VolIndexRow[];
  stats: VolIndexStatsRow[];
  close: EtfOhlcvResponse;
}

export default function SignalOptionsVixChart({
  code,
  name,
  targetType,
  population,
  selectedSignalDate = null,
  onDateClick,
  height = 380,
}: SignalOptionsVixChartProps) {
  const themeMode = useChartThemeMode();
  const bare = stripCodeSuffix(code);
  const { data, loading, error } = useChartData<VixSource>(
    async () => {
      const [vol, stats, close] = await Promise.all([
        fetchOptionsVolIndex(bare),
        fetchOptionsVolIndexStats(bare),
        fetchEtfOhlcv(bare, null, null, targetType),
      ]);
      return { vol: vol.rows, stats: stats.rows, close };
    },
    [bare, targetType],
  );

  // the family's events as the shared marker layer's points
  const events = useMemo<SignalEventPoint[]>(
    () =>
      (population ?? NO_SIGNALS).map((h) => ({
        date: h.date,
        action: h.action,
        is_rejection: h.is_rejection ?? false,
        // NEGATIVE = the REJECT tier (the cross marker)
        confidence: h.confidence_pct,
      })),
    [population],
  );

  // the builder's own date axis (the sorted union of the vol rows'
  // dates) — the click resolver maps the clicked index through it
  const dates = useMemo(
    () => (data ? Array.from(new Set(data.vol.map((r) => r.date))).sort() : []),
    [data],
  );

  const option = useMemo(
    () => {
      if (!data || data.vol.length === 0) return null;
      // close <= 0 is the loaders' "no spot" convention (the Options
      // page's spot overlay treats it the same)
      const spotByDate = new Map<string, number | null>(
        data.close.rows.map((r) => [
          r.date,
          r.close != null && r.close > 0 ? r.close : null,
        ]),
      );
      const vix3mByUnderlying = new Map<string, Map<string, number | null>>();
      for (const r of data.stats) {
        let series = vix3mByUnderlying.get(r.underlying_code);
        if (!series) {
          series = new Map();
          vix3mByUnderlying.set(r.underlying_code, series);
        }
        series.set(r.date, r.vol_index_90d);
      }
      return buildVolIndexOption(
        data.vol,
        themeMode,
        spotByDate,
        vix3mByUnderlying,
        {
          signalEvents: events,
          selectedDate: selectedSignalDate,
          title: "Options VIX — vol index 30d / 90d (vol pts, left) · close (right)",
        },
      );
    },
    [data, themeMode, events, selectedSignalDate],
  );

  const label = name || code;

  return (
    <BaseChart
      title={`${label} — Options VIX`}
      subtitle={
        data && data.vol.length > 0
          ? `${dates.length} sessions · VIX 30d + VIX3M 90d · the family's trigger source`
          : undefined
      }
      loading={loading}
      error={error ? `Failed to load options VIX chart: ${error}` : null}
      option={option}
      emptyText={`No vol-index rows for ${label} — the 30-day model-free replication needs settle-priced OTM strips on expiries bracketing 30 days.`}
      height={height}
      onCanvasClick={
        onDateClick && data
          ? (idx) => {
              const date = dates[idx];
              if (date) onDateClick(date);
            }
          : undefined
      }
    />
  );
}
