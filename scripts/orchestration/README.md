# Orchestration step files

One JSON per tier under `scripts/orchestration/` — the registry of
`python -m` steps for the nightly pipeline. The tier files are consumed
by THREE surfaces (one registry, three front-ends):

1. **The maintainer's nightly chain** (the schedule owner since the
   2026-11 sh retirement): `server_cluster.maintainer`'s
   `nightly_pipeline` job fires at 21:00 Asia/Shanghai on every
   A-share TRADING day (the whole pass skips on non-trading days;
   `MAINTAINER_PIPELINE_AT` env overrides the time) and drives the
   tiers serially — each tier run through the monitor area's
   orchestration runner over HTTP.
2. **The monitor area's runner** (the executor):
   `server_cluster/monitor/orchestration.py` — `POST /orchestration/run
   {"file": "<tier>"}` runs one tier's steps on the per-source
   schedule (a real `python -m` child per step through the area's run
   registry). The data_viz OrchestrationPage proxies this (`POST
   /api/monitor/orchestration/run`).
3. **The read side**: `server_cluster.config` (port 8774) serves the
   files as JSON; the Express API's `orchestration.service.ts` reads
   them for the UI inventory.

The former sh drivers (`main_run.sh` → `scripts/<tier>.sh` →
`scripts/run_steps.sh`) are retired — the schedule and guards now live
in the maintainer job (`server_cluster/maintainer/pipeline.py`).

## Schema

Top-level keys are the step numbers. Each step:

- `script` — the `python -m` module to run.
- `src_host` — optional query-destination host group (e.g. `sse`,
  `szse`, `bse`, `huatai`, `efunds`, `eastmoney`) of the **per-source
  schedule**: a step starts as soon as its host is free, and no two
  in-flight steps of a run share a host (their anti-bot pacing stays
  serial). A step WITHOUT `src_host` takes the SERIAL slot — it runs
  alone and nothing runs beside it (the escape hatch for
  must-stay-serial steps: `downloads_once`'s heavy bulk DB writes,
  every non-download tier — whose steps therefore run one at a time in
  step order, as before). The host group follows the
  external_request_config URL netlocs (registrable-domain family, so
  `yunhq`/`query`/`www` of sse.com.cn are one `sse`), including the
  code-level hosts the request-config tree does not carry
  (`futures.sgx_a50` → `eastmoney` klines, `futures.hkex.msci_a50` →
  `hkex`, `index.bse.composition` → the CSI co-published `csindex`
  autofile, `downloads.macro.ai_daily` → `zhihu`, its embedded
  topic-search phase).
- `after` — optional explicit ordering: the `script`s of steps of the
  SAME tier file that must exit before this one starts, whatever
  their exit code (a failed dependency does not strand its dependents;
  a dependency the arrangement skipped counts as exited). A name
  outside the file is a 422 at plan time — a single-tier run cannot
  wait on another tier's; a cross-tier order belongs to the chain.
- `not_before` — optional publish gate, `HH:MM` Asia/Shanghai: the
  step holds until the clock passes it. Honored only while the gate is
  within `ORCHESTRATION_NOT_BEFORE_REACH_S` (default 3h) AHEAD of now:
  the 16:00-era nightly fire waited out the 17:00 CSI gate 30-60
  minutes out, but a run far from it — the 07:15 back-fill, a midday
  manual run, the 21:00 fire long past a 17:00 gate — is not the pass
  the gate was written for and starts at once.
- `can_be_parallel` — `false` for every step today; legacy flag.
- `args` — optional CLI args list (e.g. `["--options-eod"]`).
- `note` — optional ordering/dependency comment, ignored by the runner.

File position (the step number) delays nothing — it only breaks ties
among the steps admissible at the same moment.

## Run semantics (run_steps semantics, unchanged)

Per-source schedule: the runner admits each step the moment its
`after` dependencies have exited, its `not_before` gate has passed and
its host is free (each still a real `python -m` child through the run
registry — the registry dedupe, per-service `max_parallel` claims and
single-instance file locks all still apply), polling the in-flight
children to their exits while later steps flow in as slots free up.
The concurrent-children cap (`ORCHESTRATION_MAX_WAVE_WIDTH`, default 8
— the former wave width, kept as the RAM / DB-write bound) bounds the
run. There is no wave barrier: until 2026-11-28 the tier was cut into
consecutive waves that each drained fully before the next opened, so
one slow step idled every other host (that morning a 2h40 news crawl
held nine steps on nine idle hosts). A step whose resource pre-check
fails is QUEUED, not failed (state `queued_resource`, `retry_at` = its
next try), and the tier stays `running` until it resolves: RAM short
(exit 12) is tried again after `ORCHESTRATION_RESOURCE_RETRY_DELAY_S`
(default 600 s — RAM frees only as other processes exit), a first VRAM
short (exit 11) at once after the model host offloads, and every repeat
after the delay; past `ORCHESTRATION_RESOURCE_RETRY_MAX` retries
(default 5) the step counts as failed. Retried steps re-enter the SAME
schedule, so two same-host steps never retry concurrently.

The publish gates exist because three sources publish after the 16:00
fire, and under the old waves two of them were protected only by
accident of step order:

- `downloads.stream.sse.price --options-eod` — `not_before "16:35"`:
  the post-close tstyle snapshot publishes ~16:29.
- `downloads.index.csindex.price` — `not_before "17:00"`: the sweep
  resolves its expected session ONCE at start against its own
  `EOD_EXPECT_HOUR` 17, so a run started at/after 17:00 expects TODAY's
  session (same-night CSI frontier) where an earlier start expects the
  previous one. Cost: the tier's long pole starts 17:00 instead of
  ~16:45 — about 15-20 minutes later than the 2026-11-26 timeline.
- `downloads.futures.hkex.msci_a50` — NO gate: its same-day report
  publishes ~21:18 HKT, far outside the reach, and the module is
  written to skip a not-yet-final date (404) and let a later run pick
  it up; a 21:20 gate would hold the whole tier — and the builds —
  past 21:20 every night.

A step's failure never aborts the batch or tier (monitoring is
alert-only); the run ends `failed` if any step failed. A tier that
exceeds the maintainer's wait cap (`MAINTAINER_PIPELINE_TIER_TIMEOUT_S`,
default 6h; `news_daily` 12h) or whose run the monitor loses TWICE
ABORTS the chain — dependents never run on partial inputs; the steps'
incremental guards self-heal on the next night's fire or a manual run.
An interrupted chain resumes from its state file
(`server_cluster/_state/nightly_pipeline.json`) when the maintainer
restarts.

## The chain survives restarts (2026-11-28)

The 2026-11-27 chain died of restarts: a `_common` source edit at 18:37
made the supervisor flag every resident stale, the maintainer and the
monitor restarted under the running pass, the chain's next status poll
hit the rebooting monitor (`Connection refused`) and ABORTED with 13
tiers never run — and nothing re-drove it (218 staleness restarts
followed before midnight). Four rules now hold:

- **The monitor's restart window is ridden out.** A chain poll that
  cannot REACH the monitor (transport-level — connection refused while
  the supervisor respawns it) is retried for
  `MAINTAINER_PIPELINE_MONITOR_UNREACHABLE_S` (default 600 s) before it
  aborts; the same tolerance covers the in-flight read that opens a
  tier. A poll the monitor ANSWERS (404 — its run table was wiped)
  takes the lost-run recovery as before.
- **Stale-code restarts of the monitor and the maintainer are DEFERRED
  while a pass is in flight** (`GET /pipeline/last-pass` → `running`):
  restarting either kills the pass (the chain thread lives in the
  maintainer, the run table in the monitor), so both supervisors — the
  monitor's `ResidentSupervisor` for the maintainer, the stream watchdog
  for the monitor — hold the restart until the pass ends. A dead or
  wedged process is still restarted: liveness outranks the chain. Other
  residents keep restarting on drifted sources as before (the runner
  adopts their detached children).
- **An ABORTED pass re-drives itself** (`AbortedPassRedrive`): after a
  600 s settle delay the maintainer finishes the pass's remaining tiers
  (`finish_incomplete(redrive=True)`), at most 2 re-drives per pass —
  the count rides the pass record across the maintainer's own
  restarts. NOT re-driven: a WAIT-CAP abort (the tier showed it cannot
  finish inside its cap; fix the tier, then `POST /pipeline/finish`)
  and a FAILED pass (every tier ran, some step failed — the step-level
  machinery's: the next night's fire, the cautions job, a manual run).
