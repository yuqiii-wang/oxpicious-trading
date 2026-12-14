/**
 * EntityPositionsTable — the TICKED (selected) buckets of the Entity page's
 * composition bars (a bucket = a report date, or the quarter its reports
 * fall in), as a table of the entity's POSITIONS: every security it holds,
 * measured by the bar chart's active measure. The counterpart of the ETF
 * Holdings page's QuarterlyChangesTable (whose rows are industries and
 * whose numbers are normalized weights); here the numbers are ABSOLUTE
 * sizes — nothing is normalized:
 *
 *   • one column per ticked bucket — the position's measure there
 *     (quantity = the holding count the report prints, or value = quantity
 *     × the report-date close), the OTHER measure muted under it. A
 *     security absent from a bucket renders "—" (the holder is not on that
 *     report's list); one listed but unmeasurable renders "unpriced" /
 *     "no count" — never a stand-in number. A bucket carrying a report
 *     stored with no full list (a data gap) is tagged in its column header.
 *   • one Δ column per CONSECUTIVE pair of ticked buckets, in the active
 *     measure (the other measure's Δ muted under it), and — with 2+ ticks —
 *     a final "Total Δ" column (first ticked → last), tagged NEW / EXIT
 *     when the security enters / leaves the entity's lists between them. A
 *     not-listed side counts as 0; a side the report lists but cannot
 *     measure (no close at that date) leaves the Δ unknown ("—").
 *
 * Rows cover the UNION of securities across the ticked buckets. With one
 * tick the rows are ranked by the measure; with more, the biggest movers
 * (|Total Δ|) head the table. Each security keeps the bar chart's color
 * dot (a listed series) so rows can be matched back to bar segments.
 */
import { useMemo } from "react";
import type { ReactNode } from "react";
import {
  Box,
  Chip,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
} from "@mui/material";
import {
  expandedTableBodyRowSx,
  expandedTableContainerSx,
  expandedTableHeadCellSx,
  expandedTableNumCellSx,
} from "@/shared/styles/expanded-table-styles";
import { DOWN_COLOR, UP_COLOR } from "@/theme/chart-palette";
import useTableHeaderFilters, { type HeaderFilterDef } from "@/hooks/table-header-filters";
import {
  bucketTotal,
  compareSeries,
  fmtMeasure,
  fmtMeasureDelta,
  isMeasureMove,
  type EntityBars,
  type EntityBucket,
  type EntityMeasure,
  type MeasureSeries,
} from "./entityModel";

interface Props {
  /** The entity's composition model (its securities + buckets). */
  bars: EntityBars | null;
  /** ALL loaded buckets, ascending — tickedIdxs index into this. */
  buckets: EntityBucket[];
  /** Indexes of the ticked bars, ascending (≥ 1). */
  tickedIdxs: number[];
  /** code → color for the securities the bar chart lists as their own
   *  series (the fold has none — its rows show a hollow dot). */
  colorByCode: Record<string, string>;
  /** The bar chart's active measure — the table's main numbers. */
  measure: EntityMeasure;
}

/** One security's row across the ticked dates. */
interface PositionRow {
  code: string;
  label: string;
  secType: "etf" | "stock" | null;
  /** Per ticked date: on that report's list. */
  listed: boolean[];
  /** The active measure per ticked date, its deltas and total. */
  primary: MeasureSeries;
  /** The other measure's deltas and total (shown muted). */
  secondary: MeasureSeries;
  /** Why the OTHER measure is unknown on a ticked date ("" = known /
   *  not listed). */
  secondaryNote: string[];
}

const FILTER_DEFS: HeaderFilterDef<PositionRow>[] = [
  // the only column-wide dimension here is the security TYPE (ETF /
  // Stock); the per-date position / delta columns are dynamic per selection
  // and stay unfiltered.
  {
    key: "type",
    label: "Security",
    type: "ticks",
    value: (r) => (r.secType === "etf" ? "ETF" : r.secType === "stock" ? "Stock" : null),
  },
];

/** Muted small text under a main number. */
function Sub({ children }: { children: ReactNode }) {
  return (
    <Box component="span" sx={{ opacity: 0.45, ml: 0.5, fontSize: "0.62rem" }}>
      {children}
    </Box>
  );
}

