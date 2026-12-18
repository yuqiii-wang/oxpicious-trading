/**
 * SecCodesPageShell — shared layout for analysis pages that show ONE panel
 * per code over the classification nav (the PE / Dividends / MA-Spread
 * page shape).
 *
 * Owns everything those pages duplicated verbatim (2026-09-29 extraction;
 * Dividends/index.tsx and MaSpread/index.tsx were byte-for-byte copies of
 * Pe/index.tsx minus the panel component and strings):
 *   • useSecNav wiring (trees via the page-supplied themes sources)
 *   • the codes-list fetch on sec_type/exchange/refresh change
 *   • client-side filtering (sector/industry OR strategy/theme, or exact
 *     code search) + back-to-page-1 resets
 *   • pagination (pageSize codes per page) + SecNavShell chrome
 *   • the debt scope's TENOR next-level row (2026-12-01, user-directed
 *     "move Tenor to classification nav debt scope as the next level
 *     filter"): the anchored curve's registered tenors as the NAV's
 *     Tenor row, the effective pick passed into renderDebtCode — the
 *     panels' own tenor chip rows are gone
 *
 * The codes fetcher is STRUCTURAL ({ codes: {code, name}[] }) — any codes
 * endpoint fits (valuation, mov-ave-spread, …); extra row fields ride
 * along untouched. A page supplies its own UI strings, its codes fetcher
 * (backing endpoint), and the per-code panel renderer:
 *   export default function MyPage() {
 *     return (
 *       <SecCodesPageShell
 *         title="My Metric" dataLabel="My Metric"
 *         themesSources={THEMES_SOURCES}
 *         onInvalidateCache={() => invalidateCacheForPrefix("/api/analysis/my/")}
 *         fetchCodes={fetchMyCodes}
 *         emptyNoun="My Metric data"
 *         refreshTooltip="Refresh My Metric themes + codes + chart data (bypass cache)"
 *         errorPrefix="My Metric data"
 *         subtitle={(headerLabel) => `${headerLabel} — ...`}
 *         renderCode={(c) => <MyPanel code={c.code} name={c.name} secType={c.secType} />}
 *       />
 *     );
 *   }
 */
import { useEffect, useMemo, useState } from "react";
import { Fragment } from "react";
import type { ReactNode } from "react";
import {
  Alert,
  Box,
  Chip,
  CircularProgress,
  Pagination,
  Stack,
  Typography,
} from "@mui/material";
import { SecNavShell, useSecNav, defaultDebtTenor } from "@/shared/components/sec-nav";
import { ChipRow } from "@/shared/components/sec-classification/ChipRow";
import type {
  SecNavSecType,
  SecNavThemesSource,
} from "@/shared/components/sec-nav";
import type { PairNavEntry } from "@/shared/components/sec-classification/navDerived";
import type { NavNodeGate } from "@/shared/components/sec-classification/navGate";
import type {
  NavItemKind,
  NavScopeGroup,
  NavSelection,
} from "@/shared/components/sec-classification/navScope";
import type { SectorNode, StrategyNode } from "@shared/types";

// Identity-stable memo input (a fresh [] per render dirties the memos).
const NO_DEBT_TENORS: readonly string[] = [];

/** The broad leg's industry_id prefix in the pair seed — the 宽基/BROAD
 *  classification families (the strategy-column broad-market sector).
 *  Mirrors the Market Crowdedness page's pair gate. */
const BROAD_LEG_PREFIX = "BROAD_";

/**
 * The minimal structural shape the shell consumes from ANY codes endpoint —
 * ValuationCodesResponse, MovAveSpreadCodesResponse, … all satisfy it
 * (rows may carry extra fields; the shell only filters on code/name).
 */
export interface SecCodesListResponse {
  codes: { code: string; name: string }[];
}

