import type { PbocMonthlyResponse } from "@shared/types";

/** Props of one monthly panel of the Macro page's CN region: the PBoC
 *  monthly payload (GET /api/pboc/stats, full history — the time slider
 *  windows it locally), the page-measured chart width for the zoom-aware
 *  month ticks, and the classification nav's series pick. */
export interface PbocMonthlyPanelProps {
  data: PbocMonthlyResponse;
  chartWidth?: number;
  /** The nav's picked series (the page's `focusCode`): a panel plotting
   *  that code narrows to it — that one series on one axis; null / absent
   *  plots the whole panel. */
  focusCode?: string | null;
}
