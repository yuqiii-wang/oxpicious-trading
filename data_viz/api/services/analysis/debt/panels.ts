/**
 * Debt analytics service — the seven readers behind the Analysis app's
 * "Debt" tab (/analysis/debt). Every endpoint serves the WHOLE history
 * (the UI slices via dataZoom); NUMERIC columns arrive as strings and
 * are converted here (toNum), NULL-gated columns stay null.
 *
 *   listDebtEquityPremiumCodes   the indices that have equity-premium
 *                                rows (the 10 study indices) + names
 *   getDebtEquityPremium         one index's premium series + its two
 *                                frontiers (the series' last row and the
 *                                latest date its PE source could build —
 *                                the page's not-built / not-up-to-date test)
 *   getDebtStockBondSeesaw       one index's stock-bond see-saw series
 *                                (index return vs CGB yield change) + the
 *                                same frontiers off its close source
 *   getDebtCurvePca              the level / slope / curvature scores
 *                                + variance shares
 *   getDebtCurvePcaLoadings      the factor loadings per tenor on ONE
 *                                date (latest on or before asOf)
 *   getDebtCarry                 the tenor carry / roll-down panel
 *   getDebtNcdPolicySpread       the 1Y NCD vs MLF / 7D OMO gauge
 *   getDebtYieldStreaks          every yield series' band-break
 *                                excursion streaks (yields high/low)
 *   getDebtRoofFloorRegistry     the roof/floor registry's (curve,
 *                                tenor) pairs + names (the Short-Term
 *                                Movements page's nav scope + the curve
 *                                signal panel's tenor row)
 *   getDebtRoofFloor             one series' roof/floor anchor lines +
 *                                est levels + the short-term signal rule
 *                                columns (the page's card and the
 *                                Short-Term Tech panel's single fetch)
 */
import { formatDate, toNum } from "@api/lib/db";
import { HttpError } from "@api/lib/http";
import { querySqlView, sqlFrag } from "@api/lib/sql-views";
import type { QueryResultRow } from "pg";
import { stripped } from "@api/services/analysis/_shared";
import {
  rfEstimatePivotSql,
  rfEstimateSelectSql,
  toRfEstimateRow,
} from "@api/services/analysis/mov-ave-spreads/roof-floor";
import { LABEL_CODE, labelDecodeSql } from "@api/services/infra/label-codes";
import type {
  DebtCarryResponse,
  DebtCarryRow,
  DebtCnUsSpreadResponse,
  DebtCnUsSpreadRow,
  DebtCurvePcaLoadingsResponse,
  DebtCurvePcaLoadingsRow,
  DebtCurvePcaResponse,
  DebtCurvePcaRow,
  DebtEquityPremiumCode,
  DebtEquityPremiumCodesResponse,
  DebtEquityPremiumResponse,
  DebtEquityPremiumRow,
  DebtNcdPolicySpreadResponse,
  DebtNcdPolicySpreadRow,
  DebtRoofFloorLinesRow,
  DebtRoofFloorRegistryResponse,
  DebtRoofFloorResponse,
  DebtStockBondSeesawResponse,
  DebtStockBondSeesawRow,
  DebtYieldStreaksResponse,
} from "@shared/types";

type DbRow = QueryResultRow & Record<string, unknown>;

/** The full numeric payload of each date-keyed series, in the UI's
 *  reading order — the row mappers walk these so the DB column list and
 *  the TS type stay paired. */
