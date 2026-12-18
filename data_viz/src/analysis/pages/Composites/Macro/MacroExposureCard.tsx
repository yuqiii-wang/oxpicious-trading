/**
 * MacroExposureCard — WHO carries the US night across the CN market
 * (外盘暴露面): every index of the table at its latest 5y-window
 * pass-through — the corr of the overnight S&P 500 move with its OPEN gap
 * against the corr with its close-to-close return (the broad-market
 * indices apart, the picked index ringed) — and, per size band of the
 * night, how far its direction carried across indices (opened with it /
 * closed with it / the session went the other way).
 *
 * Market-level views over analysis.macro_overnight_passthrough: no pick
 * is needed, but the picked index is highlighted when there is one. Every
 * value is the stored one — nothing is derived here.
 */
import { useMemo } from "react";
import { Box, Stack } from "@mui/material";
import ChartCard from "@/shared/components/ChartCard";
import { useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import { fetchMacroCrossSection, fetchMacroMarketBreadth } from "@/lib/api-client";
import { buildBreadthOption } from "./chartOption/breadthOption";
import { buildExposureOption } from "./chartOption/exposureOption";
import AnalysisSubChart from "../../shared/AnalysisSubChart";

interface Props {
  /** Bumped by the page shell's Refresh — refetches on the same cycle. */
  refreshKey: number;
  /** The picked index of the per-index card (null = none) — ringed. */
  pickedCode: string | null;
}

export default function MacroExposureCard({ refreshKey, pickedCode }: Props) {
  const themeMode = useChartThemeMode();
  const { data, loading, error: loadError } = useChartData(
    fetchMacroCrossSection,
    [refreshKey],
  );
  const { data: breadthData, loading: breadthLoading, error: breadthLoadError } =
    useChartData(fetchMacroMarketBreadth, [refreshKey]);

  const rows = useMemo(() => data?.rows ?? [], [data]);
  const breadth = useMemo(() => breadthData?.rows ?? [], [breadthData]);
  const exposureOption = useMemo(
    () => (rows.length > 0 ? buildExposureOption(rows, pickedCode, themeMode) : null),
    [rows, pickedCode, themeMode],
  );
  const breadthOption = useMemo(
    () => (breadth.some((b) => b.n_days > 0) ? buildBreadthOption(breadth, themeMode) : null),
    [breadth, themeMode],
  );

  const dates = rows.map((r) => r.date).sort();
  const broad = rows.filter((r) => r.is_broad_market).length;
  const picked = rows.find((r) => r.code === pickedCode) ?? null;
  const error = loadError
    ? `Failed to load the cross-index exposure: ${loadError}`
    : null;
  const breadthError = breadthLoadError
    ? `Failed to load the market breadth: ${breadthLoadError}`
    : null;
  const emptyText = "No index with a US / global night on record yet — the nightly analysis.macro_analytics run builds them";
  const askTitle = "Macro — Who carries the US night";

  return (
    <ChartCard
      title="Who carries the US night (外盘暴露面)"
      subtitle={rows.length > 0
        ? `${rows.length} indices · 5y window through ${dates[0]} → ${dates[dates.length - 1]} · ${broad} broad-market${picked ? ` · ${picked.name ?? picked.code} (${picked.code}) ringed` : ""} — the typical index prices most of the S&P 500 night at its open and keeps a fraction of it at the close; a HK-linked index carries more, an inverse one mirrors its underlying, a bond index none`
        : "every index's 5y-window pass-through of the overnight S&P 500 move — the open gap against the close"}
    >
      <Stack divider={<Box sx={{ height: 1, bgcolor: "divider" }} />} spacing={1.5}>
        <AnalysisSubChart
          caption="Every index's exposure — the open gap against the close"
          note="x: the corr of the overnight S&P 500 move with the index's open gap · y: with its close-to-close return — each index's expanding value at its latest row · blue: the broad-market indices, the ring: the picked index · right of the pack = more of the night carried, higher = more of it kept"
          option={exposureOption}
          loading={loading}
          error={error}
          emptyText={emptyText}
          height={340}
          aiAskTitle={askTitle}
          aiAskSubtitle="every index's exposure — open-gap corr vs close corr"
          aiAskSpec={null}
          extraOptions={[breadthOption]}
        />
        <AnalysisSubChart
          caption="How far the night carries across the market"
          note="per size band of the overnight S&P 500 move: the share of indices that OPENED in the night's direction, the share that CLOSED in it (a down night's 'with' is down), and the share whose session (open → close) went the other way — the first two bars' gap is the session's fading"
          option={breadthOption}
          loading={breadthLoading}
          error={breadthError}
          emptyText={emptyText}
          height={250}
          aiAskTitle={askTitle}
          aiAskSubtitle="market breadth per S&P 500 overnight size band"
          aiAskSpec={null}
          extraOptions={[exposureOption]}
        />
      </Stack>
    </ChartCard>
  );
}
