/**
 * Barrel re-export of the API client sub-modules.
 *
 * Consumers should keep importing from `@/lib/api-client` — this file
 * preserves the public surface of the original monolithic api-client.ts.
 */
export {
  clearApiCache,
  invalidateCacheForUrl,
  invalidateCacheForPrefix,
  primeApiCache,
} from "./_cache";

// Shared fetch transport (retry + per-endpoint timeout). Every fetchJson
// caller already goes through it — these exports are for surfacing the
// resulting errors in UI alerts or tuning a specific call.
export {
  formatFetchError,
  HttpError,
  DEFAULT_TIMEOUT_MS,
  resolveTimeoutMs,
  type FetchRetryOptions,
} from "./_retry";

export {
  fetchDebtCredit,
  fetchDebtCds,
  fetchDebtDaily,
  fetchPbocOmaAnnouncements,
} from "./debt";

export {
  fetchMacroDaily,
  fetchMacroThemes,
} from "./macro";

export {
  fetchUsTreasuryDaily,
  fetchUsIndexDaily,
  fetchUsShortRateDaily,
} from "./usmacro";

export { fetchPbocStats } from "./pboc";

export {
  NEWS_UNCLASSIFIED_ID,
  fetchNewsThemes,
  fetchNewsStrategyThemes,
  fetchNewsAuthors,
  fetchNewsProviders,
  fetchNewsCalendar,
  fetchNewsItems,
  fetchNewsItem,
  fetchNewsComments,
  runNewsSearch,
  fetchNewsTokenize,
  fetchNewsSearchTokens,
  type NewsVerdictParams,
} from "./news";

export {
  fetchAiCalendar,
  fetchAiItems,
  fetchAiQaDetail,
  fetchAiAskCalendar,
  fetchAiAskItems,
  fetchAiAskDetail,
  aiAskImageUrl,
  fetchAiResearchCalendar,
  fetchAiResearchItems,
  fetchAiResearchDetail,
  type AiScopeParams,
  type AiAskHistoryParams,
  type AiResearchParams,
} from "./ai";

export {
  askChartAi,
  type AiAskRequest,
  type AiAskResponse,
} from "./aiAsk";

export {
  fetchUnderlyings,
  fetchOptionsCombined,
  fetchOptionsWalls,
  fetchOptionsWallsDominant,
  fetchEtfOhlcv,
  fetchOptionsDates,
  fetchOptionsSnapshotRows,
  fetchOptionsSnapshotAxes,
  fetchOptionsOiDaily,
  fetchOptionsOiCells,
  fetchOptionsExpiryMeta,
  fetchOptionsMoneynessSeries,
  venueToTargetType,
  type OptionsTargetType,
  type OptionsVenue,
} from "./options";

export {
  fetchThemes,
  fetchEtfStrategyThemes,
  fetchEtfMarginCombined,
} from "./etf-margin";

export {
  fetchIndexList,
  fetchIndexThemes,
  fetchIndexStrategyThemes,
  fetchIndicesCombined,
  fetchIndexIntraday5min,
} from "./index-daily";

export {
  fetchSecComposition,
  fetchQuarterlyComposition,
  fetchIndustryWeightSeries,
  fetchLinkedEtfs,
  fetchLinkedFeeders,
  fetchSimilarIndices,
} from "./sec-composition";

export {
  fetchSecHolders,
  fetchSecHolderReports,
  invalidateSecHoldersCache,
  fetchHolderEntityTree,
  fetchHolderEntity,
  invalidateHolderEntitiesCache,
  invalidateHolderEntityCache,
  type HolderEntityScope,
} from "./sec-holders";

export { fetchSecIssuer, invalidateSecIssuerCache } from "./sec-issuers";

export { fetchSecBoardMap } from "./sec-board";

export {
  fetchStockDaily,
  fetchStockThemes,
  fetchStockStrategyThemes,
  fetchStocksCombined,
} from "./stock-daily";

export {
  fetchFuturesProducts,
  fetchFuturesCombined,
} from "./futures";

