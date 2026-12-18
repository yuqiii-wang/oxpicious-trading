/**
 * Signal Rules Audit (composite analysis) — the per-family census
 * (analysis_signals.signal_type_audit), the pairwise family overlap
 * (analysis_signals.signal_overlap_audit), the buy/sell side-balance
 * ladder (analysis_signals.signal_side_balance), the COMPOUNDING axis's
 * current-state census (signal_compounding_audit +
 * signal_compounding_pairs_audit) and the CONTINUOUS valuation / risk
 * per-year audits (valuation_audit / risk_audit).
 *
 * Source: built by `python -m analysis.signal_rules_audit`; the UI
 * refresh runs it via POST /api/analysis/signals-audit/run. Periods are
 * calendar years — the per-year views read the stored rows, the "all"
 * views SUM-re-aggregate (counts are additive across the disjoint year
 * buckets; ratios re-derive from the sums). The compounding census is
 * CURRENT-STATE (no period) and the continuous audits are period-scoped
 * ("all" resolves to the newest run-date year of the picked kind).
 */
import { formatDate, toNum } from "../../lib/db.js";
import { querySqlView, sqlFrag } from "@api/lib/sql-views";
import { encodeLabelParam, labelDecodeSql } from "../infra/label-codes.js";
import type { QueryResultRow } from "pg";
import type {
  SignalAuditMetaResponse,
  SignalAuditPeriodRow,
  SignalCompoundingAuditResponse,
  SignalCompoundingAuditRow,
  SignalCompoundingPairRow,
  SignalCompoundingPairsResponse,
  SignalContinuousAuditResponse,
  SignalContinuousAuditRow,
  SignalOverlapAuditResponse,
  SignalOverlapAuditRow,
  SignalSideBalanceResponse,
  SignalSideBalanceRow,
  SignalSideSplitResponse,
  SignalSideSplitRow,
  SignalSideStancePayload,
  SignalTypeAuditResponse,
  SignalTypeAuditRow,
} from "../../../shared/types.js";

/** The audit's supported security scopes (the pipeline's --sec-type). */
const SEC_TYPE_CHOICES = ["index", "etf", "stock"] as const;

function resolveSecType(raw: string | undefined): string {
  const s = (raw ?? "").trim();
  return (SEC_TYPE_CHOICES as readonly string[]).includes(s) ? s : "index";
}

function secTypeCode(raw: string | undefined): number {
  const code = encodeLabelParam("sec_type", resolveSecType(raw));
  return code ?? 1; // index
}

/** `period` request param → the calendar year, or "all". */
function resolvePeriod(raw: string | undefined): number | "all" {
  const s = (raw ?? "").trim().toLowerCase();
  if (s === "" || s === "all") return "all";
  const n = Number.parseInt(s, 10);
  return Number.isFinite(n) && n >= 1970 && n <= 2999 ? n : "all";
}

function overlapViewName(period: number | "all"): string {
  return period === "all"
    ? "data_viz/api/services/analysis/signal-rules-audit/overlap-all"
    : "data_viz/api/services/analysis/signal-rules-audit/overlap-year";
}

function summaryViewName(period: number | "all"): string {
  return period === "all"
    ? "data_viz/api/services/analysis/signal-rules-audit/summary-all"
    : "data_viz/api/services/analysis/signal-rules-audit/summary-year";
}

// ----------------------------------------------------------------------------
//  GET meta — the period selector basis: every YEAR period present in the
//  census at the scope, with bounds / universe / family + event totals.
// ----------------------------------------------------------------------------
interface DbMetaRow extends QueryResultRow {
  period: number;
  period_start: Date | string;
  period_end: Date | string;
  signal_universe: string | number;
  n_families: number;
  n_events: string | number;
  computed_at: Date | string;
}

export async function getSignalAuditMeta(
  rawSecType: string | undefined,
): Promise<SignalAuditMetaResponse> {
  const secType = resolveSecType(rawSecType);
  const rows = await querySqlView<DbMetaRow>(
    "data_viz/api/services/analysis/signal-rules-audit/meta",
    { sec_type: secTypeCode(rawSecType) },
  );

  const periods: SignalAuditPeriodRow[] = rows.map((r) => ({
    period: r.period,
    period_start: formatDate(r.period_start),
    period_end: formatDate(r.period_end),
    signal_universe: toNum(r.signal_universe) ?? 0,
    n_families: r.n_families,
    n_events: toNum(r.n_events) ?? 0,
    computed_at: new Date(r.computed_at).toISOString(),
  }));

  return { sec_type: secType, rows: periods };
}

