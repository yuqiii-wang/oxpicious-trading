/**
 * News Text States — the state chips' MODEL (the derivations behind the
 * chips; the chips themselves are StateChipsRow). Consolidated 2026-12-12
 * with the panel on the semantic study's findings. FOUR readings of the
 * LATEST day (the slider scopes the plotted history, not the readout),
 * each carrying the evidence it rests on — the human decides:
 *   Regime    the index's own volatility vs its trailing-year median
 *   Mood      the persistent mood line against its OWN quantiles (its
 *             history is narrow — the former ±0.5 / ±1 σ cuts left
 *             "Stretched optimistic" unreachable on 0 of 1,685 days)
 *   Coverage  how many scored articles back the day's reading, against
 *             the ≥8 floor the study measured
 *   Mapping   how well this source class's mood tracks the index — the
 *             same-day correlation it does carry, the next-day one it
 *             does not (read from the LIVE mapping stats)
 * Retired chips (none reproduced): contrarian tail, coverage risk flag,
 * asymmetry, dispersion, tone, lexicon ambiguity.
 */
import type { ChipProps } from "@mui/material";
import type {
  NewsTextMappingStatsResponse,
  NewsTextStatesChartRow,
} from "@shared/types";
import { quantile, RELIABLE_MIN_SCORED } from "./marketStateChartOption";

type Severity = NonNullable<ChipProps["color"]>;

export interface TextStates {
  regime: { label: string; detail: string; severity: Severity } | null;
  moodLabel: string;
  moodSeverity: Severity;
  moodDetail: string;
  coverage: { label: string; detail: string; severity: Severity };
  /** How many index rows follow the latest panel row — the panel lags
   *  the index when its upstream (the news coverage) has not caught up. */
  behind: number;
  latest: NewsTextStatesChartRow | null;
}

export interface MappingChip {
  label: string;
  detail: string;
}

function median(values: number[]): number {
  const s = [...values].sort((a, b) => a - b);
  const mid = Math.floor(s.length / 2);
  return s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
}

const fmt = (v: number | null | undefined, digits = 2): string =>
  v == null ? "—" : v.toFixed(digits);

/** The index's 20-day realised volatility (annualised) vs the median of
 *  the trailing year of that series. */
function computeRegime(
  rows: NewsTextStatesChartRow[],
): { volhi: boolean; rv20: number; baseline: number } | null {
  const rets: number[] = [];
  let prev: number | null = null;
  for (const r of rows) {
    if (r.close == null) continue;
    if (prev != null && prev > 0) rets.push(r.close / prev - 1);
    prev = r.close;
  }
  if (rets.length < 270) return null; // 20 for rv + 250 for the baseline
  const rvSeries: number[] = [];
  for (let i = 19; i < rets.length; i++) {
    const win = rets.slice(i - 19, i + 1);
    const mu = win.reduce((a, b) => a + b, 0) / win.length;
    const sd = Math.sqrt(
      win.reduce((a, b) => a + (b - mu) ** 2, 0) / (win.length - 1));
    rvSeries.push(sd * Math.sqrt(252));
  }
  const rv20 = rvSeries[rvSeries.length - 1];
  const baseline = median(rvSeries.slice(-251, -1));
  if (!Number.isFinite(rv20) || !Number.isFinite(baseline)) return null;
  return { volhi: rv20 > baseline, rv20, baseline };
}

