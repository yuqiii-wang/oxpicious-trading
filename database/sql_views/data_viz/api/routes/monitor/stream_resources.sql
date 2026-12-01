-- Service Monitor — the resource TREND of ONE service: its append-only
-- self-samples (monitor.service_resource_audit — cpu_pct / rss_bytes /
-- vram_bytes per beat, _common/service_metrics.py) over a window, oldest
-- first. The window is EITHER trailing (since = now - hours, the
-- default — a resident's last day) OR explicit (since — a stopped
-- pipeline's last run, which may sit further back than any trailing
-- window); the route clamps both. host_sample is non-NULL only on the
-- host reporter's own samples (the device-wide GPU line of its curve).
-- rss_peak_bytes / vram_peak_bytes are each beat window's HIGH-WATER
-- MARK (sampled every 5s in memory — NULL on rows written before the
-- peak columns existed, so a reader falls back to the at-beat figure).
-- Byte columns cast to float8 — node-postgres returns bigint as text.
-- Serves GET /api/monitor/stream/resources.
-- args:
--   service: value text — the dotted service name
--   since: value timestamptz — window start (inclusive)
--   limit: value int — max rows, newest kept (the route clamps 1-5000)
SELECT sampled_at, pid, cpu_pct,
              rss_bytes::float8       AS rss_bytes,
              vram_bytes::float8      AS vram_bytes,
              rss_peak_bytes::float8  AS rss_peak_bytes,
              vram_peak_bytes::float8 AS vram_peak_bytes,
              host_sample
  FROM (
      SELECT sampled_at, pid, cpu_pct, rss_bytes, vram_bytes,
             rss_peak_bytes, vram_peak_bytes, host_sample
        FROM monitor.service_resource_audit
       WHERE service = {{service}}::text
         AND sampled_at >= {{since}}::timestamptz
       ORDER BY sampled_at DESC
       LIMIT {{limit}}::int
  ) recent
 ORDER BY sampled_at
