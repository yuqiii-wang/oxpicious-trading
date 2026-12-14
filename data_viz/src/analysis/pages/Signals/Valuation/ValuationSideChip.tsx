/**
 * ValuationSideChip — the VALUATION SIDE chip of the Valuation page:
 * `cheap` / `expensive`. Valuation does not trigger buy/sell
 * (user-directed 2026-12-06 "valuation does not trigger buy/sell,
 * replace action with side to cheap/expensive"): a rule's reading
 * carries two SIDES, never actions, so the page never renders the
 * shared buy/sell SignalActionChip. The chip wears the signal-action
 * kit's own chip style (actionChipSx — the no-fill outlined chip), so
 * it reads as kin to the signals pages' chips while saying what it is:
 * a side of the valuation, not a call. Cheap takes the success hue and
 * expensive the error hue — the hues the rules panel's evidence numbers
 * wear for the two sides.
 */
import { Chip, useTheme } from "@mui/material";
import { actionChipSx } from "@/shared/components/signal-action";

export type ValuationSide = "cheap" | "expensive";

const SIDE_LABEL: Record<ValuationSide, string> = {
  cheap: "CHEAP",
  expensive: "EXPENSIVE",
};

interface Props {
  side: ValuationSide;
  size?: "small" | "medium";
}

export default function ValuationSideChip(
  { side, size = "small" }: Props,
) {
  const theme = useTheme();
  const main = side === "cheap"
    ? theme.palette.success.main
    : theme.palette.error.main;
  return (
    <Chip
      size={size}
      label={SIDE_LABEL[side]}
      variant="outlined"
      sx={actionChipSx(side, 100, theme, main)}
    />
  );
}
