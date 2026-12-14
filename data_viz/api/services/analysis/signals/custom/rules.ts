/**
 * Signals Custom RULES + HISTORY service — the Analysis Signals "Custom"
 * page's readers (2026-12-10), modelled on signals/risks/rules.ts.
 *
 * Reads analysis_signals.custom_rules (the constant rule rows with the
 * informational evidence in rule_params) and analysis_signals
 * .custom_signals (the fired events with the stretch's cutoff date).
 * The freshness pair (last_date = the newest rules rewrite date;
 * source_last_date = the code's newest bar) feeds the page's ad-hoc run
 * button — the EVENTS are sparse by design and never a freshness signal.
 *
 * The NO-ACTION rule no_jump (sub type 6604, 2026-12-13) rides the same
 * two readers unchanged: its rule rows carry the 2-year audit that set
 * the bar in rule_params.audit beside the fixed negative confidence_bp,
 * and its events carry that negative confidence (NO BUY / NO SELL — the
 * page's chip + marker reading; the mapper passes the sign through).
 * The ONE-SIDED no-action rules (6605..6609, the same day) ride them
 * unchanged too: one rule row + one event side each (the action the
 * rule advises against), rule_params carrying the study record
 * (`study`) beside the same fixed negative confidence_bp; their sub
 * types decode through the label index like every other.
 *
 * Views: sql_views/data_viz/api/services/analysis/signals/custom/
 * {rules, history}.
 */
import { formatDate, toNum } from "@api/lib/db";
import { querySqlView, sqlFrag } from "@api/lib/sql-views";
import { labelDecodeSql } from "@api/services/infra/label-codes";
import type { QueryResultRow } from "pg";
import type {
  CustomHistoryResponse,
  CustomRule,
  CustomRuleParams,
  CustomRulesResponse,
  CustomSecType,
  CustomSignal,
} from "@shared/types";
import {
  isPlainObject,
  normalizeCustomSecKey,
  toIso,
  toJsonObject,
  type CustomSecKey,
} from "./_key.js";

const RULES_VIEW = "data_viz/api/services/analysis/signals/custom/rules";
const HISTORY_VIEW =
  "data_viz/api/services/analysis/signals/custom/history";

/** The sec_type's own base bars table (the source frontier side of the
 *  freshness pair — the same admission the pipeline's PRICE_SOURCE
 *  reads). */
const SOURCE_TABLE: Record<CustomSecType, string> = {
  index: "stats.index_basic_stats",
  etf: "stats.etf_basic_stats",
  stock: "stats.stock_basic_stats",
};

interface DbRuleRow extends QueryResultRow {
  signal_type: number;
  signal_type_label: string | null;
  signal_sub_type: number;
  signal_sub_type_label: string | null;
  trend: number;
  trend_label: string | null;
  regime_state: number;
  regime_state_label: string | null;
  action: number;
  action_label: string | null;
  is_valid: boolean;
  rule_entry: string;
  rule_params: unknown;
  created_at: Date | string;
  last_date: string | null;
  source_last_date: string | null;
}

interface DbSignalRow extends QueryResultRow {
  date: string;
  signal_sub_type: number | string;
  signal_sub_type_label: string | null;
  action: number | string;
  action_label: string | null;
  trend: number;
  trend_label: string | null;
  signal: number | string | null;
  signal_reference: number | string | null;
  signal_excess: number | string | null;
  signal_excess_pct: number | string | null;
  confidence: number | string | null;
  confidence_pct: number | string | null;
  cutoff_date: string;
  stretch_days: number | string | null;
  side_share: number | string | null;
}

const toAction = (label: string | null): "buy" | "sell" =>
  label === "sell" ? "sell" : "buy";

/** The rule_params payload must carry the constant definition — a row
 *  missing it renders as an empty params (never a page error). */
function toRuleParams(v: unknown): CustomRuleParams | null {
  const obj = toJsonObject(v);
  if (obj === null || !isPlainObject(obj.performance)) return null;
  return obj as unknown as CustomRuleParams;
}

