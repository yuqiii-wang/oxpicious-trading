/**
 * Debt analytics service — the panels behind the Analysis app's "Debt"
 * tab (/analysis/debt): the equity-bond risk premium per study index, the
 * stock-bond see-saw per study index (index return vs CGB yield change),
 * the treasury-curve PCA factors, the CGB tenor carry &
 * roll-down, the 1Y NCD-vs-policy-rate funding gauge, the yield series'
 * band-break excursion streaks, and one ChinaBond
 * curve's yield series by classification (curves.ts). Reads the
 * analysis.debt_* tables built by analysis.debt_analytics and the
 * stats.debt_* curve tables. All SQL in the sql_views templates under
 * database/sql_views/data_viz/api/services/analysis/debt/.
 * Plus the classification nav's debt-mode tree (themes.ts) — the ChinaBond
 * yield curves' debt-type classification (static.debt_classification).
 */
export {
  listDebtEquityPremiumCodes,
  getDebtEquityPremium,
  getDebtStockBondSeesaw,
  getDebtCurvePca,
  getDebtCarry,
  getDebtNcdPolicySpread,
  getDebtPolicyBound,
  getDebtSeesawSignal,
  getDebtCnUsSpread,
  getDebtYieldStreaks,
  getDebtRoofFloorRegistry,
  getDebtRoofFloor,
  getDebtRsiPeriods,
} from "./panels.js";
export { listDebtThemes, listDebtBroadMarketFlagships } from "./themes.js";
export { getDebtCurveTenors, getDebtCurveSeries } from "./curves.js";
