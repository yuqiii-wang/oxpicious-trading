/**
 * YieldCurveChart — ONE ChinaBond curve's yield + spread card, the data
 * behind a pick of the classification nav's debt scope. The LINK
 * classification → curve rows is the API's (GET /api/analysis/debt/
 * yield-curve*): the curve key resolves through static.debt_classification
 * to its rows — a credit_curve key reads the long credit table, no key
 * (the treasury curve) the wide treasury table's tenor columns.
 *
 * In-card two-plot layout (time-slider-dev): the main plot is the curve's
 * yield to maturity (%) and carries the ONLY time slider; the footer plot
 * is its spread in bp and follows the main plot's window through the
 * shared zoom broadcast (useZoomBroadcast). The tenor toggle (the curve's
 * published standard tenors) rides the card as an in-card control.
 */
import { useMemo, useState } from "react";
import { Box, ToggleButton, ToggleButtonGroup, Typography } from "@mui/material";
import { BaseChart, useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import { useZoomBroadcast } from "@/shared/charts/useZoomBroadcast";
import { fetchDebtCurveSeries, fetchDebtCurveTenors } from "@/lib/api-client";
import type { AiAskInstrument } from "@/shared/ai-ask";
import type { DebtCurveSeriesResponse } from "@shared/types";
import { buildCurveSpreadOption, buildYieldCurveOption } from "./chartOption/yieldCurveOption";
import { useDebtDocSpec } from "./specs";

// Identity-stable memo inputs (a fresh [] per render dirties the memos).
const NO_ROWS = [] as DebtCurveSeriesResponse["rows"];
const NO_TENORS: string[] = [];
const EMPTY_SERIES: DebtCurveSeriesResponse = {
  code: "", name: "", sector_label: "", industry_label: "", tenor: "", spread_kind: "term", rows: NO_ROWS,
};

/** A curve's default tenor: the 3Y belly of the curve where it publishes
 *  one (the DataViz ChinaBond panel's credit-family default), else the 1Y
 *  (the NCD family's), else its shortest published tenor. */
function defaultTenor(tenors: readonly string[]): string | null {
  if (tenors.includes("3y")) return "3y";
  if (tenors.includes("1y")) return "1y";
  return tenors[0] ?? null;
}

interface Props {
  /** Curve key (static.debt_classification.code). */
  code: string;
  /** Display name from the nav tree (the series response's name fills in). */
  name: string | undefined;
  /** Bumped by the page shell's Refresh — refetches on the same cycle. */
  refreshKey: number;
}

export default function YieldCurveChart({ code, name, refreshKey }: Props) {
  const themeMode = useChartThemeMode();
  const zoom = useZoomBroadcast(2);

  // The curve's published tenors; the picked tenor survives a curve switch
  // while the new curve publishes it, else the default applies.
  const tenorsQ = useChartData(() => fetchDebtCurveTenors(code), [code, refreshKey]);
  const tenors = useMemo(() => tenorsQ.data?.tenors ?? NO_TENORS, [tenorsQ.data]);
  const [picked, setPicked] = useState<string | null>(null);
  const tenor = picked != null && tenors.includes(picked) ? picked : defaultTenor(tenors);

  const seriesQ = useChartData(
    () => (tenor == null
      ? Promise.resolve(EMPTY_SERIES)
      : fetchDebtCurveSeries(code, tenor)),
    [code, tenor, refreshKey],
  );
  const series = seriesQ.data?.code === code ? seriesQ.data : null;
  const rows = useMemo(() => series?.rows ?? NO_ROWS, [series]);
  const axisDates = useMemo(() => rows.map((r) => r.date), [rows]);

  const yieldOption = useMemo(
    () => (axisDates.length > 0 ? buildYieldCurveOption(axisDates, rows, themeMode) : null),
    [axisDates, rows, themeMode],
  );
  const spreadOption = useMemo(
    () => (axisDates.length > 0 ? buildCurveSpreadOption(axisDates, rows, themeMode) : null),
    [axisDates, rows, themeMode],
  );
  const yieldEvents = useMemo(() => zoom.broadcastEvents(0), [zoom]);
  const spreadEvents = useMemo(() => zoom.broadcastEvents(1), [zoom]);

  const curveName = name ?? series?.name ?? code;
  const instruments = useMemo<AiAskInstrument[]>(
    () => [{ code, name: curveName }],
    [code, curveName],
  );
  const askState = useMemo(
    () => ({
      curve: curveName,
      tenor: tenor ?? "",
      spread: series?.spread_kind === "credit" ? "credit spread vs CGB" : "term spread vs 1Y",
    }),
    [curveName, tenor, series?.spread_kind],
  );
  const spec = useDebtDocSpec("ui.debt.yield-curves", instruments, askState);

  const loading = tenorsQ.loading || seriesQ.loading;
  const error = tenorsQ.error
    ? `Failed to load the curve's tenors: ${tenorsQ.error}`
    : seriesQ.error
      ? `Failed to load the yield curve: ${seriesQ.error}`
      : null;
  const spreadNote = series?.spread_kind === "credit"
    ? "credit spread: curve yield − same-tenor CGB (信用利差)"
    : "term spread: tenor yield − 1Y CGB (期限利差)";
  const subtitle = axisDates.length > 0
    ? `${curveName} · ${tenor?.toUpperCase()} · ${axisDates[0]} → ${axisDates[axisDates.length - 1]} · ${rows.length} sessions`
    : `${curveName}`;
  const toggleSx = { px: 1, py: 0.25, fontSize: "0.7rem" } as const;

  return (
    <BaseChart
      title="Yield & spread (收益率 · 利差)"
      subtitle={subtitle}
      aiAsk={spec}
      loading={loading}
      error={error}
      option={yieldOption}
      emptyText="No yield-curve rows for this curve"
      height={360}
      onReady={zoom.chartOnReady(0)}
      onEvents={yieldEvents}
      footer={
        <Box sx={{ mt: 0.75 }}>
          <Box sx={{ display: "flex", alignItems: "baseline", gap: 1, flexWrap: "wrap", mb: 0.25 }}>
            <Typography variant="caption" sx={{ fontWeight: 700, fontSize: "0.8rem" }}>
              Spread
            </Typography>
            <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.75rem" }}>
              {spreadNote} · bp
            </Typography>
          </Box>
          <BaseChart
            variant="bare"
            height={200}
            option={spreadOption}
            loading={loading}
            error={error}
            emptyText="No spread rows for this curve at this tenor"
            onReady={zoom.chartOnReady(1)}
            onEvents={spreadEvents}
          />
        </Box>
      }
    >
      <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap", mb: 0.5 }}>
        <ToggleButtonGroup
          size="small"
          exclusive
          value={tenor}
          onChange={(_, v: string | null) => { if (v) setPicked(v); }}
          title="Standard tenor (标准期限) the curve publishes"
        >
          {tenors.map((t) => (
            <ToggleButton key={t} value={t} sx={toggleSx}>
              {t.toUpperCase()}
            </ToggleButton>
          ))}
        </ToggleButtonGroup>
      </Box>
    </BaseChart>
  );
}
