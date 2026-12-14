-- Non-daily ops — the current per-task state rows
-- (monitor.non_daily_task_state), state decoded through the label
-- index, joined with the chunk-ledger aggregate
-- (monitor.non_daily_progress) that the chunk-progress engine writes:
-- the run_state header says whether a repair is running/interrupted,
-- the counts say how far it got. TWO LEVELS (2026-12-06): the top-level
-- chunks (parent_key IS NULL — the loop's resume units) and the data
-- units under them (parent_key set — one report period each for the
-- report crawls); ledger_finished answers "is it all finished?" —
-- every row of the service's ledger done — and is NULL for a service
-- that never ran through the engine (no rows). Serves
-- server_cluster/monitor/non_daily.py (NonDailyOps inventory + the
-- backfill's due scan) and the Monitor UI's progress bars; the capped
-- not-done sample lives in the sibling remaining.sql.
-- args: none
SELECT s.service, s.tier, s.state, l.label AS state_label,
       s.check_kind, s.missing_count, s.missing_detail, s.attempts,
       s.last_check_at, s.last_rerun_at, s.next_check_at, s.updated_at,
       s.run_state, rl.label AS run_state_label,
       s.run_started_at, s.run_updated_at, s.chunk_kind,
       p.chunks_total, p.chunks_done, p.chunks_running,
       p.chunks_failed, p.chunks_pending,
       u.units_total, u.units_done, u.units_running,
       u.units_failed, u.units_pending,
       f.ledger_finished
  FROM monitor.non_daily_task_state s
  LEFT JOIN static.label_dim l
         ON l.domain = 'non_daily_state' AND l.code = s.state
  LEFT JOIN static.label_dim rl
         ON rl.domain = 'non_daily_run_state' AND rl.code = s.run_state
  LEFT JOIN LATERAL (
         SELECT COUNT(*)::int                     AS chunks_total,
                COUNT(*) FILTER (WHERE c.state = 2)::int AS chunks_done,
                COUNT(*) FILTER (WHERE c.state = 1)::int AS chunks_running,
                COUNT(*) FILTER (WHERE c.state = 3)::int AS chunks_failed,
                COUNT(*) FILTER (WHERE c.state = 0)::int AS chunks_pending
           FROM monitor.non_daily_progress c
          WHERE c.service = s.service AND c.parent_key IS NULL
       ) p ON TRUE
  LEFT JOIN LATERAL (
         -- state codes: static.label_dim 'non_daily_chunk_state'
         -- (0 pending | 1 running | 2 done | 3 failed)
         SELECT COUNT(*)::int                     AS units_total,
                COUNT(*) FILTER (WHERE c.state = 2)::int AS units_done,
                COUNT(*) FILTER (WHERE c.state = 1)::int AS units_running,
                COUNT(*) FILTER (WHERE c.state = 3)::int AS units_failed,
                COUNT(*) FILTER (WHERE c.state = 0)::int AS units_pending
           FROM monitor.non_daily_progress c
          WHERE c.service = s.service AND c.parent_key IS NOT NULL
       ) u ON TRUE
  LEFT JOIN LATERAL (
         -- bool_and over no rows is NULL: never ran through the engine
         SELECT bool_and(c.state = 2) AS ledger_finished
           FROM monitor.non_daily_progress c
          WHERE c.service = s.service
       ) f ON TRUE
 ORDER BY s.tier, s.service
