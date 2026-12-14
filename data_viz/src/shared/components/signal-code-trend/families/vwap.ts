/**
 * families/vwap — the VWAP family (signal_type "vwap", 2026-12-07):
 * the Volume-Weighted Average Price rule cells over
 * analysis.mov_ave_money_flow (the mov_ave_spread pipeline's money_flow
 * step — VWAP counted in VALID rows, weight = turnover / typical price).
 * The sub types carry the rule's KIND beside its window:
 *   vwap20_cross    the close crossing VWAP(20) (both actions; the
 *                   cross_up_slope / cross_down_slope candidates add a
 *                   rising / falling VWAP slope witness)
 *   vwapmo_cross    the close crossing the MONTH-to-date VWAP
 *   vwap20_stretch  the close k·σ stretched from VWAP(20) (k in 1.5 /
 *                   2 / 2.5; σ = the volume-weighted sd)
 *   vwap20_bounce   BUY — the trend pullback that HOLDS: the prior 3
 *                   closes all above a RISING VWAP(20), the day's low
 *                   dips to or through it and the close holds above
 *   vwap20_reject   SELL — the mirror: the prior 3 closes below a
 *                   FALLING VWAP(20), the high pops to or through it and
 *                   the close holds below
 * Needs turnover + close (a close-only source cannot compute it — the
 * pick strip disables the family there). Bar words decode via
 * ruleParams.ts ("vwap_cross" / "vwap_stretch" / "vwap_slope").
 */
import type { SignalFamily } from "./index";

const WORDS: Record<string, string> = {
  vwap20_cross: "VWAP20 cross",
  vwapmo_cross: "VWAP month cross",
  vwap20_stretch: "VWAP20 stretch",
  vwap20_bounce: "VWAP20 bounce",
  vwap20_reject: "VWAP20 reject",
};

/** The record's display word for one vwap sub_type (the window + the
 *  rule kind); null for an unknown literal (the raw literal renders). */
export function vwapSubTypeLabel(subType: string): string | null {
  return WORDS[subType] ?? null;
}

export const vwapFamily: SignalFamily = {
  label: "VWAP",
  recordLabel: vwapSubTypeLabel,
};
