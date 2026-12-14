/**
 * RiskSideChip — the RISK SIDE chip of the Risks page: `high` / `low`
 * (user-directed 2026-12-11 "in analysis signals risks, the side is only
 * named high/low" — the generic positional pair, the outer zones of the
 * curve's own-history rank; the rule's own reading says what each end
 * means — for the margin balance the HIGH end is the leveraged side).
 * Risk does not trigger buy/sell (the Valuation precedent): a rule's
 * reading carries two SIDES, never actions, so the page wears the
 * signal-action kit's outlined chip style (actionChipSx) with error hue
 * for the HIGH side (elevated risk readings sit at the high end) and
 * success hue for the LOW side (cleared-out positioning).
 */
import { Chip, useTheme } from "@mui/material";
import { actionChipSx } from "@/shared/components/signal-action";

export type RiskSide = "high" | "low";

const SIDE_LABEL: Record<RiskSide, string> = {
  high: "HIGH",
  low: "LOW",
};

interface Props {
  side: RiskSide;
  size?: "small" | "medium";
}

export default function RiskSideChip({ side, size = "small" }: Props) {
  const theme = useTheme();
  const main = side === "low"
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
