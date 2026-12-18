/**
 * The Trends & Regimes page's display vocabulary — the trend-regime TYPE labels (the
 * page's type pick), the SUB TYPE words (the rules under a type), the day
 * STATE colors (one chip / strip grammar across the three vocabularies) and
 * the formatters. Mirrors Signals/Risks/risksMeta.ts.
 */
import {
  REGIME_ACCENT_COLORS,
  regimeAccentColor,
} from "@/shared/charts/regimeBands";
import { TREND_ACCENT_COLORS } from "@/shared/charts/trendBands";
import { withAlpha } from "@/shared/components/signal-code-trend/cellContext";
import { DOWN_COLOR, IV_BLUE, PE_COLOR, UP_COLOR } from "@/theme/chart-palette";
import type { TrendRegimesRule } from "@shared/types";

/** The Trends & Regimes API prefix — cache invalidation target of nav
 *  Refresh. */
export const TREND_REGIMES_API_PREFIX = "/api/analysis/signals/trend-regimes/";

/** The TREND-REGIME TYPE labels — the page's type pick (2026-12-14):
 *  trend_regimes = the (trend, regime) day context every signal rule cell
 *  splits on; ma_chain_alignment = the five-leg MA-chain alignment. */
export const TREND_REGIME_TYPE_LABELS: Record<string, string> = {
  trend_regimes: "Trend Regimes",
  ma_chain_alignment: "MA-Chain Alignment",
};

/** The TREND-REGIME SUB TYPE words — the rule under the picked type (one rule
 *  = one underlying day-state store). */
export const TREND_REGIME_SUB_TYPE_LABELS: Record<string, string> = {
  trend: "trend",
  regime: "regime",
  alignment: "alignment",
};

/** A day state's solid accent by its static.label_dim domain — the trend
 *  vocabulary has no static accent here (the TrendChip reads its own
 *  theme palette slot), so it answers undefined; the regime accents are
 *  the regimeBands palette; the alignment verdict is bull green / bear red
 *  / grey. */
export function stateAccent(
  labelDomain: string | null | undefined,
  state: string,
): string | undefined {
  if (labelDomain === "regime") return regimeAccentColor(state);
  if (labelDomain === "ma_alignment") {
    if (state === "bullish") return UP_COLOR;
    if (state === "bearish") return DOWN_COLOR;
    return REGIME_ACCENT_COLORS.calm;
  }
  return undefined;
}

/** The day state's STRIP cell color (the state-timeline lane): the accent
 *  at a readable shade; the unclassified buckets (trend unknown, regime
 *  calm — the charts' "unshaded background" states) a faint grey so they
 *  still read as a state, never as a missing row. Null for a state the
 *  domain does not carry (no cell). */
export function stateStripColor(
  labelDomain: string | null | undefined,
  state: string | null,
): string | null {
  if (state == null) return null;
  if (labelDomain === "trend") {
    const accent = TREND_ACCENT_COLORS[state];
    if (accent === undefined) return null;
    return withAlpha(accent, state === "unknown" ? 0.2 : 0.5);
  }
  const accent = stateAccent(labelDomain, state);
  if (accent === undefined) return null;
  const faint = state === "calm" || state === "mixed";
  return withAlpha(accent, faint ? 0.22 : 0.5);
}

/** The day state's PLOT SHADE — the background band behind the merged
 *  close curve (fainter than the strip cells so the price reads through);
 *  the unclassified buckets (trend unknown, regime calm, alignment mixed)
 *  near-invisible. Null for a state the domain does not carry (no
 *  shade). */
export function stateShadeColor(
  labelDomain: string | null | undefined,
  state: string | null,
): string | null {
  if (state == null) return null;
  if (labelDomain === "trend") {
    const accent = TREND_ACCENT_COLORS[state];
    if (accent === undefined) return null;
    return withAlpha(accent, state === "unknown" ? 0.05 : 0.14);
  }
  const accent = stateAccent(labelDomain, state);
  if (accent === undefined) return null;
  const faint = state === "calm" || state === "mixed";
  return withAlpha(accent, faint ? 0.05 : 0.14);
}

/** A day state's DOT color for the filter menus — the static accent of
 *  every vocabulary (the trend states included: the TrendChip reads its
 *  theme palette slot, a menu tick reads the trendBands accent). */
