/**
 * Holiday / weekend study service — the Commons Holiday page's readers
 * (/analysis/commons/holiday) over the three tables the weekly
 * analysis.holiday_study run writes: the (sec_type, scope) slices the
 * study holds, the latest session's position in the holiday calendar,
 * the closure profiles (weekend / short holiday / long holiday, each
 * side of the closure by session offset), every public-holiday event's
 * measured windows, and the per-session series. SQL lives in
 * database/sql_views/data_viz/api/services/analysis/holiday/study/;
 * label columns decode through static.label_dim (labelDecodeSql
 * fragments) — never a CASE map. Pure read: every figure is computed
 * by the pipeline, the page only aggregates for display.
 */
import { formatDate, toNum } from "@api/lib/db";
import { querySqlView, sqlFrag } from "@api/lib/sql-views";
import type { QueryResultRow } from "pg";
import { HttpError } from "@api/lib/http";
import { labelDecodeSql, LABEL_CODE } from "@api/services/infra/label-codes";
import type {
  HolidayEventBrief,
  HolidayEventRow,
  HolidayEventsResponse,
  HolidayKind,
  HolidayName,
  HolidayOverviewResponse,
  HolidayProfileCell,
  HolidayProfileResponse,
  HolidayScope,
  HolidayScopesResponse,
  HolidayScopeRow,
  HolidaySessionRow,
  HolidaySessionsResponse,
} from "@shared/types";

/** The sec_types the study covers (the pipeline's SEC_TYPE_SOURCES). */
export const HOLIDAY_SEC_TYPES = ["etf", "index", "stock"] as const;
export type HolidaySecType = (typeof HOLIDAY_SEC_TYPES)[number];

/** The farthest session offset the closure profiles carry on each
 *  side of a closure. */
const PROFILE_WINDOW = 10;

/** Sessions on each side of a public-holiday event the events table
 *  measures (pre5 / post5 windows). */
const EVENT_WINDOW = 5;

/** A weekend-baseline session must lie at least this many sessions
 *  from any public holiday, so a holiday's run-up does not leak into
 *  the weekend profile. */
const WEEKEND_CLEAR_DISTANCE = 10;

/** Parse + validate the sec_type query param (default "index"). */
export function normalizeHolidaySecType(
  raw: string | undefined | null,
): HolidaySecType {
  const v = (raw ?? "index").trim().toLowerCase();
  if ((HOLIDAY_SEC_TYPES as readonly string[]).includes(v)) {
    return v as HolidaySecType;
  }
  throw HttpError.invalidParam(
    "sec_type",
    `expected one of ${HOLIDAY_SEC_TYPES.join("|")}, got '${raw}'`,
  );
}

/** Parse + validate the scope query param (default "all") — the run
 *  scope vocabulary of static.label_dim 'code_scope'. */
export function normalizeHolidayScope(
  raw: string | undefined | null,
): HolidayScope {
  const v = (raw ?? "all").trim().toLowerCase();
  if (v in LABEL_CODE.code_scope) return v as HolidayScope;
  throw HttpError.invalidParam(
    "scope",
    `expected one of ${Object.keys(LABEL_CODE.code_scope).join("|")}, got '${raw}'`,
  );
}

interface DbScopeRow extends QueryResultRow {
  sec_type: number;
  sec_type_label: string;
  scope: number;
  scope_label: string;
  n_sessions: number;
  first_date: Date | string | null;
  last_date: Date | string | null;
}

/** One event's columns under a response prefix (next / holiday / prev). */
interface DbEventBrief {
  start: Date | string | null;
  end: Date | string | null;
  kind_label: string | null;
  name_label: string | null;
  name_to_label?: string | null;
  calendar_days: number | null;
  closed_sessions: number | null;
  blocks: number | null;
  span_days?: number | null;
  first_session_back?: Date | string | null;
}

interface DbOverviewRow extends QueryResultRow {
  coverage_start: Date | string;
  coverage_end: Date | string;
  latest_session: Date | string;
  weekday: number;
  to_offset: number | null;
  from_offset: number | null;
}

type DbProfileRow = QueryResultRow &
  Record<keyof Omit<HolidayProfileCell, "kind" | "side">, unknown> & {
    kind: number;
    kind_label: string;
    side: string;
  };

type DbEventRow = QueryResultRow &
  Record<string, unknown> & {
    start_date: Date | string;
    end_date: Date | string;
    kind_label: string | null;
    name_label: string | null;
    name_to_label: string | null;
    prev_session: Date | string;
    next_session: Date | string;
  };

type DbSessionRow = QueryResultRow & {
  date: Date | string;
  weekday: number;
  to_kind_label: string | null;
  to_name_label: string | null;
  from_kind_label: string | null;
  from_name_label: string | null;
  in_long_span: boolean;
};

function kindOf(label: string | null | undefined): HolidayKind | null {
  return (label as HolidayKind | null) ?? null;
}

