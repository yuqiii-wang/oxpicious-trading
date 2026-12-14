-- Proactive queue driver — the pipeline tasks currently live (a
-- heartbeat row with no stop record and a beat inside the staleness
-- window — the parallel guard's liveness rule). Residents are filtered
-- host-side via the service_config is_resident flag (the arranger's
-- rule: an always-live service is not a "task").
-- Serves server_cluster/maintainer/queue_drive.py (ProactiveQueueDriveJob
-- — the idle-enough gate: bring queued downloads to run only while the
-- live task count stays at/below its limit).
-- args:
--   stale_after_s: value int — beat staleness window in seconds
SELECT service FROM monitor.service_heartbeat
 WHERE stop_reason IS NULL
   AND beat_at > now() - make_interval(secs => {{stale_after_s}})