export {
  fetchMovAveSpreadCodes,
  fetchMovAveSpreadThemes,
  fetchMovAveSpreadStrategyThemes,
  fetchMovAveSpreadChart,
  fetchMovAveSpreadChartPairs,
  fetchMovAveSpreadChartEma,
  fetchMovAveSpreadChartShared,
  fetchMovAveSpreadExtras,
  fetchMovAveSpreadMoneyFlow,
  fetchMovAveSpreadRsiPeriods,
} from "./analysis-ma-spread";


export { fetchMarketRegimeSpans, fetchMarketRegimeWaitAudit } from "./analysis-market-regimes";

export {
  fetchPeChart,
  fetchPeRatio,
  fetchPeStreaks,
} from "./analysis-pe";

export { fetchDividendDeliveries } from "./analysis-dividends";

export {
  fetchValuationCodes,
  fetchValuationThemes,
  fetchValuationStrategyThemes,
} from "./analysis-valuation";

export {
  fetchValuationRules,
  fetchValuationCurves,
  fetchValuationPerformance,
} from "./analysis-signals-valuation";

export {
  fetchCustomRules,
  fetchCustomHistory,
} from "./analysis-signals-custom";

export {
  fetchRiskThemes,
  fetchRiskStrategyThemes,
  fetchRiskRules,
  fetchRiskCurves,
  fetchRiskPerformance,
} from "./analysis-signals-risks";

export {
  fetchTrendRegimesRules,
  fetchTrendRegimesSeries,
} from "./analysis-signals-trend-regimes";

export {
  fetchMarketCrowdednessCodes,
  fetchMarketCrowdednessThemes,
  fetchMarketCrowdednessStrategyThemes,
  fetchMarketCrowdednessChart,
  fetchMarketCrowdednessHotTech,
  fetchMarketCrowdednessHotYears,
} from "./analysis-market-crowdedness";

export {
  fetchVolatilityCodes,
  fetchVolatilitySeries,
} from "./analysis-volatility";
export type { VolatilitySecType } from "./analysis-volatility";

export {
  fetchHolidayScopes,
  fetchHolidayOverview,
  fetchHolidayProfile,
  fetchHolidayEvents,
  fetchHolidaySessions,
} from "./analysis-holiday";
export type { HolidaySecType } from "./analysis-holiday";

export {
  fetchOptionsVolIndexStats,
  fetchOptionsWallGexStats,
  fetchOptionsStrikeProfile,
} from "./analysis-options";

export {
  fetchDebtThemes,
  fetchDebtBroadMarketFlagships,
  fetchDebtCurveTenors,
  fetchDebtCurveSeries,
  fetchDebtEquityPremiumCodes,
  fetchDebtEquityPremium,
  fetchDebtStockBondSeesaw,
  fetchDebtCurvePca,
  fetchDebtCarry,
  fetchDebtNcdPolicySpread,
  fetchDebtPolicyBound,
  fetchDebtCnUsSpread,
  fetchDebtYieldStreaks,
  fetchDebtRoofFloorRegistry,
  fetchDebtSeesawSignal,
  fetchDebtRoofFloor,
  fetchDebtRsiPeriods,
} from "./analysis-debt";

export {
  fetchMacroOvernightPassthrough,
  fetchMacroOvernightBuckets,
  fetchMacroTransmissionChain,
  fetchMacroChannelExposure,
  fetchMacroStateDependence,
  fetchMacroCrossSection,
  fetchMacroMarketBreadth,
  fetchMacroMarketRegime,
  fetchMacroMarketDaily,
  fetchMacroPolicyEvents,
} from "./analysis-macro";

export {
  fetchOracleCodes,
  fetchOracleSeries,
} from "./analysis-oracle";
export type { OracleSecType } from "./analysis-oracle";

export { fetchSecBaseline } from "./sec-baseline";

export {
  fetchMarginTrendThemes,
  fetchMarginTrendStrategyThemes,
  fetchMarginTrendUnderlyings,
  fetchMarginIndustrySeries,
} from "./analysis-margin-trends";

export { fetchFuturesExt } from "./analysis-futures";