const EQUITY_PREMIUM_COLUMNS = [
  "pe", "earnings_yield", "cb_10y", "erp",
  "erp_mean_756", "erp_std_756", "erp_z_756", "erp_pct_rank",
] as const;
const CURVE_PCA_COLUMNS = [
  "level", "slope", "curvature",
  "var_share_level", "var_share_slope", "var_share_curvature", "var_share_top3",
] as const;
const CARRY_COLUMNS = [
  "funding_rate",
  "carry_1y", "carry_2y", "carry_3y", "carry_5y", "carry_7y",
  "carry_10y", "carry_15y", "carry_20y", "carry_30y",
  "rolldown_2y", "rolldown_3y", "rolldown_5y", "rolldown_7y",
  "rolldown_10y", "rolldown_15y", "rolldown_20y", "rolldown_30y",
  "excess_return_1y", "excess_return_2y", "excess_return_3y",
  "excess_return_5y", "excess_return_7y", "excess_return_10y",
  "excess_return_15y", "excess_return_20y", "excess_return_30y",
] as const;
const NCD_POLICY_SPREAD_COLUMNS = [
  "ncd_aaa_1y", "ncd_aa_plus_1y", "ncd_aa_1y", "mlf_rate", "omo_rate_7d",
  "ncd_spread_mlf_aaa", "ncd_spread_mlf_aa_plus", "ncd_spread_mlf_aa",
  "ncd_spread_omo_aaa", "ncd_spread_omo_aa_plus", "ncd_spread_omo_aa",
] as const;
const CN_US_SPREAD_COLUMNS = [
  "cb_2y", "cb_5y", "cb_10y", "cb_30y",
  "us_2y", "us_5y", "us_10y", "us_30y",
  "spread_2y", "spread_5y", "spread_10y", "spread_30y",
] as const;
/** The see-saw's tenors and rolling windows — the corr_<tenor>_<window> /
 *  beta_<tenor>_<window> columns follow them (DebtStockBondSeesawRow). */
const SEESAW_TENORS = ["1y", "5y", "10y", "30y"] as const;
const SEESAW_WINDOWS = [20, 60, 120] as const;
const STOCK_BOND_SEESAW_COLUMNS = [
  "close", "cb_1y", "cb_5y", "cb_10y", "cb_30y",
  "ret_pct", "dy_1y_bp", "dy_5y_bp", "dy_10y_bp", "dy_30y_bp",
  ...SEESAW_TENORS.flatMap((t) =>
    SEESAW_WINDOWS.flatMap((w) => [`corr_${t}_${w}`, `beta_${t}_${w}`])),
  ...SEESAW_TENORS.map((t) => `exp_corr_${t}`),
  ...SEESAW_TENORS.map((t) => `ytd_corr_${t}`),
] as const;

const VIEW_ROOT = "data_viz/api/services/analysis/debt/";

export async function listDebtEquityPremiumCodes(): Promise<DebtEquityPremiumCodesResponse> {
  const rows = await querySqlView<DbRow>(`${VIEW_ROOT}equity_premium_codes`);
  const codes: DebtEquityPremiumCode[] = rows.map((r) => ({
    code: String(r.code),
    name: r.name == null ? "" : String(r.name),
    first_date: r.first_date == null ? null : formatDate(r.first_date),
    last_date: r.last_date == null ? null : formatDate(r.last_date),
    n_dates: toNum(r.n_dates),
  }));
  return { codes };
}

export async function getDebtEquityPremium(
  rawCode: string,
): Promise<DebtEquityPremiumResponse> {
  const code = stripped(rawCode);
  const [seriesRows, codeRows, frontierRows] = await Promise.all([
    querySqlView<DbRow>(`${VIEW_ROOT}equity_premium`, { code }),
    querySqlView<DbRow>(`${VIEW_ROOT}equity_premium_codes`),
    querySqlView<DbRow>(`${VIEW_ROOT}equity_premium_frontier`, {
      code,
      sec_type: LABEL_CODE.sec_type.index,
    }),
  ]);
  const name = codeRows.find((r) => String(r.code) === code)?.name;
  const rows: DebtEquityPremiumRow[] = seriesRows.map((r) => {
    const row = {
      date: formatDate(r.date),
      code: String(r.code),
    } as DebtEquityPremiumRow;
    for (const col of EQUITY_PREMIUM_COLUMNS) {
      row[col] = toNum(r[col]);
    }
    return row;
  });
  // The series is ORDER BY date ASC — its last row is the table's
  // frontier for the code; the page compares the two to decide whether
  // the index is not built / not up to date (its on-demand build button).
  const lastRow = seriesRows[seriesRows.length - 1];
  const sourceLastDate = frontierRows[0]?.source_last_date;
  return {
    code,
    name: name == null ? "" : String(name),
    rows,
    last_date: lastRow ? formatDate(lastRow.date) : null,
    source_last_date: sourceLastDate == null ? null : formatDate(sourceLastDate),
  };
}

