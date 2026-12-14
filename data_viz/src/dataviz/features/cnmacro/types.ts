import type { DebtDailyResponse } from "@shared/types";

/** Props of the Macro page's CN-region PBoC chart panels: the debt family's
 *  daily payload (GET /api/debt — one row per interbank session; the PBoC
 *  leaf columns ride in it), the PBoC-operation tooltip context built by
 *  lib/debtMarkers.buildMarkerMap, and the page-measured chart width for the
 *  zoom-aware date ticks. */
export interface PbocPanelProps {
  data: DebtDailyResponse;
  markerMap: Map<string, string[]>;
  chartWidth?: number;
}
