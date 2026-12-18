# oxpicious-trading — agent instructions

Always-loaded workspace instructions. The skills under `.agents/skills/`
carry the details; this file routes to them and pins the preferences that
must apply even when a skill is not invoked.

## Skill routing — load the matching skill BEFORE that kind of work

Do not wait for the user to name a skill; invoke it via the Skill tool as
the first step of the work:

- ANY code change, DB work, script run, or verification in this repo →
  `oxpicious-dev-conventions`
- ANY statistic COUNTED OVER HISTORY — a percentile / quantile /
  rank-vs-own-history, historical sigma, rolling or expanding / pooled
  correlation, a distribution or count of percentage changes, any
  "how unusual is today vs its history" gauge or stats-audit window,
  any yearly / anchored pool design — → `history-lookback`
  (user-directed 2026-12-15: by default look back AT MOST 5 years
  trailing — `_common/lookback.py` MAX_LOOKBACK, 1260 rows / 1826
  days; where a professional named standard exists for an indicator
  (RSI 14, the 52-week range, beta 5y monthly, Sharpe 36m, momentum
  12-1) the professional window wins; longer than 5y needs an explicit
  named exception — since-inception track records, drawdown from peak,
  cumulative bookkeeping; expanding is banned for history statistics;
  daily rolling is the measured-cheap default — never an anchored /
  stride pool without a measured reason)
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
  failure backoff), the maintainer's HALT face (`POST /halt` —
  `server_cluster/maintainer/halt.py`: pause a scope's running
  orchestrated tasks into the to-run queue), or any "why is X waiting
  / not starting / still due" question on the to-run queue → the "The
  task engine" section of `scripts/orchestration/README.md` (the unit
  is the TASK, never the tier file; `GET /task-plan` on the maintainer
  reads the graph live; `MAINTAINER_PIPELINE_TASK_ENGINE=0` is the
  rollback)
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
- ANY new feature development for the UI and its py backend — a new
  page, panel, tab, dialog, form, column, endpoint or service fn, or any
  "add a hint" / "explain this on the page" request, or a design drifting
  text-heavy — → `new-feature-dev` (the UI is CONCISE and DATA-CENTRIC:
  the page renders numbers / chips / tables / charts, never prose;
  explainer + hint text lives in code comments and hover affordances —
  Tooltip / InfoMark — never printed on the page, and payloads carry
  data, not prose fields; user-directed 2026-12-15, the singleton
  model-config refactor to one kernels chip row is the bar)
- ANY decision of HOW a piece of data renders in the UI under
  `data_viz/src` — a new chart / panel / gauge / table for a payload,
  any "visualize X" / "show Y on the page" request, any option-builder
  or layout choice whose form the request does not already pin — the
  PRIOR THINKING step: classify the payload's NATURE first (time series
  vs cross-sectional snapshot vs history-stat percentile/sigma vs
  portion vs audit vs events vs relationship vs KPI) and let the nature
  pick the render; accompanying text is ONE short sentence summary
  and/or a concise data-centric table, never prose →
  `ui-data-rendering`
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
  + the money-flow four) → `signals-live-vs-history` (the OLD
  options_wall / options_vix families were REMOVED 2026-12-09,
  user-directed — the derivative options data they read stays)
