/**
 * SecClassificationNav — shared two-column security classification navigator.
 *
 * SCOPE / SELECTION rows (2026-11-30 consolidation, user-directed "migrate
 * mode to scope, for mode it should be single/pair/multi selection"; the
 * grain row renamed mode → selection): the nav opens with a Scope row
 * (WHICH UNIVERSE — the shell's sec-type group plus page scope groups; each
 * option carries its tree shape, see ./navScope) and a Selection row (the
 * SELECTION GRAIN: Single / Pair / Multi); both rows hide when the page
 * offers a single option — except a page that opts in with `showSingleScope`
 * (its one scope stays on screen as a locked toggle). A page passing
 * neither gets the plain full-tree navigator.
 *
 * LEFT column:  L1 sector  → L2 industry  (is_industry_not_strategy=TRUE)
 * RIGHT column: L1 strategy → L2 theme    (is_industry_not_strategy=FALSE)
 *
 * The two columns are PARALLEL; their exclusivity follows the grain —
 * single keeps the classic mutual exclusion, pair and multi(pick "both")
 * let both columns contribute to one merged view.
 *
 * When `strategies` is omitted/empty, the RIGHT column is hidden and the
 * component renders as a single-column (sector/industry only) navigator.
 *
 * Style customization:
 *   - `sx`        — MUI sx prop for the outer Stack container
 *   - `chipSize`  — "small" | "medium" (default "small")
 *   - `density`   — "compact" | "comfortable" (controls row spacing)
 *   - `showExchange` — show/hide the exchange filter row (default true;
 *                 the scope option's `hideExchange` wins when set)
 *
 * Tree shapes (the scope option's `tree`):
 *   - "full"          — the drill-down navigator + exchange row + L3 items
 *   - "l1"            — the L1-aggregate variant (Sector / Strategy rows
 *                       only; ONE L1 pick in either column IS the leaf
 *                       scope through onSectorChange)
 *   - "text"          — the TEXT-CORPUS tree: chips count corpus rows
 *                       (articles / QA) per industry / theme; no exchange
 *                       row, no L3 row, and each L1 row leads with an
 *                       "All (N)" tag — the unscoped pick that clears both
 *                       columns and stays filled while neither holds an L1
 *                       pick (an L1 chip cannot be un-picked by re-clicking,
 *                       so without the tag the corpus scope could never
 *                       return to the unscoped view)
 *   - "exchange-only" — ONE Exchange row (the plotted entities ARE the
 *                       exchanges — Margin Trends), options overridable
 *                       via `exchangeOptions`
 *   - "none"          — tree-less: only the toggle rows (+ the locked
 *                       Exchange row when the scope wants it — the "all"
 *                       sec_type's market-wide read)
 *
 * THIRD PANEL (`corpusPanel`, text tree): the corpus classification (e.g.
 * the news origin cascade — NewsClassificationPanel) rendered inside the
 * nav BENEATH the Sector/Strategy trees — the trees are never folded
 * (2026-11-30, user-directed "do not fold sector nor strategy, but add
 * scope to do filter": the page's Scope row picks which classification
 * family does the filtering instead).
 *
 * THE PICK GATE (`isNodeAllowed` + the L3 shorthand `isItemAllowed`): a
 * refused node or item renders DISABLED with `itemDisabledReason` as its
 * tooltip (position-aware in the pair selection — `at.slot` is the leg the
 * click would fill). Disabling propagates bottom-up: when every button in a
 * sub-menu is disabled, its parent button renders DISABLED as well (L3 items
 * → L2 industry/theme → L1 sector/strategy).
 *
 * Split (2026-10-20, >900-line split): the labeled chip row lives in
 * ./ChipRow, the default-selection logic in ./useNavDefaults, the L3 item
 * collection in ./navItems, and the page-size/default tables in
 * ./constants — re-assembled here unchanged.
 */
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Box, Chip, CircularProgress, Pagination, Stack, Tooltip, Typography, type SxProps } from "@mui/material";
import type { SectorNode, StrategyNode } from "@shared/types";
import { PRIMARY_EXCHANGE_OPTIONS, SECONDARY_EXCHANGE_OPTIONS, EXCHANGE_OPTIONS } from "@/shared/utils/classify";
import SimilarIndicesList from "./SimilarIndicesList";
import { ChipRow } from "./ChipRow";
import { ITEMS_PAGE_SIZE } from "./constants";
import { collectActiveItems } from "./navItems";
import { useNavDefaults } from "./useNavDefaults";
import NavToggleGroup from "./NavToggleGroup";
import {
  FUTURES_EXCHANGE_OPTIONS,
  NAV_SELECTION_LABELS,
  OPTIONS_EXCHANGE_OPTIONS,
  scopeRowVisible,
  type NavItemKind,
  type NavSelection,
  type NavPick,
  type NavScopeGroup,
  type NavScopeOption,
  type NavTree,
} from "./navScope";
import {
  isIndustryEnabled,
  isItemEnabled,
  isSectorEnabled,
  pickAllowed,
  type NavGateAt,
  type NavNodeGate,
} from "./navGate";

// ---------------------------------------------------------------------------
// PAIR selection (opt-in — pages that pass selectionOptions with "pair" +
// the pair data channel render it)
// ---------------------------------------------------------------------------
/** One picked entry of the nav's PAIR selection — an L2 industry (LEFT
 *  column) or L2 theme (RIGHT column; both carry an industry_id) in pick
 *  order (oldest first). The grain caps the list at TWO: a 3rd pick
 *  auto-forgets the oldest entry. */
export interface PairNavEntry {
  industryId: string;
  label: string;
  /** The L2 slug of the picked chip (industry_slug / theme slug). */
  slug: string;
  /** TRUE when picked from the RIGHT (strategy → theme) column. */
  isStrategy: boolean;
}

// ---------------------------------------------------------------------------
// Props
// ---------------------------------------------------------------------------
interface Props {
  sectors: SectorNode[];
  sectorId: string | null;
  industrySlug: string | null;
  onSectorChange: (id: string | null) => void;
  onIndustryChange: (slug: string | null) => void;
  onExchangeChange: (ex: string | null) => void;

  /** Parallel strategy tree (RIGHT column). When omitted/empty, only the
   *  LEFT column (sector/industry) is rendered. */
  strategies?: StrategyNode[];
  strategyId?: string | null;
  themeSlug?: string | null;
  onStrategyChange?: (id: string | null) => void;
  onThemeChange?: (slug: string | null) => void;

  exchange: string | null;

  /** The multi selection's L2 pick state (selection "multi"): the ticked
   *  industry slugs. Single-select L2 state rides industrySlug/
   *  onIndustryChange. */
  selectedIndustrySlugs?: string[];
  onMultiIndustryChange?: (slugs: string[]) => void;

  /** Single-select ALL-chip override (optional). When provided, the L2
   *  rows' mass "All (N)" chips report the row's own L1 id through it
   *  (industry row → the active sector, theme row → the active strategy)
   *  INSTEAD of the default "clear the pick" null emission — the page
   *  interprets the All chip as the L1 aggregate scope. Nav-internal
   *  clears keep flowing through onIndustryChange/onThemeChange with
   *  null, so "clear" and "All" stay distinguishable. Pages that don't
   *  pass it keep the exact legacy behavior ("All" = clear). */
  onAllPick?: (l1Id: string) => void;