/** The sec_types a page's codes fetcher and panel are called with. The
 *  "all" sec_type is EXCLUDED — this shell's toggle lists never offer it
 *  (it is the market-wide locked-nav mode of the AI summary page), so the
 *  page-level fetchers/panels keep their narrow per-page sec_type unions
 *  (PeSecType, MaSpreadSecType, …). So is "debt": that mode navigates
 *  yield curves — a page that offers it supplies the DEBT hooks
 *  (fetchDebtCodes + renderDebtCode; the Oracle page) and the security
 *  fetcher/panel never see it. So is "text": the corpus scope has no
 *  per-code panel either. "macro" rides the SECURITY path when a page
 *  offers it (the MA-Spread page: fetchCodes + renderCode receive
 *  secType="macro" and the codes endpoint serves it). So is "entity"
 *  excluded: the holder-registry scope has its own page shell (the Entity
 *  page picks holder ids, not security codes). So is "exchange" excluded
 *  (2026-12-09): the margin-exchange scope navigates via the exchange-only
 *  tree (the picked venue rides nav.exchange) — no page serves it through
 *  this shell's codes fetcher. */
export type PageSecType = Exclude<
  SecNavSecType,
  | "all"
  | "debt"
  | "text"
  | "entity"
  | "options"
  | "margin"
  | "futures"
  | "exchange"
>;

export type FetchSecCodes = (
  secType: PageSecType,
  exchange: string | null,
) => Promise<SecCodesListResponse>;

/** One DEBT codes entry — the curve key + display name + the tenor
 *  tokens its oracle decision codes carry (the nav's pick is the CURVE). */
export interface SecDebtCodeEntry {
  code: string;
  name: string;
  tenors: string[];
}

/** One DEBT codes entry as handed to renderDebtCode — the curve entry
 *  plus the effective tenor of the shell-owned pick (2026-12-01,
 *  user-directed "move Tenor to classification nav debt scope as the
 *  next level filter": the NAV's Tenor row owns the pick — the panels'
 *  own chip rows are gone). */
export interface SecDebtCodePick extends SecDebtCodeEntry {
  /** The effective tenor — the picked chip, else the curve's 10Y, else
   *  its first registered tenor; null while the curve registers none
   *  (the panel then falls back the same way). */
  tenor: string | null;
}

/** The DEBT scope's codes fetcher (the curve-level codes + tenors),
 *  used instead of fetchCodes when the nav lands on the "debt"
 *  sec_type. */
export type FetchSecDebtCodes = () => Promise<{
  codes: SecDebtCodeEntry[];
}>;

/** The nav selection fields the codes filtering needs. */
interface NavFilterState {
  searchCode: string | null;
  sectorId: string | null;
  industrySlug: string | null;
  strategyId: string | null;
  themeSlug: string | null;
  sectors: SectorNode[];
  strategies: StrategyNode[];
}

