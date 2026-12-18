/**
 * BoardRow — one service row of the Orchestration page's two section
 * tables (running / to-run queue; the "Recently no need" rows moved
 * into the merged MaintainerSchedulePanel 2026-12-08). The whole row
 * click toggles the expansion: the monitor-scope shared ServiceRunTrend
 * (the service's daily run-count curve; click a day for its run list,
 * each run click opens its log in the page-level LogViewerDialog). The
 * cells shown depend on the section variant (each section renders its
 * own matching table head); both share the p95 run-duration cell,
 * the last completed run's duration cell and the trailing progress
 * cell (the chunk-ledger bar of a task that ran through the chunk
 * engine — em dash otherwise).
 * A service the DATA PRE-CHECK arranged shows its reading instead of
 * the calendar boundary — the queue's why-due chip — with the absent /
 * staged sessions in the tooltip.
 */
import { Box, Chip, Collapse, TableCell, TableRow, Tooltip } from "@mui/material";
import { ExpandLess, ExpandMore } from "@mui/icons-material";
import { fmtDateTimeShanghai } from "@/shared/datetime";
import type {
  OrchestrationBoardTask,
  ServiceAuditEntry,
} from "@/lib/api-client/monitor";
import { fmtAge, liveAge } from "@/monitor/fmt";
import ServiceRunTrend from "@/monitor/components/service-run-trend";
import RepairProgress from "@/monitor/components/repair-progress";
import HeartbeatProgress from "@/monitor/components/heartbeat-progress";
import DependsOnLine from "@/monitor/components/depends-on-line";
import DependencyChainStrip from "@/monitor/components/dependency-chain";
import { preCheckTip } from "./preCheckTip";

export type BoardSection = "running" | "queue";

/** The pre-check bases a queue chip names (the label codes, readably). */
const BASIS_LABEL: Record<string, string> = {
  db_missing: "db missing",
  csv_present: "csv staged",
  csv_missing: "csv missing",
  check_failed: "check failed",
};

/** Whether the data pre-check (not the calendar rule) arranged the task. */
const isPreChecked = (task: OrchestrationBoardTask): boolean =>
  task.basis !== "calendar";

