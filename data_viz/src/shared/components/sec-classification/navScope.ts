/**
 * navScope — the Scope/Mode descriptor types and the sec-type shape table.
 *
 * The classification nav's toggles are consolidated into TWO labeled rows at
 * the top of the nav (2026-11-30 refactor, user-directed "rename and
 * refactor to migrate mode to scope, for mode it should be single/pair/multi
 * selection"):
 *
 *   Scope — WHICH UNIVERSE the nav navigates: the sec_type plus any page
 *   scope (Hedge Pairs' Industry|Debt, Sentiments' Market|Classified, the AI
 *   page's corpus …). Each option carries the TREE SHAPE it loads and
 *   whether the Exchange row applies (a yield curve / an article has no
 *   listing venue). The row hides when the page offers a single option.
 *
 *   Selection — the SELECTION GRAIN only: `single` (one leaf per column,
 *   mutually exclusive), `pair` (an ordered two-entry pick across both
 *   columns, a 3rd pick drops the oldest) or `multi` (ticking picks that
 *   persist across sector switches). The row hides when only single is
 *   offered.
 *
 * The resulting picks are the page's selection STATE — pages keep owning
 * it; this module only describes the toggles and the tree shape.
 */
import type { ReactNode } from "react";
import type { SecNavSecType } from "@/shared/components/sec-nav/types";

/** How much of the classification tree a scope's active option shows.
 *  - `full`          — the L1 rows + L2 drill-down (+ L3 items when itemKind is set)
 *  - `l1`            — the L1-aggregate variant (Sector / Strategy rows only,
 *                      one L1 pick IS the leaf scope; ex the sector scope)
 *  - `text`          — the TEXT-CORPUS variant: chips count corpus rows
 *                      (articles / QA) per industry / theme, no exchange row,
 *                      no L3 row, an "All (N)" tag per L1 row (ex the news
 *                      scope)
 *  - `exchange-only` — ONE Exchange row, no tree (the Margin Trends
 *                      exchange attribution)
 *  - `none`          — tree-less: only the toggle rows (+ locked Exchange
 *                      row when applicable; ex the `all` sec_type) */
export type NavTree = "full" | "l1" | "text" | "exchange-only" | "none";

/** Selection grain (the Selection row). */
export type NavSelection = "single" | "pair" | "multi";

/** What a multi selection's pick accumulates: `both` = L2 nodes + L3 items
 *  (the Market Beta / Opposite-Industry merged view), `items` = L3 items
 *  only while the L2 chips stay a single-select browse context (the AI
 *  Summary subject list). Ignored outside multi. */
export type NavPick = "both" | "items";

/** One button of a Scope group. */
export interface NavScopeOption<T extends string = string> {
  value: T;
  label: ReactNode;
  /** The tree shape this option loads (default "full"). */
  tree?: NavTree;
  /** Hide the Exchange row while this option is active (a yield curve or
   *  an article has no listing venue). */
  hideExchange?: boolean;
  /** Disable this one button (greyed + unclickable; e.g. a scope the
   *  current selection cannot serve). */
  disabled?: boolean;
}

/** One exclusive button group of the nav's Scope row — the sec_type group
 *  the shell builds is group #1; pages append their own groups after it. */
export interface NavScopeGroup<T extends string = string> {
  /** Stable key (also the ToggleButtonGroup aria-label suffix). */
  key: string;
  options: readonly NavScopeOption<T>[];
  /** The active value (null = none of this group's options is active). */
  value: T | null;
  onChange: (next: T) => void;
  /** Disable every button of the group (the scope is locked by the page). */
  disabled?: boolean;
}

/** The per-sec_type tree shape + exchange visibility the nav derives when a
 *  scope group's active option does not declare its own. */
export const SEC_TYPE_SHAPE: Record<
  SecNavSecType,
  { tree: NavTree; hideExchange: boolean }
> = {
  all: { tree: "none", hideExchange: false },
  etf: { tree: "full", hideExchange: false },
  index: { tree: "full", hideExchange: false },
  stock: { tree: "full", hideExchange: false },
  industry: { tree: "full", hideExchange: false },
  // debt — the ChinaBond yield-curve scope: the full curve tree, but a
  // curve has no listing venue (ex the debt sec_type scope).
  debt: { tree: "full", hideExchange: true },
  // text — the text-corpus scope (news / AI QA): chips count corpus rows,
  // no exchange row (ex the news scope).
  text: { tree: "text", hideExchange: true },
};

/** The sec_type button labels (the Scope row's first group). */
export const SEC_TYPE_LABELS: Record<SecNavSecType, string> = {
  all: "All",
  etf: "ETF",
  index: "Index",
  stock: "Stock",
  industry: "Industry",
  debt: "Debt",
  text: "Text",
};

/** The L3 security-level row kind for a sec_type (undefined = no L3 row;
 *  the text corpus and the tree-less `all` have none). Shared by the shell
 *  and the AI Summary page (ex `itemKindFor` in its helpers). */
export function itemKindFor(
  secType: SecNavSecType,
): "ETF" | "Index" | "Stock" | "Industry" | "Debt" | undefined {
  switch (secType) {
    case "etf": return "ETF";
    case "index": return "Index";
    case "stock": return "Stock";
    case "industry": return "Industry";
    case "debt": return "Debt";
    default: return undefined; // "all" | "text"
  }
}

/** The Scope row renders only when the page offers MORE THAN ONE option in
 *  total across its groups (hide-when-single, user-directed "if just
 *  single, ok to hide mode" — applied to the Scope row alike). */
export function scopeRowVisible(groups: readonly NavScopeGroup[]): boolean {
  return groups.reduce((n, g) => n + g.options.length, 0) > 1;
}

/** The display label of a NavSelection (the Selection row's buttons). */
export const NAV_SELECTION_LABELS: Record<NavSelection, string> = {
  single: "Single",
  pair: "Pair",
  multi: "Multi",
};
