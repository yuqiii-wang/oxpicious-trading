/**
 * Live Data — Options page.
 *
 * Intraday OI-weighted moneyness skewness for option underlyings: the
 * dataviz Open Interests tab's "Underlying Price & OI-wtd Moneyness Skew
 * Over Time" chart with the x-axis switched from daily dates to 5-min
 * bars. Venue toggle (SZSE/SSE/CFFEX) + underlying picker + date selector
 * + refresh, with a 5-min auto-refresh during trading hours while the
 * latest date is on screen (Market Movements pattern). The series itself
 * is computed server-side — /api/live-options spawns
 * python -m live.options_intraday_skewness on demand when missing/stale;
 * the page polls the run status so the indicator survives page refreshes.
 *
 * "Build Yday Ref" button (Market Movements pattern): when the estimator's
 * prev-trading-day OI snapshot is missing/stale (nightly build failed, or
 * the SSE streamer died mid-session so the day has no final EOD), the
 * on-demand compute has no universe to work with and the chart stays empty.
 * The button runs the ref chain — refresh contract listing → builds.options
 * --date <snapshot_date> (non-final quote files accepted for the forced
 * date) → recompute the series — deduped by process-id-tag, with the
 * spinner state restored after a page refresh via the chain-tag status
 * poll (POST /api/live-options/run + GET /api/live-options/run/status).
 */
import { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Box,
  Button,
  CircularProgress,
  Typography,
} from "@mui/material";
import { DateSelector } from "@/shared/components/date-selector";
import {
  SecNavShell,
  useSecNav,
  createOptionsThemesSource,
  type SecNavThemesSource,
} from "@/shared/components/sec-nav";
import OiSkewIntradayPanel from "@/live/features/options/OiSkewIntradayPanel";
import { isWithinTradingHours } from "@/shared/datetime";
import {
  fetchLiveOptionsDates,
  fetchLiveOiSkewIntraday,
  fetchLiveOptionsRunStatus,
  invalidateCacheForPrefix,
  liveOptionsComputeTag,
  liveOptionsRefChainTags,
  runLiveOptionsRefChain,
  venueToTargetType,
  type OptionsVenue,
} from "@/lib/api-client";
import type { LiveOptionsOiSkewResponse } from "@shared/types";

const OPTIONS_THEMES_SOURCES: { options: SecNavThemesSource } = {
  options: createOptionsThemesSource(),
};
// Default SSE: the only venue with a live options streamer today, so the
// landing view has 5-min spot + volume-augmented OI out of the box.
const DEFAULT_VENUE: OptionsVenue = "SSE";
/** Auto-refresh cadence while the latest date is on screen (trading hours). */
const AUTO_REFRESH_MS = 5 * 60_000;
/** Poll cadence of the on-demand compute run status. */
const COMPUTE_POLL_MS = 5_000;

