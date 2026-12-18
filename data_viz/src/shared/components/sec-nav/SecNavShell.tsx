/**
 * SecNavShell — shared layout for analysis pages built on useSecNav.
 *
 * Provides the common page structure every analysis item needs:
 *   1. Header — back button (only when `backPath` is given) + title +
 *      subtitle (active sector/industry label) + controls row (CodeSearchBar
 *      · Refresh · extras — the sec_type toggle moved INTO the nav's Scope
 *      row, 2026-11-30)
 *   2. SecClassificationNav — opening with its Scope row (sec type + page
 *      scope groups) and Selection row (the selection grain), then the
 *      two-level cascade (L1 sector → L2 industry) + parallel strategy
 *      column + exchange filter row + L3 security chips, fully wired from
 *      the SecNavState returned by useSecNav (the "all" sec_type renders it
 *      as the locked exchange row, the "debt" sec_type as the yield-curve
 *      tree without an exchange row; a page code scope — useSecNav's
 *      isCodeAllowed — disables the out-of-scope L3 chips and its search
 *      refusals surface as a warning alert)
 *   3. Loading spinner + load/search error alert
 *   4. Content area — the page-specific panels/charts
 *
 * Usage:
 *   const nav = useSecNav({ themesSources: THEMES_SOURCES, ... });
 *   return (
 *     <SecNavShell nav={nav} title="MA-Spread" backPath="/analysis/commons"
 *       subtitle={`${nav.headerLabel} — ...`} secTypes={["etf", "index", "stock"]}>
 *       ...page-specific content...
 *     </SecNavShell>
 *   );
 */
import type { ReactNode } from "react";
import { Alert, Box, CircularProgress, IconButton, Typography } from "@mui/material";
import { ArrowBack } from "@mui/icons-material";
import { useNavigate } from "react-router-dom";
import CodeSearchBar from "@/components/CodeSearchBar";
import RefreshButton from "@/components/RefreshButton";
import SecClassificationNav from "@/shared/components/sec-classification/SecClassificationNav";
import type { PairNavEntry } from "@/shared/components/sec-classification/navDerived";
import type { NavNodeGate } from "@/shared/components/sec-classification/navGate";
import {
  SEC_TYPE_LABELS,
  SEC_TYPE_SHAPE,
  itemKindFor,
  type NavItemKind,
  type NavScopeGroup,
  type NavSelection,
} from "@/shared/components/sec-classification/navScope";
import type { SecNavSecType, SecNavState } from "./types";

