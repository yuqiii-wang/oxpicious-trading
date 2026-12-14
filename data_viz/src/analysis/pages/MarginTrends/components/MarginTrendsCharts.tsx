/**
 * MarginTrendsCharts — composition root of the single-industry margin view.
 *
 * Pure wiring: data comes from hooks/useMarginData, derivation from
 * chart/derive, options from chart/trendChartOption + hypedDrainedOption,
 * controls from MarginTrendControls. Renders:
 *   • controls row (Balance | Buy toggle + security multi-select)
 *   • main composite chart (margin lines top; intensity-coded daily return
 *     bars + 20d vol line bottom)
 *   • one HypedVsDrainedChart per selected security (capped at 3)
 */
import { useCallback, useMemo, useRef, useState } from "react";
import { Box, Typography } from "@mui/material";
import type { ECharts } from "echarts";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import type { MarginSecurity } from "@shared/types";
import { INSIGHT_PAGES, useAiAskAddon, type AiAskSpec } from "@/shared/ai-ask";
import { useDocs } from "@/shared/docs";
import { useMarginData } from "../hooks/useMarginData";
import { pivotSeriesData, deriveAnalytics } from "../chart/derive";
import { buildTrendChartOption } from "../chart/trendChartOption";
import type { MarginAttribution, MarginCategory, RfMode } from "../constants";
import { CATEGORY_LABELS, GAP_DEFAULT_WINDOW, SERIES_OPTIONS } from "../constants";
import type { MarginValueMode } from "../constants";
import { MarginTrendControls } from "./MarginTrendControls";
import { HypedVsDrainedChart } from "./HypedVsDrainedChart";

/** Max companion regime charts rendered (one per selected security). */
const MAX_REGIME_CHARTS = 3;

export interface MarginTrendsChartsProps {
  industryId: string;
  attribution: MarginAttribution;
  /** Exchange attribution: the mapped broad-market underlying code for the
   *  daily-return / hyped-vs-drained views (refetches on change). */
  underlyingCode?: string | null;
  /** Bumped on Refresh to refetch the active series. */
  refreshKey?: number;
}

