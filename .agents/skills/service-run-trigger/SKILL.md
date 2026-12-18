---
name: service-run-trigger
description: Data population / repair runs are triggered through the RESPECTIVE SERVICE HOST API (the server_cluster area server that owns the module, POST /jobs/run) — never by hand-running `python -m` in the shell for populate/fix work — then verified against the monitor's catch-up (service_audit / heartbeat, /jobs/status, the Monitor UI). Carries the source-verified request → cmd-arg mapping for every trigger surface (which request params become argv tokens, why a request's `force` is NOT the CLI `--force`, and why an undeclared token leaves no audit row). Use whenever a new or changed pipeline/downloader/build needs its data populated or fixed (first population of a new dataset, a backfill, bad rows to repair, a re-run after a data bug fix), whenever about to run `python -m downloads.*`/`builds.*`/`analysis.*`/`strategy.*` for anything but a throwaway study, when the user says "run X", "populate", "backfill", "fix the data", "trigger a run", "pass args to a run", "does the api map to the cmd arg", "did the monitor catch it", or asks whether a service run completed — and it covers adding new args/params so the triggered run stays incremental-only (user-directed 2026-12-05).
---

# Service-run trigger — populate/fix runs go through the service host API

User-directed 2026-12-05: "for new func to populate/fix data, should send to
respective service host api to trigger run, and check monitor can catch up
the service run; ok to add new args and param in request to only make
incremental run." Same day: "double check that respective api should map to
cmd arg" — the mapping table in section 2 IS that check, traced through
source surface by surface (and run mechanically over the tier files).

## 0. The rule

A run whose PURPOSE is to populate or fix data — the first population of a
new table, a backfill/repair, a re-run after fixing a data bug — is a
REQUEST to the owning area server's jobs API, not a hand `python -m` in the
WSL shell. After the trigger, confirm the monitor caught the run (section 4).

Why the API path, not the shell:

- The API run IS the production run: same resident env, same module-prefix
  ownership, same per-service log (`logs/<date>/<service>.log`), same
  registry the nightly chain uses — what you trigger is exactly what the
  chain would run.
- Registry parentage gives the run a handle: a caller tag that dedupes
  (same tag in flight → nothing spawned), `GET /jobs/status` polling, an
  exit code, a log tail via `GET /jobs/result`, and a stop endpoint.
- A hand shell run still SELF-registers (autoregister → service_audit +
  heartbeat), so the monitor sees it — but it gets no registry parent: no
  status poll, no registry exit code, no log tail, no stop handle, and it
  rides the dev shell env, which the no-cmd rule already bans for requests.