export async function getDebtStockBondSeesaw(
  rawCode: string,
): Promise<DebtStockBondSeesawResponse> {
  const code = stripped(rawCode);
  const [seriesRows, frontierRows] = await Promise.all([
    querySqlView<DbRow>(`${VIEW_ROOT}stock_bond_seesaw`, { code }),
    querySqlView<DbRow>(`${VIEW_ROOT}stock_bond_seesaw_frontier`, { code }),
  ]);
  const rows: DebtStockBondSeesawRow[] = seriesRows.map((r) => {
    const row = {
      date: formatDate(r.date),
      code: String(r.code),
    } as DebtStockBondSeesawRow;
    for (const col of STOCK_BOND_SEESAW_COLUMNS) {
      row[col] = toNum(r[col]);
    }
    return row;
  });
  // Same freshness contract as the equity premium: the frontier view
  // carries the index's latest buildable date AND its display name.
  const lastRow = seriesRows[seriesRows.length - 1];
  const frontier = frontierRows[0];
  const name = frontier?.name;
  const sourceLastDate = frontier?.source_last_date;
  return {
    code,
    name: name == null ? "" : String(name),
    rows,
    last_date: lastRow ? formatDate(lastRow.date) : null,
    source_last_date: sourceLastDate == null ? null : formatDate(sourceLastDate),
  };
}

export async function getDebtCurvePca(): Promise<DebtCurvePcaResponse> {
  const seriesRows = await querySqlView<DbRow>(`${VIEW_ROOT}curve_pca`);
  const rows: DebtCurvePcaRow[] = seriesRows.map((r) => {
    const row = { date: formatDate(r.date) } as DebtCurvePcaRow;
    for (const col of CURVE_PCA_COLUMNS) {
      row[col] = toNum(r[col]);
    }
    return row;
  });
  return { rows };
}

export async function getDebtCurvePcaLoadings(
  asOf?: string,
): Promise<DebtCurvePcaLoadingsResponse> {
  // No as-of given → the latest row on or before today.
  const onOrBefore = asOf ?? new Date().toISOString().slice(0, 10);
  const seriesRows = await querySqlView<DbRow>(
    `${VIEW_ROOT}curve_pca_loadings`,
    {
      on_or_before: onOrBefore,
      tenor_decode: sqlFrag(labelDecodeSql("bond_tenor", "l.tenor")),
    },
  );
  const as_of = seriesRows.length > 0 ? formatDate(seriesRows[0].date) : null;
  const rows: DebtCurvePcaLoadingsRow[] = seriesRows.map((r) => ({
    tenor: r.tenor == null ? "" : String(r.tenor),
    level_load: toNum(r.level_load),
    slope_load: toNum(r.slope_load),
    curvature_load: toNum(r.curvature_load),
  }));
  return { as_of, rows };
}

export async function getDebtCarry(): Promise<DebtCarryResponse> {
  const seriesRows = await querySqlView<DbRow>(`${VIEW_ROOT}carry`);
  const rows: DebtCarryRow[] = seriesRows.map((r) => {
    const row = { date: formatDate(r.date) } as DebtCarryRow;
    for (const col of CARRY_COLUMNS) {
      row[col] = toNum(r[col]);
    }
    return row;
  });
  return { rows };
}

export async function getDebtNcdPolicySpread(): Promise<DebtNcdPolicySpreadResponse> {
  const seriesRows = await querySqlView<DbRow>(`${VIEW_ROOT}ncd_policy_spread`);
  const rows: DebtNcdPolicySpreadRow[] = seriesRows.map((r) => {
    const row = { date: formatDate(r.date) } as DebtNcdPolicySpreadRow;
    for (const col of NCD_POLICY_SPREAD_COLUMNS) {
      row[col] = toNum(r[col]);
    }
    return row;
  });
  return { rows };
}

export async function getDebtCnUsSpread(): Promise<DebtCnUsSpreadResponse> {
  const seriesRows = await querySqlView<DbRow>(`${VIEW_ROOT}cn_us_spread`);
  const rows: DebtCnUsSpreadRow[] = seriesRows.map((r) => {
    const row = { date: formatDate(r.date) } as DebtCnUsSpreadRow;
    for (const col of CN_US_SPREAD_COLUMNS) {
      row[col] = toNum(r[col]);
    }
    return row;
  });
  return { rows };
}

