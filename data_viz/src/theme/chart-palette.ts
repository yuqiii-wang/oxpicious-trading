/**
 * Quantitative chart palette — ported from _plot_commons.py so ECharts colors
 * match the matplotlib PNG outputs exactly.
 *
 * The actual color VALUES live in `colors.css` (single source of truth). This
 * module resolves them at runtime via `getComputedStyle` so that canvas-
 * rendered ECharts (which cannot consume CSS variables directly) stay in sync
 * with the CSS. Every `cssVar()` call carries a fallback equal to the CSS
 * value, so the palette remains correct even if the stylesheet has not loaded
 * yet at module-eval time.
 */
import type { CSSProperties } from "react";
import type { ThemeMode } from "@/store/filters";
import { fmtDate } from "@/shared/datetime/display";

/**
 * Resolve a CSS custom property to its current value.
 * Returns the fallback when the variable is unset or the DOM is unavailable
 * (e.g. during SSR / unit tests).
 */
function cssVar(name: string, fallback: string): string {
  if (typeof window === "undefined") return fallback;
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  // getComputedStyle returns "" for unknown vars and the raw token (incl. the
  // leading "--") only if mis-declared; accept anything that looks like a color.
  return v || fallback;
}

// ----------------------------------------------------------------------------
// Chart series colors
// ----------------------------------------------------------------------------
export const UP_COLOR = cssVar("--chart-up", "#27ae60"); // price-up green (also RZ margin fill)
export const DOWN_COLOR = cssVar("--chart-down", "#c0392b"); // price-down red (also RQ margin fill)
export const PALETTE_HI = cssVar("--chart-hi", "#2980b9"); // rebased-close line blue
export const NEUTRAL_FILL = cssVar("--chart-neutral-fill", "#95a5a6"); // neutral gray for price-area fill
export const MA5_COLOR = cssVar("--chart-ma5", "#e91e63"); // MA5 magenta
export const MA20_COLOR = cssVar("--chart-ma20", "#f39c12"); // MA20 orange
export const MA60_COLOR = cssVar("--chart-ma60", "#8e44ad"); // MA60 purple
export const MA120_COLOR = cssVar("--chart-ma120", "#7f8c8d"); // MA120 gray
export const MA252_COLOR = cssVar("--chart-ma252", "#16a085"); // MA252 teal

// Quant / IV-smile colors
export const IV_BLUE = cssVar("--chart-iv-blue", "#1F77B4"); // standard tableau blue
export const ATM_GRAY = cssVar("--chart-atm-gray", "#7F7F7F"); // neutral gray for ATM vertical line
export const MARKER_EDGE_GRAY = cssVar("--chart-marker-edge-gray", "#444444");

// Skewness vertical-line palette (IV-smile skew + Greek-panel greek-skew).
// Below-neutral (<1) → blue, above-neutral (>1) → red, ≈neutral → grey.
export const SKEW_BELOW_COLOR = cssVar("--chart-skew-below", "rgba(50, 140, 220, 0.4)");
export const SKEW_ABOVE_COLOR = cssVar("--chart-skew-above", "rgba(220, 50, 50, 0.4)");
export const SKEW_NEUTRAL_COLOR = cssVar("--chart-skew-neutral", "rgba(128, 128, 128, 0.3)");
export const SKEW_LINE_WIDTH = Number(cssVar("--chart-skew-line-width", "1.5"));
export const SKEW_LINE_OPACITY = Number(cssVar("--chart-skew-line-opacity", "0.7"));

/**
 * Resolve the skewness vertical-line color from the skew value relative to its
 * neutral (== 1.0) anchor. Returns the shared palette colors so callers never
 * hard-code the RGBA (or disagree on the blue/red/grey thresholds).
 */
export function skewLineColor(skew: number): string {
  const EPS = 1e-4;
  if (skew < 1 - EPS) return SKEW_BELOW_COLOR;
  if (skew > 1 + EPS) return SKEW_ABOVE_COLOR;
  return SKEW_NEUTRAL_COLOR;
}

// Valuation — PE ratio (distinct from Close/IV_BLUE)
export const PE_COLOR = cssVar("--chart-pe", "#e377c2"); // tableau pink — stands apart from blue/orange/purple MA lines

// Valuation — dividend price ESTIMATION curve (analysis.dividend_est
// div_est_price). Replaces the PE curve on the Dividends page's ETF panel;
// tableau purple, distinct from the pink PE and the gold dividend markers.
export const DIV_EST_COLOR = cssVar("--chart-div-est", "#9467bd");

