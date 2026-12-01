/**
 * OraclePivotsTable — the latest-decisions table under an oracle panel
 * (ONE row per recent pivot: the pivot date, the action chip, the
 * pivot's own close, the favorable-move grade — "pending" on an
 * unrealized frontier window — and the hindsight swing target: the
 * next opposite pivot with its swing return; a buy dominated by a
 * coming deeper low never appears as a row). Extracted from
 * OracleCodeGroup so the DEBT curve group renders the identical table
 * (its value column reads the YIELD; the swing % is then the series'
 * own move to the target).
 */
import { Box, Chip, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Typography } from "@mui/material";
import { fmtDate } from "@/shared/datetime";
import type { OracleRow } from "@shared/types";
import { TABLE_ROWS } from "./constants";

/** The pct formatter for the swing return (fraction -> %). */
function fmtPct(v: number | null): string {
  return v == null ? "—" : `${(v * 100).toFixed(2)}%`;
}

interface Props {
  rows: OracleRow[];
  /** The value column's header (default "Close"; the debt panels pass
   *  "Yield"). */
  valueLabel?: string;
  /** The pivot-window wording in the caption (default the security
   *  grammar's "5-bar-window"; the debt panels pass their 20-row
   *  horizon). */
  windowLabel?: string;
}

export default function OraclePivotsTable({
  rows,
  valueLabel = "Close",
  windowLabel = "5-bar-window",
}: Props) {
  const latest = rows.slice(-TABLE_ROWS).reverse();
  return (
    <Box>
      <Typography variant="caption" color="text.secondary">
        Latest local extremes ({windowLabel} pivots: buy at every
        local minimum, sell at every local maximum; each side speaks
        only at a genuine extreme of its own horizon — a buy passing
        the genuine-deep-min test (drawdown into the pivot from the
        prior 20 rows&apos; high 5%+; a shallower min omits only when a
        materially deeper level is imminent within 20 rows), a sell
        only at a genuine high (no 5%+ fall from the prior 20 rows&apos;
        ceiling, no close 5%+ above within the next 20 rows) —
        anything less never appears as a row; each surviving pivot
        graded 0–100 by its favorable move on either side — 0.3 ×
        the move into it + 0.7 × the move after it, each leg ramped
        from the 2% no-action floor to 10% full; both legs below the
        floor emits nothing; the swing target is the next opposite
        pivot — the hindsight exit / re-entry)
      </Typography>
      <TableContainer sx={{ maxHeight: 320 }}>
        <Table size="small" stickyHeader>
          <TableHead>
            <TableRow>
              <TableCell>Pivot</TableCell>
              <TableCell>Action</TableCell>
              <TableCell align="right">{valueLabel}</TableCell>
              <TableCell align="right">Conf</TableCell>
              <TableCell>Swing target</TableCell>
              <TableCell align="right">Off</TableCell>
              <TableCell align="right">Target px</TableCell>
              <TableCell align="right">Swing</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {latest.map((r) => (
              <PivotRow key={r.date} row={r} />
            ))}
            {latest.length === 0 && (
              <TableRow>
                <TableCell colSpan={8}>
                  <Typography variant="caption" color="text.secondary">
                    No pivots — the code&apos;s history is shorter than one
                    pivot window or the pipeline has not run.
                  </Typography>
                </TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>
      </TableContainer>
    </Box>
  );
}

function PivotRow({ row }: { row: OracleRow }) {
  const swing = row.ext_price != null && row.close != null && row.close !== 0
    ? (row.action === "buy"
        ? row.ext_price / row.close - 1   // buy: exit / entry - 1
        : 1 - row.ext_price / row.close) // sell: sold-high vs re-entry
    : null;
  return (
    <TableRow>
      <TableCell>{fmtDate(row.date)}</TableCell>
      <TableCell>
        <Chip
          size="small"
          color={row.action === "buy" ? "success" : "error"}
          label={row.action === "buy" ? "BUY" : "SELL"}
        />
      </TableCell>
      <TableCell align="right">
        {row.close != null ? row.close.toFixed(2) : "—"}
      </TableCell>
      <TableCell align="right">
        {row.confidence != null
          ? Math.round(row.confidence)
          : "pending"}
      </TableCell>
      <TableCell>{fmtDate(row.ext_date)}</TableCell>
      <TableCell align="right">{row.ext_offset ?? "—"}</TableCell>
      <TableCell align="right">
        {row.ext_price != null ? row.ext_price.toFixed(2) : "—"}
      </TableCell>
      <TableCell align="right">{fmtPct(swing)}</TableCell>
    </TableRow>
  );
}
