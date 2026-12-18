/**
 * The Risks FAMILY — the configuration of the shared forecast-rule kit
 * (`@/shared/components/forecast-rule`, 2026-12-14, user-directed
 * "refactor and simplify analysis signals risks to reference valuation
 * rules"): the page's vocabulary (the risk TYPE / SUB TYPE labels, the
 * generic high/low sides and their reading words), its canonical
 * fetchers (the API payload's `risk_*` keys mapped once at the
 * boundary), the chart's banded right-axis configuration (the slope
 * family's pinned lower band) and its AI-ask spec. The nine near-copy
 * files this page used to carry (RisksRulesPanel / RisksPerformancePanel
 * / RisksCurvesChart / risksCurvesOption / risksRuleDetails / risksMeta
 * / RiskSideChip / RisksPanel) are the kit's surfaces now.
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
  fetchRiskCurves,
  fetchRiskPerformance,
  fetchRiskRules,
} from "@/lib/api-client";
import type {
  RiskCurve,
  RiskRule,
  RiskSecType,
} from "@shared/types";

/** The Signals Risks API prefix — cache invalidation target of nav
 *  Refresh and of the page's ad-hoc run. */
export const RISKS_API_PREFIX = "/api/analysis/signals/risks/";

/** The RISK SIDES — the generic positional pair (user-directed
 *  2026-12-11 "in analysis signals risks, the side is only named
 *  high/low"); the rule's reading says what each end means. */
export type RiskSide = "high" | "low";
export const RISK_SIDES: readonly RiskSide[] = ["high", "low"];

/** The RISK TYPE labels — the type picker's options. */
export const RISK_TYPE_LABELS: Record<string, string> = {
  margin: "Margin",
  roof_floor_gap: "Roof/Floor Gaps",
  trend: "Trend",
};

/** The RISK SUB TYPE words — the rule under the picked type (the curve
 *  grain IS the rule grain: each sub type its own curve + rank).
 *  exchange_mean rides no rule row — the industry margin charts'
 *  reference overlay (the 2nd plot, the market-wide mean of the two
 *  exchanges' margin balances). */
export const RISK_SUB_TYPE_LABELS: Record<string, string> = {
  balance: "balance",
  exchange_mean: "exchange mean",
  range_position_60d: "range position 60d",
  range_position_120d: "range position 120d",
  range_position_252d: "range position 252d",
  range_position_504d: "range position 504d",
  slope_60d: "slope 60d",
  slope_120d: "slope 120d",
  slope_252d: "slope 252d",
  slope_504d: "slope 504d",
  leg_monotone: "leg monotone",
};

/** The rule-READING word a side carries for the picked rule — the
 *  document's own ``side_words`` (roof-pressed / floor-tested; the
 *  slope's steep climb / fall) or the leveraged/deleveraged pair off
 *  ``leveraged_end``. */
export const riskSideWord = (
  side: RiskSide,
  reading: {
    leveraged_end?: "low" | "high";
    side_words?: Record<string, string> | null;
  } | null | undefined,
): string => {
  const own = reading?.side_words?.[side];
  if (own) return own;
  if (reading?.leveraged_end == null) return side;
  return side === reading.leveraged_end ? "leveraged" : "deleveraged";
};

/** A curve unit in words for the AI Ask series table. */
const UNIT_WORDS: Record<RiskCurve["unit"], string> = {
  yuan: "yuan (亿)",
  ratio: "x",
  bp: "bp",
  percentile: "percentile",
  percent: "%",
};

/** The AI Ask instrument class of each scope (the exchange venues have
 *  none in the ask's vocabulary — the instrument is the venue code). */
const ASSET_CLASS_BY_SEC_TYPE: Partial<
  Record<RiskSecType, AiAskInstrument["assetClass"]>
> = { etf: "etf", index: "index", stock: "stock", industry: "industry" };

// -- the canonical mappers (the API payload's risk_* keys) -------------------

const mapRule = (r: RiskRule): ForecastRule => ({
  type: r.risk_type,
  sub_type: r.risk_sub_type,
  rule_entry: r.rule_entry,
  document: r.document as ForecastRuleDocument | null,
  params: r.params,
  curve_last_date: r.curve_last_date,
  performance: r.performance.map(
    (p): ForecastPerfRow => ({ ...p, sub_type: p.risk_sub_type }),
  ),
  updated_at: r.updated_at,
});

const mapCurve = (cv: RiskCurve): ForecastCurve => ({
  ...cv,
  sub_type: cv.risk_sub_type,
});

// -- the family --------------------------------------------------------------

