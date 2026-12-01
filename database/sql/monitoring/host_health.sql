-- ============================================================================
--  Host (computer) health samples — append-only time series of the WSL /
--  Linux computer's hardware resources: memory (total / free / available /
--  page cache / shmem / anon / swap), CPU + load, disk usage and block-layer
--  throughput, and the cache-watermark trigger's state (the 75%/65%
--  hysteresis whose ACTION returns vmmemWSL memory to Windows).
--
--  ONE row per HOST per sample pass (~60s) by database/computer_monitor.py
--  (a monitor-area resident like database/db_health.py — the Computer tab's
--  data source). The resident is the cache monitor's CONDITION TRIGGER:
--  when non-free use crosses the high watermark it POSTs /cache-drop to
--  the maintainer (the fleet's action executor), which runs the root
--  helper /usr/local/bin/oxpicious-cache-drop.sh (the sudoers-NOPASSWD
--  copy of scripts/cache_drop_helper.sh — only root can write the cgroup
--  memory.reclaim knob). The trigger's state machine + lifetime totals +
--  the action's last result ride each row's watchdog jsonb.
--
--  host is deliberate TEXT (open vocabulary — a future Windows-side
--  reporter appends its own rows; the type-code contract's "not converted"
--  exception list), 'wsl' = the WSL/Linux VM the fleet runs in.
--
--  Type columns are SMALLINT label codes (the label-code contract,
--  static.label_dim + _common/labels.py + data_viz/api/services/
--  label-codes.ts):
--    watchdog_state — domain 'cache_watchdog_state': 0 ok | 1 reclaiming |
--                     2 degraded | 3 stale
--    mode           — domain 'host_health_mode': 0 intraday | 1 archive
--
--  MODES: mode 0 (is_archive=false) rows are the intraday samples the
--  resident writes (~one/min). mode 1 (is_archive=true) rows are
--  COMPUTED daily aggregates — one row per (UTC day, host) built by
--  database/host_health_archive.py (refresh(), the
--  db_table_audit_archive shape: stale-date rebuild, per-date
--  DELETE+INSERT) through the maintainer's 03:30 shared pass
--  (HostHealthArchiveJob). sampled_at on an archive row = the day's
--  LAST intraday sample (that timestamp is also the staleness key:
--  a date is stale while its intraday max(sampled_at) is newer than
--  its archive max). Numeric columns are the day's averages (mem_total
--  / cpu_count: max — limits, not levels); watchdog / watchdog_state
--  carry the day's last sample's values. The archive mode extends the
--  Computer tab's window past intraday retention (7d) — the UI's
--  "archive" window option reads it.
--
--  Retention: the sampler purges INTRADAY rows older than
--  --retain-days (7) each pass (one row/min — the delete is an
--  index-tail trim, not a purge job; is_archive = false is part of the
--  DELETE). Archive rows are NEVER purged — one row per day per host
--  is the long-term history; the 03:30 rollup rebuilds every live day
--  days before their intraday detail could age out (7d detail vs a
--  daily pass — the db_table_audit detail-vs-archive trade).
--
--  Applied after external_resource_stats.sql.
-- ============================================================================

-- description: Computer-hardware resource samples of the always-on WSL/Linux host — memory including the page cache, CPU, load, disk usage and throughput, and the cache-watermark watchdog's reclaim state.
-- tags: computer, 电脑, hardware, 硬件, host, 主机, memory, 内存, page cache, 页缓存, cache, 缓存, cpu, disk, 磁盘, swap, wsl, vmmem, watermark, 水位线, monitoring, 监控

