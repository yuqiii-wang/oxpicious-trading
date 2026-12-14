---
name: new-dataset-setup
description: The end-to-end checklist for adding a NEW dataset to the oxpicious-trading repo — a new stats table + its downloader (daily incremental + one-time archive with different sources), its build pipeline leaf, the SQL view / API route / UI panel, and the orchestration + monitoring registration. Two worked examples on record: 2026-12-04 US overnight rates (SOFR + IORB → stats.us_short_rate, downloads.macro.us_short_rate, /api/usmacro/rates, the Macro page's US rates panel) and 2026-12-05 the PBoC monthly statistics (社会融资规模 / 存款性公司概览 / 官方储备 / 境外人民币资产 → the stats.pboc_* month-end family, builds/pboc_stats, /api/pboc/stats, the Macro page CN region's monthly panels + four new CN classification classes — section 9: living source files, irregular grids, a wide API payload, panels under a nav-driven region, monthly cadence, new-code analysis convergence). Use whenever the user says "add X data", "new dataset/table/series/metric source", "wire up <source> into the repo", or asks for a new data surface in sql + py + UI — before writing any of the layers, to pick the template and walk the full registration list (missing one of the ~15 touchpoints is the classic failure).
---

# New dataset setup — the cross-tier checklist (SOFR/IORB as the worked example; the PBoC monthly statistics as the second, section 9)

Verified end-to-end 2026-12-04 by adding `stats.us_short_rate` (SOFR + IORB)
to the existing US macro family. Every path below exists; the checklist
order is the implementation order (SQL first, data flows toward the UI).

## 0. Study first — pick the template (before ANY code)

Answer these five questions by reading the closest EXISTING family, never
by inventing a shape:

1. **Grain** — date-grain wide (`stats.us_treasury`: one column per
   tenor, PK `date`) vs long `(code, date)` (`stats.us_index`,
   `stats.debt_credit_curve`)? Rates/index families that share one
   calendar go wide; per-item series go long.
2. **Family vs new package** — does an existing build/download family
   cover the domain (`builds.us_macro` + `downloads.macro.*`)? EXTEND the
   family (a 4th table costs no new orchestration build step); open a new
   `<downloads|builds>/<name>/` package only when there is no family.
3. **Identity/calendar** — date-keyed identity parent
   (`stats.us_macro_identity` = US banking days, `stats.debt_identity` /
   `debt_calendar` = China sessions)? Every satellite FKs it; the
   identity is the family's calendar, NEVER the proof a leaf is loaded
   (the 2026-11-28 debt lesson).
4. **Archive vs daily sources** — the two tasks MAY use different
   sources and that is the norm: archive = the bulk/history endpoint,
   daily = tiny tail GETs. Sources can be substitutable (a failover
   chain: first success wins) or COMPLEMENTARY (each carries different
   columns — SOFR percentiles from NY Fed vs IORB from FRED; then the
   daily run fetches BOTH every night and the build merges per cell by
   priority).
5. **Publish timing** — when does the source actually publish? (SOFR
   T+1 ~08:00 ET = ~21:00 Beijing → lands at/after the chain's 21:00
   fire, frontier lands the next pass; IORB is known AHEAD.) This decides `not_before`
   gates (only useful within 3h of the fire), the daily-check slack, and
   whether the build needs a frontier/newest-row refresh (a date can
   land partially filled and its missing columns arrive the next run —
   the missing-key skip would never revisit it).

## 1. SQL first (`database/sql/`)

1. **DDL** `database/sql/stats/<table>.sql` — ONE TABLE = ONE FILE;
   `PK (date)` or `(code, date)`; FK the family identity; NUMERIC(8,4)
   for % rates; and the LEADING BANNER `-- description:` + `-- tags:`
   (bilingual trader vocabulary) — that banner IS the ns0 KG entity per
   `kg-db-semantics` (the corpus rule reads the file, not a seed).
2. **Register** the `\ir <table>.sql` line in that schema's
   `00_init.sql` (alphabetical among siblings).
