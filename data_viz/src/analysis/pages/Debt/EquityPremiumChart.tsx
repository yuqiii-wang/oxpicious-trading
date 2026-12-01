/**
 * EquityPremiumChart — ONE index's equity-bond premium chart (股债性价比):
 * its earnings yield minus the 10Y CGB yield inside the rolling 3-year
 * channel, the two legs on a right axis, plus the page's freshness test
 * and on-demand build button in the panel controls.
 *
 * The page's nav is scoped to the broad-market flagship indices
 * (./navScope). The nightly run builds the premium for every index; a
 * pick not built yet — or one lagging its PE source — leaves the chart
 * with no rows, or a
 * series that ends before the latest date the index's PE could build
 * (source_last_date), and offers the build button (AnalysisRunButton →
 * python -m analysis.debt_analytics --sec-type index --code <code>).
 * An up-to-date index shows no button — and neither does an index with no
 * PE on record: that run has nothing to build (stated in the empty text).
 */
import { useCallback, useMemo } from "react";
import { Typography } from "@mui/material";
import ChartCard from "@/shared/components/ChartCard";
import AnalysisRunButton from "@/components/AnalysisRunButton";
import { useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import {
  fetchDebtEquityPremium,
  invalidateCacheForPrefix,
} from "@/lib/api-client";
import type { AiAskInstrument } from "@/shared/ai-ask";
import type { DebtEquityPremiumRow } from "@shared/types";
import { buildEquityPremiumOption } from "./chartOption/equityPremiumOption";
import DebtSubChart from "./DebtSubChart";
import { DEBT_ANALYTICS_API_PREFIX } from "./constants";
import { useDebtDocSpec } from "./specs";

// Identity-stable memo input (a fresh [] per render dirties the memos).
const NO_ROWS: DebtEquityPremiumRow[] = [];

interface Props {
  code: string;
  /** Display name from the nav trees (undefined for a code outside them
   *  — the series response's name then fills in). */
  name: string | undefined;
  /** Bumped by the page shell's Refresh — refetches on the same cycle. */
  refreshKey: number;
}

export default function EquityPremiumChart({ code, name, refreshKey }: Props) {
  const themeMode = useChartThemeMode();
  const { data, loading, error: loadError, refresh } = useChartData(
    () => fetchDebtEquityPremium(code),
    [code, refreshKey],
  );
  const rows = useMemo(() => data?.rows ?? NO_ROWS, [data]);
  const axisDates = useMemo(() => rows.map((r) => r.date), [rows]);
  const option = useMemo(
    () => (axisDates.length > 0
      ? buildEquityPremiumOption(axisDates, rows, themeMode)
      : null),
    [axisDates, rows, themeMode],
  );

  const apiName = data?.name || "";
  const codeName = name ?? (apiName || code);

  // ---- Freshness test, on the LAST SUCCESSFUL fetch (stale rows stay on
  // screen during a refetch, so the button neither flickers nor unmounts
  // mid-run): not built = no rows; not up to date = the series ends
  // before the latest date the index's PE source could build.
  const empty = data != null && data.rows.length === 0;
  const stale = data != null && data.rows.length > 0
    && data.source_last_date != null
    && (data.last_date ?? "") < data.source_last_date;
  const noSource = data != null && data.source_last_date == null;
  // The build button only where a run can produce something: not built
  // (rows missing while the PE source has them) or behind that source.
  // With no index PE on record the run is a no-op by construction — the
  // caption and the empty text say so instead of offering a dead button.
  const showRun = empty ? !noSource : stale;

  const onRunCompleted = useCallback(() => {
    invalidateCacheForPrefix(DEBT_ANALYTICS_API_PREFIX);
    refresh();
  }, [refresh]);

  const instruments = useMemo<AiAskInstrument[]>(
    () => [{ code, name: codeName, assetClass: "index" }],
    [code, codeName],
  );
  const askState = useMemo(
    () => ({ index: `${codeName} (${code})` }),
    [codeName, code],
  );
  const spec = useDebtDocSpec("ui.debt.equity-premium", instruments, askState);

  const error = loadError
    ? `Failed to load equity premium: ${loadError}`
    : null;
  const emptyText = noSource
    ? `No index PE on record for ${codeName} — nothing to build (the premium needs an analysis.pe row)`
    : "No equity-premium rows yet — click Build to compute this index on demand";

  // The one-line freshness reading beside the chart caption.
  const freshness: string = data == null
    ? ""
    : empty
      ? (noSource
          ? "no index PE on record"
          : `no rows yet · PE source through ${data.source_last_date}`)
      : `last row ${data.last_date} · PE source ${data.source_last_date ?? "—"}`
        + (stale ? " · behind source" : " · up to date");

  return (
    <ChartCard
      title="Equity-bond premium (股债性价比)"
      subtitle={axisDates.length > 0
        ? `${codeName} (${code}) · ${axisDates[0]} → ${axisDates[axisDates.length - 1]} · ${rows.length} daily rows`
        : `${codeName} (${code})`}
    >
      <DebtSubChart
        caption="ERP (earnings yield − 10Y CGB yield)"
        note="inside its rolling 3Y channel (mean ± 1σ / 2σ) · right axis: the two legs (%) · time slider here"
        option={option}
        loading={loading}
        error={error}
        emptyText={emptyText}
        height={380}
        aiAskTitle="Debt — Equity-bond premium"
        aiAskSubtitle={`${codeName} (${code}) · earnings yield − 10Y CGB · rolling 3Y channel`}
        aiAskSpec={spec}
        controls={(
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
      />
    </ChartCard>
  );
}
