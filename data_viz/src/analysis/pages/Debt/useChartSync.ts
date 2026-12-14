/**
 * Thin re-export so the Debt pages' imports of `./useChartSync` continue
 * to resolve. The hook moved to the pages' shared dir on 2026-12-05 (the
 * Commons "Macro" page needed the same sync): the implementation lives in
 * `../shared/useChartSync`.
 */
export { useChartSync } from "../shared/useChartSync";