export function deriveTextStates(rows: NewsTextStatesChartRow[]): TextStates {
  // the readout speaks for the LATEST DAY THE PANEL COVERS — index rows
  // past the panel's last day carry no reading and must not mask it
  let latestIdx = -1;
  for (let i = rows.length - 1; i >= 0; i--) {
    if (rows[i].n_scored != null) { latestIdx = i; break; }
  }
  const latest = latestIdx >= 0 ? rows[latestIdx] : null;
  const behind = latestIdx >= 0 ? rows.length - 1 - latestIdx : 0;
  const regime = computeRegime(rows);

  const regimeChip = regime
    ? {
        label: regime.volhi ? "High-vol regime" : "Low-vol regime",
        severity: (regime.volhi ? "warning" : "default") as Severity,
        detail:
          `20-day realised volatility is ${(regime.rv20 * 100).toFixed(1)}% — ` +
          `${regime.volhi ? "above" : "below"} its trailing-year median of ` +
          `${(regime.baseline * 100).toFixed(1)}%. A fact about the index ` +
          `itself, not a sentiment call.`,
      }
    : null;

  // mood band on the persistent line, against its OWN quantiles over
  // the TRAILING 5y (the 2026-12-15 lookback cap; was the loaded history)
  const cutoffMs = rows.length > 0
    ? Date.parse(rows[rows.length - 1].date) - 1826 * 86_400_000
    : 0;
  const cutoff = rows.length > 0
    ? new Date(cutoffMs).toISOString().slice(0, 10) : "";
  const ema10 = rows
    .filter((r) => r.sent_ema10 != null && r.date >= cutoff)
    .map((r) => r.sent_ema10 as number);
  const p95 = quantile(ema10, 0.95);
  const p65 = quantile(ema10, 0.65);
  const p35 = quantile(ema10, 0.35);
  const p5 = quantile(ema10, 0.05);
  const e10 = latest?.sent_ema10 ?? null;
  let moodLabel = "Neutral mood";
  let moodSeverity: Severity = "default";
  if (e10 != null && p95 != null && p65 != null && p35 != null && p5 != null) {
    if (e10 >= p95) {
      moodLabel = "Stretched optimistic";
      moodSeverity = "warning";
    } else if (e10 <= p5) {
      moodLabel = "Washed-out mood";
      moodSeverity = "warning";
    } else if (e10 >= p65) {
      moodLabel = "Optimistic tilt";
      moodSeverity = "success";
    } else if (e10 <= p35) {
      moodLabel = "Cautious tilt";
      moodSeverity = "info";
    }
  }
  const moodDetail =
    `Persistent mood (ema10) ${fmt(e10)} against its own loaded history ` +
    `(p95 ${fmt(p95)} · p65 ${fmt(p65)} · p35 ${fmt(p35)} · p5 ${fmt(p5)}). ` +
    `A same-day reading of the market's mood — not a forecast: the level ` +
    `shows no relation to the next day's return.`;

  const n = latest?.n_scored ?? null;
  let coverage: TextStates["coverage"];
  if (n == null || n === 0) {
    coverage = {
      label: "No reading · 0 scored",
      severity: "default",
      detail: "No scored market articles that day — the ewm lines carry the last reading forward.",
    };
  } else if (n >= RELIABLE_MIN_SCORED) {
    coverage = {
      label: `Reliable day · ${n} scored`,
      severity: "success",
      detail:
        `${n} scored articles back this reading. Same-day correlation with ` +
        `the index runs ~0.45 from ${RELIABLE_MIN_SCORED} articles on ` +
        `(2026-12-12 study).`,
    };
  } else if (n >= 4) {
    coverage = {
      label: `Thin day · ${n} scored`,
      severity: "warning",
      detail:
        `Only ${n} scored articles: same-day correlation is ~0.17 at 4-7 ` +
        `articles — read the level as indicative only.`,
    };
  } else {
    coverage = {
      label: `Very thin day · ${n} scored`,
      severity: "error",
      detail:
        `Only ${n} scored articles: same-day correlation is ~0.02 at 1-3 ` +
        `articles — the level is noise-dominated.`,
    };
  }

  return {
    regime: regimeChip,
    moodLabel,
    moodSeverity,
    moodDetail,
    coverage,
    behind,
    latest,
  };
}

/** The mapping chip: the source class's correlation with the same-day
 *  and the next day's return on the reliably-sampled days. */
export function deriveMappingChip(
  stats: NewsTextMappingStatsResponse | null | undefined,
): MappingChip | null {
  const reliable = stats?.rows.find((r) => r.basis === "reliable") ?? null;
  if (!reliable || reliable.n_days < 60
      || reliable.same_day_r == null || reliable.next_day_r == null) {
    return null;
  }
  return {
    label:
      `Same-day ρ ${reliable.same_day_r.toFixed(2)} · ` +
      `next-day ${reliable.next_day_r.toFixed(2)}`,
    detail:
      `Over ${reliable.n_days} days with ≥${stats?.reliable_min ?? RELIABLE_MIN_SCORED} ` +
      `scored articles: the mood level's correlation with the SAME-day ` +
      `index return is ${reliable.same_day_r.toFixed(2)}, with the NEXT ` +
      `day's ${reliable.next_day_r.toFixed(2)}. It reads the market; it ` +
      `does not lead it.`,
  };
}
