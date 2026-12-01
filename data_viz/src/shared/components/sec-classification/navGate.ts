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
 * The gate is POSITION-AWARE: in the pair selection `at.slot` is the pair
 * leg the click would fill (0 = subject, 1 = benchmark), so "the second leg
 * must be broad-market" greys every other chip only for that pick — and a
 * node already picked as leg 1 is refused as leg 2.
 */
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
 *  child is refused renders muted-but-clickable: browsing is always
 *  allowed, picking is not). */
export type NavNodeGate = (pick: NavGatePick, at: NavGateAt) => boolean;

/** Compose the nav's two gates into one predicate for a click: the L3
 *  shorthand (`isItemAllowed`, code-only — the `isCodeAllowed` contract
 *  pages already pass through useSecNav) AND the position-aware node gate
 *  must both admit the pick. An unset gate admits everything. */
export function pickAllowed(
  isItemAllowed: ((code: string) => boolean) | undefined,
  isNodeAllowed: NavNodeGate | undefined,
): (pick: NavGatePick, at: NavGateAt) => boolean {
  return (pick, at) => {
    if (isItemAllowed && pick.code !== undefined && !isItemAllowed(pick.code)) {
      return false;
    }
    if (isNodeAllowed && !isNodeAllowed(pick, at)) return false;
    return true;
  };
}
