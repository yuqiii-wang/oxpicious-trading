/**
 * ExpandedTable — the globally shared data-driven table: the expanded-table
 * style (primary.main sticky header, zebra hover rows, bordered rounded
 * scroll container) + the shared per-column header filters (ticks / date /
 * numeric range, opt-in per column) + LAYERED HEADERS.
 *
 * Header filters are DISABLED BY DEFAULT — they only render when the caller
 * explicitly passes `enableFilters` (sourced from the backend response's
 * `enable_filters` arg). Column `filter` defs alone are not enough: without
 * `enableFilters` the headers show plain labels and no filtering runs.
 *
 * Layered header: a column with `group` renders its label+filter in the
 * SUB-header row, merged under one group header cell (colSpan) in the top
 * row together with every contiguous column sharing the same group label.
 * Columns WITHOUT `group` span both rows (rowSpan 2). Groups must therefore
 * be contiguous in `columns` (caller's responsibility).
 *
 * PAGINATION is OPT-IN via `paginated`: the POST-HEADER-FILTER rows slice
 * into pages under a MUI TablePagination footer (count = filtered.length,
 * so the column filters and the page counts stay coherent — a header
 * filter change re-slices, it never strands the view past the last page).
 * Default off — the full-scroll behavior every existing caller relies on.
 *
 * Column spec:
 *   • key/label         — identity + header text (also the filter label).
 *   • align             — body-cell AND header text alignment (default left).
 *   • width             — fixed width hint on header + body cells (columns
 *     settle compact/even instead of jittering with content).
 *   • render            — custom cell content; default shows the filter
 *     value ("—" when null) or nothing.
 *   • group             — layered-header group label (see above).
 *   • filter            — { type: "ticks" | "date" | "range",
 *     granularity?, frozenFromYears?, value(row) }. Only active when
 *     `enableFilters` is set;
 *     its value(row) ALSO feeds the default cell text regardless. When
 *     active, filters AND across columns and tick menus are tri-state
 *     ((All) ⇔ everything shown); state resets when `filterScopeDeps`
 *     change. Each filter popup also carries an order row (Ascending ⇄
 *     Descending) that makes its column the table's ORDERING KEY — rows
 *     render sorted by it, defaulting to the first date column descending.
 *   • info              — optional header description; renders an InfoMark
 *     beside the header content whose popover explains the column.
 *
 * Rows are zebra-striped; when every row is filtered out a single muted
 * row says so; when `rows` is empty from the start `emptyState` renders.
 * A row can carry INLINE expansion rows beneath it (expandedRows +
 * expandedRowKey — extra rows sharing the same columns and headers, no
 * click handler; the caller owns the expanded state and typically
 * toggles it from onRowClick) and/or ONE full-width content row
 * (expandedContent — arbitrary caller JSX in a colSpan cell beneath the
 * same expanded row: knowledge blocks, nested detail tables). An
 * expandedRowKey CHANGE scrolls its row into view (block nearest), so
 * an expansion driven from OUTSIDE the table (a chart marker click)
 * lands visible.
 */
import { Fragment, memo, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
  Box,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TablePagination,
  TableRow,
  Typography,
} from "@mui/material";
import useTableHeaderFilters, { type HeaderFilterDef } from "@/hooks/table-header-filters";
import { InfoMark } from "@/shared/components/description/InfoMark";
import {
  expandedTableBodyCellSx,
  expandedTableBodyRowSx,
  expandedTableContainerSx,
  expandedTableHeadCellSx,
} from "@/shared/styles/expanded-table-styles";

export interface ExpandedTableFilter<T> {
  type: "ticks" | "date" | "range";
  /** date type only — input granularity (default "date"). */
  granularity?: "date" | "month";
  /** date type only — END-ONLY mode: a single editable end-period
   *  input selecting rows whose stats month EQUALS it (the end − N
   *  years lookback min is auto-frozen as a caption-only stats
   *  window; no From input). The filter STARTS ACTIVE on every scope
   *  reset, seeded at `defaultEndMonth` (else the data's latest
   *  month). */
  frozenFromYears?: number;
  /** The row's filterable value (ticks: string; date: comparable
   *  "YYYY-MM"/"YYYY-MM-DD"; range: number). */
  value: (row: T) => string | number | null;
  /** ticks only — optional per-item content override in the tick menu
   *  (a colored dot before each regime name, ...); default renders the
   *  raw value string. Cosmetic only — filtering still matches on
   *  `value`. */
  renderItem?: (v: string) => ReactNode;
}

