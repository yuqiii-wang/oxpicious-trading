/**
 * chart/gapLines — the Roof/Floor overlays for the Margin Trends composite
 * (normalized industry curves only), the ma-spread Roof/Floor section's
 * two renderings applied to the displayed member-average curve:
 *
 *   GAPS — the ma-spread Roof/Floor Gaps row's gap plot
 * (roofFloor/gapLines.ts). The two DB-served gap columns per window —
 *   Gap Low(Wd)  = curve − trailing-W rolling MIN(curve), ≥ 0 — the side
 *                ABOVE the line, the distance off the window floor;
 *   Gap High(Wd) = curve − trailing-W rolling MAX(curve), ≤ 0 — the side
 *                BELOW the line, the distance off the window roof;
 * (member-delta change dates are excluded server-side — their gap values
 * are NULL, so the lines break there where the member-change dots mark
 * the jump) — ride a band-offset right axis (the ma-spread deriv/gap
 * band pattern: one shared scale maps the signed range into the [0,100]
 * band of the fixed 0-400 axis, zero pinned mid-band at 50 as the
 * central separation line). Colors follow the side convention: gap low
 * in the floor blue, gap high in the roof orange (the shared roofFloor
 * palette). Raw curve units (亿 after the pivot) — the axis ticks read
 * back in the same units.
 *
 *   TRENDLINES — the ma-spread Roof/Floor Trendlines row: the window's
 * rolling MAX (roof, above the curve) and MIN (floor, below) LINES
 * themselves, on the curve's own axis. Derived client-side from the same
 * gaps payload (roof = curve − gap high, floor = curve − gap low — the
 * DB serves the distances, the curve row carries the level), so the
 * member-change exclusion rides along: the lines break at the dots.
 *
 * The band mapping is re-declared here page-locally (group internals are
 * not shared across groups — the ma-spread changeSince.ts precedent).
 */
import { axisColors } from "@/theme/chart-palette";
import { FLOOR_COLOR, ROOF_COLOR } from "@/shared/charts/roofFloor/colors";
import { fmtNum } from "@/lib/series";

/** The mutable series array the option builders push into. */
type SeriesList = Extract<import("echarts").EChartsOption["series"], unknown[]>;

/** The axis color tokens axisColors(mode) resolves for the theme. */
type AxisColors = ReturnType<typeof axisColors>;

/** Legend names of the two gap lines — the GAP marks the distance from
 *  the trailing window's rolling extreme of the displayed curve. */
export const gapLowName = (w: number) => `Gap Low(${w}d)`;
export const gapHighName = (w: number) => `Gap High(${w}d)`;

/** Both gap series' legend names for one window (the tooltip's
 *  margin-row exclusion list). */
export function gapSeriesNames(w: number): string[] {
  return [gapLowName(w), gapHighName(w)];
}

/** Legend names of the two trendline series — the rolling extreme LINES
 *  themselves (roof above the curve, floor below). */
export const rfRoofName = (w: number) => `Roof(${w}d)`;
export const rfFloorName = (w: number) => `Floor(${w}d)`;

/** Both trendline series' legend names for one window (the tooltip's
 *  margin-row exclusion list). */
export function rfSeriesNames(w: number): string[] {
  return [rfRoofName(w), rfFloorName(w)];
}

/** The band geometry mirrors ma-spread's derivTrend/changeSince band:
 *  the [0,100] band of the fixed 0-400 axis, zero pinned at 50. */
const BAND_ZERO_POS = 50;

/** Max |gap| across BOTH sides (finite values only, 亿) — one shared
 *  scale keeps the two sides' magnitudes comparable; 1 when both are
 *  empty/all-null so the scale stays finite. */
export function gapMaxAbsOf(arrays: Array<Array<number | null>>): number {
  let maxAbs = 0;
  for (const arr of arrays) {
    for (const v of arr) {
      if (v != null && Number.isFinite(v)) {
        maxAbs = Math.max(maxAbs, Math.abs(v));
      }
    }
  }
  if (!(maxAbs > 0) || !Number.isFinite(maxAbs)) maxAbs = 1;
  return maxAbs;
}

/** Raw gap value (亿) → its band position on the 0-400 axis. */
const toGapBand = (v: number, maxAbs: number): number =>
  BAND_ZERO_POS + v * (BAND_ZERO_POS / maxAbs);

/** Axis tick position inside the band → back in 亿. */
const gapBandToOriginal = (v: number, maxAbs: number): number =>
  ((v - BAND_ZERO_POS) / BAND_ZERO_POS) * maxAbs;

