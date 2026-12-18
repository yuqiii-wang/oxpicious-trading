/**
 * SignalOptionsWallChart — the options_wall FAMILY's chart on the
 * Short-Term Movs page's OPTIONS scope (2026-12-15): the Analysis Options
 * page's "Option walls & gamma pin vs spot" main plot
 * (buildWallGexMainOption — the near-term ≤ 45-DTE max-OI CALL / PUT wall
 * strikes and the gamma pin against the UNDERLYING's spot close, the
 * family's trigger source: a breach is the close crossing a wall)
 * imported AS the family's chart, with the family's signal events as the
 * shared buy ▲ / sell ▼ / no-action markers anchored ON THE CLOSE CURVE
 * (the crowdedness / volatility charts' treatment: the actions read on the
 * traded curve, the wall lines stay the trigger evidence beside them — the
 * family is OBSERVATIONAL, so its breaches draw the grey no-action diamond
 * at the wall they crossed). The chart is the plain Options-page plot plus
 * the marker layer — one builder extended by an optional prop, no fork.
 * Prices arrive in the RAW strike scale (CFFEX index points; ETF venues the
 * x1000 厘 scale — divided by PRICE_SCALE for display).
 *
 * Data — /api/analysis/options/wall-gex-stats (analysis.options_wall_gex_
 * stats: the same rows the family's breach features read). A click anywhere
 * in the grid resolves to its date through the same onDateClick contract
 * the OHLC chart uses.
 */
import { useMemo } from "react";
import {
  BaseChart,
  useChartThemeMode,
  useChartData,
} from "@/shared/charts/base-chart";
import type { SignalEventPoint } from "@/shared/charts/signalMarker";
import { stripCodeSuffix } from "@/ui/OhlcChart/codeTrendSources";
import { fetchOptionsWallGexStats } from "@/lib/api-client/analysis-options";
import type { OptionsTargetType, TradingSignal } from "@/lib/api-client";
import type { WallGexStatsRow } from "@shared/types";
import { PRICE_SCALE } from "@/theme/chart-palette";
import { buildWallGexMainOption } from "@/analysis/pages/OptionsAnalysis/wall-gex";

/** Identity-stable empty defaults (a fresh [] per render would dirty the
 * memos every render — the notMerge rebuild tax). */
const NO_SIGNALS: TradingSignal[] = [];
const NO_ROWS: WallGexStatsRow[] = [];

export interface SignalOptionsWallChartProps {
  /** The option UNDERLYING's code (an index or an ETF — the family
   *  flags the underlying's close, never the option); suffixed or bare —
   *  the options API takes the bare code. */
  code: string;
  /** Display name; falls back to the code. */
  name?: string;
  /** The underlying's kind — "ETF" strikes / spot arrive on the x1000
   *  厘 scale and are divided for display. */
  targetType: OptionsTargetType;
  /** The marker POPULATION — the parent's family-filtered subset of
   * the trading-signal history (the options_wall pick's events). */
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

export default function SignalOptionsWallChart({
  code,
  name,
  targetType,
  population,
  selectedSignalDate = null,
  onDateClick,
  height = 380,
}: SignalOptionsWallChartProps) {
  const themeMode = useChartThemeMode();
  const bare = stripCodeSuffix(code);
  const priceScale = targetType === "ETF" ? PRICE_SCALE : 1;
  const { data, loading, error } = useChartData(
    () => fetchOptionsWallGexStats(bare),
    [bare],
  );
  const rows = useMemo(() => data?.rows ?? NO_ROWS, [data]);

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

  const option = useMemo(
    () =>
      rows.length > 0
        ? buildWallGexMainOption(rows, themeMode, priceScale, {
            signalEvents: events,
            selectedDate: selectedSignalDate,
            title: "Options Wall — call / put max-OI strikes vs close · near-term (≤ 45 DTE)",
          })
        : null,
    [rows, themeMode, priceScale, events, selectedSignalDate],
  );

  const label = name || code;

  return (
    <BaseChart
      title={`${label} — Options Wall`}
      subtitle={
        rows.length > 0
          ? `${rows.length} sessions · close + call / put wall strikes · the family's trigger source`
          : undefined
      }
      loading={loading}
      error={error ? `Failed to load options wall chart: ${error}` : null}
      option={option}
      emptyText={`No option-wall rows for ${label} — run analysis.options first.`}
      height={height}
      onCanvasClick={
        onDateClick
          ? (idx) => {
              const date = rows[idx]?.date;
              if (date) onDateClick(date);
            }
          : undefined
      }
    />
  );
}
