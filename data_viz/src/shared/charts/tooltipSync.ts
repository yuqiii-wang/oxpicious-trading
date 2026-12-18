/**
 * Cross-chart tooltip sync (manual showTip/hideTip).
 *
 * Forward the hovered category index to another chart as a pixel point, so
 * its axis tooltip + pointer render at the same date regardless of
 * per-series nulls. echarts.connect is NOT used for this: connect
 * propagates the source chart's seriesIndex+dataIndex, and the receiving
 * chart resolves the point from its own series at that index; when that
 * series has a null value at the hovered date the resolved point is NaN
 * and the tooltip silently goes empty/stale. Manual dispatch with a pixel
 * computed from the shared category index is deterministic.
 *
 * Lives in shared/charts since MaSpread (main plot ↔ MA-Chain Alignment)
 * uses the same mechanism alongside an echarts.connect group: connect
 * keeps the shared dataZoom window, this helper keeps the hover crosshair.
 *
 * The optional `mapIndex` generalizes the same-index forwarding to
 * category axes that measure DIFFERENT things (an offset column against a
 * date — the Trending Topics paths ↔ close-trend pair): the caller
 * translates the resolved source index into the sibling's index; NULL
 * mapping hides the sibling (no counterpart at that position).
 */
import type { MutableRefObject } from "react";
import type * as echarts from "echarts";

// Dispatch showTip on `to` at the pixel matching the hovered category
// index, or hide the tooltip AND the crosshair on leave/invalid index.
// `syncingRef` guards against
// re-entrant sync loops (showTip on `to` would otherwise re-trigger `to`'s
// own axis-pointer handlers). The dispatched showTip carries
// `escapeConnect: true` — if `to` sits in an echarts.connect group the
// broadcast would otherwise echo this pixel-coords tip (valid only in
// `to`'s own space) back to the source chart; escapeConnect marks the
// action as local-only.
//
// ECharts emits updateAxisPointer in THREE payload shapes: with
// `dataIndex` (axis snapped onto a series point), with only `axesInfo`
// (5.6: the hovered chart's series are all null at that date — its x
// entry names the category index; a leave event is the same shape with
// an EMPTY list), and with only `x`/`y` pixels (older builds). Pass the
// SOURCE chart as `from` and the pixel form is resolved through its own
// category axis (containPixel guard — a point off the source grid means
// a real leave, hide).
//
// `hideTip` alone is NOT a leave: in ECharts 5.6 it hides the tooltip card
// but leaves the crosshair this helper showed standing — a manually shown
// pointer is cleared by an axis-pointer `leave` update only. Without it
// every sibling kept a stale crosshair once the pointer left the hovered
// chart (the News Text States five-chart panel, 2026-12-12). The leave
// update is dispatched `silent`, so it re-fires none of `to`'s own
// handlers (a loud one would make the siblings clear each other forever),
// and `escapeConnect` like the tip.
function hideTipAndPointer(to: echarts.ECharts): void {
  to.dispatchAction({ type: "hideTip", escapeConnect: true });
  to.dispatchAction(
    { type: "updateAxisPointer", currTrigger: "leave", escapeConnect: true },
    { silent: true },
  );
}

export function syncTipTo(
  to: echarts.ECharts | null,
  params: unknown,
  syncingRef: MutableRefObject<boolean>,
  from?: echarts.ECharts | null,
  mapIndex?: (index: number) => number | null,
): void {
  if (!to || syncingRef.current) return;
  const p = params as {
    currTrigger?: string; dataIndex?: number; x?: number; y?: number;
    axesInfo?: Array<{ axisDim?: string; axisIndex?: number; value?: unknown }>;
  };
  if (p.currTrigger === "leave") {
    hideTipAndPointer(to);
    return;
  }
  let dataIndex = p.dataIndex;
  if ((dataIndex == null || !Number.isFinite(dataIndex)) && from != null && p.x != null && p.y != null) {
    if (!from.containPixel("grid", [p.x, p.y])) {
      hideTipAndPointer(to);
      return;
    }
    const idx = from.convertFromPixel({ xAxisIndex: 0 }, p.x);
    dataIndex = Number.isFinite(idx) ? Math.round(idx) : NaN;
  }
  // ECharts 5.6 event shape, no snapped series point (the hovered chart's
  // series are ALL null at that date — the null-row case this helper exists
  // for): no `dataIndex`, no `x`/`y`, but `axesInfo` names the x axis's
  // value — the category index. A leave event has the same shape with an
  // EMPTY list, so it still falls through to the hide below.
  if (dataIndex == null || !Number.isFinite(dataIndex)) {
    const xInfo = p.axesInfo?.find((a) => a.axisDim === "x" && a.axisIndex === 0);
    if (xInfo != null && Number.isFinite(xInfo.value)) dataIndex = xInfo.value as number;
  }
  if (dataIndex == null || !Number.isFinite(dataIndex) || dataIndex < 0) {
    hideTipAndPointer(to);
    return;
  }
  // MAPPED sync (the source and the sibling measure different things —
  // e.g. an offset column against a date): the caller translates the
  // resolved source category index into the sibling's category index.
  // Reached only after the leave guards above (a real hover), so a NULL
  // mapping means "this source position has no sibling counterpart" —
  // hide, don't show a stale or wrong crosshair.
  if (mapIndex != null) {
    dataIndex = mapIndex(dataIndex);
    if (dataIndex == null || !Number.isFinite(dataIndex) || dataIndex < 0) {
      hideTipAndPointer(to);
      return;
    }
  }
  const x = to.convertToPixel({ xAxisIndex: 0 }, dataIndex);
  if (!Number.isFinite(x)) return;
  syncingRef.current = true;
  try {
    to.dispatchAction({
      type: "showTip",
      escapeConnect: true,
      x,
      // The card anchors at the chart's vertical middle; ECharts flips it
      // ABOVE that anchor when it does not fit below (it then covers the
      // caption above the chart and drags the date pill along) — a stacked
      // chart must be tall enough for its own card: ≥ 240px for a
      // three-series one.
      y: to.getHeight() / 2,
    });
  } finally {
    syncingRef.current = false;
  }
}
