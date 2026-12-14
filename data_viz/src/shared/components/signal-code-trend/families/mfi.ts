/**
 * families/mfi — the Money Flow Index family (signal_type "mfi",
 * 2026-12-07): the MFI rule cells over analysis.mov_ave_money_flow (the
 * mov_ave_spread pipeline's money_flow step — MFI = 100·P/(P+Ng) over
 * the SIGNED turnover flow, counted in VALID rows). The sub types:
 *   mfi{14,10}_{1,2,3,5}pct   the own-history adaptive tail grid (the
 *                             mov_rsi bar machinery: BUY the bottom
 *                             tail, SELL the top tail)
 *   mfi14_fswing / mfi10_fswing   the full-swing wash (the 5% tail bar
 *                             whose extremes the MFI has already swung
 *                             across both ways — the mov_rsi fswing
 *                             scan)
 *   mfi14_div                 the price / MFI divergence (both actions:
 *                             BUY a lower price low on a higher MFI low —
 *                             money no longer leaving at the new low;
 *                             SELL a higher price high on a lower MFI
 *                             high)
 * Needs turnover + close (a close-only source cannot compute it — the
 * pick strip disables the family there). Bar words decode via
 * ruleParams.ts ("rolling_quantile" / "divergence").
 */
import type { SignalFamily } from "./index";

const TAIL_RE = /^mfi(\d+)_(\d+)pct$/;
const WORDS: Record<string, string> = {
  mfi14_fswing: "MFI14 full swing",
  mfi10_fswing: "MFI10 full swing",
  mfi14_div: "MFI14 divergence",
};

/** The record's display word for one mfi sub_type ("mfi14_2pct" →
 *  "MFI14 2% tail"); null for an unknown literal (the raw literal
 *  renders). */
export function mfiSubTypeLabel(subType: string): string | null {
  const own = WORDS[subType];
  if (own != null) return own;
  const m = TAIL_RE.exec(subType);
  return m == null ? null : `MFI${m[1]} ${m[2]}% tail`;
}

export const mfiFamily: SignalFamily = {
  label: "MFI",
  recordLabel: mfiSubTypeLabel,
};
