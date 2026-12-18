/**
 * StrikeProfilePanel — one session's per-strike option positioning for the
 * SELECTED underlying (analysis.options_strike_oi_gex, the options-walls
 * statistical guide 2026-12-09): the near-term (≤ 45 DTE) call / put open
 * interest per strike with the whole-chain net gamma exposure per strike,
 * and the session's spot / call wall / put wall / gamma pin as reference
 * lines.
 *
 * Driven by the page's selected snapshot date. The endpoint serves the
 * requested date when written, else the NEWEST written session at or
 * before it — the pipeline writes settled sessions only and SSE's official
 * settle publishes with a one-day lag, so the venue's newest session is
 * never the newest analyzable one and a strict per-date read would show
 * the empty state on every fresh page load. A clamped render says so in
 * the subtitle. No written session at or before the selected date (or no
 * near-term contract) shows the empty state. The whole profile sits beside
 * the day's literal max-OI walls — on the ETF venues the heaviest position
 * often sits far out of the money, and the nearby structure is read off
 * this chart, not off the headline wall.
 */
import { useMemo } from "react";
import { BaseChart, useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import { useStore } from "@/store/filters";
import {
  fetchOptionsStrikeProfile,
  fetchOptionsWallGexStats,
} from "@/lib/api-client/analysis-options";
import type {
  OptionsTargetType,
  OptionsVenue,
} from "@/lib/api-client/options";
import { PRICE_SCALE } from "@/theme/chart-palette";
import { buildStrikeProfileOption } from "./strikeProfileOption";

export interface StrikeProfilePanelProps {
  /** Underlying override — defaults to the shared store's underlyingCode. */
  underlying?: string;
  /** The page's selected snapshot date ("" = none selected). */
  date: string;
  /** "ETF" strikes / spot arrive on the x1000 厘 scale — divided for display. */
  targetType: OptionsTargetType;
  /** Venue of the selected underlying — SSE's OI is an estimator (subtitle). */
  venue?: OptionsVenue;
  /** Re-fetch when the page's refresh key changes (cache bypass). */
  reloadKey?: number;
}

export default function StrikeProfilePanel({
  underlying,
  date,
  targetType,
  venue,
  reloadKey = 0,
}: StrikeProfilePanelProps) {
  const themeMode = useChartThemeMode();
  const storeUnderlying = useStore((s) => s.underlyingCode);
  const underlyingCode = underlying ?? storeUnderlying;
  const priceScale = targetType === "ETF" ? PRICE_SCALE : 1;

  const { data, loading, error } = useChartData(
    async () => {
      const profile = await fetchOptionsStrikeProfile(underlyingCode, date);
      // the same session's wall / GEX headline (one date-scoped row) —
      // keyed on the SERVED session: the endpoint clamps an unwritten
      // date (not yet settled) to the newest written one
      const served = profile.date ?? "";
      const stats = served
        ? await fetchOptionsWallGexStats(underlyingCode, served, served)
        : null;
      return {
        rows: profile.rows,
        headline: stats?.rows[0] ?? null,
      };
    },
    [underlyingCode, date, reloadKey],
  );

  const option = useMemo(
    () =>
      data && data.rows.length > 0
        ? buildStrikeProfileOption(data, themeMode, priceScale)
        : null,
    [data, themeMode, priceScale],
  );

  // The endpoint clamped the request to an older written session — say so.
  const servedDate = data?.rows[0]?.date ?? data?.headline?.date ?? null;
  const clamped = !!date && !!servedDate && servedDate < date;

  return (
    <BaseChart
      title="Strike Profile · OI Wall & GEX (≤ 45 DTE)"
      subtitle={
        "Per strike: near-term call OI up / put OI down with its previous-session change · " +
        "net GEX per strike on the right axis · reference lines: spot, call wall, put wall, gamma pin" +
        (venue === "SSE" ? " · SSE: OI is the accumulated-volume estimator" : "") +
        (clamped
          ? ` · showing ${servedDate}: ${date} is not written yet (it settles with the EOD data)`
          : "")
      }
      height={400}
      option={option}
      loading={loading}
      error={error ? `Failed to load strike profile: ${error}` : null}
      emptyText={
        date
          ? `No strike profile at or before ${date} — the pipeline has not written a settled session for this underlying yet, or it has no near-term contract with standing open interest.`
          : "Select a snapshot date."
      }
    />
  );
}
