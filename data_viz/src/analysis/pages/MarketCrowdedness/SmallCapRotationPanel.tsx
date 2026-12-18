/**
 * SmallCapRotationPanel — the Market Crowdedness page's 中小盘 (small-cap)
 * mode: stacked FULL-ROW plots over ONE shared time window (the
 * time-slider-dev in-card multi-plot pattern — the main plot carries the
 * ONLY dataZoom slider, every other plot strips it and follows through
 * useZoomBroadcast; all join the page's echarts.connect group):
 *
 *   performance (main) — the composite vs BOTH comparators (2026-12-17,
 *     user-directed "should study small cap vs large cap, and small cap
 *     vs broadmarket index"): the 中小盘 strategy theme composite, the
 *     large-cap index 沪深300 and the broadmarket leg (the picked 宽基
 *     family's equal-weight member-return composite — the request's
 *     `industry` param → the payload's leg_ret; the stored 上证指数
 *     when no family leg exists), rebased to 100, with the large-cap
 *     crowd events shaded (see the InfoMark on the chips row). An L3
 *     index pick in the nav overrides the leg it belongs to with that
 *     index's OWN daily returns (`subject_code` / `benchmark_code` —
 *     user-directed "on selected index from classification nav, the
 *     中小盘 rotation does not render the corresponding index"). The
 *     study behind the panel (2026-12-16, trailing 5y on
 *     analysis.smallcap_rotation): after a crowd event (the gauge at >=
 *     the 80th pct of its own trailing 1260-row history) the composite
 *     beats the LARGE-CAP index over the following weeks (fwd excess
 *     +0.25% / +0.42% / +0.53% / +0.97% at 5/10/20/60 rows, win 65-68%)
 *     — and the 2026-12-17 two-comparator study pins the contrast: vs
 *     the broad-market 上证指数 the same events read +0.09% / +0.07% /
 *     -0.11% / -0.78% (win 23% at 60 rows) — a SIZE rotation, not
 *     market alpha. Both curves plot so the reader sees both reads. The
 *     response builds with a 10-20-row lag — the shading + the chips
 *     carry that read.
 *
 *   crowd stats (footer table) — the large-cap crowd gauge as a TABLE
 *     OF THE STATS (2026-12-17, user-directed "replace large-cap crowd
 *     gauge with a table of the stats"): today's score_ma5 + percentile
 *     rank, the event state, and the trailing-5y event bookkeeping
 *     (period count, days, share, the last event window) — derived
 *     client-side from the stored gauge columns. The gauge pool is
 *     FIXED (the study's trigger is the large-cap crowd) — it does not
 *     follow the picked broad leg.
 *
 *   crowd × shock (below) — SmallCapCrowdShock: the ROLLING spread
 *     plot (vs BOTH comparators, full row) + the shock matrix per
 *     significant-large-cap-day x crowd cell.
 *
 * The evidence chips (children, rendered in every state) aggregate the
 * stored forward-excess columns over the shaded events client-side —
 * data the pipeline computed, no re-computation here. The stored
 * fwd_excess columns stay defined vs the pinned comparators regardless
 * of the picked broadmarket leg.
 */
import { useMemo, useRef } from "react";
import { Box, Chip, Tooltip, Typography } from "@mui/material";
import { BaseChart, useChartThemeMode, useChartData } from "@/shared/charts/base-chart";
import { useDateTickGranularity } from "@/shared/charts/useDateTickGranularity";
import type { DateTickGranularity } from "@/shared/charts/dateTicks";
import { useChartWidth } from "@/shared/charts/useChartWidth";
import { useZoomBroadcast } from "@/shared/charts/useZoomBroadcast";
import { InfoMark } from "@/shared/components/description/InfoMark";
import KeyValueTable from "@/shared/components/key-value-table";
import { fetchMarketCrowdednessSmallCap } from "@/lib/api-client/analysis-market-crowdedness";
import { fmtPct } from "@/lib/series";
import type { SmallCapRotationRow } from "@shared/types";
import { buildSmallCapPerformanceOption } from "./smallCapRotationOption";
import SmallCapCrowdShock from "./SmallCapCrowdShock";

