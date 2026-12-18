/**
 * SecClassificationNavBase — the classification nav's shared CHROME, the
 * base every tree-shape scope implementation (./scope*.tsx) wraps:
 *
 *   outer Stack border → Scope row → Selection row → Exchange rows
 *   (normal two-row primary/cross-border, the venue row of the options /
 *   futures shapes, or the treeless scope's LOCKED row) → `preRows` →
 *   {children} — the scope's tree body (trees + L3 + navRows + below).
 *
 * Split out of SecClassificationNav.tsx (2026-12-15 scope split,
 * user-directed "all scopes are in shared dir … a base nav component is to
 * be inherited and diff scope implementations are to be done"); the chrome
 * JSX moved here VERBATIM from the entry's two render skeletons (the main
 * one and the treeless early return — both had the identical outer Stack).
 * Everything it renders is read off the ONE derived object (./navDerived).
 */
import { useState, type ReactNode } from "react";
import { Box, Chip, Stack, Typography } from "@mui/material";
import {
  EXCHANGE_OPTIONS,
  PRIMARY_EXCHANGE_OPTIONS,
  SECONDARY_EXCHANGE_OPTIONS,
} from "@/shared/utils/classify";
import { ChipRow } from "./ChipRow";
import {
  FUTURES_EXCHANGE_OPTIONS,
  OPTIONS_EXCHANGE_OPTIONS,
} from "./navScope";
import type { NavDerived } from "./navDerived";