`python -m` stays for what it is for: throwaway `temp_scripts/` studies,
one-time SQL apply scripts, and the `_common.caution_log` CLI. Those never
populate pipeline data. (The backfill matrix in `temps-backfill` names the
OWNER to re-run — the re-run itself goes through this skill's API path.)

## 1. Find the owning service host

Ownership is a dotted-prefix check; the source of truth is
`server_cluster/_common/config.py DEFAULT_AREAS` (ports in
`server_cluster/cluster_config.json`):

| Area server | Port | Owns (module prefixes) |
|---|---|---|
| downloader | 8769 | `downloads.*` |
| builder | 8770 | `builds.*` |
| analyzer | 8771 | `analysis.*`, `text.*` |
| strategist | 8772 | `strategy.*`, `live.*` |
| monitor | 8773 | `database.*`, `llm_agents.*`, `test.*` (plus its orchestration / non-daily / fleet routers) |
| config | 8774 | no jobs surface (read-only catalog) |
| maintainer | 8775 | no jobs surface (its own `POST /jobs/{name}/run` for maintenance jobs — synchronous, hours-long) |
| llm | 8767 | no jobs surface (model host) |

The Express mirror of the same map is `CLUSTER_ROUTES`
(`data_viz/api/services/infra/py-runner.service.ts`). A module outside
every prefix is a HARD refusal (`refuseOutsideArea` — console error + a
`py-runner:no-area:<module>` caution row), never a local spawn. Adding a
new prefix means all three in-sync places: `DEFAULT_AREAS`,
`CLUSTER_ROUTES`, `cluster_config.json`.

## 2. Trigger the run

### The wire contract (`POST /jobs/run` on the owning area server)

Request — `RunRequest` (`server_cluster/_common/data_definitions.py`):
exactly three fields, everything else rides inside `args`:

```json
{ "module": "downloads.macro.us_short_rate",
  "args": ["--sleep-sec", "2"],
  "tag": "service-run:downloads.macro.us_short_rate" }
```

- `args` is a verbatim argv token list after `python -u -m` — NO shell
  (`ProcessManager.spawn` → `Popen([sys.executable, "-u", "-m", module,
  *args])`). Every token must match `^[\w.,:=@+\-]+$`, ≤64 tokens at the
  cluster, ≤8 through the UI run route below.
- `tag` must match `^[\w:@.\-+=]{1,200}$`. Same tag in flight →
  `already_running: true`, nothing spawned (the dedupe contract; the
  heartbeat-side twin is exit 10 = `EXIT_ALREADY_RUNNING`, which counts as
  a deduped OK, not a failure).
- Response — `RunAccepted`, an IMMEDIATE ack (the child keeps running):
  `{tag, module, args, pid, already_running, log_path}`. Its `args` is the
  echo of the exact argv the child got.

Poll: `GET /jobs/status?tags=a,b` → `{statuses: {tag: {running, known,
module, pid, started_at, ended_at, exit_code, adopted}}}`; `GET
/jobs/result?tag=` → the outcome + the service-log tail; `POST
/jobs/{tag}/stop` to stop one.

### The entry point is the UI (the no-cmd rule)

Never `curl` / `node fetch` / ad-hoc Python HTTP from the shell. Send the
run from the browser so it flows Vite proxy → Express → py-runner →
owning area server, and check the Express stdout for what the trigger
logged. Pick the entry by the argv you need:

1. **A step the nightly chain already runs** — Orchestration page → the
   tier → the step's Run: posts the tier file's step `args` verbatim with
   the freq guard bypassed, and the dialog shows the exact `python -m …`
   line before you submit. This is "run what the chain runs for this
   step, now".
2. **A registered service, default argv** — Monitor page → Pipeline
   processes row ▸ Run (`RunServiceDialog`): spawns `python -m <service>`
   with NO args — every sec_type the pipeline covers, the full universe,
   no `--force`. Its "Force rerun" switch only bypasses the freq auto-skip.
   (A service with neither a heartbeat row nor a service_config entry has
   no row, hence no button — use entry 1 or 4.)
3. **A whole tier** — Orchestration page title Run, or `POST
   /api/monitor/orchestration/run {file, dryRun: true}` FIRST (the plan
   echo: `{started: false, dryRun: true, tier, steps, message}` — nothing
   executed), review the echoed plan, then the real run (`dryRun` omitted).
   Poll `GET /api/monitor/orchestration/runs/:tag`.
4. **An argv no control expresses** — a POST to `/api/monitor/stream/run`
   from the open page's own context through the browser tooling (the
   `ui-test` fallback): `{service, force, args}` with the `args` you need.
5. **A page's own control** — the Run Strategy split button (main = force
   rebuild, ▼ = incremental-only), Train, Forecast, the analysis
   per-security build button. Their mappings are rows 7–10 below.

Two Express transports behind those routes (`py-runner.service.ts`):
`runPythonModule` (submit + poll to exit) and `submitPythonModule`
(resolve at the ACCEPT ack — long jobs, then poll `/jobs/status`).

### Request → cmd arg, surface by surface

Every row was traced through source on 2026-12-05; "verbatim" means the
request's list is the child's argv, unmodified.

