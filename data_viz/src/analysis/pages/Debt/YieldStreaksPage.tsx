/**
 * Debt — Yield Streaks page (/analysis/debt/yield-streaks): the PE card's
 * Valuation Streaks (band-break) pattern applied to the ChinaBond yield
 * LEVEL — a series breaks out when its yield closes above / below its own
 * month-anchored trailing percentile band, and a HIGH streak = yields
 * historically stretched, a LOW streak = compressed. The DB episodes
 * (analysis.debt_yield_streaks, treasury + the 12 credit curves) drive
 * the archive table; the shading re-detects client-side against the one
 * static anchor-window edge (the shared streakBands rendering). Single
 * chart page — it keeps the dataZoom slider.
 *
 * Nav (2026-11-29, user-directed "for debt … just for debt itself
 * analysis … should all add classification nav on debt mode"): the shared
 * debt-mode classification nav over the ChinaBond yield-curve tree — L1
 * risk class → L2 curve family → the rating curve (L3) — scoped to the
 * curves the streak registry holds episodes for (every other curve chip
 * renders disabled with the reason). The pick IS the series' curve; the
 * TENOR — the registry's other axis, not part of the classification —
 * stays the card's own chip row. The nav replaces the page's former
 * family / rating chip rows. See ./navScope.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Box,
  Chip,
  CircularProgress,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from "@mui/material";
import ChartCard from "@/shared/components/ChartCard";
import { useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import { STREAK_HIGH_ACCENT_COLOR, STREAK_LOW_ACCENT_COLOR } from "@/shared/charts/streakBands";
import {
  fetchDebtCurveSeries,
  fetchDebtYieldStreaks,
} from "@/lib/api-client";
import type { DebtCurveSeriesResponse, DebtYieldStreaksRow } from "@shared/types";
import { fmtNum } from "@/lib/series";
import { buildStreakChartOption, type MetricObsRow } from "@/analysis/pages/Pe/chartOption/streakChartOption";
import {
  expandedTableBodyCellSx,
  expandedTableBodyRowSx,
  expandedTableContainerSx,
  expandedTableHeadCellSx,
  expandedTableNumCellSx,
} from "@/shared/styles/expanded-table-styles";
import { SecNavShell } from "@/shared/components/sec-nav";
import { CGB_INSTRUMENTS, useDebtDocSpec } from "./specs";
import DebtSubChart from "./DebtSubChart";
import { STREAK_SCOPE_MESSAGE, useDebtCurveNav } from "./navScope";

// Identity-stable memo input (a fresh [] per render dirties the memos).
const NO_STREAK_ROWS: DebtYieldStreaksRow[] = [];

/** Band lookback windows (published observations) — the pipeline's
 *  YIELD_STREAKS_PERIODS combo grid. */
const STREAK_PERIODS = [252, 504, 756, 1260] as const;
/** Band tightness levels (percent) — YIELD_STREAKS_PCTS. */
const STREAK_PCTS = [1, 5, 10] as const;
/** In-band gap tolerance bridged inside ONE streak (published obs). */
const STREAK_GAP_TOLERANCE = 5;
/** Max streak rows rendered in the table (most recent first). */
const STREAK_TABLE_CAP = 500;
/** Combo preselected on mount — the PE card's open combo. */
const DEFAULT_PERIOD = 252;
const DEFAULT_PCT = 1;
/** Tenor preselected for a curve (when the registry holds it) — the CGB
 *  10Y, the debt family's headline series. */
const DEFAULT_TENOR = "10y";

/** One pickable series of the streak registry (the curves × tenors the
 *  table actually has episodes for). */
interface StreakSeries {
  curve: string;
  curveName: string;
  tenor: string;
}

/** Format one streak's yield value (% — 3 decimals is the curve rows'
 *  native precision). */
function fmtYield(v: number | null | undefined): string {
  if (v == null || !Number.isFinite(v)) return "—";
  return fmtNum(v, 3);
}

