/**
 * Shared types for the analysis classification-nav kit (SecNavShell +
 * useSecNav + SecTypeToggle).
 */
import type { SectorNode, StrategyNode } from "@shared/types";

/** Security type across all analysis pages — the sec_type toggle value.
 *  "industry" = the composite industry entities (code = industry_id; their
 *  classification is read THROUGH stats.sec_classification grouped by
 *  industry_id — LEFT column = industry-primary ids under their sector,
 *  RIGHT column = strategy-primary ids under their strategy/theme).
 *  "all" = NO classification scope (market-wide): the nav collapses to the
 *  Exchange row rendered locked all-selected (every exchange in scope,
 *  nothing clickable); pages need no themes source for it.
 *  "debt" = the ChinaBond yield-curve scope — a SCOPE, not a security
 *  type: the nav shows the yield-curve classification tree (sector
 *  中债收益率曲线 → the curve families → the curves as L3 items; a picked
 *  code is a curve key such as `cgb` / `mtn_aaa`, read through the debt
 *  endpoints — never through a per-sec_type one).
 *  "text" = the TEXT-CORPUS scope (2026-11-30, renamed from the News
 *  page's borrowed "index" key): the nav's text-corpus tree — chips count
 *  corpus rows (articles / AI QA) per industry / theme; no exchange row,
 *  no L3 row. Covers BOTH the news and the AI corpora. */
export type SecNavSecType = "all" | "etf" | "index" | "stock" | "industry" | "debt" | "text";

/** Themes endpoints for ONE sec_type — a page plugs in its own backend routes. */
export interface SecNavThemesSource {
  /** LEFT column — L1 sector → L2 industry tree. */
  themes: (exchange: string | null) => Promise<SectorNode[]>;
  /** RIGHT column — parallel L1 strategy → L2 theme tree. */
  strategyThemes: (exchange: string | null) => Promise<StrategyNode[]>;
  /** Drops this source's cached tree responses — called from refresh()
   *  BEFORE the trees reload, so a source's own cache key (which a page's
   *  onInvalidateCache may not know) never outlives the refresh. Optional. */
  invalidate?: () => void;
}

export interface UseSecNavOptions {
  /** Themes endpoints per sec_type; keys without an entry can't be loaded. */
  themesSources: Partial<Record<SecNavSecType, SecNavThemesSource>>;
  /** Initial sec_type (and the only one for single-sec-type pages). Default "index". */
  defaultSecType?: SecNavSecType;
  /** Label in the not-found message: `Code not found in ${SEC} ${dataLabel} data`. Default "classification". */
  dataLabel?: string;
  /** The selection grain the nav renders in its Selection row (2026-11-30
   *  Scope/Selection consolidation; the grain prop renamed mode →
   *  selection). Decides the cross-column clears: `single` and
   *  `multi`+`pick:"items"` keep the columns mutually exclusive, `pair`
   *  and `multi`+`pick:"both"` let both contribute to one merged view.
   *  Unset = "single" (the classic exclusive columns). */
  selection?: "single" | "pair" | "multi";
  /** What a multi selection's pick accumulates (see navScope.NavPick). */
  pick?: "both" | "items";
  /** Called from refresh() before bumping refreshKey — pages invalidate their API cache here. */
  onInvalidateCache?: () => void;
  /** The page's CODE SCOPE (opt-in — the universe the page's analysis
   *  actually covers; e.g. the Debt tab's Equity-Bond Premium page enables
   *  only the broad-market flagship indices). When set: an L3 item chip
   *  whose code fails the predicate renders DISABLED with
   *  `codeRefusedMessage` as its tooltip (the Similar-Indices jump refuses
   *  it too), the code search / an item pick / an external code jump of a
   *  refused code is refused (the search reports `refusal`), and the nav's
   *  default pick skips refused items. Unset = every code allowed — no
   *  other page changes. */
  isCodeAllowed?: (code: string) => boolean;
  /** The disabled chip's tooltip, and the lead-in of a search refusal
   *  (default "Outside this page's scope"). */
  codeRefusedMessage?: string;
}

/** Everything SecNavShell needs to render the nav, plus what pages filter on. */
export interface SecNavState {
  // Classification data
  sectors: SectorNode[];
  strategies: StrategyNode[];
  loading: boolean;
  error: string | null;
  /** A search / jump REFUSED by the page's code scope (`<message>: <code>`);
   *  null once a code is picked or the search cleared. Unlike `error`, a
   *  refusal does not hide the page content — the current pick stands. */
  refusal: string | null;
  /** The page's code scope (undefined = every code allowed) — the shell
   *  forwards it to SecClassificationNav's item gate. */
  isCodeAllowed?: (code: string) => boolean;
  codeRefusedMessage: string;

  // Selection state
  secType: SecNavSecType;
  sectorId: string | null;
  industrySlug: string | null;
  exchange: string | null;
  strategyId: string | null;
  themeSlug: string | null;
  searchCode: string | null;

  setSecType: (t: SecNavSecType) => void;

  // Code search (resolves against BOTH trees)
  handleSearch: (code: string) => void;
  handleClearSearch: () => void;

  /** Set the active code DIRECTLY, without classification-tree
   *  resolution — for external jumps (e.g. a search that
   *  resolves a code which exists in the data universe but not in the
   *  nav trees). Clears the nav error; leaves tree highlights
   *  untouched. */
  handleCodeJump: (code: string) => void;

  // Nav handlers (clear searchCode on change; LEFT/RIGHT columns are
  // mutually exclusive)
  handleSectorChange: (id: string | null) => void;
  handleIndustryChange: (slug: string | null) => void;
  handleStrategyChange: (id: string | null) => void;
  handleThemeChange: (slug: string | null) => void;
  handleExchangeChange: (ex: string | null) => void;

  // Item selection from L3 chips
  onItemSelected: (code: string) => void;
  onClearItemSelection: () => void;

  // Manual refresh: onInvalidateCache() + bump refreshKey (reloads the trees).
  // refreshKey is also exposed so pages can re-fetch their own per-selection
  // data (codes lists etc.) on the same cycle.
  refresh: () => void;
  refreshKey: number;

  /** "Sector / Industry" label of the active selection (or strategy/theme). */
  headerLabel: string;

  /** Display name for a code, looked up across both trees (suffix-normalized). */
  findItemName: (code: string) => string | undefined;
}
