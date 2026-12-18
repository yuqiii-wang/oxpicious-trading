/**
 * createForecastRuleFamily — the ONE factory behind the forecast-rule
 * pages (2026-12-14, user-directed "refactor and simplify analysis
 * signals risks to reference valuation rules"): binds a family's
 * configuration (its side vocabulary, label registries, fetchers, run
 * module, chart axis words, AI-ask spec) into the FOUR surfaces every
 * forecast page renders — the rules panel above the chart, the curves
 * chart (one curve per rule), the performance history below it, and the
 * per-security host panel that wires them. The Signals Valuation and
 * Risks pages were nine near-copy file pairs; each is now one config
 * module over this factory. The family's API payloads keep their own
 * key names — the config's fetchers map them into the kit's canonical
 * row shapes (./types) once at the fetch boundary.
 *
 * The produced components are module-scope singletons per family (the
 * factory runs once at import), so their props stay identity-stable for
 * the memoized chart option and the ExpandedTable expansion slot.
 */
import type { ComponentType, ReactNode } from "react";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Box,
  CircularProgress,
  IconButton,
  MenuItem,
  Paper,
  Select,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Typography,
} from "@mui/material";
import { SignalPopulationToggles } from "@/shared/components/signal-code-trend";
import {
  BaseChart,
  useChartData,
  useChartThemeMode,
  type BaseChartProps,
} from "@/shared/charts/base-chart";
import AnalysisRunButton from "@/components/AnalysisRunButton";
import { invalidateCacheForPrefix } from "@/lib/api-client";
import type { RunnableAnalysisModule } from "@/lib/api-client";
import ExpandedTable, {
  type ExpandedTableColumn,
} from "@/shared/components/ExpandedTable";
import { fmtDate } from "@/shared/datetime";
import OhlcModeToggle from "@/shared/components/OhlcModeToggle";
import type { OhlcMode } from "@/lib/ohlc";
import ChevronLeft from "@mui/icons-material/ChevronLeft";
import ChevronRight from "@mui/icons-material/ChevronRight";
import ForecastSideChip from "./ForecastSideChip";
import {
  fmtMeasure,
  fmtMeasurePlain,
  forecastRuleKey,
  forecastRuleName,
  formatCurveValue,
  measureUnitWord,
  runMinRows,
  runWindowState,
  snapshotAsOf,
  snapshotDates,
  snapshotHorizons,
  snapshotSubTypes,
} from "./forecastMeta";
import {
  buildForecastCurvesOption,
  curveReadValue,
  type CurveYearPage,
  type ForecastCurvesChartConfig,
} from "./forecastCurvesOption";
import {
  forecastRuleDetails,
  type ForecastDetailsConfig,
} from "./forecastRuleDetails";
import type {
  AiAskSpec,
  ForecastAiAskBuilder,
  ForecastCurve,
  ForecastCurvesData,
  ForecastPerfData,
  ForecastPerfRow,
  ForecastReading,
  ForecastRule,
  ForecastZones,
} from "./types";

/** The family configuration — everything that used to differ between
 *  the near-copy file pairs. */
export interface ForecastFamilyConfig<Side extends string, SecType extends string>
  extends ForecastDetailsConfig {
  /** The family's word ("valuation" / "risk") — the freshness line and
   *  the chart titles. */
  familyWord: string;
  /** The SIDES in display order, with their chip words and hues. */
  sides: readonly Side[];
  sideChipLabel: Record<Side, string>;
  sideChipTone: (side: Side) => "success" | "error";
  /** The per-side reading word beside the chip (the document's own
   *  anchor: cheap end / leveraged end / side_words). */
  sideWord: (
    side: Side,
    reading: ForecastReading | null | undefined,
  ) => string;
  /** The type + sub-type label registries (the raw code as fallback). */
  typeLabels: Record<string, string>;
  subTypeLabels: Record<string, string>;
  /** The rules table's caption noun + empty-state note. */
  rulesCaptionNoun: string;
  rulesEmptyNote: ReactNode;
  /** The performance table's two group-header tooltips. */
  perfGroupTips: { curve: string; underlying: string };
  /** The chart's words + axis configuration. */
  chart: ForecastCurvesChartConfig & {
    titleNoun: string;
    emptyWord: string;
    freshnessNoun: string;
  };
  /** The family's AI-ask spec builder. */
  aiAsk: ForecastAiAskBuilder;
  /** The ad-hoc run module + the cache prefix a completed run
   *  invalidates. */
  runModule: RunnableAnalysisModule;
  apiPrefix: string;
  /** The % read's side zones off the picked type's rule rows (the
   *  family's orientation: valuation reads cheap_end, risks the
   *  positional pair). */
  zonesOf: (ruleRows: ForecastRule[]) => ForecastZones | null;
  /** The SECOND chart's title for a (scope, type) — a context chart of
   *  its OWN below the main one, fed by the payload's `reference`
   *  curves (the Risks industry margin view's two exchange balance
   *  curves); null / absent = no second chart. The main chart never
   *  carries the reference curves (2026-12-17 user-directed "migrate
   *  to set up a 2nd plot chart not in the same plot as the industry
   *  margin"). */
  referenceChart?: (secType: SecType, type: string | null) => string | null;
  /** The canonical fetchers (the family maps its payloads). */
  fetchRules: (secType: SecType, code: string) => Promise<ForecastRule[]>;
  fetchCurves: (
    secType: SecType,
    code: string,
    type: string,
  ) => Promise<ForecastCurvesData | null>;
  fetchPerformance: (
    secType: SecType,
    code: string,
    type: string,
  ) => Promise<ForecastPerfData | null>;
}

