/**
 * SignalMoneyFlowChart — the four MONEY-FLOW families' chart on the
 * Short-Term Movs signals surfaces (vwap / mfi / cmf / ad, 2026-12-07):
 * the security's close + the picked family's own TRIGGER axes from
 * analysis.mov_ave_money_flow (the mov_ave_spread pipeline's money_flow
 * step — one per-family spec in moneyFlowSignalCurveOption), with the
 * family's signal events as the shared buy ▲ / sell ▼ / no-action /
 * reject markers anchored ON THE CLOSE CURVE (the crowdedness /
 * volatility charts' treatment). A click anywhere in the grid resolves
 * to its date through the same onDateClick contract the OHLC chart uses.
 *
 * The chart is fed by the PARENT's response — never fetches its own:
 * the Short-Term Movs panel fetches the "money_flow" extras group ONCE
 * per security (fetchMovAveSpreadMoneyFlow) and the same response drives
 * the pick strip's disabled buttons (the availability verdict) and every
 * family's chart. `moneyFlow` undefined = still loading (the base renders
 * the spinner); the error string is the parent's.
 */
import { useMemo } from "react";
import {
  BaseChart,
  useChartThemeMode,
} from "@/shared/charts/base-chart";
import type { BaseChartProps } from "@/shared/charts/base-chart";
import { buildMoneyFlowSignalCurveOption } from "@/shared/charts/moneyFlowSignalCurveOption";
import type { SignalEventPoint } from "@/shared/charts/signalMarker";
import type {
  MoneyFlowFamily,
  MovAveSpreadMoneyFlowGroup,
  OhlcvInputMode,
} from "@shared/types";
import type { TradingSignal } from "@/lib/api-client";
import { SIGNAL_TYPE_LABELS } from "./families";
import { OHLCV_INPUT_MODE_WORDS } from "./moneyFlow";

/** Stable empty default for the events memo (a fresh [] per render
 * would dirty it every render — the notMerge rebuild tax). */
const NO_SIGNALS: TradingSignal[] = [];

const MODE_ORDER: readonly OhlcvInputMode[] = [
  "ohlcv", "close_volume", "ohlc_only", "close_only",
];

/** A row COUNT in words with thousands separators — never `fmtNum(n, 0)`:
 *  that helper strips trailing zeros and turns "1680" into "168" (it is
 *  written for decimal values). */
const fmtCount = (n: number): string => n.toLocaleString("en-US");

/** The subtitle's input line — the rows' OHLCV input-mode histogram
 *  (only the modes the security carries). */
function inputModesLine(group: MovAveSpreadMoneyFlowGroup): string {
  const modes = MODE_ORDER
    .filter((m) => group.availability.modes[m] > 0)
    .map((m) => `${OHLCV_INPUT_MODE_WORDS[m]} ${fmtCount(group.availability.modes[m])}`);
  return modes.length > 0 ? modes.join(" · ") : "no rows";
}

export interface SignalMoneyFlowChartProps extends BaseChartProps {
  /** The security code (display only — the parent fetched the group). */
  code: string;
  /** Display name; falls back to the API's. */
  name?: string;
  /** The picked money-flow family — selects the plotted trigger axes. */
  family: MoneyFlowFamily;
  /** The security's "money_flow" extras group — the PARENT's response
   *  (fetchMovAveSpreadMoneyFlow); undefined = still loading. */
  moneyFlow?: MovAveSpreadMoneyFlowGroup;
  /** The marker POPULATION — the parent's family-filtered subset of
   * the trading-signal history (the picked family's events). */
  population?: TradingSignal[];
  /** The SELECTED signal date — its marker(s) render enlarged with a
   * glow (the expanded date's emphasis). Null = none. */
  selectedSignalDate?: string | null;
  /** Grid-click → that date (the shared date-click contract — the
   * parent keeps only dates that carry signal records). */
  onDateClick?: (date: string) => void;
  /** Content height in px. Default 380 — the signals chart height. */
  height?: number;
}

export default function SignalMoneyFlowChart({
  code,
  name,
  family,
  moneyFlow,
  population,
  selectedSignalDate = null,
  onDateClick,
  height = 380,
  ...base
}: SignalMoneyFlowChartProps) {
  const themeMode = useChartThemeMode();
  const rows = moneyFlow?.rows;

  // the family's events as the shared marker layer's points
  const events = useMemo<SignalEventPoint[]>(
    () =>
      (population ?? NO_SIGNALS).map((h) => ({
        date: h.date,
        action: h.action,
        is_rejection: h.is_rejection ?? false,
        // NEGATIVE = the REJECT tier (the cross-triangle marker)
        confidence: h.confidence_pct,
      })),
    [population],
  );

  const option = useMemo(
    () =>
      rows && rows.length > 0
        ? buildMoneyFlowSignalCurveOption(family, rows, themeMode, {
            signalEvents: events,
            selectedDate: selectedSignalDate,
          })
        : null,
    [rows, family, themeMode, events, selectedSignalDate],
  );

  const label = name || code;
  const familyLabel = SIGNAL_TYPE_LABELS[family] ?? family;

  return (
    <BaseChart
      {...base}
      title={`${label} — ${familyLabel}`}
      subtitle={
        moneyFlow && rows && rows.length > 0
          ? `${fmtCount(rows.length)} daily rows · inputs: ${inputModesLine(moneyFlow)}`
            + ` · ${familyLabel} on ${fmtCount(moneyFlow.availability.families[family].rows)} rows`
          : undefined
      }
      loading={base.loading || (moneyFlow === undefined && !base.error)}
      option={option}
      emptyText={`No money-flow rows for ${label} — run analysis.mov_ave_spread (its money_flow step) first.`}
      height={height}
      onCanvasClick={
        onDateClick && rows
          ? (idx) => {
              const date = rows[idx]?.date;
              if (date) onDateClick(date);
            }
          : undefined
      }
    />
  );
}
