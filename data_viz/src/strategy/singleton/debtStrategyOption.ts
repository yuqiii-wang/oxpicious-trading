/**
 * Pure ECharts option builder for DebtStrategyChart — ChinaBond yield-curve
 * backtest plot (left axis: yield % with BUY at yield highs / SELL at yield
 * lows; right axis: Total P&L from constant-duration bond total-return pricing).
 *
 * Follows ui-charts conventions: builds from baseChartOption + commonTooltip,
 * reads colors only from chart-palette tokens + axisColors(mode), and uses the
 * shared signalEventScatterSeries action-marker layer.
 */
import type { EChartsOption, MarkAreaComponentOption, SeriesOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import type {
  StrategyBacktestResponse,
  StrategyDecision,
} from "@shared/types";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import {
  axisColors,
  commonDataZoom,
  commonGrid,
  MUTED_PALETTE,
  UP_COLOR,
  DOWN_COLOR,
} from "@/theme/chart-palette";
import {
  signalEventScatterSeries,
  type SignalEventPoint,
} from "@/shared/charts/signalMarker";
import type { SelectedPeriod } from "../_common/types";

const NO_DECISIONS: StrategyDecision[] = [];

const DEBT_MARKER_NAMES: readonly [string, string, string, string, string] = [
  "BUY (yield high)",
  "SELL (yield low)",
  "No action",
  "No BUY",
  "No SELL",
];

function periodRange(p: SelectedPeriod): [string, string] | null {
  const val = p.periodValue;
  if (/^\d{4}$/.test(val)) {
    return [`${val}-01-01`, `${val}-12-31`];
  }
  if (/^\d{4}-\d{2}$/.test(val)) {
    return [`${val}-01`, `${val}-31`];
  }
  const qm = /^(\d{4})-Q([1-4])$/.exec(val);
  if (qm) {
    const startM = String((Number(qm[2]) - 1) * 3 + 1).padStart(2, "0");
    const endM = String(Number(qm[2]) * 3).padStart(2, "0");
    return [`${qm[1]}-${startM}-01`, `${qm[1]}-${endM}-31`];
  }
  return null;
}

export function buildDebtStrategyOption(
  backtest: StrategyBacktestResponse,
  mode: ThemeMode,
  selectedDecisionNo: number | null,
  selectedPeriod: SelectedPeriod | null,
): EChartsOption {
  const c = axisColors(mode);
  const ohlc = backtest.ohlc;
  const dates = ohlc.map((r) => r.date);
  const yields = ohlc.map((r) => r.close);

  const yieldByDate = new Map<string, number | null | undefined>();
  for (const r of ohlc) {
    yieldByDate.set(r.date, r.close);
  }

  const pnlByDate = new Map<string, number>();
  for (const d of backtest.daily) {
    pnlByDate.set(d.trade_date, d.total_pnl);
  }
  const pnlSeries = dates.map((dt) => pnlByDate.get(dt) ?? null);
  const hasPnl = backtest.daily.length > 0;

  const decisions = backtest.decisions ?? NO_DECISIONS;
  const selectedDecision =
    selectedDecisionNo != null
      ? decisions.find((d) => d.decision_no === selectedDecisionNo) ?? null
      : null;

  const markerEvents: SignalEventPoint[] = decisions.map((d) => ({
    date: d.exec_date,
    action: d.side.toLowerCase(),
    key: String(d.decision_no),
  }));

  let markArea: MarkAreaComponentOption | undefined;
  if (selectedPeriod && dates.length > 0) {
    const bounds = periodRange(selectedPeriod);
    if (bounds) {
      const [lo, hi] = bounds;
      const first = dates.find((d) => d >= lo && d <= hi);
      let last: string | undefined;
      for (let i = dates.length - 1; i >= 0; i--) {
        if (dates[i] >= lo && dates[i] <= hi) {
          last = dates[i];
          break;
        }
      }
      if (first && last) {
        markArea = {
          silent: true,
          itemStyle: {
            color:
              mode === "dark"
                ? "rgba(255, 193, 7, 0.14)"
                : "rgba(255, 193, 7, 0.2)",
          },
          data: [[{ xAxis: first }, { xAxis: last }]],
        };
      }
    }
  }

  const markerSeries = signalEventScatterSeries(markerEvents, yieldByDate, {
    names: DEBT_MARKER_NAMES,
    selectedDate: selectedDecision?.exec_date ?? null,
    selectedKey: selectedDecision ? String(selectedDecision.decision_no) : null,
    axisIndices: { yAxisIndex: 0 },
  });

  const series: SeriesOption[] = [
    {
      name: "Yield (%)",
      type: "line",
      yAxisIndex: 0,
      data: yields,
      showSymbol: false,
      lineStyle: { width: 1.8, color: MUTED_PALETTE[0] },
      itemStyle: { color: MUTED_PALETTE[0] },
      markArea,
    },
    ...(hasPnl
      ? [
          {
            name: "Total P&L (Bond TR)",
            type: "line" as const,
            yAxisIndex: 1,
            data: pnlSeries,
            showSymbol: false,
            connectNulls: true,
            lineStyle: {
              width: 1.4,
              type: "dashed" as const,
              color: MUTED_PALETTE[2],
            },
            itemStyle: { color: MUTED_PALETTE[2] },
          },
        ]
      : []),
    ...markerSeries,
  ];

  const decisionByDate = new Map<string, StrategyDecision[]>();
  for (const d of decisions) {
    const arr = decisionByDate.get(d.exec_date) ?? [];
    arr.push(d);
    decisionByDate.set(d.exec_date, arr);
  }

  return baseChartOption(mode, {
    grid: commonGrid({ left: 64, right: hasPnl ? 72 : 24, bottom: 56, top: 38 }),
    dataZoom: commonDataZoom(),
    legend: {
      top: 4,
      data: hasPnl
        ? ["Yield (%)", "Total P&L (Bond TR)", "BUY (yield high)", "SELL (yield low)"]
        : ["Yield (%)", "BUY (yield high)", "SELL (yield low)"],
    },
    tooltip: commonTooltip(mode, {
      trigger: "axis",
      formatter: (params: unknown) => {
        const list = Array.isArray(params) ? params : [];
        const first = list[0] as { axisValue?: string } | undefined;
        const dt = first?.axisValue ?? "";
        const y = yieldByDate.get(dt);
        const pnl = pnlByDate.get(dt);
        const lines: string[] = [`<b>${dt}</b>`];
        if (y != null) lines.push(`Yield: <b>${y.toFixed(4)}%</b>`);
        if (pnl != null) {
          const col = pnl >= 0 ? UP_COLOR : DOWN_COLOR;
          lines.push(
            `Bond TR P&L: <span style="color:${col};font-weight:600">${pnl >= 0 ? "+" : ""}${pnl.toFixed(2)}</span>`,
          );
        }
        const dayDecs = decisionByDate.get(dt);
        if (dayDecs?.length) {
          for (const dec of dayDecs) {
            const col = dec.side === "BUY" ? UP_COLOR : DOWN_COLOR;
            lines.push(
              `<span style="color:${col};font-weight:700">${dec.side}</span> #${dec.decision_no} · qty ${dec.qty.toFixed(1)} · fill ${dec.fill_price.toFixed(2)}`,
            );
          }
        }
        return lines.join("<br/>");
      },
    }),
    xAxis: {
      type: "category",
      data: dates,
      boundaryGap: false,
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 10 },
    },
    yAxis: [
      {
        type: "value",
        name: "Yield (%)",
        scale: true,
        nameTextStyle: { color: c.textColor, fontSize: 10 },
        axisLabel: {
          color: c.textColor,
          fontSize: 10,
          formatter: (v: number) => `${v.toFixed(2)}%`,
        },
        splitLine: { lineStyle: { color: c.splitLineColor } },
      },
      ...(hasPnl
        ? [
            {
              type: "value" as const,
              name: "Total P&L",
              scale: true,
              nameTextStyle: { color: c.textColor, fontSize: 10 },
              axisLabel: { color: c.textColor, fontSize: 10 },
              splitLine: { show: false },
            },
          ]
        : []),
    ],
    series,
  });
}
