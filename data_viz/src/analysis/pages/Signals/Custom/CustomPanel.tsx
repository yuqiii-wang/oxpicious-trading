/**
 * CustomPanel — the Analysis Signals "Custom" page's content panel,
 * the § 0 template stack (models Short-Term Movs): the pick strip
 * (the RULE pick — the custom rule FAMILIES the security carries; the
 * three EMA6-slope sub types collapse under the one EMA6 Slope pick,
 * 2026-12-12 user-directed — the family groups client-side, the rows
 * keep their own sub types), the RULES above the chart
 * (CustomRulesPanel), the shared OHLC code-trend chart with the fired
 * events as buy/sell markers (fed by the PARENT's history response —
 * never its own fetch), and the HISTORY below (CustomHistoryPanel,
 * the cutoff-date rows). The rules panel carries the freshness line +
 * the ad-hoc run button (a code outside the nightly scope — index /
 * etf full + stock important — builds on demand).
 *
 * THE NO ACTION FAMILY (2026-12-13 — No Jump 6604 + the five one-sided
 * rules 6605..6609): ONE pick (the `no_` prefix keys the family in
 * customMeta, like the EMA6 Slope collapse) — the history panel takes
 * `noAction` (the stretch columns read the previous extreme / the rows
 * since it / the density; the Action column reads NO BUY / NO SELL);
 * the rules panel branches on the row's own params.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Box,
  CircularProgress,
  Paper,
  Stack,
  Typography,
} from "@mui/material";
import { SignalPopulationToggles } from "@/shared/components/signal-code-trend";
import SignalCodeTrendChart from "@/shared/components/signal-code-trend/SignalCodeTrendChart";
import type { CodeTrendChartOptions, CodeTrendSecType } from "@/ui/OhlcChart";
import type {
  CustomHistoryResponse,
  CustomRulesResponse,
  CustomSignal,
} from "@shared/types";
import AnalysisRunButton from "@/components/AnalysisRunButton";
import {
  fetchCustomHistory,
  fetchCustomRules,
} from "@/lib/api-client";
import type { TradingSignal } from "@/lib/api-client";
import CustomRulesPanel from "./CustomRulesPanel";
import CustomHistoryPanel from "./CustomHistoryPanel";
import {
  NO_ACTION_FAMILY,
  asTradeSignals,
  customFamilyLabel,
  customFamilyOf,
  customFamilyOptions,
} from "./customMeta";

export interface CustomPanelProps {
  secType: CodeTrendSecType;
  code: string;
  /** Display name (e.g. from the nav tree); falls back to the API's. */
  name?: string;
}

const NO_SIGNALS: CustomSignal[] = [];

