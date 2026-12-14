/**
 * Holiday / weekend study page (default export) — the Commons "Holiday"
 * card's detail page (/analysis/commons/holiday). How the A-share market
 * trades around its closures, read off the weekly analysis.holiday_study
 * run (user-directed 2026-12-13: facing a coming weekend or holiday some
 * investors sell to step away from the holiday risk, and individuals cash
 * out positions to spend):
 *
 *   • PositionStrip — where the latest studied session sits (its place in
 *     the weekly cycle, the sessions through the next public holiday's eve)
 *     and what the profiles measured at that position
 *   • ProfileChart   — the closure profiles: weekend / short holiday / long
 *     holiday, each side by session offset (medians, win rates, the
 *     turnover gap to the prior-20-session mean)
 *   • EventsTable    — every public-holiday event's measured five-session
 *     windows; a row click picks the event
 *   • TimelineChart  — the per-session series with the closures shaded off,
 *     framed onto the picked event
 *
 * Built on the shared analysis nav kit (SecNavShell + useSecNav) with NO
 * classification trees — the study is a cross-section, not a security —
 * so the nav is its Scope row alone (navSlot: the shared
 * SecClassificationNav, tree-less): the sec_type × run-scope toggle over
 * the slices the weekly run holds (index = the full universe, stock = the
 * important stocks). Robust statistics throughout: single events are
 * outlier-driven (the 2020 春节 COVID crash, the 2024-09-30 stimulus
 * rally), so the page shows medians, win rates and n — never a bare mean.
 */
import { useEffect, useMemo, useState } from "react";
import { Alert, Box, CircularProgress, Stack } from "@mui/material";
import type {
  HolidayScope,
  HolidayScopeRow,
} from "@shared/types";
import { SecNavShell, useSecNav } from "@/shared/components/sec-nav";
import type { SecNavSecType, UseSecNavOptions } from "@/shared/components/sec-nav";
import SecClassificationNav from "@/shared/components/sec-classification/SecClassificationNav";
import { SEC_TYPE_LABELS } from "@/shared/components/sec-classification/navScope";
import ChartCard from "@/shared/components/ChartCard";
import { useChartData } from "@/shared/charts/base-chart";
import { fetchHolidayScopes, invalidateCacheForPrefix } from "@/lib/api-client";
import type { HolidaySecType } from "@/lib/api-client";
import EventsTable from "./EventsTable";
import PositionStrip from "./PositionStrip";
import ProfileChart from "./ProfileChart";
import TimelineChart from "./TimelineChart";
import { CODE_SCOPE_LABEL } from "./constants";
import { useHolidayBundle } from "./useHolidayBundle";

/** The study reads classification trees for nothing — one row per slice. */
const NO_THEMES: UseSecNavOptions["themesSources"] = {};
const NO_SLICES: readonly HolidayScopeRow[] = [];

/** The sec_types a study slice can be of (the nav's wider union narrowed). */
function isSliceSecType(t: SecNavSecType): t is HolidaySecType {
  return t === "etf" || t === "index" || t === "stock";
}