export {
  fetchPerfAttrCodes,
  fetchPerfAttrThemes,
  fetchPerfAttrStrategyThemes,
  fetchPerfAttrAttribution,
  fetchPerfAttrChart,
} from "./analysis-perf-attr";

export {
  fetchMarketBetaThemes,
  fetchMarketBetaStrategyThemes,
  fetchMarketBetaChart,
  fetchMarketBetaCharts,
  fetchMarketBetaBenchmarks,
  fetchMarketBetaChartByCode,
  fetchMarketBetaIndexSeries,
  fetchMarketBetaBeta,
  fetchIndustryCurve,
  fetchIndustryCorrelations,
  runIndustryCorrelationsRefresh,
  INDUSTRY_CORR_RUN_TAG,
  fetchMarketParticipation,
  type MarketParticipationDay,
} from "./analysis-market-beta";

export {
  fetchIndustryCorrOffsets,
  fetchIndustryCorrOffsetBenchmarks,
  fetchIndustryCorrOffsetIndustries,
  runIndustryCorrOffsetsRefresh,
  INDUSTRY_CORR_OFFSET_RUN_TAG,
} from "./analysis-corr-offsets";

export {
  fetchRiseFallDaily,
  fetchRiseFallLegs,
  fetchRiseFallReliefs,
  fetchRiseFallClose,
  fetchRiseFallCodes,
  runRiseFallRefresh,
  RISE_FALL_RUN_TAG,
} from "./analysis-rise-fall";

export {
  fetchSignalAuditMeta,
  fetchSignalCompoundingAudit,
  fetchSignalCompoundingPairs,
  fetchSignalContinuousAudit,
  fetchSignalTypeSummary,
  fetchSignalOverlap,
  fetchSignalSideBalance,
  fetchSignalSideSplits,
  runSignalRulesAuditRefresh,
  startSignalSideBalanceRun,
  SIGNAL_RULES_AUDIT_RUN_TAG,
  SIGNAL_SIDE_BALANCE_RUN_TAG,
  type SignalAuditPeriod,
  type SignalSideBalanceRunReceipt,
} from "./analysis-signals-audit";

export {
  fetchPairPctRatioUniverse,
  fetchPairPctRatios,
  PAIR_PCT_RATIO_INTERVAL,
} from "./analysis-pair-ratios";

export {
  fetchIndustryBenchmarkAttribution,
  fetchIndustryAttributionBenchmarks,
  fetchBenchmarkPriceChart,
  fetchIndustryAttributionPriceSeries,
  fetchIndustryHypesAndDrains,
  fetchIndustryStockAttribution,
} from "./analysis-industry-attribution";

export {
  fetchIndustryEtfPriceSeries,
  fetchIndustryEtfContributionBars,
} from "./analysis-industry-etf";

export {
  fetchLiveDataDates,
  fetchLiveDataThemes,
  fetchLiveDataStrategyThemes,
  fetchLiveDataCombined,
} from "./live-data";

export {
  fetchIntradayMovementsBenchmarks,
  fetchIntradayMovementsDates,
  fetchIntradayMovements,
  fetchIntradayMovementsPrevDayOhlc,
} from "./intraday-movements";

export {
  fetchLiveOptionsDates,
  fetchLiveOiSkewIntraday,
  fetchLiveOptionsRunStatus,
  liveOptionsComputeTag,
  liveOptionsRefChainTags,
  runLiveOptionsRefChain,
} from "./live-options";

export {
  runSecAllocLivePipeline,
  fetchSecAllocLiveAttribution,
  fetchSecAllocLiveRunStatus,
  SEC_ALLOC_LIVE_REF_TAG,
  SEC_ALLOC_LIVE_REF_DL_TAG,
  SEC_ALLOC_LIVE_REF_BASE_TAG,
  SEC_ALLOC_LIVE_LIVE_TAG,
  type SecAllocLiveRunResponse,
} from "./sec-alloc-live";

