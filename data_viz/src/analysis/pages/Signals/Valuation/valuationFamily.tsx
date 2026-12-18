/**
 * The Valuation FAMILY — the configuration of the shared forecast-rule
 * kit (`@/shared/components/forecast-rule`, 2026-12-14, user-directed
 * "refactor and simplify analysis signals risks to reference valuation
 * rules"): the page's vocabulary (the valuation TYPE / SUB TYPE labels,
 * the cheap/expensive sides and their reading words off the document's
 * cheap_end), its canonical fetchers (the API payload's `valuation_*`
 * keys mapped once at the boundary), the chart's absolute-read right
 * axis (a percentile curve beside a level curve) and its AI-ask spec.
 * The nine near-copy files this page used to carry
 * (ValuationRulesPanel / ValuationPerformancePanel / ValuationCurvesChart
 * / valuationCurvesOption / valuationRuleDetails / valuationMeta /
 * ValuationSideChip / ValuationPanel) are the kit's surfaces now.
 */
import type { AiAskInstrument } from "@/shared/ai-ask";
import {
  createForecastRuleFamily,
  rankPctWord,
  type ForecastCurve,
  type ForecastPerfRow,
  type ForecastRule,
  type ForecastRuleDocument,
  type ForecastZones,
} from "@/shared/components/forecast-rule";
import {
  fetchValuationCurves,
  fetchValuationPerformance,
  fetchValuationRules,
} from "@/lib/api-client";
import type {
  ValuationCurve,
  ValuationRule,
  ValuationSecType,
} from "@shared/types";

/** The Signals Valuation API prefix — the cache invalidation target of
 *  the nav Refresh and of the page's ad-hoc run (every Signals Valuation
 *  read). */
export const VALUATION_API_PREFIX = "/api/analysis/signals/valuation/";

/** The VALUATION SIDES in display order (the static.label_dim
 *  'valuation_side' words the API decodes — cheap, then expensive). A
 *  side is a READING, never a trigger (user-directed 2026-12-06
 *  "valuation does not trigger buy/sell, replace action with side to
 *  cheap/expensive"). */
export type ValuationSide = "cheap" | "expensive";
export const VALUATION_SIDES: readonly ValuationSide[] = [
  "cheap",
  "expensive",
];

/** The VALUATION TYPE labels — the type picker's options (server order:
 *  pe, pe_ratio, equity_bond_premium, spread_treasury, spread_policy,
 *  bond_equity_premium — the rules response's first-seen order per
 *  security). */
export const VALUATION_TYPE_LABELS: Record<string, string> = {
  pe: "PE",
  pe_ratio: "PE ratio",
  equity_bond_premium: "Equity-bond premium",
  spread_treasury: "Spread vs treasury",
  spread_policy: "Spread vs policy",
  bond_equity_premium: "Bond-equity premium",
};

/** The VALUATION SUB TYPE words — the rule under the picked type. */
export const VALUATION_SUB_TYPE_LABELS: Record<string, string> = {
  level: "level",
};

/** The side's word off the document's cheap_end — the READING's anchor,
 *  stated never inverted (PE: low; the debt spreads: HIGH). */
const valuationSideWord = (
  side: ValuationSide,
  reading: { cheap_end?: "low" | "high" } | null | undefined,
): string => {
  if (reading?.cheap_end == null) return "—";
  const cheapHigh = reading.cheap_end === "high";
  const atHigh = cheapHigh ? side === "cheap" : side === "expensive";
  return `${atHigh ? "high" : "low"} end`;
};

/** A curve unit in words for the AI Ask series table. */
const UNIT_WORDS: Record<ValuationCurve["unit"], string> = {
  ratio: "x",
  bp: "bp",
  percentile: "percentile",
};

/** The AI Ask instrument class of each scope (the debt curve domain has
 *  none in the ask's vocabulary — the instrument is the series alone). */
const ASSET_CLASS_BY_SEC_TYPE: Partial<
  Record<ValuationSecType, AiAskInstrument["assetClass"]>
> = { etf: "etf", index: "index", stock: "stock", industry: "industry" };

// -- the canonical mappers (the API payload's valuation_* keys) --------------

const mapRule = (r: ValuationRule): ForecastRule => ({
  type: r.valuation_type,
  sub_type: r.valuation_sub_type,
  rule_entry: r.rule_entry,
  document: r.document as ForecastRuleDocument | null,
  params: r.params,
  curve_last_date: r.curve_last_date,
  performance: r.performance.map(
    (p): ForecastPerfRow => ({ ...p, sub_type: p.valuation_sub_type }),
  ),
  updated_at: r.updated_at,
});

const mapCurve = (cv: ValuationCurve): ForecastCurve => ({
  ...cv,
  sub_type: cv.valuation_sub_type,
});

// -- the family --------------------------------------------------------------

export const valuationFamily = createForecastRuleFamily<
  ValuationSide,
  ValuationSecType
