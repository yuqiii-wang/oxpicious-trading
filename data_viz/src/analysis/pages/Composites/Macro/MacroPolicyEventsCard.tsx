/**
 * MacroPolicyEventsCard — the CN market response to each 7-day reverse-repo
 * policy-rate step (逆回购降息事件, analysis.macro_policy_events, through
 * 2026-10-30 — the end of the single 7D rate series): the CGB 10Y yield's
 * answer over the event day and the next 20 / 60 curve rows, and the CN
 * equity universe's median answer over the same windows, both measured
 * from the close BEFORE the event. A table, not a chart: ~8 events, read
 * value by value (the study's lesson — a same-day equity pop is not a
 * forward return). Rebuilt by every nightly analysis.macro_analytics run.
 */
import { useMemo } from "react";
import {
  Box,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from "@mui/material";
import ChartCard from "@/shared/components/ChartCard";
import { useChartData } from "@/shared/charts/base-chart";
import { fetchMacroPolicyEvents } from "@/lib/api-client";
import { fmtSigned } from "./constants";

const cellSx = { px: 1, py: 0.5, fontSize: "0.78rem", whiteSpace: "nowrap" } as const;
const headSx = { ...cellSx, fontWeight: 700 } as const;
const numAlign = { ...cellSx, textAlign: "right" } as const;
const numHead = { ...headSx, textAlign: "right" } as const;

export default function MacroPolicyEventsCard({ refreshKey }: { refreshKey: number }) {
  const { data, loading, error: loadError } = useChartData(
    fetchMacroPolicyEvents,
    [refreshKey],
  );
  const rows = useMemo(() => data?.rows ?? [], [data]);
  const error = loadError
    ? `Failed to load the policy events: ${loadError}`
    : null;

  return (
    <ChartCard
      title="7D reverse-repo rate steps (逆回购降息事件)"
      subtitle="each step of the 7D OMO policy rate through 2026-10-30 (the end of the single 7D rate series — the 2026-11 换锚 moved the anchor to the overnight rate) with the CGB 10Y and the CN equity-universe median answers from the pre-event close: the event session, then 20 and 60 sessions after"
    >
      {error && (
        <Typography color="error" variant="body2" sx={{ p: 1 }}>
          {error}
        </Typography>
      )}
      {!error && loading && rows.length === 0 && (
        <Typography color="text.secondary" variant="body2" sx={{ p: 1 }}>
          Loading…
        </Typography>
      )}
      {!error && !loading && rows.length === 0 && (
        <Typography color="text.secondary" variant="body2" sx={{ p: 1 }}>
          No policy events yet — the nightly analysis.macro_analytics run
          builds them.
        </Typography>
      )}
      {rows.length > 0 && (
        <TableContainer component={Paper} variant="outlined">
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell sx={headSx}>Step date</TableCell>
                <TableCell sx={numHead}>7D rate</TableCell>
                <TableCell sx={numHead}>Change (bp)</TableCell>
                <TableCell sx={numHead}>CGB 10Y day (bp)</TableCell>
                <TableCell sx={numHead}>CGB 10Y +20 (bp)</TableCell>
                <TableCell sx={numHead}>CGB 10Y +60 (bp)</TableCell>
                <TableCell sx={numHead}>Indices day (log %)</TableCell>
                <TableCell sx={numHead}>Indices +20 (log %)</TableCell>
                <TableCell sx={numHead}>Indices +60 (log %)</TableCell>
                <TableCell sx={numHead}>Indices</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {rows.map((r) => (
                <TableRow key={r.date} hover>
                  <TableCell sx={cellSx}>{r.date}</TableCell>
                  <TableCell sx={numAlign}>
                    {r.prev_rate == null || r.new_rate == null
                      ? "—"
                      : `${Number(r.prev_rate).toFixed(2)} → ${Number(r.new_rate).toFixed(2)} %`}
                  </TableCell>
                  <TableCell sx={numAlign}>{fmtSigned(r.change_bp, 0)}</TableCell>
                  <TableCell sx={numAlign}>{fmtSigned(r.cn10_day_bp, 1)}</TableCell>
                  <TableCell sx={numAlign}>{fmtSigned(r.cn10_fwd20_bp, 1)}</TableCell>
                  <TableCell sx={numAlign}>{fmtSigned(r.cn10_fwd60_bp, 1)}</TableCell>
                  <TableCell sx={numAlign}>{fmtSigned(r.eq_day0_pct)}</TableCell>
                  <TableCell sx={numAlign}>{fmtSigned(r.eq_fwd20_pct)}</TableCell>
                  <TableCell sx={numAlign}>{fmtSigned(r.eq_fwd60_pct)}</TableCell>
                  <TableCell sx={numAlign}>{r.n_codes ?? "—"}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}
      <Box sx={{ mt: 0.75 }}>
        <Typography variant="caption" color="text.secondary">
          A forward window reads NULL (—) until it has matured. The equity
          leg is each index&apos;s first session on or after the step date
          against its previous close (a step may land on a day it did not
          trade); the median runs over every index of the nightly scope.
        </Typography>
      </Box>
    </ChartCard>
  );
}
