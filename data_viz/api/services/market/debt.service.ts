/**
 * Debt service — queries stats.v_debt_daily view with date-range
 * filtering pushed down to the database (index-driven WHERE clause).
 *
 * The view joins all debt sub-tables (debt_identity + debt_omo + debt_repo +
 * debt_outright_repo + debt_mlf + debt_repo_fixing + debt_shibor +
 * debt_treasury) so each query returns a single row per trading day with all
 * metrics.
 */
import { query, queryRows, toDateParam, formatDate, toNum } from "../../lib/db.js";
import { querySqlView, renderSqlView, sqlFrag } from "../../lib/sql-views.js";
import { labelDecodeSql, encodeLabelParam, LABEL_CODE } from "../infra/label-codes.js";
import type { QueryResultRow } from "pg";
import type {
  DebtDailyRow,
  DebtDailyResponse,
  DebtCreditResponse,
  DebtCreditRow,
  DebtCdsResponse,
  DebtCdsRow,
  PbocOmaRow,
  PbocOmaResponse,
} from "../../../shared/types.js";

export interface DebtDailyQuery {
  start_date?: string;
  end_date?: string;
}

interface DbDebtRow extends QueryResultRow {
  date: Date | string;
  omo_rate: number | null;
  omo_quantity: number | null;
  omo_tenor_days: number | null;
  omo_tenor_label: string | null;
  repo_start_quantity: number | null;
  repo_end_quantity: number | null;
  repo_net_injection: number | null;
  repo_cumulative: number | null;
  outright_repo_marker: number | null;
  outright_repo_quantity: number | null;
  outright_repo_tenor_days: number | null;
  outright_repo_tenor_label: string | null;
  outright_repo_serial: string | null;
  mlf_marker: number | null;
  mlf_quantity: number | null;
  mlf_tenor_days: number | null;
  mlf_tenor_label: string | null;
  mlf_serial: string | null;
  shibor_o_n: number | null;
  shibor_1w: number | null;
  shibor_1m: number | null;
  shibor_3m: number | null;
  shibor_6m: number | null;
  shibor_1y: number | null;
  fr_001: number | null;
  fr_007: number | null;
  fr_014: number | null;
  fdr_001: number | null;
  fdr_007: number | null;
  fdr_014: number | null;
  cb_1y: number | null;
  cb_5y: number | null;
  cb_10y: number | null;
  cb_30y: number | null;
  term_spread_5y: number | null;
  term_spread_10y: number | null;
  term_spread_30y: number | null;
  lpr_1y: number | null;
  lpr_5y: number | null;
  omo_rate_1d: number | null;
  omo_quantity_1d: number | null;
}

function transformRow(r: DbDebtRow): DebtDailyRow {
  return {
    date: formatDate(r.date),
    omo_rate: toNum(r.omo_rate),
    omo_quantity: toNum(r.omo_quantity),
    omo_tenor_days: toNum(r.omo_tenor_days),
    omo_tenor_label: r.omo_tenor_label ?? "",
    repo_start_quantity: toNum(r.repo_start_quantity) ?? 0,
    repo_end_quantity: toNum(r.repo_end_quantity) ?? 0,
    repo_net_injection: toNum(r.repo_net_injection) ?? 0,
    repo_cumulative: toNum(r.repo_cumulative) ?? 0,
    outright_repo_marker: (toNum(r.outright_repo_marker) ?? 0) as 0 | 1,
    outright_repo_quantity: toNum(r.outright_repo_quantity),
    outright_repo_tenor_days: toNum(r.outright_repo_tenor_days),
    outright_repo_tenor_label: r.outright_repo_tenor_label ?? "",
    outright_repo_serial: r.outright_repo_serial ?? "",
    mlf_marker: (toNum(r.mlf_marker) ?? 0) as 0 | 1,
    mlf_quantity: toNum(r.mlf_quantity),
    mlf_tenor_days: toNum(r.mlf_tenor_days),
    mlf_tenor_label: r.mlf_tenor_label ?? "",
    mlf_serial: r.mlf_serial ?? "",
    shibor_o_n: toNum(r.shibor_o_n),
    shibor_1w: toNum(r.shibor_1w),
    shibor_1m: toNum(r.shibor_1m),
    shibor_3m: toNum(r.shibor_3m),
    shibor_6m: toNum(r.shibor_6m),
    shibor_1y: toNum(r.shibor_1y),
    fr_001: toNum(r.fr_001),
    fr_007: toNum(r.fr_007),
    fr_014: toNum(r.fr_014),
    fdr_001: toNum(r.fdr_001),
    fdr_007: toNum(r.fdr_007),
    fdr_014: toNum(r.fdr_014),
    cb_1y: toNum(r.cb_1y),
    cb_5y: toNum(r.cb_5y),
    cb_10y: toNum(r.cb_10y),
    cb_30y: toNum(r.cb_30y),
    term_spread_5y: toNum(r.term_spread_5y),
    term_spread_10y: toNum(r.term_spread_10y),
    term_spread_30y: toNum(r.term_spread_30y),
    lpr_1y: toNum(r.lpr_1y),
    lpr_5y: toNum(r.lpr_5y),
    omo_rate_1d: toNum(r.omo_rate_1d),
    omo_quantity_1d: toNum(r.omo_quantity_1d),
  };
}

