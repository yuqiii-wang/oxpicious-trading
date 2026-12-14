-- SQL write action — monitor.non_daily_progress REAP (one SET-based
-- statement over every service). Executed by server_cluster/monitor/
-- non_daily.py (NonDailyOps._reap_stale_runs, right after reap_run.sql):
-- a RUNNING chunk belonging to a service whose run was just reaped to
-- interrupted falls back to PENDING, so the ledger shows the true
-- remaining set (the chunk the dead child was mid-way through is not
-- done — the resume re-runs it; the upserts are idempotent).
--
-- Params (asyncpg $n, in order):
--   none (every interrupted run's running chunks at once)
UPDATE monitor.non_daily_progress p SET
    state      = 0::smallint,  -- non_daily_chunk_state pending
    started_at = NULL,
    updated_at = now()
WHERE p.state = 1::smallint  -- running
  AND EXISTS (
        SELECT 1
          FROM monitor.non_daily_task_state t
         WHERE t.service = p.service
           AND t.run_state = 2::smallint);  -- non_daily_run_state interrupted
