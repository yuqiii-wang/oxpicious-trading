/**
 * navGate — the classification nav's PICK GATE (2026-11-30, user-directed
 * "apply disable style to classification nav that certain btns are not
 * clickable, e.g., some only allow broadmarket as the 2nd options").
 *
 * One rule replaces the three ad-hoc mechanisms (the L3-only item gate, the
 * pair-ratio dropdown filtering, Hedge Pairs' silent null guard):
 *
 *   A nav button is clickable only if it is an allowed pick or leads to
 *   one. Everything else renders DISABLED — count still visible, greyed,
 *   with `disabledReason` as its tooltip.
 *
 * Bottom-up propagation (2026-12-01, user-directed "if sub menu all btns are
 * disabled, the parent btn should be disabled as well in UI"):
 *   - L3 item → disabled when the gate refuses `(industryId, code)`
 *   - L2 industry / theme → disabled when refused directly OR when L3 is shown
 *     and every child item is disabled
 *   - L1 sector / strategy → disabled when L2 is shown and every child
 *     industry/theme is disabled (or refused directly in the L1-only tree)
 *
 * The gate is POSITION-AWARE: in the pair selection `at.slot` is the pair
 * leg the click would fill (0 = subject, 1 = benchmark), so "the second leg
 * must be broad-market" greys every other chip only for that pick — and a
 * node already picked as leg 1 is refused as leg 2.
 */
import type { IndustryNode, SectorNode } from "@shared/types";
import type { NavSelection } from "./navScope";

/** What a click would pick: an L2 node (industry / theme — identified by
 *  its industry_id) or an L3 item (a security code under a node). */
export interface NavGatePick {
  kind: "node" | "item";
  /** The unified classification id (node id; an item carries its node's). */
  industryId: string;
  /** The item's code (kind "item"). */
  code?: string;
}

/** Where the click would land. */
export interface NavGateAt {
  /** The active selection grain. */
  selection: NavSelection;
  /** In the pair selection, the pair leg the click would fill (0 = subject
   *  / pick 1, 1 = benchmark / pick 2). 0 otherwise. */
  slot: number;
}

/** The node-level gate — L1/L2 chips (and, through them, an L1 whose every
 *  child is disabled renders disabled too). */
export type NavNodeGate = (pick: NavGatePick, at: NavGateAt) => boolean;

/** Composed predicate returned by `pickAllowed`. */
export type NavPickPredicate = (pick: NavGatePick, at: NavGateAt) => boolean;

/** Compose the nav's two gates into one predicate for a click: the L3
 *  shorthand (`isItemAllowed`, code-only — the `isCodeAllowed` contract
 *  pages already pass through useSecNav) AND the position-aware node gate
 *  must both admit the pick. An unset gate admits everything. */
export function pickAllowed(
  isItemAllowed: ((code: string) => boolean) | undefined,
  isNodeAllowed: NavNodeGate | undefined,
): NavPickPredicate {
  return (pick, at) => {
    if (isItemAllowed && pick.code !== undefined && !isItemAllowed(pick.code)) {
      return false;
    }
    if (isNodeAllowed && !isNodeAllowed(pick, at)) return false;
    return true;
  };
}

/** Whether a single L3 item button is enabled. */
export function isItemEnabled(
  gate: NavPickPredicate,
  industryId: string,
  code: string,
  at: NavGateAt,
): boolean {
  return gate({ kind: "item", industryId, code }, at);
}

/** Whether an L2 node button (Industry / Theme) is enabled. Refused when the
 *  node gate rejects it directly, OR when the L3 item menu is active and
 *  every child item button is disabled. */
export function isIndustryEnabled(
  gate: NavPickPredicate,
  ind: IndustryNode,
  at: NavGateAt,
  hasL3Items: boolean,
  itemGated = false,
): boolean {
  if (!gate({ kind: "node", industryId: ind.industry_id }, at)) {
    return false;
  }
  if (hasL3Items && (ind.items.length > 0 || itemGated)) {
    return ind.items.some((it) =>
      isItemEnabled(gate, ind.industry_id, it.code, at),
    );
  }
  return true;
}

/** Whether an L1 node button (Sector / Strategy) is enabled. When the L2
 *  sub-menu is active, enabled iff at least one child L2 button is enabled;
 *  otherwise (L1-only tree) checked directly against the gate. */
export function isSectorEnabled(
  gate: NavPickPredicate,
  sector: SectorNode,
  at: NavGateAt,
  hasL2Menu: boolean,
  hasL3Items: boolean,
  itemGated = false,
): boolean {
  if (hasL2Menu && (sector.industries.length > 0 || itemGated)) {
    return sector.industries.some((ind) =>
      isIndustryEnabled(gate, ind, at, hasL3Items, itemGated),
    );
  }
  return gate({ kind: "node", industryId: sector.sector_id }, at);
}
