/**
 * ValuationPanel — the Valuation page's PER-SECURITY content: the
 * shared forecast-rule kit's host panel bound to the Valuation family
 * configuration (./valuationFamily, 2026-12-14 user-directed "refactor
 * and simplify analysis signals risks to reference valuation rules").
 * The § 0 stack — the VALUATION TYPE pick strip, the RULES above the
 * chart (one row per rule, a (valuation type, sub type) pair), the
 * curves chart (one valuation curve per rule, carrying the AD-HOC RUN
 * button), the PERFORMANCE HISTORY below it — is
 * `valuationFamily.Panel`; this file is the page's stable mount point.
 */
import type { ValuationSecType } from "@shared/types";
import { valuationFamily } from "./valuationFamily";

interface Props {
  secType: ValuationSecType;
  /** The exact analysis.valuation key (debt: the '<curve>_<tenor>' series). */
  code: string;
  name: string;
  /** The nav Refresh's bump — remounts the fetches. */
  refreshKey: number;
}

export default function ValuationPanel(
  { secType, code, name, refreshKey }: Props,
) {
  const Panel = valuationFamily.Panel;
  return <Panel secType={secType} code={code} name={name} refreshKey={refreshKey} />;
}
