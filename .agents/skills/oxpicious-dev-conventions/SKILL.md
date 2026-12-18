---
name: oxpicious-dev-conventions
description: Repo conventions for the oxpicious-trading quant trading repo — Python analysis/build pipelines, incremental --force DB regeneration, SQL-first DB changes, cudf GPU-first pandas layout, and the data_viz React UI. Use for ANY code change, DB work, script execution, verification, or UI work in this repo, even when the user does not ask for conventions explicitly.
---

# oxpicious-trading dev conventions

Layout: `builds/` and `analysis/` are Python pipelines run as `python -m <pkg>`;
`_common/` is the shared library (never duplicate its helpers);
`database/sql/` holds SQL; `data_viz/` is the React UI; `temp_scripts/` holds
throwaway scripts and their outputs.

## Skill routing (load the matching skill BEFORE that kind of work)

- ANY dataframe / pandas / numpy / cudf code → `cudf-dtypes` (layout + dtypes)
- ANY DB write / insert / upsert / purge / DDL apply → `db-sql-write`
- ANY chart component / option builder / tooltip under `data_viz/src` →
  `ui-charts`; ANY verification of `data_viz/` work → `ui-test`
- analysis_forecasts signal semantics (history vs live) →
  `signals-live-vs-history`

## Run scope — ALL indices for development, the 10 named indices for TEST only (MANDATORY)

User-directed 2026-11-29: "the 10 indices are for test only; to do
development, should include index of all; and such implementation should
not hardcode to UI or py or sql, but pass in param or arg".

- **Development / nightly scope = ALL indices** (and industries; etf and
  stocks only when explicitly said). Every analysis / strategy pipeline
  that walks a sec_type's codes builds the sec_type's FULL universe by
  default — every code with a close row in its base stats table — and
  writes all of them to its DB table. A pipeline that covers only a
  fixed subset is a bug (2026-11-29: `strategy.forecast_next_day`
  defaulted to the 10 and the nightly chain forecast 10 of 523 indices;
  `analysis.volatility` and the per-index tables of
  `analysis.debt_analytics` were the same).
- **The 10 named indices are the TEST scope — test runs only**
  (000001, 931743, 931160, 931071, 000015, 930708, 931994, 931594,
  000683, 000991): the quick verification pass over a small,
  long-history set (`--sec-type index --codes test`). Never a nightly /
  orchestrated scope, never a filter on what a table holds.
- **STOCKS: only the IMPORTANT stocks are computed** (user-directed
  2026-12-06 "only important stocks are used for computation"). A
  stock-scope computation — development and nightly — runs
  `--codes important` (the curated `importance_rank <= 1` codes of
  `stats.sec_importance_ranks` with a close row — `CodeScope`'s
  `important` scope, resolved at run time), passed as an argument by the
  tier / the run trigger with the reason stated where it is passed;
  never the full stock universe unless explicitly said (the stock
  universe is ~7,000 codes — the cost and the relevance both say
  important-first). Precedents: `analysis.analysis_signals` /
  `analysis.oracle_signals` over important stocks (2026-12-03), the
  `strategy.forecast_next_day` stock run.