- **An area server's restart no longer loses its running children.** A
  job child that outlives the downloader / builder / analyzer server
  that spawned it is re-attached by the restarted server under its
  ORIGINAL tag (the run registry keeps a pid → tag ledger under
  `server_cluster/_state/`), so the runner keeps polling it instead of
  abandoning the step after 120 s while the child runs on — the cause
  of four false step failures in two days, each with the next step
  starting beside the survivor. The child's startup hook
  (`server_cluster/_common/child_exit_hook/`) records its true exit
  code in a pid-keyed marker that the registry reads when the child is
  gone: the audit trail alone cannot tell a 0 from a `sys.exit(1)` or a
  resource deferral's `raise SystemExit(11)`, and a clean exit without
  a marker is reported unknown, never assumed a success.

## The task engine: `dependent_prev_task` (2026-12-13)

User-directed ("in service config to consolidate orchestration, every
service config orchestration of a task besides a start time, also has
a dependent_prev_task field, that on all data loaded shall start" —
"check daily task downloads must be of higher priority, for many tasks
are dependent on full daily downloads"): the nightly chain's unit is
the TASK — one (tier, service) pair, a service's every step in that
tier file — no longer the tier file. Code:
`server_cluster/maintainer/task_graph.py` (the graph) and
`task_driver.py` (the readiness rule + the drive loop); the rollback is
`MAINTAINER_PIPELINE_TASK_ENGINE=0` (the tier-serial loop).

**The field** lives in each service's service_config file
(`database/sql/monitoring/static/service_config/…`, right after
`start_time`; reader `_common/service_heartbeat.py
dependent_prev_task_for`). An entry names tasks three ways:

| entry | means |
|---|---|
| `builds.text` | that service ALONE (an entry that is a service name is never a prefix) |
| `downloads.stock` | a rooted dotted prefix — every service under it |
| `downloads_daily` | a bare orchestration TIER name — every task of that tier file (the "full daily downloads") |

`[]` = starts on its own verdict (every `downloads_daily` task, the
news crawls, `database.monitoring`). The tier file's own `after`
ordering is folded into the same graph. Fail-soft: an entry naming no
task is dropped with a caution, a cycle loses its back-edge, a
non-daily task never gates a daily one.

**A task STARTS when all of these hold** (every tick of the loop):

1. OUTSTANDING — the board's to-run-queue test: arranged DUE with no
   normal exit since the arrangement, not live anywhere.
2. ALL DATA LOADED — every dependency is settled (not outstanding, or
   finished in this pass). A dependency that FAILS (non-zero past two
   repair rounds) or is blocked never counts: exactly its own
   dependents are blocked, with a caution — never builds over failed
   downloads, never analysis over failed builds.
3. CAPACITY — every DOWNLOAD runs in the downloads pool, by NAME PREFIX
   whatever its freq (2026-12-13 "downloads type of tasks of
   non-conflicting should run in parallel": no two on one `src_host`,
   inside `ORCHESTRATION_MAX_WAVE_WIDTH` — until then a non-daily
   download classified into the machine pool, and a live weekly PE
   sweep held the machine's serial slot for its whole run, silently
   serializing the once szse reports crawl and the builds behind it).
   Every other task runs in one of two pools by its service_config
   `resource_class`: the machine's SERIAL slot (`gpu`, the default —
   one at a time; `MAINTAINER_TASK_NON_DOWNLOAD_PARALLEL`) or the small
   IO pool beside it (`io` — the cloud-LLM news QA builds, API-bound
   for hours; `MAINTAINER_TASK_IO_PARALLEL`), so the data stages never
   queue behind a rate-limited API call.

**Priority is the start order, not only a give-way rank**: the daily
downloads are the first band (`TaskGraph.band`); within a band the
order is the arrangement row's STORED priority
(`TaskDriver._effective_priority` — the service_config rank plus the
arranger's repair bonus while the row is due on missing data, so
repairs go first), then the chain's tier order and the step number as
tie-breaks. The engine reads no `start_time` — a nightly pass starts
every due task at once. Between passes the proactive queue driver
applies each DAILY task's own `start_time` (plus the 1h rerun window)
— EXCEPT a row whose verdict carries missing-data evidence (db_missing
/ csv_missing / csv_present / check_failed): user-directed 2026-12-13
"if there is missing data/date, should not care about next due, but by
orchestration priority to run soon" — it starts on the driver's next
tick, held only by the 1h rerun window after a clean run and by the 1h
FAILURE BACKOFF after a non-normal exit. The pre-check's expected
session rolls over at each service's own `start_time`, so nothing is
"missing" for a 21:00 stage before 21:00 — only a real hole pulls a
build / analysis / strategy task forward. Every engine start rides ONE
drive group (`task_driver._DRIVE_GROUP`): the chain pass's runs and
the queue driver's never stop each other under the runner's give-way.

