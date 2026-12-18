/**
 * SignalPopulationToggles — the shared signal-history control strip:
 * the SIGNAL pick (the indicator family) + the event count. (The OHLCV
 * none/boost population toggle was REMOVED 2026-10-16 with the boost
 * twins' retirement: the boost's tuned confidence lives on the rule
 * cells' latest performance snapshot, rendered by
 * the rules panel — history carries ONE population per event, so there
 * is nothing left to pick. The episode-PASS toggle was removed earlier
 * the same day. The Analysis Advice "A" icon was removed 2026-10-21
 * with the analysis_advice table's retirement.)
 *
 * Applied to the HISTORY population (chart markers + history table
 * together); both history surfaces (the live expansion + the analysis
 * Recent Movements panel) render this one strip so they cannot drift.
 * The debt branch's curve-rule type pick rides the SAME strip
 * (2026-12-02 — signal-type style parity with the equity panel) through
 * `signalTypeLabels`, so every signal pick on the signals pages reads
 * and behaves identically.
 *
 * `signalTypeDisabled` (2026-12-07 — the Short-Term Movs money-flow
 * picks) renders an option DISABLED with its reason as the hover
 * tooltip: a family the picked security's OHLCV inputs cannot compute
 * (no turnover, no published high/low) stays listed so the reader sees
 * it exists and learns why it is off, instead of silently vanishing.
 *
 * `compounding` (2026-12-15 — the Short-Term Movs co-fire twins, then
 * user-directed "move the compounding filter btn to above family signal
 * btn row") puts its toggle on its OWN ROW above the family row; the
 * default strip stays one row.
 */
import { Box, Stack, ToggleButton, ToggleButtonGroup, Tooltip } from "@mui/material";
import { SIGNAL_TYPE_LABELS } from "./families";

export interface SignalPopulationTogglesProps<T extends string = string> {
  /** The filtered event count (the strip's live counter). */
  count: number;
  /** The counter's noun — "event" (the signal pages' default); a page
   *  without events names what it counts ("rule" on the Valuation page,
   *  which reads no trigger). */
  countNoun?: string;
  /** The panel-level SIGNAL pick (the indicator family — mov_rsi /
   *  bollinger) with its available options: when the hosting panel
   *  manages one, the strip leads with its picker and the same pick
   *  drives the RULES panel above the history. Optional — the live
   *  surfaces render the full record and pass nothing (no picker). */
  signalType?: T | null;
  signalTypeOptions?: T[];
  onSignalTypeChange?: (signalType: T) => void;
  /** Per-option display labels overriding the equity families'
   *  SIGNAL_TYPE_LABELS (the debt curve-rule types ride the same strip
   *  with their own labels). Missing keys fall back to the equity
   *  labels, then the raw id. */
  signalTypeLabels?: Record<string, string>;
  /** Per-option DISABLE reason — an option keyed here renders disabled
   *  with the reason as its tooltip; options absent from the map stay
   *  enabled. The host picks a disabled option never (land on the first
   *  enabled one — `firstEnabledSignalType`, ./moneyFlow). Default:
   *  nothing disabled. */
  signalTypeDisabled?: Partial<Record<T, string>>;
  /** The COMPOUNDING filter (2026-12-15 — the Short-Term Movs strip,
   *  user-directed "add a filter in short term move is compounding", then
   *  "move the compounding filter btn to above family signal btn row"): a
   *  standalone toggle on its OWN ROW above the family-pick row. On = the
   *  rules panel lists the compounding rules (the picked family's cells
   *  firing with another signal family on the same side — the
   *  "<signal-1> + <signal-2>" pair rules) in place of the plain cells;
   *  clicking the pressed button clears it. Omit = no toggle and the
   *  strip stays the ONE family row (every other surface). */
  compounding?: {
    value: boolean;
    onChange: (value: boolean) => void;
  };
}

export function SignalPopulationToggles<T extends string = string>({
  count,
  countNoun,
  signalType,
  signalTypeOptions,
  onSignalTypeChange,
  signalTypeLabels,
  signalTypeDisabled,
  compounding,
}: SignalPopulationTogglesProps<T>) {
  const noun = countNoun ?? "event";
  const showSignalPick = Boolean(
    signalTypeOptions && signalTypeOptions.length > 0 && onSignalTypeChange,
  );
  const strip = (
    <>
      {showSignalPick && (
        <ToggleButtonGroup
          size="small"
          exclusive
          value={signalType ?? ""}
          onChange={(_, v) => {
            // "" is the group's no-selection sentinel (never a real pick)
            if (v !== null && v !== "") onSignalTypeChange!(v);
          }}
        >
          {signalTypeOptions!.map((t) => {
            const label = signalTypeLabels?.[t] ?? SIGNAL_TYPE_LABELS[t] ?? t;
            const reason = signalTypeDisabled?.[t];
            if (!reason) {
              return (
                <ToggleButton key={t} value={t}>
                  {label}
                </ToggleButton>
              );
            }
            // a disabled ToggleButton swallows pointer events — the
            // Tooltip anchors on a FLEX wrapper (the button's own box:
            // the group's −1px seam and the position classes are
            // unchanged, where a bare inline span would leave a
            // line-box gap under the button)
            return (
              <Tooltip key={t} title={reason} enterDelay={300}>
                <Box component="span" sx={{ display: "flex" }}>
                  <ToggleButton value={t} disabled>
                    {label}
                  </ToggleButton>
                </Box>
              </Tooltip>
            );
          })}
        </ToggleButtonGroup>
      )}
      <span style={{ fontSize: 11, opacity: 0.7 }}>
        {count} {noun}{count === 1 ? "" : "s"}
      </span>
    </>
  );
  if (compounding == null) {
    // the default: the ONE family row, exactly as before this prop
    return (
      <Stack
        direction="row"
        spacing={1}
        alignItems="center"
        sx={{ flexWrap: "wrap", rowGap: 0.5 }}
      >
        {strip}
      </Stack>
    );
  }
  // the compounding filter leads: its own row ABOVE the family row
  return (
    <Stack spacing={0.75} sx={{ alignItems: "flex-start" }}>
      <Tooltip
        title="is_compounding — list the compounding rules: the picked family's cells firing with another signal family on the same side (signal-1 + signal-2)"
        enterDelay={300}
      >
        <ToggleButtonGroup
          size="small"
          exclusive
          value={compounding.value ? "on" : ""}
          onChange={(_, v) => compounding.onChange(v === "on")}
        >
          <ToggleButton value="on">Compounding</ToggleButton>
        </ToggleButtonGroup>
      </Tooltip>
      <Stack
        direction="row"
        spacing={1}
        alignItems="center"
        sx={{ flexWrap: "wrap", rowGap: 0.5 }}
      >
        {strip}
      </Stack>
    </Stack>
  );
}
