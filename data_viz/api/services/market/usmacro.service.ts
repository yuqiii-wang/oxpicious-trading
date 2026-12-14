/**
 * US Macro service — the US Treasury daily par yield curve
 * (stats.v_us_treasury_daily, date-grain), the US equity index daily
 * bars (stats.us_index, (code, date)-grain), and the US overnight rates
 * (stats.v_us_short_rate_daily, date-grain), with date-range filtering
 * pushed down to the database (index-driven WHERE clause).
 *
 * The view joins us_macro_identity + us_treasury so the curve query
 * returns a single row per US banking day with all tenors and the
 * market-standard term spreads. The index bars are the closed
 * four-code set SPX / IXIC / DJI / DXY (DXY = the ICE-formula
 * reconstruction from the basket pairs; RUT deferred — no reachable source).
 * The short-rate view joins us_macro_identity + us_short_rate (SOFR +
 * percentiles + volume, IORB, the SOFR−IORB spread).
 * Term spreads, change/change_pct and sofr_iorb_spread are COMPUTED IN
 * builds.us_macro — never derived here.
 */
import { query, queryRows, toDateParam, formatDate, toNum } from "../../lib/db.js";
import { renderSqlView, sqlFrag } from "../../lib/sql-views.js";
import type { QueryResultRow } from "pg";
import type {
  UsTreasuryDailyRow,
  UsTreasuryDailyResponse,
  UsIndexDailyRow,
  UsIndexDailyResponse,
  UsShortRateDailyRow,
  UsShortRateDailyResponse,
} from "../../../shared/types.js";

export interface UsTreasuryDailyQuery {
  start_date?: string;
  end_date?: string;
}

interface DbUsTreasuryRow extends QueryResultRow {
  date: Date | string;
  us_1m: number | null;
  us_2m: number | null;
  us_3m: number | null;
  us_4m: number | null;
  us_6m: number | null;
  us_1y: number | null;
  us_2y: number | null;
  us_3y: number | null;
  us_5y: number | null;
  us_7y: number | null;
  us_10y: number | null;
  us_20y: number | null;
  us_30y: number | null;
  term_spread_2s10s: number | null;
  term_spread_3m10s: number | null;
}

function transformTreasuryRow(r: DbUsTreasuryRow): UsTreasuryDailyRow {
  return {
    date: formatDate(r.date),
    us_1m: toNum(r.us_1m),
    us_2m: toNum(r.us_2m),
    us_3m: toNum(r.us_3m),
    us_4m: toNum(r.us_4m),
    us_6m: toNum(r.us_6m),
    us_1y: toNum(r.us_1y),
    us_2y: toNum(r.us_2y),
    us_3y: toNum(r.us_3y),
    us_5y: toNum(r.us_5y),
    us_7y: toNum(r.us_7y),
    us_10y: toNum(r.us_10y),
    us_20y: toNum(r.us_20y),
    us_30y: toNum(r.us_30y),
    term_spread_2s10s: toNum(r.term_spread_2s10s),
    term_spread_3m10s: toNum(r.term_spread_3m10s),
  };
}

// Columns selected from v_us_treasury_daily — kept in sync with
// transformTreasuryRow.
const SELECT_COLUMNS = `
  date,
  us_1m, us_2m, us_3m, us_4m, us_6m,
  us_1y, us_2y, us_3y, us_5y, us_7y, us_10y, us_20y, us_30y,
  term_spread_2s10s, term_spread_3m10s
`;

export async function getUsTreasuryDaily(
  query_in: UsTreasuryDailyQuery,
): Promise<UsTreasuryDailyResponse> {
  const params: unknown[] = [];
  const where: string[] = [];
  let i = 1;

  const startDate = toDateParam(query_in.start_date);
  const endDate = toDateParam(query_in.end_date);

  if (startDate) {
    where.push(`date >= $${i++}::date`);
    params.push(startDate);
  }
  if (endDate) {
    where.push(`date <= $${i++}::date`);
    params.push(endDate);
  }

  const whereClause = where.length > 0 ? `WHERE ${where.join(" AND ")}` : "";

  // Fetch sorted rows — the SELECT lives in the sql view
  // data_viz/api/services/usmacro/treasury_daily (select_columns +
  // where_clause are fragment args; the date params stay positional
  // $1/$2 inside the where_clause fragment).
  const { sql } = renderSqlView("data_viz/api/services/usmacro/treasury_daily", {
    select_columns: sqlFrag(SELECT_COLUMNS),
    where_clause: sqlFrag(whereClause),
  });
  const rows = await queryRows<DbUsTreasuryRow>(sql, params);

  if (rows.length === 0) {
    return { dates: [], rows: [], minDate: "", maxDate: "" };
  }

  // Also fetch global min/max dates for the full table (not just filtered)
  // so the frontend can show the complete date range.
  const minMax = await query<{ min_date: Date; max_date: Date }>(
    renderSqlView("data_viz/api/services/usmacro/treasury_date_range").sql,
  );
  const minDate = formatDate(minMax.rows[0]?.min_date);
  const maxDate = formatDate(minMax.rows[0]?.max_date);

  const transformed = rows.map(transformTreasuryRow);
  const dates = transformed.map((r) => r.date);

  return { dates, rows: transformed, minDate, maxDate };
}

// ----------------------------------------------------------------------------
// US index daily bars (stats.us_index — (code, date) LONG grain)
//   The Macro page's US indices/dollar panels' payload (~1.7k dates x 4 codes).
//   code is the closed uppercase symbol set SPX / IXIC / DJI / DXY.
// ----------------------------------------------------------------------------
export interface UsIndexDailyQuery {
  /** One index code (SPX | IXIC | DJI | DXY); omitted → every code. */
  code?: string;
  start_date?: string;
  end_date?: string;
}

