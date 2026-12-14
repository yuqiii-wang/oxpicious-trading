-- Nightly chain STAGE GATE — the services of ONE stage that are not yet
-- finished, by the Monitor UI's Orchestration board's own two active
-- sections: running (heartbeat-live — a fresh beat with no stop reason)
-- and queued (the to-run queue — arranged due, with no normal exit since
-- the arrangement). The universe is the UNION of the arrangement table's
-- rows and the heartbeat table's rows for the name pattern, so a build
-- started by hand (never arranged) counts while it runs and a queued
-- step nobody is running still counts.
-- The chain reads it before its first builds tier (pattern downloads.%),
-- before its first analysis tier (builds.%) and before its first
-- strategy tier (analysis.%): builds never start over a running or
-- queued download of the chain, analysis never over a running or queued
-- build, strategy never over analysis. The view is the board's plain
-- name match; the downloads gate narrows what it holds on in Python
-- (StageGate._judges: the DAILY tier's services only — the non-daily
-- download tiers, the archive backfills and the always-live stream
-- residents are not part of the rule and never hold the builds).
-- Serves server_cluster/maintainer/pipeline.py (StageGate).
-- args:
--   prefix: value text — the stage's service-name prefix
--           (downloads. | builds. | analysis.)
--   due_code: value int — the label_dim orchestration_plan_state code for due
--   beat_window_s: value float — a heartbeat beat younger than this is live
WITH stage_services AS (
    SELECT service FROM monitor.orchestration_task_state
     WHERE service LIKE {{prefix}}::text || '%'
    UNION
    SELECT service FROM monitor.service_heartbeat
     WHERE service LIKE {{prefix}}::text || '%'
),
open_gate AS (
    SELECT s.service,
           (hb.pid IS NOT NULL) AS running,
           (ts.state = {{due_code}}::smallint
            AND NOT EXISTS (
                SELECT 1 FROM monitor.service_audit a
                 WHERE a.service = s.service
                   AND a.is_normal_exit
                   AND a.ended_at IS NOT NULL
                   AND a.ended_at > ts.arranged_at)) AS queued
      FROM stage_services s
      LEFT JOIN monitor.orchestration_task_state ts
             ON ts.service = s.service
      LEFT JOIN monitor.service_heartbeat hb
             ON hb.service = s.service
            AND hb.stop_reason IS NULL
            AND hb.beat_at > now()
                - make_interval(secs => {{beat_window_s}}::float8)
)
SELECT service, running, queued
  FROM open_gate
 WHERE running OR queued
 ORDER BY service
