/**
 * Shared plumbing for the MaSpread chart-option builders — types, the
 * React-tooltip primitives + formatting helpers, percentage-mode base
 * helpers, shared-metric reads, and the shade-overlay carrier series.
 * Button-group directories import from here; orchestrators re-export
 * the public surface through the top-level index.ts.
 */
export * from "./types";
export * from "./tooltipKit";
export * from "./tooltipFmt";
// pctBase lives in the shared chart helpers now (the Macro page's US
// treasury curve panel rebases against it too) — re-exported here so the
// barrel surface holds.
export * from "@/shared/charts/pctBase";
export * from "./sharedMetrics";
export * from "./shadeOverlaySeries";