export default function BoardRow({
  task,
  section,
  nowMs,
  open,
  onToggle,
  onOpenLog,
}: {
  task: OrchestrationBoardTask;
  section: BoardSection;
  nowMs: number;
  open: boolean;
  onToggle: () => void;
  /** Open one drill-down run's component log (trend day-panel click). */
  onOpenLog: (run: ServiceAuditEntry) => void;
}) {
  // The non-daily completeness tooltip (queue rows): missing count,
  // attempts, the next Saturday gate — when the task has a state row.
  const ndTip =
    section === "queue" && task.ndState != null
      ? [
          `non-daily: ${task.ndState}`,
          task.ndMissingCount != null && task.ndMissingCount > 0
            ? `${task.ndMissingCount} missing`
            : null,
          task.ndAttempts != null && task.ndAttempts > 0
            ? `${task.ndAttempts} backfill attempt(s)`
            : null,
          task.ndNextCheckAt != null
            ? `next check ${fmtDateTimeShanghai(task.ndNextCheckAt)}`
            : null,
        ]
          .filter((s): s is string => s != null)
          .join(" · ")
      : null;
  // The chunk-progress repair (2026-12-05): a repair with a ledger —
  // running or interrupted (the interrupted one resumes past its done
  // chunks on the next drive) — shows its compact bar next to the chip;
  // its tooltip answers "is it all finished?" and lists what remains
  // (the units + remaining sample joined 2026-12-06). Every section
  // carries it: a running row is when the progress is watched, and a
  // not-due row is where a finished / unfinished crawl sits between
  // its fires (the queue keeps the non-daily verdict chip beside it).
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
  // The child-REPORTED progress (the heartbeat's Phase 4 up channel): a
  // live row whose child posts its phase at each safe checkpoint shows
  // the indeterminate "where is it now" bar — the determinate chunk
  // ledger above outranks it when the task ran through the chunk engine.
  // Null (→ the cell's em dash) when the child never reported: an element
  // that renders null is still truthy and would blank the fallback.
  const heartbeatBar =
    section === "running" &&
    (task.progressPhase != null || task.progressState != null) ? (
      <HeartbeatProgress
        phase={task.progressPhase ?? null}
        state={task.progressState ?? null}
        at={task.progressAt ?? null}
        ageS={task.progressAgeS ?? null}
      />
    ) : null;
  const freqTip = [
    task.schedule,
    task.dependentPrevTask.length > 0
      ? `depends on: ${task.dependentPrevTask.join(", ")}`
      : null,
    task.sourceRef != null ? `config: ${task.sourceRef}` : null,
  ]
    .filter((s): s is string => s != null && s !== "")
    .join("\n");
  // The task engine's verdict on a queued row (2026-12-13): a task
  // starts once the data of every service_config dependent_prev_task
  // entry is loaded — the "waits for …" chip names what is not, so the
  // queue reads as an ordered graph, not an undifferentiated list. A
  // row the engine finds READY (all data loaded) says so instead: what
  // the next drive starts first.
  const waitsOn = task.taskPlan?.waitingOn ?? [];
  const waitsOnChip =
    section === "queue" && task.taskPlan?.state === "held" ? (
      // An ACTIVE HALT (the maintainer's POST /halt, 2026-12-15): the
      // task was stopped or withheld by the operator's scope hold and
      // queues until it lifts — the tooltip carries the scope and the
      // resume time. FIRST in the chain: the hold outranks the generic
      // waits-for annotation (a held row's deps usually read not-loaded
      // too, and the halt is the actionable fact).
      <Tooltip title={task.taskPlan.reason}>
        <Chip
          size="small"
          variant="outlined"
          color="warning"
          label="halted"
        />
      </Tooltip>
    ) : section === "queue" && waitsOn.length > 0 ? (
      <Tooltip
        title={`waits for: ${waitsOn.join(", ")} — starts once their data is loaded (service_config dependent_prev_task)`}
      >
        <Chip
          size="small"
          variant="outlined"
          color="info"
          label={`waits for ${waitsOn.length} · ${waitsOn.slice(0, 2).join(", ")}${waitsOn.length > 2 ? "…" : ""}`}
        />
      </Tooltip>
    ) : section === "queue" && task.taskPlan?.state === "ready" ? (
      <Tooltip title={task.taskPlan.reason}>
        <Chip size="small" variant="outlined" color="success" label="ready" />
      </Tooltip>
    ) : section === "queue" &&
      task.taskPlan?.state === "not_due" &&
      !task.failed &&
      task.taskPlan.reason != null &&
      task.taskPlan.reason !== "data present / within its window" ? (
      // A HELD row (the queue face's honest hold lines, 2026-12-13):
      // a persisting gap scheduled to its next start, the 1h rerun
      // window, or a calendar row ahead of its own start_time — the
      // tooltip carries when / why it will go. A FAILED row shows the
      // failed chip instead (its backoff line rides that tooltip).
      <Tooltip title={task.taskPlan.reason}>
        <Chip size="small" variant="outlined" color="default" label="held" />
      </Tooltip>
    ) : null;
  // A FAILED row (2026-12-13, user-directed "if a task failed, it
  // should still be in the to run queue … added a col status said
  // failed"): its newest audit outcome is a non-normal exit — it stays
  // in the queue until a run exits normally, and the Status column
  // says so. The tooltip carries the failure time and the queue face's
  // hold line (the 1h failure backoff) when the maintainer served one.
  const failedChip =
    section === "queue" && task.failed === true ? (
      <Tooltip
        title={`last run failed${task.lastFailureAt != null ? ` ${fmtDateTimeShanghai(task.lastFailureAt)}` : ""}${task.taskPlan?.reason ? ` — ${task.taskPlan.reason}` : ""} — stays in the queue until a run exits normally`}
      >
        <Chip size="small" color="error" label="failed" />
      </Tooltip>
    ) : null;
  // A REPAIR row (2026-12-13 "the maintainer can re-prioritize tasks"):
  // the pre-check found missing data and the arranger stored the row at
  // repair priority — the queue and the task engine run it before the
  // routine rows of its band. The chip makes that visible beside the
  // raised number in the P column.
  const repairChip =
    section === "queue" && task.taskPlan?.missingData === true ? (
      <Tooltip title="due on missing data — stored at repair priority (its service_config rank + 50): the queue runs repairs first">
        <Chip size="small" variant="outlined" color="warning" label="repair" />
      </Tooltip>
    ) : null;
  const serviceCell = (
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
  );
  const freqCell = (
    <TableCell>
      {freqTip !== "" ? (
        <Tooltip title={freqTip}>
          <span>{task.freq}</span>
        </Tooltip>
      ) : (
        task.freq
      )}
    </TableCell>
  );
  // The p95 run-duration cell (every section): the duration 95% of the
  // service's last 20 completed normal-exit runs finished within —
  // em dash before the first completed run.
  const p95RunCell = (
    <TableCell>
      {task.p95RunS != null ? (
        <Tooltip title="duration 95% of the last 20 completed runs finished within">
          <span>{fmtAge(Math.round(task.p95RunS))}</span>
        </Tooltip>
      ) : (
        "—"
      )}
    </TableCell>
  );
  // The last completed run's duration cell (every section): how long the
  // most recent run actually took (any exit) — the fresh counterpart to
  // the p95's usual-shape stat. Em dash before the first completed run.
  const lastRunCell = (
    <TableCell>
      {task.lastRunS != null ? (
        <Tooltip title="the most recent completed run's duration">
          <span>{fmtAge(Math.round(task.lastRunS))}</span>
        </Tooltip>
      ) : (
        "—"
      )}
    </TableCell>
  );

  return (
    <>
      <TableRow hover onClick={onToggle} sx={{ cursor: "pointer" }}>
        {serviceCell}
        <TableCell sx={{ fontFamily: "monospace" }}>{task.tier}</TableCell>
        {section === "running" && (
          <>
            {freqCell}
            {p95RunCell}
            {lastRunCell}
            <TableCell>{task.pid ?? "—"}</TableCell>
            <TableCell>{fmtDateTimeShanghai(task.startedAt)}</TableCell>
            <TableCell>
              {fmtAge(liveAge(task.beatAt, nowMs) ?? task.beatAgeS)}
            </TableCell>
            <TableCell>{repairBar ?? heartbeatBar ?? "—"}</TableCell>
          </>
        )}
        {section === "queue" && (
          <>
            <TableCell align="right" sx={{ fontFamily: "monospace" }}>
              {task.step}
            </TableCell>
            {freqCell}
            {p95RunCell}
            {lastRunCell}
            <TableCell align="right">
              <Tooltip title="the QUEUE priority: the service_config priority — downloads outrank non-downloads, then frequency — plus 50 while the row is due on missing data (the arranger's repair bonus, 2026-12-13: repairs run first). The give-way rank itself stays the service_config one.">
                <span>{task.priority}</span>
              </Tooltip>
            </TableCell>
            <TableCell>
              <Tooltip
                title={
                  task.lastSuccessAt != null
                    ? `last successful exit ${fmtDateTimeShanghai(task.lastSuccessAt)}`
                    : "no successful exit on record"
                }
              >
                <span>
                  {task.lastSuccessAt != null
                    ? fmtAge(
                        Math.round(
                          (nowMs - Date.parse(task.lastSuccessAt)) / 1000,
                        ),
                      )
                    : "never"}
                </span>
              </Tooltip>
            </TableCell>
            <TableCell>
              {task.reason != null && task.reason.startsWith("past due") ? (
                <Tooltip
                  title={`due ${fmtDateTimeShanghai(task.dueAt)} — not run yet; queued for next pass${task.arrangedAt != null ? ` (last arranged ${fmtDateTimeShanghai(task.arrangedAt)})` : ""}`}
                >
                  <Chip
                    size="small"
                    variant="outlined"
                    color="warning"
                    label={`past due · ${fmtDateTimeShanghai(task.dueAt)}`}
                  />
                </Tooltip>
              ) : isPreChecked(task) ? (
                <Tooltip title={preCheckTip(task)}>
                  <Chip
                    size="small"
                    variant="outlined"
                    color={task.basis === "check_failed" ? "error" : "primary"}
                    label={`${BASIS_LABEL[task.basis] ?? task.basis} · ${task.missingCount}`}
                  />
                </Tooltip>
              ) : task.dueAt != null ? (
                <Tooltip title="the calendar boundary that put it back in the queue">
                  <span>{fmtDateTimeShanghai(task.dueAt)}</span>
                </Tooltip>
              ) : (
                <Tooltip title="no window to wait out — runs every pass (never succeeded / always / occasionally / on_demand)">
                  <span>every pass</span>
                </Tooltip>
              )}
            </TableCell>
            <TableCell>
              <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
                {failedChip}
                {repairChip}
                {waitsOnChip}
                {repairBar}
              </Box>
            </TableCell>
            <TableCell>
              {/* Non-daily as a plain true/false (2026-12-13,
                  user-directed — the status chips that used to sit here
                  moved to the Status column): the task's service_config
                  freq — false for daily, true for every other cadence,
                  — when unconfigured. The tooltip keeps the non-daily
                  completeness detail (state, missing, attempts, next
                  check) for the tasks that carry a row. */}
              <Tooltip
                title={
                  ndTip ??
                  (task.ndState != null
                    ? `non-daily completeness: ${task.ndState}`
                    : "service_config freq")
                }
              >
                <span>
                  {task.freq == null
                    ? "—"
                    : task.freq === "daily"
                      ? "false"
                      : "true"}
                </span>
              </Tooltip>
            </TableCell>
          </>
        )}
      </TableRow>
      <TableRow>
        <TableCell
          colSpan={section === "queue" ? 11 : 9}
          sx={{ py: 0, border: 0 }}
        >
          <Collapse in={open} unmountOnExit>
            <Box sx={{ px: 4, py: 1.5 }}>
              {/* The to-run queue row's horizontal chain graph (2026-12-13,
                  user-directed: clicking a queued task draws its previous
                  dependency tasks, each with its live state, beside the
                  run-trend history below). */}
              {section === "queue" && (
                <DependencyChainStrip service={task.service} />
              )}
              {/* What the config says this task waits for (2026-12-13):
                  the service_config dependent_prev_task — the nightly
                  task engine starts it once every entry's data is
                  loaded. */}
              <DependsOnLine list={task.dependentPrevTask} />
              <ServiceRunTrend service={task.service} onOpenLog={onOpenLog} />
            </Box>
          </Collapse>
        </TableCell>
      </TableRow>
    </>
  );
}
