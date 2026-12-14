/**
 * SecHoldersTable — collapsible security-holders table (top-N holders per
 * periodic report) shared by the DataViz ETF (EtfMarginPanel) and Stock
 * (StockPanel) baseline panels.
 *
 * The who-HOLDS side per the DB registry split: stats.sec_holders /
 * stats.sec_holder_positions (a stock's 前十大股东, an ETF's 前十名基金
 * 份额持有人). The who-ISSUES side is SecIssuerPanel (stats.sec_issuers —
 * the fund manager / listed company).
 *
 * Data sources:
 *   • /api/sec-holders/reports?code=…  — report dates carrying holder rows
 *   • /api/sec-holders?code=…[&date=…] — one report's top-N holder lists
 *     (stocks: 前十名股东 + 前十名无限售条件股东; ETFs: 前十名基金份额持有人)
 *
 * Mirrors the shared expansion-panel contract of CompositionPieChart and
 * LinkedEtfsFeedersTable: controlled `open`/`onToggle`, optional `hideButton`
 * + lifted `refreshKey`/`onLoadingChange` so parent panels can place the
 * Holders toggle on the same horizontal button row as Composition.
 *
 * Visual style matches LinkedEtfsFeedersTable via expanded-table-styles
 * (primary header, sticky Σ concentration row, zebra body rows). When
 * multiple report dates or holder list types exist, compact chips let the
 * user switch inline with an in-flight spinner beside the controls.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Box,
  Button,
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
  useTheme,
} from "@mui/material";
import { People as PeopleIcon } from "@mui/icons-material";
import RefreshButton from "@/components/RefreshButton";
import {
  fetchSecHolderReports,
  fetchSecHolders,
  invalidateSecHoldersCache,
} from "@/lib/api-client";
import { fmtDate } from "@/shared/datetime";
import {
  expandedTableAggCellSx,
  expandedTableBodyCellSx,
  expandedTableBodyRowSx,
  expandedTableContainerSx,
  expandedTableHeadCellSx,
  expandedTableNumCellSx,
} from "@/shared/styles/expanded-table-styles";
import type {
  HolderListGroup,
  HolderReportEntry,
  HolderRow,
  HoldersResponse,
} from "@shared/types";

/** Stable color per holder type (`label_dim` domain `sec_owner_type`). */
const HOLDER_TYPE_COLORS: Record<number, string> = {
  8: "#c9a227", // state — gold
  0: "#4472c4", // fund_manager — blue
  7: "#7fa6d9", // fund — lighter blue
  3: "#70ad47", // insurance — green
  4: "#9e5fc1", // bank — purple
  1: "#e07b39", // broker — orange
  2: "#5fb3a1", // asset_manager — teal
  5: "#8c8c8c", // company — grey
  9: "#d94f70", // individual — red
  6: "#b3b3b3", // other — light grey
};

/** Readable display labels for `label_dim` domain `sec_owner_type`. */
const HOLDER_TYPE_LABELS: Record<number, string> = {
  8: "State",
  0: "Fund mgr",
  7: "Fund",
  3: "Insurance",
  4: "Bank",
  1: "Broker",
  2: "Asset mgmt",
  5: "Company",
  9: "Individual",
  6: "Other",
};

/** Readable display labels for `label_dim` domain `holder_list_type`. */
const LIST_TYPE_LABELS: Record<number, string> = {
  0: "All Shareholders",
  1: "Float Shareholders",
  2: "Fund Holders",
};

/** Readable display labels for `label_dim` domain `sec_owner_sub_type`
 *  (the state-owned refinement — rows carry it only when state-owned). */
const HOLDER_SUB_TYPE_LABELS: Record<number, string> = {
  0: "State fund",
  1: "State ins",
  2: "State bank",
  3: "State broker",
  4: "State fund mgr",
  5: "State asset mgmt",
  6: "State co.",
};

/** Sub-type chip color — the whole vocabulary is the state family. */
const HOLDER_SUB_TYPE_COLOR = "#c9a227";