export default function HolidayPage() {
  const nav = useSecNav({
    themesSources: NO_THEMES,
    defaultSecType: "index",
    dataLabel: "holiday study",
    onInvalidateCache: () => invalidateCacheForPrefix("/api/analysis/holiday/"),
  });

  // The slices the weekly run holds — they decide which sec_types and run
  // scopes the Scope row offers, and gate the page's own read.
  const slicesState = useChartData(() => fetchHolidayScopes(), [nav.refreshKey]);
  const slices = useMemo(
    () => slicesState.data?.scopes ?? NO_SLICES,
    [slicesState.data],
  );
  const slicesReady = slicesState.data != null;

  const secTypes = useMemo(() => {
    const seen: HolidaySecType[] = [];
    for (const s of slices) {
      if (!seen.includes(s.sec_type)) seen.push(s.sec_type);
    }
    return seen;
  }, [slices]);
  const secTypeOptions: readonly SecNavSecType[] =
    secTypes.length > 0 ? secTypes : isSliceSecType(nav.secType) ? [nav.secType] : [];

  // A sec_type the run holds no slice for (or none picked yet) falls back
  // to the first populated one.
  useEffect(() => {
    if (secTypes.length === 0 || secTypes.includes(nav.secType as HolidaySecType)) return;
    nav.setSecType(secTypes[0]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [secTypes, nav.secType]);

  // The run scopes of the active sec_type; an unpicked / vanished pick
  // reads as the sec_type's first slice.
  const scopeOptions = useMemo(
    () => slices.filter((s) => s.sec_type === nav.secType),
    [slices, nav.secType],
  );
  const [scopePick, setScopePick] = useState<HolidayScope | null>(null);
  const scope: HolidayScope =
    scopeOptions.find((o) => o.scope === scopePick)?.scope
    ?? scopeOptions[0]?.scope
    ?? "all";
  const slice = scopeOptions.find((o) => o.scope === scope) ?? null;

  const secType: HolidaySecType = isSliceSecType(nav.secType) ? nav.secType : "index";
  const bundle = useHolidayBundle(
    secType,
    scope,
    slicesReady && slice != null,
    nav.refreshKey,
  );

  // The picked holiday event — dropped when the slice changes.
  const [focusStart, setFocusStart] = useState<string | null>(null);
  useEffect(() => {
    setFocusStart(null);
  }, [secType, scope]);

  const eventsDesc = useMemo(
    () =>
      [...(bundle.data?.events.events ?? [])].sort((a, b) =>
        b.start_date.localeCompare(a.start_date),
      ),
    [bundle.data],
  );

  const data = bundle.data;
  const sliceLabel = `${secType} · ${CODE_SCOPE_LABEL[scope]} scope`;
  const subtitle =
    `${sliceLabel} — how the A-share market trades around weekends and holidays: the cross-section's ` +
    `median return, win rate and turnover gap on each side of every closure class, built weekly by ` +
    `analysis.holiday_study` +
    (data ? ` over ${data.overview.coverage_start} → ${data.overview.coverage_end}.` : ".");

  return (
    <SecNavShell
      nav={nav}
      title="Holiday"
      backPath="/analysis/commons"
      backLabel="back to commons"
      subtitle={subtitle}
      showSearch={false}
      refreshTooltip="Refresh the holiday study (bypass cache)"
      errorPrefix="holiday study"
      hideContentWhileLoading={false}
      navSlot={
        <SecClassificationNav
          scope={[
            {
              key: "secType",
              options: secTypeOptions.map((t) => ({
                value: t,
                label: SEC_TYPE_LABELS[t],
                tree: "none" as const,
                hideExchange: true,
              })),
              value: nav.secType,
              onChange: nav.setSecType,
            },
            {
              key: "scope",
              options: scopeOptions.map((o) => ({
                value: o.scope,
                label: CODE_SCOPE_LABEL[o.scope],
                tree: "none" as const,
                hideExchange: true,
              })),
              value: scope,
              onChange: (next: string) => setScopePick(next as HolidayScope),
            },
          ]}
          sectors={nav.sectors}
          sectorId={nav.sectorId}
          industrySlug={nav.industrySlug}
          onSectorChange={nav.handleSectorChange}
          onIndustryChange={nav.handleIndustryChange}
          exchange={nav.exchange}
          onExchangeChange={nav.handleExchangeChange}
          loading={slicesState.loading}
        />
      }
    >
      {slicesState.error && (
        <Alert severity="error" sx={{ mb: 2 }}>
          Failed to load the holiday study&apos;s slices: {slicesState.error}
        </Alert>
      )}
      {slicesReady && !slicesState.error && slices.length === 0 && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          The weekly analysis.holiday_study run has not populated any slice yet — run the
          analysis_weekly tier once (Config → Orchestration).
        </Alert>
      )}
      {bundle.error && (
        <Alert severity="error" sx={{ mb: 2 }}>
          Failed to load the holiday study for {sliceLabel}: {bundle.error}
        </Alert>
      )}
      {!data && bundle.loading && (
        <Box sx={{ display: "flex", justifyContent: "center", py: 6 }}>
          <CircularProgress size={32} />
        </Box>
      )}
      {data && (
        <Stack spacing={2}>
          <PositionStrip
            overview={data.overview}
            profile={data.profile.cells}
            window={data.profile.window}
            slice={slice}
          />
          <ProfileChart
            cells={data.profile.cells}
            loading={bundle.loading}
          />
          <ChartCard
            title="Holiday events — every public holiday's measured windows"
            subtitle={`Each closure with the ${data.events.window} sessions before its eve and the ${data.events.window} after it: the summed cross-sectional median return, the eve's / first day's own return, the share of codes down and the turnover gap to the prior-20-session mean. Newest first — “ahead” marks a holiday the data has not reached yet, * a window it does not complete. Click a row to frame its closure in the timeline below.`}
          >
            <EventsTable
              events={eventsDesc}
              window={data.events.window}
              selectedStart={focusStart}
              onSelect={setFocusStart}
              filterScopeDeps={[secType, scope]}
            />
          </ChartCard>
          <TimelineChart
            rows={data.sessions.rows}
            events={data.events.events}
            focusStart={focusStart}
            loading={bundle.loading}
          />
        </Stack>
      )}
    </SecNavShell>
  );
}
