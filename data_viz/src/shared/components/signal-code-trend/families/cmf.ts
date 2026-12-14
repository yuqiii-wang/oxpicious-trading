/**
 * families/cmf — the Chaikin Money Flow family (signal_type "cmf",
 * 2026-12-07): the CMF rule cells over analysis.mov_ave_money_flow (the
 * mov_ave_spread pipeline's money_flow step — CMF = Σ money-flow volume
 * / Σ turnover over the window, −1..1, counted in VALID rows). The sub
 * types:
 *   cmf20_cross   the 20-row flow crossing a buffer (both actions; the
 *                 buffered candidates cross ABOVE +b / BELOW −b for b in
 *                 0 / 0.10 — the zero line, then the strength line)
 *   cmf20_div     the price / CMF divergence (both actions: BUY a lower
 *                 price low on a higher CMF low — accumulation under the
 *                 new low; SELL a higher price high on a lower CMF high)
 * Needs turnover + the published high/low (a close + turnover source
 * has no daily range for the money-flow multiplier — the pick strip
 * disables the family there). Bar words decode via ruleParams.ts
 * ("cmf_cross" / "divergence").
 */
import type { SignalFamily } from "./index";

const WORDS: Record<string, string> = {
  cmf20_cross: "CMF20 cross",
  cmf20_div: "CMF20 divergence",
};

/** The record's display word for one cmf sub_type; null for an unknown
 *  literal (the raw literal renders). */
export function cmfSubTypeLabel(subType: string): string | null {
  return WORDS[subType] ?? null;
}

export const cmfFamily: SignalFamily = {
  label: "CMF",
  recordLabel: cmfSubTypeLabel,
};
