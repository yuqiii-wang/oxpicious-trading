/**
 * The Gaps row's bottom gap plot — the close's GAP from the enabled day
 * range's low/high (the read-time derived gap_low_Wd / gap_high_Wd
 * columns: close minus the window's rolling MIN/MAX valid close, the
 * same whole-window extremes the rise/fall slope lines anchor to).
 * Replaces the Δ-since-last-anchor lines in the Gaps row's right-axis
 * slot (the Trendlines row keeps its Δ plot). Same band-offset pattern
 * as changeSince.ts (the Gaps row's sibling): one shared scale maps the
 * signed range into the [0,100] band of the fixed 0-400 right axis,
 * zero pinned mid-band at 50 as the central separation line.
 *   Gap Low(Wd)  = close − range low, ≥ 0 — the side ABOVE the line,
 *              the distance off the floor;
 *   Gap High(Wd) = close − range high, ≤ 0 — the side BELOW the line,
 *              the distance off the roof.
 * A line at its zero = price sitting exactly on that range extreme.
 * Colors follow the side convention: gap low in the floor blue, gap
 * high in the roof orange. Raw price units — NOT rebased in percentage
 * ohlcMode (the tooltip row rebases for display), mirroring the Δ
 * lines' convention.
 */
import type { SeriesList } from "../_common";
import type { RoofFloorState } from "./state";
import { toChangeSinceBand } from "./changeSince";
import { ROOF_COLOR, FLOOR_COLOR } from "@/shared/charts/roofFloor/colors";

/** Legend names of the two gap lines — the GAP marks the distance from
 *  the enabled day range's low/high (its whole-window extreme close). */
export const gapLowName = (w: number) => `Gap Low(${w}d)`;
export const gapHighName = (w: number) => `Gap High(${w}d)`;

/** The two gap lines on the offset right axis (z 3, band-mapped); the
 *  gap-low line carries the dashed zero guide — the central separation
 *  line between the sides. `maxAbs` is the shared scale from
 *  changeSinceMaxAbsOf (computed once by the caller for the axis too). */
export function appendGapLinesSeries(
  series: SeriesList,
  state: RoofFloorState,
  axisLineColor: string,
  maxAbs: number,
): void {
  if (!(state.rfAligned && state.rfW != null) || state.roofFloorWinArrays == null) return;
  const w = state.rfW;
  const lowData = state.roofFloorWinArrays.gapLow;
  const highData = state.roofFloorWinArrays.gapHigh;
  const zeroGuide = {
    markLine: {
      silent: true as const,
      symbol: ["none", "none"] as [string, string],
      label: { show: false },
      lineStyle: {
        type: "dashed" as const,
        color: axisLineColor,
        width: 1,
        opacity: 0.55,
      },
      data: [{ yAxis: 50 }],
    },
  };
  series.push({
    type: "line",
    name: gapLowName(w),
    data: lowData.map((v) =>
      v != null && Number.isFinite(v) ? toChangeSinceBand(v, maxAbs) : null,
    ),
    symbol: "none",
    yAxisIndex: 1,
    lineStyle: { color: FLOOR_COLOR, width: 1.2, opacity: 0.85 },
    z: 3,
    clip: true,
    ...zeroGuide,
  });
  series.push({
    type: "line",
    name: gapHighName(w),
    data: highData.map((v) =>
      v != null && Number.isFinite(v) ? toChangeSinceBand(v, maxAbs) : null,
    ),
    symbol: "none",
    yAxisIndex: 1,
    lineStyle: { color: ROOF_COLOR, width: 1.2, opacity: 0.85 },
    z: 3,
    clip: true,
  });
}
