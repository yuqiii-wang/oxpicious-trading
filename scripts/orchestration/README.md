# Orchestration step files

One JSON per tier under `scripts/orchestration/` — the registry of
`python -m` steps for the nightly pipeline. The tier files are consumed
by THREE surfaces (one registry, three front-ends):

1. **The maintainer's nightly chain** (the schedule owner since the
   2026-11 sh retirement): `server_cluster.maintainer`'s
   `nightly_pipeline` job fires at 16:00 Asia/Shanghai on every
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
  the 16:00 nightly fire waits out a gate 30-60 minutes out, but a run
  far from it — the 07:15 back-fill, a midday manual run — is not the
  pass the gate was written for and starts at once.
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

## Stage gates: builds → analysis → strategy

The chain's tiers are serial, so within one pass builds already precede
analysis and analysis precedes strategy. Two things that did NOT hold,
closed 2026-11-28 by the STAGE GATES (`StageGate` in
`server_cluster/maintainer/pipeline.py`):

- a builds tier whose step FAILED let the chain walk on into analysis
  (only an orchestration error aborts a chain — a failed step just
  marks the tier failed);
- builds running or queued OUTSIDE the pass (a manual run, an orphaned
  child, a tier an earlier aborted pass never reached) were not
  considered at all.

A gate stands before the pass's first `analysis_*` tier and before its
first `strategy_*` tier. A stage is finished when no service of it
(`builds.*`, resp. `analysis.*`) is in **Live running**, none is in the
**To-run queue** (arranged due, no normal exit since the arrangement —
read exactly as the Monitor UI's Orchestration board shows it, through
the `stage_unfinished` sql view), and none exited non-zero in this
pass's own runs. That last clause matters because the audit trail
notes "normal" for every CLEAN exit — a `sys.exit(1)` included — which
would take such a step out of the queue; the runner's own verdict
closes that. The gate:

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
   Never analysis over unfinished builds, never strategy over
   unfinished analysis.

Consequence to be aware of: a build that fails every night now stops
analysis AND strategy for the night until it is fixed (the caution says
which). `POST /jobs/nightly_pipeline/run` with `"gates": false`
bypasses the gates for a deliberate manual re-run. Downloads are not a
gated stage — a running or queued `downloads.*` step holds nothing
(downloads can continue). The gates govern the chain only: a step
started by hand from the UI is an operator's explicit action and is
not held.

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

The nightly chain fires at 16:00 China time on A-share trading days
and runs the tiers sequentially: monitoring → downloads
(daily/weekly/monthly/quarterly/semiannual/once) → builds
(daily/semiannual/once/monthly) → news (daily) → analysis (daily) →
strategy (daily/weekly/once — `NIGHTLY_CHAIN` in
`server_cluster/maintainer/pipeline.py` is the canonical order). The
whole pass skips on non-trading days; a manual
run with `{"force": true}` bypasses the gate (the former
`FORCE_DOWNLOADS=1`). The monthly builds tier (importance ranks)
carries its own month guard inside the step (no-op unless a new month
started). Higher-cadence tiers (monthly, quarterly, weekly) ride every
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
the run to its exit under a 4h wait cap. Its step is
`downloads.stock.sse.pe` — the SSE stock PE anchor crawl, moved off
the Monday-anchored `downloads_weekly` tier (user-directed "weekly run
every Sat night not Monday"): the same weekly gate plus a
today-is-Saturday clause (a `--code` probe's normal exit mid-week must
not postpone the Saturday sweep) keeps every other fire a no-op. A
missed Saturday fire is covered by the NEXT Saturday; the monitor
area's Saturday 05:00 non-daily backfill (`db_source_freshness`,
`max_age_days` 9) catches a genuinely stale sweep earlier. The former
`analysis_weekly` tier (the hindsight-oracle pipeline,
2026-11-19) is gone 2026-11-21: the oracle moved INTO `analysis_daily`
as step 13 — user-directed "the incremental daily run should be able
to update last 20d signals to add/remove signals since local max/min
are known" — and its `config.WEEKLY_GATE_DAYS` gate retired with the
tier (the daily incremental diffs the oracle table).