export default function OptionsPage() {
  const nav = useSecNav({
    themesSources: OPTIONS_THEMES_SOURCES,
    defaultSecType: "options",
    defaultExchange: DEFAULT_VENUE,
    dataLabel: "options",
    onInvalidateCache: () => invalidateCacheForPrefix("/api/live-options/"),
  });

  const venue = (nav.exchange ?? DEFAULT_VENUE) as OptionsVenue;
  const targetType = venueToTargetType(venue);
  const underlyingCode = nav.searchCode ?? "";
  const underlyingName = underlyingCode
    ? (nav.findItemName(underlyingCode) ?? underlyingCode)
    : "";

  const [dates, setDates] = useState<string[]>([]);
  const [selectedDate, setSelectedDate] = useState<string>("");
  const [resp, setResp] = useState<LiveOptionsOiSkewResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [computing, setComputing] = useState(false);
  const [extraRefreshKey, setExtraRefreshKey] = useState(0);
  const refreshKey = nav.refreshKey + extraRefreshKey;

  // Reset date/response on venue switch.
  useEffect(() => {
    setDates([]);
    setSelectedDate("");
    setResp(null);
    setError(null);
  }, [venue]);

  // Available dates for the selected underlying (refreshKey re-checks so a
  // freshly streamed day appears; the current pick is kept when still valid).
  useEffect(() => {
    if (!underlyingCode) return;
    let cancelled = false;
    fetchLiveOptionsDates(underlyingCode, targetType)
      .then((r) => {
        if (cancelled) return;
        setDates(r.dates);
        if (r.dates.length > 0 && !r.dates.includes(selectedDate)) {
          setSelectedDate(r.dates[0]);
        }
      })
      .catch(() => {
        if (!cancelled) setDates([]);
      });
    return () => {
      cancelled = true;
    };
  }, [underlyingCode, targetType, selectedDate, refreshKey]);

  // The chart data itself.
  useEffect(() => {
    if (!underlyingCode) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchLiveOiSkewIntraday(underlyingCode, selectedDate || null, targetType)
      .then((r) => {
        if (cancelled) return;
        setResp(r);
        setLoading(false);
      })
      .catch((e: Error) => {
        if (cancelled) return;
        setError(e.message);
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [underlyingCode, selectedDate, targetType, refreshKey]);

  const handleRefresh = useCallback(() => {
    invalidateCacheForPrefix("/api/live-options/");
    setExtraRefreshKey((k) => k + 1);
  }, []);

  // Auto-refresh: every 5 min during trading hours, latest view only.
  const isLatestView = dates.length > 0 && selectedDate === dates[0];
  useEffect(() => {
    const timer = setInterval(() => {
      if (isWithinTradingHours() && isLatestView) handleRefresh();
    }, AUTO_REFRESH_MS);
    return () => clearInterval(timer);
  }, [isLatestView, handleRefresh]);

  // On-demand compute status: poll the tag while the response is fresh
  // state; on running → indicator on, running → done → refetch (the
  // REF_CHAIN latch pattern from the Market Movements page).
  const computeTag =
    resp && resp.date && underlyingCode
      ? liveOptionsComputeTag(underlyingCode, resp.date)
      : "";
  useEffect(() => {
    if (!computeTag) return;
    let wasRunning = false;
    const poll = async () => {
      try {
        const status = await fetchLiveOptionsRunStatus([computeTag]);
        const running = status.status[computeTag] === true;
        if (running) {
          wasRunning = true;
          setComputing(true);
        } else {
          setComputing(false);
          if (wasRunning) handleRefresh();
        }
      } catch {
        // status polling is best-effort
      }
    };
    void poll();
    const timer = setInterval(poll, COMPUTE_POLL_MS);
    return () => clearInterval(timer);
  }, [computeTag, handleRefresh]);

  // ---- Yday Ref (prev-trading-day OI snapshot) manual build ---------------
  // The skewness estimator bases OI on the prev-trading-day options snapshot
  // (stats.v_options_quote at `snapshot_date`); when that day's snapshot is
  // missing or terms-stale (e.g. the nightly options build failed, or the
  // SSE streamer died mid-session so the day never reached a "final" EOD),
  // the on-demand compute finds no universe and the chart stays empty. The
  // button runs the whole chain server-side (deduped by process-id-tag — a
  // second click / page refresh / second tab while ANY phase runs resolves
  // immediately with already_running):
  //    1. downloads.options.sse.price — refresh the contract-listing CSVs.
  //    2. builds.options --date <snapshot_date> — force single-date rebuild
  //       of the yday snapshot (non-final quote files accepted for the
  //       forced date).
  //    3. live.options_intraday_skewness --date <selected> --underlying U —
  //       recompute the on-screen series.
  // Spinner state restores after a page refresh via the chain-tag status
  // poll below (same latch pattern as Market Movements' Build Yday Ref).
  const [refRunning, setRefRunning] = useState(false);
  const [refMessage, setRefMessage] = useState<string | null>(null);
  const handleBuildRef = useCallback(async () => {
    if (refRunning || !resp?.snapshot_date) return;
    setRefRunning(true);
    setRefMessage("Building yday ref (prev-day OI snapshot)…");
    try {
      const result = await runLiveOptionsRefChain({
        snapshotDate: resp.snapshot_date,
        date: resp.date || selectedDate || undefined,
        underlying: underlyingCode || undefined,
      });
      if (result.already_running) {
        setRefMessage("Yday ref process already running — waiting for it to finish…");
      } else if (result.success) {
        setRefMessage("Yday ref built.");
      } else {
        setRefMessage(`Yday ref failed: ${result.stderr_tail ?? "unknown error"}`);
      }
    } finally {
      setRefRunning(false);
      invalidateCacheForPrefix("/api/live-options");
      setExtraRefreshKey((k) => k + 1);
    }
  }, [refRunning, resp, selectedDate, underlyingCode]);

  // Remote-ref spinner recovery: poll ALL chain tags (download, build,
  // compute) on mount and every 5s while any is running, so a page refresh
  // during ANY phase puts the button straight back into spinning + notified
  // state, and refreshes the chart when the whole chain finishes.
  useEffect(() => {
    let cancelled = false;
    let wasRunning = false;
    const poll = async () => {
      try {
        const status = await fetchLiveOptionsRunStatus(liveOptionsRefChainTags);
        if (cancelled) return;
        const running = liveOptionsRefChainTags.some(
          (t) => status.status[t] === true,
        );
        if (running) {
          wasRunning = true;
          setRefRunning(true);
          setRefMessage("Yday ref chain already running — waiting for it to finish…");
        } else if (wasRunning) {
          wasRunning = false;
          setRefRunning(false);
          setRefMessage("Yday ref finished — refreshed.");
          invalidateCacheForPrefix("/api/live-options");
          setExtraRefreshKey((k) => k + 1);
        }
      } catch {
        /* status poll is best-effort */
      }
    };
    void poll();
    const timer = setInterval(poll, COMPUTE_POLL_MS);
    return () => { cancelled = true; clearInterval(timer); };
  }, []);

  // Freeze the plot behind the full-card spinner while what's on screen
  // would otherwise mislead: the loaded response belongs to a DIFFERENT
  // underlying/date than the selection (switching can block up to 90s while
  // the route's on-demand compute runs, and the stale curves would keep
  // rendering the previous selection behind a corner spinner), or a compute
  // / yday-ref process is rebuilding the series. A same-selection refresh
  // (the 5-min auto-refresh) does NOT freeze — the chart stays mounted with
  // just the corner spinner (Market Movements' silent-refresh rule).
  const respMatchesSelection =
    !!resp &&
    !!underlyingCode &&
    resp.underlying_code === underlyingCode &&
    (selectedDate === "" || resp.date === selectedDate);
  const freezePlot =
    refRunning ||
    computing ||
    (loading && !respMatchesSelection);
  const freezeSubtitle = `Loading ${underlyingCode ? `${underlyingCode} ${underlyingName}` : ""} · ${
    selectedDate || "latest"
  }…`;

  const subtitle = (
    <>
      Intraday OI-weighted moneyness skewness vs the underlying&apos;s
      5-min spot · {underlyingCode ? `${underlyingCode} ${underlyingName}` : "—"} ·{" "}
      {selectedDate || "—"}
    </>
  );

  const liveControlsBar = (
    <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, flexWrap: "wrap", mb: 1.5 }}>
      <Typography variant="subtitle2" sx={{ fontWeight: 600 }}>
        Date
      </Typography>
      <DateSelector
        dates={dates}
        value={selectedDate || null}
        sx={{ "& .MuiInputBase-input": { fontSize: "0.8rem" } }}
        onChange={(d) => setSelectedDate(d ?? "")}
      />
      {computing && (
        <Box sx={{ display: "flex", alignItems: "center", gap: 0.5 }}>
          <CircularProgress size={14} />
          <Typography variant="caption" color="text.secondary">
            computing series…
          </Typography>
        </Box>
      )}
      <Button
        size="small"
        variant="outlined"
        disabled={refRunning || !resp?.snapshot_date}
        onClick={() => { void handleBuildRef(); }}
        startIcon={refRunning ? <CircularProgress size={12} /> : null}
        sx={{ height: 26, minWidth: 0, px: 1, fontSize: "0.7rem" }}
        title={
          resp?.snapshot_date
            ? `Runs the yday-ref chain for the OI base the skewness estimator reads (snapshot ${resp.snapshot_date}): (1) downloads.options.sse.price — refresh contract-listing CSVs; (2) builds.options --date ${resp.snapshot_date} — force single-date rebuild of the prev-trading-day snapshot (a day the streamer died mid-session is accepted despite its non-final quotes); (3) live.options_intraday_skewness — recompute the on-screen series. Deduped by process-id-tag.`
            : "Available once a series response with a snapshot date is loaded."
        }
      >
        {refRunning ? "Building Yday Ref…" : "Build Yday Ref"}
      </Button>
      {refMessage && (
        <Typography
          variant="caption"
          color={refRunning ? "text.secondary" : "text.primary"}
          sx={{ maxWidth: 360 }}
        >
          {refMessage}
        </Typography>
      )}
    </Box>
  );

  return (
    <SecNavShell
      nav={nav}
      title="Live Data · Options"
      subtitle={subtitle}
      secTypes={["options"]}
      refreshTooltip="Refresh intraday OI skew (bypass cache)"
      hideContentWhileLoading={false}
    >
      {liveControlsBar}
      {!nav.loading && !underlyingCode && (
        <Alert severity="info" sx={{ mt: 2 }}>
          No option underlyings for venue {venue}.
        </Alert>
      )}

      <Box sx={{ mt: 1.5 }}>
        <OiSkewIntradayPanel
          resp={resp}
          unit={targetType === "INDEX" ? "points" : "yuan"}
          loading={loading}
          error={error}
          freeze={freezePlot}
          freezeSubtitle={freezeSubtitle}
        />
      </Box>
    </SecNavShell>
  );
}