// ----------------------------------------------------------------------------
//  GET summary — one row per family per period (or the all-history sum).
// ----------------------------------------------------------------------------
interface DbSummaryRow extends QueryResultRow {
  period?: number;
  period_start: Date | string;
  period_end: Date | string;
  signal_type: number;
  signal_type_label: string | null;
  n_events: string | number;
  n_buy: string | number;
  n_sell: string | number;
  n_codes: string | number;
  n_days: string | number;
  signal_universe: string | number;
  first_date: Date | string;
  last_date: Date | string;
  conf_buy_bp: string | number | null;
  conf_sell_bp: string | number | null;
}

export async function getSignalTypeSummary(
  rawSecType: string | undefined,
  rawPeriod: string | undefined,
): Promise<SignalTypeAuditResponse> {
  const secType = resolveSecType(rawSecType);
  const period = resolvePeriod(rawPeriod);
  const secCode = secTypeCode(rawSecType);

  const rows = await querySqlView<DbSummaryRow>(
    summaryViewName(period),
    period === "all"
      ? {
          sec_type: secCode,
          signal_type_decode: sqlFrag(
            labelDecodeSql("signal_type", "p.signal_type"),
          ),
        }
      : {
          sec_type: secCode,
          period,
          signal_type_decode: sqlFrag(
            labelDecodeSql("signal_type", "t.signal_type"),
          ),
        },
  );

  const summary: SignalTypeAuditRow[] = rows.map((r) => ({
    period: period === "all" ? 0 : (r.period ?? period),
    period_start: formatDate(r.period_start),
    period_end: formatDate(r.period_end),
    signal_type: r.signal_type,
    signal_type_label: r.signal_type_label,
    n_events: toNum(r.n_events) ?? 0,
    n_buy: toNum(r.n_buy) ?? 0,
    n_sell: toNum(r.n_sell) ?? 0,
    n_codes: toNum(r.n_codes) ?? 0,
    n_days: toNum(r.n_days) ?? 0,
    signal_universe: toNum(r.signal_universe) ?? 0,
    first_date: formatDate(r.first_date),
    last_date: formatDate(r.last_date),
    conf_buy_bp: toNum(r.conf_buy_bp),
    conf_sell_bp: toNum(r.conf_sell_bp),
  }));

  return { sec_type: secType, period, enable_filters: true, rows: summary };
}

// ----------------------------------------------------------------------------
//  GET sides — the per-SUB-TYPE buy/sell split of one period (or all
//  history): each standalone sub type's buy / sell EVENT rows beside
//  the current rule CELLS per side. Feeds the family table's expansion.
// ----------------------------------------------------------------------------
interface DbSideSplitRow extends QueryResultRow {
  signal_type: number;
  signal_type_label: string | null;
  signal_sub_type: number;
  signal_sub_type_label: string | null;
  n_buy: string | number;
  n_sell: string | number;
  cells_buy: string | number;
  cells_sell: string | number;
  reject_buy: string | number;
  reject_sell: string | number;
}

export async function getSignalSideSplits(
  rawSecType: string | undefined,
  rawPeriod: string | undefined,
): Promise<SignalSideSplitResponse> {
  const secType = resolveSecType(rawSecType);
  const period = resolvePeriod(rawPeriod);
  const secCode = secTypeCode(rawSecType);
  const common = {
    sec_type: secCode,
    signal_type_decode: sqlFrag(labelDecodeSql("signal_type", "j.signal_type")),
    sub_type_decode: sqlFrag(
      labelDecodeSql("signal_sub_type", "j.signal_sub_type"),
    ),
  };
  const rows = await querySqlView<DbSideSplitRow>(
    period === "all"
      ? "data_viz/api/services/analysis/signal-rules-audit/sides-all"
      : "data_viz/api/services/analysis/signal-rules-audit/sides-year",
    period === "all" ? common : { ...common, period },
  );

  const sides: SignalSideSplitRow[] = rows.map((r) => ({
    signal_type: r.signal_type,
    signal_type_label: r.signal_type_label,
    signal_sub_type: r.signal_sub_type,
    signal_sub_type_label: r.signal_sub_type_label,
    n_buy: toNum(r.n_buy) ?? 0,
    n_sell: toNum(r.n_sell) ?? 0,
    cells_buy: toNum(r.cells_buy) ?? 0,
    cells_sell: toNum(r.cells_sell) ?? 0,
    reject_buy: toNum(r.reject_buy) ?? 0,
    reject_sell: toNum(r.reject_sell) ?? 0,
  }));

  return { sec_type: secType, period, rows: sides };
}