/** The family object the factory returns — its four surfaces + the
 *  details renderer. */
export interface ForecastFamily<SecType extends string> {
  details: (r: ForecastRule) => ReactNode;
  RulesPanel: ComponentType<{
    rules: ForecastRule[];
    expandedKey: string | null;
    onExpandedKeyChange: (key: string | null) => void;
  }>;
  PerformancePanel: ComponentType<{
    secType: SecType;
    code: string;
    type: string;
    refreshKey: number;
  }>;
  CurvesChart: ComponentType<{
    name: string;
    type: string;
    curves?: ForecastCurve[];
    zones?: ForecastZones | null;
    children?: ReactNode;
  } & BaseChartProps>;
  Panel: ComponentType<{
    secType: SecType;
    code: string;
    name: string;
    refreshKey: number;
  }>;
}

export function createForecastRuleFamily<
  Side extends string,
  SecType extends string,
>(config: ForecastFamilyConfig<Side, SecType>): ForecastFamily<SecType> {
  const typeLabel = (type: string): string =>
    config.typeLabels[type] ?? type;
  const ruleName = (r: ForecastRule): string =>
    forecastRuleName(config.typeLabels, config.subTypeLabels, r.type, r.sub_type);
  const SideChip = ({ side }: { side: string }): ReactNode => {
    const s = side as Side;
    return (
      <ForecastSideChip
        label={config.sideChipLabel[s] ?? side}
        tone={config.sideChipTone(s)}
      />
    );
  };

  // -- the RULES panel (above the chart) ------------------------------------

  const details = (r: ForecastRule): ReactNode =>
    forecastRuleDetails(r, config);

  function RulesPanel({
    rules,
    expandedKey,
    onExpandedKeyChange,
  }: {
    rules: ForecastRule[];
    expandedKey: string | null;
    onExpandedKeyChange: (key: string | null) => void;
  }) {
    const handleRowClick = useCallback(
      (r: ForecastRule) => {
        const key = forecastRuleKey(r);
        onExpandedKeyChange(expandedKey === key ? null : key);
      },
      [expandedKey, onExpandedKeyChange],
    );

    const columns = useMemo<ExpandedTableColumn<ForecastRule>[]>(() => {
      const muted = { color: "text.secondary" } as const;
      const small = { ...muted, fontSize: "0.68rem" } as const;
      return [
        {
          key: "sub",
          label: "Sub type",
          render: (r) => (
            <Box component="span" sx={{ whiteSpace: "nowrap", fontWeight: 600 }}>
              {ruleName(r)}
            </Box>
          ),
        },
        {
          key: "side",
          label: "Side",
          render: (r) => (
            <Box
              component="span"
              sx={{ display: "inline-flex", flexDirection: "column", gap: 0.25 }}
            >
              {config.sides.map((side) => (
                <Box
                  key={side}
                  component="span"
                  sx={{ display: "inline-flex", alignItems: "center", gap: 0.5 }}
                >
                  <SideChip side={side} />
                  <Box component="span" sx={small}>
                    {config.sideWord(side, r.document?.reading)}
                  </Box>
                </Box>
              ))}
            </Box>
          ),
        },
        {
          key: "curve",
          label: "Curve",
          render: (r) => (
            <Box component="span" sx={{ whiteSpace: "nowrap" }}>
              {r.document?.curve.label ?? "—"}
              {r.document && (
                <Box component="span" sx={{ ...muted, ml: 0.5, fontSize: "0.7rem" }}>
                  · {r.document.curve.source} ({r.document.curve.unit})
                </Box>
              )}
            </Box>
          ),
        },
        {
          key: "params",
          label: "Params",
          render: (r) =>
            Object.keys(r.params).length === 0 ? (
              <Box component="span" sx={muted}>none</Box>
            ) : (
              <Box component="span" sx={{ fontFamily: "monospace", fontSize: "0.7rem" }}>
                {JSON.stringify(r.params)}
              </Box>
            ),
        },
        {
          key: "evidence",
          label: "Evidence",
          render: (r) => {
            // the CURVE target's rows (the underlying dim rides the details
            // + the history panel's own target pick)
            const m = r.performance.filter((p) => p.target === "curve");
            if (m.length === 0) {
              return (
                <Box component="span" sx={muted}>
                  not evaluated
                </Box>
              );
            }
            // the latest date's run — every horizon of the newest month end
            const asOf = snapshotAsOf(m);
            const day = m.filter((p) => p.date === asOf);
            const horizons = snapshotHorizons(day);
            const unitWord = measureUnitWord(day[0].unit);
            const side = day[0].side;
            const empty = day.every((p) => p.fwd_high == null);
            const live = day.some(
              (p) => p.fwd_high != null && p.fwd_rows < p.horizon_rows,
            );
            return (
              <Box
                component="span"
                sx={{ display: "inline-flex", flexDirection: "column", whiteSpace: "nowrap" }}
              >
                <Box
                  component="span"
                  sx={{ display: "inline-flex", alignItems: "center", gap: 0.75 }}
                >
                  {side
                    ? <SideChip side={side} />
                    : <Box component="span" sx={small}>neither side in force</Box>}
                  {asOf && (
                    <Box component="span" sx={small}>on {fmtDate(asOf)}</Box>
                  )}
                </Box>
                <Box
                  component="span"
                  sx={{ display: "inline-flex", alignItems: "baseline", gap: 0.75 }}
                >
                  {horizons.map((h) => {
                    const s = day.find((x) => x.horizon === h);
                    return (
                      <Box
                        key={h}
                        component="span"
                        sx={{ display: "inline-flex", alignItems: "baseline", gap: 0.25 }}
                      >
                        <Box component="span" sx={small}>{h}</Box>
                        <Box component="span" sx={{ fontWeight: 600 }}>
                          {s && s.fwd_high != null && s.fwd_low != null
                            ? `${fmtMeasurePlain(s.fwd_high)}/${fmtMeasurePlain(s.fwd_low)}`
                            : "—"}
                        </Box>
                      </Box>
                    );
                  })}
                  <Box component="span" sx={small}>
                    {empty
                      ? "empty · under 1 month of rows"
                      : `${unitWord} · hi/lo from date${live ? " · live" : ""}`}
                  </Box>
                </Box>
              </Box>
            );
          },
        },
        {
          key: "entry",
          label: "Entry",
          render: (r) => (
            <Typography variant="caption" color="text.secondary">
              {r.rule_entry}
            </Typography>
          ),
        },
      ];
    }, []);

    const nRules = rules.length;
    const nSubs = useMemo(
      () => new Set(rules.map((r) => r.sub_type)).size,
      [rules],
    );
    const asOf = useMemo(
      () => rules.reduce<string | null>(
        (acc, r) => {
          const d = snapshotAsOf(r.performance);
          return acc == null || (d != null && d > acc) ? (d ?? acc) : acc;
        },
        null,
      ),
      [rules],
    );
    const captionType = rules.length > 0 ? typeLabel(rules[0].type) : "";

    return (
      <Paper variant="outlined" sx={{ p: 1.25 }}>
        <Typography
          variant="caption"
          color="text.secondary"
          sx={{ display: "block", mb: 0.75, px: 0.5 }}
        >
          {config.rulesCaptionNoun}
          {captionType && ` · ${captionType}`} · {nSubs} sub · {nRules} rule{nRules === 1 ? "" : "s"} ·{" "}
          latest run {asOf ?? "—"} — click a row for the rule&apos;s spec + latest run
        </Typography>
        <ExpandedTable
          columns={columns}
          rows={rules}
          rowKey={forecastRuleKey}
          maxHeight={260}
          onRowClick={handleRowClick}
          selectedRowKey={expandedKey}
          expandedRowKey={expandedKey}
          expandedContent={details}
          emptyState={
            <Typography variant="body2" color="text.secondary" sx={{ px: 0.5, pb: 1 }}>
              {config.rulesEmptyNote}
            </Typography>
          }
        />
      </Paper>
    );
  }

  // -- the PERFORMANCE panel (below the chart) ------------------------------

  function PerformancePanel({
    secType,
    code,
    type,
    refreshKey,
  }: {
    secType: SecType;
    code: string;
    type: string;
    refreshKey: number;
  }) {
    const perf = useChartData(
      () => config.fetchPerformance(secType, code, type),
      [secType, code, type, refreshKey],
    );
    // useChartData keeps the previous result while the next loads — only
    // the response of THIS security + type is shown
    const rows = useMemo(
      () => (perf.data && perf.data.sec_type === secType &&
        perf.data.code === code && perf.data.type === type
        ? perf.data.rows
        : null),
      [perf.data, secType, code, type],
    );

    // the month-end pick — null = the latest date's run; a pick the current
    // security + type does not carry falls back to the latest too. Both
    // targets share the curve's date grid — one date list over all rows.
    const [picked, setPicked] = useState<string | null>(null);
    const dates = useMemo(() => snapshotDates(rows ?? []), [rows]);
    const latest = dates[0] ?? null;
    const current = picked != null && dates.includes(picked) ? picked : latest;
    const index = current == null ? -1 : dates.indexOf(current);
    const dayRows = useMemo(
      () => (rows && current != null ? rows.filter((r) => r.date === current) : []),
      [rows, current],
    );
    // the side in force on each run date (the pick's labels)
    const sideByDate = useMemo(() => {
      const m = new Map<string, string | null>();
      for (const r of rows ?? []) {
        if (!m.has(r.date)) m.set(r.date, r.side);
      }
      return m;
    }, [rows]);
    const subs = useMemo(() => snapshotSubTypes(dayRows), [dayRows]);
    const unit = dayRows[0]?.unit ?? "pct";
    const evaluated = dayRows[0]?.created_at ?? null;
    const side = dayRows[0]?.side ?? null;
    const minRows = dayRows.length > 0 ? runMinRows(dayRows[0]) : 21;
    // the picked run is EMPTY while every horizon of BOTH targets is — below
    // the one-month minimum of rows, or with nothing usable following the date
    const runEmpty = dayRows.length > 0 && dayRows.every((r) => r.fwd_high == null);
    const runUnderMin = dayRows.length > 0 && dayRows.every((r) => r.fwd_rows < minRows);

    const cell = { px: 1, py: 0.3, whiteSpace: "nowrap" } as const;
    const muted = { color: "text.secondary" } as const;
    const num = { fontWeight: 600 } as const;
    const head = { ...cell, color: "text.secondary", fontWeight: 600 } as const;
    const line = { ...cell, borderBottom: "none" } as const;
    const days = { ...cell, ...muted, fontSize: "0.7rem" } as const;
    const groupHead = { ...head, textAlign: "center" as const, borderBottom: "none", pb: 0 };
    const daysTitle =
      "Grid rows after the run's date at which the target first reached the extreme (1 = the next row; 252 rows = 1y)";

    // one run row per (sub, horizon): the curve target's row + the
    // underlying target's row of that (sub, horizon, date) pair
    const pairOf = (
      items: ForecastPerfRow[],
      sub: string,
      h: string,
    ): {
      curve: ForecastPerfRow | undefined;
      underlying: ForecastPerfRow | undefined;
    } => ({
      curve: items.find(
        (r) => r.sub_type === sub && r.horizon === h && r.target === "curve",
      ),
      underlying: items.find(
        (r) =>
          r.sub_type === sub && r.horizon === h && r.target === "underlying",
      ),
    });

    // each extreme formats in its OWN row's unit (the curve and the
    // underlying targets can carry different change units)
    const extremeCell = (
      row: ForecastPerfRow | undefined,
      pick: "fwd_high" | "fwd_low",
      pickRows: "fwd_high_rows" | "fwd_low_rows",
    ) => (
      <>
        <TableCell align="right" sx={line}>
          {row && row[pick] != null
            ? <Box component="span" sx={num}>{fmtMeasure(row.unit, row[pick]!)}</Box>
            : <Box component="span" sx={muted}>—</Box>}
        </TableCell>
        <TableCell align="right" sx={days} title={daysTitle}>
          {row && row[pickRows] != null ? row[pickRows] : "—"}
        </TableCell>
      </>
    );

    return (
      <Paper variant="outlined" sx={{ p: 1.25 }}>
        <Box
          sx={{
            display: "flex",
            alignItems: "center",
            gap: 1,
            mb: 0.5,
            px: 0.5,
            flexWrap: "wrap",
          }}
        >
          <Typography variant="subtitle2">Performance history</Typography>
          {perf.loading && <CircularProgress size={16} />}
          <Box sx={{ flex: 1 }} />
          {dates.length > 0 && (
            <>
              <IconButton
                size="small"
                title="Older month end"
                aria-label="Older month end"
                disabled={index >= dates.length - 1}
                onClick={() => setPicked(dates[index + 1])}
              >
                <ChevronLeft fontSize="inherit" />
              </IconButton>
              <Select
                size="small"
                value={current}
                onChange={(e) => setPicked(String(e.target.value))}
                sx={{ fontSize: "0.75rem", "& .MuiSelect-select": { py: 0.25 } }}
                inputProps={{ "aria-label": "Month end" }}
              >
                {dates.map((d, i) => (
                  <MenuItem key={d} value={d} dense>
                    {fmtDate(d)}
                    {sideByDate.get(d) ? ` · ${sideByDate.get(d)}` : ""}
                    {i === 0 ? " · latest" : ""}
                  </MenuItem>
                ))}
              </Select>
              <IconButton
                size="small"
                title="Newer month end"
                aria-label="Newer month end"
                disabled={index <= 0}
                onClick={() => setPicked(dates[index - 1])}
              >
                <ChevronRight fontSize="inherit" />
              </IconButton>
            </>
          )}
        </Box>
        {rows === null ? (
          !perf.loading && (
            <Typography variant="body2" color="text.secondary" sx={{ px: 0.5, pb: 1 }}>
              {perf.error
                ? `Could not read the performance history: ${perf.error}`
                : `No performance rows for this security + ${config.familyWord} type.`}
            </Typography>
          )
        ) : rows.length === 0 ? (
          <Typography variant="body2" color="text.secondary" sx={{ px: 0.5, pb: 1 }}>
            Not evaluated yet — {typeLabel(type)}: no completed month on the
            curve (a run starts once a month of rows follows).
          </Typography>
        ) : (
          <>
            <Typography
              variant="caption"
              color="text.secondary"
              sx={{ display: "block", mb: 0.5, px: 0.5 }}
            >
              month_end · {dates.length} runs · default latest · Δ {measureUnitWord(unit)} vs the
              date (underlying: own, no bench) · days = rows to first arrival (252 = 1y)
              {evaluated ? ` · written ${evaluated}` : ""}
            </Typography>
            <Box
              sx={{
                display: "flex",
                alignItems: "center",
                gap: 0.75,
                px: 0.5,
                mb: 0.25,
                flexWrap: "wrap",
              }}
            >
              <Typography sx={{ fontSize: "0.78rem", fontWeight: 600 }}>
                Forecast from {fmtDate(current)}
              </Typography>
              {side
                ? (
                  <>
                    <SideChip side={side} />
                    <Box component="span" sx={{ ...muted, fontSize: "0.72rem" }}>
                      in force on this date
                    </Box>
                  </>
                )
                : (
                  <Box component="span" sx={{ ...muted, fontSize: "0.72rem" }}>
                    neither side in force on this date
                  </Box>
                )}
            </Box>
            <Table size="small" sx={{ "& .MuiTableCell-root": cell }}>
              <TableHead>
                <TableRow>
                  <TableCell sx={{ ...head, verticalAlign: "bottom" }} rowSpan={2}>
                    Horizon
                  </TableCell>
                  <TableCell
                    sx={groupHead}
                    colSpan={4}
                    title={config.perfGroupTips.curve}
                  >
                    Curve
                  </TableCell>
                  <TableCell
                    sx={groupHead}
                    colSpan={4}
                    title={config.perfGroupTips.underlying}
                  >
                    Underlying
                  </TableCell>
                  <TableCell sx={{ ...head, verticalAlign: "bottom" }} rowSpan={2} align="right">
                    Window
                  </TableCell>
                </TableRow>
                <TableRow>
                  <TableCell align="right" sx={{ ...head, py: 0 }}>High</TableCell>
                  <TableCell align="right" sx={{ ...head, py: 0 }} title={daysTitle}>
                    Days
                  </TableCell>
                  <TableCell align="right" sx={{ ...head, py: 0 }}>Low</TableCell>
                  <TableCell align="right" sx={{ ...head, py: 0 }} title={daysTitle}>
                    Days
                  </TableCell>
                  <TableCell align="right" sx={{ ...head, py: 0 }}>High</TableCell>
                  <TableCell align="right" sx={{ ...head, py: 0 }} title={daysTitle}>
                    Days
                  </TableCell>
                  <TableCell align="right" sx={{ ...head, py: 0 }}>Low</TableCell>
                  <TableCell align="right" sx={{ ...head, py: 0 }} title={daysTitle}>
                    Days
                  </TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {subs.flatMap((sub) => {
                  const subRows = dayRows.filter((r) => r.sub_type === sub);
                  return snapshotHorizons(subRows).flatMap((h): ForecastPerfRow[] => {
                    const s = subRows.find((r) => r.horizon === h);
                    return s ? [s] : [];
                  }).map((s) => {
                    // realized once the horizon has elapsed; the extremes so
                    // far (live) before that; empty below one month of rows
                    const state = runWindowState(s);
                    const pair = pairOf(dayRows, sub, s.horizon);
                    return (
                      <TableRow
                        key={`${sub}|${s.horizon}`}
                        hover
                        sx={state === "live" ? { backgroundColor: "action.hover" } : undefined}
                      >
                        <TableCell sx={line}>
                          <Box component="span" sx={{ ...num, textTransform: "uppercase" }}>
                            {s.horizon}
                          </Box>
                          <Box component="span" sx={{ ...muted, ml: 0.5, fontSize: "0.7rem" }}>
                            {s.horizon_rows} rows
                          </Box>
                          {subs.length > 1 && (
                            <Box component="span" sx={{ ...muted, ml: 0.5, fontSize: "0.7rem" }}>
                              rule {sub}
                            </Box>
                          )}
                        </TableCell>
                        {extremeCell(pair.curve, "fwd_high", "fwd_high_rows")}
                        {extremeCell(pair.curve, "fwd_low", "fwd_low_rows")}
                        {extremeCell(pair.underlying, "fwd_high", "fwd_high_rows")}
                        {extremeCell(pair.underlying, "fwd_low", "fwd_low_rows")}
                        <TableCell align="right" sx={{ ...line, ...muted }}>
                          {state === "complete"
                            ? "complete"
                            : state === "live"
                              ? `${s.fwd_rows} / ${s.horizon_rows} rows · live`
                              : s.fwd_rows < minRows
                                ? `empty · ${s.fwd_rows} / ${minRows} rows`
                                : "empty"}
                        </TableCell>
                      </TableRow>
                    );
                  });
                })}
              </TableBody>
            </Table>
            {runEmpty && (
              <Typography
                variant="caption"
                color="text.secondary"
                sx={{ display: "block", mt: 0.5, px: 0.5 }}
              >
                {runUnderMin
                  ? `empty · ${dayRows[0]?.fwd_rows ?? 0}/${minRows} rows since the date (min ${minRows}) — the forecast starts at one month`
                  : "empty · no usable value after this date on either target"}
              </Typography>
            )}
          </>
        )}
      </Paper>
    );
  }

  // -- the CURVES chart ------------------------------------------------------

  const NO_CURVES: ForecastCurve[] = [];

  function CurvesChart({
    name,
    type,
    curves = NO_CURVES,
    zones = null,
    title,
    countsWord,
    children,
    ...base
  }: {
    /** The security's name — the default title's prefix. Omitted by
     *  the second chart, which passes its own title. */
    name?: string;
    type: string;
    curves?: ForecastCurve[];
    zones?: ForecastZones | null;
    /** The card title override — the family title otherwise. The
     *  second chart passes its own. */
    title?: string;
    /** The subtitle's leading count token override (the default reads
     *  "N rules · N curves" — a rule-driven chart). */
    countsWord?: string;
    children?: ReactNode;
  } & BaseChartProps) {
    const themeMode = useChartThemeMode();
    // null = the user has not picked a read yet — the derived default rules
    const [picked, setPicked] = useState<OhlcMode | null>(null);
    const hasAbs = curves.some((cv) => cv.points.some((p) => p.value != null));
    const hasPct = curves.some((cv) => cv.points.some((p) => p.pct_rank != null));
    const hasRows = hasAbs || hasPct;

    // -- the YEAR PAGINATION ------------------------------------------------
    // the shared category axis = the first non-empty curve's dates
    const dates = useMemo(
      () => curves.find((cv) => cv.points.length > 0)?.points.map((p) => p.date) ?? [],
      [curves],
    );
    const years = useMemo(
      () => Array.from(new Set(dates.map((d) => d.slice(0, 4)))).sort(),
      [dates],
    );
    // the YEAR pick — null = derived (the newest year: pagination is the
    // default view); a pick the current curve doesn't carry falls back
    const [pickedYear, setPickedYear] = useState<number | "all" | null>(null);
    const year: number | "all" =
      pickedYear === "all"
        ? "all"
        : typeof pickedYear === "number" &&
            years.indexOf(String(pickedYear)) >= 0
          ? pickedYear
          : years.length > 0
            ? Number(years[years.length - 1])
            : "all";
    // the RESOLVED year's index in the pager's years (the ◀ ▶ steps walk it)
    const yearIdx = year === "all" ? -1 : years.indexOf(String(year));
    // the page's dataZoom window: the year's first .. last point, as
    // percents of the shared axis ("all years" = the whole history)
    const page = useMemo<CurveYearPage | null>(() => {
      if (year === "all" || dates.length < 2) return null;
      const prefix = String(year);
      const start = dates.findIndex((d) => d.startsWith(prefix));
      if (start < 0) return null;
      let end = start;
      for (let i = dates.length - 1; i > start; i--) {
        if (dates[i].startsWith(prefix)) {
          end = i;
          break;
        }
      }
      const span = dates.length - 1;
      return { startPct: (start / span) * 100, endPct: (end / span) * 100 };
    }, [year, dates]);

    // the derived read default, PER PAGE: a year without a percentile yet
    // (the rank warm-up head) opens on the absolute read, not a blank plot
    const pageHasPct = useMemo(() => {
      if (year === "all") return hasPct;
      const prefix = String(year);
      return curves.some((cv) =>
        cv.points.some((p) => p.date.startsWith(prefix) && p.pct_rank != null));
    }, [curves, year, hasPct]);
    const mode: OhlcMode = picked ?? (pageHasPct ? "percentage" : "absolute");
    const plotted = mode === "percentage" ? hasPct : hasAbs;

    const option = useMemo(
      () =>
        plotted
          ? buildForecastCurvesOption(
              curves,
              mode,
              themeMode,
              config.chart,
              zones,
              page,
            )
          : null,
      [plotted, curves, mode, themeMode, zones, page],
    );

    const subtitle = hasRows
      ? [
          countsWord ??
            `${curves.length} rule${curves.length === 1 ? "" : "s"} · ${curves.length} curve${curves.length === 1 ? "" : "s"}`,
          ...curves.map((cv) => {
            // the newest point that carries the picked read
            const last = [...cv.points].reverse().find(
              (p) => curveReadValue(p, mode) != null,
            );
            return last
              ? `${cv.label} ${formatCurveValue(
                  mode === "percentage" ? "percentile" : cv.unit,
                  curveReadValue(last, mode) as number,
                )} (${last.date})`
              : `${cv.label} —`;
          }),
        ].join(" · ")
      : undefined;

    const emptyText = !hasRows
      ? `No ${config.chart.emptyWord} rows for this security + ${typeLabel(type)} yet`
      : !hasPct || year === "all"
        ? "No percentile rank yet — the curve's own-history window is still warming up (Absolute shows the level)"
        : `No percentile rank in ${year} yet — the rank's own-history window was still warming up that year (Absolute shows the level)`;

    return (
      <BaseChart
        variant="card"
        title={
          title ??
          (name != null
            ? `${name} — ${typeLabel(type)} ${config.chart.titleNoun}`
            : `${typeLabel(type)} ${config.chart.titleNoun}`)
        }
        subtitle={subtitle}
        option={option}
        emptyText={emptyText}
        height={380}
        {...base}
      >
        <Box
          sx={{
            display: "flex",
            alignItems: "center",
            gap: 1,
            px: 0.5,
            pb: 0.5,
            flexWrap: "wrap",
          }}
        >
          {/* the shared Absolute | % toggle only when a rank exists — a
              curve that ships no pct_rank would dead-end on the % read */}
          {hasPct && (
            <OhlcModeToggle value={mode} onChange={setPicked} />
          )}
          {years.length > 0 && (
            <Box sx={{ display: "inline-flex", alignItems: "center", gap: 0.5 }}>
              <IconButton
                size="small"
                title="Earlier year"
                aria-label="Earlier year"
                disabled={yearIdx <= 0}
                onClick={() => setPickedYear(Number(years[yearIdx - 1]))}
              >
                <ChevronLeft fontSize="inherit" />
              </IconButton>
              <Select
                size="small"
                value={year === "all" ? "all" : String(year)}
                onChange={(e) =>
                  setPickedYear(
                    e.target.value === "all" ? "all" : Number(e.target.value),
                  )}
                sx={{ fontSize: "0.75rem", "& .MuiSelect-select": { py: 0.25 } }}
                inputProps={{ "aria-label": "Curve year" }}
              >
                {[...years].reverse().map((y) => (
                  <MenuItem key={y} value={y} dense>
                    {y}
                    {y === years[years.length - 1] ? " · latest" : ""}
                  </MenuItem>
                ))}
                <MenuItem value="all" dense>All years</MenuItem>
              </Select>
              <IconButton
                size="small"
                title="Later year"
                aria-label="Later year"
                disabled={yearIdx < 0 || yearIdx >= years.length - 1}
                onClick={() => setPickedYear(Number(years[yearIdx + 1]))}
              >
                <ChevronRight fontSize="inherit" />
              </IconButton>
            </Box>
          )}
          <Box
            sx={{
              ml: "auto",
              display: "flex",
              alignItems: "center",
              gap: 1,
              flexWrap: "wrap",
            }}
          >
            {children}
          </Box>
        </Box>
      </BaseChart>
    );
  }

  // -- the HOST panel --------------------------------------------------------

  function Panel({
    secType,
    code,
    name,
    refreshKey,
  }: {
    secType: SecType;
    code: string;
    name: string;
    refreshKey: number;
  }) {
    // The security's RULES — every type (fetched HERE: the rules panel
    // draws the picked type's rows and the type picker's options are the
    // response's types). A failed fetch degrades to the chart-only
    // surfaces (a warning, never a page error).
    const [rules, setRules] = useState<ForecastRule[]>([]);
    const [rulesError, setRulesError] = useState<string | null>(null);
    const [rulesLoading, setRulesLoading] = useState(true);
    const [expandedRule, setExpandedRule] = useState<string | null>(null);

    // The user's OWN pick of the TYPE — the type and the security it was
    // picked on (null = never picked: the data-aware default below rules).
    const [pick, setPick] = useState<{ type: string; at: string } | null>(null);
    // The ad-hoc run's bump — refetch the curves + the history after a run.
    const [runKey, setRunKey] = useState(0);

    useEffect(() => {
      let cancelled = false;
      setRules([]);
      setRulesError(null);
      setRulesLoading(true);
      setExpandedRule(null);
      config
        .fetchRules(secType, code)
        .then((mapped) => {
          if (!cancelled) setRules(mapped);
        })
        .catch((e: unknown) => {
          if (!cancelled) setRulesError(e instanceof Error ? e.message : String(e));
        })
        .finally(() => {
          if (!cancelled) setRulesLoading(false);
        });
      return () => {
        cancelled = true;
      };
    }, [secType, code, refreshKey, runKey]);

    // The type picker's options: the rules' types in server order.
    const types = useMemo(() => {
      const seen: string[] = [];
      for (const r of rules) {
        if (!seen.includes(r.type)) seen.push(r.type);
      }
      return seen;
    }, [rules]);
    // The types whose CURVE this security carries (its rows exist), server
    // order — the landing view is the first of them, so a structurally
    // empty type never opens the page.
    const typesWithCurve = useMemo(
      () =>
        types.filter((t) =>
          rules.some((r) => r.type === t && r.curve_last_date != null)
        ),
      [types, rules],
    );
    // The pick in force (null = no rule built yet) — DERIVED, never synced:
    //   • the user's own pick of THIS security always holds (even a type
    //     carrying no curve here — they asked for it);
    //   • a pick carried to another security holds while that type has a
    //     curve there (the pick follows the user across codes / tenors);
    //   • otherwise the first type with a curve, else the first type.
    const secKey = `${secType}|${code}`;
    const pickedType = useMemo(() => {
      if (types.length === 0) return null;
      const landing = typesWithCurve[0] ?? types[0];
      if (pick == null) return landing;
      const known = types.includes(pick.type);
      if (pick.at === secKey) return known ? pick.type : landing;
      return known && typesWithCurve.includes(pick.type) ? pick.type : landing;
    }, [types, typesWithCurve, pick, secKey]);
    // A TYPE switch re-scopes the rule rows — the expanded rule of the old
    // type is stale.
    useEffect(() => {
      setExpandedRule(null);
    }, [pickedType]);

    // The picked type's RULE rows + the security's CURVES of that type (the
    // parent owns the response — the chart never fetches its own).
    const ruleRows = useMemo(
      () => rules.filter((r) => r.type === pickedType),
      [rules, pickedType],
    );
    const curves = useChartData(
      () =>
        pickedType != null
          ? config.fetchCurves(secType, code, pickedType)
          : Promise.resolve(null),
      [secType, code, pickedType, refreshKey, runKey],
    );
    // useChartData keeps the previous result while the next loads — only
    // the response of THIS security + type is read
    const resp = useMemo(
      () =>
        curves.data &&
        curves.data.sec_type === secType &&
        curves.data.code === code &&
        curves.data.type === pickedType
          ? curves.data
          : null,
      [curves.data, secType, code, pickedType],
    );

    // ---- Freshness test, on the LAST SUCCESSFUL fetch (stale rows stay on
    //      screen under the spinner — the AnalysisRunButton convention):
    //      the curve is absent, or ends before the source's newest date.
    const hasRows = resp != null && resp.curves.some((cv) => cv.points.length > 0);
    const empty = resp != null && !hasRows;
    const noSource = resp != null && resp.source_last_date == null;
    const stale =
      hasRows && resp != null && resp.source_last_date != null &&
      (resp.last_date ?? "") < resp.source_last_date;
    const showRun =
      resp != null && !curves.loading && (empty ? !noSource : stale);

    const freshness = resp == null
      ? curves.loading
        ? `loading the ${config.chart.freshnessNoun} curves…`
        : ""
      : empty
        ? (noSource
            ? "no source data on record — nothing to compute"
            : `no ${config.chart.freshnessNoun} rows yet · source through ${resp.source_last_date}`)
        : `last row ${resp.last_date ?? "—"} · source ${resp.source_last_date ?? "—"}`
          + (stale ? " · behind source" : " · up to date");

    const handleRunCompleted = useCallback(() => {
      invalidateCacheForPrefix(config.apiPrefix);
      setRunKey((k) => k + 1);
    }, []);

    // The picked type's side zones of the % read — the family's
    // orientation off the rule documents.
    const zones = useMemo<ForecastZones | null>(
      () => config.zonesOf(ruleRows),
      [ruleRows],
    );

    // The SECOND chart's title for this (scope, type) — null = none
    // (the family decides where its context curves deserve a chart of
    // their own).
    const referenceTitle = useMemo(
      () => config.referenceChart?.(secType, pickedType) ?? null,
      [secType, pickedType],
    );

    // The chart's AI Ask context (BaseChart's `aiAsk` spec) — the
    // family's own spec builder.
    const aiAsk = useMemo<AiAskSpec | null>(
      () =>
        config.aiAsk({
          name,
          code,
          secType: String(secType),
          type: pickedType,
          hasRows,
          ruleRows,
          curves: resp?.curves ?? [],
        }),
      [pickedType, hasRows, resp, ruleRows, name, code, secType],
    );

    const curveError = curves.error
      ? `Failed to load the ${config.chart.freshnessNoun} curves: ${curves.error}`
      : null;

    return (
      <Stack spacing={2}>
        {/* the panel's pick — the TYPE pick drives the rules panel, the
            chart's curves and the performance history below */}
        {types.length > 0 && (
          <SignalPopulationToggles
            count={ruleRows.length}
            countNoun="rule"
            signalType={pickedType}
            signalTypeOptions={types}
            signalTypeLabels={config.typeLabels}
            onSignalTypeChange={(t) => setPick({ type: t, at: secKey })}
          />
        )}
        {rulesError ? (
          <Alert severity="warning">
            Failed to load {code} {config.familyWord} rules: {rulesError}
          </Alert>
        ) : rulesLoading ? (
          <Box sx={{ display: "flex", justifyContent: "center", py: 2 }}>
            <CircularProgress size={24} />
          </Box>
        ) : (
          <RulesPanel
            rules={ruleRows}
            expandedKey={expandedRule}
            onExpandedKeyChange={setExpandedRule}
          />
        )}
        <CurvesChart
          name={name}
          type={pickedType ?? ""}
          curves={resp?.curves}
          zones={zones}
          loading={curves.loading}
          error={curveError}
          aiAsk={aiAsk}
        >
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
              module={config.runModule}
              secType={String(secType)}
              code={code}
              hasData={!empty}
              stale={stale}
              onCompleted={handleRunCompleted}
            />
          )}
        </CurvesChart>
        {/* the SECOND chart — the family's context curves as a chart
            of their OWN below the main one (the Risks industry margin
            view's two exchange balance curves); never curves of the
            main plot above */}
        {referenceTitle != null && (resp?.reference?.length ?? 0) > 0 && (
          <CurvesChart
            title={referenceTitle}
            countsWord={`${resp!.reference!.length} curve${resp!.reference!.length === 1 ? "" : "s"}`}
            type={pickedType ?? ""}
            curves={resp!.reference}
            zones={zones}
          />
        )}
        {pickedType != null && (
          <PerformancePanel
            secType={secType}
            code={code}
            type={pickedType}
            refreshKey={refreshKey + runKey}
          />
        )}
      </Stack>
    );
  }

  return { details, RulesPanel, PerformancePanel, CurvesChart, Panel };
}
