/**
 * ForecastSideChip — the SIDE chip of the forecast-rule pages (the
 * generic form of the Valuation page's cheap/expensive chip and the
 * Risks page's high/low chip, 2026-12-14): a rule's reading carries two
 * SIDES, never actions, so the pages never render the shared buy/sell
 * SignalActionChip. The chip wears the signal-action kit's own chip
 * style (actionChipSx — the no-fill outlined chip), so it reads as kin
 * to the signals pages' chips while saying what it is: a side of the
 * reading, not a call. Each family maps its sides to the label words
 * and the two hues (which end carries the "risk"/"rich" reading).
 */
import { Chip, useTheme } from "@mui/material";
import { actionChipSx } from "@/shared/components/signal-action";

interface Props {
  label: string;
  tone: "success" | "error";
  size?: "small" | "medium";
}

export default function ForecastSideChip({ label, tone, size = "small" }: Props) {
  const theme = useTheme();
  return (
    <Chip
      size={size}
      label={label}
      variant="outlined"
      sx={actionChipSx(tone, 100, theme, theme.palette[tone].main)}
    />
  );
}