function toRule(r: DbRuleRow): CustomRule {
  return {
    signal_type: r.signal_type_label ?? String(r.signal_type),
    signal_sub_type: r.signal_sub_type_label ?? String(r.signal_sub_type),
    trend: r.trend_label ?? String(r.trend),
    regime_state: r.regime_state_label ?? String(r.regime_state),
    action: toAction(r.action_label),
    is_valid: r.is_valid === true,
    rule_entry: r.rule_entry,
    params: toRuleParams(r.rule_params) ?? ({} as CustomRuleParams),
    updated_at: toIso(r.created_at),
  };
}

function toSignal(r: DbSignalRow): CustomSignal {
  return {
    date: formatDate(r.date),
    signal_sub_type: r.signal_sub_type_label ?? String(r.signal_sub_type),
    action: toAction(r.action_label),
    trend: r.trend_label ?? String(r.trend),
    signal: toNum(r.signal) ?? 0,
    signal_reference: toNum(r.signal_reference) ?? 0,
    signal_excess: toNum(r.signal_excess) ?? 0,
    signal_excess_pct: toNum(r.signal_excess_pct),
    confidence: toNum(r.confidence) ?? 100,
    confidence_pct: toNum(r.confidence_pct) ?? 1,
    cutoff_date: formatDate(r.cutoff_date),
    stretch_days: toNum(r.stretch_days) ?? 0,
    side_share: toNum(r.side_share) ?? 0,
  };
}

export async function loadCustomRules(
  key: CustomSecKey,
): Promise<{ rules: CustomRule[]; lastDate: string | null;
            sourceLastDate: string | null }> {
  const rows = await querySqlView<DbRuleRow>(RULES_VIEW, {
    sec_type: key.secTypeCode,
    codes: key.codes,
    source_table: sqlFrag(SOURCE_TABLE[key.secType]),
    type_decode: sqlFrag(labelDecodeSql("signal_type", "r.signal_type")),
    sub_type_decode: sqlFrag(
      labelDecodeSql("signal_sub_type", "r.signal_sub_type"),
    ),
    action_decode: sqlFrag(labelDecodeSql("action", "r.action")),
    trend_decode: sqlFrag(labelDecodeSql("trend", "r.trend")),
    regime_decode: sqlFrag(labelDecodeSql("regime", "r.regime_state")),
  });
  const lastDates = rows.map((r) => r.last_date).filter(Boolean);
  const sourceDates = rows.map((r) => r.source_last_date).filter(Boolean);
  return {
    rules: rows.map(toRule),
    lastDate: lastDates.length > 0
      ? formatDate(lastDates.sort().at(-1))
      : null,
    sourceLastDate: sourceDates.length > 0
      ? formatDate(sourceDates.sort().at(-1))
      : null,
  };
}

export async function getCustomRules(
  rawSecType: string | undefined | null,
  rawCode: string | undefined | null,
): Promise<CustomRulesResponse> {
  const key = normalizeCustomSecKey(rawSecType, rawCode);
  const { rules, lastDate, sourceLastDate } = await loadCustomRules(key);
  return {
    sec_type: key.secType,
    code: key.code,
    rules,
    last_date: lastDate,
    source_last_date: sourceLastDate,
  };
}

export async function getCustomHistory(
  rawSecType: string | undefined | null,
  rawCode: string | undefined | null,
): Promise<CustomHistoryResponse> {
  const key = normalizeCustomSecKey(rawSecType, rawCode);
  const rows = await querySqlView<DbSignalRow>(HISTORY_VIEW, {
    sec_type: key.secTypeCode,
    codes: key.codes,
    sub_type_decode: sqlFrag(
      labelDecodeSql("signal_sub_type", "s.signal_sub_type"),
    ),
    action_decode: sqlFrag(labelDecodeSql("action", "s.action")),
    trend_decode: sqlFrag(labelDecodeSql("trend", "s.trend")),
  });
  return {
    sec_type: key.secType,
    code: key.code,
    signals: rows.map(toSignal),
  };
}
