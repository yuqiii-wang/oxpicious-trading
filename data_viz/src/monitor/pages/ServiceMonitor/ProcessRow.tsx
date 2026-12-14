/**
 * ProcessRow — one batch pipeline process of the Pipeline processes table:
 * the last-run state chip (hover for the stop reason / the never-run
 * note), the supposed-run freq + its service_config daily start time
 * (hover for the start time / schedule / notes / config source), the
 * RESOURCE cells — CPU / RAM / VRAM (the 2026-11-27 resource
 * monitor: the process self-samples on every beat; a running run shows its
 * last beat's figures with the run's peaks on hover, a stopped / stale row
 * its last run's PEAKS muted, a never-run row "—" — the page's shared
 * ResourceCells), and the per-service Run button (opens the confirm dialog
 * via onRun — disabled while the process is running, spinner while a
 * page-spawned run is in flight). The expandable row reveals the run's
 * RESOURCE TREND (the monitor-scope shared ServiceResourceTrend — a
 * running row's trailing 24h, a stopped row the window of its last run)
 * over the per-service run TREND (the monitor-scope shared
 * ServiceRunTrend — click a day for its run list) over the run audit
 * history (each run with its resource peaks); every history run is
 * clickable (onOpenLog) and opens its service log in the page-level
 * LogViewerDialog.
 */
import {
  Box,
  Chip,
  CircularProgress,
  Collapse,
  IconButton,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Tooltip,
  Typography,
} from "@mui/material";
import { ExpandLess, ExpandMore, PlayArrow } from "@mui/icons-material";
import { fmtDateTimeShanghai, fmtTimeShanghai } from "@/shared/datetime";
import type { ProcessStatus, ServiceAuditEntry, ServiceCommandLabel } from "@/lib/api-client/monitor";
import { PROCESS_CHIP, type ProcessRunsState } from "./constants";
import { fmtAge, fmtBytes, fmtPeriod, fmtPct, liveAge } from "@/monitor/fmt";
import ServiceRunTrend from "@/monitor/components/service-run-trend";
import ServiceResourceTrend from "@/monitor/components/service-resource-trend";
import RepairProgress from "@/monitor/components/repair-progress";
import DependsOnLine from "@/monitor/components/depends-on-line";
import ResourceCells from "./ResourceCells";
import ServiceCommandMenu from "./ServiceCommandMenu";

/** The resource trend's window start of a STOPPED / STALE row — its last
 *  run's start less a 5-minute lead-in, so the curve shows that run (it
 *  may sit further back than any trailing window); undefined for a
 *  running / never-run row (the service's trailing 24h). A last run older
 *  than the server accepts (resources.ts, a year) also falls back to the
 *  trailing window: it predates the resource monitor anyway, so the
 *  curve shows the honest "no samples on record" rather than a 400. */
const SINCE_MAX_AGE_MS = 365 * 24 * 3600_000;

function resourceSince(proc: ProcessStatus): string | undefined {
  if (proc.status !== "stopped" && proc.status !== "stale") return undefined;
  if (proc.startedAt == null) return undefined;
  const startMs = Date.parse(proc.startedAt);
  if (!Number.isFinite(startMs)) return undefined;
  if (Date.now() - startMs > SINCE_MAX_AGE_MS) return undefined;
  return new Date(startMs - 5 * 60_000).toISOString();
}

