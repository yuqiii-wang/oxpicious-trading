-- Throttle-backoff ledger — ONE service's latest finished run beside its
-- latest source-THROTTLED run (monitor.service_audit rows whose
-- exit_reason carries the throttle marker). Serves
-- _common/throttle_backoff.py (ThrottleBackoff.read — the T+1 backoff
-- every start of a PE service passes: a run that ended throttled on
-- China date T holds the service's next start until T+1; read by the
-- services' own in-module gates via downloads/_common/gating.py and by
-- the maintainer's Saturday tier job for the T+1 re-drive). The ledger
-- is the audit trail itself — whichever surface fires the next start
-- (the nightly chain, the weekend tier job, the non-daily backfill, a
-- manual run) reads the same rows. throttled_* are NULL when the
-- service never had a throttled run; the current run's still-open row
-- is excluded by the ended_at filter. A run AFTER the throttled one
-- (latest_id differs from throttled_id) means the T+1 retry already
-- happened.
-- args:
--   service: value text — the download service's dotted name
--   throttle_prefix: value text — the exit_reason prefix that marks a
--                    throttled run ('source throttled')
WITH runs AS (
    SELECT id, ended_at, exit_reason
      FROM monitor.service_audit
     WHERE service = {{service}}::text
       AND ended_at IS NOT NULL
)
SELECT latest.id            AS latest_id,
       thr.id               AS throttled_id,
       thr.ended_at         AS throttled_ended_at,
       thr.exit_reason      AS throttled_reason
  FROM (SELECT * FROM runs
         ORDER BY ended_at DESC, id DESC LIMIT 1) latest
  LEFT JOIN (SELECT * FROM runs
              WHERE exit_reason LIKE {{throttle_prefix}}::text || '%'
              ORDER BY ended_at DESC, id DESC LIMIT 1) thr
    ON TRUE
