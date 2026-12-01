/**
 * SectionLabel — one sectioned panel's button-group title row (the
 * MaSpread arrangement's shared kit): the group's title in the panel's
 * caption style — highlighted when the section's buttons are toggled on
 * — plus the shared InfoMark; the mark opens the popover with the
 * group's description. Title and description live in static.docs, keyed
 * by the caller's `docId` (e.g. `ui.ma-spread.group.<id>`,
 * `ui.debt.group.<id>`).
 */
import { Box, Typography } from "@mui/material";
import { InfoMark } from "@/shared/components/description";
import { useDocs } from "@/shared/docs";

export interface SectionLabelProps {
  /** The group's static.docs id — picks the title and the popover
   *  description (docs.title / docs.text of the id). */
  docId: string;
  /** True when the section's buttons are toggled on — primary color +
   *  bold. */
  active?: boolean;
  /** Text appended after the title (e.g. " — loading…", " — click to
   *  switch"). */
  suffix?: string;
  /** Standalone caption above its grid (the pair sections) instead of a
   *  full-width cell inside one — bigger font, no active highlight use. */
  standalone?: boolean;
  /** Top margin for standalone captions (the EMA section sits below the
   *  Simple one). */
  mt?: number;
}

export function SectionLabel({
  docId,
  active = false,
  suffix,
  standalone = false,
  mt,
}: SectionLabelProps) {
  const docs = useDocs();
  const title = docs.title(docId);
  const description = docs.text(docId);

  return (
    <Box
      sx={{
        ...(standalone ? {} : { gridColumn: "1 / -1" }),
        ...(mt != null ? { mt } : {}),
        mb: 0.5,
      }}
    >
      <Typography
        variant="caption"
        component={standalone ? undefined : "span"}
        sx={{
          fontSize: standalone ? "0.7rem" : "0.65rem",
          display: standalone ? "block" : undefined,
          color: active ? "primary.main" : "text.secondary",
          fontWeight: active ? 700 : 400,
        }}
      >
        {title}
        {suffix}
        <InfoMark title={title} description={description} />
      </Typography>
    </Box>
  );
}