export interface ExpandedTableColumn<T> {
  key: string;
  label: string;
  /** Cell AND header text alignment (default left) — headers align with
   *  their values so numeric columns read as one visual column. */
  align?: "left" | "center" | "right";
  /** Fixed width hint for the column (CSS px / any CSS width), applied to
   *  BOTH the header and body cells so auto table-layout settles compact,
   *  even columns instead of jittering per content. */
  width?: number | string;
  render?: (row: T) => ReactNode;
  /** Layered-header group label — contiguous same-label columns merge under
   *  one top-row group cell. */
  group?: string;
  filter?: ExpandedTableFilter<T>;
  /** Header info-mark description — when set, an InfoMark renders beside
   *  the header content (label or filter menu); clicking it opens the
   *  description popover (the "what does this column mean" affordance).
   *  Newlines split into paragraphs. */
  info?: string;
}

export interface ExpandedTableProps<T> {
  columns: ExpandedTableColumn<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  /** Scroll-viewport height in px (sticky header enabled). */
  maxHeight?: number;
  /** Master switch for the per-column header filters — DISABLED by
   *  default. Pass true (typically from the backend response's
   *  `enable_filters` arg) to render the filter menus; column `filter`
   *  defs alone never enable them. */
  enableFilters?: boolean;
  /** Reset all column filters when these deps change (scope change). */
  filterScopeDeps?: unknown[];
  /** END-ONLY date filters (frozenFromYears) seed their end bound at
   *  this period on every scope reset, instead of the data's latest —
   *  keep it in filterScopeDeps so a new value re-seeds. Null/undefined
   *  = latest month. */
  defaultEndMonth?: string | null;
  /** Fired when the user edits / clears the END-ONLY date filter
   *  (the snapshot selector) — the selected "YYYY-MM", or null when
   *  cleared. Passed through to the header-filters hook; see its
   *  docstring. */
  onEndMonthChange?: (month: string | null) => void;
  /** OPT-IN client-side pagination: the post-header-filter rows slice
   *  into pages under a TablePagination footer. Default off (full
   *  scroll). */
  paginated?: boolean;
  /** paginated only — rows-per-page choices (default [20, 50, 100]). */
  rowsPerPageOptions?: number[];
  /** paginated only — initial rows per page (default 20). */
  defaultRowsPerPage?: number;
  /** Rendered instead of the table when `rows` is empty. */
  emptyState?: ReactNode;
  /** Row-click handler (cursor turns pointer when set). */
  onRowClick?: (row: T) => void;
  /** rowKey of the currently selected row (tinted) — paired with
   *  onRowClick to show which row the selection state belongs to. */
  selectedRowKey?: string | null;
  /** Zebra striping on/off. Default true (the alternating paper /
   *  hover-bg rows); false gives every body row the SAME background
   *  (paper) — hover still highlights, expansion rows keep their own
   *  muted shade. */
  zebra?: boolean;
  /** Expandable rows: when `expandedRows` is set, the row whose
   *  rowKey === `expandedRowKey` renders the rows it returns directly
   *  beneath it — INLINE, sharing the same columns and headers (no
   *  nested table, no repeated header row). The caller owns the
   *  expanded state and typically toggles it from onRowClick.
   *  Null/undefined key = no row expanded. */
  expandedRows?: (row: T) => T[];
  expandedRowKey?: string | null;
  /** Click handler for the INLINE expansion rows themselves (cursor
   *  turns pointer when set) — e.g. mark the clicked delay rung's own
   *  trigger days on a chart. The main rows keep onRowClick. */
  onExpandedRowClick?: (row: T) => void;
  /** Arbitrary full-width expansion CONTENT: when set, the row whose
   *  rowKey === `expandedRowKey` renders this block in ONE colSpan cell
   *  directly beneath it (after any inline expandedRows) — knowledge
   *  blocks, nested detail tables. The caller owns the expansion state
   *  (onRowClick toggle) exactly like the inline variant. */
  expandedContent?: (row: T) => ReactNode;
  /** Horizontal cell padding (theme spacing units) of EVERY header and
   *  body cell — for a wide table of many narrow columns (a matrix, a
   *  per-family weight table) that must fit its container. Unset = the
   *  shared look every existing caller has. */
  cellPx?: number;
}