// Identity-stable memo inputs (a fresh [] per render dirties the memos).
const NO_ROWS: SmallCapRotationRow[] = [];
const HORIZONS = [5, 10, 20, 60] as const;
/** The trailing window the crowd stats table counts over — the house
 *  5y lookback cap in trading rows (the same window the pipeline's
 *  percentile rank pools). */
const STATS_WINDOW_ROWS = 1260;

interface EventStat {
  stem: string;
  label: string;
  h: number;
  n: number;
  mean: number | null;
  winRate: number | null;
}

/** The event-study chips' input: over the rows where the crowd event is
 *  ON, each comparator horizon's mean forward excess + win rate (NULL
 *  until the horizon has realized — the nightly run back-fills the
 *  columns). */
function eventStats(rows: SmallCapRotationRow[]): EventStat[] {
  const families: { stem: "large" | "market"; label: string }[] = [
    { stem: "large", label: "大盘" },
    { stem: "market", label: "市场" },
  ];
  const out: EventStat[] = [];
  for (const { stem, label } of families) {
    for (const h of HORIZONS) {
      let n = 0;
      let sum = 0;
      let wins = 0;
      for (const r of rows) {
        if (r.is_crowd_event !== true) continue;
        const v = r[`fwd_excess_${stem}_${h}`];
        if (v == null) continue;
        n += 1;
        sum += v;
        if (v > 0) wins += 1;
      }
      out.push({
        stem,
        label,
        h,
        n,
        mean: n > 0 ? sum / n : null,
        winRate: n > 0 ? wins / n : null,
      });
    }
  }
  return out;
}

interface CrowdRun {
  start: string;
  end: string;
  days: number;
}

interface CrowdStats {
  score: number | null;
  pct: number | null;
  on: boolean | null;
  runs: CrowdRun[];
  eventDays: number;
  windowDays: number;
}

/** The crowd stats table's input: today's gauge reading + the
 *  trailing-5y event bookkeeping, derived from the STORED gauge
 *  columns (score_ma5, its percentile rank, the event flag) — no
 *  re-computation of the rank itself, only run counting over stored
 *  flags. */
function crowdStats(rows: SmallCapRotationRow[]): CrowdStats {
  const window = rows.slice(-STATS_WINDOW_ROWS);
  let score: number | null = null;
  let pct: number | null = null;
  let on: boolean | null = null;
  for (let i = window.length - 1; i >= 0; i -= 1) {
    const r = window[i];
    if (r.crowd_large_pct != null) {
      score = r.crowd_large;
      pct = r.crowd_large_pct;
      on = r.is_crowd_event;
      break;
    }
  }
  const runs: CrowdRun[] = [];
  let cur: CrowdRun | null = null;
  let eventDays = 0;
  for (const r of window) {
    if (r.is_crowd_event === true) {
      eventDays += 1;
      if (!cur) cur = { start: r.date, end: r.date, days: 1 };
      else {
        cur.end = r.date;
        cur.days += 1;
      }
    } else if (cur) {
      runs.push(cur);
      cur = null;
    }
  }
  if (cur) runs.push(cur);
  return { score, pct, on, runs, eventDays, windowDays: window.length };
}

interface Props {
  /** The page's echarts.connect group. */
  group?: string;
  /** The pair's picked broadmarket leg — the 宽基 family's classification
   *  id passed through to the endpoint (`industry`); null/undefined keeps
   *  the stored 上证指数 series (the SEED family sends no override). */
  benchmarkIndustry?: string | null;
  /** The picked broadmarket leg's display label (the nav chip's label —
   *  or the picked index's "code name" when the L3 pick overrides the
   *  leg); the chart's broadmarket curve + legend carry it. Null keeps
   *  the stored comparator's label (上证指数). */
  benchmarkLabel?: string | null;
  /** The nav's picked index in the 中小盘 theme — overrides the SUBJECT
   *  leg with that index's own daily returns (the endpoint's
   *  `subject_code`). Null keeps the theme composite. */
  subjectCode?: string | null;
  /** The subject override's display label ("code name"). */
  subjectLabel?: string | null;
  /** The nav's picked index in a 宽基 family — overrides the BROADMARKET
   *  leg the same way (the endpoint's `benchmark_code`). */
  benchmarkCode?: string | null;
}

