/**
 * MA-Spread OHLC extras groups — the "ohlc" group (the FULL 7-window
 * rolling-extrema pivot from analysis.mov_ave_spreads_roof_and_floor_lines,
 * feeding the panel's Roof/Floor Trendlines row) and the "gaps" group (the
 * daily OHLC gap anatomy + pattern block).
 * Split out of the former monolithic mov-ave-spreads.ts.
 */
import { formatDate, toNum } from "@api/lib/db";
import type { QueryResultRow } from "pg";
import type {
  MovAveSpreadOhlcGapDay,
  MovAveSpreadOhlcRow,
} from "@shared/types";

/** One row of the "ohlc" extras group: the full 7-window rolling extrema
 *  (anchors + dates + line slopes + change/days since the last extreme
 *  + the read-time gap_low/gap_high columns the Gaps row's bottom plot
 *  reads) from analysis.mov_ave_spreads_roof_and_floor_lines, pivoted
 *  back to the per-window names MovAveSpreadOhlcRow carries. */
export interface DbExtremaRow extends QueryResultRow {
  date: Date | string;
  [column: string]: unknown;
}

/** The "ohlc" group's query: the FULL 7-window extrema pivot driven off
 *  the detail rows' dates (index-aligned with the chart response). The
 *  SELECT lives in the sql view
 *  data_viz/api/services/analysis/mov-ave-spreads/ohlc-extras/extrema_pivot
 *  (the ohlc-pivot CTE/SELECT fragments passed as fragment args by
 *  extras.ts). */

/** Map one DB extrema row to a top-level ohlc row (all 7 windows).
 *  Used to build the "ohlc" extras group — ONE copy per date shared by all
 *  pair series (instead of fanning the extrema out into every pair's rows,
 *  which would multiply the payload by the pair count). */
