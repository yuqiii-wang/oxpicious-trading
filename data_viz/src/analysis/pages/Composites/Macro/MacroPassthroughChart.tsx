/**
 * MacroPassthroughChart — ONE index's overnight pass-through panel
 * (隔夜外盘传导), laid out along the TRANSMISSION CHAIN of the 2026-12-05
 * impact study (the guide's section 8): the US / global night reaches a CN
 * index through the OPEN, the session gives part of it back, a fraction
 * survives into the close — and (for 000001) nothing carries into the
 * next day.
 *
 *   MacroChainStrip    the chain's four links as tiles: OPEN → SESSION →
 *                      CLOSE → NEXT DAY, each link's corr / slope off the
 *                      chain view
 *   channels           WHICH channel carries it — each overnight driver's
 *                      corr with the open gap against its corr with the
 *                      close, the open link's sign stability in the label
 *   overnight          the nightly evidence over time: the overnight
 *                      S&P 500 move against the index's open gap (the only
 *                      chart that keeps the commonDataZoom time slider)
 *   rolling / year     the pass-through correlation, rolling (incl. the 5y cap window) /
 *                      calendar-year
 *   states             WHEN the US night passes through — the correlations
 *                      inside each CN-side state known at the open
 *   bands              HOW MUCH per size band of the night: the open gap →
 *                      session → close waterfall and the next day
 *
 * Every value is a stored one (analysis.macro_overnight_passthrough and
 * the views over it, built by analysis.macro_analytics): a pick not built
 * yet — or one lagging its bar source — leaves the panel with no rows, or
 * a series that ends before the latest date the index's bars could build
 * (source_last_date), and offers the build button (AnalysisRunButton →
 * python -m analysis.macro_analytics --sec-type index --code <code>).
 * An up-to-date index shows no button — and neither does an index with no
 * real-open bar on record: that run has nothing to build (stated in the
 * empty text).
 */
