/**
 * Entity analysis page (default export) — the holder registry seen from
 * the HOLDER: who the entities are, and where each one sits.
 *
 * Built on the shared analysis nav kit (@/shared/components/sec-nav):
 *   • SecNavShell — header (a partial-NAME search + Refresh + TWO filters)
 *     + SecClassificationNav with ONE scope (`entity`): L1 holder type → L2
 *     holder sub type + L3 entity chips. The tree is the registry's own
 *     classification (stats.sec_holders.type / sub_type, label_dim-decoded),
 *     every entity industry-primary, no exchange row — an entity holds on
 *     every venue.
 *       - "holds" — the tree keeps only the entities holding positions in
 *         at least N securities (the registry counts 4,498 single-security
 *         product accounts against 537 entities holding two or more,
 *         2026-12-06).
 *       - "in" — Stock | ETF, NO "All" (user-directed 2026-12-07 "do not
 *         aggregate stock and etf … two btns only stock vs etf"): the page
 *         is always scoped to ONE security type — the tree, the "N held"
 *         counts and the body alike never mix the two (股 shares and 份
 *         units do not sum). Each filter swap reloads
 *         the tree through the nav's refresh cycle (onInvalidateCache +
 *         refreshKey), whose effect reads the source of the render that
 *         carries the new filter.
 *   • Body: EntityCompositionBars — the picked entity's positions across
 *     the securities it holds, one stacked bar per quarter of the report
 *     dates (or per report date bare, the bars toggle), measured by
 *     ABSOLUTE size: the holding count, or that count times the close at
 *     the report date (never the holding ratio — it is missing wherever a
 *     report prints none and is a share of each security's own capital).
 *
 * Backed by /api/sec-holders/entity-tree (the nav tree) +
 * /api/sec-holders/entity (one entity's positions), both taking the scope.
 */
import { useMemo, useState } from "react";
import { Alert, Box, CircularProgress, Typography } from "@mui/material";
import {
  SecNavShell,
  useSecNav,
  entityNavSource,
} from "@/shared/components/sec-nav";
import NavToggleGroup from "@/shared/components/sec-classification/NavToggleGroup";
import type { NavToggleOption } from "@/shared/components/sec-classification/NavToggleGroup";
import { useDocs } from "@/shared/docs";
import {
  invalidateHolderEntitiesCache,
  type HolderEntityScope,
} from "@/lib/api-client";
import EntityCompositionBars from "./EntityCompositionBars";

/** The tree's "an entity must hold positions in at least N securities". */
type MinSecKey = "1" | "2" | "3" | "5" | "10";
const MIN_SEC_OPTIONS: ReadonlyArray<NavToggleOption<MinSecKey>> = [
  { value: "1", label: "All" },
  { value: "2", label: "≥2" },
  { value: "3", label: "≥3" },
  { value: "5", label: "≥5" },
  { value: "10", label: "≥10" },
];

/** The page's security-type scope: positions in stocks or in ETFs — the
 *  two types are never aggregated into one view (user-directed 2026-12-07). */
type ScopeKey = "stock" | "etf";
const SCOPE_OPTIONS: ReadonlyArray<NavToggleOption<ScopeKey>> = [
  { value: "stock", label: "Stock" },
  { value: "etf", label: "ETF" },
];

const SUBTITLE_FALLBACK =
  "Holder entities by their registry type / sub type — pick an entity (L3 chips) or search part of its name: its positions across the securities it holds load here, one stacked bar per quarter (or per report date, the bars toggle), measured by holding quantity or by quantity × the report-date close.";

export default function EntityPage() {
  // Shared nav: partial-name search + the registry's own classification
  // tree. The tree narrows with BOTH header filters; the reload rides the
  // nav's refresh cycle (onInvalidateCache + refreshKey), whose effect
  // reads the source of the render that carries the new filter.
  const [minSecKey, setMinSecKey] = useState<MinSecKey>("1");
  const [scopeKey, setScopeKey] = useState<ScopeKey>("stock");
  // the scope is always set — the two security types are never aggregated
  const scope: HolderEntityScope = scopeKey;
  const themesSources = useMemo(
    () => ({ entity: entityNavSource(Number(minSecKey), scope) }),
    [minSecKey, scope],
  );
  const nav = useSecNav({
    themesSources,
    defaultSecType: "entity",
    dataLabel: "holder registry",
    partialSearch: true,
    onInvalidateCache: () => invalidateHolderEntitiesCache(),
  });

  const handleMinSecChange = (next: MinSecKey) => {
    setMinSecKey(next);
    nav.refresh();
  };

  const handleScopeChange = (next: ScopeKey) => {
    setScopeKey(next);
    nav.refresh();
  };

  const docs = useDocs();
  const subtitle =
    docs.text("ui.entity.page", { label: nav.headerLabel }) || SUBTITLE_FALLBACK;

  return (
    <SecNavShell
      nav={nav}
      secTypes={["entity"]}
      title="Entity"
      backPath="/analysis/commons"
      backLabel="back to commons"
      subtitle={subtitle}
      refreshTooltip="Refresh the holder entities (bypass cache)"
      errorPrefix="Holder entities"
      headerExtra={
        <Box
          sx={{
            display: "flex",
            alignItems: "center",
            gap: 0.75,
            flexWrap: "wrap",
          }}
        >
          <Typography variant="caption" color="text.secondary">
            holds
          </Typography>
          <NavToggleGroup<MinSecKey>
            value={minSecKey}
            options={MIN_SEC_OPTIONS}
            onChange={handleMinSecChange}
            ariaLabel="securities an entity must hold"
          />
          <Typography
            variant="caption"
            color="text.secondary"
            sx={{ ml: 0.75 }}
          >
            in
          </Typography>
          <NavToggleGroup<ScopeKey>
            value={scopeKey}
            options={SCOPE_OPTIONS}
            onChange={handleScopeChange}
            ariaLabel="security type of the positions"
          />
          {nav.loading && <CircularProgress size={16} />}
        </Box>
      }
      // The body chart fetches its own data per entity — keep it mounted
      // (no spinner swap) while the nav tree reloads.
      hideContentWhileLoading={false}
    >
      {!nav.searchCode && (
        <Alert severity="info" icon={false}>
          Pick a holder entity from the classification nav above (L1 holder
          type → L2 sub type → the entity chips) or search part of its name
          — its positions across the {scopeKey === "etf" ? "ETFs" : "stocks"}
          it holds load here, one stacked bar per quarter (or per report
          date), sized by holding quantity or quantity × the report-date
          close.
        </Alert>
      )}
      {nav.searchCode && (
        <EntityCompositionBars key={nav.searchCode} holderId={nav.searchCode} scope={scope} />
      )}
    </SecNavShell>
  );
}
