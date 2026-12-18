/**
 * Debt — Short-Term Movements page (/analysis/debt/short-term-movements):
 * each ChinaBond yield series' SHORT-TERM movement reading against its
 * own trailing-year range — the 短期高低位 card. 2026-12-01 (user-
 * directed "remove Series history, delete py since Roof/Floor
 * Trendlines have covered"): the former Series history card (the
 * yield vs its trailing-252 band + fresh prints, backed by the
 * stand-alone analysis.debt_short_term_movements table) is GONE — the
 * roof/floor stack covers the yield + its trailing envelope — and the
 * SHORT-TERM SIGNAL RULE substrate (range_pos_252 / the bp distances /
 * the RSI windows' bars and states) rides the roof/floor lines rows.
 * 2026-12-06 (user-directed "merge Yield Streaks (band-break) as a new
 * btn group to Short-Term Movements, then demise Yield Streaks"): the
 * standalone Yield Streaks page folded in as the card's THIRD overlay
 * group — the PE card's Valuation Streaks (band-break) pattern on the
 * yield level.
 *
 * The page is ONE card over one pick (the curve from the
 * classification nav, the tenor from the nav's Tenor next-level row):
 * four MUTUALLY EXCLUSIVE overlay groups on the yield —
 *   RSI                     — the recent-high gauge: the state-on runs
 *                             shaded, the Wilder RSI line + its shifted
 *                             top-2% bar on the second right axis; the
 *                             rsi30/25/6/60/90 button group picks the
 *                             window (60 + 90 the LONG windows of the
 *                             2026-12-16 debt-window study — the
 *                             equity-side windows measure weakest on
 *                             debt; tail 5% the debt-optimal cut and
 *                             the auto-arm default)
 *   MA Trend                — the debt-sized SMA 20/60/120 (2026-12-16,
 *                             the same study — user-directed "for debt
 *                             ma20 can be more useful than ma5 for
 *                             debt is less volatile"): the SMA line
 *                             and the above-MA runs shaded (the
 *                             alignment chain y>ma20>ma60>ma120's
 *                             stack edges stay data columns — no plot
 *                             markers, user-directed 2026-12-17)
 *   Roof/Floor Trendlines   — the MA-Spread roof/floor stack on the
 *                             yield (the window's High/Low envelope,
 *                             the two anchor trendlines — click a date
 *                             on the chart to move the anchor — the
 *                             Δ-since-last-anchor pair in bp on the
 *                             right axis, the Est-levels overlay per
 *                             method)
 *   Yield Streaks           — the Window × Tightness picks arm a
 *                             month-anchored trailing percentile band;
 *                             the chart shades the anchor window's
 *                             static zones + the break streaks detected
 *                             client-side against that same edge (the
 *                             shared streakBands rendering; click a
 *                             chart date or an archive row to
 *                             re-anchor), and the archive table lists
 *                             the DB registry's episodes for the combo
 *                             (analysis.debt_yield_streaks — tested
 *                             against each month's OWN moving band).
 *                         (analysis.debt_roof_floor_lines / _estimates
 *                          + analysis.debt_yield_streaks)
 *
 * The section rows follow the MaSpread arrangement (the shared
 * period-grid kit + the section labels' docs-backed InfoMarks —
 * ui.debt.group.*).
 *
 * Nav (2026-11-30, the debt-only pages' rule): the shared debt-mode
 * classification nav over the ChinaBond yield-curve tree — L1 risk
 * class → L2 curve family → the rating curve (L3) — scoped to the
 * curves the roof/floor registry holds rows for (every other curve chip
 * renders disabled with the reason; the streak registry's series are a
 * strict subset of it — the streak group simply shows no episodes where
 * a tenor has none). The pick IS the series' curve; the TENOR — the
 * registry's other axis, not part of the classification — rides the
 * nav's Tenor next-level row (2026-12-01, user-directed "move Tenor to
 * classification nav debt scope as the next level filter" — the same
 * move across every analysis debt chart). See ./navScope.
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
import { SectionLabel } from "@/shared/components/section-label/SectionLabel";
import { PERIOD_GRID_SX, PERIOD_CHIP_SX } from "@/shared/components/period-grid";
import { ChipRow } from "@/shared/components/sec-classification/ChipRow";
import {
  STREAK_HIGH_ACCENT_COLOR,
  STREAK_LOW_ACCENT_COLOR,
} from "@/shared/charts/streakBands";
import {
  fetchDebtRoofFloor,
  fetchDebtRoofFloorRegistry,
  fetchDebtYieldStreaks,
} from "@/lib/api-client";
import { fmtNum } from "@/lib/series";
import { ROOF_FLOOR_ESTIMATE_METHODS } from "@shared/types";
import type {
  DebtRfLineWindow,
  DebtRoofFloorLinesRow,
  DebtYieldStreaksRow,
  RoofFloorEstimateMethod,
} from "@shared/types";
import { SecNavShell, defaultDebtTenor } from "@/shared/components/sec-nav";
import { CGB_INSTRUMENTS, useDebtDocSpec } from "./specs";
import DebtSubChart from "./DebtSubChart";
import { useDebtCurveNav } from "./navScope";
import {
  buildRoofFloorOption,
  RF_DEFAULT_METHOD,
  RF_DEFAULT_RSI_PCT,
  RF_DEFAULT_WINDOW,
  RF_MA_WINDOWS,
  RF_METHOD_LABELS,
  RF_RSI_TOP_PCTS,
  RF_RSI_WINDOWS,
  RF_WINDOWS,
  type DebtMaWindow,
  type DebtRsiWindow,
  type RsiUnits,
} from "./chartOption/roofFloorOption";
import type { RsiRankPeriod } from "@shared/types";
import { fetchDebtRsiPeriods } from "@/lib/api-client";
import {
  buildStreakChartOption,
  type MetricObsRow,
} from "@/analysis/pages/Pe/chartOption/streakChartOption";
import {
  expandedTableBodyCellSx,
  expandedTableBodyRowSx,
  expandedTableContainerSx,
  expandedTableHeadCellSx,
  expandedTableNumCellSx,
} from "@/shared/styles/expanded-table-styles";

/** Identity-stable memo inputs (a fresh [] per render dirties the memos). */
const NO_ROWS: DebtRoofFloorLinesRow[] = [];
const NO_PERIODS: RsiRankPeriod[] = [];
const NO_STREAK_ROWS: DebtYieldStreaksRow[] = [];