export interface SecCodesPageShellProps {
  title: string;
  /** Page subtitle builder — receives nav.headerLabel. */
  subtitle: (headerLabel: string) => ReactNode;
  /** Themes endpoints per sec_type (passed to useSecNav). */
  themesSources: Partial<Record<SecNavSecType, SecNavThemesSource>>;
  /** useSecNav dataLabel (code-not-found message). Same as title usually. */
  dataLabel: string;
  /** Called on refresh before the trees reload — invalidate the page's API cache. */
  onInvalidateCache?: () => void;
  /** Codes list endpoint. */
  fetchCodes: FetchSecCodes;
  /** DEBT-scope hooks (optional): when the toggle offers "debt" and the
   *  nav lands there, the shell fetches the debt codes (curve keys +
   *  tenors), owns the TENOR pick for the anchored curve (the NAV's
   *  Tenor row — its navRows) and renders renderDebtCode per curve
   *  instead of the security path. Pages without debt leave both unset. */
  fetchDebtCodes?: FetchSecDebtCodes;
  renderDebtCode?: (c: SecDebtCodePick) => ReactNode;
  /** Noun in the empty-state warning, e.g. "PE data" / "dividends data". */
  emptyNoun: string;
  /** SecNavShell props passthrough. */
  backPath: string;
  backLabel?: string;
  refreshTooltip?: string;
  errorPrefix?: string;
  /** sec_types shown in the toggle. Default: all three. */
  secTypes?: SecNavSecType[];
  /** Initial sec_type for the toggle. Default "index". */
  defaultSecType?: SecNavSecType;
  /** Codes per page. Default 1 (full-height baseline charts per code). */
  pageSize?: number;
  /** Extra Scope groups appended after the sec_type group on the nav's
   *  Scope row (forwarded to SecNavShell). The PAGE owns each group's
   *  value state; the shell only renders it. */
  extraScopeGroups?: readonly NavScopeGroup[];
  /** Extra MODE groups rendered on the nav's own MODE row BELOW the Scope
   *  row (2026-12-17, user-directed "the mode should be in a diff row
   *  rather than on the same row as scope") — forwarded to SecNavShell.
   *  The PAGE owns each group's value state; the shell only renders it. */
  extraModeGroups?: readonly NavScopeGroup[];
  /** When non-null, replaces the whole codes area (list + pagination)
   *  with this content — a page scope-group mode that is not a code
   *  filter (the Market Crowdedness page's 中小盘 study panel). Null
   *  keeps the codes list. */
  contentOverride?: ReactNode;
  // ---- Selection grain + PAIR channel + PICK GATE passthrough to the
  //      nav (2026-12-17, the Market Crowdedness page's 中小盘 pair mode;
  //      all optional, defaults = today's single-grain behavior) ----
  /** The nav's selection grain (undefined = "single"). */
  selection?: NavSelection;
  /** Which grains the page offers (the Selection row; renders only >1). */
  selectionOptions?: readonly NavSelection[];
  onSelectionChange?: (s: NavSelection) => void;
  /** The controlled PAIR pick list (only meaningful in the pair grain).
   *  When omitted alongside `pairSeed`, the shell owns the pair state
  *  (uncontrolled — seeded + normalized internally). */
  pairEntries?: PairNavEntry[];
  onPairEntriesChange?: (entries: PairNavEntry[]) => void;
  /** The UNCONTROLLED pair's seed — the theme leg's + the default broad
   *  leg's classification ids. The shell seeds the pair from the strategy
   *  tree once loaded, pins the theme leg, keeps the broad slot filled,
   *  and reports every (normalized) pair through onPairEntriesChange.
   *  Ignored when `pairEntries` is passed (fully controlled page). */
  pairSeed?: { themeIndustryId: string; broadIndustryId: string };
  /** The nav's CODE pick observer (2026-12-17, user-directed "on selected
   *  index from classification nav, the 中小盘 rotation does not render
   *  the corresponding index"): fired whenever the L3 index chip pick /
   *  code search changes, resolved to its classification family (the
   *  tree node holding the code; null when the pick clears or the code
   *  is unclassified). Pages drive per-index rendering from it. Only
   *  wired with the pair seed (the 中小盘 mode) — there an index pick in
   *  a broad family also SWAPS the pair's broad leg to that family (the
   *  filled chip matches the rendered leg), and a family pick clears the
   *  index pick (the last action wins). */
  onNavCodeChange?: (
    pick: { code: string; name: string; industryId: string } | null,
  ) => void;
  /** The node-level pick gate — refused L1/L2 chips render disabled. */
  isNodeAllowed?: NavNodeGate;
  /** The gate-refused chip's tooltip (default: the nav's code-refusal
   *  message). */
  disabledReason?: string;
  /** Override the nav's L3 row kind (`null` hides the row; undefined =
   *  itemKindFor(secType) — the shell's existing behavior). */
  itemKind?: NavItemKind | null;
  /** One panel card per visible code (sec_type narrowed — see FetchSecCodes). */
  renderCode: (c: { code: string; name: string; secType: PageSecType }) => ReactNode;
}

