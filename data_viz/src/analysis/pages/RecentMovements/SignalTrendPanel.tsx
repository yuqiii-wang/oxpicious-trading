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
 *
 * THE COMPOUNDING FILTER (2026-12-15, user-directed "add a filter in
 * short term move is compounding, then show the rule name as <signal-1>
 * + <signal-2>, e.g., RSI + MA Cross"): the strip's Compounding toggle
 * switches the RULES panel to the compounding rules — the picked
 * family's cells paired with each partner family firing the same side
 * (signal_rules.is_compounding twins' compounding.pairs), one row per
 * "<signal-1> + <signal-2>" rule with its own evidence and verdict. The
 * family pick stays signal-1; the chart and the history below keep the
 * family's own events (a pair's triggers are a subset of them).
 *
 * THE OPTIONS -> UNDERLYING FAMILIES (options_vix / options_wall,
 * 2026-12-15 — the study docs/options_to_underlying_signal_study_
 * 2026-12-15.md) plot the Analysis Options page's own chart for their
 * signal type with the markers ON THE UNDERLYING's CLOSE CURVE: the VIX
 * family the Vol Index chart (vol index 30d / 90d + the close), the wall
 * family the walls-vs-spot plot (SignalOptionsVixChart /
 * SignalOptionsWallChart — the Options page's builders extended with the
 * marker layer). They list like any other family wherever the code has
 * their rules/history (the CFFEX index options 000300 / 000852 / 000016
 * under the index scope, the SZSE ETF options under the etf scope); the
 * page's OPTIONS scope (`familyScope = "options"`) lists ONLY the two on
 * every underlying and skips the money-flow fetch — its pick is an option
 * UNDERLYING, read on the venue's own kind (CFFEX = index, SSE / SZSE =
 * etf).
 *
 * THE OPTIONS SCOPE'S COMPOUNDING VIEW (2026-12-16, user-directed "go
 * online options wall and vix by what combination with that regular
 * signals can give a good result … implement signals rules as
 * compounding, show the compounding in classification scope options"):
 * the strip's Compounding toggle lists every compounding rule at the
 * underlying that names the picked options family — the options cells'
 * own pairs (signal-1: "Options VIX + RSI") AND the regular cells' pairs
 * with it (signal-2: "RSI + Options VIX", "Bollinger + Options Wall").
 * These pairs ride the OPTIONS CO-FIRE WINDOW (the pipeline's
 * compounding pass, engine.py): an options signal and a regular signal
 * almost never fire the same day, so the partner counts when its
 * same-side signal lies within the prior N traded rows — each row wears
 * the "w≤Nr" token (the definition on hover). The wall family (wait
 * rows, no cells of its own) appears as signal-2 only.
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
  OPTIONS_SIGNAL_TYPES,
  SIGNAL_TYPE_LABELS,
  firstEnabledSignalType,
  isCompoundingRule,
  isMoneyFlowFamily,
  isOptionsFamily,
  moneyFlowUnavailableWord,
  onlyMoneyFlowSignalTypes,
  pairWindowRows,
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
import SignalOptionsVixChart from "./SignalOptionsVixChart";
import SignalOptionsWallChart from "./SignalOptionsWallChart";