export default function DebtYieldStreaksPage() {
  const themeMode = useChartThemeMode();

  // ---- The streak registry (one fetch, whole history). The page owns the
  //      key: the registry decides the nav's curve scope, so its fetcher
  //      runs before the nav it scopes (useDebtCurveNav's onInvalidate
  //      bumps it on the page Refresh). ----
  const [registryKey, setRegistryKey] = useState(0);
  const streaks = useChartData(fetchDebtYieldStreaks, [registryKey]);
  const allRows = useMemo(
    () => streaks.data?.rows ?? NO_STREAK_ROWS,
    [streaks.data],
  );
  const seriesList = useMemo<StreakSeries[]>(() => {
    const seen = new Map<string, StreakSeries>();
    for (const r of allRows) {
      const key = `${r.curve}|${r.tenor}`;
      if (!seen.has(key)) {
        seen.set(key, { curve: r.curve, curveName: r.curve_name, tenor: r.tenor });
      }
    }
    return [...seen.values()];
  }, [allRows]);

  // ---- The nav: the yield-curve tree scoped to the registry's curves ----
  //      (nothing is in scope until the registry has loaded — the chips
  //      stay disabled rather than briefly selectable).
  const registryCurves = useMemo(
    () => new Set(seriesList.map((s) => s.curve)),
    [seriesList],
  );
  const curveAllowed = useCallback(
    (code: string): boolean => registryCurves.has(code),
    [registryCurves],
  );
  const nav = useDebtCurveNav(curveAllowed, STREAK_SCOPE_MESSAGE, () => {
    setRegistryKey((k) => k + 1);
  });
  const selCurve = nav.searchCode;

  // ---- Tenor: the picked curve's registry tenors. The picked tenor
  //      survives a curve switch while the new curve publishes it, else
  //      the default applies (the Yield Curves page's rule). ----
  const [pickedTenor, setPickedTenor] = useState<string | null>(null);
  const curveSeries = useMemo(
    () => seriesList.filter((s) => s.curve === selCurve),
    [seriesList, selCurve],
  );
  const selected = useMemo<StreakSeries | null>(() => {
    if (curveSeries.length === 0) return null;
    const has = (t: string | null): boolean =>
      t != null && curveSeries.some((s) => s.tenor === t);
    const tenor = has(pickedTenor)
      ? pickedTenor
      : has(DEFAULT_TENOR)
        ? DEFAULT_TENOR
        : curveSeries[0].tenor;
    return curveSeries.find((s) => s.tenor === tenor) ?? curveSeries[0];
  }, [curveSeries, pickedTenor]);
  const selTenor = selected?.tenor ?? null;

  // ---- Combo selection (window × tightness), the PE card's toggles -------
  const [period, setPeriod] = useState<number | null>(DEFAULT_PERIOD);
  const [pct, setPct] = useState<number | null>(DEFAULT_PCT);
  const togglePeriod = useCallback((w: number) => {
    setPeriod((prev) => (prev === w ? null : w));
  }, []);
  const togglePct = useCallback((p: number) => {
    setPct((prev) => (prev === p ? null : p));
  }, []);

  // Reset the combo + anchor when the series changes (back to the default
  // open combo — a new series' episodes are a different archive).
  useEffect(() => {
    setPeriod(DEFAULT_PERIOD);
    setPct(DEFAULT_PCT);
    setAnchorIdx(null);
    setSelectedStreak(null);
  }, [selCurve, selTenor]);

  // ---- Shading anchor + clicked archive streak (the PE card's states) ----
  const [anchorIdx, setAnchorIdx] = useState<number | null>(null);
  const [selectedStreak, setSelectedStreak] =
    useState<DebtYieldStreaksRow | null>(null);

  // ---- The selected series' raw yield rows (the shading source; the
  //      page Refresh re-fetches with the registry — registryKey) --------
  const seriesData = useChartData<DebtCurveSeriesResponse | null>(
    () =>
      selCurve != null && selTenor != null
        ? fetchDebtCurveSeries(selCurve, selTenor)
        : Promise.resolve(null),
    [selCurve, selTenor, registryKey],
  );
  const obsRows = useMemo<MetricObsRow[]>(() => {
    const rows = seriesData.data?.rows;
    if (rows == null) return [];
    return rows
      .filter((r) => r.yield_pct != null && Number.isFinite(r.yield_pct))
      .map((r) => ({ date: r.date, value: r.yield_pct! }));
  }, [seriesData.data]);

  // ---- The selected combo's DB episodes, most recent first ---------------
  const selectedStreaks = useMemo(() => {
    if (selected == null || period == null || pct == null) return [];
    return allRows
      .filter(
        (s) =>
          s.curve === selected.curve &&
          s.tenor === selected.tenor &&
          s.period === period &&
          s.pct_type === pct,
      )
      .sort((a, b) => (a.start_date < b.start_date ? 1 : -1));
  }, [allRows, selected, period, pct]);

  // Caption summary for the selected combo (per-side count / total days /
  // extreme / first spans — the PE card's caption).
  const streakSummary = useMemo(() => {
    if (period == null || pct == null) return null;
    const spanList = (arr: DebtYieldStreaksRow[]) =>
      arr.length === 0
        ? "none"
        : `${arr.length} streak${arr.length === 1 ? "" : "s"} · ${arr.reduce((a, s) => a + s.day_count, 0)} obs · peak ${fmtYield(arr.reduce((a, s) => (s.side === "high" ? Math.max(a, s.max_value) : Math.min(a, s.min_value)), arr[0].side === "high" ? -Infinity : Infinity))}% · ${arr.slice(0, 2).map((s) => `${s.start_date.slice(2)}→${s.end_date.slice(2)}`).join(", ")}${arr.length > 2 ? `, +${arr.length - 2} more` : ""}`;
    return {
      high: spanList(selectedStreaks.filter((s) => s.side === "high")),
      low: spanList(selectedStreaks.filter((s) => s.side === "low")),
    };
  }, [selectedStreaks, period, pct]);

  /** Stable identity for an archive streak (table-row highlight state). */
  const streakKey = (s: DebtYieldStreaksRow): string =>
    `${s.curve}|${s.tenor}|${s.period}|${s.pct_type}|${s.start_date}|${s.end_date}`;

  // Clicking a streak row: anchor the shading window at the streak's end
  // date, border its detected counterpart on the chart (the PE card's
  // interaction).
  const handleStreakRowClick = useCallback(
    (s: DebtYieldStreaksRow) => {
      if (selectedStreak != null && streakKey(selectedStreak) === streakKey(s)) {
        setSelectedStreak(null);
        setAnchorIdx(null);
        return;
      }
      setSelectedStreak(s);
      const idx = obsRows.findIndex((r) => r.date === s.end_date);
      setAnchorIdx(idx >= 0 ? idx : null);
    },
    [selectedStreak, obsRows],
  );

  // Clicking the chart re-anchors the window; clicking the anchored date
  // again clears it (re-anchoring deselects the archive streak).
  const handleStreakChartClick = useCallback((dataIdx: number) => {
    setAnchorIdx((prev) => (prev === dataIdx ? null : dataIdx));
    setSelectedStreak(null);
  }, []);

  const chartBuild = useMemo(() => {
    if (period == null || pct == null || obsRows.length === 0) return null;
    return buildStreakChartOption({
      obs: obsRows,
      period,
      pct,
      anchorIdx,
      // The builder's structural streak shape (PeStreak's endDate; the
      // debt rows are snake_case).
      selectedStreak:
        selectedStreak != null
          ? { side: selectedStreak.side, endDate: selectedStreak.end_date }
          : null,
      themeMode,
      seriesName: "Yield",
    });
  }, [obsRows, period, pct, anchorIdx, selectedStreak, themeMode]);

  // ---- AI Ask — the docs-backed spec with the CURRENT pick in state ------
  const spec = useDebtDocSpec(
    "ui.debt.yield-streaks",
    CGB_INSTRUMENTS,
    selected != null
      ? {
          series: `${selected.curveName} ${selected.tenor}`,
          window: period != null ? `${period} obs` : "none",
          tightness: pct != null ? `${pct}%` : "none",
          anchor: anchorIdx != null ? "explicit date" : "latest",
          selected_streak:
            selectedStreak != null
              ? `${selectedStreak.side} ${selectedStreak.start_date}→${selectedStreak.end_date}`
              : "none",
        }
      : undefined,
  );
  const error = streaks.error
    ? `Failed to load yield streaks: ${streaks.error}`
    : null;
  const seriesError = seriesData.error
    ? `Failed to load the yield series: ${seriesData.error}`
    : null;

  const chartEvents = useMemo(
    () => ({
      click: (params: unknown) => {
        const idx = (params as { dataIndex?: number }).dataIndex;
        if (typeof idx === "number") handleStreakChartClick(idx);
      },
    }),
    [handleStreakChartClick],
  );

  return (
    <SecNavShell
      nav={nav}
      title="Yield Streaks (band-break)"
      backPath="/analysis/debt"
      backLabel="Back to Debt analyses"
      subtitle="the PE card's Valuation Streaks pattern on the yield level: each ChinaBond series (treasury cb_1y/5y/10y/30y + the 12 credit curves at their standard tenors) is tested against its own month-anchored trailing percentile band — a HIGH streak = the yield stretched vs its own history, a LOW streak = compressed (analysis.debt_yield_streaks). Pick the curve family → rating curve in the classification nav; the tenor rides the card"
      refreshTooltip="Refresh the curve tree + the streak registry (bypass cache)"
      errorPrefix="Debt analytics"
      // The card fetches its own rows — keep it mounted (no spinner swap)
      // while the nav tree reloads.
      hideContentWhileLoading={false}
    >
      <ChartCard
        title="Band-break streak shading"
        subtitle={
          allRows.length > 0
            ? `${allRows.length} episodes across ${seriesList.length} series × ${STREAK_PERIODS.length} windows × ${STREAK_PCTS.length} tightness levels — pick one to list them`
            : undefined
        }
      >
        {streaks.loading && (
          <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
            <CircularProgress size={28} />
          </Box>
        )}
        {error && (
          <Alert severity="error" variant="filled">
            {error}
          </Alert>
        )}
        {!streaks.loading && !error && allRows.length === 0 && (
          <Alert severity="warning">
            No yield streak rows — run{" "}
            <code>python -m analysis.debt_analytics</code> to build
            analysis.debt_yield_streaks.
          </Alert>
        )}
        {!streaks.loading && !error && allRows.length > 0 && (
          <Stack spacing={1.5}>
            <Box sx={{ display: "flex", flexDirection: "column", gap: 0.75 }}>
              {/* Tenor chip row — the picked curve's tenors in the registry
                  (the registry's other axis; the curve itself is the nav's
                  pick). */}
              {curveSeries.length > 0 && (
                <Box sx={{ display: "flex", alignItems: "center", gap: 0.75, flexWrap: "wrap" }}>
                  <Typography
                    variant="caption"
                    component="span"
                    sx={{
                      fontSize: "0.65rem",
                      minWidth: 88,
                      color: "primary.main",
                      fontWeight: 700,
                    }}
                  >
                    Tenor
                  </Typography>
                  {curveSeries.map((s) => (
                    <Chip
                      key={s.tenor}
                      label={s.tenor}
                      size="small"
                      clickable
                      color={selTenor === s.tenor ? "primary" : "default"}
                      variant={selTenor === s.tenor ? "filled" : "outlined"}
                      onClick={() => setPickedTenor(s.tenor)}
                      sx={{ fontSize: "0.7rem", height: 22 }}
                    />
                  ))}
                </Box>
              )}
              {/* Band lookback window (published observations). */}
              <Box sx={{ display: "flex", alignItems: "center", gap: 0.75, flexWrap: "wrap" }}>
                <Typography
                  variant="caption"
                  component="span"
                  sx={{
                    fontSize: "0.65rem",
                    minWidth: 88,
                    color: period != null ? "primary.main" : "text.secondary",
                    fontWeight: period != null ? 700 : 400,
                  }}
                >
                  Window
                </Typography>
                {STREAK_PERIODS.map((w) => (
                  <Chip
                    key={w}
                    label={`${w}d`}
                    size="small"
                    clickable
                    color={period === w ? "primary" : "default"}
                    variant={period === w ? "filled" : "outlined"}
                    onClick={() => togglePeriod(w)}
                    sx={{ fontSize: "0.7rem", height: 22 }}
                  />
                ))}
              </Box>
              {/* Band tightness pct. */}
              <Box sx={{ display: "flex", alignItems: "center", gap: 0.75, flexWrap: "wrap" }}>
                <Typography
                  variant="caption"
                  component="span"
                  sx={{
                    fontSize: "0.65rem",
                    minWidth: 88,
                    color: pct != null ? "primary.main" : "text.secondary",
                    fontWeight: pct != null ? 700 : 400,
                  }}
                >
                  Tightness
                </Typography>
                {STREAK_PCTS.map((p) => (
                  <Chip
                    key={p}
                    label={`${p}%`}
                    size="small"
                    clickable
                    color={pct === p ? "primary" : "default"}
                    variant={pct === p ? "filled" : "outlined"}
                    onClick={() => togglePct(p)}
                    sx={{ fontSize: "0.7rem", height: 22 }}
                  />
                ))}
              </Box>
            </Box>
            {period != null && pct != null && selected != null && (
              <Typography
                variant="caption"
                color="text.secondary"
                sx={{ display: "block", fontSize: "0.65rem" }}
              >
                {selected.tenor} yield breaks its trailing {period}-obs
                top/bottom {pct}% band (each day vs its own month's band · ≤
                {STREAK_GAP_TOLERANCE}-obs in-band gaps bridged) ·{" "}
                {selectedStreaks.length === 0
                  ? "no streaks for this combo"
                  : `high ${streakSummary?.high} · low ${streakSummary?.low}`}
              </Typography>
            )}
            {/* ---- Streak shading chart (the shared rendering) ----
                Light purple / yellow = the anchor window's static top/bottom
                pct% zones; darker bands = break streaks detected CLIENT-SIDE
                against that same edge. Clicking a streak row or a chart date
                re-anchors the trailing window. */}
            <DebtSubChart
              caption="Yield band-break streaks"
              note={
                selected != null
                  ? `${selected.curveName} · ${selected.tenor} yield (%) · light zones = the anchor window's top/bottom ${pct ?? "—"}% band, darker = break streaks vs that static edge`
                  : "pick a curve in the classification nav above"
              }
              option={chartBuild?.option ?? null}
              loading={seriesData.loading}
              error={seriesError}
              emptyText={
                selected == null
                  ? "Pick a curve from the classification nav above (L3 Debt chips)"
                  : "No yield rows for this series"
              }
              height={320}
              aiAskTitle="Debt — yield streaks (band-break)"
              aiAskSubtitle={
                selected != null
                  ? `${selected.tenor} yield vs its trailing ${period ?? "—"}-obs top/bottom ${pct ?? "—"}% band`
                  : undefined
              }
              aiAskSpec={chartBuild != null && chartBuild.win != null ? spec : null}
              onEvents={chartEvents}
            />
            {chartBuild != null && chartBuild.win != null && (
              <Typography
                variant="caption"
                color="text.secondary"
                sx={{ display: "block", mt: -1, fontSize: "0.65rem" }}
              >
                light purple/yellow = trailing {period}-obs top/bottom {pct}%
                zones of the {selected?.tenor} yield ({chartBuild.win.startDate}{" "}
                → {chartBuild.win.endDate}), darker = break streaks vs that
                static edge (≤{STREAK_GAP_TOLERANCE}-obs bridge · high{" "}
                {chartBuild.streaks?.high.length ?? 0} / low{" "}
                {chartBuild.streaks?.low.length ?? 0}) ·{" "}
                {selectedStreak != null
                  ? `selected ${selectedStreak.side} ${selectedStreak.start_date}→${selectedStreak.end_date}${
                      chartBuild.emphasized ? " (bordered)" : " — not a break vs this static edge"
                    }`
                  : anchorIdx != null
                    ? `anchored to ${chartBuild.win.endDate} (click again to clear)`
                    : "click a streak row or a chart date to anchor the window"}
              </Typography>
            )}
            {/* ---- The DB archive (the selected combo's episodes) ---- */}
            {period != null && pct != null && selectedStreaks.length > 0 && (
              <TableContainer component={Box} sx={expandedTableContainerSx(360)}>
                <Table size="small" stickyHeader>
                  <TableHead>
                    <TableRow>
                      <TableCell sx={expandedTableHeadCellSx}>Side</TableCell>
                      <TableCell sx={expandedTableHeadCellSx}>Start</TableCell>
                      <TableCell sx={expandedTableHeadCellSx}>End</TableCell>
                      <TableCell sx={expandedTableHeadCellSx} align="right">Obs</TableCell>
                      <TableCell sx={expandedTableHeadCellSx} align="right">Start %</TableCell>
                      <TableCell sx={expandedTableHeadCellSx} align="right">End %</TableCell>
                      <TableCell sx={expandedTableHeadCellSx} align="right">Max</TableCell>
                      <TableCell sx={expandedTableHeadCellSx} align="right">Min</TableCell>
                      <TableCell sx={expandedTableHeadCellSx} align="right">Std</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {selectedStreaks.slice(0, STREAK_TABLE_CAP).map((s, idx) => {
                      const isSel =
                        selectedStreak != null &&
                        streakKey(selectedStreak) === streakKey(s);
                      return (
                        <TableRow
                          key={`${s.start_date}-${s.end_date}`}
                          onClick={() => handleStreakRowClick(s)}
                          sx={{
                            ...expandedTableBodyRowSx(idx),
                            cursor: "pointer",
                            ...(isSel ? { bgcolor: "action.selected" } : {}),
                          }}
                        >
                          <TableCell sx={expandedTableBodyCellSx}>
                            <Typography
                              variant="caption"
                              component="span"
                              sx={{
                                fontSize: "0.7rem",
                                fontWeight: 700,
                                color:
                                  s.side === "high"
                                    ? STREAK_HIGH_ACCENT_COLOR
                                    : STREAK_LOW_ACCENT_COLOR,
                              }}
                            >
                              {s.side}
                            </Typography>
                          </TableCell>
                          <TableCell sx={expandedTableBodyCellSx}>{s.start_date}</TableCell>
                          <TableCell sx={expandedTableBodyCellSx}>{s.end_date}</TableCell>
                          <TableCell align="right" sx={expandedTableNumCellSx}>
                            {s.day_count}
                          </TableCell>
                          <TableCell align="right" sx={expandedTableNumCellSx}>
                            {fmtYield(s.start_value)}
                          </TableCell>
                          <TableCell align="right" sx={expandedTableNumCellSx}>
                            {fmtYield(s.end_value)}
                          </TableCell>
                          <TableCell align="right" sx={expandedTableNumCellSx}>
                            {fmtYield(s.max_value)}
                          </TableCell>
                          <TableCell align="right" sx={expandedTableNumCellSx}>
                            {fmtYield(s.min_value)}
                          </TableCell>
                          <TableCell align="right" sx={expandedTableNumCellSx}>
                            {fmtNum(s.std_dev, 4)}
                          </TableCell>
                        </TableRow>
                      );
                    })}
                  </TableBody>
                </Table>
              </TableContainer>
            )}
            {period != null && pct != null && selectedStreaks.length > STREAK_TABLE_CAP && (
              <Typography
                variant="caption"
                color="text.secondary"
                sx={{ display: "block", fontSize: "0.65rem" }}
              >
                showing the {STREAK_TABLE_CAP} most recent of{" "}
                {selectedStreaks.length} streaks
              </Typography>
            )}
          </Stack>
        )}
      </ChartCard>
    </SecNavShell>
  );
}
