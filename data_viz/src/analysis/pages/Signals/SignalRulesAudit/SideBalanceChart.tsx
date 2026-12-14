/**
 * SideBalanceChart — the Signal Rules Audit page's buy/sell bias chart:
 * one signal SERIES' side-balance LADDER (bars = each side's fires with
 * its bar at every rung, lines = each side's walk-forward edge, dashed
 * levels = the shipped totals). Inherits the shared BaseChart (chrome,
 * async placeholders, EChart passthroughs) and resolves the theme
 * reactively through useChartThemeMode.
 */
import { useMemo } from "react";
import {
  BaseChart,
  useChartThemeMode,
  type BaseChartProps,
} from "@/shared/charts/base-chart";
import { buildSideBalanceOption } from "./sideBalanceOption";
import type { SeriesLadder } from "./sideBalance";

interface Props extends BaseChartProps {
  /** The picked series' ladder; null renders the empty placeholder. */
  ladder: SeriesLadder | null;
}

export default function SideBalanceChart({ ladder, ...base }: Props) {
  const themeMode = useChartThemeMode();
  const option = useMemo(
    () => (ladder != null ? buildSideBalanceOption(ladder, themeMode) : null),
    [ladder, themeMode],
  );

  return (
    <BaseChart
      title="Buy ⇄ Sell side-balance ladder"
      subtitle="rungs tight → loose · bars — each side's fires with its bar at the rung (solid = shipped grid, faded = loosened beyond it, bold axis = the even bar) · lines — walk-forward edge"
      option={option}
      emptyText="No side-balance ladder yet — recompute"
      height={340}
      {...base}
    />
  );
}
