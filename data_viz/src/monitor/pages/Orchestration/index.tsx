/**
 * Orchestration page — the ARRANGEMENT BOARD (monitor.
 * orchestration_task_state via GET /api/monitor/orchestration/board):
 * what the maintainer arranged to RUN vs SKIP, in two board sections —
 * live running services (the heartbeat-live join) and the to-run queue
 * (arranged due, priority-desc, the next chain pass's charge) — plus
 * the MERGED maintainer module (MaintainerSchedulePanel, 2026-12-08:
 * the former MaintainerJobsPanel + the board's "Recently no need"
 * section as one table): the maintainer's own schedule & queue rows
 * and the recently-no-need services (the freq window holds / once
 * done / ran since arranged, most-recent first with the reason),
 * filtered together by the freq vocabulary (daily / weekly / monthly
 * / quarterly / semiannually / annually / once).
 *
 * The arrangement is the monitor area's OrchestrationArranger
 * (server_cluster/monitor/arrangement.py): each service's
 * service_config ``freq`` mapped to the next Shanghai-CALENDAR boundary
 * after its last successful exit (daily = a new day, monthly = a new
 * month, quarterly = a new quarter, ...; once = any success ever; a
 * service without its own config file is always due — the run-every-
 * pass safeguard). The maintainer's nightly chain posts each tier with
 * arrange=true, so not-due steps are skipped (state skipped_not_due)
 * instead of spawning them to internally no-op off-cadence.
 *
 * A service that declares a DATA PRE-CHECK (the git-reviewed tree
 * database/sql/monitoring/static/orchestration_pre_checks/) is arranged
 * by its data instead: the latest closed sessions absent from its data
 * table, and whether their source csv is staged (a final, post-close
 * file). A download runs when a session is absent and not staged, a
 * build when it is absent and staged, an analysis / strategy when its
 * result table lacks the session — data present skips the step. The
 * board shows the reading (the queue's why-due chip, the no-need
 * reason) with the sessions in the tooltip.
 *
 * Every board row — and every no-need service row in the merged panel —
 * expands into the monitor-scope shared ServiceRunTrend (the service's
 * daily run-count curve; click a day for its run list, a run click
 * opens its log in the page-level LogViewerDialog).
 *
 * Actions (all with spinners — an arrange/evaluate pass is quick, a
 * backfill drive can be minutes): Refresh reloads the board; Arrange
 * now runs one arrangement pass over every tier file (what the chain
 * does per-tier); Evaluate re-runs every non-daily completeness check;
 * Backfill dry / Backfill now list / drive the weekend re-runs (what
 * the maintainer's Saturday 05:00 job fires). Auto-refreshes every 30s;
 * beat ages tick every 1s.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  IconButton,
  InputAdornment,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Tooltip,
  Typography,
} from "@mui/material";
import { PlayArrow, Refresh, Search, Clear } from "@mui/icons-material";
import { fmtDate, fmtTimeShanghai, shanghaiDate } from "@/shared/datetime";
import ValueFilterSelect, {
  type ValueFilterOption,
} from "@/shared/components/ValueFilterSelect";
import LogViewerDialog, {
  type LogFileView,
} from "@/shared/components/LogViewerDialog";
import {
  arrangeOrchestration,
  backfillNonDailyTasks,
  checkStageCompleteness,
  evaluateNonDailyTasks,
  fetchMaintainerJobs,
  fetchOrchestrationBoard,
  fetchRunLog,
  fetchStageCompleteness,
  runMaintainerJob,
  type MaintainerJobsApiResponse,
  type MaintainerStageCompleteness,
  type OrchestrationBoardResponse,
  type OrchestrationBoardTask,
  type RunLog,
  type ServiceAuditEntry,
} from "@/lib/api-client/monitor";
import { formatFetchError } from "@/lib/api-client/_retry";
import { useNowTick } from "@/monitor/hooks";
import BoardRow, { type BoardSection } from "./BoardRow";
import MaintainerSchedulePanel from "./MaintainerSchedulePanel";

/** Board auto-refresh cadence (the running section is a live-heartbeat
 *  join; the verdicts change with every arrange pass). */
