/**
 * families — the signal families' display REGISTRY (one file per
 * family: rsi / bollinger / macross / optionsWall / optionsVix /
 * momentum / rfBreak / rebound / macd / crowdedness / volatility /
 * hedgePairs / hpRsi / seesaw / vwap / mfi / cmf / ad). The
 * rules/history panels and the shared tables consume THIS registry and
 * never name a family themselves — adding a family is one file + one
 * registry entry (the ENGINES-registry pattern the Python signals
 * tier uses). (The news_wash family was deleted 2026-11-22, and the
 * amplifier tier that absorbed its rules was itself removed
 * 2026-12-09 — user-directed.)
 *
 * (The registry's curve-era members — the depth-response axis
 * builders, the threshold-bar decodes, the series GROUP model — were
 * retired with the curve/threshold overlay 2026-10-15; what remains is
 * the display vocabulary: the family label and the record's sub-type
 * word.)
 */
import { rsiFamily } from "./rsi";
import { bollingerFamily } from "./bollinger";
import { maCrossFamily } from "./macross";
import { optionsWallFamily } from "./optionsWall";
import { optionsVixFamily } from "./optionsVix";
import { momentumFamily } from "./momentum";
import { rfBreakFamily } from "./rfBreak";
import { reboundFamily } from "./rebound";
import { macdFamily } from "./macd";
import { crowdednessFamily } from "./crowdedness";
import { volatilityFamily } from "./volatility";
import { seesawFamily } from "./seesaw";
import { vwapFamily } from "./vwap";
import { mfiFamily } from "./mfi";
import { cmfFamily } from "./cmf";
import { adFamily } from "./ad";
import { hedgePairsFamily } from "./hedgePairs";
import { hpRsiFamily } from "./hpRsi";

/** One family's display vocabulary. */
export interface SignalFamily {
  /** Display label (the tag selector, record names, the AI advice
   *  buttons). */
  label: string;
  /** The RECORD's display word for one sub_type (ma_cross: the
   *  window-only word; options families: the config word); null = the
   *  raw literal. Default: null. */
  recordLabel?: (subType: string) => string | null;
}

/** signal_type → the family's entry (insertion order = the tag
 *  selector's grouping order). */
export const SIGNAL_FAMILIES: Record<string, SignalFamily> = {
  mov_rsi: rsiFamily,
  bollinger: bollingerFamily,
  ma_cross: maCrossFamily,
  options_wall: optionsWallFamily,
  options_vix: optionsVixFamily,
  momentum: momentumFamily,
  rf_break: rfBreakFamily,
  rebound: reboundFamily,
  macd: macdFamily,
  crowdedness: crowdednessFamily,
  volatility: volatilityFamily,
  seesaw: seesawFamily,
  vwap: vwapFamily,
  mfi: mfiFamily,
  cmf: cmfFamily,
  ad: adFamily,
  hedge_pairs: hedgePairsFamily,
  hp_rsi: hpRsiFamily,
};

/**
 * The NO-ACTION rule sub types (2026-12-13 migration, user-directed):
 * the engines/no_action invalidation rules as INDEPENDENT signal_sub
 * types under their family (the 7000+ label block). Their history rows
 * carry NEGATIVE confidence — "do NOT take this action at this price"
 * — and render the ⃠ no-action badge / the warning reason word beside
 * the standard NO BUY / NO SELL chip. VERBATIM sub literals.
 */
export const NO_ACTION_SUB_TYPES: ReadonlySet<string> = new Set([
  "rf_squeeze_break",
  "rsi_squeeze_buy",
  "mom_squeeze_buy",
  "rebound_squeeze_buy",
  "crowd_squeeze_buy",
  "rsi_quiet_sell",
  "boll_quiet_sell",
  "ma_quiet_sell",
  "macd_quiet_sell",
  "macd_tiny_cross",
  "rsi_chop_sell",
  "rebound_volcontr_buy",
  "rf_floor_quiet_buy",
  "mom_lone_buy",
  "mom_lone_sell",
  "rsi_lone_buy",
  "crowd_lone_sell",
  "ma_thin_turnover_buy",
  "macd_panic_sell",
  "crowd_lone_washout_buy",
  "crowd_quiet_sell",
]);

/** Display label per signal TAG (signal_type — the indicator family).
 *  New families add a registry entry and surface in the tag selector
 *  automatically (unknown types fall back to the raw code). */
export const SIGNAL_TYPE_LABELS: Record<string, string> = Object
  .fromEntries(
    Object.entries(SIGNAL_FAMILIES).map(([t, f]) => [t, f.label]),
  );

/** The `family · sub` display of one signal record — the family word
 is the family's display LABEL (never the raw signal_type literal —
 "Roof/Floor · rf60_med_roof", not "rf_break · …"); families with a
 recordLabel carry their own sub word (ma_cross: the window-only
 label, "MA Cross · MA 20"; options_wall: the config word), others
 keep the raw literal. */
export function signalRecordName(
  signalType: string,
  subType: string,
): string {
  const own = SIGNAL_FAMILIES[signalType]?.recordLabel?.(subType) ?? null;
  const family = SIGNAL_TYPE_LABELS[signalType] ?? signalType;
  return `${family} · ${own ?? subType}`;
}

/** The record's SHORT sub word alone (the family's recordLabel; the
 raw literal when unmapped) — the compact surfaces (the portfolio
 cell rows, the sub-type dropdowns) render this instead of the full
 `family · sub` name; the full name stays on tooltips. */
export function signalSubWord(
  signalType: string,
  subType: string,
): string {
  return SIGNAL_FAMILIES[signalType]?.recordLabel?.(subType) ?? subType;
}

/** The SHORT sub word from the literal alone — scans the families for
 * the first recordLabel that maps it (the sub literals are unique
 * across families; the dropdowns that carry bare sub strings use
 * this). Raw literal when no family maps it. */
export function signalSubWordLoose(subType: string): string {
  for (const f of Object.values(SIGNAL_FAMILIES)) {
    const w = f.recordLabel?.(subType);
    if (w != null) return w;
  }
  return subType;
}

/** The record's TAIL-SIDE word read from the ENGINE-WRITTEN condition
 * (rule_params.condition — "RSI(14) < own bottom 1% tail" / "RSI(14) >
 * own top 2% tail"): both action sides of one mov_rsi sub share the
 * sub literal, so a name rendered without its action beside it
 * disambiguates through the condition's own word — "bottom" (the
 * drop side) or "top" (the rise side). VERBATIM backend vocabulary
 * only: null when the condition carries no side word, and callers
 * then render the bare name — the UI never derives the side itself
 * (no action→side mapping, no UI-invented text). */
export function signalTailSide(condition: unknown): string | null {
  if (typeof condition !== "string") return null;
  if (condition.includes("bottom")) return "bottom";
  if (condition.includes("top")) return "top";
  return null;
}
