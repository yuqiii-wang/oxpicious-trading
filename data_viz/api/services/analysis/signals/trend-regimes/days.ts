/**
 * Trends & Regimes day rows — the UNDERLYING day states of the page's
 * rules, read straight off the owning pipelines' stores (IMPORTED, never
 * recomputed; 2026-12-14 user-directed "both have existing data in DB,
 * import them as the underlying to display, no duplicate computation"),
 * plus the folds the page states off them.
 *
 * ONE READER PER trend-regime sub type — each names its underlying
 * store's sql view and normalizes the rows to the one day shape {date,
 * state, evidence} (the state DECODED here at the API boundary through
 * static.label_dim; the evidence values in the rule document's
 * evidence-column order):
 *   trend     — analysis.trend_days.trend (no companion columns);
 *   regime    — stats.market_regimes.regime + vol_z / amt_z;
 *   alignment — analysis.mov_ave_spreads_detail.alignment_state + its score.
 *
 * The folds (pure row mapping — nothing measured): contiguous same-state
 * RUNS (the history below the chart), each state's SHARE of the days, and
 * the latest day's state with the rows it has held.
 *
 * Views: sql_views/data_viz/api/services/analysis/signals/trend-regimes/
 * series/{trend, regime, alignment}.
 */
import { formatDate, toNum } from "@api/lib/db";
import { querySqlView, sqlFrag } from "@api/lib/sql-views";
import { labelDecodeSql } from "@api/services/infra/label-codes";
import type { QueryResultRow } from "pg";
import type {
  TrendRegimesLatest,
  TrendRegimesStateRun,
  TrendRegimesStateShare,
} from "@shared/types";
import type { TrendRegimesSecKey } from "./_key.js";

const VIEW_ROOT =
  "data_viz/api/services/analysis/signals/trend-regimes/series/";

/** One day of a rule's underlying, normalized across the three stores. */
export interface TrendRegimesDay {
  date: string;
  /** The day's state label (decoded); null = the underlying's NULL state
   *  (the alignment's insufficient MA history). */
  state: string | null;
  /** The companion evidence values in the rule document's evidence-column
   *  order (empty for the trend store). */
  evidence: Array<number | null>;
}

interface DbTrendRow extends QueryResultRow {
  date: string | Date;
  trend_label: string | null;
}

interface DbRegimeRow extends QueryResultRow {
  date: string | Date;
  regime_label: string | null;
  vol_z: string | number | null;
  amt_z: string | number | null;
}

interface DbAlignmentRow extends QueryResultRow {
  date: string | Date;
  alignment_state_label: string | null;
  alignment_score: string | number | null;
}

interface DayReader {
  /** The security's day rows of one underlying store, oldest first. */
  read(key: TrendRegimesSecKey): Promise<TrendRegimesDay[]>;
}

/** The per-sub-type day readers — keyed by the static.label_dim
 *  'trend_regime_sub_type' label (the rules' trend_regime_sub_type). A
 *  sub type with no entry here is a rule whose store the API does not
 *  serve yet: readDays answers no rows for it (the page reads "no
 *  underlying rows"), never a page error. */
export const DAY_READERS: Readonly<Record<string, DayReader>> = {
  trend: {
    read: async (key) =>
      (await querySqlView<DbTrendRow>(`${VIEW_ROOT}trend`, {
        sec_type: key.secTypeCode,
        codes: key.codes,
        trend_decode: sqlFrag(labelDecodeSql("trend", "t.trend")),
      })).map((r) => ({
        date: formatDate(r.date),
        state: r.trend_label ?? null,
        evidence: [],
      })),
  },
  regime: {
    read: async (key) =>
      (await querySqlView<DbRegimeRow>(`${VIEW_ROOT}regime`, {
        sec_type: key.secTypeCode,
        codes: key.codes,
        regime_decode: sqlFrag(labelDecodeSql("regime", "g.regime")),
      })).map((r) => ({
        date: formatDate(r.date),
        state: r.regime_label ?? null,
        evidence: [toNum(r.vol_z), toNum(r.amt_z)],
      })),
  },
  alignment: {
    read: async (key) =>
      (await querySqlView<DbAlignmentRow>(`${VIEW_ROOT}alignment`, {
        sec_type: key.secTypeCode,
        codes: key.codes,
        alignment_decode: sqlFrag(
          labelDecodeSql("ma_alignment", "s.alignment_state"),
        ),
      })).map((r) => ({
        date: formatDate(r.date),
        state: r.alignment_state_label ?? null,
        evidence: [toNum(r.alignment_score)],
      })),
  },
};

const NO_DAYS: TrendRegimesDay[] = [];

/** The security's day rows of one rule's underlying store (oldest first);
 *  no rows for a sub type the API does not serve or a security the store
 *  does not cover. */
export async function readDays(
  key: TrendRegimesSecKey,
  trendRegimeSubType: string,
): Promise<TrendRegimesDay[]> {
  const reader: DayReader | undefined = DAY_READERS[trendRegimeSubType];
  if (reader === undefined) {
    console.warn(
      `[signals/trend-regimes] no day reader for trend-regime sub type ` +
        `'${trendRegimeSubType}' — reading no underlying rows`,
    );
    return NO_DAYS;
  }
  return reader.read(key);
}

/** The contiguous same-state RUNS of a day series — consecutive rows
 *  holding one state (the trend-spans gaps-and-islands semantics: a
 *  calendar gap between two rows does not break a run) — NEWEST first.
 *  The runs carry no duration-audit reading here (pct / z null, no
 *  top-20 flag): the audit fold (duration.ts) annotates them. */
export function stateRuns(
  days: readonly TrendRegimesDay[],
): TrendRegimesStateRun[] {
  const out: TrendRegimesStateRun[] = [];
  for (let i = days.length - 1; i >= 0; i--) {
    const d = days[i];
    const prev = out[out.length - 1];
    if (prev !== undefined && prev.state === d.state) {
      prev.start_date = d.date;
      prev.days += 1;
    } else {
      out.push({
        state: d.state,
        start_date: d.date,
        end_date: d.date,
        days: 1,
        pct: null,
        z: null,
        top20: false,
      });
    }
  }
  return out;
}

/** Each state's days and share of the CLASSIFIED days (a NULL state is no
 *  state — it stays out of both the count and the denominator), in the
 *  given state order; a state with no day reads 0. */
export function stateShares(
  days: readonly TrendRegimesDay[],
  stateOrder: readonly string[],
): TrendRegimesStateShare[] {
  const count = new Map<string, number>();
  let total = 0;
  for (const d of days) {
    if (d.state === null) continue;
    count.set(d.state, (count.get(d.state) ?? 0) + 1);
    total += 1;
  }
  return stateOrder.map((state) => {
    const n = count.get(state) ?? 0;
    return { state, days: n, share: total > 0 ? n / total : 0 };
  });
}

/** The latest day's state and the rows it has held (the current run's
 *  length); null when the store holds no row for the security. */
export function latestState(
  days: readonly TrendRegimesDay[],
  runs: readonly TrendRegimesStateRun[] = stateRuns(days),
): TrendRegimesLatest | null {
  const last = days[days.length - 1];
  if (last === undefined) return null;
  return {
    date: last.date,
    state: last.state,
    run_days: runs[0]?.days ?? 1,
  };
}