// Columns selected from v_debt_daily — kept in sync with transformRow.
const SELECT_COLUMNS = `
  date,
  omo_rate, omo_quantity, omo_tenor_days, omo_tenor_label,
  repo_start_quantity, repo_end_quantity, repo_net_injection, repo_cumulative,
  outright_repo_marker, outright_repo_quantity, outright_repo_tenor_days,
  outright_repo_tenor_label, outright_repo_serial,
  mlf_marker, mlf_quantity, mlf_tenor_days, mlf_tenor_label, mlf_serial,
  shibor_o_n, shibor_1w, shibor_1m, shibor_3m, shibor_6m, shibor_1y,
  fr_001, fr_007, fr_014, fdr_001, fdr_007, fdr_014,
  cb_1y, cb_5y, cb_10y, cb_30y,
  term_spread_5y, term_spread_10y, term_spread_30y,
  lpr_1y, lpr_5y,
  omo_rate_1d, omo_quantity_1d
`;

export async function getDebtDaily(
  query_in: DebtDailyQuery,
): Promise<DebtDailyResponse> {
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
  // data_viz/api/services/debt/daily (select_columns + where_clause are
  // fragment args; the date params stay positional $1/$2 inside the
  // where_clause fragment).
  const { sql } = renderSqlView("data_viz/api/services/debt/daily", {
    select_columns: sqlFrag(SELECT_COLUMNS),
    where_clause: sqlFrag(whereClause),
  });
  const rows = await queryRows<DbDebtRow>(sql, params);

  if (rows.length === 0) {
    return { dates: [], rows: [], minDate: "", maxDate: "" };
  }

  // Also fetch global min/max dates for the full table (not just filtered)
  // so the frontend can show the complete date range.
  const minMax = await query<{ min_date: Date; max_date: Date }>(
    renderSqlView("data_viz/api/services/debt/date_range").sql,
  );
  const minDate = formatDate(minMax.rows[0]?.min_date);
  const maxDate = formatDate(minMax.rows[0]?.max_date);

  const transformed = rows.map(transformRow);
  const dates = transformed.map((r) => r.date);

  return { dates, rows: transformed, minDate, maxDate };
}

// ----------------------------------------------------------------------------
// PBoC Open Market Announcements (stats.pboc_oma)
//   High-level policy notices — NOT daily transaction announcements.
//   Small table (~20 rows), always returned in full (no date filter needed).
// ----------------------------------------------------------------------------
interface DbPbocOmaRow extends QueryResultRow {
  date: Date | string;
  title: string;
  type: string | null;
  content: string | null;
  detail_url: string | null;
  keywords: string | null;
  serial_year: string | null;
  serial_no: string | null;
  detail_slug: string | null;
}

function transformOmaRow(r: DbPbocOmaRow): PbocOmaRow {
  return {
    date: formatDate(r.date),
    title: r.title ?? "",
    type: r.type ?? "other",
    content: r.content ?? "",
    detail_url: r.detail_url ?? "",
    keywords: r.keywords ?? "",
    serial_year: r.serial_year ?? "",
    serial_no: r.serial_no ?? "",
    detail_slug: r.detail_slug ?? "",
  };
}

export async function getPbocOmaAnnouncements(): Promise<PbocOmaResponse> {
  const rows = await querySqlView<DbPbocOmaRow>(
    "data_viz/api/services/debt/pboc_oma",
  );
  return { rows: rows.map(transformOmaRow) };
}

// ----------------------------------------------------------------------------
// ChinaBond credit curves (stats.debt_credit_curve — LONG grain)
//   ONE curve family's rating curves at ONE tenor per fetch: the Debt
//   page credit panels' payload (~1.7k dates x 3 ratings). Curve codes
//   come from the credit_curve label domain (the family prefix picks the
//   3 ratings: mtn_* / lgbv_* / t2_* / ncd_*); the curve label decodes
//   through the label index in the SELECT (never CASE).
// ----------------------------------------------------------------------------
export interface DebtCreditQuery {
  /** Curve family prefix: mtn | lgbv | t2 | ncd (unknown → empty rows). */
  curve_family?: string;
  /** bond_tenor label (e.g. "3y"); omitted → every published tenor. */
  tenor?: string;
  start_date?: string;
  end_date?: string;
}

interface DbDebtCreditRow extends QueryResultRow {
  date: Date | string;
  credit_curve: number;
  curve_label: string | null;
  yield_pct: number | null;
  spread_pct: number | null;
}

