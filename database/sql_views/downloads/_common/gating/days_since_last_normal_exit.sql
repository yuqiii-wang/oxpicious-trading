-- Scheduled-run cadence gate clock — calendar days since ONE service's
-- last NORMAL exit (monitor.service_audit). Serves
-- downloads/_common/gating.py (days_since_last_normal_exit — the weekly
-- PE sweeps' in-task gate: downloads.index.csindex.pe,
-- downloads.stock.sse.pe). The current run's still-open audit row is
-- excluded by the ended_at filter, so a gate reading taken at a run's
-- start never sees its own row. A source-THROTTLED run (exit_reason
-- 'source throttled: ...') and a start the throttle backoff held
-- ('throttle backoff: ...') are recorded non-normal, so neither ever
-- advances this clock. No row yet = the service never ran normally
-- (NULL days_idle — the gate proceeds by design).
-- args:
--   service: value text — the download service's dotted name
SELECT EXTRACT(epoch FROM (now() - MAX(ended_at))) / 86400.0 AS days_idle
  FROM monitor.service_audit
 WHERE service = {{service}}::text
   AND is_normal_exit
   AND ended_at IS NOT NULL
