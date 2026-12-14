/**
 * useZoomBroadcast — the shared-window machinery of the in-card multi-plot
 * parent box (time-slider-dev skill): ONE BaseChart card carries the ONLY
 * dataZoom slider; the slider-less footer plots follow the main plot's
 * window through a manual dataZoom broadcast.
 *
 * Why a manual broadcast beside the page's echarts.connect group: connect
 * cannot reach a slider-less sibling for zoom — a slider dispatches its
 * action with the slider's component id, and the stripped chart has no
 * component with that id. The plots still join the page connect group
 * (crosshair + tooltip + zoom share with the OTHER page panels).
 *
 * Mechanics: a plot's onEvents.dataZoom reads params.batch?.[0] ?? params
 * and re-dispatches {start, end} to the sibling instances with
 * escapeConnect: true (the window already reached the connect group from
 * its source; without the flag the dispatch re-propagates through the
 * group and echoes). Two guards stop a pair echo: the zoomSyncing flag for
 * the sibling's own event, and showsZoomWindow for a sibling that already
 * shows the window (see there — that second guard is what keeps a
 * connect-forwarded window from echoing back to its source and recursing).
 * windowRef re-applies the live window when a footer plot mounts (it has no
 * slider state of its own to restore).
 */
import { useCallback, useRef } from "react";
import type * as echarts from "echarts";

/** True when the chart already shows exactly this dataZoom window — every
 *  component on the same percent start/end. A sibling in that state gets no
 *  re-send: the dispatch would be redundant at best, and when THIS plot
 *  received the window through the page's connect group the sibling is the
 *  zoom's SOURCE — echoing back makes it fan the window out again. The pair
 *  then ping-pongs and the fan-out recurses until the stack overflows
 *  (ECharts 5.6: the source's own brushSelect fan-out re-marks the group
 *  "updated" while the zoom's fan-out is still in flight, so the footer's
 *  pending guard passes again). Observed 2026-12-04 on the Macro page's
 *  Global boxes: a slider drag froze the page until a RangeError, then left
 *  the group's connect status stuck "pending" (cross-chart sync dead). */
export function showsZoomWindow(
  inst: echarts.ECharts,
  start: number,
  end: number,
): boolean {
  const live = (
    inst.getOption() as { dataZoom?: Array<{ start?: number; end?: number }> } | undefined
  )?.dataZoom;
  if (!live || live.length === 0) return false;
  // Percent windows are floats — the tolerance sits far below a pixel.
  const near = (a: number | undefined, b: number): boolean =>
    typeof a === "number" && Math.abs(a - b) < 1e-6;
  return live.every((dz) => near(dz.start, start) && near(dz.end, end));
}

export interface ZoomBroadcast {
  /** Pass per plot: `onReady={chartOnReady(idx)}` — idx 0 is the main
   *  (slider) plot; every other idx re-applies the live window on mount. */
  chartOnReady: (idx: number) => (inst: echarts.ECharts) => void;
  /** The per-plot dataZoom event map. Feed the box's shared tick handler
   *  (`ticks.onEvents.datazoom`) so the width-aware date ticks re-pick on
   *  zoom; wrap the call in the caller's useMemo keyed on the ticks
   *  identity so EChart's handler rebind stays stable. */
  broadcastEvents: (
    idx: number,
    ticksDatazoom?: (params: unknown) => void,
  ) => Record<string, (params: unknown) => void>;
}

export function useZoomBroadcast(plotCount: number): ZoomBroadcast {
  const chartRefs = useRef<Array<echarts.ECharts | null>>(
    Array.from({ length: plotCount }, () => null),
  );
  const zoomSyncing = useRef(false);
  const windowRef = useRef<{ start: number; end: number } | null>(null);

  const handleDataZoom = useCallback(
    (idx: number) => (params: unknown) => {
      if (zoomSyncing.current) return;
      const p = params as {
        start?: number;
        end?: number;
        batch?: Array<{ start?: number; end?: number }>;
      };
      const dz = p.batch?.[0] ?? p;
      if (dz.start == null || dz.end == null) return;
      windowRef.current = { start: dz.start, end: dz.end };
      zoomSyncing.current = true;
      try {
        chartRefs.current.forEach((inst, j) => {
          if (j === idx || inst == null || inst.isDisposed()) return;
          if (showsZoomWindow(inst, dz.start, dz.end)) return;
          inst.dispatchAction({
            type: "dataZoom",
            start: dz.start,
            end: dz.end,
            escapeConnect: true,
          });
        });
      } finally {
        zoomSyncing.current = false;
      }
    },
    [],
  );

  const chartOnReady = useCallback(
    (idx: number) => (inst: echarts.ECharts) => {
      chartRefs.current[idx] = inst;
      const win = windowRef.current;
      if (idx !== 0 && win) {
        inst.dispatchAction({
          type: "dataZoom",
          start: win.start,
          end: win.end,
          escapeConnect: true,
        });
      }
    },
    [],
  );

  const broadcastEvents = useCallback(
    (idx: number, ticksDatazoom?: (params: unknown) => void) => ({
      dataZoom: (params: unknown) => {
        ticksDatazoom?.(params);
        handleDataZoom(idx)(params);
      },
    }),
    [handleDataZoom],
  );

  return { chartOnReady, broadcastEvents };
}
