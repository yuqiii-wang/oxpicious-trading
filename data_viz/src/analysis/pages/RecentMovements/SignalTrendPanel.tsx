/**
 * SignalTrendPanel — the Recent Movements content section for one picked
 * security, top to bottom: the shared population controls strip (the
 * SIGNAL pick + the OHLCV variant), the RULES panel (the
 * code's signal_rules cells — the self-adaptive prepared bars + measured
 * evidence per (sub · trend · regime · action); replaced the retired
 * depth-response CURVE overlay 2026-10-15), the shared
 * SignalCodeTrendChart (daily trend + the FULL signal history as
 * buy/sell markers, PE overlay suppressed), then the HISTORY panel (the
 * events replayed from those rules).
 *
 * TWO panel-level picks drive the WHOLE panel: the SIGNAL pick (the
 * indicator family — mov_rsi / bollinger / ma_cross) and the population
 * pick (the OHLCV variant). Both select the history
 * events (markers + table) AND the rules rows above — one pick each for
 * the whole panel. The Signal options come from the rules response
 * unioned with the history's families, so a picker option exists
 * wherever either surface has the family; mov_rsi leads (the flagship
 * family), the rest alphabetical.
 *
 * The history response feeds BOTH halves: the trend chart's markers and
 * the table's per-date groups — through the same signal + population
 * filter, so the picks move markers and table together. Clicking a
 * buy/sell marker (or any point of a signal date) on the trend chart
 * expands that date's signals in the table — the chart's onDateClick
 * resolves any in-grid click to its date, and the handler keeps only
 * dates that actually carry signal records.
 *
 * THE MONEY-FLOW FAMILIES (vwap / mfi / cmf / ad, 2026-12-07) import
 * their data from the ma-spread pipeline's table
 * (analysis.mov_ave_money_flow — the "money_flow" extras group, fetched
 * here ONCE per security): the same response drives the four pick
 * buttons' disabled state and their trigger-source chart
 * (SignalMoneyFlowChart). The four are ALWAYS listed on this panel and
 * a family the picked security's OHLCV inputs cannot compute (no
 * turnover, no published high/low) renders DISABLED with its reason as
 * the tooltip — the pick never lands on one. A security OUTSIDE the
 * nightly signals scope (all indices + the important stocks) has no
 * rules in any family: the four are then its only options — the pick
 * lands on VWAP and a caption says the charts carry indicators alone.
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
import {
  SignalCodeTrendChart,
  SignalCrowdednessChart,
  SignalHistoryPanel,
  SignalMoneyFlowChart,
  SignalPopulationToggles,
  SignalRulesAskButton,
  SignalRulesPanel,
  SignalVolatilityChart,
  MONEY_FLOW_CHECKING_WORD,
  MONEY_FLOW_NEEDS,
  MONEY_FLOW_SIGNAL_TYPES,
  SIGNAL_TYPE_LABELS,
  firstEnabledSignalType,
  isMoneyFlowFamily,
  moneyFlowUnavailableWord,
  onlyMoneyFlowSignalTypes,
} from "@/shared/components/signal-code-trend";
import type { MovAveSpreadMoneyFlowGroup } from "@shared/types";
import type { CodeTrendChartOptions, CodeTrendSecType } from "@/ui/OhlcChart";
import { stripCodeSuffix } from "@/ui/OhlcChart/codeTrendSources";
import {
  fetchMovAveSpreadMoneyFlow,
  fetchSignalRules,
  fetchTradingSignalHistory,
  type SignalRule,
  type TradingSignalHistoryResponse,
} from "@/lib/api-client";

export interface SignalTrendPanelProps {
  secType: CodeTrendSecType;
  code: string;
  /** Display name (e.g. from the nav tree); falls back to the API's. */
  name?: string;
}

/** mov_rsi leads the Signal picker (the flagship family), the rest
 *  alphabetical — the picker's stable option order. */
const signalTypeOrder = (types: string[]): string[] =>
  [...types].sort((a, b) =>
    (a === "mov_rsi" ? 0 : 1) - (b === "mov_rsi" ? 0 : 1) ||
    a.localeCompare(b),
  );

/** The ma_cross EMA sub types (ma{W}_es{S} / ma{W}_eretest / ma{W}_ed{Q}pct)
 *  are hidden from this page: threshold/history-only twins of the SMA
 *  kinds sharing (window, side) pairs (no curve tier), removed from the
 *  Recent Movements surfaces 2026-10-11 — the SMA kinds keep them. */