// ----------------------------------------------------------------------------
//  GET balance — the side-balance LADDER (whole history, as of the last
//  --balance run): one row per (series anchor, side, bar step).
// ----------------------------------------------------------------------------
interface DbSideBalanceRow extends QueryResultRow {
  signal_type: number;
  signal_type_label: string | null;
  series_sub_type: number;
  series_sub_type_label: string | null;
  action: number;
  action_label: string | null;
  bar_step: string | number;
  is_shipped: boolean;
  is_even: boolean;
  bar_def: Record<string, unknown>;
  params: Record<string, unknown>;
  n_cells: number;
  n_cells_pass: number;
  n_episodes: number;
  n_fires: number;
  edge_bp: string | number | null;
  hit_rate: string | number | null;
  t_stat: string | number | null;
  n_ungated: number;
  edge_ungated_bp: string | number | null;
  hit_ungated: string | number | null;
  n_wf: number;
  edge_wf_bp: string | number | null;
  hit_wf: string | number | null;
  n_fires_at_bar: number;
  edge_at_bar_bp: string | number | null;
  edge_ungated_at_bar_bp: string | number | null;
  edge_wf_at_bar_bp: string | number | null;
  excess_wf_at_bar_bp: string | number | null;
  /** The stance comparison riding the EVEN row (JSONB). */
  stance: SignalSideStancePayload | null;
  as_of: string;
  computed_at: string;
}

export async function getSignalSideBalance(
  rawSecType: string | undefined,
): Promise<SignalSideBalanceResponse> {
  const secType = resolveSecType(rawSecType);
  const rows = await querySqlView<DbSideBalanceRow>(
    "data_viz/api/services/analysis/signal-rules-audit/balance",
    {
      sec_type: secTypeCode(rawSecType),
      signal_type_decode: sqlFrag(labelDecodeSql("signal_type", "b.signal_type")),
      series_sub_type_decode: sqlFrag(
        labelDecodeSql("signal_sub_type", "b.series_sub_type"),
      ),
      action_decode: sqlFrag(labelDecodeSql("action", "b.action")),
    },
  );

  const ladder: SignalSideBalanceRow[] = rows.map((r) => ({
    signal_type: r.signal_type,
    signal_type_label: r.signal_type_label,
    series_sub_type: r.series_sub_type,
    series_sub_type_label: r.series_sub_type_label,
    action: r.action,
    action_label: r.action_label,
    bar_step: toNum(r.bar_step) ?? 0,
    is_shipped: r.is_shipped === true,
    is_even: r.is_even === true,
    bar_def: r.bar_def ?? {},
    params: r.params ?? {},
    n_cells: r.n_cells,
    n_cells_pass: r.n_cells_pass,
    n_episodes: r.n_episodes,
    n_fires: r.n_fires,
    edge_bp: toNum(r.edge_bp),
    hit_rate: toNum(r.hit_rate),
    t_stat: toNum(r.t_stat),
    n_ungated: r.n_ungated,
    edge_ungated_bp: toNum(r.edge_ungated_bp),
    hit_ungated: toNum(r.hit_ungated),
    n_wf: r.n_wf,
    edge_wf_bp: toNum(r.edge_wf_bp),
    hit_wf: toNum(r.hit_wf),
    n_fires_at_bar: r.n_fires_at_bar,
    edge_at_bar_bp: toNum(r.edge_at_bar_bp),
    edge_ungated_at_bar_bp: toNum(r.edge_ungated_at_bar_bp),
    edge_wf_at_bar_bp: toNum(r.edge_wf_at_bar_bp),
    excess_wf_at_bar_bp: toNum(r.excess_wf_at_bar_bp),
    stance: r.stance ?? null,
    as_of: r.as_of,
    computed_at: r.computed_at,
  }));

  return { sec_type: secType, rows: ladder };
}

// ----------------------------------------------------------------------------
//  GET overlap — one row per ordered pair per period (or the all-history
//  sum with re-derived ratios).
// ----------------------------------------------------------------------------
interface DbOverlapRow extends QueryResultRow {
  period?: number;
  period_start: Date | string;
  period_end: Date | string;
  signal_type: number;
  signal_type_label: string | null;
  other_signal_type: number;
  other_signal_type_label: string | null;
  n_base: string | number;
  n_other: string | number;
  n_universe: string | number;
  n_overlap: string | number;
  n_same_action: string | number;
  n_opposite_action: string | number;
  overlap_pct: string | number | null;
  expected_pct: string | number | null;
  jaccard: string | number | null;
  lift: string | number | null;
}

