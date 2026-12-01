/**
 * ServiceResourceTrendChart — the PER-SERVICE resource curve: the
 * process's self-sampled CPU (left axis, % of the whole machine) against
 * its RAM / VRAM (right axis, GiB) over one window of heartbeat beats
 * (GET /api/monitor/stream/resources; the service comes from the caller —
 * an expanded row's expansion — never a picker), plus the device-wide GPU
 * memory line when this is the host reporter's own row. `times` and the
 * value arrays are index-aligned, computed by the parent
 * ServiceResourceTrend. With nothing on record yet the option is null and
 * the base chart shows its empty note.
 */
import { useMemo } from "react";
import {
  BaseChart,
  useChartThemeMode,
  type BaseChartProps,
} from "@/shared/charts/base-chart";
import { fmtDateTimeShanghai } from "@/shared/datetime";
import { buildServiceResourceTrendOption } from "./serviceResourceTrendOption";

interface Props extends BaseChartProps {
  /** The service the curve plots (echoed in the subtitle). */
  service: string;
  /** ISO sample stamps, oldest first — the time axis. */
  times: string[];
  /** Process CPU, % of the whole machine, per sample. */
  cpu: Array<number | null>;
  rssGiB: Array<number | null>;
  vramGiB: Array<number | null>;
  /** Device-wide GPU memory per sample — null when this service carries
   *  no host samples (not the reporter's row: no device line). */
  gpuUsedGiB: Array<number | null> | null;
  /** The device's memory total in GiB (the capacity reference). */
  gpuTotalGiB: number | null;
  /** The memory arrays plot per-beat peaks (the subtitle says so). */
  memoryIsPeak: boolean;
}

export default function ServiceResourceTrendChart({
  service,
  times,
  cpu,
  rssGiB,
  vramGiB,
  gpuUsedGiB,
  gpuTotalGiB,
  memoryIsPeak,
  ...base
}: Props) {
  const themeMode = useChartThemeMode();
  const option = useMemo(
    () =>
      times.length > 0
        ? buildServiceResourceTrendOption(
            times,
            cpu,
            rssGiB,
            vramGiB,
            gpuUsedGiB,
            gpuTotalGiB,
            themeMode,
          )
        : null,
    [times, cpu, rssGiB, vramGiB, gpuUsedGiB, gpuTotalGiB, themeMode],
  );
  const n = times.length;
  return (
    <BaseChart
      title="Resources"
      subtitle={`${service} · ${n.toLocaleString()} samples${
        n > 0
          ? ` · ${fmtDateTimeShanghai(times[0])} → ${fmtDateTimeShanghai(times[n - 1])}`
          : ""
      }${memoryIsPeak ? " · memory = per-beat peak" : ""}`}
      option={option}
      emptyText="No resource samples on record for this service yet — a sample lands with every heartbeat beat (~60s)"
      height={260}
      {...base}
    />
  );
}