  /** Optional L3 security-level row. In the multi selection the L3 chips
   *  toggle membership in `selectedItemCodes` instead of replacing a single
   *  `selectedItemCode` ("All" clears — for pick "items" only the codes
   *  visible in this row). */
  itemKind?: NavItemKind;
  selectedItemCode?: string | null;
  onItemSelected?: (code: string) => void;
  onClearItemSelection?: () => void;

  /** The multi pick's L3 state (selection "multi"). */
  selectedItemCodes?: string[];
  onMultiItemSelected?: (codes: string[]) => void;

  // ---- Style customization ----
  /** MUI sx prop applied to the outer Stack container. */
  sx?: SxProps;
  /** Chip size for all classification chips. */
  chipSize?: "small" | "medium";
  /** Row spacing density. "compact" = 0.75, "comfortable" = 1.5. */
  density?: "compact" | "comfortable";
  /** Show/hide the exchange filter row (default true). Ignored in the
   *  sector (l1) scope — the L1 aggregate is exchange-independent, so the
   *  row never renders there. */
  showExchange?: boolean;

  /** The active selection grain (the Selection row's value; see
   *  NavSelection). Default "single". */
  selection?: NavSelection;

  /** The TEXT tree's third panel — the corpus classification (e.g. the
   *  news origin cascade: NewsClassificationPanel). When set (with a text
   *  scope active) the panel renders BENEATH the always-visible
   *  Sector/Strategy trees (never folded — 2026-11-30, user-directed "do
   *  not fold sector nor strategy"; the page's Scope row picks which
   *  classification family does the filtering). Ignored outside the text
   *  tree. */
  corpusPanel?: ReactNode;

  /** Opt-in ITEM GATE — the page's CODE SCOPE (useSecNav's isCodeAllowed;
   *  2026-11-29, user-directed "only broadmarket indexes are included,
   *  disable other index" on the Debt tab's debt-equity pages): when set,
   *  an L3 item chip whose code fails the predicate renders DISABLED with
   *  `itemDisabledReason` as its tooltip, and the chip click + the
   *  Similar-Indices jump refuse it (a refused similar index renders
   *  disabled too; the page's own searchCode / onItemSelected guard stays
   *  the page's). Unset = every item allowed — no other page changes. */
  isItemAllowed?: (code: string) => boolean;
  /** The disabled chip's tooltip (default: a generic "not available in
   *  this scope"). */
  itemDisabledReason?: string;

  /** When TRUE, shows a small inline spinner at the right end of the Exchange
   *  row to indicate the classification tree (sectors/strategies) is being
   *  (re)fetched — e.g. on initial mount or when the exchange filter changes.
   *  Consumers should drive this from their themes-fetch loading state. */
  loading?: boolean;

  /** When TRUE (default), the LEFT (industry) and RIGHT (strategy) columns
   *  are mutually exclusive — selecting in one clears the other. When FALSE,
   *  both columns can be selected simultaneously; L3 items show the union of
   *  both columns' selections. Used by pages that merge industry + strategy
   *  selections into one view (e.g. Market Beta). */
  mutuallyExclusive?: boolean;

  // ---- Scope / Selection rows (2026-11-30 consolidation — the new API) ----
  /** The nav's SCOPE row: one or more exclusive button groups describing
   *  WHICH UNIVERSE the nav navigates (the shell's sec-type group is #1;
   *  pages append their own). Each option carries the tree shape it loads
   *  and whether the Exchange row applies. The row renders only when the
   *  groups offer more than one option in total (hide-when-single). */
  scope?: readonly NavScopeGroup[];
  /** Render the Scope row even when it offers a SINGLE option — for a
   *  page whose scope IS one universe and says so (Trending Topics: News,
   *  2026-12-13). The lone option renders as the filled, selected toggle
   *  and is locked by construction (an exclusive group re-clicks to null,
   *  which the group ignores). Default false — the hide-when-single row
   *  every other page gets. */
  showSingleScope?: boolean;
  /** Which selections the page OFFERS — the Selection row renders only
   *  when this lists more than one (hide-when-single). The ACTIVE grain is
   *  the `selection` prop. */
  selectionOptions?: readonly NavSelection[];
  /** Selection change (controlled; only with `selection`). */
  onSelectionChange?: (s: NavSelection) => void;
  /** What a multi selection's pick accumulates: "both" = L2 nodes + L3
   *  items (the merged multi-select views), "items" = L3 items only while
   *  the L2 chips stay a single-select browse context (the AI Summary
   *  subject list). Default "items". */
  pick?: NavPick;
  /** Page rows rendered INSIDE the nav, after the L3 row (e.g. Hedge
   *  Pairs' yield-leg row) — so a scope/selection picker never has to live
   *  outside the nav again. */
  navRows?: ReactNode;
  /** Page rows rendered INSIDE the nav between the toggle rows (Scope /
   *  Selection / Exchange) and the classification trees — a page's own
   *  mid-level cascade row (e.g. the Portfolio page's Category row) that
   *  must sit ABOVE the Sector/Strategy columns, unlike `navRows` which
   *  renders after the L3 row. */
  preRows?: ReactNode;

  /** The PICK GATE — node level (L1/L2 chips; the position-aware general of
   *  `isItemAllowed`): a refused node renders DISABLED with
   *  `itemDisabledReason` as its tooltip and its click does nothing. In
   *  the pair selection `at.slot` is the pair leg the click would fill
   *  (0 = subject, 1 = benchmark). Disabling propagates bottom-up: an L2
   *  whose every L3 item is disabled, or an L1 whose every L2 child is
   *  disabled, renders DISABLED as well. */
  isNodeAllowed?: NavNodeGate;

  /** Exchange options for the `exchange-only` tree shape (default: the
   *  full primary list) — e.g. Margin Trends' two margin exchanges. */
  exchangeOptions?: ReadonlyArray<{ value: string; label: string }>;

  /** Opt-in unscoped "All" mode for full-tree filter pages (e.g. Strategy →
   *  Forecast): skips useNavDefaults so the nav opens with no sector/strategy/
   *  item pre-selected, renders the L1 "All (N)" tag at the head of both
   *  Sector and Strategy rows (filled while neither column holds a pick), and
   *  clicking "All" clears sector, industry, strategy, theme and item
   *  selection. Default false — existing pages keep their default-item seed. */
  allowAll?: boolean;
  /** Opt-in guard to skip useNavDefaults without enabling the L1 "All (N)"
   *  unscoped tags — for pages that manage their own industry-wide default
   *  with L3 left on "All" (e.g. Margin Trends). Default false. */
  skipDefaults?: boolean;

  // ---- PAIR data channel (active while the selection grain is "pair") ----
  /** The controlled pair list — pick order, oldest first (see PairNavEntry). */
  pairEntries?: PairNavEntry[];
  onPairEntriesChange?: (entries: PairNavEntry[]) => void;
}

