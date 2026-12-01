/**
 * AlertsPanel — the write-heavy alerts (GET /api/monitor/db/alerts/top
 * over the page's window): ONE table, one row per TOP TABLE — every
 * monitor.db_table_alert transition is written PER TABLE (per partition
 * when a partitioned family trips, so one ingest family floods the log),
 * and the aggregate rolls them up to the family root (the same
 * pg_inherits rollup the workload panel uses): worst severity reached,
 * transition + alerting-table counts, peak rate, latest transition,
 * worst-first ordering.
 *
 * A row CLICK expands it in place (the workload table's expand-row
 * pattern) to that family's state transitions — fetched LAZILY on first
 * expand via the family-filtered GET /api/monitor/db/alerts
 * ?schema=&table= (the given name resolves to its root, so the rows are
 * exactly the ones the aggregate counted, dropped partitions included),
 * cached while closed and refetched when the window selector moves while
 * the row stays open.
 */
import { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Box,
  Chip,
  CircularProgress,
  IconButton,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Tooltip,
  Typography,
} from "@mui/material";
import {
  KeyboardArrowDown as ExpandedIcon,
  KeyboardArrowRight as CollapsedIcon,
} from "@mui/icons-material";
import { useChartData } from "@/shared/charts/base-chart";
import type { DbAlertEntry } from "@/lib/api-client/monitor";
import { fetchDbAlertsFamily, fetchDbAlertsTop } from "@/lib/api-client/monitor";
import { fmtDateTimeShanghai } from "@/shared/datetime";
import { fmtCount, fmtRate } from "./fmt";

const SEVERITY_COLOR: Record<number, "default" | "warning" | "error"> = {
  0: "default",
  1: "warning",
  2: "error",
};

/** Severity chip shared by both levels — "cleared" wording on the ok
 *  code (0), the decoded label otherwise. */
function SeverityChip({ severity, label }: { severity: number; label: string }) {
  return (
    <Chip
      size="small"
      variant="outlined"
      color={SEVERITY_COLOR[severity] ?? "default"}
      label={severity === 0 ? "cleared" : label}
    />
  );
}

/** Long messages clip to one line inside the fixed-width inset table. */
const CELL_CLIP = {
  overflow: "hidden",
  textOverflow: "ellipsis",
  whiteSpace: "nowrap",
} as const;

/** Per-family expansion state: fetched lazily on expand, keyed by
 *  family, stamped with the window it was fetched under (the window
 *  selector refetches rows that stay open; see TableWorkloadTable). */
interface FamilyAlertsState {
  hours: number;
  loading: boolean;
  error: string | null;
  rows: DbAlertEntry[];
}

