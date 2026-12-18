/**
 * TrendRegimesPanel — the Trends & Regimes page's PER-SECURITY content, the structural
 * twin of Signals/Risks/RisksPanel.tsx (modelled on Short-Term Movs):
 *
 *   1. SignalPopulationToggles — the TREND-REGIME TYPE pick + the rule count;
 *   2. TrendRegimesRulesPanel (ABOVE the chart) — one row per rule;
 *   3. TrendRegimesChart — one day-state lane per rule of the picked type
 *      (the rules' UNDERLYING rows, imported never recomputed);
 *   4. TrendRegimesHistoryPanel (BELOW the chart) — the rules' same-state runs.
 *
 * ONE panel-level pick drives every surface. Its DERIVED default lands on
 * the first type whose underlying this security carries rows for (a stock
 * outside the signals tier's important scope has no trend / regime rows —
 * it lands on the MA-chain alignment); the user's own pick holds while
 * the type stays carried (it follows the user across codes — the PAGE
 * owns the pick, since the panel is keyed by the code and remounts on
 * every pick), otherwise the landing type. The chart + the history read
 * the PARENT's series response — never a chart-side fetch of their own.
 * No ad-hoc run button: a security with no underlying rows is outside the
 * OWNING pipeline's scope, which this tier's run cannot change (it writes
 * rule documents only — the trend-regimes tier computes nothing).
 */
import { useEffect, useMemo, useState } from "react";
import { Alert, Box, CircularProgress, Stack } from "@mui/material";
import { SignalPopulationToggles } from "@/shared/components/signal-code-trend";
import { useChartData } from "@/shared/charts/base-chart";
import {
  fetchTrendRegimesRules,
  fetchTrendRegimesSeries,
} from "@/lib/api-client";
import type {
  TrendRegimesRule,
  TrendRegimesSecType,
} from "@shared/types";
import TrendRegimesChart from "./TrendRegimesChart";
import TrendRegimesHistoryPanel from "./TrendRegimesHistoryPanel";
import TrendRegimesRulesPanel from "./TrendRegimesRulesPanel";
import { TREND_REGIME_TYPE_LABELS } from "./trendRegimesMeta";

/** The user's trend-regime type pick: the type and the security it was made
 *  on (`${secType}|${code}`). */
export interface TrendRegimeTypePick {
  type: string;
  at: string;
}

interface Props {
  secType: TrendRegimesSecType;
  code: string;
  name: string;
  refreshKey: number;
  /** The PAGE-owned type pick (null = none made yet). */
  pick: TrendRegimeTypePick | null;
  onPick: (pick: TrendRegimeTypePick) => void;
}

export default function TrendRegimesPanel({
  secType,
  code,
  name,
  refreshKey,
  pick,
  onPick,
}: Props) {
  const [rules, setRules] = useState<TrendRegimesRule[]>([]);
  const [rulesError, setRulesError] = useState<string | null>(null);
  const [rulesLoading, setRulesLoading] = useState(true);
  const [expandedRule, setExpandedRule] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setRules([]);
    setRulesError(null);
    setRulesLoading(true);
    setExpandedRule(null);
    fetchTrendRegimesRules(secType, code)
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
  }, [secType, code, refreshKey]);

  const trendRegimeTypes = useMemo(() => {
    const seen: string[] = [];
    for (const r of rules) {
      if (!seen.includes(r.trend_regime_type)) seen.push(r.trend_regime_type);
    }
    return seen;
  }, [rules]);

  // the types whose underlying this security carries rows for
  const typesWithSeries = useMemo(
    () =>
      trendRegimeTypes.filter((t) =>
        rules.some((r) => r.trend_regime_type === t && r.series_last_date != null)
      ),
    [trendRegimeTypes, rules],
  );

  const secKey = `${secType}|${code}`;
  const trendRegimeType = useMemo(() => {
    if (trendRegimeTypes.length === 0) return null;
    const landing = typesWithSeries[0] ?? trendRegimeTypes[0];
    if (pick == null) return landing;
    const known = trendRegimeTypes.includes(pick.type);
    if (pick.at === secKey) return known ? pick.type : landing;
    return known && typesWithSeries.includes(pick.type) ? pick.type : landing;
  }, [trendRegimeTypes, typesWithSeries, pick, secKey]);

  useEffect(() => {
    setExpandedRule(null);
  }, [trendRegimeType]);

  const ruleRows = useMemo(
    () => rules.filter((r) => r.trend_regime_type === trendRegimeType),
    [rules, trendRegimeType],
  );

  const seriesQ = useChartData(
    () =>
      trendRegimeType != null
        ? fetchTrendRegimesSeries(secType, code, trendRegimeType)
        : Promise.resolve(null),
    [secType, code, trendRegimeType, refreshKey],
  );

  const resp = useMemo(
    () =>
      seriesQ.data &&
      seriesQ.data.sec_type === secType &&
      seriesQ.data.code === code &&
      seriesQ.data.trend_regime_type === trendRegimeType
        ? seriesQ.data
        : null,
    [seriesQ.data, secType, code, trendRegimeType],
  );

  const seriesError = seriesQ.error
    ? `Failed to load the day states: ${seriesQ.error}`
    : null;

  return (
    <Stack spacing={2}>
      {trendRegimeTypes.length > 0 && (
        <SignalPopulationToggles
          count={ruleRows.length}
          countNoun="rule"
          signalType={trendRegimeType}
          signalTypeOptions={trendRegimeTypes}
          signalTypeLabels={TREND_REGIME_TYPE_LABELS}
          onSignalTypeChange={(t) => onPick({ type: t, at: secKey })}
        />
      )}
      {rulesError ? (
        <Alert severity="warning">
          Failed to load {code} trend-regime rules: {rulesError}
        </Alert>
      ) : rulesLoading ? (
        <Box sx={{ display: "flex", justifyContent: "center", py: 2 }}>
          <CircularProgress size={24} />
        </Box>
      ) : rules.length === 0 ? (
        <Alert severity="info">
          No trend-regime rules are built for this scope yet — the
          analysis.analysis_signals.trend_regimes pipeline writes the rule rows
          on its next run.
        </Alert>
      ) : (
        <TrendRegimesRulesPanel
          rules={ruleRows}
          expandedKey={expandedRule}
          onExpandedKeyChange={setExpandedRule}
        />
      )}
      <TrendRegimesChart
        // keyed by the type: another pick is a fresh card (its zoom
        // registry sizes to the type's lanes)
        key={trendRegimeType ?? "none"}
        name={name}
        trendRegimeType={trendRegimeType ?? ""}
        series={resp?.series}
        rules={ruleRows}
        closes={resp?.closes}
        loading={seriesQ.loading}
        error={seriesError}
      />
      <TrendRegimesHistoryPanel
        series={resp?.series}
        loading={seriesQ.loading}
        error={seriesError}
      />
    </Stack>
  );
}