export function stateDotColor(
  labelDomain: string | null | undefined,
  state: string,
): string | undefined {
  if (labelDomain === "trend") return TREND_ACCENT_COLORS[state];
  return stateAccent(labelDomain, state);
}

/** The evidence lines' series colors, in the rule document's
 *  evidence-column order (at most two columns ship today). */
const EVIDENCE_COLORS: readonly string[] = [PE_COLOR, IV_BLUE];

export function evidenceColor(index: number): string {
  return EVIDENCE_COLORS[index % EVIDENCE_COLORS.length];
}

export function trendRegimeTypeLabel(trendRegimeType: string): string {
  return TREND_REGIME_TYPE_LABELS[trendRegimeType] ?? trendRegimeType;
}

export function trendRegimeSubTypeLabel(trendRegimeSubType: string): string {
  return TREND_REGIME_SUB_TYPE_LABELS[trendRegimeSubType] ?? trendRegimeSubType;
}

export function trendRegimesRuleName(
  trendRegimeType: string,
  trendRegimeSubType: string,
): string {
  return `${trendRegimeTypeLabel(trendRegimeType)} · ${trendRegimeSubTypeLabel(trendRegimeSubType)}`;
}

export const trendRegimesRuleKey = (r: {
  trend_regime_type: string;
  trend_regime_sub_type: string;
}): string => `${r.trend_regime_type}|${r.trend_regime_sub_type}`;

/** A state's share of the classified days: "31%". */
export const fmtShare = (share: number): string =>
  `${Math.round(share * 100)}%`;

/** An evidence value in its unit: a legs count as "4/5", a z-score signed
 *  at two decimals; "—" when the underlying carries none that day. */
export function fmtEvidence(
  value: number | null,
  unit: string,
): string {
  if (value == null) return "—";
  if (unit === "legs") return `${value}/5`;
  return `${value > 0 ? "+" : ""}${value.toFixed(2)}`;
}

/** The run-days word: "12d" / "1d". */
export const fmtDays = (days: number): string => `${days}d`;

/** A fractional days word without the float residue: integers read
 *  "13d", fractional one decimal "21.8d" (the audit's interpolated
 *  p80/median). */
export const fmtDaysSmart = (days: number | null): string => {
  if (days == null) return "—";
  return Number.isInteger(days) ? `${days}d` : `${days.toFixed(1)}d`;
};

/** A duration reading in days at one decimal: "8.0d"; "—" when null. */
export const fmtDays1 = (days: number | null): string =>
  days == null ? "—" : `${days.toFixed(1)}d`;

/** A percentile share (0..1) as "87%"; "—" when null. */
export const fmtPctile = (pct: number | null): string =>
  pct == null ? "—" : `${Math.round(pct * 100)}%`;

/** The mean ± kσ band of a state's run lengths, the low end floored at
 *  0 (a run cannot be shorter than a day): "[2.1, 27.2]" — the raw band
 *  when the state's std is undefined (fewer than two runs) is "—". */
export function fmtSigmaBand(
  mean: number | null,
  std: number | null,
  k: number,
): string {
  if (mean == null || std == null) return "—";
  return `[${Math.max(0, mean - k * std).toFixed(1)}, ${(mean + k * std).toFixed(1)}]`;
}

/** The duration-audit word for one state's stat block — "mean 8.0d · σ
 *  9.6 · ±2σ [0, 27.2] · p80 13d" (the reference the chart lane draws),
 *  or "n 0 runs" when the state carries no completed runs in the
 *  window. */
export function auditWord(s: {
  n_runs: number;
  mean_days: number | null;
  std_days: number | null;
  top20_min_days: number | null;
}): string {
  if (s.n_runs === 0) return "no completed runs in the window";
  return `mean ${fmtDays1(s.mean_days)} · σ ${s.std_days == null ? "—" : s.std_days.toFixed(1)}` +
    ` · ±2σ ${fmtSigmaBand(s.mean_days, s.std_days, 2)}` +
    ` · p80 ${fmtDaysSmart(s.top20_min_days)}`;
}

/** The rule's latest day line for the chart subtitle — "rise (2026-12-11)"
 *  — or the empty-series word. */
export function latestWord(r: {
  latest: TrendRegimesRule["latest"];
  series_last_date: string | null;
}): string {
  if (r.latest == null) return "no rows on record";
  return `${r.latest.state ?? "—"} (${r.latest.date}) · ${fmtDays(r.latest.run_days)}`;
}
