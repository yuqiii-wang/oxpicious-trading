/**
 * ServiceResourceTrend — the MONITOR-SCOPE shared per-service resource
 * trend: the service's self-sampled CPU / RAM / VRAM curve
 * (ServiceResourceTrendChart over GET /api/monitor/stream/resources — one
 * point per heartbeat beat, the 2026-11-27 resource monitor). The service
 * comes from the caller — an expanded Service Monitor row — so both rows
 * expand into it identically: a resident's trailing window (`hours`,
 * default 24), or with `since` an explicit window start (a stopped
 * pipeline's last run, which may sit further back than any trailing
 * window). Self-fetching on mount — a fresh curve on every expand, no
 * polling (the row's own cells carry the live figures between expands).
 */
import { useMemo } from "react";
import { useChartData } from "@/shared/charts/base-chart";
import {
  fetchServiceResources,
  type ResourceSample,
} from "@/lib/api-client/monitor";
import ServiceResourceTrendChart from "./ServiceResourceTrendChart";

/** Trailing window of the curve (hours) — a resident's last day. */
export const RESOURCE_HOURS = 24;

const NO_SAMPLES: ResourceSample[] = [];
const BYTES_PER_GIB = 2 ** 30;

/** The chart's index-aligned arrays — one entry per sample, oldest first. */
interface ResourcePivot {
  /** ISO `sampledAt` per sample — the time axis. */
  times: string[];
  /** Process CPU, % of the whole machine (null = the probe failed). */
  cpu: Array<number | null>;
  rssGiB: Array<number | null>;
  /** Allocator-reported device memory (null = no allocator module — a
   *  gap). */
  vramGiB: Array<number | null>;
  /** Device-wide GPU memory — null when no sample carries a host block
   *  (this service is not the host reporter). */
  gpuUsedGiB: Array<number | null> | null;
  /** The device's memory total (the reporter's latest non-null). */
  gpuTotalGiB: number | null;
  /** True once a sample carried a per-beat memory peak. */
  memoryIsPeak: boolean;
}

/** Bytes → GiB (null passes through — the chart's gaps). */
function toGiB(bytes: number | null): number | null {
  return bytes == null ? null : bytes / BYTES_PER_GIB;
}

/** Pivot the samples into the chart's arrays. Memory plots the per-beat
 *  PEAK wherever the sample carries one (`rssPeakBytes` — the high-water
 *  mark sampled every 5s in memory; a single 60s-end snapshot misses a
 *  short burst), else the beat's own figure. The host block rides ONLY on
 *  the host reporter's own samples, so the device line exists only there. */
function pivotSamples(samples: ResourceSample[]): ResourcePivot {
  const times: string[] = [];
  const cpu: Array<number | null> = [];
  const rssGiB: Array<number | null> = [];
  const vramGiB: Array<number | null> = [];
  const gpuUsedGiB: Array<number | null> = [];
  let gpuTotalGiB: number | null = null;
  let hasHost = false;
  let memoryIsPeak = false;
  for (const s of samples) {
    times.push(s.sampledAt);
    cpu.push(s.cpuPct);
    rssGiB.push(toGiB(s.rssPeakBytes ?? s.rssBytes));
    vramGiB.push(toGiB(s.vramPeakBytes ?? s.vramBytes));
    if (s.rssPeakBytes != null || s.vramPeakBytes != null) memoryIsPeak = true;
    if (s.host != null) {
      hasHost = true;
      gpuUsedGiB.push(toGiB(s.host.gpuUsedBytes));
      if (s.host.gpuTotalBytes != null) gpuTotalGiB = toGiB(s.host.gpuTotalBytes);
    } else {
      gpuUsedGiB.push(null);
    }
  }
  return {
    times,
    cpu,
    rssGiB,
    vramGiB,
    gpuUsedGiB: hasHost ? gpuUsedGiB : null,
    gpuTotalGiB,
    memoryIsPeak,
  };
}

export default function ServiceResourceTrend({
  service,
  hours = RESOURCE_HOURS,
  since,
}: {
  /** The service whose resource curve this shows (an expanded row's). */
  service: string;
  /** Trailing window in hours — unused once `since` is set. */
  hours?: number;
  /** An explicit window start (ISO) — a stopped pipeline's last run. */
  since?: string;
}) {
  const { data, loading, error } = useChartData(
    () => fetchServiceResources(service, hours, since),
    [service, hours, since],
  );
  const pivot = useMemo(
    () => pivotSamples(data?.samples ?? NO_SAMPLES),
    [data],
  );
  return (
    <ServiceResourceTrendChart
      service={service}
      times={pivot.times}
      cpu={pivot.cpu}
      rssGiB={pivot.rssGiB}
      vramGiB={pivot.vramGiB}
      gpuUsedGiB={pivot.gpuUsedGiB}
      gpuTotalGiB={pivot.gpuTotalGiB}
      memoryIsPeak={pivot.memoryIsPeak}
      loading={loading}
      freezeOnLoading
      error={error != null ? `Failed to load resource samples: ${error}` : null}
    />
  );
}