const REFRESH_MS = 30_000;

/** The arrange note's pre-check tally: services per reading, in the
 *  order the verdicts read (the calendar rule's count last). */
const BASIS_ORDER = [
  "data_present",
  "db_missing",
  "csv_present",
  "csv_missing",
  "check_failed",
  "calendar",
] as const;

function preCheckSummary(
  byBasis: Record<string, number>,
  checkFailed: string[],
): string {
  const parts = BASIS_ORDER.filter((basis) => (byBasis[basis] ?? 0) > 0).map(
    (basis) => `${byBasis[basis]} ${basis.replace(/_/g, " ")}`,
  );
  if (checkFailed.length > 0) {
    parts.push(`failed: ${checkFailed.join(", ")}`);
  }
  return parts.length > 0 ? parts.join(", ") : "none";
}

export default function OrchestrationPage() {
  const [board, setBoard] = useState<OrchestrationBoardResponse | null>(null);
  const [maintainer, setMaintainer] = useState<MaintainerJobsApiResponse | null>(null);
  const [stageCompleteness, setStageCompleteness] =
    useState<MaintainerStageCompleteness | null>(null);
  const [maintainerError, setMaintainerError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [arranging, setArranging] = useState(false);
  const [evaluating, setEvaluating] = useState(false);
  const [driving, setDriving] = useState(false);
  const [checkingGaps, setCheckingGaps] = useState(false);
  const [actionNote, setActionNote] = useState<string | null>(null);
  const [tierFilter, setTierFilter] = useState("");
  const [search, setSearch] = useState("");
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const nowMs = useNowTick();

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setMaintainerError(null);
    const [boardRes, maintRes, gapsRes] = await Promise.allSettled([
      fetchOrchestrationBoard(),
      fetchMaintainerJobs(),
      fetchStageCompleteness(),
    ]);
    if (boardRes.status === "fulfilled") {
      setBoard(boardRes.value);
    } else {
      setError(formatFetchError(boardRes.reason));
    }
    if (maintRes.status === "fulfilled") {
      setMaintainer(maintRes.value);
    } else {
      setMaintainerError(formatFetchError(maintRes.reason));
    }
    if (gapsRes.status === "fulfilled") {
      setStageCompleteness(gapsRes.value);
    } else {
      // The reading is optional chrome — its absence only means the
      // maintainer predates the feature or is unreachable; the panel
      // shows a zero chip rather than a page error.
      setStageCompleteness(null);
      setMaintainerError(formatFetchError(gapsRes.reason));
    }
    setLoading(false);
  }, []);

  const onCheckGaps = useCallback(async () => {
    setCheckingGaps(true);
    setActionNote(null);
    setError(null);
    try {
      const res = await checkStageCompleteness();
      setStageCompleteness(res);
      setActionNote(
        `stage completeness: ${res.totalGapItems} gap item(s) of ${res.outcomes.length} — read ${res.checkedAt ?? "now"}`,
      );
    } catch (err) {
      setError(formatFetchError(err));
    } finally {
      setCheckingGaps(false);
    }
  }, []);

  const onRunMaintainerJob = useCallback(
    async (name: string) => {
      setActionNote(null);
      setError(null);
      try {
        const res = await runMaintainerJob(name);
        setActionNote(
          `${res.result.job}: ${res.result.ok ? "ok" : "failed"} — ${res.result.detail}`,
        );
        await load();
      } catch (err) {
        setError(formatFetchError(err));
      }
    },
    [load],
  );

  useEffect(() => {
    void load();
    const id = setInterval(() => void load(), REFRESH_MS);
    return () => clearInterval(id);
  }, [load]);

  const onArrange = useCallback(async () => {
    setArranging(true);
    setActionNote(null);
    setError(null);
    try {
      const res = await arrangeOrchestration();
      setBoard({
        success: true,
        generatedAt: res.generatedAt,
        running: res.running,
        queue: res.queue,
        noNeed: res.noNeed,
      });
      const repaired = res.arranged.repaired?.length ?? 0;
      const scheduled = res.arranged.scheduled?.length ?? 0;
      setActionNote(
        `arrange: ${res.arranged.services} service(s) over ${res.arranged.tiers} tier(s) — ${res.arranged.due} due${repaired > 0 ? ` (${repaired} on missing data — repair priority)` : ""}, ${res.arranged.notDue} not due${scheduled > 0 ? ` (${scheduled} persisting gap(s) scheduled to their next start)` : ""} · pre-check: ${preCheckSummary(res.arranged.byBasis, res.arranged.checkFailedServices)}`,
      );
    } catch (err) {
      setError(formatFetchError(err));
    } finally {
      setArranging(false);
    }
  }, []);

  const onEvaluate = useCallback(async () => {
    setEvaluating(true);
    setActionNote(null);
    setError(null);
    try {
      const res = await evaluateNonDailyTasks();
      setActionNote(
        `evaluate: ${res.evaluated} task(s) — ${res.complete} complete, ${res.missing} missing, ${res.checkFailed} check-failed`,
      );
      await load();
    } catch (err) {
      setError(formatFetchError(err));
    } finally {
      setEvaluating(false);
    }
  }, [load]);

  const onBackfill = useCallback(async (dryRun: boolean) => {
    setDriving(true);
    setActionNote(null);
    setError(null);
    try {
      const res = await backfillNonDailyTasks(dryRun);
      setActionNote(`backfill${dryRun ? " (dry)" : ""}: ${res.detail}`);
      await load();
    } catch (err) {
      setError(formatFetchError(err));
    } finally {
      setDriving(false);
    }
  }, [load]);

  // ---- row expansion + the page-level log viewer --------------------------
  const toggle = useCallback((service: string) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(service)) next.delete(service);
      else next.add(service);
      return next;
    });
  }, []);

  const [logRun, setLogRun] = useState<ServiceAuditEntry | null>(null);
  const [runLog, setRunLog] = useState<RunLog | null>(null);
  const [runLogLoading, setRunLogLoading] = useState(false);
  const [runLogError, setRunLogError] = useState<string | null>(null);

  const openLog = useCallback((run: ServiceAuditEntry) => {
    setLogRun(run);
    setRunLog(null);
    setRunLogError(null);
    setRunLogLoading(true);
    fetchRunLog(run.service, shanghaiDate(new Date(run.startedAt)))
      .then(setRunLog)
      .catch((e: unknown) => setRunLogError(String(e)))
      .finally(() => setRunLogLoading(false));
  }, []);

  const logView: LogFileView | null =
    runLog == null
      ? null
      : {
          file: runLog.file,
          found: runLog.found,
          content: runLog.content,
          truncated: runLog.truncated,
          totalLines: runLog.totalLines,
          sizeBytes: runLog.sizeBytes,
          candidates: runLog.candidates,
        };

  // ---- sections (tier filter + search narrow all three) --------------------
  const matches = useCallback(
    (t: OrchestrationBoardTask): boolean =>
      (tierFilter === "" || t.tier === tierFilter) &&
      (search.trim() === "" ||
        t.service.toLowerCase().includes(search.trim().toLowerCase())),
    [tierFilter, search],
  );
  const sections = useMemo(() => {
    const all = board == null
      ? []
      : [...board.running, ...board.queue, ...board.noNeed];
    // Tier dropdown options: distinct tiers over the FILTERED rows, each
    // with its row count (the filter narrows the two board sections and
    // the merged panel's no-need service rows; maintainer jobs belong to
    // no tier and show only when the tier filter is empty).
    const counts = new Map<string, number>();
    for (const t of all) {
      if (matches(t)) counts.set(t.tier, (counts.get(t.tier) ?? 0) + 1);
    }
    const tierOptions: ValueFilterOption[] = [...counts.entries()]
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([value, count]) => ({ value, count }));
    return {
      tierOptions,
      running: (board?.running ?? []).filter(matches),
      queue: (board?.queue ?? []).filter(matches),
      noNeed: (board?.noNeed ?? []).filter(matches),
    };
  }, [board, matches]);

  const sectionPaper = (
    section: BoardSection,
    title: string,
    caption: string,
    tasks: OrchestrationBoardTask[],
    head: string[],
  ) => (
    <Paper>
      <Box
        sx={{
          px: 2,
          pt: 1.5,
          display: "flex",
          alignItems: "center",
          gap: 1,
          flexWrap: "wrap",
        }}
      >
        <Typography variant="subtitle2">{title}</Typography>
        <Chip
          size="small"
          variant="outlined"
          color={section === "running" ? "success" : "primary"}
          label={`${tasks.length}`}
        />
        <Typography variant="caption" color="text.secondary">
          {caption}
        </Typography>
      </Box>
      <Box sx={{ overflowX: "auto" }}>
        <Table size="small">
          <TableHead>
            <TableRow>
              {head.map((h, i) => (
                <TableCell
                  key={h}
                  align={i === 2 && section === "queue" ? "right" : "left"}
                  sx={{ minWidth: i === 0 ? 240 : undefined }}
                >
                  {h}
                </TableCell>
              ))}
            </TableRow>
          </TableHead>
          <TableBody>
            {tasks.map((t) => (
              <BoardRow
                key={`${section}:${t.service}`}
                task={t}
                section={section}
                nowMs={nowMs}
                open={expanded.has(t.service)}
                onToggle={() => toggle(t.service)}
                onOpenLog={openLog}
              />
            ))}
            {tasks.length === 0 && (
              <TableRow>
                <TableCell colSpan={head.length} align="center">
                  <Typography color="text.secondary" sx={{ py: 2 }}>
                    {loading ? "loading…" : "none"}
                  </Typography>
                </TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>
      </Box>
    </Paper>
  );

  return (
    <Box sx={{ p: 2, display: "grid", gap: 2 }}>
      <Paper sx={{ p: 2, display: "grid", gap: 2 }}>
        <Box
          sx={{
            display: "flex",
            alignItems: "center",
            gap: 1,
            flexWrap: "wrap",
          }}
        >
          <Typography variant="h6">Orchestration</Typography>
          <Chip
            size="small"
            variant="outlined"
            color="success"
            label={`${sections.running.length} running`}
          />
          <Chip
            size="small"
            variant="outlined"
            color="primary"
            label={`${sections.queue.length} to run`}
          />
          <Chip
            size="small"
            variant="outlined"
            label={`${sections.noNeed.length} no need`}
          />
          <Box sx={{ flexGrow: 1 }} />
          {(loading || arranging || evaluating || driving) && (
            <CircularProgress size={18} />
          )}
          <Tooltip title="Reload the board (auto-refreshes every 30s)">
            <IconButton
              size="small"
              aria-label="refresh board"
              disabled={arranging || evaluating || driving}
              onClick={() => void load()}
            >
              <Refresh fontSize="small" />
            </IconButton>
          </Tooltip>
          <Tooltip title="One arrangement pass over every orchestration tier file — the run/don't-run verdicts (what the nightly chain does per tier before running it): each service's data pre-check where one is declared, else the freq-window rule">
            <span>
              <Button
                size="small"
                variant="outlined"
                disabled={arranging || evaluating || driving}
                onClick={() => void onArrange()}
                startIcon={<PlayArrow fontSize="small" />}
              >
                Arrange now
              </Button>
            </span>
          </Tooltip>
          <Tooltip title="Re-run every configured completeness check now (the verdicts upsert into monitor.non_daily_task_state)">
            <IconButton
              size="small"
              aria-label="evaluate checks"
              disabled={arranging || evaluating || driving}
              onClick={() => void onEvaluate()}
            >
              <Refresh fontSize="small" />
            </IconButton>
          </Tooltip>
          <Tooltip title="List the due weekend re-runs without executing anything">
            <IconButton
              size="small"
              aria-label="backfill dry run"
              disabled={arranging || evaluating || driving}
              onClick={() => void onBackfill(true)}
            >
              <PlayArrow fontSize="small" color="action" />
            </IconButton>
          </Tooltip>
          <Tooltip title="Drive the weekend backfill now (evaluate + re-run each due missing task — what the maintainer's Saturday 05:00 job fires)">
            <span>
              <IconButton
                size="small"
                aria-label="backfill now"
                disabled={arranging || evaluating || driving}
                onClick={() => void onBackfill(false)}
              >
                <PlayArrow fontSize="small" color="primary" />
              </IconButton>
            </span>
          </Tooltip>
        </Box>
        <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap" }}>
          <ValueFilterSelect
            label="Tier"
            options={sections.tierOptions}
            value={tierFilter}
            onChange={setTierFilter}
          />
          <TextField
            size="small"
            label="Search service"
            sx={{ minWidth: 260 }}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            InputProps={{
              startAdornment: (
                <InputAdornment position="start">
                  <Search fontSize="small" />
                </InputAdornment>
              ),
              endAdornment:
                search !== "" ? (
                  <InputAdornment position="end">
                    <IconButton
                      size="small"
                      aria-label="clear search"
                      onClick={() => setSearch("")}
                    >
                      <Clear fontSize="small" />
                    </IconButton>
                  </InputAdornment>
                ) : undefined,
            }}
          />
        </Box>
        {error != null && <Alert severity="error">{error}</Alert>}
        {actionNote != null && <Alert severity="info">{actionNote}</Alert>}
      </Paper>

      {sectionPaper(
        "running",
        "Live running",
        "heartbeat-live services of the arrangement universe",
        sections.running,
        ["Service", "Tier", "Freq", "p95 run", "Last run", "PID", "Started", "Last beat", "Progress"],
      )}

      {sectionPaper(
        "queue",
        "To-run queue",
        "arranged due — the next chain pass's charge, priority first (why: the data pre-check's reading, or the calendar boundary)",
        sections.queue,
        ["Service", "Tier", "#", "Freq", "p95 run", "Last run", "P", "Last success", "Why due", "Status", "Non-daily"],
      )}

      <MaintainerSchedulePanel
        data={maintainer}
        noNeed={sections.noNeed}
        stageCompleteness={stageCompleteness}
        checkingGaps={checkingGaps}
        onCheckGaps={onCheckGaps}
        loading={loading}
        error={maintainerError}
        nowMs={nowMs}
        onRunJob={onRunMaintainerJob}
        onOpenLog={openLog}
        expanded={expanded}
        onToggleService={toggle}
        search={search}
        tierFilter={tierFilter}
      />

      <LogViewerDialog
        open={logRun != null}
        onClose={() => setLogRun(null)}
        title={
          logRun == null
            ? ""
            : `${logRun.service} — run log ${fmtDate(shanghaiDate(new Date(logRun.startedAt)))}`
        }
        subtitle={
          logRun == null
            ? null
            : [
                `started ${fmtTimeShanghai(logRun.startedAt)}`,
                logRun.endedAt != null
                  ? `ended ${fmtTimeShanghai(logRun.endedAt)}`
                  : "still running",
                logRun.exitReason != null
                  ? `exit: ${logRun.exitReason} (${logRun.isNormalExit ? "normal" : "abnormal"})`
                  : null,
                `pid ${logRun.pid}`,
              ]
                .filter((s): s is string => s != null)
                .join(" · ")
        }
        log={logView}
        loading={runLogLoading}
        error={runLogError}
      />
    </Box>
  );
}