**Each task is its own run** on the monitor's runner
(`POST /orchestration/run` with `only_services: [service]` — scope
`tasks` in `GET /orchestration/in-flight`, never adopted as "the tier
ran"). The runner refuses a start that overlaps a step another run
holds (409); the driver then leaves the task to that run and asks again
next tick. A whole-tier run (the UI's tier button, the weekend tiers)
waits the file's task-level runs out before it starts.

**The nightly order is now the config** — and since 2026-12-14 the
dependencies are DATA-FLOW EXACT, not tier-coarse (user-directed
"some builds and analysis tasks do not need full downloads ... a build
task may require all downloads daily to finish which is not
mandatory"; the code-traced mapping that produced the sets is in each
service_config file's `schedule` line): each daily build names the
daily DOWNLOAD services whose files it loads (e.g. `builds.bond` →
shibor / chinabond / chinamoney / cds / the three pboc csvs;
`builds.stock` → the three exchange trend files + `pe_latest` + the
two margin downloads) plus the daily builds whose tables it reads
(`builds.etf` → `builds.stock` for the PE aggregation;
`builds.cross_stats` → `builds.index` + `builds.stock`;
`builds.industry` → `builds.index` + `builds.stock` + `builds.etf`
(the etf_liquidity_margin turnover arm since 2026-12-18);
`builds.market_regimes` → the four basic_stats
builds; `builds.options` → `builds.index` for the cffex underlyings;
`builds.financial_report` → nothing daily). Each daily analysis names
the builds it reads (`analysis.options` → `builds.options` alone;
`analysis.analysis_signals.trend_regimes` reads NOTHING — `[]`) plus the
analyses whose tables it reads (`analysis_signals` → mov_ave_spread /
volatility / market_crowdedness / analysis_composites /
debt_analytics; `risks` → margins /
mov_ave_spread; the pe legs read analysis.pe — produced WEEKLY by
`analysis.pe_and_dividends.pe` since the 2026-12-17 process split, so no
daily dep names it any more — a daily task never waits on a non-daily
one; `news_text_daily` → `text.news_audit`). Until then every build said
`["downloads_daily"]` and every analysis `["builds_daily"]` — the
2026-12-10 audit trail shows the whole builds stage waiting until
00:04 for `downloads.macro.gold_silver` +
`downloads.bond.chinabond`, which only builds.macro / builds.bond
consume. Non-daily downloads stay unnamed (a weekly / monthly /
quarterly / once download is a vacuous dependency by the graph's
daily-only rule — a daily consumer picks its output up on the next
night's incremental run), and the stream residents are named
nowhere (they never count in any gate). `builds.text` → the three
crawls; the QA builds and the `text.*` steps → `builds.text`; the
strategies → every analysis task but the `text.*` line (grep-verified:
no `analysis.*` / `strategy.*` module reads `text.news` or
`llm.llm_qa`). Editing a dependency is a service_config edit — the
Service Config page's "Dependent prev task" field or the JSON itself;
the PUT validates every entry against the service tree and the tier
names.

**Read it live**: `GET /task-plan` on the maintainer (port 8775) is the
engine's read-only evaluation over the daily chain — each task's band,
priority, `dependent_prev_task`, the RESOLVED dependency set
(`depends_on` — the entries plus the tier `after` ordering, resolved
into service names), its row's next scheduled start (`due_at`), state
(`running | ready | waiting | not_due | resident | not_daily`), what it
waits on and why. THE FACE query param picks whose readiness rule the
evaluation answers to: `chain` (the default — the nightly drain, where
a gap-scheduled dependency is still retried first, so its dependent
reads "waiting") or `queue` (the proactive to-run queue's own rule,
where a gap-scheduled dependency's data counts as LOADED — the
arranger cleared it for the queue — so its dependent reads ready,
with the queue's honest hold lines on the held rows: the persisting
gap's next scheduled start, the 1h failure backoff, the rerun window,
the chain-pass charge of a no-cadence task). The two faces differ
EXACTLY there — read `queue` for "why is this queued row not running",
`chain` for "what does tonight's pass run first". A row can claim
"waits for X" only under the face whose driver would actually hold it.
The Monitor UI's Orchestration board annotates its queue rows from the
QUEUE face ("waits for …" / "ready" / the hold lines), and clicking a
queued row draws the horizontal chain graph of its previous dependency
tasks (`data_viz/src/monitor/components/dependency-chain/` — each node
a live-state chip, deepest roots left, the task right, blocking nodes
solid) beside the run-trend history.

**Snapshot sources and the pre-check window**: a pre-check's default
5-session lookback (`server_cluster/monitor/pre_check.py
DEFAULT_LOOKBACK_SESSIONS`) is a gap detector for repairable sources.
A TODAY-ONLY snapshot publisher can never serve an older session, so
there a missed day would stay `csv_missing` forever and hold the row
permanently due (the 2026-12-08 SSE wedge hole did, until the window
slid past it ~12-18). The five SSE snapshot downloads
(`downloads.{etf,index,stock}.sse.trend`, `downloads.options.sse.{price,
risk}`) therefore carry `lookback: 1` in their
`database/sql/monitoring/static/orchestration_pre_checks/` files
(2026-12-13, user-directed): only the latest closed session is
demanded — the only one the source can serve. Deeper holes remain the
07:00 daily check's domain.

### Re-prioritize, clear due status, pick up the queue (2026-12-13)

User-directed ("the maintainer can re-prioritize tasks and clear due
status, etc, and re-arrange to pick up tasks from to run queue"). Code:
the arranger (`server_cluster/monitor/arrangement.py` — the gap memory
and the repair priority), the queue driver
(`server_cluster/maintainer/queue_drive.py`) and the task driver.

**Clear due status — the gap memory.** The arranger used to make a
missing reading the verdict on EVERY pass: a hole the source cannot
serve re-armed its row each time, so the row sat in the to-run queue
for good and every pass sent the task out again. A row due on missing
data (db_missing / csv_present / csv_missing) now carries a per-gap
ledger (`missing_detail -> 'gap'`: `first_arranged`, a `signature` of
the reading's evidence, `scheduled`). Once the task has exited
NORMALLY since that gap was first arranged due and the gap is
unchanged, the gap has PERSISTED through a clean run: the row is
SCHEDULED — not due again before its `due_at`, its next scheduled
start — and the board parks it under "no need" saying so. The schedule
lifts when:

- the reading changes — a new absent session is a new gap;
- a dependency REPAIRS its data: a `dependent_prev_task` task exits
  normally after the dependent's own last success with its own reading
  no longer due on missing data. A dependency that merely ran and is
  still missing data re-arms nothing — the routine evening downloads
  must not send every hole-carrying downstream task out once more.

The scheduling is for the QUEUE. The chain passes — the nightly chain
and the 07:15 backfill, the systematic retry points where a
late-publishing source's session lands — still retry a scheduled gap
(the task driver reads the ledger's `scheduled` flag in drain mode).

**Re-prioritize.** While such a row IS due the arranger stores it at
its service_config rank + `REPAIR_PRIORITY_BONUS` (50): the board's
to-run queue sorts by the stored priority and the task engine starts
by it, so repairs run first. The give-way rank is untouched (the
runner reads it off service_config, never off the row), and a repaired
non-download (70 + 50) still ranks under every plain daily download
(170) — downloads first holds.

**Pick up the queue — the queue driver** (`proactive_queue`, every 10
min) re-arranges the chain's tiers on EVERY pass (round the clock — a
missing-data row can appear at any hour) and starts every outstanding
task each as its own task-level run, in queue-priority order inside its
pool, non-conflicting downloads in parallel (width cap + one slot per
source). The universe is the WHOLE chain (2026-12-13 "downloads type of
tasks of non-conflicting should run in parallel and on last time not
started due (past due) should just start as long as detected by
maintainer orchestration"): every daily-chain task, PLUS every
`downloads.*` task of the non-daily tiers past its boundary — the
weekly CSIndex PE sweep, the once szse reports crawl — by name prefix
(`TaskSpec.is_daily_download` would exclude them: it is the
DAILY-download rule). A non-daily task that is not a download (a
semiannual build, the monthly analysis review) stays the chain's own
charge. Past-due starts on the detection tick: a DAILY row once its
own `start_time` boundary has passed, a weekly / monthly / once row as
soon as its row reads due; a step whose tier file carries its own
publish gate (`not_before` — the 17:00 zhipu / gov news steps) starts
all the same and the runner holds the step until the gate (the
detection is the driver's, the timing stays the step's). It stands
down only for the 30 minutes before the chain's fire; beside a chain
pass (running, or an interrupted record the startup resume owns) the
drive narrows itself to DOWNLOADS — the builds / analysis / strategy
work is that pass's own charge, in its order. The weekend rule is
DAILY-ONLY (the 2026-12-12 directive says "daily only"): on a weekend
/ holiday the daily-freq tasks need missing-data evidence, a weekly /
monthly / once download past its boundary starts all the same. A task
with no cadence window (`occasionally` — `database.monitoring`) is due
every pass by definition and stays the chain pass's own charge.

**Arrange now** (the board's button) is allowed while a chain pass runs
once the monitor is on the 2026-12-13 arranger (the in-flight face's
`task_runs` flag vouches for it): the arranger serializes passes
itself, the task engine retries a turned-away arrange, and the gap
memory means a manual pass re-arms nothing the pass already ran. On a
monitor not yet restarted onto it the route still answers 409 — that
arranger re-arms every holed row, and the chain's stage gate would read
the rows the pass just ran as queued again.

**Read it**: the plan rows (`GET /task-plan`) carry the queue priority
and a `missing_data` flag (a repair row); the board shows a "repair"
chip on such a queued row and "repair priority" on its why-due line.

### Halt a scope into the queue (2026-12-15)

User-directed ("in maintainer add a request api, halt, by which
maintainer can pause currently running services and put them in queue,
it can takes scope what kinds of services to pause, such as only move
non downloads services to queue"). Code:
`server_cluster/maintainer/halt.py` — the registry + the stop executor
+ the routes on the maintainer (port 8775); the drivers read the same
registry (`server_cluster/maintainer/task_driver.py`).

**`POST /halt`** takes a SCOPE — `all` | `downloads` | `non_downloads`
(the default: the computation-intensive stages — builds / analysis /
strategy, the GPU / RAM / DB-write work) | a dotted service prefix
(`builds.text` = that service alone if it is one, else everything
under it; a bare tier file name is refused, 422) — plus
`resume_after_min` (default 60) and `source` (the trail's face).
`GET /halt` reads the live halts; `POST /halt/resume` lifts one (or
all). The face exists for the developer's "the machine is mine for an
hour" ask: halting the non-download stages is SANCTIONED operator /
agent behavior, and the downloads keep flowing under a
`non_downloads` halt.

**What it does, in order**: (1) the HOLD registers first on the
registry — from that instant every driver tick reads the scope's
tasks `held`: never started while the halt lives (the freed capacity
goes to the work outside the scope — under `non_downloads`, the
downloads), a run the stop leg stopped settles `held` (never a repair
round, never a failure — the exit is the halt's), dependents wait
behind the held mark, and `GET /task-plan` shows state `held` with the
scope and the resume time. (2) the STOP leg walks the monitor runner's
in-flight runs (task-level and whole-tier alike), and every RUNNING
step of a matching service is stopped at its OWNING area server
(`POST /jobs/{tag}/stop` — the runner's own give-way stop face;
SIGTERM → grace → SIGKILL; the entry tags come off the runner's own
per-step records, no arithmetic). Residents are never halt targets (a
stream poller's life is a RECYCLE, not a queue row), and an ad-hoc
run outside the runner (a singleton run, an `analysis-run` child) is
not one either — stop those from their own pages. (3) THE QUEUE
RE-ENTRY: a stopped child closes its audit row NON-normally, so its
arrangement row keeps reading due with no success since — the task
sits in the Monitor UI's to-run queue. The 1h FAILURE BACKOFF stands
in front of the re-run (a stopped run is a non-normal exit), which
the default `resume_after_min = 60` dovetails exactly: when the halt
lifts by itself the next queue tick re-runs the tasks unheld. Lifting
EARLIER re-opens them to the drivers at once — the chain passes (the
nightly chain, the 07:15 backfill) retry a due row immediately, the
queue driver at the backoff's boundary. `resume_after_min: null`
holds until an explicit lift. The registry is IN-MEMORY like the
runner's own run table — a maintainer restart lifts every halt (the
backoff and the idle gates still guard the machine) — and the action
lands an info row in the Cautions tab beside the runner's honest
step-failure cautions for the stopped steps.

A halt is ALLOWED mid-chain-pass — pausing the nightly chain's
computation-heavy stages while it runs is the face's primary use: the
pass continues with what is outside the scope, the halted tasks settle
`held` (the pass record's tiers read `not_run` / `failed` with a
"halted by operator" detail, and `remaining` lists them for the
finish / re-drive machinery), and the queue pickup resumes them after
the lift. The pipelines are incremental: a re-run picks up where the
stop interrupted.

## Stage gates: downloads → builds → analysis → strategy

The DAILY rule (user, 2026-12-04: "set all builds start from after all
daily downloads have finished every biz date, then analysis is after
builds" — "only daily needs to follow the rule, not for non-daily
tasks"): the daily builds start once the daily downloads are finished,
analysis once the builds are, strategy once analysis is. NON-DAILY
tasks are not part of it — a weekly / monthly / quarterly / semiannual
/ once download neither gates the builds nor delays them ("What runs
when" below).

Two things that did NOT hold, closed by the STAGE GATES (`StageGate` in
`server_cluster/maintainer/pipeline.py` — before analysis and before
strategy 2026-11-28; before builds 2026-12-04):

- a tier whose step FAILED let the chain walk on into the next stage
  (only an orchestration error aborts a chain — a failed step just
  marks the tier failed) — a failed download let the builds start on
  partial inputs;
- services running or queued OUTSIDE the pass (a manual run, an orphaned
  child, a tier an earlier aborted pass never reached) were not
  considered at all.

A gate stands before the pass's first `builds_*` tier, before its first
`analysis_*` tier and before its first `strategy_*` tier. A stage is
finished when no service the gate judges is in **Live running**, none is
in the **To-run queue** (arranged due, no normal exit since the
arrangement — read exactly as the Monitor UI's Orchestration board
shows it, through the `stage_unfinished` sql view), and none exited
non-zero in this pass's own runs. That last clause matters because the
audit trail notes "normal" for every CLEAN exit — a `sys.exit(1)`
included, which would take such a step out of the queue; the runner's
own verdict closes that. The gate:

1. **waits** while a service of the stage is live-running (another
   run's child), up to `MAINTAINER_PIPELINE_STAGE_GATE_WAIT_S`
   (default 6h);
2. **clears the queue itself** — the chain tiers before the gate that
   still hold an unfinished service are re-run (arranged, so only the
   still-due steps spawn; a step whose old child is still alive dedupes
   onto it), at most 2 rounds. A service the arrangement holds as done
   although it exited non-zero cannot be re-run that way and stays
   unfinished;
3. otherwise **refuses to start the stage**: the gated tier and every
   tier after it are recorded `not_run` ("stage gate: …"), the pass
   ends failed, and a caution row names the unfinished services.
   Never builds over unfinished daily downloads, never analysis over
   unfinished builds, never strategy over unfinished analysis.

A clean pass logs one line per gate (`stage gate before builds_daily —
downloads.* finished, the stage may start`); a hold or a block logs its
own line.

**What each gate judges** (`StageGateSpec.tiers`): a gate with tiers
judges the step scripts of those chain tiers under its service prefix;
one without judges every service under the prefix.

- The downloads gate judges the DAILY tier alone — `downloads_daily`'s
  services. Not part of the rule: the non-daily download tiers
  (`downloads_weekly` / `_monthly` / `_quarterly` / `_semiannually` /
  `_once`, archive backfills included — the SZSE report-archive crawl
  runs ~3 minutes per stock over the whole list, since 2026-12-03), the
  Saturday-only `downloads_weekend` tier, and the news tier's crawls
  (`news_daily`, which run after the builds by design — below). The
  case the rule was sharpened on: no daily download running, a weekly
  job running — the builds start.
- The analysis gate judges every DAILY `builds.*` service —
  `builds_daily`'s and the news tier's `builds.text.*` steps included
  (analysis reads text.news); not the cadence builds
  (`builds_semiannually` / `_once` / `_monthly` — non-daily tiers hold
  nothing, 2026-12-11). The strategy gate judges every
  `analysis_daily` step; the monthly `analysis_monthly` tier holds
  nothing.
- The always-live stream residents never count in any gate
  (`downloads.stream.*.price` — the SSE poller also rides
  `downloads_daily` as its `--options-eod` step): absent from the board
  (a resident holds no arrangement row) but named by the view's
  heartbeat side, they beat around the clock and never finish — a gate
  that read them would hold the builds every night.

The morning `latest_session_backfill` pass (`downloads_daily →
builds_daily → analysis_daily`) goes through the same gates, so it too
waits for the daily downloads.

Consequence to be aware of: a DAILY download that keeps failing now
stops the builds, analysis AND strategy for the night until it is
fixed, as a build that fails every night stops analysis and strategy
(the caution says which service). The gate re-runs the tier first, so
only a failure that survives two re-runs holds the chain — but a code
bug does survive, where before the gate the chain built on what had
landed and the steps' incremental guards healed later. Abnormal
daily-download exits do happen (restart SIGTERMs, OOM / power-loss kills
and one-off code bugs all appear in the 2026-11-20..12-04 audit trail).
`POST /jobs/nightly_pipeline/run` with `"gates": false` bypasses the
gates for a deliberate manual re-run. The gates govern the chain only:
a step started by hand from the UI is an operator's explicit action and
is not held.

## The arrangement: what a chain pass actually spawns

Before a tier runs, the chain has the monitor area ARRANGE it
(`POST /orchestration/run {"file", "arrange": true}` →
`server_cluster/monitor/arrangement.py`): every step service gets a
run / don't-run verdict in `monitor.orchestration_task_state`, and the
not-due steps are skipped (state `skipped_not_due`, never spawned)
instead of being spawned to no-op internally. `force` runs every step
regardless. Two rules decide a verdict:

- **The data pre-check** — for a service that declares one (one
  git-reviewed JSON per service under
  `database/sql/monitoring/static/orchestration_pre_checks/`,
  `server_cluster/monitor/pre_check.py`). It asks whether the step has
  work at all, over the latest 5 closed sessions: (1) the DB table —
  which sessions are absent from the service's DATA table (the one its
  own pipeline gates on — never a `stats.*_identity` table, which the
  stream pollers pre-write intraday hours before the EOD load); (2) the
  source csv — whether an absent session's file is staged (a real,
  FINAL file: past the 1 KB validity floor and written at/after the
  session's 15:00 close — a today-file written earlier is a pre-close
  snapshot). Then by role: a download (`fetch`) RUNS when a session is
  absent and not staged; a build (`load`) RUNS when it is absent and
  staged; an analysis / strategy / DB-only build (`derive`) RUNS when
  its result table's pk lacks a session. Data present everywhere skips
  the step.
- **The freq-calendar rule** — every other service (the weekly /
  monthly / quarterly / semiannual / once tiers, `on_demand` /
  `occasionally` steps, anything without a pre-check): due again at the
  next calendar boundary after its last successful exit (daily = the
  next day, quarterly = a week after the quarter start, `once` = never
  again).

Because each tier is arranged right before it runs, a tier's pre-check
sees the tiers before it: the builds tier reads the downloads tier's
freshly staged csv. A probe that errors fails OPEN (`check_failed` — the
step runs, its own guards decide). Presence is not completeness: a
partial session reads present — partial sessions are the morning
audit's domain (the 07:00 `daily_data_checks`, the 07:15
missing-session backfill) — with one exception inside the pre-check
itself: a per-code sweep's slice carries a `min_codes` floor (the CSI
price sweep is present for a session only once ≥ 230 of its 264
CSI-native index codes hold it — any-row presence would let a sweep
that died part-way read as loaded, and the calendar rule misreads the
step: a pre-dawn run serves the PREVIOUS session yet counts as a
same-day success). The Monitor UI's Orchestration page shows every
verdict with its reading (the queue's why-due chip, the no-need
reason) and its sessions; `POST /api/monitor/orchestration/arrange`
runs one pass over every tier on demand — and is REFUSED (409) while a
chain pass is executing: the chain arranges each tier right before
running it and reads a refused arrange as a conflict, aborting on it.
On the monitor side a second arrange pass likewise WAITS for the one in
flight (`ARRANGE_WAIT_S`) instead of being refused, so a manual pass
holding the arrangement for a few seconds only delays a tier, never
aborts the chain.

## Priority give-way (downloads first, then frequency)

The per-source schedule above is per tier FILE — two concurrently-running
files (the nightly chain plus a manual run, the chain plus the
`/non-daily` backfill drive) can still contend for the machine and the
anti-bot-guarded query destinations. The monitor runner is the
PRIORITY BOARD: every step carries its service's `priority` from the
service_config tree (`database/sql/monitoring/static/service_config/`
— the explicit `priority` field, else derived from `freq` + domain by
`_common/service_heartbeat.py priority_for`). The rank encodes the two
house rules — the DOWNLOADS domain outranks every non-download
regardless of cadence (a build stops to give way to a download), and
within a domain the more frequent the cadence the higher the rank
(always 80 > daily 70 > weekly 60 > monthly 50 > quarterly 40 >
semiannually 30 > once 20 > occasionally 10 > on_demand 0; downloads
+100). Alongside the rank, every claim carries its step's `src_host` —
the SAME-SRC rule: two in-flight children of the same host group never
overlap regardless of rank (the equal-priority case the rank alone
cannot order — e.g. the `/non-daily` drive's re-run of one csindex
module against the chain's another):

- a step whose priority is STRICTLY lower than any running step of
  another run — or whose `src_host` matches ANY running step of
  another run — shows `waiting_priority` (poll `GET
  /orchestration/run/{tag}`) until the blocker finishes — then it
  submits (its slot stays reserved meanwhile, so a same-host later
  step cannot overtake it);
- a higher-priority run (or a same-src run) arriving while a
  lower-priority step is already running STOPS that step's child
  (registry stop) and resumes it as a fresh child once the blocker
  finishes — the tasks' incremental guards pick up where the stop
  left off;
- EQUAL-priority, DIFFERENT-src runs never give way to each other
  (same-rank runs stay concurrent, as before) — a same-file race is
  still refused (409) or registry-deduped;
- the `/non-daily` backfill drive (`server_cluster/monitor/
  non_daily.py`) gives way the same way per re-run (its rerun records
  carry a `yields` count; the re-run's rank is its module's
  service_config priority, its src_host the tier step's) AND sits ON
  the board while its child runs (`register_claim` / `release_claim`
  on the runner) — the runner's steps see its rank and src_host like
  any other run's child, so the give-way works symmetrically across
  the two surfaces.

A run never blocks its own steps (its schedule orders them). A
same-host claim from another run parks a step in `waiting_priority`
however long the claimant runs — e.g. the Saturday composition re-run
(`downloads_quarterly`, ~5 min per index over 525 indices) holds the
`csindex` host for a day or more, and `downloads.index.csindex.price`
waits it out. Adopted runs (after a monitor restart) carry no step
plan and claim no board — the chain re-starts the tier anyway (the
same in-memory boundary).

## What runs when

The nightly chain fires at 21:00 China time on A-share trading days (moved from 16:00 on 2026-12-04)
and is TWO passes on two maintainer lanes (2026-12-11, user-directed
"non-daily task do not block daily tasks"). The DAILY pass
(`DAILY_CHAIN` in `server_cluster/maintainer/pipeline.py`) runs the
tiers sequentially: monitoring → the daily downloads → the DAILY builds
→ news (daily) → analysis (daily) → strategy (daily). The NON-DAILY
tiers (`NON_DAILY_CHAIN` — the maintainer's `non_daily_tiers` job, its
own `non_daily` lane) follow once the daily pass has ended, outside the
chain lock: the non-daily downloads (weekly / monthly / quarterly /
semiannual / once) → the cadence builds (semiannual / once / monthly) →
the monthly premium-curve review tier → the one-time strategy backtest.
Until 2026-12-11 they rode inside the one serial pass between the daily
builds and the daily news / analysis / strategy tiers: the 2026-12-10
`downloads_once` outlived its 6h wait cap at 07:47, the chain aborted on
it, that night's analysis and strategy tiers never ran, and the 07:00
daily check and the 07:15 backfill waited behind the chain. Now a
non-daily tier can neither hold nor abort a daily tier, however long it
runs (a wait cap there aborts the non-daily pass alone; the next fire,
the Saturday backfill or the job's run button resumes it). `NIGHTLY_CHAIN`
(the daily tiers, then the non-daily ones) stays the canonical order a
manual run's tier names validate against and the order a pass record's
remaining tiers resume / finish in — daily first.
The daily builds run right after the daily downloads (2026-12-04: only the
daily downloads gate the builds, so an hours-long weekly sweep or a
day-long quarterly crawl no longer holds them; the cadence builds follow
the non-daily downloads that feed them, and a daily build that
also reads a non-daily downloader's output picks it up on the next
night's incremental run — the same now holds for a daily tier that
reads a non-daily build's output). The stage gates hold the daily
builds until the daily downloads are finished, the daily analysis until
the daily builds are, and the daily strategy until the daily analysis is
("Stage gates" above). The
daily downloads need not wait for the chain either: each service's
`service_config` `start_time` (15:30 / 17:00) is its scheduled start,
and the maintainer's 10-minute proactive queue driver re-arranges the
tier from the earliest of them on trading days and brings the due
services to run then — the 21:00 chain finds most of the tier done. The
whole pass skips on non-trading days; a manual
run with `{"force": true}` bypasses the gate (the former
`FORCE_DOWNLOADS=1`). The monthly builds tier has two steps: the
importance ranks (their own month guard inside the step — a no-op unless
a new month started) and, since 2026-12-05, `builds.pboc_stats` — the
PBoC monthly statistics behind the Macro page's CN region, a missing-month
build + newest-month revision refresh (a no-op once current) that loads
what `downloads.macro.pboc.stats` (the monthly downloads tier's first
step) fetched earlier in the same chain.

The **`analysis_weekly` tier** (2026-12-13, user-directed "add a holiday and
weekend study ... also register the task in service config, run in weekly
set up") is the WEEKLY holiday / weekend study — `analysis.holiday_study`,
TWO steps of the one service (serial, each with its own run scope): step 1
`--sec-type index` (the full index universe), step 2 `--sec-type stock
--codes important` (only the important stocks are used for stock computation
— the pipeline REFUSES an implicit whole-stock-universe run). It derives the
closure calendar whole on every run (every weekend / public-holiday closure
categorized weekend / short holiday (1-4 closed sessions) / long holiday (5+
closed sessions, or two holiday closures bridged by fewer than 5 sessions —
user-directed "for people can take leaves to make it a long holiday"), plus
each session's position against the next / previous public holiday), audits
the published calendar against the sessions the stock bars recorded (a
closure the calendar lacks is a caution row), and writes each run scope's
per-session cross-section (median / mean return, the share up / down, the
turnover gap to the prior-20-session mean) INCREMENTALLY — the missing
sessions plus a rewrite of the newest 10 (staggered bar arrival); `--force`
purges the run's slices. Weekly cadence: the arrangement's calendar-weekly
boundary makes a step due 7 days (00:00 Asia/Shanghai) after its last normal
exit — the first trading night at/after re-drives it. It runs in the nightly
chain's NON-DAILY pass behind `analysis_daily` (`dependent_prev_task:
builds_daily`, priority 60 — a daily task never waits on it) and is never
re-run by the backfill (the arrangement keeps a due weekly step due until a
normal exit). It serves the Commons Holiday page
(`/analysis/commons/holiday`) through `GET /api/analysis/holiday/*`; the
study is MEDIANS-first on purpose — single events are outlier-driven (the
2020 春节 COVID crash, the 2024-09-30 stimulus rally).

**Step 3 — the WEEKLY PE process** (`analysis.pe_and_dividends.pe`,
2026-12-17, user-directed "split analysis.pe_and_dividends to two main
processes to pe and dividends, pe is a weekly analysis task, dividend is
a monthly analysis task"): the 'pe' stage of the pe_and_dividends
machinery — analysis.pe raw PE (per-key incremental, the caution-19708
probe) + the pe_pct bands / pe_pct_streaks / pe_ratio internal steps +
the pe_codes summary refresh — over all four sec_types, split out of the
former nightly `analysis.pe_and_dividends` (removed from
`analysis_daily`; the dividend-side stages went the other way, to the
monthly `analysis_monthly` tier's `analysis.pe_and_dividends.dividends`).
Index/industry pe additionally self-gates on NEW source pe
(`fetch.pe_stage_due` — their only pe source is the weekly CSIndex peg
merge via `downloads.index.csindex.pe` → `builds.index` →
`builds.industry`; a run fired before/after a failed merge skips the
stage instead of fetch-and-write-nothing), so pe:index / pe:industry
trail the frontier up to ~8 days by design; etf/stock pe are
daily-sourced builds — a weekly run fills the week's missing keys in one
pass (`dependent_prev_task`: the four builds; the daily_data_check
carries a 10-day slack on every pe row).

The **`analysis_monthly` tier**
(2026-12-08, user-directed "two tasks, nightly is for new one daily
value incremental by constant static rules, while monthly is for review
rules and history performance"; widened the same day to the analysis
signals — user-directed "study the mechanism of analysis signal rules
and history performance, set up a monthly task to run to fine tune
rules as a monthly task, that will check if rules hold or need to
adjust, and if adjusted, need to rerun history performance, otherwise
that if rules are unchanged not even for params, then run performance
history only incremental by month, it is not a zcode automation task,
add it in service config"; widened 2026-12-16 — user-directed "set up
Signal Rules Audit as a monthly task, also study that there more signal
rules and continuous valuation and risk to evaluate, as well as
compounding, need to include them all and refactor to design the signal
rules audit") is the MONTHLY rules review pass over SIX steps, serial,
never parallel:

- **Step 1 — the premium valuation curves** (`analysis.analysis_signals.valuation_monthly`,
  user-directed same day): Equity-Bond Premium (valuation type 4, the
  equity scopes) and Bond-Equity Premium (type 5, debt). Gates on the
  rules FINGERPRINT of each tracked type (the rule document + the
  substrate constants — the premium benchmark legs, the trailing-rank
  windows, `config.RULES_VERSION`): changed since the last successful
  monthly pass (the baseline lives in `analysis_signals.valuation_rule_state`,
  written only by the gate — the nightly rewrites every mirror of a
  definition) or no baseline yet → the child
  `analysis.analysis_signals.valuation --types equity_bond_premium,bond_equity_premium
  --codes important --force` rebuilds that type's valuation scope (the
  curve values AND the dated forecast runs re-measured from them);
  unchanged → the plain incremental run.
- **Step 2 — the analysis-signal RULES** (`analysis.signals_monthly`,
  user-directed same day): all 17 registry families. The nightly
  analysis_signals run's incremental skip is HORIZON-based only — it
  never dates a rule-definition change, so a rule/param edit leaves the
  stored cells stale until something forces a rebuild; this step is
  that something on a monthly cadence. The gate fingerprints each
  family's rule definition (its config constants — a documented
  name-prefix map, the shared gate/pool/reject/no-action bars riding
  every family; its engine + fetch code, hashed comment- and
  docstring-insensitively; the shared measurement machinery + the
  trends classifier; `config.RULES_VERSION`) and diffs the baseline in
  `analysis.signal_rule_state` (written only by the gate after ALL
  children exit 0): adjusted or no baseline → that family's child runs
  go out with `--families <forced> --force --analyze`; unchanged → the
  plain incremental run. THE CHILD SCOPE IS DERIVED from
  `analysis_daily.json` (every step whose script is
  `analysis.analysis_signals` — it can never widen the nightly scope);
  a fourth child `--debt-only` runs the hedge_pairs DEBT mode (no
  nightly home — the monthly pass is its cadence). Any child failure
  fails the step honestly (caution row, no baseline write).
- **Steps 3–5 — the SIGNAL RULES AUDIT** (`analysis.signal_rules_audit`,
  2026-12-16, user-directed "set up Signal Rules Audit as a monthly
  task … include them all and refactor to design the signal rules
  audit"; scope index + etf + stock with the balance ladder on index —
  user-confirmed): the audit's FULL pass per scope — the per-year
  family census + pairwise overlap (population: history_signals'
  standalone trading tier UNION the custom tier's positive fires), the
  CONTINUOUS valuation/risk per-year audits (side balance + side
  separation of the month-end forecast runs, `valuation_audit` /
  `risk_audit`) and the COMPOUNDING axis's current-state census
  (`signal_compounding_audit` + `signal_compounding_pairs_audit`) —
  plus the buy/sell SIDE-BALANCE ladder refresh on the index step
  (`--balance`). Runs after step 2 so a rules-adjusted family's
  rebuilt history is what gets audited. Incremental (complete years
  once; trailing + grace years recompute; the current-state steps
  purge + rewrite), so a mid-month rerun is near-no-op; the UI refresh
  button runs the same module on demand.
- **Step 6 — the MONTHLY dividends process**
  (`analysis.pe_and_dividends.dividends`, 2026-12-17, user-directed
  "split analysis.pe_and_dividends to two main processes to pe and
  dividends, pe is a weekly analysis task, dividend is a monthly
  analysis task"): the dividend-side stages of the pe_and_dividends
  machinery — analysis.dividends trailing-12m dividend yields
  (date-grain incremental + the invalid exact-zero self-heal),
  analysis.dividend_est the ETF dividend price estimation curve
  ('tech') and analysis.dividend_deliveries the rolling 5y delivery
  audit ('deliveries' — a tiny wholesale-rebuild stage with no
  missing-date gating, so it keeps every run alive) — over all four
  sec_types (industry last: its yield cross-sectional-means the member
  indices' own analysis.dividends rows), split out of the former
  nightly `analysis.pe_and_dividends` (removed from `analysis_daily`;
  the pe stage went the other way, to the weekly `analysis_weekly`
  tier's `analysis.pe_and_dividends.pe`). `--metrics` narrows a run to
  a subset of dividends / tech / deliveries. The yield series trails
  the bars frontier by up to ~1 month by design (the daily_data_check
  carries a 35-day slack on the dividends rows); a mid-month manual
  rerun fills any newer missing dates.

All six steps ride the chain AFTER `analysis_daily` (their sources are
done by then); a mid-month manual rerun is an incremental no-op (the
fingerprint baselines), and a failed run leaves the baseline standing —
the pass stays due nightly until it succeeds. Higher-cadence tiers (monthly, quarterly, weekly) ride every
pass — their tasks' internal skip logic makes off-cadence runs no-ops:
the monthly tasks refresh on the 1st of each month, and the quarterly
tier's tasks (the index/ETF composition downloads) refresh one week
after the quarter start — the arrangement's quarterly boundary (a
2027-Jan-01 quarter comes due 2027-Jan-08) lands on the 8th of the
quarter-start month (Jan/Apr/Jul/Oct) and the tasks' refresh window
(`is_quarter_start`, `downloads/_common/monthly.py`) covers the first
half of that month so a holiday slide past the 8th still refreshes —
the former
`downloads_seasonally` tier, renamed 2026-11 when the four index
composition / linked-ETF steps moved off the monthly tier. The
`downloads_weekly` tier (the weekly CSIndex index-PE sweep,
`downloads.index.csindex.pe`, split out of the nightly quote module
2026-11-23) carries its own weekly gate the same way — the run no-ops
until its own clock is ≥ 6 calendar days old (the last normal exit in
monitor.service_audit, `WEEKLY_GATE_DAYS` in the module; `--force` /
`--code` bypass).

The **`downloads_weekend` tier** (2026-11-30) is NOT in the chain —
the trading-day-only pass cannot fire a weekend cadence. The
maintainer's `weekend_downloads` job
(`server_cluster/maintainer/weekend_downloads.py`) drives it every
SATURDAY night (20:00 Asia/Shanghai, `MAINTAINER_WEEKEND_DOWNLOADS_AT`),
posted arrange+force (the job IS the cadence — the arrangement's
weekly boundary derives from the last success's weekday and would
otherwise re-anchor the sweep to whatever day it last ran), and polls
the run to its exit under an 8h wait cap. Its step is
`downloads.stock.sse.pe` — the SSE stock PE anchor crawl, moved off
the Monday-anchored `downloads_weekly` tier (user-directed "weekly run
every Sat night not Monday"): the same weekly gate plus a
today-is-Saturday clause (a `--code` probe's normal exit mid-week must
not postpone the Saturday sweep) keeps every other fire a no-op. A
missed Saturday fire is covered by the NEXT Saturday; the monitor
area's Saturday 05:00 non-daily backfill (`db_source_freshness`,
`max_age_days` 9) catches a genuinely stale sweep earlier.

**Throttle backoff — T+1 after a source-throttled PE run** (2026-12-05,
user-directed "if last time got 429 or 400 or other err that repeatedly
failed indicative of too many requests, wait t+1 day to start again").
The three PE steps — `downloads.index.csindex.pe` (weekly tier),
`downloads.stock.sse.pe` (weekend tier) and
`downloads.stock.sse.pe_latest` (daily tier step 29) — judge their own
requests when they run: once these repeatedly failed the way a source
rejecting the request volume fails (3+ answers of 400 / 403 / 429, one
such answer followed by a host block, or 10 failures in a row of any
kind; `downloads/_common/gating.py`), the sweep STOPS there instead of
paying its remaining requests into the source, and records itself a
`source throttled` exit in `monitor.service_audit` — the ledger every
start reads (`_common/throttle_backoff.py`): the exit's China date is
day T, and the service's next start is held until T+1. For the two
weekly sweeps that exit is NON-normal, so the weekly gate, the
arrangement and the non-daily freshness check all keep seeing the sweep
as outstanding — the chain re-spawns the index-PE step the next trading
night, and a throttled Saturday crawl is re-driven by the
`weekend_downloads` job the very next day (its non-Saturday fire asks
the ledger for an outstanding T+1 start; a retry throttled again
re-arms it, daily until a pass succeeds). `pe_latest` exits NORMAL with
the same marker instead — it rides `downloads_daily`, whose services
the nightly stage gate judges by "a normal exit since the arrangement",
so a non-normal exit there would re-run the daily tier and block the
builds; its next nightly start is T+1 anyway and the in-module backoff
holds only a same-day re-start. `--force` (and the sse.pe `--code`
probe) bypass the backoff like the weekly gate.

The former
`analysis_weekly` tier (the hindsight-oracle pipeline,
2026-11-19) is gone 2026-11-21: the oracle moved INTO `analysis_daily`
as step 13 — user-directed "the incremental daily run should be able
to update last 20d signals to add/remove signals since local max/min
are known" — and its `config.WEEKLY_GATE_DAYS` gate retired with the
tier (the daily incremental diffs the oracle table). The tier NAME was
reused on 2026-12-13 for an unrelated weekly study — the paragraph
above, right before `analysis_monthly`.

The **`strategy_weekend` tier** (2026-12-01, user-directed "set up a
strategy weekly run task to Saturday night to run model train then run
full strategy") is NOT in the chain either. Since 2026-12-10 it is ONE
step: the plain INCREMENTAL missing-date run of the nightly portfolio —
the IDENTICAL `--algo` list as `strategy_daily` step 1 (change both
together) over the index universe, the weekend catch-up for Friday's
late-arriving bars. The maintainer's `strategy_weekend` job
(`server_cluster/maintainer/strategy_weekend.py`) drives it. The weekly
Train Model step and its conditional `--force` follow-up
(`strategy.weekend_run`) were REMOVED that day, user-directed: the train
gate had rejected every weekly study since it landed (0 shipped
portfolio configs in the 66-run `strategy.training_runs` record), and
the kernel trainer is UI-triggered only. The job is a
`SaturdayTierJob` subclass
(`server_cluster/maintainer/weekend_tier.py`) in the SAME 20:00
Saturday fire group as `weekend_downloads`, registered in hand-over
order — the scheduler thread runs a group serially and computes a fire
it slept past as tomorrow's, so the strategy job runs WHEN the weekend
downloads crawl exits (a later fire time of its own would be missed
whenever the crawl overran it). The fire time and the 6h wait cap are
overridden by the `MAINTAINER_STRATEGY_WEEKEND_AT` and
`MAINTAINER_STRATEGY_WEEKEND_TIER_TIMEOUT_S` env variables.

The **`news_weekend` tier** (2026-12-06, user-directed "for weekday
should check news and qa together with market movements, on weekend add
check what news and qa that could have impact on financial market …
there are modes: existing untouched weekday mode, and added a new mode
weekend mode") is NOT in the chain — it is the WEEKEND MODE of the
news-and-AI-daily feature, handed over from the strategy weekly task in
the same 20:00 Saturday fire group (the third Saturday job,
`server_cluster/maintainer/news_weekend.py`, registered after
`strategy_weekend`; the weekday mode — the `news_daily` tier — stays
untouched). Its single step `builds.text.weekend_impact` is a missing-
date build on the shared `builds.text.qa_news_base` engine over the
week's ACCUMULATED news and QA — the feed's visible `text.news` rows
plus the week's stored `llm.llm_qa` questions, no movement detection
and no fresh crawls: one whole-market aggregate ask plus the top
industries' own asks per weekend grain (`category 'weekend_impact'`,
two grains planned so a missed Saturday converges on the next one).
The wait cap (2h — the build is bounded asks over stored rows) is
overridden by `MAINTAINER_NEWS_WEEKEND_TIER_TIMEOUT_S`, the fire time
by `MAINTAINER_NEWS_WEEKEND_AT`.

The **`crypto_daily` tier** (2026-12-05, user-directed "crypto is
24/7, should download every day not just weekday") is NOT in the chain
either — it is the NON-TRADING-DAY half of the crypto cadence. The
crypto bars (the Binance-mirror BTC/ETH daily klines inside
`downloads.macro.gold_silver`) are UTC-day bars on a 24/7 market, but
the chain fires trading days only, so Friday's UTC bar waited for
Monday night. The maintainer's `crypto_daily` job
(`server_cluster/maintainer/crypto_daily.py`, a `SaturdayTierJob`
subclass with the inverse gate — skip TRADING days instead of
non-Saturdays) fires every day at 12:00 Asia/Shanghai
(`MAINTAINER_CRYPTO_DAILY_AT`) and drives the tier on weekends and CN
holidays: step 1 re-fetches `downloads.macro.gold_silver` (a
FULL-history overwrite per instrument, so any fire — here or the
chain's step 31 — carries every prior gap; the SGE/COMEX legs of the
same service just re-write their newest rows on a weekend, a no-op
upsert), step 2 (`after` step 1) `builds.macro` lands the CSVs into
`stats.macro_identity/basic_stats` — without it a weekend download
would sit in temps until the next trading night's build and the Macro
tab would show no weekend crypto bars. Trading-day nights stay the
chain's own steps (a daily noon run would only duplicate them — the
chain's 21:00 fire captures the same closed UTC day). 12:00 China =
04:00 UTC, twelve hours after the previous UTC day closed, and clear
of the long fire groups (the 07:15 backfill's morning chain, the
Saturday 20:00 weekend group) the serial scheduler must not collide
with. The missed-fire tripwire is ON (an every-day cadence has no
"next Saturday" to absorb a missed fire); a missed fire self-heals at
the next one anyway. The wait cap (2h) is overridden by
`MAINTAINER_CRYPTO_DAILY_TIER_TIMEOUT_S`.

`downloads_daily` steps 19 and 20 are vacant: they were the zhihu / gov
news crawls until 2026-11-28. Their numbers stay free so existing
references hold.

The **news tier** (`news_daily`, 2026-11-28) sits after every builds
tier and before analysis: `downloads.macro.zhihu.news` and
`downloads.macro.gov.news` (different hosts, so they run together) and
then `builds.text` (`after` both). It exists because `builds.text`
loads those crawls — they could not simply move behind the builds —
while nothing in `builds_daily` reads them: before the split a slow
crawl held the whole builds tier (and analysis and strategy behind
it). The chain stays strictly ordered — builds → news → analysis →
strategy — so `text.news` still carries the night's articles before
`analysis_daily`'s news steps read it. The crawls pace themselves per
article (the gov crawl sleeps ~90 s between fetches), so a backlog is
hours; the tier's wait cap is 12h.

The strategy tiers close the chain. `strategy_daily` step 1
(`strategy.singleton_trading`) is the EVERY-TRADING-DAY strategy run —
the all-families mixed portfolio + its sub-algos over the index
universe — and since 2026-11-28 a real INCREMENTAL MISSING-DATE RUN
(`strategy/_common/incremental.py`): one LIVE run per (strategy,
sec_type, code, config), extended in place. Before any fetch every code
gets a verdict — `up_to_date` (its live run already covers its bars:
skipped outright), `extend`, `rebuild` or `new`. The old natural-key
skip never skipped (the horizon advances daily, so every night rebuilt
the full history into a NEW seq: measured 2026-11-25, 523 codes, 0
skipped, ~5.8M `strategy_daily` rows rewritten, the risk pass over every
superseded run). Now a code needing work is recomputed WHOLE (the signal
sources revise history — `analysis_signals` without any bound — so only
a whole recompute is exact), the stored rows before the live run's
`end_date` are verified against that recompute, and only the missing /
changed dates are written (the stored last bar's provisional LAST DAY
SELL plus the bars that arrived — bar arrival is staggered, ~310 of 523
index codes land a day late). A stored head that differs → that run is
rebuilt in place; a changed config (a retrained `algo_configs` row) → a
NEW run, the old one kept as inactive history; `--force` → rebuild in
place. The risk pass recomputes exactly the runs written. The
arrangement's data pre-check queues the step whenever a closed session
is absent from `strategy.strategy_identity` (a live run's `end_date`
advances in place, so the verdict is unchanged). Step 1's `--algo` list
is the single source of the nightly portfolio's identity:
`strategy.forecast_next_day`'s `NightlyPortfolio` link reuses step 1's
args verbatim (it reads tier step `1` — the forecast decides under this
portfolio), the Saturday-night `strategy_weekend` tier
trains under the same
`portfolio:…` key, and the morning check's `strategy_name` param
(`daily_data_checks/strategy/singleton_trading.json`) mirrors it —
change the list in all of them together. The scope is a passed arg
(`--sec-type index`), never coded.

**The forecast is the strategy's own σ-scenario test (2026-12-14,
user-directed "the signal is actual from strategy singleton, i.e.,
strategy singleton daily incremental run will also test the diff 6 std
scenarios as assumed next day, and record the result to forecast").**
Every `strategy.singleton_trading` run of the NIGHTLY MIXED PORTFOLIO
(steps 1 / 4 / 7 — steps 3 / 6 / 9 are the oracle, which the hook skips)
ends with a tail hook (`strategy.forecast_next_day.sync.
ForecastSyncRunner`): per code of its whole scope, the trailing-20d
return σ projects six next-day closes (±1σ/±2σ/±3σ) and each scenario is
decided THE WAY THE RUN ITSELF WOULD DECIDE that bar — the synthetic
day's picked-up family events (the active cells' fire → the engines'
carve → the episode first-day K-absorb → the pickup's lowest sub type →
the own-history rank), re-blended through the run's own
`KernelPipeline` with the code's resolved kernels over its real signal
frame, then the engine's dust filter and execution gate (the book
entering the bar, the SELL holding gate). The decision row carries its
consolidated action / confidence / kernel state and scores, the
execution reading, the `__MIX__` evidence and a MODEL-CONFIG SNAPSHOT
(the resolved kernel, the gates, the gate's families with their weights
and scenario-evaluability); trigger_no 1..n rows carry the constituent
family events with their breach evidence and what each added to the
gate — the Strategy → Forecast page shows all of it. The hook is
incremental (a code whose registered anchor is current under its current
model config AND decision logic version AND inputs horizon is skipped —
`ModelConfig.same_decision`; a new bar, a retrain, a legacy row, a logic
bump, or an `analysis_signals` step that has since recorded a bar
re-forecasts) and best-effort (a failure logs and never fails the
run). THE INPUTS HORIZON (`inputs_through` on each decision's model
config — the last bar whose family events + trend the `analysis_signals`
step recorded for the code, its latest `analysis.trend_days` date capped
at the anchor): a run between a bar's landing and that step's nightly
pass — the page's Run Forecast in the evening — decides on a frame one
bar behind the anchor and registers PROVISIONAL rows (what the strategy
itself would decide at that moment; flagged on the page); the first pass
after the step catches up re-registers them though anchor and kernel are
unchanged. The chain itself is ordered after `analysis.volatility` and
`analysis.analysis_signals` (both are `dependent_prev_task` of the two
strategy services), so the nightly hook never lags. The volatility panel
is the one lagging input that is close-derivable:
`values.VolPanelGap` extends it to the anchor by the panel's own
formulas (hv_20 over the 20 ladder log returns, one RiskMetrics step per
missing day off the panel's last stored level — exact to 1e-4 against
the stored rows), so the volatility bars, the episode K-window's last
row and the ewma seed never stop a row early. The forecast steps 2 / 5 /
8 (`strategy.forecast_next_day`,
the same `ForecastService`) are the chain's SAFETY-NET passes and the
page's Run Forecast button; they no longer read a stored strategy run
and NO LONGER SPAWN one — until 2026-12-14 the step's self-heal re-ran
the ~1h incremental strategy run from inside the forecast step whenever
staggered bar arrival left the portfolio "behind the horizon". ETF has
NO nightly singleton step, so there is no strategy decision to forecast
for it (`strategy_link.NightlyPortfolio` raises): the page's Run
Forecast is disabled on the ETF scope and the equity All scope submits
index + stock only — an ETF step in this tier is what would bring ETFs
under the forecast.

`strategy_daily` step 3 (2026-11-28) is the NIGHTLY ORACLE strategy run
— the same service with `--algo oracle --sec-type index` (oracle is
solo-only, never blended with the families; strategy_name `oracle_ft10`)
over the same incremental missing-date run. Its signals come from
`analysis.oracle_signals` (`analysis_daily` step 13 — every index code
since the same day's widening; the 10 study indices before); the
oracle's frontier pivots re-grade for ~25 bars, which the stored-head
verification turns into an in-place rebuild of the affected run. Both
steps share one service, so one arrangement verdict and one pre-check
cover them (the step tag carries the step number); the oracle has its
own morning check (`daily_data_checks/strategy/singleton_trading_oracle.json`).

Train Model (`strategy.factors_and_algos._kernel.train`) and the
incremental strategy run (`strategy.singleton_trading`) are TWO distinct
tasks with separate `service_config` files:

- **Incremental strategy run** (`strategy.singleton_trading`,
  `freq: "daily"`, `strategy_daily.json` + Saturday catch-up
  `strategy_weekend.json`): runs every trading day in incremental mode
  (no `--force`) over ALL recorded signal families including `custom`
  (15 index families, 13 stock families on `--codes important`, 3 debt
  rules; plus oracle) with per-code resolved convolution kernels (gate,
  5 history lags, amplification, valuation/risk/position today kernels).
  In the UI, the **Refresh** button after Train Model runs this
  incremental task (`force=false`) for the displayed security.
- **Train Model** (`strategy.factors_and_algos._kernel.train`,
  `freq: "on_demand"`): NOT on any scheduled tier — UI-triggered only
  (Strategy page → Train Model, `POST /api/strategy/singleton/train`).
  Trains the convolution kernels (gate incl. `custom`, 5 history lags,
  amplification, valuation/risk/position today kernels), checks the
  strict OOS + block-bootstrap CI ship gate (upserting to
  `strategy.algo_configs` on PASS, keeping the active config on FAIL),
  and chains the final `strategy.singleton_trading --force` run through
  the code trend with the finished active model config (`--no-run` skips
  the chained run for study-only invocations). Skill:
  `singleton-strategy-tuning`.

A pass with failures (or an aborted/interrupted one) KEEPS its record
in `server_cluster/_state/nightly_pipeline.json` as the recovery
worklist; a clean pass deletes it. An ABORTED pass re-drives itself
("The chain survives restarts" above); a failed one is an operator's
call.

## Manual + recovery runs

- One tier (UI): the data_viz OrchestrationPage → the monitor runner.
- One tier (curl): `curl -X POST 127.0.0.1:8773/orchestration/run -d
  '{"file": "downloads_daily"}'` — an in-flight run of the same file is
  refused (409); the nightly chain adopts (waits out) an in-flight run
  instead of racing it.
- The whole chain / a subset (also the rerun-particular-tasks path):
  `curl -X POST 127.0.0.1:8775/jobs/nightly_pipeline/run -d '{"tiers":
  ["downloads_daily", "analysis_daily"], "force": true}'` (empty
  `tiers` = the whole chain, chain order kept; a second concurrent
  chain is refused). The STAGE GATES apply to a subset too — that
  example holds before `analysis_daily` until the builds are finished
  (re-running the chain's builds tiers if some still are), and a
  subset that starts at a builds tier holds there until the daily
  downloads are; add
  `"gates": false` to bypass them for a deliberate manual re-run.
- The last pass's record: `GET 127.0.0.1:8775/pipeline/last-pass` —
  per-tier outcomes, what remains (`remaining`), the re-drive count,
  whether a chain is running now.
- Finish the remaining tiers of a failed/wait-capped/interrupted pass:
  `curl -X POST 127.0.0.1:8775/pipeline/finish` (chain order, the
  trading-day gate off, the stage gates on; blocks until done — poll
  `last-pass` meanwhile). An aborted pass needs no such call: it
  re-drives itself within ten minutes.
