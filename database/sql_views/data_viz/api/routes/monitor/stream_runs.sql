-- Service Monitor — run audit history of ONE pipeline process
-- (monitor.service_audit, newest first, per-service limit) PLUS each
-- run's resource PEAKS (2026-11-27 resource monitor): a LATERAL max()
-- over the life's rows in monitor.service_resource_audit (service + pid
-- between the life's started_at and ended_at — samples only exist for
-- runs after the resource monitor landed; all NULL before), over each
-- beat window's HIGH-WATER MARK (rss_peak_bytes / vram_peak_bytes,
-- coalesced to the at-beat reading for rows written before the peak
-- columns existed). The LIMIT applies inside the subquery so the
-- lateral runs for the listed lives only. Byte columns cast to float8 —
-- node-postgres returns bigint as text.
-- Backs the pipeline table's expandable run-history rows.
-- Serves GET /api/monitor/stream/runs.
-- args:
--   service: value text — the dotted module path of the pipeline service
--   limit: value int — max rows (clamped 1-100 at the route)
SELECT a.id, a.service, a.scope, a.sub_scope, a.pid, a.started_at, a.ended_at,
              a.exit_reason, a.is_normal_exit,
              pk.peak_cpu_pct, pk.peak_rss_bytes, pk.peak_vram_bytes
  FROM (
      SELECT id, service, scope, sub_scope, pid, started_at, ended_at,
             exit_reason, is_normal_exit
        FROM monitor.service_audit
       WHERE service = {{service}}
       ORDER BY started_at DESC
       LIMIT {{limit}}
  ) a
  LEFT JOIN LATERAL (
      SELECT max(s.cpu_pct)                                      AS peak_cpu_pct,
             max(coalesce(s.rss_peak_bytes, s.rss_bytes))::float8 AS peak_rss_bytes,
             max(coalesce(s.vram_peak_bytes, s.vram_bytes))::float8 AS peak_vram_bytes
        FROM monitor.service_resource_audit s
       WHERE s.service = a.service
         AND s.pid = a.pid
         AND s.sampled_at >= a.started_at
         AND (a.ended_at IS NULL OR s.sampled_at <= a.ended_at)
  ) pk ON true
 ORDER BY a.started_at DESC