// Spot / max pain / OI-weighted
export const SPOT_COLOR = cssVar("--chart-spot", "#d95f0e");

// Bollinger band envelope (±k×σ around an MA). Used on the MA-Spread page
// to draw the upper/lower band lines and the faint fill between them.
export const BOLL_BAND_COLOR = cssVar("--chart-boll-band", "#3498db"); // soft blue
export const BOLL_BAND_FILL = cssVar("--chart-boll-fill", "#3498db");  // same hue, opacity applied at use site

// Corporate-action event markers (dividends / splits)
export const DIVIDEND_COLOR = cssVar("--chart-dividend", "#f1c40f"); // gold — dividend marker
export const SPLIT_COLOR = cssVar("--chart-split", "#16a085"); // teal — split/conversion marker

// The ✕ overlay of the no-buy/no-sell cross-triangle markers (the
// negative-confidence REJECT rows) — white reads over both saturated
// up/down fills in either theme
export const REJECT_CROSS_COLOR = cssVar("--chart-reject-cross", "#ffffff");

// Forecast trigger-day markers (analysis_forecasts.forecast_results.
// trigger_dates — the merged signals' MID days a clicked forecast row
// was computed over). Light purple family: a pinpoint circle at each
// MID day plus a light full-height shade over its forward forecast
// window (+1/+5/+20/+60), and a RELATIVELY DARK purple shade over each
// signal's qualifying STREAK period (streak_starts / streak_ends — the
// run of consecutive days the mid was anchored at). Violet hue stays
// distinct from the hype-episode purple
// (shared/charts/hypeBands: HYPE_SHADE_COLOR / HYPE_ACCENT_COLOR).
export const TRIGGER_DATE_COLOR = cssVar("--chart-trigger-date", "#BA68C8"); // pinpoint circle at each signal (mid) day
export const TRIGGER_DATE_FILL = cssVar("--chart-trigger-date-fill", "rgba(186, 104, 200, 0.14)"); // signal + forward-window shade
export const TRIGGER_STREAK_FILL = cssVar("--chart-trigger-streak-fill", "rgba(140, 36, 170, 0.34)"); // signal streak-period shade (darker)
export const TRIGGER_STREAK_COLOR = cssVar("--chart-trigger-streak", "#8C24AA"); // streak-period accent (solid form of TRIGGER_STREAK_FILL — tooltip text)

// ----------------------------------------------------------------------------
// Group major-color palette (ColorBrewer Set1) — one major color per GROUP
// (e.g. per industry_id). Curves in the same group render as VARIANT shades
// of their major color. See theme/group-colors.ts for the variant generator.
// ----------------------------------------------------------------------------
export const GROUP_MAJOR_COLORS = [
  cssVar("--chart-group-1", "#e41a1c"), // red
  cssVar("--chart-group-2", "#377eb8"), // blue
  cssVar("--chart-group-3", "#4daf4a"), // green
  cssVar("--chart-group-4", "#984ea3"), // purple
  cssVar("--chart-group-5", "#ff7f00"), // orange
  cssVar("--chart-group-6", "#a65628"), // brown
  cssVar("--chart-group-7", "#f781bf"), // pink
  cssVar("--chart-group-8", "#999999"), // grey
];

// ----------------------------------------------------------------------------
// Muted multi-series palette (Tableau-10 desaturated — for multi-expiry/date)
// ----------------------------------------------------------------------------
export const MUTED_PALETTE = [
  cssVar("--chart-muted-1", "#4C78A8"), // muted blue
  cssVar("--chart-muted-2", "#F58518"), // muted orange
  cssVar("--chart-muted-3", "#54A24B"), // muted green
  cssVar("--chart-muted-4", "#E45756"), // muted red
  cssVar("--chart-muted-5", "#72B7B2"), // muted teal
  cssVar("--chart-muted-6", "#B279A2"), // muted purple
  cssVar("--chart-muted-7", "#FF9DA6"), // muted pink
  cssVar("--chart-muted-8", "#9D755D"), // muted brown
];

