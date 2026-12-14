# oxpicious-trading — agent instructions

Always-loaded workspace instructions. The skills under `.agents/skills/`
carry the details; this file routes to them and pins the preferences that
must apply even when a skill is not invoked.

## Skill routing — load the matching skill BEFORE that kind of work

Do not wait for the user to name a skill; invoke it via the Skill tool as
the first step of the work:

- ANY code change, DB work, script run, or verification in this repo →
  `oxpicious-dev-conventions`
- ANY new analysis / strategy entry point, or ANY change to WHICH codes
  a pipeline, SQL check, orchestration tier or page covers (a scope
  narrowing, a universe, a "these indices only" rule) → the "Run scope"
  section of `oxpicious-dev-conventions` + `_common/code_scope.py`
- ANY new dataset / data source onboarding — "add X data", a new stats
  table + downloader (daily + archive) + build + view + API + UI +
  orchestration/monitoring registration → `new-dataset-setup`
- ANY change to WHICH tasks gate which — a task's `dependent_prev_task`
  (service_config), a new orchestrated task's dependencies, the nightly
  chain's TASK ENGINE (`server_cluster/maintainer/task_graph.py` /
  `task_driver.py`), the `resource_class` pools, WHEN a row is due or
  cleared (the arranger's gap memory and repair priority,
  `server_cluster/monitor/arrangement.py`) or what picks the to-run
  queue up between passes (the 10-minute queue driver
  `server_cluster/maintainer/queue_drive.py`, its stand-down and the
  failure backoff), or any "why is X waiting / not starting / still
  due" question on the to-run queue → the "The task engine" section of
  `scripts/orchestration/README.md` (the unit is the TASK, never the
  tier file; `GET /task-plan` on the maintainer reads the graph live;
  `MAINTAINER_PIPELINE_TASK_ENGINE=0` is the rollback)
- ANY run whose purpose is to POPULATE or FIX data — first population of
  a new dataset/table, a backfill/repair of rows, a re-run after a data
  bug fix — or any "run X" / "trigger a run" / "did the monitor catch
  the run" question → `service-run-trigger` (trigger via the owning
  server_cluster area server's `POST /jobs/run`, never hand `python -m`;
  keep the run incremental-only by adding args/params when the request
  cannot say so; then verify the monitor catch-up)
- ANY dataframe / pandas / numpy / cudf code — new compute, rolling /
  groupby / shift, dtypes, DB fetch or bulk-write paths, or a run logging
  `[cudf fallback]` lines → `cudf-dtypes`
- ANY compute whose GPU working set scales with the universe (wide
  cross-sectional or (T, N, N) tensor passes, cross-pair / cross-pool
  full-universe frames), any chunking of source data to fit VRAM
  (smaller pandas/cudf frames per pass), or any CuPy/cuda MemoryError /
  GPU OOM / silent numpy-kernel fallback in a run → `vram-chunking`
  (the pre-check gate is 8 GiB free VRAM since 2026-12-07 — probe free
  VRAM at run time, size chunks from it, cut along group edges)
- ANY DB write / insert / upsert / purge / DDL apply → `db-sql-write`
- ANY table creation/alter with a type/kind/state/family column, or any
  label-vocabulary domain change → `db-smallint-type-codes`
