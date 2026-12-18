import { BrowserRouter as Router, Routes, Route, Navigate } from "react-router-dom";
import { Box } from "@mui/material";
import TopAppBar from "@/components/TopAppBar";
import DebtPage from "@/dataviz/pages/DebtPage";
import MacroPage from "@/dataviz/pages/MacroPage";
import OptionsPage from "@/dataviz/pages/OptionsPage";
import EtfMarginPage from "@/dataviz/pages/EtfMarginPage";
import IndexPage from "@/dataviz/pages/IndexPage";
import StockPage from "@/dataviz/pages/StockPage";
import FuturesPage from "@/dataviz/pages/FuturesPage";
import NewsPage from "@/dataviz/pages/NewsPage";
import AiPage from "@/dataviz/pages/AiPage";
import LiveDataIndexPage from "@/live/pages/LiveDataIndexPage";
import LiveDataEtfPage from "@/live/pages/LiveDataEtfPage";
import LiveDataStockPage from "@/live/pages/LiveDataStockPage";
import LiveDataMarketMovementsPage from "@/live/pages/LiveDataMarketMovementsPage";
import LiveDataTradingSignalsPage from "@/live/pages/LiveDataTradingSignalsPage";
import LiveDataOptionsPage from "@/live/pages/LiveDataOptionsPage";
import CommonsPage from "@/analysis/pages/CommonsPage";
import DerivativesPage from "@/analysis/pages/DerivativesPage";
import CompositesPage from "@/analysis/pages/CompositesPage";
import TextPage from "@/analysis/pages/TextPage";
import OppositeIndustryCorrelationsPage from "@/analysis/pages/Composites/OppositeIndustryCorrelations/OppositeIndustryCorrelationsPage";
import RiseFallAsymmetryPage from "@/analysis/pages/Composites/RiseFallAsymmetry/RiseFallAsymmetryPage";
import AiMarketQaPage from "@/analysis/pages/Text/AiMarketQa/AiMarketQaPage";
import MarketSentimentNewsPage from "@/analysis/pages/Text/MarketSentimentNews/MarketSentimentNewsPage";
import NewsTextStatesPage from "@/analysis/pages/Text/NewsTextStates/NewsTextStatesPage";
import TrendingTopicsPage from "@/analysis/pages/Text/TrendingTopics/TrendingTopicsPage";
import SignalRulesAuditPage from "@/analysis/pages/Signals/SignalRulesAudit/SignalRulesAuditPage";
import MaSpreadPage from "@/analysis/pages/MaSpreadPage";
import MarketBetaPage from "@/analysis/pages/MarketBetaPage";
import PePage from "@/analysis/pages/PePage";
import DividendsPage from "@/analysis/pages/DividendsPage";
import EtfHoldingsPage from "@/analysis/pages/EtfHoldingsPage";
import EntityPage from "@/analysis/pages/EntityPage";
import MarketCrowdednessPage from "@/analysis/pages/MarketCrowdednessPage";
import VolatilityPage from "@/analysis/pages/VolatilityPage";
import HolidayPage from "@/analysis/pages/HolidayPage";
// The Composites "Macro" card (the dataviz /dataviz/macro MacroPage above
// is a different page — the import paths keep the two apart).
import CompositesMacroPage from "@/analysis/pages/Composites/Macro/MacroPage";
import MarginTrendsPage from "@/analysis/pages/MarginTrendsPage";
import FuturesAnalysisPage from "@/analysis/pages/FuturesAnalysis";
import OptionsAnalysisPage from "@/analysis/pages/OptionsAnalysis";
import SignalsPage from "@/analysis/pages/SignalsPage";
import AiAnalysisPage from "@/analysis/pages/AiPage";
import RecentMovementsPage from "@/analysis/pages/RecentMovements";
import HedgePairsPage from "@/analysis/pages/HedgePairs";
import OraclePage from "@/analysis/pages/Oracle";
import DebtSignalsPage from "@/analysis/pages/DebtSignals";
import ValuationPage from "@/analysis/pages/Signals/Valuation";
import RisksPage from "@/analysis/pages/Signals/Risks";
import CustomSignalsPage from "@/analysis/pages/Signals/Custom";
import TrendRegimesPage from "@/analysis/pages/Signals/TrendRegimes";
import DebtLandingPage from "@/analysis/pages/Debt";
import DebtYieldCurvesPage from "@/analysis/pages/Debt/YieldCurvesPage";
import DebtEquityPremiumPage from "@/analysis/pages/Debt/EquityPremiumPage";
import DebtStockBondSeesawPage from "@/analysis/pages/Debt/StockBondSeesawPage";
import DebtCurvePcaPage from "@/analysis/pages/Debt/CurvePcaPage";
import DebtCarryPage from "@/analysis/pages/Debt/CarryPage";
import DebtNcdPolicySpreadPage from "@/analysis/pages/Debt/NcdPolicySpreadPage";
import DebtCnUsSpreadPage from "@/analysis/pages/Debt/CnUsSpreadPage";
import DebtShortTermMovementsPage from "@/analysis/pages/Debt/ShortTermMovementsPage";
import SingletonStrategyPage from "@/strategy/SingletonStrategyPage";
import PortfolioStrategyPage from "@/strategy/portfolio/PortfolioStrategyPage";
import ForecastPage from "@/strategy/forecast/ForecastPage";
import ServiceMonitorPage from "@/monitor/pages/ServiceMonitor";
import ExternalResourcesPage from "@/monitor/pages/ExternalResources";
import AiMonitorPage from "@/monitor/pages/AiMonitor";
import SrcDataAuditPage from "@/monitor/pages/SrcDataAuditPage";
import OrchestrationBoardPage from "@/monitor/pages/Orchestration";
import DbAuditPage from "@/monitor/pages/DbAudit";
import ComputerPage from "@/monitor/pages/Computer";
import CautionsPage from "@/monitor/pages/Cautions";
import ServiceConfigPage from "@/config/pages/ServiceConfigPage";
import ExtRequestConfigPage from "@/config/pages/ExtRequestConfigPage";
import SecretsPage from "@/config/pages/SecretsPage";
import SecStaticsPage from "@/config/pages/SecStaticsPage";
import KeywordMapsPage from "@/config/pages/KeywordMapsPage";
import KnowledgeGraphPage from "@/config/pages/KnowledgeGraphPage";
import OrchestrationPage from "@/config/pages/OrchestrationPage";
import { useSecAllocLivePipeline } from "@/live/hooks/useSecAllocLivePipeline";
import { useTradingSignalsSchedule } from "@/live/hooks/useTradingSignalsSchedule";

