/**
 * Computer — the Monitor bucket's hardware tab (2026-12): the WSL/Linux
 * host's live resources from monitor.host_health (one row per ~60s pass
 * by database.computer_monitor, the monitor-area resident) — a current-
 * state chips row, the cache-watermark trigger's strip (the resident
 * fires the maintainer's POST /cache-drop executor at ≥ 75% memory use;
 * the maintainer's root helper drops the page cache back to Windows —
 * vmmemWSL shrinking), and three trend panels (memory incl. the page
 * cache against the watermark lines, CPU + load, disk throughput) over
 * a selectable window. GET /api/monitor/computer.
 */
import { useEffect, useMemo, useState } from "react";
import {
  Alert,
  Box,
  Chip,
  MenuItem,
  Paper,
  TextField,
  Tooltip,
  Typography,
} from "@mui/material";
import { useChartData } from "@/shared/charts/base-chart";
import {
  fetchComputerHealth,
  type ComputerSample,
} from "@/lib/api-client/monitor";
import { fmtAge, fmtBytes, fmtPct, liveAge } from "@/monitor/fmt";
import { useNowTick } from "@/monitor/hooks";
import {
  DOWN_COLOR,
  MUTED_PALETTE,
  PALETTE_HI,
  UP_COLOR,
} from "@/theme/chart-palette";
import ComputerTrendChart from "./ComputerTrendChart";
import type { TrendSeriesDef } from "./computerTrendOption";

/** Trailing-window choices (hours) — 168 = the FULL intraday retention
 *  (7d: the resident trims intraday samples at 7d; older history is the
 *  maintainer's daily aggregates, the "archive" option). */
const WINDOW_OPTIONS = [6, 24, 72, 168] as const;
/** A LIVE series (one sample per ~60s pass) — refresh at that cadence. */
const REFRESH_MS = 60_000;

const BYTES_PER_GIB = 2 ** 30;
const BYTES_PER_MIB = 2 ** 20;

const NO_SAMPLES: ComputerSample[] = [];

/** The memory panel's series colors (one hue per pool, MUTED_PALETTE). */
const COLOR_USED = MUTED_PALETTE[0];
const COLOR_ANON = MUTED_PALETTE[1];
const COLOR_CACHE = MUTED_PALETTE[2];
const COLOR_SHMEM = MUTED_PALETTE[3];
const COLOR_SWAP = MUTED_PALETTE[4];

const GIB = (v: number) => `${v.toFixed(2)} GiB`;
const PCT1 = (v: number) => `${v.toFixed(1)}%`;
const MIBS = (v: number) => `${v.toFixed(1)} MiB/s`;

/** Bytes → GiB for the memory curves (null passes through — the gaps). */
function toGiB(bytes: number | null): number | null {
  return bytes == null ? null : bytes / BYTES_PER_GIB;
}