export interface SignalTrendPanelProps {
  secType: CodeTrendSecType;
  code: string;
  /** Display name (e.g. from the nav tree); falls back to the API's. */
  name?: string;
  /** The panel's family universe. "all" (default): every family the
   *  security has rules / history for + the four money-flow picks.
   *  "options" (the page's OPTIONS scope): ONLY the two options ->
   *  underlying families, always listed, and no money-flow fetch — the
   *  pick is an option UNDERLYING. */
  familyScope?: "all" | "options";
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
  familyScope = "all",
}: SignalTrendPanelProps) {
  // The OPTIONS scope: the two options families alone, no money-flow
  // availability fetch (its "checking" hold would never release).
  const optionsOnly = familyScope === "options";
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
  // The COMPOUNDING filter — on: the rules panel lists the
  // "<signal-1> + <signal-2>" pair rules of the picked family's cells
  // in place of the plain cells (SignalRulesPanel pairRules)
  const [compounding, setCompounding] = useState(false);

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
    if (optionsOnly) return;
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
  }, [secType, code, optionsOnly]);

  // The Signal picker's options: the rules' families unioned with the
  // history's (a family is pickable wherever either surface has it) —
  // plus the four money-flow families, ALWAYS listed on this panel
  // (disabled below where the security's inputs cannot compute them).
  // The OPTIONS scope lists the two options families alone.
  const signalTypes = useMemo(() => {
    if (optionsOnly) return [...OPTIONS_SIGNAL_TYPES];
    const set = new Set(rules.map((r) => r.signal_type));
    for (const s of history?.signals ?? []) set.add(s.signal_type);
    for (const f of MONEY_FLOW_SIGNAL_TYPES) set.add(f);
    return signalTypeOrder([...set]);
  }, [rules, history, optionsOnly]);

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
  // (no money-flow fetch in the OPTIONS scope — nothing to wait for)
  const moneyFlowChecking =
    !optionsOnly && moneyFlow === undefined && moneyFlowError == null;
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
  // the signals effect below. The compounding filter swaps the rows the
  // same way (a pair view-row's key is no plain cell's).
  useEffect(() => {
    setExpandedRule(null);
  }, [signalType, compounding]);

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
  // THE OPTIONS SCOPE's compounding rows: the picked family's cells PLUS
  // every other family's twin whose pairs name the picked options family
  // (the regular cells + the options family, signal-2) — the panel's
  // pairFamily narrowing keeps only the pairs that name the pick
  const optionsPairRows = useMemo(
    () => (optionsOnly && compounding
      ? [
          ...ruleRows,
          ...rules.filter((r) => isCompoundingRule(r)
            && r.signal_type !== signalType
            && (r.rule_params.compounding?.pairs ?? []).some(
              (p) => p.family === signalType)),
        ]
      : ruleRows),
    [rules, ruleRows, optionsOnly, compounding, signalType],
  );
  // the window the options scope's compounding rows ride — the widest
  // co-fire window among the view's twins' pair rules (read off the
  // payload, never a literal; 0 = none, the caption then carries no
  // tail)
  const optionsWindowRows = useMemo(
    () => optionsPairRows.reduce(
      (w, r) => (r.rule_params.compounding?.pairs ?? []).reduce(
        (w2, p) => Math.max(w2, pairWindowRows(p)), w),
      0),
    [optionsPairRows],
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

  // The OPTIONS scope: an underlying the options families do not cover
  // (the SSE venues — their open interest is an estimator, so the study's
  // universe leaves them out) carries neither family's rules nor events;
  // the two picks then hold the options charts alone.
  const optionsRowsAbsent =
    optionsOnly
    && rulesSettled
    && !rules.some((r) => isOptionsFamily(r.signal_type))
    && !(history?.signals ?? []).some((s) => isOptionsFamily(s.signal_type));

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
            // the compounding filter — every scope, the OPTIONS scope's
            // included (its pairs ride the options co-fire window)
            compounding={{
              value: compounding,
              onChange: setCompounding,
            }}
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
          {/* an underlying the options families do not cover (the SSE
              venues): the two picks carry the options charts alone — say
              why the rules below are empty */}
          {optionsRowsAbsent ? (
            <Typography variant="caption" color="text.secondary">
              No signal rules measured for {code} — the options families
              cover the CFFEX index options and the SZSE ETF options.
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
          <Typography variant="subtitle2">
            {compounding
              ? "Signal rules — compounding · signal-1 + signal-2"
              : "Signal rules — self-adaptive cells"}
          </Typography>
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
            rules={optionsPairRows}
            expandedKey={expandedRule}
            onExpandedKeyChange={setExpandedRule}
            pairRules={compounding}
            pairFamily={optionsOnly && compounding
              ? (signalType ?? undefined)
              : undefined}
            captionTail={optionsOnly && compounding && optionsWindowRows > 0
              ? `— every pair across an options family, same side within the prior ${optionsWindowRows} rows (options co-fire window); click a row for the pair's evidence`
              : undefined}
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
      ) : isOptionsFamily(signalType) ? (
        // the options -> underlying families: the Analysis Options page's
        // own chart for the signal type (vol index / walls) with the
        // markers on the underlying's close curve
        signalType === "options_vix" ? (
          <SignalOptionsVixChart
            code={code}
            name={name}
            targetType={secType === "index" ? "INDEX" : "ETF"}
            population={signals}
            selectedSignalDate={expandedDate}
            onDateClick={handleDateClick}
          />
        ) : (
          <SignalOptionsWallChart
            code={code}
            name={name}
            targetType={secType === "index" ? "INDEX" : "ETF"}
            population={signals}
            selectedSignalDate={expandedDate}
            onDateClick={handleDateClick}
          />
        )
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
