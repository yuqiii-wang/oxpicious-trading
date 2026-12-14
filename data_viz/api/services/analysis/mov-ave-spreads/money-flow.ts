/**
 * MA-Spread "money_flow" extras group — getMovAveSpreadMoneyFlow: one
 * security's money-flow indicator series (analysis.mov_ave_money_flow —
 * VWAP / MFI / CMF / A-D, the mov_ave_spread pipeline's money_flow step,
 * 2026-12-07) with the per-family AVAILABILITY verdict, PLUS the base
 * statistics the indicators are computed from (the MA-Spread page's
 * Money-Flow Bases button group draws them): tp (the typical price),
 * turnover (the day's trading amount), signed_flow (MFI's raw ±turnover)
 * and mfm (the money-flow multiplier) — computed in the view from the
 * joined bars source.
 *
 * The series carries every indicator column with the close / high / low /
 * turnover joined from the sec_type's own bars source and the A-D line
 * (the cumulative sum of the stored flow) — the whole history, the UI
 * slices via dataZoom.
 *
 * The availability facts (what the security's source carries: turnover,
 * the published high/low) come from the companion view and fold into one
 * verdict per indicator family. `ready` mirrors the analysis_signals
 * universe rule (a family is computed for a code where its source column
 * is defined on at least one row), so a READY family is exactly one the
 * signals pipeline builds rules for; a family that is not ready carries
 * the reason its OHLCV inputs are missing — the Short-Term Movs signal
 * pick disables that family's button and shows the reason. The reason
 * token is derived here (the SQL returns counts, never words); the UI
 * owns the display vocabulary.
 */
import { formatDate, toNum } from "@api/lib/db";
import { querySqlView, sqlFrag } from "@api/lib/sql-views";
import { codeVariants } from "@api/lib/classify-etf";
import { stripped } from "@api/services/analysis/_shared";
import { labelDecodeSql, LABEL_CODE } from "@api/services/infra/label-codes";
import type { QueryResultRow } from "pg";
import type {
  MaSpreadSecType,
  MoneyFlowFamily,
  MoneyFlowUnavailableReason,
  MovAveSpreadMoneyFlowAvailability,
  MovAveSpreadMoneyFlowFamilyAvailability,
  MovAveSpreadMoneyFlowGroup,
  MovAveSpreadMoneyFlowRow,
  OhlcvInputMode,
} from "@shared/types";
import {
  SEC_SOURCES,
  chartCtesSql,
  chartJoinSql,
  normalizeSecType,
  secTypeParam,
  type ChartSourceTable,
  type SecSource,
} from "./sec-sources.js";

const SERIES_VIEW =
  "data_viz/api/services/analysis/mov-ave-spreads/extras/money_flow";
const AVAILABILITY_VIEW =
  "data_viz/api/services/analysis/mov-ave-spreads/extras/money_flow_availability";

/** The FLOAT8 series columns the series view returns (the row mapper
 *  walks them so the DB contract and the TS type stay paired): the
 *  stored indicator columns + the A-D line + the four BASE columns the
 *  view computes (tp / turnover / signed_flow / mfm — the Money-Flow
 *  Bases group's curves). */
const INDICATOR_COLUMNS = [
  "vwap_20", "vwap_60", "vwap_month", "vwap_20_sd", "vwap_20_dev",
  "mfi_6", "mfi_10", "mfi_14", "mfi_20",
  "ad_mfv",
  "cmf_10", "cmf_20", "cmf_50",
  "ad_osc",
  "ad_line",
  "tp", "turnover", "signed_flow", "mfm",
] as const;

/** The ohlcv_input label domain in order (static.label_dim codes 0..3) —
 *  EVERY mode-keyed name below derives from this list (the availability
 *  view's args and its count columns share the label). */
const INPUT_MODES = ["ohlcv", "close_volume", "ohlc_only", "close_only"] as const;
type InputMode = (typeof INPUT_MODES)[number];

/** The SMALLINT code of one input mode. LABEL_CODE types its values as a
 *  plain string index, so a misspelled label would otherwise bind NULL
 *  and count every row out silently (caught by the 2026-12-08 payload
 *  check) — the lookup is validated and fails loudly instead. */
function inputModeCode(mode: InputMode): number {
  const code = LABEL_CODE.ohlcv_input[mode];
  if (code === undefined) {
    throw new Error(`ohlcv_input has no label '${mode}' in LABEL_CODE`);
  }
  return code;
}

