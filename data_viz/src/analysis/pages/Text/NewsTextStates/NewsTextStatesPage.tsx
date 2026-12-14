/**
 * News Text States (新闻文本状态) — Text detail page
 * (/analysis/text/news-text-states): the daily news-mood panel
 * (text.news_text_daily, built by text.news_text_daily), consolidated
 * 2026-12-12 on the semantic study's findings.
 *
 * ONE market scope — the digested articles ABOUT the market — read per
 * SOURCE CLASS (social media / all / official / web; the pick lives in
 * the classification nav's Scope row, the page's standing place for a
 * scope pick). The classes are never blended on the page: the market
 * link lives in the social class (same-day r 0.72 on reliably-sampled
 * days, 0.04 with the next day's), is weak on the web class (0.14) and
 * absent on the official class (-0.02). The chips read the LIVE mapping
 * stats — no number is hardcoded here.
 *
 * LAYOUT — TWO SEMANTIC CHARTS in ONE outlined panel over one shared
 * time window (slider on the top chart, hover crosshair synced):
 *   1 Mood ↔ market     the index close and the persistent mood line —
 *                       the SAME-DAY mapping the panel measures
 *   2 Mood states       persistent ema10 / shock ema3 (σ) + the level,
 *                       read against the line's own quantiles
 *
 * The source-classes / talk-cross-check / mapping-quality charts were
 * demised 2026-12-12 (user-directed): the class comparison lives in the
 * Scope pick, the mapping in the chips' live same-day / next-day ρ and
 * the readout's trailing ρ.
 *
 * What the page no longer carries (none of it reproduced on current
 * data): the Industry / Sector scopes (no cross-section at ~1 scored
 * article per industry-day), the Participation / abnormal-coverage risk
 * chart, the Raw mood layer, the contrarian / asymmetry / dispersion /
 * ambiguity chips and the bottom industry sections.
 *
 * The panel is assistant INFO: the mood reads the market, it does not
 * lead it; the human decides.
 */
