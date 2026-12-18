/**
 * Options statistical guide service (the Analysis app's Options page) —
 * the normalized statistics of the vol index (analysis.options_vol_index_stats:
 * VIX3M twin, term ratio, realized vol / VRP, z-scores, percentile rank), the
 * daily option-wall + GEX headline (analysis.options_wall_gex_stats) and the
 * per-strike profile behind it (analysis.options_strike_oi_gex). All
 * date-keyed analysis tables, scoped by underlying_code (+ date bounds).
 */
import { queryRows, toDateParam, formatDate, toNum } from "../../lib/db.js";
import { renderSqlView, sqlFrag } from "../../lib/sql-views.js";
import type { QueryResultRow } from "pg";
import { stripExchangeSuffix } from "../../lib/classify-etf.js";
import type {
  VolIndexStatsRow,
  VolIndexStatsResponse,
  WallGexStatsRow,
  WallGexStatsResponse,
  StrikeProfileRow,
  StrikeProfileResponse,
} from "../../../shared/types.js";

/** Scope WHERE for a date-keyed analysis table keyed on underlying_code —
 *  an optional underlying equality plus optional date bounds, bound as
 *  positional params (fragments carry no params). */
function analysisScopeWhere(
  underlying?: string,
  startDate?: string,
  endDate?: string,
): { whereClause: string; params: unknown[] } {
  const params: unknown[] = [];
  const where: string[] = [];
  let i = 1;
  if (underlying) {
    where.push(`underlying_code = $${i++}`);
    params.push(stripExchangeSuffix(underlying).trim());
  }
  const sd = toDateParam(startDate);
  if (sd) {
    where.push(`date >= $${i++}::date`);
    params.push(sd);
  }
  const ed = toDateParam(endDate);
  if (ed) {
    where.push(`date <= $${i++}::date`);
    params.push(ed);
  }
  return {
    whereClause: where.length > 0 ? `WHERE ${where.join(" AND ")}` : "",
    params,
  };
}

type DbNum = number | string | null;

interface DbVolIndexStatsRow extends QueryResultRow {
  date: Date | string;
  underlying_code: string;
  vol_index_90d: DbNum;
  dte_near_90d: DbNum;
  dte_far_90d: DbNum;
  term_ratio_30_90: DbNum;
  rv_20: DbNum;
  vrp_20: DbNum;
  vol_z_20: DbNum;
  vol_z_60: DbNum;
  vol_pct_rank_252: DbNum;
}

/**
 * Vol-index statistics (analysis.options_vol_index_stats — the VIX
 * statistical guide). `underlying` optional — omitting it returns every
 * underlying's series.
 */
export async function getOptionsVolIndexStats(
  underlying?: string,
  startDate?: string,
  endDate?: string,
): Promise<VolIndexStatsResponse> {
  const { whereClause, params } = analysisScopeWhere(
    underlying, startDate, endDate,
  );
  const sql = renderSqlView(
    "data_viz/api/services/analysis/options/vol_index_stats",
    { where_clause: sqlFrag(whereClause) },
  ).sql;
  const rows = await queryRows<DbVolIndexStatsRow>(sql, params);
  const transformed: VolIndexStatsRow[] = rows.map((r) => ({
    date: formatDate(r.date),
    underlying_code: r.underlying_code,
    vol_index_90d: toNum(r.vol_index_90d),
    dte_near_90d: toNum(r.dte_near_90d),
    dte_far_90d: toNum(r.dte_far_90d),
    term_ratio_30_90: toNum(r.term_ratio_30_90),
    rv_20: toNum(r.rv_20),
    vrp_20: toNum(r.vrp_20),
    vol_z_20: toNum(r.vol_z_20),
    vol_z_60: toNum(r.vol_z_60),
    vol_pct_rank_252: toNum(r.vol_pct_rank_252),
  }));
  return { underlying_code: underlying ?? null, rows: transformed };
}

interface DbWallGexStatsRow extends QueryResultRow {
  date: Date | string;
  underlying_code: string;
  spot: DbNum;
  call_wall_strike: DbNum;
  call_wall_oi: DbNum;
  put_wall_strike: DbNum;
  put_wall_oi: DbNum;
  call_wall_dist_pct: DbNum;
  put_wall_dist_pct: DbNum;
  call_wall_oi_delta_1d: DbNum;
  call_wall_oi_chg_pct_1d: DbNum;
  put_wall_oi_delta_1d: DbNum;
  put_wall_oi_chg_pct_1d: DbNum;
  net_gex: DbNum;
  call_gex: DbNum;
  put_gex: DbNum;
  gamma_wall_strike: DbNum;
  gamma_wall_gex: DbNum;
  gamma_wall_dist_pct: DbNum;
  n_strikes_45d: DbNum;
}