interface SecNavShellProps {
  nav: SecNavState;
  title: string;
  /** Page subtitle — usually starts with `${nav.headerLabel} — ...`. */
  subtitle: ReactNode;
  /** Back-arrow target. Omit on a page that IS a top-level destination (a
   *  DataViz tab — nothing to go back to): the header renders no arrow. */
  backPath?: string;
  /** aria-label for the back IconButton. Default: "back". */
  backLabel?: string;
  /** Sec types shown in the nav's Scope row. Omit for single-sec-type
   *  pages (the row hides — one option — but the tree shape still derives
   *  from the active sec type). */
  secTypes?: SecNavSecType[];
  /** Disable the Scope row's sec-type buttons (pages locked to one
   *  sec_type). Default false. */
  disableToggle?: boolean;
  /** Show the CodeSearchBar. Default true. */
  showSearch?: boolean;
  /** Disable the CodeSearchBar (pages whose selection model has no search). Default false. */
  disableSearch?: boolean;
  /** Custom search placeholder; default derived from the active sec_type. */
  searchPlaceholder?: string;
  /** Show the RefreshButton. Default true. */
  showRefresh?: boolean;
  refreshTooltip?: string;
  /** Page-specific controls appended to the header controls row. */
  headerExtra?: ReactNode;
  /** Page rows rendered INSIDE the classification nav, after the L3 row
   *  (SecClassificationNav's navRows — e.g. the debt scope's Tenor
   *  next-level filter). Undefined = no extra rows. */
  navRows?: ReactNode;
  /** Page rows rendered INSIDE the classification nav ABOVE the
   *  Sector/Strategy trees (SecClassificationNav's preRows — e.g. the
   *  Portfolio page's Category row of the cascade). Undefined = none. */
  preRows?: ReactNode;
  /** Replace the default single-select SecClassificationNav with a custom
   *  navigator (e.g. SecClassificationNavMulti for multi-select pages). The
   *  custom node receives no props — wire it from the page's own state. */
  navSlot?: ReactNode;
  /** Error alert reads "Failed to load {errorPrefix}: {error}". Default "data". */
  errorPrefix?: string;
  /** Keep page content mounted (no spinner swap) while the nav reloads. Default true. */
  hideContentWhileLoading?: boolean;
  /** Opt-in unscoped "All (N)" filter mode forwarded to SecClassificationNav:
   *  skips useNavDefaults and renders the L1 "All (N)" tags. Default false. */
  allowAll?: boolean;
  /** Skip useNavDefaults without showing the L1 "All (N)" tags (e.g. Margin
   *  Trends opens on an industry-wide view with L3 left on "All"). Default false. */
  skipDefaults?: boolean;
  /** Additional scope toggle groups rendered in the nav's Scope row (e.g.
   *  Margin Trends' Index | ETF | Industry | Exchange attribution group).
   *  When secTypes has ≤ 1 option, these replace the single-option secType
   *  group so there is no redundant 1-button toggle. */
  extraScopeGroups?: readonly NavScopeGroup[];
  /** Additional MODE toggle groups rendered on the nav's own MODE row
   *  BELOW the Scope row (2026-12-17, user-directed "the mode should be in
   *  a diff row rather than on the same row as scope" — e.g. Market
   *  Crowdedness's 大盘 | 中小盘). A mode switches what the page renders,
   *  never which tree loads. */
  extraModeGroups?: readonly NavScopeGroup[];
  /** Custom Exchange row options forwarded to SecClassificationNav (e.g.
   *  MARGIN_EXCHANGE_OPTIONS for exchange-only or custom venue lists). */
  exchangeOptions?: ReadonlyArray<{ value: string; label: string }>;
  /** Override the L3 row kind derived from nav.secType (`null` hides the L3
   *  row; `undefined` uses itemKindFor(nav.secType)). */
  itemKind?: NavItemKind | null;
  // ---- Selection grain + PAIR channel + PICK GATE passthrough (2026-12-17,
  //      the Market Crowdedness page's 中小盘 pair mode; every prop optional
  //      and defaulting to today's single-grain behavior) ----
  /** The nav's selection grain (SecClassificationNav's `selection`).
   *  Undefined = "single". The Selection row itself renders only when
   *  `selectionOptions` lists more than one grain. */
  selection?: NavSelection;
  /** Which grains the page offers (the Selection row's options). */
  selectionOptions?: readonly NavSelection[];
  /** Selection change (controlled; only with `selection`). */
  onSelectionChange?: (s: NavSelection) => void;
  /** The controlled PAIR pick list — pick order, oldest first (see
   *  PairNavEntry). Only meaningful while `selection` is "pair". */
  pairEntries?: PairNavEntry[];
  /** Pair pick change (controlled). */
  onPairEntriesChange?: (entries: PairNavEntry[]) => void;
  /** The node-level PICK GATE (SecClassificationNav's `isNodeAllowed`):
   *  a refused L1/L2 chip renders DISABLED with `disabledReason` as its
   *  tooltip; refusal propagates bottom-up to the parent chip. */
  isNodeAllowed?: NavNodeGate;
  /** The gate-refused chip's tooltip (default: nav.codeRefusedMessage, the
   *  shell's existing behavior for the L3 item gate). */
  disabledReason?: string;
  children: ReactNode;
}

function searchPlaceholderFor(secType: SecNavSecType): string {
  return secType === "etf"
    ? "ETF code (e.g. 510050)"
    : secType === "index"
      ? "Index code (e.g. 000300)"
      : secType === "industry"
        ? "Industry code (e.g. BANKS)"
        : secType === "all"
          ? "No search in the All scope"
          : secType === "debt"
            ? "Curve code (e.g. cgb / mtn_aaa)"
          : secType === "macro"
            ? "Macro series (e.g. SPX / ust / GC / omo_rate)"
            : secType === "entity"
              ? "Holder name (e.g. 汇金)"
              : secType === "options"
                ? "Underlying code (e.g. 159919 / 510050 / 000300)"
                : secType === "futures"
                  ? "Futures product (e.g. IF / IC / T / CN / MCA)"
                  : secType === "margin"
                    ? "Code or industry (e.g. 000300 / 510300 / 银行)"
                    : secType === "exchange"
                      ? "Exchange (SSE 上交所 / SZSE 深交所)"
                      : "Stock code (e.g. 600000)";
}

