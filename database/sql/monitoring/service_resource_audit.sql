-- ============================================================================
--  Service resource audit — append-only per-service resource samples.
--
--  One row per REGISTERED PROCESS LIFE per beat (~60s): the CPU / RAM /
--  VRAM footprint the process self-reports from inside (the current
--  state lives on monitor.service_heartbeat's cpu_pct / rss_bytes /
--  vram_bytes; this table is the history behind the Service Monitor's
--  per-service resource trend and the per-run peaks). Written by
--  _common/service_metrics.py on the same heartbeat-thread connection
--  as the beat.
--
--  WSL constraint this design comes from: per-process GPU memory is not
--  observable from OUTSIDE a process under WSL (nvidia-smi / NVML list
--  the compute apps by guest pid but report their memory as N/A, and
--  the in-context memGetInfo is VM-wide), so every number here is the
--  process's OWN report:
--    cpu_pct        — process CPU over the beat window, percent of the
--                     WHOLE machine (0-100), the process itself only;
--    rss_bytes      — resident set size of the process itself, AT the
--                     beat (a snapshot);
--    vram_bytes     — allocator-reported device memory (torch reserved +
--                     RMM tracked + CuPy pool) at the beat; NULL when
--                     the process loaded no GPU allocator module;
--    rss_peak_bytes / vram_peak_bytes — the HIGH-WATER MARK over the
--                     beat window: the sampler also reads memory on
--                     every 5s thread tick (in memory, no DB write), so
--                     a burst that comes and goes between two beats is
--                     still in the peak (a 60s snapshot alone missed an
--                     874K-row GPU frame held ~12s — 2026-11-27). NULL
--                     when nothing was read (no GPU allocator for
--                     vram_peak_bytes);
--    host_sample — the host-level snapshot (WSL RAM, machine CPU,
--                  device-wide GPU memory / utilization, GPU pids),
--                  filled ONLY on the host reporter's rows (service =
--                  server_cluster.monitor — one nvidia-smi call per
--                  beat for the whole fleet); NULL everywhere else.
--
--  Per-run peaks are an aggregate over a life's rows (service + pid
--  between the service_audit life's started_at / ended_at, over the
--  *_peak_bytes columns) — never a second writer: the read views
--  compute them with a LATERAL max().
--
--  Retention: the host reporter trims rows older than its retain window
--  (default 30 days, at most once an hour) — the time index below is
--  the index-tail trim.
--
--  Applied via monitoring/00_init.sql (no FK — order-free). Idempotent.
-- ============================================================================

CREATE TABLE IF NOT EXISTS monitor.service_resource_audit (
    id           bigserial    PRIMARY KEY,
    service      text         NOT NULL,
    pid          integer      NOT NULL,
    sampled_at   timestamptz  NOT NULL DEFAULT now(),
    cpu_pct      real,
    rss_bytes    bigint,
    vram_bytes   bigint,
    rss_peak_bytes bigint,
    vram_peak_bytes bigint,
    host_sample  jsonb
);

-- Per-service reads: the resource trend of ONE service over a window,
-- and the per-life peak aggregates (service + time range; the pid is
-- filtered on the few heap rows the range selects).
CREATE INDEX IF NOT EXISTS service_resource_audit_service_time_idx
    ON monitor.service_resource_audit (service, sampled_at DESC);

-- The retention trim (all services, one time predicate).
CREATE INDEX IF NOT EXISTS service_resource_audit_time_idx
    ON monitor.service_resource_audit (sampled_at);

COMMENT ON TABLE monitor.service_resource_audit IS
    'Append-only per-service resource samples: one row per registered '
    'process life per ~60s beat — the self-reported CPU / RSS / VRAM '
    'footprint at the beat plus the beat window''s RSS / VRAM '
    'high-water marks (current state: monitor.service_heartbeat; '
    'per-run peaks: a LATERAL max() over a life''s *_peak_bytes). '
    'Written by _common/service_metrics.py; the host reporter '
    '(server_cluster.monitor) also carries the host snapshot in '
    'host_sample and trims retention. Read by data_viz/api/routes/'
    'monitor (resource trend + run peaks).';

COMMENT ON COLUMN monitor.service_resource_audit.cpu_pct IS
    'Process CPU over the beat window as a percent of the WHOLE machine '
    '(0-100), the process itself only; the life''s first sample is its '
    'since-start average. NULL = not sampled.';

COMMENT ON COLUMN monitor.service_resource_audit.rss_bytes IS
    'Resident set size of the process itself in bytes, AT the beat (a '
    'snapshot; the beat window''s high-water mark is rss_peak_bytes).';

COMMENT ON COLUMN monitor.service_resource_audit.vram_bytes IS
    'Allocator-reported device memory in bytes (torch reserved + RMM '
    'tracked + CuPy pool) at the beat; NULL = the process loaded no GPU '
    'allocator module. Excludes the fixed CUDA-context baseline.';

COMMENT ON COLUMN monitor.service_resource_audit.rss_peak_bytes IS
    'The beat window''s HIGH-WATER MARK of rss_bytes: the sampler reads '
    'memory on every 5s heartbeat-thread tick (in memory) so a burst '
    'between two beats is still counted. NULL = not read.';

COMMENT ON COLUMN monitor.service_resource_audit.vram_peak_bytes IS
    'The beat window''s HIGH-WATER MARK of vram_bytes (same 5s ticks). '
    'NULL = the process loaded no GPU allocator module.';

COMMENT ON COLUMN monitor.service_resource_audit.host_sample IS
    'Host-level snapshot, ONLY on the host reporter''s rows (service = '
    'server_cluster.monitor): {mem_total_bytes, mem_avail_bytes, '
    'cpu_pct, load_avg, gpu_used_bytes, gpu_total_bytes, gpu_util_pct, '
    'gpu_pids}. NULL on every other row.';
