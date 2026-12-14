/**
 * AnalysisSubChart — one bare sub chart of an analysis page's panel: its
 * semantic caption + note, the in-panel controls (the toggle groups)
 * right-aligned beside them, and the AI Ask "?" riding the caption
 * (useAiAskAddon — the bare variant has no card header to host it).
 *
 * Rendered BARE inside the page's parent card; the page owns the data,
 * the option and the shared-window wiring (onReady / onEvents).
 *
 * Lived as DebtSubChart under pages/Debt/ until 2026-12-05, when the
 * Commons "Macro" page needed the same sub chart (pages/Debt/
 * DebtSubChart.tsx re-exports it).
 */
import { useRef, type ReactNode } from "react";
import type { ECharts, EChartsOption } from "echarts";
import { Box, Typography } from "@mui/material";
import { BaseChart } from "@/shared/charts/base-chart";
import { useAiAskAddon } from "@/shared/ai-ask";
import type { AiAskSpec } from "@/shared/ai-ask";

interface Props {
  caption: string;
  note: string;
  option: EChartsOption | null;
  loading: boolean;
  error: string | null;
  emptyText: string;
  height: number;
  aiAskTitle: string;
  aiAskSubtitle?: string;
  /** null hides the "?" — the page always passes its docs-backed spec. */
  aiAskSpec: AiAskSpec | null;
  /** The sibling stacked charts of the same semantic block (their
   *  series stats ride into the ask's plot info). */
  extraOptions?: ReadonlyArray<EChartsOption | null | undefined>;
  controls?: ReactNode;
  onReady?: (inst: ECharts) => void;
  onEvents?: Record<string, (params: unknown) => void>;
  /** The zrender canvas click (the clicked date's category index) — the
   *  Roof/Floor card's click-to-anchor passthrough. */
  onCanvasClick?: (dataIndex: number) => void;
}

export default function DebtSubChart({
  caption,
  note,
  option,
  loading,
  error,
  emptyText,
  height,
  aiAskTitle,
  aiAskSubtitle,
  aiAskSpec,
  extraOptions,
  controls,
  onReady,
  onEvents,
  onCanvasClick,
}: Props) {
  const aiAskRef = useRef<ECharts | null>(null);
  const aiAskAddon = useAiAskAddon({
    title: aiAskTitle,
    subtitle: aiAskSubtitle,
    option,
    extraOptions,
    spec: aiAskSpec,
    getInstance: () => aiAskRef.current,
  });
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 0.25 }}>
      <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap" }}>
        <Typography variant="caption" sx={{ fontWeight: 700, fontSize: "0.8rem" }}>
          {aiAskAddon}
          {caption}
        </Typography>
        <Typography variant="caption" color="text.secondary">
          {note}
        </Typography>
        {controls != null && (
          <Box sx={{ ml: "auto", display: "flex", alignItems: "center", gap: 1 }}>
            {controls}
          </Box>
        )}
      </Box>
      <BaseChart
        variant="bare"
        loading={loading}
        error={error}
        option={option}
        emptyText={emptyText}
        height={height}
        onReady={(inst) => {
          aiAskRef.current = inst;
          onReady?.(inst);
        }}
        onEvents={onEvents}
        onCanvasClick={onCanvasClick}
      />
    </Box>
  );
}