- ANY work on the options → UNDERLYING signal families (`options_vix` /
  `options_wall`, RE-INSTATED 2026-12-15 from the study
  `docs/options_to_underlying_signal_study_2026-12-15.md` on the
  RECLAIMED type codes 4 / 3 — `engines/signal_families/options_{vix,
  wall}/`, the fetch boundary `fetch/inputs/_options.py` + its sql
  views (features on the options-VALID subsequence), config `OVIX_*` /
  `OW_*` / `OPTIONS_*`, the static docs `04_options_wall.sql` /
  `05_options_vix.sql`; options_wall's 2026-12-15 breach flags +
  2026-12-17 reclaims stay OBSERVATIONAL ungated WAIT rows, and the
  2026-12-17 rule-design study
  (`docs/options_wall_rules_study_2026-12-17.md`, trading promotion
  user-approved) added the corridor exit-class rules off
  `analysis.options_bands`: `ow_exit_flush_low` (6802) is the family's
  ONE TRADING sub — the EXIT_LOW graded FLUSH (dev_z ≥ 1.5)
  capitulation snap-back, the standard gate + pooled path — and
  `ow_exit_noise_low` (6803) is the continuation WAIT flag;
  options_vix's `ovix_euphoria_peak` (2026-12-16,
  user-directed "on vix peak must consider buy or sell if underlying
  observed significant rise or fall") is the peak's consider-SELL flag —
  ungated WAIT rows + a sell-side window PARTNER of the compounding pass
  (`compounding.config.OBSERVATION_SIDE`, version 4 — the wall wait
  subs 6803/6804/6805 ride it too)) or on the Short-Term Movs page's OPTIONS
  SCOPE (user-directed 2026-12-15 "in short term movs signals add a
  scope options … an underlying asset close price curve and the options
  signal type plot imported from analysis corresponding chart, the buy
  sell action markers are put in the close price curve":
  `RecentMovements/index.tsx`'s "options" sec type →
  `SignalTrendPanel familyScope="options"` + `SignalOptionsVixChart` /
  `SignalOptionsWallChart` over the Options page's own builders
  `buildVolIndexOption` / `buildWallGexMainOption`, each extended with
  the optional signal-events prop) → `signals-live-vs-history` (the
  families table) + `analysis-signal-ui` + `ohlcv`
