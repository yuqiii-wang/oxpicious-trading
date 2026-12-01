/**
 * ComputerTrendChart — one BaseChart panel of the Computer tab: a
 * multi-series time-axis trend over the host's hardware samples
 * (monitor.host_health), built by computerTrendOption.buildComputer-
 * TrendOption from the caller's index-aligned series definitions. Pure
 * presentation: the page owns the fetch, the pivot and the three
 * panels' series sets.
 */
import { useMemo } from "react";
import {
  BaseChart,
  useChartThemeMode,
  type BaseChartProps,
} from "@/shared/charts/base-chart";
import {
  buildComputerTrendOption,
  type TrendSeriesDef,
} from "./computerTrendOption";

interface Props extends BaseChartProps {
  title: string;
  /** ISO `sampledAt` per sample, oldest first — the time axis. */
  times: string[];
  series: TrendSeriesDef[];
  leftAxisName: string;
  /** When any series rides the right axis, its "%" name. */
  rightAxisName?: string | null;
  height?: number;
}

export default function ComputerTrendChart({
  title,
  times,
  series,
  leftAxisName,
  rightAxisName = null,
  height = 300,
  ...base
}: Props) {
  const themeMode = useChartThemeMode();
  const option = useMemo(
    () =>
      times.length > 0
        ? buildComputerTrendOption(times, series, themeMode, leftAxisName, rightAxisName)
        : null,
    [times, series, themeMode, leftAxisName, rightAxisName],
  );
  return (
    <BaseChart
      title={title}
      option={option}
      height={height}
      {...base}
    />
  );
}
