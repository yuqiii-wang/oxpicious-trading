/**
 * Trending Topics — the IMPLICATIONS reader (text.news_topics): what a
 * trending day implied for the underlying's close TREND. One topic's
 * trending days (events.sql — presence rows at or above a minimum rung,
 * each with the close's position inside its rolling 20/60/120/252-day
 * ranges, analysis.mov_ave_high_low) set on the underlying's CLOSE CURVE
 * (series.sql) into EVENT-ALIGNED paths.
 *
 * THE REBASE (user-directed 2026-12-14 "based on T0 date to the close
 * curve itself, not daily changes"): a path value at offset o is the
 * curve's own close on the offset day over its close on the TRENDING
 * DAY, ×100 — read straight off the curve's levels. It is never a chain
 * of daily changes: a chain bridges a missing bar with a wrong level and
 * accumulates rounding over 250 multiplications. A composite or the
 * market index is one curve; a fallback-basis industry (no composite) is
 * the mean of its mapped securities' curves, each rebased to 100 on the
 * trending day first. The curve keeps its OWN span — to the underlying's
 * latest close, past the panel's last day — so a forward window is never
 * cut at the panel. The ALL-DAYS baseline is the same rebasing anchored
 * at every measured day (the topic's presence days) — the no-trending
 * reference the event paths read against.
 *
 * WHY PATHS AND NOT A FORECAST (the 2026-12-14 studies): a trending day
 * tracks the SIZE of its same-day move, and its forward drift reads only
 * against the security's own trend — no reliable excess either way
 * (burst excess −1.19% [−2.89, +0.48] over the next 20 days,
 * history-wide). The response carries the four horizons' means / medians
 * / hit rates and the excess beside them; the page renders paths, never
 * a signal.
 *
 * The alignment is presentation-scale arithmetic over the fetched rows
 * (the topic-scoped block costs a few thousand rows — one pass per
 * anchor); the SQL keeps the joins — the underlying resolution
 * (./underlying.ts) and the range positions. Both views ride the page's
 * existing LRU cache. The same curve also rides the response as the
 * underlying's own close TREND (`trend`, user-directed 2026-12-14 "in
 * price path around its strong days should add a code trend curve by
 * close price") — the page draws it under the event-aligned paths, the
 * trending days dotted on it.
 */
import type { Request } from "express";
import type { QueryResultRow } from "pg";
import { formatDate, toNum } from "@api/lib/db";
import { HttpError } from "@api/lib/http";
import { querySqlView, sqlFrag } from "@api/lib/sql-views";
import { LABEL_CODE } from "@api/services/infra/label-codes.js";
import type {
  NewsTopicBasis,
  NewsTopicHorizonStat,
  NewsTopicImplicationEvent,
  NewsTopicImplicationsResponse,
  NewsTopicTrend,
} from "@shared/types";
import {
  MARKET_INDEX_CODE,
  NEWS_TOPIC_KIND,
  NEWS_TREND_LEVEL,
  newsTopicCtes,
  parseTopicRef,
} from "./underlying.js";
import { topicName } from "./evidence.js";

const VIEW_ROOT = "data_viz/api/services/text/news-topics/implications/";

/** The forward horizons the read carries — the mov_ave_high_low windows
 *  (the study's 20/60/120/252-day forward windows). */
export const IMPLICATION_HORIZONS = [20, 60, 120, 252] as const;

/** The run-up shown before each trending day — the read's ONE lookback
 *  (user-directed 2026-12-14 "by default use lookback 60d, remove the
 *  lookback filter": the page's 20d / 60d pick is gone; 60 trading days
 *  covers the quarter of trend leading into a trending day). */
export const IMPLICATION_LOOKBACK = 60;

/** Individual episodes sent to the page — the most recent N; the
 *  average, the baseline and the stats always span EVERY event. */
const EPISODE_CAP = 40;

function parseImpMinLevel(raw: string | undefined): number {
  if (raw == null || raw === "") return NEWS_TREND_LEVEL.burst;
  const level = Number(raw);
  const levels = Object.values(NEWS_TREND_LEVEL) as number[];
  if (!Number.isInteger(level) || !levels.includes(level)) {
    throw HttpError.invalidParam(
      "min_level", "must be a 'news_trend_level' code (0..3)");
  }
  return level;
}

interface DbEventRow extends QueryResultRow {
  date: Date | string;
  n_articles: number | string;
  base_articles: number | string | null;
  z: number | string | null;
  share: number | string | null;
  trend_level: number | string;
  streak_days: number | string;
  n_up_articles: number | string | null;
  n_dn_articles: number | string | null;
  range_pos_20d: number | string | null;
  range_pos_60d: number | string | null;
  range_pos_120d: number | string | null;
  range_pos_252d: number | string | null;
}