const CREDIT_FAMILY_PREFIX: Record<string, string> = {
  mtn: "mtn_",
  lgbv: "lgbv_",
  t2: "t2_",
  ncd: "ncd_",
};

function transformCreditRow(r: DbDebtCreditRow): DebtCreditRow {
  return {
    date: formatDate(r.date),
    curve: r.curve_label ?? "",
    yield_pct: toNum(r.yield_pct),
    spread_pct: toNum(r.spread_pct),
  };
}

export async function getDebtCreditDaily(
  query_in: DebtCreditQuery,
): Promise<DebtCreditResponse> {
  const family = query_in.curve_family ?? "mtn";
  const prefix = CREDIT_FAMILY_PREFIX[family];
  if (!prefix) return { rows: [] };

  const curveCodes = Object.entries(LABEL_CODE.credit_curve)
    .filter(([label]) => label.startsWith(prefix))
    .map(([, code]) => code)
    .sort((a, b) => a - b);
  if (curveCodes.length === 0) return { rows: [] };

  const params: unknown[] = [curveCodes];
  const where: string[] = ["c.credit_curve = ANY($1::smallint[])"];

  const tenorCode = query_in.tenor
    ? encodeLabelParam("bond_tenor", query_in.tenor)
    : null;
  if (tenorCode != null) {
    where.push(`c.tenor = $${params.length + 1}::smallint`);
    params.push(tenorCode);
  }

  const startDate = toDateParam(query_in.start_date);
  const endDate = toDateParam(query_in.end_date);
  if (startDate) {
    where.push(`c.date >= $${params.length + 1}::date`);
    params.push(startDate);
  }
  if (endDate) {
    where.push(`c.date <= $${params.length + 1}::date`);
    params.push(endDate);
  }

  const whereClause = `WHERE ${where.join(" AND ")}`;
  const selectColumns = [
    "c.date",
    "c.credit_curve",
    `${labelDecodeSql("credit_curve", "c.credit_curve")} AS curve_label`,
    "c.yield_pct",
    "c.spread_pct",
  ].join(", ");

  const { sql } = renderSqlView("data_viz/api/services/debt/credit", {
    select_columns: sqlFrag(selectColumns),
    where_clause: sqlFrag(whereClause),
  });
  const rows = await queryRows<DbDebtCreditRow>(sql, params);
  return { rows: rows.map(transformCreditRow) };
}

// ----------------------------------------------------------------------------
// ChinaMoney CDS indexes (stats.debt_cds — LONG grain)
//   ONE index's full published term structure per fetch: the Debt page CDS
//   panel's payload (~250 dates x 6-7 tenors). The cds_index code comes
//   from the cds_index label domain; index and tenor labels decode
//   through the label index in the SELECT (never CASE).
// ----------------------------------------------------------------------------
export interface DebtCdsQuery {
  /** cds_index label slug (high_grade | private_ent | yrd | sci_tech |
   *  carbon_neutral — unknown → empty rows). */
  index?: string;
  start_date?: string;
  end_date?: string;
}

interface DbDebtCdsRow extends QueryResultRow {
  date: Date | string;
  cds_index: number;
  index_label: string | null;
  tenor: number;
  tenor_label: string | null;
  index_bp: number | null;
}

function transformCdsRow(r: DbDebtCdsRow): DebtCdsRow {
  return {
    date: formatDate(r.date),
    cds_index: r.index_label ?? "",
    tenor: r.tenor_label ?? "",
    index_bp: toNum(r.index_bp),
  };
}

export async function getDebtCdsDaily(
  query_in: DebtCdsQuery,
): Promise<DebtCdsResponse> {
  const indexCode = query_in.index
    ? encodeLabelParam("cds_index", query_in.index)
    : null;
  if (indexCode == null) return { rows: [] };

  const params: unknown[] = [indexCode];
  const where: string[] = ["c.cds_index = $1::smallint"];

  const startDate = toDateParam(query_in.start_date);
  const endDate = toDateParam(query_in.end_date);
  if (startDate) {
    where.push(`c.date >= $${params.length + 1}::date`);
    params.push(startDate);
  }
  if (endDate) {
    where.push(`c.date <= $${params.length + 1}::date`);
    params.push(endDate);
  }

  const whereClause = `WHERE ${where.join(" AND ")}`;
  const selectColumns = [
    "c.date",
    "c.cds_index",
    `${labelDecodeSql("cds_index", "c.cds_index")} AS index_label`,
    "c.tenor",
    `${labelDecodeSql("bond_tenor", "c.tenor")} AS tenor_label`,
    "c.index_bp",
  ].join(", ");

  const { sql } = renderSqlView("data_viz/api/services/debt/cds", {
    select_columns: sqlFrag(selectColumns),
    where_clause: sqlFrag(whereClause),
  });
  const rows = await queryRows<DbDebtCdsRow>(sql, params);
  return { rows: rows.map(transformCdsRow) };
}
