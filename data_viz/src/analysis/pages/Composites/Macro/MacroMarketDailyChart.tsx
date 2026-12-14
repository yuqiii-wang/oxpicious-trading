/**
 * MacroMarketDailyChart — the daily US / global macro moves into each
 * ChinaBond curve date with the CN rates answers (外盘与利率日度传导,
 * analysis.macro_market_daily): the US 10Y overnight change against the
 * CGB 10Y same-day change and their rolling pass-through, the COMEX → SGE
 * gold / silver pass-through, the CN-US 10Y spread and the OMO / repo
 * liquidity gauges. The view toggle picks the plotted columns; the table
 * is rebuilt by every nightly analysis.macro_analytics run (market-level:
 * no index pick). The panel's one time chart keeps the time slider.
 */
import { useMemo, useState } from "react";
import { ToggleButton, ToggleButtonGroup } from "@mui/material";
import ChartCard from "@/shared/components/ChartCard";
import { useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import { fetchMacroMarketDaily } from "@/lib/api-client";
import { buildMarketDailyOption } from "./chartOption/marketOption";
import { MARKET_VIEWS, type MarketView, type MarketViewSpec } from "./constants";
import AnalysisSubChart from "../../shared/AnalysisSubChart";

const toggleSx = { px: 1, py: 0.25, fontSize: "0.7rem" } as const;

export default function MacroMarketDailyChart({ refreshKey }: { refreshKey: number }) {
  const themeMode = useChartThemeMode();
  const { data, loading, error: loadError } = useChartData(
    fetchMacroMarketDaily,
    [refreshKey],
  );
  const [view, setView] = useState<MarketView>("rates");

  const rows = useMemo(() => data?.rows ?? [], [data]);
  const spec: MarketViewSpec = MARKET_VIEWS.find((v) => v.id === view) ?? MARKET_VIEWS[0];
  const option = useMemo(
    () => (rows.length > 0 ? buildMarketDailyOption(rows, spec, themeMode) : null),
    [rows, spec, themeMode],
  );
  const error = loadError
    ? `Failed to load the market daily series: ${loadError}`
    : null;
  const span = rows.length > 0
    ? `${rows[0].date} → ${rows[rows.length - 1].date}`
    : "";

  return (
    <ChartCard
      title="Rates & commodities pass-through, daily (外盘与利率日度传导)"
      subtitle={span
        ? `${span} · ${rows.length} ChinaBond curve dates · the overnight moves are the US / global sessions labelled before each CN date`
        : "the overnight moves into each CN curve date"}
    >
      <AnalysisSubChart
        caption={spec.label}
        note={`${spec.note} · time slider here`}
        option={option}
        loading={loading}
        error={error}
        emptyText="No market daily rows yet — the nightly analysis.macro_analytics run builds them"
        height={320}
        aiAskTitle="Macro — Rates & commodities pass-through"
        aiAskSubtitle={`${spec.label} · per ChinaBond curve date`}
        aiAskSpec={null}
        controls={(
          <ToggleButtonGroup
            exclusive
            size="small"
            value={view}
            onChange={(_, v: MarketView | null) => { if (v) setView(v); }}
          >
            {MARKET_VIEWS.map((v) => (
              <ToggleButton key={v.id} value={v.id} sx={toggleSx}>
                {v.label}
              </ToggleButton>
            ))}
          </ToggleButtonGroup>
        )}
      />
    </ChartCard>
  );
}