export async function getDebtYieldStreaks(): Promise<DebtYieldStreaksResponse> {
  const rows = await querySqlView<DbRow>(`${VIEW_ROOT}yield_streaks`, {
    tenor_decode: sqlFrag(labelDecodeSql("bond_tenor", "s.tenor")),
  });
  return {
    rows: rows.map((r) => ({
      curve: String(r.curve),
      curve_name: r.curve_name == null ? "" : String(r.curve_name),
      family: r.family == null ? "" : String(r.family),
      tenor: r.tenor == null ? "" : String(r.tenor),
      period: toNum(r.period),
      pct_type: toNum(r.pct_type),
      side: r.side === "high" ? "high" : "low",
      start_date: formatDate(r.start_date),
      end_date: formatDate(r.end_date),
      start_value: toNum(r.start_value),
      end_value: toNum(r.end_value),
      max_value: toNum(r.max_value),
      min_value: toNum(r.min_value),
      band_high: toNum(r.band_high),
      band_low: toNum(r.band_low),
      day_count: toNum(r.day_count),
      std_dev: toNum(r.std_dev),
    })),
  };
}

/** The roof/floor REGISTRY (GET /api/analysis/debt/roof-floor/registry):
 *  every (curve, tenor) series the roof/floor stack builds — the
 *  yield-streaks registry — with the curve's display name + family. The
 *  Short-Term Movements page's nav scope + the curve signal panel's
 *  tenor chips read it (a light distinct read, never a code list). */
export async function getDebtRoofFloorRegistry(): Promise<DebtRoofFloorRegistryResponse> {
  const rows = await querySqlView<DbRow>(`${VIEW_ROOT}roof_floor_registry`, {
    tenor_decode: sqlFrag(labelDecodeSql("bond_tenor", "s.tenor")),
  });
  return {
    rows: rows.map((r) => ({
      curve: String(r.curve),
      curve_name: r.curve_name == null ? "" : String(r.curve_name),
      family: r.family == null ? "" : String(r.family),
      tenor: r.tenor == null ? "" : String(r.tenor),
    })),
  };
}

// ---------------------------------------------------------------------------
// Roof/Floor Trendlines (the Short-Term Movements page's card + the
// Short-Term Tech curve signal panel's fetch — one endpoint for both)
// ---------------------------------------------------------------------------

/** The roof/floor windows in published sessions — the lines pivot's
 *  periods (the roof/floor set; no 20d). */
const RF_WINDOWS = [60, 120, 252, 504, 756, 1260] as const;

/** The lines table's per-window columns → their pivot field stems
 *  (MovAveSpreadOhlcRow-style names, minus open — a yield has no
 *  intraday range) + whether the pivot field is a date. */
const RF_LINE_FIELDS: ReadonlyArray<readonly [string, string, boolean]> = [
  ["high_over_period", "high", false],
  ["high_date_over_period", "high_date", true],
  ["low_over_period", "low", false],
  ["low_date_over_period", "low_date", true],
  ["high_2nd_over_period", "high_2nd", false],
  ["high_2nd_date_over_period", "high_2nd_date", true],
  ["low_2nd_over_period", "low_2nd", false],
  ["low_2nd_date_over_period", "low_2nd_date", true],
  ["high_line_slope_over_period", "high_line_slope", false],
  ["low_line_slope_over_period", "low_line_slope", false],
  ["change_since_last_high", "change_since_last_high", false],
  ["days_since_last_high", "days_since_last_high", false],
  ["change_since_last_low", "change_since_last_low", false],
  ["days_since_last_low", "days_since_last_low", false],
];

/** Fragment: the lines CTE's per-(window) FILTER aggregates (MAX works
 *  for the DATE anchor columns too — one row per (date, period)). */
function rfLinesPivotSql(): string {
  return RF_WINDOWS.flatMap((w) =>
    RF_LINE_FIELDS.map(([col, stem, isDate]) =>
      `(MAX(l.${col}) FILTER (WHERE l.period = ${w}))`
      + (isDate ? "" : "::float8")
      + ` AS ${stem}_${w}d`),
  ).join(",\n        ");
}