/** One bar of one underlying close curve (series.sql). `measured` marks
 *  the days the topic holds a presence row for. */
interface DbCurveRow extends QueryResultRow {
  curve_key: string;
  date: Date | string;
  close: number | string;
  basis: string | null;
  measured: boolean | null;
}

const BASES: ReadonlySet<string> = new Set<NewsTopicBasis>([
  "composite", "mapped_index", "mapped_etf", "market",
]);

/** The underlying's close curves on ONE trading-day axis: `axis[i]` is
 *  the day, `values[c][i]` curve c's close on it (NaN where that curve
 *  has no bar), `measured[i]` whether the topic holds a presence row for
 *  the day (the baseline anchors on those — the curve itself keeps its
 *  own span). Built once; the rebasing reads it by index. */
class CloseCurves {
  readonly axis: string[] = [];
  readonly measured: Uint8Array;
  readonly basis: NewsTopicBasis | null;
  private readonly index = new Map<string, number>();
  private readonly curves: Float64Array[] = [];

  constructor(rows: DbCurveRow[]) {
    // rows arrive per curve, each ascending — the shared axis is the
    // sorted union of every curve's days
    const byCurve = new Map<string, Map<string, number>>();
    const measuredDays = new Set<string>();
    let basisRaw: string | null = null;
    for (const row of rows) {
      const close = toNum(row.close);
      if (close == null) continue;
      const date = formatDate(row.date);
      let byDate = byCurve.get(row.curve_key);
      if (byDate == null) {
        byDate = new Map<string, number>();
        byCurve.set(row.curve_key, byDate);
      }
      byDate.set(date, close);
      if (row.measured === true) measuredDays.add(date);
      basisRaw ??= row.basis;
    }
    this.axis = [...new Set(
      [...byCurve.values()].flatMap((byDate) => [...byDate.keys()]),
    )].sort();
    this.measured = new Uint8Array(this.axis.length);
    this.axis.forEach((date, i) => {
      this.index.set(date, i);
      if (measuredDays.has(date)) this.measured[i] = 1;
    });
    for (const byDate of byCurve.values()) {
      const values = new Float64Array(this.axis.length).fill(NaN);
      for (const [date, close] of byDate) {
        const i = this.index.get(date);
        if (i != null) values[i] = close;
      }
      this.curves.push(values);
    }
    this.basis = basisRaw != null && BASES.has(basisRaw)
      ? (basisRaw as NewsTopicBasis)
      : null;
  }

  get length(): number {
    return this.axis.length;
  }

  /** The axis slot of a trading day (undefined = the underlying has no
   *  close on it). */
  slot(date: string): number | undefined {
    return this.index.get(date);
  }

  /** The curve(s) rebased on the day at `from` — 100 there: the mean
   *  over the curves holding both bars of 100 × close(to) / close(from);
   *  null when none does. */
  rebased(from: number, to: number): number | null {
    let sum = 0;
    let count = 0;
    for (const values of this.curves) {
      const base = values[from];
      const close = values[to];
      if (Number.isNaN(base) || base <= 0 || Number.isNaN(close) || close <= 0) {
        continue;
      }
      sum += (100 * close) / base;
      count += 1;
    }
    return count === 0 ? null : sum / count;
  }

  /** The underlying's own trend BY CLOSE — the response's code-trend
   *  curve (the page's lower panel under the event-aligned paths), from
   *  the topic's first measured day to the underlying's latest close (the
   *  lead-in year the earliest anchors' lookback reads stays off it). One
   *  curve is its close as it is; several (a mapped-fallback industry) are
   *  the mean of each curve's close over its own close on the trend's
   *  FIRST day × 100 — the paths' equal weight on one common level (the
   *  trend opens at 100), since the mapped securities price on different
   *  scales. */
  trend(): NewsTopicTrend {
    const first = this.measured.findIndex((m) => m === 1);
    const start = first < 0 ? 0 : first;
    const rebased = this.curves.length > 1;
    // each curve's level base: its first close on or after the trend's
    // first day (a curve that starts later keeps out of the mean until
    // it prices, then enters at 100 × its own first close)
    const base = this.curves.map((values) => {
      for (let i = start; i < values.length; i++) {
        const v = values[i];
        if (!Number.isNaN(v) && v > 0) return v;
      }
      return NaN;
    });
    const dates = this.axis.slice(start);
    const close: Array<number | null> = dates.map((_, i) => {
      const at = start + i;
      let sum = 0;
      let count = 0;
      this.curves.forEach((values, c) => {
        const v = values[at];
        if (Number.isNaN(v) || v <= 0 || Number.isNaN(base[c])) return;
        sum += rebased ? (100 * v) / base[c] : v;
        count += 1;
      });
      return count === 0 ? null : Math.round((sum / count) * 1e4) / 1e4;
    });
    return { dates, close, n_curves: this.curves.length, rebased };
  }
}

