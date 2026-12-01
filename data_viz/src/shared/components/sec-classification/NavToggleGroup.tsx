/**
 * NavToggleGroup — the shared exclusive toggle of the classification nav's
 * Scope / Mode rows (2026-11-30 consolidation; replaces the page-level
 * ToggleButtonGroups that used to sit in the shell header, above the nav in
 * `navSlot`, or in the page body).
 *
 * Sizing is deliberately SLIGHTLY LARGER than the nav's classification
 * chips (24px / 0.7rem): height 28px, font 0.8rem, weight 600 — these
 * buttons switch the whole nav's universe or selection grain, so they read
 * one step above the chips they control.
 */
import type { ReactNode } from "react";
import { ToggleButton, ToggleButtonGroup } from "@mui/material";

export interface NavToggleOption<T extends string = string> {
  value: T;
  label: ReactNode;
  /** Disable this one button (greyed with its tooltip/aria kept). */
  disabled?: boolean;
}

interface Props<T extends string> {
  value: T | null;
  options: readonly NavToggleOption<T>[];
  onChange: (next: T) => void;
  /** Disable every button (a locked scope). */
  disabled?: boolean;
  ariaLabel?: string;
}

export default function NavToggleGroup<T extends string>({
  value,
  options,
  onChange,
  disabled = false,
  ariaLabel,
}: Props<T>) {
  return (
    <ToggleButtonGroup
      value={value}
      exclusive
      size="small"
      disabled={disabled}
      aria-label={ariaLabel}
      onChange={(_, v) => {
        if (v !== null) onChange(v);
      }}
      sx={{ display: "inline-flex", flexWrap: "wrap" }}
    >
      {options.map((o) => (
        <ToggleButton
          key={o.value}
          value={o.value}
          disabled={disabled || o.disabled}
          sx={{
            px: 1.25,
            py: 0.25,
            minHeight: 28,
            fontSize: "0.8rem",
            fontWeight: 600,
            textTransform: "none",
            borderRadius: "6px !important", // keep the rounded ends when grouped
          }}
        >
          {o.label}
        </ToggleButton>
      ))}
    </ToggleButtonGroup>
  );
}
