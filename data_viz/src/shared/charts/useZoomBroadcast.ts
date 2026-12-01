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
 * group and echoes). The zoomSyncing flag stops the pair echo; windowRef
 * re-applies the live window when a footer plot mounts (it has no slider
 * state of its own to restore).
 */
import { useCallback, useRef } from "react";
import type * as echarts from "echarts";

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
          if (j !== idx && inst != null && !inst.isDisposed()) {
            inst.dispatchAction({
              type: "dataZoom",
              start: dz.start,
              end: dz.end,
              escapeConnect: true,
            });
          }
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