const isHiddenEmaSubType = (subType: string): boolean =>
  /^ma\d+_e/.test(subType);

export default function SignalTrendPanel({
  secType,
  code,
  name,
}: SignalTrendPanelProps) {
  const [history, setHistory] = useState<TradingSignalHistoryResponse | null>(
    null,
  );
  const [error, setError] = useState<string | null>(null);
  // The expanded signal date in the history table (chart marker clicks
  // drive it) + the expanded rule cell in the rules panel.
  const [expandedDate, setExpandedDate] = useState<string | null>(null);
  const [expandedRule, setExpandedRule] = useState<string | null>(null);

  // The SIGNAL pick (the indicator family) — the panel's other pick:
  // it drives the rules rows AND the history events below. Null =
  // nothing chosen yet.
  const [signalType, setSignalType] = useState<string | null>(null);

  // The code's RULE CELLS (signal_rules — the self-adaptive prepared
  // params per (sub · trend · regime · action); fetched HERE, the
  // rules panel draws them and the Signal picker's options union with
  // them). A failed fetch degrades to the history-only surfaces.
  const [rules, setRules] = useState<SignalRule[]>([]);
  const [rulesError, setRulesError] = useState<string | null>(null);
  // false until the code's rules fetch settles (either way) — the pick's
  // landing waits for it (see the pick effect below)
  const [rulesSettled, setRulesSettled] = useState(false);
  const bare = stripCodeSuffix(code);
  useEffect(() => {
    let cancelled = false;
    setRules([]);
    setRulesError(null);
    setRulesSettled(false);
    setExpandedRule(null);
    const settle = (): void => {
      if (!cancelled) setRulesSettled(true);
    };
    fetchSignalRules(secType, bare)
      .then((resp) => {
        if (!cancelled) setRules(resp.rules);
      })
      .catch((e: unknown) => {
        if (!cancelled) setRulesError(String(e));
      })
      .finally(settle);
    return () => {
      cancelled = true;
    };
  }, [secType, bare]);

  // The code's FULL signal history (all dates). Kept here — not inside
  // the chart — so the same response feeds the table; fetchJson's cache
  // keeps chart-side and table-side on one request.
  useEffect(() => {
    let cancelled = false;
    setHistory(null);
    setError(null);
    setExpandedDate(null);
    fetchTradingSignalHistory(secType, code, null, null, null)
      .then((resp) => {
        if (!cancelled) setHistory(resp);
      })
      .catch((e: unknown) => {
        if (!cancelled) setError(String(e));
      });
    return () => {
      cancelled = true;
    };
  }, [secType, code]);

  // The security's MONEY-FLOW group (analysis.mov_ave_money_flow via
  // the ma-spread extras endpoint) — the four money-flow picks'
  // availability verdict + their chart's series; undefined = loading.
  const [moneyFlow, setMoneyFlow] = useState<MovAveSpreadMoneyFlowGroup | undefined>(
    undefined,
  );
  const [moneyFlowError, setMoneyFlowError] = useState<string | null>(null);
  useEffect(() => {
    let cancelled = false;
    setMoneyFlow(undefined);
    setMoneyFlowError(null);
    fetchMovAveSpreadMoneyFlow(code, secType)
      .then((group) => {
        if (!cancelled) setMoneyFlow(group);
      })
      .catch((e: unknown) => {
        if (!cancelled) setMoneyFlowError(String(e));
      });
    return () => {
      cancelled = true;
    };
  }, [secType, code]);

  // The Signal picker's options: the rules' families unioned with the
  // history's (a family is pickable wherever either surface has it) —
  // plus the four money-flow families, ALWAYS listed on this panel
  // (disabled below where the security's inputs cannot compute them).
  const signalTypes = useMemo(() => {
    const set = new Set(rules.map((r) => r.signal_type));
    for (const s of history?.signals ?? []) set.add(s.signal_type);
    for (const f of MONEY_FLOW_SIGNAL_TYPES) set.add(f);
    return signalTypeOrder([...set]);
  }, [rules, history]);

  // The money-flow picks the security CANNOT compute — the API's
  // availability verdict worded (the strip's disabled tooltips). While
  // the verdict loads (or after a failed fetch) no family is held off:
  // a carried pick keeps through the check and moves only once a real
  // reason is known.
  const unavailableReasons = useMemo<Record<string, string>>(() => {
    const out: Record<string, string> = {};
    for (const f of MONEY_FLOW_SIGNAL_TYPES) {
      const fam = moneyFlow?.availability.families[f];
      if (fam != null && !fam.ready) {
        out[f] = moneyFlowUnavailableWord(fam, moneyFlow?.availability.modes);
      }
    }
    return out;
  }, [moneyFlow]);
  const moneyFlowChecking = moneyFlow === undefined && moneyFlowError == null;
  // what the strip renders: the real reasons, plus "checking" on the
  // four while the verdict is in flight (a pick never lands on a family
  // that is about to turn off)
  const stripDisabled = useMemo<Record<string, string>>(() => {
    const out = { ...unavailableReasons };
    if (moneyFlowChecking) {
      for (const f of MONEY_FLOW_SIGNAL_TYPES) out[f] = MONEY_FLOW_CHECKING_WORD;
    }
    return out;
  }, [unavailableReasons, moneyFlowChecking]);
  // the caption under the strip: the unavailable families grouped by
  // the inputs they need
  const unavailableCaption = useMemo(() => {
    const groups = new Map<string, string[]>();
    for (const f of MONEY_FLOW_SIGNAL_TYPES) {
      if (unavailableReasons[f] == null) continue;
      const needs = MONEY_FLOW_NEEDS[f];
      groups.set(needs, [...(groups.get(needs) ?? []), f]);
    }
    return [...groups.entries()]
      .map(([needs, fs]) => `${fs.map((f) => (SIGNAL_TYPE_LABELS[f] ?? f)).join(", ")} (${needs})`)
      .join(" · ");
  }, [unavailableReasons]);
  // Keep the pick valid: default to the first option (mov_rsi when
  // present) on first load, a code switch, or a pick the new code
  // lacks OR CANNOT COMPUTE; null only while no family is pickable.
  // The landing WAITS for every option source to settle: the four
  // money-flow families are listed at once, so landing on the transient
  // list would open the panel on "A/D" (alphabetically first) instead of
  // the flagship family.
  useEffect(() => {
    if (!rulesSettled || (history === null && error == null)
        || moneyFlowChecking) {
      return;
    }
    if (signalTypes.length === 0) {
      setSignalType(null);
      return;
    }
    if (
      signalType == null
      || !signalTypes.includes(signalType)
      || unavailableReasons[signalType] != null
    ) {
      setSignalType(firstEnabledSignalType(signalTypes, unavailableReasons));
    }
  }, [rulesSettled, history, error, moneyFlowChecking, signalTypes,
      signalType, unavailableReasons]);

  // A SIGNAL pick switch re-scopes the rule rows — the expanded cell of
  // the old family is stale (the Options page resets the expansion with
  // its family pick the same way). The history date orphans clear with
  // the signals effect below.
  useEffect(() => {
    setExpandedRule(null);
  }, [signalType]);

  // The signal-filtered RULE CELLS (the panel's family pick) with the
  // hidden EMA sub types dropped, and the signal-filtered events (chart
  // markers + table rows together; one population since the boost
  // twins' retirement).
  const ruleRows = useMemo(
    () =>
      rules
        .filter((r) => signalType == null || r.signal_type === signalType)
        .filter((r) => !isHiddenEmaSubType(r.signal_sub_type)),
    [rules, signalType],
  );
  const signals = useMemo(
    () =>
      (history?.signals ?? [])
        .filter((s) => signalType == null || s.signal_type === signalType)
        .filter((s) => !isHiddenEmaSubType(s.signal_sub_type)),
    [history, signalType],
  );

  // Chart marker/date click → expand that date's signals. Dates without
  // records (plain chart clicks) are ignored.
  const signalDates = useMemo(
    () => new Set(signals.map((h) => h.date)),
    [signals],
  );
  const handleDateClick = useCallback(
    (date: string) => {
      if (!signalDates.has(date)) return;
      setExpandedDate((cur) => (cur === date ? null : date));
    },
    [signalDates],
  );
  // Identity-stable chart options (the skill's memo rule) — showPe
  // false: the rules/history panels above replace the PE overlay.
  const chartOptions = useMemo<CodeTrendChartOptions>(
    () => ({ onDateClick: handleDateClick, showPe: false }),
    [handleDateClick],
  );
  // A population/date change can orphan the expanded date — clear it.
  useEffect(() => {
    setExpandedDate(null);
  }, [signals]);

  return (
    <Stack spacing={2}>
      {/* the panel's pick — the SIGNAL pick drives the rules panel, the
          trend chart's markers and the history table below */}
      {history !== null && (
        <>
          <SignalPopulationToggles
            count={signals.length}
            signalType={signalType}
            signalTypeOptions={signalTypes}
            onSignalTypeChange={setSignalType}
            signalTypeDisabled={stripDisabled}
          />
          {/* the money-flow picks the security cannot compute — the
              disabled buttons' reasons in words (hover a button for its
              own) */}
          {moneyFlowError ? (
            <Typography variant="caption" color="text.secondary">
              Money-flow availability unavailable: {moneyFlowError}
            </Typography>
          ) : unavailableCaption ? (
            <Typography variant="caption" color="text.secondary">
              Not computable for {code} — {unavailableCaption}
            </Typography>
          ) : null}
          {/* a security with NO family measured (outside the nightly
              signals scope — all indices + the important stocks): the
              four money-flow picks are its only options and carry the
              indicator charts alone — say why the rules below are empty */}
          {rulesSettled && onlyMoneyFlowSignalTypes(signalTypes) ? (
            <Typography variant="caption" color="text.secondary">
              No signal rules measured for {code} in any family — the
              nightly signals run covers all indices and the important
              stocks; the money-flow picks show the indicator charts only.
            </Typography>
          ) : null}
        </>
      )}
      <Paper variant="outlined" sx={{ px: 1.5, py: 1 }}>
        <Box
          sx={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 1,
            mb: 0.5,
          }}
        >
          <Typography variant="subtitle2">Signal rules — self-adaptive cells</Typography>
          {/* Ask AI on the rules surface: the metrics table carries the
              cells' input values for the picked security */}
          <SignalRulesAskButton
            secType={secType}
            code={code}
            name={name}
            signalType={signalType}
          />
        </Box>
        {rulesError ? (
          <Alert severity="warning" sx={{ mb: 1 }}>
            Failed to load {code} signal rules: {rulesError}
          </Alert>
        ) : !rulesSettled ? (
          <Box sx={{ display: "flex", justifyContent: "center", py: 2 }}>
            <CircularProgress size={20} />
          </Box>
        ) : (
          <SignalRulesPanel
            rules={ruleRows}
            expandedKey={expandedRule}
            onExpandedKeyChange={setExpandedRule}
          />
        )}
      </Paper>
      {/* The crowdedness family plots its crowdedness TRIGGER SOURCE
          (the score + ma5 curves from analysis.market_crowdedness), not
          the plain OHLC code trend — the family's pick swaps the chart;
          the markers ride the crowdedness curves at the event dates.
          The volatility family swaps the same way: the Commons
          Volatility page's top chart (close + HV 20d + EWMA — the
          family's trigger axes) with the markers on the close curve.
          The money-flow families swap to THEIR trigger axes (close + the
          family's indicator curves over analysis.mov_ave_money_flow —
          the parent's money-flow group feeds the chart). */}
      {signalType === "crowdedness" && secType === "index" ? (
        <SignalCrowdednessChart
          code={code}
          name={name}
          population={signals}
          selectedSignalDate={expandedDate}
          onDateClick={handleDateClick}
        />
      ) : signalType === "volatility" && secType === "index" ? (
        <SignalVolatilityChart
          code={code}
          name={name}
          secType="index"
          population={signals}
          selectedSignalDate={expandedDate}
          onDateClick={handleDateClick}
        />
      ) : isMoneyFlowFamily(signalType) ? (
        <SignalMoneyFlowChart
          code={code}
          name={name}
          family={signalType}
          moneyFlow={moneyFlow}
          error={moneyFlowError
            ? `Failed to load the money-flow series: ${moneyFlowError}`
            : null}
          population={signals}
          selectedSignalDate={expandedDate}
          onDateClick={handleDateClick}
        />
      ) : (
        <SignalCodeTrendChart
          secType={secType}
          code={code}
          name={name}
          // undefined→internal fetch would duplicate this panel's request;
          // null = parent-owned, still loading (markers arrive with it).
          history={history}
          population={signals}
          selectedSignalDate={expandedDate}
          chartOptions={chartOptions}
        />
      )}
      {error ? (
        <Alert severity="error">Failed to load {code} signal history: {error}</Alert>
      ) : history === null ? (
        <Box sx={{ display: "flex", justifyContent: "center", py: 2 }}>
          <CircularProgress size={24} />
        </Box>
      ) : (
        <SignalHistoryPanel
          signals={signals}
          expandedDate={expandedDate}
          onExpandedDateChange={setExpandedDate}
        />
      )}
    </Stack>
  );
}