export default function SecClassificationNavBase({
  d,
  children,
}: {
  d: NavDerived;
  children?: ReactNode;
}) {
  // Cross-Border exchange row (HK / Overseas) — hidden by default. The user
  // expands it via the ▼ triangle next to the "Exchange" label. Cross-border
  // securities are excluded from the default "All (primary)" filter, so this
  // row is opt-in.
  const [showCrossBorder, setShowCrossBorder] = useState(false);

  return (
    <Stack
      spacing={d.rowSpacing}
      sx={{
        p: 1.5,
        mb: 2,
        bgcolor: "background.paper",
        border: "1px solid",
        borderColor: "divider",
        borderRadius: 1.5,
        ...d.sx,
      }}
    >
      {/* SCOPE row — which universe the nav navigates (the shell's sec-type
          group is #1; pages append their own). Hidden when the page offers
          a single option; hosts the tree-loading spinner at its end. */}
      {d.scopeRow}

      {/* MODE row — the page's mode groups on their own row (2026-12-17,
          user-directed "the mode should be in a diff row rather than on
          the same row as scope"). Hosts the tree-loading spinner when the
          Scope row is hidden. */}
      {d.modeRow}

      {/* SELECTION row — the selection grain (Single / Pair / Multi).
          Hidden when only single is offered. */}
      {d.selectionRow}

      {/* Exchange filter (suppressed by the scope option's hideExchange —
          a yield curve / a corpus row has no listing venue).
            · treeless ("none") — the LOCKED row: every exchange chip
              rendered selected (filled) WITHOUT a click handler, so the
              scope reads "all exchanges in scope, nothing can be
              unticked" (the `all` sec_type's market-wide read). The full
              EXCHANGE_OPTIONS list (incl. cross-border) shows in one row —
              the ▼ toggle is meaningless when nothing can be unticked.
            · otherwise — TWO rows mirroring the DB-derived
              `is_primary_exchange` flag (see classify.ts):
                Row 1 (primary, is_primary_exchange=TRUE):  All (primary) / SSE / SZSE / BSE
                Row 2 (cross-border, is_primary_exchange=FALSE): HK / Overseas  [hidden by default]
              Row 2 is hidden by default — click the ▼ triangle next to
              "Exchange" to expand. Indented under row 1 to indicate
              hierarchy. Both rows drive the same single `exchange` filter
              state. "All (primary)" is the DEFAULT (value="PRIMARY") —
              matches SS/STAR/SZ/GEM/BJ, excluding cross-border so
              HK/Overseas securities are opt-in. The options / futures /
              exchange-only shapes swap row 1's list for their own venues. */}
      {d.showExchange && !d.hideExchange && (d.isTreeless ? (
        <ChipRow label="Exchange" chipSize={d.chipSize}>
          {EXCHANGE_OPTIONS.map((opt) => (
            <Chip
              key={opt.label}
              label={opt.label}
              size={d.chipSize}
              color="primary"
              variant="filled"
              sx={{ fontSize: d.chipFontSize, cursor: "default" }}
            />
          ))}
          {!d.scopeRowShown && !d.modeRowShown && !d.selectionRowShown && d.loadingSpinner}
          <Typography variant="caption" color="text.secondary" sx={{ fontSize: d.chipFontSize }}>
            all exchanges in scope — locked
          </Typography>
        </ChipRow>
      ) : (
        <>
          <ChipRow
            label="Exchange"
            chipSize={d.chipSize}
            labelAdornment={
              !d.isOptionsTree && !d.isFuturesTree && !d.isExchangeOnly ? (
                <Box
                  component="span"
                  onClick={() => setShowCrossBorder((v) => !v)}
                  title={showCrossBorder ? "Hide cross-border exchanges" : "Show cross-border exchanges (HK / Overseas)"}
                  sx={{
                    cursor: "pointer",
                    ml: 0.25,
                    fontSize: d.chipSize === "small" ? "0.6rem" : "0.7rem",
                    lineHeight: 1,
                    userSelect: "none",
                    color: "text.secondary",
                    display: "inline-flex",
                    alignItems: "center",
                  }}
                >
                  {showCrossBorder ? "▼" : "▶"}
                </Box>
              ) : undefined
            }
          >
            {(d.isOptionsTree
              ? (d.exchangeOptions ?? OPTIONS_EXCHANGE_OPTIONS)
              : d.isFuturesTree
                ? (d.exchangeOptions ?? FUTURES_EXCHANGE_OPTIONS)
                : d.isExchangeOnly && d.exchangeOptions
                  ? d.exchangeOptions
                  : PRIMARY_EXCHANGE_OPTIONS
            ).map((opt) => (
              <Chip
                key={opt.label}
                label={opt.label}
                size={d.chipSize}
                color={d.exchange === opt.value ? "primary" : "default"}
                variant={d.exchange === opt.value ? "filled" : "outlined"}
                onClick={() => d.onExchangeChange(opt.value)}
                sx={{ fontSize: d.chipFontSize }}
              />
            ))}
            {/* Inline loading spinner — shown while the classification tree
                is (re)fetched (initial mount or exchange change) when no
                toggle row hosts it. Pushed to the right end of the row. */}
            {!d.scopeRowShown && !d.modeRowShown && !d.selectionRowShown && d.loadingSpinner}
          </ChipRow>
          {showCrossBorder && !d.isOptionsTree && !d.isFuturesTree && !d.isExchangeOnly && (
            <Box sx={{ pl: 3.5 }}>
              <ChipRow label="Cross-Border" chipSize={d.chipSize}>
                {SECONDARY_EXCHANGE_OPTIONS.map((opt) => (
                  <Chip
                    key={opt.label}
                    label={opt.label}
                    size={d.chipSize}
                    color={d.exchange === opt.value ? "primary" : "default"}
                    variant={d.exchange === opt.value ? "filled" : "outlined"}
                    onClick={() => d.onExchangeChange(opt.value)}
                    sx={{ fontSize: d.chipFontSize }}
                  />
                ))}
              </ChipRow>
            </Box>
          )}
        </>
      ))}

      {/* Page rows above the tree body (the Portfolio page's Category row) —
          part of the cascade, below the toggle rows and above the
          Sector/Strategy columns. */}
      {d.preRows}

      {/* The scope's tree body — the classification columns, the L3 row,
          the page's navRows and the below-navRows expansion (Similar
          Indices), composed by the matching ./scope*.tsx implementation. */}
      {children}
    </Stack>
  );
}