export default function SecCodesPageShell({
  title,
  subtitle,
  themesSources,
  dataLabel,
  onInvalidateCache,
  fetchCodes,
  fetchDebtCodes,
  renderDebtCode,
  emptyNoun,
  backPath,
  backLabel,
  refreshTooltip,
  errorPrefix,
  secTypes = ["etf", "index", "stock"],
  defaultSecType,
  pageSize = 1,
  extraScopeGroups,
  extraModeGroups,
  contentOverride,
  selection,
  selectionOptions,
  onSelectionChange,
  pairEntries,
  onPairEntriesChange,
  pairSeed,
  onNavCodeChange,
  isNodeAllowed,
  disabledReason,
  itemKind,
  renderCode,
}: SecCodesPageShellProps) {
  // Shared nav: sec_type toggle + code search + classification selection.
  const nav = useSecNav({
    themesSources,
    dataLabel,
    defaultSecType,
    onInvalidateCache,
  });

  // Page-specific state: the codes list + pagination.
  const [codesData, setCodesData] = useState<SecCodesListResponse | null>(null);
  const [codesLoading, setCodesLoading] = useState(true);
  const [page, setPage] = useState(1);

  // Fetch the codes list on sec_type/exchange change or refresh (the trees
  // themselves are loaded inside useSecNav). The narrow cast is safe — the
  // toggle lists of this shell's pages never contain "all" or "text"
  // (FetchSecCodes / PageSecType); the "debt" sec_type routes through the
  // page's debt hooks (curve-level codes; the security fetcher never sees
  // it). The fetch surfaces as a spinner: centered (replacing the would-be
  // misleading "No data" warning) while nothing is painted yet, small
  // (beside the count caption, stale panels stay) on a refetch.
  const pageSecType = nav.secType as PageSecType;
  useEffect(() => {
    // An unsettled nav state (sec_type not resolved yet) has nothing to
    // fetch — firing the codes fetch with no sec_type 400s the API
    // (caution 22555). Wait for the state to settle.
    if (!nav.secType) return;
    let cancelled = false;
    setCodesLoading(true);
    const load = nav.secType === "debt" && fetchDebtCodes
      ? fetchDebtCodes()
      : fetchCodes(pageSecType, nav.exchange);
    load
      .then((c) => {
        if (!cancelled) setCodesData(c);
      })
      .catch(() => {
        if (!cancelled) setCodesData(null);
      })
      .finally(() => {
        if (!cancelled) setCodesLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [nav.secType, nav.exchange, nav.refreshKey, fetchCodes, fetchDebtCodes, pageSecType]);

  // Back to page 1 whenever sec_type, selection, or search changes.
  useEffect(() => {
    setPage(1);
  }, [nav.secType, nav.searchCode, nav.sectorId, nav.industrySlug, nav.strategyId, nav.themeSlug, nav.exchange]);

  // ---- Filter codes by sector/industry OR strategy/theme, or by exact code
  //      search. Exchange filtering is applied at the BACKEND (both the
  //      themes tree and the codes list are filtered via matchesExchange),
  //      so no client-side exchange filtering is needed here. ----
  const {
    searchCode, sectorId, industrySlug, strategyId, themeSlug,
    sectors, strategies,
  } = nav;
  const { pageCodes, totalCodes } = useMemo(
    () => filterCodesByNav(codesData, {
      searchCode, sectorId, industrySlug, strategyId, themeSlug,
      sectors, strategies,
    }),
    [codesData, searchCode, sectorId, industrySlug, strategyId, themeSlug, sectors, strategies],
  );

  const totalPages = Math.max(1, Math.ceil(totalCodes / pageSize));
  const safePage = Math.min(page, totalPages);
  const visibleCodes = pageCodes.slice((safePage - 1) * pageSize, safePage * pageSize);

  // ---- The debt scope's TENOR next-level row (2026-12-01, user-directed
  //      "move Tenor to classification nav debt scope as the next level
  //      filter"): the anchored curve's registered tenors as chips UNDER
  //      the nav's Debt row — one pick per visible curve (the shell's
  //      debt pages render one panel per page), the pick resets when the
  //      anchored curve changes. The panels receive the effective tenor;
  //      their own chip rows are gone. ----
  const isDebtScope = nav.secType === "debt" && fetchDebtCodes != null && renderDebtCode != null;
  const anchorDebtCode =
    isDebtScope && visibleCodes.length > 0 ? visibleCodes[0].code : null;
  const [pickedDebtTenor, setPickedDebtTenor] = useState<string | null>(null);
  useEffect(() => {
    setPickedDebtTenor(null);
  }, [anchorDebtCode]);
  const anchorTenors = useMemo<readonly string[]>(() => {
    if (anchorDebtCode == null) return NO_DEBT_TENORS;
    const entry = codesData?.codes.find((c) => c.code === anchorDebtCode) as
      | SecDebtCodeEntry
      | undefined;
    return entry?.tenors ?? NO_DEBT_TENORS;
  }, [anchorDebtCode, codesData]);
  const effDebtTenor = useMemo<string | null>(() => {
    if (anchorTenors.length === 0) return null;
    if (pickedDebtTenor != null && anchorTenors.includes(pickedDebtTenor)) {
      return pickedDebtTenor;
    }
    return defaultDebtTenor(anchorTenors);
  }, [anchorTenors, pickedDebtTenor]);
  const debtTenorRow = anchorTenors.length > 0 ? (
    <ChipRow label="Tenor" chipSize="small">
      {anchorTenors.map((t) => (
        <Chip
          key={t}
          label={t}
          size="small"
          clickable
          color={effDebtTenor === t ? "primary" : "default"}
          variant={effDebtTenor === t ? "filled" : "outlined"}
          onClick={() => setPickedDebtTenor(effDebtTenor === t ? null : t)}
          sx={{ fontSize: "0.7rem", height: 22 }}
        />
      ))}
    </ChipRow>
  ) : undefined;

  // ---- The PAIR channel, UNCONTROLLED mode (2026-12-17, the Market
  //      Crowdedness page's 中小盘 pair selection): the page passes
  //      `pairSeed` ({themeIndustryId, broadIndustryId}) and OBSERVES the
  //      picks through onPairEntriesChange — the shell owns the state,
  //      seeds the default pair from the strategy tree once loaded, and
  //      normalizes every change: the THEME leg is pinned (the panel's
  //      subject; un-picking it re-pins) and the BROAD slot is
  //      replaceable (the last BROAD_ pick wins; a full pair's 3rd pick —
  //      the nav's FIFO eviction — swaps the broad leg instead of
  //      dropping the theme). Pages that pass `pairEntries` stay fully
  //      controlled (HedgePairs-style page-owned state) and none of this
  //      machinery engages. ----
  const [internalPair, setInternalPair] = useState<PairNavEntry[]>([]);
  const pairControlled = pairEntries != null;
  const pair = pairControlled ? pairEntries : internalPair;
  const findPairNode = useMemo(() => {
    return (
      industryId: string,
    ): { entry: PairNavEntry; sectorId: string } | null => {
      for (const s of nav.strategies) {
        for (const th of s.industries) {
          if (th.industry_id === industryId) {
            return {
              entry: {
                industryId: th.industry_id,
                label: th.industry_label,
                slug: th.industry_slug,
                isStrategy: true,
              },
              sectorId: s.sector_id,
            };
          }
        }
      }
      return null;
    };
  }, [nav.strategies]);
  useEffect(() => {
    if (!pairSeed || pairControlled) return;
    if (nav.strategies.length === 0) return;
    setInternalPair((prev) => {
      if (prev.length > 0) return prev;
      const theme = findPairNode(pairSeed.themeIndustryId)?.entry ?? null;
      if (!theme) return prev;
      const broad = findPairNode(pairSeed.broadIndustryId)?.entry ?? null;
      return broad ? [theme, broad] : [theme];
    });
  }, [pairSeed, pairControlled, nav.strategies, findPairNode]);
  // The pair change handler — controlled pages pass their own; the
  // uncontrolled mode normalizes (pin the theme leg, last BROAD_ pick
  // wins, the broad slot never empties once seeded) before storing and
  // emits the SAME normalized list to the observer. In the pair grain the
  // nav's L2 clicks only toggle the PICK (no drill-in — onThemeChange is
  // not called), so this handler ALSO moves the browse context to the
  // clicked chip (2026-12-17, user-directed "on index scope, should also
  // show index items beneath theme"): the L3 index row then follows the
  // chip the user last touched, its member indices rendered beneath the
  // theme row. (Controlled pages — HedgePairs — keep the exact legacy
  // no-drill behavior.)
  const handlePairChange = pairControlled
    ? onPairEntriesChange
    : (next: PairNavEntry[]) => {
        if (!pairSeed) {
          setInternalPair(next);
          onPairEntriesChange?.(next);
          return;
        }
        const theme =
          next.find((e) => e.industryId === pairSeed.themeIndustryId) ??
          pair.find((e) => e.industryId === pairSeed.themeIndustryId) ??
          (findPairNode(pairSeed.themeIndustryId)?.entry ?? null);
        if (!theme) {
          setInternalPair(next);
          onPairEntriesChange?.(next);
          return;
        }
        const broadPicks = next.filter((e) =>
          e.industryId.startsWith(BROAD_LEG_PREFIX),
        );
        const prevBroad = pair.find((e) =>
          e.industryId.startsWith(BROAD_LEG_PREFIX),
        );
        const broad =
          broadPicks.length > 0
            ? broadPicks[broadPicks.length - 1]
            : (prevBroad ??
              (findPairNode(pairSeed.broadIndustryId)?.entry ?? null));
        const normalized = broad ? [theme, broad] : [theme];
        setInternalPair(normalized);
        onPairEntriesChange?.(normalized);
        // Drill the browse context to the chip the user clicked (the pick
        // added to the nav's FIFO list, or — on a toggle-off, which the
        // normalization un-does — the chip the click removed).
        const removed = pair.find(
          (p) => !next.some((n) => n.slug === p.slug),
        );
        const added = next.find((n) => !pair.some((p) => p.slug === n.slug));
        const clicked = added ?? removed;
        if (clicked) {
          const node = findPairNode(clicked.industryId);
          if (node) {
            nav.handleStrategyChange(node.sectorId);
            nav.handleThemeChange(clicked.slug);
          }
        }
        // A family pick supersedes the index pick (last action wins): the
        // broad leg swaps to the family composite, so a stale L3 code
        // override must not keep rendering the old index.
        const prevBroadId = prevBroad?.industryId ?? null;
        const newBroadId = broad?.industryId ?? null;
        if (newBroadId && newBroadId !== prevBroadId) {
          nav.handleClearSearch();
        }
      };
  // The CODE pick observer: resolve the nav's L3 index chip pick / code
  // search to its classification family and report it. With the pair
  // seed active, an index pick in a broad family also swaps the pair's
  // broad leg to that family (the filled chip matches the rendered leg).
  const normSearch = useMemo(
    () => searchCode?.toUpperCase().replace(/\.(SS|SZ|SH|BJ|HK)$/i, "") ?? null,
    [searchCode],
  );
  useEffect(() => {
    if (!onNavCodeChange) return;
    if (!normSearch) {
      onNavCodeChange(null);
      return;
    }
    for (const s of nav.strategies) {
      for (const th of s.industries) {
        for (const it of th.items) {
          const codeNorm = it.code.toUpperCase().replace(/\.(SS|SZ|SH|BJ|HK)$/i, "");
          if (codeNorm === normSearch) {
            onNavCodeChange({ code: it.code, name: it.name, industryId: th.industry_id });
            // Pair-seed pages: an index pick in a broad family swaps the
            // pair's broad leg to that family (chip ↔ rendered leg stay
            // in sync; the theme leg is pinned regardless).
            if (pairSeed && !pairControlled && th.industry_id.startsWith(BROAD_LEG_PREFIX)) {
              const node = findPairNode(th.industry_id);
              if (node) {
                const themeNode = findPairNode(pairSeed.themeIndustryId);
                if (themeNode) {
                  setInternalPair((prev) =>
                    prev.some((e) => e.industryId === node.entry.industryId) &&
                    prev.some((e) => e.industryId === themeNode.entry.industryId)
                      ? prev
                      : [themeNode.entry, node.entry],
                  );
                }
              }
            }
            return;
          }
        }
      }
    }
    onNavCodeChange(null);
  }, [normSearch, nav.strategies, onNavCodeChange, pairSeed, pairControlled, findPairNode]);

  return (
    <SecNavShell
      nav={nav}
      title={title}
      backPath={backPath}
      backLabel={backLabel}
      subtitle={subtitle(nav.headerLabel)}
      secTypes={secTypes}
      refreshTooltip={refreshTooltip}
      errorPrefix={errorPrefix}
      navRows={debtTenorRow}
      extraScopeGroups={extraScopeGroups}
      extraModeGroups={extraModeGroups}
      selection={selection}
      selectionOptions={selectionOptions}
      onSelectionChange={onSelectionChange}
      pairEntries={pair}
      onPairEntriesChange={handlePairChange}
      isNodeAllowed={isNodeAllowed}
      disabledReason={disabledReason}
      itemKind={itemKind}
    >
      {contentOverride != null ? (
        contentOverride
      ) : codesLoading && codesData == null ? (
        <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
          <CircularProgress />
        </Box>
      ) : visibleCodes.length === 0 ? (
        <Alert severity="warning">
          {nav.searchCode
            ? `No data available for code: ${nav.searchCode}`
            : `No ${nav.secType.toUpperCase()} ${emptyNoun} in this sector/industry. (Run the Python populator for sec_type="${nav.secType}" first.)`}
        </Alert>
      ) : (
        <>
          <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
            <Typography variant="caption" color="text.secondary">
              {nav.searchCode
                ? `Search result for ${nav.searchCode}`
                : `${visibleCodes.length} of ${totalCodes} ${nav.secType.toUpperCase()}s on this page · page ${safePage}/${totalPages}`}
            </Typography>
            {codesLoading && (
              <CircularProgress size={14} sx={{ color: "text.secondary" }} />
            )}
          </Box>
          <Stack spacing={1.5} sx={{ mt: 0.5 }}>
            {visibleCodes.map((c) => (
              <Fragment key={c.code}>
                {nav.secType === "debt" && renderDebtCode ? (
                  renderDebtCode({
                    code: c.code,
                    name: c.name,
                    tenors: (c as SecDebtCodeEntry).tenors ?? [],
                    tenor: c.code === anchorDebtCode ? effDebtTenor : null,
                  })
                ) : (
                  renderCode({ code: c.code, name: c.name, secType: pageSecType })
                )}
              </Fragment>
            ))}
          </Stack>
          {!nav.searchCode && totalPages > 1 && (
            <Box sx={{ display: "flex", justifyContent: "center", pt: 2, pb: 1 }}>
              <Pagination
                count={totalPages}
                page={safePage}
                onChange={(_e, v) => setPage(v)}
                color="primary"
                showFirstButton
                showLastButton
              />
            </Box>
          )}
        </>
      )}
    </SecNavShell>
  );
}

/** The codes-filtering memo body — exact code search (suffix-insensitive),
 *  else strategy/theme tree intersection, else sector/industry tree
 *  intersection. */
function filterCodesByNav(
  codesData: SecCodesListResponse | null,
  nav: NavFilterState,
): { pageCodes: { code: string; name: string }[]; totalCodes: number } {
  const all = codesData?.codes ?? [];
  if (nav.searchCode) {
    const norm = nav.searchCode.toUpperCase().replace(/\.(SS|SZ|SH|BJ|HK)$/i, "");
    const match = all.find(
      (c) => c.code.toUpperCase().replace(/\.(SS|SZ|SH|BJ|HK)$/i, "") === norm,
    );
    return { pageCodes: match ? [match] : [], totalCodes: match ? 1 : 0 };
  }
  if (nav.strategyId) {
    const strategyCodes = new Set<string>();
    const strat = nav.strategies.find((s) => s.sector_id === nav.strategyId);
    if (strat) {
      for (const theme of strat.industries) {
        if (!nav.themeSlug || theme.industry_slug === nav.themeSlug || theme.industry_id === nav.themeSlug) {
          for (const item of theme.items) {
            strategyCodes.add(item.code);
          }
        }
      }
    }
    const wanted = all.filter((c) => strategyCodes.has(c.code));
    return { pageCodes: wanted, totalCodes: wanted.length };
  }
  const wantedSet = new Set<string>();
  for (const s of nav.sectors) {
    if (nav.sectorId && s.sector_id !== nav.sectorId) continue;
    for (const ind of s.industries) {
      if (nav.industrySlug && ind.industry_slug !== nav.industrySlug) continue;
      for (const item of ind.items) {
        wantedSet.add(item.code);
      }
    }
  }
  const wanted = all.filter((c) => wantedSet.has(c.code));
  return { pageCodes: wanted, totalCodes: wanted.length };
}
