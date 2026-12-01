/**
 * Oracle action chart — the code's close curve (blue) with the
 * hindsight oracle's action markers (the shared signal-event layer) ON
 * the local extremes (5-bar-window pivots, one action PER SIDE per
 * 5-day window). Pure
 * BaseChart wrapper: the data is fetched by the owning code group (ONE
 * fetch shared with the summary + pivots table) and passed in.
 * The DEBT variant (`scope="yield"`) relabels the overlay + markers
 * for the yield series with its bond-polarity actions — buy at a yield
 * local high / sell at a yield local low (the pipeline inverts the
 * yield into the engine; the stored action is the BOND action).
 */
import { useMemo } from "react";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import { fmtDate } from "@/shared/datetime";
import type { BaseChartProps } from "@/shared/charts/base-chart";
import type { OracleSeriesResponse } from "@shared/types";
import { CHART_HEIGHT } from "./constants";
import {
  buildOracleChartOption,
  type OracleChartLabels,
} from "./chartOption/oracleChartOption";

/** The per-variant display labels + the subtitle's polarity + window
 *  words (the security grammar is the 5-bar window with one action per
 *  side per 5 rows; the DEBT run widens both to the 20-row horizon —
 *  the low-vol curves' density cap, user-directed 2026-11-30). */
const VARIANTS: Record<
  "price" | "yield",
  {
    labels: OracleChartLabels;
    buys: string;
    sells: string;
    window: string;
  }
> = {
  price: {
    labels: {},
    buys: "local minima",
    sells: "local maxima",
    window: "5-bar pivots · 1 action per side / 5d",
  },
  yield: {
    labels: {
      series: "Yield",
      buy: "Oracle Buy (yield high)",
      sell: "Oracle Sell (yield low)",
    },
    buys: "yield highs — the bond cheap",
    sells: "yield lows — the bond rich",
    window: "±10-bar pivots · 1 action per side / 20d",
  },
};

interface Props extends BaseChartProps {
  data: OracleSeriesResponse | null;
  /** "yield" = the debt scope's bond-polarity relabels (named `scope` —
   *  BaseChartProps owns `variant`). Default price. */
  scope?: "price" | "yield";
}

export default function OracleDecisionChart({ data, scope = "price", ...base }: Props) {
  const themeMode = useChartThemeMode();
  const v = VARIANTS[scope];

  const option = useMemo(
    () =>
      data && (data.closes.length > 0 || data.rows.length > 0)
        ? buildOracleChartOption(data.closes, data.rows, themeMode, v.labels)
        : null,
    [data, themeMode, v.labels],
  );

  const buys = data
    ? data.rows.filter((r) => r.action === "buy").length
    : 0;
  const sells = data
    ? data.rows.filter((r) => r.action === "sell").length
    : 0;

  return (
    <BaseChart
      title={
        scope === "yield"
          ? "Hindsight oracle — bond actions at the yield's local extremes"
          : "Hindsight oracle — local min/max actions"
      }
      subtitle={
        data
          ? `${buys} buys (${v.buys}) · ${sells} sells (${v.sells}) · ` +
            `${v.window} · latest ` +
            `${fmtDate(data.rows.at(-1)?.date)}`
          : undefined
      }
      option={option}
      emptyText="No oracle pivots for this code"
      height={CHART_HEIGHT}
      {...base}
    />
  );
}
