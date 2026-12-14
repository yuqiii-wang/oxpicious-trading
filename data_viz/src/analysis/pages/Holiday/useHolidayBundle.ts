/**
 * useHolidayBundle — the Holiday page's one read: the overview, the
 * closure profiles, the events and the session series of one (sec_type,
 * scope) slice, fetched together. OPEN-GUARDED: the weekly run populates
 * slices selectively (index = the full universe, stock = the important
 * stocks), so the read waits until the slice list confirms the pick —
 * a default pick must never fire a doomed request at a slice that was
 * never built. Stale responses are discarded (each run owns a
 * `cancelled` flag).
 */
import { useEffect, useState } from "react";
import type {
  HolidayEventsResponse,
  HolidayOverviewResponse,
  HolidayProfileResponse,
  HolidayScope,
  HolidaySessionsResponse,
} from "@shared/types";
import {
  fetchHolidayEvents,
  fetchHolidayOverview,
  fetchHolidayProfile,
  fetchHolidaySessions,
  type HolidaySecType,
} from "@/lib/api-client";

export interface HolidayBundle {
  overview: HolidayOverviewResponse;
  profile: HolidayProfileResponse;
  events: HolidayEventsResponse;
  sessions: HolidaySessionsResponse;
}

export interface HolidayBundleState {
  /** The last successful read; null until the first one lands. */
  data: HolidayBundle | null;
  /** True until the current (or guarded) read settles. */
  loading: boolean;
  error: string | null;
}

export function useHolidayBundle(
  secType: HolidaySecType,
  scope: HolidayScope,
  /** False while the slice list has not confirmed the pick. */
  enabled: boolean,
  refreshKey: number,
): HolidayBundleState {
  const [data, setData] = useState<HolidayBundle | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    Promise.all([
      fetchHolidayOverview(secType, scope),
      fetchHolidayProfile(secType, scope),
      fetchHolidayEvents(secType, scope),
      fetchHolidaySessions(secType, scope),
    ])
      .then(([overview, profile, events, sessions]) => {
        if (cancelled) return;
        setData({ overview, profile, events, sessions });
        setLoading(false);
      })
      .catch((e: unknown) => {
        if (cancelled) return;
        setError(e instanceof Error ? e.message : String(e));
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [secType, scope, enabled, refreshKey]);

  return { data, loading, error };
}