export default function AlertsPanel({ hours = 24 }: { hours?: number }) {
  const top = useChartData(() => fetchDbAlertsTop(hours, 50), [hours]);
  const [expandedKeys, setExpandedKeys] = useState<Set<string>>(new Set());
  const [families, setFamilies] = useState<Record<string, FamilyAlertsState>>({});

  const loadFamily = useCallback(
    async (schema: string, table: string, fetchHours: number) => {
      const key = `${schema}.${table}`;
      setFamilies((prev) => ({
        ...prev,
        [key]: {
          hours: fetchHours,
          loading: true,
          error: null,
          rows: prev[key]?.rows ?? [],
        },
      }));
      try {
        const res = await fetchDbAlertsFamily(schema, table, fetchHours);
        setFamilies((prev) => ({
          ...prev,
          [key]: { hours: fetchHours, loading: false, error: null, rows: res.rows },
        }));
      } catch (e) {
        setFamilies((prev) => ({
          ...prev,
          [key]: { hours: fetchHours, loading: false, error: String(e), rows: [] },
        }));
      }
    },
    [],
  );

  const toggleExpand = useCallback(
    (schema: string, table: string) => {
      const key = `${schema}.${table}`;
      const opening = !expandedKeys.has(key);
      setExpandedKeys((prev) => {
        const next = new Set(prev);
        if (next.has(key)) {
          next.delete(key);
        } else {
          next.add(key);
        }
        return next;
      });
      // Lazy load on first expand — or when the cached rows predate the
      // current window (the stale-hours refetch for rows that stayed open
      // is the effect below; a just-opened family fetches here).
      if (opening) {
        const cached = families[key];
        if (cached == null || cached.hours !== hours) {
          void loadFamily(schema, table, hours);
        }
      }
    },
    [expandedKeys, families, hours, loadFamily],
  );

  // An open family keeps its expansion across window changes, but its rows
  // were fetched under the PREVIOUS window — refetch the open ones.
  useEffect(() => {
    for (const key of expandedKeys) {
      const cached = families[key];
      if (cached == null || cached.loading || cached.hours === hours) continue;
      const [schema, table] = key.split(".");
      void loadFamily(schema, table, hours);
    }
    // families deliberately omitted: react to the window selector only
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hours, expandedKeys, loadFamily]);

  const topRows = top.data?.rows ?? [];
  return (
    <Paper variant="outlined" sx={{ p: 2 }}>
      <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
        <Typography variant="subtitle2">Write-heavy alerts</Typography>
        {top.loading && <CircularProgress size={14} aria-label="loading alerts" />}
      </Box>
      <Typography variant="caption" color="text.secondary" sx={{ mb: 1, display: "block" }}>
        monitor.db_table_alert rolled up to the top table (partition families folded into their
        family root) ·{hours === 0 ? " full retained trail" : ` last ${hours}h`} · worst first ·
        thresholds amber 100 / red 1000 rows/s (sampler constants, env-tunable) · click a row to
        expand its transitions
      </Typography>

      {top.error != null && (
        <Alert severity="error">Failed to load alerts: {top.error}</Alert>
      )}
      {!top.error && !top.loading && topRows.length === 0 && (
        <Typography variant="body2" color="text.secondary">
          No write-heavy alerts in the window — no table crossed a threshold.
        </Typography>
      )}
      {topRows.length > 0 && (
        <TableContainer sx={{ maxHeight: 480 }}>
          <Table stickyHeader size="small">
            <TableHead>
              <TableRow>
                <TableCell>Top table</TableCell>
                <TableCell align="center">Worst</TableCell>
                <TableCell align="right">Alerts</TableCell>
                <TableCell align="right">Tables</TableCell>
                <TableCell align="right">Peak rate</TableCell>
                <TableCell align="right">Threshold</TableCell>
                <TableCell>Last</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {topRows.map((r) => {
                const key = `${r.schema}.${r.table}`;
                const expanded = expandedKeys.has(key);
                const fam = families[key];
                return (
                  [
                    <TableRow
                      key={key}
                      hover
                      onClick={() => toggleExpand(r.schema, r.table)}
                      sx={{ cursor: "pointer" }}
                    >
                      <TableCell sx={{ whiteSpace: "nowrap" }}>
                        <Box sx={{ display: "flex", alignItems: "center", gap: 0.5 }}>
                          <IconButton
                            size="small"
                            edge="start"
                            aria-label={expanded ? "collapse transitions" : "expand transitions"}
                            sx={{ ml: -0.75, p: 0.25, flexShrink: 0 }}
                          >
                            {expanded
                              ? <ExpandedIcon sx={{ fontSize: 18 }} />
                              : <CollapsedIcon sx={{ fontSize: 18 }} />}
                          </IconButton>
                          <Tooltip title={`${r.schema}.${r.table}`}>
                            <Box
                              component="span"
                              sx={{
                                minWidth: 0,
                                overflow: "hidden",
                                textOverflow: "ellipsis",
                                whiteSpace: "nowrap",
                              }}
                            >
                              {r.schema}.{r.table}
                            </Box>
                          </Tooltip>
                        </Box>
                      </TableCell>
                      <TableCell align="center">
                        <SeverityChip severity={r.maxSeverity} label={r.maxSeverityLabel} />
                      </TableCell>
                      <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums" }}>
                        {fmtCount(r.alertCount)}
                      </TableCell>
                      <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums" }}>
                        {fmtCount(r.tableCount)}
                      </TableCell>
                      <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums" }}>
                        {fmtRate(r.peakRate)}
                      </TableCell>
                      <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums" }}>
                        {fmtRate(r.peakThresholdRate)}
                      </TableCell>
                      <TableCell sx={{ whiteSpace: "nowrap", fontVariantNumeric: "tabular-nums" }}>
                        {fmtDateTimeShanghai(r.lastRaisedAt)}
                      </TableCell>
                    </TableRow>,
                    expanded && (
                      <TableRow key={`${key}:alerts`}>
                        <TableCell colSpan={7} sx={{ p: 0, border: 0, bgcolor: "action.hover" }}>
                          <Box sx={{ px: 2, py: 1 }}>
                            {fam?.loading && (
                              <Typography variant="caption" color="text.secondary">
                                loading transitions…
                              </Typography>
                            )}
                            {fam?.error != null && (
                              <Typography variant="caption" color="error">
                                failed to load transitions: {fam.error}
                              </Typography>
                            )}
                            {fam?.loading === false && fam.error == null && fam.rows.length === 0 && (
                              <Typography variant="caption" color="text.secondary">
                                no transitions retained in the window
                              </Typography>
                            )}
                            {fam?.rows.length != null && fam.rows.length > 0 && (
                              <Table
                                size="small"
                                sx={{ tableLayout: "fixed", width: "100%", bgcolor: "background.paper" }}
                              >
                                <colgroup>
                                  <col style={{ width: "14%" }} />
                                  <col style={{ width: "16%" }} />
                                  <col style={{ width: "9%" }} />
                                  <col style={{ width: "8%" }} />
                                  <col style={{ width: "9%" }} />
                                  <col />
                                </colgroup>
                                <TableHead>
                                  <TableRow>
                                    <TableCell sx={{ pl: 2, ...CELL_CLIP }}>Raised</TableCell>
                                    <TableCell sx={CELL_CLIP}>Table</TableCell>
                                    <TableCell align="center" sx={CELL_CLIP}>Severity</TableCell>
                                    <TableCell align="right" sx={CELL_CLIP}>Rate</TableCell>
                                    <TableCell align="right" sx={CELL_CLIP}>Threshold</TableCell>
                                    <TableCell sx={CELL_CLIP}>Message</TableCell>
                                  </TableRow>
                                </TableHead>
                                <TableBody>
                                  {fam.rows.map((a) => (
                                    <TableRow key={a.id}>
                                      <TableCell
                                        sx={{
                                          pl: 2,
                                          whiteSpace: "nowrap",
                                          fontVariantNumeric: "tabular-nums",
                                          ...CELL_CLIP,
                                        }}
                                      >
                                        {fmtDateTimeShanghai(a.raisedAt)}
                                      </TableCell>
                                      <TableCell sx={CELL_CLIP}>
                                        <Tooltip title={`${a.schema}.${a.table}`}>
                                          <Box component="span">{a.schema}.{a.table}</Box>
                                        </Tooltip>
                                      </TableCell>
                                      <TableCell align="center">
                                        <SeverityChip severity={a.severity} label={a.severityLabel} />
                                      </TableCell>
                                      <TableCell
                                        align="right"
                                        sx={{ fontVariantNumeric: "tabular-nums", ...CELL_CLIP }}
                                      >
                                        {fmtRate(a.writeRate)}
                                      </TableCell>
                                      <TableCell
                                        align="right"
                                        sx={{ fontVariantNumeric: "tabular-nums", ...CELL_CLIP }}
                                      >
                                        {fmtRate(a.thresholdRate)}
                                      </TableCell>
                                      <TableCell sx={CELL_CLIP} title={a.message}>
                                        {a.message}
                                      </TableCell>
                                    </TableRow>
                                  ))}
                                </TableBody>
                              </Table>
                            )}
                          </Box>
                        </TableCell>
                      </TableRow>
                    ),
                  ]
                );
              })}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </Paper>
  );
}
