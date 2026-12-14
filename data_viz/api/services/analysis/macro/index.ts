/**
 * Macro analytics service — the panels behind the Analysis app's Composites
 * "Macro" card (/analysis/composites/macro): the US / global → CN macro
 * transmission analytics of the 2026-12-05 macro regions study and its
 * impact study — the overnight pass-through per index, its S&P 500 size
 * bands, the transmission chain / channel exposure / state dependence per
 * index, the half-year transmission regime, the market daily pass-through,
 * the cross-section and breadth of the index universe, and the 7D OMO
 * policy-rate events. Reads the analysis.macro_* tables built by
 * analysis.macro_analytics. All SQL in the sql_views templates under
 * database/sql_views/data_viz/api/services/analysis/macro/.
 */
export {
  getMacroOvernightPassthrough,
  getMacroOvernightBuckets,
  getMacroTransmissionChain,
  getMacroChannelExposure,
  getMacroStateDependence,
  getMacroCrossSection,
  getMacroMarketBreadth,
  getMacroMarketRegime,
  getMacroMarketDaily,
  getMacroPolicyEvents,
} from "./panels.js";
