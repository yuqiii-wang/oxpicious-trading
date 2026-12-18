/**
 * SingletonSignalTooltip — THE special shared tooltip of a strategy
 * singleton signal (user-directed 2026-12-17: "make the tooltip for
 * strategy singleton signal a special and shared component, used also
 * in plot hover if on an action date as well"): ONE component renders
 * the decision tooltip everywhere — the day's OHLCV table, the exact
 * model-config trigger (the run's own kernel params), and the FT
 * stress section when the run carries fault tolerance — composed from
 * the tooltip-house kit (`shared/charts/tooltipSections.tsx`).
 *
 * Surfaces:
 *  - the singleton plot's axis hover on an ACTION DATE (the chart's
 *    extraRows seam; no `ohlcRow` — the code-trend tooltip's own
 *    O/H/L/C + Amount rows are the OHLCV section there);
 *  - the Trade-Decisions table's Reason cells (`ohlcRow` = the run's
 *    bar for the exec date; `ft` when the run carries fault tolerance).
 *
 * Plain host elements + inline styles only — the SAME node rides the
 * ECharts html tooltip (renderReactElement) and an MUI Tooltip title.
 */
import React from "react";
import type { ReactNode } from "react";
import {
  TooltipCard,
  TooltipLine,
  TooltipSectionTitle,
} from "@/shared/charts/tooltipSections";
import type { StrategyDecision, StrategyOhlcRow } from "@shared/types";
import {
  exactKernelOf,
  type ExactKernelConfig,
  type FtStress,
  ftStressColors,
} from "./mixReason";
import { ModelConfigTrigger, OhlcVRows } from "./ModelConfigTrigger";

/** The FT stress section — the titled table of the bidirectional stress
 *  grades (the detail behind the DecisionTable's FT dot). */
function FtStressSection({ stress }: { stress: FtStress }) {
  const g = ftStressColors(stress);
  return (
    <TooltipCard>
      <TooltipSectionTitle tone="#7b1fa2">
        FT{Math.round(stress.tolerance)}% stress (bidirectional)
      </TooltipSectionTitle>
      <TooltipLine label="OHLC ↑: ">
        <span style={{ color: g.upColor, fontWeight: g.upGone ? 600 : undefined }}>
          {stress.up > 0 ? `${stress.up.toFixed(1)}%` : "REMOVED"}
          {" "}({g.pctUp >= 0 ? "+" : ""}{g.pctUp.toFixed(0)}%)
        </span>
      </TooltipLine>
      <TooltipLine label="OHLC ↓: ">
        <span style={{ color: g.downColor, fontWeight: g.downGone ? 600 : undefined }}>
          {stress.down > 0 ? `${stress.down.toFixed(1)}%` : "REMOVED"}
          {" "}({g.pctDown >= 0 ? "+" : ""}{g.pctDown.toFixed(0)}%)
        </span>
      </TooltipLine>
      {g.anyGone && (
        <TooltipLine>
          <span style={{ color: "#8b0000", fontWeight: 700 }}>
            ⚠ Trade would be REMOVED under {g.upGone ? "UP" : "DOWN"} stress
          </span>
        </TooltipLine>
      )}
    </TooltipCard>
  );
}

/** The singleton signal tooltip — the whole house for one decision. */
export function SingletonSignalTooltip({
  decision,
  params = null,
  kernel = null,
  ohlcRow = null,
  ft = null,
  escapeText = false,
}: {
  decision: Pick<StrategyDecision, "side" | "decision_no" | "signal_reason">;
  /** The run's stored config params — the trigger section derives its
   *  exact kernel from them when `kernel` is not given. */
  params?: Record<string, unknown> | null;
  /** The exact kernel config (exactKernelOf) — pass when the caller
   *  already holds it (the chart / the table memoize it per run). */
  kernel?: ExactKernelConfig | null;
  /** The exec date's bar — renders the OHLCV section. Null/omitted on
   *  the plot-hover surface (its base O/H/L/C + Amount rows ARE that
   *  section). */
  ohlcRow?: StrategyOhlcRow | null;
  /** The run's FT stress — renders the FT section. Null = the run
   *  carries no fault tolerance. */
  ft?: FtStress | null;
  /** True on the ECharts html-tooltip surface (strings reach an HTML
   *  string — escape reason-derived text); default false (React). */
  escapeText?: boolean;
}): ReactNode {
  const k = kernel ?? exactKernelOf(params);
  return (
    <TooltipCard>
      {ohlcRow ? <OhlcVRows row={ohlcRow} /> : null}
      <ModelConfigTrigger decision={decision} kernel={k} escapeText={escapeText} />
      {ft ? <FtStressSection stress={ft} /> : null}
    </TooltipCard>
  );
}