>({
  familyWord: "valuation",
  sides: VALUATION_SIDES,
  sideChipLabel: { cheap: "CHEAP", expensive: "EXPENSIVE" },
  // cheap takes the success hue and expensive the error hue — the hues
  // the rules panel's evidence numbers wear for the two sides
  sideChipTone: (side) => (side === "cheap" ? "success" : "error"),
  sideWord: valuationSideWord,
  typeLabels: VALUATION_TYPE_LABELS,
  subTypeLabels: VALUATION_SUB_TYPE_LABELS,
  rulesCaptionNoun: "Valuation rules",
  rulesEmptyNote: (
    <>
      No rules yet — the analysis.valuation pipeline writes them on its
      next run.
    </>
  ),
  // the sides row — each side at its own end of the own-history rank:
  // cheap sits in the cheap end's outer zone_frac, expensive in the
  // other end's
  detailsSidesToken: (reading, evaluation, zonePct) => {
    if (reading == null || evaluation == null || zonePct == null) {
      return "(see the rule document)";
    }
    const cheapHigh = reading.cheap_end === "high";
    return `cheap @ ${cheapHigh ? "high" : "low"} ${
      cheapHigh ? `≥${100 - zonePct}` : `≤${zonePct}`
    }% · expensive @ ${cheapHigh ? "low" : "high"} ${
      cheapHigh ? `≤${zonePct}` : `≥${100 - zonePct}`
    }%`;
  },
  perfGroupTips: {
    curve:
      "The rule's own valuation curve (the PE level; a spread carrying its benchmark offset)",
    underlying:
      "The security's underlying movement curve — no benchmark (the price chain / composite level; the raw yield on debt)",
  },
  chart: {
    titleNoun: "valuation curves",
    emptyWord: "valuation",
    freshnessNoun: "valuation",
    // a rule may place its curve on the right axis on the absolute read
    // only (a percentile curve beside a level curve); the % read is one
    // shared rank axis
    rightAxis: "absOnly",
    defaultAxisUnit: "ratio",
    // the side zones — the cheap / expensive edges oriented by the
    // document's cheap end
    zoneEdges: (zones: ForecastZones | null) => {
      if (zones == null || zones.zoneFrac == null || zones.cheapEnd == null) {
        return null;
      }
      const cheapHigh = zones.cheapEnd === "high";
      const cheap = cheapHigh ? 1 - zones.zoneFrac : zones.zoneFrac;
      const expensive = cheapHigh ? zones.zoneFrac : 1 - zones.zoneFrac;
      return [
        {
          y: cheap,
          label: `cheap ${cheapHigh ? "≥" : "≤"} ${rankPctWord(cheap)}`,
        },
        {
          y: expensive,
          label: `expensive ${cheapHigh ? "≤" : "≥"} ${rankPctWord(expensive)}`,
        },
      ];
    },
  },
  aiAsk: ({ name, code, secType, type, hasRows, ruleRows, curves }) => {
    if (type == null || !hasRows || curves.length === 0) return null;
    const typeLabel = VALUATION_TYPE_LABELS[type] ?? type;
    const ruleBySub = new Map(ruleRows.map((r) => [r.sub_type, r] as const));
    const describe = (cv: ForecastCurve): string => {
      const document = ruleBySub.get(cv.sub_type)?.document;
      const ends = document?.reading?.cheap_end === "high"
        ? "the HIGH end is the cheap side, the LOW end the expensive side"
        : "the LOW end is the cheap side, the HIGH end the expensive side";
      return `${cv.label} (rule ${typeLabel} · ${cv.sub_type}, in ${cv.unit}, ${cv.axis} axis): ${document?.meaning ?? ""} Read against its own history — ${ends}; valuation is a reading, not a buy/sell trigger.`;
    };
    return {
      intro:
        `${name} (${code}) — ${typeLabel} valuation curves (the Valuation signals page): `
        + "one curve per valuation rule (valuation type · sub type). Valuation is a "
        + "long-horizon reading of where a curve sits against its own history — its "
        + "sides are cheap / expensive, never a trigger. "
        + curves.map(describe).join(" "),
      instruments: [{
        code,
        name,
        assetClass: ASSET_CLASS_BY_SEC_TYPE[secType as ValuationSecType],
      }],
      series: curves.map((cv) => ({
        name: cv.label,
        unit: UNIT_WORDS[cv.unit],
        description: describe(cv),
      })),
      state: { valuation_type: typeLabel },
      searchKeywords: [name, code, typeLabel, "valuation", ...curves.map((cv) => cv.label)],
    };
  },
  runModule: "analysis_signals.valuation",
  apiPrefix: VALUATION_API_PREFIX,
  // the picked type's side zones — the rule documents' evaluation
  // .zone_frac + reading.cheap_end (every rule of a type shares the
  // type's reading end)
  zonesOf: (ruleRows): ForecastZones | null => {
    const doc = ruleRows.find((r) => r.document != null)?.document ?? null;
    if (!doc) return null;
    const zoneFrac = doc.evaluation?.zone_frac;
    return {
      zoneFrac: Number.isFinite(zoneFrac) ? zoneFrac : null,
      cheapEnd: doc.reading?.cheap_end ?? null,
    };
  },
  fetchRules: async (secType, code) =>
    (await fetchValuationRules(secType, code)).rules.map(mapRule),
  fetchCurves: async (secType, code, type) => {
    const r = await fetchValuationCurves(secType, code, type);
    if (r == null || r.valuation_type !== type) return null;
    return {
      sec_type: r.sec_type,
      code: r.code,
      type: r.valuation_type,
      curves: r.curves.map(mapCurve),
      last_date: r.last_date,
      source_last_date: r.source_last_date,
    };
  },
  fetchPerformance: async (secType, code, type) => {
    const r = await fetchValuationPerformance(secType, code, type);
    if (r == null || r.valuation_type !== type) return null;
    return {
      sec_type: r.sec_type,
      code: r.code,
      type: r.valuation_type,
      rows: r.rows.map(
        (p): ForecastPerfRow => ({ ...p, sub_type: p.valuation_sub_type }),
      ),
    };
  },
});
