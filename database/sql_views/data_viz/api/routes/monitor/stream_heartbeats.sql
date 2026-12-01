-- Service Monitor — every heartbeat row (resident always-on services AND
-- batch pipelines): last-run state with beat age in seconds, stop record,
-- live parallelism, AND the child-REPORTED progress (2026-11-21 control
-- unification Phase 4): the phase machine + run state, smallint label
-- codes decoded through the index (static.label_dim scalar subquery on
-- (domain, code) — never a CASE; NULL = the service never reported).
-- The derived (missing-set oracle) progress is NOT here: it is computed
-- from the data tables at the OWNING servers and reaches the UI through
-- the fleet fold (GET /api/monitor/fleet).
-- PLUS the resource footprint (2026-11-27 resource monitor): the row's
-- LAST self-sampled cpu_pct / rss_bytes / vram_bytes (written by the
-- beat — _common/service_metrics.py) and the life's PEAKS, a LATERAL
-- max() over the life's rows in monitor.service_resource_audit (service
-- + pid since started_at: run-to-date while the row runs, the last
-- run's once it stopped) — over each beat window's HIGH-WATER MARK
-- (rss_peak_bytes / vram_peak_bytes, sampled every 5s in memory;
-- coalesced to the at-beat reading for rows written before the peak
-- columns existed). Byte columns cast to float8 — node-postgres returns
-- bigint as text. The host-level snapshot is its own view
-- (host_resource.sql).
-- Serves GET /api/monitor/stream.
-- args: none
SELECT h.service, h.pid, h.started_at, h.beat_at,
              EXTRACT(EPOCH FROM (now() - h.beat_at))::int AS beat_age_s,
              h.scope, h.sub_scope, h.stop_reason, h.is_normal_exit,
              h.stopped_at, h.live_parallel,
              h.progress_phase, h.progress_state, h.progress_at,
              EXTRACT(EPOCH FROM (now() - h.progress_at))::int
                AS progress_age_s,
              (SELECT d.label FROM static.label_dim d
                WHERE d.domain = 'progress_phase'
                  AND d.code = h.progress_phase) AS progress_phase_label,
              (SELECT d.label FROM static.label_dim d
                WHERE d.domain = 'progress_state'
                  AND d.code = h.progress_state) AS progress_state_label,
              h.cpu_pct,
              h.rss_bytes::float8  AS rss_bytes,
              h.vram_bytes::float8 AS vram_bytes,
              pk.peak_cpu_pct,
              pk.peak_rss_bytes,
              pk.peak_vram_bytes
       FROM monitor.service_heartbeat h
       LEFT JOIN LATERAL (
           SELECT max(s.cpu_pct)                                  AS peak_cpu_pct,
                  max(coalesce(s.rss_peak_bytes, s.rss_bytes))::float8 AS peak_rss_bytes,
                  max(coalesce(s.vram_peak_bytes, s.vram_bytes))::float8 AS peak_vram_bytes
             FROM monitor.service_resource_audit s
            WHERE s.service = h.service
              AND s.pid = h.pid
              AND s.sampled_at >= h.started_at
       ) pk ON true
       ORDER BY h.service