// ---------------------------------------------------------------------------
// Main component
// ---------------------------------------------------------------------------
export default function SecClassificationNav({
  sectors,
  sectorId,
  industrySlug,
  onSectorChange,
  onIndustryChange,
  onExchangeChange,
  strategies,
  strategyId = null,
  themeSlug = null,
  onStrategyChange,
  onThemeChange,
  exchange,
  selectedIndustrySlugs = [],
  onMultiIndustryChange,
  onAllPick,
  itemKind,
  selectedItemCode = null,
  onItemSelected,
  onClearItemSelection,
  selectedItemCodes = [],
  onMultiItemSelected,
  sx,
  chipSize = "small",
  density = "compact",
  showExchange = true,
  selection,
  corpusPanel,
  isItemAllowed,
  itemDisabledReason = "Not available in this scope",
  loading = false,
  pairEntries = [],
  onPairEntriesChange,
  scope,
  showSingleScope = false,
  selectionOptions,
  onSelectionChange,
  pick,
  navRows,
  preRows,
  isNodeAllowed,
  exchangeOptions,
  allowAll = false,
  skipDefaults = false,
}: Props) {
  const hasStrategyColumn = !!strategies && strategies.length > 0;
  const activeSector = sectors.find((s) => s.sector_id === sectorId) ?? null;
  const activeStrategy = hasStrategyColumn
    ? (strategies!.find((s) => s.sector_id === strategyId) ?? null)
    : null;

  // --- Scope / Selection derivation (2026-11-30 consolidation) ---
  // The nav's shape comes from ONE descriptor: the `scope` groups' active
  // option decides the TREE shape + exchange visibility, `selection` the
  // SELECTION grain. A page passing neither gets the full tree in the
  // single grain with no toggle rows (e.g. the Opposite-Industry page's
  // fixed universe).
  //
  // MULTI-GROUP resolution (2026-12-08): the shape comes from the first
  // active option that DECLARES a tree — a page's earlier group may carry
  // toggles that INHERIT the active universe's shape instead of declaring
  // their own (the Sentiments pages' Market | Classified switch:
  // Classified means "the sec-type group's tree", so its News option's
  // text shape must win over the undeclared Classified chip). No
  // declaration anywhere → the first active option (undefined → "full").
  const activeScopeOptions = (scope ?? [])
    .map((g) => g.options.find((o) => o.value === g.value) ?? null)
    .filter((o): o is NavScopeOption => o !== null);
  const activeScopeOption =
    activeScopeOptions.find((o) => o.tree !== undefined) ??
    activeScopeOptions[0] ??
    null;

  // TREE shape.
  const navTree: NavTree = activeScopeOption?.tree ?? "full";
  const isTreeless = navTree === "none";
  const isExchangeOnly = navTree === "exchange-only";
  const isOptionsTree = navTree === "options";
  const isFuturesTree = navTree === "futures";
  const isL1Tree = navTree === "l1";
  const isTextTree = navTree === "text";
  // Exchange row visibility (a yield curve / a corpus row has no listing
  // venue).
  const hideExchange = activeScopeOption?.hideExchange ?? false;

  // SELECTION grain + what a multi pick accumulates.
  const navSelection: NavSelection = selection ?? "single";
  const navPick: NavPick = pick ?? "items";
  const isPair = navSelection === "pair";
  const isNodesMulti = navSelection === "multi" && navPick === "both";
  const isItemsMulti = navSelection === "multi";
  const columnsExclusive =
    navSelection === "single" ||
    (navSelection === "multi" && navPick === "items");
  const allIndustryChipsOn = isNodesMulti;

  // THE PICK GATE — one predicate for every click (L1/L2 nodes + L3 items;
  // see navGate). Bottom-up propagation disables any parent whose sub-menu
  // buttons are all disabled. An unset gate admits everything.
  const gate = useMemo(
    () => pickAllowed(isItemAllowed, isNodeAllowed),
    [isItemAllowed, isNodeAllowed],
  );
  const hasL2Menu = !isL1Tree && !isOptionsTree && !isFuturesTree;
  const hasL3Items = (navTree === "full" || isOptionsTree || isFuturesTree) && !!itemKind;
  const itemGated = isItemAllowed !== undefined;
  const pairSlot = isPair ? pairEntries.length : 0;
  const gateAt: NavGateAt = useMemo(
    () => ({ selection: navSelection, slot: pairSlot }),
    [navSelection, pairSlot],
  );

  // --- L1-aggregate tree (ex the sector scope) ---
  // ONE scope channel: the picked L1 id resolves against the strategy tree
  // first — the unified classification id space means only one tree can
  // match, so the column holding the scope follows from the id itself.
  const scopeIsStrategy =
    isL1Tree && !!sectorId &&
    (strategies?.some((s) => s.sector_id === sectorId) ?? false);
  // The strategy column's active chip: the picked scope id in the sector
  // scope (null when the scope lives in the sector tree), the classic
  // channel in the full tree.
  const strategyActiveId = isL1Tree
    ? (scopeIsStrategy ? sectorId : null)
    : strategyId;

  const activeColumn = sectorId ? "industry" : (strategyId ? "strategy" : "industry");
  const rowSpacing = density === "compact" ? 0.75 : 1.5;
  const chipFontSize = chipSize === "small" ? "0.7rem" : "0.8rem";

  // --- The nav's toggle rows (Scope above Selection; both hide when the
  //     page offers a single option). The tree-loading spinner lives at the
  //     end of the first visible toggle row — never a silent reload. ---
  const loadingSpinner = loading ? (
    <Box sx={{ display: "inline-flex", alignItems: "center", ml: "auto", pl: 1 }}>
      <CircularProgress size={14} sx={{ color: "text.secondary" }} />
    </Box>
  ) : null;
  const scopeRowShown = scope !== undefined
    && (showSingleScope || scopeRowVisible(scope));
  const scopeRow = scopeRowShown ? (
    <ChipRow label="Scope" chipSize={chipSize} endAdornment={loadingSpinner}>
      {scope!.map((g) => (
        <NavToggleGroup
          key={g.key}
          value={g.value}
          options={g.options}
          onChange={g.onChange}
          disabled={g.disabled}
          ariaLabel={`scope ${g.key}`}
        />
      ))}
    </ChipRow>
  ) : null;
  const selectionRowShown = (selectionOptions?.length ?? 0) > 1;
  const selectionRow = selectionRowShown ? (
    <ChipRow
      label="Selection"
      chipSize={chipSize}
      endAdornment={!scopeRowShown ? loadingSpinner : undefined}
    >
      <NavToggleGroup
        value={navSelection}
        options={(selectionOptions ?? []).map((s) => ({ value: s, label: NAV_SELECTION_LABELS[s] }))}
        onChange={(s) => onSelectionChange?.(s)}
        ariaLabel="selection"
      />
    </ChipRow>
  ) : null;

  // L3 items pagination
  const [itemPage, setItemPage] = useState(1);
  useEffect(() => {
    setItemPage(1);
  }, [sectorId, industrySlug, strategyId, themeSlug]);

  // --- Default selection per sec_type (see useNavDefaults) ---
  useNavDefaults({
    // The text tree has no L3 row, allowAll pages open unscoped ("All"),
    // and skipDefaults pages manage their own default (e.g. Margin Trends).
    itemKind: isTextTree || allowAll || skipDefaults ? undefined : itemKind,
    multiSelect: isNodesMulti,
    multiSelectItems: isItemsMulti,
    sectors,
    strategies,
    sectorId,
    strategyId,
    themeSlug,
    industrySlug,
    selectedItemCode,
    isItemAllowed,
    onSectorChange,
    onIndustryChange,
    onStrategyChange,
    onThemeChange,
    onItemSelected,
  });

  // Cross-Border exchange row (HK / Overseas) — hidden by default. The user
  // expands it via the ▼ triangle next to the "Exchange" label. Cross-border
  // securities are excluded from the default "All (primary)" filter, so this
  // row is opt-in.
  const [showCrossBorder, setShowCrossBorder] = useState(false);

  const activeItems = useMemo(() => {
    const items = isOptionsTree
      ? sectors.flatMap((sec) =>
          sec.industries.flatMap((ind) =>
            ind.items.map((it) => ({
              code: it.code,
              name: it.name,
              industryId: ind.industry_id,
            })),
          ),
        )
      : isFuturesTree
        ? (activeSector ? [activeSector] : sectors).flatMap((sec) =>
            sec.industries.flatMap((ind) =>
              ind.items.map((it) => ({
                code: it.code,
                name: it.name,
                industryId: ind.industry_id,
              })),
            ),
          )
        : collectActiveItems({
            activeColumn,
            activeSector,
            activeStrategy,
            industrySlug,
            themeSlug,
            multiSelect: isNodesMulti,
            selectedIndustrySlugs,
            mutuallyExclusive: columnsExclusive,
          });
    // With a pick gate, ALLOWED items surface first — the page's valid
    // picks (e.g. Hedge Pairs Debt's flagship indices) open on page 1 of
    // the L3 row instead of hiding behind pages of disabled chips.
    if (!isItemAllowed && !isNodeAllowed) return items;
    return [
      ...items.filter((it) => isItemEnabled(gate, it.industryId, it.code, gateAt)),
      ...items.filter((it) => !isItemEnabled(gate, it.industryId, it.code, gateAt)),
    ];
  }, [isOptionsTree, isFuturesTree, sectors, activeColumn, activeSector, activeStrategy, industrySlug, themeSlug, isNodesMulti, selectedIndustrySlugs, columnsExclusive, isItemAllowed, isNodeAllowed, gate, gateAt]);

  const totalItemPages = Math.max(1, Math.ceil(activeItems.length / ITEMS_PAGE_SIZE));
  const itemPageClamped = Math.min(itemPage, totalItemPages);
  const pagedItems = activeItems.slice(
    (itemPageClamped - 1) * ITEMS_PAGE_SIZE,
    itemPageClamped * ITEMS_PAGE_SIZE,
  );

  // --- Industry helpers ---
  const isIndustrySelected = (slug: string): boolean =>
    isNodesMulti ? selectedIndustrySlugs.includes(slug) : industrySlug === slug;

  const handleIndustryClick = (slug: string) => {
    if (isNodesMulti) {
      const current = selectedIndustrySlugs;
      const next = current.includes(slug)
        ? current.filter((s) => s !== slug)
        : [...current, slug];
      onMultiIndustryChange?.(next);
    } else {
      onIndustryChange(slug);
    }
  };

  const handleAllClick = () => {
    if (!isNodesMulti) { onIndustryChange(null); return; }
    if (!activeSector) return;
    const sectorSlugs = activeSector.industries
      .filter((i) => isIndustryEnabled(gate, i, gateAt, hasL3Items, itemGated))
      .map((i) => i.industry_slug);
    if (sectorSlugs.length === 0) return;
    const allSelected = sectorSlugs.every((s) => selectedIndustrySlugs.includes(s));
    if (allSelected) {
      onMultiIndustryChange?.(selectedIndustrySlugs.filter((s) => !sectorSlugs.includes(s)));
    } else {
      onMultiIndustryChange?.(Array.from(new Set([...selectedIndustrySlugs, ...sectorSlugs])));
    }
  };

  // --- PAIR selection picking (see PairNavEntry) ---
  // L2 chips of BOTH columns (industry / theme — both carry an industry_id)
  // toggle membership in the ordered pair list; a 3rd DISTINCT pick evicts
  // the oldest entry (FIFO cap 2). Clicking a picked chip removes it.
  const handlePairPick = (entry: PairNavEntry) => {
    const next = pairEntries.some((e) => e.slug === entry.slug)
      ? pairEntries.filter((e) => e.slug !== entry.slug)
      : [...pairEntries, entry].slice(-2);
    onPairEntriesChange?.(next);
  };
  const isPairPicked = (slug: string): boolean =>
    pairEntries.some((e) => e.slug === slug);

  const allChipSelected = isNodesMulti && activeSector
    ? (() => {
        const enabled = activeSector.industries.filter((i) =>
          isIndustryEnabled(gate, i, gateAt, hasL3Items, itemGated),
        );
        return enabled.length > 0 && enabled.every((i) => selectedIndustrySlugs.includes(i.industry_slug));
      })()
    : industrySlug === null;

  const selectedCountBySector = new Map<string, number>();
  if (isNodesMulti) {
    for (const s of sectors) {
      let n = 0;
      for (const ind of s.industries) {
        if (selectedIndustrySlugs.includes(ind.industry_slug)) n++;
      }
      if (n > 0) selectedCountBySector.set(s.sector_id, n);
    }
  }

  // --- Mutual exclusivity handlers ---
  // L1-AGGREGATE tree: the single scope channel — an L1 pick in EITHER
  // column lands on onSectorChange; no cross-clears are needed (the
  // highlight resolves from the picked id itself, so picking one column
  // inherently clears the other). The full tree keeps the two-channel
  // contract: clicking a sector chip clears any strategy-column selection,
  // and vice versa — unless the SELECTION joins the columns (pair / multi
  // both).
  // When strategies is empty, the strategy-clear calls are no-ops.
  const handleSectorClick = (id: string | null) => {
    if (isL1Tree) { onSectorChange(id); return; }
    onSectorChange(id);
    if (id && columnsExclusive) {
      onStrategyChange?.(null);
      onThemeChange?.(null);
    }
  };

  const handleStrategyClick = (id: string | null) => {
    if (isL1Tree) { onSectorChange(id); return; }
    onStrategyChange?.(id);
    if (id && columnsExclusive) {
      onSectorChange(null);
      onIndustryChange(null);
    }
  };

  // --- L1 rows' "All (N)" tag (text corpus or opt-in allowAll filter pages).
  //     Filled while NEITHER column holds an L1 pick and no direct item pick
  //     is active — that empty state IS the tag's unscoped view. Every pick
  //     channel is cleared explicitly: a null-id L1 clear does not imply the
  //     L2 or L3 clear in the handlers. ---
  const showL1All = isTextTree || allowAll || (isFuturesTree && sectors.length > 1);
  const l1AllActive = isFuturesTree
    ? sectorId == null
    : sectorId == null && strategyId == null && !selectedItemCode;
  const sectorTotal = sectors.reduce((sum, s) => sum + s.count, 0);
  const strategyTotal = (strategies ?? []).reduce((sum, s) => sum + s.count, 0);
  const handleAllTagClick = () => {
    if (isFuturesTree) {
      // Futures "All" widens the contract-type row while keeping the active
      // product selected (futures charts always target one concrete product).
      onSectorChange(null);
      return;
    }
    onSectorChange(null);
    onIndustryChange(null);
    onStrategyChange?.(null);
    onThemeChange?.(null);
    onClearItemSelection?.();
    if (isNodesMulti) onMultiIndustryChange?.([]);
  };

  // --- TREELESS render (tree "none", ex the `all` sec_type scope): the
  //     Scope/Selection rows plus ONLY the locked Exchange row — every
  //     exchange chip rendered selected (filled) WITHOUT a click handler,
  //     so the scope reads "all exchanges in scope, nothing can be
  //     unticked". No tree columns and no L3 row.
  //     Placed after every hook so the hook order stays identical when the
  //     tree flips. Chips are filled+primary (the row's selected look) with
  //     NO onClick — an MUI Chip without a handler renders non-interactive
  //     (no ripple, no pointer), which IS the "cannot unclick" contract.
  //     The full EXCHANGE_OPTIONS list (incl. cross-border) shows in one
  //     row — the ▼ toggle is meaningless when nothing can be unticked. ---
  if (isTreeless) {
    return (
      <Stack
        spacing={rowSpacing}
        sx={{
          p: 1.5,
          mb: 2,
          bgcolor: "background.paper",
          border: "1px solid",
          borderColor: "divider",
          borderRadius: 1.5,
          ...sx,
        }}
      >
        {scopeRow}
        {selectionRow}
        {showExchange && !hideExchange && (
          <ChipRow label="Exchange" chipSize={chipSize}>
            {EXCHANGE_OPTIONS.map((opt) => (
              <Chip
                key={opt.label}
                label={opt.label}
                size={chipSize}
                color="primary"
                variant="filled"
                sx={{ fontSize: chipFontSize, cursor: "default" }}
              />
            ))}
            {!scopeRowShown && !selectionRowShown && loadingSpinner}
            <Typography variant="caption" color="text.secondary" sx={{ fontSize: chipFontSize }}>
              all exchanges in scope — locked
            </Typography>
          </ChipRow>
        )}
        {navRows}
      </Stack>
    );
  }

  // --- Render: the L1 rows' "All (N)" tag (the text corpus only) ---
  const renderAllTag = (total: number) => (
    <Chip
      key="l1-all"
      label={`All (${total})`}
      size={chipSize}
      color={l1AllActive ? "primary" : "default"}
      variant={l1AllActive ? "filled" : "outlined"}
      onClick={handleAllTagClick}
      sx={{ fontSize: chipFontSize }}
    />
  );

  // --- Render: sector chips (LEFT column L1) ---
  const renderSectorChips = () => {
    return [
      ...(showL1All ? [renderAllTag(sectorTotal)] : []),
      ...sectors.map((s) => {
        const isActive = s.sector_id === sectorId;
        const selectedCount = selectedCountBySector.get(s.sector_id) ?? 0;
        const hasSelections = isNodesMulti && selectedCount > 0;
        const label = hasSelections && !isActive
          ? `${s.sector_label} (${s.count}) · ${selectedCount}`
          : `${s.sector_label} (${s.count})`;
        // Bottom-up pick gate: an L1 whose sub-menu buttons are all disabled
        // renders DISABLED with its reason as the tooltip.
        const allowed = isSectorEnabled(gate, s, gateAt, hasL2Menu, hasL3Items, itemGated);
        const chip = (
          <Chip
            key={s.sector_id}
            label={label}
            size={chipSize}
            color={isActive ? "primary" : hasSelections ? "secondary" : "default"}
            variant={isActive ? "filled" : "outlined"}
            disabled={!allowed}
            onClick={() => {
              if (!allowed) return;
              handleSectorClick(s.sector_id);
            }}
            sx={{
              fontSize: chipFontSize,
              ...(hasSelections && !isActive ? { borderWidth: 2 } : {}),
            }}
          />
        );
        return allowed ? chip : (
          <Tooltip key={s.sector_id} title={itemDisabledReason} arrow>
            <span style={{ display: "inline-flex" }}>{chip}</span>
          </Tooltip>
        );
      }),
    ];
  };

  // --- Render: industry chips (LEFT column L2) ---
  const renderIndustryChips = () => {
    if (!activeSector) return null;
    const allDisabled =
      activeSector.industries.length > 0 &&
      !activeSector.industries.some((ind) =>
        isIndustryEnabled(gate, ind, gateAt, hasL3Items, itemGated),
      );
    const allChip = (
      <Chip
        label={`All (${activeSector.count})`}
        size={chipSize}
        color={allChipSelected ? "secondary" : "default"}
        variant={allChipSelected ? "filled" : "outlined"}
        disabled={allDisabled}
        onClick={() => {
          if (allDisabled) return;
          if (onAllPick) onAllPick(activeSector.sector_id);
          else handleAllClick();
        }}
        sx={{ fontSize: chipFontSize }}
      />
    );
    return (
      <ChipRow label={`Industry${isNodesMulti ? " · multi" : ""}`} chipSize={chipSize}>
        {/* Mass "All" hidden in the pair selection — selecting a whole
            sector has no meaning for a two-entry pair. */}
        {!isPair && (allDisabled ? (
          <Tooltip title={itemDisabledReason} arrow>
            <span style={{ display: "inline-flex" }}>{allChip}</span>
          </Tooltip>
        ) : allChip)}
        {activeSector.industries.map((ind) => {
          const selected = isPair
            ? isPairPicked(ind.industry_slug)
            : isIndustrySelected(ind.industry_slug);
          // The pick gate (position-aware in the pair selection + bottom-up
          // from L3 items): a refused node renders disabled with its reason
          // as the tooltip — a disabled MUI chip has no hover events of its
          // own, so the wrapper span receives them.
          const allowed = isIndustryEnabled(gate, ind, gateAt, hasL3Items, itemGated);
          const chip = (
            <Chip
              key={ind.industry_id}
              label={`${ind.industry_label.split("  ")[0] ?? ind.industry_label} (${ind.count})`}
              size={chipSize}
              color={selected ? "secondary" : "default"}
              variant={selected ? "filled" : "outlined"}
              disabled={!allowed}
              onClick={() => {
                if (!allowed) return;
                if (isPair) {
                  handlePairPick({
                    industryId: ind.industry_id,
                    label: ind.industry_label,
                    slug: ind.industry_slug,
                    isStrategy: false,
                  });
                } else {
                  handleIndustryClick(ind.industry_slug);
                }
              }}
              sx={{ fontSize: chipFontSize }}
            />
          );
          return allowed ? chip : (
            <Tooltip key={ind.industry_id} title={itemDisabledReason} arrow>
              <span style={{ display: "inline-flex" }}>{chip}</span>
            </Tooltip>
          );
        })}
      </ChipRow>
    );
  };

  // --- Render: strategy chips (RIGHT column L1) ---
  const renderStrategyChips = () => {
    return [
      ...(showL1All ? [renderAllTag(strategyTotal)] : []),
      ...strategies!.map((s) => {
        const isActive = s.sector_id === strategyActiveId;
        const allowed = isSectorEnabled(gate, s, gateAt, hasL2Menu, hasL3Items, itemGated);
        const chip = (
          <Chip
            key={s.sector_id}
            label={`${s.sector_label} (${s.count})`}
            size={chipSize}
            color={isActive ? "primary" : "default"}
            variant={isActive ? "filled" : "outlined"}
            disabled={!allowed}
            onClick={() => {
              if (!allowed) return;
              handleStrategyClick(s.sector_id);
            }}
            sx={{ fontSize: chipFontSize }}
          />
        );
        return allowed ? chip : (
          <Tooltip key={s.sector_id} title={itemDisabledReason} arrow>
            <span style={{ display: "inline-flex" }}>{chip}</span>
          </Tooltip>
        );
      }),
    ];
  };

  // --- Render: theme chips (RIGHT column L2) ---
  const renderThemeChips = () => {
    if (!activeStrategy) return null;
    const allDisabled =
      activeStrategy.industries.length > 0 &&
      !activeStrategy.industries.some((th) =>
        isIndustryEnabled(gate, th, gateAt, hasL3Items, itemGated),
      );
    const allChip = (
      <Chip
        label={`All (${activeStrategy.count})`}
        size={chipSize}
        color={!themeSlug ? "secondary" : "default"}
        variant={!themeSlug ? "filled" : "outlined"}
        disabled={allDisabled}
        onClick={() => {
          if (allDisabled) return;
          if (onAllPick) onAllPick(activeStrategy.sector_id);
          else onThemeChange?.(null);
        }}
        sx={{ fontSize: chipFontSize }}
      />
    );
    return (
      <ChipRow label="Theme" chipSize={chipSize}>
        {/* Mass "All" hidden in the pair selection (see the Industry row). */}
        {!isPair && (allDisabled ? (
          <Tooltip title={itemDisabledReason} arrow>
            <span style={{ display: "inline-flex" }}>{allChip}</span>
          </Tooltip>
        ) : allChip)}
        {activeStrategy.industries.map((th) => {
          const selected = isPair
            ? isPairPicked(th.industry_slug)
            : themeSlug === th.industry_slug;
          const allowed = isIndustryEnabled(gate, th, gateAt, hasL3Items, itemGated);
          const chip = (
            <Chip
              key={th.industry_id}
              label={`${th.industry_label} (${th.count})`}
              size={chipSize}
              color={selected ? "secondary" : "default"}
              variant={selected ? "filled" : "outlined"}
              disabled={!allowed}
              onClick={() => {
                if (!allowed) return;
                if (isPair) {
                  handlePairPick({
                    industryId: th.industry_id,
                    label: th.industry_label,
                    slug: th.industry_slug,
                    isStrategy: true,
                  });
                } else {
                  onThemeChange?.(th.industry_slug);
                }
              }}
              sx={{ fontSize: chipFontSize }}
            />
          );
          return allowed ? chip : (
            <Tooltip key={th.industry_id} title={itemDisabledReason} arrow>
              <span style={{ display: "inline-flex" }}>{chip}</span>
            </Tooltip>
          );
        })}
      </ChipRow>
    );
  };

  // --- Render: L3 security-level chips ---
  const renderItems = () => {
    if ((navTree !== "full" && !isOptionsTree && !isFuturesTree) || !itemKind || activeItems.length === 0) return null;
    // Suffix-insensitive code key (000001.SZ ≙ 000001 — matches
    // useSecNav's normCode and the pages' subjectKey): a suffixed chip
    // toggles its bare twin's pick instead of duplicating it.
    const codeKey = (c: string) =>
      c.toUpperCase().replace(/\.(SS|SZ|SH|BJ|HK)$/i, "");
    // In the multi selection, "All" is selected (filled) when NO codes are
    // picked (no filter = show all). In the single selection, "All" is
    // selected when `selectedItemCode` is null.
    const allSelected = isItemsMulti
      ? selectedItemCodes.length === 0
      : !selectedItemCode;
    // Per-code selection check (selection-aware, suffix-insensitive).
    const isCodeSelected = (code: string) =>
      isItemsMulti
        ? selectedItemCodes.some((c) => codeKey(c) === codeKey(code))
        : !!selectedItemCode && codeKey(selectedItemCode) === codeKey(code);
    // Per-code click handler (selection-aware). Multi-select toggles
    // membership (keeping the FIRST spelling already in the list);
    // single-select replaces.
    const handleCodeClick = (industryId: string, code: string) => {
      if (!isItemEnabled(gate, industryId, code, gateAt)) return;   // the pick gate
      if (isItemsMulti) {
        const hit = selectedItemCodes.find((c) => codeKey(c) === codeKey(code));
        const next = hit
          ? selectedItemCodes.filter((c) => codeKey(c) !== codeKey(code))
          : [...selectedItemCodes, code];
        onMultiItemSelected?.(next);
      } else {
        onItemSelected?.(code);
      }
    };
    const allItemsDisabled =
      activeItems.length > 0 &&
      activeItems.every((it) => !isItemEnabled(gate, it.industryId, it.code, gateAt));
    const handleItemsAllClick = () => {
      if (allItemsDisabled) return;
      if (isItemsMulti) {
        // pick "items" (the AI-Summary subject list): the row's All chip
        // clears ONLY the codes visible in this row — subjects picked from
        // other rows/sectors stay. pick "both" (the merged views) clears
        // the whole L3 filter.
        if (navPick === "items") {
          const visible = new Set(activeItems.map((it) => codeKey(it.code)));
          onMultiItemSelected?.(
            selectedItemCodes.filter((c) => !visible.has(codeKey(c))),
          );
        } else {
          onMultiItemSelected?.([]);
        }
      } else {
        onClearItemSelection?.();
      }
    };
    // "All <industry>" quick-toggle chips: one per selected industry in the
    // active sector. Each is filled (the industry IS selected at L2 — that's
    // why its indices are visible here). Clicking REMOVES the industry from
    // the L2 multi-select (unselects the industry). Re-selecting is done from
    // the L2 industry row.
    const allIndustryChips =
      allIndustryChipsOn && isNodesMulti && isItemsMulti && activeSector
        ? activeSector.industries.filter((ind) =>
            selectedIndustrySlugs.includes(ind.industry_slug),
          )
        : [];
    const handleAllIndustryClick = (slug: string) => {
      onMultiIndustryChange?.(
        selectedIndustrySlugs.filter((s) => s !== slug),
      );
    };
    const itemsAllChip = (
      <Chip
        label={`All (${activeItems.length})`}
        size={chipSize}
        color={allSelected ? "secondary" : "default"}
        variant={allSelected ? "filled" : "outlined"}
        disabled={allItemsDisabled}
        onClick={handleItemsAllClick}
        sx={{ fontSize: chipFontSize }}
      />
    );
    return (
      <>
        <Box sx={{ display: "flex", gap: 0.5, alignItems: "center", flexWrap: "wrap" }}>
          <Typography variant="subtitle2" sx={{ fontWeight: 600, minWidth: 56, fontSize: chipFontSize }}>
            {itemKind}
            {isItemsMulti ? " · multi" : ""}
          </Typography>
          {/* "All (N)" chip: clears the L3 individual-index filter. HIDDEN when
              the per-industry "All <industry> (N)" chips are on (Market Beta),
              or in options/futures single-select (those pages always target
              one concrete underlying / product). */}
          {!allIndustryChipsOn && !((isOptionsTree || isFuturesTree) && !isItemsMulti) && (allItemsDisabled ? (
            <Tooltip title={itemDisabledReason} arrow>
              <span style={{ display: "inline-flex" }}>{itemsAllChip}</span>
            </Tooltip>
          ) : itemsAllChip)}
          {allIndustryChips.map((ind) => (
            <Chip
              key={`all-ind-${ind.industry_id}`}
              label={`All ${ind.industry_label.split("  ")[0] ?? ind.industry_label} (${ind.count})`}
              size={chipSize}
              color="secondary"
              variant="filled"
              onClick={() => handleAllIndustryClick(ind.industry_slug)}
              sx={{ fontSize: chipFontSize }}
            />
          ))}
          {isItemsMulti && selectedItemCodes.length > 0 && (
            <Typography variant="caption" color="text.secondary" sx={{ fontSize: chipFontSize }}>
              {selectedItemCodes.length} selected
            </Typography>
          )}
          {totalItemPages > 1 && (
            <Pagination
              count={totalItemPages}
              page={itemPageClamped}
              onChange={(_, v) => setItemPage(v)}
              size="small"
              siblingCount={0}
              boundaryCount={1}
              sx={{
                ml: "auto",
                "& .MuiPagination-ul": { fontSize: chipFontSize, gap: 0.25 },
                "& .MuiButtonBase-root": { minWidth: 22, height: 22, padding: 0, fontSize: chipFontSize },
              }}
            />
          )}
        </Box>
        <Box
          sx={{
            display: "grid",
            gridTemplateColumns: {
              xs: "repeat(auto-fill, minmax(140px, 1fr))",
              sm: "repeat(auto-fill, minmax(180px, 1fr))",
            },
            gap: 0.5,
            pl: { xs: 1, sm: 0 },
            ml: { xs: 0, sm: 7 },
          }}
        >
          {pagedItems.map((it) => {
            const isSel = isCodeSelected(it.code);
            // the opt-in pick gate: a refused code renders disabled with
            // its reason as the tooltip (a disabled MUI chip has no hover
            // events of its own — the wrapper span receives them)
            const blocked = !isItemEnabled(gate, it.industryId, it.code, gateAt);
            const chip = (
              <Chip
                key={it.code}
                label={`${it.code} ${it.name}`}
                // the whole label on hover — a long item (a holder entity's
                // name) is ellipsized inside its grid cell
                title={`${it.code} ${it.name}`}
                size={chipSize}
                color={isSel ? "primary" : "default"}
                variant={isSel ? "filled" : "outlined"}
                disabled={blocked}
                onClick={() => handleCodeClick(it.industryId, it.code)}
                sx={{
                  fontSize: chipFontSize,
                  width: "100%",
                  justifyContent: "flex-start",
                  "& .MuiChip-label": {
                    whiteSpace: "nowrap",
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                    pr: 0.5,
                  },
                }}
              />
            );
            return blocked ? (
              <Tooltip key={it.code} title={itemDisabledReason} arrow>
                <span style={{ display: "block" }}>{chip}</span>
              </Tooltip>
            ) : (
              chip
            );
          })}
        </Box>
      </>
    );
  };

  // --- Similar Indices (L3 expansion, Index only) ---
  // Shown beneath the Index chips when exactly one index is selected. In
  // the multi selection, only when a single code is picked (similar indices
  // are per-subject; ambiguous for a multi-code selection). Clicking a
  // similar chip selects that index (replaces the selection under both
  // grains).
  const similarCode =
    itemKind === "Index" && navTree === "full"
      ? (isItemsMulti
          ? (selectedItemCodes.length === 1 ? selectedItemCodes[0] : null)
          : selectedItemCode)
      : null;

  // --- Locate a code in the classification tree (sector→industry→items or
  // strategy→theme→items). Returns the first match so the nav can "jump" to
  // the clicked similar index's sector/industry. Searches the industry
  // (LEFT) column first, then the strategy (RIGHT) column. ---
  const findCodeLocation = (code: string): {
    sectorId: string;
    industrySlug: string;
    isStrategy: boolean;
  } | null => {
    for (const sec of sectors) {
      for (const ind of sec.industries) {
        if (ind.items.some((it) => it.code === code)) {
          return { sectorId: sec.sector_id, industrySlug: ind.industry_slug, isStrategy: false };
        }
      }
    }
    if (strategies) {
      for (const sec of strategies) {
        for (const ind of sec.industries) {
          if (ind.items.some((it) => it.code === code)) {
            return { sectorId: sec.sector_id, industrySlug: ind.industry_slug, isStrategy: true };
          }
        }
      }
    }
    return null;
  };

  const handleSimilarSelect = (code: string) => {
    // the opt-in item gate refuses a code the page disallows
    if (isItemAllowed && !isItemAllowed(code)) return;
    // Jump the L1/L2 nav to the clicked index's sector/industry FIRST, so the
    // user sees where it belongs. Only in the single selection (the multi
    // selection's L2 manages an array — clobbering it would discard the
    // user's selection).
    // NOTE: parent handlers (e.g. IndexPage) clear the selected item code on
    // sector/industry change, so onItemSelected must be called LAST to win.
    if (!isNodesMulti) {
      const loc = findCodeLocation(code);
      if (loc) {
        if (loc.isStrategy) {
          onStrategyChange?.(loc.sectorId);
          onThemeChange?.(loc.industrySlug);
          if (columnsExclusive) {
            onSectorChange(null);
            onIndustryChange(null);
          }
        } else {
          onSectorChange(loc.sectorId);
          onIndustryChange(loc.industrySlug);
          if (columnsExclusive) {
            onStrategyChange?.(null);
            onThemeChange?.(null);
          }
        }
      }
    }

    // Select the code LAST (after sector/industry) so it survives the parent's
    // setSearchCode(null) in its sector/industry change handlers.
    if (isItemsMulti) {
      // pick "items": the jump APPENDS the code to the subject list (the
      // list spans rows/sectors — replacing it would discard the user's
      // picks). pick "both": the jump narrows to that one code, as before.
      if (navPick === "items") {
        const key = (c: string) => c.toUpperCase().replace(/\.(SS|SZ|SH|BJ|HK)$/i, "");
        const next = selectedItemCodes.filter((c) => key(c) !== key(code));
        onMultiItemSelected?.([...next, code]);
      } else {
        onMultiItemSelected?.([code]);
      }
    } else {
      onItemSelected?.(code);
    }
  };

  // The Sector row (both layouts below). The TEXT tree carries the
  // tree-loading spinner at its end — the Exchange row that hosts it in the
  // security scopes is not rendered there, and a refetch keeps the stale
  // chips on screen (never a silent reload). When a toggle row is visible
  // the spinner lives there instead.
  const sectorRow = (
    <ChipRow label="Sector" chipSize={chipSize}>
      {renderSectorChips()}
      {isTextTree && !scopeRowShown && !selectionRowShown && loadingSpinner}
    </ChipRow>
  );

  // The two-column classification tree (both layouts). The text tree with a
  // third panel renders this behind the fold row below instead.
  const treesBlock = hasStrategyColumn ? (
    <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", md: "1fr 1fr" }, gap: 2 }}>
      {/* LEFT: Sector → Industry */}
      <Stack spacing={rowSpacing}>
        {sectorRow}
        {!isL1Tree && !isFuturesTree && renderIndustryChips()}
      </Stack>
      {/* RIGHT: Strategy → Theme */}
      <Stack spacing={rowSpacing}>
        <ChipRow label="Strategy" chipSize={chipSize}>{renderStrategyChips()}</ChipRow>
        {!isL1Tree && !isFuturesTree && renderThemeChips()}
      </Stack>
    </Box>
  ) : (
    <Stack spacing={rowSpacing}>
      {sectorRow}
      {!isL1Tree && !isFuturesTree && renderIndustryChips()}
    </Stack>
  );

  // --- Main render ---
  return (
    <Stack
      spacing={rowSpacing}
      sx={{
        p: 1.5,
        mb: 2,
        bgcolor: "background.paper",
        border: "1px solid",
        borderColor: "divider",
        borderRadius: 1.5,
        ...sx,
      }}
    >
      {/* SCOPE row — which universe the nav navigates (the shell's sec-type
          group is #1; pages append their own). Hidden when the page offers
          a single option; hosts the tree-loading spinner at its end. */}
      {scopeRow}

      {/* SELECTION row — the selection grain (Single / Pair / Multi).
          Hidden when only single is offered. */}
      {selectionRow}


      {/* Exchange filter — TWO rows mirroring the DB-derived
          `is_primary_exchange` flag (see classify.ts).
            Row 1 (primary, is_primary_exchange=TRUE):  All (primary) / SSE / SZSE / BSE
            Row 2 (cross-border, is_primary_exchange=FALSE): HK / Overseas  [hidden by default]
          Row 2 is hidden by default — click the ▼ triangle next to "Exchange"
          to expand. Indented under row 1 to indicate hierarchy. Both rows
          drive the same single `exchange` filter state. "All (primary)" is the
          DEFAULT (value="PRIMARY") — matches SS/STAR/SZ/GEM/BJ, excluding
          cross-border so HK/Overseas securities are opt-in.
          The sector (l1) scope never renders the row (the L1 aggregate
          spans every exchange — see the scope option), nor the debt scope
          (a yield curve has no listing venue), nor the text scope (an
          article has none — see the TEXT-CORPUS tree in the header). */}
      {showExchange && !hideExchange && (
        <>
          <ChipRow
            label="Exchange"
            chipSize={chipSize}
            labelAdornment={
              !isOptionsTree && !isFuturesTree && !isExchangeOnly ? (
                <Box
                  component="span"
                  onClick={() => setShowCrossBorder((v) => !v)}
                  title={showCrossBorder ? "Hide cross-border exchanges" : "Show cross-border exchanges (HK / Overseas)"}
                  sx={{
                    cursor: "pointer",
                    ml: 0.25,
                    fontSize: chipSize === "small" ? "0.6rem" : "0.7rem",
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
            {(isOptionsTree
              ? (exchangeOptions ?? OPTIONS_EXCHANGE_OPTIONS)
              : isFuturesTree
                ? (exchangeOptions ?? FUTURES_EXCHANGE_OPTIONS)
                : isExchangeOnly && exchangeOptions
                  ? exchangeOptions
                  : PRIMARY_EXCHANGE_OPTIONS
            ).map((opt) => (
              <Chip
                key={opt.label}
                label={opt.label}
                size={chipSize}
                color={exchange === opt.value ? "primary" : "default"}
                variant={exchange === opt.value ? "filled" : "outlined"}
                onClick={() => onExchangeChange(opt.value)}
                sx={{ fontSize: chipFontSize }}
              />
            ))}
            {/* Inline loading spinner — shown while the classification tree
                is (re)fetched (initial mount or exchange change) when no
                toggle row hosts it. Pushed to the right end of the row. */}
            {!scopeRowShown && !selectionRowShown && loadingSpinner}
          </ChipRow>
          {showCrossBorder && !isOptionsTree && !isFuturesTree && !isExchangeOnly && (
            <Box sx={{ pl: 3.5 }}>
              <ChipRow label="Cross-Border" chipSize={chipSize}>
                {SECONDARY_EXCHANGE_OPTIONS.map((opt) => (
                  <Chip
                    key={opt.label}
                    label={opt.label}
                    size={chipSize}
                    color={exchange === opt.value ? "primary" : "default"}
                    variant={exchange === opt.value ? "filled" : "outlined"}
                    onClick={() => onExchangeChange(opt.value)}
                    sx={{ fontSize: chipFontSize }}
                  />
                ))}
              </ChipRow>
            </Box>
          )}
        </>
      )}

      {/* Page rows above the trees (the Portfolio page's Category row) —
          part of the cascade, below the toggle rows and above the
          Sector/Strategy columns. */}
      {preRows}

      {/* Classification columns — the L1-AGGREGATE tree drops the L2
          drill-down rows (Industry / Theme); the L1 chips are the leaf
          scope. The TEXT tree renders the Sector/Strategy trees ALWAYS
          (never folded — 2026-11-30, user-directed "do not fold sector nor
          strategy, but add scope to do filter": the page's Scope row picks
          which classification family does the filtering), with the corpus
          panel (when set) beneath them. The EXCHANGE-ONLY tree renders no
          tree at all. */}
      {isExchangeOnly || isOptionsTree ? null : (
        <>
          {treesBlock}
          {isTextTree && corpusPanel}
        </>
      )}

      {/* L3 security-level chips */}
      {renderItems()}

      {/* Page rows rendered inside the nav (after the L3 row) — a page's
          scope-specific picker rows (e.g. Hedge Pairs' yield leg) live here
          instead of above the nav. */}
      {navRows}

      {/* Similar Indices — expandable top-5 by mutual shared composition
          weight, shown beneath the Index chips when one index is selected.
          Constrained to the LEFT column width so it sits under the
          Sector/Industry nav (not spanning the full two-column layout). */}
      {similarCode && (
        <Box sx={{ alignSelf: "stretch", maxWidth: { md: "50%" } }}>
          <SimilarIndicesList
            code={similarCode}
            chipSize={chipSize}
            chipFontSize={chipFontSize}
            onSelectedCode={handleSimilarSelect}
            isItemAllowed={isItemAllowed}
            disabledReason={itemDisabledReason}
          />
        </Box>
      )}
    </Stack>
  );
}
