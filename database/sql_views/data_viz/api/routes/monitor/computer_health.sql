-- Computer tab — the HOST's hardware TREND: monitor.host_health rows
-- (database/computer_monitor.py, one per ~60s pass) over a window,
-- oldest first — memory including the page cache, CPU + load, disk
-- usage/throughput, and the root cache-watermark watchdog's state
-- (watchdog_state DECODED via the label index — the label-code contract,
-- never a CASE map; watchdog is the root loop's status jsonb verbatim).
-- The window is EITHER trailing (since = now - hours, the default) OR
-- explicit (since — reviewing an earlier incident); the route clamps
-- both. Byte/numeric columns cast to float8 — node-postgres returns
-- bigint/numeric as text.
-- Serves GET /api/monitor/computer.
-- args:
--   host: value text — the host rows carry ('wsl' today)
--   since: value timestamptz — window start (inclusive)
--   limit: value int — max rows, newest kept (the route clamps 1-5000)
--   is_archive: value boolean — false = the intraday feed (the
--     resident's per-pass samples, the default); true = the maintainer's
--     computed daily aggregates (the UI's "archive" window)
--   watchdog_state_label: frag — labelDecodeSql('cache_watchdog_state',
--     'watchdog_state') (the TS mirror's fragment arg)
SELECT sampled_at, host, mode, is_archive,
       mem_total_bytes::float8            AS mem_total_bytes,
       mem_free_bytes::float8             AS mem_free_bytes,
       mem_available_bytes::float8        AS mem_available_bytes,
       mem_cached_bytes::float8           AS mem_cached_bytes,
       mem_anon_bytes::float8             AS mem_anon_bytes,
       mem_shmem_bytes::float8            AS mem_shmem_bytes,
       mem_slab_reclaimable_bytes::float8 AS mem_slab_reclaimable_bytes,
       swap_total_bytes::float8           AS swap_total_bytes,
       swap_free_bytes::float8            AS swap_free_bytes,
       non_free_pct::float8               AS non_free_pct,
       cpu_count, cpu_pct::float8 AS cpu_pct, cpu_iowait_pct::float8 AS cpu_iowait_pct,
       load1::float8 AS load1, load5::float8 AS load5, load15::float8 AS load15,
       disk_root_used_bytes::float8  AS disk_root_used_bytes,
       disk_root_total_bytes::float8 AS disk_root_total_bytes,
       disk_root_avail_bytes::float8 AS disk_root_avail_bytes,
       disk_e_used_bytes::float8     AS disk_e_used_bytes,
       disk_e_total_bytes::float8    AS disk_e_total_bytes,
       disk_e_avail_bytes::float8    AS disk_e_avail_bytes,
       disk_c_used_bytes::float8     AS disk_c_used_bytes,
       disk_c_total_bytes::float8    AS disk_c_total_bytes,
       disk_c_avail_bytes::float8    AS disk_c_avail_bytes,
       disk_read_bps::float8  AS disk_read_bps,
       disk_write_bps::float8 AS disk_write_bps,
       watchdog_state, {{watchdog_state_label}} AS watchdog_state_label,
       watchdog
  FROM (
      SELECT *
        FROM monitor.host_health
       WHERE host = {{host}}::text
         AND sampled_at >= {{since}}::timestamptz
         AND is_archive = {{is_archive}}::boolean
       ORDER BY sampled_at DESC
       LIMIT {{limit}}::int
  ) recent
 ORDER BY sampled_at
