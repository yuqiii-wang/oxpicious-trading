/**
 * WallGexPanel — "Option Walls & GEX": the options-walls statistical guide
 * (2026-12-09) over time for the SELECTED underlying, off
 * analysis.options_wall_gex_stats. Lives on the ANALYSIS app's Options
 * page (the tables are analysis-built — see the dataviz-vs-analysis skill).
 *
 * One card, three plots on one shared date axis (the "wall-gex"
 * echarts.connect group — hover tooltips and dataZoom stay index-aligned):
 *   • the main plot — the near-term (≤ 45 DTE) call / put open-interest
 *     wall strikes and the gamma pin against the spot close (it carries
 *     the card's only time slider);
 *   • wall distances (signed away from spot; negative once breached) and
 *     the wall strikes' day-over-day OI change;
 *   • the chain's net gamma exposure per 1% spot move with its call / put
 *     legs (a positive net suppresses volatility, a negative one amplifies
 *     moves — the dealer sign convention).
 *
 * The wall is the LITERAL largest near-term OI of its side (no moneyness
 * filter): on the ETF venues the heaviest position often sits on a far
 * out-of-the-money strike, and the wall then reads tens of percent from
 * spot — the distance plot shows it, and the StrikeProfilePanel holds the
 * whole per-strike profile.
 */
import { useMemo } from "react";
import { Box, Typography } from "@mui/material";
import { BaseChart, useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import { useStore } from "@/store/filters";
import {
  fetchOptionsWallGexStats,
} from "@/lib/api-client/analysis-options";
import type {
  OptionsTargetType,
  OptionsVenue,
} from "@/lib/api-client/options";
import type { WallGexStatsRow } from "@shared/types";
import { PRICE_SCALE } from "@/theme/chart-palette";
import {
  buildNetGexOption,
  buildWallGexDistanceOption,
  buildWallGexMainOption,
} from "./wallGexOption";

/** echarts.connect group shared by the card's three plots (registered
 *  once in main.tsx) — hover tooltips + dataZoom sync by index. */
const CONNECT_GROUP = "wall-gex";

/** Identity-stable empty default (a fresh [] per render dirties the memos). */
const NO_ROWS: WallGexStatsRow[] = [];

export interface WallGexPanelProps {
  /** Underlying override — defaults to the shared store's underlyingCode. */
  underlying?: string;
  /** "ETF" strikes / spot arrive on the x1000 厘 scale — divided for display. */
  targetType: OptionsTargetType;
  /** Venue of the selected underlying — SSE's OI is an estimator (caption). */
  venue?: OptionsVenue;
  /** Re-fetch when the page's refresh key changes (cache bypass). */
  reloadKey?: number;
}

export default function WallGexPanel({
  underlying,
  targetType,
  venue,
  reloadKey = 0,
}: WallGexPanelProps) {
  const themeMode = useChartThemeMode();
  const storeUnderlying = useStore((s) => s.underlyingCode);
  const underlyingCode = underlying ?? storeUnderlying;
  const priceScale = targetType === "ETF" ? PRICE_SCALE : 1;

  const { data, loading, error } = useChartData(
    () => fetchOptionsWallGexStats(underlyingCode || null),
    [underlyingCode, reloadKey],
  );
  const rows: WallGexStatsRow[] = data?.rows ?? NO_ROWS;

  const mainOption = useMemo(
    () => (rows.length > 0 ? buildWallGexMainOption(rows, themeMode, priceScale) : null),
    [rows, themeMode, priceScale],
  );
  const distOption = useMemo(
    () => (rows.length > 0 ? buildWallGexDistanceOption(rows, themeMode) : null),
    [rows, themeMode],
  );
  const gexOption = useMemo(
    () => (rows.length > 0 ? buildNetGexOption(rows, themeMode, priceScale) : null),
    [rows, themeMode, priceScale],
  );

  const caption = (text: string) => (
    <Typography
      variant="caption"
      sx={{ color: "var(--chart-subtitle)", fontSize: "0.75rem" }}
    >
      {text}
    </Typography>
  );

  return (
    <BaseChart
      title="Option Walls & GEX (≤ 45 DTE)"
      subtitle={
        "Call / put wall = the near-term strikes holding the largest open interest · the gamma pin = the largest-|GEX| strike · " +
        (venue === "SSE"
          ? "SSE: OI is the accumulated-volume estimator · "
          : "") +
        "hover-synced with the plots below"
      }
      height={320}
      group={CONNECT_GROUP}
      option={mainOption}
      loading={loading}
      error={error ? `Failed to load option walls / GEX: ${error}` : null}
      emptyText="No option-wall / GEX rows for this underlying yet — the profile needs a session with standing open interest and a solved strike / spot."
      footer={
        <>
          <Box sx={{ borderTop: 1, borderColor: "divider", mt: 1.5, pt: 1 }}>
            {caption(
              "Wall distance = (wall strike − spot) / spot for the call wall, (spot − strike) / spot for the put wall — " +
                "negative once spot closed beyond the wall · bars: the wall strike's OI change vs the previous session " +
                "(rising = defended, falling = rolling away)",
            )}
            <BaseChart
              variant="bare"
              height={340}
              group={CONNECT_GROUP}
              option={distOption}
              loading={loading}
              error={error ? `Failed to load wall distances: ${error}` : null}
            />
          </Box>
          <Box sx={{ borderTop: 1, borderColor: "divider", mt: 1.5, pt: 1 }}>
            {caption(
              "Gamma exposure per 1% spot move — net GEX = Σ open interest × gamma × contract multiplier × spot " +
                "(puts negative) × spot × 1% · green: dealers dampen moves · red: hedging amplifies them",
            )}
            <BaseChart
              variant="bare"
              height={240}
              group={CONNECT_GROUP}
              option={gexOption}
              loading={loading}
              error={error ? `Failed to load GEX: ${error}` : null}
            />
          </Box>
        </>
      }
    />
  );
}