/** The watchdog status payload's number fields (finite or null). */
function wdNum(wd: Record<string, unknown> | null, key: string): number | null {
  const v = wd?.[key];
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

/** Chip color per trigger state label (the UI's health order). */
function watchdogChipProps(
  label: string | null,
): { label: string; color: "default" | "primary" | "warning" | "error" } {
  switch (label) {
    case "ok":
      return { label: "ok", color: "default" };
    case "reclaiming":
      return { label: "dropping → Windows", color: "primary" };
    case "degraded":
      return { label: "executor failed", color: "warning" };
    case "stale":
      return { label: "action path down", color: "error" };
    default:
      return { label: "never fired", color: "warning" };
  }
}

export default function ComputerPage() {
  const [hours, setHours] = useState<number>(24);
  /** The charts' slice: the intraday window, or the maintainer's daily
   *  aggregates ("archive" — extends the view past intraday retention).
   *  The chips + watchdog strip stay LIVE (always intraday) either way. */
  const [mode, setMode] = useState<"intraday" | "archive">("intraday");
  const [tick, setTick] = useState(0);
  const nowMs = useNowTick();

  useEffect(() => {
    const id = setInterval(() => setTick((t) => t + 1), REFRESH_MS);
    return () => clearInterval(id);
  }, []);

  // The LIVE feed (always intraday, trailing 24h) — the chips row and
  // the watchdog strip read it whatever the charts show.
  const live = useChartData(() => fetchComputerHealth("wsl", 24), [tick]);
  // The CHARTS' slice: the selected intraday window (up to the full 7d
  // retention), or the archive mode's daily aggregates (a fixed 366d
  // look-back server-side).
  const chart = useChartData(
    () => fetchComputerHealth("wsl", hours, undefined, mode),
    [hours, mode, tick],
  );
  const liveSamples = live.data?.samples ?? NO_SAMPLES;
  const latest = liveSamples.length > 0 ? liveSamples[liveSamples.length - 1] : null;
  const samples = chart.data?.samples ?? NO_SAMPLES;

  const pivot = useMemo(() => {
    const times: string[] = [];
    const usedGiB: Array<number | null> = [];
    const anonGiB: Array<number | null> = [];
    const cacheGiB: Array<number | null> = [];
    const shmemGiB: Array<number | null> = [];
    const swapGiB: Array<number | null> = [];
    const pct: Array<number | null> = [];
    const cpu: Array<number | null> = [];
    const iowait: Array<number | null> = [];
    const load1: Array<number | null> = [];
    const readMiBs: Array<number | null> = [];
    const writeMiBs: Array<number | null> = [];
    for (const s of samples) {
      times.push(s.sampledAt);
      usedGiB.push(
        s.memTotalBytes > 0 && s.memFreeBytes != null
          ? (s.memTotalBytes - s.memFreeBytes) / BYTES_PER_GIB
          : null,
      );
      anonGiB.push(toGiB(s.memAnonBytes));
      cacheGiB.push(toGiB(s.memCachedBytes));
      shmemGiB.push(toGiB(s.memShmemBytes));
      swapGiB.push(
        s.swapTotalBytes != null && s.swapFreeBytes != null
          ? (s.swapTotalBytes - s.swapFreeBytes) / BYTES_PER_GIB
          : null,
      );
      pct.push(s.nonFreePct);
      cpu.push(s.cpuPct);
      iowait.push(s.cpuIowaitPct);
      load1.push(s.load1);
      readMiBs.push(s.diskReadBps == null ? null : s.diskReadBps / BYTES_PER_MIB);
      writeMiBs.push(s.diskWriteBps == null ? null : s.diskWriteBps / BYTES_PER_MIB);
    }
    return {
      times, usedGiB, anonGiB, cacheGiB, shmemGiB, swapGiB, pct,
      cpu, iowait, load1, readMiBs, writeMiBs,
    };
  }, [samples]);

  // The watchdog's OWN watermark config rides its status payload (the
  // resident never re-derives it) — fall back to the loop's defaults.
  const highPct = wdNum(latest?.watchdog ?? null, "high_pct") ?? 75;
  const lowPct = wdNum(latest?.watchdog ?? null, "low_pct") ?? 65;

  const memorySeries: TrendSeriesDef[] = [
    { name: "used", color: COLOR_USED, values: pivot.usedGiB, fmt: GIB },
    { name: "anon", color: COLOR_ANON, values: pivot.anonGiB, fmt: GIB },
    { name: "cache", color: COLOR_CACHE, values: pivot.cacheGiB, fmt: GIB },
    { name: "shmem", color: COLOR_SHMEM, values: pivot.shmemGiB, fmt: GIB },
    { name: "swap", color: COLOR_SWAP, values: pivot.swapGiB, fmt: GIB },
    {
      name: "used %", color: PALETTE_HI, values: pivot.pct, right: true,
      dashed: true, fmt: PCT1,
      markLines: [
        { label: "high", value: highPct, color: DOWN_COLOR },
        { label: "low", value: lowPct, color: UP_COLOR },
      ],
    },
  ];
  const cpuSeries: TrendSeriesDef[] = [
    { name: "cpu", color: COLOR_USED, values: pivot.cpu, fmt: PCT1 },
    { name: "iowait", color: COLOR_CACHE, values: pivot.iowait, fmt: PCT1 },
    { name: "load1", color: COLOR_ANON, values: pivot.load1, fmt: (v) => v.toFixed(2), right: false },
  ];
  const diskSeries: TrendSeriesDef[] = [
    { name: "read", color: COLOR_SHMEM, values: pivot.readMiBs, fmt: MIBS },
    { name: "write", color: COLOR_SWAP, values: pivot.writeMiBs, fmt: MIBS },
  ];

  const wd = latest?.watchdog ?? null;
  const wdChip = watchdogChipProps(latest?.watchdogStateLabel ?? null);
  const wdStatusAgeS = liveAge(
    typeof wd?.ts === "string" ? wd.ts : null,
    nowMs,
  );
  const wdLastError = typeof wd?.last_error === "string" && wd.last_error !== ""
    ? wd.last_error
    : null;

  const chip = (label: string, tip: string) => (
    <Tooltip title={tip} arrow>
      <Chip size="small" variant="outlined" label={label} />
    </Tooltip>
  );

  return (
    <>
      {(live.error != null || chart.error != null) && (
        <Alert severity="error" sx={{ mb: 1 }}>
          Failed to load computer health: {live.error ?? chart.error}
        </Alert>
      )}

      <Paper variant="outlined" sx={{ p: 2, mb: 1 }}>
        <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap", mb: 1 }}>
          <Typography variant="subtitle2">Host — {latest?.host ?? "wsl"}</Typography>
          <Box sx={{ flex: 1 }} />
          <TextField
            select
            size="small"
            label="window"
            value={mode === "archive" ? "archive" : String(hours)}
            onChange={(e) => {
              const v = e.target.value;
              if (v === "archive") {
                setMode("archive");
              } else {
                setMode("intraday");
                setHours(Number(v));
              }
            }}
            sx={{ minWidth: 110 }}
          >
            {WINDOW_OPTIONS.map((h) => (
              <MenuItem key={h} value={h}>{h >= 24 ? `${h / 24}d` : `${h}h`}</MenuItem>
            ))}
            <MenuItem value="archive">archive (daily)</MenuItem>
          </TextField>
        </Box>
        <Box sx={{ display: "flex", alignItems: "center", gap: 0.5, flexWrap: "wrap", mb: 1 }}>
          {latest == null ? (
            <Typography variant="body2" color="text.secondary">
              No samples yet — database.computer_monitor writes one row per ~60s pass.
            </Typography>
          ) : (
            <>
              {chip(
                `MEM ${fmtPct(latest.nonFreePct, 1)}`,
                "non-free = (total − free) / total — THE watermark axis the trigger acts on (fires the maintainer's cache-drop at 75%, rests 65%).",
              )}
              {chip(
                `cache ${fmtBytes(latest.memCachedBytes)}`,
                "Page cache — the ONLY pool the maintainer's cache drop returns to Windows (WSL's own autoMemoryReclaim never fires: its idle gate needs 2 quiet minutes and the fleet never idles that hard).",
              )}
              {chip(
                `RAM ${fmtBytes(latest.memTotalBytes - (latest.memFreeBytes ?? 0))} / ${fmtBytes(latest.memTotalBytes)}`,
                "Memory in use (total − free) at the latest sample.",
              )}
              {chip(
                `anon ${fmtBytes(latest.memAnonBytes)}`,
                "Process-private memory — the cache drop can NEVER touch this (swappiness=0); growth here is real demand.",
              )}
              {chip(
                `shmem ${fmtBytes(latest.memShmemBytes)}`,
                "Shared memory (PG shared buffers etc.) — never reclaimed.",
              )}
              {chip(
                `swap ${fmtBytes((latest.swapTotalBytes ?? 0) - (latest.swapFreeBytes ?? 0))} / ${fmtBytes(latest.swapTotalBytes)}`,
                "Swap in use / total.",
              )}
              {chip(
                `CPU ${fmtPct(latest.cpuPct, 1)} · load ${latest.load1 ?? "—"} / ${latest.load5 ?? "—"}`,
                "Machine-wide CPU over the last pass interval + 1/5-minute load averages.",
              )}
              {chip(
                `disk / ${fmtBytes(latest.diskRootUsedBytes)} / ${fmtBytes(latest.diskRootTotalBytes)}`,
                "The VM's ext4 root (the distro VHD).",
              )}
              {chip(
                `E: ${fmtBytes(latest.diskEUsedBytes)} / ${fmtBytes(latest.diskETotalBytes)}`,
                "The repo drive (drvfs /mnt/e).",
              )}
            </>
          )}
        </Box>

        {/* The cache-watermark trigger's strip — its state rides every
            row (label-decoded cache_watchdog_state); its state machine,
            lifetime totals and the last fire's /cache-drop response ride
            the watchdog jsonb. */}
        <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap" }}>
          <Tooltip
            title={`Cache-watermark trigger (database.computer_monitor): at ≥ ${highPct}% memory use it POSTs /cache-drop to the maintainer — the fleet's action executor — whose root helper (/usr/local/bin/oxpicious-cache-drop.sh, a scoped sudoers NOPASSWD entry) reclaims clean page cache (cgroup memory.reclaim, swappiness=0) until use rests at ≤ ${lowPct}% — file cache only, anon/shmem never touched, no OOM risk.`}
            arrow
          >
            <Chip
              size="small"
              color={wdChip.color}
              variant={wdChip.color === "default" ? "outlined" : "filled"}
              label={`cache drop: ${wdChip.label}`}
            />
          </Tooltip>
          <Typography variant="body2" color="text.secondary">
            target {highPct}%→{lowPct}%
            {wdNum(wd, "requests_total") != null &&
              ` · fires ${wdNum(wd, "requests_total")}`}
            {wdNum(wd, "bytes_reclaimed_total") != null &&
              ` · reclaimed ${fmtBytes(wdNum(wd, "bytes_reclaimed_total"))}`}
            {(() => {
              const lr = wd?.last_result;
              const bytes = typeof lr === "object" && lr !== null
                ? (lr as Record<string, unknown>).bytes_reclaimed : null;
              return typeof bytes === "number" && bytes > 0
                ? ` · last fire ${fmtBytes(bytes)}`
                : null;
            })()}
            {wdStatusAgeS != null && ` · status ${fmtAge(wdStatusAgeS)} ago`}
          </Typography>
          {wdLastError != null && (
            <Typography variant="body2" color="error">{wdLastError}</Typography>
          )}
        </Box>
      </Paper>

      <ComputerTrendChart
        title="Memory — pools vs the watchdog watermark"
        subtitle={`${samples.length} ${mode === "archive" ? (samples.length === 1 ? "day" : "days") : "samples"}${chart.data?.truncated ? " (truncated)" : ""}`}
        times={pivot.times}
        series={memorySeries}
        leftAxisName="GiB"
        rightAxisName="%"
        loading={chart.loading}
        error={chart.error != null ? `Failed to load samples: ${chart.error}` : null}
        emptyText={mode === "archive"
          ? "No archive days yet — the maintainer's 03:30 pass rolls the intraday days"
          : "No samples in this window"}
      />
      <Box
        sx={{
          display: "grid",
          gridTemplateColumns: { xs: "1fr", md: "1fr 1fr" },
          gap: 1,
          mt: 1,
        }}
      >
        <ComputerTrendChart
          title="CPU & load"
          times={pivot.times}
          series={cpuSeries}
          leftAxisName="% / load"
          loading={chart.loading}
          error={chart.error != null ? `Failed to load samples: ${chart.error}` : null}
          emptyText="No samples in this window"
        />
        <ComputerTrendChart
          title="Disk throughput (whole VM)"
          times={pivot.times}
          series={diskSeries}
          leftAxisName="MiB/s"
          loading={chart.loading}
          error={chart.error != null ? `Failed to load samples: ${chart.error}` : null}
          emptyText="No samples in this window"
        />
      </Box>
    </>
  );
}