The **`strategy_weekend` tier** (2026-12-01, user-directed "set up a
strategy weekly run task to Saturday night to run model train then run
full strategy") is NOT in the chain either — the former
`strategy_weekly` tier (the Train Model step, 2026-11-27), which rode
every pass on the arrangement's 7-day calendar rule (its weekday floated
with every manual Train Model), moved to the same Saturday-night
pattern. The maintainer's `strategy_weekend` job
(`server_cluster/maintainer/strategy_weekend.py`) drives it: step 1 is
the weekly Train Model (`strategy.factors_and_algos._optm_engine`, the
same `--codes` scope argument as before, `--no-run` — its own trailing
run of the trained codes is redundant here), step 2 (`after` step 1)
the conditional strategy run (`strategy.weekend_run`, user-directed
"check after training model if config is updated, if not changed, just
do incremental run strategy"): FULL `--force` over the index universe
ONLY when the step-1 study shipped a trained config dated today (the
gate reads the trained-config provenance of the scope's first code —
the same `algo_configs` row the child run resolves its params from),
otherwise the plain incremental run. The whole universe carries the
retrained model the same night either way — under a shipped retrain the
incremental planner starts new runs for every code (the fingerprint
differs), so the incremental branch never under-runs a shipped model.
The nightly run stays the INCREMENTAL missing-date
run; the weekly one is the full rebuild. Both weekend tier jobs are
`SaturdayTierJob` subclasses (`server_cluster/maintainer/weekend_tier.py`)
in the SAME 20:00 Saturday fire group, registered in hand-over order —
the scheduler thread runs a group serially and computes a fire it slept
past as tomorrow's, so the strategy job runs WHEN the weekend downloads
crawl exits (a later fire time of its own would be missed whenever the
crawl overran it). The fire time and the 6h wait cap are overridden by
the `MAINTAINER_STRATEGY_WEEKEND_AT` and
`MAINTAINER_STRATEGY_WEEKEND_TIER_TIMEOUT_S` env variables.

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
`strategy.forecast_next_day`'s auto-link reuses step 1's args verbatim
(it reads tier step `1`), the Saturday-night `strategy_weekend` tier
trains under the same
`portfolio:…` key, and the morning check's `strategy_name` param
(`daily_data_checks/strategy/singleton_trading.json`) mirrors it —
change the list in all of them together. The scope is a passed arg
(`--sec-type index`), never coded.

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

The weekly Train Model is the Saturday-night `strategy_weekend` tier
step 1 (`strategy.factors_and_algos._optm_engine` — see the weekend
tier paragraph above): it re-fits the nightly
portfolio's model on the same family list, and `--sec-type` and
`--codes` are tier args — `--codes` is the shared scope argument
(`_common.code_scope.CodeScope`: explicit codes, `test` = the named TEST
scope, `all` = the sec_type's universe; one cross-code study whose params
are upserted per code). The tier currently passes `--codes test` (the 10
study indices): the ONE production run not yet on all indices, because
the study's cost is linear in the code count — 37.6 min wall for the
10-code MIXED study against the 6h tier cap, i.e. ~32h at the ~523-code
universe — so `--codes all` needs a bigger budget or a cheaper study
first (the argument is wired; flipping it is a one-word tier change).
Its cadence is the `strategy_weekend` job — every Saturday night by
construction (the job posts arrange+force, so the trainer's
service_config `freq: weekly` calendar rule never skips it; that rule
still governs a non-force manual run of the file). In the tier the
trainer runs with `--no-run`: the strategy run is the tier's own
step 2 (`strategy.weekend_run`, `after` step 1) — FULL (`--force`)
over the whole index universe only when the training shipped a trained
config dated today, else the incremental run (user-directed "check
after training model if config is updated, if not changed, just do
incremental run strategy"), so every code — the trained ones included —
carries the retrained model the same night (a changed config starts a
NEW run, the trained fingerprint differing from the live run's; the
portfolio config is read from the first discovered code's `algo_configs`
row). The oracle reference run
(`strategy_daily` step 3) is not part of the weekend pass.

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
  (re-running the chain's builds tiers if some still are); add
  `"gates": false` to bypass them for a deliberate manual re-run.
- The last pass's record: `GET 127.0.0.1:8775/pipeline/last-pass` —
  per-tier outcomes, what remains (`remaining`), the re-drive count,
  whether a chain is running now.
- Finish the remaining tiers of a failed/wait-capped/interrupted pass:
  `curl -X POST 127.0.0.1:8775/pipeline/finish` (chain order, the
  trading-day gate off, the stage gates on; blocks until done — poll
  `last-pass` meanwhile). An aborted pass needs no such call: it
  re-drives itself within ten minutes.
