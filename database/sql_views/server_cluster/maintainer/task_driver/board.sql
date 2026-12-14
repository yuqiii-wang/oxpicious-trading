-- Task driver board — ONE row per task of a drive's universe, joined
-- the way the Monitor UI's Orchestration board joins its sections: the
-- service's arrangement row (monitor.orchestration_task_state — the
-- arranger's due / not_due verdict, the evidence behind it and the
-- QUEUE priority it is stored with: the service_config rank, plus the
-- repair bonus while the row is due on missing data), its last normal
-- exit (monitor.service_audit — "no success since the arrangement" is
-- the to-run queue's own test), its last NON-normal exit (the proactive
-- queue driver's failure backoff) and its live heartbeat
-- (monitor.service_heartbeat — a beat inside the window with no stop
-- reason). ``gap_scheduled`` is the arranger's gap memory: the row's
-- gap persisted through a clean run and the arranger cleared its due
-- status for the queue — the CHAIN passes still retry it (the nightly
-- and the 07:15 backfill are the systematic retry points), the queue
-- driver does not. A service with no arrangement row (a resident, a
-- task never arranged) still gets its row, with a NULL state.
-- Serves server_cluster/maintainer/task_driver.py (TaskDriver._read_board
-- — the nightly chain's task engine and the proactive queue driver read
-- the same board the Monitor UI shows) and GET /task-plan.
-- args:
--   services: value text[] — the drive's task universe
--   beat_window_s: value float — a heartbeat beat younger than this is live
SELECT w.service, s.state, s.basis, s.priority, s.arranged_at, s.due_at,
       ls.last_success, lf.last_failure,
       COALESCE((s.missing_detail -> 'gap' ->> 'scheduled')::boolean,
                false) AS gap_scheduled,
       (hb.service IS NOT NULL) AS live
  FROM unnest({{services}}::text[]) AS w(service)
  LEFT JOIN monitor.orchestration_task_state s
         ON s.service = w.service
  LEFT JOIN LATERAL (
      SELECT a.ended_at AS last_success
        FROM monitor.service_audit a
       WHERE a.service = w.service
         AND a.is_normal_exit
         AND a.ended_at IS NOT NULL
       ORDER BY a.started_at DESC
       LIMIT 1) ls ON true
  LEFT JOIN LATERAL (
      SELECT a.started_at AS last_failure
        FROM monitor.service_audit a
       WHERE a.service = w.service
         AND a.is_normal_exit IS FALSE
         AND a.ended_at IS NOT NULL
       ORDER BY a.started_at DESC
       LIMIT 1) lf ON true
  LEFT JOIN monitor.service_heartbeat hb
         ON hb.service = w.service
        AND hb.stop_reason IS NULL
        AND hb.beat_at > now()
            - make_interval(secs => {{beat_window_s}}::float8)
