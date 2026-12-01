-- Service Monitor — the HOST-LEVEL resource snapshot: the host
-- reporter's heartbeat row (its service name is passed in — the mirror
-- of _common/service_metrics.py HOST_REPORTER_SERVICE, the monitor area
-- server) — the beat (the snapshot's age) + the host_sample jsonb
-- ({mem_total_bytes, mem_avail_bytes, cpu_pct, load_avg, gpu_used_bytes,
-- gpu_total_bytes, gpu_util_pct, gpu_pids}) + the stop record (a
-- STOPPED reporter keeps a fresh beat_at but its snapshot is no longer
-- current — the route drops it). NULL host_sample = the reporter has
-- not beaten since the resource monitor landed.
-- Serves GET /api/monitor/stream (the response's `host` block + the
-- per-row gpuActive flag from gpu_pids).
-- args:
--   host_reporter: value text — the dotted service name of the host
--         reporter (_shared.ts HOST_REPORTER_SERVICE)
SELECT h.service, h.beat_at, h.stop_reason, h.host_sample
  FROM monitor.service_heartbeat h
 WHERE h.service = {{host_reporter}}::text