// ----------------------------------------------------------------------------
// Expiry gradient palette (blue + grey) — both for options and futures.
// Dark = nearest expiry, light = farthest expiry.
// Endpoints are defined in colors.css (--expiry-blue-near/far,
// --expiry-grey-near/far) so a single token change rethemes every chart.
// ----------------------------------------------------------------------------
const EXPIRY_BLUE_NEAR = cssVar("--expiry-blue-near", "#08306b");
const EXPIRY_BLUE_FAR = cssVar("--expiry-blue-far", "#c6dbef");
const EXPIRY_GREY_NEAR = cssVar("--expiry-grey-near", "#333333");
const EXPIRY_GREY_FAR = cssVar("--expiry-grey-far", "#aaaaaa");

/** Parse "#rrggbb" → [r, g, b] */
function hexToRgb(hex: string): [number, number, number] {
  const h = hex.replace("#", "");
  return [
    parseInt(h.substring(0, 2), 16),
    parseInt(h.substring(2, 4), 16),
    parseInt(h.substring(4, 6), 16),
  ];
}

/** Linear interpolate between two hex colors */
function lerpColor(near: string, far: string, t: number): string {
  const [r1, g1, b1] = hexToRgb(near);
  const [r2, g2, b2] = hexToRgb(far);
  const r = Math.round(r1 + t * (r2 - r1));
  const g = Math.round(g1 + t * (g2 - g1));
  const b = Math.round(b1 + t * (b2 - b1));
  return `#${r.toString(16).padStart(2, "0")}${g.toString(16).padStart(2, "0")}${b.toString(16).padStart(2, "0")}`;
}

/**
 * Blue gradient palette for expiry-based color coding.
 * Dark blue = nearest expiry, light blue = farthest expiry.
 *
 * @param i  Zero-based index (0 = nearest contract)
 * @param n  Total number of expiries
 * @returns  Hex color string
 */
export function expiryBlueColor(i: number, n: number): string {
  if (n <= 1) return EXPIRY_BLUE_NEAR;
  const t = i / (n - 1); // 0 (darkest) → 1 (lightest)
  return lerpColor(EXPIRY_BLUE_NEAR, EXPIRY_BLUE_FAR, t);
}

/**
 * Grey gradient palette for matured-expiry color coding.
 * Dark grey = recently matured, light grey = oldest matured.
 *
 * @param i  Zero-based index (0 = most recently matured)
 * @param n  Total number of matured expiries
 * @returns  Hex color string
 */
export function expiryGreyColor(i: number, n: number): string {
  if (n <= 1) return EXPIRY_GREY_NEAR;
  const t = i / (n - 1);
  return lerpColor(EXPIRY_GREY_NEAR, EXPIRY_GREY_FAR, t);
}

// ----------------------------------------------------------------------------
// Rolling-window gradient (blue) — one hue at graded darkness for the ordered
// trailing windows (20/60/252d) of a SINGLE metric (e.g. the pair hedge-ratio
// panels). Dark = shortest window (nearest horizon), light = longest — the
// same dark-near/light-far convention as the expiry gradients above. Unlike
// MUTED_PALETTE (a distinct hue per series), one metric's windows share a hue
// so the family reads as one series at three horizons. Endpoints live in
// colors.css (--window-blue-near/far) so a single token change rethemes
// every consumer.
// ----------------------------------------------------------------------------
const WINDOW_BLUE_NEAR = cssVar("--window-blue-near", "#08306b");
const WINDOW_BLUE_FAR = cssVar("--window-blue-far", "#c6dbef");

/**
 * Blue ramp for window-indexed series of one metric.
 * Dark blue = shortest window, light blue = longest.
 *
 * @param i  Zero-based window index (0 = shortest window)
 * @param n  Total number of windows
 * @returns  Hex color string
 */
export function windowBlueColor(i: number, n: number): string {
  if (n <= 1) return WINDOW_BLUE_NEAR;
  return lerpColor(WINDOW_BLUE_NEAR, WINDOW_BLUE_FAR, i / (n - 1));
}

// ----------------------------------------------------------------------------
// UI text tokens
// ----------------------------------------------------------------------------
/** Card subtitle / muted label gray (used in DOM styles). */
export const SUBTITLE_COLOR = cssVar("--chart-subtitle", "#7A8190");
/** Fallback inline gray (autocomplete hints, secondary axis names). */
export const MUTED_INLINE_COLOR = cssVar("--chart-muted-inline", "#888888");

