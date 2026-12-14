/**
 * RisksPanel — the Risks page's PER-SECURITY content, structural twin of
 * Signals/Valuation/ValuationPanel.tsx (modelled on Short-Term Movs):
 *
 *   1. SignalPopulationToggles — the RISK TYPE pick + the rule count;
 *   2. RisksRulesPanel (ABOVE the chart) — one row per rule;
 *   3. RisksCurvesChart — one risk curve per rule, carrying freshness +
 *      the ad-hoc AnalysisRunButton (`analysis_signals.risks`);
 *   4. RisksPerformancePanel (BELOW the chart) — dated month-end
 *      forward-extremes history on both curve and underlying targets.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Alert, Box, CircularProgress, Stack, Typography } from "@mui/material";
import { SignalPopulationToggles } from "@/shared/components/signal-code-trend";
import { useChartData } from "@/shared/charts/base-chart";
import type { AiAskInstrument, AiAskSpec } from "@/shared/ai-ask";
import AnalysisRunButton from "@/components/AnalysisRunButton";
import {
  fetchRiskCurves,
  fetchRiskRules,
  invalidateCacheForPrefix,
} from "@/lib/api-client";
import type { RiskCurve, RiskRule, RiskSecType } from "@shared/types";
import RisksCurvesChart from "./RisksCurvesChart";
import type { RiskSideZones } from "./risksCurvesOption";
import RisksPerformancePanel from "./RisksPerformancePanel";
import RisksRulesPanel from "./RisksRulesPanel";
import {
  RISK_TYPE_LABELS,
  RISKS_API_PREFIX,
  riskSideWord,
  riskTypeLabel,
} from "./risksMeta";

interface Props {
  secType: RiskSecType;
  code: string;
  name: string;
  refreshKey: number;
}

const ASSET_CLASS_BY_SEC_TYPE: Partial<
  Record<RiskSecType, AiAskInstrument["assetClass"]>
> = { etf: "etf", index: "index", stock: "stock", industry: "industry" };

const UNIT_WORDS: Record<RiskCurve["unit"], string> = {
  yuan: "yuan (亿)",
  ratio: "x",
  bp: "bp",
  percentile: "percentile",
  percent: "%",
};

export default function RisksPanel({ secType, code, name, refreshKey }: Props) {
  const [rules, setRules] = useState<RiskRule[]>([]);
  const [rulesError, setRulesError] = useState<string | null>(null);
  const [rulesLoading, setRulesLoading] = useState(true);
  const [expandedRule, setExpandedRule] = useState<string | null>(null);

  const [pick, setPick] = useState<{ type: string; at: string } | null>(null);
  const [runKey, setRunKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setRules([]);
    setRulesError(null);
    setRulesLoading(true);
    setExpandedRule(null);
    fetchRiskRules(secType, code)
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
  }, [secType, code, refreshKey, runKey]);

  const riskTypes = useMemo(() => {
    const seen: string[] = [];
    for (const r of rules) {
      if (!seen.includes(r.risk_type)) seen.push(r.risk_type);
    }
    return seen;
  }, [rules]);

  const typesWithCurve = useMemo(
    () =>
      riskTypes.filter((t) =>
        rules.some((r) => r.risk_type === t && r.curve_last_date != null)
      ),
    [riskTypes, rules],
  );

  const secKey = `${secType}|${code}`;
  const riskType = useMemo(() => {
    if (riskTypes.length === 0) return null;
    const landing = typesWithCurve[0] ?? riskTypes[0];
    if (pick == null) return landing;
    const known = riskTypes.includes(pick.type);
    if (pick.at === secKey) return known ? pick.type : landing;
    return known && typesWithCurve.includes(pick.type) ? pick.type : landing;
  }, [riskTypes, typesWithCurve, pick, secKey]);

  useEffect(() => {
    setExpandedRule(null);
  }, [riskType]);

  const ruleRows = useMemo(
    () => rules.filter((r) => r.risk_type === riskType),
    [rules, riskType],
  );

  const curves = useChartData(
    () =>
      riskType != null
        ? fetchRiskCurves(secType, code, riskType)
        : Promise.resolve(null),
    [secType, code, riskType, refreshKey, runKey],
  );

  const resp = useMemo(
    () =>
      curves.data &&
      curves.data.sec_type === secType &&
      curves.data.code === code &&
      curves.data.risk_type === riskType
        ? curves.data
        : null,
    [curves.data, secType, code, riskType],
  );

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
      ? "loading the risk curves…"
      : ""
    : empty
      ? (noSource
          ? "no source data on record — nothing to compute"
          : `no risk rows yet · source through ${resp.source_last_date}`)
      : `last row ${resp.last_date ?? "—"} · source ${resp.source_last_date ?? "—"}`
        + (stale ? " · behind source" : " · up to date");

  const handleRunCompleted = useCallback(() => {
    invalidateCacheForPrefix(RISKS_API_PREFIX);
    setRunKey((k) => k + 1);
  }, []);

  const zones = useMemo<RiskSideZones | null>(() => {
    const doc = ruleRows.find((r) => r.document != null)?.document ?? null;
    if (!doc) return null;
    const zoneFrac = doc.evaluation.zone_frac;
    // the sides are the generic positional pair high / low — the zone
    // edges sit at the rank's own ends, no anchor needed
    return { zoneFrac: Number.isFinite(zoneFrac) ? zoneFrac : null };
  }, [ruleRows]);

  const aiAsk = useMemo<AiAskSpec | null>(() => {
    if (riskType == null || !hasRows || resp == null) return null;
    const typeLabel = riskTypeLabel(riskType);
    const ruleBySub = new Map(
      ruleRows.map((r) => [r.risk_sub_type, r] as const),
    );
    const describe = (cv: RiskCurve): string => {
      const document = ruleBySub.get(cv.risk_sub_type)?.document;
      const ends = `the HIGH end reads ${riskSideWord("high", document?.reading)}, the LOW end ${riskSideWord("low", document?.reading)}`;
      return `${cv.label} (rule ${typeLabel} · ${cv.risk_sub_type}, in ${cv.unit}, ${cv.axis} axis): ${document?.meaning ?? ""} Read against its own history — ${ends}; risk is a reading, not a buy/sell trigger.`;
    };
    return {
      intro:
        `${name} (${code}) — ${typeLabel} risk curves (the Risks signals page): `
        + "one curve per risk rule (risk type · sub type). Risk is a long-horizon "
        + "reading of where a leverage/risk gauge sits against its own history — "
        + "its sides are high / low (the outer zones of the own-history rank), "
        + "never a buy/sell trigger. "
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
        ...resp.curves.map((cv) => cv.label),
      ],
    };
  }, [riskType, hasRows, resp, ruleRows, name, code, secType]);

  const curveError = curves.error
    ? `Failed to load the risk curves: ${curves.error}`
    : null;

  return (
    <Stack spacing={2}>
      {riskTypes.length > 0 && (
        <SignalPopulationToggles
          count={ruleRows.length}
          countNoun="rule"
          signalType={riskType}
          signalTypeOptions={riskTypes}
          signalTypeLabels={RISK_TYPE_LABELS}
          onSignalTypeChange={(t) => setPick({ type: t, at: secKey })}
        />
      )}
      {rulesError ? (
        <Alert severity="warning">
          Failed to load {code} risk rules: {rulesError}
        </Alert>
      ) : rulesLoading ? (
        <Box sx={{ display: "flex", justifyContent: "center", py: 2 }}>
          <CircularProgress size={24} />
        </Box>
      ) : (
        <RisksRulesPanel
          rules={ruleRows}
          expandedKey={expandedRule}
          onExpandedKeyChange={setExpandedRule}
        />
      )}
      <RisksCurvesChart
        name={name}
        riskType={riskType ?? ""}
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
            module="analysis_signals.risks"
            secType={secType}
            code={code}
            hasData={!empty}
            stale={stale}
            onCompleted={handleRunCompleted}
          />
        )}
      </RisksCurvesChart>
      {riskType != null && (
        <RisksPerformancePanel
          secType={secType}
          code={code}
          riskType={riskType}
          refreshKey={refreshKey + runKey}
        />
      )}
    </Stack>
  );
}
