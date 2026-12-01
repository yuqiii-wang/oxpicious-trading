/**
 * ResourceCells — the CPU / RAM / VRAM cells the two Service Monitor rows
 * share (the 2026-11-27 resource monitor): three right-aligned monospace
 * figures of the row's self-sampled footprint, each carrying the same
 * hover note — what the figures are, plus the peaks. WHAT they show is
 * the caller's status call: kind="current" renders the LAST BEAT's
 * figures (a live / paused resident life, a running pipeline — its peaks
 * on hover); kind="peak" renders the PEAKS of the life on the row, muted
 * (a stopped / stale pipeline's last run — its start stamp on hover); a
 * null `res` renders "—" across (a dead resident life has no live
 * footprint; a never-run row). VRAM is allocator-reported, so a process
 * on the GPU reads by its STATE rather than a misleading figure: "on GPU"
 * when no allocator module reports bytes at all, "ctx only" when they
 * hold under a MiB (then only the CUDA context — invisible to every
 * allocator — sits on the device).
 */
import { TableCell, Tooltip, Typography } from "@mui/material";
import type { ServiceResource } from "@/lib/api-client/monitor";
import { fmtDateTimeShanghai } from "@/shared/datetime";
import { fmtBytes, fmtPct } from "@/monitor/fmt";

/** The figure cells — right-aligned, monospace, never wrapping. */
const CELL_SX = { fontFamily: "monospace", whiteSpace: "nowrap" } as const;

/** Below this an allocator-reported count is noise, not data — the
 *  process sits on the GPU for its CUDA context alone. */
const CTX_ONLY_BYTES = 2 ** 20;

const ON_GPU_NOTE =
  "the process holds GPU memory but none of its allocators report bytes";

/** The standing half of the hover note — what the figures are. */
const WHAT_NOTE =
  "CPU is the process's share of the whole machine; VRAM is allocator-reported (torch reserved / RMM / CuPy pool) — the fixed CUDA-context baseline a GPU process also holds (~1.6 GiB for a cudf process, ~0.5 GiB for torch) is not reported by any allocator.";

/** A footprint-less row — em dash across the three cells, no hover note. */
const NO_FOOTPRINT = (
  <>
    <TableCell align="right" sx={CELL_SX}>
      —
    </TableCell>
    <TableCell align="right" sx={CELL_SX}>
      —
    </TableCell>
    <TableCell align="right" sx={CELL_SX}>
      —
    </TableCell>
  </>
);

/** True when any of the three peaks is on record. */
function hasPeaks(res: ServiceResource): boolean {
  return (
    res.peakCpuPct != null ||
    res.peakRssBytes != null ||
    res.peakVramBytes != null
  );
}

/** The peaks as one phrase — "CPU 12% · RAM 1.2 GiB · VRAM —". */
function peaksText(res: ServiceResource): string {
  return `CPU ${fmtPct(res.peakCpuPct)} · RAM ${fmtBytes(res.peakRssBytes)} · VRAM ${fmtBytes(res.peakVramBytes)}`;
}

/** The hover note of a current row: the self-sample, the peaks (dropped
 *  when none is on record), what the figures are. */
function currentNote(
  res: ServiceResource,
  peaksOf: "this life" | "this run",
): string {
  return [
    "Self-sampled by the process on its last beat (~60s window)",
    hasPeaks(res) ? `Peaks ${peaksOf}: ${peaksText(res)}` : null,
    WHAT_NOTE,
  ]
    .filter((s): s is string => s != null)
    .join(". ");
}

/** The "ctx only" hover note — the live allocator count, in raw bytes. */
function ctxOnlyNote(vramBytes: number): string {
  return `On the GPU — its allocators hold no data right now (allocator-reported ${vramBytes} B). The CUDA context itself (~1.6 GiB for a cudf process, ~0.5 GiB for torch) is not allocator-reported.`;
}

export default function ResourceCells({
  res,
  kind,
  peaksOf,
  runStartedAt = null,
}: {
  /** The row's resource footprint — null renders "—" across. */
  res: ServiceResource | null;
  /** current = the last beat's figures; peak = the peaks of the life on
   *  the row, muted. */
  kind: "current" | "peak";
  /** Whose peaks the hover note names — a resident's current life, or a
   *  pipeline's running run. */
  peaksOf: "this life" | "this run";
  /** A peak row's run start (the "started …" of its hover note). */
  runStartedAt?: string | null;
}) {
  if (res == null) return NO_FOOTPRINT;
  // A stopped run that predates the sampler left no footprint on record.
  const peak = kind === "peak";
  if (peak && !hasPeaks(res)) return NO_FOOTPRINT;

  const vramShown = peak ? res.peakVramBytes : res.vramBytes;
  const onGpu = res.gpuActive && vramShown == null;
  // The sub-MiB reading only misleads on a LIVE row — a recorded peak
  // that small was simply never exceeded, and reads as it is.
  const ctxOnly =
    !peak &&
    !onGpu &&
    res.gpuActive &&
    vramShown != null &&
    vramShown < CTX_ONLY_BYTES;
  const texts: [string, string, string] = peak
    ? [fmtPct(res.peakCpuPct), fmtBytes(res.peakRssBytes), fmtBytes(res.peakVramBytes)]
    : [fmtPct(res.cpuPct), fmtBytes(res.rssBytes), fmtBytes(res.vramBytes)];
  const note = peak
    ? `Last run's peak — ${peaksText(res)} (started ${fmtDateTimeShanghai(runStartedAt)})`
    : currentNote(res, peaksOf);
  // A peak row's figures are a past run's — muted beside the live rows.
  const sx = peak ? { ...CELL_SX, color: "text.secondary" } : CELL_SX;
  const cell = (text: string, tip: string) => (
    <TableCell align="right" sx={sx}>
      <Tooltip title={tip}>
        <span>{text}</span>
      </Tooltip>
    </TableCell>
  );
  // "on GPU" / "ctx only" — the state labels, as a muted caption. On a
  // live row each carries ITS OWN note; a stopped row keeps the peak note.
  const stateLabel = ctxOnly ? "ctx only" : onGpu ? "on GPU" : null;
  const stateTip =
    ctxOnly && vramShown != null
      ? ctxOnlyNote(vramShown)
      : peak
        ? note
        : ON_GPU_NOTE;
  return (
    <>
      {cell(texts[0], note)}
      {cell(texts[1], note)}
      {stateLabel == null ? (
        cell(texts[2], note)
      ) : (
        <TableCell align="right" sx={CELL_SX}>
          <Tooltip title={stateTip}>
            <span>
              <Typography
                component="span"
                variant="caption"
                color="text.secondary"
              >
                {stateLabel}
              </Typography>
            </span>
          </Tooltip>
        </TableCell>
      )}
    </>
  );
}
