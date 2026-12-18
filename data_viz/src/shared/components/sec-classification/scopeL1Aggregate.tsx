/**
 * scopeL1Aggregate — the classification nav's L1-AGGREGATE tree shape (ex
 * the sector scope): the Sector / Strategy rows only — ONE L1 pick in
 * either column IS the leaf scope (both land on onSectorChange through the
 * single scope channel, ./navDerived's handleSectorClick/handleStrategyClick)
 * — with no L2 drill-down rows and no L3 row.
 */
import SecClassificationNavBase from "./SecClassificationNavBase";
import type { NavDerived } from "./navDerived";

export default function ScopeL1Aggregate({ d }: { d: NavDerived }) {
  return (
    <SecClassificationNavBase d={d}>
      {d.treesBlock}
      {d.navRows}
    </SecClassificationNavBase>
  );
}