export default function SmallCapRotationPanel({
  group,
  benchmarkIndustry,
  benchmarkLabel,
  subjectCode,
  subjectLabel,
  benchmarkCode,
}: Props) {
  const themeMode = useChartThemeMode();
  const { data, loading, error } = useChartData(
    () =>
      fetchMarketCrowdednessSmallCap(
        benchmarkIndustry ?? undefined,
        subjectCode ?? undefined,
        benchmarkCode ?? undefined,
      ),
    [benchmarkIndustry, subjectCode, benchmarkCode],
  );
  const rows = data?.rows ?? NO_ROWS;

  const themeLabel = subjectLabel ?? data?.theme ?? "中小盘";
  const largeLabel = data?.largeLabel ?? "沪深300";
  // The PINNED broad-market comparator's label (上证指数) — the stored
  // study columns (fwd_excess_market_*, spread_market, market_z) are vs
  // this index regardless of the picked broadmarket leg; only the
  // performance plot's market CURVE follows the picked leg (leg_ret),
  // and that curve alone carries the picked leg's label.
  const marketPinnedLabel = data?.marketLabel ?? "上证指数";
  const marketLegLabel = benchmarkLabel ?? marketPinnedLabel;

  const boxRef = useRef<HTMLDivElement | null>(null);
  const chartWidth = useChartWidth(boxRef);
  const dates = useMemo(() => rows.map((r) => r.date), [rows]);
  const ticks = useDateTickGranularity(dates, chartWidth);
  const granularity: DateTickGranularity = ticks.granularity;
  const { chartOnReady, broadcastEvents } = useZoomBroadcast(2);

  const perfOption = useMemo(
    () =>
      rows.length > 0
        ? buildSmallCapPerformanceOption(rows, themeMode, granularity, {
            theme: themeLabel,
            large: largeLabel,
            market: marketLegLabel,
          })
        : null,
    [rows, themeMode, granularity, themeLabel, largeLabel, marketLegLabel],
  );
  const events = useMemo(
    () => [broadcastEvents(0, ticks.onEvents.datazoom), broadcastEvents(1, ticks.onEvents.datazoom)],
    [broadcastEvents, ticks.onEvents],
  );
  const stats = useMemo(() => eventStats(rows), [rows]);
  const nEvents = useMemo(
    () => rows.filter((r) => r.is_crowd_event === true).length,
    [rows],
  );
  const crowd = useMemo(() => crowdStats(rows), [rows]);
  const lastRun = crowd.runs.length > 0 ? crowd.runs[crowd.runs.length - 1] : null;

  return (
    <div ref={boxRef}>
      <BaseChart
        title="中小盘 rotation"
        subtitle={`${themeLabel} composite vs ${largeLabel} + ${marketLegLabel} · crowd events shaded`}
        loading={loading}
        error={error ? `Failed to load the rotation series: ${error}` : null}
        option={perfOption}
        emptyText="No rotation series rows"
        height={330}
        group={group}
        onReady={chartOnReady(0)}
        onEvents={events[0]}
        children={
          <Box sx={{ display: "flex", flexWrap: "wrap", gap: 0.75, alignItems: "center", mb: 0.5 }}>
            <Chip
              size="small"
              label={`events ${nEvents}`}
              sx={{ fontSize: "0.72rem", height: 20 }}
            />
            <InfoMark
              title="The shaded spans"
              description={
                "The shaded spans are CROWD-EVENT periods, not a value band: every contiguous run of days where the 沪深300 pool's crowdedness MA5 sat at or above the 80th percentile of its own trailing 1260-row (5-year) history (crowd_large_pct >= 0.80). They mark the rotation study's trigger periods — after such a crowd event the 中小盘 composite historically beat the LARGE-CAP index over the following weeks (a SIZE rotation); vs the broad-market 上证指数 the same events read far weaker and invert at the 60-row horizon. The fwd chips below aggregate those stored forward excesses per comparator."
              }
            />
            {stats.map((s) => (
              <Tooltip
                key={`${s.stem}_${s.h}`}
                title={`Forward cumulative 中小盘-vs-${s.stem === "large" ? largeLabel : marketPinnedLabel} excess over the next ${s.h} trading rows after a crowd event (crowd pct ≥ 0.80), mean over the realized events; win rate = share positive. Columns back-fill as the horizon realizes. Stored columns — pinned comparators, independent of the picked broad leg.`}
              >
                <Chip
                  size="small"
                  label={
                    s.mean == null
                      ? `${s.label} f${s.h} —`
                      : `${s.label} f${s.h} ${fmtPct(s.mean * 100, 2)} · win ${s.winRate != null ? Math.round(s.winRate * 100) : "—"}% · n=${s.n}`
                  }
                  sx={{ fontSize: "0.72rem", height: 20 }}
                />
              </Tooltip>
            ))}
          </Box>
        }
        footer={
          // The large-cap crowd gauge as a TABLE OF THE STATS (2026-12-17,
          // user-directed "replace large-cap crowd gauge with a table of
          // the stats") — today's reading + the trailing-5y event
          // bookkeeping, derived from the stored gauge columns.
          <Box sx={{ mt: 0.75, width: "100%" }}>
            <Box sx={{ display: "flex", alignItems: "baseline", gap: 1, flexWrap: "wrap", mb: 0.25 }}>
              <Box sx={{ display: "inline-flex", alignItems: "center", gap: 0.5 }}>
                <Typography variant="caption" sx={{ fontWeight: 700, fontSize: "0.8rem" }}>
                  large-cap crowd
                </Typography>
                <InfoMark
                  title="large-cap crowd"
                  description={
                    "The 沪深300 pool's crowdedness_score_ma5 (the online smoothing layer of analysis.market_crowdedness) with its trailing-1260-row (5-year) percentile rank. The rotation study's trigger: the pool is CROWDED at rank >= 0.80 — an event period. The table reads today's state and counts the trailing-5y event periods off the stored gauge columns."
                  }
                />
              </Box>
              <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.75rem" }}>
                沪深300 pool crowdedness_score_ma5 · trailing-1260-row pct rank (events = ≥ 0.80)
              </Typography>
            </Box>
            <KeyValueTable
              rows={[
                {
                  label: "score_ma5",
                  value: crowd.score != null ? crowd.score.toFixed(3) : "—",
                },
                {
                  label: "percentile",
                  value:
                    crowd.pct != null
                      ? `${Math.round(crowd.pct * 100)}th · trailing 1260`
                      : "—",
                },
                {
                  label: "state",
                  value:
                    crowd.on == null
                      ? "—"
                      : crowd.on
                        ? `event ON${lastRun ? ` · day ${lastRun.days}` : ""}`
                        : lastRun
                          ? `off · last ended ${lastRun.end}`
                          : "off",
                },
                {
                  label: "events (5y)",
                  value: `${crowd.runs.length} periods · ${crowd.eventDays} days (${Math.round((crowd.eventDays / Math.max(1, crowd.windowDays)) * 100)}%)`,
                },
                {
                  label: "last event",
                  value: lastRun
                    ? `${lastRun.start} .. ${lastRun.end} (${lastRun.days}d)`
                    : "—",
                },
              ]}
            />
          </Box>
        }
      />
      {data && (
        <SmallCapCrowdShock
          shock={data.shock}
          rows={rows}
          largeLabel={largeLabel}
          // The shock card reads ONLY the stored study columns (vs the
          // pinned 上证指数) — its labels never follow the picked leg.
          marketLabel={marketPinnedLabel}
          group={group}
          onChartReady={chartOnReady}
          broadcastEvents={broadcastEvents}
          dataZoomEvents={ticks.onEvents.datazoom}
        />
      )}
    </div>
  );
}