export async function getSignalOverlap(
  rawSecType: string | undefined,
  rawPeriod: string | undefined,
): Promise<SignalOverlapAuditResponse> {
  const secType = resolveSecType(rawSecType);
  const period = resolvePeriod(rawPeriod);
  const secCode = secTypeCode(rawSecType);

  const decodeFragments =
    period === "all"
      ? {
          sec_type: secCode,
          signal_type_decode: sqlFrag(
            labelDecodeSql("signal_type", "o.signal_type"),
          ),
          other_signal_type_decode: sqlFrag(
            labelDecodeSql("signal_type", "o.other_signal_type"),
          ),
        }
      : {
          sec_type: secCode,
          period,
          signal_type_decode: sqlFrag(
            labelDecodeSql("signal_type", "o.signal_type"),
          ),
          other_signal_type_decode: sqlFrag(
            labelDecodeSql("signal_type", "o.other_signal_type"),
          ),
        };

  const rows = await querySqlView<DbOverlapRow>(
    overlapViewName(period),
    decodeFragments,
  );

  const pairs: SignalOverlapAuditRow[] = rows.map((r) => ({
    period: period === "all" ? 0 : (r.period ?? period),
    period_start: formatDate(r.period_start),
    period_end: formatDate(r.period_end),
    signal_type: r.signal_type,
    signal_type_label: r.signal_type_label,
    other_signal_type: r.other_signal_type,
    other_signal_type_label: r.other_signal_type_label,
    n_base: toNum(r.n_base) ?? 0,
    n_other: toNum(r.n_other) ?? 0,
    n_universe: toNum(r.n_universe) ?? 0,
    n_overlap: toNum(r.n_overlap) ?? 0,
    n_same_action: toNum(r.n_same_action) ?? 0,
    n_opposite_action: toNum(r.n_opposite_action) ?? 0,
    overlap_pct: toNum(r.overlap_pct) ?? 0,
    expected_pct: toNum(r.expected_pct) ?? 0,
    jaccard: toNum(r.jaccard) ?? 0,
    lift: toNum(r.lift) ?? 0,
  }));

  return { sec_type: secType, period, enable_filters: true, rows: pairs };
}

// ----------------------------------------------------------------------------
//  GET compounding — the COMPOUNDING axis census (current state): one
//  row per family — co-fire twins beside the plain bearers, the twins'
//  latest snapshots and the pair-rule aggregates. Feeds the audit
//  page's COMPOUNDING section (2026-12-16 widening).
// ----------------------------------------------------------------------------
interface DbCompoundingRow extends QueryResultRow {
  signal_type: number;
  signal_type_label: string | null;
  n_plain_cells: string | number;
  plain_dir_ave_pct: string | number | null;
  n_twin_cells: string | number;
  n_twin_valid: string | number;
  twin_dir_ave_pct: string | number | null;
  twin_hit_rate: string | number | null;
  n_pairs: string | number;
  n_pairs_valid: string | number;
  pair_lift_pct: string | number | null;
  pair_beat_share: string | number | null;
  n_option_pairs: string | number;
  as_of: Date | string | null;
  computed_at: Date | string;
}

export async function getSignalCompoundingAudit(
  rawSecType: string | undefined,
): Promise<SignalCompoundingAuditResponse> {
  const secType = resolveSecType(rawSecType);
  const rows = await querySqlView<DbCompoundingRow>(
    "data_viz/api/services/analysis/signal-rules-audit/compounding",
    {
      sec_type: secTypeCode(rawSecType),
      signal_type_decode: sqlFrag(
        labelDecodeSql("signal_type", "c.signal_type"),
      ),
    },
  );

  const compounding: SignalCompoundingAuditRow[] = rows.map((r) => ({
    signal_type: r.signal_type,
    signal_type_label: r.signal_type_label,
    n_plain_cells: toNum(r.n_plain_cells) ?? 0,
    plain_dir_ave_pct: toNum(r.plain_dir_ave_pct),
    n_twin_cells: toNum(r.n_twin_cells) ?? 0,
    n_twin_valid: toNum(r.n_twin_valid) ?? 0,
    twin_dir_ave_pct: toNum(r.twin_dir_ave_pct),
    twin_hit_rate: toNum(r.twin_hit_rate),
    n_pairs: toNum(r.n_pairs) ?? 0,
    n_pairs_valid: toNum(r.n_pairs_valid) ?? 0,
    pair_lift_pct: toNum(r.pair_lift_pct),
    pair_beat_share: toNum(r.pair_beat_share),
    n_option_pairs: toNum(r.n_option_pairs) ?? 0,
    as_of: r.as_of == null ? null : formatDate(r.as_of),
    computed_at: new Date(r.computed_at).toISOString(),
  }));

  return { sec_type: secType, rows: compounding };
}

