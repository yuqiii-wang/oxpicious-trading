/**
 * SqlAuditPanel — the statement-level half of the DB tab: monitor.sql_audit
 * via GET /api/monitor/db/sql — one row per DISTINCT statement executed on
 * the cluster (pg_stat_statements sampled on both instances by
 * database/sql_audit.py), keyed by sha256 of the normalized text (literals
 * -> $n) with delta-accumulated call/time/row totals. Sort selector (by
 * total time / calls / recency / avg) + debounced search over the
 * statement text or the hash prefix. A row CLICK expands it in place
 * (the alerts panel's expand-row pattern) to the full statement, shown
 * through the shared CodeView (highlighted, copyable).
 *
 * The PAGE's window selector (1h / 6h / 24h / archive) filters the rows
 * here too: `hours` (0 = archive) narrows to statements whose
 * last_active_at falls inside the trailing window — the displayed
 * call/time/row totals stay cumulative since first seen (the audit
 * table's grain is one row per distinct statement, not per execution).
 */
import { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Box,
  Chip,
  CircularProgress,
  IconButton,
  InputAdornment,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Tooltip,
  Typography,
} from "@mui/material";
import { Search } from "@mui/icons-material";
import {
  KeyboardArrowDown as ExpandedIcon,
  KeyboardArrowRight as CollapsedIcon,
} from "@mui/icons-material";
import { useChartData } from "@/shared/charts/base-chart";
import { fetchDbSql } from "@/lib/api-client/monitor";
import CodeView from "@/shared/components/CodeView";
import { fmtStamp } from "@/shared/datetime/display";
import { fmtCount, fmtMs } from "./fmt";

type SqlOrder = "total_ms" | "calls" | "recent" | "avg_ms";

const ORDERS: SqlOrder[] = ["total_ms", "calls", "recent", "avg_ms"];

// UI-wide display stamp — keeps the ISO string's own (UTC) date + time parts,
// matching the neighboring TableWorkloadTable's UTC-honest treatment.
function shortTime(iso: string | null): string {
  if (!iso) return "—";
  return fmtStamp(iso.slice(0, 19));
}

