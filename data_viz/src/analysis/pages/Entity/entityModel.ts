/**
 * entityModel — the Entity page's pure composition model.
 *
 * The entity payload (GET /api/sec-holders/entity) holds one position per
 * (security, report date). A position is MEASURED by its absolute size, in
 * two measures:
 *
 *   • quantity — the holding count the report prints (股 for a stock, 份
 *     for an ETF): `hold_shares`.
 *   • value — that count times the security's close at the report date
 *     (`hold_value_cny`, CNY). It puts positions in different securities on
 *     one scale, and stays comparable across a split / bonus issue, where
 *     the count alone jumps.
 *
 * NOT by the holding ratio (user-directed 2026-12-06): it is a share of
 * each security's OWN capital (not comparable or summable across
 * securities), no float list prints one (6,262 rows — 29% of the table),
 * 35 counted full-list rows lack it, and it is rounded to two decimals.
 * Where a full list does print it, it agrees with the count (15,490 of
 * 15,493 rows — temp_scripts/study_holder_ratio_census_2026-12-06.py), so
 * the ratio stays on the model as the report's own secondary fact (`stake`).
 *
 * BUCKETS (user-directed 2026-12-07 "do quarterly aggregation over
 * holdings"): the bars group positions by GRANULARITY — one bar per report
 * date, or one bar per QUARTER of the report date. A quarter can fold more
 * than one report date of one security (sources are staggered — ETFs at
 * half-year ends, SZSE stocks at quarter ends), so per code the bucket
 * carries the LATEST report date's position (the freshest disclosed
 * holding — never a sum of snapshots of the same position); the counts are
 * per distinct code. The SSE structured rows carry the period end too
 * since 2026-12-07: the feed's XBRL REPORT_DATE is the ANNOUNCEMENT date
 * and parse_sse_payload maps it to the period end the report covers (the
 * nearest Q1/H1/Q3/FY end at or before it), so SSE stock rows land in the
 * same quarter bucket as the SZSE period rows.
 *
 *   • `buildEntityBars` — the buckets ascending, each with every position
 *     listed in it: its quantity, its value (null = no close at the report
 *     date — most ETFs' price history starts 2026-07-31) and its stake. A
 *     position exists only where the security's top-N list names the
 *     holder, and report dates are STAGGERED across sources (ETFs at
 *     half-year ends, SZSE stocks at quarter ends, SSE stocks at one ad-hoc
 *     date each) — so a bucket holds only the positions whose reports fall
 *     in it, and every total is of those DISCLOSED positions.
 *   • float-list positions — the report names the holder on its float list
 *     only. Usually the stored full list simply does not rank it (a plain
 *     fact: no ratio is printed); where the report reached the table with
 *     NO full list (`nNoFull`) the bucket carries a known data gap, and the
 *     page says so (HOLDER_LIST_TYPE_FLOAT / isFloatNoFull).
 *   • `measureOf` / `bucketTotal` — one position's measure, a bucket's stack.
 *   • `orderSecurities` — the series order: the measure's MAXIMUM across
 *     the buckets desc (the entity's largest disclosed positions), ties by
 *     the latest bucket.
 *   • `compareSeries` + the formatters — the ticked-buckets table's math.
 */
import type { HolderEntityPosition } from "@shared/types";
import { fmtCompact } from "@/lib/series";

/** What a position is measured by (the page's Quantity | Value toggle). */
export type EntityMeasure = "quantity" | "value";

/** What one bar of the composition holds (the page's granularity toggle). */
export type EntityGranularity = "quarter" | "date";

/** "2026-09-30" → "2026-Q3" — the calendar quarter of an ISO report date. */
export function quarterKey(iso: string): string {
  const month = Number(iso.slice(5, 7));
  return `${iso.slice(0, 4)}-Q${Math.floor((month - 1) / 3) + 1}`;
}

