-- Non-daily ops — what REMAINS in each task's chunk ledger
-- (monitor.non_daily_progress): every top-level chunk and every data
-- unit that is NOT done, per service — failed rows first, then the
-- running one, then the pending ones — each level capped by the sample
-- arg (a once archive can hold thousands of pending rows; this is the
-- eyeball sample, the exact counts are on task_state.sql). The rows
-- behind "what is done, what remaining there are": a killed crawl shows
-- exactly which codes were never probed and which reports still owe.
-- Serves server_cluster/monitor/non_daily.py (NonDailyOps inventory).
-- args:
--   sample: value int — rows per service per level (top-level chunks
--     and units are capped separately)
SELECT s.service, c.chunk_key, c.parent_key, c.state, c.error,
       c.updated_at
  FROM monitor.non_daily_task_state s
  JOIN LATERAL (
         -- top-level chunk: state codes are static.label_dim
         -- 'non_daily_chunk_state' (0 pending | 1 running | 2 done |
         -- 3 failed); state DESC lists failed, then running, then pending
         SELECT p.chunk_key, p.parent_key, p.state, p.error, p.updated_at
           FROM monitor.non_daily_progress p
          WHERE p.service = s.service
            AND p.parent_key IS NULL
            AND p.state <> 2
          ORDER BY p.state DESC, p.chunk_key
          LIMIT {{sample}}::int
       ) c ON TRUE
UNION ALL
SELECT s.service, u.chunk_key, u.parent_key, u.state, u.error,
       u.updated_at
  FROM monitor.non_daily_task_state s
  JOIN LATERAL (
         -- data unit (chunk_key '<parent>/<unit>'); same ordering
         SELECT p.chunk_key, p.parent_key, p.state, p.error, p.updated_at
           FROM monitor.non_daily_progress p
          WHERE p.service = s.service
            AND p.parent_key IS NOT NULL
            AND p.state <> 2
          ORDER BY p.state DESC, p.chunk_key
          LIMIT {{sample}}::int
       ) u ON TRUE