function nameOf(label: string | null | undefined): HolidayName | null {
  return (label as HolidayName | null) ?? null;
}

/** Every (sec_type, scope) slice the study table holds. */
export async function listHolidayScopes(): Promise<HolidayScopesResponse> {
  const rows = await querySqlView<DbScopeRow>(
    "data_viz/api/services/analysis/holiday/study/scopes",
    {
      sec_type_label: sqlFrag(labelDecodeSql("sec_type", "s.sec_type")),
      scope_label: sqlFrag(labelDecodeSql("code_scope", "s.scope")),
    },
  );
  const scopes: HolidayScopeRow[] = rows.map((r) => ({
    sec_type: r.sec_type_label as HolidayScopeRow["sec_type"],
    scope: r.scope_label as HolidayScope,
    n_sessions: toNum(r.n_sessions) ?? 0,
    first_date: r.first_date ? formatDate(r.first_date) : null,
    last_date: r.last_date ? formatDate(r.last_date) : null,
  }));
  return { scopes };
}

/** Map one event's prefix-named columns to its brief (null when the
 *  event does not exist — no public holiday ahead inside the calendar). */
function briefOf(
  r: Record<string, unknown>,
  prefix: "next" | "prev",
): HolidayEventBrief | null {
  const pick = <K extends keyof DbEventBrief>(col: K): DbEventBrief[K] =>
    (r[`${prefix}_${col}`] as DbEventBrief[K]) ?? null;
  if (!pick("start")) return null;
  return {
    start_date: formatDate(pick("start")),
    end_date: formatDate(pick("end")),
    kind: kindOf(pick("kind_label")),
    name: nameOf(pick("name_label")),
    name_to: nameOf(pick("name_to_label")),
    calendar_days: toNum(pick("calendar_days")),
    closed_sessions: toNum(pick("closed_sessions")),
    blocks: toNum(pick("blocks")),
    span_days: toNum(pick("span_days")),
    first_session_back: pick("first_session_back")
      ? formatDate(pick("first_session_back"))
      : null,
  };
}

/** The latest studied session's position in the holiday calendar, with
 *  the next and the previous public-holiday event. */
export async function getHolidayOverview(
  rawSecType: string | undefined | null,
  rawScope: string | undefined | null,
): Promise<HolidayOverviewResponse> {
  const secType = normalizeHolidaySecType(rawSecType);
  const scope = normalizeHolidayScope(rawScope);
  const rows = await querySqlView<DbOverviewRow>(
    "data_viz/api/services/analysis/holiday/study/overview",
    {
      sec_type: LABEL_CODE.sec_type[secType],
      scope: LABEL_CODE.code_scope[scope],
      next_kind_label: sqlFrag(labelDecodeSql("holiday_kind", "n.kind")),
      next_name_label: sqlFrag(labelDecodeSql("holiday_name", "n.name")),
      next_name_to_label: sqlFrag(
        labelDecodeSql("holiday_name", "n.name_to"),
      ),
      prev_kind_label: sqlFrag(labelDecodeSql("holiday_kind", "p.kind")),
      prev_name_label: sqlFrag(labelDecodeSql("holiday_name", "p.name")),
      prev_name_to_label: sqlFrag(
        labelDecodeSql("holiday_name", "p.name_to"),
      ),
    },
  );
  if (rows.length === 0) {
    throw HttpError.notFound(
      `no holiday study rows for sec_type=${secType} scope=${scope} — the weekly analysis.holiday_study run has not populated this slice`,
    );
  }
  const r = rows[0] as DbOverviewRow & Record<string, unknown>;
  return {
    sec_type: secType,
    scope,
    coverage_start: formatDate(r.coverage_start),
    coverage_end: formatDate(r.coverage_end),
    latest_session: formatDate(r.latest_session),
    weekday: toNum(r.weekday) ?? 0,
    to_offset: toNum(r.to_offset),
    from_offset: toNum(r.from_offset),
    next: briefOf(r, "next"),
    prev: briefOf(r, "prev"),
  };
}

/** The closure profiles: each (class, side, offset) bucket aggregated
 *  over its sessions. */
