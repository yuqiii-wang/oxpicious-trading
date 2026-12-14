/**
 * Roof/Floor Gaps rendering — the rise/fall slope lines (the new row's
 * own overlay on top of the shared roof/floor state). Each line is the
 * SOLID segment from the window's WHOLE-WINDOW extreme (the 1st extreme,
 * marked by ONE solid triangle) to the clicked date's close — the
 * trendline style of the Trendlines row, anchored at the actual extreme
 * point: rise from the window's lowest valid close (slope >= 0), fall
 * from its highest (slope <= 0). The extreme's position is located
 * client-side over the pair's closes within the window span
 * [click − W + 1 … click] (min/max valid close, ties → earliest — the
 * stored legs' selection rule; the DB slope gates the draw, the
 * endpoints are the extreme → close pair). No 2nd-extreme involvement —
 * the (top, 2nd) trendlines and their hollow markers remain the
 * Trendlines row's. The GAP itself rides the gap lines (gapLines.ts —
 * the shared right-axis slot: close minus the range's rolling min/max
 * close); this module adds only the two slope lines + their markers.
 */
import type { SeriesList } from "../_common";
import type { RoofFloorAnchorItem, RoofFloorState } from "./state";
import { ROOF_COLOR, FLOOR_COLOR } from "@/shared/charts/roofFloor/colors";

/** Legend names of the two slope lines. */
export const riseSlopeName = (w: number) => `Rise(${w}d)`;
export const fallSlopeName = (w: number) => `Fall(${w}d)`;

/** Which roof/floor row owns the enabled window: "trend" = the Roof/Floor
 *  Trendlines row (the (top, 2nd) trendlines + the rebound audit),
 *  "gaps" = the Roof/Floor Gaps row (the envelope + the rise/fall slope
 *  segments to the clicked close + their 1st-extreme triangles, no
 *  rebound audit). */
export type RoofFloorMode = "trend" | "gaps";

/** The two slope segments for the enabled window at the clicked date —
 *  each a TWO-POINT [x, y] list from the window's whole-window extreme
 *  to the clicked close (null where the slope, the clicked close or a
 *  usable extreme is missing); plus the extremes themselves (the solid
 *  triangle markers' anchor points, null with their segments). */
export interface RiseFallSlopeSegs {
  riseSeg: Array<[number, number]> | null;
  fallSeg: Array<[number, number]> | null;
  riseExtreme: [number, number] | null;
  fallExtreme: [number, number] | null;
}

/** The window's whole-window close extreme, the stored legs' rule:
 *  min (rise) / max (fall) VALID close over [click − W + 1 … click],
 *  ties → earliest. Returns the [idx, value] pair, null when the window
 *  holds no valid close. */
function windowExtreme(
  closes: Array<number | null>,
  startIdx: number,
  clickIdx: number,
  side: "min" | "max",
): [number, number] | null {
  let bestIdx = -1;
  let bestV = side === "min" ? Infinity : -Infinity;
  for (let i = startIdx; i <= clickIdx; i += 1) {
    const c = closes[i];
    if (c == null || !Number.isFinite(c)) continue;
    if (side === "min" ? c < bestV : c > bestV) {
      bestV = c;
      bestIdx = i;
    }
  }
  return bestIdx >= 0 ? [bestIdx, bestV] : null;
}

export function buildRiseFallSlopeSegs(
  state: RoofFloorState,
  closes: Array<number | null>,
  clickIdx: number | null,
): RiseFallSlopeSegs {
  const empty: RiseFallSlopeSegs = {
    riseSeg: null, fallSeg: null, riseExtreme: null, fallExtreme: null,
  };
  if (!(state.rfAligned && state.rfW != null) || clickIdx == null) return empty;
  const w = state.rfW;
  const n = state.roofHighLine.length;
  if (clickIdx < 0 || clickIdx >= n) return empty;
  const close = closes[clickIdx];
  const riseSlope = state.roofFloorWinArrays?.riseSlope[clickIdx] ?? null;
  const fallSlope = state.roofFloorWinArrays?.fallSlope[clickIdx] ?? null;
  if (close == null || !Number.isFinite(close)) return empty;

  const startIdx = Math.max(0, clickIdx - (w - 1));
  const riseExtreme = riseSlope != null && Number.isFinite(riseSlope)
    ? windowExtreme(closes, startIdx, clickIdx, "min")
    : null;
  const fallExtreme = fallSlope != null && Number.isFinite(fallSlope)
    ? windowExtreme(closes, startIdx, clickIdx, "max")
    : null;
  return {
    riseSeg: riseExtreme ? [riseExtreme, [clickIdx, close]] : null,
    fallSeg: fallExtreme ? [fallExtreme, [clickIdx, close]] : null,
    riseExtreme,
    fallExtreme,
  };
}

/** The two slope lines + their 1st-extreme markers — the Trendlines
 *  row's visual style (SOLID 1.8 lines, ONE filled triangle per side at
 *  the extreme: up for the fall/roof side, down for the rise/floor
 *  side), only the (top, 2nd) trendlines and their hollow 2nd markers
 *  stay exclusive to that row. Rise in the floor blue (it anchors on
 *  the window's low), Fall in the roof orange (the window's high). */
export function appendRiseFallSlopeSeries(
  series: SeriesList,
  w: number,
  segs: RiseFallSlopeSegs,
): void {
  if (segs.fallSeg != null) {
    series.push({
      type: "line",
      name: fallSlopeName(w),
      data: segs.fallSeg,
      symbol: "none",
      lineStyle: { color: ROOF_COLOR, width: 1.8, opacity: 0.95 },
      z: 12,
      clip: true,
    });
  }
  if (segs.riseSeg != null) {
    series.push({
      type: "line",
      name: riseSlopeName(w),
      data: segs.riseSeg,
      symbol: "none",
      lineStyle: { color: FLOOR_COLOR, width: 1.8, opacity: 0.95 },
      z: 12,
      clip: true,
    });
  }
  const marks: RoofFloorAnchorItem[] = [];
  if (segs.fallExtreme != null) {
    marks.push({
      value: segs.fallExtreme,
      symbol: "triangle",
      symbolRotate: 0,
      itemStyle: { color: ROOF_COLOR, borderColor: ROOF_COLOR, borderWidth: 1 },
    });
  }
  if (segs.riseExtreme != null) {
    marks.push({
      value: segs.riseExtreme,
      symbol: "triangle",
      symbolRotate: 180,
      itemStyle: { color: FLOOR_COLOR, borderColor: FLOOR_COLOR, borderWidth: 1 },
    });
  }
  if (marks.length > 0) {
    series.push({
      type: "scatter",
      name: "_riseFallExtremes",
      data: marks,
      symbolSize: 9,
      z: 13,
      tooltip: { show: false },
    });
  }
}
