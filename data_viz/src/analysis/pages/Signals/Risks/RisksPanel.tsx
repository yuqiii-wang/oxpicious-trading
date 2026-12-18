/**
 * RisksPanel — the Risks page's PER-SECURITY content: the shared
 * forecast-rule kit's host panel bound to the Risks family
 * configuration (./risksFamily, 2026-12-14 user-directed "refactor and
 * simplify analysis signals risks to reference valuation rules"). The
 * § 0 stack — the RISK TYPE pick strip, the RULES above the chart, the
 * curves chart (one risk curve per rule, with the ad-hoc Build /
 * Update button), the PERFORMANCE HISTORY below it — is
 * `risksFamily.Panel`; this file is the page's stable mount point.
 */
import type { RiskSecType } from "@shared/types";
import { risksFamily } from "./risksFamily";

interface Props {
  secType: RiskSecType;
  code: string;
  name: string;
  refreshKey: number;
}

export default function RisksPanel({ secType, code, name, refreshKey }: Props) {
  const Panel = risksFamily.Panel;
  return <Panel secType={secType} code={code} name={name} refreshKey={refreshKey} />;
}
