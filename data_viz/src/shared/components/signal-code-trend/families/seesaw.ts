/**
 * families/seesaw — the Stock-Bond See-Saw (股债跷跷板) family
 * (signal_type "seesaw", 2026-12-07): the flight-to-quality wash as
 * standalone cells — the index in its own RSI bottom-tail capitulation
 * (the mov_rsi bar machinery) while the code's OWN see-saw gauge is ON
 * (the rolling corr of its daily return with the 10Y CGB yield change
 * above the gauge bar — the debt_stock_bond_seesaw /
 * hedge-pairs-DEBT definition). ALL-BUY; at-least tail populations;
 * index-only universe; not live-wired. The sub types carry no record
 * word of their own (the raw literal — "ss10_1pct" — is the record's
 * word); the rule bar decoder (ruleParams.ts "rsi_tail_seesaw") renders
 * the see-saw gate.
 */
import type { SignalFamily } from "./index";

export const seesawFamily: SignalFamily = {
  label: "See-Saw 跷跷板",
};
