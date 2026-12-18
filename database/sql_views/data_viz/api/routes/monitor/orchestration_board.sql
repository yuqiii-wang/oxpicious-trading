-- Service Monitor / Orchestration page — the arrangement board: every
-- orchestration-tier service's arrangement row
-- (monitor.orchestration_task_state, state decoded through the label
-- index) LEFT JOINed to its live heartbeat (the running section), its
-- non-daily completeness state (the queue's missing/attempts tooltip)
-- and a success-since-arranged flag (a due service that already exited
-- normally after the arrangement demotes to the no-need section). The
-- route classifies the three sections host-side.
-- The row's LAST SUCCESS and NEXT DUE are served LIVE (2026-12-09): the
-- arrangement row's last_success_at / due_at are the ARRANGE-TIME
-- snapshots (they only refresh at the next arrange pass), so a run that
-- landed after the last arrangement left the board showing a stale
-- "last run" and a stale "next due" against what the run trend (the
-- audit trail) shows. audit_last_success_at is the audit trail's newest
-- normal-exit ended_at; the route recomputes the calendar boundary after
-- it (the arranger's rule, TS mirror) into the wire's dueAt.
-- Each row also carries the service's p95 run duration (the duration 95%
-- of its last 20 completed normal-exit runs finished within — the run
-- history's outlier-robust "how long does it take" stat, NULL when the
-- service has no such run yet) and the LAST completed run's duration
-- (any exit — "how long did the most recent run take", NULL when the
-- service has no completed run on record) and the DATA PRE-CHECK reading behind the
-- verdict (basis decoded through the label index + the absent-session
-- count and lists — pc_ prefixed: the non-daily join carries its own
-- missing_count).
-- Serves GET /api/monitor/orchestration/board.
-- args: none
SELECT s.service, s.tier, s.step, s.freq, s.priority, s.state,
       l.label AS state_label, s.last_success_at, s.due_at,
       s.arranged_at, s.updated_at,
       s.basis, bl.label AS pc_basis_label, s.basis AS pc_basis_code,
       s.missing_count AS pc_missing_count,
       s.missing_detail AS pc_missing_detail,
       hb.pid, hb.started_at AS hb_started_at, hb.beat_at,
       GREATEST(0, extract(epoch FROM (now() - hb.beat_at)))::int
         AS beat_age_s,
       hb.progress_phase, hb.progress_state, hb.progress_payload,
       hb.progress_at,
       GREATEST(0, extract(epoch FROM (now() - hb.progress_at)))::int
         AS hb_progress_age_s,
       ppl.label AS hb_progress_phase_label,
       psl.label AS hb_progress_state_label,
       nd.state AS nd_state_code,
       ndl.label AS nd_state_label,
       nd.missing_count, nd.attempts, nd.next_check_at,
       nd.run_state AS nd_run_state_code,
       ndrl.label AS nd_run_state_label,
       nd.chunk_kind AS nd_chunk_kind,
       cp.chunks_total AS nd_chunks_total,
       cp.chunks_done AS nd_chunks_done,
       cp.chunks_failed AS nd_chunks_failed,
       cu.units_total AS nd_units_total,
       cu.units_done AS nd_units_done,
       cu.units_failed AS nd_units_failed,
       cf.ledger_finished AS nd_ledger_finished,
       rc.remaining AS nd_remaining_chunks,
       ru.remaining AS nd_remaining_units,
       dur.p95_run_s, dur.last_run_s, dur.audit_last_success_at,
       lf.last_failure_at,
       EXISTS (SELECT 1 FROM monitor.service_audit a
                WHERE a.service = s.service AND a.is_normal_exit
                  AND a.ended_at IS NOT NULL
                  AND a.ended_at > s.arranged_at) AS success_since_arranged
  FROM monitor.orchestration_task_state s
  LEFT JOIN LATERAL (
         -- the audit trail's newest NON-normal exit (the board's
         -- failed status: a task whose newest outcome is a failure
         -- stays in the to-run queue — the route classifies host-side)
         SELECT a.ended_at AS last_failure_at
           FROM monitor.service_audit a
          WHERE a.service = s.service AND a.is_normal_exit IS FALSE
            AND a.ended_at IS NOT NULL
          ORDER BY a.ended_at DESC
          LIMIT 1) lf ON TRUE
  LEFT JOIN LATERAL (
         SELECT percentile_cont(0.95) WITHIN GROUP (
                  ORDER BY extract(epoch FROM (r.ended_at - r.started_at)))
                  AS p95_run_s,
                 (SELECT extract(epoch FROM (r3.ended_at - r3.started_at))::float8
                    FROM monitor.service_audit r3
                   WHERE r3.service = s.service AND r3.ended_at IS NOT NULL
                   ORDER BY r3.started_at DESC
                   LIMIT 1) AS last_run_s,
                 (SELECT r4.ended_at
                    FROM monitor.service_audit r4
                   WHERE r4.service = s.service AND r4.is_normal_exit
                     AND r4.ended_at IS NOT NULL
                   ORDER BY r4.started_at DESC
                   LIMIT 1) AS audit_last_success_at
           FROM (SELECT r2.started_at, r2.ended_at
                   FROM monitor.service_audit r2
                  WHERE r2.service = s.service AND r2.is_normal_exit
                    AND r2.ended_at IS NOT NULL
                  ORDER BY r2.started_at DESC
                  LIMIT 20) r
       ) dur ON TRUE
  LEFT JOIN static.label_dim l
         ON l.domain = 'orchestration_plan_state' AND l.code = s.state
  LEFT JOIN static.label_dim bl
         ON bl.domain = 'orchestration_plan_basis' AND bl.code = s.basis
  LEFT JOIN monitor.service_heartbeat hb
         ON hb.service = s.service AND hb.stop_reason IS NULL
        AND hb.beat_at > now() - make_interval(secs => 240)
  -- The child-REPORTED progress (the Phase 4 up channel) decoded through
  -- the label index — the running row's live progress bar's data.
  LEFT JOIN static.label_dim ppl
         ON ppl.domain = 'progress_phase' AND ppl.code = hb.progress_phase
  LEFT JOIN static.label_dim psl
         ON psl.domain = 'progress_state' AND psl.code = hb.progress_state
  LEFT JOIN monitor.non_daily_task_state nd
         ON nd.service = s.service
  LEFT JOIN static.label_dim ndl
         ON ndl.domain = 'non_daily_state' AND ndl.code = nd.state
  LEFT JOIN static.label_dim ndrl
         ON ndrl.domain = 'non_daily_run_state' AND ndrl.code = nd.run_state
  -- The chunk ledger (2026-12-05) in its two levels (2026-12-06): the
  -- top-level chunks (parent_key IS NULL — the loop's resume units) and
  -- the data units under them (parent_key set — one report period each
  -- for the report crawls). State codes throughout are static.label_dim
  -- 'non_daily_chunk_state' (0 pending | 1 running | 2 done | 3 failed).
  LEFT JOIN LATERAL (
         SELECT COUNT(*)::int                            AS chunks_total,
                COUNT(*) FILTER (WHERE c.state = 2)::int AS chunks_done,
                COUNT(*) FILTER (WHERE c.state = 3)::int AS chunks_failed
           FROM monitor.non_daily_progress c
          WHERE c.service = s.service AND c.parent_key IS NULL
       ) cp ON TRUE
  LEFT JOIN LATERAL (
         SELECT COUNT(*)::int                            AS units_total,
                COUNT(*) FILTER (WHERE c.state = 2)::int AS units_done,
                COUNT(*) FILTER (WHERE c.state = 3)::int AS units_failed
           FROM monitor.non_daily_progress c
          WHERE c.service = s.service AND c.parent_key IS NOT NULL
       ) cu ON TRUE
  LEFT JOIN LATERAL (
         -- "is it all finished?": every ledger row (chunks and units)
         -- done. bool_and over no rows is NULL — the service never ran
         -- through the chunk engine.
         SELECT bool_and(c.state = 2) AS ledger_finished
           FROM monitor.non_daily_progress c
          WHERE c.service = s.service
       ) cf ON TRUE
  LEFT JOIN LATERAL (
         -- what remains, at the resume grain: the not-done chunks,
         -- failed first (then the running one, then pending), capped
         SELECT array_agg(k.chunk_key ORDER BY k.state DESC, k.chunk_key)
                    AS remaining
           FROM (SELECT c.chunk_key, c.state
                   FROM monitor.non_daily_progress c
                  WHERE c.service = s.service
                    AND c.parent_key IS NULL AND c.state <> 2
                  ORDER BY c.state DESC, c.chunk_key
                  LIMIT 25) k
       ) rc ON TRUE
  LEFT JOIN LATERAL (
         -- what remains at the data grain: the not-done units
         -- ('<parent>/<unit>'), failed first, capped
         SELECT array_agg(k.chunk_key ORDER BY k.state DESC, k.chunk_key)
                    AS remaining
           FROM (SELECT c.chunk_key, c.state
                   FROM monitor.non_daily_progress c
                  WHERE c.service = s.service
                    AND c.parent_key IS NOT NULL AND c.state <> 2
                  ORDER BY c.state DESC, c.chunk_key
                  LIMIT 25) k
       ) ru ON TRUE
 ORDER BY s.priority DESC, s.service
