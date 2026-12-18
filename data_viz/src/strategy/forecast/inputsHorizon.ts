/**
 * inputsHorizon — the forecast decision's INPUTS HORIZON read against
 * its anchor.
 *
 * A decision row's model config carries `inputs_through`: the last bar
 * whose family events + trend the analysis_signals step had recorded for
 * the code when the strategy's σ-scenario decision was made. Behind the
 * row's anchor, the decision was made while the tier lagged a bar (a run
 * between the bar's landing and the tier's nightly pass — the strategy's
 * frame then carries no event for the anchor bar yet); the next pass
 * after the tier catches up re-registers it. The page says so on the
 * decision's model config and counts such rows at the top.
 */
import type {
  ForecastModelConfig,
  ForecastNextDayRow,
} from "@shared/types";

/** The date part of an ISO date string (null when absent). */
function dayOf(value: string | null | undefined): string | null {
  if (!value) return null;
  return String(value).slice(0, 10);
}

/** True when a decision's inputs horizon sits behind its anchor (both
 *  read on their date part; a config without the field — the first
 *  refactor's rows — never lags). */
export function forecastInputsLag(
  config: Pick<ForecastModelConfig, "inputs_through"> | null | undefined,
  anchorDate: string | null | undefined,
): boolean {
  const through = dayOf(config?.inputs_through);
  const anchor = dayOf(anchorDate);
  return through !== null && anchor !== null && through < anchor;
}

/** How many of the scope's DECISION rows were made while the analysis
 *  signals tier sat behind their anchor. */
export function countLaggingDecisions(rows: ForecastNextDayRow[]): number {
  return rows.filter(
    (r) => r.trigger_no === 0 && forecastInputsLag(r.model_config, r.anchor_date),
  ).length;
}
