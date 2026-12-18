/**
 * Singleton Strategy page — displays pre-computed backtest results across
 * index / etf / stock (important stocks rank 0-1 only) / debt (ChinaBond
 * yield curves × standard tenors).
 *
 * Uses the shared classification nav kit (useSecNav + SecNavShell) matching
 * ForecastPage and RecentMovements:
 *   - index / etf / stock: equity OHLC trend via SingletonStrategyCodeTrendChart
 *     (stock chips are gated via isCodeAllowed to curated important stocks
 *     from GET /api/strategy/important-stocks, rank <= 1).
 *   - debt: ChinaBond curve tree via DEBT_NAV_SOURCE + a nav Tenor chip row
 *     (GET /api/strategy/debt-tenors), forming `<curve>_<tenor>` keys; chart
 *     renders DebtStrategyChart (yield % left with BUY at yield highs / SELL
 *     at yield lows, constant-duration bond total-return P&L right).
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Box,
  Chip,
  CircularProgress,
  Stack,
} from "@mui/material";
import type { StrategyDecision, StrategySecType } from "@shared/types";
import {
  runSingletonStrategy,
  trainStrategyModel,
  fetchStrategyProcessResult,
  fetchStrategyImportantStocks,
  fetchStrategyDebtTenors,
  fetchThemes as fetchEtfThemes,
  fetchEtfStrategyThemes,
  fetchIndexThemes,
  fetchIndexStrategyThemes,
  fetchStockThemes,
  fetchStockStrategyThemes,
  invalidateCacheForPrefix,
  selectionToStrategyName,
  singletonRunTag,
  singletonTrainTag,
  formatFetchError,
  DEFAULT_FAULT_TOLERANCE,
  DEFAULT_STRATEGY_SELECTION,
  type StrategySelection,
} from "@/lib/api-client";
import {
  DEBT_NAV_SOURCE,
  SecNavShell,
  defaultDebtTenor,
  useSecNav,
  type SecNavSecType,
  type SecNavThemesSource,
} from "@/shared/components/sec-nav";
import { ChipRow } from "@/shared/components/sec-classification/ChipRow";
import { useChartData } from "@/shared/charts/base-chart";
import type { CodeTrendSecType } from "@/ui/OhlcChart";
import { familiesOfStrategyName } from "@/shared/components/kernel-weights/kernels";
import {
  SummaryChip,
  DecisionTable,
  type DecisionWindowInfo,
  RiskPanel,
} from "./_common";
import {
  useStrategyData,
  useProcessStatusPoll,
  KernelChips,
  RunControls,
  SingletonStrategyCodeTrendChart,
  DebtStrategyChart,
} from "./singleton";

const SINGLETON_AI_KEYWORDS = [
  "singleton strategy",
  "backtest decisions",
  "fault tolerance",
];

const SINGLETON_SEC_TYPES: SecNavSecType[] = ["index", "etf", "stock", "debt"];

const THEMES_SOURCES: Partial<Record<SecNavSecType, SecNavThemesSource>> = {
  etf: {
    themes: (exchange) => fetchEtfThemes(exchange),
    strategyThemes: (exchange) => fetchEtfStrategyThemes(exchange),
  },
  index: {
    themes: (exchange) => fetchIndexThemes(exchange),
    strategyThemes: (exchange) => fetchIndexStrategyThemes(exchange),
  },
  stock: {
    themes: (exchange) => fetchStockThemes(exchange),
    strategyThemes: (exchange) => fetchStockStrategyThemes(exchange),
  },
  debt: DEBT_NAV_SOURCE,
};

const CACHE_PREFIXES: Partial<Record<SecNavSecType, string[]>> = {
  etf: ["/api/etf-margin/themes", "/api/etf-margin/strategy-themes"],
  index: ["/api/index/themes", "/api/index/strategy-themes"],
  stock: [
    "/api/stock/themes",
    "/api/stock/strategy-themes",
    "/api/strategy/important-stocks",
  ],
  debt: ["/api/analysis/debt/themes", "/api/strategy/debt-tenors"],
};

const IMPORTANT_STOCK_MSG =
  "Only important stocks (rank 0–1: mega-heavyweights, CSI 300 & STAR 50) are enabled for strategy runs";

function normCode(code: string): string {
  return code.toUpperCase().replace(/\.(SS|SZ|SH|BJ|HK)$/i, "");
}

export default function SingletonStrategyPage() {
  const [selection, setSelection] = useState<StrategySelection>(
    DEFAULT_STRATEGY_SELECTION,
  );
  const faultTolerance = DEFAULT_FAULT_TOLERANCE;
  const [mode, setMode] = useState<"signals" | "oracle">("signals");
  const effectiveSelection: StrategySelection = useMemo(
    () => (mode === "oracle" ? ["oracle"] : selection),
    [mode, selection],
  );

  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [training, setTraining] = useState(false);
  const [trainError, setTrainError] = useState<string | null>(null);
  const refreshStatusRef = useRef<() => void>(() => {});

  // Track active secType for important-stock + debt-tenor metadata fetches
  // before useSecNav is instantiated (synced via callback/state).
  const [activeSecType, setActiveSecType] = useState<StrategySecType>("index");

  const importantStocksData = useChartData(
    () =>
      activeSecType === "stock"
        ? fetchStrategyImportantStocks()
        : Promise.resolve(null),
    [activeSecType],
  );
  const importantStockSet = useMemo(() => {
    const list = importantStocksData.data;
    if (!list || list.length === 0) return null;
    return new Set(list.map(normCode));
  }, [importantStocksData.data]);

  const isCodeAllowed = useMemo(() => {
    if (activeSecType !== "stock" || !importantStockSet) return undefined;
    return (code: string) => importantStockSet.has(normCode(code));
  }, [activeSecType, importantStockSet]);

  const nav = useSecNav({
    themesSources: THEMES_SOURCES,
    defaultSecType: "index",
    dataLabel: "strategy",
    isCodeAllowed,
    codeRefusedMessage:
      activeSecType === "stock" ? IMPORTANT_STOCK_MSG : undefined,
    onInvalidateCache: () => {
      const prefixes = CACHE_PREFIXES[nav.secType] ?? [];
      for (const prefix of prefixes) invalidateCacheForPrefix(prefix);
      invalidateCacheForPrefix("/api/strategy/singleton/");
      refreshStatusRef.current();
    },
  });

  const secType = nav.secType as StrategySecType;
  useEffect(() => {
    if (secType !== activeSecType) setActiveSecType(secType);
  }, [secType, activeSecType]);

  // Debt scope Tenor next-level chip row (standard tenors matching oracle).
  const isDebt = secType === "debt";
  const debtTenors = useChartData(
    () => (isDebt ? fetchStrategyDebtTenors() : Promise.resolve(null)),
    [isDebt, nav.refreshKey],
  );
  const curveTenors = useMemo(() => {
    if (!isDebt || !nav.searchCode) return [];
    return debtTenors.data?.[nav.searchCode] ?? [];
  }, [isDebt, nav.searchCode, debtTenors.data]);

  const [pickedTenor, setPickedTenor] = useState<string | null>(null);
  useEffect(() => {
    setPickedTenor(null);
  }, [nav.searchCode, isDebt]);

  const effTenor = pickedTenor ?? defaultDebtTenor(curveTenors);
  const effectiveCode = useMemo(() => {
    if (!nav.searchCode) return null;
    if (isDebt) {
      return effTenor ? `${nav.searchCode}_${effTenor}` : null;
    }
    return nav.searchCode;
  }, [nav.searchCode, isDebt, effTenor]);

  const tenorRow =
    isDebt && curveTenors.length > 0 ? (
      <ChipRow label="Tenor" chipSize="small">
        {curveTenors.map((t) => (
          <Chip
            key={t}
            size="small"
            label={t}
            color={t === effTenor ? "primary" : "default"}
            variant={t === effTenor ? "filled" : "outlined"}
            onClick={() => setPickedTenor(t)}
          />
        ))}
      </ChipRow>
    ) : null;

  // Defense-in-depth UI guard for non-important stock codes.
  const isDisallowedStock = useMemo(() => {
    if (secType !== "stock" || !effectiveCode || !importantStockSet) return false;
    return !importantStockSet.has(normCode(effectiveCode));
  }, [secType, effectiveCode, importantStockSet]);

  const {
    backtest,
    risks,
    loading,
    error,
    selectedPeriod,
    displayBacktest,
    setSelectedPeriod,
    reload,
    runHistory,
    selectedSeqId,
    selectRun,
  } = useStrategyData(
    effectiveCode,
    secType,
    effectiveSelection,
    faultTolerance,
  );

  const runTag = effectiveCode
    ? singletonRunTag(effectiveCode, secType, effectiveSelection, faultTolerance)
    : "";
  const trainTag = effectiveCode
    ? singletonTrainTag(effectiveCode, secType, effectiveSelection)
    : "";

  const onRunSettled = useCallback(
    (exitCode: number | null) => {
      if (exitCode === null || exitCode === 0) {
        if (effectiveCode) reload(effectiveCode, secType);
        return;
      }
      void (async () => {
        try {
          const result = await fetchStrategyProcessResult(runTag);
          const tail = result.stderr
            .split("\n")
            .filter(Boolean)
            .slice(-5)
            .join("\n");
          setRunError(
            tail || `The strategy task failed (exit code ${exitCode}).`,
          );
        } catch {
          setRunError(`The strategy task failed (exit code ${exitCode}).`);
        }
      })();
    },
    [effectiveCode, secType, reload, runTag],
  );

  const onTrainSettled = useCallback(
    (exitCode: number | null) => {
      if (exitCode === null || exitCode === 0) {
        invalidateCacheForPrefix("/api/strategy/singleton/");
        if (effectiveCode) reload(effectiveCode, secType);
        return;
      }
      void (async () => {
        try {
          const result = await fetchStrategyProcessResult(trainTag);
          const tail = result.stderr
            .split("\n")
            .filter(Boolean)
            .slice(-5)
            .join("\n");
          setTrainError(
            tail || `The training task failed (exit code ${exitCode}).`,
          );
        } catch {
          setTrainError(`The training task failed (exit code ${exitCode}).`);
        }
      })();
    },
    [effectiveCode, secType, reload, trainTag],
  );

  const {
    runActive: remoteRunning,
    trainActive: remoteTraining,
    refresh: refreshStatus,
  } = useProcessStatusPoll({ runTag, trainTag, onRunSettled, onTrainSettled });
  useEffect(() => {
    refreshStatusRef.current = refreshStatus;
  }, [refreshStatus]);

  const [selectedDecisionNo, setSelectedDecisionNo] = useState<number | null>(
    null,
  );
  const [focusReq, setFocusReq] = useState<{
    date: string;
    seq: number;
  } | null>(null);
  useEffect(() => {
    setSelectedDecisionNo(null);
    setFocusReq(null);
  }, [backtest]);

  const [decisionWindow, setDecisionWindow] = useState<{
    start: string;
    end: string;
  } | null>(null);
  useEffect(() => {
    setDecisionWindow(null);
  }, [backtest]);
  const handleVisibleRange = useCallback(
    (r: { start: string; end: string } | null) => {
      setDecisionWindow(r ? { start: r.start, end: r.end } : null);
    },
    [],
  );

  const { visibleDecisions, visibleRange } = useMemo(() => {
    if (!backtest) {
      return {
        visibleDecisions: [] as StrategyDecision[],
        visibleRange: null as DecisionWindowInfo | null,
      };
    }
    if (!decisionWindow) {
      return {
        visibleDecisions: backtest.decisions,
        visibleRange: null,
      };
    }
    return {
      visibleDecisions: backtest.decisions.filter(
        (d) =>
          d.exec_date >= decisionWindow.start &&
          d.exec_date <= decisionWindow.end,
      ),
      visibleRange: {
        start: decisionWindow.start,
        end: decisionWindow.end,
        total: backtest.decisions.length,
      },
    };
  }, [backtest, decisionWindow]);

  const handleSelectDecision = useCallback(
    (no: number | null) => {
      setSelectedDecisionNo(no);
      if (no != null && displayBacktest) {
        const decision = displayBacktest.decisions.find(
          (d) => d.decision_no === no,
        );
        if (decision) {
          setFocusReq((prev) => ({
            date: decision.exec_date,
            seq: (prev?.seq ?? 0) + 1,
          }));
        }
      }
    },
    [displayBacktest],
  );

  const handleRunIncrementalClick = useCallback(async () => {
    if (
      !effectiveCode ||
      running ||
      remoteRunning ||
      training ||
      remoteTraining ||
      isDisallowedStock
    ) {
      return;
    }
    setRunning(true);
    setRunError(null);
    try {
      const result = await runSingletonStrategy(
        effectiveCode,
        secType,
        effectiveSelection,
        faultTolerance,
        false,
        singletonRunTag(
          effectiveCode,
          secType,
          effectiveSelection,
          faultTolerance,
        ),
      );
      if (result.accepted) {
        refreshStatus();
      } else {
        setRunError(
          result.error || "The incremental strategy task could not be submitted.",
        );
      }
    } catch (e) {
      setRunError(formatFetchError(e));
    } finally {
      setRunning(false);
    }
  }, [
    effectiveCode,
    secType,
    running,
    remoteRunning,
    training,
    remoteTraining,
    isDisallowedStock,
    effectiveSelection,
    faultTolerance,
    refreshStatus,
  ]);

  const handleTrain = useCallback(async () => {
    if (
      !effectiveCode ||
      training ||
      running ||
      remoteTraining ||
      isDisallowedStock
    ) {
      return;
    }
    setTraining(true);
    setTrainError(null);
    try {
      const result = await trainStrategyModel(
        effectiveCode,
        secType,
        effectiveSelection,
        singletonTrainTag(effectiveCode, secType, effectiveSelection),
      );
      if (result.accepted) {
        refreshStatus();
      } else {
        setTrainError(
          result.error || "The training task could not be submitted.",
        );
      }
    } catch (e) {
      setTrainError(formatFetchError(e));
    } finally {
      setTraining(false);
    }
  }, [
    effectiveCode,
    secType,
    training,
    running,
    remoteTraining,
    isDisallowedStock,
    effectiveSelection,
    refreshStatus,
  ]);

  const subtitle = isDebt
    ? "ChinaBond yield-curve strategy — pick a curve and tenor to inspect Roof/Floor Trendlines rules or Oracle pivots (BUY at yield high, SELL at yield low; P&L computed on the constant-duration par-bond total-return image)."
    : secType === "stock"
      ? "Important stocks only (rank 0–1: mega-heavyweights, CSI 300 & STAR 50). Non-important stocks are disabled in the nav and rejected server-side."
      : "Select a security to view its code trend with the strategy's B/S decision markers layered on. Click a decision row below to spotlight its marker; Train Model trains the convolution kernels and runs the code trend with the finished model config, while Refresh runs an incremental update.";

  // The kernels line reads the DISPLAYED run's own kernel block (the
  // run-history selector's pick, not the next run's config). Oracle is a
  // binary run — it has no kernels.
  const kernelFamilies = useMemo(
    () => familiesOfStrategyName(selectionToStrategyName(effectiveSelection, faultTolerance)),
    [effectiveSelection, faultTolerance],
  );
  const showKernelChips = mode !== "oracle" && kernelFamilies.length > 0;

  return (
    <SecNavShell
      nav={nav}
      secTypes={SINGLETON_SEC_TYPES}
      title="Singleton Strategy"
      backPath="/strategy/forecast"
      backLabel="back to strategy forecast"
      subtitle={subtitle}
      refreshTooltip="Refresh classification trees and strategy results (bypass cache)"
      errorPrefix="classification data"
      navRows={tenorRow}
      hideContentWhileLoading={false}
    >
      {effectiveCode && (
        <Stack spacing={1.5}>
          <RunControls
            searchCode={effectiveCode}
            secType={secType}
            selection={selection}
            onSelectionChange={setSelection}
            mode={mode}
            onModeChange={setMode}
            runHistory={runHistory}
            selectedSeqId={selectedSeqId}
            onSelectRun={selectRun}
            running={running || remoteRunning}
            remoteRunning={remoteRunning}
            runError={runError}
            onRunIncrementalClick={handleRunIncrementalClick}
            training={training || remoteTraining}
            remoteTraining={remoteTraining}
            trainError={trainError}
            onTrainClick={handleTrain}
            runDisabled={isDisallowedStock}
            runDisabledReason={isDisallowedStock ? IMPORTANT_STOCK_MSG : null}
          />

            {loading && (
              <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
                <CircularProgress size={32} />
              </Box>
            )}

            {error && (
              <Alert severity="error" variant="filled">
                Failed to load backtest: {error}
              </Alert>
            )}

            {!loading && backtest && backtest.decisions.length > 0 && (
              <Box sx={{ display: "flex", gap: 2, flexWrap: "wrap" }}>
                <SummaryChip
                  label="Annualized Return"
                  value={`${backtest.summary.annualized_return_pct >= 0 ? "+" : ""}${backtest.summary.annualized_return_pct}%`}
                  color={
                    backtest.summary.annualized_return_pct >= 0 ? "success" : "error"
                  }
                />
                <SummaryChip
                  label="Realized P&L"
                  value={`${backtest.summary.realized_pnl >= 0 ? "+" : ""}${backtest.summary.realized_pnl.toLocaleString()}`}
                  color={
                    backtest.summary.realized_pnl >= 0 ? "success" : "error"
                  }
                />
                <SummaryChip
                  label="Trades"
                  value={`${backtest.summary.n_buys}B / ${backtest.summary.n_sells}S`}
                />
                <SummaryChip
                  label="MTM Equity"
                  value={`${backtest.summary.final_cash >= 0 ? "+" : ""}${backtest.summary.final_cash.toLocaleString()}`}
                  color={backtest.summary.final_cash >= 0 ? "success" : "error"}
                />
              </Box>
            )}

            {!loading && backtest && showKernelChips && (
              <KernelChips params={backtest.params} families={kernelFamilies} secType={secType} />
            )}

            {!loading &&
              (isDebt ? (
                <DebtStrategyChart
                  code={effectiveCode}
                  backtest={displayBacktest}
                  height={520}
                  selectedDecisionNo={selectedDecisionNo}
                  selectedPeriod={selectedPeriod}
                  focusDateRequest={focusReq}
                  onVisibleRangeChange={handleVisibleRange}
                />
              ) : (
                <SingletonStrategyCodeTrendChart
                  secType={secType as CodeTrendSecType}
                  code={effectiveCode}
                  name={displayBacktest?.name}
                  backtest={displayBacktest}
                  height={520}
                  selectedDecisionNo={selectedDecisionNo}
                  selectedPeriod={selectedPeriod}
                  focusDateRequest={focusReq}
                  onVisibleRangeChange={handleVisibleRange}
                  aiSearchKeywords={SINGLETON_AI_KEYWORDS}
                />
              ))}

            {!loading && backtest && backtest.decisions.length === 0 && (
              <Alert severity="info">
                No backtest results found for <b>{effectiveCode}</b> ({secType}
                ). Click <b>Train Model</b> or <b>Refresh</b> above to compute.
              </Alert>
            )}

            {!loading && risks && risks.risk_seq && (
              <RiskPanel
                risks={risks}
                selectedPeriod={selectedPeriod}
                onPeriodSelect={setSelectedPeriod}
              />
            )}

            {!loading && backtest && backtest.decisions.length > 0 && (
              <DecisionTable
                decisions={visibleDecisions}
                faultTolerance={backtest.fault_tolerance ?? 0}
                windowInfo={visibleRange ?? undefined}
                selectedDecisionNo={selectedDecisionNo}
                onSelectDecision={handleSelectDecision}
                ohlc={secType !== "debt" ? backtest.ohlc : undefined}
                params={backtest.params}
              />
            )}
          </Stack>
        )}
      </SecNavShell>
  );
}