export default function ProcessRow({
  proc,
  nowMs,
  open,
  onToggle,
  onRun,
  spawning,
  onOpenLog,
  runs,
  cmdBusy,
  onCommand,
}: {
  proc: ProcessStatus;
  nowMs: number;
  open: boolean;
  onToggle: () => void;
  onRun: () => void;
  /** True while a run spawned from this page is still in flight. */
  spawning: boolean;
  /** Open one history run's component log (row click). */
  onOpenLog: (run: ServiceAuditEntry) => void;
  runs: ProcessRunsState;
  /** True while this service's command POST is in flight. */
  cmdBusy: boolean;
  /** Fire one downward signal (the page owns the POST + verdict). */
  onCommand: (command: ServiceCommandLabel) => void;
}) {
  const chip = PROCESS_CHIP[proc.status];
  const age = liveAge(proc.beatAt, nowMs) ?? proc.beatAgeS;
  // Overdue vs the supposed cadence: the last beat is older than the
  // freq's window (server-computed freqPeriodMs; null = no checkable
  // period — resident (freq null) / occasionally / on_demand / once
  // never amber). The Last beat cell ambers so a lapsed schedule shows
  // at a glance.
  const overdue =
    proc.freqPeriodMs != null && age != null && age * 1000 > proc.freqPeriodMs;
  // The cadence cell's text — "—" for a resident (always lives, no
  // cadence).
  const freqLabel = proc.freq ?? "—";
  const statusTip =
    proc.status === "stopped" && proc.stopReason != null
      ? `${proc.stopReason} (normal exit: ${proc.isNormalExit ? "yes" : "no"}) at ${fmtTimeShanghai(proc.stoppedAt)}`
      : proc.status === "never"
        ? "registered in the service_config tree but no heartbeat row on record — never ran"
        : undefined;
  // Supposed-run cadence from the service_config/ static tree — the
  // daily start time + timing detail + quirks + where the config lives,
  // on hover.
  const freqTip = [
    proc.startTime != null
      ? `starts ${proc.startTime} Asia/Shanghai`
      : null,
    proc.schedule,
    proc.notes,
    proc.dependentPrevTask.length > 0
      ? `depends on: ${proc.dependentPrevTask.join(", ")}`
      : null,
    proc.sourceRef ? `config: ${proc.sourceRef}` : null,
  ]
    .filter((s): s is string => s != null && s !== "")
    .join("\n");
  // The cadence cell: the freq plus the service_config's own daily start
  // time (what time of day a due run starts — only the daily freq
  // carries one; null renders as the bare freq).
  const freqCell = (
    <Box sx={{ display: "flex", alignItems: "baseline", gap: 0.5 }}>
      <span>{freqLabel}</span>
      {proc.startTime != null && (
        <Typography
          variant="caption"
          color="text.secondary"
          sx={{ fontFamily: "monospace" }}
        >
          {proc.startTime}
        </Typography>
      )}
    </Box>
  );
  const statusChip = (
    <Chip size="small" color={chip.color} label={chip.label} />
  );
  // The child-REPORTED progress (2026-11-21 Phase 4): the phase/state
  // the run last posted at a safe checkpoint (index-decoded labels from
  // /stream). Null = the service never reported (the default). A run
  // beating fresh while its report ages is the pre-hung-kill caution —
  // the age is on the tooltip. The neutral "running" state is dropped
  // from the label: it duplicates the row's status chip (a running row
  // always says running — the bare duplicate said nothing). With no
  // phase and no deviating state the chip is suppressed entirely.
  const progressTip = [
    proc.progressPhase != null ? `phase: ${proc.progressPhase}` : null,
    proc.progressState != null ? `state: ${proc.progressState}` : null,
    proc.progressAt != null
      ? `reported ${fmtTimeShanghai(proc.progressAt)}` +
        (proc.progressAgeS != null ? ` (${fmtAge(proc.progressAgeS)} ago)` : "")
      : null,
    "child-reported at safe checkpoints — derived completeness lives on the resident rows (fleet fold)",
  ]
    .filter((s): s is string => s != null)
    .join(" · ");
  const progressLabel = [
    proc.progressPhase,
    proc.progressState != null && proc.progressState !== "running"
      ? proc.progressState
      : null,
  ]
    .filter((s) => s != null)
    .join(" / ");
  const progressChip =
    progressLabel === "" ? null : (
      <Tooltip title={progressTip} arrow>
        <Chip
          size="small"
          variant="outlined"
          color={proc.progressState === "paused" ? "warning" : "info"}
          label={progressLabel}
        />
      </Tooltip>
    );
  // The chunk-progress repair bar (2026-12-05): the durable chunk ledger
  // behind this service's non-daily run — done/total per chunk, warning
  // when interrupted (the next run resumes past the done chunks). Renders
  // nothing for a service that never ran through the chunk engine. The
  // two levels (2026-12-06): the units line under the chunks, "is it all
  // finished?" and the remaining sample ride the tooltip.
  const repairBar = (
    <RepairProgress
      runState={proc.chunkRunState ?? null}
      chunkKind={proc.chunkKind ?? null}
      chunksTotal={proc.chunksTotal ?? 0}
      chunksDone={proc.chunksDone ?? 0}
      chunksFailed={proc.chunksFailed ?? 0}
      unitsTotal={proc.unitsTotal ?? 0}
      unitsDone={proc.unitsDone ?? 0}
      unitsFailed={proc.unitsFailed ?? 0}
      finished={proc.ledgerFinished ?? null}
      remainingChunks={proc.remainingChunks ?? []}
      remainingUnits={proc.remainingUnits ?? []}
    />
  );
  // The resource cells: a running run shows its last beat's figures, a
  // stopped / stale row the PEAKS of its last run (muted), a never-run row
  // nothing. The trend's window follows the same run.
  const resPeak = proc.status === "stopped" || proc.status === "stale";
  const since = resourceSince(proc);
  return (
    <>
      <TableRow hover onClick={onToggle} sx={{ cursor: "pointer" }}>
        {/* Run cell first — clicks must not toggle the row's expand. */}
        <TableCell onClick={(e) => e.stopPropagation()}>
          <Box sx={{ display: "flex", alignItems: "center", gap: 0.5 }}>
            {spawning ? (
            <Tooltip title="run in flight — spawned from this page, waiting for it to exit">
              <span>
                <CircularProgress size={16} thickness={5} sx={{ mx: 0.5 }} />
              </span>
            </Tooltip>
          ) : proc.status === "running" ? (
            <Tooltip title="already running">
              <span>
                <IconButton
                  size="small"
                  disabled
                  aria-label={`${proc.service} is running`}
                  sx={{
                    border: 1.5,
                    borderColor: "primary.main",
                    "&:disabled": { borderColor: "action.disabled" },
                  }}
                >
                  <PlayArrow fontSize="small" />
                </IconButton>
              </span>
            </Tooltip>
          ) : (
            <Tooltip
              title={
                `Run python -m ${proc.service} — a force-less run is ` +
                "auto-skipped while the last successful exit sits inside " +
                "the freq period (confirm dialog next)"
              }
            >
              <IconButton
                size="small"
                aria-label={`run ${proc.service}`}
                onClick={onRun}
                sx={{ border: 1.5, borderColor: "primary.main" }}
              >
                <PlayArrow fontSize="small" />
              </IconButton>
            </Tooltip>
          )}
          {/* The downward signals (Phase 4 mailbox): only meaningful for
              a LIVE run — the class gate lives at the owning server and
              its refusal surfaces in the page's verdict alert. */}
          <ServiceCommandMenu
            service={proc.service}
            alive={proc.status === "running"}
            gate={null}
            busy={cmdBusy}
            onCommand={onCommand}
          />
          </Box>
        </TableCell>
        <TableCell sx={{ fontFamily: "monospace" }}>
          <Box sx={{ display: "flex", alignItems: "center", gap: 0.5 }}>
            {open ? (
              <ExpandLess fontSize="small" sx={{ color: "text.secondary" }} />
            ) : (
              <ExpandMore fontSize="small" sx={{ color: "text.secondary" }} />
            )}
            {proc.service}
          </Box>
        </TableCell>
        <TableCell>{proc.scope}</TableCell>
        <TableCell>{proc.subScope ?? "—"}</TableCell>
        <TableCell>
          <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
            <Box sx={{ display: "flex", alignItems: "center", gap: 0.5 }}>
              {statusTip != null ? (
                <Tooltip title={statusTip}>
                  {statusChip}
                </Tooltip>
              ) : (
                statusChip
              )}
              {progressChip}
            </Box>
            {repairBar}
          </Box>
        </TableCell>
        <TableCell>
          {freqTip !== "" ? (
            <Tooltip title={freqTip}>
              <span>{freqCell}</span>
            </Tooltip>
          ) : (
            freqCell
          )}
        </TableCell>
        <TableCell>{proc.pid ?? "—"}</TableCell>
        <TableCell>{fmtDateTimeShanghai(proc.startedAt)}</TableCell>
        <TableCell sx={overdue ? { color: "warning.main" } : undefined}>
          {overdue ? (
            <Tooltip
              title={
                `overdue — last beat ${fmtAge(age)} ago exceeds the ` +
                `${proc.freq} cadence (${fmtPeriod(proc.freqPeriodMs)})`
              }
            >
              <span>{fmtAge(age)}</span>
            </Tooltip>
          ) : (
            fmtAge(age)
          )}
        </TableCell>
        <ResourceCells
          res={proc.status === "never" ? null : (proc.res ?? null)}
          kind={resPeak ? "peak" : "current"}
          peaksOf="this run"
          runStartedAt={proc.startedAt}
        />
        <TableCell>{proc.stopReason ?? "—"}</TableCell>
      </TableRow>
      <TableRow>
        <TableCell colSpan={13} sx={{ py: 0, border: 0 }}>
          <Collapse in={open} unmountOnExit>
            <Box sx={{ px: 5, py: 1.5 }}>
              {/* What the config says this task waits for (2026-12-13):
                  the service_config dependent_prev_task — the nightly
                  task engine starts it once every entry's data is
                  loaded. */}
              <DependsOnLine list={proc.dependentPrevTask} />
              {/* The run's RESOURCE trend first (self-sampled CPU / RAM /
                  VRAM — the window of a stopped row's last run, else the
                  trailing 24h), then its run TREND (the monitor-scope
                  shared curve — click a day for its run list), then the
                  recent run rows below. */}
              <ServiceResourceTrend service={proc.service} since={since} />
              <ServiceRunTrend service={proc.service} onOpenLog={onOpenLog} />
              {runs.loading && <CircularProgress size={16} sx={{ my: 1 }} />}
              {runs.error != null && (
                <Typography variant="caption" color="error">
                  {runs.error}
                </Typography>
              )}
              {!runs.loading && runs.error == null && runs.runs.length === 0 && (
                <Typography variant="caption" color="text.secondary">
                  No recorded runs in service_audit.
                </Typography>
              )}
              {runs.runs.length > 0 && (
                <Table size="small">
                  <TableHead>
                    <TableRow>
                      <TableCell>Started</TableCell>
                      <TableCell>Ended</TableCell>
                      <TableCell>Duration</TableCell>
                      <TableCell>Peak CPU</TableCell>
                      <TableCell>Peak RAM</TableCell>
                      <TableCell>Peak VRAM</TableCell>
                      <TableCell>PID</TableCell>
                      <TableCell>Exit</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {runs.runs.map((r) => (
                      <TableRow
                        key={r.id}
                        hover
                        sx={{ cursor: "pointer" }}
                        onClick={() => onOpenLog(r)}
                      >
                        <TableCell>{fmtDateTimeShanghai(r.startedAt)}</TableCell>
                        <TableCell>{r.endedAt ? fmtDateTimeShanghai(r.endedAt) : "—"}</TableCell>
                        <TableCell>
                          {r.endedAt
                            ? fmtAge(
                                Math.round(
                                  (Date.parse(r.endedAt) - Date.parse(r.startedAt)) / 1000,
                                ),
                              )
                            : "—"}
                        </TableCell>
                        {/* A run that predates the resource monitor carries no
                            peaks — em dash, like any unsampled figure. */}
                        <TableCell>{fmtPct(r.peakCpuPct ?? null)}</TableCell>
                        <TableCell>{fmtBytes(r.peakRssBytes ?? null)}</TableCell>
                        <TableCell>{fmtBytes(r.peakVramBytes ?? null)}</TableCell>
                        <TableCell>{r.pid}</TableCell>
                        <TableCell>
                          {r.exitReason != null
                            ? `${r.exitReason} (${r.isNormalExit ? "normal" : "abnormal"})`
                            : "running"}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
              {runs.runs.length > 0 && (
                <Typography variant="caption" color="text.secondary" sx={{ display: "block", mt: 0.5 }}>
                  Click a run to view its service log (logs/&lt;date&gt;/&lt;service&gt;.log, tail).
                </Typography>
              )}
            </Box>
          </Collapse>
        </TableCell>
      </TableRow>
    </>
  );
}
