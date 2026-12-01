/**
 * Roof/Floor Trendlines shared kit — the chart-agnostic pieces of the
 * MA-Spread roof/floor stack, shared with the Debt Short-Term Movements
 * page's Roof/Floor card (the trendline math, the side colors, and the
 * est-level markLine block). The MaSpread-specific pieces (the OHLC
 * anchor state, the change-since band axis, the rebound audit, the
 * tooltip rows) stay in the page's own chartOption/roofFloor/.
 */
export {
  ROOF_COLOR,
  FLOOR_COLOR,
  ROOF_COLOR_LIGHT,
  FLOOR_COLOR_LIGHT,
} from "./colors";
export { trendlineSegment, rollingExtremes } from "./envelope";
export {
  buildRoofFloorEstimateState,
  type EstimateMarkLine,
  type RoofFloorEstimateState,
} from "./estimate";