export default function App() {
  // App-root keeper: run the live sec-alloc attribution pipeline every
  // 5 min during trading hours regardless of the active route, so the
  // Market Movements tables stay fresh even when that page isn't open.
  useSecAllocLivePipeline();
  // App-root keeper: fire the trading-signals run ONCE per biz day at
  // 13:30 Asia/Shanghai (catches up when the app starts after 13:30).
  useTradingSignalsSchedule();

  return (
    <Router>
      <TopAppBar />
      <Box component="main" sx={{ p: { xs: 1.5, md: 3 }, maxWidth: 1600, mx: "auto" }}>
        <Routes>
          <Route path="/" element={<Navigate to="/live/market-movements" replace />} />
          <Route path="/live" element={<Navigate to="/live/market-movements" replace />} />
          <Route path="/live/market-movements" element={<LiveDataMarketMovementsPage />} />
          <Route path="/live/trading-signals" element={<LiveDataTradingSignalsPage />} />
          <Route path="/live/options" element={<LiveDataOptionsPage />} />
          <Route path="/live/index" element={<LiveDataIndexPage />} />
          <Route path="/live/etf" element={<LiveDataEtfPage />} />
          <Route path="/live/stock" element={<LiveDataStockPage />} />
          <Route path="/dataviz" element={<Navigate to="/dataviz/debt" replace />} />
          <Route path="/dataviz/debt" element={<DebtPage />} />
          {/* One Macro page for the US / Global / CN macro series (the
              classification nav picks the panels); the former US Macro and
              CN Macro tabs redirect to it. */}
          <Route path="/dataviz/macro" element={<MacroPage />} />
          <Route path="/dataviz/usmacro" element={<Navigate to="/dataviz/macro" replace />} />
          <Route path="/dataviz/cnmacro" element={<Navigate to="/dataviz/macro" replace />} />
          <Route path="/dataviz/szse-options" element={<OptionsPage />} />
          <Route path="/dataviz/etf-margin" element={<EtfMarginPage />} />
          <Route path="/dataviz/index" element={<IndexPage />} />
          <Route path="/dataviz/stock" element={<StockPage />} />
          <Route path="/dataviz/futures" element={<FuturesPage />} />
          <Route path="/dataviz/news" element={<NewsPage />} />
          <Route path="/dataviz/ai" element={<AiPage />} />
          <Route path="/analysis" element={<Navigate to="/analysis/commons" replace />} />
          <Route path="/analysis/commons" element={<CommonsPage />} />
          <Route path="/analysis/commons/ma-spread" element={<MaSpreadPage />} />
          <Route path="/analysis/commons/market-beta" element={<MarketBetaPage />} />
          <Route path="/analysis/commons/pe" element={<PePage />} />
          <Route path="/analysis/commons/dividends" element={<DividendsPage />} />
          <Route path="/analysis/commons/etf-holdings" element={<EtfHoldingsPage />} />
          <Route path="/analysis/commons/entity" element={<EntityPage />} />
          <Route path="/analysis/commons/market-crowdedness" element={<MarketCrowdednessPage />} />
          <Route path="/analysis/commons/volatility" element={<VolatilityPage />} />
          <Route path="/analysis/commons/holiday" element={<HolidayPage />} />
          <Route path="/analysis/derivatives" element={<DerivativesPage />} />
          <Route path="/analysis/derivatives/margin-trends" element={<MarginTrendsPage />} />
          <Route path="/analysis/derivatives/futures" element={<FuturesAnalysisPage />} />
          <Route path="/analysis/derivatives/options" element={<OptionsAnalysisPage />} />
          <Route path="/analysis/composites" element={<CompositesPage />} />
          {/* The Macro transmission card moved here from Commons
              (2026-12-06); the old /analysis/commons/macro deep link
              redirects to its new /analysis/composites/macro home. */}
          <Route path="/analysis/composites/macro" element={<CompositesMacroPage />} />
          <Route
            path="/analysis/commons/macro"
            element={<Navigate to="/analysis/composites/macro" replace />}
          />
          <Route
            path="/analysis/composites/opposite-industry-correlations"
            element={<OppositeIndustryCorrelationsPage />}
          />
          <Route
            path="/analysis/composites/rise-fall-asymmetry"
            element={<RiseFallAsymmetryPage />}
          />
          {/* The AI / news-corposites items moved to the Text tab
              (2026-11-29); the old /analysis/composites/<slug> deep links
              redirect to their new /analysis/text/<slug> homes. */}
          <Route
            path="/analysis/composites/ai-market-sentiments"
            element={<Navigate to="/analysis/text/ai-market-qa" replace />}
          />
          <Route
            path="/analysis/composites/ai-market-qa"
            element={<Navigate to="/analysis/text/ai-market-qa" replace />}
          />
          <Route
            path="/analysis/composites/market-sentiment-news"
            element={<Navigate to="/analysis/text/market-sentiment-news" replace />}
          />
          <Route
            path="/analysis/composites/news-text-states"
            element={<Navigate to="/analysis/text/news-text-states" replace />}
          />
          <Route path="/analysis/text" element={<TextPage />} />
          {/* The two split sentiments items — separate pages (dirs
              AiMarketQa / MarketSentimentNews) sharing the composition in
              Text/MarketSentiments. The legacy combined slug keeps
              deep links working via redirect to the AI Q&A page (route
              above, under the old composites prefix). */}
          <Route path="/analysis/text/ai-market-qa" element={<AiMarketQaPage />} />
          <Route path="/analysis/text/market-sentiment-news" element={<MarketSentimentNewsPage />} />
          <Route path="/analysis/text/news-text-states" element={<NewsTextStatesPage />} />
          <Route path="/analysis/text/trending-topics" element={<TrendingTopicsPage />} />
          <Route path="/analysis/signals" element={<SignalsPage />} />
          <Route path="/analysis/signals/recent-movements" element={<RecentMovementsPage />} />
          <Route path="/analysis/signals/hedge-pairs" element={<HedgePairsPage />} />
          <Route path="/analysis/signals/oracle" element={<OraclePage />} />
          <Route path="/analysis/signals/debt" element={<DebtSignalsPage />} />
          <Route path="/analysis/signals/valuation" element={<ValuationPage />} />
          <Route path="/analysis/signals/risks" element={<RisksPage />} />
          <Route path="/analysis/signals/custom" element={<CustomSignalsPage />} />
          <Route path="/analysis/signals/trend-regimes" element={<TrendRegimesPage />} />
          {/* The Signal Rules Audit moved here from the Composites tab
              (2026-12-13); the old /analysis/composites/signal-rules-audit
              deep link redirects to its new /analysis/signals home. */}
          <Route path="/analysis/signals/signal-rules-audit" element={<SignalRulesAuditPage />} />
          <Route
            path="/analysis/composites/signal-rules-audit"
            element={<Navigate to="/analysis/signals/signal-rules-audit" replace />}
          />
          {/* Debt tab — a landing page of cards, one dedicated page per analysis */}
          <Route path="/analysis/debt" element={<DebtLandingPage />} />
          <Route path="/analysis/debt/yield-curves" element={<DebtYieldCurvesPage />} />
          <Route path="/analysis/debt/equity-premium" element={<DebtEquityPremiumPage />} />
          <Route path="/analysis/debt/stock-bond-seesaw" element={<DebtStockBondSeesawPage />} />
          <Route path="/analysis/debt/curve-pca" element={<DebtCurvePcaPage />} />
          <Route path="/analysis/debt/carry" element={<DebtCarryPage />} />
          <Route path="/analysis/debt/ncd-policy-spread" element={<DebtNcdPolicySpreadPage />} />
          <Route path="/analysis/debt/cn-us-spread" element={<DebtCnUsSpreadPage />} />
          {/* Yield Streaks folded into Short-Term Movements 2026-12-06 —
              legacy URLs land on the merged page */}
          <Route path="/analysis/debt/yield-streaks" element={<Navigate to="/analysis/debt/short-term-movements" replace />} />
          <Route path="/analysis/debt/short-term-movements" element={<DebtShortTermMovementsPage />} />
          <Route path="/analysis/ai" element={<AiAnalysisPage />} />
          <Route path="/strategy" element={<Navigate to="/strategy/singleton" replace />} />
          <Route path="/strategy/forecast" element={<ForecastPage />} />
          <Route path="/strategy/singleton" element={<SingletonStrategyPage />} />
          <Route path="/strategy/portfolio" element={<PortfolioStrategyPage />} />
          <Route path="/monitor" element={<ServiceMonitorPage />} />
          <Route path="/monitor/cautions" element={<CautionsPage />} />
          <Route path="/monitor/ext-resources" element={<ExternalResourcesPage />} />
          <Route path="/monitor/ai" element={<AiMonitorPage />} />
          <Route path="/monitor/db" element={<DbAuditPage />} />
          <Route path="/monitor/computer" element={<ComputerPage />} />
          <Route path="/monitor/src-data" element={<SrcDataAuditPage />} />
          <Route path="/monitor/orchestration" element={<OrchestrationBoardPage />} />
          <Route path="/config" element={<Navigate to="/config/service" replace />} />
          <Route path="/config/service" element={<ServiceConfigPage />} />
          <Route path="/config/external" element={<ExtRequestConfigPage />} />
          <Route path="/config/secrets" element={<SecretsPage />} />
          <Route path="/config/security" element={<SecStaticsPage />} />
          <Route path="/config/keywords" element={<KeywordMapsPage />} />
          <Route path="/config/kg" element={<KnowledgeGraphPage />} />
          <Route path="/config/orchestration" element={<OrchestrationPage />} />
        </Routes>
      </Box>
    </Router>
  );
}

