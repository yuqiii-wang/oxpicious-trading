/** The page's nav section — the classification nav carrying its SCOPE row
 *  (2026-11-30: the sec-type toggle moved OUT of the page strip INTO the
 *  nav) + the search / refresh strip and the subjects caption. */
import { Alert, Box, Typography } from "@mui/material";
import CodeSearchBar from "@/components/CodeSearchBar";
import RefreshButton from "@/components/RefreshButton";
import SecClassificationNav from "@/shared/components/sec-classification/SecClassificationNav";
import {
  SEC_TYPE_LABELS,
  SEC_TYPE_SHAPE,
  itemKindFor,
  type NavScopeGroup,
} from "@/shared/components/sec-classification/navScope";
import { SUMMARY_SEC_TYPES } from "../../constants";
import type { SummarySubjects } from "../useSummarySubjects";

export default function SummaryNavSection({
  subjects,
}: {
  /** The useSummarySubjects bag — nav, tags, mutators, caption. */
  subjects: SummarySubjects;
}) {
  const { nav } = subjects;
  // The Scope row's single group: All | Industry | Index | ETF | Stock.
  // onChange is the PAGE WRAPPER (handleSecTypeChange) — it wipes the
  // subject list and the seed ref; nav.setSecType alone would leave the
  // old universe's subjects in the list until the new trees land, and a
  // Generate in that window would send `scopes` with the new secType and
  // the old codes.
  const secTypeGroup: NavScopeGroup = {
    key: "secType",
    options: SUMMARY_SEC_TYPES.map((t) => ({
      value: t,
      label: SEC_TYPE_LABELS[t],
      tree: SEC_TYPE_SHAPE[t].tree,
      hideExchange: SEC_TYPE_SHAPE[t].hideExchange,
    })),
    value: nav.secType,
    onChange: subjects.handleSecTypeChange,
  };
  return (
    <>
      {/* ---- Search / refresh strip (the scope toggle lives in the nav's
           Scope row above) ---- */}
      <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, flexWrap: "wrap", mb: 1 }}>
        {nav.secType !== "all" && (
          <CodeSearchBar
            activeCode={nav.searchCode}
            onSearch={subjects.handleSubjectSearch}
            onClear={nav.handleClearSearch}
            placeholder={
              nav.secType === "industry"
                ? "Industry id (e.g. BANKS) — find & tag"
                : nav.secType === "etf"
                  ? "ETF code (e.g. 510050) — find & tag"
                  : nav.secType === "stock"
                    ? "Stock code (e.g. 600000) — find & tag"
                    : "Index code (e.g. 000300) — find & tag"
            }
          />
        )}
        <RefreshButton
          onClick={nav.refresh}
          loading={nav.loading}
          label="Refresh"
          tooltip="Refresh classification trees (bypass cache)"
        />
        <Typography variant="caption" color="text.secondary" sx={{ ml: "auto" }}>
          Subjects: {subjects.subjectsLabel}
        </Typography>
      </Box>

      {/* ---- Classification nav ("all" = the locked exchange-only row;
           otherwise the L3 row is MULTI-SELECT over items only (pick
           "items") — every tick lands in the Scopes panel's subject tags,
           while the L2 chips stay a single-select browse context). ---- */}
      <SecClassificationNav
        scope={[secTypeGroup]}
        selection="multi"
        pick="items"
        sectors={nav.sectors}
        sectorId={nav.sectorId}
        industrySlug={nav.industrySlug}
        exchange={nav.exchange}
        onSectorChange={nav.handleSectorChange}
        onIndustryChange={nav.handleIndustryChange}
        onExchangeChange={nav.handleExchangeChange}
        strategies={nav.strategies}
        strategyId={nav.strategyId}
        themeSlug={nav.themeSlug}
        onStrategyChange={nav.handleStrategyChange}
        onThemeChange={nav.handleThemeChange}
        itemKind={itemKindFor(nav.secType)}
        selectedItemCodes={subjects.subjectCodes}
        onMultiItemSelected={subjects.setSubjectCodes}
        loading={nav.loading}
      />
      {nav.error && (
        <Alert severity="error" variant="filled" sx={{ mb: 2 }}>
          Failed to load classification: {nav.error}
        </Alert>
      )}
    </>
  );
}
