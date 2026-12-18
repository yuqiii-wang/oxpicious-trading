/**
 * The SHARED forecast-rule serving core (2026-12-14, user-directed
 * "refactor and simplify analysis signals risks to reference valuation
 * rules"): the row -> payload machinery both forecast families (the
 * Analysis Signals Valuation + Risks pages) serve through — the
 * security-key + label-code readers, the general/per-code params merge,
 * the rule-document shape check, the (type, sub) rule pairing, the
 * dated-snapshot mapping with its per-target measure unit, and the
 * timestamp formatting that used to live as verbatim twins in
 * signals/valuation/* and signals/risks/*.
 *
 * Each family's service keeps its OWN view constants, label domains,
 * valid sec-type set and payload row key names (`valuation_*` vs
 * `risk_*` — the DB views emit them verbatim); it maps its rows into
 * the small mapped shapes below and delegates the rest. The rule
 * documents' curve/underlying/evaluation spec grammar is shared on the
 * Python side (analysis.analysis_signals.valuation.rules); this module
 * is its serving counterpart.
 */
import { formatDate, toNum } from "@api/lib/db";
import { HttpError } from "@api/lib/http";
import { codeVariants, stripExchangeSuffix } from "@api/lib/classify-etf";
import { LABEL_CODE } from "@api/services/infra/label-codes";
import type { QueryResultRow } from "pg";

// ---------------------------------------------------------------------------
// JSON / timestamp primitives (the _key.ts twins' shared half)
// ---------------------------------------------------------------------------