// ----------------------------------------------------------------------------
// Tooltip card tokens — shared look for every hover tooltip card (DOM React
// tooltips and ECharts-native tooltips), sourced from colors.css.
// ----------------------------------------------------------------------------
export const TOOLTIP_CARD_BG = cssVar("--tooltip-card-bg", "rgba(255,255,255,0.96)");
export const TOOLTIP_CARD_BORDER = cssVar("--tooltip-card-border", "#dddddd");
export const TOOLTIP_CARD_SHADOW = cssVar("--tooltip-card-shadow", "0 2px 8px rgba(0,0,0,0.08)");
export const TOOLTIP_CARD_TEXT = cssVar("--tooltip-card-text", "#333333");
export const TOOLTIP_CARD_TEXT_HEADER = cssVar("--tooltip-card-text-header", "#555555");
export const TOOLTIP_CARD_TEXT_MUTED = cssVar("--tooltip-card-text-muted", "#666666");
export const TOOLTIP_CARD_TEXT_FAINT = cssVar("--tooltip-card-text-faint", "#888888");
/** Positive / negative gap (or delta) text colors. */
export const TOOLTIP_GAP_POS = cssVar("--tooltip-gap-pos", "#2e7d32");
export const TOOLTIP_GAP_NEG = cssVar("--tooltip-gap-neg", "#c62828");
/** Dashed axis crosshair line color. */
export const AXIS_POINTER_LINE = cssVar("--axis-pointer-line", "#999999");

/** Shared card container style for DOM-rendered React tooltips. */
export const TOOLTIP_CARD_STYLE: CSSProperties = {
  padding: "6px 10px",
  background: TOOLTIP_CARD_BG,
  border: `1px solid ${TOOLTIP_CARD_BORDER}`,
  borderRadius: 4,
  boxShadow: TOOLTIP_CARD_SHADOW,
  fontSize: 12,
  color: TOOLTIP_CARD_TEXT,
};

/** Shared date-header style inside a tooltip card. */
export const TOOLTIP_CARD_HEADER_STYLE: CSSProperties = {
  fontWeight: 600,
  marginBottom: 4,
  fontSize: 12,
  color: TOOLTIP_CARD_TEXT_HEADER,
  borderBottom: `1px solid ${TOOLTIP_CARD_BORDER}`,
  paddingBottom: 4,
};

// ----------------------------------------------------------------------------
// Axis / grid / tooltip theming (light + dark)
// ----------------------------------------------------------------------------
export interface AxisColors {
  axisLineColor: string;
  splitLineColor: string;
  textColor: string;
  tooltipBg: string;
}

// ----------------------------------------------------------------------------
// Legend theming — the unified legend color set every ECharts legend uses.
// Resolved from colors.css `--chart-legend-*` tokens. Dark-mode legend text is
// deliberately BRIGHTER than the axis text (--chart-text-dark): a legend sits
// on the card background, not the plot area, and the muted axis gray all but
// vanished there (the Volatility page's legends were the reported case).
// ----------------------------------------------------------------------------
export interface LegendColors {
  textColor: string;
  inactiveColor: string;
  pageIconColor: string;
  pageTextStyleColor: string;
}

/** Resolve the unified legend colors for the given theme mode. */
export function legendColors(mode: ThemeMode): LegendColors {
  if (mode === "dark") {
    return {
      textColor: cssVar("--chart-legend-text-dark", "#C6D0E2"),
      inactiveColor: cssVar("--chart-legend-inactive-dark", "#5A6478"),
      pageIconColor: cssVar("--chart-legend-page-icon-dark", "#7A86A0"),
      pageTextStyleColor: cssVar("--chart-legend-page-text-dark", "#7A86A0"),
    };
  }
  return {
    textColor: cssVar("--chart-legend-text-light", "#4E5768"),
    inactiveColor: cssVar("--chart-legend-inactive-light", "#B9BFCC"),
    pageIconColor: cssVar("--chart-legend-page-icon-light", "#9AA4B8"),
    pageTextStyleColor: cssVar("--chart-legend-page-text-light", "#9AA4B8"),
  };
}

/**
 * Shared legend config — positions legend at top-right with enough clearance
 * so it never overlaps y-axis names/labels. Callers should pair this with
 * `commonGrid()` to ensure the plot area starts below the legend.
 *
 * The legend is positioned 4px from the top edge of the chart container,
 * and the grid should have top >= 30 to leave room for the legend height
 * (~20px) plus the y-axis name (~12px).
 *
 * Colors come from `legendColors(mode)` — the unified legend scheme (text,
 * toggled-off inactive, scroll pager). Builders tuning a legend should keep
 * layout keys only (top/right/type/itemWidth/…, fontSize via
 * `textStyle: { fontSize }`) and inherit the colors — `baseChartOption`
 * merges partial `legend` overrides over this fragment, so re-declaring
 * `textStyle.color` in a builder breaks the unification.
 */
