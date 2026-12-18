/**
 * scopeFullTree — the classification nav's FULL tree shape (the default):
 * the Sector → Industry / Strategy → Theme drill-down columns, the L3
 * security-level row, the page's navRows, and the Similar-Indices
 * expansion beneath one picked index. The implementation the OTHER scopes
 * derive from — every piece comes from the shared derivation
 * (./navDerived) and the shared chrome (./SecClassificationNavBase).
 */
import { Box } from "@mui/material";
import SecClassificationNavBase from "./SecClassificationNavBase";
import SimilarIndicesList from "./SimilarIndicesList";
import type { NavDerived } from "./navDerived";

export default function ScopeFullTree({ d }: { d: NavDerived }) {
  return (
    <SecClassificationNavBase d={d}>
      {/* Classification columns — Sector → Industry beside Strategy →
          Theme (the RIGHT column drops out when the tree has none). */}
      {d.treesBlock}
      {/* L3 security-level chips */}
      {d.renderItems()}
      {/* Page rows rendered inside the nav (after the L3 row) — a page's
          scope-specific picker rows (e.g. Hedge Pairs' yield leg) live
          here instead of above the nav. */}
      {d.navRows}
      {/* Similar Indices — expandable top-5 by mutual shared composition
          weight, shown beneath the Index chips when one index is selected.
          Constrained to the LEFT column width so it sits under the
          Sector/Industry nav (not spanning the full two-column layout). */}
      {d.similarCode && (
        <Box sx={{ alignSelf: "stretch", maxWidth: { md: "50%" } }}>
          <SimilarIndicesList
            code={d.similarCode}
            chipSize={d.chipSize}
            chipFontSize={d.chipFontSize}
            onSelectedCode={d.handleSimilarSelect}
            isItemAllowed={d.isItemAllowed}
            disabledReason={d.itemDisabledReason}
          />
        </Box>
      )}
    </SecClassificationNavBase>
  );
}
