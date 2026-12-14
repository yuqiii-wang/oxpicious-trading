/**
 * MaintainerSchedulePanel — the maintainer area's (port 8775) schedule,
 * DB-backed last-run progress, past-due status, and live queue MERGED
 * with the arrangement board's "Recently no need" services (2026-12-08
 * consolidation of the former MaintainerJobsPanel + the board's noNeed
 * section): ONE table, ONE frequency filter. Two row kinds share it —
 * a maintainer JOB row (the scheduler's own jobs: fire time, lane,
 * state, run button) and a recently-no-need SERVICE row (the freq
 * window holds / once done / ran since arranged / pre-check held; the
 * whole-row click expands the monitor-scope ServiceRunTrend, the run
 * click opens its log in the page-level LogViewerDialog).
 * The frequency filter carries the service_config freq vocabulary —
 * daily / weekly / monthly / quarterly / semiannually / annually /
 * once (+ any other freq the rows carry, e.g. occasionally /
 * on_demand) — over BOTH kinds: the maintainer jobs declare theirs on
 * the MaintenanceJob class (daily; the Saturday gates weekly), the
 * service rows carry their task.freq. The page's Tier filter narrows
 * the service rows (a maintainer job belongs to no tier — it shows
 * only when no tier is picked); the page's search narrows both.
 */
import { Fragment, useMemo, useState } from "react";
import {
  Alert,
  Box,
  Chip,
  CircularProgress,
  Collapse,
  IconButton,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Tooltip,
  Typography,
} from "@mui/material";
import {
  PlayArrow,
  ExpandLess,
  ExpandMore,
  Rule,
  Refresh,
} from "@mui/icons-material";
import { fmtDateTimeShanghai, fmtTimeShanghai } from "@/shared/datetime";
import { fmtAge } from "@/monitor/fmt";
import ValueFilterSelect, {
  type ValueFilterOption,
} from "@/shared/components/ValueFilterSelect";
import ServiceRunTrend from "@/monitor/components/service-run-trend";
import DependsOnLine from "@/monitor/components/depends-on-line";
import RepairProgress from "@/monitor/components/repair-progress";
import type {
  MaintainerJobScheduleStatus,
  MaintainerJobsApiResponse,
  MaintainerStageCompleteness,
  MaintainerStageGapOutcome,
  OrchestrationBoardTask,
  ServiceAuditEntry,
} from "@/lib/api-client/monitor";
import { preCheckTip } from "./preCheckTip";

/** The freq vocabulary in canonical order — the filter always offers
 *  it (a zero count included) so the cadence ladder is visible; any
 *  freq outside it that the rows carry (occasionally / on_demand /
 *  unknown) appends sorted. */
const FREQ_VOCAB: readonly string[] = [
  "daily",
  "weekly",
  "monthly",
  "quarterly",
  "semiannually",
  "annually",
  "once",
];

function stateChipColor(
  state: MaintainerJobScheduleStatus["state"],
): "success" | "primary" | "warning" | "default" {
  switch (state) {
    case "running":
      return "success";
    case "queued":
      return "primary";
    case "held":
      return "warning";
    default:
      return "default";
  }
}

/** The service freq cell's tooltip: the config schedule + source file
 *  (BoardRow's freqTip shape). */
function serviceFreqTip(task: OrchestrationBoardTask): string {
  return [
    task.schedule,
    task.dependentPrevTask.length > 0
      ? `depends on: ${task.dependentPrevTask.join(", ")}`
      : null,
    task.sourceRef != null ? `config: ${task.sourceRef}` : null,
  ]
    .filter((s): s is string => s != null && s !== "")
    .join("\n");
}

/** The merged table's column count (the gaps rows' colSpan). */
const COLS = 7;