export default function CustomPanel({ secType, code, name }: CustomPanelProps) {
  const [rulesResp, setRulesResp] = useState<CustomRulesResponse | null>(null);
  const [rulesError, setRulesError] = useState<string | null>(null);
  const [rulesSettled, setRulesSettled] = useState(false);
  const [history, setHistory] = useState<CustomHistoryResponse | null>(null);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [expandedRule, setExpandedRule] = useState<string | null>(null);
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  // The RULE pick (the custom rule FAMILY — open_close_gap /
  // ema6_slope / no_action) — drives the rules rows, the chart markers
  // and the history rows. Null = nothing chosen yet.
  const [pick, setPick] = useState<string | null>(null);

  // The rules fetch — the freshness pair rides the same response.
  useEffect(() => {
    let cancelled = false;
    setRulesResp(null);
    setRulesError(null);
    setRulesSettled(false);
    setExpandedRule(null);
    fetchCustomRules(secType, code)
      .then((resp) => {
        if (!cancelled) setRulesResp(resp);
      })
      .catch((e: unknown) => {
        if (!cancelled) setRulesError(String(e));
      })
      .finally(() => {
        if (!cancelled) setRulesSettled(true);
      });
    return () => {
      cancelled = true;
    };
  }, [secType, code]);

  // The events fetch — one response feeds the chart markers and the
  // history panel (the parent-owned-history rule).
  useEffect(() => {
    let cancelled = false;
    setHistory(null);
    setHistoryError(null);
    setSelectedDate(null);
    fetchCustomHistory(secType, code)
      .then((resp) => {
        if (!cancelled) setHistory(resp);
      })
      .catch((e: unknown) => {
        if (!cancelled) setHistoryError(String(e));
      });
    return () => {
      cancelled = true;
    };
  }, [secType, code]);

  // The pick options: the rule FAMILIES of the sub types the rules
  // carry unioned with the history's (a family is pickable wherever
  // either surface has it) — the three EMA6-slope sub types collapse
  // under the one EMA6 Slope pick (2026-12-12, user-directed).
  const options = useMemo(
    () =>
      customFamilyOptions([
        ...(rulesResp?.rules ?? []).map((r) => r.signal_sub_type),
        ...(history?.signals ?? NO_SIGNALS).map((s) => s.signal_sub_type),
      ]),
    [rulesResp, history],
  );

  // Keep the pick valid: default to the first option once BOTH option
  // sources settle (a null history is an in-flight fetch, not an empty
  // one); a carried pick holds while the new security still has it.
  useEffect(() => {
    if (!rulesSettled || history === null) return;
    if (options.length === 0) {
      setPick(null);
      return;
    }
    if (pick == null || !options.includes(pick)) setPick(options[0]!);
  }, [rulesSettled, history, options, pick]);

  // A pick switch re-scopes the rows — the expansion of the old pick is
  // stale.
  useEffect(() => {
    setExpandedRule(null);
  }, [pick]);

  const ruleRows = useMemo(
    () =>
      (rulesResp?.rules ?? []).filter(
        (r) => pick == null || customFamilyOf(r.signal_sub_type) === pick,
      ),
    [rulesResp, pick],
  );
  const signals = useMemo(
    () =>
      (history?.signals ?? NO_SIGNALS).filter(
        (s) => pick == null || customFamilyOf(s.signal_sub_type) === pick,
      ),
    [history, pick],
  );

  // Chart marker/date click → select that date (grow the marker; the
  // history row highlights — every event date has a record).
  const handleDateClick = useCallback((date: string) => {
    setSelectedDate((cur) => (cur === date ? null : date));
  }, []);
  // Identity-stable chart options (the memo rule).
  const chartOptions = useMemo<CodeTrendChartOptions>(
    () => ({ onDateClick: handleDateClick, showPe: false }),
    [handleDateClick],
  );

  // The freshness pair + the ad-hoc run button's state (a code outside
  // the nightly scope — index / etf full + stock important — builds on
  // demand; the rules rows are the data's currency, the events are
  // sparse and never a freshness signal).
  const hasData = (rulesResp?.rules.length ?? 0) > 0;
  const stale = hasData
    && rulesResp?.last_date != null
    && rulesResp?.source_last_date != null
    && rulesResp.last_date < rulesResp.source_last_date;

  const refetch = useCallback(() => {
    setRulesResp(null);
    setRulesSettled(false);
    setHistory(null);
    fetchCustomRules(secType, code)
      .then((resp) => setRulesResp(resp))
      .catch((e: unknown) => setRulesError(String(e)))
      .finally(() => setRulesSettled(true));
    fetchCustomHistory(secType, code)
      .then((resp) => setHistory(resp))
      .catch((e: unknown) => setHistoryError(String(e)));
  }, [secType, code]);

  // The marker population in the shared chart's TradingSignal shape —
  // the memo keeps the identity stable while the pick/history are
  // unchanged (the chart's notMerge rebuild tax).
  const markers = useMemo<TradingSignal[]>(() => asTradeSignals(signals),
    [signals]);

  const freshness =
    rulesResp?.last_date != null || rulesResp?.source_last_date != null
      ? `last rules rewrite ${rulesResp?.last_date ?? "—"} · source `
        + `${rulesResp?.source_last_date ?? "—"}`
        + (stale ? " · behind source" : hasData ? " · up to date" : "")
      : null;

  return (
    <Stack spacing={2}>
      {/* the panel's pick — the FAMILY pick drives the rules panel, the
          chart's markers and the history table below (the EMA6 Slope
          pick carries all three ema6-slope sub types) */}
      {(history !== null || rulesResp !== null) && options.length > 0 && (
        <SignalPopulationToggles
          count={signals.length}
          signalType={pick}
          signalTypeOptions={options}
          onSignalTypeChange={setPick}
          signalTypeLabels={Object.fromEntries(
            options.map((o) => [o, customFamilyLabel(o)]),
          )}
        />
      )}
      <Paper variant="outlined" sx={{ px: 1.5, py: 1 }}>
        <Box
          sx={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 1,
            mb: 0.5,
            flexWrap: "wrap",
          }}
        >
          <Typography variant="subtitle2">
            Custom rules{pick != null ? ` · ${customFamilyLabel(pick)}` : ""}
            {" "}— fired as defined
          </Typography>
          {freshness != null && (
            <Typography variant="caption" color="text.secondary">
              {freshness}
            </Typography>
          )}
          <AnalysisRunButton
            module="analysis_signals.custom"
            secType={secType}
            code={code}
            hasData={hasData}
            stale={stale}
            onCompleted={refetch}
          />
        </Box>
        {rulesError ? (
          <Alert severity="warning" sx={{ mb: 1 }}>
            Failed to load {code} custom rules: {rulesError}
          </Alert>
        ) : !rulesSettled ? (
          <Box sx={{ display: "flex", justifyContent: "center", py: 2 }}>
            <CircularProgress size={20} />
          </Box>
        ) : (
          <CustomRulesPanel
            rules={ruleRows}
            expandedKey={expandedRule}
            onExpandedKeyChange={setExpandedRule}
          />
        )}
      </Paper>
      <SignalCodeTrendChart
        secType={secType}
        code={code}
        name={name}
        // The PARENT owns the events (one response feeds the chart and
        // the history panel below); null = still loading — the plain
        // trend renders while the markers arrive.
        history={null}
        population={markers}
        selectedSignalDate={selectedDate}
        chartOptions={chartOptions}
      />
      {historyError ? (
        <Alert severity="error">
          Failed to load {code} custom signals: {historyError}
        </Alert>
      ) : history === null ? (
        <Box sx={{ display: "flex", justifyContent: "center", py: 2 }}>
          <CircularProgress size={24} />
        </Box>
      ) : (
        <CustomHistoryPanel
          signals={signals}
          selectedDate={selectedDate}
          onSelectedDateChange={setSelectedDate}
          noAction={pick === NO_ACTION_FAMILY}
        />
      )}
    </Stack>
  );
}
