-- ============================================================================
--  Non-daily progress — the CHUNK GRAIN of ONE non-daily task's chunked
--  run (one row per work item per service), the resume ledger that lets
--  a killed / preempted repair pick up where it stopped.
--
--  A non-daily populate/fix run (the first population of a table, a
--  backfill, a repair after a data bug — the runs the maintainer's
--  Saturday backfill and the manual Run buttons trigger) processes its
--  work as CHUNKS (the finest unit its loop already iterates: one code,
--  one month dir, one source report, one snapshot file — or the single
--  "run" chunk when the work is one bulk op). Before the run's work
--  loop the service calls the shared engine (_common/
--  non_daily_progress.py, ChunkProgress.begin) which RECONCILES this
--  table against the fresh plan: chunks already done STAY done (skipped
--  on resume), running chunks of a dead predecessor fall back to
--  pending, new items land pending, items no longer planned are
--  dropped. Each chunk boundary upserts one row here and feeds the
--  service_heartbeat progress payload (chunks_done / chunks_total), so
--  the Monitor's Pipeline-processes row shows a live progress bar and
--  an interrupted run shows exactly what remains.
--
--  Rows describe the service's CURRENT/LAST chunked run — they are kept
--  after completion (a 100% bar stays visible) until the next begin()
--  resets the set. The run-level state lives on the sibling
--  monitor.non_daily_task_state (run_state / run_started_at /
--  run_updated_at / chunk_kind — the run header); this table is its
--  item ledger. The per-run trail is NOT here: every run is a real
--  run-registry child whose monitor.service_audit row records
--  started/ended/exit.
--
--  TWO LEVELS (2026-12-06 — "is it all finished download?"): a row is
--  either a top-level CHUNK (parent_key NULL — the loop's work item,
--  the resume unit: one code, one month dir, …) or a data UNIT
--  (parent_key set — one data file completed INSIDE its parent's walk:
--  the report-crawl family records one report period per code). A unit
--  is DISCOVERED while its parent is walked, so the plan grows during
--  the run: its chunk_key is "<parent_key>/<unit>" (159915/2026Q2 —
--  unique under the (service, chunk_key) key), it is written pending
--  the moment the listing names it, and flips running / done / failed
--  at its own boundaries. A parent closes done ONLY when none of its
--  units failed, its walk was not cut and nothing is left open — so
--  "every row done" (ledger_finished) IS "everything the source listed
--  is on disk"; what remains is every row that is not done.
--
--  state is a SMALLINT label code (the label-code contract, static.
--  label_dim + _common/labels.py + data_viz/api/services/infra/
--  label-codes.ts):
--    non_daily_chunk_state — 0 pending | 1 running | 2 done | 3 failed
--
--  Applied via monitoring/00_init.sql.
-- ============================================================================

CREATE TABLE IF NOT EXISTS monitor.non_daily_progress (
    service    TEXT        NOT NULL,   -- the dotted python -m module (the task_state key)
    chunk_key  TEXT        NOT NULL,   -- the chunk identity: a code / YYYY-MM month / file name / source / 'run'
    state      SMALLINT    NOT NULL DEFAULT 0,  -- label code (static.label_dim 'non_daily_chunk_state'): 0=pending 1=running 2=done 3=failed
    attempts   INTEGER     NOT NULL DEFAULT 1,  -- how many run attempts have worked this chunk (a resumed run increments on pickup)
    started_at TIMESTAMPTZ,             -- when the chunk last left pending (this attempt's work start)
    ended_at   TIMESTAMPTZ,             -- when it reached done/failed
    error      TEXT,                    -- the failing attempt's error (cleared on a later success)
    parent_key TEXT,                    -- NULL = a top-level chunk; else the chunk a data UNIT belongs to
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT pk_non_daily_progress PRIMARY KEY (service, chunk_key)
);

COMMENT ON TABLE  monitor.non_daily_progress        IS 'Per-chunk progress of one non-daily task''s chunked run: the resume ledger a killed/preempted repair reads to skip already-finished items (written by the shared _common.non_daily_progress engine at every chunk boundary; run-level state on monitor.non_daily_task_state). Read by the monitor area''s NonDailyOps (reap + backfill gating) and the Monitor UI''s progress bars (the extended task_state / stream_heartbeats / orchestration_board views).';
COMMENT ON COLUMN monitor.non_daily_progress.service    IS 'The task''s dotted python -m module path — the monitor.non_daily_task_state key this chunk set belongs to (one live chunk set per service; the parallel guards keep one run at a time).';
COMMENT ON COLUMN monitor.non_daily_progress.chunk_key  IS 'The work item the run loops over, as TEXT: an index/stock code (chunk_kind code), a YYYY-MM month dir (month), a snapshot file name (file), a source/report name (source), the literal ''run'' for a single-bulk-op task, a calendar year YYYY of an archive window (year), a business day YYYYMMDD of it (date), or an instrument series stem (instrument). Meaning is given by the task_state row''s chunk_kind.';
COMMENT ON COLUMN monitor.non_daily_progress.state      IS 'Chunk state — SMALLINT label code, domain ''non_daily_chunk_state'' (static.label_dim): 0 = pending (to do), 1 = running (an in-flight attempt; a reaped/interrupted run''s running chunks fall back to 0 on the next begin), 2 = done (skipped by every later resume), 3 = failed (the last attempt errored — error carries why; the next resume retries it).';
COMMENT ON COLUMN monitor.non_daily_progress.attempts   IS 'How many run attempts have picked this chunk up (incremented on each begin that re-opens it). Chunk-level twin of the task_state attempts counter.';
COMMENT ON COLUMN monitor.non_daily_progress.error      IS 'The last failed attempt''s error text (type + message, capped by the engine). NULL while pending/running/done.';
COMMENT ON COLUMN monitor.non_daily_progress.parent_key IS 'NULL = a top-level chunk (the loop''s work item / resume unit). Set = the row is a data UNIT completed inside that parent chunk''s walk — one report period of a code for the report crawls — with chunk_key ''<parent_key>/<unit>'' (159915/2026Q2). Units are discovered while the parent is walked (the plan grows during the run); a parent closes done only when none of its units failed, its walk was not cut and nothing is left open.';

-- The monitor-area scans: reap dead runs' running chunks; the UI's per-service progress aggregate.
CREATE INDEX IF NOT EXISTS idx_non_daily_progress_service_state
    ON monitor.non_daily_progress (service, state);
-- The units of one parent (the walk's open-unit read and the resume reconcile).
CREATE INDEX IF NOT EXISTS idx_non_daily_progress_service_parent
    ON monitor.non_daily_progress (service, parent_key)
    WHERE parent_key IS NOT NULL;
