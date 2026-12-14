/**
 * Axis builders shared by the analysis pages' time charts — promoted
 * 2026-12-13 from the News Text States panel (its second caller: the
 * Trending Topics panel).
 *
 * `valueAxis` carries the cross-pointer label fix: the kit's default
 * pointer label prints that raw float BETWEEN points
 * (0.3529411764705883) and ECharts' own `precision` knob is ignored
 * under the kit's tooltip-level pointer label — an AXIS-level formatter
 * is the override that wins (the Debt roof/floor chart idiom).
 */
import type { EChartsOption } from "echarts";
import { axisColors } from "@/theme/chart-palette";

export type AxisColors = ReturnType<typeof axisColors>;

/** The label overrides a caller hands `categoryAxis` — the axis is
 *  always a category axis (a narrow, non-union type: the kit's own axis
 *  option is a value/category/time union, which a spread cannot narrow). */
export interface CategoryAxisExtra {
  axisLabel?: {
    color?: string;
    fontSize?: number;
    interval?: number | "auto";
    rotate?: number;
    formatter?: (value: string, index: number) => string;
  };
}

/** A category (date-string) axis in the theme's axis colors. `extra`
 *  spreads last (rotate / interval overrides of a dense label row). */
export function categoryAxis(
  dates: string[],
  c: AxisColors,
  extra: CategoryAxisExtra = {},
): EChartsOption["xAxis"] {
  return {
    type: "category",
    data: dates,
    axisLine: { lineStyle: { color: c.axisLineColor } },
    axisTick: { show: false },
    axisLabel: { color: c.textColor, fontSize: 9 },
    ...extra,
  };
}

/** A value axis named for its quantity, split-lined in the theme, with a
 *  fixed-decimals cross-pointer label. */
export function valueAxis(
  c: AxisColors,
  name: string,
  digits = 2,
): Record<string, unknown> {
  return {
    type: "value",
    axisLabel: { color: c.textColor, fontSize: 9 },
    splitLine: { lineStyle: { color: c.splitLineColor } },
    name,
    nameTextStyle: { color: c.textColor, fontSize: 9 },
    axisPointer: {
      label: {
        formatter: (p: { value: unknown }) =>
          (typeof p.value === "number" ? p.value.toFixed(digits) : ""),
      },
    },
  };
}
