/**
 * scopeTreeless — the classification nav's TREE-LESS shape ("none", ex the
 * `all` sec_type): only the base chrome's toggle rows plus the LOCKED
 * Exchange row (every exchange chip rendered selected — all exchanges in
 * scope, nothing can be unticked), then the page's navRows. No tree
 * columns, no L3 row.
 */
import SecClassificationNavBase from "./SecClassificationNavBase";
import type { NavDerived } from "./navDerived";

export default function ScopeTreeless({ d }: { d: NavDerived }) {
  return (
    <SecClassificationNavBase d={d}>
      {d.navRows}
    </SecClassificationNavBase>
  );
}
