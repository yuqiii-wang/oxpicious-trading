/**
 * TimelineChart — the per-session timeline card: the slice's whole session
 * series (the cross-section's median return, its turnover gap) with every
 * public holiday shaded off. Presentation only — the page owns the fetch
 * and the picked event (`focusStart`), which this chart frames.
 */
import { useMemo } from "react";
import type { HolidayEventRow, HolidaySessionRow } from "@shared/types";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import type { BaseChartProps } from "@/shared/charts/base-chart";
import { buildTimelineOption } from "./timelineOption";

interface Props extends BaseChartProps {
  rows: readonly HolidaySessionRow[] | null;
  events: readonly HolidayEventRow[] | null;
  /** The picked event's start_date — its closure is outlined and the
   *  time window moves onto it (null = the newest sessions). */
  focusStart: string | null;
}

export default function TimelineChart({ rows, events, focusStart, ...base }: Props) {
  const themeMode = useChartThemeMode();
  const option = useMemo(
    () =>
      rows && events ? buildTimelineOption(rows, events, themeMode, focusStart) : null,
    [rows, events, themeMode, focusStart],
  );
  return (
    <BaseChart
      title="Session timeline — every public holiday shaded off"
      subtitle="The slice's cross-section per session: its median return (green up / red down) over its turnover gap to the prior-20-session mean. Short holidays shade light, long holidays — a bridged one's whole span — darker. The axes span each series up to its 98th percentile, so a few extreme sessions do not flatten the rest (they read in the tooltip). Slide or wheel to window; pick a row in the holiday events table to frame that closure."
      height={520}
      option={option}
      {...base}
    />
  );
}