| # | Trigger surface (request) | Module it runs | argv the child gets | Registry tag |
|---|---|---|---|---|
| 1 | Cluster `POST {area}/jobs/run {module, args, tag}` | `module` | `python -u -m <module> <args…>` verbatim | `tag`, else `<module>:<arg>:<arg>…` |
| 2 | Monitor ▸ Run: `POST /api/monitor/stream/run {service, force, args}` | `service` | `<args>` verbatim (≤8 tokens); the dialog itself sends none | `service-run:<service>` |
| 3 | Orchestration ▸ step Run — row 2's route with `force: true, args: <tier step args>` | the step's `script` | the tier file's step `args`, verbatim | `service-run:<script>` |
| 4 | Tier run: `POST /api/monitor/orchestration/run {file, dryRun?}` → cluster `POST /orchestration/run {file, arrange?, force?}` | every step's `script` | every step's tier-file `args`, verbatim — `arrange` / `force` only choose WHICH steps spawn | `orchestration:<file>:<epoch>`, per step `<tag>:<num>:<script>` |
| 5 | Maintainer chain `POST :8775/jobs/{name}/run {tiers, force, redrive, gates}` | the chain's tiers | row 4's argv verbatim; the pass-level `force` bypasses the trading-day gate ONLY — tier starts are always arranged (`start(tier)` defaults), so not-due steps still skip | — |
| 6 | `POST /non-daily/backfill {dry_run}` | the task's step `script` | tier step `args` + the check JSON's `rerun_args` | `non-daily:<service>:<YYYYMMDD>` |
| 7 | Strategy Run — `POST /api/strategy/singleton/run`, QUERY `code, sec_type, algo, fault_tolerance, force, process_id_tag` | `strategy.singleton_trading` | `--algo <algo> --sec-type <st> --codes <code>` + `--force` (unless `force=false`) + `--fault-tolerance <ft>` (ft > 0) | `singleton-run:<st>:<code>:<algo>:<ft>` |
| 8 | Train — `POST /api/strategy/singleton/train`, QUERY `code, sec_type, algo, process_id_tag` | `strategy.factors_and_algos._kernel.train` | `--algo <algo> --sec-type <st> --codes <code>` — `algo` is a ≥2-family comma list (the kernels combine families); the coordinate-sweep budget is `--sweeps`/`--max-evals` (defaults 3/400), so none is passed | `singleton-train:<st>:<code>:<algo>` |
| 9 | Forecast — `POST /api/strategy/forecast/run`, QUERY `sec_type, process_id_tag` | `strategy.forecast_next_day` | `--sec-type <st>` (+ `--codes important` when stock) | `forecast-run:<st>` |
| 10 | Analysis single-security build — `POST /api/analysis/run-analysis {module, sec_type, code}` | `analysis.<module>`, whitelist `mov_ave_spread`, `pe_and_dividends.pe`, `pe_and_dividends.dividends` (the 2026-12-17 split of the former nightly `pe_and_dividends`), `debt_analytics`, `macro_analytics`, `analysis_signals.valuation` | `--sec-type <st> --code <code>` (SINGULAR `--code`) | `analysis-run:<module>:<st>:<code>` |
| 11 | `POST {area}/processes/{service}/start` | a RESIDENT | its configured args — no request args; 404 for a non-resident. Residents only, never a populate path | — |

Rows 7–9 ride `submitPythonModule`; rows 2–3 and 10 ride `runPythonModule`
(row 2's route releases immediately, row 10's waits and returns the tail).
Strategy / analysis params are snake_case API names for kebab CLI flags:
`sec_type` → `--sec-type`, `fault_tolerance` → `--fault-tolerance`.

**argv-side facts** (each the cause of a real mis-trigger):

- **Tokens are whole words.** Charset `^[\w.,:=@+\-]+$` per token: no
  spaces, no `/`. `--codes 000001 000015` is three tokens, `--algo a,b`
  is one; a path-valued flag (`--out-root /mnt/…`) cannot ride the API —
  the module's default applies.
- **An omitted tag is derived as `<module>:<arg>:<arg>…` and must ALSO fit
  the tag charset** — an arg carrying a comma (`--algo a,b`) makes a
  tag-less submit 422. Send an explicit tag for such runs (every Express
  path does; `clusterSafeTag` turns `,` into `+`).
- **Absent scope tokens mean EVERYTHING.** No `--sec-type` → every
  sec_type the pipeline covers (`resolve_sec_types`); no `--codes` → the
  sec_type's full universe. `--code` (singular) is the analysis / build
  single-security recompute mode (mutually exclusive with `--force`, and
  with `--codes`); `--codes` is `CodeScope` (`test` / `all` /
  `important` / explicit codes, `nargs='+'`).
- **`--force` is per-module, not universal.** Audit 2026-12-05 over the
  135 entry points: 93 declare it (90 in their own tree; the three
  `builds.text.*_news` via the shared `qa_news_base` engine); the other
  42 — nearly all downloaders (composition / archive / trend / stream /
  margin / options / reports), plus `analysis.analysis_insights` and
  `live.live_signals` — have none: a downloader's full mode is its own
  flag (`--full`, `--rescan`, `--force-quarter-start`) and its default IS
  the incremental fetch. Before putting a flag in `args`, read the
  module's `add_arguments` AND the shared helpers it calls
  (`add_force_arg`; `add_date_range_args` / `add_common_build_args` →
  `--start-date --end-date --force --date`; `add_sec_type_arg`;
  `add_code_arg`; `CodeScope.add_arg`).
