-- ============================================================================
--  Non-daily task state — the completeness/backfill state of ONE non-daily
--  orchestration task (monthly / quarterly / semiannually / once tiers),
--  one row per service.
--
--  The non-daily tiers ride the nightly chain but their own cadence guards
--  make off-cadence runs no-ops (quarterly compositions refresh only at
--  quarter start, semiannual dividends at half-year boundaries), so a
--  FAILED cadence window leaves the task's related data missing for weeks
--  — the nightly self-heal cannot see it. The monitor area's NonDailyOps
--  (server_cluster/monitor/non_daily.py) evaluates each configured task
--  against the DAILY DATA IDENTITIES (the universe the daily pipelines say
--  exists: stats.index_identity / stats.etf_identity / stats.stock_identity
--  latest-date codes vs the task's loaded data) and upserts the verdict
--  here; the maintainer's Saturday backfill job (server_cluster/maintainer/
--  non_daily.py) re-runs missing tasks weekly until the data is loaded.
--
--  Re-run scheduling: next_check_at = the NEXT Saturday 05:00 Asia/Shanghai
--  when a check finds missing data, +7d after each re-run attempt ("if
--  still none, one week is the query interval, until all data is done
--  loaded" — no attempt cap); NULL when the check is complete.
--
--  state is a SMALLINT label code (the label-code contract, static.
--  label_dim + _common/labels.py + data_viz/api/services/infra/
--  label-codes.ts):
--    non_daily_state — 0 unknown (never checked) | 1 complete |
--                      2 missing | 3 check_failed
--    non_daily_run_state — 0 idle | 1 running | 2 interrupted |
--                          3 done | 4 failed (the chunked-run header)
--
--  The per-run trail is NOT here: every re-run is a real run-registry
--  child whose monitor.service_audit row (plus the task's own heartbeat)
--  already records started/ended/exit. This table is the CURRENT state
--  (upsert, not append) — attempts is just the consecutive-missing
--  backfill counter (reset by a passing check).
--
--  Chunked-run state (2026-12-05): since the chunk-progress engine
--  (_common/non_daily_progress.py) landed, this row ALSO carries the
--  run-level header of the task's chunked runs — run_state (idle /
--  running / interrupted / done / failed), the repair-set open/last-
--  write times and what a chunk key means (chunk_kind; the chunk rows
--  themselves live in monitor.non_daily_progress). The CHILD writes it
--  at ChunkProgress.begin/chunk boundaries/finish (a resumed run finds
--  run_state running|interrupted and reconciles the chunk ledger
--  instead of starting over); the monitor area's NonDailyOps.evaluate
--  REAPS a run_state=1 row whose service heartbeat is dead to
--  interrupted, and the backfill's due scan skips a still-running
--  repair instead of double-spawning it. A begin() on running |
--  interrupted | failed RESUMES (the ledger's done chunks skip);
--  idle | done start fresh. 0/NULL columns = the task has
--  never run through the chunked engine (pre-engine rows and pure
--  schedule-only tasks).
--
--  Check configs live in the git-reviewed static tree
--  database/sql/monitoring/static/non_daily_checks/<dotted.service>.json
--  (read-only like external_request_config — no UI write path).
--
--  Applied via monitoring/00_init.sql.
-- ============================================================================

CREATE TABLE IF NOT EXISTS monitor.non_daily_task_state (
    service        TEXT        NOT NULL,
    tier           TEXT        NOT NULL,
    state          SMALLINT    NOT NULL DEFAULT 0,  -- label code (static.label_dim 'non_daily_state'): 0=unknown 1=complete 2=missing 3=check_failed
    check_kind     TEXT,      -- db_universe_coverage | db_source_freshness | snapshot_fresh | months_present | NULL = no check configured (schedule-only monitoring)
    missing_count  INTEGER    NOT NULL DEFAULT 0,
    missing_detail JSONB,     -- sample of what is missing (codes / dates / files), capped by the checker
    attempts       INTEGER    NOT NULL DEFAULT 0,   -- consecutive-missing backfill re-runs driven off this row
    last_check_at  TIMESTAMPTZ,
    last_rerun_at  TIMESTAMPTZ,
    next_check_at  TIMESTAMPTZ,
    run_state      SMALLINT   NOT NULL DEFAULT 0,   -- label code (static.label_dim 'non_daily_run_state'): 0=idle 1=running 2=interrupted 3=done 4=failed
    run_started_at TIMESTAMPTZ,                     -- when the current chunk set was opened (kept across resumes)
    run_updated_at TIMESTAMPTZ,                     -- the last chunk-boundary write (the progress bar's freshness)
    chunk_kind     TEXT,                            -- what a non_daily_progress.chunk_key is: code | month | file | source | run | year | date | instrument
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT pk_non_daily_task_state PRIMARY KEY (service)
);

COMMENT ON TABLE  monitor.non_daily_task_state                IS 'Per-non-daily-task completeness + backfill state: the identity-grounded check verdict (complete / missing / check_failed), the missing sample, the weekend re-run attempt count and the next-check time (Saturday 05:00 China time while missing, +7d per attempt, NULL when complete), plus the chunked-run header (run_state / run_started_at / run_updated_at / chunk_kind) the chunk-progress engine and the reaper drive. Written by the monitor area NonDailyOps (POST /non-daily/evaluate, the Saturday backfill) and by each task''s own run through the _common.non_daily_progress engine; read by GET /api/monitor/non-daily (the Service Monitor Non-daily page) and the Monitor progress bars.';
COMMENT ON COLUMN monitor.non_daily_task_state.service       IS 'The task''s dotted python -m module path (the orchestration tier step''s script) — the key the check-config tree and the service_config tree hang off.';
COMMENT ON COLUMN monitor.non_daily_task_state.tier          IS 'The orchestration tier file stem the step belongs to (downloads_quarterly, builds_monthly, ...).';
COMMENT ON COLUMN monitor.non_daily_task_state.state         IS 'Completeness verdict — SMALLINT label code, domain ''non_daily_state'' (static.label_dim): 0 = unknown (never checked), 1 = complete (related data loaded vs the daily identities), 2 = missing (identity-grounded gaps found — the backfill''s charge), 3 = check_failed (the check itself errored; surfaced, never re-run blind).';
COMMENT ON COLUMN monitor.non_daily_task_state.check_kind    IS 'The configured check kind: db_universe_coverage (identity codes missing from the task''s target table), db_source_freshness (target table''s per-source last_updated age), snapshot_fresh (temps snapshot file age), months_present (expected month dirs on disk). NULL = no check configured — the task is schedule/last-run monitored only.';
COMMENT ON COLUMN monitor.non_daily_task_state.missing_count  IS 'How many identity codes / dates / months / files the check found missing (0 when complete).';
COMMENT ON COLUMN monitor.non_daily_task_state.missing_detail IS 'A capped JSON sample of the missing items ({codes: [...]} / {months: [...]} / {files: [...]} / {error: ...} for check_failed) — enough to eyeball the gap, never the full list.';
COMMENT ON COLUMN monitor.non_daily_task_state.attempts      IS 'Weekend backfill re-runs driven since the task went missing (reset to 0 by a passing check). No cap: weekly until the data is done loaded.';
COMMENT ON COLUMN monitor.non_daily_task_state.last_check_at  IS 'When NonDailyOps last evaluated this task.';
COMMENT ON COLUMN monitor.non_daily_task_state.last_rerun_at  IS 'When the backfill last submitted this task (module + tier args + rerun_args through the run registry).';
COMMENT ON COLUMN monitor.non_daily_task_state.next_check_at  IS 'The backfill''s due gate: while missing, the next Saturday 05:00 Asia/Shanghai (then +7d per attempt); NULL when complete / unknown — no re-run is due.';
COMMENT ON COLUMN monitor.non_daily_task_state.run_state      IS 'The chunked-run header — SMALLINT label code, domain ''non_daily_run_state'' (static.label_dim): 0 = idle (no chunked run recorded), 1 = running (a live child holds the repair set; the backfill''s due scan skips it), 2 = interrupted (the child died / was preempted — the reaper flips this when the heartbeat is dead; the next begin or re-run resumes the ledger), 3 = done (every chunk done), 4 = failed (the run ended with failed chunks).';
COMMENT ON COLUMN monitor.non_daily_task_state.run_started_at IS 'When the current chunk set was opened (ChunkProgress.begin on a fresh run; KEPT across resumes so the repair''s age stays visible).';
COMMENT ON COLUMN monitor.non_daily_task_state.run_updated_at IS 'The last chunk-boundary write (chunk started/done/failed) — the progress bar''s freshness signal; a stale value under run_state=1 means a wedged child.';
COMMENT ON COLUMN monitor.non_daily_task_state.chunk_kind     IS 'What a monitor.non_daily_progress.chunk_key means for this task''s current run: code | month | file | source | run (single-bulk-op) | year (one calendar year of an archive window) | date (one business day of it) | instrument (one market instrument series). NULL = never chunked.';

-- The backfill's due scan: missing rows whose next_check has arrived.
CREATE INDEX IF NOT EXISTS idx_non_daily_task_state_next_check
    ON monitor.non_daily_task_state (next_check_at)
    WHERE next_check_at IS NOT NULL;
