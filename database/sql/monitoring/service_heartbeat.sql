-- ============================================================================
--  Service heartbeat — current-state liveness rows for EVERY service process.
--
--  One row per service, keyed by its unique service name (the dotted
--  module path). The always-on stream pollers + the watchdog beat as
--  managed services (restart supervision); every OTHER process — batch
--  builds / downloads / analyses / strategy / live / llm runs — registers
--  from DataPipeline.execute() or autoregister() (_common/
--  service_heartbeat.py), so its row shows the LAST RUN (live beat while
--  running; stop_reason / stopped_at between runs). Each registered
--  process runs a daemon thread that upserts its row every 60s regardless
--  of what the main loop is doing. A MISSING or STALE beat_at — never a
--  data gap — is the liveness signal: pollers legitimately sleep between
--  fetch windows, so beat freshness tracks process death/wedging, not
--  market hours. Per-run HISTORY (one row per process life, including the
--  watchdog restart trail) lives in monitor.service_audit; this table is
--  the overwritten CURRENT state.
--
--  Per-service concurrency CONFIG (max_parallel) is static JSON —
--  database/sql/monitoring/static/service_config/<dotted.service.path>.json
--  (tree-root default.json fallback, default cap 1) —
--  read at registration; the live instance counter (live_parallel) lives
--  on THIS overwritten CURRENT-state row — a CREATE-body column below
--  (migrated 2026-10-10 from the retired monitor.service_config).
--
--  Scope taxonomy: scope is the top-level pipeline area (downloads, builds,
--  analysis, strategy, live, database), sub_scope the level below it (e.g.
--  'stream' under downloads). Both are written by the process itself on
--  every beat so the audit trail is self-contained.
--
--  Stop tracking: stop_reason / is_normal_exit / stopped_at are NULL while
--  the process runs. A clean interpreter exit (Ctrl-C handled by the app,
--  --once completion) records is_normal_exit = true; SIGTERM, an unhandled
--  exception, a watchdog kill, or death WITHOUT any record (SIGKILL / OOM /
--  power loss — detected by the watchdog) records is_normal_exit = false.
--
--  Applied after 00_monitor_schema.sql. Idempotent.
-- ============================================================================

