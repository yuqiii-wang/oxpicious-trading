-- Maintainer job progress summary — the latest pass row (any exit) AND
-- the latest normal-exit pass row for a batch of maintainer audit
-- services in ONE query against monitor.service_audit (hitting
-- service_audit_service_recent_idx per service). Serves
-- server_cluster.maintainer.scheduler (the queue ticker's past-due
-- check + GET /jobs DB-backed last-run state).
-- args:
--   services: value text[] — the maintainer audit service names
--     (server_cluster.maintainer.<job>)
SELECT u.service,
       latest.started_at AS last_started_at,
       latest.ended_at AS last_ended_at,
       latest.is_normal_exit AS last_ok,
       latest.exit_reason AS last_exit_reason,
       last_ok.started_at AS last_ok_started_at
  FROM unnest({{services}}::text[]) AS u(service)
  LEFT JOIN LATERAL (
         SELECT a.started_at, a.ended_at, a.is_normal_exit, a.exit_reason
           FROM monitor.service_audit a
          WHERE a.service = u.service
          ORDER BY a.started_at DESC
          LIMIT 1
       ) latest ON TRUE
  LEFT JOIN LATERAL (
         SELECT a.started_at
           FROM monitor.service_audit a
          WHERE a.service = u.service AND a.is_normal_exit
          ORDER BY a.started_at DESC
          LIMIT 1
       ) last_ok ON TRUE
 ORDER BY u.service
