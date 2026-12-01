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
 * The page is ONE card over one pick (the curve from the
 * classification nav, the tenor from the registry's chip row):
 *   Roof/Floor Trendlines   — the MA-Spread roof/floor stack on the
 *                             yield (the window's High/Low envelope,
 *                             the two anchor trendlines — click a date
 *                             on the chart to move the anchor — the
 *                             Δ-since-last-anchor pair in bp on the
 *                             right axis, the Est-levels overlay per
 *                             method) PLUS the RSI State overlay (the
 *                             rule's recent-high gauge: the state-on
 *                             runs shaded, the Wilder RSI line + its
 *                             shifted top-2% bar on the second right
 *                             axis; the rsi30 / rsi25 button group
 *                             picks the window)
 *                             (analysis.debt_roof_floor_lines /
 *                             _estimates).
 *
 * The section rows follow the MaSpread arrangement (the shared
 * period-grid kit + the section labels' docs-backed InfoMarks —
 * ui.debt.group.*).
 *
 * Nav (2026-11-30, the debt-only pages' rule): the shared debt-mode
 * classification nav over the ChinaBond yield-curve tree — L1 risk
 * class → L2 curve family → the rating curve (L3) — scoped to the
 * curves the roof/floor registry holds rows for (every other curve chip
 * renders disabled with the reason). The pick IS the series' curve;
 * the TENOR — the registry's other axis, not part of the
 * classification — stays the card's own chip row (the Yield Streaks
 * page's rule). See ./navScope.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Box,
  Chip,
  CircularProgress,
  Stack,
  Typography,
} from "@mui/material";
import ChartCard from "@/shared/components/ChartCard";
import { useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import { SectionLabel } from "@/shared/components/section-label/SectionLabel";
import { PERIOD_GRID_SX, PERIOD_CHIP_SX } from "@/shared/components/period-grid";
import { ChipRow } from "@/shared/components/sec-classification/ChipRow";
import { fetchDebtRoofFloor, fetchDebtRoofFloorRegistry } from "@/lib/api-client";
import { fmtNum } from "@/lib/series";
import { ROOF_FLOOR_ESTIMATE_METHODS } from "@shared/types";
import type {
  DebtRfLineWindow,
  DebtRoofFloorLinesRow,
  RoofFloorEstimateMethod,
} from "@shared/types";
import { SecNavShell } from "@/shared/components/sec-nav";
import { CGB_INSTRUMENTS, useDebtDocSpec } from "./specs";
import DebtSubChart from "./DebtSubChart";
import { useDebtCurveNav } from "./navScope";
import {
  buildRoofFloorOption,
  RF_DEFAULT_METHOD,
  RF_DEFAULT_RSI_WINDOW,
  RF_DEFAULT_WINDOW,
  RF_METHOD_LABELS,
  RF_RSI_WINDOWS,
  RF_WINDOWS,
  type DebtRsiWindow,
} from "./chartOption/roofFloorOption";

/** Identity-stable memo input (a fresh [] per render dirties the memos). */
const NO_ROWS: DebtRoofFloorLinesRow[] = [];

/** One pickable series of the roof/floor registry (the curves × tenors
 *  the table actually holds rows for). */
interface MovementSeries {
  curve: string;
  curveName: string;
  tenor: string;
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
  //      the default (the 10Y where present — the Yield Streaks rule). ----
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
      : has("10y")
        ? "10y"
        : curveSeries[0].tenor;
    return curveSeries.find((s) => s.tenor === tenor) ?? curveSeries[0];
  }, [curveSeries, pickedTenor]);
  const selTenor = selected?.tenor ?? null;

  // Reset the tenor pick when the curve changes (the new curve's tenor
  // list is a different registry axis).
  useEffect(() => {
    setPickedTenor(null);
  }, [selCurve]);

  // ---- Roof/Floor state — the window pick, the Est-levels toggle +
  //      method, the RSI State window (the rsi30/25 button group; null =
  //      the overlay off), and the anchor date (the clicked row; null =
  //      the latest). The roof/floor fetch rides the same registryKey
  //      refresh as the registry. ----
  const [rfWindow, setRfWindow] = useState<DebtRfLineWindow | null>(
    RF_DEFAULT_WINDOW,
  );
  const [rfEstOn, setRfEstOn] = useState(true);
  const [rfEstMethod, setRfEstMethod] = useState<RoofFloorEstimateMethod>(
    RF_DEFAULT_METHOD,
  );
  const [rsiWindow, setRsiWindow] = useState<DebtRsiWindow | null>(
    RF_DEFAULT_RSI_WINDOW,
  );
  const [anchorIdx, setAnchorIdx] = useState<number | null>(null);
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
  const rfAligned = useMemo(
    () =>
      rf.data != null &&
      lines.length > 0 &&
      rf.data.estimates.length === lines.length,
    [rf.data, lines.length],
  );
  // The anchor date is a row of the series — a curve/tenor switch
  // invalidates it (a different date axis).
  useEffect(() => {
    setAnchorIdx(null);
  }, [selCurve, selTenor]);

  // ---- The chart — the page's single card, so it owns the shared
  //      time window's slider (time-slider-dev; no sibling to broadcast
  //      to). ----
  const themeMode = useChartThemeMode();
  const rfBuild = useMemo(() => {
    if (!(rfAligned && rf.data != null && rfWindow != null)) return null;
    return buildRoofFloorOption(
      {
        rows: lines,
        estimates: rf.data.estimates,
        window: rfWindow,
        estOn: rfEstOn,
        estMethod: rfEstMethod,
        rsiWindow,
        anchorIdx,
      },
      themeMode,
    );
  }, [rfAligned, rf.data, lines, rfWindow, rfEstOn, rfEstMethod, rsiWindow, anchorIdx, themeMode]);

  // Canvas-level click on the chart: move the anchor date (clicking the
  // already-selected date clears it — back to latest).
  const handleCanvasClick = useCallback(
    (dataIdx: number) => {
      if (rfWindow == null) return;
      setAnchorIdx((prev) => (prev === dataIdx ? null : dataIdx));
    },
    [rfWindow],
  );

  // ---- AI Ask — the docs-backed spec with the CURRENT picks in state --
  const spec = useDebtDocSpec(    "ui.debt.roof-floor",
    CGB_INSTRUMENTS,
    rfBuild != null && selected != null
      ? {
          series: `${selected.curveName} ${selected.tenor}`,
          window: `${rfWindow}d`,
          method: RF_METHOD_LABELS[rfEstMethod],
          rsw: `${rsiWindow ?? RF_DEFAULT_RSI_WINDOW}`,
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

  const error = registry.error
    ? `Failed to load the roof/floor registry: ${registry.error}`
    : null;
  const rfError = rf.error
    ? `Failed to load roof/floor panels: ${rf.error}`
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
      subtitle="each ChinaBond yield series' short-term movement against its own trailing-year range: the Movements card draws the structural roof/floor anchor lines per window with the quantitative est levels per method, and the RSI overlay shades the short-term signal rule's recent-high sessions per RSI window (analysis.debt_roof_floor_lines / _estimates — the former Series history card and its table folded in here 2026-12-01). Pick the curve family → rating curve in the classification nav; the tenor rides the nav's Tenor row"
      refreshTooltip="Refresh the curve tree + the roof/floor registry (bypass cache)"
      errorPrefix="Debt analytics"
      // The card fetches its own rows — keep it mounted (no spinner
      // swap) while the nav tree reloads.
      hideContentWhileLoading={false}
      navRows={tenorRow}
    >
      <Stack spacing={2}>
        {/* ---- The registry's load states ---- */}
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

        {/* ---- Card: Movements (the MA-Spread stack + the RSI State
                overlay on the yield) ---- */}
        {curveSeries.length > 0 && (
          <ChartCard
            title="Movements"
            subtitle={
              selected != null && rfWindow != null
                ? `${selected.curveName} · ${selected.tenor} — the window's roof (top + 2nd yield highs) / floor lines at the anchor date, every level a YIELD level: a yield pressing its roof = rates stretched HIGH = the bond at its year-LOW price`
                : undefined
            }
          >
            <Stack spacing={0.5} sx={{ mb: 1.5 }}>
              {/* Button group 1: RSI (the rsi30 / rsi25 rule windows;
                  clicking the picked one toggles the overlay off — the
                  window chips' rule). The TENOR pick lives in the NAV
                  (its Tenor row — the registry's other axis). */}
              <Box sx={PERIOD_GRID_SX}>
                <SectionLabel
                  docId="ui.debt.group.rsi"
                  active={rsiWindow != null}
                />
                {RF_RSI_WINDOWS.map((w, col) => (
                  <Chip
                    key={w}
                    label={`RSI ${w}`}
                    size="small"
                    clickable
                    color={rsiWindow === w ? "secondary" : "default"}
                    variant={rsiWindow === w ? "filled" : "outlined"}
                    onClick={() =>
                      setRsiWindow((prev) => (prev === w ? null : w))}
                    sx={{ gridColumn: col + 3, ...PERIOD_CHIP_SX }}
                  />
                ))}
              </Box>
              {/* Button group 2: Roof/Floor Trendlines — the Est-levels
                  toggle rides column 1 while a window is picked (the
                  MaSpread RoofFloorSection arrangement), the window
                  chips follow, and the est-method picker is the
                  section's sub-row below. */}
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
                    onClick={() => setRfWindow((prev) => (prev === w ? null : w))}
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
              {rfWindow == null && (
                <Typography variant="caption" color="text.secondary" sx={{ display: "block", fontSize: "0.65rem" }}>
                  pick a window above to draw the roof/floor lines
                </Typography>
              )}
              {rfBuild != null && (
                <Typography variant="caption" color="text.secondary" sx={{ display: "block", fontSize: "0.65rem" }}>
                  {`anchor ${rfBuild.anchorDate ?? "—"} · window ${
                    rfBuild.windowLen < (rfWindow ?? 0)
                      ? `${rfBuild.windowLen}/${rfWindow}`
                      : rfWindow
                  }d`}
                  {estReadout}
                  {rsiReadout}
                  {` · Δ right axis: bp from the LAST anchor · click a date on the chart to move the anchor`}
                </Typography>
              )}
            </Stack>
            <RfChart
              rows={lines}
              build={rfBuild}
              loading={rf.loading || registry.loading}
              error={rfError}
              aligned={rfAligned}
              hasPick={selCurve != null && selTenor != null}
              spec={spec}
              onCanvasClick={handleCanvasClick}
            />
          </ChartCard>
        )}
      </Stack>
    </SecNavShell>
  );
}

/** The roof/floor chart (the page's single chart — the slider owner).
 *  The theme reads through the reactive hook (never a prop-threaded
 *  mode) per ui-charts; the option arrives built from the page. */
function RfChart(props: {
  rows: DebtRoofFloorLinesRow[];
  build: ReturnType<typeof buildRoofFloorOption> | null;
  loading: boolean;
  error: string | null;
  aligned: boolean;
  hasPick: boolean;
  spec: ReturnType<typeof useDebtDocSpec>;
  onCanvasClick: (dataIndex: number) => void;
}) {
  const note = props.build != null
    ? `est levels @ ${props.build.anchorDate ?? "—"} · Δ from the LAST roof/floor anchor on the right axis (bp)`
    : props.hasPick
      ? (props.aligned ? "pick a window above" : "roof/floor rows misaligned — refresh")
      : "pick a curve + tenor above";
  return (
    <DebtSubChart
      caption="Roof/floor anchor lines · est levels · RSI state"
      note={note}
      option={props.build?.option ?? null}
      loading={props.loading}
      error={props.error}
      emptyText={
        !props.hasPick
          ? "Pick a curve from the classification nav above (L3 Debt chips)"
          : props.rows.length === 0
            ? "No roof/floor rows for this series"
            : "Pick a window above"
      }
      height={480}
      aiAskTitle="Debt — Roof/Floor Trendlines (短期高低位)"
      aiAskSubtitle={
        props.build != null
          ? "the window's roof/floor anchor lines + the est levels + the RSI recent-high state at the anchor date"
          : undefined
      }
      aiAskSpec={props.build != null ? props.spec : null}
      onCanvasClick={props.onCanvasClick}
    />
  );
}
