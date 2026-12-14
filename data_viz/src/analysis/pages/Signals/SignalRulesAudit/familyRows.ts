/**
 * The consolidated family table's ROW MODEL (pure): one row per signal
 * family — the census counts, each side's mean confidence, the family's
 * co-firing partners (the ordered-pair rows where it is the base, with
 * the mirror pair's reverse overlap looked up) and its per-sub-type
 * buy/sell split. The page composes three responses into these rows;
 * the table only renders them.
 */
import { signalSubWord } from "@/shared/components/signal-code-trend/families";
import type {
  SignalOverlapAuditRow,
  SignalSideSplitRow,
  SignalTypeAuditRow,
} from "@shared/types";
import { familyLabel } from "./format";

/** One co-firing partner: B also fired on this family's signal days. */
export interface CoFire {
  code: number;
  family: string;
  /** Of THIS family's signal days, the fraction B also fired on. */
  overlap: number;
  /** The mirror pair: of B's signal days, the fraction this family fired on. */
  reverse: number;
  /** overlap / chance expectation — > 1 = structural co-firing. */
  lift: number;
  same: number;
  opposite: number;
}

/** One sub type's buy/sell split for the period. */
export interface SubSplit {
  code: number;
  label: string;
  n_buy: number;
  n_sell: number;
  cells_buy: number;
  cells_sell: number;
  /** Current VETO cells per side — REJECT-tier verdicts and no-action
   *  invalidation rules (is_valid FALSE with a real action). */
  reject_buy: number;
  reject_sell: number;
}

export interface FamilyAuditRow {
  signal_type: number;
  family: string;
  n_events: number;
  n_buy: number;
  n_sell: number;
  signal_universe: number;
  conf_buy_bp: number | null;
  conf_sell_bp: number | null;
  /** Partners sorted lift desc — the structural co-firers first. */
  coFires: CoFire[];
  subSplits: SubSplit[];
  n_same: number;
  n_opposite: number;
}

export function buildFamilyRows(
  census: SignalTypeAuditRow[],
  overlap: SignalOverlapAuditRow[],
  splits: SignalSideSplitRow[],
): FamilyAuditRow[] {
  const reverse = new Map<number, SignalOverlapAuditRow>();
  for (const p of overlap) {
    reverse.set(p.signal_type * 1000 + p.other_signal_type, p);
  }
  // A family with no signal days in the period is no partner: the
  // overlap rows of a retired family (and of a family that never
  // co-fires — zero shared days) stay out of the table.
  const live = new Set(census.map((r) => r.signal_type));
  const isPartner = (p: SignalOverlapAuditRow): boolean =>
    p.n_overlap > 0 && live.has(p.other_signal_type);
  return census.map((r) => {
    const mine = overlap.filter((p) => p.signal_type === r.signal_type && isPartner(p));
    const coFires: CoFire[] = mine
      .map((p) => ({
        code: p.other_signal_type,
        family: familyLabel(p.other_signal_type_label, p.other_signal_type),
        overlap: p.overlap_pct,
        reverse: reverse.get(p.other_signal_type * 1000 + p.signal_type)?.overlap_pct ?? 0,
        lift: p.lift,
        same: p.n_same_action,
        opposite: p.n_opposite_action,
      }))
      .sort((a, b) => b.lift - a.lift);
    const family = familyLabel(r.signal_type_label, r.signal_type);
    return {
      signal_type: r.signal_type,
      family,
      n_events: r.n_events,
      n_buy: r.n_buy,
      n_sell: r.n_sell,
      signal_universe: r.signal_universe,
      conf_buy_bp: r.conf_buy_bp,
      conf_sell_bp: r.conf_sell_bp,
      coFires,
      subSplits: splits
        .filter((s) => s.signal_type === r.signal_type)
        .map((s) => ({
          code: s.signal_sub_type,
          label: signalSubWord(r.signal_type_label ?? "", s.signal_sub_type_label ?? String(s.signal_sub_type)),
          n_buy: s.n_buy,
          n_sell: s.n_sell,
          cells_buy: s.cells_buy,
          cells_sell: s.cells_sell,
          reject_buy: s.reject_buy,
          reject_sell: s.reject_sell,
        })),
      n_same: mine.reduce((acc, p) => acc + p.n_same_action, 0),
      n_opposite: mine.reduce((acc, p) => acc + p.n_opposite_action, 0),
    };
  });
}
