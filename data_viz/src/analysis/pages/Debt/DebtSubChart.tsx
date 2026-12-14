/**
 * Thin re-export so the Debt pages' imports of `./DebtSubChart` continue
 * to resolve. The sub chart moved to the pages' shared dir on 2026-12-05
 * (the Commons "Macro" page needed the same piece): the implementation
 * lives in `../shared/AnalysisSubChart`.
 */
export { default } from "../shared/AnalysisSubChart";