/** The four indicator families in registry order — each one's readiness
 *  rides its source column (the same column the analysis_signals
 *  universe rule reads: MONEY_FLOW_READY_SQL). */
const FAMILY_READY_ROWS: Record<MoneyFlowFamily, string> = {
  vwap: "rows_vwap",
  mfi: "rows_mfi",
  cmf: "rows_cmf",
  ad: "rows_ad",
};
const FAMILY_READY_DATE: Record<MoneyFlowFamily, string> = {
  vwap: "latest_vwap_date",
  mfi: "latest_mfi_date",
  cmf: "latest_cmf_date",
  ad: "latest_ad_date",
};

/** The availability view's per-mode code args (m_<mode>), one per input
 *  mode in registry order. */
function inputModeArgs(): Record<string, number> {
  const args: Record<string, number> = {};
  for (const m of INPUT_MODES) {
    args[`m_${m}`] = inputModeCode(m);
  }
  return args;
}

/** The bars tables the series expressions read — the prefetched-CTE set
 *  the series joins: every table ANY of the price / high / low /
 *  turnover expressions references (the turnover leg adds the
 *  liquidity-margin table on etf / stock). */
function seriesTables(src: SecSource, turnoverExpr: string): ChartSourceTable[] {
  const exprs = [src.priceExpr, src.highExpr, src.lowExpr, turnoverExpr];
  return src.chartTables.filter((t) =>
    exprs.some((e) => e.includes(`${t.alias}.`)),
  );
}

/** The turnover basis of the base columns. Equity scopes read the house
 *  trading amount; INDUSTRY / MACRO pass NULL — their pipeline sources
 *  read no turnover (the money-flow table stores ohl_only there), and
 *  serving the composite's total_trading_amount would disagree with the
 *  stored indicators (the base curves would show a volume the signals
 *  never weighted). */
function turnoverExprFor(secType: MaSpreadSecType, src: SecSource): string {
  return secType === "industry" || secType === "macro"
    ? "NULL::double precision"
    : src.tradingAmtExpr;
}

type DbSeriesRow = QueryResultRow & {
  date: Date | string;
  close: number | string | null;
  input_mode: string | null;
} & Record<(typeof INDICATOR_COLUMNS)[number], number | string | null>;

interface DbAvailabilityRow extends QueryResultRow {
  rows_total: number | string;
  latest_date: Date | string | null;
  rows_ohlcv: number | string;
  rows_close_volume: number | string;
  rows_ohlc_only: number | string;
  rows_close_only: number | string;
  recent_ohlcv: number | string;
  recent_close_volume: number | string;
  recent_ohlc_only: number | string;
  recent_close_only: number | string;
  rows_vwap: number | string;
  latest_vwap_date: Date | string | null;
  rows_mfi: number | string;
  latest_mfi_date: Date | string | null;
  rows_cmf: number | string;
  latest_cmf_date: Date | string | null;
  rows_ad: number | string;
  latest_ad_date: Date | string | null;
}

function toSeriesRow(r: DbSeriesRow): MovAveSpreadMoneyFlowRow {
  const row: Record<string, unknown> = {
    date: formatDate(r.date),
    close: toNum(r.close),
    input_mode: (r.input_mode ?? null) as OhlcvInputMode | null,
  };
  for (const col of INDICATOR_COLUMNS) {
    row[col] = toNum(r[col]);
  }
  return row as unknown as MovAveSpreadMoneyFlowRow;
}

/** Why a family is not computable from the security's rows — read off
 *  the input-mode histograms: turnover is the ohlcv + close_volume
 *  rows, the published range the ohlcv + ohlc_only rows (ohlcv rows
 *  carry both). vwap / mfi need turnover; cmf / ad need turnover AND
 *  the range. Rows carrying the inputs but too few for the window read
 *  "warmup"; a security with no rows at all reads "no_data". */
function unavailableReason(
  family: MoneyFlowFamily,
  a: DbAvailabilityRow,
): MoneyFlowUnavailableReason | null {
  if ((toNum(a.rows_total) ?? 0) === 0) return "no_data";
  const both = toNum(a.rows_ohlcv) ?? 0;
  const turnover = both + (toNum(a.rows_close_volume) ?? 0);
  const range = both + (toNum(a.rows_ohlc_only) ?? 0);
  if (turnover === 0 && range === 0) return "no_turnover";
  if (family === "cmf" || family === "ad") {
    // the close + volume source publishes no high/low
    if (range === 0) return "no_range";
    // the OHLC-only source publishes no turnover
    if (both === 0) return "no_turnover";
  } else if (turnover === 0) {
    return "no_turnover";
  }
  return "warmup";
}