/** GET /api/text/news-topics/implications?topic_kind=&industry_id=|
 *  category_code=&min_level=2 — one topic's trending days aligned into
 *  rebased close paths (100 on the day) over −60 … +252 trading days,
 *  with the all-days baseline, the per-horizon forward-return stats, each
 *  day's rolling-range position, and the underlying's own close trend
 *  (`trend` — the paths read off it). */
export async function getNewsTopicImplications(
  req: Request,
): Promise<NewsTopicImplicationsResponse> {
  const ref = parseTopicRef(req);
  const q = req.query;
  const minLevel = parseImpMinLevel(
    typeof q.min_level === "string" ? q.min_level : undefined);
  const lookback = IMPLICATION_LOOKBACK;
  const maxOffset = IMPLICATION_HORIZONS[IMPLICATION_HORIZONS.length - 1];

  const [dbEvents, dbSeries, label] = await Promise.all([
    querySqlView<DbEventRow>(VIEW_ROOT + "events", {
      ctes: sqlFrag(newsTopicCtes({ topicScope: true })),
      topic_kind: ref.topic_kind,
      topic_key: ref.topic_key,
      min_level: minLevel,
      kind_industry: NEWS_TOPIC_KIND.industry,
      kind_market: NEWS_TOPIC_KIND.market_state,
      kind_theme: NEWS_TOPIC_KIND.theme,
      sec_type_industry: LABEL_CODE.sec_type.industry,
      sec_type_index: LABEL_CODE.sec_type.index,
      market_code: MARKET_INDEX_CODE,
    }),
    querySqlView<DbCurveRow>(VIEW_ROOT + "series", {
      ctes: sqlFrag(newsTopicCtes({ topicScope: true })),
      topic_kind: ref.topic_kind,
      topic_key: ref.topic_key,
      kind_industry: NEWS_TOPIC_KIND.industry,
      kind_market: NEWS_TOPIC_KIND.market_state,
      kind_theme: NEWS_TOPIC_KIND.theme,
      market_code: MARKET_INDEX_CODE,
    }),
    topicName(ref),
  ]);

  const curves = new CloseCurves(dbSeries);
  const n = curves.length;
  const last = n - 1;
  const lastDate = n > 0 ? curves.axis[n - 1] : null;

  const width = lookback + 1 + maxOffset;
  const offsets: number[] = [];
  for (let o = -lookback; o <= maxOffset; o++) offsets.push(o);

  // The 5y lookback cap (2026-12-15): the event / baseline statistics
  // pool only the measured days of the ledger's TRAILING 5 years (was
  // every measured day of the ledger).
  const cutoff = lastDate
    ? new Date(Date.parse(lastDate) - 1826 * 86_400_000)
        .toISOString().slice(0, 10)
    : null;
  const inPool = (date: string): boolean => cutoff == null || date >= cutoff;

  // ---- event paths ------------------------------------------------------
  const events: NewsTopicImplicationEvent[] = [];
  const sumAt = new Array<number>(width).fill(0);
  const nAt = new Array<number>(width).fill(0);
  const episodePaths: Array<{ date: string; values: Array<number | null> }> = [];
  // per-horizon forward returns of the events (for the stats)
  const eventFwd: Array<Array<number | null>> = IMPLICATION_HORIZONS
    .map(() => []);

  for (const row of dbEvents) {
    const date = formatDate(row.date);
    if (!inPool(date)) continue;
    const idx = curves.slot(date);
    // the underlying holds no close on the trending day — no level to
    // rebase on
    if (idx == null || curves.rebased(idx, idx) == null) continue;
    const values: Array<number | null> = new Array(width).fill(null);
    values[lookback] = 100; // offset 0 = the trending day
    for (let o = 1; o <= maxOffset && idx + o <= last; o++) {
      values[o + lookback] = curves.rebased(idx, idx + o);
    }
    for (let o = -1; o >= -lookback && idx + o >= 0; o--) {
      values[o + lookback] = curves.rebased(idx, idx + o);
    }
    for (let s = 0; s < width; s++) {
      const v = values[s];
      if (v != null) { sumAt[s] += v; nAt[s] += 1; }
    }
    const fwd = IMPLICATION_HORIZONS.map((h) => {
      const path = idx + h <= last ? curves.rebased(idx, idx + h) : null;
      return path == null ? null : path / 100 - 1;
    });
    IMPLICATION_HORIZONS.forEach((_, h) => {
      const forward = fwd[h];
      if (forward != null) eventFwd[h].push(forward);
    });
    events.push({
      date,
      n_articles: toNum(row.n_articles) ?? 0,
      base_articles: toNum(row.base_articles),
      z: toNum(row.z),
      trend_level: toNum(row.trend_level) ?? 0,
      streak_days: toNum(row.streak_days) ?? 0,
      n_up_articles: toNum(row.n_up_articles),
      n_dn_articles: toNum(row.n_dn_articles),
      range_pos_20d: toNum(row.range_pos_20d),
      range_pos_60d: toNum(row.range_pos_60d),
      range_pos_120d: toNum(row.range_pos_120d),
      range_pos_252d: toNum(row.range_pos_252d),
      fwd_20d: fwd[0],
      fwd_60d: fwd[1],
      fwd_120d: fwd[2],
      fwd_252d: fwd[3],
    });
    episodePaths.push({ date, values });
  }

  // ---- the all-days baseline: the same rebasing anchored at every
  //      MEASURED day (the topic's presence days on the curve — an
  //      era-matched population), each anchor reading the whole curve --
  const baseSum = new Array<number>(width).fill(0);
  const baseN = new Array<number>(width).fill(0);
  for (let i = 0; i < n; i++) {
    if (curves.measured[i] === 0 || !inPool(curves.axis[i])) continue;
    baseSum[lookback] += 100;
    baseN[lookback] += 1;
    for (let o = 1; o <= maxOffset && i + o <= last; o++) {
      const v = curves.rebased(i, i + o);
      if (v != null) { baseSum[o + lookback] += v; baseN[o + lookback] += 1; }
    }
    for (let o = -1; o >= -lookback && i + o >= 0; o--) {
      const v = curves.rebased(i, i + o);
      if (v != null) { baseSum[o + lookback] += v; baseN[o + lookback] += 1; }
    }
  }

  const meanOf = (xs: number[]): number | null =>
    xs.length === 0 ? null : xs.reduce((a, b) => a + b, 0) / xs.length;
  const medianOf = (xs: number[]): number | null => {
    if (xs.length === 0) return null;
    const s = [...xs].sort((a, b) => a - b);
    const mid = s.length >> 1;
    return s.length % 2 === 1 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
  };
  const hitUp = (xs: number[]): number | null => {
    if (xs.length === 0) return null;
    const up = xs.reduce((a, v) => a + (v > 0 ? 1 : 0), 0);
    return 100 * up / xs.length;
  };

  const baseline = baseSum.map((s, i) => (baseN[i] === 0 ? null : s / baseN[i]));
  const stats: NewsTopicHorizonStat[] = IMPLICATION_HORIZONS.map((h, hi) => {
    const ev = eventFwd[hi];
    const baseFwd: number[] = [];
    for (let i = 0; i + h <= last; i++) {
      if (curves.measured[i] === 0 || !inPool(curves.axis[i])) continue;
      const path = curves.rebased(i, i + h);
      if (path != null) baseFwd.push(path / 100 - 1);
    }
    const meanEvent = meanOf(ev);
    const meanBase = meanOf(baseFwd);
    return {
      horizon: h,
      n_events: ev.length,
      n_baseline: baseFwd.length,
      mean_event_ret: meanEvent,
      median_event_ret: medianOf(ev),
      hit_up_event: hitUp(ev),
      mean_baseline_ret: meanBase,
      hit_up_baseline: hitUp(baseFwd),
      excess: meanEvent != null && meanBase != null ? meanEvent - meanBase : null,
    };
  });

  return {
    topic_kind: ref.topic_kind,
    industry_id: ref.industry_id,
    category_code: ref.category_code,
    label,
    underlying_basis: curves.basis,
    lookback,
    horizons: [...IMPLICATION_HORIZONS],
    last_date: lastDate,
    events,
    offsets,
    average: sumAt.map((s, i) => (nAt[i] === 0 ? null : s / nAt[i])),
    baseline,
    n_at_offset: nAt,
    episodes: episodePaths.slice(-EPISODE_CAP),
    stats,
    trend: curves.trend(),
  };
}