export function commonLegend(
  mode: ThemeMode,
  extra: Partial<import("echarts").LegendComponentOption> = {},
): import("echarts").LegendComponentOption {
  const l = legendColors(mode);
  return {
    type: "scroll",
    top: 4,
    right: 8,
    textStyle: { color: l.textColor, fontSize: 9 },
    inactiveColor: l.inactiveColor,
    pageIconColor: l.pageIconColor,
    pageIconInactiveColor: l.inactiveColor,
    pageTextStyle: { color: l.pageTextStyleColor },
    itemWidth: 10,
    itemHeight: 6,
    itemGap: 15,
    ...extra,
  };
}

/**
 * Shared grid config — positions the plot area with enough margin to
 * accommodate a legend at the top-right and axes on both sides.
 *
 * Default: left=56, right=56, top=32, bottom=32
 * The top=32 ensures the legend (~20px at top) + y-axis name (~12px)
 * sit comfortably above the plot area without overlapping.
 */
export function commonGrid(
  overrides: Partial<import("echarts").GridComponentOption> = {},
): import("echarts").GridComponentOption {
  return {
    left: 56,
    right: 56,
    top: 32,
    bottom: 32,
    ...overrides,
  };
}

/**
 * Shared dataZoom config — the in-chart time slider used by every chart that
 * needs date-range viewport control. Replaces the old MUI DateRangeSlider
 * (external slider that sliced data before passing to the chart).
 *
 * Returns a pair: an "inside" zoom (mouse-wheel / drag-to-pan) + a "slider"
 * (visible draggable bar at the bottom). Both default to showing the full
 * range; callers can override `start`/`end` (percentages 0–100).
 *
 * @param overrides merged into every dataZoom entry (e.g. xAxisIndex)
 * @param start     initial start % (default 0 = full history)
 * @param end       initial end %   (default 100 = full history)
 */
export function commonDataZoom(
  overrides: Partial<import("echarts").DataZoomComponentOption> = {},
  start = 0,
  end = 100,
): import("echarts").DataZoomComponentOption[] {
  return [
    {
      type: "inside",
      xAxisIndex: 0,
      start,
      end,
      filterMode: "none",
      zoomOnMouseWheel: true,
      moveOnMouseWheel: false,
      moveOnMouseMove: true,
      ...overrides,
    },
    {
      type: "slider",
      xAxisIndex: 0,
      start,
      end,
      filterMode: "none",
      bottom: 6,
      height: 18,
      borderColor: "transparent",
      fillerColor: "rgba(120,144,156,0.18)",
      selectedDataBackground: {
        lineStyle: { color: "#888" },
        areaStyle: { color: "rgba(120,144,156,0.12)" },
      },
      dataBackground: {
        lineStyle: { color: "rgba(120,144,156,0.3)" },
        areaStyle: { color: "rgba(120,144,156,0.08)" },
      },
      labelFormatter: (val: string | number) => {
        // Show the UI-wide yyyy-Mmm-dd date display for category-axis date
        // strings (and ms values on time axes); non-date values pass through.
        return fmtDate(val);
      },
      ...overrides,
    },
  ];
}

/**
 * Shared axis-tooltip config — the dominant tooltip shape across the option
 * builders: axis trigger with a snapping cross pointer, the themed tooltip
 * card colors, and an 11px body text. Builders whose chart type needs a
 * different shape (item-trigger scatter, shadow bars, custom formatters)
 * override individual keys via `extra` instead of re-declaring the block.
 */
export function commonTooltip(
  mode: ThemeMode,
  extra: Partial<import("echarts").TooltipComponentOption> = {},
): import("echarts").TooltipComponentOption {
  const c = axisColors(mode);
  return {
    trigger: "axis",
    axisPointer: {
      type: "cross",
      snap: true,
      lineStyle: { color: AXIS_POINTER_LINE, type: "dashed", opacity: 0.5 },
      crossStyle: { color: AXIS_POINTER_LINE, opacity: 0.5 },
    },
    backgroundColor: c.tooltipBg,
    borderColor: c.splitLineColor,
    textStyle: { color: c.textColor, fontSize: 11 },
    ...extra,
  };
}

