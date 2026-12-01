/**
 * StockBondSeesawChart — ONE index's stock-bond see-saw panel
 * (股债跷跷板): its close against the picked tenor's CGB yield, the
 * rolling correlation / beta per tenor, and the calendar-year view, plus
 * the page's freshness test and on-demand build button in the card header.
 *
 * The page's nav is scoped to the broad-market flagship indices
 * (./navScope); the nightly run builds the see-saw for every index, so a
 * pick not built yet — or one lagging its close source — leaves the
 * panel with no rows, or a
 * series that ends before the latest date the index's close could build
 * (source_last_date), and offers the build button (AnalysisRunButton →
 * python -m analysis.debt_analytics --sec-type index --code <code>).
 * An up-to-date index shows no button — and neither does an index with no
 * close on record: that run has nothing to build (stated in the empty text).
 */
import { useCallback, useMemo, useState } from "react";
import { Box, Stack, ToggleButton, ToggleButtonGroup, Typography } from "@mui/material";
import ChartCard from "@/shared/components/ChartCard";
import AnalysisRunButton from "@/components/AnalysisRunButton";
import { useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import { stripZoomSlider } from "@/shared/charts/dataZoom";
import {
  fetchDebtStockBondSeesaw,
  invalidateCacheForPrefix,
} from "@/lib/api-client";
import type { AiAskInstrument } from "@/shared/ai-ask";
import type { DebtSeesawTenor, DebtStockBondSeesawRow } from "@shared/types";
import { SEESAW_TENOR_SERIES } from "@/theme/chart-palette";
import {
  buildSeesawPriceOption,
  buildSeesawRollingOption,
  buildSeesawYearOption,
} from "./chartOption/stockBondSeesawOption";
import DebtSubChart from "./DebtSubChart";
import {
  DEBT_ANALYTICS_API_PREFIX,
  SEESAW_METRICS,
  SEESAW_WINDOWS,
  fmtCorr,
  seesawColumn,
  seesawCumulativeColumn,
  type SeesawMetric,
  type SeesawWindow,
} from "./constants";
import { useDebtDocSpec } from "./specs";
import { useChartSync } from "./useChartSync";

// Identity-stable memo input (a fresh [] per render dirties the memos).
const NO_ROWS: DebtStockBondSeesawRow[] = [];
const toggleSx = { px: 1, py: 0.25, fontSize: "0.7rem" } as const;

interface Props {
  code: string;
  /** Display name from the nav trees (undefined for a code outside them
   *  — the series response's name then fills in). */
  name: string | undefined;
  /** Bumped by the page shell's Refresh — refetches on the same cycle. */
  refreshKey: number;
}

export default function StockBondSeesawChart({ code, name, refreshKey }: Props) {
  const themeMode = useChartThemeMode();
  const { data, loading, error: loadError, refresh } = useChartData(
    () => fetchDebtStockBondSeesaw(code),
    [code, refreshKey],
  );
  const [tenor, setTenor] = useState<DebtSeesawTenor>("10y");
  const [rollWindow, setRollWindow] = useState<SeesawWindow>(60);
  const [metric, setMetric] = useState<SeesawMetric>("corr");

  const rows = useMemo(() => data?.rows ?? NO_ROWS, [data]);
  const axisDates = useMemo(() => rows.map((r) => r.date), [rows]);
  const priceOption = useMemo(
    () => (axisDates.length > 0
      ? buildSeesawPriceOption(axisDates, rows, tenor, themeMode)
      : null),
    [axisDates, rows, tenor, themeMode],
  );
  const rollingOption = useMemo(
    () => (axisDates.length > 0
      ? stripZoomSlider(
        buildSeesawRollingOption(axisDates, rows, rollWindow, metric, themeMode))
      : null),
    [axisDates, rows, rollWindow, metric, themeMode],
  );
  const yearOption = useMemo(
    () => (rows.length > 0 ? buildSeesawYearOption(rows, tenor, themeMode) : null),
    [rows, tenor, themeMode],
  );
  // The two time charts share the slider window + the hover crosshair;
  // the calendar-year bar chart has no time axis and stays outside.
  const { chartOnReady, chartEvents } = useChartSync(2);

  const apiName = data?.name || "";
  const codeName = name ?? (apiName || code);

  // ---- Freshness test, on the LAST SUCCESSFUL fetch (stale rows stay on
  // screen during a refetch, so the button neither flickers nor unmounts
  // mid-run): not built = no rows; not up to date = the series ends
  // before the latest date the index's close source could build.
  const empty = data != null && data.rows.length === 0;
  const stale = data != null && data.rows.length > 0
    && data.source_last_date != null
    && (data.last_date ?? "") < data.source_last_date;
  const noSource = data != null && data.source_last_date == null;
  const showRun = empty ? !noSource : stale;

  const onRunCompleted = useCallback(() => {
    invalidateCacheForPrefix(DEBT_ANALYTICS_API_PREFIX);
    refresh();
  }, [refresh]);

  const tenorMeta = SEESAW_TENOR_SERIES.find((s) => s.tenor === tenor);
  const tenorLabel = tenorMeta?.label ?? tenor;
  const metricMeta = SEESAW_METRICS.find((m) => m.id === metric);
  const metricLabel = metricMeta?.label ?? metric;

  // The headline reading off the LAST row (stored values, nothing derived):
  // the rolling corr at the picked window, this year's, and since the start.
  const last = rows.length > 0 ? rows[rows.length - 1] : null;
  const reading = last == null
    ? ""
    : [
      `${rollWindow}-session ${fmtCorr(last[seesawColumn("corr", tenor, rollWindow)])}`,
      `YTD ${fmtCorr(last[seesawCumulativeColumn("ytd_corr", tenor)])}`,
      `since ${axisDates[0].slice(0, 4)} ${fmtCorr(last[seesawCumulativeColumn("exp_corr", tenor)])}`,
    ].join(" · ");

  const instruments = useMemo<AiAskInstrument[]>(
    () => [{ code, name: codeName, assetClass: "index" }],
    [code, codeName],
  );
  const askState = useMemo(
    () => ({
      index: `${codeName} (${code})`,
      tenor: tenorLabel,
      window: `${rollWindow} sessions`,
      metric: metricLabel,
    }),
    [codeName, code, tenorLabel, rollWindow, metricLabel],
  );
  const spec = useDebtDocSpec("ui.debt.stock-bond-seesaw", instruments, askState);

  const error = loadError
    ? `Failed to load stock-bond see-saw: ${loadError}`
    : null;
  const emptyText = noSource
    ? `No index close on record for ${codeName} — nothing to build (the see-saw needs a stats.index_basic_stats row)`
    : "No see-saw rows yet — click Build to compute this index on demand";

  // The one-line freshness reading in the card header.
  const freshness: string = data == null
    ? ""
    : empty
      ? (noSource
        ? "no index close on record"
        : `no rows yet · close source through ${data.source_last_date}`)
      : `last row ${data.last_date} · close source ${data.source_last_date ?? "—"}`
        + (stale ? " · behind source" : " · up to date");

  const askTitle = "Debt — Stock-bond see-saw";
  const askSubtitle = `${codeName} (${code}) · index return vs CGB yield change · ${tenorLabel} / ${rollWindow}-session / ${metricLabel}`;

  return (
    <ChartCard
      title="Stock-bond see-saw (股债跷跷板)"
      subtitle={axisDates.length > 0
        ? `${codeName} (${code}) · ${axisDates[0]} → ${axisDates[axisDates.length - 1]} · ${rows.length} daily rows${reading ? ` · ${tenorLabel} corr: ${reading}` : ""}`
        : `${codeName} (${code})`}
      action={(
        <>
          {freshness && (
            <Typography
              variant="caption"
              color={showRun ? "warning.main" : "text.secondary"}
              sx={{ fontSize: "0.72rem" }}
            >
              {freshness}
            </Typography>
          )}
          {showRun && (
            <AnalysisRunButton
              module="debt_analytics"
              secType="index"
              code={code}
              hasData={!empty}
              stale={stale}
              onCompleted={onRunCompleted}
            />
          )}
        </>
      )}
    >
      <Stack divider={<Box sx={{ height: 1, bgcolor: "divider" }} />} spacing={1.5}>
        <DebtSubChart
          caption="Index vs CGB yield"
          note={`${tenorLabel} CGB yield on the right axis · time slider here`}
          option={priceOption}
          loading={loading}
          error={error}
          emptyText={emptyText}
          height={300}
          aiAskTitle={askTitle}
          aiAskSubtitle={`${askSubtitle} · close vs ${tenorLabel} yield`}
          aiAskSpec={spec}
          extraOptions={[rollingOption, yearOption]}
          controls={(
            <ToggleButtonGroup
              exclusive
              size="small"
              value={tenor}
              onChange={(_, v: DebtSeesawTenor | null) => { if (v) setTenor(v); }}
            >
              {SEESAW_TENOR_SERIES.map((s) => (
                <ToggleButton key={s.tenor} value={s.tenor} sx={toggleSx}>
                  {s.label}
                </ToggleButton>
              ))}
            </ToggleButtonGroup>
          )}
          onReady={chartOnReady(0)}
          onEvents={chartEvents[0]}
        />
        <DebtSubChart
          caption="Rolling see-saw"
          note={`${metricMeta?.note ?? ""} · trailing ${rollWindow} sessions · above 0 = see-saw (stocks up → yields up), below 0 = stocks & bonds up together`}
          option={rollingOption}
          loading={loading}
          error={error}
          emptyText={emptyText}
          height={260}
          aiAskTitle={askTitle}
          aiAskSubtitle={`${askSubtitle} · rolling ${metricLabel} per tenor`}
          aiAskSpec={spec}
          extraOptions={[priceOption, yearOption]}
          controls={(
            <>
              <ToggleButtonGroup
                exclusive
                size="small"
                value={metric}
                onChange={(_, v: SeesawMetric | null) => { if (v) setMetric(v); }}
              >
                {SEESAW_METRICS.map((m) => (
                  <ToggleButton key={m.id} value={m.id} sx={toggleSx}>
                    {m.label}
                  </ToggleButton>
                ))}
              </ToggleButtonGroup>
              <ToggleButtonGroup
                exclusive
                size="small"
                value={rollWindow}
                onChange={(_, v: SeesawWindow | null) => { if (v) setRollWindow(v); }}
              >
                {SEESAW_WINDOWS.map((w) => (
                  <ToggleButton key={w} value={w} sx={toggleSx}>
                    {w}
                  </ToggleButton>
                ))}
              </ToggleButtonGroup>
            </>
          )}
          onReady={chartOnReady(1)}
          onEvents={chartEvents[1]}
        />
        <DebtSubChart
          caption="Calendar-year see-saw"
          note={`${tenorLabel} — each year's correlation of the index return with the yield change (the last year to date), the dashed line the expanding correlation since the index's first row`}
          option={yearOption}
          loading={loading}
          error={error}
          emptyText={emptyText}
          height={220}
          aiAskTitle={askTitle}
          aiAskSubtitle={`${askSubtitle} · calendar-year + expanding correlation`}
          aiAskSpec={spec}
          extraOptions={[priceOption, rollingOption]}
        />
      </Stack>
    </ChartCard>
  );
}