// ----------------------------------------------------------------------------
//  GET compounding-pairs — the COMPOUNDING axis per ORDERED pair
//  (current state): the pair rules "<signal-1> + <signal-2>" each
//  bearer family's twins carry per partner family. The compounding
//  table's row-expansion feed.
// ----------------------------------------------------------------------------
interface DbCompoundingPairRow extends QueryResultRow {
  signal_type: number;
  signal_type_label: string | null;
  partner_signal_type: number;
  partner_signal_type_label: string | null;
  n_pairs: string | number;
  n_pairs_valid: string | number;
  mean_with_dir_ave_pct: string | number | null;
  mean_without_dir_ave_pct: string | number | null;
  mean_lift_pct: string | number | null;
  beat_share: string | number | null;
  n_option_pairs: string | number;
  computed_at: Date | string;
}

export async function getSignalCompoundingPairs(
  rawSecType: string | undefined,
): Promise<SignalCompoundingPairsResponse> {
  const secType = resolveSecType(rawSecType);
  const rows = await querySqlView<DbCompoundingPairRow>(
    "data_viz/api/services/analysis/signal-rules-audit/compounding-pairs",
    {
      sec_type: secTypeCode(rawSecType),
      signal_type_decode: sqlFrag(
        labelDecodeSql("signal_type", "p.signal_type"),
      ),
      partner_decode: sqlFrag(
        labelDecodeSql("signal_type", "p.partner_signal_type"),
      ),
    },
  );

  const pairs: SignalCompoundingPairRow[] = rows.map((r) => ({
    signal_type: r.signal_type,
    signal_type_label: r.signal_type_label,
    partner_signal_type: r.partner_signal_type,
    partner_signal_type_label: r.partner_signal_type_label,
    n_pairs: toNum(r.n_pairs) ?? 0,
    n_pairs_valid: toNum(r.n_pairs_valid) ?? 0,
    mean_with_dir_ave_pct: toNum(r.mean_with_dir_ave_pct),
    mean_without_dir_ave_pct: toNum(r.mean_without_dir_ave_pct),
    mean_lift_pct: toNum(r.mean_lift_pct),
    beat_share: toNum(r.beat_share),
    n_option_pairs: toNum(r.n_option_pairs) ?? 0,
    computed_at: new Date(r.computed_at).toISOString(),
  }));

  return { sec_type: secType, rows: pairs };
}

// ----------------------------------------------------------------------------
//  GET continuous — the CONTINUOUS valuation / risk rules' per-year
//  audit (one row per rule per target × horizon). Period-scoped: the
//  separation shares cannot re-aggregate across years, so period "all"
//  resolves to the newest run-date year of the picked kind.
// ----------------------------------------------------------------------------
type ContinuousKind = "valuation" | "risks";

interface DbContinuousRow extends QueryResultRow {
  period: number;
  period_start: Date | string;
  period_end: Date | string;
  valuation_type?: number;
  valuation_type_label?: string | null;
  valuation_sub_type?: number;
  valuation_sub_type_label?: string | null;
  risk_type?: number;
  risk_type_label?: string | null;
  risk_sub_type?: number;
  risk_sub_type_label?: string | null;
  target: number;
  target_label: string | null;
  horizon: number;
  horizon_label: string | null;
  n_curves: string | number;
  n_runs: string | number;
  n_cheap?: string | number;
  n_expensive?: string | number;
  n_high?: string | number;
  n_low?: string | number;
  n_side_null: string | number;
  n_sep_codes: string | number | null;
  sep_high_share: string | number | null;
  sep_low_share: string | number | null;
  mean_high_cheap?: string | number | null;
  mean_high_expensive?: string | number | null;
  mean_low_cheap?: string | number | null;
  mean_low_expensive?: string | number | null;
  mean_high_high?: string | number | null;
  mean_high_low?: string | number | null;
  mean_low_high?: string | number | null;
  mean_low_low?: string | number | null;
  computed_at: Date | string;
}