export function isPlainObject(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

export function toJsonObject(v: unknown): Record<string, unknown> | null {
  if (v == null) return null;
  let obj: unknown = v;
  if (typeof v === "string") {
    try {
      obj = JSON.parse(v);
    } catch {
      return null;
    }
  }
  return isPlainObject(obj) ? obj : null;
}

export function toIso(v: unknown): string | null {
  if (v == null) return null;
  if (v instanceof Date) {
    return Number.isNaN(v.getTime()) ? null : v.toISOString();
  }
  return String(v);
}

export function newest(a: string | null, b: string | null): string | null {
  if (a == null) return b;
  if (b == null) return a;
  return a >= b ? a : b;
}

/** A TIMESTAMP WITHOUT time zone (Postgres stores it as a UTC wall
 *  clock) as "YYYY-MM-DD HH:mm" in Asia/Shanghai. */
export function toLocalDateTime(v: unknown): string | null {
  if (v == null) return null;
  let at: Date;
  if (v instanceof Date) {
    at = v;
  } else {
    const text = String(v).trim().replace(" ", "T");
    // a zone-less text is UTC; an ISO text with its offset stays as is
    at = new Date(/(?:Z|[+-]\d{2}:?\d{2})$/i.test(text) ? text : `${text}Z`);
  }
  if (Number.isNaN(at.getTime())) return String(v);
  // sv-SE renders "YYYY-MM-DD HH:mm:ss"
  return at
    .toLocaleString("sv-SE", { timeZone: "Asia/Shanghai", hour12: false })
    .slice(0, 16);
}

// ---------------------------------------------------------------------------
// the security key (the shared _key machinery)
// ---------------------------------------------------------------------------

/** A forecast family's security key — structurally identical across the
 *  families (the secType union is the family's own). */
export interface ForecastSecKey<SecType extends string> {
  secType: SecType;
  secTypeCode: number;
  code: string;
  codes: string[];
}

/** The code's STORED FORMS (stocks carry exchange suffixes, ETFs
 *  bare — every reader matches `code = ANY(codes)` and never a bare
 *  equality). Indices / industries / the debt + exchange keys verbatim. */
export function codeFormsOf(secType: string, code: string): string[] {
  if (secType === "stock") return codeVariants(code);
  if (secType === "etf") return [stripExchangeSuffix(code)];
  return [code];
}

export function normalizeForecastSecType<SecType extends string>(
  raw: string | undefined | null,
  valid: ReadonlySet<string>,
  family: string,
): SecType {
  const v = (raw ?? "").trim().toLowerCase();
  if (!valid.has(v)) {
    throw HttpError.invalidParam(
      "sec_type",
      `"${raw}" is not a ${family} sec_type (expected one of ` +
        `${[...valid].join(", ")})`,
    );
  }
  return v as SecType;
}

export function secTypeCodeOf(secType: string): number {
  const code = (LABEL_CODE.sec_type as Record<string, number>)[secType];
  if (code === undefined) {
    throw HttpError.invalidParam(
      "sec_type",
      `"${secType}" has no 'sec_type' label code`,
    );
  }
  return code;
}

export function normalizeForecastSecKey<SecType extends string>(
  rawSecType: string | undefined | null,
  rawCode: string | undefined | null,
  valid: ReadonlySet<string>,
  family: string,
): ForecastSecKey<SecType> {
  const secType = normalizeForecastSecType<SecType>(rawSecType, valid, family);
  const code = (rawCode ?? "").trim();
  if (!code) throw HttpError.missingParam("code");
  return {
    secType,
    secTypeCode: secTypeCodeOf(secType),
    code,
    codes: codeFormsOf(secType, code),
  };
}

/** A family TYPE label ("margin" / "pe") as its static.label_dim smallint
 *  code — the invalid label is a 400, never a silent miss. */
export function labelTypeCode(
  domain: string,
  param: string,
  raw: string | undefined | null,
): { label: string; typeCode: number } {
  const label = (raw ?? "").trim().toLowerCase();
  const typeCode = (LABEL_CODE[domain] as Record<string, number>)[label];
  if (typeCode === undefined) {
    throw HttpError.invalidParam(
      param,
      `"${label}" is not a '${domain}' label`,
    );
  }
  return { label, typeCode };
}

// ---------------------------------------------------------------------------
// the rule layer (general + per-code rows)
// ---------------------------------------------------------------------------

/**
 * The general params overlaid with a security's own — the ONE merge of
 * the rule layer. Only the general rule's keys come out: a key the
 * general rule does not carry never leaks into the effective rule.
 */
export function mergeParams(
  general: Record<string, unknown>,
  code: Record<string, unknown> | null,
): Record<string, unknown> {
  if (code === null) return general;
  const out: Record<string, unknown> = {};
  for (const key of Object.keys(general)) {
    out[key] = code[key] === undefined ? general[key] : code[key];
  }
  return out;
}

/** The rule document's forecast spec, as the serving layer reads it
 *  (the shared pydantic grammar's JSON — only the change units are
 *  read here). */
export interface ForecastRuleDocumentLike {
  evaluation: {
    change_unit?: unknown;
    underlying?: { change_unit?: unknown } | null;
  };
}

/** The forecast's unit off the rule document, PER TARGET: the extremes
 *  are a % change of the curve's level vs the date (a ratio curve — a
 *  PE, a margin balance), a bp change (a spread / premium curve already
 *  carrying its benchmark offset), or a percentage-point move (the
 *  bounded positional gauges — a ratio % change would explode off a
 *  near-floor base); the UNDERLYING target carries its own change unit
 *  (the document's underlying spec — the equity-bond premium is the
 *  bp-curve / pct-underlying combination). */
export function measureUnit(
  doc: ForecastRuleDocumentLike | null,
  target?: string,
): "pct" | "bp" | "pp" {
  if (doc == null) return "pct";
  const unit = target === "underlying"
    ? doc.evaluation.underlying?.change_unit
    : doc.evaluation.change_unit;
  return unit === "bp" ? "bp" : unit === "pp" ? "pp" : "pct";
}

/** The GENERAL row's document, shape-checked: a document without its
 *  meaning / curve reads as null (not built) rather than guessing. */
export function ruleDocumentOf<Doc>(v: unknown): Doc | null {
  const obj = toJsonObject(v);
  return obj !== null && typeof obj.meaning === "string" &&
    isPlainObject(obj.curve)
    ? (obj as unknown as Doc)
    : null;
}

/** One family rule row off the rules view, mapped to the common shape
 *  (the family service renames its view's `valuation_*` / `risk_*`
 *  columns into these). */
export interface MappedRuleRow {
  typeCode: number;
  subTypeCode: number;
  /** The decoded vocabulary words (the raw code when the label is missing). */
  type: string;
  subType: string;
  isGeneral: boolean;
  ruleEntry: string;
  rules: unknown;
  params: unknown;
  updatedAt: Date | string;
  /** The security's curve of this rule: its newest date; null when the
   *  security carries no curve of the rule (the family decides the
   *  rendering — one maps through formatDate, one passes the raw
   *  column value). */
  curveLastDate: unknown;
}

/** One rule's rows — the (type, sub type) pair with its general +
 *  per-code row split out. */
export interface RulePair {
  /** The label codes (the evidence join key). */
  typeCode: number;
  subTypeCode: number;
  type: string;
  subType: string;
  curveLastDate: unknown;
  general: MappedRuleRow | null;
  own: MappedRuleRow | null;
}

/** The rule rows off the view, paired per (type, sub type) in the
 *  view's order. */
export function pairRuleRows(rows: MappedRuleRow[]): RulePair[] {
  const pairs = new Map<string, RulePair>();
  for (const r of rows) {
    const key = `${r.typeCode}|${r.subTypeCode}`;
    let pair = pairs.get(key);
    if (pair === undefined) {
      pair = {
        typeCode: r.typeCode,
        subTypeCode: r.subTypeCode,
        type: r.type,
        subType: r.subType,
        curveLastDate: r.curveLastDate,
        general: null,
        own: null,
      };
      pairs.set(key, pair);
    }
    if (r.isGeneral === true) pair.general = r;
    else pair.own = r;
  }
  return [...pairs.values()];
}

/** The rule's updated_at — the general and per-code rows' newest. */
export const ruleUpdatedAt = (pair: RulePair): string | null =>
  newest(toIso(pair.general?.updatedAt), toIso(pair.own?.updatedAt));

/** The rule's effective params — the general document overlaid by the
 *  code's own. */
export const ruleEffectiveParams = (
  pair: RulePair,
): Record<string, unknown> =>
  mergeParams(
    toJsonObject(pair.general?.params) ?? {},
    pair.own ? toJsonObject(pair.own?.params) ?? {} : null,
  );

// ---------------------------------------------------------------------------
// the performance layer (the dated forecast runs)
// ---------------------------------------------------------------------------

/** One family snapshot row off either performance view, mapped to the
 *  common shape (the family renames its `valuation_*` / `risk_*`
 *  columns into these). */
export interface MappedSnapshotRow {
  /** The decoded sub-type word; the raw code is the fallback. */
  subTypeLabel: string | null;
  subTypeRaw: number | string;
  targetLabel?: string | null;
  horizon: number | string;
  horizonLabel: string | null;
  /** The side in force on the run's date (NULL = neither). */
  sideLabel: string | null;
  date: string;
  horizonRows: number | string | null;
  fwdHigh: number | string | null;
  /** The first-arrival offsets — the grid rows after the date at which
   *  the target FIRST reached fwd_high / fwd_low. */
  fwdHighRows: number | string | null;
  fwdLow: number | string | null;
  fwdLowRows: number | string | null;
  fwdRows: number | string | null;
  ruleParams: unknown;
  createdAt: Date | string;
}

/** The run row's sort key — the target (curve first) then the horizon
 *  code (the static.label_dim code order = curve..underlying, 1y..5y). */
export const snapshotOrder = (
  targetLabel: string | null | undefined,
  horizon: number | string,
): number => (targetLabel === "underlying" ? 100 : 0) + (Number(horizon) || 0);

/** The run row's target word off its decoded label. */
export const snapshotTarget = (
  targetLabel: string | null | undefined,
): "curve" | "underlying" => (targetLabel === "underlying" ? "underlying" : "curve");

/** The common fields of one run row off the view (the family service
 *  renames `sub_type` into its payload's `valuation_sub_type` /
 *  `risk_sub_type` and casts the side to its own word union; the unit
 *  type rides the caller's — the valuation payload's union has no
 *  `pp`, and its reader never passes one). */
export function coreSnapshot<Side extends string, U extends "pct" | "bp" | "pp">(
  r: MappedSnapshotRow,
  unit: U,
  side: readonly Side[],
): {
  date: string;
  sub_type: string;
  target: "curve" | "underlying";
  horizon: string;
  horizon_rows: number;
  side: Side | null;
  unit: U;
  fwd_high: number | null;
  fwd_high_rows: number | null;
  fwd_low: number | null;
  fwd_low_rows: number | null;
  fwd_rows: number;
  rule_params: Record<string, unknown>;
  created_at: string | null;
} {
  const rawSide = r.sideLabel;
  const side0 = rawSide != null && (side as readonly string[]).includes(rawSide)
    ? (rawSide as Side)
    : null;
  return {
    date: formatDate(r.date),
    sub_type: r.subTypeLabel ?? String(r.subTypeRaw),
    target: snapshotTarget(r.targetLabel),
    horizon: r.horizonLabel ?? String(r.horizon),
    horizon_rows: toNum(r.horizonRows) ?? 0,
    side: side0,
    unit,
    fwd_high: toNum(r.fwdHigh),
    fwd_high_rows: toNum(r.fwdHighRows),
    fwd_low: toNum(r.fwdLow),
    fwd_low_rows: toNum(r.fwdLowRows),
    fwd_rows: toNum(r.fwdRows) ?? 0,
    rule_params: toJsonObject(r.ruleParams) ?? {},
    created_at: toLocalDateTime(r.createdAt),
  };
}

// ---------------------------------------------------------------------------
// the curves layer (one curve per rule)
// ---------------------------------------------------------------------------

/** One substrate curve row off the curves history view — identical in
 *  both families (the substrate tables share the value/pct_rank shape). */
export interface ForecastCurveDbRow extends QueryResultRow {
  date: string;
  value: string | number | null;
  pct_rank: string | number | null;
}

/** One row off either family's source_frontier view. */
export interface ForecastFrontierDbRow extends QueryResultRow {
  source_last_date: string | Date | null;
}

/** The curve spec's unit vocabulary — the superset of both families
 *  (the risks curves carry yuan / percent; valuation ratio / bp /
 *  percentile). */
export type ForecastCurveUnit =
  | "yuan"
  | "ratio"
  | "bp"
  | "percentile"
  | "percent";

/** The rule document's curve spec, shape-checked (a malformed document
 *  yields the family's default unit rather than a guessed one; the
 *  fallback label is the rule's sub-type word). */
export function curveSpecOf<Spec extends {
  source: "value" | "pct_rank";
  unit: ForecastCurveUnit;
  axis: "left" | "right";
  label: string;
}>(
  curve: unknown,
  fallbackLabel: string,
  defaultUnit: Spec["unit"],
): Spec {
  const c = curve as Partial<Spec> | undefined;
  return {
    source: c?.source === "pct_rank" ? "pct_rank" : "value",
    unit: (c?.unit === "yuan" ||
      c?.unit === "bp" ||
      c?.unit === "percentile" ||
      c?.unit === "ratio" ||
      c?.unit === "percent"
      ? c.unit
      : defaultUnit) as Spec["unit"],
    axis: c?.axis === "right" ? "right" : "left",
    label: typeof c?.label === "string" && c.label !== ""
      ? c.label
      : fallbackLabel,
  } as Spec;
}

/** One rule's curve points off the type's history rows: every point
 *  carries BOTH reads — the level and its own-history trailing
 *  percentile — so the page's shared Absolute / % toggle never
 *  refetches. NUMERIC columns arrive as strings and are converted here
 *  (toNum); a point exists wherever the curve's own source is defined
 *  (a NULL — the rank inside the warm-up head — is skipped). */
export function curvePoints(
  rows: ForecastCurveDbRow[],
  spec: { source: "value" | "pct_rank" },
): { date: string; value: number | null; pct_rank: number | null }[] {
  const byDate = rows.map((r) => ({
    date: formatDate(r.date),
    value: toNum(r.value),
    pct_rank: toNum(r.pct_rank),
  }));
  return byDate.flatMap((p) => {
    const v = p[spec.source];
    return v == null
      ? []
      : [{ date: p.date, value: p.value ?? v, pct_rank: p.pct_rank }];
  });
}
