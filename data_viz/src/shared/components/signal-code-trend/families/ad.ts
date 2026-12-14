/**
 * families/ad — the Accumulation/Distribution family (signal_type "ad",
 * 2026-12-07): the A/D rule cells over analysis.mov_ave_money_flow (the
 * mov_ave_spread pipeline's money_flow step — ad_mfv = the daily
 * money-flow volume, ad_osc = EMA3 − EMA10 of the A/D line; the A/D
 * line itself is the running Σ ad_mfv). The sub types:
 *   ad_div          the price / A-D-line divergence (both actions: BUY
 *                    a lower price low on a higher A/D low — the classic
 *                    accumulation read; SELL a higher price high on a
 *                    lower A/D high)
 *   ad_osc_cross    the A/D oscillator crossing a buffer (both actions;
 *                  the buffered candidates cross ABOVE +b / BELOW −b for
 *                  b in 0 / 0.5, in units of the oscillator's own
 *                  trailing mean |osc|)
 *   ad_mismatch     the line's 20-row slope against the price's own
 *                  20-row change (both actions; z over 0.25 / 0.5 of the
 *                  line's mean |ad_mfv| × 20): BUY the line RISING while
 *                  the price did not rise (stealth accumulation), SELL
 *                  the line FALLING while the price did not fall
 *                  (distribution under a flat-to-rising price)
 * Needs turnover + the published high/low (a close + turnover source
 * has no daily range for the money-flow multiplier — the pick strip
 * disables the family there). Bar words decode via ruleParams.ts
 * ("divergence" / "ad_osc_cross" / "trend_mismatch").
 */
import type { SignalFamily } from "./index";

const WORDS: Record<string, string> = {
  ad_div: "A/D line divergence",
  ad_osc_cross: "A/D oscillator cross",
  ad_mismatch: "A/D vs price mismatch",
};

/** The record's display word for one ad sub_type; null for an unknown
 *  literal (the raw literal renders). */
export function adSubTypeLabel(subType: string): string | null {
  return WORDS[subType] ?? null;
}

export const adFamily: SignalFamily = {
  label: "A/D",
  recordLabel: adSubTypeLabel,
};