/** A muted, faint value standing in for an unknown one. */
function Unknown({ children }: { children: ReactNode }) {
  return <Box component="span" sx={{ opacity: 0.4, fontSize: "0.68rem" }}>{children}</Box>;
}

export default function EntityPositionsTable({
  bars,
  buckets,
  tickedIdxs,
  colorByCode,
  measure,
}: Props) {
  const ticked = useMemo(
    () => tickedIdxs.map((i) => buckets[i]).filter(Boolean),
    [buckets, tickedIdxs],
  );
  const otherMeasure: EntityMeasure = measure === "value" ? "quantity" : "value";

  const rows = useMemo<PositionRow[]>(() => {
    if (!bars || ticked.length === 0) return [];
    const codes = new Set<string>();
    for (const d of ticked) {
      for (const code of d.quantity.keys()) codes.add(code);
    }
    const out: PositionRow[] = [];
    for (const code of codes) {
      const sec = bars.securities.get(code);
      const listed = ticked.map((d) => d.quantity.has(code));
      const count = ticked.map((d) => d.quantity.get(code) ?? null);
      const value = ticked.map((d) => d.value.get(code) ?? null);
      // compareSeries reads a value only where the position is listed
      const primaryRaw = measure === "value" ? value : count;
      const secondaryRaw = measure === "value" ? count : value;
      out.push({
        code,
        label: sec?.label ?? code,
        secType: sec?.secType ?? null,
        listed,
        primary: compareSeries(listed, primaryRaw),
        secondary: compareSeries(listed, secondaryRaw),
        secondaryNote: ticked.map((_, i) => {
          if (!listed[i]) return "";
          if (secondaryRaw[i] != null) return "";
          return measure === "quantity" && count[i] != null ? "unpriced" : "no count";
        }),
      });
    }
    if (ticked.length < 2) {
      // one date: the largest position first (unmeasurable last)
      out.sort((a, b) => (b.primary.values[0] ?? -1) - (a.primary.values[0] ?? -1));
    } else {
      // biggest movers first (|Total Δ| desc); ties by the latest measure desc
      out.sort((a, b) => {
        const d = Math.abs(b.primary.totalDelta ?? 0) - Math.abs(a.primary.totalDelta ?? 0);
        if (d !== 0) return d;
        const la = a.primary.values[a.primary.values.length - 1] ?? 0;
        const lb = b.primary.values[b.primary.values.length - 1] ?? 0;
        return lb - la;
      });
    }
    return out;
  }, [bars, ticked, measure]);

  // Security-type tick filter — BEFORE the early return (rules of hooks);
  // the filter resets when the ticked-date selection changes.
  const { filtered: visibleRows, menuFor } = useTableHeaderFilters(
    FILTER_DEFS,
    rows,
    [tickedIdxs],
  );

  if (ticked.length === 0) return null;

  // Security + date cols (+ consecutive Δ cols + Total Δ with 2+ ticks).
  const compare = ticked.length >= 2;

  return (
    <TableContainer sx={expandedTableContainerSx(420)}>
      <Table size="small" stickyHeader>
        <TableHead>
          <TableRow>
            <TableCell
              sx={{ ...expandedTableHeadCellSx, position: "sticky", left: 0, zIndex: 3 }}
            >
              {menuFor(FILTER_DEFS[0])}
            </TableCell>
            {ticked.map((d) => (
              <TableCell key={d.key} align="right" sx={expandedTableHeadCellSx}>
                <Box>{d.key}</Box>
                <Box sx={{ fontSize: "0.58rem", fontWeight: 400, opacity: 0.8 }}>
                  {d.nHeld} listed · Σ {fmtMeasure(bucketTotal(d, measure), measure)}
                  {/* a report stored with no full list: the date is a data
                      gap — tagged so a missing holder is not read as a
                      sale */}
                  {d.nNoFull > 0 && ` · ${d.nNoFull} no full list`}
                </Box>
                {/* a quarter column names the report dates folded into it */}
                {d.reportDates.length > 1 && (
                  <Box sx={{ fontSize: "0.58rem", fontWeight: 400, opacity: 0.65 }}>
                    {d.reportDates.join(", ")}
                  </Box>
                )}
              </TableCell>
            ))}
            {compare && ticked.slice(1).map((later, i) => (
              <TableCell key={`delta-${i}`} align="right" sx={expandedTableHeadCellSx}>
                Δ {ticked[i].key}→{later.key}
              </TableCell>
            ))}
            {compare && (
              <TableCell align="right" sx={expandedTableHeadCellSx}>
                Total Δ
              </TableCell>
            )}
          </TableRow>
        </TableHead>
        <TableBody>
          {visibleRows.map((row, idx) => {
            // NEW = absent from the first ticked date, present in the last;
            // EXIT = the reverse (per-row — filter-safe indices).
            const last = row.listed.length - 1;
            const isNew = compare && !row.listed[0] && row.listed[last];
            const isExit = compare && row.listed[0] && !row.listed[last];
            const totalMove = isMeasureMove(row.primary.totalDelta);
            const totalColor = compare && totalMove
              ? ((row.primary.totalDelta ?? 0) > 0 ? UP_COLOR : DOWN_COLOR)
              : undefined;
            const color = colorByCode[row.code];
            return (
              <TableRow
                key={row.code}
                hover
                sx={{
                  ...expandedTableBodyRowSx(idx),
                  "&:hover": { bgcolor: "action.hover" },
                }}
              >
                <TableCell
                  sx={{
                    ...expandedTableNumCellSx,
                    fontWeight: 600,
                    position: "sticky",
                    left: 0,
                    zIndex: 1,
                    bgcolor: idx % 2 === 0 ? "background.paper" : "action.hover",
                  }}
                >
                  <Box sx={{ display: "flex", alignItems: "center", gap: 0.5 }}>
                    <Box
                      component="span"
                      sx={{
                        display: "inline-block",
                        width: 8,
                        height: 8,
                        borderRadius: "50%",
                        bgcolor: color ?? "transparent",
                        border: color ? undefined : "1px solid",
                        borderColor: "divider",
                        flexShrink: 0,
                      }}
                    />
                    {row.label}
                    {row.secType && (
                      <Chip
                        label={row.secType === "etf" ? "ETF" : "Stock"}
                        size="small"
                        variant="outlined"
                        sx={{
                          ml: 0.5,
                          height: 14,
                          fontSize: "0.55rem",
                          fontWeight: 700,
                          letterSpacing: "0.03em",
                        }}
                      />
                    )}
                  </Box>
                </TableCell>
                {row.listed.map((isListed, i) => (
                  <TableCell key={i} align="right" sx={expandedTableNumCellSx}>
                    {!isListed ? (
                      <Unknown>—</Unknown>
                    ) : row.primary.values[i] == null ? (
                      <Unknown>
                        {measure === "value" && row.secondary.values[i] != null ? "unpriced" : "no count"}
                      </Unknown>
                    ) : (
                      <>
                        {fmtMeasure(row.primary.values[i], measure)}
                        <Sub>
                          {row.secondary.values[i] != null
                            ? fmtMeasure(row.secondary.values[i], otherMeasure)
                            : row.secondaryNote[i]}
                        </Sub>
                      </>
                    )}
                  </TableCell>
                ))}
                {row.primary.deltas.map((d, i) => (
                  <TableCell
                    key={`d-${i}`}
                    align="right"
                    sx={{
                      ...expandedTableNumCellSx,
                      ...(isMeasureMove(d)
                        ? { color: (d ?? 0) > 0 ? UP_COLOR : DOWN_COLOR }
                        : {}),
                    }}
                  >
                    {fmtMeasureDelta(d, measure)}
                    <Sub>{fmtMeasureDelta(row.secondary.deltas[i], otherMeasure)}</Sub>
                  </TableCell>
                ))}
                {compare && (
                  <TableCell
                    align="right"
                    sx={{
                      ...expandedTableNumCellSx,
                      fontWeight: 700,
                      ...(totalColor ? { color: totalColor } : {}),
                    }}
                  >
                    {fmtMeasureDelta(row.primary.totalDelta, measure)}
                    <Sub>{fmtMeasureDelta(row.secondary.totalDelta, otherMeasure)}</Sub>
                    {(isNew || isExit) && (
                      <Chip
                        label={isNew ? "NEW" : "EXIT"}
                        size="small"
                        color={isNew ? "success" : "default"}
                        variant="outlined"
                        sx={{
                          ml: 0.75,
                          height: 14,
                          fontSize: "0.55rem",
                          fontWeight: 700,
                          letterSpacing: "0.03em",
                        }}
                      />
                    )}
                  </TableCell>
                )}
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </TableContainer>
  );
}