CREATE TABLE IF NOT EXISTS monitor.host_health (
    id                        bigserial    PRIMARY KEY,
    host                      text         NOT NULL DEFAULT 'wsl',  -- open vocabulary (TEXT by design): 'wsl' = the WSL/Linux VM; a future Windows-side reporter appends its own value
    sampled_at                timestamptz  NOT NULL DEFAULT now(),
    mem_total_bytes           bigint       NOT NULL,  -- /proc/meminfo MemTotal (the WSL VM limit, .wslconfig memory=)
    mem_free_bytes            bigint,                 -- /proc/meminfo MemFree
    mem_available_bytes       bigint,                 -- /proc/meminfo MemAvailable (start-new-work estimate)
    mem_cached_bytes          bigint,                 -- /proc/meminfo Cached (page cache — what the watchdog's memory.reclaim returns to Windows)
    mem_anon_bytes            bigint,                 -- /proc/meminfo AnonPages (process private memory — reclaim CANNOT touch this)
    mem_shmem_bytes           bigint,                 -- /proc/meminfo Shmem (PG shared buffers etc. — reclaim CANNOT touch this)
    mem_slab_reclaimable_bytes bigint,                -- /proc/meminfo SReclaimable (kernel cache WSL's floor counts as reclaimable)
    swap_total_bytes          bigint,                 -- /proc/meminfo SwapTotal
    swap_free_bytes           bigint,                 -- /proc/meminfo SwapFree
    non_free_pct              numeric(5,2),           -- (MemTotal - MemFree) / MemTotal * 100 — THE watermark axis (watchdog fires at 75, rests at 65)
    cpu_count                 integer,                -- /proc/cpu_count — vCPUs assigned to the VM
    cpu_pct                   numeric(6,2),           -- machine-wide busy share over the pass interval (the gate WSL's own autoMemoryReclaim never passes)
    cpu_iowait_pct            numeric(6,2),           -- iowait share over the pass interval (disk pressure hint)
    load1                     numeric(6,2),           -- /proc/loadavg 1-minute
    load5                     numeric(6,2),           -- /proc/loadavg 5-minute
    load15                    numeric(6,2),           -- /proc/loadavg 15-minute
    disk_root_used_bytes      bigint,                 -- statvfs / — the VM's ext4 root (the distro VHD)
    disk_root_total_bytes     bigint,                 -- statvfs / total
    disk_root_avail_bytes     bigint,                 -- statvfs / available to non-root
    disk_e_used_bytes         bigint,                 -- statvfs /mnt/e — the repo drive (drvfs)
    disk_e_total_bytes        bigint,                 -- statvfs /mnt/e total
    disk_e_avail_bytes        bigint,                 -- statvfs /mnt/e available
    disk_c_used_bytes         bigint,                 -- statvfs /mnt/c — the Windows system drive (drvfs)
    disk_c_total_bytes        bigint,                 -- statvfs /mnt/c total
    disk_c_avail_bytes        bigint,                 -- statvfs /mnt/c available
    disk_read_bps             bigint,                 -- whole-VM block-layer read bytes/s over the pass interval (sum of /proc/diskstats device deltas)
    disk_write_bps            bigint,                 -- whole-VM block-layer write bytes/s over the pass interval
    watchdog_state            SMALLINT,               -- label code (static.label_dim 'cache_watchdog_state'): the cache-watermark trigger's state at sample time; NULL = the row predates the trigger
    watchdog                  jsonb,                  -- the trigger's state payload (database/computer_monitor.py CacheDropTrigger: watermark config, executor+helper identity, lifetime totals, the maintainer /cache-drop response, last error)
    mode                      SMALLINT     NOT NULL DEFAULT 0,  -- label code (static.label_dim 'host_health_mode'): 0 intraday (the resident's per-pass sample) | 1 archive (the maintainer's computed daily aggregate)
    is_archive                boolean      NOT NULL DEFAULT false -- the filter twin of mode=1 (the UI's archive window and the rollup's staleness check filter on this)
);
);

CREATE INDEX IF NOT EXISTS host_health_recent_idx
    ON monitor.host_health (sampled_at DESC);

CREATE INDEX IF NOT EXISTS host_health_host_recent_idx
    ON monitor.host_health (host, sampled_at DESC);

-- The archive window's filter twin (the daily aggregates are a small
-- partial slice — index it so the UI's mode=archive read never scans
-- the intraday tail).
CREATE INDEX IF NOT EXISTS host_health_archive_idx
    ON monitor.host_health (host, sampled_at DESC) WHERE is_archive;

COMMENT ON TABLE monitor.host_health IS
    'Append-only computer-hardware samples of the WSL/Linux host: one row '
    'per host per pass by database/computer_monitor.py (~60s always-on, '
    'monitor-area resident) — memory including the page cache, CPU + load, '
    'disk usage/throughput, and the root cache-watermark watchdog''s state '
    '+ status payload. The Computer tab''s data source. watchdog_state is '
    'a SMALLINT label code (static.label_dim domain cache_watchdog_state).';

COMMENT ON COLUMN monitor.host_health.host IS
    'The sampled computer as an open TEXT vocabulary value (deliberate '
    'TEXT per the type-code contract''s "not converted" exceptions — the '
    'set grows without a code change): ''wsl'' = the WSL/Linux VM the '
    'fleet runs in; a future Windows-side reporter appends its own value '
    'so one table serves every host.';

COMMENT ON COLUMN monitor.host_health.non_free_pct IS
    '(MemTotal - MemFree) / MemTotal * 100 — the memory-pressure axis the '
    'cache-watermark trigger acts on: at >= high_pct (75) the computer_'
    'monitor resident POSTs /cache-drop to the maintainer, whose root '
    'helper reclaims clean page cache via the cgroup memory.reclaim knob '
    'until non_free_pct rests at <= low_pct (65) or only the small '
    'working-set floor is left. Anonymous and shared memory are NEVER '
    'reclaimed (swappiness=0), so a value stuck near 100 means real '
    'memory pressure, not reclaim failure.';

COMMENT ON COLUMN monitor.host_health.mem_cached_bytes IS
    '/proc/meminfo Cached — the page cache: the ONLY pool the cache drop '
    'returns to Windows (WSL''s own autoMemoryReclaim would do the same, '
    'but its idle gate — CPU under 0.5% for two minutes — never fires on '
    'the always-on fleet). Watch this column fall while watchdog_state = '
    '1 reclaiming.';

COMMENT ON COLUMN monitor.host_health.mem_anon_bytes IS
    '/proc/meminfo AnonPages — process-private memory. The cache drop '
    'cannot touch it (swappiness=0 in the helper''s memory.reclaim '
    'requests); growth here is REAL memory demand (the LLM model host, '
    'PG buffers via Shmem, a runaway pipeline) and the only honest OOM '
    'signal.';

COMMENT ON COLUMN monitor.host_health.watchdog_state IS
    'The cache-watermark trigger''s state at sample time, as a '
    'static.label_dim (''cache_watchdog_state'' domain) SMALLINT code: '
    '0 ok (below the high watermark or resting after a drop), 1 '
    'reclaiming (the trigger fired the maintainer''s /cache-drop this '
    'interval — the root helper is dropping cache to Windows), 2 '
    'degraded (the executor answered with a failure — sudo refused, '
    'helper errored; retry on cooldown), 3 stale (3+ consecutive failed '
    'fires — the action PATH is down: maintainer unreachable or sudo '
    'broken; one deduplicated caution row per transition). NULL = the '
    'resident predates the trigger (no status was ever recorded).';

COMMENT ON COLUMN monitor.host_health.watchdog IS
    'The cache-watermark trigger''s state jsonb (database/computer_'
    'monitor.py CacheDropTrigger): its high/low watermark config, the '
    'executor + helper identity, lifetime request/reclaimed totals, the '
    'last fire''s timestamp and the maintainer''s /cache-drop response '
    '(start/final pct, bytes_reclaimed, steps) and last error — the UI '
    'renders the summary chip from watchdog_state and the details from '
    'this payload. On an ARCHIVE row: the day''s last intraday sample''s '
    'payload.';

COMMENT ON COLUMN monitor.host_health.mode IS
    'The sample mode as its static.label_dim (''host_health_mode'' '
    'domain) SMALLINT code: 0 intraday — the resident''s per-pass '
    'sample (~one/min, the live feed); 1 archive — the maintainer''s '
    'COMPUTED daily aggregate (database/host_health_archive.py refresh, '
    'the 03:30 shared pass): one row per (UTC day, host), numeric '
    'columns averaged (mem_total/cpu_count: max), watchdog carried from '
    'the day''s last sample, sampled_at = that last sample''s timestamp. '
    'Never hand-written; the intraday table is the source of truth.';

COMMENT ON COLUMN monitor.host_health.is_archive IS
    'The filter twin of mode = 1 (true exactly when the row is a '
    'computed daily aggregate): the Computer tab''s archive window and '
    'the rollup''s staleness check filter on this boolean instead of '
    'decoding mode.';