/** Band lookback windows (published observations) — the pipeline's
 *  YIELD_STREAKS_PERIODS combo grid. */
const STREAK_PERIODS = [252, 504, 756, 1260] as const;
/** Band tightness levels (percent) — YIELD_STREAKS_PCTS. */
const STREAK_PCTS = [1, 5, 10] as const;
/** In-band gap tolerance bridged inside ONE streak (published obs). */
const STREAK_GAP_TOLERANCE = 5;
/** Max streak rows rendered in the archive table (most recent first). */
const STREAK_TABLE_CAP = 500;
/** Combo preselected when the group arms — the PE card's open combo. */
const STREAK_DEFAULT_PERIOD = 252;
const STREAK_DEFAULT_PCT = 1;

/** One pickable series of the roof/floor registry (the curves × tenors
 *  the table actually holds rows for). */
interface MovementSeries {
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

/** Stable identity for an archive streak (table-row highlight state). */
function streakKey(s: DebtYieldStreaksRow): string {
  return `${s.curve}|${s.tenor}|${s.period}|${s.pct_type}|${s.start_date}|${s.end_date}`;
}

export default function DebtShortTermMovementsPage() {
  // ---- The roof/floor registry (one light fetch; the page owns the
  //      key: the registry decides the nav's curve scope, so its fetcher
  //      runs before the nav it scopes — useDebtCurveNav's onInvalidate
  //      bumps it on the page Refresh). ----
  const [registryKey, setRegistryKey] = useState(0);
  const registry = useChartData(fetchDebtRoofFloorRegistry, [registryKey]);
  const registryRows = useMemo(
    () => registry.data?.rows ?? [],
    [registry.data],
  );

  const seriesList = useMemo<MovementSeries[]>(() => {
    const seen = new Map<string, MovementSeries>();
    for (const r of registryRows) {
      const key = `${r.curve}|${r.tenor}`;
      if (!seen.has(key)) {
        seen.set(key, { curve: r.curve, curveName: r.curve_name, tenor: r.tenor });
      }
    }
    return [...seen.values()];
  }, [registryRows]);

  // ---- The nav: the yield-curve tree scoped to the registry's curves ----
  //      (nothing is in scope until the registry has loaded — the chips
  //      stay disabled rather than briefly selectable). ----
  const registryCurves = useMemo(
    () => new Set(seriesList.map((s) => s.curve)),
    [seriesList],
  );
  const curveAllowed = useCallback(
    (code: string): boolean => registryCurves.has(code),
    [registryCurves],
  );
  const SCOPE_MESSAGE =
    "No roof/floor rows are built for this curve (analysis.debt_roof_floor_lines)";
  const nav = useDebtCurveNav(curveAllowed, SCOPE_MESSAGE, () => {
    setRegistryKey((k) => k + 1);
  });
  const selCurve = nav.searchCode;

  // ---- Tenor: the picked curve's registry tenors; the picked tenor
  //      survives a curve switch while the new curve publishes it, else
  //      the default (the 10Y where present). ----
  const [pickedTenor, setPickedTenor] = useState<string | null>(null);
  const curveSeries = useMemo(
    () => seriesList.filter((s) => s.curve === selCurve),
    [seriesList, selCurve],
  );
  const selected = useMemo<MovementSeries | null>(() => {
    if (curveSeries.length === 0) return null;
    const has = (t: string | null): boolean =>
      t != null && curveSeries.some((s) => s.tenor === t);
    const tenor = has(pickedTenor)
      ? pickedTenor
      : defaultDebtTenor(curveSeries.map((s) => s.tenor));
    return curveSeries.find((s) => s.tenor === tenor) ?? curveSeries[0];
  }, [curveSeries, pickedTenor]);
  const selTenor = selected?.tenor ?? null;

  // Reset the tenor pick when the curve changes (the new curve's tenor
  // list is a different registry axis).
  useEffect(() => {
    setPickedTenor(null);
  }, [selCurve]);

  // ---- Movements overlays — RSI, MA Trend, Roof/Floor Trendlines and
  //      Yield Streaks are MUTUALLY EXCLUSIVE (single discriminated union
  //      so clicking any chip of one group auto-unticks the others,
  //      matching MaSpread). Roof/Floor 252d opens active by default;
  //      picking an RSI window auto-arms 5% (the 2026-12-16 study's
  //      debt-optimal cut) and a Yield Streaks window auto-arms the
  //      252d × 1% combo (and toggling a group's last armed chip off
  //      clears the overlay to the plain Yield curve). `anchorIdx` is the
  //      clicked date (null = latest) for the roof/floor anchor; the
  //      streak shading keeps its OWN anchor (`streakAnchorIdx`) + the
  //      clicked archive streak (`selectedStreak`). The RSI overlay also
  //      carries the UNITS pick — what ONE shade unit is: "dates" (the
  //      by-date rank shading) or "periods" (the crowded-date collapse:
  //      consecutive same-side qualifying dates → ≤10-day period units,
  //      fetched per pct from /debt/rsi-periods). ----
  const [overlay, setOverlay] = useState<
    | { kind: "rf"; window: DebtRfLineWindow }
    | { kind: "rsi"; window: DebtRsiWindow | null; topPct: number | null; units: RsiUnits }
    | { kind: "ma"; window: DebtMaWindow }
    | { kind: "streak"; period: number | null; pct: number | null }
    | null
  >({ kind: "rf", window: RF_DEFAULT_WINDOW });
  const rfWindow: DebtRfLineWindow | null =
    overlay?.kind === "rf" ? overlay.window : null;
  const rsiWindow: DebtRsiWindow | null =
    overlay?.kind === "rsi" ? overlay.window : null;
  const rsiTopPct: number | null =
    overlay?.kind === "rsi" ? overlay.topPct : null;
  const rsiUnits: RsiUnits =
    overlay?.kind === "rsi" ? overlay.units : "dates";
  const maOverlayWindow: DebtMaWindow | null =
    overlay?.kind === "ma" ? overlay.window : null;
  const streakOverlay =
    overlay?.kind === "streak" ? overlay : null;

  const [rfEstOn, setRfEstOn] = useState(true);
  const [rfEstMethod, setRfEstMethod] = useState<RoofFloorEstimateMethod>(
    RF_DEFAULT_METHOD,
  );
  const [anchorIdx, setAnchorIdx] = useState<number | null>(null);
  const [streakAnchorIdx, setStreakAnchorIdx] = useState<number | null>(null);
  const [selectedStreak, setSelectedStreak] =
    useState<DebtYieldStreaksRow | null>(null);

  const handleRsiClick = useCallback((w: DebtRsiWindow) => {
    setOverlay((prev) => {
      if (prev?.kind === "rsi" && prev.window === w) return null;
      const topPct =
        prev?.kind === "rsi"
          ? (prev.topPct ?? RF_DEFAULT_RSI_PCT)
          : RF_DEFAULT_RSI_PCT;
      const units = prev?.kind === "rsi" ? prev.units : "dates";
      return { kind: "rsi", window: w, topPct, units };
    });
  }, []);
  const handleRsiPctClick = useCallback((p: number) => {
    setOverlay((prev) => {
      if (prev?.kind === "rsi" && prev.topPct === p) {
        return prev.window != null
          ? { kind: "rsi", window: prev.window, topPct: null, units: prev.units }
          : null;
      }
      const win = prev?.kind === "rsi" ? prev.window : null;
      const units = prev?.kind === "rsi" ? prev.units : "dates";
      return { kind: "rsi", window: win, topPct: p, units };
    });
  }, []);
  // The units pick: switching to "periods" refetches the payload for the
  // active pct (the periods fetch's deps carry both — useChartData below);
  // switching back to "dates" needs no data of its own.
  const handleRsiUnitsClick = useCallback((units: RsiUnits) => {
    setOverlay((prev) => {
      if (prev?.kind !== "rsi") return prev;
      return { ...prev, units };
    });
  }, []);
  const handleRfWindowClick = useCallback((w: DebtRfLineWindow) => {
    setOverlay((prev) =>
      prev?.kind === "rf" && prev.window === w
        ? null
        : { kind: "rf", window: w },
    );
  }, []);
  // The MA Trend pick (mutually exclusive with RSI / Roof/Floor /
  // Yield Streaks): one SMA window's line + the above-MA runs shaded;
  // re-clicking the picked chip clears the overlay (the plain Yield
  // curve).
  const handleMaClick = useCallback((w: DebtMaWindow) => {
    setOverlay((prev) =>
      prev?.kind === "ma" && prev.window === w
        ? null
        : { kind: "ma", window: w },
    );
  }, []);
  // The Yield Streaks picks (the PE card's toggles): the WINDOW chips arm
  // the trailing band's lookback, the TIGHTNESS chips its percentile
  // edge; entering the group from another overlay opens the default
  // combo, and toggling the last armed chip off clears the overlay.
  const handleStreakWindowClick = useCallback((w: number) => {
    setOverlay((prev) => {
      if (prev?.kind === "streak" && prev.period === w) {
        return prev.pct != null
          ? { kind: "streak", period: null, pct: prev.pct }
          : null;
      }
      const pct =
        prev?.kind === "streak" ? (prev.pct ?? STREAK_DEFAULT_PCT) : STREAK_DEFAULT_PCT;
      return { kind: "streak", period: w, pct };
    });
  }, []);
  const handleStreakPctClick = useCallback((p: number) => {
    setOverlay((prev) => {
      if (prev?.kind === "streak" && prev.pct === p) {
        return prev.period != null
          ? { kind: "streak", period: prev.period, pct: null }
          : null;
      }
      const period =
        prev?.kind === "streak" ? (prev.period ?? STREAK_DEFAULT_PERIOD) : STREAK_DEFAULT_PERIOD;
      return { kind: "streak", period, pct: p };
    });
  }, []);

  const rf = useChartData(
    () =>
      selCurve != null && selTenor != null
        ? fetchDebtRoofFloor(selCurve, selTenor)
        : Promise.resolve(null),
    [selCurve, selTenor, registryKey],
  );
  const lines = useMemo(
    () => rf.data?.lines ?? NO_ROWS,
    [rf.data],
  );
  // ---- The band-break streak registry (one fetch, whole history; the
  //      page filters client-side). Rides the same Refresh key as the
  //      roof/floor registry (the DEBT prefix invalidation covers both). ----
  const streaks = useChartData(fetchDebtYieldStreaks, [registryKey]);
  const allStreakRows = useMemo(
    () => streaks.data?.rows ?? NO_STREAK_ROWS,
    [streaks.data],
  );
  // The "periods" units mode's payload — the incremental period count
  // for (series, pct, FILL order) while the mode is on with a pct armed.
  // The fill order: the ACTIVE RSI window's periods take their dates,
  // the other two windows fill the others ("once periods have covered
  // some dates, should check other rsi for others"); only a pct picked
  // = the registry order 30 → 25 → 6. The active window therefore DOES
  // change the count (unlike the date mode's ranks).
  const rsiFillWindows = useMemo<number[]>(
    () =>
      rsiWindow != null
        ? [rsiWindow, ...RF_RSI_WINDOWS.filter((w) => w !== rsiWindow)]
        : [...RF_RSI_WINDOWS],
    [rsiWindow],
  );
  const rsiFillKey = rsiFillWindows.join(",");
  const periods = useChartData(
    () =>
      selCurve != null && selTenor != null && rsiUnits === "periods" && rsiTopPct != null
        ? fetchDebtRsiPeriods(
            selCurve, selTenor, rsiTopPct, rsiFillKey.split(",").map(Number),
          )
        : Promise.resolve(null),
    [selCurve, selTenor, rsiUnits, rsiTopPct, rsiFillKey, registryKey],
  );
  const rsiPeriods = useMemo(
    () => periods.data?.periods ?? NO_PERIODS,
    [periods.data],
  );
  // The counter's verdict once its payload answers the active pct (null
  // = not landed / a fetch in flight).
  const rsiPeriodMeta = periods.data != null && periods.data.meta?.pct === rsiTopPct
    ? periods.data.meta
    : null;
  const rfAligned = useMemo(
    () =>
      rf.data != null &&
      lines.length > 0 &&
      rf.data.estimates.length === lines.length,
    [rf.data, lines.length],
  );
  // The anchors are rows of the series — a curve/tenor switch
  // invalidates them (a different date axis), and the streak combo
  // re-opens at its default (a new series' episodes are a different
  // archive — the Yield Streaks page's rule).
  useEffect(() => {
    setAnchorIdx(null);
    setStreakAnchorIdx(null);
    setSelectedStreak(null);
    setOverlay((prev) =>
      prev?.kind === "streak"
        ? { kind: "streak", period: STREAK_DEFAULT_PERIOD, pct: STREAK_DEFAULT_PCT }
        : prev,
    );
  }, [selCurve, selTenor]);

  // ---- The chart — the page's single card, so it owns the shared
  //      time window's slider (time-slider-dev; no sibling to broadcast
  //      to). ----
  const themeMode = useChartThemeMode();
  const rfBuild = useMemo(() => {
    if (!(rfAligned && rf.data != null)) return null;
    return buildRoofFloorOption(
      {
        rows: lines,
        estimates: rf.data.estimates,
        window: rfWindow,
        estOn: rfEstOn,
        estMethod: rfEstMethod,
        rsiWindow,
        maWindow: maOverlayWindow,
        rsiTopPct,
        rsiUnits,
        rsiPeriods,
        anchorIdx,
      },
      themeMode,
    );
  }, [rfAligned, rf.data, lines, rfWindow, rfEstOn, rfEstMethod, rsiWindow, maOverlayWindow, rsiTopPct, rsiUnits, rsiPeriods, anchorIdx, themeMode]);

  // ---- The streak shading (the Yield Streaks overlay): the observations
  //      are the roof/floor lines' own yield column (one fetch serves
  //      every overlay — no second series fetch), the combo's episodes
  //      come from the registry client-side. ----
  const obsRows = useMemo<MetricObsRow[]>(
    () => lines.map((r) => ({ date: r.date, value: r.yield_pct })),
    [lines],
  );
  const selectedStreaks = useMemo(() => {
    if (selected == null || streakOverlay?.period == null || streakOverlay?.pct == null) {
      return [];
    }
    return allStreakRows
      .filter(
        (s) =>
          s.curve === selected.curve &&
          s.tenor === selected.tenor &&
          s.period === streakOverlay.period &&
          s.pct_type === streakOverlay.pct,
      )
      .sort((a, b) => (a.start_date < b.start_date ? 1 : -1));
  }, [allStreakRows, selected, streakOverlay?.period, streakOverlay?.pct]);

  // Caption summary for the selected combo (per-side count / total days /
  // extreme / first spans — the PE card's caption).
  const streakSummary = useMemo(() => {
    if (streakOverlay?.period == null || streakOverlay?.pct == null) return null;
    const spanList = (arr: DebtYieldStreaksRow[]) =>
      arr.length === 0
        ? "none"
        : `${arr.length} streak${arr.length === 1 ? "" : "s"} · ${arr.reduce((a, s) => a + s.day_count, 0)} obs · peak ${fmtYield(arr.reduce((a, s) => (s.side === "high" ? Math.max(a, s.max_value) : Math.min(a, s.min_value)), arr[0].side === "high" ? -Infinity : Infinity))}% · ${arr.slice(0, 2).map((s) => `${s.start_date.slice(2)}→${s.end_date.slice(2)}`).join(", ")}${arr.length > 2 ? `, +${arr.length - 2} more` : ""}`;
    return {
      high: spanList(selectedStreaks.filter((s) => s.side === "high")),
      low: spanList(selectedStreaks.filter((s) => s.side === "low")),
    };
  }, [selectedStreaks, streakOverlay?.period, streakOverlay?.pct]);

  const streakBuild = useMemo(() => {
    if (streakOverlay?.period == null || streakOverlay?.pct == null || obsRows.length === 0) {
      return null;
    }
    return buildStreakChartOption({
      obs: obsRows,
      period: streakOverlay.period,
      pct: streakOverlay.pct,
      anchorIdx: streakAnchorIdx,
      // The builder's structural streak shape (PeStreak's endDate; the
      // debt rows are snake_case).
      selectedStreak:
        selectedStreak != null
          ? { side: selectedStreak.side, endDate: selectedStreak.end_date }
          : null,
      themeMode,
      seriesName: "Yield",
    });
  }, [streakOverlay?.period, streakOverlay?.pct, obsRows, streakAnchorIdx, selectedStreak, themeMode]);

  // Canvas-level click: in the roof/floor / RSI views move the anchor
  // date (clicking the already-selected date clears it — back to
  // latest); in the streak view re-anchor the shading window and drop
  // the clicked archive streak (the Yield Streaks page's interaction).
  const handleCanvasClick = useCallback(
    (dataIdx: number) => {
      if (overlay?.kind === "streak") {
        setStreakAnchorIdx((prev) => (prev === dataIdx ? null : dataIdx));
        setSelectedStreak(null);
        return;
      }
      if (rfWindow == null && rsiWindow == null && maOverlayWindow == null) return;
      setAnchorIdx((prev) => (prev === dataIdx ? null : dataIdx));
    },
    [overlay?.kind, rfWindow, rsiWindow, maOverlayWindow],
  );

  // Clicking an archive streak row: anchor the shading window at the
  // streak's end date, border its detected counterpart on the chart
  // (the PE card's interaction; re-clicking the row clears it).
  const handleStreakRowClick = useCallback(
    (s: DebtYieldStreaksRow) => {
      if (selectedStreak != null && streakKey(selectedStreak) === streakKey(s)) {
        setSelectedStreak(null);
        setStreakAnchorIdx(null);
        return;
      }
      setSelectedStreak(s);
      const idx = obsRows.findIndex((r) => r.date === s.end_date);
      setStreakAnchorIdx(idx >= 0 ? idx : null);
    },
    [selectedStreak, obsRows],
  );

  // ---- AI Ask — the docs-backed specs with the CURRENT picks in state --
  const spec = useDebtDocSpec(
    "ui.debt.roof-floor",
    CGB_INSTRUMENTS,
    rfBuild != null && selected != null
      ? {
          series: `${selected.curveName} ${selected.tenor}`,
          window: rfWindow != null ? `${rfWindow}d` : "off",
          method: RF_METHOD_LABELS[rfEstMethod],
          rsw: rsiWindow != null ? `${rsiWindow}` : "off",
          est_roof: rfBuild.estRoof != null
            ? fmtNum(rfBuild.estRoof, 3)
            : "none at this date/method",
          est_floor: rfBuild.estFloor != null
            ? fmtNum(rfBuild.estFloor, 3)
            : "none at this date/method",
          anchor: rfBuild.anchorDate ?? "—",
        }
      : undefined,
  );
  const streakSpec = useDebtDocSpec(
    "ui.debt.yield-streaks",
    CGB_INSTRUMENTS,
    selected != null
      ? {
          series: `${selected.curveName} ${selected.tenor}`,
          window: streakOverlay?.period != null ? `${streakOverlay.period} obs` : "none",
          tightness: streakOverlay?.pct != null ? `${streakOverlay.pct}%` : "none",
          anchor: streakAnchorIdx != null ? "explicit date" : "latest",
          selected_streak:
            selectedStreak != null
              ? `${selectedStreak.side} ${selectedStreak.start_date}→${selectedStreak.end_date}`
              : "none",
        }
      : undefined,
  );

  const error = registry.error
    ? `Failed to load the roof/floor registry: ${registry.error}`
    : null;
  const rfError = rf.error
    ? `Failed to load roof/floor panels: ${rf.error}`
    : null;
  const streakError = streaks.error
    ? `Failed to load yield streaks: ${streaks.error}`
    : null;
  // The est-level + RSI-state readout at the anchor date.
  const estReadout =
    rfBuild == null || !rfEstOn || rfWindow == null
      ? null
      : rfBuild.estRoof != null && rfBuild.estFloor != null
        ? ` · est ${RF_METHOD_LABELS[rfEstMethod]}: roof ${fmtNum(rfBuild.estRoof, 3)} · floor ${fmtNum(rfBuild.estFloor, 3)}${rfBuild.breached ? " (breached — drawn faded)" : ""}`
        : ` · no ${RF_METHOD_LABELS[rfEstMethod]} estimate at this date — try another method`;
  const rsiReadout =
    rfBuild == null || rsiWindow == null
      ? null
      : rfBuild.recentHigh == null
        ? ` · RSI(${rsiWindow}) — no reading at this date (the bar warms up)`
        : ` · RSI(${rsiWindow}) ${fmtNum(rfBuild.rsi, 1)} vs bar ${fmtNum(rfBuild.rsiBar, 1)} — ${rfBuild.recentHigh ? "RECENTLY HIGH (BUY the bond)" : "not recently high"}`;
  const maReadout =
    rfBuild == null || maOverlayWindow == null
      ? null
      : rfBuild.maValue == null
        ? ` · SMA(${maOverlayWindow}) — no reading at this date (the SMA warms up)`
        : ` · SMA(${maOverlayWindow}) ${fmtNum(rfBuild.maValue, 3)} — ${rfBuild.maState ? "yield ABOVE its SMA (rising-yield arrangement)" : "yield BELOW its SMA (the yield downtrend the bond rides)"}${rfBuild.alignScore != null ? ` · chain y>ma20>ma60>ma120 score ${rfBuild.alignScore}/3` : ""}`;

  // ---- The nav's TENOR next-level row (2026-12-01, user-directed "move
  //      Tenor to classification nav debt scope as the next level
  //      filter"): the picked curve's registry tenors as chips UNDER the
  //      nav's curve row — one per tenor the registry actually holds
  //      (the registry derives its ladder from the sources). Clicking
  //      the picked chip clears back to the default (the 10Y where
  //      present). ----
  const tenorRow = curveSeries.length > 0 ? (
    <ChipRow label="Tenor" chipSize="small">
      {curveSeries.map((s) => (
        <Chip
          key={s.tenor}
          label={s.tenor}
          size="small"
          clickable
          color={selTenor === s.tenor ? "primary" : "default"}
          variant={selTenor === s.tenor ? "filled" : "outlined"}
          onClick={() => setPickedTenor(selTenor === s.tenor ? null : s.tenor)}
          sx={{ fontSize: "0.7rem", height: 22 }}
        />
      ))}
    </ChipRow>
  ) : undefined;

  return (
    <SecNavShell
      nav={nav}
      title="Short-Term Movements (短期高低位)"
      backPath="/analysis/debt"
      backLabel="Back to Debt analyses"
      subtitle="each ChinaBond yield series' short-term movement against its own trailing-year range: the Movements card draws the structural roof/floor anchor lines per window with the quantitative est levels per method, the RSI overlay shades the short-term signal rule's recent-high sessions per RSI window, and the Yield Streaks overlay shades the yield's band-break streaks vs its month-anchored trailing percentile band with the episodes archive (analysis.debt_roof_floor_lines / _estimates + analysis.debt_yield_streaks — the former Series history card folded in here 2026-12-01, the standalone Yield Streaks page 2026-12-06). Pick the curve family → rating curve in the classification nav; the tenor rides the nav's Tenor row"
      refreshTooltip="Refresh the curve tree + the roof/floor + streak registries (bypass cache)"
      errorPrefix="Debt analytics"
      // The card fetches its own rows — keep it mounted (no spinner
      // swap) while the nav tree reloads.
      hideContentWhileLoading={false}
      navRows={tenorRow}
    >
      <Stack spacing={2}>
        {/* ---- The registries' load states ---- */}
        {registry.loading && (
          <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
            <CircularProgress size={28} />
          </Box>
        )}
        {error && (
          <Alert severity="error" variant="filled">
            {error}
          </Alert>
        )}
        {!registry.loading && !error && registryRows.length === 0 && (
          <Alert severity="warning">
            No roof/floor rows — run{" "}
            <code>python -m analysis.debt_analytics</code> to build
            analysis.debt_roof_floor_lines.
          </Alert>
        )}
        {streakOverlay != null && !streaks.loading && !streakError && allStreakRows.length === 0 && (
          <Alert severity="warning">
            No yield streak rows — run{" "}
            <code>python -m analysis.debt_analytics</code> to build
            analysis.debt_yield_streaks.
          </Alert>
        )}

        {/* ---- Card: Movements (RSI vs Roof/Floor Trendlines vs Yield
                Streaks — mutually exclusive overlays on the yield) ---- */}
        {curveSeries.length > 0 && (
          <ChartCard
            title="Movements"
            subtitle={
              selected != null
                ? rfWindow != null
                  ? `${selected.curveName} · ${selected.tenor} — the window's roof (top + 2nd yield highs) / floor lines at the anchor date, every level a YIELD level: a yield pressing its roof = rates stretched HIGH = the bond at its year-LOW price`
                  : rsiWindow != null
                    ? `${selected.curveName} · ${selected.tenor} — Wilder RSI(${rsiWindow}) of the yield vs its shifted top-2% bar (shaded runs = recent-high sessions, the short-term signal rule's entry sharpener)`
                    : maOverlayWindow != null
                      ? `${selected.curveName} · ${selected.tenor} — the yield vs its SMA(${maOverlayWindow}) (the debt-sized MA set 20/60/120 — the 2026-12-16 study: the debt chain outreads the equity ma5 chain on every stat): shaded runs = the yield above its SMA (the rising-yield arrangement)`
                      : streakOverlay != null
                        ? `${selected.curveName} · ${selected.tenor} — the yield vs its month-anchored trailing ${streakOverlay.period ?? "—"}-obs top/bottom ${streakOverlay.pct ?? "—"}% band: a HIGH streak = the yield stretched vs its own history, a LOW streak = compressed`
                        : `${selected.curveName} · ${selected.tenor} — daily ChinaBond yield series`
                : undefined
            }
          >
            <Stack spacing={0.5} sx={{ mb: 1.5 }}>
              {/* Button group 1: RSI (the rsi30 / rsi25 rule windows +
                  the Top-% history-rank shade row — exact mirror of
                  MaSpread's RsiTrendsSection; mutually exclusive with
                  Roof/Floor Trendlines and Yield Streaks; clicking any
                  chip here auto-unticks the other groups) + the UNITS
                  sub-row (what ONE shade unit is: dates | periods — the
                  incremental period counter; switching to periods
                  fetches the count per series + pct + fill order, the
                  spinner rides the row). */}
              <Box sx={PERIOD_GRID_SX}>
                <SectionLabel
                  docId="ui.debt.group.rsi"
                  active={rsiWindow != null || rsiTopPct != null}
                />
                {RF_RSI_WINDOWS.map((w, col) => (
                  <Chip
                    key={w}
                    label={`RSI ${w}`}
                    size="small"
                    clickable
                    color={rsiWindow === w ? "primary" : "default"}
                    variant={rsiWindow === w ? "filled" : "outlined"}
                    onClick={() => handleRsiClick(w)}
                    sx={{ gridColumn: col + 3, ...PERIOD_CHIP_SX }}
                  />
                ))}
                {RF_RSI_TOP_PCTS.map((p, col) => (
                  <Chip
                    key={p}
                    label={`${Math.round(p * 100)}%`}
                    size="small"
                    clickable
                    color={rsiTopPct === p ? "primary" : "default"}
                    variant={rsiTopPct === p ? "filled" : "outlined"}
                    onClick={() => handleRsiPctClick(p)}
                    sx={{ gridColumn: col + 3, ...PERIOD_CHIP_SX }}
                  />
                ))}
                {(rsiWindow != null || rsiTopPct != null) && (
                  <>
                    <Typography
                      variant="caption"
                      color="text.secondary"
                      sx={{
                        gridColumn: "1 / span 2",
                        fontSize: "0.7rem",
                        alignSelf: "center",
                      }}
                    >
                      units
                    </Typography>
                    <Chip
                      label="dates"
                      size="small"
                      clickable
                      color={rsiUnits === "dates" ? "primary" : "default"}
                      variant={rsiUnits === "dates" ? "filled" : "outlined"}
                      onClick={() => handleRsiUnitsClick("dates")}
                      sx={{ gridColumn: 3, ...PERIOD_CHIP_SX }}
                    />
                    <Chip
                      label="periods"
                      size="small"
                      clickable
                      color={rsiUnits === "periods" ? "primary" : "default"}
                      variant={rsiUnits === "periods" ? "filled" : "outlined"}
                      onClick={() => handleRsiUnitsClick("periods")}
                      sx={{ gridColumn: 4, ...PERIOD_CHIP_SX }}
                    />
                    {periods.loading && (
                      <CircularProgress
                        size={14}
                        sx={{ gridColumn: 5, alignSelf: "center" }}
                      />
                    )}
                  </>
                )}
              </Box>
              {/* Button group 2: Roof/Floor Trendlines (mutually exclusive
                  with RSI + Yield Streaks) — the Est-levels toggle rides
                  column 1 while a window is picked (the MaSpread
                  RoofFloorSection arrangement), the window chips follow,
                  and the est-method picker is the section's sub-row
                  below. */}
              <Box sx={PERIOD_GRID_SX}>
                <SectionLabel
                  docId="ui.debt.group.roofFloor"
                  active={rfWindow != null}
                />
                {rfWindow != null && (
                  <Chip
                    label="Est levels"
                    size="small"
                    clickable
                    color={rfEstOn ? "secondary" : "default"}
                    variant={rfEstOn ? "filled" : "outlined"}
                    onClick={() => setRfEstOn((v) => !v)}
                    sx={{ gridColumn: 1, ...PERIOD_CHIP_SX }}
                  />
                )}
                {RF_WINDOWS.map((w, col) => (
                  <Chip
                    key={w}
                    label={`${w}d`}
                    size="small"
                    clickable
                    color={rfWindow === w ? "primary" : "default"}
                    variant={rfWindow === w ? "filled" : "outlined"}
                    onClick={() => handleRfWindowClick(w)}
                    sx={{ gridColumn: col + 3, ...PERIOD_CHIP_SX }}
                  />
                ))}
              </Box>
              {/* Button group 3: MA Trend (2026-12-16, the debt-window
                  study — the yield's SMA at the DEBT-SIZED windows
                  20/60/120, the debt chain y>ma20>ma60>ma120 outreading
                  the equity ma5 chain; mutually exclusive with RSI /
                  Roof/Floor / Yield Streaks): one chip draws that SMA
                  line and shades the above-MA runs (no plot markers —
                  user-directed 2026-12-17). */}
              <Box sx={PERIOD_GRID_SX}>
                <SectionLabel
                  docId="ui.debt.group.maTrend"
                  active={maOverlayWindow != null}
                />
                {RF_MA_WINDOWS.map((w, col) => (
                  <Chip
                    key={w}
                    label={`MA ${w}`}
                    size="small"
                    clickable
                    color={maOverlayWindow === w ? "primary" : "default"}
                    variant={maOverlayWindow === w ? "filled" : "outlined"}
                    onClick={() => handleMaClick(w)}
                    sx={{ gridColumn: col + 3, ...PERIOD_CHIP_SX }}
                  />
                ))}
              </Box>
              {/* Button group 4: Yield Streaks (band-break; mutually
                  exclusive with RSI + Roof/Floor Trendlines — the PE
                  card's Valuation Streaks pattern on the yield; the
                  standalone Yield Streaks page folded in here
                  2026-12-06). Row 1 = the band's Window chips (lookback,
                  published obs), row 2 = its Tightness chips (percentile
                  edge). */}
              <Box sx={PERIOD_GRID_SX}>
                <SectionLabel
                  docId="ui.debt.group.yieldStreaks"
                  active={streakOverlay != null}
                />
                {STREAK_PERIODS.map((w, col) => (
                  <Chip
                    key={w}
                    label={`${w}d`}
                    size="small"
                    clickable
                    color={streakOverlay?.period === w ? "primary" : "default"}
                    variant={streakOverlay?.period === w ? "filled" : "outlined"}
                    onClick={() => handleStreakWindowClick(w)}
                    sx={{ gridColumn: col + 3, ...PERIOD_CHIP_SX }}
                  />
                ))}
                {STREAK_PCTS.map((p, col) => (
                  <Chip
                    key={p}
                    label={`${p}%`}
                    size="small"
                    clickable
                    color={streakOverlay?.pct === p ? "primary" : "default"}
                    variant={streakOverlay?.pct === p ? "filled" : "outlined"}
                    onClick={() => handleStreakPctClick(p)}
                    sx={{ gridColumn: col + 3, ...PERIOD_CHIP_SX }}
                  />
                ))}
              </Box>
              {/* The est-method picker row (the Roof/Floor section's
                  sub-row — shown while the toggle is on and a window is
                  picked). */}
              {rfEstOn && rfWindow != null && (
                <Box sx={{ ...PERIOD_GRID_SX, pl: 1 }}>
                  <Typography
                    variant="caption"
                    color="text.secondary"
                    sx={{
                      gridColumn: "1 / span 2",
                      fontSize: "0.7rem",
                      alignSelf: "center",
                    }}
                  >
                    est method
                  </Typography>
                  {(ROOF_FLOOR_ESTIMATE_METHODS as readonly RoofFloorEstimateMethod[]).map((m, col) => (
                    <Chip
                      key={m}
                      label={RF_METHOD_LABELS[m]}
                      size="small"
                      clickable
                      color={rfEstMethod === m ? "secondary" : "default"}
                      variant={rfEstMethod === m ? "filled" : "outlined"}
                      onClick={() => setRfEstMethod(m)}
                      sx={{ gridColumn: col + 3, ...PERIOD_CHIP_SX }}
                    />
                  ))}
                </Box>
              )}
              {rfWindow == null && rsiWindow == null && maOverlayWindow == null && streakOverlay == null && (
                <Typography variant="caption" color="text.secondary" sx={{ display: "block", fontSize: "0.65rem" }}>
                  pick an RSI, Roof/Floor Trendlines, MA Trend or Yield Streaks control above to draw its overlay
                </Typography>
              )}
              {rfBuild != null && rfWindow != null && (
                <Typography variant="caption" color="text.secondary" sx={{ display: "block", fontSize: "0.65rem" }}>
                  {`anchor ${rfBuild.anchorDate ?? "—"} · window ${
                    rfBuild.windowLen < rfWindow
                      ? `${rfBuild.windowLen}/${rfWindow}`
                      : rfWindow
                  }d`}
                  {estReadout}
                  {` · Δ right axis: bp from the LAST anchor · click a date on the chart to move the anchor`}
                </Typography>
              )}
              {rfBuild != null && (rsiWindow != null || rsiTopPct != null) && (
                <Typography variant="caption" color="text.secondary" sx={{ display: "block", fontSize: "0.65rem" }}>
                  {rsiTopPct != null
                    ? rsiUnits === "periods"
                      ? `Top ${Math.round(rsiTopPct * 100)}% in PERIOD units${rsiPeriodMeta != null ? ` — the target is ${Math.round(rsiTopPct * 500) / 10}% + ${Math.round(rsiTopPct * 500) / 10}% of ${rsiPeriodMeta.biz_days} biz days = ${rsiPeriodMeta.target_periods} rise + ${rsiPeriodMeta.target_periods} drop periods (≤5 consecutive same-side days each); the counter started at the ${Math.round(rsiTopPct * 100)}% day threshold and widened it to ${Math.round(rsiPeriodMeta.day_pct * 100)}%${rsiPeriodMeta.reached ? "" : " (the 100% cap — target short)"}: ${rsiPeriodMeta.rise_periods} rise + ${rsiPeriodMeta.drop_periods} drop periods over ${rsiPeriodMeta.days} days (the date mode's cutoff shades only the top/bottom ${Math.round(rsiTopPct * 500) / 10}% of days)` : ""} · fill ${rsiFillWindows.join(" → ")} — a later window only adds dates no earlier one covered · green = rates high / bond low, red = rates low / bond high`
                      : `Top ${Math.round(rsiTopPct * 100)}% split — green bands where yield RSI ranked within top ${Math.round(rsiTopPct * 500) / 10}% (rates high / bond low), red within bottom ${Math.round(rsiTopPct * 500) / 10}% (rates low / bond high) of ${rsiWindow != null ? `RSI(${rsiWindow})` : "RSI(30/25/6)"} history`
                    : ""}
                  {rsiWindow != null
                    ? `${rsiTopPct != null ? " · " : ""}anchor ${rfBuild.anchorDate ?? "—"}${rsiReadout ?? ""} · RSI right axis: 0–100 · click a date to inspect`
                    : rsiUnits === "periods"
                      ? " · pick an RSI window above to lead the fill and draw the RSI line"
                      : " · pick an RSI window above to scope the ranks and draw the RSI line"}
                </Typography>
              )}
              {rfBuild != null && maOverlayWindow != null && (
                <Typography variant="caption" color="text.secondary" sx={{ display: "block", fontSize: "0.65rem" }}>
                  {`anchor ${rfBuild.anchorDate ?? "—"}${maReadout ?? ""} · click a date to inspect`}
                </Typography>
              )}
              {streakOverlay != null && (
                <Typography variant="caption" color="text.secondary" sx={{ display: "block", fontSize: "0.65rem" }}>
                  {streakOverlay.period != null && streakOverlay.pct != null && selected != null
                    ? `${selected.tenor} yield breaks its trailing ${streakOverlay.period}-obs top/bottom ${streakOverlay.pct}% band (each day vs its own month's band · ≤${STREAK_GAP_TOLERANCE}-obs in-band gaps bridged) · ${
                        selectedStreaks.length === 0
                          ? "no streaks for this combo"
                          : `high ${streakSummary?.high} · low ${streakSummary?.low}`
                      }${
                        streakBuild?.win != null
                          ? ` · light purple/yellow = the anchor window's zones (${streakBuild.win.startDate} → ${streakBuild.win.endDate}), darker = break streaks vs that static edge (≤${STREAK_GAP_TOLERANCE}-obs bridge · high ${streakBuild.streaks?.high.length ?? 0} / low ${streakBuild.streaks?.low.length ?? 0})${
                              selectedStreak != null
                                ? ` · selected ${selectedStreak.side} ${selectedStreak.start_date}→${selectedStreak.end_date}${streakBuild.emphasized ? " (bordered)" : " — not a break vs this static edge"}`
                                : streakAnchorIdx != null
                                  ? ` · anchored to ${streakBuild.win.endDate} (click again to clear)`
                                  : " · click a streak row or a chart date to anchor"
                            }`
                          : ""
                      }`
                    : "pick a Window + Tightness above to draw the band-break shading"}
                </Typography>
              )}
            </Stack>
            <MovementsChart
              mode={streakOverlay != null ? "streak" : rfWindow != null ? "rf" : rsiWindow != null ? "rsi" : maOverlayWindow != null ? "ma" : "plain"}
              rows={lines}
              build={rfBuild}
              rfWindow={rfWindow}
              rsiWindow={rsiWindow}
              streakBuild={streakBuild}
              streakPeriod={streakOverlay?.period ?? null}
              streakPct={streakOverlay?.pct ?? null}
              streakSpec={streakSpec}
              loading={
                rf.loading ||
                registry.loading ||
                (streakOverlay != null && streaks.loading) ||
                (rsiUnits === "periods" && periods.loading)
              }
              error={streakOverlay != null ? (streakError ?? rfError) : rfError}
              aligned={rfAligned}
              hasPick={selCurve != null && selTenor != null}
              tenorLabel={selected != null ? `${selected.curveName} · ${selected.tenor}` : null}
              spec={spec}
              onCanvasClick={handleCanvasClick}
            />
            {/* ---- The DB archive (the selected combo's episodes — the
                    Yield Streaks overlay) ---- */}
            {streakOverlay?.period != null && streakOverlay?.pct != null && selectedStreaks.length > 0 && (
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
            {streakOverlay?.period != null && streakOverlay?.pct != null && selectedStreaks.length > STREAK_TABLE_CAP && (
              <Typography
                variant="caption"
                color="text.secondary"
                sx={{ display: "block", fontSize: "0.65rem" }}
              >
                showing the {STREAK_TABLE_CAP} most recent of{" "}
                {selectedStreaks.length} streaks
              </Typography>
            )}
          </ChartCard>
        )}
      </Stack>
    </SecNavShell>
  );
}

/** The Movements chart (the page's single chart — the slider owner).
 *  The theme reads through the reactive hook (never a prop-threaded
 *  mode) per ui-charts; the option arrives built from the page. The
 *  mode picks the rendering: the roof/floor / RSI views share the
 *  roof/floor build (height 480), the streak view draws the band-break
 *  shading (height 320 — the PE card's proportions). */
function MovementsChart(props: {
  mode: "rf" | "rsi" | "ma" | "streak" | "plain";
  rows: DebtRoofFloorLinesRow[];
  build: ReturnType<typeof buildRoofFloorOption> | null;
  rfWindow: DebtRfLineWindow | null;
  rsiWindow: DebtRsiWindow | null;
  streakBuild: ReturnType<typeof buildStreakChartOption> | null;
  streakPeriod: number | null;
  streakPct: number | null;
  streakSpec: ReturnType<typeof useDebtDocSpec>;
  loading: boolean;
  error: string | null;
  aligned: boolean;
  hasPick: boolean;
  tenorLabel: string | null;
  spec: ReturnType<typeof useDebtDocSpec>;
  onCanvasClick: (dataIndex: number) => void;
}) {
  const streak = props.mode === "streak";
  const maMode = props.mode === "ma" ? (props.build?.option != null ? "ma" : "ma-idle") : null;
  const caption = streak
    ? "Band-break streak shading"
    : props.rfWindow != null
      ? "Roof/floor anchor lines · est levels"
      : props.rsiWindow != null
        ? `RSI(${props.rsiWindow}) state`
        : maMode != null
          ? "MA trend · alignment stack"
          : "Yield series";
  const note = streak
    ? props.streakBuild != null && props.tenorLabel != null
      ? `${props.tenorLabel} yield (%) · light zones = the anchor window's top/bottom ${props.streakPct ?? "—"}% band, darker = break streaks vs that static edge`
      : props.tenorLabel != null
        ? "pick a Window + Tightness above"
        : "pick a curve in the classification nav above"
    : props.build != null
      ? props.rfWindow != null
        ? `est levels @ ${props.build.anchorDate ?? "—"} · Δ from the LAST roof/floor anchor on the right axis (bp)`
        : props.rsiWindow != null
          ? `Wilder RSI(${props.rsiWindow}) vs shifted top-2% bar on the right axis · shaded = recent-high sessions`
          : props.build.option != null && maMode === "ma"
            ? `SMA line on the yield axis · shaded = above-MA runs`
            : "pick an RSI, MA or Roof/Floor window above"
      : props.hasPick
        ? (props.aligned ? "pick a window above" : "roof/floor rows misaligned — refresh")
        : "pick a curve + tenor above";
  const emptyText = streak
    ? !props.hasPick
      ? "Pick a curve from the classification nav above (L3 Debt chips)"
      : props.rows.length === 0
        ? "No yield rows for this series"
        : "Pick a Window + Tightness above"
    : !props.hasPick
      ? "Pick a curve from the classification nav above (L3 Debt chips)"
      : props.rows.length === 0
        ? "No roof/floor rows for this series"
        : "Pick a window above";
  return (
    <DebtSubChart
      caption={caption}
      note={note}
      option={streak ? (props.streakBuild?.option ?? null) : (props.build?.option ?? null)}
      loading={props.loading}
      error={props.error}
      emptyText={emptyText}
      height={streak ? 320 : 480}
      aiAskTitle={streak ? "Debt — yield streaks (band-break)" : "Debt — Movements (短期高低位)"}
      aiAskSubtitle={
        streak
          ? props.streakBuild != null && props.tenorLabel != null
            ? `the yield vs its trailing ${props.streakPeriod ?? "—"}-obs top/bottom ${props.streakPct ?? "—"}% band`
            : undefined
          : props.build != null
            ? props.rfWindow != null
              ? "the window's roof/floor anchor lines + est levels at the anchor date"
              : props.rsiWindow != null
                ? `Wilder RSI(${props.rsiWindow}) recent-high state at the anchor date`
                : props.mode === "ma"
                  ? "the debt-sized SMA overlay (above-MA runs shaded)"
                  : "daily yield series"
            : undefined
      }
      aiAskSpec={
        streak
          ? props.streakBuild != null && props.streakBuild.win != null
            ? props.streakSpec
            : null
          : props.build != null
            ? props.spec
            : null
      }
      onCanvasClick={props.onCanvasClick}
    />
  );
}
