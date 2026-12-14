import { Box, LinearProgress, Tooltip } from "@mui/material";
import Typography from "@mui/material/Typography";

/**
 * A chunk-progress repair's determinate bar — the durable chunk ledger
 * (monitor.non_daily_progress) the shared chunk engine writes at every
 * chunk boundary (2026-12-05). Renders nothing when the service never
 * ran through the engine (chunksTotal 0 / runState null): the bar is a
 * repair surface, not a decorative always-on widget.
 *
 * Semantics: `done/total` is the ledger's finished share at the RESUME
 * grain (a code); `interrupted` (the reaper found the child dead) tints
 * the bar warning — the next run of the service resumes past the done
 * chunks; `failed` tints it error with the failed count on the caption.
 * The 100% done set stays visible (success state) until the next run
 * resets the ledger.
 *
 * Two levels (2026-12-06): under the chunks sit the data UNITS (a
 * report period each for the report crawls) — the fine grain of "what
 * is done, what remains". `finished` answers "is it all finished?" off
 * the whole ledger (every chunk and every unit done), and the tooltip
 * lists what remains, failed first.
 */
export interface RepairProgressProps {
  /** idle | running | interrupted | done | failed (null = never chunked). */
  runState: string | null;
  /** What a chunk key is: code | month | file | source | run. */
  chunkKind: string | null;
  chunksTotal: number;
  chunksDone: number;
  chunksFailed: number;
  /** The data units under the chunks (0 when the task records none). */
  unitsTotal?: number;
  unitsDone?: number;
  unitsFailed?: number;
  /** "Is it all finished?" — every ledger row done; null = never ran
   *  through the chunk engine. */
  finished?: boolean | null;
  /** What remains, failed first, capped. */
  remainingChunks?: string[];
  remainingUnits?: string[];
  /** Compact form (the orchestration board's non-daily cell): bar only,
   *  no caption line. */
  compact?: boolean;
}

/** How many remaining keys the tooltip spells out. */
const REMAINING_SHOWN = 8;

/** "a, b, c (+N more)" — the first keys, then the overflow count. */
function remainingLine(keys: string[]): string {
  const shown = keys.slice(0, REMAINING_SHOWN).join(", ");
  const more = keys.length - REMAINING_SHOWN;
  return more > 0 ? `${shown} (+${more} more)` : shown;
}

export default function RepairProgress({
  runState,
  chunkKind,
  chunksTotal,
  chunksDone,
  chunksFailed,
  unitsTotal = 0,
  unitsDone = 0,
  unitsFailed = 0,
  finished = null,
  remainingChunks = [],
  remainingUnits = [],
  compact = false,
}: RepairProgressProps) {
  if (runState == null || chunksTotal <= 0) {
    return null;
  }
  const pct = Math.min(100, (chunksDone / chunksTotal) * 100);
  const color =
    runState === "interrupted"
      ? "warning"
      : runState === "failed" || chunksFailed > 0 || unitsFailed > 0
        ? "error"
        : runState === "done"
          ? "success"
          : "primary";
  const hasUnits = unitsTotal > 0;
  const tip = [
    finished == null
      ? null
      : finished
        ? "finished — everything the run listed is on disk"
        : "not finished",
    `chunk repair (${chunkKind ?? "run"}): ${chunksDone}/${chunksTotal} done` +
      (chunksFailed > 0 ? `, ${chunksFailed} failed` : ""),
    hasUnits
      ? `reports: ${unitsDone}/${unitsTotal} done` +
        (unitsFailed > 0 ? `, ${unitsFailed} failed` : "")
      : null,
    remainingChunks.length > 0
      ? `remaining ${chunkKind ?? "chunk"}s: ${remainingLine(remainingChunks)}`
      : null,
    remainingUnits.length > 0
      ? `remaining reports: ${remainingLine(remainingUnits)}`
      : null,
    runState === "interrupted"
      ? "interrupted — the child died or was preempted; the next run resumes past the done chunks"
      : runState === "running"
        ? "running — the live child reports each chunk boundary"
        : runState === "failed"
          ? "finished with failed chunks — the next run retries exactly those"
          : "complete — the ledger stays until the next run resets it",
  ]
    .filter((line): line is string => line != null)
    .join("\n");
  return (
    <Tooltip title={tip} arrow>
      <Box
        sx={{
          display: "flex",
          alignItems: "center",
          gap: 1,
          minWidth: compact ? 90 : 150,
        }}
      >
        <LinearProgress
          variant="determinate"
          value={pct}
          color={color}
          sx={{ flexGrow: 1, height: 8, borderRadius: 1 }}
        />
        {!compact && (
          <Typography
            variant="caption"
            color={runState === "interrupted" ? "warning.main" : "text.secondary"}
            sx={{ whiteSpace: "nowrap" }}
          >
            {chunksDone}/{chunksTotal}
            {runState !== "running" ? ` · ${runState}` : ""}
            {chunksFailed > 0 ? ` · ${chunksFailed} failed` : ""}
            {hasUnits ? ` · ${unitsDone}/${unitsTotal} reports` : ""}
          </Typography>
        )}
      </Box>
    </Tooltip>
  );
}