CREATE TABLE IF NOT EXISTS monitor.service_heartbeat (
    service        text        NOT NULL PRIMARY KEY,
    pid            integer     NOT NULL,
    started_at     timestamptz NOT NULL,
    beat_at        timestamptz NOT NULL DEFAULT now(),
    scope          text        NOT NULL DEFAULT 'unknown',
    sub_scope      text,
    stop_reason    text,
    is_normal_exit boolean,
    stopped_at     timestamptz,
    live_parallel  smallint    NOT NULL DEFAULT 0,
    code_fingerprint text,
    -- Phase 4 (2026-11-21 control unification): the child-REPORTED
    -- progress (the DB frontier answers "how far" server-side; these
    -- columns add what the DB cannot see — phase, pause state, the
    -- free-form payload). Written by the process at safe checkpoints
    -- (_common/service_heartbeat.py report_progress), NOT by every
    -- beat; NULL = the service never reported (the default).
    progress_phase   smallint,
    progress_state   smallint,
    progress_payload jsonb,
    progress_at      timestamptz,
    -- Resource monitor (2026-11-27): the process's LAST self-sampled
    -- footprint (CPU / RAM / VRAM), written by the same beat thread
    -- (_common/service_metrics.py) — NULL on a row last beaten by a
    -- pre-column process. host_sample is filled ONLY on the host
    -- reporter's row (service = server_cluster.monitor): the host-level
    -- snapshot (WSL RAM, machine CPU + load, device-wide GPU memory /
    -- utilization, the GPU's pid list). The stop write does NOT clear
    -- these columns, so a stopped batch row keeps its last run's last
    -- sample.
    cpu_pct      real,
    rss_bytes    bigint,
    vram_bytes   bigint,
    host_sample  jsonb
);

COMMENT ON TABLE monitor.service_heartbeat IS
    'Current-state liveness rows for every registered service process: '
    'the always-on stream pollers + stream_watchdog (restart-supervised) '
    'AND every batch pipeline (last-run state; run history is in '
    'monitor.service_audit). Upserted every ~60s by a daemon thread '
    'inside each process. service is the process unique name (dotted '
    'module path). A stale beat_at means the process is dead or wedged — '
    'poll-loop data gaps are NOT reflected here by design (pollers '
    'legitimately sleep between fetch windows). Written by _common/'
    'service_heartbeat.py; read by database/stream_watchdog.py, '
    'database/monitoring.py --streams and data_viz/api/routes/monitor.ts.';

COMMENT ON COLUMN monitor.service_heartbeat.scope IS
    'Top-level pipeline area: downloads / builds / analysis / strategy / '
    'live / database. Written by the process itself on every beat; '
    '''unknown'' = pre-scope row awaiting its first scoped beat.';

COMMENT ON COLUMN monitor.service_heartbeat.sub_scope IS
    'Level below scope (e.g. ''stream'' under downloads).';

COMMENT ON COLUMN monitor.service_heartbeat.stop_reason IS
    'NULL while running; otherwise why the process stopped (clean exit, '
    'SIGTERM, unhandled exception, watchdog kill, or terminated without '
    'any exit record).';

COMMENT ON COLUMN monitor.service_heartbeat.is_normal_exit IS
    'NULL while running; true = clean interpreter exit, false = signal / '
    'crash / watchdog kill / death without exit record.';

COMMENT ON COLUMN monitor.service_heartbeat.stopped_at IS
    'When the stop was recorded (exit handler, or watchdog detection for '
    'unrecorded deaths).';

COMMENT ON COLUMN monitor.service_heartbeat.code_fingerprint IS
    'Content hash (md5) over the service''s *.py source roots, computed '
    'ONCE per process life at registration '
    '(_common/service_heartbeat.py source_fingerprint over '
    'FINGERPRINT_ROOTS) and re-written unchanged by every beat. The '
    'stream watchdog recomputes it from DISK per scan: a mismatch under '
    'a live, fresh beat is the STALE-PROCESS signal — the sources moved '
    'under a running process, which keeps executing its startup-time '
    'code until the watchdog restarts it (debounced one scan so '
    'mid-edit storms do not kill the service). NULL = pre-column row '
    '(not yet checkable); ''unknown'' = fingerprinting failed '
    '(fail-soft, never restarts on it).';

COMMENT ON COLUMN monitor.service_heartbeat.live_parallel IS
    'Instances currently believed alive: +1 on a registration that claims '
    'a slot past the max_parallel cap (the cap is static JSON config — '
    'database/sql/monitoring/static/service_config/), -1 (floor 0) on '
    'a recorded exit, RESET from host pid+cmdline liveness by the '
    'heartbeat watchdog when a process is detected down without an exit '
    'record. Migrated 2026-10-10 from monitor.service_config.';

COMMENT ON COLUMN monitor.service_heartbeat.progress_phase IS
    'The child-reported work phase at its last safe checkpoint '
    '(_common/service_heartbeat.py report_progress; control unification '
    'plan Phase 4, 2026-11-21): smallint label code, domain '
    'progress_phase in static.label_dim (0 downloading | 1 reading | '
    '2 writing) — the three-phase machine per run. NULL = never '
    'reported (the default; derived progress lives in the data tables '
    'and is computed server-side by the process-detail endpoint).';

COMMENT ON COLUMN monitor.service_heartbeat.progress_state IS
    'The child-reported run state at its last safe checkpoint: smallint '
    'label code, domain progress_state in static.label_dim (0 running | '
    '1 pausing | 2 paused | 3 done). A FRESH beat with paused proves a '
    'DELIBERATE pause, not a wedged runtime — the hung detector reads '
    'it as the legal state it is (gap 8 of the plan''s register). NULL '
    '= never reported.';

COMMENT ON COLUMN monitor.service_heartbeat.progress_payload IS
    'The child-reported free-form progress payload at its last safe '
    'checkpoint (rows/pages fetched, frontier, chunks_done/chunks_total, '
    'missing-set size — what the DB cannot see about the in-flight '
    'buffers). jsonb; NULL = never reported.';

COMMENT ON COLUMN monitor.service_heartbeat.progress_at IS
    'When the progress columns were last written (throttled at the '
    'checkpoint sites; phase changes post immediately). A running child '
    'whose progress_at goes stale while beats stay fresh trips the '
    'progress-staleness caution BEFORE the 30-min hung kill (gap 5).';

-- Resource monitor (2026-11-27) — the four columns below are written by
-- _common/service_metrics.py on every beat; the per-sample HISTORY and
-- the per-run peaks live in monitor.service_resource_audit.

COMMENT ON COLUMN monitor.service_heartbeat.cpu_pct IS
    'Process CPU over the beat window (~60s) as a percent of the WHOLE '
    'machine (0-100: 100 = every logical core busy); the process itself '
    'only — children are their own registered services. The first beat '
    'of a life carries its since-start average. NULL = no sample '
    '(pre-column process / psutil unavailable).';

COMMENT ON COLUMN monitor.service_heartbeat.rss_bytes IS
    'Resident set size of the process itself (psutil memory_info().rss — '
    'pinned / CPU-offloaded model memory included, children excluded). '
    'History + per-run peaks: monitor.service_resource_audit.';

COMMENT ON COLUMN monitor.service_heartbeat.vram_bytes IS
    'Allocator-REPORTED device memory held by the process: torch '
    'reserved + RMM tracked (cudf / cudf.pandas) + CuPy pool. The ONLY '
    'per-process VRAM source on WSL (nvidia-smi / NVML report N/A per '
    'process there). NULL = no GPU allocator module loaded; excludes the '
    'fixed CUDA-context baseline (~1.5 GiB) that no allocator counts.';

COMMENT ON COLUMN monitor.service_heartbeat.host_sample IS
    'Host-level snapshot, filled ONLY on the host reporter''s row '
    '(service = server_cluster.monitor) — {mem_total_bytes, '
    'mem_avail_bytes, cpu_pct, load_avg, gpu_used_bytes, gpu_total_bytes, '
    'gpu_util_pct, gpu_pids}: the WSL VM memory, the machine-wide CPU '
    'over the beat window, the load averages, and the device-wide GPU '
    'memory / utilization plus the pids holding GPU memory (nvidia-smi, '
    'once per minute for the whole fleet). NULL on every other row.';
