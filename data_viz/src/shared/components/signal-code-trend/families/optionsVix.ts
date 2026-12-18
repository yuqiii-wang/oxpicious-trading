/**
 * families/optionsVix — the options_vix family (signal_type
 * "options_vix", re-instated 2026-12-15 from the options -> underlying
 * signal study, docs/options_to_underlying_signal_study_2026-12-15.md;
 * the type code was retired with the old family 2026-12-09 and
 * RECLAIMED): what the derivative chain's 30-day implied vol says about
 * TRADING THE UNDERLYING. Four event sub types over analysis.options_
 * vol_index (+ its stats panel), the options leg always paired with a
 * price or realized-vol condition (the options leg alone is not the
 * edge — the study's same-event price-only twin control):
 *   ovix_atr_vol     BUY  the ATR break WITH a vol response (the proven
 *                     leg: the panic day that bounces is the one the
 *                     options market re-prices)
 *   ovix_spike       BUY  the vol spike >= +20% / 5 sessions with the
 *                     realized vol not depressed
 *   ovix_zlo         SELL the vol collapse 1.5 sigma under its 20-session
 *                     mean (exit timing)
 *   ovix_panic_peak  BUY  a statistical vol extreme (vol_z_20 >= 2.0)
 *                     reached by a significant rise, on a down leg — the
 *                     2026-12-17 peak reshape (the former new-120d-high
 *                     level bar missed every spike below the ATH)
 *   ovix_euphoria_peak  WAIT — the peak's consider-SELL flag, the panic
 *                     peak's mirror: the same z-extreme escalation on an
 *                     UP leg (the standalone SELL measured out — tops
 *                     continue — so it records the context and compounds
 *                     as a sell-side window partner of the pass)
 * The family trades the UNDERLYING (index / ETF), never the option; the
 * Short-Term Movs options scope plots its events on the Options page's
 * vol-index chart. Bar words decode via ruleParams.ts ("ovix_atr_vol" /
 * "ovix_spike" / "ovix_zlo" / "ovix_panic_peak").
 */
import type { SignalFamily } from "./index";

const WORDS: Record<string, string> = {
  ovix_atr_vol: "ATR break · vol response",
  ovix_spike: "VIX spike · RV elevated",
  ovix_zlo: "VIX collapse (exit)",
  ovix_panic_peak: "Panic peak · VIX z-extreme on a fall",
  ovix_euphoria_peak: "Euphoria peak · VIX z-extreme on a rise (flag)",
};

/** The record's display word for one options_vix sub_type; null for an
 *  unknown literal (the raw literal renders). */
export function ovixSubTypeLabel(subType: string): string | null {
  return WORDS[subType] ?? null;
}

export const optionsVixFamily: SignalFamily = {
  label: "Options VIX",
  recordLabel: ovixSubTypeLabel,
};