interface DbUsIndexRow extends QueryResultRow {
  date: Date | string;
  code: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  change: number | null;
  change_pct: number | null;
  volume: number | null;
}

function transformIndexRow(r: DbUsIndexRow): UsIndexDailyRow {
  return {
    date: formatDate(r.date),
    code: r.code ?? "",
    open: toNum(r.open),
    high: toNum(r.high),
    low: toNum(r.low),
    close: toNum(r.close),
    change: toNum(r.change),
    change_pct: toNum(r.change_pct),
    volume: toNum(r.volume),
  };
}

// Columns selected from stats.us_index — kept in sync with transformIndexRow.
const INDEX_SELECT_COLUMNS = `
  u.date, u.code,
  u.open, u.high, u.low, u.close,
  u.change, u.change_pct, u.volume
`;

export async function getUsIndexDaily(
  query_in: UsIndexDailyQuery,
): Promise<UsIndexDailyResponse> {
  const params: unknown[] = [];
  const where: string[] = [];

  const code = query_in.code?.trim().toUpperCase();
  if (code) {
    where.push(`u.code = $${params.length + 1}::text`);
    params.push(code);
  }

  const startDate = toDateParam(query_in.start_date);
  const endDate = toDateParam(query_in.end_date);
  if (startDate) {
    where.push(`u.date >= $${params.length + 1}::date`);
    params.push(startDate);
  }
  if (endDate) {
    where.push(`u.date <= $${params.length + 1}::date`);
    params.push(endDate);
  }

  const whereClause = where.length > 0 ? `WHERE ${where.join(" AND ")}` : "";

  const { sql } = renderSqlView("data_viz/api/services/usmacro/index_daily", {
    select_columns: sqlFrag(INDEX_SELECT_COLUMNS),
    where_clause: sqlFrag(whereClause),
  });
  const rows = await queryRows<DbUsIndexRow>(sql, params);
  return { rows: rows.map(transformIndexRow) };
}

// ----------------------------------------------------------------------------
// US overnight rates (stats.v_us_short_rate_daily — date grain)
//   The Macro page's US short-rate panel's payload: SOFR (rate + percentiles
//   + USD-bn volume) beside IORB + the derived SOFR−IORB spread, one row
//   per US banking day.
// ----------------------------------------------------------------------------
export interface UsShortRateDailyQuery {
  start_date?: string;
  end_date?: string;
}

interface DbUsShortRateRow extends QueryResultRow {
  date: Date | string;
  sofr: number | null;
  sofr_p1: number | null;
  sofr_p25: number | null;
  sofr_p75: number | null;
  sofr_p99: number | null;
  sofr_volume_bn: number | null;
  iorb: number | null;
  sofr_iorb_spread: number | null;
}

function transformShortRateRow(r: DbUsShortRateRow): UsShortRateDailyRow {
  return {
    date: formatDate(r.date),
    sofr: toNum(r.sofr),
    sofr_p1: toNum(r.sofr_p1),
    sofr_p25: toNum(r.sofr_p25),
    sofr_p75: toNum(r.sofr_p75),
    sofr_p99: toNum(r.sofr_p99),
    sofr_volume_bn: toNum(r.sofr_volume_bn),
    iorb: toNum(r.iorb),
    sofr_iorb_spread: toNum(r.sofr_iorb_spread),
  };
}

// Columns selected from v_us_short_rate_daily — kept in sync with
// transformShortRateRow.
const SHORT_RATE_SELECT_COLUMNS = `
  date,
  sofr, sofr_p1, sofr_p25, sofr_p75, sofr_p99, sofr_volume_bn,
  iorb, sofr_iorb_spread
`;

export async function getUsShortRateDaily(
  query_in: UsShortRateDailyQuery,
): Promise<UsShortRateDailyResponse> {
  const params: unknown[] = [];
  const where: string[] = [];
  let i = 1;

  const startDate = toDateParam(query_in.start_date);
  const endDate = toDateParam(query_in.end_date);

  if (startDate) {
    where.push(`date >= $${i++}::date`);
    params.push(startDate);
  }
  if (endDate) {
    where.push(`date <= $${i++}::date`);
    params.push(endDate);
  }

  const whereClause = where.length > 0 ? `WHERE ${where.join(" AND ")}` : "";

  // Fetch sorted rows — the SELECT lives in the sql view
  // data_viz/api/services/usmacro/rates_daily (select_columns +
  // where_clause are fragment args; the date params stay positional
  // $1/$2 inside the where_clause fragment).
  const { sql } = renderSqlView("data_viz/api/services/usmacro/rates_daily", {
    select_columns: sqlFrag(SHORT_RATE_SELECT_COLUMNS),
    where_clause: sqlFrag(whereClause),
  });
  const rows = await queryRows<DbUsShortRateRow>(sql, params);

  if (rows.length === 0) {
    return { dates: [], rows: [], minDate: "", maxDate: "" };
  }

  // Also fetch global min/max dates for the full table (not just filtered)
  // so the frontend can show the complete date range.
  const minMax = await query<{ min_date: Date; max_date: Date }>(
    renderSqlView("data_viz/api/services/usmacro/rates_date_range").sql,
  );
  const minDate = formatDate(minMax.rows[0]?.min_date);
  const maxDate = formatDate(minMax.rows[0]?.max_date);

  const transformed = rows.map(transformShortRateRow);
  const dates = transformed.map((r) => r.date);

  return { dates, rows: transformed, minDate, maxDate };
}