export const risksFamily = createForecastRuleFamily<RiskSide, RiskSecType>({
  familyWord: "risk",
  sides: RISK_SIDES,
  sideChipLabel: { high: "HIGH", low: "LOW" },
  // the HIGH side wears the error hue (elevated risk readings sit at
  // the high end), the LOW side success (cleared-out positioning)
  sideChipTone: (side) => (side === "low" ? "success" : "error"),
  sideWord: riskSideWord,
  typeLabels: RISK_TYPE_LABELS,
  subTypeLabels: RISK_SUB_TYPE_LABELS,
  rulesCaptionNoun: "Risk rules",
  rulesEmptyNote: (
    <>
      No rules yet — the analysis_signals.risks pipeline writes them on its
      next run.
    </>
  ),
  // the sides row — the generic positional pair at the rank's outer
  // zones, each carrying the rule's OWN reading word
  detailsSidesToken: (reading, evaluation, zonePct) =>
    reading != null && evaluation != null && zonePct != null
      ? `high @ ≥${100 - zonePct}% ${riskSideWord("high", reading)} · low @ ≤${zonePct}% ${riskSideWord("low", reading)}`
      : "(see the rule document)",
  perfGroupTips: {
    curve: "The rule's own risk curve (the margin financing balance level)",
    underlying:
      "The security's underlying movement curve — no benchmark (the price chain / composite level)",
  },
  chart: {
    titleNoun: "risk curves",
    emptyWord: "risk",
    freshnessNoun: "risk",
    // the slope family rides a SECOND right axis in BOTH reads whose
    // data band is pinned into the lower 20% of the plot (2026-12-12,
    // user-directed "move the slope y-axis to lower 20% to right
    // y-axis that does not largely overlap main margin position curve")
    rightAxis: "banded",
    defaultAxisUnit: "yuan",
    // the side zones are the LEFT rank axis' geometry — the positional
    // high / low edges (a right-axis series never carries them)
    zoneEdges: (zones: ForecastZones | null) => {
      if (zones == null || zones.zoneFrac == null) return null;
      const f = zones.zoneFrac;
      return [
        { y: 1 - f, label: `high ≥ ${rankPctWord(1 - f)}` },
        { y: f, label: `low ≤ ${rankPctWord(f)}` },
      ];
    },
  },
  aiAsk: ({ name, code, secType, type, hasRows, ruleRows, curves }) => {
    if (type == null || !hasRows || curves.length === 0) return null;
    const typeLabel = RISK_TYPE_LABELS[type] ?? type;
    const ruleBySub = new Map(ruleRows.map((r) => [r.sub_type, r] as const));
    const describe = (cv: ForecastCurve): string => {
      const document = ruleBySub.get(cv.sub_type)?.document;
      const ends = `the HIGH end reads ${riskSideWord("high", document?.reading)}, the LOW end ${riskSideWord("low", document?.reading)}`;
      return `${cv.label} (rule ${typeLabel} · ${cv.sub_type}, in ${cv.unit}, ${cv.axis} axis): ${document?.meaning ?? ""} Read against its own history — ${ends}; risk is a reading, not a buy/sell trigger.`;
    };
    return {
      intro:
        `${name} (${code}) — ${typeLabel} risk curves (the Risks signals page): `
        + "one curve per risk rule (risk type · sub type). Risk is a long-horizon "
        + "reading of where a leverage/risk gauge sits against its own history — "
        + "its sides are high / low (the outer zones of the own-history rank), "
        + "never a buy/sell trigger. "
        + curves.map(describe).join(" "),
      instruments: [{
        code,
        name,
        assetClass: ASSET_CLASS_BY_SEC_TYPE[secType as RiskSecType],
      }],
      series: curves.map((cv) => ({
        name: cv.label,
        unit: UNIT_WORDS[cv.unit],
        description: describe(cv),
      })),
      state: { risk_type: typeLabel },
      searchKeywords: [
        name,
        code,
        typeLabel,
        "risk",
        "margin",
        "融资余额",
        "roof/floor",
        "顶底",
        "range position",
        ...curves.map((cv) => cv.label),
      ],
    };
  },
  runModule: "analysis_signals.risks",
  apiPrefix: RISKS_API_PREFIX,
  // the sides are the generic positional pair — the zone edges sit at
  // the rank's own ends, no anchor needed
  zonesOf: (ruleRows): ForecastZones | null => {
    const doc = ruleRows.find((r) => r.document != null)?.document ?? null;
    if (!doc) return null;
    const zoneFrac = doc.evaluation?.zone_frac;
    return { zoneFrac: Number.isFinite(zoneFrac) ? zoneFrac : null };
  },
  // the SECOND chart — the two exchanges' own margin balance curves as
  // a chart of their own below the industry's margin plot (the
  // exchange context: how the industry's per-member-normalized curve
  // sits against the venues' official market-wide totals). Industry +
  // margin only.
  referenceChart: (secType, type) =>
    secType === "industry" && type === "margin"
      ? "Exchange margin curves (SSE / SZSE)"
      : null,
  fetchRules: async (secType, code) =>
    (await fetchRiskRules(secType, code)).rules.map(mapRule),
  fetchCurves: async (secType, code, type) => {
    const r = await fetchRiskCurves(secType, code, type);
    if (r == null || r.risk_type !== type) return null;
    return {
      sec_type: r.sec_type,
      code: r.code,
      type: r.risk_type,
      curves: r.curves.map(mapCurve),
      // the SECOND chart's curves — the two exchanges' own margin
      // balance curves, a chart of their own below the industry's
      // (2026-12-17 user-directed "revert to plot as two exchange
      // curve, no mean curve; then migrate to set up a 2nd plot chart
      // not in the same plot as the industry margin")
      reference: r.exchange_curves?.map(mapCurve),
      last_date: r.last_date,
      source_last_date: r.source_last_date,
    };
  },
  fetchPerformance: async (secType, code, type) => {
    const r = await fetchRiskPerformance(secType, code, type);
    if (r == null || r.risk_type !== type) return null;
    return {
      sec_type: r.sec_type,
      code: r.code,
      type: r.risk_type,
      rows: r.rows.map(
        (p): ForecastPerfRow => ({ ...p, sub_type: p.risk_sub_type }),
      ),
    };
  },
});