const WALL_GEX_NUM_COLS = [
  "spot",
  "call_wall_strike",
  "call_wall_oi",
  "put_wall_strike",
  "put_wall_oi",
  "call_wall_dist_pct",
  "put_wall_dist_pct",
  "call_wall_oi_delta_1d",
  "call_wall_oi_chg_pct_1d",
  "put_wall_oi_delta_1d",
  "put_wall_oi_chg_pct_1d",
  "net_gex",
  "call_gex",
  "put_gex",
  "gamma_wall_strike",
  "gamma_wall_gex",
  "gamma_wall_dist_pct",
  "n_strikes_45d",
] as const;

/**
 * Daily option-wall + gamma-exposure headline
 * (analysis.options_wall_gex_stats — the options-walls statistical guide).
 * `underlying` optional — omitting it returns every underlying's series.
 */
export async function getOptionsWallGexStats(
  underlying?: string,
  startDate?: string,
  endDate?: string,
): Promise<WallGexStatsResponse> {
  const { whereClause, params } = analysisScopeWhere(
    underlying, startDate, endDate,
  );
  const sql = renderSqlView(
    "data_viz/api/services/analysis/options/wall_gex_stats",
    { where_clause: sqlFrag(whereClause) },
  ).sql;
  const rows = await queryRows<DbWallGexStatsRow>(sql, params);
  const transformed: WallGexStatsRow[] = rows.map((r) => {
    const out: Record<string, number | string | null> = {
      date: formatDate(r.date),
      underlying_code: r.underlying_code,
    };
    for (const col of WALL_GEX_NUM_COLS) out[col] = toNum(r[col]);
    return out as unknown as WallGexStatsRow;
  });
  return { underlying_code: underlying ?? null, rows: transformed };
}

interface DbStrikeProfileRow extends QueryResultRow {
  date: Date | string;
  underlying_code: string;
  strike_price: DbNum;
  call_oi_45d: DbNum;
  put_oi_45d: DbNum;
  net_oi_45d: DbNum;
  call_oi_45d_delta_1d: DbNum;
  put_oi_45d_delta_1d: DbNum;
  net_oi_45d_delta_1d: DbNum;
  call_gex: DbNum;
  put_gex: DbNum;
  net_gex: DbNum;
}

/**
 * Per-strike OI-wall / GEX profile of ONE underlying on ONE session
 * (analysis.options_strike_oi_gex) — every strike of the date, ascending.
 * The view serves the requested date when written, else the newest
 * written session at or before it (the pipeline writes settled sessions
 * only — SSE's settle publishes with a one-day lag, so the venue's
 * newest session trails its analyzable frontier); `date` carries the
 * SERVED session and `requested_date` the one asked for, equal when not
 * clamped. No written session at or before the request → no rows.
 */
export async function getOptionsStrikeProfile(
  underlying: string,
  date: string,
): Promise<StrikeProfileResponse> {
  const code = stripExchangeSuffix(underlying).trim();
  const view = renderSqlView(
    "data_viz/api/services/analysis/options/strike_profile",
    { underlying: code, date },
  );
  const rows = await queryRows<DbStrikeProfileRow>(view.sql, view.params);
  const transformed: StrikeProfileRow[] = rows.map((r) => ({
    date: formatDate(r.date),
    underlying_code: r.underlying_code,
    strike_price: toNum(r.strike_price),
    call_oi_45d: toNum(r.call_oi_45d),
    put_oi_45d: toNum(r.put_oi_45d),
    net_oi_45d: toNum(r.net_oi_45d),
    call_oi_45d_delta_1d: toNum(r.call_oi_45d_delta_1d),
    put_oi_45d_delta_1d: toNum(r.put_oi_45d_delta_1d),
    net_oi_45d_delta_1d: toNum(r.net_oi_45d_delta_1d),
    call_gex: toNum(r.call_gex),
    put_gex: toNum(r.put_gex),
    net_gex: toNum(r.net_gex),
  }));
  const servedDate = transformed.length > 0 ? transformed[0].date : null;
  return {
    underlying_code: code || null,
    date: servedDate,
    requested_date: date || null,
    rows: transformed,
  };
}