- ANY work on the COMPOUNDING axis — `signal_rules.is_compounding` /
  `history_signal_performance.is_compounding` (PK members since
  2026-12-15), the co-fire twins and their PAIR RULES
  (`analysis/analysis_signals/compounding/`, `rule_params.compounding`
  + `.pairs` — the "<signal-1> + <signal-2>" rules), the pass's
  readers (the trading set takes the FALSE rows: live active set,
  forecast active cells, family wipes / freshness), or the Short-Term
  Movs Compounding filter → `signals-live-vs-history` (the
  "COMPOUNDING axis" section) + `analysis-signal-ui` (user-directed
  2026-12-15 "add is_compounding in signal_rules and set … PRIMARY KEY
  (…, is_compounding), then implement above study", then "on UI let add
  a filter in short term move is compounding, then show the rule name as
  <signal-1> + <signal-2>, e.g., RSI + MA Cross")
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
  ETF jump breadth), or the CONFLICT rules 6610/6611 (2026-12-16,
  user-directed "study more to populate more no action; ok to add
  compounding to study signal combination" — the compounding CANCEL
  lens as a mark: a positive custom fire whose day an OPPOSITE-side
  regular-family signal fired the same day, the
  `ConflictState` + the regular-fires read) — or the marks' SINGLETON
  consumption (2026-12-16, user-directed "integrate no action to
  singleton strategy in Model config": the admission view
  `strategy/kernel/custom_no_action_marks` + the `no_action` params
  block + the custom algo's same-side suppression) → the "CUSTOM
  tier's no-action rules" + "CONFLICT no-action rules" sections of
  `signals-no-action` (the study record, the decision table, the
  negatives) + `analysis-signal-ui`; the singleton side is
  `singleton-strategy-tuning` Part 40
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
- ANY work on the next-day σ forecast — the Strategy → Forecast page,
  the `strategy.forecast_next_day` package / table, its tail hook in
  the singleton run, the tier's forecast steps — → the "THE FORECAST IS
  THE STRATEGY'S OWN σ-SCENARIO TEST" note of `singleton-strategy-tuning`
  (2026-12-14, user-directed "the signal is actual from strategy
  singleton, i.e., strategy singleton daily incremental run will also
  test the diff 6 std scenarios as assumed next day, and record the
  result to forecast ... on UI Forecast should see the model config what
  the constituent factors are in use that activate the buy/sell action":
  each ±kσ scenario is decided the way the NIGHTLY PORTFOLIO run itself
  would decide that bar — the synthetic day's picked-up family events →
  the real `KernelPipeline` blend with the code's resolved kernels → the
  engine's execution gate — and registered by the singleton run's OWN
  TAIL HOOK (`ForecastSyncRunner`; the tier's forecast steps are the
  safety net, NO auto-spawn; 2026-12-16, user-directed "do selected run
  only from watch list ... weekly task to run full other codes on
  weekend": the DAILY forecast scope is the WATCH LIST — hook + tier
  steps + the UI Selected-mode run all resolve `strategy.watch_list`
  through `--codes watch` (`CodeScope` kind `watch`), the FULL universe
  re-forecasts Saturday in the `strategy_weekend` tier, and the daily
  checks read the watch admission); the decision row carries its constituent
  factors + a model-config snapshot; incremental by anchor + model
  config + `FORECAST_LOGIC_VERSION` + the analysis inputs horizon — a
  run while the `analysis_signals` step lags the bar (an evening UI run;
  the nightly chain is ordered after the step) registers provisional
  rows the next pass re-registers)
- ANY change to the singleton strategy training model (Train Model =
  `strategy.factors_and_algos._kernel.train` — the CONVOLUTION KERNELS,
  the strategy's ONE trained param since 2026-12-12, user-directed
  "totally remove the existing model config setup, remove
  kelly/omega/optuna and all" — TWO KINDS of kernel (2026-12-14,
  user-directed "only custom and short term movs signals have actions,
  the valuation, risk and position three kernels are designed to process
  continuous data"): EVENT kernels over the signals' sparse events, the
  only ACTION sources — one gate kernel (a weight per family at t — the
  custom rules + the Short-Term Movs families — the ONLY action source;
  each signal's weight in the NINE steps 0 / 0.25 / 0.5 / 0.75 / 1 /
  1.25 / 1.5 / 1.75 / 2 — 2026-12-14, user-directed "0 / 0.25 / 0.5 /
  0.75 / 1 / 1.25 / 1.5 / 1.75 / 2 should apply on custom and short
  term mov signals"; it was 0 / 0.5 / 1 / 2) + the HISTORY kernel as the
  DESCRIPTOR TENSOR (2026-12-15,
  user-directed "The history potential design in singleton strategy is
  too naive, need add dim such as signal count, total confidence, etc,
  and let extend to 10d history": one cell per lag day t-1..t-10 ×
  descriptor × buy / sell — the descriptors `any` / `count` / `total` /
  `mean` / `max` are what a lag day carries per side over the gate
  families' signals on that bar (did the side fire, the fired families'
  gate weight, their gate-weighted confidence — the former day potential
  —, the fired signals' average and strongest confidence), 100 weights;
  it was the 5 × 2 DAY-POTENTIAL MATRIX of 2026-12-14 — the `total`
  descriptor alone on t-1..t-5 — and before that a weight per (lag,
  family), 70 at 14; the custom rules never
  accumulated; amplified on agreement, nullified on disagreement);
  CONTINUOUS kernels over dense daily series — valuation / risk /
  position (2026-12-13, user-directed "only Today"; explicitly
  implemented in `_kernel/continuous.py` and listed in every TRAINED
  payload + on the page / Model Configs since 2026-12-14 — confidence
  SCALERS reading today only (cheap, low-risk → bigger BUY / smaller
  SELL, the opposite states the other way; the POSITION dim reads its
  LIGHT side only since 2026-12-15 — a light book → smaller BUY / bigger
  SELL, a heavy book inert, the level read off the un-scaled walk,
  user-directed "Correct position kernel" on the Part 35 study; never
  fire an action, never flip a side, never a history input), inert at
  weight 0
  = the default; EVERY DIM IS A RULE (2026-12-14, user-directed
  "refactor CONTINUOUS KERNELS to that every dim is mapped to a rule,
  e.g., pe as a dim, pe ratio another dim"): the three kinds —
  valuation / risk / position — are FAMILIES over a registry of 16 DIMS
  (`_kernel/sources.py` `CONTINUOUS_DIMS`, mirrored by the UI's
  `kernelDims.ts`: six valuation curves, nine risk curves, the
  position; an index / etf / stock scope carries 12, debt 4, the margin
  balance none), each dim its own weight — it was one weight per
  kind); a history cell's and a dim's weights ∈ 0 / 0.5 / 1 / 2, a
  signal's ∈ the nine steps, neutral = naive gate + history off +
  continuous inert = the equal blend; the GATE-CONTROL
  INVARIANTS (2026-12-14: gate alone triggers at `|gate_raw| >=
  conf_threshold`; amplifiers never lift a sub-threshold gate, never
  cancel/veto a fired gate below `conf_threshold`, never flip side;
  `kernel_scale` records the applied post-clamp factor), the HIERARCHICAL
  STAGED trainer (2026-12-12, refactored 2026-12-14 for demand-based
  stage budgets, exact mid-coord cap, per-segment `FamilySignalCache`,
  and exact `KernelStudy.memo`: Stage A gate sweeps — family selection,
  history off → Stage B the history tensor's 100 cells at the frozen
  gate (runs whole — 900 evals, 3 sweeps; it was the day matrix's ten
  weights / 90 evals, and before that 70 per-family coordinates that
  one budget never finished) → Stage C
  SCALING (2026-12-14, user-directed "too many training steps" — and
  reshaped the same day for every dim a rule): the amplification over
  its 7-level grid 0/0.25/0.5/0.75/1/1.5/2 at the continuous dims
  inert (6 evals) → the continuous DIMS' coordinate sweeps at that
  amplification (3 alternatives × k dims × up to 3 passes, a
  no-improvement pass ends it; 84 evals at k = 12) → the amplification
  re-checked at the chosen dims (6); Stage A's demand rose 135 → 360
  with the nine-step vocabulary and Stage B's 90 → 900 with the tensor,
  so the default budget is 1400 — the whole search ran in 1,347 evals
  on index 000001 (537 on the day matrix); it was ONE exhaustive
  grid over the three whole kernels (64 points), before that two stages)
  — over a
  Calmar loss + the strict test gate vs the gate-only baseline; the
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
  family — never a history lag input), the SIGNAL NORMALIZATION input
  stage (2026-12-14, user-directed "signal need to reference itself to
  normalize confidence so that all signal types have the same weight
  from the beginning": each family's events are sized at FETCH time —
  before the strategy run's blend and before the trainer's search, never
  a trained param — by the recorded bp confidence's own-history
  percentile rank within the same family, side and code (causal,
  expanding, weak-precedence ties), mapped onto `100 · (0.75 + 0.25 ·
  rank)` — SIZE-ONLY: every event still fires alone for up to 15 gate
  families; binary runs and the debt families stay the flat ±100 replay;
  `_kernel/normalize.py`, the skill's Part 28), the trained
  `algo_configs`
  params shape (v7 `kernel` block; v8 = the same block plus a live
  today-kernel block; v9 = plus the `normalize` block, which every
  default payload carries; v10 (2026-12-14) = day rows `{lag, buy,
  sell}` + the three continuous-kernel blocks listed explicitly on
  every TRAINED kernel — the NEUTRAL kernel still serializes as v9, or
  as v7 with the normalization switched off, so an untrained
  portfolio's fingerprint does not move; a stored legacy `{lag,
  weights}` row projects onto `buy = sell = mean family weight` with a
  logged warning until it is retrained; v11 (2026-12-14) = the three
  blocks become `continuous: [{name, weight}]` — every dim the study
  probed, inert or live, in registry order — plus `position_window`;
  the NEUTRAL kernel still serializes as v9; a v8–v10 row's blocks
  project onto the dims their codes named, a scope default where none
  (the PE on the equity scopes, the policy-rate spread on debt); v12
  (2026-12-15) = a history row may name its descriptor — `history:
  [{lag, buy, sell, desc?}]` over t-1..t-10; a row without `desc` IS
  `total`, and a kernel whose rows are all `total` still dumps without
  the key and stamps 11, so a kernel trained before keeps its
  fingerprint and no re-run wave starts — the NEUTRAL kernel still
  serializes as v9), or
  plans to
  parametrize trained configs (signal cancel rules between families,
  signal weights, position-aware sizing utils, max-return goal) →
  `singleton-strategy-tuning`
- ANY work on the SIGNAL SEAM between the analysis signals tier and the
  strategy singleton — hooking a NEW analysis-signal family or a NEW
  custom rule into the singleton's gate kernel, the gate dims'
  vocabulary (family dims / per-side custom rule dims
  `custom:<sub>:<side>` / co-fire dims), the no-action marks' ADMITTED
  consumption + its per-rule admission WEIGHTS, or "how do analysis
  signals reach the singleton" — → the "Part 42 — THE SIGNAL SEAM"
  section of `singleton-strategy-tuning` (2026-12-17, user-directed
  "bring all custom signals to strategy singleton to get optimized" +
  "write in dev skill about strategy singleton signals and analysis
  signals for dev hook up": per-side dims replace the netted rule dims,
  the vocabulary imports the custom tier's config constants, and the
  checklists name every file a new hook-up touches)
- ANY question of a SELL the gate did not fire — "sell at a high
  position", "too many buys", a position / history kernel TRIGGER — or
  of the position kernel's DIRECTION → the "Part 35" section of
  `singleton-strategy-tuning` (2026-12-15: on 493 indices in both eras
  a heavy book after a BUY burst is the BEST forward state — fwd-20
  +4.5% IS / +2.2% OOS — and every sell-at-high form measured worse
  in-sample on 85–92% of codes; the position kernel's direction WAS
  inverted against that panel — the corrected LIGHT-side rule is
  IMPLEMENTED 2026-12-15, user-directed, and is what Stage C evaluates;
  no trained row carried a live position weight at the switch, and on
  index 000001 the rule still reads a small in-sample loss)
- ANY question of the kernel trainer's OBJECTIVE or of its FROZEN
  parameters (`conf_threshold` / `min_holding_period` /
  `position_window` / `normalize.floor`), any "is every parameter
  optimized" / "open X as a coordinate" request, any comparison of the
  strategy page's Annualized Return against the return on capital, or
  any "why doesn't training reach 20 %+ annualized" question → the
  "Part 37" section of `singleton-strategy-tuning` + the summary doc
  `docs/singleton_training_and_signal_summary_2026-12-15.md`
  (2026-12-15, user-directed "check training … ensure all params are
  to optimized … ensure optimization can reach 20%+ annu return":
  MEASURED — every parameter is already a searched coordinate, measured
  FLAT in-sample (the execution grid 1.25..20, the position window, the
  floor — moving them is noise; a per-code threshold pick displaced both
  kernels that would have shipped), or a protocol constant, so NO
  coordinate was added; the sweep is SEEDED by default
  (`search.DEFAULT_SEED = 0`, the order was a 5–15 pp lottery); every
  grade carries the report-only annualized faces (`loss
  .annualized_faces`); the objective stays Calmar (a return objective
  ships less and does worse OOS); 20 %+ page-ann is reached in-sample on
  8–10 of 10 test codes under every objective but on the full series
  only by 4–5 of 10 INCLUDING the untrained baseline — it is a property
  of the code and the era, not of the trainer. THE PAGE'S ANNUALIZED
  RETURN IS NOT A RETURN ON CAPITAL — it compounds the PnL on one lot of
  notional while the engine stacks the book without limit, and the ship
  gate tests the return on PEAK CAPITAL DEPLOYED: winners far better on
  the page are refused there (931743: 90.4 % vs 60.5 % full-series
  page-ann, CI low −0.75). WHICH RETURN THE STRATEGY IS MANAGED BY IS
  THE USER'S DECISION — do not change the page metric, the gate's
  definition or the engine's sizing unilaterally)
- ANY question of the kernel trainer's TEST PROTOCOL — the WALK-FORWARD
  (the DEFAULT since 2026-12-16, RESHAPED the same day, user-directed
  "only 4 future steps by a stride of 60d, a total of 240d, for the
  lookback implement a min of 5 years, then extend to a max 8 years,
  earlier than 8 years can just forget the data": FOUR test blocks of 60
  rows (`--wf-blocks` 4 × `--wf-block-rows` 60 — 20 originally, cut by
  the same-day resources study at unchanged gate verdicts and ~40 % of
  the compute) over the LAST 240 trading rows, anchored at the latest
  bar; each fold trains on the code's TRAILING LOOKBACK before its
  boundary — at least `--wf-min-lookback-rows` (the house 5-year cap,
  `MAX_LOOKBACK.rows` = 1260 rows; a code with less never trains) and at
  most `--wf-max-lookback-rows` (8 years = 2016 rows, `TRAIN_LOOKBACK_MAX_ROWS`),
  rows earlier than the window forgotten — the previous fold's winner
  re-swept Stage A → B → C; the last fold trains through the latest bar
  and its kernel is the one that ships; the test record is ONE
  book from a flat start at the first boundary with the kernel swapped
  every block; the grade weighs every date's PnL by `2 ** (-age /
  half_life)` from the latest bar — half-life 126 rows, the lookback
  window at its lightest (~27 % of the weight on a full 8-year window);
  THE GRADING IS ALPHA-vs-BETA (2026-12-16, user-directed "since only
  60d is study, refactor the grading to alpha vs beta — find the gap of
  the curve t+1 to t+60, then it is the baseline, then alpha means extra
  profit from the fluctuation; if t+1 to t+60 sees continuous drop,
  alpha at zero is already the biggest win"): beta = the underlying's
  buy-and-hold chord per block (the market baseline,
  `_build_market_path` — the fold lookback windows chorded at the same
  60-row cadence, one lot gross of fees), alpha = the book's PnL less
  it; EVERY grade — the fold in-sample objective the sweeps optimize,
  the decay-weighted walk grade, the gate preference — is the α Calmar
  (alpha PnL over the strategy's REAL max drawdown; the 25 % DD cap and
  the no-trade refusal stay on the strategy's own book; the raw faces
  stay beside the alpha/beta faces on every bundle, so runs recorded
  before the refactor read unchanged) — and the gate = a strict win on
  the decay-weighted walk AND the stationary-bootstrap CI on α
  annualized (the winner's test book less the market chords vs zero —
  does the trading beat buy-and-hold; the Δ-vs-naive rows stay in the
  bundle as recorded evidence) — ADVISORY
  since 2026-12-16, user-directed "ship
  on every training" after that strict gate shipped 0 of 10 studies and
  Train Model could never refresh the model config: every COMPLETED
  study upserts the winner's kernels (statics `"ship": "on-complete"`
  stamps the runs recorded since — the UI renders a run's ship outcome
  with its own era's semantics; the one no-op exception is a winner
  parameter-identical to the gate-only baseline, i.e. the sweep
  committed nothing)), any "what do training / test mean here"
  question (2026-12-17, user-directed "rename IS to Training and OOS
  to Test, do whole project naming refactor": the IS/OOS naming is
  GONE — grading bundles ride `test_metrics` (column + outcome key),
  folds carry `train` (+ `train_start`, the window's start date — the
  run header shows the training window's start/end; split runs a
  `report.train_span`), `report.walkforward` keys `test_segment` /
  `grade_test_only` / `weight_shares.training` / cfg `grade_training`,
  the CLI is `--test-frac` (`--oos-frac` the legacy alias; `--wf-grade`
  `test`, `oos` accepted) and the DB columns are `test_frac` /
  `test_metrics` — the one-time migration
  `temp_scripts/rename_is_oos_training_test_2026-12-17.py` re-keyed the
  stored JSONB, so NO dual-key reads exist; 2026-12-17, user-directed
  "in grading, simplify the evaluation table": the Grade panel shows
  the core faces only (training window / Calmar / return / max DD /
  trades / alpha-beta PnL — the annualized faces stay on the strip's
  Grade tile, official risk + the trained-vs-baseline comparison on
  the Gate step) and the folds table keeps the grade's columns
  (Fold · Training window · Test block · Training Calmar · Training
  ann. · Test PnL · Baseline PnL · Beta · Alpha · Test level — the
  per-fold Evals / Committed / Moved bookkeeping left the table, the
  aggregate stays in the tally chips + the log replay), the `--wf-*` flags, the INCREMENTAL engine (signals
  packed once, a kernel's confidence column blended once, a later fold
  computing only its new rows from the carried engine state while the
  window start is unchanged — a fold whose window slid past the 8-year
  cap re-runs fresh from its window start; `backtest_walk_batch_njit` /
  `pool_walk_batch_njit`), or the Training
  Logs' walk-forward panels → the "Part 38"/"Part 39" sections of
  `singleton-strategy-tuning` + the summary doc's section 9
  (`docs/singleton_training_and_signal_summary_2026-12-15.md`); the
  protocol lives in `_kernel/train/walkforward.py`, `--protocol split`
  is the single-holdout rollback (2026-12-16, user-directed "starting
  from having accumulated history data for 5 years, then start making
  prediction of next 20d for buy/sell, then, do incremental by 20d
  forward … do a exponential decaying weights where the most recent
  test results are heavier, while just the earliest 5 year is the
  lightest … ensure only the incremental is added rather than whole
  dataset re-computation": MEASURED on the 10 test indices — the walk
  ships 0/10 where the single holdout shipped 2/10, because the walk's
  longer out-of-sample span holds the baseline's good stretch too
  (block by block the trained kernel ties the untrained blend, 109 of
  220 blocks); a fold's in-sample Calmar carries no information about
  its next block (correlation −0.27); engine rows 67 % of a
  from-scratch recompute)
- ANY work on the ORACLE mode of strategy singleton
  (`strategy/factors_and_algos/_oracle/` — the hindsight pivot replay
  of `analysis.oracle_signals`: `signals.py` THE SIGNALS, `config.py`
  THE MODEL CONFIG, `train/` the oracle's own EXHAUSTIVE trainer,
  `algo.py` the AlgoBase adapter; user-directed 2026-12-14 "explicitly
  isolate the signals and model config and training optimization in
  implementation as diff module to ensure no intervention" — the
  oracle's signals and each pivot's grade are static, so nothing is
  learned: every model of the closed confidence-mapping space is
  replayed once; `_oracle` imports no `_kernel` and the reverse; the
  oracle is a SOLO mode declared in `_algo/registry.SOLO_ALGOS`;
  2026-12-15, user-directed "fix oracle buy/sell confidence so that
  its PNL and returns are much higher; do not mix oracle with signals,
  nor with strategy singleton training, instead, build a dedicated
  training for oracle only": THE MODEL IS THE COMPOUNDING SWING
  ACCOUNT — an account on the start cash 100 goes all-in of its whole
  wealth at a run's lowest-priced BUY pivot and all-out at its sell
  pivot, a swing that loses after the worst-case fills + the fee is not
  taken (sizing wealth / entry lowest / swings positive; the old
  fixed-lot grade curve stays loadable as sizing units) — and the
  dedicated trainer replays every model of the closed 197-point space
  for the HIGHEST PNL / RETURN the page shows (median per-code
  annualized return of the account under a 25% account-drawdown
  guard, strict test gate vs the production default); Train Model is
  ENABLED in Oracle mode and routes to `_oracle.train`) → the
  "Part 31" section of `singleton-strategy-tuning` (the package face
  is LAZY — keep it pandas-free: `python -m _oracle.train` runs its
  cudf.pandas bootstrap only after the parent packages import)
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
