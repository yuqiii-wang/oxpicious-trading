/**
 * MacroRegimeChart — the US → CN macro transmission regime per calendar
 * half-year (外盘传导机制, analysis.macro_market_regime): whether the
 * overnight pass-through worked in each period — the cross-index medians
 * of the within-period correlations — and what else changed with it (the
 * other drivers, the rates pass-through and the stock-bond see-saw, the
 * US / global co-movements, the curve lead record). The view toggle picks
 * the plotted columns; the regime table is rebuilt by every nightly
 * analysis.macro_analytics run (market-level: no index pick).
 */
import { useMemo, useState } from "react";
import { ToggleButton, ToggleButtonGroup } from "@mui/material";
import ChartCard from "@/shared/components/ChartCard";
import { useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import { fetchMacroMarketRegime } from "@/lib/api-client";
import { buildRegimeOption } from "./chartOption/marketOption";
import { REGIME_VIEWS, type RegimeView } from "./constants";
import AnalysisSubChart from "../../shared/AnalysisSubChart";

const toggleSx = { px: 1, py: 0.25, fontSize: "0.7rem" } as const;

export default function MacroRegimeChart({ refreshKey }: { refreshKey: number }) {
  const themeMode = useChartThemeMode();
  const { data, loading, error: loadError } = useChartData(
    fetchMacroMarketRegime,
    [refreshKey],
  );
  const [view, setView] = useState<RegimeView>("passthrough");

  const rows = useMemo(() => data?.rows ?? [], [data]);
  const spec = REGIME_VIEWS.find((v) => v.id === view) ?? REGIME_VIEWS[0];
  const option = useMemo(
    () => (rows.length > 0
      ? buildRegimeOption(rows, spec.bars, spec.line, themeMode)
      : null),
    [rows, spec, themeMode],
  );
  const error = loadError
    ? `Failed to load the market regime: ${loadError}`
    : null;
  const span = rows.length > 0
    ? `${rows[0].date.slice(0, 4)} → ${rows[rows.length - 1].end_date}`
    : "";

  return (
    <ChartCard
      title="Transmission regime by half-year (外盘传导机制)"
      subtitle={span
        ? `${span} · ${rows.length} half-years · the median across indices of the within-period correlation — the pass-through is regime-dependent (it broke in 2024H2 when CN policy took the wheel)`
        : "the median across indices of the within-period correlation"}
    >
      <AnalysisSubChart
        caption={spec.label}
        note={spec.note}
        option={option}
        loading={loading}
        error={error}
        emptyText="No regime rows yet — the nightly analysis.macro_analytics run builds them"
        height={300}
        aiAskTitle="Macro — Transmission regime"
        aiAskSubtitle={`${spec.label} · per calendar half-year`}
        aiAskSpec={null}
        controls={(
          <ToggleButtonGroup
            exclusive
            size="small"
            value={view}
            onChange={(_, v: RegimeView | null) => { if (v) setView(v); }}
          >
            {REGIME_VIEWS.map((v) => (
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
