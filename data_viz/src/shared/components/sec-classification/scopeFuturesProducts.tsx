/**
 * scopeFuturesProducts — the classification nav's FUTURES tree shape: the
 * base chrome's venue row (All / CFFEX / HKEX / SGX) → a single-column L1
 * contract-type row (All / 股指期货 / 国债期货) → the L3 futures product
 * chips — no Strategy column, no L2 row. The contract-type row is the
 * shared derivation's sectorRow (with its "All" tag while more than one
 * venue is loaded), and "All" widens the contract-type row while keeping
 * the active product selected (futures charts always target one concrete
 * product).
 */
import SecClassificationNavBase from "./SecClassificationNavBase";
import type { NavDerived } from "./navDerived";

export default function ScopeFuturesProducts({ d }: { d: NavDerived }) {
  return (
    <SecClassificationNavBase d={d}>
      {/* The contract-type row (the treesBlock's single column — the L2
          rows are dropped in this shape). */}
      {d.treesBlock}
      {/* The venue's product chips. */}
      {d.renderItems()}
      {d.navRows}
    </SecClassificationNavBase>
  );
}