export default function SecNavShell({
  nav,
  title,
  subtitle,
  backPath,
  backLabel = "back",
  secTypes,
  disableToggle = false,
  showSearch = true,
  disableSearch = false,
  searchPlaceholder,
  showRefresh = true,
  refreshTooltip,
  headerExtra,
  navRows,
  preRows,
  navSlot,
  errorPrefix = "data",
  hideContentWhileLoading = true,
  allowAll = false,
  skipDefaults = false,
  extraScopeGroups,
  extraModeGroups,
  exchangeOptions,
  itemKind,
  selection,
  selectionOptions,
  onSelectionChange,
  pairEntries,
  onPairEntriesChange,
  isNodeAllowed,
  disabledReason,
  children,
}: SecNavShellProps) {
  const navigate = useNavigate();

  // The sec-type Scope group — group #1 of the nav's Scope row (2026-11-30
  // consolidation: the sec-type toggle moved OUT of the header INTO the
  // nav). Always built, even for single-sec-type pages: the row hides when
  // it lists one option, but its active option still decides the tree
  // shape + exchange visibility (the locked "all" row, the debt curve tree
  // without an exchange row …).
  const secTypeScopeGroup: NavScopeGroup = {
    key: "secType",
    options: (secTypes && secTypes.length > 0 ? secTypes : [nav.secType]).map(
      (t) => ({
        value: t,
        label: SEC_TYPE_LABELS[t],
        tree: SEC_TYPE_SHAPE[t].tree,
        hideExchange: SEC_TYPE_SHAPE[t].hideExchange,
      }),
    ),
    value: nav.secType,
    onChange: nav.setSecType,
    disabled: disableToggle,
  };
  const hasMultiSecTypes = secTypes !== undefined && secTypes.length > 1;
  const scopeGroups: readonly NavScopeGroup[] =
    extraScopeGroups && extraScopeGroups.length > 0
      ? hasMultiSecTypes
        ? [secTypeScopeGroup, ...extraScopeGroups]
        : extraScopeGroups
      : [secTypeScopeGroup];
  const effectiveItemKind =
    itemKind === undefined ? itemKindFor(nav.secType) : (itemKind ?? undefined);

  return (
    <Box>
      {/* ---- Header ---- */}
      <Box
        sx={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "flex-start",
          gap: 2,
          flexWrap: "wrap",
        }}
      >
        <Box>
          <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
            {backPath && (
              <IconButton onClick={() => navigate(backPath)} size="small" aria-label={backLabel}>
                <ArrowBack />
              </IconButton>
            )}
            <Typography variant="h5" sx={{ fontWeight: 700 }}>
              {title}
            </Typography>
          </Box>
          <Typography variant="body2" color="text.secondary">
            {subtitle}
          </Typography>
        </Box>
        <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap" }}>
          {showSearch && nav.secType !== "all" && (
            <CodeSearchBar
              activeCode={nav.searchCode}
              onSearch={nav.handleSearch}
              onClear={nav.handleClearSearch}
              placeholder={searchPlaceholder ?? searchPlaceholderFor(nav.secType)}
              disabled={disableSearch}
            />
          )}
          {showRefresh && (
            <RefreshButton
              onClick={nav.refresh}
              loading={nav.loading}
              label="Refresh"
              tooltip={refreshTooltip ?? "Refresh classification trees (bypass cache)"}
            />
          )}
          {headerExtra}
        </Box>
      </Box>

      {/* ---- Classification Nav (or a page-provided custom navigator).
           The sec-type Scope group rides inside the nav (its first row);
           "all" renders the locked exchange-only nav (no tree/L3), "debt"
           the yield-curve tree without an exchange row, "text" the corpus
           tree. ---- */}
      {navSlot ?? (
        <SecClassificationNav
          scope={scopeGroups}
          modeGroups={extraModeGroups}
          exchangeOptions={exchangeOptions}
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
          itemKind={effectiveItemKind}
          selectedItemCode={nav.searchCode}
          onItemSelected={nav.onItemSelected}
          onClearItemSelection={nav.onClearItemSelection}
          isItemAllowed={nav.isCodeAllowed}
          itemDisabledReason={disabledReason ?? nav.codeRefusedMessage}
          selection={selection}
          selectionOptions={selectionOptions}
          onSelectionChange={onSelectionChange}
          pairEntries={pairEntries}
          onPairEntriesChange={onPairEntriesChange}
          isNodeAllowed={isNodeAllowed}
          navRows={navRows}
          preRows={preRows}
          allowAll={allowAll}
          skipDefaults={skipDefaults}
          loading={nav.loading}
        />
      )}

      {/* ---- Loading / error ---- */}
      {nav.loading && hideContentWhileLoading && (
        <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
          <CircularProgress size={32} />
        </Box>
      )}
      {nav.error && (
        <Alert severity="error" variant="filled" sx={{ mb: 2 }}>
          Failed to load {errorPrefix}: {nav.error}
        </Alert>
      )}
      {/* A search / jump the page's code scope refused — unlike a load
          error, the current pick and the page content stand. */}
      {nav.refusal && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          {nav.refusal}
        </Alert>
      )}

      {/* ---- Page content ---- */}
      {!nav.error && (!nav.loading || !hideContentWhileLoading) && children}
    </Box>
  );
}
