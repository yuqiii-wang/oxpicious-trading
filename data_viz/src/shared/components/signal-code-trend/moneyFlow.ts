/**
 * moneyFlow — the four MONEY-FLOW families' shared display vocabulary
 * (vwap / mfi / cmf / ad, 2026-12-07 — the signal families over
 * analysis.mov_ave_money_flow): the OHLCV input-mode words, the
 * unavailable-reason words the pick strip's DISABLED tooltips and
 * caption render, and the family predicates — plus the pick strip's
 * enabled-pick helpers (which option a host may land on when some are
 * disabled). Pure .ts (no component) so the panels stay fast-refresh
 * clean.
 *
 * The availability verdict itself comes from the API
 * (GET /api/analysis/mov-ave-spread/extras?metrics=money_flow — the
 * per-family `ready` mirrors the analysis_signals universe rule, the
 * reason token is derived off the input-mode counts server-side); the
 * UI only words it.
 */
import {
  MONEY_FLOW_FAMILIES,
  type MoneyFlowFamily,
  type MovAveSpreadMoneyFlowFamilyAvailability,
  type OhlcvInputMode,
} from "@shared/types";

/** The four money-flow families in registry order — the pick strip
 *  lists them on every equity scope (disabled where the security's
 *  inputs cannot compute them), unlike the other families, which only
 *  appear where rules or history carry them. */
export const MONEY_FLOW_SIGNAL_TYPES: readonly MoneyFlowFamily[] =
  MONEY_FLOW_FAMILIES;

export function isMoneyFlowFamily(
  signalType: string | null | undefined,
): signalType is MoneyFlowFamily {
  return MONEY_FLOW_SIGNAL_TYPES.includes(signalType as MoneyFlowFamily);
}

/** The inputs each family needs (the availability caption's word). */
export const MONEY_FLOW_NEEDS: Record<MoneyFlowFamily, string> = {
  vwap: "needs volume",
  mfi: "needs volume",
  cmf: "needs volume + high/low",
  ad: "needs volume + high/low",
};

/** The options a pick may land on, in the given order — the ones not
 *  keyed disabled. Empty when every option is disabled (the host then
 *  keeps no pick). */
export function enabledSignalTypes<T extends string>(
  options: readonly T[],
  disabled?: Partial<Record<T, string>>,
): T[] {
  return options.filter((t) => !disabled?.[t]);
}

/** The first option a pick may land on (the disabled ones skipped);
 *  null when every option is disabled. The strip's own order, except
 *  that the four money-flow families yield to every other family and
 *  keep their OWN order among themselves: a security with no rules
 *  measured in any family (outside the nightly signals scope) lists
 *  the four alone and opens on the VWAP chart, not on the
 *  alphabetically-first A/D. */
export function firstEnabledSignalType<T extends string>(
  options: readonly T[],
  disabled?: Partial<Record<T, string>>,
): T | null {
  const enabled = enabledSignalTypes(options, disabled);
  const others = enabled.filter((t) => !isMoneyFlowFamily(t));
  if (others.length > 0) return others[0];
  const moneyFlow = MONEY_FLOW_SIGNAL_TYPES.find((f) => enabled.includes(f as T));
  return (moneyFlow as T | undefined) ?? null;
}

/** True when the pick strip lists ONLY the four money-flow families —
 *  no family has rules or history for the security (the nightly
 *  signals run covers all indices and the important stocks; an ETF or
 *  an out-of-scope stock lists the four alone). */
export function onlyMoneyFlowSignalTypes(
  options: readonly string[],
): boolean {
  return options.length > 0 && options.every((t) => isMoneyFlowFamily(t));
}

/** The day's OHLCV input mode (analysis.mov_ave_money_flow.input_mode)
 *  in words — the chart tooltip's input line. */
export const OHLCV_INPUT_MODE_WORDS: Record<OhlcvInputMode, string> = {
  ohlcv: "OHLC + volume",
  close_volume: "close + volume",
  ohlc_only: "OHLC, no volume",
  close_only: "close only",
};

/** The strip's tooltip while the availability verdict is still loading —
 *  the four buttons render disabled until the security's inputs are
 *  known (a pick never lands on a family that is about to turn off). */
export const MONEY_FLOW_CHECKING_WORD =
  "Checking this security's OHLCV inputs…";

/** The disabled button's tooltip: why the family is not computable for
 *  the picked security (the API's reason token worded; the token list
 *  is MoneyFlowUnavailableReason). The security's input-mode histogram
 *  sharpens the no-volume word — a close-only source and an OHLC-only
 *  one both lack turnover and read differently. */
export function moneyFlowUnavailableWord(
  f: MovAveSpreadMoneyFlowFamilyAvailability,
  modes?: Partial<Record<OhlcvInputMode, number>> | null,
): string {
  const n = (m: OhlcvInputMode): number => modes?.[m] ?? 0;
  const hasRange = n("ohlcv") + n("ohlc_only") > 0;
  switch (f.reason) {
    case "no_data":
      return "No money-flow rows for this security yet — run the MA-Spread "
        + "pipeline (its money_flow step) first";
    case "no_range":
      return "Needs high/low — this security publishes close + volume "
        + "only (no daily range for the flow multiplier)";
    case "no_turnover":
      return "Needs volume — this security publishes "
        + (modes == null ? "no turnover"
          : hasRange ? "OHLC but no turnover" : "close only (no turnover)");
    case "warmup":
      return "Needs more history — fewer rows carry this security's "
        + "inputs than the indicator's window";
    case null:
      // a READY family is never disabled — the defensive word
      return "Unavailable for this security";
  }
}