/** Inputs of the two gap series — index-aligned arrays over the chart's
 *  shared date axis (亿), the picked window, the shared scale, and the
 *  axis bindings (the top grid + the band-offset right axis, bound by
 *  computed index by the caller). */
export interface MarginGapSeriesInput {
  gapLow: Array<number | null>;
  gapHigh: Array<number | null>;
  window: number;
  maxAbs: number;
  xAxisIndex: number;
  yAxisIndex: number;
}

/** The two gap lines on the offset right axis (z 3, band-mapped); the
 *  gap-low line carries the dashed zero guide — the central separation
 *  line between the sides (the ma-spread gapLines.ts convention). */
export function buildMarginGapSeries(
  input: MarginGapSeriesInput,
  axisLineColor: string,
): SeriesList {
  const { gapLow, gapHigh, window, maxAbs, xAxisIndex, yAxisIndex } = input;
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
      data: [{ yAxis: BAND_ZERO_POS }],
    },
  };
  return [
    {
      type: "line",
      name: gapLowName(window),
      data: gapLow.map((v) =>
        v != null && Number.isFinite(v) ? toGapBand(v, maxAbs) : null,
      ),
      symbol: "none",
      xAxisIndex,
      yAxisIndex,
      lineStyle: { color: FLOOR_COLOR, width: 1.2, opacity: 0.85 },
      z: 3,
      clip: true,
      ...zeroGuide,
    },
    {
      type: "line",
      name: gapHighName(window),
      data: gapHigh.map((v) =>
        v != null && Number.isFinite(v) ? toGapBand(v, maxAbs) : null,
      ),
      symbol: "none",
      xAxisIndex,
      yAxisIndex,
      lineStyle: { color: ROOF_COLOR, width: 1.2, opacity: 0.85 },
      z: 3,
      clip: true,
    },
  ];
}

/** Band-offset gap axis (the ma-spread deriv/gap overlay's pattern):
 *  fixed 0-400 range so the transformed lines (band [0,100], zero pinned
 *  at 50) hug the bottom quarter of the top grid; tick labels inside the
 *  band read back in ORIGINAL units (亿) — −maxAbs at the band bottom, 0
 *  at the central line, +maxAbs at its top; labels above 100 stay blank
 *  (the 100-400 stretch is reserved headroom, not data). No axis name —
 *  the legend + caption carry the meaning (ma-spread convention). */
export function buildMarginGapAxis(c: AxisColors, maxAbs: number) {
  return {
    type: "value" as const,
    min: 0,
    max: 400,
    interval: 50,
    nameTextStyle: { color: c.textColor, fontSize: 9 },
    axisLine: { lineStyle: { color: c.axisLineColor } },
    axisLabel: {
      color: c.textColor,
      fontSize: 9,
      formatter: (v: number) =>
        v <= 100 ? fmtNum(gapBandToOriginal(v, maxAbs), 2) : "",
    },
    splitLine: { show: false },
  };
}

/** The trendlines series' inputs — index-aligned arrays over the chart's
 *  shared date axis (亿), the picked window, and the axis bindings (the
 *  top grid + the SAME left axis the curve lines ride — the trendlines
 *  are curve-level values, no band mapping). */
export interface RoofFloorSeriesInput {
  roof: Array<number | null>;
  floor: Array<number | null>;
  window: number;
  xAxisIndex: number;
  yAxisIndex: number;
}

/** The two trendline lines on the curve's own axis (z 3, dashed — the
 *  ma-spread roof/floor line convention; roof in the roof orange, floor
 *  in the floor blue). NULL on member-change dates (the gaps payload's
 *  exclusion) — the lines break there where the dots mark the jump. */
export function buildRoofFloorSeries(
  input: RoofFloorSeriesInput,
): SeriesList {
  const { roof, floor, window, xAxisIndex, yAxisIndex } = input;
  return [
    {
      type: "line",
      name: rfRoofName(window),
      data: roof,
      symbol: "none",
      xAxisIndex,
      yAxisIndex,
      lineStyle: {
        color: ROOF_COLOR,
        width: 1.2,
        type: "dashed",
        opacity: 0.8,
      },
      z: 3,
      clip: true,
    },
    {
      type: "line",
      name: rfFloorName(window),
      data: floor,
      symbol: "none",
      xAxisIndex,
      yAxisIndex,
      lineStyle: {
        color: FLOOR_COLOR,
        width: 1.2,
        type: "dashed",
        opacity: 0.8,
      },
      z: 3,
      clip: true,
    },
  ];
}