function toFamilyAvailability(
  family: MoneyFlowFamily,
  a: DbAvailabilityRow,
): MovAveSpreadMoneyFlowFamilyAvailability {
  const rows = toNum(a[FAMILY_READY_ROWS[family]]) ?? 0;
  const reason = rows > 0 ? null : unavailableReason(family, a);
  return {
    family,
    ready: rows > 0,
    rows,
    latest_date: a[FAMILY_READY_DATE[family]] == null
      ? null
      : formatDate(a[FAMILY_READY_DATE[family]] as Date | string),
    reason,
  };
}

function toAvailability(a: DbAvailabilityRow | undefined):
  MovAveSpreadMoneyFlowAvailability {
  const empty: MovAveSpreadMoneyFlowAvailability = {
    rows_total: 0,
    latest_date: null,
    modes: { ohlcv: 0, close_volume: 0, ohlc_only: 0, close_only: 0 },
    recent_modes: { ohlcv: 0, close_volume: 0, ohlc_only: 0, close_only: 0 },
    families: {
      vwap: { family: "vwap", ready: false, rows: 0, latest_date: null, reason: "no_data" },
      mfi: { family: "mfi", ready: false, rows: 0, latest_date: null, reason: "no_data" },
      cmf: { family: "cmf", ready: false, rows: 0, latest_date: null, reason: "no_data" },
      ad: { family: "ad", ready: false, rows: 0, latest_date: null, reason: "no_data" },
    },
  };
  if (a == null) return empty;
  const modes = {} as Record<OhlcvInputMode, number>;
  const recentModes = {} as Record<OhlcvInputMode, number>;
  for (const m of INPUT_MODES) {
    modes[m] = toNum(a[`rows_${m}`]) ?? 0;
    recentModes[m] = toNum(a[`recent_${m}`]) ?? 0;
  }
  return {
    rows_total: toNum(a.rows_total) ?? 0,
    latest_date: a.latest_date == null ? null : formatDate(a.latest_date),
    modes,
    recent_modes: recentModes,
    families: {
      vwap: toFamilyAvailability("vwap", a),
      mfi: toFamilyAvailability("mfi", a),
      cmf: toFamilyAvailability("cmf", a),
      ad: toFamilyAvailability("ad", a),
    },
  };
}

/** The "money_flow" group: the security's full money-flow series (the
 *  indicators + the base statistics) + the per-family availability
 *  verdict. Served by GET /extras (the dispatcher in extras.ts) — the
 *  Short-Term Movs signals panel fetches it for the money-flow families'
 *  pick state and trigger-source chart; the MA-Spread page's Money-Flow
 *  Bases group draws the base columns. */
export async function getMovAveSpreadMoneyFlow(
  rawCode: string,
  rawSecType: string | undefined | null,
): Promise<MovAveSpreadMoneyFlowGroup> {
  const secType = normalizeSecType(rawSecType);
  const target = stripped(rawCode);
  const variants = codeVariants(target);
  const src = SEC_SOURCES[secType];
  const secTypeValue = secTypeParam(secType);
  const turnoverExpr = turnoverExprFor(secType, src);
  const [seriesRows, availabilityRows] = await Promise.all([
    querySqlView<DbSeriesRow>(SERIES_VIEW, {
      sec_type: secTypeValue,
      codes: variants,
      chart_ctes: sqlFrag(chartCtesSql(seriesTables(src, turnoverExpr))),
      chart_joins: sqlFrag(chartJoinSql(seriesTables(src, turnoverExpr))),
      price_expr: sqlFrag(src.priceExpr),
      high_expr: sqlFrag(src.highExpr),
      low_expr: sqlFrag(src.lowExpr),
      turnover_expr: sqlFrag(turnoverExpr),
      input_mode_decode: sqlFrag(labelDecodeSql("ohlcv_input", "f.input_mode")),
    }),
    querySqlView<DbAvailabilityRow>(AVAILABILITY_VIEW, {
      sec_type: secTypeValue,
      codes: variants,
      ...inputModeArgs(),
    }),
  ]);
  return {
    rows: seriesRows.map(toSeriesRow),
    availability: toAvailability(availabilityRows[0]),
  };
}
