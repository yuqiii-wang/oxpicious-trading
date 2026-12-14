-- SQL write action — monitor.non_daily_task_state REAP (one SET-based
-- statement over every service). Executed by server_cluster/monitor/
-- non_daily.py (NonDailyOps._reap_stale_runs — the start of every
-- evaluate pass): a chunked run still marked running whose service has
-- no live heartbeat (no row, a recorded stop, or a beat older than the
-- 240s staleness bound) is INTERRUPTED — the child died (crash, OOM)
-- or was preempted (the priority give-way stop). The next begin() (or
-- the next backfill spawn) resumes its ledger.
--
-- Params (asyncpg $n, in order):
--   $1 stale_after_s  DOUBLE PRECISION — the heartbeat staleness bound
--                         seconds (the 240s STALE_AFTER_S contract)
UPDATE monitor.non_daily_task_state t SET
    run_state    = 2::smallint,  -- non_daily_run_state interrupted
    run_updated_at = now(),
    updated_at   = now()
WHERE t.run_state = 1::smallint  -- running
  AND NOT EXISTS (
        SELECT 1
          FROM monitor.service_heartbeat h
         WHERE h.service = t.service
           AND h.stopped_at IS NULL
           AND h.beat_at >= now() - make_interval(secs => $1));