- ANY authoring/extending of the DB-semantics knowledge graph (llm.kg_*
  entities/edges, seed files under
  `database/sql/llm/static/knowledge_graphs/`, a table's KG payload in
  its own DDL file's leading banner under `database/sql/`) →
  `kg-db-semantics`
- ANY decision about WHERE a `data_viz/` surface lives — a new page,
  panel, endpoint, service fn, api-client fn or sql view under
  `data_viz/`, any "which app does this belong to" question, any move of
  a surface between the DataViz app (`/dataviz/*`, market data from
  `stats.*`) and the Analysis app (`/analysis/*`, computed data from
  `analysis.*`), or UI for a table built into the analysis schema (it
  surfaces in the Analysis app, NOT dataviz) → `dataviz-vs-analysis`
  (user-directed 2026-12-09: "if data is built in analysis, do not need
  to show in data viz; in py and sql should be analysis not stats")
- ANY new or edited UI component / page piece under `data_viz/src` — a
  component, panel, table, form, button, chip, dialog, page section;
  chart internals additionally route to `ui-charts` — → `ui-reuse`
  (import & inherit the existing shared components first; when one
  almost fits, extend it with NEW PROPS — a tweaked near-copy of a
  shared component is a bug)
- ANY chart component, ECharts option builder, or chart tooltip/colors
  under `data_viz/src` → `ui-charts`
- ANY stacked multi-chart panel with a shared time window, time slider,
  or cross-chart hover/tooltip sync under `data_viz/src` →
  `time-slider-dev`
- ANY verification of `data_viz/` work → `ui-test`
- ANY code that runs in the LLM py sandbox (sandbox_* tools,
  deep-agent compute) or any change to the sandbox env/limits/monitoring
  (`llm_agents/sandbox/`, `py-sandbox` compose service) →
  `py-sandbox-env`
- ANY docker engine / Docker Desktop outage or restart (docker pipe
  errors, engine not responding, compose containers down,
  `database/docker-compose.yml`) → `docker-restart`
- ANY 500 / stale response / change-not-showing from the data_viz dev
  stack (Vite 5173 + Express 3001 under `npm run dev`), any "npm dev
  not refreshing", or before deep-debugging an API error whose stack
  trace may be stale → `npm-dev-restart`
- ANY change or improvement plan for the deep agent harness
  (`llm_agents/deep_agents` — core loop, planning, graph, delegation,
  prompts, server, memory / verification / eval design) →
  `deep-agent-blueprint`
- ANY langgraph / deep-agent test or probe that would call an LLM → run
  it on the DUMMY LLM double (`test/dummy_llm` at the project root —
  the request→response `DummyLlmProvider` in-process, matched request →
  the feature's canned reply; the kg/jev cucumber assertion datasets
  stay in the sibling `test/dummy_langgraph`), or HTTP-sim against the
  resident local-model host's dummy-1 endpoint (127.0.0.1:8767) with
  rate-limit error injection; see `deep-agent-blueprint`
- ANY change to the resident local-model host (`server_cluster/llm` —
  the server cluster's llm area (ex `llm_agents/local_model_host`),
  the FastAPI over the repo's local AI models by
  KIND: ``tokenization`` (StructBERT word segmenter), ``jev`` (Jev /
  System One decision models — OneJev; the standard `/v1/systemone`
  contract: noul/choice/score → calibrated probabilities), ``ocr``
  (PaddleOCR-VL image transcription — the `/v1/ocr` contract: image
  files → the extracted text), plus the OpenAI chat completions
  surface and the model load/offload management) → keep the serving
  contracts: the segmenter is host-first with an in-process fallback
  (`_common/tokenization/chinese_word_segmenter.py`), the dummy-1
  simulation preserves the former standalone dummy-llm server
  (`test.dummy_llm.server`, removed 2026-11) semantics verbatim
  (Bearer-401 code 1002, zhipu-coded 429s, POST /control)
- ANY use of the Jev decision models — code/agents asking for
  calibrated probabilities or typed decisions (noul/choice/score),
  the `/v1/systemone` contract, the deep-agent decision submodule
  (`llm_agents/deep_agents/langgraph/decision/`), or debugging
  systemone responses → `jev-systemone`
- ANY daily OHLCV / K-line study (fetching index/etf/stock bars,
  MA/RSI/MACD/momentum studies) or interpretation of the Chinese volume
  vocabulary (放量, 缩量, 量价背离, 缩量弱反弹 …) → `ohlcv`
- ANY work on the holiday / weekend study — the closure taxonomy
  (weekend / short holiday / long holiday incl. the leave-bridging rule),
  the `analysis.holiday_events` / `holiday_days` / `holiday_study_days`
  tables, the `analysis.holiday_study` pipeline or its weekly
  `analysis_weekly` tier, `/api/analysis/holiday/*`, the Commons Holiday
  page — or any "what happens before / after a holiday or weekend"
  question → `holiday-weekend-study`
- ANY debt / money-market work (PBoC OMO / 逆回购 / outright repo
  买断式逆回购 / MLF, SHIBOR, LPR, ChinaBond 国债 yield curve, pboc_oma
  policy notices — the `stats.debt_*` tables, `v_debt_daily`, the
  `builds/bond` pipeline, `/api/debt`, the Debt Market page, the CN
  region of the Macro page `/dataviz/macro` — the PBoC policy side, split
  from the Debt page 2026-12-04 — or the CN branch of the macro
  classification: `stats.macro_classification` sector `CN`, the
  `stats.v_cn_macro_series` view, the `macro_source` `debt_*` codes — and
  the PBoC monthly statistics shown in that CN region: 社会融资规模 AFRE,
  存款性公司概览 M0 / M1 / M2, 官方储备资产, 境外人民币资产 — the
  `stats.pboc_*` month-end tables, `v_pboc_monthly`, the `builds/pboc_stats`
  pipeline, `/api/pboc/stats`, the `macro_source` `pboc_*` codes)
  → `debt-market`
- ANY deletion / cleanup / pruning of files under `temps/` or
  `temp_data/`, any "safe to delete" suggestion, or repair of missing /
  stale / superseded downloaded source data → `temps-backfill`
- analysis_signals semantics (rule cells, history vs live, the seven
  standalone close-price families + crowdedness / volatility / seesaw
  + the money-flow four) → `signals-live-vs-history` (the
  options_wall / options_vix families were REMOVED 2026-12-09,
  user-directed — the derivative options data they read stays)
- financial/biz semantics of the mov_rsi / bollinger / ma_cross /
  momentum / rf_break / rebound / macd / volatility / vwap / mfi /
  cmf / ad signal families
  (trigger meaning, parameters, sides, evidence) → `signals-biz-logic`
- ANY work on the money-flow indicators — the ma-spread pipeline's
  `money_flow` step + `analysis.mov_ave_money_flow` (VWAP / MFI / CMF /
  A-D), the four signal families over it, or the OHLCV input-mode
  availability (`ohlcv_input`: which indicators a security's source can
  compute — the Short-Term Movs pick's disabled buttons) → `ohlcv` +
  `signals-biz-logic`
- ANY work on the no-action / negative-confidence tier — the
  invalidation module (`engines/no_action`), the reject tier
  (`engines/reject`), the `no_action_signals` table, per-family
  invalidation / misleading conditions, or the recent-days same-type
  fatigue filter → `signals-no-action`
- ANY work on the CUSTOM rules tier's no-action rules — `no_jump` and
  the one-sided `no_*` sub types 6605..6609 of
  `analysis.analysis_signals.custom` (the jump day resolved by its
  prior knowledge: the prior-5-row EMA6 move, turnover vs normal, the
  ETF jump breadth) → the "CUSTOM tier's no-action rules" section of
  `signals-no-action` (the study record, the decision table, the
  negatives) + `analysis-signal-ui`
- ANY work on the analysis Signals UI — the `/analysis/signals/*`
  page bucket (Short-Term Movs / Recent Movements, Hedge Pairs, Options,
  Oracle, Debt Signals, Valuation; the Signal Rules Audit moved here
  from the Composites tab 2026-12-13) —
  its rules / valuation curves / performance history panel + the
  `analysis_signals.valuation` substrate and the
  `analysis_signals.valuation_performance`
  dated forecast runs behind it), a
  page's scope branches (equity / debt panels), the signal panels or
  the `signal-code-trend` kit → `analysis-signal-ui` (EVERY signals page
  models Short-Term Movs: the pick strip, the RULES above the chart, the
  history below it)
- ANY change to the singleton strategy training model (Train Model =
  `strategy.factors_and_algos._kernel.train` — the CONVOLUTION KERNELS,
  the strategy's ONE trained param since 2026-12-12, user-directed
  "totally remove the existing model config setup, remove
  kelly/omega/optuna and all": one gate kernel (a weight per family at
  t, the ONLY action source) + five history 1-D kernels (t-1..t-5,
  amplified on agreement, nullified on disagreement), weights ∈ 0 /
  0.5 / 1 / 2, neutral = naive gate + history off = the equal blend;
  PLUS the three TODAY KERNELS (2026-12-13, user-directed "only Today":
  valuation / risk / position — confidence SCALERS reading today only
  (cheap, low-risk, light book → bigger BUY / smaller SELL, the opposite
  states the other way; never fire an action, never flip a side, never a
  history input), inert at weight 0 = the default), the GATE-CONTROL
  INVARIANTS (2026-12-14: gate alone triggers at `|gate_raw| >=
  conf_threshold`; amplifiers never lift a sub-threshold gate, never
  cancel/veto a fired gate below `conf_threshold`, never flip side;
  `kernel_scale` records the applied post-clamp factor), the HIERARCHICAL
  STAGED trainer (2026-12-12, refactored 2026-12-14 for demand-based
  stage budgets, exact mid-coord cap, per-segment `FamilySignalCache`,
  and exact `KernelStudy.memo`: Stage A gate sweeps — family selection,
  history off → Stage B history sweeps at the frozen gate → Stage C
  amplification on its 7-level grid 0/0.25/0.5/0.75/1/1.5/2 (1 sweep) →
  Stage D the today-kernel weights on that frozen structure — over a
  Calmar loss + the strict OOS gate vs the gate-only baseline; the
  weight-matrix / Optuna / Omega / Kelly trainer is REMOVED; the search
  itself runs on the DISK-CACHED NUMBA KERNELS of
  `_kernel/numba_kernels.py` (2026-12-14: `@cached_njit` blend +
  backtest + pooled DD over `SegmentArrayCache`'s pre-aligned arrays,
  the `@cached_cuda_jit` CSCV PBO, the njit GateBootstrap — every one
  BIT-IDENTICAL to its kept pandas / Python reference, the exactness
  contract + the four parity traps are in the skill's Part 26;
  `NumbaCache.prewarm()` is incremental — an entry point imports its
  kernel modules after `bootstrap_runtime()` and calls it again)), the
  SINGLETON RUN TAIL HOOKS (`PortfolioSyncRunner` with `classified_date`
  daily guard + `ForecastSyncRunner` with narrow `purge_anchors.sql`
  firing only for the nightly portfolio), the CUSTOM signal family (2026-12-13,
  user-directed "add custom signal to gate kernel": the Signals →
  Custom page's tier `analysis_signals.custom_signals` as a GATE-only
  family — never a history lag input), the trained `algo_configs`
  params shape (v7 `kernel` block; v8 = the same block plus a live
  today-kernel block — an all-inert kernel still serializes as v7), or
  plans to
  parametrize trained configs (signal cancel rules between families,
  signal weights, position-aware sizing utils, max-return goal) →
  `singleton-strategy-tuning`
- news provider/content audit (text.news_providers /
  text.news_provider_audit / text.news_content_audit), the
  `text.news_audit` pipeline or the 5-day audit window grid →
  `news-audit` (the News Audit (新闻审计) UI page + its
  `/api/text/news-audit/*` endpoints were REMOVED 2026-12-05,
  user-directed; the pipeline + tables remain — the registry's
  is_blocked still backs the news feed's default blocklist)

## cudf preference (short form — the `cudf-dtypes` skill is authoritative)

- Whole-frame pandas is the default: grouped rolling / shift / diff via
  the shared `_common.df_utils` helpers and elementwise `where`-chains run
  on GPU under cudf.pandas; prefer ONE whole-frame grouped pass over
  per-group compute loops.
- Plain host numpy only as ONE per-group boundary core for gather/index
  algorithms (positional gathers, sparse tables, row×day 2D grids, DB
  array-literal building) — unwrap once via `host_array`, materialize via
  the REAL DataFrame ctor, document the boundary in the module docstring.
- NEVER mid-flow hybrids: `pd.Series(host_ndarray, index=...)` and
  `Series.take(host_positions)` return garbage-length Series under
  cudf.pandas 26.08 (2026-10-02 probes). No scalar-`pd.NaT` column init
  (infers str). No `np.searchsorted` on proxy positions — use prefix-rank
  arithmetic.
- A dataframe refactor is done only when the output is bit-identical
  (per-code md5 A/B) AND the `[cudf fallback]` signature mix does not
  grow.

## Standing conventions (details in `oxpicious-dev-conventions`)

- All code changes are made directly on the `main` branch — do not create
  or switch to separate feature branches unless explicitly asked.
- Never delete files under `temps/` / `temp_data/` — stale, superseded,
  or missing source data is repaired by backfilling (re-run the owning
  downloader / build; it re-fetches and overwrites in place), never by
  deletion, and deletion is never proposed (details in the
  `temps-backfill` skill).
- Backend Python is class-first OOP: implement with classes — pydantic
  (`BaseModel`) for typed payloads — rather than module-level static
  functions; free functions only for tiny pure helpers and throwaway
  `temp_scripts/` scripts.
- SQL-first DB changes (`database/sql/`), then bridge to Python.
- Pipelines are incremental by default (`--force` purges + regenerates);
  reads filter on the target table's primary key.
- Run Python through WSL conda (command in the conventions skill); scope
  test runs with `--sec-type index --codes test`.
- Runs that POPULATE or FIX data go through the respective service host
  API (the owning server_cluster area server's `POST /jobs/run`, checked
  against the monitor's catch-up; `python -m` stays for throwaway
  `temp_scripts/` + one-time SQL) — adding new request args/params to
  keep a triggered run incremental-only is sanctioned (user-directed
  2026-12-05; details in the `service-run-trigger` skill).
- Throttle backoff — T+1 after a source-throttled PE run (user-directed
  2026-12-05 "if last time got 429 or 400 or other err that repeatedly
  failed indicative of too many requests, wait t+1 day to start again"):
  the three PE services (`downloads.index.csindex.pe`,
  `downloads.stock.sse.pe`, `downloads.stock.sse.pe_latest`) stop at the
  throttle verdict and record a `source throttled` exit in
  `monitor.service_audit`; NO surface starts the service again before
  T+1 (the China day after that exit) — the ledger is
  `_common/throttle_backoff.py`, the verdict + exit recording
  `downloads/_common/gating.py`. Never hand-restart a throttled PE
  service the same day (`--force` is the explicit operator bypass).
- Edits to sources that RESIDENT servers or stream pollers import go
  live within a scan or two (the watchdog's staleness restart): land
  every batch import-complete (exports before importers) and run an
  import check right after it — a half-finished import graph
  crash-loops the resident and trips the supervisor's crash-loop guard
  (2026-12-05; details in the conventions skill).
- Run scope (user-directed 2026-11-29; details in the conventions skill):
  development / nightly = ALL indices — every pipeline builds the
  sec_type's full universe by default; the 10 named indices
  (000001, 931743, 931160, 931071, 000015, 930708, 931994, 931594,
  000683, 000991) are the TEST scope only. The scope is ALWAYS a passed
  argument (`_common.code_scope.CodeScope`: no `--codes` = all,
  `--codes test`, or explicit codes) — never hardcoded to UI, py or sql
  (no code list in a pipeline / config / SQL view / check / tier file /
  page). Incremental scope is per code (staggered bar arrival).
- Important codes only for stocks (user-directed 2026-12-06 "only
  important stocks are used for computation"): a stock-scope
  development / nightly computation passes `--codes important` (the
  curated `importance_rank <= 1` codes) — never the full stock universe
  unless explicitly said; `analysis.analysis_signals.valuation` passes it
  likewise ("only
  compute important codes for valuation as well" — industry and the debt
  curves have no importance ranks and stay whole). A code outside the
  nightly scope is computed ON DEMAND by the page's ad-hoc run button
  (the shared `AnalysisRunButton` → `POST /api/analysis/run-analysis`,
  shown when the security's data is not found or missing its latest
  date); checks mirror the important-codes scope.
- Throwaway scripts and outputs go in `temp_scripts/`.
- Check views / resident query files are LIVE production SQL — never a
  debug wrapper (EXPLAIN ANALYZE, study LIMITs): the 2026-12-07 07:00
  daily check executed a leftover EXPLAIN ANALYZE for 7.8 hours and
  wedged the maintainer with no audit row. Study EXPLAINs run from
  `temp_scripts/` under a `statement_timeout`; check connections keep
  theirs (`_CHECK_STATEMENT_TIMEOUT` / `_PASS_BUDGET_S` in
  `server_cluster/maintainer/daily_check.py`).
- Verify changes by sending the request from the UI and checking the
  logs — never by directly testing in Python (details in the conventions
  skill).
