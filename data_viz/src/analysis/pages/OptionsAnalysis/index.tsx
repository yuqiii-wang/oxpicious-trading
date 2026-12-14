/**
 * Options Analysis page — options analytics: OI, Volatility Smile, Greeks.
 *
 * Per-plot loading (one plot, one SQL — see api/services/market/options.service.ts
 * "Per-plot queries"): the page itself only loads the light /dates index
 * (date picker + caption), the selected date's /snapshot-rows (wall / smile
 * / greeks — one small index-narrow query), the history-wide /snapshot-axes
 * (once per underlying/venue) and ONE batched /snapshot-rows fetch for the
 * StatTable's 4 derived dates; the trend and skew panels fetch their own
 * aggregates. No full-history /combined blob.
 *
 * Layout:
 *   • Header — title + subtitle + back button + Refresh
 *   • Underlying selector (dropdown)
 *   • Target type toggle (ETF / INDEX)
 *   • Snapshot date picker (defaults to the latest session)
 *   • Tab buttons: Open Interests | Volatility Smile | The Greeks
 *   • Dynamic panels based on tab selection
 */
import { useEffect, useState } from "react";
import {
  Alert,
  Box,
  CircularProgress,
  Stack,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from "@mui/material";
import StatTable from "@/components/StatTable";
import { autoDeriveSnapshots } from "@/components/SnapshotControls";
import { DateSelector } from "@/shared/components/date-selector";
import {
  SecNavShell,
  useSecNav,
  createOptionsThemesSource,
  type SecNavThemesSource,
} from "@/shared/components/sec-nav";
import { computeSnapshotStats } from "@/lib/options-stats";
import {
  fetchOptionsSnapshotRows,
  invalidateCacheForPrefix,
  venueToTargetType,
  type OptionsVenue,
} from "@/lib/api-client";
import { fetchOptionsWallGexStats } from "@/lib/api-client/analysis-options";
import { fmtDate } from "@/shared/datetime";
import { useStore } from "@/store/filters";
import { PRICE_SCALE, UNDERLYING_LABELS } from "@/theme/chart-palette";
import MarketInterestWallPanel from "@/dataviz/features/options/MarketInterestWallPanel";
import SharedSkewPanel from "@/dataviz/features/options/skew-shared/SharedSkewPanel";
import AnalysisVolSmilePanel from "./VolSmilePanel";
import { gexPerOnePctYi, StrikeProfilePanel, WallGexPanel } from "./wall-gex";
import { OptionsTrendPanel } from "@/dataviz/features/options/options-trend";
import GreeksPanel from "./GreeksPanel";
import {
  useOptionsDates,
  useOptionsSnapshotAxes,
  useOptionsSnapshotRows,
} from "@/dataviz/features/options/data-hooks";

const OPTIONS_THEMES_SOURCES: { options: SecNavThemesSource } = {
  options: createOptionsThemesSource(),
};

type TabKey = "oi" | "smile" | "greeks";
type GreekKey = "delta" | "theta" | "gamma" | "vega" | "rho";

const GREEK_TABS: { key: GreekKey; label: string }[] = [
  { key: "delta", label: "Delta" },
  { key: "theta", label: "Theta" },
  { key: "gamma", label: "Gamma" },
  { key: "vega", label: "Vega" },
  { key: "rho", label: "Rho" },
];

export default function OptionsAnalysisPage() {
  const storeVenue = useStore((s) => s.optionsVenue);
  const setOptionsVenue = useStore((s) => s.setOptionsVenue);
  const setUnderlyingCode = useStore((s) => s.setUnderlyingCode);

  const nav = useSecNav({
    themesSources: OPTIONS_THEMES_SOURCES,
    defaultSecType: "options",
    defaultExchange: storeVenue,
    dataLabel: "options",
    onInvalidateCache: () => invalidateCacheForPrefix("/api/szse-options/"),
  });

  const optionsVenue = (nav.exchange ?? storeVenue) as OptionsVenue;
  const underlyingCode = nav.searchCode ?? "";
  const optionsTargetType = venueToTargetType(optionsVenue);
  const refreshKey = nav.refreshKey;

  useEffect(() => {
    setOptionsVenue(optionsVenue);
  }, [optionsVenue, setOptionsVenue]);
  useEffect(() => {
    if (underlyingCode) setUnderlyingCode(underlyingCode);
  }, [underlyingCode, setUnderlyingCode]);

  const [selectedDate, setSelectedDate] = useState<string>("");
  const [activeTab, setActiveTab] = useState<TabKey>("oi");
  const [activeGreek, setActiveGreek] = useState<GreekKey>("delta");

  // Per-plot #1: the trading-date index (date picker + caption). Default
  // the selected date to the latest session once it arrives.
  const datesInfo = useOptionsDates(underlyingCode, optionsTargetType, optionsVenue, refreshKey);
  useEffect(() => {
    setSelectedDate((cur) =>
      cur && datesInfo.dates.includes(cur)
        ? cur
        : datesInfo.dates.length > 0
          ? datesInfo.dates[datesInfo.dates.length - 1]
          : "",
    );
  }, [datesInfo.dates]);

  // Per-plot #2: the selected date's snapshot rows (wall / smile / greeks)
  // — one small index-narrow query, refetched only on date/scope change.
  const { rows: snapshotRows, loading: snapshotLoading } = useOptionsSnapshotRows(
    underlyingCode,
    selectedDate ? [selectedDate] : [],
    optionsTargetType,
    optionsVenue,
    refreshKey,
  );

  // Per-plot #3: history-wide wall-panel axes — fetched once per
  // underlying/venue (it never varies with the selected date).
  const { axes, loading: axesLoading } = useOptionsSnapshotAxes(underlyingCode, optionsTargetType, optionsVenue, refreshKey);

  // The selected date's stored net GEX (the venue's contract multiplier,
  // analysis.options_wall_gex_stats) for the Market Interest Wall title —
  // optional context (a miss just leaves the panel's client-side estimate).
  const [netGexOnePctYi, setNetGexOnePctYi] = useState<number | null>(null);
  useEffect(() => {
    if (!underlyingCode || !selectedDate) {
      setNetGexOnePctYi(null);
      return;
    }
    let cancelled = false;
    fetchOptionsWallGexStats(underlyingCode, selectedDate, selectedDate)
      .then((resp) => {
        if (cancelled) return;
        const head = resp.rows[0];
        setNetGexOnePctYi(
          gexPerOnePctYi(
            head?.net_gex ?? null,
            head?.spot ?? null,
            optionsTargetType === "ETF" ? PRICE_SCALE : 1,
          ),
        );
      })
      .catch(() => {
        if (!cancelled) setNetGexOnePctYi(null);
      });
    return () => {
      cancelled = true;
    };
  }, [underlyingCode, selectedDate, optionsTargetType]);

  // Per-plot #4: StatTable's auto-derived snapshot columns — ONE batched
  // snapshot-rows fetch (all 4 dates in a single index-narrow query),
  // replacing four full /snapshot round trips that each re-ran the
  // full-history strike-axis join.
  const [snapshotStats, setSnapshotStats] = useState<
    { label: string; date: string; stats: ReturnType<typeof computeSnapshotStats> }[]
  >([]);
  useEffect(() => {
    if (datesInfo.dates.length === 0 || !underlyingCode) {
      setSnapshotStats([]);
      return;
    }
    let cancelled = false;
    const snaps = autoDeriveSnapshots(datesInfo.dates);
    const statDates = snaps.map((sd) => sd.date).filter(Boolean);
    fetchOptionsSnapshotRows(underlyingCode, statDates, optionsTargetType, optionsVenue, {
      fresh: refreshKey > 0,
    })
      .then((resp) => {
        if (cancelled) return;
        setSnapshotStats(
          snaps.map((sd) => ({
            label: sd.label,
            date: sd.date,
            stats: sd.date
              ? computeSnapshotStats(resp.rows.filter((r) => r.date === sd.date))
              : null,
          })),
        );
      })
      .catch(() => {
        if (!cancelled) setSnapshotStats([]);
      });
    return () => {
      cancelled = true;
    };
  }, [underlyingCode, datesInfo.dates, optionsTargetType, optionsVenue, refreshKey]);

  const underlyingName =
    UNDERLYING_LABELS[underlyingCode] ??
    nav.findItemName(underlyingCode) ??
    underlyingCode;

  const loading = datesInfo.loading;

  const subtitle = (
    <>
      {underlyingName} ({underlyingCode || "—"}) —{" "}
      {optionsVenue === "CFFEX"
        ? "CFFEX index options"
        : optionsVenue === "SSE"
          ? "SSE ETF options"
          : "SZSE ETF options"}{" "}
      analytics
    </>
  );

  const snapshotDateBar = (
    <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, flexWrap: "wrap" }}>
      <Typography variant="subtitle2" sx={{ fontWeight: 600 }}>
        Snapshot Date
      </Typography>
      <DateSelector
        dates={datesInfo.dates}
        value={selectedDate || null}
        label="Select date"
        minWidth={180}
        onChange={(v) => setSelectedDate(v ?? "")}
      />
    </Box>
  );

  return (
    <SecNavShell
      nav={nav}
      title="Options Analysis"
      subtitle={subtitle}
      backPath="/analysis/derivatives"
      backLabel="back to derivatives"
      secTypes={["options"]}
      refreshTooltip="Refresh options data (bypass cache)"
      hideContentWhileLoading={false}
    >
      <Stack spacing={2}>
        {/* Tab buttons + Snapshot Date */}
        <Box
          sx={{
            display: "flex",
            gap: 2,
            flexWrap: "wrap",
            alignItems: "center",
            justifyContent: "space-between",
          }}
        >
          <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap", alignItems: "center" }}>
            <ToggleButtonGroup
              size="small"
              exclusive
              value={activeTab}
              onChange={(_, v) => {
                if (v) setActiveTab(v as TabKey);
              }}
            >
              <ToggleButton value="oi" sx={{ px: 2, py: 0.5 }}>
                Open Interests
              </ToggleButton>
              <ToggleButton value="smile" sx={{ px: 2, py: 0.5 }}>
                Volatility Smile
              </ToggleButton>
              <ToggleButton value="greeks" sx={{ px: 2, py: 0.5 }}>
                The Greeks
              </ToggleButton>
            </ToggleButtonGroup>

            {activeTab === "greeks" && (
              <ToggleButtonGroup
                size="small"
                exclusive
                value={activeGreek}
                onChange={(_, v) => {
                  if (v) setActiveGreek(v as GreekKey);
                }}
                sx={{ ml: 1 }}
              >
                {GREEK_TABS.map((g) => (
                  <ToggleButton key={g.key} value={g.key} sx={{ px: 1.5, py: 0.25 }}>
                    {g.label}
                  </ToggleButton>
                ))}
              </ToggleButtonGroup>
            )}
          </Box>
          {snapshotDateBar}
        </Box>

        {/* Loading / Error states */}
        {loading && (
          <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
            <CircularProgress size={32} />
          </Box>
        )}
        {datesInfo.error && (
          <Alert severity="error" variant="filled">
            Failed to load options dates: {datesInfo.error}
          </Alert>
        )}

        {/* Panels */}
        {!loading && underlyingCode && (
          <>
            {datesInfo.dates.length === 0 ? (
              <Alert severity="warning">No options data available.</Alert>
            ) : (
              <>
                <Typography variant="caption" color="text.secondary">
                  {datesInfo.rowCount} option contracts · {datesInfo.dates.length} trading days ·{" "}
                  {fmtDate(datesInfo.dates[0])} → {fmtDate(datesInfo.dates[datesInfo.dates.length - 1])}
                </Typography>

                {snapshotLoading && (
                  <Box sx={{ display: "flex", justifyContent: "center", py: 2 }}>
                    <CircularProgress size={24} />
                  </Box>
                )}
                {axesLoading && (
                  <Box sx={{ display: "flex", justifyContent: "center", py: 2 }}>
                    <CircularProgress size={24} />
                  </Box>
                )}

                {activeTab === "oi" && selectedDate && (
                  <>
                    <MarketInterestWallPanel
                      rows={snapshotRows}
                      selectedDate={selectedDate}
                      unifiedStrikes={axes?.strikes ?? []}
                      expiryMonths={axes?.expiry_months ?? []}
                      underlyingCode={underlyingCode}
                      netGexOnePctYi={netGexOnePctYi}
                    />
                    {/* The 2026-12-09 options statistical guide — the
                        walls / GEX over time and the selected date's
                        per-strike profile (analysis-built tables). */}
                    <WallGexPanel
                      targetType={optionsTargetType}
                      venue={optionsVenue}
                      reloadKey={refreshKey}
                    />
                    <StrikeProfilePanel
                      date={selectedDate}
                      targetType={optionsTargetType}
                      venue={optionsVenue}
                      reloadKey={refreshKey}
                    />
                    <OptionsTrendPanel
                      underlying={underlyingCode}
                      targetType={optionsTargetType}
                      exchange={optionsVenue}
                      reloadKey={refreshKey}
                    />
                    <SharedSkewPanel
                      mode="oi_moneyness"
                      underlying={underlyingCode}
                      targetType={optionsTargetType}
                      exchange={optionsVenue}
                      selectedDate={selectedDate}
                      onDateChange={setSelectedDate}
                      reloadKey={refreshKey}
                    />
                  </>
                )}
                {activeTab === "smile" && selectedDate && (
                  <AnalysisVolSmilePanel
                    rows={snapshotRows}
                    underlyingCode={underlyingCode}
                    selectedDate={selectedDate}
                  />
                )}
                {activeTab === "greeks" && selectedDate && (
                  <>
                    <StatTable statsList={snapshotStats} />
                    <GreeksPanel rows={snapshotRows} selectedDate={selectedDate} greekKey={activeGreek} />
                    {activeGreek !== "theta" && activeGreek !== "rho" && (
                      <SharedSkewPanel
                        key={`greek_${activeGreek}`}
                        mode={`greek_${activeGreek}`}
                        underlying={underlyingCode}
                        targetType={optionsTargetType}
                        exchange={optionsVenue}
                        selectedDate={selectedDate}
                        onDateChange={setSelectedDate}
                        reloadKey={refreshKey}
                      />
                    )}
                  </>
                )}
              </>
            )}
          </>
        )}
      </Stack>
    </SecNavShell>
  );
}