export function MarginTrendsCharts({
  industryId,
  attribution,
  underlyingCode,
  refreshKey = 0,
}: MarginTrendsChartsProps) {
  const themeMode = useChartThemeMode();
  // Raw | Normalized value mode — only rendered (and only effective) for
  // the industry attribution, the only one backed by
  // analysis.margin_industry_stats' *_norm member-average columns.
  const [valueMode, setValueMode] = useState<MarginValueMode>("raw");
  const normalized = valueMode === "normalized" && attribution === "industry";
  // Margin category (2026-12-12): which member side the industry curve
  // plots — All (combined SUM(stock+etf), default) | ETF | Stock
  // (composition-union stock side). Industry attribution only.
  const [category, setCategory] = useState<MarginCategory>("all");
  // The Roof/Floor + EMA6 overlay group rides BOTH scopes that have a
  // single displayed curve to smooth: industry with the Normalized toggle
  // on (the member-average curve) AND the exchange scope DIRECTLY (the
  // official totals curve — no normalized mode there, user-directed
  // 2026-12-12). The overlay sql views are computed on the COMBINED
  // industry curve only, so the ETF / Stock categories leave the group
  // off.
  const overlaysOn = attribution === "exchange"
    || (normalized && category === "all");
  // Roof/Floor overlay slot (the ma-spread RoofFloor section's model):
  // ONE window (trading rows) + which row owns it — the Trendlines
  // rendering (the rolling max/min lines) or the Gaps rendering (the
  // band-offset gap plot). Default = the Gaps rendering on 120 rows
  // (today's default overlay). Clicking the active chip turns the
  // overlay off. Served normalized-only with member-change dates
  // excluded (the lines break at the member-change dots).
  const [rfState, setRfState] = useState<{
    window: number | null;
    mode: RfMode;
  }>({ window: GAP_DEFAULT_WINDOW, mode: "gaps" });
  // EMA6 overlay button — the third overlay of the same exclusive group:
  // turning it on frees the Roof/Floor slot (the slot's mode is kept for
  // the next Roof/Floor pick).
  const [ema6On, setEma6On] = useState(false);

  const handleRfWindowClick = useCallback((w: number, mode: RfMode) => {
    setRfState((prev) =>
      prev.mode === mode && prev.window === w
        ? { window: null, mode: prev.mode }
        : { window: w, mode },
    );
    setEma6On(false);
  }, []);
  const handleEma6Toggle = useCallback(() => {
    setEma6On((prev) => !prev);
    setRfState((prev) => ({ window: null, mode: prev.mode }));
  }, []);

  const {
    seriesData,
    rawSeriesData,
    loadingSeries,
    errorSeries,
    series,
    setSeries,
    selectedCodes,
    setSelectedCodes,
  } = useMarginData(
    industryId,
    attribution,
    underlyingCode,
    normalized,
    refreshKey,
    category,
  );

  const displaySecurities = useMemo<MarginSecurity[]>(() => {
    if (!seriesData) return [];
    return seriesData.securities;
  }, [seriesData]);

  // ---- Derivation: pivots (margin lines) + analytics (regimes) ----------
  // Pivots + member dots come from the DISPLAYED response; the
  // hyped-vs-drained analytics (returns / vol / buy-share terciles) ALWAYS
  // derive from the RAW response, so they stay identical across the
  // Raw | Normalized toggle.
  const seriesPivot = useMemo(
    () => (seriesData && seriesData.rows.length > 0
      ? pivotSeriesData(seriesData, series, null)
      : null),
    [seriesData, series],
  );
  const analyticsSource = rawSeriesData ?? seriesData;
  const analytics = useMemo(
    () => (analyticsSource ? deriveAnalytics(analyticsSource) : null),
    [analyticsSource],
  );

  // ---- Main composite option --------------------------------------------
  const trendsOption = useMemo(
    () => (seriesData && seriesPivot && analytics
      ? buildTrendChartOption({
          seriesData,
          pivot: seriesPivot,
          analytics,
          displaySecurities,
          selectedCodes,
          attribution,
          series,
          themeMode,
          normalized,
          overlaysOn,
          rfWindow: overlaysOn ? rfState.window : null,
          rfMode: rfState.mode,
          ema6On: overlaysOn && ema6On,
        })
      : null),
    [
      seriesData, seriesPivot, analytics, displaySecurities, selectedCodes,
      attribution, series, themeMode, normalized, overlaysOn, rfState, ema6On,
    ],
  );

  const selectedSecs = useMemo<MarginSecurity[]>(() => {
    if (!seriesData) return [];
    return selectedCodes
      .map((code) => seriesData.securities.find((s) => s.code === code))
      .filter((s): s is MarginSecurity => s != null);
  }, [selectedCodes, seriesData]);

  // ---- AI Ask (insight: derivatives.margin-composite) — the "?" rides
  // the section title strip inside the bare BaseChart. Authored text:
  // static.docs `ui.margin.trends`. ----
  const trendsChartRef = useRef<ECharts | null>(null);
  const docs = useDocs();
  const trendsAiAskSpec = useMemo<AiAskSpec>(
    () => ({
      insight: INSIGHT_PAGES.marginComposite,
      intro: docs.text("ui.margin.trends"),
      instruments: [{ code: industryId, assetClass: "industry" }],
      state: {
        attribution,
        series: series === "balance" ? "RZ balance" : "RZ buy",
        category:
          attribution === "industry"
            ? category
            : undefined,
        value_mode:
          attribution === "exchange"
            ? "raw (official exchange total)"
            : normalized
              ? "normalized (member-avg)"
              : "raw (SUM)",
        roof_floor: overlaysOn
          ? (rfState.window != null
              ? `${rfState.mode === "trend" ? "trendlines" : "gaps"} (${rfState.window}d)`
              : "off")
          : "n/a",
        ema6: overlaysOn ? (ema6On ? "on" : "off") : "n/a",
      },
      notes: docs.notes("ui.margin.trends"),
    }),
    [docs, industryId, attribution, series, category, normalized, overlaysOn, rfState, ema6On],
  );
  const trendsAiAskAddon = useAiAskAddon({
    title: "Margin trend composite",
    option: trendsOption,
    spec: trendsOption != null ? trendsAiAskSpec : null,
    getInstance: () => trendsChartRef.current,
  });

  const regimeCodes = useMemo(() => selectedCodes.slice(0, MAX_REGIME_CHARTS), [selectedCodes]);

  return (
    <Box>
      <MarginTrendControls
        series={series}
        onSeriesChange={setSeries}
        seriesOptions={SERIES_OPTIONS}
        valueMode={attribution === "industry" ? valueMode : undefined}
        onValueModeChange={attribution === "industry" ? setValueMode : undefined}
        category={attribution === "industry" ? category : undefined}
        onCategoryChange={attribution === "industry" ? setCategory : undefined}
        rfWindow={overlaysOn ? rfState.window : undefined}
        rfMode={rfState.mode}
        onRfWindowClick={overlaysOn ? handleRfWindowClick : undefined}
        ema6On={overlaysOn ? ema6On : undefined}
        onEma6Toggle={overlaysOn ? handleEma6Toggle : undefined}
        securities={displaySecurities}
        selectedSecurities={selectedSecs}
        onSelectedChange={(secs) => setSelectedCodes(secs.map((s) => s.code))}
        showAutocomplete={!!seriesData
          && seriesData.rows.length > 0
          // One "security" (the exchange itself) leaves nothing to highlight.
          && seriesData.securities.length > 1}
      />

      {/* ---- Main plot: margin trends + amplification view ----
          Loading / error / empty placeholders and the EChart are owned by the
          shared BaseChart (bare variant); the section title rides in children. */}
      <BaseChart
        variant="bare"
        option={trendsOption}
        height={560}
        loading={loadingSeries}
        error={errorSeries ? `Failed to load series: ${errorSeries}` : null}
        emptyText={
          seriesData
            ? `No margin data for industry "${industryId}" under ${attribution} attribution. Run the Python build script (analysis.margins) to populate.`
            : "No data"
        }
        onReady={(inst) => {
          trendsChartRef.current = inst;
        }}
      >
        {!loadingSeries && seriesData && seriesData.rows.length > 0 && (
          <Box>
            <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>
              {trendsAiAskAddon}
              {seriesData.industry_label}
              {seriesData.underlying_label && (
                <Typography
                  component="span"
                  sx={{ fontWeight: 400 }}
                  title="mapped underlying for the daily-return / hyped-vs-drained views"
                >
                  {" · "}{seriesData.underlying_label}
                </Typography>
              )}
              {" — "}
              {attribution === "exchange"
                ? "Exchange (official market-wide total)"
                : category === "all"
                  ? (normalized
                    ? "Industry (member-avg stock+ETF)"
                    : "Industry (SUM stock+ETF)")
                  : `${CATEGORY_LABELS[category]}${normalized ? " (member-avg)" : ""}`}{" "}
              RONGZI {series === "balance" ? "RZ Balance (rongzi outstanding)" : "RZ Buy (rongzi daily buy flow)"}{" "}
              + Daily Returns
              {selectedCodes.length > 0 && (
                <Typography component="span" variant="body2" color="text.secondary" sx={{ ml: 1 }}>
                  ({seriesData.securities.length} securities; {selectedCodes.length} selected)
                </Typography>
              )}
            </Typography>
            <Typography variant="caption" color="text.secondary">
              {`Bar shade = margin intensity (RZ-buy share of turnover tercile:
              faint LOW → saturated HIGH); dashed line = trailing 20d return
              vol.${seriesData.rows.some((r) => r.n_members != null) ? " Dots = member-count change (the population behind the industry averages shifted)." : ""}${
                overlaysOn && rfState.window != null && rfState.mode === "gaps"
                  ? ` Gap Low/High(${rfState.window}d) lines (right axis) = the curve's distance from its trailing ${rfState.window}-row rolling min/max — the ma-spread Roof/Floor Gaps logic${normalized ? ", member-change dates excluded (the lines break at the dots)" : ""}.`
                  : ""
              }${
                overlaysOn && rfState.window != null && rfState.mode === "trend"
                  ? ` Roof/Floor(${rfState.window}d) lines = the trailing ${rfState.window}-row rolling max/min of the displayed curve${normalized ? " (derived from the gaps payload — member-change dates excluded, the lines break at the dots)" : ""}.`
                  : ""
              }${overlaysOn && ema6On ? ` EMA6 = the balance curve's 6-day EMA drawn together with the main curve on the same y-axis (balance only${normalized ? "; member-change dates skipped" : ""}).` : ""}`}
            </Typography>
          </Box>
        )}
      </BaseChart>

      {/* ---- Companion: hyped-vs-drained regime split per selected code ---- */}
      {!loadingSeries && !errorSeries && analytics && regimeCodes.length > 0 && (
        <Box sx={{ mt: 1.5, display: "flex", flexDirection: "column", gap: 1.5 }}>
          {regimeCodes.map((code) => {
            const sec = seriesData?.securities.find((s) => s.code === code);
            return (
              <HypedVsDrainedChart
                key={code}
                code={code}
                label={sec?.label || code}
                derived={analytics.byCode.get(code)}
              />
            );
          })}
        </Box>
      )}
    </Box>
  );
}
