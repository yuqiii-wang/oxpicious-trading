/**
 * Shared formatting helpers for the Signal Rules Audit page (kept out of
 * the component files so they stay component-only for react fast refresh).
 */
import { SIGNAL_TYPE_LABELS } from "@/shared/components/signal-code-trend/families";

/**
 * The family display label — the repo's registry word ("RSI", not
 * "mov_rsi") when the label_dim label maps, else the raw label / code.
 */
export function familyLabel(label: string | null, code: number): string {
  if (label != null) {
    const own = SIGNAL_TYPE_LABELS[label];
    if (own != null) return own;
    return label;
  }
  return `#${code}`;
}

/** A 0..1 fraction → display percent ("12.3%"); "—" when missing. */
export function fmtPct(v: number | null): string {
  if (v == null || !Number.isFinite(v)) return "—";
  return `${(v * 100).toFixed(1)}%`;
}

/** A count (or a count-valued mean) → "12,345"; "—" when missing. */
export function fmtInt(v: number | null | undefined): string {
  if (v == null || !Number.isFinite(v)) return "—";
  return Math.round(v).toLocaleString();
}

/** An edge in bp → "+116bp" / "−84bp"; "—" when missing. */
export function fmtBp(v: number | null | undefined): string {
  if (v == null || !Number.isFinite(v)) return "—";
  const rounded = Math.round(v);
  if (rounded === 0) return "0bp";
  return `${rounded > 0 ? "+" : "−"}${Math.abs(rounded)}bp`;
}

/** Buy / sell counts → the ratio word ("2.1×", "buy-only", "even"). */
export function sideRatioWord(buy: number, sell: number): string {
  if (sell === 0 && buy === 0) return "—";
  if (sell === 0) return "buy-only";
  if (buy === 0) return "sell-only";
  const r = buy / sell;
  if (r >= 0.95 && r <= 1.05) return "even";
  return `${r.toFixed(1)}× ${r > 1 ? "buy" : "sell"}`;
}

/** The ladder's bar-step word: a tail PERCENT ("3%") or a band k in
 *  SIGMA ("2.5σ"). */
export function barStepWord(step: number, kind: "tail" | "sigma"): string {
  const txt = `${Number(step.toPrecision(3))}`;
  return kind === "tail" ? `${txt}%` : `${txt}σ`;
}

const MOMENTUM_AXIS_WORDS: Record<string, string> = {
  "5days": "5d",
  "20days": "20d",
  short: "short",
  mid: "mid",
  long: "long",
};

/**
 * A swept SERIES' display label — the family word + the series' own
 * discriminator off its rule params: the window (RSI(14), MFI(10)), the
 * axis (Mom 5d, HV 20d, EWMA) or the band (Bollinger 20d).
 * `family` is the family's RAW signal_type label ("mov_rsi" — the
 * registry key, not the display word). Falls back to the anchor sub
 * type's literal.
 */
export function seriesLabel(
  family: string,
  params: Record<string, unknown> | null | undefined,
  fallback: string,
): string {
  const window = params?.window;
  const axis = params?.axis;
  if (family === "mov_rsi" && typeof window === "number") {
    return `RSI(${window})`;
  }
  if (family === "mfi" && typeof window === "number") {
    return `MFI(${window})`;
  }
  if (family === "bollinger" && typeof window === "number") {
    return `Bollinger ${window}d`;
  }
  if (family === "momentum" && typeof axis === "string") {
    return `Mom ${MOMENTUM_AXIS_WORDS[axis] ?? axis}`;
  }
  if (family === "volatility" && typeof axis === "string") {
    return axis.toLowerCase() === "ewma" ? "EWMA" : `HV ${axis.replace(/^hv/i, "")}d`;
  }
  return fallback;
}
