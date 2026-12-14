/**
 * Hedge Pairs — the DEBT scope's constants (2026-11-29, user-directed
 * "in Hedge Pairs signals, set up a new mode debt, in which yield curve
 * and index curve and broadmarket curve three curves are present"; the
 * universe fixed by "only study about broad market index such as
 * 沪深300" and "in debt auto disable other codes"; the yield side widened
 * by "besides treasury, there are other types of debt, study them").
 *
 * A debt pair is '<index>~<yield leg>': the EQUITY leg is a broad-market
 * FLAGSHIP index (the repo's `benchmark_broadmarket` tag — 上证指数 /
 * 上证50 / 沪深300 / 科创50 / 深证成指), the YIELD leg one of the ChinaBond
 * curves below (the treasury curve at 1Y / 5Y / 10Y / 30Y, or a credit
 * curve — 中短期票据 / 城投债 / 二级资本债 / 同业存单 — at its tenor). The
 * debt chart draws the pair's TWO curves only (2026-11-29, user-directed
 * "only keep two curve, one Benchmark one debt, remove others"): the index
 * benchmark curve + the yield leg — the former broad-market benchmark
 * overlay (000300) and its Benchmark dropdown are dropped in the debt
 * scope. The debt scope renders NO classification nav (2026-11-29,
 * user-directed
 * "remove classification nav on UI if on debt") — the equity leg is
 * picked from the page's own flagship row.
 * These mirror the pipeline's config (analysis/analysis_signals/config:
 * HP_DEBT_*) — keep the two in step.
 */

/** The treasury curve key (static.debt_classification.code). */
export const HP_DEBT_YIELD_CURVE = "cgb";
/** The default debt tenor (the composite > 1Y mean). */
export const HP_DEBT_YIELD_TENOR = "long";
/** The DEFAULT yield leg's code — the debt scope's default pick (CGB long). */
export const HP_DEBT_YIELD_LEG = `${HP_DEBT_YIELD_CURVE}_${HP_DEBT_YIELD_TENOR}`;

/** One yield leg a debt pair can ride. */
export interface HpDebtYieldLeg {
  /** The leg's code — the pair-code suffix '<curve>_<tenor>'. */
  code: string;
  /** static.debt_classification.code — the /yield-curve endpoint's code. */
  curve: string;
  /** The bond_tenor label token — the /yield-curve endpoint's tenor. */
  tenor: string;
  /** The curve family — the Debt dropdown's group header. */
  family: string;
  /** The grade ("" on the un-rated treasury curve). */
  grade: string;
  /** The English word the chart's axis / title carries. */
  word: string;
}

const leg = (
  curve: string,
  tenor: string,
  family: string,
  grade: string,
  word: string,
): HpDebtYieldLeg => ({ code: `${curve}_${tenor}`, curve, tenor, family, grade, word });

/** The yield legs the pipeline builds (config HP_DEBT_YIELD_LEGS — the UI
 *  mirror): the treasury curve's four standard tenors + one flagship grade
 *  per ChinaBond CREDIT family at 1Y / 3Y / 5Y (the NCDs at 1Y — their 6M /
 *  9M are near-identical). The grades inside a family measured
 *  indistinguishable (the 2026-11-29 curves study); the tenor / type is
 *  what differs — the 1Y / NCD legs are liquidity gauges, the 5Y+ legs the
 *  duration see-saw. */
export const HP_DEBT_YIELD_LEGS: ReadonlyArray<HpDebtYieldLeg> = [
  leg("cgb", "1y", "国债", "", "CGB"),
  leg("cgb", "5y", "国债", "", "CGB"),
  leg("cgb", "10y", "国债", "", "CGB"),
  leg("cgb", "30y", "国债", "", "CGB"),
  leg("cgb", "all", "国债", "", "CGB"),
  leg("cgb", "short", "国债", "", "CGB"),
  leg("cgb", "long", "国债", "", "CGB"),
  leg("mtn_aaa", "1y", "中短期票据", "AAA", "MTN AAA"),
  leg("mtn_aaa", "3y", "中短期票据", "AAA", "MTN AAA"),
  leg("mtn_aaa", "5y", "中短期票据", "AAA", "MTN AAA"),
  leg("mtn_aaa", "all", "中短期票据", "AAA", "MTN AAA"),
  leg("mtn_aaa", "short", "中短期票据", "AAA", "MTN AAA"),
  leg("mtn_aaa", "long", "中短期票据", "AAA", "MTN AAA"),
  leg("lgbv_aaa", "1y", "城投债", "AAA", "LGFV AAA"),
  leg("lgbv_aaa", "3y", "城投债", "AAA", "LGFV AAA"),
  leg("lgbv_aaa", "5y", "城投债", "AAA", "LGFV AAA"),
  leg("lgbv_aaa", "all", "城投债", "AAA", "LGFV AAA"),
  leg("lgbv_aaa", "short", "城投债", "AAA", "LGFV AAA"),
  leg("lgbv_aaa", "long", "城投债", "AAA", "LGFV AAA"),
  leg("t2_aa_plus", "1y", "二级资本债", "AA+", "T2 AA+"),
  leg("t2_aa_plus", "3y", "二级资本债", "AA+", "T2 AA+"),
  leg("t2_aa_plus", "5y", "二级资本债", "AA+", "T2 AA+"),
  leg("t2_aa_plus", "all", "二级资本债", "AA+", "T2 AA+"),
  leg("t2_aa_plus", "short", "二级资本债", "AA+", "T2 AA+"),
  leg("t2_aa_plus", "long", "二级资本债", "AA+", "T2 AA+"),
  leg("ncd_aaa", "1y", "同业存单", "AAA", "NCD AAA"),
  leg("ncd_aaa", "all", "同业存单", "AAA", "NCD AAA"),
  leg("ncd_aaa", "short", "同业存单", "AAA", "NCD AAA"),
];

