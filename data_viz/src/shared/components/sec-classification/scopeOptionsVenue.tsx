/**
 * scopeOptionsVenue — the classification nav's OPTIONS-UNDERLYING tree
 * shape: a FLAT venue row (ETF · SZSE / ETF · SSE / Index · CFFEX — the
 * base chrome's Exchange row, options overridable) → the L3 underlying
 * chips, with no Sector/Strategy columns and no L2 row. Those pages always
 * target one concrete underlying (the All chip hidden in single-select).
 */
import SecClassificationNavBase from "./SecClassificationNavBase";
import type { NavDerived } from "./navDerived";

export default function ScopeOptionsVenue({ d }: { d: NavDerived }) {
  return (
    <SecClassificationNavBase d={d}>
      {/* The venue's underlying chips (the L3 row; `sectors` carries the
          venues as its L1 groups). */}
      {d.renderItems()}
      {d.navRows}
    </SecClassificationNavBase>
  );
}
