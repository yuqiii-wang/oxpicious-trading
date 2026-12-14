/**
 * ValuationPanel — the Valuation page's PER-SECURITY content, modelled on
 * the Short-Term Movs `SignalTrendPanel` (2026-12-06, user-directed
 * "rules sit above chart, and performance history below chart"). Top to
 * bottom:
 *
 *   1. the shared population strip — the VALUATION TYPE pick + the rule
 *      count (SignalPopulationToggles);
 *   2. the RULES panel ABOVE the chart (ValuationRulesPanel) — one row
 *      per rule: a (valuation_type, valuation_sub_type) pair;
 *   3. the CHART — ONE VALUATION CURVE PER RULE of the picked type
 *      (ValuationCurvesChart; several rules under a type = several
 *      curves), carrying the AD-HOC RUN button; its read mode is the
 *      shared Absolute / % toggle defaulting to the % read (the
 *      own-history percentile, with the rule's side zones drawn);
 *   4. the PERFORMANCE HISTORY panel BELOW the chart
 *      (ValuationPerformancePanel) — the dated forward high / low
 *      forecasts per side and horizon (1y / 2y / 3y / 5y).
 *
 * ONE panel-level pick (the valuation TYPE) drives every surface — the
 * Short-Term Movs rule. The type options are the rules response's
 * valuation types (server order); the landing view is the first type
 * whose curve the security carries (a rule row's curve_last_date).
 *
 * THE PAGE CARRIES NO PARAMETER INPUT: the forward-extremes evaluation
 * adapts no parameter (it is fixed in the rule document) and the rules
 * ship none as a start — no gradient, no trigger, no per-security
 * editor.
 *
 * THE AD-HOC RUN (user-directed 2026-12-06: "only compute important
 * codes for valuation … provide in UI a btn that if data is not found or
 * missing the latest date data, ok to ad-hoc run"): the nightly computes
 * only the IMPORTANT codes; when the picked security has no valuation
 * row, or its curve ends before the source's newest date
 * (analysis.pe / the curve's dated spread), the shared AnalysisRunButton
 * offers the single-security recompute through the owning area server
 * (POST /api/analysis/run-analysis — module `valuation`), and the panel
 * refetches on completion.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Alert, Box, CircularProgress, Stack, Typography } from "@mui/material";
import { SignalPopulationToggles } from "@/shared/components/signal-code-trend";
import { useChartData } from "@/shared/charts/base-chart";
import type { AiAskInstrument, AiAskSpec } from "@/shared/ai-ask";
import AnalysisRunButton from "@/components/AnalysisRunButton";
import {
  fetchValuationCurves,
  fetchValuationRules,
  invalidateCacheForPrefix,
} from "@/lib/api-client";
import type {
  ValuationCurve,
  ValuationRule,
  ValuationSecType,
} from "@shared/types";
import ValuationCurvesChart from "./ValuationCurvesChart";
import type { SideZones } from "./valuationCurvesOption";
import ValuationPerformancePanel from "./ValuationPerformancePanel";
import ValuationRulesPanel from "./ValuationRulesPanel";
import {
  VALUATION_API_PREFIX,
  VALUATION_TYPE_LABELS,
  valuationTypeLabel,
} from "./valuationMeta";

interface Props {
  secType: ValuationSecType;
  /** The exact analysis.valuation key (debt: the '<curve>_<tenor>' series). */
  code: string;
  name: string;
  /** The nav Refresh's bump — remounts the fetches. */
  refreshKey: number;
}

/** The AI Ask instrument class of each scope (the debt curve domain has
 *  none in the ask's vocabulary — the instrument is the series alone). */
const ASSET_CLASS_BY_SEC_TYPE: Partial<
  Record<ValuationSecType, AiAskInstrument["assetClass"]>
> = { etf: "etf", index: "index", stock: "stock", industry: "industry" };

/** A curve unit in words for the AI Ask series table. */
const UNIT_WORDS: Record<ValuationCurve["unit"], string> = {
  ratio: "x",
  bp: "bp",
  percentile: "percentile",
};

