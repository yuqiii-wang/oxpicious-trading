/**
 * SectionLabel — the MaSpread button-group title row: the shared
 * section-label kit bound to this page's doc namespace
 * (`ui.ma-spread.group.<id>`, seeded by
 * database/sql/static/docs/static/10_ui_ma_spread.sql) — this wrapper
 * only resolves the group id; the rendering lives in
 * @/shared/components/section-label.
 */
import { SectionLabel as SharedSectionLabel } from "@/shared/components/section-label/SectionLabel";
import type { MaSpreadGroupId } from "./groupDescriptions";

export function SectionLabel(props: {
  /** Which button group — picks the title and the popover description. */
  id: MaSpreadGroupId;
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
}) {
  return (
    <SharedSectionLabel
      docId={`ui.ma-spread.group.${props.id}`}
      active={props.active}
      suffix={props.suffix}
      standalone={props.standalone}
      mt={props.mt}
    />
  );
}