- **Today `--force` enters argv from exactly three places**: the strategy
  Run route (row 7), two `rerun_args` lists (`downloads.etf.efunds.intro`,
  `downloads.etf.huatai_pb.intro`), and wrapper modules that spawn their
  own child (`strategy.weekend_run`, the trainer's final run). No
  orchestration tier file carries it — every tier step runs in its
  default (incremental) mode.
- **A token the module doesn't declare exits 2 BEFORE registration.**
  Both base classes parse first (`DataPipeline.execute`,
  `DownloadJob.execute`: "bad-argv exits are not audited as runs"), so
  argparse's `unrecognized arguments` leaves no heartbeat, no audit row,
  no caution — only the registry result (`exit_code: 2`) and the log
  tail. (The delegating builds — `allow_unknown_args = True`:
  `builds.bond`, `builds.stock`, `builds.macro`, `builds.us_macro` —
  re-parse strictly inside the pipeline (`builds/bond/pipeline.py`
  `ap.parse_args()`), so there the exit 2 lands AFTER registration —
  and argparse exits via SystemExit, which the excepthook never sees,
  so the audit row still closes as a NORMAL "process exit" with no
  caution: `is_normal_exit = true` there does NOT certify exit 0 — the
  registry `exit_code: 2` + the log tail are the only evidence.)
- **Re-check the config-driven argv whenever you edit it** — a tier
  step's `args` or a `rerun_args` list: `node
  temp_scripts/check_run_args_mapping.mjs .` (a git-ignored throwaway —
  recreate it from this rule if absent) compares every `--flag` token
  against the target module's declarations (literal or shared helper).
  2026-12-05: 130 steps / 35 flag tokens / 10 rerun tokens → 0 undeclared.

### Three different `force`s — only one is the CLI flag

| Where it lives | What it does | Reaches argv? |
|---|---|---|
| `args: ["--force"]` (or a tier / `rerun_args` entry) | the module's own full-rebuild mode | it IS argv |
| `force` in `POST /api/monitor/stream/run` (rows 2–3) | bypass the freq auto-skip ONLY — the dialog's switch reads "Force rerun — bypass the freq auto-skip" | never |
| `force` in the cluster tier run `POST /orchestration/run` (row 4) | spawn the not-due steps anyway when `arrange` is set ("the steps' own incremental guards still apply"); without `arrange` it does nothing | never |
| `force` in the maintainer chain request (row 5) | bypass the trading-day gate ONLY — its tier starts are always arranged, so not-due steps still skip | never |
| `force` on the strategy Run route (row 7) | DEFAULT TRUE → appends `--force`; only the literal string `force=false` omits it (`force=0` still forces) | yes |

The consequence to remember: the Monitor page's Run button with "Force
rerun" ON still spawns an INCREMENTAL run, because the dialog passes no
args. A rebuild through that route needs `args: ["--force"]` — and the
module must declare it.

### Guards a UI run meets (know them, don't fight them)

- **Freq auto-skip** (row 2's route, `force` false): skipped with the
  reason when the service's last successful exit is inside its
  service_config freq period — daily 1h (user-directed 2026-12-11
  "update 4hr to 1hr"; the 4h before it from 2026-12-10 "daily
  skip/postpone only if last run < 4 hr, not 24 hr"; the arrangement's
  daily not_due verdict shares the same rolling window, while the
  board's next due is the service's own `start_time` boundary),
  weekly 7d, monthly 30d,
  quarterly 92d, semiannually 183d, `once` = any success ever;
  `occasionally` / `on_demand` never skip, and `on_demand` is the
  `default.json` fallback (no auto-skip for a service without its own
  freq). The skip is the incremental no-op working — data is current.
- **Parallel-services conflict**: refused outright, NOT bypassable by
  force — edit the service_config lists to lift it.
- **Tag dedupe**: the service-run tag is per-service (args are NOT part
  of it) — a concurrent run of the same service dedupes onto one process,
  and two steps sharing a module dedupe onto each other.

## 3. Keep it incremental-only — add the arg only when missing

- **Incremental-only is an argv property: no full-mode token in `args`**
  (no `--force`; for a downloader no `--full` / `--rescan`), plus the
  scope tokens you want — `--sec-type index --codes test` for the TEST
  scope only, explicit codes, or none for the full universe (never a
  hardcoded list: the run-scope rule in `oxpicious-dev-conventions`).
  Every surface already defaults to that: the tier runner, both Run
  dialogs and the chain pass no `--force` (the non-daily backfill appends
  its check JSON's `rerun_args` — two carry `--force`), and row 7 opts
  out with `force=false`.
- **So "only make an incremental run" usually needs NO new arg.** What it
  may need is the guard bypass: an incremental re-run of a service whose
  last success sits inside its freq window must carry `force: true`
  (rows 2–3) or it answers `started: false, skipped: true` — with `args`
  still free of `--force`.
- **Adding a new run arg/param is sanctioned** (user-directed 2026-12-05)
  when the module cannot express the slice you need — never widen a run
  to `--force` because the request "lacks a param":
  1. Scope → declare it through `CodeScope.add_arg` (and
     `add_sec_type_arg`) on the module's `add_arguments`, then pass it as
     `args` tokens (≤64 at the cluster, ≤8 on the run route).
  2. More than the route can carry, or a first-class knob → add a typed
     param on the route and append it to argv the way
     `data_viz/api/services/strategy/run-scripts.ts` does (route +
     service + `src/lib/api-client` + `shared/types`), typed like every
     payload crossing a boundary.
  3. Only a new module PREFIX (not a new flag) changes the cluster:
     `DEFAULT_AREAS`, `CLUSTER_ROUTES`, `cluster_config.json` in sync.
- On record: the Run Strategy split button's incremental `force=false`
  mode (2026-12-01); `/api/monitor/stream/run`'s `args` pass-through
  (the Orchestration step Run sends the tier args through it);
  `analysis.mov_ave_spread --steps <detail_name,…>` (2026-12-07 — narrows
  an incremental / `--backfill` run to the named internal TableSteps, e.g.
  `--steps mov_ave_money_flow` to (re)build only the money-flow table;
  exit 2 with `--force` / `--code`; 2 tokens through row 2's route).
- The incremental SCOPE is per code (staggered bar arrival) — the planner
  computes each code's own frontier (`analysis.volatility.incremental.
  IncrementalPlanner` is the pattern); a scope arg narrows the run, never
  what the table holds.

## 4. Check the monitor caught up the run

Catch-up is entirely POLL-based — child self-registration, 60s heartbeat
beats, a 5s registry sweep, a ~60s adoption sweep, a 30s UI refresh.
There is no push. What a run leaves behind:

- At START the child `autoregister()`s (every `DataPipeline.execute`):
  one `monitor.service_audit` row INSERTed + a `live_parallel` slot
  claimed, and a beat thread upserting `monitor.service_heartbeat`
  (fresh `beat_at`, progress columns) every 60s.
- At EXIT `_write_stop` closes the audit row (`ended_at`, `exit_reason`,
  `is_normal_exit`) and stamps the heartbeat (`stopped_at`,
  `stop_reason`); an abnormal exit lands ONE deduped
  `monitor.caution_log` row (Monitor → Cautions; resolve it there after
  fixing).
- The area registry's adoption sweep re-attaches open audit rows whose
  pid is alive — runs it did not spawn still show up, `adopted: true`.

The check, in order:

1. **Immediately — the ack.** `RunAccepted.args` is the echo of the exact
   argv the child got: confirm it is what you meant before waiting on
   anything. `already_running: true` = deduped onto a live run (done — do
   not retry-spam). Then poll `GET /jobs/status?tags=<tag>` (running →
   exit_code) and `GET /jobs/result?tag=` for the log tail. **`exit_code:
   2` within seconds + no audit row = argparse rejected a token** — a
   request → argv mapping bug, not a monitor miss: read the tail, fix the
   token (see "argv-side facts").
2. **Within ~60s — Monitor UI** (`/monitor`) → Pipeline processes table:
   the row flips to `running` (first beat lands ~60s; the page refreshes
   every 30s; live = beat age < 240s), then `stopped` after exit. Expand
   the row for the run history and the run-log viewer. A service
   registered in service_config but never run shows as a `never` row —
   if yours shows `never`, it never started.
3. **Authoritative — the audit row:** `SELECT started_at, ended_at,
   exit_reason, is_normal_exit FROM monitor.service_audit WHERE service
   = '<dotted.module>' ORDER BY started_at DESC LIMIT 5;` — caught = a
   row with your `started_at`; healthy finish = `ended_at` set +
   `is_normal_exit = true` ("process exit") — but that flag does not
   certify exit 0 for the delegating builds (a SystemExit 2 from a bad
   token still closes the row "process exit"; see the argv-side facts),
   so cross-check the registry `exit_code` when a run finished
   suspiciously fast. `signal SIGTERM` / `unhandled exception: ...` =
   abnormal → its Cautions row names the log file
   (`logs/<date>/<service>.log`).
4. **Tier runs** — `GET /api/monitor/orchestration/runs/:tag` per-step
   states `pending | waiting_priority | running | queued_resource | done
   | failed | skipped_not_due`.

Do not conclude "the monitor missed it" before ~2 minutes (beat 60s +
UI 30s + adoption 60s) — but recognize the exit-2 signature first, it is
instant and needs no waiting.

## 4b. A scoped PROBE of a windowed service must never exit normally

A normal exit IS the window's success signal: arranged `due` plus a
`monitor.service_audit` row with `is_normal_exit` and `ended_at >
arranged_at` takes the service OUT of the chain's to-run queue
(`success_since_arranged` — "ran since arranged" on the board) until the
next arrangement. A one-code verification probe that reaches its normal
end therefore shelves the REAL backlog: a killed quarterly / once crawl
the chain would have resumed on every pass now waits for its next
window. Hit twice on the report crawls — 2026-12-03 on
`downloads.reports.szse.archive`, 2026-12-06 on
`downloads.etf.szse.reports` (the probe's 2-second exit shelved 94
never-probed ETFs).

- Probe a service whose window is still OPEN (a due once / quarterly /
  semiannually / monthly step) only with the child SIGKILLed before it
  can end on its own: `temp_scripts/watch_and_kill_probe.py <service>
  <logfile> <regex>` waits past the log's current end for the line that
  proves the point, then kills the pid on the service's live heartbeat
  row (a child this session spawned — never a real run). An abnormal
  exit leaves the window open; the next chain pass resumes the ledger.
  A probe of a service whose window is already satisfied ("once —
  done", "within freq window") may exit normally.
- A probe that DID exit normally: re-mark its audit row not normal with
  an explicit reason and drop the ledger rows it wrote —
  `temp_scripts/revert_probe_window_side_effects.py` (guarded on the
  probe's exact rows; dry-run first, `--apply` to write) is the
  2026-12-06 pattern. Never delete the audit row: the trail stays, the
  verdict is corrected in place.

## 5. A trigger is not a registration

An API-triggered run populates/fixes data NOW; it does not join the
nightly chain. A new populate function still needs the
`new-dataset-setup` §7 registration — the orchestration tier step, the
service_config entry (its `freq` powers the run-guard auto-skip and the
`never` row), and the daily/non-daily freshness checks — or the table
goes stale the day you stop remembering to trigger it.

## Non-negotiables (the classic failures)

- **Never hand-run `python -m` to populate or fix data** — the API run
  is the production run; the shell run is the untracked twin.
- **Never trigger by curl/shell HTTP** — the request goes through the
  UI/browser path, same as every verification request (no-cmd rule).
- **A request's `force` is not the CLI `--force`** (the strategy Run
  route is the one exception) — the token must be in `args` to rebuild,
  and absent to stay incremental.
- **`--force` is per-module** — read `add_arguments` and its helpers
  first; an undeclared token exits 2 and leaves no audit row (the
  delegating builds: after registration, with the row closing
  "process exit" — see the argv-side facts in §2).
- **Never widen a run to `--force` because the endpoint lacks a param** —
  add the arg/param (sanctioned), keep the run incremental.
- **Never retry-spam a dedupe** — `already_running` / audit exit 10 is a
  healthy "already in flight", not a failure.
- **Never declare the monitor blind before ~2 min** — check
  `monitor.service_audit` first; catch-up is poll-based.
- **Never let a probe of an open-windowed service exit normally** — its
  success signal shelves the real backlog (§4b): SIGKILL the probe's
  child once the log proves the point.
- **A trigger is not a registration** — without the §5 registration the
  data is populated once and stale forever after.
