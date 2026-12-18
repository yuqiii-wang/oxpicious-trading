/**
 * The forecast-rule kit — the shared surfaces of the Analysis Signals
 * forecast families (Signals Valuation, Signals Risks; 2026-12-14,
 * user-directed "refactor and simplify analysis signals risks to
 * reference valuation rules"). A family declares its vocabulary +
 * fetchers once (createForecastRuleFamily) and renders the same
 * pick-strip -> rules -> curves -> performance-history stack as the
 * other page.
 */
export type {
  AiAskInstrument,
  AiAskSpec,
  ForecastAiAskBuilder,
  ForecastCurve,
  ForecastCurvePoint,
  ForecastCurveSpec,
  ForecastCurvesData,
  ForecastEvaluation,
  ForecastPerfData,
  ForecastPerfRow,
  ForecastReading,
  ForecastRule,
  ForecastRuleDocument,
  ForecastZones,
} from "./types";
export {
  createForecastRuleFamily,
  type ForecastFamily,
  type ForecastFamilyConfig,
} from "./createForecastRuleFamily";
export {
  buildForecastCurvesOption,
  curveReadValue,
  rankPctWord,
  type CurveYearPage,
  type ForecastCurvesChartConfig,
} from "./forecastCurvesOption";
export { forecastRuleDetails } from "./forecastRuleDetails";
export type { ForecastDetailsConfig } from "./forecastRuleDetails";
export { default as ForecastSideChip } from "./ForecastSideChip";
export {
  curveColor,
  fmtMeasure,
  fmtMeasurePlain,
  forecastRuleKey,
  forecastRuleName,
  forecastTargetLabel,
  formatCurveValue,
  measureUnitWord,
  runMinRows,
  runWindowState,
  snapshotAsOf,
  snapshotDates,
  snapshotHorizons,
  snapshotSubTypes,
  type RunWindowState,
} from "./forecastMeta";
