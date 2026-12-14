/**
 * useVisibleRange — the onVisibleRangeChange reporter for OhlcChart.
 * Maps the dataZoom's live start/end % back onto the category-axis dates
 * and reports the visible range. Fired on ECharts 'datazoom' events AND
 * on every rows rebuild (the option re-anchor). The callback lives in a
 * ref so the chart.on binding (made once) always calls the freshest
 * closure without re-binding on parent re-renders.
 *
 * THE BINDING CAVEAT — this hook binds `datazoom` from THIS component's
 * effect, i.e. once per chart-dates change, to whichever instance the
 * ref holds at that instant. A chart whose dates and mount land in the
 * SAME commit (an option that goes null → data) is swapped right after
 * under React StrictMode's dev remount of the chart wrapper's effects,
 * and the binding stays on the disposed first instance until the dates
 * change again. Such a page binds the zoom event through the chart's own
 * `onEvents` instead (the wrapper re-binds those on the remount) and
 * reads the window with `readVisibleRange` — see the Trending Topics
 * page's chart ↔ date-strip sync.
 */
import { useCallback, useEffect, useRef } from "react";
import type { MutableRefObject } from "react";
import type { ECharts } from "echarts";

export type VisibleRange = { start: string; end: string } | null;

/** The visible date window of a category-axis chart: its first dataZoom's
 *  live start/end % mapped back onto the axis dates. NULL without a chart
 *  or dates, or when the instance was disposed mid-read (HMR / unmount). */
export function readVisibleRange(
  chart: Pick<ECharts, "getOption"> | null,
  chartDates: readonly string[],
): VisibleRange {
  const n = chartDates.length;
  if (!chart || n === 0) return null;
  try {
    const dz = (
      chart.getOption() as
        | { dataZoom?: Array<{ start?: number; end?: number }> }
        | undefined
    )?.dataZoom?.[0];
    const s = typeof dz?.start === "number" ? dz.start : 0;
    const e = typeof dz?.end === "number" ? dz.end : 100;
    const startIdx = Math.max(0, Math.min(n - 1, Math.floor((s / 100) * (n - 1))));
    const endIdx = Math.max(0, Math.min(n - 1, Math.ceil((e / 100) * (n - 1))));
    return { start: chartDates[startIdx], end: chartDates[endIdx] };
  } catch {
    // Instance disposed mid-read (HMR / unmount) — skip this report.
    return null;
  }
}

export function useVisibleRangeReporter(
  chartRef: MutableRefObject<ECharts | null>,
  chartDates: string[],
  onVisibleRangeChange?: (range: VisibleRange) => void,
): void {
  const visibleRangeCbRef = useRef(onVisibleRangeChange);
  useEffect(() => {
    visibleRangeCbRef.current = onVisibleRangeChange;
  }, [onVisibleRangeChange]);

  const emitVisibleRange = useCallback(() => {
    const cb = visibleRangeCbRef.current;
    if (!cb) return;
    const chart = chartRef.current;
    if (!chart || chartDates.length === 0) {
      cb(null);
      return;
    }
    // a read that threw (instance disposed mid-read — HMR / unmount) is
    // NULL here: skip this report
    const range = readVisibleRange(chart, chartDates);
    if (range != null) cb(range);
    // chartRef is the caller's useRef — identity-stable, like a local ref.
  }, [chartRef, chartDates]);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const handler = () => emitVisibleRange();
    chart.on("datazoom", handler);
    return () => {
      chart.off("datazoom", handler);
    };
    // chartRef is the caller's useRef — identity-stable, like a local ref.
  }, [emitVisibleRange, chartRef]);

  // Initial report + re-report after rebuilds (the option effect re-anchors
  // the window; 'datazoom' alone never fires for those).
  useEffect(() => {
    emitVisibleRange();
  }, [emitVisibleRange]);
}
