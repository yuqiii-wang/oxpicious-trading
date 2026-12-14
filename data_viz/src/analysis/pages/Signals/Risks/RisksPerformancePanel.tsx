/**
 * RisksPerformancePanel — the PERFORMANCE HISTORY surface of the Risks
 * page (below the chart), mirroring
 * Signals/Valuation/ValuationPerformancePanel.tsx:
 *   • month-end selector (newest run by default, ◀/▶ + Select);
 *   • one merged table carrying BOTH targets (Curve = balance curve;
 *     Underlying = security's price movement curve, no benchmark) with
 *     High / Days / Low / Days + Window columns.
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
import { fetchRiskPerformance } from "@/lib/api-client";
import type { RiskPerformanceRow, RiskSecType } from "@shared/types";
import RiskSideChip from "./RiskSideChip";
import {
  fmtMeasure,
  measureUnitWord,
  riskTypeLabel,
  runMinRows,
  runWindowState,
  snapshotDates,
  snapshotHorizons,
  snapshotSubTypes,
} from "./risksMeta";

interface Props {
  secType: RiskSecType;
  code: string;
  riskType: string;
  refreshKey: number;
}

export default function RisksPerformancePanel(
  { secType, code, riskType, refreshKey }: Props,
) {
  const perf = useChartData(
    () => fetchRiskPerformance(secType, code, riskType),
    [secType, code, riskType, refreshKey],
  );
  const rows = useMemo(
    () =>
      perf.data &&
      perf.data.sec_type === secType &&
      perf.data.code === code &&
      perf.data.risk_type === riskType
        ? perf.data.rows
        : null,
    [perf.data, secType, code, riskType],
  );

  const [picked, setPicked] = useState<string | null>(null);
  const dates = useMemo(() => snapshotDates(rows ?? []), [rows]);
  const latest = dates[0] ?? null;
  const current = picked != null && dates.includes(picked) ? picked : latest;
  const index = current == null ? -1 : dates.indexOf(current);
  const dayRows = useMemo(
    () => (rows && current != null ? rows.filter((r) => r.date === current) : []),
    [rows, current],
  );
  const sideByDate = useMemo(() => {
    const m = new Map<string, RiskPerformanceRow["side"]>();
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

  const pairOf = (
    items: RiskPerformanceRow[],
    sub: string,
    h: string,
  ): {
    curve: RiskPerformanceRow | undefined;
    underlying: RiskPerformanceRow | undefined;
  } => ({
    curve: items.find(
      (r) => r.risk_sub_type === sub && r.horizon === h && r.target === "curve",
    ),
    underlying: items.find(
      (r) =>
        r.risk_sub_type === sub && r.horizon === h && r.target === "underlying",
    ),
  });

  const extremeCell = (
    row: RiskPerformanceRow | undefined,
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
              : "No performance rows for this security + risk type."}
          </Typography>
        )
      ) : rows.length === 0 ? (
        <Typography variant="body2" color="text.secondary" sx={{ px: 0.5, pb: 1 }}>
          Not evaluated yet — no completed month for this security +{" "}
          {riskTypeLabel(riskType)}: a run stands on each month&apos;s last row
          of the curve (a month counts once a later row exists) and forecasts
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
                  <RiskSideChip side={side} />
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
                  title="The rule's own risk curve (the margin financing balance level)"
                >
                  Curve
                </TableCell>
                <TableCell
                  sx={groupHead}
                  colSpan={4}
                  title="The security's underlying movement curve — no benchmark (the price chain / composite level)"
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
                const subRows = dayRows.filter((r) => r.risk_sub_type === sub);
                return snapshotHorizons(subRows).flatMap((h): RiskPerformanceRow[] => {
                  const s = subRows.find((r) => r.horizon === h);
                  return s ? [s] : [];
                }).map((s) => {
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
