/**
 * options — the two OPTIONS -> UNDERLYING signal families' shared
 * vocabulary (options_vix / options_wall, re-instated 2026-12-15 from the
 * study docs/options_to_underlying_signal_study_2026-12-15.md): the
 * family predicate + the list the Short-Term Movs OPTIONS scope renders
 * on every underlying (unlike the other families, which only appear
 * where rules or history carry them — the money-flow picks' treatment).
 * Pure .ts (no component) so the panels stay fast-refresh clean.
 */
export type OptionsSignalFamily = "options_vix" | "options_wall";

/** The two families in registry order (the vol-index events, then the
 *  observational wall breaches). */
export const OPTIONS_SIGNAL_TYPES: readonly OptionsSignalFamily[] = [
  "options_vix",
  "options_wall",
];

export function isOptionsFamily(
  signalType: string | null | undefined,
): signalType is OptionsSignalFamily {
  return OPTIONS_SIGNAL_TYPES.includes(signalType as OptionsSignalFamily);
}
