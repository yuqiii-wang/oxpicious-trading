/**
 * TrendRegimesChart — the picked security's MERGED day-states plot of one
 * trend-regime type: the daily CLOSE curve with the picked rule's day states
 * (trend / regime) drawn as full-height BACKGROUND SHADES behind it, a
 * TOGGLE switching the shading vocabulary when the type carries several
 * rules (Trend Regimes), the picked rule's EVIDENCE lines (the regime's
 * vol_z / amt_z z-scores, the alignment's 0..5 score) as a footer lane,
 * and — since 2026-12-16 — the picked rule's DURATION AUDIT lane: one
 * row per state on a days axis, the past same-state runs as dots over
 * the mean ± 1σ / ± 2σ bands and the top-20% cutoff, the current run a
 * labelled diamond (red-bordered when it sits in the longest fifth of
 * its state's trailing-5y history — "how long a rise or fall trend
 * would end"). Every rule's day states read straight off its underlying
 * store (imported, never recomputed; the audit folds at read time); the
 * closes ride the PARENT panel's series response — never a chart-side
 * fetch of its own.
 *
 * In-card multi-plot layout (time-slider-dev): the main plot carries the
 * ONLY time slider; the evidence footer follows its window through the
 * shared sync (useChartSync — the analysis pages' manual dataZoom
 * broadcast + hover crosshair: both plots show the hovered day). The
 * duration-audit lane keeps its OWN days axis and joins no sync. The
 * year pagination (◀ year ▶, the newest year the landing page — the
 * Valuation / Risks charts' convention) rides the shared YearPager in
 * the card's children, beside the shading vocabulary toggle.
 */
import { useMemo, useState, type ReactNode } from "react";
import { Box, ToggleButton, ToggleButtonGroup } from "@mui/material";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import type { BaseChartProps } from "@/shared/charts/base-chart";
import { stripZoomSlider } from "@/shared/charts/dataZoom";
import { useChartSync } from "@/analysis/pages/shared/useChartSync";
import YearPager from "@/shared/components/YearPager";
import { useYearPage } from "@/shared/components/useYearPage";
import type {
  TrendRegimesClosePoint,
  TrendRegimesRule,
  TrendRegimesRuleDocument,
  TrendRegimesSeries,
} from "@shared/types";
import {
  buildTrendRegimesDurationOption,
  buildTrendRegimesLaneOption,
  buildTrendRegimesPriceOption,
  durationLaneHeight,
  laneHeight,
  priceLaneHeight,
  type DurationLaneInput,
  type DurationRunDot,
  type LaneInput,
} from "./trendRegimesChartOption";
import { latestWord, trendRegimeTypeLabel } from "./trendRegimesMeta";

const NO_SERIES: TrendRegimesSeries[] = [];
const NO_RULES: TrendRegimesRule[] = [];
const NO_CLOSES: TrendRegimesClosePoint[] = [];
/** useChartSync sizes its instance registry on the first render — an
 *  upper bound on one type's plots (the main plot + the evidence
 *  footer). */
const LANE_SLOTS = 4;

/** The plots' shared date axis — the sorted union of the closes' and
 *  every series' dates (the zoom broadcast's percent window needs
 *  identical axes; a session the state stores lack still holds its
 *  close). */
function sharedDates(
  series: readonly TrendRegimesSeries[],
  closes: readonly TrendRegimesClosePoint[],
): string[] {
  return [...new Set([
    ...series.flatMap((s) => s.points.map((p) => p.date)),
    ...closes.map((p) => p.date),
  ])].sort();
}

/** One rule's series on the shared axis — its evidence columns named and
 *  ordered by the rule document. */
function toLane(
  s: TrendRegimesSeries,
  doc: TrendRegimesRuleDocument | null,
  dates: readonly string[],
): LaneInput {
  const byDate = new Map(s.points.map((p) => [p.date, p] as const));
  const domain = s.label_domain || doc?.underlying.label_domain || "";
  return {
    label: s.label,
    labelDomain: domain,
    dates,
    states: dates.map((d) => byDate.get(d)?.state ?? null),
    evidence: (doc?.underlying.evidence ?? []).map((col, k) => ({
      label: col.label,
      unit: col.unit,
      values: dates.map((d) => byDate.get(d)?.evidence[k] ?? null),
    })),
    // the chart FORM per vocabulary: the alignment score is a bounded
    // day-state level (a 0..5 step); the regime z-scores a free-scaled line
    yRange: domain === "ma_alignment" ? { min: -0.2, max: 5.2 } : null,
    step: domain === "ma_alignment",
  };
}