- **Valuation computes only the important codes as well**
  (user-directed 2026-12-06 "only compute important codes for valuation
  as well"): `analysis.analysis_signals.valuation`'s nightly step passes
  `--codes important` — the important index / etf / stock codes; industry
  and the debt curves carry no importance ranks, so the scope word reads
  as their whole (small) universe.
- **A code OUTSIDE the nightly scope is computed ON DEMAND — the page's
  AD-HOC RUN BUTTON** (user-directed 2026-12-06 "provide in UI a btn that
  if data is not found or missing the latest date data, ok to ad-hoc
  run"). A per-security page shows the shared `AnalysisRunButton`
  (`data_viz/src/components/AnalysisRunButton.tsx` — "Build" when the
  security has no rows, "Update" when its rows end before the source's
  newest date) which runs the single-security recompute
  `--sec-type <st> --code <code>` through the owning area server
  (`POST /api/analysis/run-analysis`, module whitelisted there —
  `service-run-trigger` row 10) and refetches on completion. The
  freshness test is the page's own: `last_date` (the panel's newest row)
  vs `source_last_date` (the source's newest date), both served by the
  panel's API; a security whose SOURCE has nothing shows no button (no
  run helps). Checks mirror the important-codes scope the same way
  (`stats.sec_importance_ranks` resolved at check time, never a stored
  list).
- **The scope is ALWAYS a passed argument — never hardcoded to UI, py
  or sql.** No pipeline module, config, SQL view / check, orchestration
  file or UI page carries a code list or a "these indices only" rule:
  - *py*: the entry point declares `--codes` through
    `_common.code_scope.CodeScope` (`CodeScope.add_arg` →
    `CodeScope.parse(args.codes)` in `apply_args` →
    `await scope.resolve(conn, sec_type)` once the connection is open):
    no `--codes` / `--codes all` = the sec_type's universe resolved at
    RUN TIME; `--codes test` = the named test scope; `--codes A B` =
    explicit codes. The ONE home of the 10 codes is
    `_common.code_scope.TEST_INDEX_CODES` — never copy the list.
  - *sql*: views and checks take the scope as an argument (`codes`), or
    derive it with the SAME admission the pipeline uses (the sec_type's
    base stats table) — never an `IN (...)` list, never a `code_scope`
    regex of codes.
  - *UI*: a page never hardcodes which codes are in scope — it lists
    the codes its own data carries, or passes the scope as a request
    param; a run button submits the scope as args.
  - *orchestration*: a tier passes the scope as args (a study that must
    stay small: `--codes test`); never a code list in a tier file.
- **A narrower production scope is passed the same way** — an argument
  or param naming the scope (explicit codes, or a data-defined set such
  as a classification tag) — with the reason stated where it is passed.
  It is never a constant in code, and it never narrows what the table
  holds: the pipeline builds the universe, the consumer asks for its
  slice.
- **RESOLVED exception (2026-12-10):** the weekly Train Model step was
  REMOVED from the Saturday `strategy_weekend` tier (user-directed
  param-set removal: the 2026-11-19 train gate rejected every weekly
  study since it landed, and the untrained default beat every selection
  method on the untouched holdout). The tier is ONE step now: the plain
  incremental index-universe run (the weekend catch-up). Train Model is
  UI-triggered only and trains the pairwise WEIGHT MATRIX for ONE
  security (skill `singleton-strategy-tuning` Part 23). The trainer's
  study cost stays linear in the code
  count — any lab study over the full universe still needs the bigger
  budget or a cheaper study.
- **Incremental scope is PER CODE once the universe is every index.**
  Bar arrival is staggered (about 310 of 523 index codes land their
  newest bar a day late): a date-grain "missing date" check over the
  scope misses a late code's newest bar forever and cannot backfill a
  newly scoped code. Compare each code's own frontier —
  `analysis.volatility.incremental.IncrementalPlanner` is the pattern
  (source frontier vs target frontier per code, a never-built code lands
  its whole history). NOT yet true everywhere (2026-12-05):
  `analysis.mov_ave_spread` phase 0 is date-grain plus a per-code gap scan
  inside the recent increment window only, so a newly scoped code on dates
  the scope already holds lands nothing from an incremental or a
  `--backfill` run; its documented interim path is the SCOPED force
  (`--sec-type <x> --force` through the service API — deletes and
  recomputes that scope alone, never the full-universe force), then verify
  PER CODE (a normal exit and a TOTAL row count say nothing about the new
  codes).
- **The active-universe pre-filter is a RECENCY gate — size it per scope**
  (2026-12-05): `fetch_codes_with_recent_data_async` admits only codes
  with an identity row inside the recent trading window
  (`RECENT_TRADING_DAYS` = 22, ~one trading month — it drops delisted /
  suspended securities). A scope carrying slower-cadence series falls out
  of that default for part of every period (skipped by incremental runs,
  purged-but-not-recomputed by a force run): the `macro` scope's PBoC
  monthly statistics (month-end rows published ~the 13th, landed by the
  1st-of-the-month pass) are 25 to 67 trading days old. A scope's window
  lives beside its identity table (`RECENT_TRADING_DAYS_BY_SEC_TYPE` in
  `analysis/mov_ave_spread/config/pipeline.py`; `macro` = 70), and when a
  new code computes nothing read the run log's `pre-filter: N codes …
  (cutoff=…)` line against the dataset's newest observation date.
- **Checks mirror the pipeline's scope the same way** (maintainer
  `daily_check`, monitor `non_daily`, the orchestration pre-checks):
  scope derived from the bars table or passed as view params (the
  forecast check's `min_closes`), a 1-day slack for the staggered
  arrival, no stored code list.

## Financial semantics gate

Before implementing a statement involving finance or trading semantics
(indicators, signal rules, return/period math), check whether it is obviously
wrong or has a clearly better formulation. If so, STOP — make no changes and
ask the user to double-check the proposed fix first.

## Python

### Bytecode caches (`__pycache__`) — clear on source edit

After editing any `.py` source file, delete the stale bytecode for it
before the next run — remove the module's `__pycache__` directory (or the
whole package's caches in one go):

```
rm -rf analysis/market_beta/__pycache__      # one package
find analysis _common builds -name __pycache__ -type d \
  -exec rm -rf {} +                          # tree-wide sweep
```

This repo is edited on Windows but run through WSL conda (`/mnt/e/...`).
Python reuses a cached `.pyc` when its recorded source mtime matches, and
cross-boundary edits can defeat that check — so a run can silently execute
old code, and a module renamed or deleted on disk keeps importing from its
orphaned `.pyc`. Clearing the cache forces a recompile from the real
source; it is cheap and safe (caches regenerate on the next run).

### Edits go LIVE at once — land every batch import-complete

The resident servers (`server_cluster.*`) and the stream pollers
(`downloads.stream.*`) restart onto edited sources within a scan or two
(the watchdog / resident supervisor staleness restart — a FINGERPRINT
change is the trigger), and every area-server-spawned child imports the
sources as they are on disk at that moment. There is no "save, keep
editing, check at the end": the tree is live the instant a file is
written.

- Land a batch IMPORT-COMPLETE: add the export / the new module before
  the importer that needs it; never leave a name imported but not yet
  exported across two edits.
- Run an import check of every touched module in ONE fresh interpreter
  right after the batch (a `temp_scripts/` script looping
  `importlib.import_module` over them + the residents that import them)
  BEFORE moving on — `py_compile` / pyflakes do NOT catch a missing
  import.
- Why it matters (2026-12-05): a runner edit imported a name before its
  package exported it; the staleness restart spawned
  `downloads.stream.csindex.price` onto the broken graph, it crashed
  three times in a row and the supervisor's crash-loop guard backed it
  off — a resident down for ~25 min over a typo fixed 5 min later.

### Entry points (`__main__.py`)

Every new `__main__.py` starts with the cudf.pandas activation, before the
first pandas import anywhere in the module graph:

```py
# cudf.pandas activation — must run before pandas first import
from _common.df_utils._activate import activate
activate()
```

Every `__main__` accepts `--force`. MANDATORY for every NEW
service/pipeline at set-up time: implement BOTH modes from day one —
the whole force rebuild (`--force`: purge the old rows for the scope,
then regenerate everything) AND the default incremental missing-date
build (query the target table's primary keys, typically
`(date, code[, ...])`, compute which dates are MISSING, generate only
those). Incremental missing-date fill is the default run mode because
these pipelines run daily over large histories; the force rebuild is the
always-available escape hatch. Never deliver a new pipeline with only
one of the two.

- Without `--force` (default): incremental missing-date build —
  detect and generate only the missing dates.
- With `--force`: whole rebuild — purge + regenerate the full scope.

### Archives are downloads-only — a build is never an archive (MANDATORY)

User-directed 2026-12-04 ("the archive is only for downloads; remove
build archive; for builds only implement missing date data builds"):

- **"Archive" is a DOWNLOADS concept.** An archive is a full-history
  backfill of SOURCE data — the `archive.py` once job of a downloader
  package, registered in `downloads_once.json` (`service_config` freq
  `once`; it may use a different source than the daily tail GETs — see
  `new-dataset-setup`). It exists only under `downloads.*`.
- **A build has no archive form and no archive task.** A build that
  produces dated data is ONLY its missing-date build (the two modes
  above): every run computes what the target is missing and builds
  exactly that. Its first run over an empty target fills the whole
  history (everything is missing) and each later run fills only the new
  dates — the history fill IS that first run, done MANUALLY — a manual
  trigger of the owning build through its area server's jobs API (the
  `service-run-trigger` skill; resumable — a stopped run continues from
  the stored rows), never a `once` task registered in orchestration for
  the backfill. Never name a build `*_archive`, never register one as an
  archive step in a `builds_*` tier.
- **Never scope a missing-date build to a recent-date window** (a
  "last N days" plan): an older gap — a provider timeout weeks ago —
  must converge on a later run, which only the full missing-date
  computation does. Keep the incremental READ cheap (filter on the
  target's key) instead of narrowing the plan.
- `freq: once` in a build's service_config is for genuinely one-time
  SET-UP builds only (`builds.classification`, `builds.sec_info` —
  static targets that never gain dates), not for a dated-data build's
  history fill.
- 2026-12-04 conversion: the former once-archive builds
  `builds.text.{debt,industry,macro}_news_archive` (builds_once steps
  3-5) became the daily missing-date builds
  `builds.text.{debt,industry,macro}_news` (news_daily steps 5-7) on the
  shared engine `builds.text.qa_news_base`.
- **2026-12-16, user-directed — the `--archive` RUN MODE (a different
  thing from the archive-task ban above):** every builds.* / analysis.* /
  strategy.* entry point declares `--archive` (default False —
  `_common.archive_compare.add_archive_arg` on the parser actually
  parsed; `DataPipeline.parse_argv` validates centrally, mutually
  exclusive with `--force` / `--date`, exit 2). Enabled, the task
  compares its SOURCE-OF-RECORD data — the staged csv/md files under
  `temps/` for builds that read them, the UPSTREAM DB TABLE for the
  DB→DB analysis/strategy tasks — against its target table(s) over the
  FULL history (every missing record anywhere, not just the newest
  dates, plus a value comparison where the source carries the target's
  value columns), then computes exactly missing ∪ divergent and
  upserts; db-only rows are reported, never deleted. It is a run MODE
  of the existing missing-date build — never an archive build/task, no
  tier registration (the rule above stands). Engine + adapters
  (`CsvSourceAdapter` / `CallableSourceAdapter` / `DbSourceAdapter`) and
  the per-task wiring contract: `_common/archive_compare.py`; fetch
  views: `database/sql_views/_common/archive_compare/`. Where a task's
  own planner already IS a full-history per-key anti-join at finer
  admission predicates than the engine expresses, the wired archive mode
  may run that same plan with the reason logged (risks / valuation /
  options / oracle_signals precedent) — never fabricate a comparison
  where no clean source→target mapping exists.

### Throttle backoff — T+1 after a source-throttled run (MANDATORY)

User-directed 2026-12-05: "if last time got 429 or 400 or other err that
repeatedly failed indicative of too many requests, wait t+1 day to start
again". Applies to the three PE services (`downloads.index.csindex.pe`,
`downloads.stock.sse.pe`, `downloads.stock.sse.pe_latest`).

- **The verdict** (`downloads/_common/gating.ThrottleVerdict`, judged off
  the proxy's `RequestTally`): 3+ answers of 400/403/429, or one of
  those followed by a host block, or 10 failures in a row of any kind. A
  healthy sweep never trips it (scattered one-off failures, and a
  source answering "no data" with HTTP 200, are not failures).
- **At the verdict the sweep STOPS** — the remaining items stay missing
  for the next start; never keep paying requests into a source that is
  rejecting them. A non-JSONP / error-page body served with HTTP 200 is
  a 403-class failure (`proxy.record_error`), not a crash.
- **The exit is the ledger**: `monitor.service_audit.exit_reason`
  carries `'source throttled: ...'`; the exit's China date is day T and
  the service's next start is held until T+1
  (`_common/throttle_backoff.ThrottleBackoff` — one read every start
  passes, whichever surface fires it). The T+1 start is the retry: a
  cadence gate stands aside for it.
- **Normal vs non-normal exit** — the two weekly sweeps exit NON-normal
  (exit code still 0, so the orchestration runner counts the step done)
  so the weekly gate, the arrangement and the non-daily freshness check
  all keep the sweep outstanding; a start the backoff holds is a
  non-normal no-op for them too. `pe_latest` exits NORMAL with the same
  marker: it rides `downloads_daily`, and the nightly stage gate blocks
  the BUILDS over a daily-tier service without a normal exit — never
  mark a `downloads_daily` step non-normal for a throttle.
- `--force` (and `--code`) bypass the backoff like the weekly gate —
  an explicit operator run. Never hand-restart a throttled PE service
  the same day.

### After-close sources target the newest PUBLISHED session

A downloader of an after-close feed names its default target with
`_common._holidays_and_weekdays.expected_publish_session(eod_hour=…)`
(time-of-day aware) — never `last_business_day(date.today())`, which
names the SAME day before the feed has it. 2026-12-05, the SSE PE
sweeps: every 07:15 and 16:05 fire asked for rows that did not exist
yet, burned 154–476 requests each, and — the universe being
importance-ordered — starved the SAME first ~90 stocks every such
evening run. An explicit `--target-date` stays the operator override.

### A missing-date plan covers the whole gap, bounded

A "latest missing date" step (the first gap walking back from the
target) never revisits a date below a file's newest row — a day missed
once stays missing for good. Plan EVERY missing session of a bounded
trailing window per key (newest first, capped per sweep, the window and
cap stated as named constants where they are passed): a frugal nightly
sweep may stop at a key's first no-data answer, the weekly sweep is the
thorough repair (`downloads/stock/sse/pe/__main__.py`:
`_missing_tail_dates`).

### A `--code` run scopes EVERY candidate read to that code

A DB-driven candidate read that is only date-scoped re-evaluates every
OTHER code's rows on that date, while the run's frame — and anything
derived from it, like the PE loss-maker marks — carries the one code.
Filter the candidates to the code filter. (2026-12-05:
`builds.stock --date … --code …` re-estimated 32 other stocks' rows.)

### Dataframes — cudf GPU-first preference

cudf.pandas is active in every pipeline (`activate()` above), so the
LAYOUT decides what runs on GPU. Load the `cudf-dtypes` skill BEFORE
writing or refactoring any dataframe code — its compute-layout table
and dtype rules are mandatory, not advisory. Short form:

- Whole-frame pandas is the default: grouped rolling / shift / diff via
  the shared `_common.df_utils` helpers (`grouped_rolling_agg`,
  `grouped_shift`) and elementwise `where`-chains run on GPU; prefer ONE
  whole-frame grouped pass over per-group compute loops.
- Plain host numpy is allowed ONLY as one per-group boundary core for
  gather/index algorithms (positional gathers, sparse tables, 2D grids,
  DB array-literal building) — unwrap once via `host_array`, materialize
  via the REAL DataFrame ctor, and document the boundary.
- NEVER build mid-flow hybrids (`pd.Series(host_ndarray, index=...)`,
  `Series.take(host_positions)` between GPU ops) — cudf.pandas returns
  garbage-length Series for that pattern (2026-10-02 probes).
- Avoid Python `for` loops and `if/else` branches in dataframe code. Use
  vectorized pandas/cudf operations (`where`, `mask`, `np.select`, `cut`,
  vectorized string ops, etc.). Loop only when no vectorized form exists.
- A dataframe refactor must A/B-verify: identical per-code md5 of the
  output tables AND no new `[cudf fallback]` signatures.

### Class-first Python — pydantic classes over static functions

Implement backend Python object-oriented: classes are the preferred
shape, loose module-level static functions the fallback (tiny pure
helpers, throwaway `temp_scripts/` study scripts). State and behavior
live on the class; pydantic (v2, in the conda env) is the preferred
base for typed structures:

- Pipeline steps / stages / engines: a class with typed fields for its
  params and a `run()`-style method — the established patterns are the
  signal family engines (`engines/rule_base.py` ABC), the calibration
  derivations (`BoostDerivationBase`), and the deep-agent `Tool` /
  `SkillBook` objects. A new capability is a subclass, never a branch
  in shared code.
- Typed payloads crossing module boundaries — configs, rule/label
  carriers, DB row contracts, API/service request+response bodies — are
  pydantic `BaseModel`s (validate with `model_validate`, emit with
  `model_dump()`), not loose dicts.
- Keep it cudf-compatible: classes CONFIGURE and HOLD frames; pydantic
  models never ride inside frame compute (no per-row model objects) —
  row materialization stays at the write boundary
  (`sanitize_for_db_insert` / `model_dump()`).
- Existing function-only modules follow the preference when next
  touched; don't mass-refactor working pipelines for the sake of it
  (any refactor still passes its skill's A/B bar).

### Typing and naming

- Give every variable a concrete type — never settle for `Any`. When a type
  is not determined, study the data flow; if needed split the function into
  smaller functions so each variable's type is deterministic. Do not write
  union-of-options types as an escape hatch.
- Names in English, `snake_case`.

## Database

- Before writing ANY DB write code, check `_common/db_commons/` for an
  existing helper (connections, upsert/copy, sync/async ops) and use it.
  Helper choice, write-size discipline (no bulk machinery for simple
  study), and the <10-sample study budget follow the `db-sql-write` skill.
- Pure SELECT reads (pipeline SOURCE fetches over stats.* / other
  pipelines' tables, ad-hoc studies) ride the LAG-GATED routed read path
  of `_common/db_commons._router` (`read_target_async()`,
  `get_routed_connection(_async)`, `read_pool_async()`; the DataAnalysis
  base opens `self.read_conn` per run): replica while its WAL backlog is
  ≤64MB, else primary, with a one-time primary retry on replica
  unavailability. Own-target bookkeeping reads, mixed anti-join
  planners, read-after-write summaries, temp-table steps and writes stay
  on the write connection (details in `database/REPLICA_SYNC.md`).
- For DB schema/query changes, implement SQL first (files under
  `database/sql/`), then bridge to Python only if needed.
- ALL DB SQL lives in SQL files, never inline in logic — Python
  pipelines and the UI API alike. Reads are `database/sql_views/` SELECT
  templates rendered by `_common.sql_views.render_sql_view` (feed the
  returned `(sql, params)` pair to the db_commons read path); custom
  parameterized writes are `database/sql_writes/` action files (Python:
  `_common.sql_writes.render_sql_write` / `load_sql_write`; the TS API:
  `loadSqlWrite`). Logic
  keeps only arg names and row mapping. Layout and slot conventions:
  `database/sql_views/README.md` and `database/sql_writes/README.md`.
- No `CASE` / `CASE WHEN` anywhere in a query — not just SELECT maps;
  the syntax is bad for performance (per-row conditional evaluation
  defeats index use and re-runs the same branch logic on every read;
  user-directed 2026-12-06: avoid it altogether). When data needs that
  kind of conditional distinction, fix it at SQL DESIGN time, never in
  the query: add a column that distinguishes / partitions the data
  (typically a smallint type/kind code per `db-smallint-type-codes`),
  and do the computation in Python — the owning pipeline classifies
  each row once at write time and stores the segregated data, so
  queries filter on the plain column.
- Value mapping and decoding still always come from the index: the
  `static.label_dim` scalar subquery / join on `(domain, code)` (TS
  renders it with `labelDecodeSql(domain, col)` as a `sqlFrag`
  fragment arg; Python decodes host-side via
  `_common.labels.decode_codes`). When a value that needs a label is
  missing from the index, fix it in SQL — add the row to its domain's
  INSERT file under `database/sql/static/label_dim/` plus the
  Python/TS mirrors (`db-smallint-type-codes`), never inline a CASE
  map in the query.
- One-time SQL (migration ALTERs, backfills, renames, legacy-row DELETEs,
  temp-table rewrites) runs ONCE from a `temp_scripts/` script and is
  never parked in `database/sql/` — fold its effect into the original DDL
  definitions so the schema files stay canonical and re-appliable. Seed
  INSERT files are the exception: they are the initial population / source
  of record, so they stay under `database/sql/` (details in the
  `db-sql-write` skill).
- Reads for incremental work filter on the table's primary key
  (typically dates plus codes) so tasks only process missing data.
- PASS THE SCOPE YOU ALREADY HOLD (user-directed 2026-12-08, the
  slow-SQL audit): when a caller knows a narrower candidate set (the
  rows' own dates, the held/target dates, a code list), bind it into the
  query (`date = ANY($2)`, `code = ANY($2)`) so an existing PK/index
  seeks instead of scanning — the shared missing-dates probes re-read
  whole 61 GB tables because the SQL ignored candidates the caller
  already had. Only bound by sets that cannot change the answer (a
  subtraction can only miss among the candidates). When NO candidate set
  exists (whole-universe date axes, checks), serve it with an index
  instead — never fake a bound with the full universe.
- CHECK VIEWS / RESIDENT QUERY FILES are live production SQL — never
  leave a debug wrapper (EXPLAIN / EXPLAIN ANALYZE / LIMIT-for-study) in
  a rendered view file: the 2026-12-07 07:00 daily check fired on a view
  carrying a leftover `EXPLAIN ANALYZE` and executed it for 7.8 HOURS,
  wedging the maintainer with no audit row. Study EXPLAINs belong in
  `temp_scripts/` scripts against a `statement_timeout`-guarded
  connection — plain `EXPLAIN` first on big tables; `EXPLAIN ANALYZE`
  (TIMING OFF) only when bounded well under the timeout. Check
  connections run a statement_timeout (daily_check `_CHECK_STATEMENT_TIMEOUT`)
  and the pass a wall-clock budget (`_PASS_BUDGET_S`) — keep them that way.

## Running and testing

Run Python tasks through WSL:

```
wsl -d Ubuntu-22.04 -- bash -lc "source ~/miniconda3/etc/profile.d/conda.sh && conda activate base && cd /mnt/e/oxpicious-trading && python -m <task>"
```

For a new feature that needs testing, add `--sec-type index` so only index
data is processed, and `--codes test` for the quick pass over the 10 named
test indices (see "Run scope" above); if the feature involves margin, use
`--sec-type etf` instead. The real run — and every nightly chain — is the
full universe (no `--codes`); never leave a test scope in a tier file
or a default.

The WSL `python -m` route above is for throwaway scripts, one-time SQL
and similar — a run whose purpose is to POPULATE or FIX data is triggered
through the owning area server's jobs API instead, then verified against
the monitor's catch-up (user-directed 2026-12-05; the
`service-run-trigger` skill is the how: `POST /jobs/run` contract, the
UI entry points, the incremental-only args rule, the service_audit /
heartbeat checks).

### Halting computation-intensive services for dev work (sanctioned)

User-directed 2026-12-15 ("in maintainer add a request api, halt …
update dev skill that it is ok to let maintainer to halt some
computation-intensive processes (typically non-downloads services)"):
when dev / study work needs the machine (GPU / RAM) and the
orchestration's computation-heavy stages are hogging it, the agent MAY
pause them instead of waiting hours — `POST http://127.0.0.1:8775/halt`
(the maintainer's HALT face, `server_cluster/maintainer/halt.py`;
details in the "Halt a scope into the queue" section of
`scripts/orchestration/README.md`). Body:
`{"scope": "non_downloads", "resume_after_min": 60}` — scope is
`all` | `downloads` | `non_downloads` (the default) | a dotted service
prefix (`builds.text`). The running tasks of the scope stop at their
owning servers and sit in the Monitor UI's to-run queue; the task
engine holds the scope's due tasks meanwhile (`GET /task-plan` shows
state `held`), and everything resumes through the queue when the halt
lifts (the default 60 min meets the queue's 1h failure backoff after
the stopped exits; `POST /halt/resume` lifts early — the chain passes
retry at once, the queue driver at the backoff's boundary). DEFAULTS:
halt `non_downloads`, never `downloads` (the downloads are the fleet's
data plane and mostly IO-bound — pausing them starves every later
stage); pick the narrowest scope that frees what the work needs (a
dotted prefix over `all`); the pipelines are incremental, so a
re-run picks up where the stop interrupted. A maintainer restart
lifts every halt (in-memory registry).

A pipeline run produces or refreshes the data a change needs — it is not
the test itself. To test a change, send the request from the UI and check
the logs (see Verification); never write an ad-hoc Python script that
imports and calls the changed code directly.

Throwaway scripts and their outputs (console output, screenshots) go in
`temp_scripts/`.

Pending bugs found while running anything manually get a CAUTION row
(`monitor.caution_log`, the Monitor → Cautions tab) — never a loose note:

```
wsl -d Ubuntu-22.04 -- bash -lc "source ~/miniconda3/etc/profile.d/conda.sh && conda activate base && cd /mnt/e/oxpicious-trading && python -m _common.caution_log --service builds.index.daily --severity warning --title 'one-line issue summary' --detail-json '{\"key\": \"context\"}'"
```

(source=manual; resolve it in the Cautions tab once fixed. Service errors
and AI-found suspicions are recorded there automatically — abnormal
pipeline exits via `_common/service_heartbeat.py`, orchestration step
failures, maintainer job crashes, the data_viz API's own unhandled
errors + never-started py-runner runs, and the deep-agent suspicion
seams — all through the fire-and-forget `_common/caution_log` /
`data_viz/api/services/caution-log.service.ts` writers; recurring issues
dedupe onto one open row.)

LLM-touching tests and probes (deep agents, langgraph) run on the DUMMY
LLM double — `test/dummy_llm` at the project root (`DummyLlmProvider`
in-process: matched request → the feature dataset's canned reply; the
kg/jev cucumber assertion datasets live in the sibling
`test/dummy_langgraph`), or `--provider dummy` for
HTTP-sim against the resident local-model host's dummy-1 model
(default endpoint http://127.0.0.1:8767/v1/chat/completions, rate-limit
error injection via its POST /control) — zero provider spend,
deterministic; details in `deep-agent-blueprint`.

## Verification — send the request from the UI, check the logs

After implementing a change, test it by sending the request from the UI
and checking the logs — NOT by directly testing in Python. Every UI-test
request is sent from the browser into the real stack and lands on the
RESPECTIVE SERVER — the Express API (via the Vite proxy) for `data_viz`
pages, which itself delegates Python work to the respective
`server_cluster/` area server (ports in `server_cluster/cluster_config.json`:
llm 8767, downloader 8769, builder 8770, analyzer 8771, strategist 8772,
monitor 8773, config 8774, maintainer 8775) — the same no-cmd rule the
py-runner already enforces server-side. Never send a test request by cmd:
no `curl` / `node fetch` / ad-hoc Python HTTP one-liner from the shell;
if a scope has no UI entry point, send it from the open page's own
context through the browser tooling (the `ui-test` fallback). Exercise the
feature in the browser (Vite at http://localhost:5173; Express API at
http://localhost:3001 via `npm run server:dev`, or `npm run dev` for
both) so the request flows the real path (Vite proxy → API route → SQL →
pipeline-produced rows), then check the logs that request produced: the
Express server's stdout — the terminal / background task running
`npm run server:dev` (`console.log`/`console.error`; route hit, SQL
errors, stack traces) — and the browser console. Never verify by
importing/calling the changed Python code from an ad-hoc script, and
never substitute a `python -m` run for the UI path — pipeline runs
produce data (see "Running and testing"), they are not the test. Reading
the code alone is not verification either. The `data_viz/` tiers (UI
request + payload/log assertions, then one screenshot pass) are in the
`ui-test` skill.

## React UI (`data_viz/`)

Standard React + Vite project — write idiomatic React, not ad-hoc DOM code.

- Before writing a new component, check the shared ones and reuse them:
  `data_viz/src/components/` (charts, filters, tables, buttons) and
  `data_viz/src/shared/`. If a piece you wrote would serve multiple pages,
  migrate it into a shared directory instead of duplicating it.
- ANY chart work (new chart component, option builder, chart tooltip/colors)
  follows the `ui-charts` skill: inherit the base-chart kit in
  `data_viz/src/shared/charts/base-chart/` (BaseChart props/chrome/states,
  baseChartOption preamble, useChartThemeMode theme) — never hand-roll chart
  chrome, option preambles, or theme reads.
- Import specifiers are alias-absolute or same-directory relative — never a
  receding `../` chain. Same directory → `./sibling`; anything else → the
  tsconfig alias: `@/` (`src/`), `@shared/` (`shared/`), `@api/` (`api/`).
  Both runtimes already resolve the aliases (Vite via
  `vite-tsconfig-paths`, the Express API via tsx reading the same tsconfig),
  so there is nothing to configure and no reason to climb: a
  `../../`/`../../../` chain breaks on the first file move and hides where
  the imported code actually lives. Alias specifiers carry no extension
  (`@api/lib/sql-views`); same-dir relative ones keep the tree's style
  (extension-less in `src/`, `.js` in `api/`). New/edited import lines
  follow the rule — don't sweep-migrate old files, and don't keep an old
  chain on a line you are already rewriting.
- If a page file has grown too large, refactor it into a directory of smaller
  files (page dir with subcomponents/hooks), reusing shared components as you go.
- ANY control that loads new data on click (refresh, window / order / sort /
  filter toggles) shows a spinner while the fetch is in flight — also during a
  refetch where stale rows stay on screen (never a silent reload): surface
  `useChartData`'s `loading` as a MUI `CircularProgress` beside the control or
  in the panel header, or pass `loading` through to `BaseChart` for chart
  panels (its mounted-chart corner spinner handles the overlay).
