/**
 * Debt yield-curve readers — ONE ChinaBond curve's data behind the
 * Analysis app's "ChinaBond Yield Curves" page (/analysis/debt/
 * yield-curves), navigated by the classification nav's debt mode. The
 * LINK classification → yield rows lives here: a curve's
 * static.debt_classification row names its data — a credit_curve key
 * (its rows in the LONG stats.debt_credit_curve: date × curve × tenor)
 * or no key (the treasury curve: the WIDE stats.debt_treasury, one
 * cb_<tenor> column per tenor) — and the series reader dispatches on it.
 *
 *   getDebtCurveTenors   the standard tenors the curve publishes
 *   getDebtCurveSeries   the curve's yield + spread series at one tenor
 *
 * Both series are in % (percentage points; ×100 = bp). A credit curve's
 * spread is its CREDIT spread (curve yield − same-tenor CGB); the
 * treasury curve's is its TERM spread (tenor yield − 1Y CGB; none at or
 * below 1Y) — the response's spread_kind says which.
 *
 * SQL in the sql_views templates under
 * database/sql_views/data_viz/api/services/analysis/debt/curves/.
 */
import { formatDate, queryRows, toNum } from "@api/lib/db";
import { querySqlView, renderSqlView, sqlFrag } from "@api/lib/sql-views";
import { decodeLabel, encodeLabelParam } from "@api/services/infra/label-codes";
import type { QueryResultRow } from "pg";
import type {
  DebtCurveSeriesResponse,
  DebtCurveSeriesRow,
  DebtCurveSpreadKind,
  DebtCurveTenorsResponse,
} from "@shared/types";

const VIEW_ROOT = "data_viz/api/services/analysis/debt/curves/";

/** One curve's classification row (curves/classification): its display
 *  names and the link to its yield rows (credit_curve; NULL = treasury). */
interface DbCurveClassRow extends QueryResultRow {
  code: string;
  name: string;
  sector_id: string;
  sector_label: string;
  industry_id: string;
  industry_label: string;
  credit_curve: number | null;
}

interface DbTenorRow extends QueryResultRow {
  tenor: number;
}

interface DbSeriesRow extends QueryResultRow {
  date: Date | string;
  yield_pct: number | null;
  spread_pct: number | null;
}

export interface DebtCurveSeriesQuery {
  /** Curve key (static.debt_classification.code), e.g. "cgb" / "mtn_aaa". */
  code: string;
  /** bond_tenor label, e.g. "10y". */
  tenor: string;
}

/** The stats.debt_treasury tenors that publish a term_spread_<tenor>
 *  column (the curve's slope over the 1Y base) — mirrors the table's DDL
 *  (database/sql/stats/debt_treasury.sql); every other tenor (including
 *  short / all) carries no spread. */
const TERM_SPREAD_TENORS: ReadonlySet<string> = new Set([
  "2y", "3y", "5y", "7y", "10y", "15y", "20y", "30y", "40y", "50y", "long",
]);

/** Unknown curve / tenor → 404 / 400 through the route's error path. */
function httpError(status: number, message: string): Error {
  return Object.assign(new Error(message), { status });
}

async function loadCurveClass(code: string): Promise<DbCurveClassRow> {
  const rows = await querySqlView<DbCurveClassRow>(`${VIEW_ROOT}classification`, { code });
  const row = rows[0];
  if (!row) throw httpError(404, `Unknown debt curve: ${code}`);
  return row;
}

function toSeriesRow(r: DbSeriesRow): DebtCurveSeriesRow {
  return {
    date: formatDate(r.date),
    yield_pct: toNum(r.yield_pct),
    spread_pct: toNum(r.spread_pct),
  };
}

/** The standard tenors ONE curve publishes — bond_tenor labels in
 *  ascending maturity (the term structure). */
export async function getDebtCurveTenors(code: string): Promise<DebtCurveTenorsResponse> {
  const curve = await loadCurveClass(code);
  const rows = await querySqlView<DbTenorRow>(`${VIEW_ROOT}tenors`, { code });
  const tenors: string[] = [];
  for (const r of rows) {
    const label = decodeLabel("bond_tenor", r.tenor);
    if (label !== null) tenors.push(label);
  }
  return { code: curve.code, name: curve.name, tenors };
}

/** ONE curve's yield + spread series at ONE standard tenor, following
 *  the classification's link: a credit_curve key reads the long credit
 *  table; no key reads the wide treasury table's tenor columns (built
 *  from the label AFTER its label_dim validation — never raw input). */
export async function getDebtCurveSeries(
  query: DebtCurveSeriesQuery,
): Promise<DebtCurveSeriesResponse> {
  const curve = await loadCurveClass(query.code);
  const tenorCode = encodeLabelParam("bond_tenor", query.tenor);
  if (tenorCode === null) {
    throw httpError(400, `Unknown bond tenor: ${query.tenor}`);
  }
  const head = {
    code: curve.code,
    name: curve.name,
    sector_label: curve.sector_label,
    industry_label: curve.industry_label,
    tenor: query.tenor,
  };

  if (curve.credit_curve !== null) {
    const rows = await querySqlView<DbSeriesRow>(`${VIEW_ROOT}credit_series`, {
      code: curve.code,
      tenor: tenorCode,
    });
    const spread_kind: DebtCurveSpreadKind = "credit";
    return { ...head, spread_kind, rows: rows.map(toSeriesRow) };
  }

  const spreadColumn = TERM_SPREAD_TENORS.has(query.tenor)
    ? sqlFrag(`t.term_spread_${query.tenor}`)
    : sqlFrag("NULL::numeric");
  const { sql, params } = renderSqlView(`${VIEW_ROOT}treasury_series`, {
    code: curve.code,
    yield_column: sqlFrag(`t.cb_${query.tenor}`),
    spread_column: spreadColumn,
  });
  const rows = await queryRows<DbSeriesRow>(sql, params);
  const spread_kind: DebtCurveSpreadKind = "term";
  return { ...head, spread_kind, rows: rows.map(toSeriesRow) };
}