/** One security the entity holds. */
export interface EntitySecurity {
  code: string;
  /** Series label — the security's short name, made unique across codes. */
  label: string;
  secType: "etf" | "stock" | null;
}

/** One bar of the composition: every position it buckets. */
export interface EntityBucket {
  /** ISO report date ("2026-09-30"), or the quarter ("2026-Q3") its
   *  reports fall in — the bar's identity everywhere (axis label, table
   *  column, tooltip header). */
  key: string;
  /** The ISO report dates folded into the bucket, ascending (one in date
   *  granularity; a quarter's are the staggered report dates within it). */
  reportDates: string[];
  /** code → holding count (股 / 份); null = listed without a count. The
   *  key's presence IS the position (the holder is on that report's list).
   *  Under a quarter that folds several reports of one security, the
   *  LATEST report's count. */
  quantity: Map<string, number | null>;
  /** code → quantity × the report-date close (CNY); null = no close at the
   *  report date, or no count. */
  value: Map<string, number | null>;
  /** code → the report's own holding ratio (% of the security); null = none printed. */
  stake: Map<string, number | null>;
  /** code → printed rows behind the position, ONLY where a list prints the
   *  holder more than once (the position is their sum). */
  nRows: Map<string, number>;
  /** Securities positioned in the bucket (distinct codes). */
  nHeld: number;
  /** Of those, the ones carrying a value (counted AND priced). */
  nPriced: number;
  /** Positions from a FLOAT list — the report names the holder there only
   *  (see HOLDER_LIST_TYPE_FLOAT). */
  nFloat: number;
  /** Of those, the ones whose report reached the data with NO full list —
   *  a data gap (HolderEntityPosition.full_list_present false). */
  nNoFull: number;
}

export interface EntityBars {
  /** code → the security (label, type). */
  securities: Map<string, EntitySecurity>;
  /** The buckets, ascending by key. */
  bars: EntityBucket[];
  /** Positions with a count but no close at the report date. */
  nUnpriced: number;
  /** Of those, by security type. */
  nUnpricedByType: Record<"etf" | "stock", number>;
  /** Positions the report lists without a count (no quantity, no value). */
  nNoCount: number;
  /** Positions carrying a value, over every bucket. */
  nPriced: number;
  /** Positions from a float list, over every bucket. */
  nFloat: number;
  /** Of those, positions on a report stored with no full list. */
  nNoFull: number;
  /** Buckets carrying at least one no-full-list position. */
  nNoFullBuckets: number;
}

/** Series name of the fold holding every security beyond the listed top N. */
export const OTHERS_SERIES = "Others";

/** label_dim 'holder_list_type' code of a stock's float list (前十名无限售
 *  条件股东). A position carries it when that list is the holder's only row
 *  set for the report — two different situations, told apart by
 *  HolderEntityPosition.full_list_present:
 *    • the report's full list IS stored and simply does not rank the holder
 *      — a plain fact: the count is its unrestricted shares, the float list
 *      prints no ratio;
 *    • the report reached the table with its float list only — a DATA GAP:
 *      no ratio anywhere on the date, a holder whose shares are all
 *      restricted absent altogether, and no twin to vouch for the count. On
 *      2026-12-06, 11 of 709 SZSE stock report dates are stored so although
 *      the report prints both lists (temp_scripts/study_holder_list_*).
 *  Both are said on the page — never passed off silently as a full-list
 *  position. */
export const HOLDER_LIST_TYPE_FLOAT = 1;

/** A float-list position on a report stored with no full list (the gap). */
export function isFloatNoFull(p: Pick<HolderEntityPosition, "list_type" | "full_list_present">): boolean {
  return p.list_type === HOLDER_LIST_TYPE_FLOAT && !p.full_list_present;
}

