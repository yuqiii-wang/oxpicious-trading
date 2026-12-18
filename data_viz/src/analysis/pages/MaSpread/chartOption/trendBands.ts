/**
 * Trend vocabulary adapter for the MA-Spread chart — the SIGNALS
 * TIER's per-(code, date) trend classification (analysis.trend_days,
 * fetched via GET /api/live-data/trading-signals/trend-spans).
 *
 * REPLACES the retired client-side close-vs-MA60 phase classifier
 * (2026-10-15): the MA60 leg identified turns months late (after the
 * 2020-03 crash, close stayed below its crash-inflated MA60 all April
 * — a rising month shaded "down"). The signals tier's RSI re-entry
 * classifier (Wilder RSI(10) zones + the Kaufman guard + the
 * deep-anchor turn + the 2026-10-21 travel claim: a traveling
 * MA252-gap extreme claims rise/fall directly) is server-side,
 * shared with the rule cells, and already rebuilt daily — this module
 * only adapts its vocabulary and span format for the pair chart's
 * tooltip readout and the Trend section's shades.
 *
 * The spans are DATE ranges, so no index alignment with the pair rows
 * is needed (the CodeTrendChart precedent); unknown is the unshaded
 * background.
 */
import type { TrendSpan } from "@/lib/api-client";
import {
  SHADED_TRENDS,
  TREND_ACCENT_COLORS,
  TREND_LABELS,
  TREND_SHADE_COLORS,
} from "@/shared/charts/trendBands";

/** The pickable trend phases (unknown = the unshaded background). */
export type TrendType = "top" | "bottom" | "rise" | "fall";

/** Canonical button order of the Trend section's phase chips. */
export const TREND_TYPES: readonly TrendType[] =
  SHADED_TRENDS as readonly TrendType[];

/** Chip / legend label per trend type. */
export const TREND_TYPE_LABELS: Record<TrendType, string> = {
  top: TREND_LABELS.top,
  bottom: TREND_LABELS.bottom,
  rise: TREND_LABELS.rise,
  fall: TREND_LABELS.fall,
};

/** The picked chips' / legend accents (the shared trend palette). */
export const TREND_ACCENTS: Record<TrendType, string> = {
  top: TREND_ACCENT_COLORS.top,
  bottom: TREND_ACCENT_COLORS.bottom,
  rise: TREND_ACCENT_COLORS.rise,
  fall: TREND_ACCENT_COLORS.fall,
};

/** The trend-spans record as the API returns it (label -> spans). */
export type TrendSpansRecord = Record<string, TrendSpan[]>;

/**
 * The Trend section's SECOND row — which spans of a picked phase shade,
 * by the span's CONTINUATION PERIOD rank within the code's own
 * same-phase spans of the window (the API's rank_pct, cume_dist over
 * span_days; ties ride together):
 *   all     — every span shades (the default);
 *   top     — the top 20% longest continuation periods only
 *             (rank_pct >= TREND_TOP_PCT_CUTOFF) — the extreme spells;
 *   regular — the remaining 80% (rank_pct below the cutoff).
 */
export type TrendSpanFilter = "all" | "top" | "regular";

/** The canonical 2nd-row buttons (label reads "pct shown"). */
export const TREND_SPAN_FILTERS: readonly { key: TrendSpanFilter; label: string }[] = [
  { key: "all", label: "100% all" },
  { key: "top", label: "20% top" },
  { key: "regular", label: "80% regular" },
];

/** The top-quintile cutoff on rank_pct (top 20% longest periods). */
export const TREND_TOP_PCT_CUTOFF = 0.8;

/** The spans of one phase that shade under the filter (all → verbatim). */
export function filterTrendSpans(
  spans: TrendSpan[] | undefined,
  filter: TrendSpanFilter,
): TrendSpan[] {
  if (!spans) return [];
  if (filter === "all") return spans;
  return spans.filter((s) =>
    filter === "top"
      ? s.rank_pct >= TREND_TOP_PCT_CUTOFF
      : s.rank_pct < TREND_TOP_PCT_CUTOFF,
  );
}

/** Translucent shade fill per trend (the shared graded palette). */
export const TREND_SHADES: Record<TrendType, string> = {
  top: TREND_SHADE_COLORS.top,
  bottom: TREND_SHADE_COLORS.bottom,
  rise: TREND_SHADE_COLORS.rise,
  fall: TREND_SHADE_COLORS.fall,
};

/** The trend span containing ``date`` (ISO), or null. */
export function findTrendSpanAt(
  spans: TrendSpansRecord | null,
  date: string,
): { trend: TrendType; span: TrendSpan } | null {
  if (spans == null) return null;
  for (const t of TREND_TYPES) {
    const list = spans[t];
    if (!list) continue;
    const s = list.find((x) => date >= x.start_date && date <= x.end_date);
    if (s) return { trend: t, span: s };
  }
  return null;
}

/** Short-series label, e.g. "Price", "MA5", or "EMA6". */
export function shortLabel(maShort: number, kind?: string): string {
  if (maShort === 0) return "Price";
  return kind === "ema" ? `EMA${maShort}` : `MA${maShort}`;
}