interface Props extends Omit<BaseChartProps, "children"> {
  name: string;
  trendRegimeType: string;
  /** The picked type's series (one per rule), oldest first. */
  series?: TrendRegimesSeries[];
  /** The picked type's rule rows — the shading vocabularies (one toggle
   *  button each) and the evidence columns come off them. */
  rules?: TrendRegimesRule[];
  /** The security's daily closes (the merged plot's price line; empty =
   *  the bars source holds none — the shades stand alone). */
  closes?: TrendRegimesClosePoint[];
  /** Extra in-card controls beside the year pager. */
  children?: ReactNode;
}

export default function TrendRegimesChart({
  name,
  trendRegimeType,
  series = NO_SERIES,
  rules = NO_RULES,
  closes = NO_CLOSES,
  loading,
  error,
  children,
  ...base
}: Props) {
  const themeMode = useChartThemeMode();
  const dates = useMemo(() => sharedDates(series, closes), [series, closes]);
  const yearPage = useYearPage(dates);
  const { chartOnReady, chartEvents } = useChartSync(LANE_SLOTS);

  // the SHADING vocabulary pick — which rule's day states shade the plot
  // (the first rule the default; the user's pick holds while the rule is
  // carried; the card remounts per type, so the pick resets with it)
  const [shadeSub, setShadeSub] = useState<string | null>(null);
  const shadeRule = useMemo(() => {
    const fallback = rules[0];
    if (shadeSub == null) return fallback;
    return rules.find((r) => r.trend_regime_sub_type === shadeSub) ?? fallback;
  }, [rules, shadeSub]);

  const docBySub = useMemo(
    () => new Map(rules.map((r) => [r.trend_regime_sub_type, r.document] as const)),
    [rules],
  );

  // the picked rule's series + states on the shared axis
  const shadeSeries = useMemo(
    () =>
      shadeRule == null
        ? null
        : series.find((s) => s.trend_regime_sub_type === shadeRule.trend_regime_sub_type) ?? null,
    [series, shadeRule],
  );
  const shadeStates = useMemo(() => {
    if (shadeSeries == null) return [];
    const byDate = new Map(
      shadeSeries.points.map((p) => [p.date, p.state] as const),
    );
    return dates.map((d) => byDate.get(d) ?? null);
  }, [shadeSeries, dates]);

  // the close curve on the shared axis (null = the bars source holds none)
  const closeValues = useMemo(() => {
    if (closes.length === 0) return null;
    const byDate = new Map(closes.map((p) => [p.date, p.close] as const));
    return dates.map((d) => byDate.get(d) ?? null);
  }, [closes, dates]);

  const shadeLabel = shadeRule?.document?.underlying.label
    ?? shadeRule?.trend_regime_sub_type ?? "";
  const shadeDomain = shadeSeries?.label_domain
    ?? docBySub.get(shadeRule?.trend_regime_sub_type ?? "")?.underlying.label_domain ?? "";

  const mainOption = useMemo(
    () =>
      dates.length === 0
        ? null
        : buildTrendRegimesPriceOption(
          shadeLabel,
          shadeDomain,
          dates,
          shadeStates,
          closeValues ?? [],
          themeMode,
          yearPage.window,
        ),
    [dates, shadeLabel, shadeDomain, shadeStates, closeValues, themeMode, yearPage.window],
  );

  // the picked rule's evidence as the slider-less footer lane (none when
  // the vocabulary carries no evidence columns — trend)
  const evidenceOption = useMemo(() => {
    if (shadeSeries == null) return null;
    const lane = toLane(shadeSeries, docBySub.get(shadeSeries.trend_regime_sub_type) ?? null, dates);
    if (lane.evidence.length === 0) return null;
    return stripZoomSlider(
      buildTrendRegimesLaneOption({ ...lane, strip: false }, themeMode, yearPage.window),
    );
  }, [shadeSeries, docBySub, dates, themeMode, yearPage.window]);

  const evidenceHeight = useMemo(() => {
    if (shadeSeries == null) return 0;
    const lane = toLane(shadeSeries, docBySub.get(shadeSeries.trend_regime_sub_type) ?? null, dates);
    return lane.evidence.length === 0 ? 0 : laneHeight({ ...lane, strip: false }, false);
  }, [shadeSeries, docBySub, dates]);

  // the DURATION AUDIT lane off the shaded rule's trailing-5y audit: one
  // row per state, the past runs (the annotated in-window runs — a run
  // outside the window / of a state with no reference reads no
  // percentile and stays out) as dots, the live run from the stat block
  const durationOption = useMemo(() => {
    const stats = shadeSeries?.duration_audit ?? [];
    if (shadeSeries == null || stats.length === 0) return null;
    const lane: DurationLaneInput = {
      label: shadeSeries.label,
      labelDomain: shadeSeries.label_domain,
      windowDays: shadeSeries.audit_window_days,
      states: stats.map((s) => ({
        state: s.state,
        n: s.n_runs,
        mean: s.mean_days,
        std: s.std_days,
        top20Min: s.top20_min_days,
        maxDays: s.max_days,
        liveDays: s.live_days,
        livePct: s.live_pct,
        liveTop20: s.live_top20,
        pastRuns: shadeSeries.runs
          .filter((r): r is typeof r & { pct: number } =>
            r.state === s.state && r.pct != null)
          .map((r): DurationRunDot => ({
            days: r.days,
            start: r.start_date,
            end: r.end_date,
            pct: r.pct,
            top20: r.top20,
          })),
      })),
    };
    return buildTrendRegimesDurationOption(lane, themeMode);
  }, [shadeSeries, themeMode]);
  const durationHeight = useMemo(
    () => durationLaneHeight(shadeSeries?.duration_audit.length ?? 0),
    [shadeSeries],
  );

  const typeLabel = trendRegimeTypeLabel(trendRegimeType);
  const subtitle = rules
    .map((r) =>
      `${r.document?.underlying.label ?? r.trend_regime_sub_type} ${latestWord(r)}`)
    .join(" · ");
  const stores = [...new Set(
    rules
      .map((r) => r.document?.underlying.table)
      .filter((t): t is string => t != null),
  )];
  const emptyText = rules.length === 0
    ? `No ${typeLabel} rules are built for this scope yet`
    : dates.length === 0
      ? `No ${typeLabel} rows on record for ${name} — its underlying stores (${stores.join(", ")}) hold none for this security`
      : undefined;

  // the main plot's chart height — also its MIN height: the shared chart
  // wrapper floors a chart at 200px, which would clip a shorter plot
  const mainHeight = priceLaneHeight(true);

  return (
    <BaseChart
      variant="card"
      title={`${name} — ${typeLabel} day states`}
      subtitle={subtitle}
      option={mainOption}
      loading={loading}
      error={error}
      emptyText={emptyText}
      height={mainHeight}
      minHeight={mainHeight}
      onReady={chartOnReady(0)}
      onEvents={chartEvents[0]}
      // no AI-Ask spec is authored for this card yet — hidden, never the
      // bare auto-derivation
      aiAsk={null}
      footer={
        evidenceOption == null && durationOption == null
          ? undefined
          : (
            <Box>
              {evidenceOption != null && (
                <Box sx={{ mt: 0.75 }}>
                  <BaseChart
                    variant="bare"
                    height={evidenceHeight}
                    minHeight={evidenceHeight}
                    option={evidenceOption}
                    loading={loading}
                    error={error}
                    onReady={chartOnReady(1)}
                    onEvents={chartEvents[1]}
                  />
                </Box>
              )}
              {/* the duration-audit lane keeps its own days axis — it
                  does not join the time lanes' sync registry */}
              {durationOption != null && (
                <Box sx={{ mt: 0.75 }}>
                  <BaseChart
                    variant="bare"
                    height={durationHeight}
                    minHeight={durationHeight}
                    option={durationOption}
                    loading={loading}
                    error={error}
                  />
                </Box>
              )}
            </Box>
          )
      }
      {...base}
    >
      <Box
        sx={{
          display: "flex",
          alignItems: "center",
          gap: 1,
          flexWrap: "wrap",
        }}
      >
        <YearPager
          years={yearPage.years}
          year={yearPage.year}
          yearIdx={yearPage.yearIdx}
          onChange={yearPage.setPickedYear}
        />
        <Box
          sx={{
            ml: "auto",
            display: "flex",
            alignItems: "center",
            gap: 1,
            flexWrap: "wrap",
          }}
        >
          {/* the shading vocabulary toggle — one button per rule (the
              Trend Regimes pair); a single-rule type needs none */}
          {rules.length > 1 && shadeRule != null && (
            <ToggleButtonGroup
              size="small"
              exclusive
              value={shadeRule.trend_regime_sub_type}
              onChange={(_, v: string | null) => {
                if (v != null) setShadeSub(v);
              }}
            >
              {rules.map((r) => (
                <ToggleButton
                  key={r.trend_regime_sub_type}
                  value={r.trend_regime_sub_type}
                  sx={{ px: 1, py: 0.25, fontSize: "0.7rem" }}
                >
                  {r.document?.underlying.label ?? r.trend_regime_sub_type}
                </ToggleButton>
              ))}
            </ToggleButtonGroup>
          )}
          {children}
        </Box>
      </Box>
    </BaseChart>
  );
}