export function buildEntityBars(
  positions: HolderEntityPosition[],
  granularity: EntityGranularity = "date",
): EntityBars {
  const securities = new Map<string, EntitySecurity>();
  const byCode = new Map<string, string | null>();
  for (const p of positions) byCode.set(p.code, p.name);
  const labelCount = new Map<string, number>();
  for (const name of byCode.values()) {
    const key = name ?? "";
    labelCount.set(key, (labelCount.get(key) ?? 0) + 1);
  }
  for (const p of positions) {
    if (securities.has(p.code)) continue;
    const name = p.name ?? p.code;
    securities.set(p.code, {
      code: p.code,
      // two codes sharing one short name are told apart by the code
      label: (labelCount.get(p.name ?? "") ?? 0) > 1 ? `${name} (${p.code})` : name,
      secType: p.sec_type,
    });
  }
  const keyOf = (p: HolderEntityPosition): string =>
    granularity === "quarter" ? quarterKey(p.report_date) : p.report_date;
  const byKey = new Map<string, HolderEntityPosition[]>();
  for (const p of positions) {
    const list = byKey.get(keyOf(p));
    if (list) list.push(p);
    else byKey.set(keyOf(p), [p]);
  }
  const bars: EntityBucket[] = Array.from(byKey.keys()).sort().map((key) => {
    const rows = byKey.get(key) ?? [];
    const reportDates = new Set<string>();
    // per code the LATEST report date in the bucket wins — a quarter folds
    // whole reports, and two snapshots of the same position are never summed
    const winning = new Map<string, HolderEntityPosition>();
    for (const p of rows) {
      reportDates.add(p.report_date);
      const cur = winning.get(p.code);
      if (!cur || p.report_date > cur.report_date) winning.set(p.code, p);
    }
    const quantity = new Map<string, number | null>();
    const value = new Map<string, number | null>();
    const stake = new Map<string, number | null>();
    const nRows = new Map<string, number>();
    let nPriced = 0;
    let nFloat = 0;
    let nNoFull = 0;
    for (const p of winning.values()) {
      quantity.set(p.code, p.hold_shares);
      value.set(p.code, p.hold_value_cny);
      stake.set(p.code, p.hold_ratio_pct);
      if (p.n_rows > 1) nRows.set(p.code, p.n_rows);
      if (p.hold_value_cny != null) nPriced += 1;
      if (p.list_type === HOLDER_LIST_TYPE_FLOAT) nFloat += 1;
      if (isFloatNoFull(p)) nNoFull += 1;
    }
    return {
      key,
      reportDates: Array.from(reportDates).sort(),
      quantity, value, stake, nRows, nHeld: quantity.size, nPriced, nFloat, nNoFull,
    };
  });
  const model: EntityBars = {
    securities,
    bars,
    nUnpriced: 0,
    nUnpricedByType: { etf: 0, stock: 0 },
    nNoCount: 0,
    nPriced: 0,
    nFloat: 0,
    nNoFull: 0,
    nNoFullBuckets: bars.filter((b) => b.nNoFull > 0).length,
  };
  for (const p of positions) {
    if (p.list_type === HOLDER_LIST_TYPE_FLOAT) model.nFloat += 1;
    if (isFloatNoFull(p)) model.nNoFull += 1;
    if (p.hold_value_cny != null) model.nPriced += 1;
    else if (p.hold_shares == null) model.nNoCount += 1;
    else {
      model.nUnpriced += 1;
      if (p.sec_type === "etf" || p.sec_type === "stock") {
        model.nUnpricedByType[p.sec_type] += 1;
      }
    }
  }
  return model;
}

/** A position's measure in a bucket: null = not listed there, or unknown
 *  (no count / no close at the report date). */
export function measureOf(bucket: EntityBucket, code: string, measure: EntityMeasure): number | null {
  return (measure === "value" ? bucket.value : bucket.quantity).get(code) ?? null;
}

/** A bucket's stack total in a measure — Σ over the positions that carry it
 *  (null when none does: the bar is absent, not zero-tall by knowledge). */
