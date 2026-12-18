/**
 * signal-code-trend — the shared signal-indicated per-security code
 * trend (CodeTrendChart + the FULL signal history drawn as buy/sell
 * markers), the RULES + HISTORY panels of the signals era
 * (SignalRulesPanel / SignalHistoryPanel), and the shared
 * signal-record tables that read alongside them. Single import source.
 * The crowdedness family's pick renders SignalCrowdednessChart instead
 * of the plain OHLC code trend (the family plots its crowdedness
 * trigger source); the volatility family's pick renders
 * SignalVolatilityChart the same way (the Commons Volatility page's
 * top chart — close + HV 20d + EWMA — as the trigger source). The four
 * MONEY-FLOW families (vwap / mfi / cmf / ad, 2026-12-07) render
 * SignalMoneyFlowChart (close + the family's trigger axes over
 * analysis.mov_ave_money_flow); their pick buttons ride the strip's
 * `signalTypeDisabled` prop — disabled with the reason where the
 * security's OHLCV inputs cannot compute the family. (The news_wash
 * family was deleted 2026-11-22, and the amplifier tier that absorbed
 * its rules was itself removed 2026-12-09 — user-directed.)
 */
export { default as SignalCodeTrendChart } from "./SignalCodeTrendChart";
export type { SignalCodeTrendChartProps } from "./SignalCodeTrendChart";
export { default as SignalCrowdednessChart } from "./SignalCrowdednessChart";
export type { SignalCrowdednessChartProps } from "./SignalCrowdednessChart";
export { default as SignalVolatilityChart } from "./SignalVolatilityChart";
export type { SignalVolatilityChartProps } from "./SignalVolatilityChart";
export { default as SignalMoneyFlowChart } from "./SignalMoneyFlowChart";
export type { SignalMoneyFlowChartProps } from "./SignalMoneyFlowChart";
export {
  MONEY_FLOW_CHECKING_WORD,
  MONEY_FLOW_NEEDS,
  MONEY_FLOW_SIGNAL_TYPES,
  OHLCV_INPUT_MODE_WORDS,
  firstEnabledSignalType,
  isMoneyFlowFamily,
  moneyFlowUnavailableWord,
  onlyMoneyFlowSignalTypes,
} from "./moneyFlow";
export { SIGNAL_TYPE_LABELS } from "./families";
// the compounding pass's twin + pair readers (the hosts' pair-row sets
// and the options co-fire window's word — SignalTrendPanel's
// options-scope compounding view, 2026-12-16)
export { isCompoundingRule, pairOf, pairWindowRows } from "./ruleParams";
export {
  OPTIONS_SIGNAL_TYPES,
  isOptionsFamily,
  type OptionsSignalFamily,
} from "./options";
export { SignalPopulationToggles } from "./SignalPopulationControls";
export { default as SignalHistoryPanel } from "./SignalHistoryPanel";
export type { SignalHistoryPanelProps } from "./SignalHistoryPanel";
export { default as SignalRulesPanel } from "./SignalRulesPanel";
export type { SignalRulesPanelProps } from "./SignalRulesPanel";
export { default as SignalRulesAskButton } from "./SignalRulesAskButton";
export type { SignalRulesAskButtonProps } from "./SignalRulesAskButton";
export { default as SignalRecordsTable } from "./SignalRecordsTable";
export type { SignalRecordsTableProps } from "./SignalRecordsTable";
