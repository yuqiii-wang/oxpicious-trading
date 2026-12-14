/**
 * Shared cross-chart sync for the analysis pages' stacked time charts
 * (time-slider-dev: the manual dataZoom broadcast + syncTipTo hover
 * crosshair — NOT echarts.connect: these panels carry null rows, and a
 * slider dispatches with its own component id). The slider lives on the
 * page's FIRST chart only; siblings stripZoomSlider and follow through
 * the broadcast. Single-chart pages don't mount the hook.
 *
 * Lived under pages/Debt/ until 2026-12-05, when the Commons "Macro"
 * page needed the same sync (pages/Debt/useChartSync.ts re-exports it).
 */
import { useCallback, useMemo, useRef } from "react";
import type { ECharts } from "echarts";
import { syncTipTo } from "@/shared/charts/tooltipSync";

export function useChartSync(count: number) {
  const chartRefs = useRef<Array<ECharts | null>>(
    Array.from({ length: count }, () => null));
  const zoomSyncing = useRef(false);
  const tipSyncing = useRef(false);
  const handleDataZoom = useCallback((idx: number) => (params: unknown) => {
    if (zoomSyncing.current) return;
    const p = params as {
      start?: number; end?: number;
      batch?: Array<{ start?: number; end?: number }>;
    };
    const dz = p.batch?.[0] ?? p;
    if (dz.start == null || dz.end == null) return;
    zoomSyncing.current = true;
    try {
      chartRefs.current.forEach((inst, j) => {
        if (j !== idx && inst != null && !inst.isDisposed()) {
          inst.dispatchAction({
            type: "dataZoom", start: dz.start, end: dz.end,
          });
        }
      });
    } finally {
      zoomSyncing.current = false;
    }
  }, []);
  const handleAxisPointer = useCallback((idx: number) => (params: unknown) => {
    const from = chartRefs.current[idx];
    chartRefs.current.forEach((to, j) => {
      if (j !== idx) syncTipTo(to, params, tipSyncing, from);
    });
  }, []);
  const chartOnReady = useCallback(
    (idx: number) => (inst: ECharts) => { chartRefs.current[idx] = inst; },
    []);
  const chartEvents = useMemo(
    () => Array.from({ length: count }, (_, idx) => ({
      dataZoom: handleDataZoom(idx),
      updateAxisPointer: handleAxisPointer(idx),
    })),
    [count, handleDataZoom, handleAxisPointer],
  );
  return { chartOnReady, chartEvents };
}
