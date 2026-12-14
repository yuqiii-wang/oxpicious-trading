/**
 * DebtStrategyChart — BaseChart-inherited ChinaBond yield-curve strategy chart
 * for SingletonStrategyPage's debt scope.
 *
 * Plots the curve's yield (%) on the left axis with BUY markers at yield highs
 * and SELL markers at yield lows, paired with Total P&L (computed on the
 * constant-duration par-bond total-return price image) on the right axis.
 * Reports visible date range changes so DecisionTable mirrors the slider window
 * and supports row-click focus panning.
 */
import { useCallback, useEffect, useMemo, useRef } from "react";
import type * as echarts from "echarts";
import type { StrategyBacktestResponse } from "@shared/types";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import type { SelectedPeriod } from "../_common/types";
import { buildDebtStrategyOption } from "./debtStrategyOption";

export interface DebtStrategyChartProps {
  code: string;
  backtest: StrategyBacktestResponse | null;
  height?: number;
  selectedDecisionNo?: number | null;
  selectedPeriod?: SelectedPeriod | null;
  focusDateRequest?: { date: string; seq: number } | null;
  onVisibleRangeChange?: (range: { start: string; end: string } | null) => void;
}

export default function DebtStrategyChart({
  code,
  backtest,
  height = 520,
  selectedDecisionNo = null,
  selectedPeriod = null,
  focusDateRequest = null,
  onVisibleRangeChange,
}: DebtStrategyChartProps) {
  const themeMode = useChartThemeMode();
  const chartRef = useRef<echarts.ECharts | null>(null);
  const dates = useMemo(
    () => backtest?.ohlc.map((r) => r.date) ?? [],
    [backtest],
  );

  const option = useMemo(
    () =>
      backtest && backtest.ohlc.length > 0
        ? buildDebtStrategyOption(
            backtest,
            themeMode,
            selectedDecisionNo,
            selectedPeriod,
          )
        : null,
    [backtest, themeMode, selectedDecisionNo, selectedPeriod],
  );

  const emitRange = useCallback(() => {
    if (!onVisibleRangeChange || dates.length === 0) return;
    const inst = chartRef.current;
    if (!inst || inst.isDisposed()) {
      onVisibleRangeChange({ start: dates[0], end: dates[dates.length - 1] });
      return;
    }
    const opt = inst.getOption() as
      | { dataZoom?: Array<{ start?: number; end?: number }> }
      | undefined;
    const dz = opt?.dataZoom?.[0];
    const startPct = dz?.start ?? 0;
    const endPct = dz?.end ?? 100;
    const lo = Math.max(
      0,
      Math.min(dates.length - 1, Math.floor((startPct / 100) * (dates.length - 1))),
    );
    const hi = Math.max(
      lo,
      Math.min(dates.length - 1, Math.ceil((endPct / 100) * (dates.length - 1))),
    );
    onVisibleRangeChange({ start: dates[lo], end: dates[hi] });
  }, [dates, onVisibleRangeChange]);

  useEffect(() => {
    emitRange();
  }, [emitRange]);

  useEffect(() => {
    if (!focusDateRequest || !chartRef.current || dates.length === 0) return;
    const idx = dates.indexOf(focusDateRequest.date);
    if (idx < 0) return;
    const pct = (idx / Math.max(1, dates.length - 1)) * 100;
    const span = 20;
    const start = Math.max(0, Math.min(100 - span, pct - span / 2));
    const end = Math.min(100, start + span);
    chartRef.current.dispatchAction({ type: "dataZoom", start, end });
  }, [focusDateRequest, dates]);

  const onEvents = useMemo(
    () => ({
      datazoom: () => emitRange(),
    }),
    [emitRange],
  );

  const subtitle = backtest
    ? `${backtest.name} (${code}) · yield % left (BUY at yield high / SELL at yield low) · constant-duration bond total-return P&L right · ${dates.length} sessions`
    : code;

  return (
    <BaseChart
      title={`Debt Yield Strategy — ${backtest?.name ?? code}`}
      subtitle={subtitle}
      option={option}
      emptyText={`No yield curve history found for ${code}`}
      height={height}
      onReady={(inst) => {
        chartRef.current = inst;
        emitRange();
      }}
      onEvents={onEvents}
    />
  );
}
