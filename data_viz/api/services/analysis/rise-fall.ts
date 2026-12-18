/**
 * Rise/Fall Asymmetry (composite analysis) — how fast a security RISES
 * vs how fast it FALLS, and how many relief rallies the falls carry.
 *
 * Sources (built by `python -m analysis.analysis_composites --rf-only`):
 *   - analysis_composites.rise_fall_daily   per-day trailing-252-row
 *     gauges (speed_ratio = median rise speed / median |fall speed|,
 *     dur_ratio, relief_rate, retracement_frac, daily-move shape,
 *     gap/jump asymmetry + own-history percentile ranks + the
 *     speed_state / relief_state label codes);
 *   - analysis_composites.rise_fall_legs    the confirmed zigzag legs;
 *   - analysis_composites.rise_fall_reliefs the >=2% relief moves inside
 *     legs (fall: rebound rallies; rise: pullbacks).
 *
 * The state/side codes decode through the label index in the views; the
 * close line for the legs chart comes from the sec_type's own stats
 * table (ETF adjusted close — the ma-spread source convention).
 */
import { queryRows, formatDate, toNum } from "../../lib/db.js";
import { renderSqlView, sqlFrag } from "@api/lib/sql-views";
import { MAX_LOOKBACK_DAYS } from "../../lib/lookback.js";
import { HttpError } from "@api/lib/http";
import { LABEL_CODE, labelDecodeSql } from "../infra/label-codes.js";
import type { QueryResultRow } from "pg";
import type {
  RiseFallClosePoint,
  RiseFallCodesPage,
  RiseFallDailyRow,
  RiseFallDailyResponse,
  RiseFallLegRow,
  RiseFallLegsResponse,
  RiseFallReliefRow,
  RiseFallReliefsResponse,
  RiseFallSecType,
} from "../../../shared/types.js";

const VALID_SEC_TYPES: ReadonlySet<RiseFallSecType> = new Set([
  "etf",
  "index",
  "stock",
]);

/** The stored sec_type SMALLINT code (the label-code contract). */
function secTypeCode(st: RiseFallSecType): number {
  return LABEL_CODE.sec_type[st];
}

/** An invalid sec_type is a CLIENT error (400 INVALID_PARAM). */
export function normalizeRiseFallSecType(
  raw: string | undefined | null,
): RiseFallSecType {
  const v = (raw ?? "").trim().toLowerCase();
  if (!VALID_SEC_TYPES.has(v as RiseFallSecType)) {
    throw HttpError.invalidParam(
      "sec_type",
      `got '${raw ?? ""}'. Expected 'etf', 'index', or 'stock'.`,
    );
  }
  return v as RiseFallSecType;
}

/** The chart/history window: capped at the 5y MAX_LOOKBACK days. */
function windowFrom(rawDays: string | undefined | null): string {
  const n = Number.parseInt(rawDays ?? "", 10);
  const days = Number.isFinite(n) && n > 0 ? Math.min(n, MAX_LOOKBACK_DAYS) : MAX_LOOKBACK_DAYS;
  const d = new Date();
  d.setDate(d.getDate() - days);
  return d.toISOString().slice(0, 10);
}

// ----------------------------------------------------------------------------
//  GET daily — one security's per-day gauges (the asymmetry time series)
// ----------------------------------------------------------------------------
interface DbRiseFallDailyRow extends QueryResultRow {
  code: string;
  date: Date | string;
  n_rows: number | null;
  n_rise_legs: number | null;
  n_fall_legs: number | null;
  speed_ratio: string | number | null;
  dur_ratio: string | number | null;
  relief_rate: string | number | null;
  retracement_frac: string | number | null;
  relief_early_share: string | number | null;
  med_rise_speed_bp: string | number | null;
  med_fall_speed_bp: string | number | null;
  med_rise_days: string | number | null;
  med_fall_days: string | number | null;
  updown_ratio: string | number | null;
  up_day_share: string | number | null;
  var_up_share: string | number | null;
  skew: string | number | null;
  gap_ratio: string | number | null;
  gap_up_bp: string | number | null;
  gap_dn_bp: string | number | null;
  jump_ratio: string | number | null;
  onr_net_share: string | number | null;
  speed_ratio_pct_rank: string | number | null;
  dur_ratio_pct_rank: string | number | null;
  relief_rate_pct_rank: string | number | null;
  retracement_frac_pct_rank: string | number | null;
  gap_ratio_pct_rank: string | number | null;
  var_up_share_pct_rank: string | number | null;
  speed_state: number | null;
  speed_state_label: string | null;
  relief_state: number | null;
  relief_state_label: string | null;
}

