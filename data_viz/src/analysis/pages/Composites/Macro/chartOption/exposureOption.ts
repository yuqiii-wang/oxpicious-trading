/**
 * Cross-index exposure option (外盘暴露面) — WHO carries the US night: every
 * index of the table at its latest 5y-window pass-through, the corr of the
 * overnight S&P 500 move with its OPEN gap (x) against the corr with its
 * close-to-close return (y). The broad-market indices sit apart from the
 * rest; the picked index is ringed and labelled. Both axes keep zero
 * inside (an inverse index mirrors its underlying to the left, a bond
 * index sits on it). Every value is the stored one — nothing is derived
 * here.
 */
import type { EChartsOption, ScatterSeriesOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import type { MacroCrossSectionRow } from "@shared/types";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import {
  DOWN_COLOR,
  NEUTRAL_FILL,
  PALETTE_HI,
  axisColors,
  commonGrid,
} from "@/theme/chart-palette";
import { fmtCorr, fmtSigned } from "../constants";

export const EXPOSURE_BROAD_SERIES = "Broad-market indices";
export const EXPOSURE_OTHER_SERIES = "Other indices";
export const EXPOSURE_PICKED_SERIES = "Picked index";

/** The axis label of one correlation value (two decimals, no float tail). */
const corrAxisLabel = (color: string) => ({
  color,
  fontSize: 9,
  formatter: (v: number) => v.toFixed(2),
});

/** The axis span of one correlation column: the data's range at a 0.1
 *  step, widened by a margin, and zero kept inside. */
function corrSpan(values: (number | null)[]): [number, number] {
  let lo = 0;
  let hi = 0;
  for (const v of values) {
    if (v == null) continue;
    lo = Math.min(lo, v);
    hi = Math.max(hi, v);
  }
  return [Math.floor(lo * 10) / 10 - 0.05, Math.ceil(hi * 10) / 10 + 0.05];
}

interface ExposureItem {
  value: [number, number];
  row: MacroCrossSectionRow;
}

export function buildExposureOption(
  rows: MacroCrossSectionRow[],
  pickedCode: string | null,
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  const usable = rows.filter((r) =>
    Number.isFinite(r.corr_gap_1260) && Number.isFinite(r.corr_close_1260));
  const [xLo, xHi] = corrSpan(usable.map((r) => r.corr_gap_1260));
  const [yLo, yHi] = corrSpan(usable.map((r) => r.corr_close_1260));
  const item = (r: MacroCrossSectionRow): ExposureItem => ({
    value: [r.corr_gap_1260, r.corr_close_1260],
    row: r,
  });
  const picked = usable.find((r) => r.code === pickedCode) ?? null;
  const pickedLabel = (r: MacroCrossSectionRow): string => {
    const raw = r.name ?? r.code;
    return raw.length > 12 ? `${raw.slice(0, 12)}…` : raw;
  };
  const zeroLines = {
    silent: true,
    symbol: "none",
    lineStyle: { color: c.axisLineColor, type: "solid" as const, width: 1 },
    label: { show: false },
    data: [{ xAxis: 0 }, { yAxis: 0 }],
  };
  const dots = (
    name: string,
    data: ExposureItem[],
    color: string,
    size: number,
    opacity: number,
    extra: Partial<ScatterSeriesOption> = {},
  ): ScatterSeriesOption => ({
    type: "scatter",
    name,
    data,
    symbolSize: size,
    itemStyle: { color, opacity },
    emphasis: { focus: "series" },
    ...extra,
  });

  return baseChartOption(mode, {
    grid: commonGrid({ bottom: 56, right: 96 }),
    tooltip: commonTooltip(mode, {
      trigger: "item",
      axisPointer: undefined,
      formatter: (params: unknown) => {
        const p = params as { data?: ExposureItem; seriesName?: string };
        const r = p.data?.row;
        if (r == null) return "";
        return [
          `<b>${r.name ?? r.code} (${r.code})</b>${p.seriesName === EXPOSURE_PICKED_SERIES ? " · picked" : ""}`,
          r.sector_label ?? "",
          `corr with the open gap: ${fmtCorr(r.corr_gap_1260)} (slope ${fmtSigned(r.beta_gap_1260, 3)})`,
          `corr with the close: ${fmtCorr(r.corr_close_1260)} · open→close ${fmtCorr(r.corr_intraday_1260)}`,
          `5y window through ${r.date}`,
        ].filter((line) => line !== "").join("<br/>");
      },
    }),
    legend: { data: [EXPOSURE_PICKED_SERIES, EXPOSURE_BROAD_SERIES, EXPOSURE_OTHER_SERIES], right: 64 },
    xAxis: {
      type: "value",
      name: "corr with the open gap",
      // centred under the axis — at the axis end the long name runs off
      // the grid's right edge
      nameLocation: "middle",
      nameGap: 30,
      nameTextStyle: { color: c.textColor, fontSize: 9 },
      min: xLo,
      max: xHi,
      axisLabel: corrAxisLabel(c.textColor),
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    yAxis: {
      type: "value",
      name: "corr with the close",
      nameTextStyle: { color: c.textColor, fontSize: 9 },
      min: yLo,
      max: yHi,
      axisLabel: corrAxisLabel(c.textColor),
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    series: [
      {
        ...dots(EXPOSURE_OTHER_SERIES, usable
          .filter((r) => !r.is_broad_market && r !== picked)
          .map(item), NEUTRAL_FILL, 5, 0.6),
        markLine: zeroLines,
      },
      dots(EXPOSURE_BROAD_SERIES, usable
        .filter((r) => r.is_broad_market && r !== picked)
        .map(item), PALETTE_HI, 8, 0.9),
      dots(EXPOSURE_PICKED_SERIES, picked ? [item(picked)] : [], DOWN_COLOR, 12, 1, {
        itemStyle: {
          color: "transparent",
          borderColor: DOWN_COLOR,
          borderWidth: 2.5,
        },
        label: {
          show: true,
          position: "right",
          distance: 6,
          color: c.textColor,
          fontSize: 10,
          fontWeight: 700,
          formatter: (params: { data?: unknown }) => {
            const it = params.data as ExposureItem | undefined;
            return it?.row == null ? "" : pickedLabel(it.row);
          },
          // an outline in the card's colour lifts the name off the dot cloud
          textBorderColor: c.tooltipBg,
          textBorderWidth: 3,
        },
      }),
    ],
  });
}