export {
  runTradingSignals,
  runTradingSignalsAnalysis,
  fetchTradingSignalsRunStatus,
  fetchTradingSignalConfigs,
  fetchTradingSignals,
  fetchTradingSignalHistory,
  fetchSignalRules,
  fetchSignalPortfolios,
  fetchSignalPortfolioCodes,
  fetchPortfolioSignals,
  fetchPortfolioSignalHistory,
  fetchTrendSpans,
  type TradingSignalsRunResponse,
  type TradingSignalConfig,
  type TradingSignalConfigsResponse,
  type TradingSignal,
  type TradingSignalsResponse,
  type TradingSignalHistoryResponse,
  type SignalRule,
  type SignalRuleParams,
  type SignalCompounding,
  type SignalCompoundingPair,
  type SignalCompoundingPopulation,
  type SignalRuleDocument,
  type SignalRulesResponse,
  type SignalPortfolio,
  type SignalPortfoliosResponse,
  type SignalPortfolioCodesResponse,
  type PortfolioBenefitSnapshot,
  type PortfolioSignalGroup,
  type PortfolioSignalsResponse,
  type PortfolioEventMemberSignal,
  type PortfolioHistorySignal,
  type PortfolioSignalHistoryResponse,
  type TrendSpan,
  type TrendSpansResponse,
} from "./trading-signals";

export {
  runAnalysisForSecurity,
  fetchAnalysisRunStatus,
  analysisRunTag,
  type RunnableAnalysisModule,
  type AnalysisRunResponse,
} from "./analysis-run";

export type {
  StrategySelection,
  SignalFamilyInfo,
  RunStrategyResult,
  StrategyProcessStatus,
  StrategyProcessResult,
  CheckExistingResult,
  TrainConfigRow,
  TrainRunRow,
  TrainTrialRow,
  TrainInfoResponse,
  KernelPayload,
  ContinuousDimRow,
  ContinuousDimsVerdict,
  HistoryDescriptorName,
  CalmarBundle,
  GateBlock,
  GateUncertainty,
  DeltaCiRow,
  TrainDiagnostics,
  TrainReport,
  TrainStageBlock,
  WalkForwardBlock,
  WalkForwardFold,
  RunHistoryItem,
  RunHistoryResponse,
  ForecastNextDayResponse,
  ForecastNextDayRow,
} from "./strategy";

export {
  DEFAULT_STRATEGY_SELECTION,
  DEFAULT_FAULT_TOLERANCE,
  KERNEL_WEIGHT_LEVELS,
  SIGNAL_WEIGHT_LEVELS,
  HISTORY_DESCRIPTOR_NAMES,
  SEARCHED_HISTORY_DESCRIPTOR_NAMES,
  DEFAULT_HISTORY_DESCRIPTOR,
  ftSuffix,
  selectionToStrategyName,
  serializeSelection,
  selectionLabel,
  fetchSignalFamilies,
  fetchSingletonBacktest,
  fetchSingletonRisks,
  fetchSingletonBacktestByRun,
  fetchSingletonRisksByRun,
  fetchSingletonRunHistory,
  checkExistingStrategy,
  runSingletonStrategy,
  trainStrategyModel,
  fetchTrainInfo,
  fetchStrategyProcessStatus,
  fetchStrategyProcessResult,
  singletonRunTag,
  singletonTrainTag,
  fetchForecast,
  runForecast,
  forecastRunTag,
  fetchStrategyImportantStocks,
  fetchStrategyDebtTenors,
} from "./strategy";

export {
  fetchPortfolioNav,
  fetchPortfolioPerformance,
  addPortfolioWatchItem,
  removePortfolioWatchItem,
  PORTFOLIO_CATEGORY_CODES,
  PORTFOLIO_CATEGORY_LABELS,
  PORTFOLIO_CATEGORIES,
  PORTFOLIO_CATEGORY_SCOPES,
  DEBT_PORTFOLIO_CATEGORIES,
} from "./strategy-portfolio";
export type {
  PortfolioSecType,
  PortfolioCategory,
  PortfolioCategoryScope,
  PortfolioNavResponse,
  PortfolioPerformanceResponse,
  PortfolioPerformanceRow,
  PortfolioWatchSecType,
  PortfolioWatchToggleResponse,
} from "./strategy-portfolio";