/** The curve families in list order — the Debt dropdown's groups. */
export const HP_DEBT_LEG_FAMILIES: ReadonlyArray<string> = [
  ...new Set(HP_DEBT_YIELD_LEGS.map((l) => l.family)),
];

/** A yield leg's display label — "国债 · 10Y" / "中短期票据 AAA · 3Y". */
export function debtLegLabel(l: HpDebtYieldLeg): string {
  return `${l.family}${l.grade ? ` ${l.grade}` : ""} · ${l.tenor.toUpperCase()}`;
}

/** The display label of a yield leg's CODE (the history panel's
 *  codeLabel — the shared panel stays vocabulary-free); undefined for
 *  any other code. */
export function debtLegLabelByCode(code: string): string | undefined {
  const l = HP_DEBT_YIELD_LEGS.find((x) => x.code === code);
  return l ? debtLegLabel(l) : undefined;
}

/** The yield leg by code; the first-listed leg for an unknown code (the
 *  benchmark leg is always in the list). */
export function debtYieldLeg(code: string): HpDebtYieldLeg {
  return HP_DEBT_YIELD_LEGS.find((l) => l.code === code) ?? HP_DEBT_YIELD_LEGS[0];
}

/** The benchmark leg's display label. */
export const HP_DEBT_YIELD_LABEL = debtLegLabel(debtYieldLeg(HP_DEBT_YIELD_LEG));

/** The broad-market FLAGSHIP indices the debt scope allows — the UI mirror
 *  of the `benchmark_broadmarket` tag's members
 *  (database/sec_statics/sec_classification/indices/BROAD/*.json; the
 *  pipeline's debt universe resolves the same tag off
 *  stats.sec_index_tags). The debt scope renders NO classification nav
 *  (2026-11-29, user-directed "remove classification nav on UI if on
 *  debt") — the equity leg is picked from the page's own flagship row
 *  over this list, so the list is mirrored here rather than read off a
 *  nav tree. A flagship with no PE source (399001 深证成指) is still a
 *  flagship: picking it shows the page's "no debt portfolio" state. */
export const HP_DEBT_FLAGSHIPS: ReadonlyArray<{ code: string; name: string }> = [
  { code: "000001", name: "上证指数" },
  { code: "000016", name: "上证50" },
  { code: "000300", name: "沪深300" },
  { code: "000688", name: "科创50" },
  { code: "399001", name: "深证成指" },
];

/** The default debt pair's equity leg (上证指数 — the flagship whose
 *  debt-wash cell carries the deepest, most consistent evidence). */
export const HP_DEBT_DEFAULT_INDEX = "000001";

/** The portfolio rule's sub type in the debt scope (portfolio_sub_type). */
export const HP_DEBT_PORTFOLIO_SUB_TYPE = "debt_wash";

/** The composite debt pair id — '<index>~<curve>_<tenor>' (the pipeline's
 *  code); the benchmark leg unless a yield leg is given. */
export function debtPairCode(indexCode: string, legCode?: string): string {
  return `${indexCode}~${legCode ?? HP_DEBT_YIELD_LEG}`;
}

/** The two leg codes of a debt pair (the rules roster matches a portfolio
 *  whose BOTH split parts sit in the codes). */
export function debtLegCodes(indexCode: string, legCode?: string): [string, string] {
  return [indexCode, legCode ?? HP_DEBT_YIELD_LEG];
}