export async function getRiseFallDaily(
  rawSecType: string | undefined | null,
  rawCode: string | undefined | null,
  rawDays: string | undefined | null,
): Promise<RiseFallDailyResponse> {
  const secType = normalizeRiseFallSecType(rawSecType);
  const code = (rawCode ?? "").trim();
  if (!code) throw HttpError.invalidParam("code", "required");
  const dateFrom = windowFrom(rawDays);
  const { sql, params } = renderSqlView(
    "data_viz/api/services/analysis/rise-fall/daily",
    {
      sec_type_code: secTypeCode(secType),
      code,
      date_from: dateFrom,
      speed_state_decode: sqlFrag(
        labelDecodeSql("rf_speed_state", "t.speed_state"),
      ),
      relief_state_decode: sqlFrag(
        labelDecodeSql("rf_relief_state", "t.relief_state"),
      ),
    },
  );
  const rows = await queryRows<DbRiseFallDailyRow>(sql, params);
  const daily: RiseFallDailyRow[] = rows.map((r) => ({
    date: formatDate(r.date),
    n_rows: r.n_rows,
    n_rise_legs: r.n_rise_legs,
    n_fall_legs: r.n_fall_legs,
    speed_ratio: toNum(r.speed_ratio),
    dur_ratio: toNum(r.dur_ratio),
    relief_rate: toNum(r.relief_rate),
    retracement_frac: toNum(r.retracement_frac),
    relief_early_share: toNum(r.relief_early_share),
    med_rise_speed_bp: toNum(r.med_rise_speed_bp),
    med_fall_speed_bp: toNum(r.med_fall_speed_bp),
    med_rise_days: toNum(r.med_rise_days),
    med_fall_days: toNum(r.med_fall_days),
    updown_ratio: toNum(r.updown_ratio),
    up_day_share: toNum(r.up_day_share),
    var_up_share: toNum(r.var_up_share),
    skew: toNum(r.skew),
    gap_ratio: toNum(r.gap_ratio),
    gap_up_bp: toNum(r.gap_up_bp),
    gap_dn_bp: toNum(r.gap_dn_bp),
    jump_ratio: toNum(r.jump_ratio),
    onr_net_share: toNum(r.onr_net_share),
    speed_ratio_pct_rank: toNum(r.speed_ratio_pct_rank),
    dur_ratio_pct_rank: toNum(r.dur_ratio_pct_rank),
    relief_rate_pct_rank: toNum(r.relief_rate_pct_rank),
    retracement_frac_pct_rank: toNum(r.retracement_frac_pct_rank),
    gap_ratio_pct_rank: toNum(r.gap_ratio_pct_rank),
    var_up_share_pct_rank: toNum(r.var_up_share_pct_rank),
    speed_state: r.speed_state,
    speed_state_label: r.speed_state_label,
    relief_state: r.relief_state,
    relief_state_label: r.relief_state_label,
  }));
  return { sec_type: secType, code, date_from: dateFrom, daily };
}

// ----------------------------------------------------------------------------
//  GET legs — one security's zigzag legs in the window
// ----------------------------------------------------------------------------
interface DbRiseFallLegRow extends QueryResultRow {
  code: string;
  start_date: Date | string;
  end_date: Date | string;
  confirm_date: Date | string | null;
  side: number;
  side_label: string;
  chg_pct: string | number | null;
  days: number;
  speed_bp: string | number | null;
  relief_count: number;
  relief_total_pct: string | number | null;
  relief_max_pct: string | number | null;
  relief_med_days: string | number | null;
  relief_early_share: string | number | null;
  retracement_frac: string | number | null;
  mae_pct: string | number | null;
}