import { useMemo, useState } from "react";
import { Box, CircularProgress, Paper, Typography } from "@mui/material";
import type {
  NewsTextMappingStatsResponse,
  NewsTextStatesChartRow,
} from "@shared/types";
import { useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import {
  fetchNewsTextMappingStats,
  fetchNewsTextStatesChart,
} from "@/lib/api-client/text-news-text-states";
import SecClassificationNav from "@/shared/components/sec-classification/SecClassificationNav";
import type { NavScopeGroup } from "@/shared/components/sec-classification/navScope";
import AnalysisSubChart from "@/analysis/pages/shared/AnalysisSubChart";
import { useChartSync } from "@/analysis/pages/shared/useChartSync";
import {
  buildMoodMarketOption,
  buildMoodOption,
  SOURCE_CLASS,
  stripZoomSlider,
} from "./marketStateChartOption";
import { StateChipsRow } from "./stateChips";
import { deriveMappingChip, deriveTextStates } from "./textStates";

/** The source-class pick — every option is tree-less (no universe to
 *  navigate, no listing venue), so the nav folds to its Scope row. */
const SOURCE_OPTIONS = [
  { value: SOURCE_CLASS.social, label: "Social" },
  { value: SOURCE_CLASS.all, label: "All sources" },
  { value: SOURCE_CLASS.official, label: "Official" },
  { value: SOURCE_CLASS.web, label: "Web" },
].map((o) => ({ ...o, tree: "none" as const, hideExchange: true }));

const NOOP = () => undefined;

/** The panel's stacked charts (the slider rides the first). */
const CHART_COUNT = 2;

/** Every sub chart's height. The synced tooltip card anchors at its own
 *  chart's vertical middle (useChartSync → syncTipTo) and ECharts flips it
 *  ABOVE that anchor when it does not fit below — a three-series card
 *  (~100px) needs ≥ 240px to stay inside its chart instead of covering the
 *  caption above it and dragging the date pill along. */
const CHART_HEIGHT = 240;

const EMPTY_TEXT = "No panel rows yet — run text.news_text_daily";

const fail = (e: string | null): string | null =>
  e ? `Failed to load news text states: ${e}` : null;

const fmt = (v: number | null | undefined): string =>
  v == null ? "—" : v.toFixed(2);

export default function NewsTextStatesPage() {
  const themeMode = useChartThemeMode();
  const [sourceClass, setSourceClass] = useState<string>(SOURCE_CLASS.social);

  const { data, loading, error } = useChartData(
    () => fetchNewsTextStatesChart(Number(sourceClass)),
    [sourceClass],
  );
  const { data: stats, loading: statsLoading, error: statsError } =
    useChartData<NewsTextMappingStatsResponse | null>(
      () => fetchNewsTextMappingStats(Number(sourceClass)),
      [sourceClass],
    );

  const rows = useMemo<NewsTextStatesChartRow[]>(() => data?.rows ?? [], [data]);

  // THE TIME SLIDER = the top chart's ECharts dataZoom slider (the only
  // slider entry in the panel); the other four strip it and follow through
  // the shared broadcast. Chips and the readings line always reflect the
  // LATEST day (the current state — the slider scopes the plotted history,
  // not the state readout).
  const hasRows = rows.length > 0;
  const moodMarketOption = useMemo(
    () => (hasRows ? buildMoodMarketOption(rows, themeMode) : null),
    [hasRows, rows, themeMode],
  );
  const moodOption = useMemo(
    () => (hasRows ? stripZoomSlider(buildMoodOption(rows, themeMode)) : null),
    [hasRows, rows, themeMode],
  );

  const states = useMemo(() => deriveTextStates(rows), [rows]);
  const mapping = useMemo(() => deriveMappingChip(stats), [stats]);

  // Shared cross-chart wiring (the stacked-panel pattern): the dataZoom
  // broadcast (a zoom in ANY sub chart dispatches the same [start, end]
  // window to the other four) + the hover crosshair sync (each chart keeps
  // its own tooltip — it renders its own series; the manual showTip
  // mechanism, NOT echarts.connect, which breaks on null rows).
  const { chartOnReady, chartEvents } = useChartSync(CHART_COUNT);

  const sourceGroup: NavScopeGroup<string> = {
    key: "source",
    options: SOURCE_OPTIONS,
    value: sourceClass,
    onChange: setSourceClass,
  };
  const sourceLabel = SOURCE_OPTIONS.find((o) => o.value === sourceClass)?.label
    ?? sourceClass;

  const last = states.latest;
  const lastLine = last
    ? `level ${fmt(last.sent_level)} · z ${fmt(last.sent_z)}`
      + ` · ema10 ${fmt(last.sent_ema10)} · Δ ${fmt(last.sent_delta)}`
      + ` · ${last.n_scored ?? 0} scored`
      + ` · talk z ${fmt(last.kw_tone_z)}`
      + ` · same-day ρ (120d) ${fmt(last.roll_corr)}`
    : "";

  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 2 }}>
      <Box sx={{ display: "flex", alignItems: "baseline", gap: 1.5, flexWrap: "wrap" }}>
        <Typography variant="h5" sx={{ fontWeight: 700 }}>
          News Text States (新闻文本状态)
        </Typography>
        <Typography variant="body2" color="text.secondary">
          the market&apos;s daily news mood, read from the articles about it —
          a same-day reading of the index, not a forecast
        </Typography>
      </Box>

      <SecClassificationNav
        scope={[sourceGroup]}
        sectors={[]}
        sectorId={null}
        industrySlug={null}
        onSectorChange={NOOP}
        onIndustryChange={NOOP}
        exchange={null}
        onExchangeChange={NOOP}
        sx={{ mb: 0 }}
      />

      <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap" }}>
        <StateChipsRow states={states} mapping={mapping} />
        {statsLoading && <CircularProgress size={14} />}
        {statsError && (
          <Typography variant="caption" color="error">
            mapping stats unavailable: {statsError}
          </Typography>
        )}
      </Box>
      <Typography variant="body2" color="text.secondary">
        {lastLine || EMPTY_TEXT}
      </Typography>

      <Paper variant="outlined" sx={{ p: 1.5, display: "flex", flexDirection: "column", gap: 1.5 }}>
        <Box>
          <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>
            News mood panel · {sourceLabel}
          </Typography>
          <Typography variant="caption" color="text.secondary">
            two semantic charts over one shared time window (slider on the
            top chart; hover crosshair syncs the date across all)
          </Typography>
        </Box>
        <AnalysisSubChart
          caption="1 · Mood ↔ market (情绪 ↔ 市场)"
          note="index close (left) and the persistent mood line ema10 (right) — the same-day mapping the panel measures; time slider here"
          option={moodMarketOption}
          loading={loading}
          error={fail(error)}
          emptyText={EMPTY_TEXT}
          height={CHART_HEIGHT}
          aiAskTitle="Text — News Text States"
          aiAskSpec={null}
          onReady={chartOnReady(0)}
          onEvents={chartEvents[0]}
        />
        <AnalysisSubChart
          caption="2 · Mood states (情绪状态) — a reading, not a direction call"
          note="persistent ema10 / shock ema3 (σ) + the level; the dashed cuts are the persistent line's own p95 / p5"
          option={moodOption}
          loading={loading}
          error={fail(error)}
          emptyText={EMPTY_TEXT}
          height={CHART_HEIGHT}
          aiAskTitle="Text — News Text States"
          aiAskSpec={null}
          onReady={chartOnReady(1)}
          onEvents={chartEvents[1]}
        />
      </Paper>
    </Box>
  );
}