/**
 * Resolve the axis/grid/tooltip color set for the given theme mode. Replaces
 * the `axisColors()` / `getAxisColors()` helpers that were duplicated across
 * ~8 chart components.
 */
export function axisColors(mode: ThemeMode): AxisColors {
  if (mode === "dark") {
    return {
      axisLineColor: cssVar("--chart-axis-line-dark", "#3A445C"),
      splitLineColor: cssVar("--chart-split-line-dark", "#1F2740"),
      textColor: cssVar("--chart-text-dark", "#9AA4B8"),
      tooltipBg: cssVar("--chart-tooltip-bg-dark", "#1A2238"),
    };
  }
  return {
    axisLineColor: cssVar("--chart-axis-line-light", "#9AA4B8"),
    splitLineColor: cssVar("--chart-split-line-light", "#E1E5EC"),
    textColor: cssVar("--chart-text-light", "#5A6273"),
    tooltipBg: cssVar("--chart-tooltip-bg-light", "#FFFFFF"),
  };
}

// ----------------------------------------------------------------------------
// Repo / debt baseline colors
// ----------------------------------------------------------------------------
export const OMO_RATE_COLOR = IV_BLUE;
export const REPO_START_COLOR = UP_COLOR;
export const REPO_END_COLOR = DOWN_COLOR;
export const CUMULATIVE_COLOR = MUTED_PALETTE[5];

// SHIBOR tenors (column, label, color)
export const SHIBOR_SERIES = [
  { col: "shibor_o_n", label: "O/N", color: MUTED_PALETTE[0] },
  { col: "shibor_1w", label: "1W", color: MUTED_PALETTE[1] },
  { col: "shibor_1m", label: "1M", color: MUTED_PALETTE[2] },
  { col: "shibor_3m", label: "3M", color: MUTED_PALETTE[3] },
  { col: "shibor_6m", label: "6M", color: MUTED_PALETTE[4] },
  { col: "shibor_1y", label: "1Y", color: MUTED_PALETTE[5] },
] as const;

// ChinaBond tenors
export const CHINABOND_SERIES = [
  { col: "cb_1y", label: "1Y", color: MUTED_PALETTE[0] },
  { col: "cb_5y", label: "5Y", color: MUTED_PALETTE[2] },
  { col: "cb_10y", label: "10Y", color: MUTED_PALETTE[4] },
  { col: "cb_30y", label: "30Y", color: MUTED_PALETTE[6] },
] as const;

// ChinaBond treasury TERM spreads (期限利差): each displayed tenor above 1Y
// minus the 1Y yield — colored like its own tenor's yield line so the two
// stacked plots of the merged yield-curve card pair visually.
export const TREASURY_TERM_SPREAD_SERIES = [
  { col: "term_spread_5y", label: "5Y−1Y", color: MUTED_PALETTE[2] },
  { col: "term_spread_10y", label: "10Y−1Y", color: MUTED_PALETTE[4] },
  { col: "term_spread_30y", label: "30Y−1Y", color: MUTED_PALETTE[6] },
] as const;

// PBoC LPR tenors (monthly announcement; 1Y + 5Y+)
export const LPR_SERIES = [
  { col: "lpr_1y", label: "1Y LPR", color: MUTED_PALETTE[0] },
  { col: "lpr_5y", label: "5Y+ LPR", color: MUTED_PALETTE[1] },
] as const;

// ChinaMoney repo fixing rates (回购定盘利率) — FR = 银行间 whole-market
// fixings, FDR = 银银间 depositary-institution fixings (the DR side);
// tenor order O/N · 1W · 2W per family, FR slots before the matching FDR.
export const REPO_FIXING_SERIES = [
  { col: "fr_001", label: "FR001", color: MUTED_PALETTE[0] },
  { col: "fr_007", label: "FR007", color: MUTED_PALETTE[2] },
  { col: "fr_014", label: "FR014", color: MUTED_PALETTE[4] },
  { col: "fdr_001", label: "FDR001", color: MUTED_PALETTE[1] },
  { col: "fdr_007", label: "FDR007", color: MUTED_PALETTE[3] },
  { col: "fdr_014", label: "FDR014", color: MUTED_PALETTE[5] },
] as const;

// ----------------------------------------------------------------------------
// Debt analytics (the Analysis app's "Debt" tab — the analysis.debt_* tables)
// ----------------------------------------------------------------------------
// The treasury curve's PCA factors — level / slope / curvature, one color
// each across the scores lines, the variance-share areas and the loadings
// bars so the three views of a factor pair visually.
export const CURVE_PCA_FACTOR_COLORS = {
  level: MUTED_PALETTE[0],
  slope: MUTED_PALETTE[1],
  curvature: MUTED_PALETTE[2],
} as const;