/** Top header-row height (px) — fixed so the sub-header row's sticky top
 *  offset matches; both controlled via the head-cell sx below. */
const HEAD_ROW_H = 28;

/** Header/body cell sx for one column — the column's alignment plus the
 *  fixed width hint (kept off group colSpan cells, which size to the sum
 *  of their sub-columns), plus the table's optional cell padding. Module
 *  scope: shared by the header and the memoized body rows without
 *  identity churn. */
function colSx<T>(
  c: ExpandedTableColumn<T>,
  base: Record<string, unknown>,
  cellPx?: number,
): Record<string, unknown> {
  return {
    ...base,
    textAlign: c.align ?? "left",
    ...(c.width != null ? { width: c.width } : {}),
    ...(cellPx != null ? { px: cellPx } : {}),
  };
}

/** One body row's default cell content: the column's render fn, else the
 *  filter value ("—" when null), else nothing. */
function cellText<T>(
  c: ExpandedTableColumn<T>,
  row: T,
  valueByKey: Map<string, (r: T) => string | number | null>,
): ReactNode {
  if (c.render != null) return c.render(row);
  const valueFn = valueByKey.get(c.key);
  if (valueFn == null) return null;
  const v = valueFn(row);
  return v == null ? (
    <Typography component="span" variant="inherit" color="text.disabled">
      —
    </Typography>
  ) : (
    String(v)
  );
}

interface BodyRowProps<T> {
  row: T;
  /** The row's stable key — mirrored into data-row-key (the expansion
   *  scroll target). */
  rowKey: string;
  columns: ExpandedTableColumn<T>[];
  /** column key → filter value fn (feeds default cell text). */
  valueByKey: Map<string, (r: T) => string | number | null>;
  selected: boolean;
  idx: number;
  /** false = unified background (no zebra alternation). */
  zebra: boolean;
  /** the table's optional cell padding (undefined = the shared default). */
  cellPx?: number;
  onRowClick?: (row: T) => void;
}

/** Unified (non-zebra) body row sx — every row the SAME paper
 *  background; hover still lifts to action.selected. */
const unifiedBodyRowSx = {
  bgcolor: "background.paper",
  "&:hover": { bgcolor: "action.selected" },
} as const;

/** One body row, individually MEMOIZED: a selection-tint change
 *  (selectedRowKey) or a freeze flip re-renders only the affected row
 *  instead of the whole 100+ row body (the tint render measured ~0.9 s
 *  on the Recent Movements forecast table, 2026-09). All props stay
 *  identity-stable for untouched rows (memoized columns in callers). */
function BodyRowImpl<T>({ row, rowKey, columns, valueByKey, selected, idx, zebra, cellPx, onRowClick }: BodyRowProps<T>) {
  return (
    <TableRow
      data-row-key={rowKey}
      onClick={onRowClick ? () => onRowClick(row) : undefined}
      sx={{
        ...(zebra ? expandedTableBodyRowSx(idx) : unifiedBodyRowSx),
        ...(onRowClick ? { cursor: "pointer" } : {}),
        ...(selected ? { bgcolor: "action.selected" } : {}),
      }}
    >
      {columns.map((c) => (
        <TableCell key={c.key} sx={colSx(c, expandedTableBodyCellSx, cellPx)}>
          {cellText(c, row, valueByKey)}
        </TableCell>
      ))}
    </TableRow>
  );
}
const BodyRow = memo(BodyRowImpl) as typeof BodyRowImpl;