const FMT_SHARES = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 });

function fmtShares(v: number | null): string {
  if (v == null || !Number.isFinite(v)) return "—";
  return FMT_SHARES.format(v);
}

function fmtRatio(v: number | null): string {
  if (v == null || !Number.isFinite(v)) return "—";
  return `${v.toFixed(2)}%`;
}

function listTypeLabel(g: HolderListGroup): string {
  return LIST_TYPE_LABELS[g.list_type] ?? g.list_type_label ?? `List ${g.list_type}`;
}

interface Props {
  /** Security code — bare ETF ("510300") or suffixed/bare stock ("600000.SS"). */
  code: string;
  /** Selects the held-size column unit ("份" for ETF, "股" for stock). */
  secType: "etf" | "stock";
  /** Controlled open state — lifted to parent so ChartCard grows to fit. */
  open: boolean;
  onToggle: () => void;
  /** When true, the toggle + refresh buttons are owned by the parent panel's
   *  shared button row. Defaults to false (standalone mode). */
  hideButton?: boolean;
  /** External refresh key owned by parent when hideButton=true. */
  refreshKey?: number;
  /** Parent loading-state notifications (hideButton mode). */
  onLoadingChange?: (loading: boolean) => void;
}

export default function SecHoldersTable({
  code,
  secType,
  open,
  onToggle,
  hideButton = false,
  refreshKey: externalRefreshKey,
  onLoadingChange,
}: Props) {
  const theme = useTheme();
  const [loading, setLoading] = useState(false);
  const [dateLoading, setDateLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reports, setReports] = useState<HolderReportEntry[]>([]);
  const [holders, setHolders] = useState<HoldersResponse | null>(null);
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  const [selectedListType, setSelectedListType] = useState<number | null>(null);
  const [internalRefreshKey, setInternalRefreshKey] = useState(0);
  const refreshKey = externalRefreshKey ?? internalRefreshKey;

  const onLoadingChangeRef = useRef(onLoadingChange);
  onLoadingChangeRef.current = onLoadingChange;
  // Generation guard for on-demand report-date switches so rapid clicks
  // cannot resolve out of order.
  const dateGenRef = useRef(0);

  // Reset state whenever the security code changes so stale rows from a
  // previous ETF/stock never flash.
  useEffect(() => {
    dateGenRef.current += 1;
    setReports([]);
    setHolders(null);
    setSelectedDate(null);
    setSelectedListType(null);
    setError(null);
    setLoading(false);
    setDateLoading(false);
  }, [code]);

  // Initial fetch on open (and on refreshKey bump): load the report-date
  // index and the latest report's holder lists in parallel.
  useEffect(() => {
    if (!open || !code) return;
    let cancelled = false;
    const gen = ++dateGenRef.current;
    setLoading(true);
    setDateLoading(false);
    onLoadingChangeRef.current?.(true);
    setError(null);
    Promise.all([fetchSecHolderReports(code), fetchSecHolders(code)])
      .then(([repResp, holdResp]) => {
        if (cancelled || gen !== dateGenRef.current) return;
        setReports(repResp.reports);
        setHolders(holdResp);
        setSelectedDate(holdResp.report_date ?? repResp.reports[0]?.report_date ?? null);
        setSelectedListType(null);
        setLoading(false);
        onLoadingChangeRef.current?.(false);
      })
      .catch((e: Error) => {
        if (cancelled || gen !== dateGenRef.current) return;
        setError(e.message);
        setLoading(false);
        onLoadingChangeRef.current?.(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, code, refreshKey]);

  const handleRefresh = () => {
    invalidateSecHoldersCache(code);
    setInternalRefreshKey((k) => k + 1);
  };

  // Switch to another report date while keeping the current table mounted
  // with an inline spinner (never a silent reload).
  const handleSelectDate = (nextDate: string) => {
    if (nextDate === selectedDate || !code) return;
    const gen = ++dateGenRef.current;
    setSelectedDate(nextDate);
    setDateLoading(true);
    setError(null);
    onLoadingChangeRef.current?.(true);
    fetchSecHolders(code, nextDate)
      .then((resp) => {
        if (gen !== dateGenRef.current) return;
        setHolders(resp);
        setDateLoading(false);
        onLoadingChangeRef.current?.(false);
      })
      .catch((e: Error) => {
        if (gen !== dateGenRef.current) return;
        setError(e.message);
        setDateLoading(false);
        onLoadingChangeRef.current?.(false);
      });
  };

  const groups = useMemo(() => holders?.groups ?? [], [holders]);

  // Active holder list group: honor explicit user choice if present in this
  // report, otherwise prefer list_type=0 (shareholder_full) then groups[0].
  const activeGroup = useMemo<HolderListGroup | null>(() => {
    if (groups.length === 0) return null;
    if (selectedListType != null) {
      const hit = groups.find((g) => g.list_type === selectedListType);
      if (hit) return hit;
    }
    return groups.find((g) => g.list_type === 0) ?? groups[0];
  }, [groups, selectedListType]);

  const rows: HolderRow[] = useMemo(() => activeGroup?.rows ?? [], [activeGroup]);

  // Show the Nature (股东性质) column only when at least one row carries it
  // (ETF holder lists and SSE XBRL lists leave it null).
  const showNature = useMemo(
    () => rows.some((r) => r.holder_nature != null && r.holder_nature.trim() !== ""),
    [rows],
  );

  // Show the Sub type column only when at least one row is state-owned
  // (the sub_type vocabulary is the state-owned refinement; null else).
  const showSubType = useMemo(
    () => rows.some((r) => r.holder_sub_type != null),
    [rows],
  );

  // Concentration totals across the active top-N list for the sticky Σ row.
  const { sumShares, sumRatio } = useMemo(() => {
    let sh = 0;
    let hasSh = false;
    let rt = 0;
    let hasRt = false;
    for (const r of rows) {
      if (r.hold_shares != null && Number.isFinite(r.hold_shares)) {
        sh += r.hold_shares;
        hasSh = true;
      }
      if (r.hold_ratio_pct != null && Number.isFinite(r.hold_ratio_pct)) {
        rt += r.hold_ratio_pct;
        hasRt = true;
      }
    }
    return {
      sumShares: hasSh ? sh : null,
      sumRatio: hasRt ? rt : null,
    };
  }, [rows]);

  const aggSx = expandedTableAggCellSx(theme);
  const sharesHeader = secType === "etf" ? "Held Units (份)" : "Held Shares (股)";
  const reportDateDisplay = holders?.report_date ?? selectedDate;
  const hasRows = rows.length > 0;
  const isBusy = loading || dateLoading;

  return (
    <Box>
      {!hideButton && (
        <Box sx={{ display: "flex", alignItems: "center", gap: 0.5, flexWrap: "wrap" }}>
          <Button
            size="small"
            variant="outlined"
            startIcon={<PeopleIcon />}
            onClick={onToggle}
            sx={{ fontSize: "0.7rem", textTransform: "none", mt: 0.5 }}
          >
            {open ? "Hide Holders" : "Holders"}
          </Button>
          {open && (
            <RefreshButton
              onClick={handleRefresh}
              loading={isBusy}
              size="tiny"
              tooltip={`Refresh holders for ${code}`}
            />
          )}
        </Box>
      )}

      {open && (
        <Box sx={{ mt: 1 }}>
          {loading && !holders && (
            <Stack direction="row" spacing={1} alignItems="center">
              <CircularProgress size={16} />
              <Typography variant="caption" color="text.secondary">
                Loading security holders…
              </Typography>
            </Stack>
          )}
          {error && (
            <Alert severity="error" sx={{ py: 0.5, mb: 0.5 }}>
              {error}
            </Alert>
          )}
          {holders && (
            <>
              {!hasRows ? (
                <Stack direction="row" spacing={1} alignItems="center">
                  <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.7rem" }}>
                    No security holder data available for {code}.
                  </Typography>
                  {isBusy && <CircularProgress size={14} />}
                </Stack>
              ) : (
                <>
                  {/* Header line: table title + summary + in-flight spinner */}
                  <Stack
                    direction="row"
                    spacing={1}
                    alignItems="center"
                    sx={{ mb: 0.5 }}
                    flexWrap="wrap"
                    useFlexGap
                  >
                    <Typography variant="subtitle2" sx={{ fontSize: "0.78rem", fontWeight: 700 }}>
                      Security Holders
                    </Typography>
                    <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.7rem" }}>
                      {rows.length} holder{rows.length === 1 ? "" : "s"}
                      {sumRatio != null ? ` · Σ ${fmtRatio(sumRatio)}` : ""}
                      {reportDateDisplay ? ` · as of ${fmtDate(reportDateDisplay)}` : ""}
                    </Typography>
                    {activeGroup && groups.length === 1 && (
                      <Chip
                        label={listTypeLabel(activeGroup)}
                        size="small"
                        variant="outlined"
                        sx={{ fontSize: "0.62rem", height: 18 }}
                      />
                    )}
                    {isBusy && <CircularProgress size={14} />}
                  </Stack>

                  {/* Optional controls row: report-date chips + list-type toggle */}
                  {(reports.length > 1 || groups.length > 1) && (
                    <Stack
                      direction="row"
                      spacing={1.5}
                      alignItems="center"
                      sx={{ mb: 0.75 }}
                      flexWrap="wrap"
                      useFlexGap
                    >
                      {reports.length > 1 && (
                        <Stack direction="row" spacing={0.5} alignItems="center" flexWrap="wrap" useFlexGap>
                          <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.65rem" }}>
                            Report:
                          </Typography>
                          {reports.map((rep) => {
                            const active = rep.report_date === selectedDate;
                            return (
                              <Chip
                                key={rep.report_date}
                                label={rep.report_date}
                                size="small"
                                clickable
                                color={active ? "primary" : "default"}
                                variant={active ? "filled" : "outlined"}
                                onClick={() => handleSelectDate(rep.report_date)}
                                sx={{ fontSize: "0.65rem", height: 20 }}
                              />
                            );
                          })}
                        </Stack>
                      )}
                      {groups.length > 1 && (
                        <Stack direction="row" spacing={0.5} alignItems="center" flexWrap="wrap" useFlexGap>
                          <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.65rem" }}>
                            List:
                          </Typography>
                          {groups.map((g) => {
                            const active = activeGroup?.list_type === g.list_type;
                            return (
                              <Chip
                                key={g.list_type}
                                label={listTypeLabel(g)}
                                size="small"
                                clickable
                                color={active ? "secondary" : "default"}
                                variant={active ? "filled" : "outlined"}
                                onClick={() => setSelectedListType(g.list_type)}
                                sx={{ fontSize: "0.65rem", height: 20 }}
                              />
                            );
                          })}
                        </Stack>
                      )}
                    </Stack>
                  )}

                  <TableContainer sx={expandedTableContainerSx(420)}>
                    <Table size="small">
                      <TableHead>
                        <TableRow>
                          <TableCell sx={expandedTableHeadCellSx} align="right">#</TableCell>
                          <TableCell sx={expandedTableHeadCellSx}>Holder</TableCell>
                          <TableCell sx={expandedTableHeadCellSx}>Type</TableCell>
                          {showSubType && (
                            <TableCell sx={expandedTableHeadCellSx}>Sub type</TableCell>
                          )}
                          {showNature && (
                            <TableCell sx={expandedTableHeadCellSx}>Nature</TableCell>
                          )}
                          <TableCell sx={expandedTableHeadCellSx} align="right">
                            {sharesHeader}
                          </TableCell>
                          <TableCell sx={expandedTableHeadCellSx} align="right">
                            Ratio %
                          </TableCell>
                        </TableRow>
                      </TableHead>
                      <TableBody>
                        {/* Sticky concentration summary row */}
                        <TableRow>
                          <TableCell sx={aggSx} align="right">Σ</TableCell>
                          <TableCell sx={aggSx}>
                            {rows.length} holder{rows.length === 1 ? "" : "s"}
                          </TableCell>
                          <TableCell sx={aggSx}>—</TableCell>
                          {showSubType && <TableCell sx={aggSx}>—</TableCell>}
                          {showNature && <TableCell sx={aggSx}>—</TableCell>}
                          <TableCell sx={aggSx} align="right">
                            <span style={{ fontFamily: "monospace" }}>{fmtShares(sumShares)}</span>
                          </TableCell>
                          <TableCell sx={aggSx} align="right">
                            <span style={{ fontFamily: "monospace" }}>{fmtRatio(sumRatio)}</span>
                          </TableCell>
                        </TableRow>
                        {rows.map((r, idx) => {
                          const typeLabel =
                            r.holder_type != null
                              ? (HOLDER_TYPE_LABELS[r.holder_type] ?? r.holder_type_label)
                              : r.holder_type_label;
                          const typeColor =
                            r.holder_type != null
                              ? (HOLDER_TYPE_COLORS[r.holder_type] ?? "#b3b3b3")
                              : undefined;
                          const subLabel =
                            r.holder_sub_type != null
                              ? (HOLDER_SUB_TYPE_LABELS[r.holder_sub_type]
                                ?? r.holder_sub_type_label)
                              : null;
                          return (
                            <TableRow
                              key={`${r.rank}-${r.holder_name}`}
                              sx={expandedTableBodyRowSx(idx)}
                            >
                              <TableCell sx={expandedTableNumCellSx} align="right">
                                {r.rank}
                              </TableCell>
                              <TableCell
                                sx={{
                                  ...expandedTableBodyCellSx,
                                  whiteSpace: "normal",
                                  minWidth: 200,
                                }}
                              >
                                <Stack
                                  direction="row"
                                  spacing={0.5}
                                  alignItems="center"
                                  flexWrap="wrap"
                                  useFlexGap
                                >
                                  <span>{r.holder_name}</span>
                                  {r.is_self && (
                                    <Chip
                                      label="公司本身"
                                      size="small"
                                      color="warning"
                                      sx={{ height: 18, fontSize: "0.65rem" }}
                                    />
                                  )}
                                </Stack>
                              </TableCell>
                              <TableCell sx={expandedTableBodyCellSx}>
                                {typeLabel ? (
                                  <Chip
                                    label={typeLabel}
                                    size="small"
                                    sx={{
                                      height: 20,
                                      fontSize: "0.68rem",
                                      bgcolor: typeColor ? `${typeColor}33` : undefined,
                                    }}
                                  />
                                ) : (
                                  "—"
                                )}
                              </TableCell>
                              {showSubType && (
                                <TableCell sx={expandedTableBodyCellSx}>
                                  {subLabel ? (
                                    <Chip
                                      label={subLabel}
                                      size="small"
                                      sx={{
                                        height: 20,
                                        fontSize: "0.68rem",
                                        bgcolor: `${HOLDER_SUB_TYPE_COLOR}33`,
                                      }}
                                    />
                                  ) : (
                                    "—"
                                  )}
                                </TableCell>
                              )}
                              {showNature && (
                                <TableCell sx={expandedTableBodyCellSx}>
                                  {r.holder_nature ?? "—"}
                                </TableCell>
                              )}
                              <TableCell sx={expandedTableNumCellSx} align="right">
                                {fmtShares(r.hold_shares)}
                              </TableCell>
                              <TableCell sx={expandedTableNumCellSx} align="right">
                                {fmtRatio(r.hold_ratio_pct)}
                              </TableCell>
                            </TableRow>
                          );
                        })}
                      </TableBody>
                    </Table>
                  </TableContainer>
                </>
              )}
            </>
          )}
        </Box>
      )}
    </Box>
  );
}