import { useCallback, useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import {
  Box,
  Stack,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from "@mui/material";
import ChartCard from "@/shared/components/ChartCard";
import AnalysisRunButton from "@/components/AnalysisRunButton";
import { useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import { stripZoomSlider } from "@/shared/charts/dataZoom";
import {
  fetchMacroChannelExposure,
  fetchMacroOvernightBuckets,
  fetchMacroOvernightPassthrough,
  fetchMacroStateDependence,
  fetchMacroTransmissionChain,
  invalidateCacheForPrefix,
} from "@/lib/api-client";
import type {
  MacroChannelExposure,
  MacroOvernightBucket,
  MacroOvernightPassthroughRow,
  MacroStateRow,
} from "@shared/types";
import { buildBandsOption } from "./chartOption/bandsOption";
import { buildChannelsOption } from "./chartOption/channelsOption";
import {
  buildOvernightOption,
  buildRollingOption,
  buildYearOption,
} from "./chartOption/passthroughOption";
import { buildStatesOption } from "./chartOption/statesOption";
import {
  MACRO_ANALYTICS_API_PREFIX,
  PASSTHROUGH_RESPONSES,
  PASSTHROUGH_WINDOWS,
  fmtCorr,
  passthroughYtdColumn,
  type PassthroughResponse,
  type PassthroughWindow,
} from "./constants";
import AnalysisSubChart from "../../shared/AnalysisSubChart";
import { useChartSync } from "../../shared/useChartSync";
import MacroChainStrip from "./MacroChainStrip";

// Identity-stable memo inputs (a fresh [] per render dirties the memos).
const NO_ROWS: MacroOvernightPassthroughRow[] = [];
const NO_BUCKETS: MacroOvernightBucket[] = [];
const NO_CHANNELS: MacroChannelExposure[] = [];
const NO_STATES: MacroStateRow[] = [];
const toggleSx = { px: 1, py: 0.25, fontSize: "0.7rem" } as const;

interface Props {
  code: string;
  /** Display name from the nav trees (undefined for a code outside them
   *  — the series response's name then fills in). */
  name: string | undefined;
  /** Bumped by the page shell's Refresh — refetches on the same cycle. */
  refreshKey: number;
}

export default function MacroPassthroughChart({ code, name, refreshKey }: Props) {
  const themeMode = useChartThemeMode();
  const { data, loading, error: loadError, refresh } = useChartData(
    () => fetchMacroOvernightPassthrough(code),
    [code, refreshKey],
  );
  const {
    data: bucketData,
    loading: bucketsLoading,
    error: bucketsError,
    refresh: refreshBuckets,
  } = useChartData(() => fetchMacroOvernightBuckets(code), [code, refreshKey]);
  const {
    data: chainData,
    error: chainLoadError,
    refresh: refreshChain,
  } = useChartData(() => fetchMacroTransmissionChain(code), [code, refreshKey]);
  const {
    data: channelData,
    loading: channelsLoading,
    error: channelsLoadError,
    refresh: refreshChannels,
  } = useChartData(() => fetchMacroChannelExposure(code), [code, refreshKey]);
  const {
    data: stateData,
    loading: statesLoading,
    error: statesLoadError,
    refresh: refreshStates,
  } = useChartData(() => fetchMacroStateDependence(code), [code, refreshKey]);
  const [response, setResponse] = useState<PassthroughResponse>("gap");
  const [rollWindow, setRollWindow] = useState<PassthroughWindow>(250);

  const rows = useMemo(() => data?.rows ?? NO_ROWS, [data]);
  const buckets = useMemo(() => bucketData?.buckets ?? NO_BUCKETS, [bucketData]);
  const channels = useMemo(() => channelData?.channels ?? NO_CHANNELS, [channelData]);
  const states = useMemo(() => stateData?.rows ?? NO_STATES, [stateData]);
  const chain = chainData?.chain ?? null;
  const axisDates = useMemo(() => rows.map((r) => r.date), [rows]);
  const last = rows.length > 0 ? rows[rows.length - 1] : null;
  const channelsOption = useMemo(
    () => (channels.length > 0 ? buildChannelsOption(channels, themeMode) : null),
    [channels, themeMode],
  );
  const overnightOption = useMemo(
    () => (axisDates.length > 0 ? buildOvernightOption(axisDates, rows, themeMode) : null),
    [axisDates, rows, themeMode],
  );
  const rollingOption = useMemo(
    () => (axisDates.length > 0
      ? stripZoomSlider(
        buildRollingOption(axisDates, rows, response, rollWindow, themeMode))
      : null),
    [axisDates, rows, response, rollWindow, themeMode],
  );
  const yearOption = useMemo(
    () => (rows.length > 0 ? buildYearOption(rows, themeMode) : null),
    [rows, themeMode],
  );
  const statesOption = useMemo(
    () => (states.length > 0 ? buildStatesOption(states, themeMode) : null),
    [states, themeMode],
  );
  const bandsOption = useMemo(
    () => (buckets.some((b) => b.n_sessions > 0) ? buildBandsOption(buckets, themeMode) : null),
    [buckets, themeMode],
  );
  // The two time charts share the slider window + the hover crosshair;
  // the static bar charts have no time axis and stay outside.
  const { chartOnReady, chartEvents } = useChartSync(2);

  const apiName = data?.name || "";
  const codeName = name ?? (apiName || code);

  // ---- Freshness test, on the LAST SUCCESSFUL fetch (the debt see-saw's
  // contract): not built = no rows; not up to date = the series ends
  // before the latest date the index's bars could build.
  const empty = data != null && data.rows.length === 0;
  const stale = data != null && data.rows.length > 0
    && data.source_last_date != null
    && (data.last_date ?? "") < data.source_last_date;
  const noSource = data != null && data.source_last_date == null;
  const showRun = empty ? !noSource : stale;

  // An on-demand build refills every reader of the card, not only the
  // daily series.
  const onRunCompleted = useCallback(() => {
    invalidateCacheForPrefix(MACRO_ANALYTICS_API_PREFIX);
    refresh();
    refreshBuckets();
    refreshChain();
    refreshChannels();
    refreshStates();
  }, [refresh, refreshBuckets, refreshChain, refreshChannels, refreshStates]);

  const responseMeta = PASSTHROUGH_RESPONSES.find((r) => r.id === response)
    ?? PASSTHROUGH_RESPONSES[0];

  // The headline reading off the LAST row (stored values, nothing derived).
  const reading = last == null
    ? ""
    : [
      `250-row gap ${fmtCorr(last.corr_gap_250)}`,
      `day ${fmtCorr(last.corr_close_250)}`,
      `since ${axisDates[0].slice(0, 4)} ${fmtCorr(last.corr_gap_1260)}`,
      `2s10s lead ${fmtCorr(last.lead_corr_250)}`,
    ].join(" · ");

  const error = loadError
    ? `Failed to load the overnight pass-through: ${loadError}`
    : null;
  const chainError = chainLoadError
    ? `Failed to load the transmission chain: ${chainLoadError}`
    : null;
  const channelsError = channelsLoadError
    ? `Failed to load the channel exposure: ${channelsLoadError}`
    : null;
  const statesError = statesLoadError
    ? `Failed to load the state dependence: ${statesLoadError}`
    : null;
  const emptyText = noSource
    ? `No bar with a real open on record for ${codeName} — nothing to build (the pass-through needs a real stats.index_basic_stats open)`
    : "No pass-through rows yet — click Build to compute this index on demand";
  // The chain views read the sessions with a US night: an index built but
  // without one has nothing for them to say.
  const logicEmpty = rows.length > 0
    ? "No session with a US / global night on record for this index yet"
    : emptyText;

  // The one-line freshness reading in the card header.
  const freshness: string = data == null
    ? ""
    : empty
      ? (noSource
        ? "no real-open bar on record"
        : `no rows yet · bar source through ${data.source_last_date}`)
      : `last row ${data.last_date} · bar source ${data.source_last_date ?? "—"}`
        + (stale ? " · behind source" : " · up to date");

  const askTitle = "Macro — Overnight pass-through";
  const askSubtitle = (what: string) => `${codeName} (${code}) · ${what}`;
  // Every sub chart hands its siblings' options to the AI Ask plot info.
  const siblings = (own: EChartsOption | null) => [
    channelsOption, overnightOption, rollingOption, yearOption, statesOption, bandsOption,
  ].filter((o) => o !== own);

  return (
    <ChartCard
      title="Overnight pass-through (隔夜外盘传导)"
      subtitle={axisDates.length > 0
        ? `${codeName} (${code}) · ${axisDates[0]} → ${axisDates[axisDates.length - 1]} · ${rows.length} daily rows${reading ? ` · ${reading}` : ""}`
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
              module="macro_analytics"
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
        {chain != null && <MacroChainStrip chain={chain} name={codeName} />}
        {chainError && (
          <Typography variant="caption" color="error" sx={{ fontSize: "0.75rem" }}>
            {chainError}
          </Typography>
        )}
        <AnalysisSubChart
          caption="Which channel carries it — the open against the close"
          note="each US / global overnight move's corr with the index's open gap, its own link with the gap beyond the S&P 500 (the pale bar: what is left once the S&P 500 night is partialed out), and its corr with the close-to-close return, since the index's first row · the row label: the own link and in how many half-years it tested significant at the right sign — a channel keeps a significant link nearly everywhere, an episode in a few"
          option={channelsOption}
          loading={loading || channelsLoading}
          error={error ?? channelsError}
          emptyText={logicEmpty}
          height={250}
          aiAskTitle={askTitle}
          aiAskSubtitle={askSubtitle("which channel carries it — open vs close")}
          aiAskSpec={null}
          extraOptions={siblings(channelsOption)}
        />
        <AnalysisSubChart
          caption="Overnight S&P 500 vs the CN open"
          note="bars: the S&P 500 sessions labelled in [prev bar date, date) — the information known at the CN open (log %; null over a US holiday) · line: the open gap · time slider here"
          option={overnightOption}
          loading={loading}
          error={error}
          emptyText={emptyText}
          height={280}
          aiAskTitle={askTitle}
          aiAskSubtitle={askSubtitle("overnight S&P 500 vs open gap")}
          aiAskSpec={null}
          extraOptions={siblings(overnightOption)}
          onReady={chartOnReady(0)}
          onEvents={chartEvents[0]}
        />
        <AnalysisSubChart
          caption="Pass-through correlation"
          note={`${responseMeta.note} · the solid line trails ${response === "lead" ? "250" : rollWindow} rows, the dashed line expands since the first row${passthroughYtdColumn(response) ? ", the dotted line is the calendar year" : ""}`}
          option={rollingOption}
          loading={loading}
          error={error}
          emptyText={emptyText}
          height={240}
          aiAskTitle={askTitle}
          aiAskSubtitle={askSubtitle(`rolling pass-through correlation · ${responseMeta.label}`)}
          aiAskSpec={null}
          extraOptions={siblings(rollingOption)}
          controls={(
            <>
              <ToggleButtonGroup
                exclusive
                size="small"
                value={response}
                onChange={(_, v: PassthroughResponse | null) => { if (v) setResponse(v); }}
              >
                {PASSTHROUGH_RESPONSES.map((r) => (
                  <ToggleButton key={r.id} value={r.id} sx={toggleSx}>
                    {r.label}
                  </ToggleButton>
                ))}
              </ToggleButtonGroup>
              {response !== "lead" && (
                <ToggleButtonGroup
                  exclusive
                  size="small"
                  value={rollWindow}
                  onChange={(_, v: PassthroughWindow | null) => { if (v) setRollWindow(v); }}
                >
                  {PASSTHROUGH_WINDOWS.map((w) => (
                    <ToggleButton key={w} value={w} sx={toggleSx}>
                      {w}
                    </ToggleButton>
                  ))}
                </ToggleButtonGroup>
              )}
            </>
          )}
          onReady={chartOnReady(1)}
          onEvents={chartEvents[1]}
        />
        <AnalysisSubChart
          caption="Calendar-year pass-through"
          note="each year's corr of the overnight S&P 500 move with the open gap and the day return (the last year to date), the dashed line the expanding day-return corr since the index's first row"
          option={yearOption}
          loading={loading}
          error={error}
          emptyText={emptyText}
          height={210}
          aiAskTitle={askTitle}
          aiAskSubtitle={askSubtitle("calendar-year + 5y-window pass-through")}
          aiAskSpec={null}
          extraOptions={siblings(yearOption)}
        />
        <AnalysisSubChart
          caption="When the US night passes through — the CN-side state"
          note="the corr of the overnight S&P 500 move with the open gap / the close inside each state known at the CN open: the trend (previous close vs its 20-session mean), the 20-session run, the turnover of the previous session against its 20-session mean, the 20-session volatility tercile"
          option={statesOption}
          loading={loading || statesLoading}
          error={error ?? statesError}
          emptyText={logicEmpty}
          height={300}
          aiAskTitle={askTitle}
          aiAskSubtitle={askSubtitle("state dependence of the pass-through")}
          aiAskSpec={null}
          extraOptions={siblings(statesOption)}
        />
        <AnalysisSubChart
          caption="After a US night — open gap → session → close → next day"
          note="per size band of the overnight S&P 500 move: the mean open gap (from zero to the bar's end), the session from there to the mean close-to-close return (gap + session = close), the share of up closes (dashed, right axis) and the NEXT day's mean return (diamond — the carry-over test) over the whole history (bands under 10 sessions read no stats)"
          option={bandsOption}
          loading={loading || bucketsLoading}
          error={error ?? (bucketsError
            ? `Failed to load the overnight bands: ${bucketsError}`
            : null)}
          emptyText={logicEmpty}
          height={260}
          aiAskTitle={askTitle}
          aiAskSubtitle={askSubtitle("S&P 500 overnight size bands — open gap → session → close → next day")}
          aiAskSpec={null}
          extraOptions={siblings(bandsOption)}
        />
      </Stack>
    </ChartCard>
  );
}