interface DbContinuousMetaRow extends QueryResultRow {
  kind: string;
  latest_period: number | null;
}

export async function getSignalContinuousAudit(
  rawSecType: string | undefined,
  rawKind: string | undefined,
  rawPeriod: string | undefined,
): Promise<SignalContinuousAuditResponse> {
  const secType = resolveSecType(rawSecType);
  const secCode = secTypeCode(rawSecType);
  const kindRaw = (rawKind ?? "").trim().toLowerCase();
  const kind: ContinuousKind = kindRaw === "risks" ? "risks" : "valuation";

  // Period "all" (or absent) → the newest run-date year of the kind.
  const meta = await querySqlView<DbContinuousMetaRow>(
    "data_viz/api/services/analysis/signal-rules-audit/continuous-meta",
    { sec_type: secCode },
  );
  const latest =
    meta.find((r) => r.kind === kind)?.latest_period ?? null;
  const period = resolvePeriod(rawPeriod) === "all" || latest == null
    ? latest
    : resolvePeriod(rawPeriod) as number;
  if (period == null) {
    return { sec_type: secType, kind, period: 0, rows: [] };
  }

  const rows = await querySqlView<DbContinuousRow>(
    kind === "risks"
      ? "data_viz/api/services/analysis/signal-rules-audit/continuous-risks"
      : "data_viz/api/services/analysis/signal-rules-audit/continuous-valuation",
    {
      sec_type: secCode,
      period,
      ...(kind === "risks"
        ? {
            risk_type_decode: sqlFrag(
              labelDecodeSql("risk_type", "a.risk_type"),
            ),
            risk_sub_type_decode: sqlFrag(
              labelDecodeSql("risk_sub_type", "a.risk_sub_type"),
            ),
          }
        : {
            valuation_type_decode: sqlFrag(
              labelDecodeSql("valuation_type", "a.valuation_type"),
            ),
            valuation_sub_type_decode: sqlFrag(
              labelDecodeSql("valuation_sub_type", "a.valuation_sub_type"),
            ),
          }),
      target_decode: sqlFrag(
        labelDecodeSql(
          kind === "risks" ? "risk_target" : "valuation_target",
          "a.target",
        ),
      ),
      horizon_decode: sqlFrag(
        labelDecodeSql(
          kind === "risks" ? "risk_horizon" : "valuation_horizon",
          "a.horizon",
        ),
      ),
    },
  );

  const auditRows: SignalContinuousAuditRow[] = rows.map((r) => ({
    period: r.period,
    period_start: formatDate(r.period_start),
    period_end: formatDate(r.period_end),
    rule_type: (kind === "risks" ? r.risk_type : r.valuation_type) ?? 0,
    rule_type_label:
      (kind === "risks" ? r.risk_type_label : r.valuation_type_label) ?? null,
    rule_sub_type:
      (kind === "risks" ? r.risk_sub_type : r.valuation_sub_type) ?? 0,
    rule_sub_type_label:
      (kind === "risks" ? r.risk_sub_type_label
        : r.valuation_sub_type_label) ?? null,
    target: r.target,
    target_label: r.target_label,
    horizon: r.horizon,
    horizon_label: r.horizon_label,
    n_curves: toNum(r.n_curves) ?? 0,
    n_runs: toNum(r.n_runs) ?? 0,
    n_pos: toNum(kind === "risks" ? r.n_high : r.n_cheap) ?? 0,
    n_neg: toNum(kind === "risks" ? r.n_low : r.n_expensive) ?? 0,
    n_side_null: toNum(r.n_side_null) ?? 0,
    n_sep_codes: toNum(r.n_sep_codes) ?? 0,
    sep_pos_share: toNum(r.sep_high_share),
    sep_neg_share: toNum(r.sep_low_share),
    mean_high_pos: toNum(
      kind === "risks" ? r.mean_high_high : r.mean_high_cheap,
    ),
    mean_high_neg: toNum(
      kind === "risks" ? r.mean_high_low : r.mean_high_expensive,
    ),
    mean_low_pos: toNum(
      kind === "risks" ? r.mean_low_high : r.mean_low_cheap,
    ),
    mean_low_neg: toNum(
      kind === "risks" ? r.mean_low_low : r.mean_low_expensive,
    ),
    computed_at: new Date(r.computed_at).toISOString(),
  }));

  return { sec_type: secType, kind, period, rows: auditRows };
}
