/**
 * PBoC monthly statistics service — stats.v_pboc_monthly (month-end grain:
 * pboc_monthly_identity LEFT JOIN the five stats.pboc_* satellites — AFRE
 * increment + stock, official reserve assets, the depository corporations
 * survey, overseas RMB asset holdings), with date-range filtering pushed
 * down to the database (index-driven WHERE clause).
 *
 * The Macro page CN region's monthly panels' payload. The M0/M1/M2 YoY
 * growth and the overseas total are COMPUTED IN builds.pboc_stats — never
 * derived here. The 76 numeric columns are selected, transformed and typed
 * from the ONE PBOC_MONTHLY_FIELDS list (shared/types.ts) — a column added
 * there is served here with no further edit.
 */
import { query, queryRows, toDateParam, formatDate, toNum } from "../../lib/db.js";
import { renderSqlView, sqlFrag } from "../../lib/sql-views.js";
import type { QueryResultRow } from "pg";
import {
  PBOC_MONTHLY_FIELDS,
  type PbocMonthlyField,
  type PbocMonthlyResponse,
  type PbocMonthlyRow,
} from "../../../shared/types.js";

export interface PbocStatsQuery {
  start_date?: string;
  end_date?: string;
}

type DbPbocMonthlyRow = QueryResultRow & { date: Date | string } & Record<
  PbocMonthlyField,
  number | string | null
>;

function transformPbocRow(r: DbPbocMonthlyRow): PbocMonthlyRow {
  const row = { date: formatDate(r.date) } as PbocMonthlyRow;
  for (const col of PBOC_MONTHLY_FIELDS) row[col] = toNum(r[col]);
  return row;
}

// Columns selected from stats.v_pboc_monthly — date + PBOC_MONTHLY_FIELDS,
// by construction in sync with transformPbocRow.
const SELECT_COLUMNS = ["date", ...PBOC_MONTHLY_FIELDS].join(", ");

export async function getPbocStats(
  query_in: PbocStatsQuery,
): Promise<PbocMonthlyResponse> {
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
  // data_viz/api/services/pboc/stats (select_columns + where_clause are
  // fragment args; the date params stay positional $1/$2 inside the
  // where_clause fragment).
  const { sql } = renderSqlView("data_viz/api/services/pboc/stats", {
    select_columns: sqlFrag(SELECT_COLUMNS),
    where_clause: sqlFrag(whereClause),
  });
  const rows = await queryRows<DbPbocMonthlyRow>(sql, params);

  if (rows.length === 0) {
    return { dates: [], rows: [], minDate: "", maxDate: "" };
  }

  // Also fetch global min/max dates for the full table (not just filtered)
  // so the frontend can show the complete date range.
  const minMax = await query<{ min_date: Date; max_date: Date }>(
    renderSqlView("data_viz/api/services/pboc/stats_date_range").sql,
  );
  const minDate = formatDate(minMax.rows[0]?.min_date);
  const maxDate = formatDate(minMax.rows[0]?.max_date);

  const transformed = rows.map(transformPbocRow);
  const dates = transformed.map((r) => r.date);

  return { dates, rows: transformed, minDate, maxDate };
}
