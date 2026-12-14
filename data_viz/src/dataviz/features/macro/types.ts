/**
 * The Macro page's region contract — the page is ONE classification-nav
 * scope (`macro`: L1 region US 美国宏观 / GLOBAL 全球宏观 / CN 中国宏观 →
 * L2 asset class → L3 series) whose content is shown by the nav selection:
 * each region declares the panels it mounts and the classified series
 * every panel plots, and the nav picks the panels (the registry + the
 * resolver live in ./regions.ts).
 */

/** One content panel of a region and the classified macro series it plots
 *  (`stats.macro_classification.code`). The classification nav narrows the
 *  page BY these codes: an L3 (series) pick mounts the panels plotting the
 *  series, an L2 (asset class) pick the panels plotting any of the class's
 *  series. No scope list lives outside these declarations. */
export interface MacroPanelSpec {
  /** Region-unique id — the region component mounts its panel by it. */
  id: string;
  codes: readonly string[];
}

/** What the Macro page passes every region it mounts. */
export interface MacroRegionProps {
  /** The region's panels to mount (ids of its MacroPanelSpecs). */
  panelIds: readonly string[];
  /** Measured page content width → the panels' width-adaptive date ticks. */
  chartWidth?: number;
  /** The nav's Refresh counter — a bump re-runs the region's fetches. */
  refreshKey: number;
  /** The picked series when the nav selection is an L3 pick the mounted
   *  panels plot (null otherwise): a panel that plots it may narrow to
   *  that series — the CN region's monthly panels do; a region may ignore
   *  it. */
  focusCode?: string | null;
}