export async function getRiseFallLegs(
  rawSecType: string | undefined | null,
  rawCode: string | undefined | null,
  rawDays: string | undefined | null,
): Promise<RiseFallLegsResponse> {
  const secType = normalizeRiseFallSecType(rawSecType);
  const code = (rawCode ?? "").trim();
  if (!code) throw HttpError.invalidParam("code", "required");
  const dateFrom = windowFrom(rawDays);
  const { sql, params } = renderSqlView(
    "data_viz/api/services/analysis/rise-fall/legs",
    {
      sec_type_code: secTypeCode(secType),
      code,
      date_from: dateFrom,
      side_decode: sqlFrag(labelDecodeSql("rf_leg_side", "t.side")),
    },
  );
  const rows = await queryRows<DbRiseFallLegRow>(sql, params);
  const legs: RiseFallLegRow[] = rows.map((r) => ({
    start_date: formatDate(r.start_date),
    end_date: formatDate(r.end_date),
    confirm_date: r.confirm_date == null ? null : formatDate(r.confirm_date),
    side: r.side,
    side_label: r.side_label,
    chg_pct: toNum(r.chg_pct),
    days: r.days,
    speed_bp: toNum(r.speed_bp),
    relief_count: r.relief_count,
    relief_total_pct: toNum(r.relief_total_pct),
    relief_max_pct: toNum(r.relief_max_pct),
    relief_med_days: toNum(r.relief_med_days),
    relief_early_share: toNum(r.relief_early_share),
    retracement_frac: toNum(r.retracement_frac),
    mae_pct: toNum(r.mae_pct),
  }));
  return { sec_type: secType, code, date_from: dateFrom, legs };
}

// ----------------------------------------------------------------------------
//  GET reliefs — one security's relief moves inside legs in the window
// ----------------------------------------------------------------------------
interface DbRiseFallReliefRow extends QueryResultRow {
  code: string;
  leg_start_date: Date | string;
  side: number;
  side_label: string;
  start_date: Date | string;
  end_date: Date | string;
  size_pct: string | number;
  days: number;
  first_half: boolean;
}

export async function getRiseFallReliefs(
  rawSecType: string | undefined | null,
  rawCode: string | undefined | null,
  rawDays: string | undefined | null,
): Promise<RiseFallReliefsResponse> {
  const secType = normalizeRiseFallSecType(rawSecType);
  const code = (rawCode ?? "").trim();
  if (!code) throw HttpError.invalidParam("code", "required");
  const dateFrom = windowFrom(rawDays);
  const { sql, params } = renderSqlView(
    "data_viz/api/services/analysis/rise-fall/reliefs",
    {
      sec_type_code: secTypeCode(secType),
      code,
      date_from: dateFrom,
      side_decode: sqlFrag(labelDecodeSql("rf_leg_side", "t.side")),
    },
  );
  const rows = await queryRows<DbRiseFallReliefRow>(sql, params);
  const reliefs: RiseFallReliefRow[] = rows.map((r) => ({
    leg_start_date: formatDate(r.leg_start_date),
    side: r.side,
    side_label: r.side_label,
    start_date: formatDate(r.start_date),
    end_date: formatDate(r.end_date),
    size_pct: toNum(r.size_pct) ?? 0,
    days: r.days,
    first_half: r.first_half,
  }));
  return { sec_type: secType, code, date_from: dateFrom, reliefs };
}

// ----------------------------------------------------------------------------
//  GET close — the sec_type's own price series for the legs chart
// ----------------------------------------------------------------------------
interface DbRiseFallCloseRow extends QueryResultRow {
  code: string;
  date: Date | string;
  close: string | number;
}

export async function getRiseFallClose(
  rawSecType: string | undefined | null,
  rawCode: string | undefined | null,
  rawDays: string | undefined | null,
): Promise<{ sec_type: RiseFallSecType; code: string; close: RiseFallClosePoint[] }> {
  const secType = normalizeRiseFallSecType(rawSecType);
  const code = (rawCode ?? "").trim();
  if (!code) throw HttpError.invalidParam("code", "required");
  const dateFrom = windowFrom(rawDays);
  const viewName = `data_viz/api/services/analysis/rise-fall/close_${secType}`;
  const { sql, params } = renderSqlView(viewName, { code, date_from: dateFrom });
  const rows = await queryRows<DbRiseFallCloseRow>(sql, params);
  const close: RiseFallClosePoint[] = rows.map((r) => ({
    date: formatDate(r.date),
    close: toNum(r.close) ?? 0,
  }));
  return { sec_type: secType, code, close };
}