/** Fragment: the final SELECT's ln.<field> list (same order as the pivot). */
function rfLinesSelectSql(): string {
  return RF_WINDOWS.flatMap((w) =>
    RF_LINE_FIELDS.map(([, stem]) => `ln.${stem}_${w}d`),
  ).join(",\n      ");
}

/** The period-invariant SHORT-TERM SIGNAL RULE fields riding every
 *  pivoted lines row (the roof_floor_lines view's MAX-over-window
 *  columns + the read-time in-high-streak flag) — one mapper list so
 *  the SQL and the TS type stay paired. */
const RF_RULE_FIELDS = [
  "range_pos_252",
  "dist_high_252_bp",
  "dist_low_252_bp",
  "yrsi_30",
  "yrsi_bar_30",
  "recent_high_30",
  "yrsi_25",
  "yrsi_bar_25",
  "recent_high_25",
  "in_high_streak",
] as const;

/** One pivoted lines row as pg hands it over → the API shape. */
function toDebtRoofFloorLineRow(r: DbRow): DebtRoofFloorLinesRow {
  const fields: Record<string, number | string | null> = {};
  for (const w of RF_WINDOWS) {
    for (const [, stem, isDate] of RF_LINE_FIELDS) {
      const v = r[`${stem}_${w}d`];
      fields[`${stem}_${w}d`] = isDate
        ? (v == null ? null : formatDate(v))
        : toNum(v);
    }
  }
  const rule: Record<string, number | null> = {};
  for (const col of RF_RULE_FIELDS) {
    rule[col] = toNum(r[col]);
  }
  return {
    date: formatDate(r.date),
    yield_pct: toNum(r.yield_pct),
    ...rule,
    ...fields,
  } as DebtRoofFloorLinesRow;
}

/** The picked curve × tenor series' roof/floor trendlines panels (the
 *  Short-Term Movements page's card + the Short-Term Tech curve signal
 *  panel — ONE fetch for both since 2026-12-01): the ANCHOR LINES per
 *  window + the PERIOD-INVARIANT short-term signal rule columns + the
 *  read-time in-high-streak flag, pivoted per date off the lines
 *  table's own dates (the rows carry the yield themselves), and the
 *  LEVEL ESTIMATES per method × window — same date spine, so `lines`
 *  and `estimates` stay index-aligned. The estimate pivot reuses the
 *  MA-Spread builders (the SHARED static.label_dim 'roof_floor_method'
 *  codes). `metrics` — comma subset of {lines, estimates} (default
 *  both). */
export async function getDebtRoofFloor(
  rawCode: string,
  rawTenor: string,
  metrics = "lines,estimates",
): Promise<DebtRoofFloorResponse> {
  const code = stripped(rawCode);
  const tenorLabel = stripped(rawTenor);
  const tenor = (LABEL_CODE.bond_tenor as Record<string, number>)[tenorLabel];
  if (tenor === undefined) {
    throw HttpError.invalidParam(
      "tenor", `"${tenorLabel}" is not a 'bond_tenor' label`);
  }
  const wanted = new Set(
    metrics.split(",").map((m) => m.trim()).filter(Boolean));
  const unknown = [...wanted].filter(
    (m) => m !== "lines" && m !== "estimates");
  if (unknown.length > 0) {
    throw HttpError.invalidParam("metrics", `unknown: ${unknown.join(", ")}`);
  }
  const [lines, estimates] = await Promise.all([
    wanted.has("lines")
      ? querySqlView<DbRow>(`${VIEW_ROOT}roof_floor_lines`, {
          code,
          tenor,
          streak_period: 252,
          streak_pct: 1,
          lines_pivot: sqlFrag(rfLinesPivotSql()),
          lines_select: sqlFrag(rfLinesSelectSql()),
        }).then((rows) => rows.map(toDebtRoofFloorLineRow))
      : Promise.resolve([]),
    wanted.has("estimates")
      ? querySqlView<DbRow>(`${VIEW_ROOT}roof_floor_estimates`, {
          code,
          tenor,
          estimate_pivot: sqlFrag(rfEstimatePivotSql()),
          estimate_select: sqlFrag(rfEstimateSelectSql()),
        }).then((rows) => rows.map(toRfEstimateRow))
      : Promise.resolve([]),
  ]);
  return { lines, estimates };
}