3. **Reconstruct view** — the family's date-grain face (identity LEFT
   JOIN satellite) in `database/sql/stats/99_reconstruct_views.sql`;
   DROP then CREATE (leaf view; CREATE OR REPLACE can't insert columns
   mid-list) + COMMENT ON VIEW.
4. **Label domain** (only if the table has a type/kind/source column or
   the family's classification carries a `macro_source`-style axis): add
   the code to the domain's INSERT file under
   `database/sql/static/label_dim/` + BOTH mirrors (`_common/labels.py`
   `*_CODE` + `LABEL_MAPS`/`LABEL_ORDER`; TS `data_viz/api/services/
   infra/label-codes.ts`) — per `db-smallint-type-codes`.
5. **API-facing views** under `database/sql_views/` come with the API
   step (section 4), not now.

## 2. Downloader — `downloads/<domain>/<name>/` (or extend the family's)

Clone the sibling package; the template is
`downloads/macro/us_short_rate/` (mirroring
`downloads/macro/ustreasury/`):

- `__init__.py` — empty.
- `_endpoints.py` — the source layer: an ABC (`csv_filename(year)` +
  `fetch_years(session, proxy, years, service, logger) -> {year → rows}`),
  one class per source × mode (archive vs daily are DIFFERENT source
  sets: `ARCHIVE_SOURCES` + `SOURCE_BY_NAME`, `DAILY_SOURCES` +
  `DAILY_SOURCE_BY_NAME`), and a factory (`build_proxy` over
  `AntiBotProxy` + `resolve_sources`/`resolve_daily_sources`). Reuse
  what exists: `fred_series_csv_to_map` (`downloads/macro/ustreasury/
  _endpoints.py`) for FRED `fredgraph.csv` CSVs, `merge_rows_into_csv`
  (`downloads/macro/us_index/_endpoints.py`) for cumulative daily
  merges. Every source writes the SAME canonical schema, columns it
  doesn't carry left NULL.
- `__main__.py` — the daily `DownloadJob` (`description`/`component`/
  `service`; `add_arguments`; `run()`; `execute()` adds the heartbeat +
  single-instance lock). Args: `--out-root --sleep-sec --start-year
  --full --source`. Files land in `temps/<dataset>/`
  (`resolve_out_dir`), named `<src>[_daily]_<suffix>_<year>.csv`.
  Daily = tiny GETs into cumulative CSVs; `--full` = per-year archive
  walk. If the sources are COMPLEMENTARY, fetch ALL of them each night
  (a failed source degrades only its columns); if substitutable,
  first-success-and-return (the treasury chain).
- `archive.py` — the once job: `_archive_is_complete(out_dir,
  start_year)` self-guard (exit cleanly when done) + `--force` escape,
  delegating to the daily job's download method with `full=True`.
- **Pacing/URLs** `database/sql/monitoring/static/
  external_request_config/downloads/<domain>/<name>.json` — the
  `urls` map (role → URL; reuse roles like `fred_csv`) + `sleep_sec` +
  timeouts. READ DIRECTLY from the repo-static tree at runtime
  (`_common/request_config.py::service_urls`) — no DB apply needed.

## 3. Build — extend the family package (`builds/<family>/`)

The template is `builds/us_macro/` (a `DataBuild` delegate `__main__.py`
+ `pipeline.py` + `csv_converter.py` + `paths.py`). Add the new table:

1. `paths.py`: the `temps/<dataset>` dir const, a
   `<FAMILY>_SOURCE_PRIORITY` map (daily sources rank ABOVE their
   archive counterparts), a `discover_<x>_csvs()` (glob + priority
   inference, sorted lowest-first), documented in the module docstring.
2. `csv_converter.py`: header-alias map + `<X>CsvConverter` with
   `read_source` (dtype=str read → typed columns → `_src_priority`) and
   `load_and_merge` — for per-cell fallback: sort by
   `(date, _src_priority)` then `groupby("date")[cols].last()` (pandas
   skips NaN per cell — that IS the failover mechanism). Derived
   columns (spreads, change%) compute HERE, never in the API/UI.
3. `pipeline.py`: the frame-cols const; `load_<x>_frame()` (None when
   no files — never fatal for a satellite); its dates unioned into the
   identity's `available_dates`; `existing` key query + missing-key
   diff in all three branches (`--date` scope / `--force` truncate /
   incremental); the FRONTIER REFRESH if publish timing demands it
   (section 0.5 — re-upsert the table's newest existing date each run);
   force-truncate order children-first (FK); insert identity FIRST then
   the satellites via `copy_or_upsert_split_async`.
4. Modes are MANDATORY from day one (`oxpicious-dev-conventions`):
   default incremental missing-key build + `--force` full rebuild (+ the
   family's `--date` single-date bypass).
5. Dataframes follow `cudf-dtypes` — the small-CSV host route is
   sanctioned; ONE `_host()` unwrap at the row-emission boundary.

## 4. Views + API (`database/sql_views/` + `data_viz/api/`)

1. `<view>.sql` + `<view>_date_range.sql` under
   `database/sql_views/data_viz/api/services/<family>/` — a
   `{{select_columns}}` / `{{where_clause}}` fragment-arg template over
   the reconstruct view (the dir MIRRORS the service file's path — the
   debt service's views drop the `market` segment, a documented gotcha).
2. Service `data_viz/api/services/<group>/<family>.service.ts`:
   `SELECT_COLUMNS` + `Db<Row>` + `transformRow` kept in sync (the file
   comment demands it), `get<X>(query)` rendering the sql view with
   `sqlFrag` args + positional `$n` params pushed down.
3. Route `data_viz/api/routes/<family>.ts`: one `router.get(...)` with
   `wrapAsync`/`dateParam`; the mount in `app.ts` already exists for a
   family route — only a NEW family needs `app.use`.
4. Types `data_viz/shared/types.ts`: `<X>Row` + `<X>Response` with the
   unit/calendar comments.
5. Client `data_viz/src/lib/api-client/<family>.ts` + the barrel export
   in `src/lib/api-client/index.ts`.

## 5. UI (`data_viz/src/`)

1. Series consts in `src/theme/chart-palette.ts` (`<FAMILY>_SERIES`:
   col + label + MUTED_PALETTE color — policy/administered rates get the
   colored hue, market rates muted, per the Debt-page split).
2. The panel on the family page (`src/dataviz/features/<family>/
   <Family>Page.tsx`): `BaseChart` + the family's `buildBaseOption`
   wrapper + `useChartData(() => fetchX(), [refreshKey])` — own endpoint
   = own refresh key; page refresh = `invalidateCacheForUrl` +
   key bump. Multi-panel pages share ONE date axis (the identity dates)
   and one `group=` for crosshair sync; if the new series pushes the
   axis older than the family's visual horizon, compute a `zoomStart`
   (first date where the family's primary series is non-null) and
   thread it into every panel's `commonDataZoom({}, zoomStart, 100)`.
   Step lines: `step: "start"` when the recorded date IS the effective
   date (IORB), `"end"` when effective the next day (LPR) — say which
   in a comment.
3. AI-Ask doc row in the family's docs seed
   (`database/sql/static/docs/static/<NN>_ui_<family>.sql`, DELETE +
   INSERT convention; doc id `ui.<family>.<panel>`; series `name`s must
   equal the ECharts series names exactly).

## 6. Registries

1. The family classification file (`database/sec_statics/
   macro_classification.json` for macro): one item entry per series
   (+ its L2 catalog placement) → re-run `builds.classification`.
2. KG seed for the family's DB view entity + edges
   (`database/sql/llm/static/knowledge_graphs/db_semantics/<NN>_<family>
   .sql` — the table entity comes from the DDL banner automatically).
3. ns2 regeneration after ANY label change:
   `temp_scripts/generate_kg_data_labels.py` (the seed is GENERATED —
   regenerating IS the authoring move).

## 7. Orchestration + monitoring registration

1. `scripts/orchestration/downloads_daily.json` — the daily step
   (serial `can_be_parallel: false`, `src_host` = the primary host's
   group, `not_before` only for a publish gate within 3h of the fire);
   the note documents temps/ + the build step it feeds.
2. `scripts/orchestration/downloads_once.json` — the archive step
   (serial; note: "one-time full-history …; daily incremental runs in
   downloads_daily").
3. The build: NO new step when extending a family package whose build
   step already runs (update that step's note to name the new temps dir
   + table).
4. service_config `database/sql/monitoring/static/service_config/
   .../<service>/archive.json` — `freq: "once"`, explicit priority
   (once = 20, downloads +100 → 120). A daily service needs NO
   service_config JSON unless it deviates (the `default.json`
   derivation covers it).
4b. `dependent_prev_task` (the nightly TASK ENGINE, 2026-12-13 —
   `scripts/orchestration/README.md` "The task engine") — WHAT must be
   loaded before the task starts, read off its service_config file.
   A new DOWNLOAD declares `[]`; a new BUILD / ANALYSIS task needs its
   own service_config file naming the tier or the tasks whose data it
   loads (`["downloads_daily"]`, `["builds.text"]`) — a missing file
   inherits `[]` and the task would start before its data lands. An
   API-bound task that holds ~no GPU/RAM for hours (the cloud-LLM QA
   builds) also carries `resource_class: "io"` so it runs in the IO
   pool beside the machine's serial slot. Verify with
   `GET /task-plan` on the maintainer: the task reads `ready` / `waiting`
   on exactly what you declared, and the graph reports no unresolved
   entry or cycle.
5. orchestration_pre_checks — only when the sibling family has them
   (the US macro family deliberately doesn't: tiny GETs run nightly
   regardless). A fetch pre-check lets the arrangement SKIP the step
   when data is current.
6. Morning audit `database/sql/monitoring/static/daily_data_checks/
   data_viz/<family>.json` + its SQL view under
   `database/sql_views/server_cluster/maintainer/daily_check/data_viz/`
   — the debt pattern: (1) the family frontier vs time with publish
   slack; (2) PER LEAF vs the family's own recent sessions excluding
   the newest (or TWO newest for a T+1 publisher). Zero rows = loaded.
7. The `NIGHTLY_CHAIN` / `TIER_RUN_ORDER` docs do NOT change for steps
   inside existing tiers.

## 8. Apply + verify

1. One-shot `temp_scripts/apply_<dataset>.py` (sync psycopg rung):
   the DDL file, the leaf view (extracted from the reconstruct file —
   never re-run the whole file on live), the label row
   (`ON CONFLICT DO NOTHING`), the docs seed. Run through WSL conda
   with `PYTHONPATH` at the repo root.
2. `temp_scripts/check_label_dim.py` → `OK` (three mirrors agree).
3. `builds.classification` triggered through its area server's jobs API
   (the `service-run-trigger` skill; when section 6.1 changed).
4. `temp_scripts/apply_kg.py` — apply + verify, re-run a no-op;
   regenerate ns2 first when labels changed.
5. Data population (pipeline runs through the service host API per the
   `service-run-trigger` skill — never hand `python -m` — then check
   the monitor caught each run; NOT tests): the archive download once,
   the daily download twice (second = cheap no-op / freq-guard skip),
   the build twice (second exits "up to date"). Clear `__pycache__` for
   touched packages BEFORE the first run (cross-boundary mtime edits
   defeat the cache).
6. THE TEST is UI-first (`oxpicious-dev-conventions`): open the page in
   the browser, exercise the panel (render, crosshair sync, refresh
   spinner), check the Express stdout for the route hit + SQL errors;
   orchestration runs go through the Monitor page (`POST /api/monitor/
   orchestration/run` with `dryRun` first — never curl from a shell).
   If UI changes don't show: `npm-dev-restart`.

## 9. Second worked example — the PBoC monthly statistics (2026-12-05)

Verified end-to-end 2026-12-05 by adding the five PBoC 调查统计司 monthly
tables (社会融资规模 flow + stock, 存款性公司概览, 官方储备资产, 境外人民币
资产) as a NEW family — `stats.pboc_monthly_identity` + five
`stats.pboc_*` satellites — feeding the Macro page's CN region and four
new classes of the CN macro classification (`debt-market` carries the
domain map). Where it DIFFERED from the SOFR checklist above:

1. **Grain (section 0.1)** — month-END calendar (one identity row per
   calendar month-end, not per session); one reconstruct view
   `stats.v_pboc_monthly` with 77 columns. The identity is still never
   the proof a leaf is loaded: the freshness view maxes the frontier over
   the identity AND every satellite.
2. **Living source files (section 2)** — every year file is REPUBLISHED
   under a new URL at each monthly release (a republication may switch
   `.xls` ↔ `.xlsx`; a past month can be revised). A filename-keyed
   cache + an "all targets present" early return never re-scrapes: the
   Dec-2 run was a 3-second no-op that re-converted stale CSVs and fooled
   the 45-day freshness check. Cache against the CURRENT href (the meta
   sidecar's `source_url`), refresh the living years every run, re-fetch
   in place, and let the build pick the newest-download original of a
   target (`builds/pboc_stats/paths.py`).
3. **Irregular grids (section 3.2)** — bilingual statistical tables
   (titles / unit rows / appendix blocks around a month-token header,
   NBSP-padded numbers, an Excel text-prefix apostrophe, one table
   transposed months-in-rows) cannot be typed by `read_csv`: parse the
   text host-side with Python's `csv` module and assemble the frame
   column-wise from lists (the sanctioned small-CSV host route); the
   derived columns stay whole-frame pandas. A numeric cell can be
   `YYYY.M`-shaped — recognize a month header by the month SEQUENCE it
   reads as, never by the token pattern. Derive against a COMPARABLE
   base where the source breaks a definition (M1's 2025-01 caliber).
4. **Revision refresh (section 3.3)** — monthly statistics are revised:
   the incremental run re-upserts the newest 3 month-ends every pass,
   not just the missing keys.
5. **Wide payload through the API (section 4)** — 76 numeric columns are
   selected, transformed and typed from ONE `as const` list
   (`PBOC_MONTHLY_FIELDS` in `shared/types.ts`): add a column there and
   the service serves it; no triple hand-sync.
6. **Panels under a REGION (section 5)** — the Macro page is nav-driven:
   a panel exists for the nav only through the region's panel registry
   (`features/cnmacro/panels.ts`, `MacroPanelSpec.codes` = the classified
   series it plots, derived from the palette's series constants). A
   different calendar gets its OWN connect group (`cnmacro-monthly`
   beside the daily `cnmacro`) and its own fetch, mounted only when one
   of its panels is selected — and each SIDE of a region stays unmounted
   until the selection resolves to one of its panels (the CN region's
   operations strip sat above every monthly class until the region was
   split policy / monthly the same day: `useChartData` has no skip, so
   unmounting is the only way not to pay a fetch). A nav SERIES pick
   reaches the region as `focusCode`: a panel plotting that code narrows
   to the one series on its own axis (`debt-market` carries the rules).
   Chart rules learned here: a
   stacked-composition axis must start at ZERO (a scaled axis silently
   hides the stack's bottom segment — an entire equities band); an axis
   NAME needs a left margin for the tick labels plus the name
   (`leftAxis`); a definition break gets a DATA-DRIVEN markLine
   (`m1RevisionMarkLine`), never a hard-coded date.
7. **Classification (section 6.1)** — the nav serves
   `stats.macro_classification`, not the JSON: a new item / class /
   `macro_source` label (three mirrors) shows NOTHING until
   `builds.classification` runs — through the service API. Its run is
   `freq: once`, so the Run dialog needs the freq-guard bypass (the
   checkbox — NOT CLI `--force`). Its shard-cache swap is crash-safe
   since 2026-12-05 (rename-aside + rollback in
   `database/sec_statics/classification_store.py::write_state`); before
   that, a refused rename on the `/mnt/e` drive left
   `database/sec_statics/sec_classification/` gone after a failed run —
   after any failed classification run, check that directory exists.
8. **Monthly cadence (section 7)** — no daily check: a non-daily
   `db_source_freshness` check over a `n_rows` / `age_days` view
   (`server_cluster/monitor/non_daily/pboc_stats_fresh`, max age 65
   days), `service_config` `freq: monthly`, and steps in the
   `downloads_monthly` / `builds_monthly` tiers (refresh on the 1st —
   the PBoC publishes ~the 13th, so a month's print lands on the NEXT
   monthly pass; a `not_before`-style gate would fix the lag).
9. **Docs seed registration (section 5.3)** — a new
   `database/sql/static/docs/static/<NN>_ui_<family>.sql` file must be
   listed in `database/sql/static/00_init.sql` (the 31_ui_us_macro seed
   had been missing there) or a full reconstruct drops it.
10. **Analysis convergence for new CODES** — the family's series joined
    the macro run scope (`stats.v_macro_series_identity`), so
    `analysis.mov_ave_spread` must compute their history. Three gates,
    met in order on 2026-12-05:
    (a) phase 0 is DATE-grain plus a per-code gap scan inside the recent
    increment window only: a NEW CODE on dates the scope already holds
    gets nothing from an incremental or a `--backfill` run ("Detail
    up-to-date; skipping"). The convergence is the SCOPED force —
    `--sec-type <x> --force` deletes and recomputes only that scope's
    rows (never the full-universe `--force`) — through the service API:
    `POST /api/monitor/stream/run {service, force: true, args:
    ["--sec-type", "macro", "--force"]}` (the request's `force` is only
    the freq-guard bypass; the CLI flag rides in `args`).
    (b) the ACTIVE-UNIVERSE PRE-FILTER decides which codes that force
    computes: `fetch/source.py` loads only codes with an identity row
    inside the recent trading window — 22 days by default. The first
    scoped force exited normally with "45,115 detail rows" and computed
    NONE of the 37 new codes: their newest row (month-end, published
    ~the 13th) was 25 trading days old. In steady state every monthly
    code would drop out for part of each month — skipped by incremental
    runs, purged-but-not-recomputed by any force inside the window. Fix:
    the scope's window `RECENT_TRADING_DAYS_BY_SEC_TYPE`
    (`analysis/mov_ave_spread/config/pipeline.py`; `macro` = 70 — the
    overseas table's newest row ages to 67 trading days on a month's
    last trading day under the 1st-of-the-month monthly pass), read by
    the fetch pre-filter AND the band step's pair check. LESSON: a
    dataset on a slower cadence than its scope's window needs that
    window sized for it BEFORE any backfill — read the run log's
    `pre-filter: N codes … (cutoff=…)` line against the dataset's
    newest observation date.
    (c) verify PER CODE, never per run: a normal exit and a TOTAL say
    nothing about the new codes — count their rows per table
    (`min/max(date)` per code) after the pass. The same request re-run
    with the window fix admitted 61 codes (48,108 detail rows) and the
    new codes carried their whole 2020-01 → 2026-10 history.

## Non-negotiables (the classic failures)

- **Presence ≠ freshness for a living source**: a file on disk may be the
  stale publication — refresh against the source's current URL.
- **Every touchpoint registered** — a dataset missing its daily-check
  item goes stale forever unnoticed (the 2026-11-28 debt_shibor hole);
  one missing orchestration step = a table only fed when you remember
  to run it by hand.
- **Identity first, satellites FK it**; force truncates children first.
- **Frontier/partial-date rule**: if a source can publish columns at
  different clocks (IORB ahead, SOFR T+1), the build needs the newest-row
  refresh — the missing-key skip never revisits a filled date.
- **Archive ≠ daily sources is normal**; state which shape (failover vs
  complementary) in the downloader docstring.
- **No CASE in SQL**, no code lists in any layer (the run-scope rule),
  derived columns in the pipeline only, the UI stays a pure data
  surface.
- **Once-SQL lives in temp_scripts/** and is deleted after use; the
  canonical files stay re-appliable.