// ----------------------------------------------------------------------------
//  GET codes — the cross-code snapshot (each code's LATEST gauge row of
//  the sec_type), server-paginated 20/page (the row-scan list rule; the
//  page bound lives in the view's LIMIT/OFFSET).
// ----------------------------------------------------------------------------
interface DbRiseFallCodeRow extends QueryResultRow {
  code: string;
  date: Date | string;
  n_rows: number | null;
  n_rise_legs: number | null;
  n_fall_legs: number | null;
  speed_ratio: string | number | null;
  dur_ratio: string | number | null;
  relief_rate: string | number | null;
  retracement_frac: string | number | null;
  relief_early_share: string | number | null;
  updown_ratio: string | number | null;
  up_day_share: string | number | null;
  var_up_share: string | number | null;
  skew: string | number | null;
  gap_ratio: string | number | null;
  gap_up_bp: string | number | null;
  gap_dn_bp: string | number | null;
  jump_ratio: string | number | null;
  speed_ratio_pct_rank: string | number | null;
  gap_ratio_pct_rank: string | number | null;
  speed_state: number | null;
  relief_state: number | null;
  total_rows: number | string;
  sec_name: string | null;
  speed_state_label: string | null;
  relief_state_label: string | null;
}

const DEFAULT_PAGE_SIZE = 20;
const MAX_PAGE_SIZE = 100;

export async function getRiseFallCodes(
  rawSecType: string | undefined | null,
  rawPage: string | undefined | null,
  rawPageSize: string | undefined | null,
): Promise<RiseFallCodesPage> {
  const secType = normalizeRiseFallSecType(rawSecType);
  const page = Math.max(1, Number.parseInt(rawPage ?? "", 10) || 1);
  const pageSize = Math.min(
    MAX_PAGE_SIZE,
    Math.max(1, Number.parseInt(rawPageSize ?? "", 10) || DEFAULT_PAGE_SIZE),
  );
  const { sql, params } = renderSqlView(
    "data_viz/api/services/analysis/rise-fall/codes",
    {
      sec_type_code: secTypeCode(secType),
      sec_type_text: secType,
      limit: pageSize,
      offset: (page - 1) * pageSize,
      speed_state_decode: sqlFrag(
        labelDecodeSql("rf_speed_state", "l.speed_state"),
      ),
      relief_state_decode: sqlFrag(
        labelDecodeSql("rf_relief_state", "l.relief_state"),
      ),
    },
  );
  const rows = await queryRows<DbRiseFallCodeRow>(sql, params);
  const total = rows.length > 0 ? Number(rows[0].total_rows) : 0;
  const codes = rows.map((r) => ({
    code: r.code,
    sec_name: r.sec_name,
    date: formatDate(r.date),
    n_rows: r.n_rows,
    n_rise_legs: r.n_rise_legs,
    n_fall_legs: r.n_fall_legs,
    speed_ratio: toNum(r.speed_ratio),
    dur_ratio: toNum(r.dur_ratio),
    relief_rate: toNum(r.relief_rate),
    retracement_frac: toNum(r.retracement_frac),
    relief_early_share: toNum(r.relief_early_share),
    updown_ratio: toNum(r.updown_ratio),
    up_day_share: toNum(r.up_day_share),
    var_up_share: toNum(r.var_up_share),
    skew: toNum(r.skew),
    gap_ratio: toNum(r.gap_ratio),
    gap_up_bp: toNum(r.gap_up_bp),
    gap_dn_bp: toNum(r.gap_dn_bp),
    jump_ratio: toNum(r.jump_ratio),
    speed_ratio_pct_rank: toNum(r.speed_ratio_pct_rank),
    gap_ratio_pct_rank: toNum(r.gap_ratio_pct_rank),
    speed_state: r.speed_state,
    speed_state_label: r.speed_state_label,
    relief_state: r.relief_state,
    relief_state_label: r.relief_state_label,
  }));
  return {
    sec_type: secType,
    page,
    page_size: pageSize,
    total,
    codes,
  };
}