export default function ValuationPanel(
  { secType, code, name, refreshKey }: Props,
) {
  // The security's RULES — every valuation type (fetched HERE: the rules
  // panel draws the picked type's rows and the type picker's options are
  // the response's types). A failed fetch degrades to the chart-only
  // surfaces (a warning, never a page error).
  const [rules, setRules] = useState<ValuationRule[]>([]);
  const [rulesError, setRulesError] = useState<string | null>(null);
  const [rulesLoading, setRulesLoading] = useState(true);
  const [expandedRule, setExpandedRule] = useState<string | null>(null);

  // The user's OWN pick of the valuation TYPE — the type and the
  // security it was picked on (null = never picked: the data-aware
  // default below rules).
  const [pick, setPick] = useState<{ type: string; at: string } | null>(null);
  // The ad-hoc run's bump — refetch the curves + the history after a run.
  const [runKey, setRunKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setRules([]);
    setRulesError(null);
    setRulesLoading(true);
    setExpandedRule(null);
    fetchValuationRules(secType, code)
      .then((resp) => {
        if (!cancelled) setRules(resp.rules);
      })
      .catch((e: unknown) => {
        if (!cancelled) setRulesError(e instanceof Error ? e.message : String(e));
      })
      .finally(() => {
        if (!cancelled) setRulesLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [secType, code]);

  // The type picker's options: the rules' valuation types in server order
  // (pe, spread_treasury, spread_policy).
  const valuationTypes = useMemo(() => {
    const seen: string[] = [];
    for (const r of rules) {
      if (!seen.includes(r.valuation_type)) seen.push(r.valuation_type);
    }
    return seen;
  }, [rules]);
  // The types whose CURVE this security carries (its rows exist), server
  // order — the landing view is the first of them, so a structurally
  // empty type (the treasury curve has no spread to itself) never opens
  // the page.
  const typesWithCurve = useMemo(
    () =>
      valuationTypes.filter((t) =>
        rules.some((r) => r.valuation_type === t && r.curve_last_date != null)
      ),
    [valuationTypes, rules],
  );
  // The pick in force (null = no rule built yet) — DERIVED, never synced:
  //   • the user's own pick of THIS security always holds (even a type
  //     carrying no curve here — they asked for it);
  //   • a pick carried to another security holds while that type has a
  //     curve there (the pick follows the user across codes / tenors);
  //   • otherwise the first type with a curve, else the first type.
  const secKey = `${secType}|${code}`;
  const valuationType = useMemo(() => {
    if (valuationTypes.length === 0) return null;
    const landing = typesWithCurve[0] ?? valuationTypes[0];
    if (pick == null) return landing;
    const known = valuationTypes.includes(pick.type);
    if (pick.at === secKey) return known ? pick.type : landing;
    return known && typesWithCurve.includes(pick.type) ? pick.type : landing;
  }, [valuationTypes, typesWithCurve, pick, secKey]);
  // A TYPE switch re-scopes the rule rows — the expanded rule of the old
  // type is stale.
  useEffect(() => {
    setExpandedRule(null);
  }, [valuationType]);

  // The picked type's RULE rows + the security's CURVES of that type (the
  // parent owns the response — the chart never fetches its own).
  const ruleRows = useMemo(
    () => rules.filter((r) => r.valuation_type === valuationType),
    [rules, valuationType],
  );
  const curves = useChartData(
    () =>
      valuationType != null
        ? fetchValuationCurves(secType, code, valuationType)
        : Promise.resolve(null),
    [secType, code, valuationType, refreshKey, runKey],
  );
  // useChartData keeps the previous result while the next loads — only
  // the response of THIS security + type is read
  const resp = useMemo(
    () =>
      curves.data &&
      curves.data.sec_type === secType &&
      curves.data.code === code &&
      curves.data.valuation_type === valuationType
        ? curves.data
        : null,
    [curves.data, secType, code, valuationType],
  );

  // ---- Freshness test, on the LAST SUCCESSFUL fetch (stale rows stay on
  //      screen under the spinner — the AnalysisRunButton convention):
  //      the curve is absent, or ends before the source's newest date.
  const hasRows = resp != null && resp.curves.some((cv) => cv.points.length > 0);
  const empty = resp != null && !hasRows;
  const noSource = resp != null && resp.source_last_date == null;
  const stale =
    hasRows && resp != null && resp.source_last_date != null &&
    (resp.last_date ?? "") < resp.source_last_date;
  const showRun =
    resp != null && !curves.loading && (empty ? !noSource : stale);

  const freshness = resp == null
    ? curves.loading
      ? "loading the valuation curves…"
      : ""
    : empty
      ? (noSource
          ? "no source data on record — nothing to compute"
          : `no valuation rows yet · source through ${resp.source_last_date}`)
      : `last row ${resp.last_date ?? "—"} · source ${resp.source_last_date ?? "—"}`
        + (stale ? " · behind source" : " · up to date");

  const handleRunCompleted = useCallback(() => {
    invalidateCacheForPrefix(VALUATION_API_PREFIX);
    setRunKey((k) => k + 1);
  }, []);

  // The picked type's side zones of the % read — the rule documents'
  // evaluation.zone_frac + reading.cheap_end (every rule of a type
  // shares the type's reading end). Null until the documents carry the
  // forward-extremes evaluation.
  const zones = useMemo<SideZones | null>(() => {
    const doc = ruleRows.find((r) => r.document != null)?.document ?? null;
    if (!doc) return null;
    const zoneFrac = doc.evaluation.zone_frac;
    return {
      zoneFrac: Number.isFinite(zoneFrac) ? zoneFrac : null,
      cheapEnd: doc.reading.cheap_end,
    };
  }, [ruleRows]);

  // The chart's AI Ask context (BaseChart's `aiAsk` spec): the picked
  // security + what each curve is and how its sides read — the LLM sees
  // the CURRENT type's view, never a bare line. A side is a reading,
  // never a trigger: the spec never says buy / sell.
  const aiAsk = useMemo<AiAskSpec | null>(() => {
    if (valuationType == null || !hasRows || resp == null) return null;
    const typeLabel = valuationTypeLabel(valuationType);
    const ruleBySub = new Map(
      ruleRows.map((r) => [r.valuation_sub_type, r] as const),
    );
    const describe = (cv: ValuationCurve): string => {
      const document = ruleBySub.get(cv.valuation_sub_type)?.document;
      const ends = document?.reading.cheap_end === "high"
        ? "the HIGH end is the cheap side, the LOW end the expensive side"
        : "the LOW end is the cheap side, the HIGH end the expensive side";
      return `${cv.label} (rule ${typeLabel} · ${cv.valuation_sub_type}, in ${cv.unit}, ${cv.axis} axis): ${document?.meaning ?? ""} Read against its own history — ${ends}; valuation is a reading, not a buy/sell trigger.`;
    };
    return {
      intro:
        `${name} (${code}) — ${typeLabel} valuation curves (the Valuation signals page): `
        + "one curve per valuation rule (valuation type · sub type). Valuation is a "
        + "long-horizon reading of where a curve sits against its own history — its "
        + "sides are cheap / expensive, never a trigger. "
        + resp.curves.map(describe).join(" "),
      instruments: [{
        code,
        name,
        assetClass: ASSET_CLASS_BY_SEC_TYPE[secType],
      }],
      series: resp.curves.map((cv) => ({
        name: cv.label,
        unit: UNIT_WORDS[cv.unit],
        description: describe(cv),
      })),
      state: { valuation_type: typeLabel },
      searchKeywords: [name, code, typeLabel, "valuation", ...resp.curves.map((cv) => cv.label)],
    };
  }, [valuationType, hasRows, resp, ruleRows, name, code, secType]);

  const curveError = curves.error
    ? `Failed to load the valuation curves: ${curves.error}`
    : null;

  return (
    <Stack spacing={2}>
      {/* the panel's pick — the VALUATION TYPE drives the rules panel, the
          chart's curves and the performance history below */}
      {valuationTypes.length > 0 && (
        <SignalPopulationToggles
          count={ruleRows.length}
          countNoun="rule"
          signalType={valuationType}
          signalTypeOptions={valuationTypes}
          signalTypeLabels={VALUATION_TYPE_LABELS}
          onSignalTypeChange={(t) => setPick({ type: t, at: secKey })}
        />
      )}
      {rulesError ? (
        <Alert severity="warning">
          Failed to load {code} valuation rules: {rulesError}
        </Alert>
      ) : rulesLoading ? (
        <Box sx={{ display: "flex", justifyContent: "center", py: 2 }}>
          <CircularProgress size={24} />
        </Box>
      ) : (
        <ValuationRulesPanel
          rules={ruleRows}
          expandedKey={expandedRule}
          onExpandedKeyChange={setExpandedRule}
        />
      )}
      <ValuationCurvesChart
        name={name}
        valuationType={valuationType ?? ""}
        curves={resp?.curves}
        zones={zones}
        loading={curves.loading}
        error={curveError}
        aiAsk={aiAsk}
      >
        {freshness && (
          <Typography
            variant="caption"
            color={showRun ? "warning.main" : "text.secondary"}
            sx={{ fontSize: "0.72rem" }}
          >
            {freshness}
          </Typography>
        )}
        {showRun && (
          <AnalysisRunButton
            module="analysis_signals.valuation"
            secType={secType}
            code={code}
            hasData={!empty}
            stale={stale}
            onCompleted={handleRunCompleted}
          />
        )}
      </ValuationCurvesChart>
      {valuationType != null && (
        <ValuationPerformancePanel
          secType={secType}
          code={code}
          valuationType={valuationType}
          refreshKey={refreshKey + runKey}
        />
      )}
    </Stack>
  );
}