export default function SqlAuditPanel({ hours = 24 }: { hours?: number }) {
  const [order, setOrder] = useState<SqlOrder>("total_ms");
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  // debounce the search box — every keystroke would re-fire the fetch
  useEffect(() => {
    const t = setTimeout(() => setQ(search.trim()), 300);
    return () => clearTimeout(t);
  }, [search]);

  const { data, loading, error } = useChartData(
    () => fetchDbSql(order, 100, q, hours),
    [order, q, hours],
  );
  const rows = data?.rows ?? [];

  // Per-row expansion state (multi-open, keyed by the statement hash):
  // an open row renders the full SQL beneath it through CodeView.
  const [expandedKeys, setExpandedKeys] = useState<Set<string>>(new Set());
  const toggleExpand = useCallback((hash: string) => {
    setExpandedKeys((prev) => {
      const next = new Set(prev);
      if (next.has(hash)) {
        next.delete(hash);
      } else {
        next.add(hash);
      }
      return next;
    });
  }, []);

  return (
    <Paper variant="outlined" sx={{ p: 2 }}>
      <Typography variant="subtitle2" gutterBottom>
        SQL audit
      </Typography>
      <Typography variant="caption" color="text.secondary" sx={{ mb: 1, display: "block" }}>
        monitor.sql_audit · one row per DISTINCT statement (sha256 of the normalized
        text, literals → $n) · {hours > 0 ? `active within the last ${hours}h · ` : "active anytime (archive — lifetime) · "}
        calls / time / rows cumulative since first seen ·
        write vs read kind from the statement's leading keyword ·
        sampled on both instances from pg_stat_statements · click a row to
        expand the full statement
      </Typography>
      <TextField
        size="small"
        placeholder="Search statement text or hash prefix…"
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        sx={{ width: 340, mb: 1, display: "block" }}
        InputProps={{
          startAdornment: (
            <InputAdornment position="start">
              <Search fontSize="small" />
            </InputAdornment>
          ),
        }}
      />
      {error != null && <Alert severity="error">Failed to load the SQL audit: {error}</Alert>}
      {!error && loading && rows.length === 0 && (
        <Typography variant="body2" color="text.secondary">loading…</Typography>
      )}
      {!error && !loading && rows.length === 0 && (
        <Typography variant="body2" color="text.secondary">
          No audited statements match — the sampler (database.sql_audit) seeds
          on its next pass.
        </Typography>
      )}
      {rows.length > 0 && (
        <>
          {/* Sort refetch feedback: stale rows stay on screen while the
              new ordering loads — the spinner marks the in-flight fetch. */}
          <Box sx={{ display: "flex", alignItems: "center", gap: 1, mb: 1 }}>
            <ToggleButtonGroup
              size="small"
              exclusive
              value={order}
              onChange={(_, v) => {
                if (v != null) setOrder(v);
              }}
            >
              {ORDERS.map((o) => (
                <ToggleButton key={o} value={o}>
                  {o === "total_ms" ? "by total time" : o === "calls" ? "by calls" : o === "recent" ? "by recent" : "by avg time"}
                </ToggleButton>
              ))}
            </ToggleButtonGroup>
            {loading && <CircularProgress size={16} aria-label="loading sql audit" />}
          </Box>
          <TableContainer sx={{ maxHeight: 420 }}>
            <Table stickyHeader size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Statement</TableCell>
                  <TableCell>W/R</TableCell>
                  <TableCell align="right">Calls</TableCell>
                  <TableCell align="right">Total</TableCell>
                  <TableCell align="right">Avg</TableCell>
                  <TableCell align="right">Max</TableCell>
                  <TableCell align="right">Rows</TableCell>
                  <TableCell>Where</TableCell>
                  <TableCell align="right">Last active</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {rows.map((r) => {
                  const expanded = expandedKeys.has(r.sqlHash);
                  return (
                  [
                    <TableRow
                      key={r.sqlHash}
                      hover
                      onClick={() => toggleExpand(r.sqlHash)}
                      sx={{ cursor: "pointer" }}
                    >
                      <Tooltip
                        title={
                          <>
                            <Typography variant="caption" sx={{ fontFamily: "monospace" }}>
                              {r.sqlHash.slice(0, 16)}…
                            </Typography>
                            <Typography variant="caption" component="pre" sx={{ fontFamily: "monospace", whiteSpace: "pre-wrap", maxWidth: 640, maxHeight: 320, overflow: "auto", m: 0 }}>
                              {r.sqlText}
                            </Typography>
                          </>
                        }
                      >
                        <TableCell
                          sx={{
                            maxWidth: 460,
                          }}
                        >
                          <Box sx={{ display: "flex", alignItems: "center", minWidth: 0 }}>
                            <IconButton
                              size="small"
                              edge="start"
                              aria-label={expanded ? "collapse statement" : "expand statement"}
                              tabIndex={-1}
                              sx={{ ml: -0.75, p: 0.25, flexShrink: 0 }}
                            >
                              {expanded
                                ? <ExpandedIcon sx={{ fontSize: 18 }} />
                                : <CollapsedIcon sx={{ fontSize: 18 }} />}
                            </IconButton>
                            <Box
                              component="span"
                              sx={{
                                minWidth: 0,
                                overflow: "hidden",
                                textOverflow: "ellipsis",
                                whiteSpace: "nowrap",
                                fontFamily: "monospace",
                                fontSize: 11,
                              }}
                            >
                              {r.sqlText.replace(/\s+/g, " ").slice(0, 90)}
                            </Box>
                          </Box>
                        </TableCell>
                      </Tooltip>
                    {/* Write-vs-read kind (db_stmt_kind): writes filled so
                        the latency columns next to them split by side. */}
                    <TableCell sx={{ whiteSpace: "nowrap" }}>
                      <Chip
                        size="small"
                        variant={r.stmtKind === 1 ? "filled" : "outlined"}
                        label={r.stmtKindLabel}
                      />
                    </TableCell>
                    <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums" }}>
                      {fmtCount(r.callCount)}
                    </TableCell>
                    <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums" }}>
                      {fmtMs(r.totalExecMs)}
                    </TableCell>
                    <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums" }}>
                      {fmtMs(r.avgExecMs)}
                    </TableCell>
                    <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums" }}>
                      {fmtMs(r.maxExecMs)}
                    </TableCell>
                    <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums" }}>
                      {fmtCount(r.rowsTotal)}
                    </TableCell>
                    <TableCell sx={{ whiteSpace: "nowrap" }}>
                      <Tooltip title={`roles: ${r.roles.join(", ")}`}>
                        <Chip
                          size="small"
                          variant="outlined"
                          label={r.instances.join("+")}
                        />
                      </Tooltip>
                    </TableCell>
                    <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap" }}>
                      {shortTime(r.lastActiveAt)}
                    </TableCell>
                    </TableRow>,
                    expanded && (
                      // The full-width expansion row — the normalized
                      // statement text through the shared CodeView
                      // (highlighted, scroll viewport, copyable).
                      <TableRow key={`${r.sqlHash}:sql`}>
                        <TableCell colSpan={9} sx={{ p: 0, border: 0, bgcolor: "action.hover" }}>
                          <Box sx={{ px: 2, py: 1 }}>
                            <Typography
                              variant="caption"
                              color="text.secondary"
                              sx={{ fontFamily: "monospace", display: "block", mb: 0.5 }}
                            >
                              {r.sqlHash}
                            </Typography>
                            <CodeView code={r.sqlText} language="sql" maxHeight={360} />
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
        </>
      )}
    </Paper>
  );
}
