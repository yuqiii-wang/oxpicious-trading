/**
 * dataZoom helpers shared by stacked panels (time-slider-dev skill).
 */
import type { EChartsOption } from "echarts";

/**
 * Strip the slider dataZoom entry from a built option — a stacked panel's
 * time slider lives ONLY on the top chart; the sibling charts keep the
 * inside-zoom (their zoom windows follow the top chart through the page's
 * shared dataZoom broadcast — NOT echarts.connect: a slider dispatches its
 * action with the slider's component id, and a slider-less chart has no
 * component with that id to apply it to). Returns a SHALLOW COPY carrying
 * the filtered zoom list (builders already produce fresh complete options).
 */
export function stripZoomSlider(option: EChartsOption): EChartsOption {
  if (!Array.isArray(option.dataZoom)) return option;
  return {
    ...option,
    dataZoom: option.dataZoom.filter((d) => d.type !== "slider"),
  };
}
