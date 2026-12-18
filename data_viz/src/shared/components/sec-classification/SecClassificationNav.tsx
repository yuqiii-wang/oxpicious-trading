/**
 * SecClassificationNav — shared two-column security classification
 * navigator (the classification nav kit's PUBLIC ENTRY).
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
 * TREE SHAPES → SCOPE IMPLEMENTATIONS (2026-12-15 split, user-directed
 * "all scopes are in shared dir … a base nav component is to be inherited
 * and diff scope implementations are to be done"): the active Scope
 * option's `tree` picks ONE scope component from the TREE_SCOPES registry
 * below; every scope wraps the shared chrome of
 * ./SecClassificationNavBase (Scope/Selection rows, the Exchange rows —
 * normal, venue or the treeless locked row — and the preRows slot) and
 * composes its tree body from the shared pieces of ./navDerived (the chip
 * builders, the treesBlock, the L3 row, the pick gate, the defaults). The
 * derivation and the builders moved there VERBATIM — the rendered output
 * of every shape is unchanged:
 *
 *   - "full"          (./scopeFullTree) — the drill-down navigator +
 *                       exchange row + L3 items + Similar Indices
 *   - "l1"            (./scopeL1Aggregate) — the L1-aggregate variant
 *                       (Sector / Strategy rows only; ONE L1 pick in
 *                       either column IS the leaf scope through
 *                       onSectorChange)
 *   - "text"          (./scopeTextCorpus) — the TEXT-CORPUS tree: chips
 *                       count corpus rows (articles / QA) per industry /
 *                       theme; no exchange row, no L3 row, and each L1 row
 *                       leads with an "All (N)" tag — the unscoped pick
 *                       that clears both columns and stays filled while
 *                       neither holds an L1 pick (an L1 chip cannot be
 *                       un-picked by re-clicking, so without the tag the
 *                       corpus scope could never return to the unscoped
 *                       view); the `corpusPanel` (the news origin cascade,
 *                       NewsClassificationPanel) renders BENEATH the
 *                       trees — the trees are never folded (2026-11-30,
 *                       user-directed "do not fold sector nor strategy,
 *                       but add scope to do filter": the page's Scope row
 *                       picks which classification family does the
 *                       filtering)
 *   - "exchange-only" (./scopeExchangeOnly) — ONE Exchange row (the
 *                       plotted entities ARE the exchanges — Margin
 *                       Trends), options overridable via `exchangeOptions`
 *   - "options"       (./scopeOptionsVenue) — flat venue row (SZSE / SSE /
 *                       CFFEX) → L3 underlying chips, no Sector/Strategy
 *                       columns
 *   - "futures"       (./scopeFuturesProducts) — venue row (All / CFFEX /
 *                       HKEX / SGX) + single-column L1 contract-type row
 *                       (All / 股指期货 / 国债期货) → L3 futures product
 *                       chips
 *   - "none"          (./scopeTreeless) — tree-less: only the toggle rows
 *                       (+ the locked Exchange row when the scope wants it
 *                       — the "all" sec_type's market-wide read)
 *
 * THE PICK GATE (`isNodeAllowed` + the L3 shorthand `isItemAllowed`): a
 * refused node or item renders DISABLED with `itemDisabledReason` as its
 * tooltip (position-aware in the pair selection — `at.slot` is the leg the
 * click would fill). Disabling propagates bottom-up: when every button in a
 * sub-menu is disabled, its parent button renders DISABLED as well (L3 items
 * → L2 industry/theme → L1 sector/strategy).
 *
 * Style customization: `sx` (outer Stack), `chipSize` ("small" | "medium"),
 * `density` ("compact" | "comfortable"), `showExchange` (default true; the
 * scope option's `hideExchange` wins when set).
 *
 * Split history (each step re-assembled unchanged): 2026-10-20 the labeled
 * chip row (./ChipRow), the default selection (./useNavDefaults), the L3
 * item collection (./navItems) and the page-size/default tables
 * (./constants); 2026-12-15 the derivation + builders (./navDerived), the
 * chrome (./SecClassificationNavBase) and the per-scope implementations
 * (./scope*.tsx).
 */
import { useNavDerived, type NavDerived, type Props } from "./navDerived";
import ScopeExchangeOnly from "./scopeExchangeOnly";
import ScopeFullTree from "./scopeFullTree";
import ScopeFuturesProducts from "./scopeFuturesProducts";
import ScopeL1Aggregate from "./scopeL1Aggregate";
import ScopeOptionsVenue from "./scopeOptionsVenue";
import ScopeTextCorpus from "./scopeTextCorpus";
import ScopeTreeless from "./scopeTreeless";
import type { NavTree } from "./navScope";

// Re-exported for the pages that type against it (e.g. Hedge Pairs' pair
// channel) — the pair data channel rides this entry's props.
export type { PairNavEntry } from "./navDerived";

/** The tree shape → scope implementation registry. Each scope is a thin
 *  component over the shared base chrome, keyed by the NavTree its Scope
 *  option declares. */
const TREE_SCOPES: Record<NavTree, (props: { d: NavDerived }) => JSX.Element> = {
  full: ScopeFullTree,
  l1: ScopeL1Aggregate,
  text: ScopeTextCorpus,
  "exchange-only": ScopeExchangeOnly,
  options: ScopeOptionsVenue,
  futures: ScopeFuturesProducts,
  none: ScopeTreeless,
};

// ---------------------------------------------------------------------------
// Main component — resolve the active tree shape, render its scope
// ---------------------------------------------------------------------------
export default function SecClassificationNav(props: Props) {
  const d = useNavDerived(props);
  const Scope = TREE_SCOPES[d.navTree];
  return <Scope d={d} />;
}