export function ExpandedTableImpl<T>({
  columns,
  rows,
  rowKey,
  maxHeight,
  enableFilters = false,
  filterScopeDeps = [],
  defaultEndMonth = null,
  onEndMonthChange,
  paginated = false,
  rowsPerPageOptions,
  defaultRowsPerPage = 20,
  emptyState,
  onRowClick,
  selectedRowKey,
  zebra = true,
  expandedRows,
  expandedRowKey,
  onExpandedRowClick,
  expandedContent,
  cellPx,
}: ExpandedTableProps<T>) {
  // Filters are opt-in via enableFilters (default false — "explicitly said
  // to set up filter args from backend"). Column defs alone are not enough.
  // The value fns stay reachable for DEFAULT CELL TEXT even when the filter
  // UI is off, so render-less columns keep showing their values.
  // Memoized on `columns`: identity stability here keeps the header-filter
  // hook's memos AND the memoized body rows from recomputing on every
  // parent render.
  const filterDefs: HeaderFilterDef<T>[] = useMemo(
    () =>
      enableFilters
        ? columns
            .filter((c) => c.filter != null)
            .map((c) => ({
              key: c.key,
              label: c.label,
              type: c.filter!.type,
              granularity: c.filter!.granularity,
              frozenFromYears: c.filter!.frozenFromYears,
              value: c.filter!.value,
              renderItem: c.filter!.renderItem,
            }))
        : [],
    [columns, enableFilters],
  );
  const valueByKey = useMemo(
    () =>
      new Map(
        columns
          .filter((c) => c.filter != null)
          .map((c) => [c.key, c.filter!.value] as const),
      ),
    [columns],
  );
  const { filtered, menuFor } = useTableHeaderFilters(
    filterDefs,
    rows,
    filterScopeDeps,
    defaultEndMonth,
    onEndMonthChange,
  );

  // Pagination state — the page CLAMPS into the available filtered rows so
  // a filter shrinking the set never strands the view past the last page
  // (the DbAudit TableWorkloadTable / TrainLogsDialog precedent).
  const [page, setPage] = useState(0);
  const [rowsPerPage, setRowsPerPage] = useState(defaultRowsPerPage);
  const maxPage = Math.max(0, Math.ceil(filtered.length / rowsPerPage) - 1);
  useEffect(() => {
    if (page > maxPage) setPage(maxPage);
  }, [page, maxPage]);

  // An expandedRowKey CHANGE brings its row into view — an expansion
  // driven from OUTSIDE the table (a chart marker click) must land
  // visible; a click-driven one already is (block nearest = no-op).
  const containerRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    if (expandedRowKey == null) return;
    containerRef.current
      ?.querySelector(`[data-row-key="${CSS.escape(expandedRowKey)}"]`)
      ?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [expandedRowKey]);

  if (rows.length === 0 && emptyState != null) {
    return <>{emptyState}</>;
  }

  // The page slice rides AFTER the header filters — pagination counts and
  // filtering stay coherent (footer count = filtered.length).
  const pageRows = paginated
    ? filtered.slice(page * rowsPerPage, (page + 1) * rowsPerPage)
    : filtered;

  const layered = columns.some((c) => c.group != null);
  // Contiguous group runs — standalone columns keep their own run (group null).
  const runs: Array<{ group: string | null; cols: ExpandedTableColumn<T>[] }> = [];
  for (const c of columns) {
    const last = runs[runs.length - 1];
    if (c.group != null && last != null && last.group === c.group) {
      last.cols.push(c);
    } else {
      runs.push({ group: c.group ?? null, cols: [c] });
    }
  }

  const headSx = { ...expandedTableHeadCellSx, height: HEAD_ROW_H, py: 0.4 } as const;
  const subSx = { ...expandedTableHeadCellSx, position: "sticky", top: HEAD_ROW_H, py: 0.4 } as const;
  const groupSx = { ...headSx, textAlign: "center" } as const;

  const headContent = (c: ExpandedTableColumn<T>, def?: HeaderFilterDef<T>): ReactNode => {
    const content = c.filter != null && def != null ? menuFor(def) : c.label;
    if (c.info == null) return content;
    return (
      <Box component="span" sx={{ display: "inline-flex", alignItems: "center" }}>
        {content}
        <InfoMark title={c.label} description={c.info} />
      </Box>
    );
  };

  const defByKey = new Map(filterDefs.map((d) => [d.key, d]));

  return (
    <>
      <TableContainer
        ref={containerRef}
        // Paginated: square off the bottom corners so the pagination footer
        // attaches flush beneath the container's border.
        sx={
          paginated
            ? { ...expandedTableContainerSx(maxHeight), borderRadius: "4px 4px 0 0" }
            : expandedTableContainerSx(maxHeight)
        }
      >
        <Table size="small" stickyHeader>
          <TableHead>
            <TableRow>
              {runs.map((run) =>
                run.group == null ? (
                  <TableCell
                    key={run.cols[0].key}
                    sx={colSx(run.cols[0], {
                      ...headSx,
                      ...(layered ? { position: "sticky", top: 0 } : {}),
                    }, cellPx)}
                    rowSpan={layered ? 2 : undefined}
                  >
                    {headContent(run.cols[0], defByKey.get(run.cols[0].key))}
                  </TableCell>
                ) : (
                  <TableCell
                    key={`g-${run.group}`}
                    sx={{ ...groupSx, position: "sticky", top: 0 }}
                    colSpan={run.cols.length}
                  >
                    {run.group}
                  </TableCell>
                ),
              )}
            </TableRow>
            {layered && (
              <TableRow>
                {runs.flatMap((run) =>
                  run.group == null
                    ? []
                    : run.cols.map((c) => (
                        <TableCell key={c.key} sx={colSx(c, subSx, cellPx)}>
                          {headContent(c, defByKey.get(c.key))}
                        </TableCell>
                      )),
                )}
              </TableRow>
            )}
          </TableHead>
          <TableBody>
            {filtered.length === 0 ? (
              <TableRow>
                <TableCell colSpan={columns.length} sx={expandedTableBodyCellSx}>
                  <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.68rem" }}>
                    all rows filtered out — clear a header filter
                  </Typography>
                </TableCell>
              </TableRow>
            ) : (
              pageRows.map((row, idx) => {
                const key = rowKey(row);
                const extra =
                  expandedRows != null &&
                  expandedRowKey != null &&
                  key === expandedRowKey
                    ? expandedRows(row)
                    : null;
                return (
                  <Fragment key={key}>
                    <BodyRow<T>
                      row={row}
                      rowKey={key}
                      columns={columns}
                      valueByKey={valueByKey}
                      selected={selectedRowKey != null && key === selectedRowKey}
                      idx={idx}
                      zebra={zebra}
                      cellPx={cellPx}
                      onRowClick={onRowClick}
                    />
                    {extra?.map((er, ei) => (
                      // Inline expansion rows: SAME columns, no headers —
                      // a muted fixed shade (distinct from the main rows
                      // whichever zebra mode), optionally clickable.
                      <TableRow
                        key={`${key}-x-${ei}`}
                        onClick={onExpandedRowClick ? () => onExpandedRowClick(er) : undefined}
                        sx={{
                          ...expandedTableBodyRowSx(idx + ei + 1),
                          bgcolor: "action.hover",
                          ...(onExpandedRowClick ? { cursor: "pointer" } : {}),
                        }}
                      >
                        {columns.map((c) => (
                          <TableCell key={c.key} sx={colSx(c, expandedTableBodyCellSx, cellPx)}>
                            {cellText(c, er, valueByKey)}
                          </TableCell>
                        ))}
                      </TableRow>
                    ))}
                    {expandedContent != null && key === expandedRowKey && (
                      // The arbitrary full-width expansion row — the caller
                      // block owns its padding; zero here so nested outlined
                      // tables sit flush.
                      <TableRow key={`${key}-xc`}>
                        <TableCell
                          colSpan={columns.length}
                          sx={{ p: 0, border: "none", bgcolor: "action.hover" }}
                        >
                          {expandedContent(row)}
                        </TableCell>
                      </TableRow>
                    )}
                  </Fragment>
                );
              })
            )}
          </TableBody>
        </Table>
      </TableContainer>
      {paginated && (
        <TablePagination
          component="div"
          count={filtered.length}
          page={page}
          onPageChange={(_, p) => setPage(p)}
          rowsPerPage={rowsPerPage}
          onRowsPerPageChange={(e) => {
            setRowsPerPage(parseInt(e.target.value, 10));
            setPage(0);
          }}
          rowsPerPageOptions={rowsPerPageOptions ?? [20, 50, 100]}
          size="small"
          sx={{
            border: "1px solid",
            borderTop: 0,
            borderColor: "divider",
            borderRadius: "0 0 4px 4px",
          }}
        />
      )}
    </>
  );
}

// Memoized — callers that memoize their column defs / rowKey / callbacks
// (ForecastTable) keep this heavy 100+ row body out of unrelated parent
// re-renders (trigger-day freeze / chip state flips).
export const ExpandedTable = memo(ExpandedTableImpl) as typeof ExpandedTableImpl;

export default ExpandedTable;
