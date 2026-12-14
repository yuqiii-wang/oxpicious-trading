/**
 * ValuationPerformancePanel — the PERFORMANCE HISTORY surface of the
 * Valuation page (below the chart; 2026-12-06): the DATED FORECAST RUNS of
 * the picked valuation type's rules (analysis.valuation_performance).
 *
 * THE RUN HISTORY IS A FORECAST MADE ON A HISTORY DATE (user-directed
 * 2026-12-07 "the run history per date should have forecast to future
 * 1,2,3,5y" / "remove legacy lookback implementation, the history run is
 * for on a history date to do forecast" / "ok to set empty if less than one
 * month"; 2026-12-06 "for performance history, by default show the latest
 * date run, do evaluation with a stride of month end, show as a list of
 * 1,2,3,5y highs and lows"): the runs ride a month-end stride — each
 * month's last row of the curve is one run. A month-end pick (the newest
 * date selected by default) heads THE LIST OF 1Y / 2Y / 3Y / 5Y HIGHS AND
 * LOWS of the picked run: the high / low the target curve reaches over
 * the NEXT horizon rows after that date (vs the level at it) — realized
 * once the horizon has elapsed, the extremes so far (live) before that,
 * EMPTY while fewer than one month of rows follows the date (the newest
 * run reads empty until a month has passed). The run also records which
 * side was in force on its date (a ValuationSideChip, or "neither side").
 * Nothing looks back — the zone-entry statistics are gone.
 *
 * ONE TABLE, BOTH TARGETS (2026-12-07, user-directed "merge underlying
 * and curve to in one table of list (by adding more cols in performance
 * history table UI), no switch btn (remove it)"): the former Curve /
 * Underlying pick is GONE — one row per horizon now carries BOTH targets'
 * extremes as grouped columns (Curve = the rule's own valuation curve;
 * Underlying = the security's movement curve, no benchmark — the price
 * chain / composite level, the raw yield on debt), sharing the curve's
 * horizons, month ends and window rows.
 *
 * THE DAYS COLUMNS (2026-12-07, user-directed "split the window to show
 * since monthly end, how many days to pass to reach max/min over the
 * window time"): beside each High / Low, the grid-row offset AFTER the
 * run's date at which the target FIRST reached that extreme (1 = the very
 * next row; ties keep the earliest; the curve's own row grid — 252 rows
 * = 1y). "—" on an empty forecast.
 *
 * A curve with no completed month yet has no run — the panel shows the
 * "not evaluated yet" state until it does.
 */
import { useMemo, useState } from "react";
import ChevronLeft from "@mui/icons-material/ChevronLeft";
import ChevronRight from "@mui/icons-material/ChevronRight";
import {
  Box,
  CircularProgress,
  IconButton,
  MenuItem,
  Paper,
  Select,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Typography,
} from "@mui/material";
import { useChartData } from "@/shared/charts/base-chart";
import { fmtDate } from "@/shared/datetime";
import { fetchValuationPerformance } from "@/lib/api-client";
import type {
  ValuationPerformanceRow,
  ValuationSecType,
} from "@shared/types";
import ValuationSideChip from "./ValuationSideChip";
import {
  fmtMeasure,
  measureUnitWord,
  runMinRows,
  runWindowState,
  snapshotDates,
  snapshotHorizons,
  snapshotSubTypes,
  valuationTypeLabel,
} from "./valuationMeta";

interface Props {
  secType: ValuationSecType;
  /** The exact analysis.valuation key (debt: the '<curve>_<tenor>' series). */
  code: string;
  valuationType: string;
  /** The nav Refresh's bump + the ad-hoc run's bump — re-reads the history. */
  refreshKey: number;
}

export default function ValuationPerformancePanel(
  { secType, code, valuationType, refreshKey }: Props,
) {
  const perf = useChartData(
    () => fetchValuationPerformance(secType, code, valuationType),
    [secType, code, valuationType, refreshKey],
  );
  // useChartData keeps the previous result while the next loads — only
  // the response of THIS security + type is shown
  const rows = useMemo(
    () =>
      perf.data &&
      perf.data.sec_type === secType &&
      perf.data.code === code &&
      perf.data.valuation_type === valuationType
        ? perf.data.rows
        : null,
    [perf.data, secType, code, valuationType],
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
    const m = new Map<string, ValuationPerformanceRow["side"]>();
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
    dayRows: ValuationPerformanceRow[],
    sub: string,
    h: string,
  ): {
    curve: ValuationPerformanceRow | undefined;
    underlying: ValuationPerformanceRow | undefined;
  } => ({
    curve: dayRows.find(
      (r) => r.valuation_sub_type === sub && r.horizon === h && r.target === "curve",
    ),
    underlying: dayRows.find(
      (r) =>
        r.valuation_sub_type === sub && r.horizon === h && r.target === "underlying",
    ),
  });

  const extremeCell = (
    row: ValuationPerformanceRow | undefined,
    pick: "fwd_high" | "fwd_low",
    pickRows: "fwd_high_rows" | "fwd_low_rows",
  ) => (
    <>
      <TableCell align="right" sx={line}>
        {row && row[pick] != null
          ? <Box component="span" sx={num}>{fmtMeasure(unit, row[pick]!)}</Box>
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
              : "No performance rows for this security + valuation type."}
          </Typography>
        )
      ) : rows.length === 0 ? (
        <Typography variant="body2" color="text.secondary" sx={{ px: 0.5, pb: 1 }}>
          Not evaluated yet — no completed month for this security +{" "}
          {valuationTypeLabel(valuationType)}: a run stands on each month&apos;s last
          row of the curve (a month counts once a later row exists) and forecasts
          the 1y · 2y · 3y · 5y highs and lows ahead of it.
        </Typography>
      ) : (
        <>
          <Typography
            variant="caption"
            color="text.secondary"
            sx={{ display: "block", mb: 0.5, px: 0.5 }}
          >
            A run at each month end (a stride of one month) · {dates.length} run{dates.length === 1 ? "" : "s"}{" "}
            on record · the latest date&apos;s run is shown by default · {measureUnitWord(unit)} = the
            curve&apos;s change vs its level at the run&apos;s date (the underlying: its own
            movement&apos;s change, no benchmark) · Days = grid rows after the date at which the
            extreme first arrived (252 rows = 1y)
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
                  <ValuationSideChip side={side} />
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
                  title="The rule's own valuation curve (the PE level; a spread carrying its benchmark offset)"
                >
                  Curve
                </TableCell>
                <TableCell
                  sx={groupHead}
                  colSpan={4}
                  title="The security's underlying movement curve — no benchmark (the price chain / composite level; the raw yield on debt)"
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
                const subRows = dayRows.filter((r) => r.valuation_sub_type === sub);
                return snapshotHorizons(subRows).flatMap((h): ValuationPerformanceRow[] => {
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
                ? `Empty — only ${dayRows[0]?.fwd_rows ?? 0} of the ${minRows} rows (one month) that must follow this date have arrived; the forecast starts once a month has passed.`
                : "Empty — no usable value follows this date on either target."}
            </Typography>
          )}
        </>
      )}
    </Paper>
  );
}