export default function MaintainerSchedulePanel({
  data,
  noNeed,
  stageCompleteness,
  checkingGaps,
  onCheckGaps,
  loading,
  error,
  nowMs,
  onRunJob,
  onOpenLog,
  expanded,
  onToggleService,
  search,
  tierFilter,
}: {
  data: MaintainerJobsApiResponse | null;
  /** The board's recently-no-need rows (most-recent first). */
  noNeed: OrchestrationBoardTask[];
  /** The stage data-completeness reading (missing dates / missing
   *  codes per run-order stage) — the stage gates' data phase and the
   *  daily check persist it; null before the first reading. */
  stageCompleteness: MaintainerStageCompleteness | null;
  /** The check-gaps action in flight (the POST re-reads every stage's
   *  gap views live — bounded, can take minutes). */
  checkingGaps: boolean;
  onCheckGaps: () => Promise<void>;
  loading: boolean;
  error: string | null;
  nowMs: number;
  onRunJob: (name: string) => Promise<void>;
  /** Open one drill-down run's component log (trend day-panel click). */
  onOpenLog: (run: ServiceAuditEntry) => void;
  /** The page-shared expansion set (service rows). */
  expanded: Set<string>;
  onToggleService: (service: string) => void;
  /** The page-level search — narrows both row kinds by name. */
  search: string;
  /** The page-level tier filter — narrows the service rows (jobs,
   *  belonging to no tier, show only when it is empty). */
  tierFilter: string;
}) {
  const [runningName, setRunningName] = useState<string | null>(null);
  const [freqFilter, setFreqFilter] = useState("");
  const [showGaps, setShowGaps] = useState<boolean | null>(null);
  // Default the gaps table open when gaps exist (the chip toggles).
  const gapsOpen =
    showGaps ?? (stageCompleteness?.totalGapItems ?? 0) > 0;

  const searchTrim = search.trim().toLowerCase();

  // The search/tier-narrowed universe (the freq options' counts read
  // off it, like the page's tier options off the narrowed board). A
  // job whose resident predates the freq field (the stale-resident
  // window before the watchdog restart lands it) reads "unknown".
  const jobs = useMemo(
    () =>
      (data?.jobs ?? []).filter(
        (j) =>
          tierFilter === "" && // jobs belong to no tier
          (searchTrim === "" || j.name.toLowerCase().includes(searchTrim)),
      ),
    [data, tierFilter, searchTrim],
  );
  const jobFreq = (j: MaintainerJobScheduleStatus): string => j.freq ?? "unknown";
  const services = useMemo(
    () =>
      noNeed.filter(
        (t) =>
          (tierFilter === "" || t.tier === tierFilter) &&
          (searchTrim === "" || t.service.toLowerCase().includes(searchTrim)),
      ),
    [noNeed, tierFilter, searchTrim],
  );

  // The freq filter options: the fixed vocabulary first (zero counts
  // included), then any other freq the narrowed rows carry.
  const freqOptions = useMemo<ValueFilterOption[]>(() => {
    const counts = new Map<string, number>();
    for (const j of jobs) counts.set(jobFreq(j), (counts.get(jobFreq(j)) ?? 0) + 1);
    for (const t of services) counts.set(t.freq, (counts.get(t.freq) ?? 0) + 1);
    const extras = [...counts.keys()]
      .filter((f) => !FREQ_VOCAB.includes(f))
      .sort((a, b) => a.localeCompare(b));
    return [...FREQ_VOCAB, ...extras].map((f) => ({
      value: f,
      count: counts.get(f) ?? 0,
    }));
  }, [jobs, services]);

  const shownJobs = useMemo(
    () => jobs.filter((j) => freqFilter === "" || jobFreq(j) === freqFilter),
    [jobs, freqFilter],
  );
  const shownServices = useMemo(
    () => services.filter((t) => freqFilter === "" || t.freq === freqFilter),
    [services, freqFilter],
  );

  const queue = data?.queue ?? null;

  const handleRun = async (name: string) => {
    setRunningName(name);
    try {
      await onRunJob(name);
    } finally {
      setRunningName(null);
    }
  };

  return (
    <Paper>
      <Box
        sx={{
          px: 2,
          pt: 1.5,
          pb: 1,
          display: "flex",
          alignItems: "center",
          gap: 1,
          flexWrap: "wrap",
        }}
      >
        <Typography variant="subtitle2">
          Maintainer schedule &amp; queue · Recently no need
        </Typography>
        <Chip
          size="small"
          variant="outlined"
          color="success"
          label={`${queue?.running.length ?? 0} running`}
        />
        <Chip
          size="small"
          variant="outlined"
          color="primary"
          label={`${queue?.queued.length ?? 0} queued`}
        />
        <Chip
          size="small"
          variant="outlined"
          color={(queue?.held.length ?? 0) > 0 ? "warning" : "default"}
          label={`${queue?.held.length ?? 0} held`}
        />
        <Chip
          size="small"
          variant="outlined"
          color={(queue?.past_due_count ?? 0) > 0 ? "warning" : "default"}
          label={`${queue?.past_due_count ?? 0} past due`}
        />
        <Chip
          size="small"
          variant="outlined"
          label={`${shownServices.length} no need`}
        />
        <Tooltip
          title={
            stageCompleteness?.present
              ? `run-order data completeness (missing dates / missing codes per stage) — read ${stageCompleteness.checkedAt != null ? fmtDateTimeShanghai(stageCompleteness.checkedAt) : "?"}; the stage gates re-run the owning tiers in-queue on gaps`
              : "run-order data completeness — no reading yet (the nightly chain's data phase / the daily check / a manual check writes it)"
          }
        >
          <Chip
            size="small"
            variant="outlined"
            color={(stageCompleteness?.totalGapItems ?? 0) > 0 ? "warning" : "success"}
            icon={<Rule fontSize="small" />}
            onClick={() => setShowGaps(!gapsOpen)}
            label={`${stageCompleteness?.totalGapItems ?? 0} data gaps`}
            sx={{ cursor: "pointer" }}
          />
        </Tooltip>
        <Typography variant="caption" color="text.secondary">
          jobs: DB-backed last run, live progress, past-due queue across
          lightweight &amp; orchestration lanes · services: the arrangement's
          recently-no-need rows (freq window holds / once done / ran since
          arranged / pre-check held)
        </Typography>
        <Box sx={{ flexGrow: 1 }} />
        <ValueFilterSelect
          label="Freq"
          options={freqOptions}
          value={freqFilter}
          onChange={setFreqFilter}
          width={140}
        />
        <Tooltip title="Re-read every stage's gap views now (missing dates / missing codes; the reading is persisted and shown here)">
          <span>
            <IconButton
              size="small"
              aria-label="check data gaps"
              disabled={checkingGaps}
              onClick={() => void onCheckGaps()}
            >
              {checkingGaps ? (
                <CircularProgress size={16} />
              ) : (
                <Refresh fontSize="small" />
              )}
            </IconButton>
          </span>
        </Tooltip>
        {loading && <CircularProgress size={16} />}
      </Box>

      {error != null && (
        <Box sx={{ px: 2, pb: 1.5 }}>
          <Alert severity="warning">{error}</Alert>
        </Box>
      )}

      <Box sx={{ overflowX: "auto" }}>
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell sx={{ minWidth: 200 }}>Name</TableCell>
              <TableCell>Kind / Tier</TableCell>
              <TableCell>Freq</TableCell>
              <TableCell>Fire / next due</TableCell>
              <TableCell>State / Reason</TableCell>
              <TableCell>Last run</TableCell>
              <TableCell align="right">Run</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {shownJobs.map((job) => {
              const jobState = job.state ?? "idle";
              const lastStarted =
                job.last_run?.started_at ?? job.last_result?.started_at ?? null;
              const lastOk =
                job.last_run?.ok ?? job.last_result?.ok ?? null;
              const lastDetail =
                job.last_result?.detail || job.last_run?.exit_reason || null;
              const lastAgeS =
                lastStarted != null
                  ? Math.max(0, Math.round((nowMs - Date.parse(lastStarted)) / 1000))
                  : null;
              const isBusy = runningName === job.name || jobState === "running";
              const stateTip =
                jobState === "held" && job.hold_reason != null
                  ? `held in queue: ${job.hold_reason}`
                  : jobState === "running" && job.running_since != null
                    ? `running since ${fmtDateTimeShanghai(job.running_since)}`
                    : jobState === "queued" && job.queued_for_fire != null
                      ? `queued (${job.queued_reason ?? "scheduled"}) for fire ${fmtDateTimeShanghai(job.queued_for_fire)}`
                      : "idle";
              const jobTip = [
                job.description,
                `lane ${job.lane} · P${job.priority}${job.scheduled ? "" : " · on demand (never fired)"}`,
              ]
                .filter((s) => s !== "")
                .join("\n");

              return (
                <TableRow key={`job:${job.name}`} hover>
                  <TableCell sx={{ fontFamily: "monospace" }}>
                    <Tooltip title={jobTip}>
                      <span>{job.name}</span>
                    </Tooltip>
                  </TableCell>
                  <TableCell>
                    <Chip size="small" variant="outlined" label="maintainer" />
                  </TableCell>
                  <TableCell>{jobFreq(job)}</TableCell>
                  <TableCell sx={{ fontFamily: "monospace" }}>
                    {job.scheduled && job.fire_at != null ? (
                      <Tooltip
                        title={
                          job.next_fire_at != null
                            ? `next fire ${fmtDateTimeShanghai(job.next_fire_at)}`
                            : job.fire_at
                        }
                      >
                        <span>{job.fire_at}</span>
                      </Tooltip>
                    ) : (
                      "—"
                    )}
                  </TableCell>
                  <TableCell>
                    <Box sx={{ display: "flex", alignItems: "center", gap: 0.75, flexWrap: "wrap" }}>
                      <Tooltip title={stateTip}>
                        <Chip
                          size="small"
                          variant="outlined"
                          color={stateChipColor(jobState)}
                          label={
                            jobState === "held"
                              ? "held (queued)"
                              : jobState === "queued" && job.queued_reason != null
                                ? `queued · ${job.queued_reason.replace(/_/g, " ")}`
                                : jobState
                          }
                        />
                      </Tooltip>
                      {job.past_due && (
                        <Tooltip
                          title={
                            job.queued_for_fire != null
                              ? `past due fire ${fmtDateTimeShanghai(job.queued_for_fire)} is queued for next run`
                              : `most recent due fire ${fmtDateTimeShanghai(job.last_due_fire)} has no pass yet`
                          }
                        >
                          <Chip
                            size="small"
                            variant="outlined"
                            color="warning"
                            label="past due"
                          />
                        </Tooltip>
                      )}
                    </Box>
                  </TableCell>
                  <TableCell>
                    {lastStarted != null ? (
                      <Tooltip
                        title={[
                          `started ${fmtDateTimeShanghai(lastStarted)}`,
                          job.last_run?.ended_at != null
                            ? `ended ${fmtTimeShanghai(job.last_run.ended_at)}`
                            : null,
                          lastDetail != null ? `detail: ${lastDetail}` : null,
                        ]
                          .filter((s): s is string => s != null)
                          .join(" · ")}
                      >
                        <Box sx={{ display: "flex", alignItems: "center", gap: 0.75 }}>
                          <span>{fmtDateTimeShanghai(lastStarted)}</span>
                          {lastAgeS != null && (
                            <Typography variant="caption" color="text.secondary">
                              ({fmtAge(lastAgeS)})
                            </Typography>
                          )}
                          {lastOk != null && (
                            <Chip
                              size="small"
                              variant="outlined"
                              color={lastOk ? "success" : "error"}
                              label={lastOk ? "ok" : "fail"}
                            />
                          )}
                        </Box>
                      </Tooltip>
                    ) : (
                      <Typography variant="caption" color="text.secondary">
                        never
                      </Typography>
                    )}
                  </TableCell>
                  <TableCell align="right">
                    <Tooltip title={`Run ${job.name} now`}>
                      <span>
                        <IconButton
                          size="small"
                          aria-label={`run ${job.name}`}
                          disabled={isBusy}
                          onClick={() => void handleRun(job.name)}
                        >
                          {runningName === job.name ? (
                            <CircularProgress size={14} />
                          ) : (
                            <PlayArrow fontSize="small" />
                          )}
                        </IconButton>
                      </span>
                    </Tooltip>
                  </TableCell>
                </TableRow>
              );
            })}
            {shownServices.map((task) => {
              const open = expanded.has(task.service);
              const freqTip = serviceFreqTip(task);
              const repairBar =
                task.ndRunState != null && task.ndChunksTotal > 0 ? (
                  <RepairProgress
                    runState={task.ndRunState}
                    chunkKind={task.ndChunkKind}
                    chunksTotal={task.ndChunksTotal}
                    chunksDone={task.ndChunksDone}
                    chunksFailed={task.ndChunksFailed}
                    unitsTotal={task.ndUnitsTotal}
                    unitsDone={task.ndUnitsDone}
                    unitsFailed={task.ndUnitsFailed}
                    finished={task.ndLedgerFinished}
                    remainingChunks={task.ndRemainingChunks}
                    remainingUnits={task.ndRemainingUnits}
                    compact
                  />
                ) : null;
              const reason = task.reason ?? "—";
              const reasonTip = preCheckTip(task);
              const lastSuccessTip =
                task.lastSuccessAt != null
                  ? `last successful exit ${fmtDateTimeShanghai(task.lastSuccessAt)}`
                  : "no successful exit on record";
              const durationsTip = [
                lastSuccessTip,
                task.p95RunS != null
                  ? `p95 run ${fmtAge(Math.round(task.p95RunS))}`
                  : null,
                task.lastRunS != null
                  ? `last run took ${fmtAge(Math.round(task.lastRunS))}`
                  : null,
              ]
                .filter((s): s is string => s != null)
                .join(" · ");

              return (
                <Fragment key={`service:${task.service}`}>
                  <TableRow
                    hover
                    onClick={() => onToggleService(task.service)}
                    sx={{ cursor: "pointer" }}
                  >
                    <TableCell sx={{ fontFamily: "monospace" }}>
                      <Box sx={{ display: "flex", alignItems: "center", gap: 0.5 }}>
                        {open ? (
                          <ExpandLess fontSize="small" sx={{ color: "text.secondary" }} />
                        ) : (
                          <ExpandMore fontSize="small" sx={{ color: "text.secondary" }} />
                        )}
                        {task.service}
                      </Box>
                    </TableCell>
                    <TableCell>
                      <Chip size="small" variant="outlined" label={task.tier} />
                    </TableCell>
                    <TableCell>
                      {freqTip !== "" ? (
                        <Tooltip title={freqTip}>
                          <span>{task.freq}</span>
                        </Tooltip>
                      ) : (
                        task.freq
                      )}
                    </TableCell>
                    <TableCell sx={{ fontFamily: "monospace" }}>
                      <Tooltip
                        title={
                          task.arrangedAt != null
                            ? `next due ${task.dueAt != null ? fmtDateTimeShanghai(task.dueAt) : "—"} · last arranged ${fmtDateTimeShanghai(task.arrangedAt)}`
                            : task.dueAt != null
                              ? `next due ${fmtDateTimeShanghai(task.dueAt)}`
                              : "no window — runs every pass"
                        }
                      >
                        <span>
                          {task.dueAt != null ? fmtDateTimeShanghai(task.dueAt) : "—"}
                        </span>
                      </Tooltip>
                    </TableCell>
                    <TableCell>
                      <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
                        {reasonTip !== "" ? (
                          <Tooltip title={reasonTip}>
                            <span style={{ cursor: "help" }}>{reason}</span>
                          </Tooltip>
                        ) : (
                          reason
                        )}
                        {repairBar}
                      </Box>
                    </TableCell>
                    <TableCell>
                      <Tooltip title={durationsTip}>
                        <span>
                          {task.lastSuccessAt != null
                            ? fmtDateTimeShanghai(task.lastSuccessAt)
                            : "never"}
                        </span>
                      </Tooltip>
                    </TableCell>
                    <TableCell align="right">
                      <Typography variant="caption" color="text.secondary">
                        trend ▾
                      </Typography>
                    </TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell colSpan={COLS} sx={{ py: 0, border: 0 }}>
                      <Collapse in={open} unmountOnExit>
                        <Box sx={{ px: 4, py: 1.5 }}>
                          {/* What the config says this task waits for
                              (2026-12-13): the service_config
                              dependent_prev_task. */}
                          <DependsOnLine list={task.dependentPrevTask} />
                          <ServiceRunTrend
                            service={task.service}
                            onOpenLog={onOpenLog}
                          />
                        </Box>
                      </Collapse>
                    </TableCell>
                  </TableRow>
                </Fragment>
              );
            })}
            {gapsOpen && stageCompleteness?.present && (
              <GapsRows
                outcomes={stageCompleteness.outcomes}
                checkedAt={stageCompleteness.checkedAt}
              />
            )}
            {shownJobs.length === 0 && shownServices.length === 0 && (
              <TableRow>
                <TableCell colSpan={COLS} align="center">
                  <Typography color="text.secondary" sx={{ py: 2 }}>
                    {loading ? "loading…" : "no maintainer job or no-need service matches"}
                  </Typography>
                </TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>
      </Box>
    </Paper>
  );
}

/** The data-gaps sub-table — the run-order reading's gapped +
 *  check-failed items (stage / item / missing dates / missing codes /
 *  the first samples). Rendered under the job rows when the chip is
 *  open; an all-complete reading renders its one green row instead. */
function GapsRows({
  outcomes,
  checkedAt,
}: {
  outcomes: MaintainerStageGapOutcome[];
  checkedAt: string | null;
}) {
  const notable = outcomes.filter(
    (o) => o.state === "gaps" || o.state === "check_failed",
  );
  const head = (
    <TableRow>
      <TableCell>Stage</TableCell>
      <TableCell>Item</TableCell>
      <TableCell align="right">Missing dates</TableCell>
      <TableCell align="right">Missing codes</TableCell>
      <TableCell>First gaps</TableCell>
    </TableRow>
  );
  if (notable.length === 0) {
    return (
      <TableRow>
        <TableCell colSpan={COLS} sx={{ py: 0, border: 0 }}>
          <Collapse in={checkedAt != null} unmountOnExit>
            <Box sx={{ px: 2, py: 1, display: "flex", gap: 1, alignItems: "center" }}>
              <Chip
                size="small"
                variant="outlined"
                color="success"
                label="run-order data complete"
              />
              <Typography variant="caption" color="text.secondary">
                every stage-completeness item read 0 gaps
                {checkedAt != null
                  ? ` — read ${fmtDateTimeShanghai(checkedAt)}`
                  : ""}
              </Typography>
            </Box>
          </Collapse>
        </TableCell>
      </TableRow>
    );
  }
  return (
    <>
      <TableRow sx={{ bgcolor: "action.hover" }}>
        <TableCell colSpan={COLS} sx={{ py: 0.5 }}>
          <Typography variant="caption" color="text.secondary">
            run-order data gaps — the nightly chain's stage gates read
            these before builds / analysis / strategy and re-run the
            owning tier in-queue (a missing date repairs by the re-run;
            a missing code's repair is backfill_latest's purge + force
            at 07:15)
          </Typography>
        </TableCell>
      </TableRow>
      <TableRow sx={{ bgcolor: "action.hover" }}>
        <TableCell colSpan={COLS} sx={{ py: 0, border: 0 }}>
          <Table size="small">
            <TableHead>{head}</TableHead>
            <TableBody>
              {notable.map((o) => (
                <TableRow key={`gap:${o.item}`}>
                  <TableCell>{o.stage}</TableCell>
                  <TableCell sx={{ fontFamily: "monospace" }}>
                    <Tooltip title={o.notes ?? ""}>
                      <span>{o.item}</span>
                    </Tooltip>
                  </TableCell>
                  <TableCell align="right">
                    {o.state === "check_failed" ? (
                      <Chip
                        size="small"
                        variant="outlined"
                        color="error"
                        label="check failed"
                      />
                    ) : (
                      o.missing_dates
                    )}
                  </TableCell>
                  <TableCell align="right">{o.missing_codes}</TableCell>
                  <TableCell>
                    <Box sx={{ display: "flex", alignItems: "center", gap: 0.75 }}>
                      <Typography
                        variant="caption"
                        sx={{
                          fontFamily: "monospace",
                          whiteSpace: "nowrap",
                          overflow: "hidden",
                          textOverflow: "ellipsis",
                          maxWidth: 420,
                        }}
                      >
                        {o.sample
                          .slice(0, 3)
                          .map(
                            (s) =>
                              `${s.code != null ? s.code : "session"}: ${s.detail ?? ""}`,
                          )
                          .join(" · ")}
                      </Typography>
                      {o.sample.length > 3 && (
                        <Tooltip
                          title={o.sample
                            .map(
                              (s) =>
                                `${s.code != null ? s.code : "session"}: ${s.detail ?? ""}`,
                            )
                            .join("\n")}
                        >
                          <Typography variant="caption" color="text.secondary">
                            (+{o.sample.length - 3} more)
                          </Typography>
                        </Tooltip>
                      )}
                    </Box>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableCell>
      </TableRow>
    </>
  );
}
