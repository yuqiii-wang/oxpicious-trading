-- Service Monitor — every heartbeat row (resident always-on services AND
-- batch pipelines): last-run state with beat age in seconds, stop record,
-- live parallelism, AND the child-REPORTED progress (2026-11-21 control
-- unification Phase 4): the phase machine + run state, smallint label
-- codes decoded through the index (static.label_dim scalar subquery on
-- (domain, code) — never a CASE; NULL = the service never reported).
-- The derived (missing-set oracle) progress is NOT here: it is computed
-- from the data tables at the OWNING servers and reaches the UI through
-- the fleet fold (GET /api/monitor/fleet).
-- PLUS the chunk-progress repair header (2026-12-05): the service's
-- chunked-run header from monitor.non_daily_task_state (run_state
-- decoded through the index) with its monitor.non_daily_progress
-- ledger aggregate — the progress-bar columns the Pipeline-processes
-- row renders for a running/interrupted repair (0/NULL rows = the
-- service never ran through the chunk engine). Two levels
-- (2026-12-06): the aggregate splits the top-level CHUNKS
-- (parent_key IS NULL — the loop's resume units) from the data UNITS
-- under them (parent_key set — one report period each for the report
-- crawls), plus ledger_finished ("is it all finished?": every row
-- done; NULL = never chunked) and the capped remaining samples (the
-- not-done chunks / units, failed first).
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
              nd.run_state AS chunk_run_state,
              (SELECT d.label FROM static.label_dim d
                WHERE d.domain = 'non_daily_run_state'
                  AND d.code = nd.run_state) AS chunk_run_state_label,
              nd.chunk_kind, nd.run_started_at AS chunk_started_at,
              nd.run_updated_at AS chunk_updated_at,
              cp.chunks_total, cp.chunks_done, cp.chunks_failed,
              cu.units_total, cu.units_done, cu.units_failed,
              cf.ledger_finished,
              rc.remaining AS remaining_chunks,
              ru.remaining AS remaining_units,
              h.cpu_pct,
              h.rss_bytes::float8  AS rss_bytes,
              h.vram_bytes::float8 AS vram_bytes,
              pk.peak_cpu_pct,
              pk.peak_rss_bytes,
              pk.peak_vram_bytes
       FROM monitor.service_heartbeat h
       LEFT JOIN monitor.non_daily_task_state nd
              ON nd.service = h.service
       LEFT JOIN LATERAL (
           -- the top-level chunks only (a unit row would double the total)
           SELECT COUNT(*)::int                             AS chunks_total,
                  COUNT(*) FILTER (WHERE c.state = 2)::int  AS chunks_done,
                  COUNT(*) FILTER (WHERE c.state = 3)::int  AS chunks_failed
             FROM monitor.non_daily_progress c
            WHERE c.service = h.service AND c.parent_key IS NULL
       ) cp ON true
       LEFT JOIN LATERAL (
           SELECT COUNT(*)::int                             AS units_total,
                  COUNT(*) FILTER (WHERE c.state = 2)::int  AS units_done,
                  COUNT(*) FILTER (WHERE c.state = 3)::int  AS units_failed
             FROM monitor.non_daily_progress c
            WHERE c.service = h.service AND c.parent_key IS NOT NULL
       ) cu ON true
       LEFT JOIN LATERAL (
           -- "is it all finished?": every ledger row (chunks and units)
           -- done. bool_and over no rows is NULL — the service never ran
           -- through the chunk engine.
           SELECT bool_and(c.state = 2) AS ledger_finished
             FROM monitor.non_daily_progress c
            WHERE c.service = h.service
       ) cf ON true
       LEFT JOIN LATERAL (
           -- what remains, at the resume grain: the not-done chunks,
           -- failed first (then the running one, then pending), capped
           SELECT array_agg(k.chunk_key ORDER BY k.state DESC, k.chunk_key)
                      AS remaining
             FROM (SELECT c.chunk_key, c.state
                     FROM monitor.non_daily_progress c
                    WHERE c.service = h.service
                      AND c.parent_key IS NULL AND c.state <> 2
                    ORDER BY c.state DESC, c.chunk_key
                    LIMIT 25) k
       ) rc ON true
       LEFT JOIN LATERAL (
           -- what remains at the data grain: the not-done units
           -- ('<parent>/<unit>'), failed first, capped
           SELECT array_agg(k.chunk_key ORDER BY k.state DESC, k.chunk_key)
                      AS remaining
             FROM (SELECT c.chunk_key, c.state
                     FROM monitor.non_daily_progress c
                    WHERE c.service = h.service
                      AND c.parent_key IS NOT NULL AND c.state <> 2
                    ORDER BY c.state DESC, c.chunk_key
                    LIMIT 25) k
       ) ru ON true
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