// The CGB tenors the carry panel plots, short → long — an ordinal hue ramp
// (the long end takes the saturated magenta so 30Y stands out from the pack).
export const CARRY_TENOR_SERIES = [
  { tenor: "1y", label: "1Y", color: MUTED_PALETTE[0] },
  { tenor: "2y", label: "2Y", color: MUTED_PALETTE[1] },
  { tenor: "3y", label: "3Y", color: MUTED_PALETTE[2] },
  { tenor: "5y", label: "5Y", color: MUTED_PALETTE[3] },
  { tenor: "7y", label: "7Y", color: MUTED_PALETTE[4] },
  { tenor: "10y", label: "10Y", color: MUTED_PALETTE[5] },
  { tenor: "15y", label: "15Y", color: MUTED_PALETTE[6] },
  { tenor: "20y", label: "20Y", color: MUTED_PALETTE[7] },
  { tenor: "30y", label: "30Y", color: MA5_COLOR },
] as const;

// The CN-US treasury spread (中美利差) panel — the four matched tenors'
// CGB−UST spread lines (10Y, the headline, thicker); the two 10Y yield
// legs ride the right axis.
export const CNUS_SPREAD_SERIES = [
  { col: "spread_2y", label: "2Y", color: MUTED_PALETTE[1] },
  { col: "spread_5y", label: "5Y", color: MUTED_PALETTE[2] },
  { col: "spread_10y", label: "10Y", color: MUTED_PALETTE[5] },
  { col: "spread_30y", label: "30Y", color: MUTED_PALETTE[6] },
] as const;
export const CNUS_CGB_COLOR = MUTED_PALETTE[0];
export const CNUS_UST_COLOR = MUTED_PALETTE[3];

// The stock-bond see-saw (股债跷跷板) panel — the four CGB tenors the index
// return is read against, one hue each across the rolling corr / beta lines
// and the price-vs-yield overlay (the headline 10Y keeps the CN-US spread's
// 10Y hue so the two panels' benchmark tenor pairs).
export const SEESAW_TENOR_SERIES = [
  { tenor: "1y", label: "1Y", color: MUTED_PALETTE[0] },
  { tenor: "5y", label: "5Y", color: MUTED_PALETTE[3] },
  { tenor: "10y", label: "10Y", color: MUTED_PALETTE[5] },
  { tenor: "30y", label: "30Y", color: MUTED_PALETTE[6] },
] as const;

// ----------------------------------------------------------------------------
// US Macro (US Treasury curve + US equity indices — the /dataviz/usmacro page)
// ----------------------------------------------------------------------------
// US Treasury key tenors — colored like the ChinaBond curve's matching
// tenor so the two curves read as siblings across the Debt/US pages.
export const US_TREASURY_SERIES = [
  { col: "us_2y", label: "2Y", color: MUTED_PALETTE[0] },
  { col: "us_5y", label: "5Y", color: MUTED_PALETTE[2] },
  { col: "us_10y", label: "10Y", color: MUTED_PALETTE[4] },
  { col: "us_30y", label: "30Y", color: MUTED_PALETTE[6] },
] as const;

// US term spreads — long − short (10Y−2Y, 10Y−3M); the spread line pairs
// with its shorter leg's tenor color.
export const US_TERM_SPREAD_SERIES = [
  { col: "term_spread_2s10s", label: "2s10s", color: MUTED_PALETTE[0] },
  { col: "term_spread_3m10s", label: "3m10s", color: MUTED_PALETTE[3] },
] as const;

// US equity indices (stats.us_index closed code set).
export const US_INDEX_SERIES = [
  { col: "SPX", label: "S&P 500", color: MUTED_PALETTE[0] },
  { col: "IXIC", label: "NASDAQ Comp", color: MUTED_PALETTE[4] },
  { col: "DJI", label: "Dow Jones", color: MUTED_PALETTE[2] },
] as const;

