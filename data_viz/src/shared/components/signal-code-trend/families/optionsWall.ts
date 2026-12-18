/**
 * families/optionsWall — the options_wall family (signal_type
 * "options_wall", re-instated 2026-12-15 from the options -> underlying
 * signal study, docs/options_to_underlying_signal_study_2026-12-15.md;
 * the type code was retired with the old family 2026-12-09 and
 * RECLAIMED; WIDENED 2026-12-17 by the rule-design study,
 * docs/options_wall_rules_study_2026-12-17.md, trading promotion
 * user-approved). The 2026-12-15 breaches of the near-term (<= 45 DTE)
 * max-open-interest strike walls of analysis.options_wall_gex_stats —
 * the close crossing one — measured NO edge at the house blend in any
 * split (put 155 events +0.07%, call 93 events +0.07%, zero against
 * the price-only controls), so they emit UNGATED WAIT rows (action =
 * wait — the grey no-action diamond on the chart, never a trade):
 *   ow_put_breach    the close crosses BELOW the put wall
 *   ow_call_breach   the close crosses ABOVE the call wall
 *   ow_put_reclaim   the close returns INSIDE the put wall after a
 *                    breach (+0.24% 5/7 years on the index — below the
 *                    bar, ETF-inverted; wait + a buy-side window
 *                    partner)
 *   ow_call_relose   the close returns INSIDE the call wall after a
 *                    breach (wait + a sell-side window partner)
 * The 2026-12-17 study's corridor rules read the OI-mass corridor of
 * analysis.options_bands (fresh-cross events graded by breach depth in
 * sigma20 units):
 *   ow_exit_flush_low  the EXIT_LOW graded FLUSH (dev_z >= 1.5) — the
 *                      capitulation snap-back, the family's one
 *                      TRADING sub (15 index events +1.64% 73% hit
 *                      t 2.34, all fall-trend)
 *   ow_exit_noise_low  the EXIT_LOW graded NOISE (dev_z < 0.5) — the
 *                      continuation flag (wait + a sell-side window
 *                      partner)
 * The family flags / trades the UNDERLYING (index / ETF), never the
 * option; the Short-Term Movs options scope plots its events on the
 * Options page's wall-vs-spot chart. Bar words decode via
 * ruleParams.ts ("ow_breach" / "ow_reclaim" / "ow_exit_flush" /
 * "ow_exit_noise").
 */
import type { SignalFamily } from "./index";

const WORDS: Record<string, string> = {
  ow_put_breach: "Put wall breach",
  ow_call_breach: "Call wall breach",
  ow_exit_flush_low: "Corridor flush exit (buy)",
  ow_exit_noise_low: "Corridor noise exit",
  ow_put_reclaim: "Put wall reclaim",
  ow_call_relose: "Call wall re-lose",
};

/** The record's display word for one options_wall sub_type; null for an
 *  unknown literal (the raw literal renders). */
export function owSubTypeLabel(subType: string): string | null {
  return WORDS[subType] ?? null;
}

export const optionsWallFamily: SignalFamily = {
  label: "Options Wall",
  recordLabel: owSubTypeLabel,
};