export async function getHolidayProfile(
  rawSecType: string | undefined | null,
  rawScope: string | undefined | null,
): Promise<HolidayProfileResponse> {
  const secType = normalizeHolidaySecType(rawSecType);
  const scope = normalizeHolidayScope(rawScope);
  const rows = await querySqlView<DbProfileRow>(
    "data_viz/api/services/analysis/holiday/study/profile",
    {
      sec_type: LABEL_CODE.sec_type[secType],
      scope: LABEL_CODE.code_scope[scope],
      window: PROFILE_WINDOW,
      weekend_code: LABEL_CODE.holiday_kind.weekend,
      short_code: LABEL_CODE.holiday_kind.short_holiday,
      long_code: LABEL_CODE.holiday_kind.long_holiday,
      weekend_dist: WEEKEND_CLEAR_DISTANCE,
      weekend_kind_label: sqlFrag(
        labelDecodeSql("holiday_kind", String(LABEL_CODE.holiday_kind.weekend)),
      ),
      to_kind_label: sqlFrag(labelDecodeSql("holiday_kind", "b.to_kind")),
      from_kind_label: sqlFrag(labelDecodeSql("holiday_kind", "b.from_kind")),
    },
  );
  const cells: HolidayProfileCell[] = rows.map((r) => {
    const cell = {
      kind: kindOf(r.kind_label),
      side: r.side as "pre" | "post",
      offset: toNum(r.offset) ?? 0,
      n_sessions: toNum(r.n_sessions) ?? 0,
      n_amt: toNum(r.n_amt) ?? 0,
    } as HolidayProfileCell;
    for (const col of [
      "codes_median",
      "ret_median", "ret_mean", "ret_std", "ret_up_rate", "trimmed_median",
      "mean_ret_median", "up_ratio_median", "down_ratio_median",
      "amt_vs_ma20_median", "amt_vs_ma20_mean", "amt_thin_rate",
    ] as const) {
      (cell as unknown as Record<string, unknown>)[col] = toNum(r[col]);
    }
    return cell;
  });
  return { sec_type: secType, scope, window: PROFILE_WINDOW, cells };
}

/** Every public-holiday event with the slice's measured windows. */
export async function getHolidayEvents(
  rawSecType: string | undefined | null,
  rawScope: string | undefined | null,
): Promise<HolidayEventsResponse> {
  const secType = normalizeHolidaySecType(rawSecType);
  const scope = normalizeHolidayScope(rawScope);
  const rows = await querySqlView<DbEventRow>(
    "data_viz/api/services/analysis/holiday/study/events",
    {
      sec_type: LABEL_CODE.sec_type[secType],
      scope: LABEL_CODE.code_scope[scope],
      window: EVENT_WINDOW,
      weekend_code: LABEL_CODE.holiday_kind.weekend,
      kind_label: sqlFrag(labelDecodeSql("holiday_kind", "e.kind")),
      name_label: sqlFrag(labelDecodeSql("holiday_name", "e.name")),
      name_to_label: sqlFrag(labelDecodeSql("holiday_name", "e.name_to")),
    },
  );
  const events: HolidayEventRow[] = rows.map((r) => {
    const event = {
      start_date: formatDate(r.start_date),
      end_date: formatDate(r.end_date),
      kind: kindOf(r.kind_label),
      name: nameOf(r.name_label),
      name_to: nameOf(r.name_to_label),
      prev_session: formatDate(r.prev_session),
      next_session: formatDate(r.next_session),
    } as unknown as HolidayEventRow;
    for (const col of [
      "calendar_days", "closed_sessions", "blocks", "span_days",
      "n_pre", "pre5_ret", "pre5_trimmed", "eve_ret", "pre_down", "pre_amt",
      "n_post", "post5_ret", "post5_trimmed", "post1_ret", "post_down",
      "post_amt",
    ] as const) {
      (event as unknown as Record<string, unknown>)[col] = toNum(r[col]);
    }
    return event;
  });
  return { sec_type: secType, scope, window: EVENT_WINDOW, events };
}

/** One slice's per-session series with each session's holiday
 *  position. */
export async function getHolidaySessions(
  rawSecType: string | undefined | null,
  rawScope: string | undefined | null,
): Promise<HolidaySessionsResponse> {
  const secType = normalizeHolidaySecType(rawSecType);
  const scope = normalizeHolidayScope(rawScope);
  const rows = await querySqlView<DbSessionRow>(
    "data_viz/api/services/analysis/holiday/study/sessions",
    {
      sec_type: LABEL_CODE.sec_type[secType],
      scope: LABEL_CODE.code_scope[scope],
      to_kind_label: sqlFrag(labelDecodeSql("holiday_kind", "d.to_kind")),
      to_name_label: sqlFrag(labelDecodeSql("holiday_name", "d.to_name")),
      from_kind_label: sqlFrag(labelDecodeSql("holiday_kind", "d.from_kind")),
      from_name_label: sqlFrag(labelDecodeSql("holiday_name", "d.from_name")),
    },
  );
  const series: HolidaySessionRow[] = rows.map((r) => {
    const row = {
      date: formatDate(r.date),
      weekday: toNum(r.weekday) ?? 0,
      to_kind: kindOf(r.to_kind_label),
      to_name: nameOf(r.to_name_label),
      from_kind: kindOf(r.from_kind_label),
      from_name: nameOf(r.from_name_label),
      in_long_span: Boolean(r.in_long_span),
    } as unknown as HolidaySessionRow;
    for (const col of [
      "n_codes", "median_ret", "mean_ret", "trimmed_mean_ret", "up_ratio",
      "down_ratio", "turnover", "amt_vs_ma20", "to_offset", "from_offset",
    ] as const) {
      (row as unknown as Record<string, unknown>)[col] = toNum(r[col]);
    }
    return row;
  });
  return { sec_type: secType, scope, rows: series };
}