export function bucketTotal(bucket: EntityBucket, measure: EntityMeasure): number | null {
  let total = 0;
  let any = false;
  for (const code of bucket.quantity.keys()) {
    const v = measureOf(bucket, code, measure);
    if (v == null) continue;
    total += v;
    any = true;
  }
  return any ? total : null;
}

/** The security codes in series order: the measure's MAXIMUM across the
 *  buckets desc, ties by the latest bucket. NOT the latest bucket first —
 *  report dates are staggered across sources (ETFs at half-year ends, SZSE
 *  stocks at quarter ends, SSE stocks at one ad-hoc date each), so the
 *  newest bucket is often a sparse one, and ranking by it would fill the
 *  Top N with securities that are on no earlier bar (2026-12-06: 中央汇金's
 *  2026-09-30 bar carries ONE position, and every 2023 bar read entirely
 *  "Others"). */
export function orderSecurities(bars: EntityBars, measure: EntityMeasure): string[] {
  const latest = bars.bars[bars.bars.length - 1];
  const maxSeen = new Map<string, number>();
  for (const b of bars.bars) {
    for (const code of b.quantity.keys()) {
      const v = measureOf(b, code, measure);
      if (v != null) maxSeen.set(code, Math.max(maxSeen.get(code) ?? 0, v));
    }
  }
  return Array.from(bars.securities.keys()).sort((a, b) => {
    const ma = maxSeen.get(a) ?? -1;
    const mb = maxSeen.get(b) ?? -1;
    if (ma !== mb) return mb - ma;
    return (latest ? (measureOf(latest, b, measure) ?? -1) : -1)
      - (latest ? (measureOf(latest, a, measure) ?? -1) : -1);
  });
}

/** One position across the ticked buckets: its measure values and deltas. */
export interface MeasureSeries {
  /** Per date: the measure when known; null = not listed, or UNKNOWN
   *  (listed without a count / without a close). */
  values: Array<number | null>;
  /** Per CONSECUTIVE pair (later − earlier). A not-listed side counts as
   *  0; an UNKNOWN side makes the delta null — never a fake exit. */
  deltas: Array<number | null>;
  /** Last ticked − first ticked, by the same rule. */
  totalDelta: number | null;
}

/**
 * The comparison math of the ticked-dates table. `presence[i]` = the
 * position is listed on that date; `raw[i]` = its measure value there
 * (whatever it is when absent — ignored).
 */
export function compareSeries(
  presence: boolean[],
  raw: Array<number | null>,
): MeasureSeries {
  const known = raw.map((v, i) => (v == null ? (presence[i] ? null : 0) : v));
  const step = (later: number | null, earlier: number | null): number | null =>
    later == null || earlier == null ? null : later - earlier;
  const deltas = known.slice(1).map((v, i) => step(v, known[i]));
  const last = known.length - 1;
  return { values: known, deltas, totalDelta: step(known[last], known[0]) };
}

/** A measure value — "37.86B" shares / units, "¥180.00B" of value. */
export function fmtMeasure(v: number | null | undefined, measure: EntityMeasure): string {
  if (v == null || !Number.isFinite(v)) return "—";
  return measure === "value" ? `¥${fmtCompact(v)}` : fmtCompact(v);
}

/** A signed measure difference ("+491.00M", "−¥12.30B"); "±0" when the
 *  compact magnitude rounds to nothing; "—" when unknown. */
export function fmtMeasureDelta(v: number | null | undefined, measure: EntityMeasure): string {
  if (v == null || !Number.isFinite(v)) return "—";
  const magnitude = fmtCompact(Math.abs(v));
  if (magnitude === "0") return "±0";
  return `${v > 0 ? "+" : "−"}${measure === "value" ? "¥" : ""}${magnitude}`;
}

/** Whether a delta shows as a move (its compact form is non-zero). */
export function isMeasureMove(v: number | null | undefined): boolean {
  return v != null && Number.isFinite(v) && fmtCompact(Math.abs(v)) !== "0";
}