export function toOhlcExtremaRow(r: DbExtremaRow): MovAveSpreadOhlcRow {
  const d = (v: unknown): string | null =>
    v != null ? formatDate(v) : null;
  return {
    date: formatDate(r.date),
    open_60d: toNum(r.open_60d),
    high_60d: toNum(r.high_60d),
    high_date_60d: d(r.high_date_60d),
    high_2nd_60d: toNum(r.high_2nd_60d),
    high_2nd_date_60d: d(r.high_2nd_date_60d),
    low_60d: toNum(r.low_60d),
    low_date_60d: d(r.low_date_60d),
    low_2nd_60d: toNum(r.low_2nd_60d),
    low_2nd_date_60d: d(r.low_2nd_date_60d),
    open_120d: toNum(r.open_120d),
    high_120d: toNum(r.high_120d),
    high_date_120d: d(r.high_date_120d),
    high_2nd_120d: toNum(r.high_2nd_120d),
    high_2nd_date_120d: d(r.high_2nd_date_120d),
    low_120d: toNum(r.low_120d),
    low_date_120d: d(r.low_date_120d),
    low_2nd_120d: toNum(r.low_2nd_120d),
    low_2nd_date_120d: d(r.low_2nd_date_120d),
    open_252d: toNum(r.open_252d),
    high_252d: toNum(r.high_252d),
    high_date_252d: d(r.high_date_252d),
    high_2nd_252d: toNum(r.high_2nd_252d),
    high_2nd_date_252d: d(r.high_2nd_date_252d),
    low_252d: toNum(r.low_252d),
    low_date_252d: d(r.low_date_252d),
    low_2nd_252d: toNum(r.low_2nd_252d),
    low_2nd_date_252d: d(r.low_2nd_date_252d),
    open_504d: toNum(r.open_504d),
    high_504d: toNum(r.high_504d),
    high_date_504d: d(r.high_date_504d),
    high_2nd_504d: toNum(r.high_2nd_504d),
    high_2nd_date_504d: d(r.high_2nd_date_504d),
    low_504d: toNum(r.low_504d),
    low_date_504d: d(r.low_date_504d),
    low_2nd_504d: toNum(r.low_2nd_504d),
    low_2nd_date_504d: d(r.low_2nd_date_504d),
    open_756d: toNum(r.open_756d),
    high_756d: toNum(r.high_756d),
    high_date_756d: d(r.high_date_756d),
    high_2nd_756d: toNum(r.high_2nd_756d),
    high_2nd_date_756d: d(r.high_2nd_date_756d),
    low_756d: toNum(r.low_756d),
    low_date_756d: d(r.low_date_756d),
    low_2nd_756d: toNum(r.low_2nd_756d),
    low_2nd_date_756d: d(r.low_2nd_date_756d),
    open_1260d: toNum(r.open_1260d),
    high_1260d: toNum(r.high_1260d),
    high_date_1260d: d(r.high_date_1260d),
    high_2nd_1260d: toNum(r.high_2nd_1260d),
    high_2nd_date_1260d: d(r.high_2nd_date_1260d),
    low_1260d: toNum(r.low_1260d),
    low_date_1260d: d(r.low_date_1260d),
    low_2nd_1260d: toNum(r.low_2nd_1260d),
    low_2nd_date_1260d: d(r.low_2nd_date_1260d),
    high_line_slope_60d: toNum(r.high_line_slope_60d),
    low_line_slope_60d: toNum(r.low_line_slope_60d),
    high_line_slope_120d: toNum(r.high_line_slope_120d),
    low_line_slope_120d: toNum(r.low_line_slope_120d),
    high_line_slope_252d: toNum(r.high_line_slope_252d),
    low_line_slope_252d: toNum(r.low_line_slope_252d),
    high_line_slope_504d: toNum(r.high_line_slope_504d),
    low_line_slope_504d: toNum(r.low_line_slope_504d),
    high_line_slope_756d: toNum(r.high_line_slope_756d),
    low_line_slope_756d: toNum(r.low_line_slope_756d),
    high_line_slope_1260d: toNum(r.high_line_slope_1260d),
    low_line_slope_1260d: toNum(r.low_line_slope_1260d),
    change_since_last_high_60d: toNum(r.change_since_last_high_60d),
    days_since_last_high_60d: toNum(r.days_since_last_high_60d),
    change_since_last_low_60d: toNum(r.change_since_last_low_60d),
    days_since_last_low_60d: toNum(r.days_since_last_low_60d),
    change_since_last_high_120d: toNum(r.change_since_last_high_120d),
    days_since_last_high_120d: toNum(r.days_since_last_high_120d),
    change_since_last_low_120d: toNum(r.change_since_last_low_120d),
    days_since_last_low_120d: toNum(r.days_since_last_low_120d),
    change_since_last_high_252d: toNum(r.change_since_last_high_252d),
    days_since_last_high_252d: toNum(r.days_since_last_high_252d),
    change_since_last_low_252d: toNum(r.change_since_last_low_252d),
    days_since_last_low_252d: toNum(r.days_since_last_low_252d),
    change_since_last_high_504d: toNum(r.change_since_last_high_504d),
    days_since_last_high_504d: toNum(r.days_since_last_high_504d),
    change_since_last_low_504d: toNum(r.change_since_last_low_504d),
    days_since_last_low_504d: toNum(r.days_since_last_low_504d),
    change_since_last_high_756d: toNum(r.change_since_last_high_756d),
    days_since_last_high_756d: toNum(r.days_since_last_high_756d),
    change_since_last_low_756d: toNum(r.change_since_last_low_756d),
    days_since_last_low_756d: toNum(r.days_since_last_low_756d),
    change_since_last_high_1260d: toNum(r.change_since_last_high_1260d),
    days_since_last_high_1260d: toNum(r.days_since_last_high_1260d),
    change_since_last_low_1260d: toNum(r.change_since_last_low_1260d),
    days_since_last_low_1260d: toNum(r.days_since_last_low_1260d),
    rise_60d: toNum(r.rise_60d),
    rise_slope_60d: toNum(r.rise_slope_60d),
    fall_60d: toNum(r.fall_60d),
    fall_slope_60d: toNum(r.fall_slope_60d),
    rise_120d: toNum(r.rise_120d),
    rise_slope_120d: toNum(r.rise_slope_120d),
    fall_120d: toNum(r.fall_120d),
    fall_slope_120d: toNum(r.fall_slope_120d),
    rise_252d: toNum(r.rise_252d),
    rise_slope_252d: toNum(r.rise_slope_252d),
    fall_252d: toNum(r.fall_252d),
    fall_slope_252d: toNum(r.fall_slope_252d),
    rise_504d: toNum(r.rise_504d),
    rise_slope_504d: toNum(r.rise_slope_504d),
    fall_504d: toNum(r.fall_504d),
    fall_slope_504d: toNum(r.fall_slope_504d),
    rise_756d: toNum(r.rise_756d),
    rise_slope_756d: toNum(r.rise_slope_756d),
    fall_756d: toNum(r.fall_756d),
    fall_slope_756d: toNum(r.fall_slope_756d),
    rise_1260d: toNum(r.rise_1260d),
    rise_slope_1260d: toNum(r.rise_slope_1260d),
    fall_1260d: toNum(r.fall_1260d),
    fall_slope_1260d: toNum(r.fall_slope_1260d),
    gap_low_60d: toNum(r.gap_low_60d),
    gap_high_60d: toNum(r.gap_high_60d),
    gap_low_120d: toNum(r.gap_low_120d),
    gap_high_120d: toNum(r.gap_high_120d),
    gap_low_252d: toNum(r.gap_low_252d),
    gap_high_252d: toNum(r.gap_high_252d),
    gap_low_504d: toNum(r.gap_low_504d),
    gap_high_504d: toNum(r.gap_high_504d),
    gap_low_756d: toNum(r.gap_low_756d),
    gap_high_756d: toNum(r.gap_high_756d),
    gap_low_1260d: toNum(r.gap_low_1260d),
    gap_high_1260d: toNum(r.gap_high_1260d),
  };
}

/** One analysis.mov_ave_spreads_detail_ohlc_gaps row as pg hands it
 *  over (boolean flags arrive as real bools; int8/numeric through ::float8). */
export interface DbOhlcGapRow {
  date: Date | string;
  gap_open: number | null;
  intra: number | null;
  uw: number | null;
  lw: number | null;
  uw_top10: boolean | null;
  lw_top10: boolean | null;
  pattern: string | null;
}

/** The "gaps" group's query: one (sec_type, code)'s daily OHLC gap
 *  anatomy + pattern block (analysis.mov_ave_spreads_detail_ohlc_gaps — PK
 *  (code, sec_type, date) on HASH(code) partitions; estimated rows are
 *  excluded at build time). Serves the Top-10% OHLC Days group. The SELECT
 *  lives in the sql view
 *  data_viz/api/services/analysis/mov-ave-spreads/ohlc-extras/gaps. */

/** DB row → API shape (fraction legs to num, booleans as-is, dates
 *  ISO-formatted). */
export function toOhlcGapDay(r: DbOhlcGapRow): MovAveSpreadOhlcGapDay {
  return {
    date: formatDate(r.date),
    gap_open: toNum(r.gap_open),
    intra: toNum(r.intra),
    uw: toNum(r.uw),
    lw: toNum(r.lw),
    uw_top10: r.uw_top10 === true,
    lw_top10: r.lw_top10 === true,
    pattern: r.pattern ?? null,
  };
}