// ----------------------------------------------------------------------------
// ChinaBond credit-curve families (Debt page credit panels) — one hue per
// family; the family's 3 rating series ramp dark→light within the hue
// (AAA darkest — lerp toward white like the expiry gradient, reads on both
// themes; the lightest leg renders dashed on the chart to keep contrast on
// light mode).
// ---------------------------------------------------------------------------
export const CREDIT_FAMILY_HUE: Record<string, string> = {
  mtn: MUTED_PALETTE[0],  // 中短期票据 — muted blue
  lgbv: MUTED_PALETTE[2], // 城投债 — muted green
  t2: MUTED_PALETTE[6],   // 二级资本债 — muted purple
  ncd: MUTED_PALETTE[5],  // 同业存单 — muted teal
};

/** Rating-series color: ratingIdx 0/1/2 (AAA → AA) within the family hue. */
export function creditRatingColor(family: string, ratingIdx: number): string {
  const hue = CREDIT_FAMILY_HUE[family] ?? MUTED_PALETTE[7];
  const t = ratingIdx <= 0 ? 0 : ratingIdx === 1 ? 0.4 : 0.72;
  return lerpColor(hue, "#ffffff", t);
}

// Macro (gold/silver) — SGE onshore series (left axis) vs COMEX offshore
// series (right axis); the two quote units never share a scale.
export const MACRO_SGE_COLOR = MUTED_PALETTE[0];
export const MACRO_COMEX_COLOR = MUTED_PALETTE[2];
// Macro energy/crypto panels — single-series charts (one USD axis each).
export const MACRO_ENERGY_COLOR = MUTED_PALETTE[5];
export const MACRO_CRYPTO_COLOR = MUTED_PALETTE[6];

export const MAX_PAIN_COLOR = MA60_COLOR;
export const OI_WEIGHTED_COLOR = MA20_COLOR;

// ----------------------------------------------------------------------------
// Futures chart colors
// ----------------------------------------------------------------------------
/** Darkest blue for front-month active contracts */
export const FUTURES_BLUE_NEAR = cssVar("--futures-blue-near", "#08306b");
/** Lightest blue for farthest-maturity active contracts */
export const FUTURES_BLUE_FAR = cssVar("--futures-blue-far", "#c6dbef");
/** Darkest grey for most recently matured contracts */
export const FUTURES_GREY_DARK = cssVar("--futures-grey-dark", "#333333");
/** Lightest grey for oldest matured contracts */
export const FUTURES_GREY_LIGHT = cssVar("--futures-grey-light", "#aaaaaa");
/** Spot price warm orange */
export const FUTURES_SPOT = cssVar("--futures-spot", "#d95f0e");
/** Expiry dot marker red (history-mode dots on the spot curve) */
export const FUTURES_EXPIRY_DOT = cssVar("--futures-expiry-dot", "#d32f2f");
/** Expiry dot marker red in hover/emphasis state */
export const FUTURES_EXPIRY_DOT_ACTIVE = cssVar("--futures-expiry-dot-active", "#b71c1c");
/** Expiry dot marker border (white ring) */
export const FUTURES_EXPIRY_DOT_BORDER = cssVar("--futures-expiry-dot-border", "#ffffff");
/** Ghost opacity for matured contracts in future mode */
export const FUTURES_GHOST_OPACITY = parseFloat(cssVar("--futures-ghost-opacity", "0.25"));
/** Closer opacity for matured contracts in history mode */
export const FUTURES_HISTORY_OPACITY = parseFloat(cssVar("--futures-history-opacity", "0.90"));

// Underlying display names (for options dashboard)
// SZSE ETF options use native ETF codes (1599xx); CFFEX index options
// use index codes; SSE (510050/510300/510500/588000/588080) and SZSE
// (1599xx) ETF options share the ETF code space — the underlyings list is
// data-driven from the API, this map only provides display labels.
export const UNDERLYING_LABELS: Record<string, string> = {
  "000016": "上证50",
  "000300": "沪深300",
  "000852": "中证1000",
  "000905": "中证500",
  "399006": "创业板",
  "399330": "深证100",
  // SSE ETF options
  "510050": "上证50ETF",
  "510300": "沪深300ETF",
  "510500": "中证500ETF",
  "588000": "科创50ETF",
  "588080": "科创板50ETF",
  // SZSE ETF options
  "159901": "深证100ETF",
  "159915": "创业板ETF",
  "159919": "沪深300ETF",
  "159922": "中证500ETF",
};

// Constants matching plot_szse_options.py
export const CONTRACT_SIZE = 10000;
export const PRICE_SCALE = 1000.0; // 厘 → yuan
export const OPT_SCALE = 10000.0; // 元/张 → 元/份
export const RISK_FREE_RATE = 0.02;
