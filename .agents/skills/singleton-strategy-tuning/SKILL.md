---
name: singleton-strategy-tuning
description: >
  The Singleton Strategy's TRAINING model logic (Train Model =
  strategy.factors_and_algos._kernel.train — the CONVOLUTION KERNELS,
  the ONE trained param since 2026-12-12: one gate kernel (a weight per
  family at t, the ONLY action source) + five history 1-D kernels
  (t-1..t-5, amplifying an agreeing gate, nullified on disagreement),
  weights in 0 / 0.5 / 1 / 2, neutral = naive gate + history off = the
  equal blend; + the THREE TODAY KERNELS (2026-12-13: valuation / risk /
  position — confidence SCALERS reading today only, never firing an
  action, inert at weight 0) swept last as Stage D; the custom rules as
  a GATE-ONLY family; the coordinate-sweep trainer over Calmar + the
  strict OOS gate vs the gate-only baseline; algo_configs trained rows
  v7, v8 only when a today kernel is live;
---

> **2026-12-12 REDESIGN — user-directed ("totally remove the existing
> model config setup, remove kelly/omega/optuna and all, but implement a
> clean signal strategy ... convolutional kernels ... ok to go
> online").** The Optuna/Omega/Kelly weight-matrix trainer
> (`strategy.factors_and_algos._optm_engine`) and the `_comb` stage
> stack are REMOVED — Part 1/Part 13-14's machinery maps below describe
> the removed setup; the STUDY findings (Parts 3-12: selection >
> gating > weights, wait-cost, cluster membership, self-adaptive
> utilities, risk separation) remain valid evidence. The CURRENT model:
>
> - **The param** — `algo_configs.params["kernel"]` (params_version 7,
>   `_kernel/config.py KernelParams`): `gate` = {family: weight} at t
>   (the ONLY action source — a zero weighted gate triggers nothing),
>   `history` = [{lag 1..5, weights}] (the trailing-episode kernels —
>   they may carry a value but never act alone), `amplify` = the
>   amplification factor. Blend (the engine sizes a BUY by the
>   confidence, so both scores are weighted AVERAGES over their own
>   weight totals): gate = Σ g·sig / Σ g; hist = Σ h·sig[t-lag] / Σ h;
>   gate active + history agrees → conf = clip(gate + amplify·hist,
>   ±100) — AMPLIFY; gate active + history disagrees → conf = gate —
>   NULLIFY; gate zero → no action. The neutral kernel (empty gate map
>   = every family 1.0, history off) is BIT-IDENTICAL to the removed
>   naive matrix blend (verified from the UI: the kernel run's decision
>   path differs from the old run only by the 2-day extension tail).
>   **Plus the THREE TODAY KERNELS (2026-12-13, user-directed "only
>   Today")** — `valuation` / `risk` / `position` blocks
>   `{weight[, curve codes][, window]}`: confidence SCALERS that read
>   TODAY only and never fire an action (Part 24). After the gate /
>   history / amplify decision: tilt = w_val·cheapness − w_risk·risk −
>   w_pos·position level (each score −1..+1, 0 = no reading), conf ×
>   (1 + tilt) for a BUY and × (1 − tilt) for a SELL, clipped ±100 and
>   floored at 0 when it leaves its side (a tilt never flips a side).
>   Weight 0 = inert — the DEFAULT, so an untrained kernel is unchanged.
>   PERSISTED SHAPE: a kernel whose today kernels are all inert
>   serializes WITHOUT the blocks and stamps params_version 7 again (the
>   unchanged v7 payload — no config-fingerprint churn, the live runs
>   stay "up to date"); one carrying a live block stamps 8.
> - **The trainer** — `python -m strategy.factors_and_algos._kernel.train`
>   (UI Train Model, same spawn args `--algo --sec-type --codes`):
>   baselines (gate-only naive / full-naive kernel) → the HIERARCHICAL
>   STAGED coordinate sweeps (user-directed 2026-12-12 "keep coordinate
>   sweeps, but introduce hierarchical optimization": optimized
>   together, the history kernel can compensate for a weak gate — a
>   complicated winner riding interactions that do not generalize; the
>   gate establishes the underlying signal quality, the history must
>   demonstrate ADDITIONAL value, the amplification is calibrated
>   last). **Stage A** the GATE weights alone, history off (family
>   selection; seeded from the gate-only naive baseline) → **Stage B**
>   the HISTORY weights at the frozen gate (temporal structure,
>   `--arrangement free|shared|decay`, FREE default; seeded from the
>   better of the Stage-A winner and that gate with the naive history
>   on) → **Stage C** the AMPLIFICATION at the frozen gate+history
>   (its calibration grid 0 / 0.25 / 0.5 / 0.75 / 1 / 1.5 / 2 — was
>   0/0.5/1/2) → **Stage D** (2026-12-13) the TODAY kernel weights
>   (valuation / risk / position, 0 / 0.5 / 1 / 2, over the kernels
>   whose SOURCE the study's frames carry; seeded from the Stage-C
>   winner with the today kernels inert; skipped with a logged reason
>   when no today kernel has source data — the Stage-C winner then
>   stands). Sweep mechanics per stage unchanged (`--sweeps` 3 PER
>   STAGE, `--max-evals` 400 GLOBAL with a per-stage cap of
>   ceil(remaining/stages_left); why sweeps: the loss is piecewise
>   constant in the weights — sign flips — and non-monotone along a
>   coordinate, so one weight moves at a time and later sweeps re-try
>   it in the committed context; ties keep the current value) → OOS
>   grade (Calmar + official risk) → SHIP only on a strict OOS win
>   over the gate-only baseline ANDed with the BLOCK-BOOTSTRAP CI
>   support (2026-12-12, user-directed "add statistical uncertainty
>   estimates": `_kernel/train/bootstrap.py` — paired stationary +
>   moving-block bootstrap over DATES on the pooled OOS paths, mean
>   block L=21 (`--boot-block`), 10k reps (`--boot-reps`), seed =
>   `--seed`; the gate binds on the STATIONARY Δ ANNUALIZED RETURN's
>   95% CI lower bound > 0 — a positive point whose interval spans 0
>   is weak evidence and does NOT ship; Δ cumulative return / Δ
>   drawdown (inverted: negative = candidate shallower) / Δ Calmar
>   (±CALMAR_CAP clamp on zero-DD replicates, valid_frac reported) ride
>   the report; trade counts are a point statistic — resampling dates
>   does not re-decide trades; when either side never trades the gate
>   falls back to the point rule with a logged note; report-only
>   diagnostics ride `report.diagnostics`: CSCV Probability of Backtest
>   Overfitting (S=16 blocks, all C(16,8)=12,870 splits, trials ranked
>   by sub-span Calmar; guards n_trials ≤ 512 / IS axis ≥ 128 days) +
>   the winner's Deflated Sharpe Ratio (DSR = the multiple-testing-
>   adjusted Sharpe) + the Bonferroni line on the gate's Δ p; the
>   `report.gate.uncertainty` bundle carries the CI tables and the UI
>   Gate tile renders them) → post-training Run Strategy (kept).
> - **The temporal-arrangement study** (2026-12-12, ma_cross+macd, 10
>   test indices): FREE (five independent per-lag kernels) is the only
>   arrangement that beats the gate-only baseline (OOS Calmar 1.41 vs
>   1.27, gate PASS) — the learned profile is front-loaded and
>   family-staggered (macd t-1/t-3, ma_cross t-2/t-4); SHARED (flat
>   episode sum) and DECAY (geometric λ) could not improve the seed —
>   consistent with the Part-4 wait-cost finding (history contribution
>   decays with lag, family-specifically).
> - **Ledger** — `strategy.training_runs` (winner_kernel, no kelly/
>   top_k/n_candidates; `report.stages` = the per-stage blocks, and
>   `statics.method = "hierarchical"` tags staged runs) +
>   `strategy.training_trials` (kernel, in-sample Calmar only, + the
>   STAGE column — label_dim domain `training_stage`: 0 baseline /
>   1 gate / 2 history / 3 amplify / 4 today (the `today` row landed
>   2026-12-13 with Part 24); NULL = a pre-staged flat-sweep
>   row; the OOS grade rides the run header; `report.stages.today` is
>   the Stage-D block — absent on runs recorded before 2026-12-13). The migrations ran
>   2026-12-12: `temp_scripts/kernel_trainer_migration_2026-12-12.py`
>   (columns renamed/dropped, 1 stale trained matrix row purged) and
>   `temp_scripts/training_trials_stage_migration_2026-12-12.py`
>   (the stage column + the training_stage label rows).
> - **UI** — TrainConfigsDialog renders the kernel table (gate shares /
>   active lag rows / amplify / the `today` row — its live weights, or
>   "off — valuation / risk / position at weight 0"; the dialog is `xl`
>   since the strip went to seven tiles); TrainRunReport +
>   TrainLogsDialog show the SEVEN staged steps for
>   `statics.method === "hierarchical"` runs (Baselines → Stage A ·
>   Families → Stage B · History → Stage C · Amplify → Stage D · Today
>   → Grade → Ship gate; per-stage trial tables — Stage D's carries the
>   three today-weight columns), the legacy four steps (Baselines →
>   Sweep → Grade → Gate) for pre-staged runs; a run recorded before
>   Stage D shows that tile as "predates Stage D"; the Gate tiles render the
>   uncertainty table (Δ metric × point /
>   stationary CI / moving-block CI / P(trained better) / defined) +
>   the PBO/DSR caption; the __MIX__ tooltip carries the kernel
>   decision state (`{state: gate|amplify|nullify|inactive, gate, hist,
>   amplify}` +, on a decision a live today kernel scaled, `today:
>   {val, risk, pos, tilt, scale}` — a "today kernels" row in the
>   DecisionTable breakdown and a "· today …" line in the chart tooltip).
> - **The custom family** (2026-12-13, user-directed "add custom signal
>   to gate kernel (no accumulative not added to history convolutional
>   kernel)") — `analysis_signals.custom_signals`' POSITIVE fires as the
>   selectable family `custom` (`_custom/algo.py`, Part 24): netted per
>   (code, day) by fire counts, a GATE coordinate ONLY — no lag
>   coordinate in any arrangement, a stored custom lag weight is
>   ignored by the blend. It is in the data-driven signal tag menu, so
>   the page's default ALL selection carries it; the nightly `--algo`
>   lists were deliberately NOT changed (the user's call).


# Singleton strategy training model + trained-config parametrization cautions

Distilled from the 2026-11-16 study of the strategy tier
(`strategy/factors_and_algos`, `strategy/_trading`, `strategy/singleton_trading`,
`database/sql/strategy/`), verified against the code. Part 1 is the map;
Part 2 is the caution list for the planned refactor: trained configs →
a small number of interpretable param groups (which signal conditions
cancel which other signals; what weight each signal family gets;
position-aware sizing utils; ultimate goal max return).

## Part 1 — how the training model works today

### The two entries

- **Run Strategy** — `python -m strategy.singleton_trading`
  (`strategy/singleton_trading/__main__.py`). BINARY (`--algo macd`) or
  MIXED (`--algo macd,mov_rsi`, blended by the weight matrix — the
  naive equal blend unless a trained matrix is stored, Part 23). Writes
  `strategy_identity` / `trade_decision` / daily rows, then risks —
  INCREMENTALLY by default (below).
- **Incremental missing-date run (2026-11-28)** —
  `strategy/_common/incremental.py`: ONE LIVE RUN per (strategy,
  sec_type, code, config), extended in place. Before any fetch every
  code gets a verdict: `up_to_date` (live run covers its bars AND has
  its risk row — skipped outright), `extend`, `rebuild` (in place),
  `new`, `no_data`. The code is always recomputed WHOLE — the engine's
  last bar is a provisional LAST DAY SELL, bar arrival is staggered
  (~310 of 523 index codes land a day late) and every signal source
  revises history (`history_signals` without any bound) — then the
  stored rows before the live run's `end_date` are compared against the
  recompute: position path identical → only dates ≥ `end_date` are
  rewritten (one small transaction per group of codes: typically 1
  decision + 2 daily rows per run) and any head decision whose EVIDENCE
  (`signal_value` / `signal_reason` — the analysis tier re-stamps them
  without moving a position) drifted gets a two-column UPDATE; position
  path differs → that run is rebuilt in place through the bulk helpers.
  A live run whose recompute decides nothing (its signals no longer fire
  for that code — e.g. only SELL events left) is deactivated, kept in
  the history. The risk pass recomputes exactly the runs written,
  bulk-loaded in chunks. Measured before the change (2026-11-25): 523
  codes, 0 skipped, ~5.8M `strategy_daily` rows a night, risks over
  every superseded seq. Measured after (2026-11-28, 523 index codes):
  first full pass 41 min (29 min backtests + 12 min risks over 4,179
  touched runs — the risk MATH is ~0.19 s per run, it is compute-bound,
  not I/O-bound); the repeat pass with every run at its last bar: 45 s
  for the signals step, 1 s for the oracle step, nothing written.
  - **Codes with no run are recomputed every pass**: a family that fires
    no event for a code never gets a run, so the planner cannot skip it
    (the repeat pass still fetched + backtested ~1,500 such code×family
    pairs — its 45 s). A "no decisions at horizon" memo would remove it.
  - **NEW / rebuilt runs pay ~1 s per code of throttle**: the bulk
    upsert helper's per-call chunk pause is paid twice per code (once
    per table) on the new-run path — 522 first-time oracle runs took
    ~9 min to write for that reason. Pre-existing helper behavior.
  - **Config fingerprint** = sha256 of the canonical JSON of the resolved
    params (what `strategy_identity.params` stores). Any params change
    — a retrained `algo_configs` row, OR a code change that adds a key
    — starts a NEW run (old one kept inactive). CAUTION: the two entry
    paths resolve DIFFERENT params for the same family — the binary
    `__main__` path lets the DB row's `min_holding_period` win and
    stamps `config_source`; the portfolio's Phase 1 overrides
    `min_holding_period` with `STRATEGY_PARAMS` and stamps nothing — so
    a UI single-family run and the nightly Phase-1 run for that family
    never extend each other (different fingerprints; they supersede by
    period instead), and a run written by the binary path with
    `--sec-type` discovery uses the algo DEFAULTS only (no DB row).
  - **Delete order is a schema constraint**: `strategy_daily (seq_id,
    decision_no)` and nine `strategy_risks (seq_id, …_decision_no)` FKs
    reference `trade_decision` with ON DELETE SET NULL, and `seq_id` is
    NOT NULL — a decision such a row references cannot be deleted
    (NotNullViolation). Any rewrite of a run deletes its risk row, then
    its daily rows, then its decisions (the existing `--force` CASCADE
    path never hits this). The `up_to_date` verdict therefore also
    requires the risk row to exist.
  - `--force` = rebuild the live run in place when the config is
    unchanged (same `seq_id`), else a new run. Run History shows one
    entry per config change, not one per night.
  - Verification bar (met 2026-11-28 on 000001 × 9 runs): the rows an
    incremental extension leaves are byte-identical to a forced
    in-place rebuild; the bulk risk loader's inputs and computed rows
    are identical to the former per-seq loaders (66/66).
- **Train Model** — `python -m strategy.factors_and_algos._optm_engine`
  (`_optm_engine/__main__.py`). **MIXED portfolios only — at least TWO
  families** (UI `POST /api/strategy/singleton/train` →
  `runTrainingScript`; a single family and oracle are rejected: a 1×1
  matrix has no effect once the blend normalizes by the weight sum).
  Optimizes exactly ONE param — the diagonal of the pairwise weight
  matrix (Part 23). Writes `strategy.training_runs` +
  `strategy.training_trials` (one row per tried matrix), and — ONLY on
  a train-gate PASS — the trained `strategy.algo_configs` row.
  In-memory backtests only during the study.
  FINAL STEP (2026-11-18, user-directed): after the params are upserted
  the trainer spawns the run-once CLI (`strategy.singleton_trading`,
  `--force`, pinned default FT) for the same (algo, sec-type, codes) —
  a finished training ends with a real strategy run recorded in the run
  history, with no browser open. `--no-run` skips (study-only);
  skipped under `--no-upsert` too (the run would load stale params),
  and on a gate FAIL nothing is written and nothing runs.
- **Orchestration (2026-11-27; weekly task re-anchored 2026-12-01; the
  weekly training step REMOVED 2026-12-10)** —
  the scope is always passed as tier ARGS, never coded.
  `strategy_daily` step 1 = the EVERY-trading-day incremental
  missing-date universe run (`--sec-type index`); its `--algo` list is the SINGLE SOURCE of
  the nightly portfolio's identity — the forecast auto-link,
  `strategy_weekend` and the morning check's `strategy_name` param mirror
  it, and the UI's default selection is every recorded family, so a new
  family must be added there too (the tier sat on a stale 10-family list
  for nine days after `volatility` landed).
  `strategy_weekend` = the Saturday-night catch-up — ONE step since
  2026-12-10: the plain incremental run of the IDENTICAL `--algo` list
  over the index universe (Friday's late-arriving bars; the up-to-date
  codes are skipped), NOT in the trading-day chain: the maintainer's
  `strategy_weekend` job (a `SaturdayTierJob`,
  `server_cluster/maintainer/weekend_tier.py`) drives
  `scripts/orchestration/strategy_weekend.json` every Saturday in the
  20:00 fire group HANDED OVER from `weekend_downloads` (the scheduler
  thread is serial — a later fire time of its own would be missed
  whenever the crawl overran it), posting arrange+force (the job IS the
  cadence). Until 2026-12-10 the tier was the weekly Train Model (the
  trainer on the TEST scope, `--no-run`) + a CONDITIONAL full `--force`
  run behind a trained-config gate (`strategy.weekend_run`); both were
  removed, user-directed — the gate had rejected every weekly study
  since it landed (0 shipped portfolio configs in the 66-run
  `strategy.training_runs` record) — and the matrix trainer is
  UI-triggered only (Part 23). History: the 2026-11-27 first run
  measured 37.6 min wall for the 10-code study against the 6h tier cap,
  and the MIXED study path flooded `[cudf fallback]` (~129k lines per
  run in that measurement).
- **Oracle in the nightly tier (2026-11-28)** — user-directed "for all
  index codes should run incremental missing dates, run for signals and
  oracle as well": `strategy_daily` step 3 = `--algo oracle --sec-type
  index` (solo-only, `oracle_ft10`), the same incremental run;
  `analysis.oracle_signals` widened the same day to EVERY index code
  (data-driven; 846,802 closes → 132,961
  decisions in 4.2 s — the 10 study indices before; since 2026-11-29 the
  non-daily coverage probe is the newest action across the WHOLE
  universe with no stored code list — a per-code probe false-alarms on
  quiet codes). The
  oracle's frontier pivots re-grade for ~25 bars, which the stored-head
  comparison turns into an in-place rebuild of the affected run. Morning
  check: `daily_data_checks/strategy/singleton_trading_oracle.json`.

### Signals are PICKED UP, never recomputed (2026-11-07, user-directed)

Every algo subclasses `AnalysisSignalAlgoBase`
(`_algo/analysis_source.py`): the only legal signal source is
`analysis_signals.history_signals` (standalone tier,
`is_in_portfolio = FALSE`, `action IN (buy, sell)`), one event per
episode-FIRST day (the analysis tier's K=5 absorb already de-whipsaws).
`TUNABLE_SPACE` is empty — there are NO model params to tune; the
optimizer tunes only the COMMON trading space. Sizing is a FLAT replay
(`EVENT_CONFIDENCE = 100`): BUY adds 100 qty units, SELL exits 100% of
the position. The recorded bp confidence is EVIDENCE, not sizing.

### Signal pipeline order (the composition seam)

`AlgoBase.run_backtest` (`_algo/base.py`) / `AlgoSignalCollector.run_backtest`
(`algo_signal_collector.py`):

1. `apply_signals` — event → signed `signal_confidence` ∈ [-100, 100]
   (>0 BUY, <0 SELL rising-edge-episodes, 0 none) + `signal_value`.
2. MIXED only: the comb pipeline (`_comb/pipeline.py`) around
   `_blend_signals` — each family's signal × its WEIGHT MATRIX diagonal
   entry, averaged `Σ wᵢ·sigᵢ / Σ wᵢ` (the naive matrix = the plain
   equal-weight average; a weight of 0 switches the family off),
   clipped [-100,100]; **netting** — the sign of the weighted sum
   decides the side; + `__MIX__` JSON prefix (each family's weight and
   share) into `signal_reason` for the UI tooltip. The optional stages
   around the blend (regime gate, evidence sizing, vol-state, equity
   guard, breadth finishing, the self-proposed trim, the reject /
   no-action suppressions) exist behind on/off switches and are ALL OFF
   in the default config (Part 23).
3. `tune_signals` (`_algo/tuning.py`) — zero out |conf| <
   `conf_threshold` (the production constant
   `SIGNAL_CONFIDENCE_THRESHOLD` = 5.0 — restored 2026-12-10 after the
   same-day loosening to 1.0 measured worst on both segments, Part 22
   Finding 4; never searched) — dust filter.
4. `apply_exec_delays` — BUY / SELL shifted independently by
   `buy_exec_delay` / `sell_exec_delay` bars per code group; a delayed
   BUY + delayed SELL landing on the same bar NET.
5. Engine (`strategy/_trading/engine.py`) — reads ONLY
   `signal_confidence` + `signal_value` + trading-layer keys
   (`min_holding_period`, `buy_notional`, `skip_final_liquidation`,
   `fault_tolerance`, `fee_rate`, `slippage_band`). Long-only, no
   capital budget (cash goes negative on BUY); BUY qty = confidence;
   SELL qty_sold = (conf/100) × total_qty; SELL gated by
   `min_holding_period` bars since the last BUY; dust SELL skip
   (<0.01 units); worst-case OHLC fills + slippage band + fee; last
   bar reserved for final liquidation (vol-scaled momentum projected
   fill); all metrics normalized (anchor = 100 at first BUY fill).

### The MatrixTrainer 5 steps (`_optm_engine/training/trainer.py`) — the CURRENT method (Part 23)

The trainer optimizes exactly ONE param: the diagonal of the pairwise
weight matrix over the `--algo` families (`param_set.py`
`MatrixParamSet`). Everything else a backtest needs is FIXED at the
production defaults.

| Step | What | Loss | Segment |
|---|---|---|---|
| 1 | SEARCH — the diagonal, one categorical per family (0 / 0.5 / 1 / 2). The naive matrix is trial 0. A space of ≤ 64 matrices (4^N, N ≤ 3) is tried COMPLETELY; above that Optuna TPE at `max(60, 12 × N)` trials (startup trials `n // 3`) | **OmegaLoss** −Ω of per-exit returns; hard constraint >55% positive months | IS (first 80% of the dev span) |
| 2 | top-K DISTINCT matrices (default 5) — diagonals that differ only by a uniform rescaling are the same blend and collapse | | |
| 3 | Analytical Kelly per finalist: f* = μ/σ² → cap 20% → ×0.25 fractional — REPORTED ONLY (the engine sizes a BUY by its confidence and never reads `buy_notional`, so Kelly enters no grade) | | IS |
| 4 | GRADE — one Calmar grade per finalist at the FIXED execution params | **CalmarLoss** −(ret/maxDD); hard constraint max DD ≤ 25% of peak capital; official risk as the tiebreak | OOS (last 20% of the dev span) |
| 5 | SELECTION: best Calmar under the DD cap (preference tuple: DD-cap rank, loss, official risk) + full-series sanity check (report only) | | IS+OOS |
| gate | the winner vs the NAIVE matrix, each graded once more; ships only on a STRICT win (a tie keeps the naive matrix) | Calmar + the preference tuple | the untouched tail (last 15%) |

Spans: the gate tail is the last `--gate-frac` (0.15) of each code's
rows, carved before the study and never read by steps 1–5; IS + OOS
share the first 85%, split by `--oos-frac` (0.2) → IS ≈ the first 68%
of all rows, OOS ≈ the next 17%. A gate tail under 60 rows DISABLES the
gate for the whole study and the winner then ships UNGATED (caution,
Part 23); `--gate-frac 0` does the same by choice.

Loss grading template (`loss/base.py` `RegimeLoss`) — invariants that
must hold for ANY new loss: valid trial → −metric; constraint-violating
→ `100 + 20·deficit − discount` (discount clamped [0,10] — the deficit
is the gradient TPE follows toward feasibility); no-trade → 1000
(worse than ANYTHING that trades). Omega/Calmar caps 1e6 keep TPE loss
finite. Rationale for the two regimes (`objective.py` docstring): the
search judges path-independent signal quality → Omega ignores upside
magnitude so TPE can't chase bull-market leverage; the grade judges
path-dependent compounding → Calmar forces capital preservation.

### Trained-config storage (`database/sql/strategy/algo_configs.sql`, `persist.py`)

- `strategy.algo_configs` PK `(sec_type, sec_code, strategy_name,
  start_date, end_date)`, `params JSONB`, HASH-partitioned by sec_code.
- Trained row: `[train_date, 9999-12-31]`, `is_default = FALSE`;
  same-day retrain overwrites in place; later training inserts a NEW
  row (history preserved).
- Default row: `[1900-01-01, 9999-12-31]`, `is_default = TRUE` —
  NEVER overwritten by training; both coexist (UI shows both).
- Loader precedence (`factors_and_algos/loader.py` `load_params`):
  algo `DEFAULT_PARAMS` < DB row < `strategy_overrides`; the loader
  picks the row whose range contains today, `ORDER BY start_date DESC
  LIMIT 1` → the newest trained row wins over the default row, and a
  hand-authored DATED row with a later start_date keeps precedence.
- What a trained row stores (the matrix trainer, Part 23):
  `params = {"comb": {the full CombParams dump, its `weights` = the
  winning matrix}, "conf_threshold": 5.0, "min_holding_period": 5,
  "params_version": 6}` (`MatrixParamSet.cell` ∪
  `fixed_execution_params`), under the FT-LESS `portfolio:<families>`
  strategy name. A default row stores only the algo's own
  `DEFAULT_PARAMS` — no `comb` block — so an untrained portfolio
  resolves to `DEFAULT_COMB`: the naive matrix.
- `_STRIP_KEYS` = `skip_final_liquidation, fault_tolerance, ft_annotate,
  fee_rate, slippage_band, buy_notional` — per-study assumptions never
  stored.
- Training-process persistence (`training/training_store.py`):
  `training_runs` headers 'running' → 'completed'/'failed' (one per
  code of the study; the winner matrix, its search / OOS bundles, the
  Kelly outcome, `report = {full_series, gate, pbo}` and the full
  `log_text` replay); `training_trials` one row per TRIED matrix (PK
  `run_id + trial_no`: `matrix`, `search_metrics`, `search_loss`,
  `constraint_ok`, `no_trades`, `oos_metrics` — finalists only),
  inserted under EVERY per-code run row (the study is cross-code).
  All persistence is best-effort — it must never kill a finished run.

## Part 2 — caution considerations for the trained-config refactor

### A. Config schema & lifecycle

- `algo_configs.params` is schemaless JSONB with NO DB validation —
  any new parametrization (cancel rules / weights / sizing params) must
  validate in Python: a pydantic `BaseModel` config payload
  (`model_validate` at the loader, `model_dump()` at the writer), plus
  a version tag inside the JSON so old rows and new rows coexist.
  House pattern for tolerance: `snap_categorical_params`
  (`space.py`) — normalize out-of-vocabulary values defensively, never
  crash a load on a stale row.
- Old trained rows keep their old param shape by design (history rows).
  Every consumer (loader, UI `train-info`, TrainConfigsDialog) must
  tolerate BOTH shapes.
- Add any NEW per-study assumption to `_STRIP_KEYS` or it leaks into
  every trained row.
- JSONB comes back as a STRING (this project registers no codec) —
  always load through `load_algo_config` (`_coerce_params`), never
  read the table ad hoc.
- `strategy_name` is the join key everywhere (binary = algo name,
  mixed = `portfolio:<families>` (+ `_ft{N}`); the incremental planner
  finds each code's live run by it — one live run per config, extended
  in place). A trained config is per strategy_name —
  training a portfolio config requires training to support portfolio
  names (it is binary-only today).
- DB changes are SQL-first (`database/sql/strategy/`); any new
  type/kind/state/family/rule column is SMALLINT + a
  `static.label_dim` domain row (db-smallint-type-codes), never TEXT;
  update the table's KG banner in its DDL if its semantics change
  (kg-db-semantics).

### B. Signal-cancel rules (what conditions cancel which signals)

- Today the ONLY cross-signal semantics are: blend **netting**
  (weighted sum, sign decides side), the `conf_threshold` dust filter,
  and the engine's `min_holding_period` SELL gate. A cancel rule is NEW
  semantics — decide its stage deliberately:
  - **pre-blend** (a family's condition suppresses another family's
    event before the weighted sum) — changes the blend inputs and
    therefore every sub-algo's contribution in the `__MIX__` tooltip;
  - **post-blend** (a veto on the consolidated signal before the
    engine) — keeps per-algo contributions intact, matches the
    "engine reads one consolidated signal" contract.
  Do NOT put cancels inside the engine — the engine is
  signal-agnostic by contract.
- Order-of-operations trap: `apply_exec_delays` shifts BUY/SELL
  independently, and same-bar delayed BUY+SELL nets. A cancel evaluated
  pre-delay cancels a signal that may execute on a different bar;
  evaluate cancels at a defined stage and document it (the pipeline
  order in Part 1 is the seam).
- Lookahead: a cancel rule may only read information available at the
  signal bar (row columns / earlier bars). Never future bars — this
  silently inflates IS metrics.
- Discrete cancel rules give TPE no gradient: keep few,
  economically-motivated rules whose THRESHOLDS are the tunable
  numerics (continuous), not many binary on/off rules. Validate on the
  OOS segment, not just IS.
- Population collapse: families are small (macd buys p50 ≈ 77bp
  evidence; episodes, not bars). An aggressive cancel rule can zero
  most trades → every trial hits `NO_TRADE_LOSS` 1000 and Stage A
  stops trending. Watch `n_trades` in the trial log.
- Do NOT re-add whipsaw filters per bar — the analysis tier's
  K-absorb episode shaping already de-whipsaws; a second filter
  double-counts and shifts episodes.
- Interactions: a canceled SELL still counts for nothing in
  `min_holding_period` (the gate is bars-since-last-BUY, not
  sell-attempts); a canceled BUY reduces entries and therefore future
  SELL eligibility (no position → SELL skipped). Measure both sides.
- New rule vocabulary (family/kind of cancel rule) →
  db-smallint-type-codes; the cancel semantics of the nine families is
  signals-biz-logic / signals-live-vs-history territory — check there
  before inventing family conditions.

### C. Signal weights

- Weighting was REMOVED 2026-11-07 by user direction ("remove weighting
  from signals") — the blend is EQUAL, `_parse_algo_arg` strips legacy
  `:weight` suffixes, `portfolio_name` carries family names only.
  Re-introducing weights is a semantics REVERSAL: confirm with the
  user before restoring, and decide whether weights live in
  `--algo` (CLI surface) or in the trained config (DB surface).
- Blend math (`blend_signal_confidence` / `_blend_signals`): weights
  normalized to sum 1, result clipped [-100,100], netting decides the
  side. Consequences to keep in mind:
  - a dominant weight can silence the other family entirely (its
    contribution never flips the net sign) — the trial metrics then
    degenerate to the single-family strategy;
  - equal weights are the degenerate optimum the optimizer may always
    return; if weights are tuned, constrain them (e.g. bounds + sum
    to 1) and inspect the per-algo contribution in the `__MIX__` JSON.
- Idempotency: `portfolio:<families>` is stable-sorted and weight-free;
  the incremental planner keys the live run on it. If weights become per-config
  tunable, either encode them in the name (legacy `portfolio:macd*0.5`
  style) or accept one shared strategy_name serving different weight
  configs — and then trained-row precedence (newest start_date wins)
  silently changes weights on every retrain.
- Keep the `__MIX__` tooltip contract (`algo_signal_collector`
  `build_signal_reason`: `{algos:[{a,algo,w,c,n}], blended, netted}`)
  in sync with any weight change — the UI (`SignalTagsInput` /
  mix tooltip) parses that prefix.
- If weights join the optimizer: they are continuous but path-coupled
  through netting (sign flips are discontinuous) — tune them in Stage
  A with FIXED sizing, and keep the equal-weight point in the space as
  a baseline trial.

### D. Position-aware sizing utils (sell on large position, buy on low position)

- Today sizing is FIXED (flat 100-unit replay) and the trainer's
  backtest is notional-invariant — Omega is sizing-neutral by
  construction, and the Kelly amount is a static deployment assumption
  (reported, never persisted). A dynamic sizing rule BREAKS both
  properties: it makes signals path-dependent (`POSITION_AWARE`
  semantics) and couples sizing into the Stage-A loss.
- Blend consistency: `check_position_aware` forbids POSITION_AWARE
  algos in mixed mode because each algo's signal would depend on its
  own book. A position overlay applied AFTER the blend (one shared
  book) is consistent; per-algo position overlays before blending are
  not. Put position-state sizing at the consolidated-signal layer.
- Feedback loops: "large position → encourage sell, low position →
  encourage buy" is a mean-reverting overlay that fights trend signals.
  Without guards it churns: buy-into-dip → trend continues → position
  grows → overlay forces sells into the falling market. Required
  guards: dead-bands (hysteresis between "large"/"low" thresholds),
  capped overlay magnitude, respect `min_holding_period`, and check
  the turnover/fee drag against `fee_rate` / `slippage_band` statics.
- Sizing multiplies into qty = confidence: an overlay implemented as a
  confidence multiplier interacts with BOTH dust gates — a
  multiplied-down signal can fall under `conf_threshold` (1.0
since 2026-12-10, formerly 5.0) and
  silently become a no-trade, and a partial SELL can fall under the
  0.01-unit dust skip. Trial metric populations then shift between
  configurations — compare `n_trades`, not just loss.
- Define "position" on a scale: the engine is long-only with NO
  capital budget (cash negative on BUY); position exists as
  `total_qty` units and `position_value` in normalized units (anchor
  = 100). Express "large/low" as fractions of a notional cap or of
  peak deployed capital — pick one definition and keep it in the
  config schema.
- The Stage-B hard constraint (max DD ≤ 25%) is the guardrail that
  will reject aggressive sizing; sizing params must go through the
  SAME OOS/Calmar path (e.g. as extra grid axes — the trainer docstring
  reserves "sizing-multiplier sensitivity" for Step 4), never bypass
  the constraint. Kelly constants (cap 20%, ×0.25) were derived under
  flat sizing — re-derive or re-fit when sizing becomes dynamic.

### E. The "ultimate goal is max return"

- Do NOT collapse the two-regime design into one max-return objective —
  `objective.py`'s rationale is explicit: one objective on both regimes
  ruins the optimization. Express max return WITHIN the constraint
  system: Omega + >55% positive months (signal quality), Calmar + DD ≤
  25% (execution), Kelly cap 20% × 0.25 (sizing). A raw max-return
  objective degenerates in-sample to all-in leverage chasing the bull
  segment; that is exactly what the regime split and caps exist to
  prevent.
- IS max ≠ OOS max — Stage B grades on the OOS split for that reason;
  keep the split (`--oos-frac`, clamped [0,0.5], <60-row segments fall
  back to full series WITH a warning) and the full-series check
  report-only.
- Position overlays (D) trade return for path safety — if the user's
  goal is max return, the overlay's cost must show up in Calmar, not
  be hidden by metric population shifts.
- Fees/slippage are real: total_return is net of the statics; a
  cancel rule that "improves return" by never trading hits
  `NO_TRADE_LOSS`, and one that trades slightly less but avoids fee
  drag is a legitimate win — read `n_trades` + `per_code` together.
- Any new loss must preserve the `RegimeLoss` ordering invariants
  (Part 1) or TPE stalls: violating < valid, no-trade worst, deficit
  gradient toward feasibility.

### F. Implementation & verification mechanics (pointers)

- Backend changes class-first OOP (pydantic for the config payload);
  load the `cudf-dtypes` skill before ANY dataframe change (the
  bit-identical A/B bar applies to refactors).
- SQL-first for schema (`database/sql/strategy/`), writes through
  `_common/db_commons` helpers (db-sql-write), one-time migrations
  from `temp_scripts/` only.
- Run through WSL conda, `--sec-type index --codes test` for the quick
  pass (the 10 named test indices — test runs only); the scope is always
  a passed `--codes` argument (`_common.code_scope.CodeScope`: no
  `--codes` = every code of the sec_type, the nightly / dev scope —
  never hardcoded to py / sql / UI; `oxpicious-dev-conventions` "Run
  scope"); clear `__pycache__` after edits.
- Verification is the UI path (never ad-hoc Python): Train Model from
  `data_viz` → check `GET /api/strategy/singleton/train-info`
  (default + trained rows + runs) and the run log replay
  (`training_runs.log_text`); Run Strategy from the UI → check the
  Express stdout + browser console (ui-test skill).
- Remember the trainer warns when cudf.pandas is inactive — the
  trials × top-K × 288-grid loop is compute-intensive.

## Part 3 — the comb study (2026-11-16): how to combine the families, measured

Empirical study on the 10 study indices, index scope, standalone tier
(`is_in_portfolio = FALSE`), production pickup contract (flat ±100
replay, DISTINCT ON per (code, date)), production engine
(`strategy._trading.engine`) + production regime losses (the SAME
bundles the trainer uses). Segments: IS = 2020-01-01..2025-07-04
(first 80%), OOS = 2025-07-07..2026-11-16 (last 20%); split-stability
re-checked at oos_frac 0.1/0.3/0.4. Harness:
`temp_scripts/sig_comb_study.py` (modes sweep / wsearch / wsidesearch /
gates / regime / overlap / overlay), `sig_comb_census.py`,
`sig_comb_cuts.py`, `sig_comb_analyze.py`; result CSVs
`temp_scripts/sig_comb_*.csv`. Plain-host pandas study, DB read-only.

### The combinable universe (census)

- 8 families carry events on the study indices: ma_cross (1446 buy /
  1156 sell), rf_break (1327, **BUY-only**), crowdedness (1189/719),
  momentum (656/347), mov_rsi (511/172), rebound (266/72), macd
  (203/279), bollinger (184/222). options_wall / options_vix trade the
  options underlyings (000300/000016/000852) — ZERO events on the 10
  indices; hedge_pairs / hp_rsi live at pair codes. No reject-tier
  (confidence < 0) rows exist yet (the 2026-11-16 DDL landed first).
- Young codes (931594, 931994) have thin families (macd 4-9 events,
  bollinger 1-5) — per-family comb weights on those codes are
  noise-dominated; comb decisions should use the pooled population.

### Signal-overlap structure (why equal-blending all families fails)

- **mov_rsi × bollinger × momentum agree 1.00** (event-day side
  agreement; buy Jaccard .09-.17) — ONE reversion thesis in three
  clothes. Equal-blending all families triple-counts it. Also
  rf_break × rebound agree 0.96 (both capitulation V-bottom). (The
  agreement structure is episode-date identity — stable across
  snapshots even when populations shift.)
- ma_cross × macd agree 0.78 (both trend-following, different
  windows) — high but they are the family pair that MEASURED best
  together (below).
- mov_rsi/bollinger × macd share ~ZERO event days (agree 0.00-0.33) —
  reversion vs trend-following are structurally complementary.

### Singles: IS stars are OOS disasters

| single | IS omega / calmar | OOS omega / calmar | OOS ret |
|---|---|---|---|
| momentum | 8.74 / 0.40 | 1.01 / −0.76 | −30.9% |
| rf_break | 3.38 / 0.30 | 0.00 / −0.61 | −43.1% (dd 71%) |
| mov_rsi | 2.85 / −0.06 | 0.15 / −0.94 | −33.5% |
| bollinger | 0.66 / −0.50 | 0.14 / −1.00 | −31.5% |
| macd | 1.00 / −0.36 | 0.71 / −0.38 | −10.9% |
| rebound | 0.89 / −0.13 | 0.40 / −0.38 | −17.9% |
| ma_cross | 1.29 / 1.87 | 0.92 / 0.24 | +4.4% |
| crowdedness | 1.31 / 0.46 | 0.52 / 0.56 | +7.9% |

The reversion/momentum/rf families dominated the 2020-2025 IS era and
collapsed in the 2025-07..2026-11 adverse regime; **ma_cross and
crowdedness are the only OOS-stable singles**. Never rank comb
candidates by IS omega alone. (macd's row moved between two SAME-DAY
snapshots — see snapshot sensitivity below.)

### What measured BETTER (the positive findings)

1. **Pair blends beat their best single 28/28 on OOS omega** — blending
   helps robustness even when the pair includes a weak family.
2. **ma_cross+macd under REGIME-MATCHED composition (regime_matched120)
   is the best measured comb** — gate the FAMILY columns pre-blend
   (trend-family BUYs only above the 120d SMA, SELLs ungated; the pair
   has no reversion families): IS om 1.64 ca 0.31 ret +6.7% dd 21.6%;
   OOS om 2.20 ca **1.57** ret **+16.5%** dd **10.5%**. Split
   stability: OOS ret +0.8% / +16.5% / +20.9% / +23.0% at oos_frac
   .1/.2/.3/.4 — the ONLY scheme positive in every cut (the recent
   6-month window, frac .1, is mildly negative for everything else);
   per-code OOS: 7/10 beat ALL8, only 3/10 negative (best Σ ret
   +1.41). W255 similar (IS ca 0.52 / OOS ca 0.77). trend3
   (ma_cross+macd+rf_break) reg_matched120: IS ca 0.31 / OOS ca 1.03.
3. **ma_cross + crowdedness (equal, ungated)** — the robust
   no-gate comb: IS ca 1.87 ret +17.9% dd 9.6%; OOS ca 0.51 ret
   +9.9% dd 19.3%; cuts −0.9% / +9.9% / +18.8% / +23.4%; 8/10
   per-code wins vs ALL8. crowdedness is the most regime-stable
   single (9/10 per-code OOS wins vs ALL8).
4. **Regime evidence, not a recommendation**: trendbuy60 (BUYs only
   above SMA60) turns IS-flat into OOS-spectacular (ma_cross+macd OOS
   ca 3.81 ret +22.9% dd 6.0%; ma_cross+crowdedness OOS ca 4.84 ret
   +24.4% dd 5.1%) — but its IS side is negative, so it is an OOS-era
   bet, not a shippable default (see the flip in the negatives).
5. **Verdict for the trained-config refactor**: family SELECTION (the
   subset, thesis-aware) is the first-class param; regime-matched
   gating is the strongest measured comb form; equal weights beat
   every tuned weighting OOS. Weights are a second-order param,
   thresholds third.

### The honest negatives (measured — do not ship without new evidence)

- **Snapshot sensitivity (process caution first)**: the analysis_signals
  nightly re-replay moved several families' event populations BETWEEN
  TWO SAME-DAY study runs (macd IS trades 103 → 235, its single IS
  calmar 1.10 → −0.36; mov_rsi/bollinger similar) — event history is
  re-measured, not immutable. The robust ordering (ma_cross /
  crowdedness stable, ALL8 bad) survived both snapshots, but
  single-family rankings did not. Freeze ONE snapshot for a whole comb
  study; re-validate the chosen comb after any analysis_signals
  rebuild; prefer schemes whose edge does not ride the volatile
  populations.
- **IS weight tuning does NOT generalize**: 400-draw Dirichlet search
  (objective IS-Omega) — ALL top weight vectors lose to the plain
  equal-weight base OOS (base OOS ret −26.6%). The 16-dim per-side
  (buy-vector / sell-vector) search: same verdict (best OOS ret
  −25.0%, still deep negative). IS-Omega rewards the IS-era
  reversion stars; the OOS regime punishes exactly them.
- **TOP-K selection by IS quality overfits**: equal:TOP3/TOP5 (the IS
  omega leaders) OOS ret −35.6% / −17.6% vs the ALL8 base −26.6%.
- **Vote / cancel rules are near-no-ops under equal ±100 blends**:
  veto_sell moves IS calmar 0.510→0.544 and OOS −0.516→−0.532 (no
  gain); majority is IDENTICAL to the base (with flat ±100 events the
  weighted netting already implements majority); vetoes only
  re-shuffle trade days via min_holding_period. If weights ever become
  unequal, re-test — the no-op property is weight-dependent.
- **Raising the blend conf_threshold hurts OOS**: thr20/50 improve IS
  Calmar (0.51→0.64/0.68) and collapse OOS (om 4.02→1.97/0.00, ret
  −31.5%/−38.3%) — the disagreement trades (small net magnitudes)
  were carrying OOS.
- **The position overlay (sell-large / buy-low) FAILED at the tested
  parameters** (hi_band .6 / lo_band .2, k_buy 1.0 / k_low 0.5 /
  k_sell 1.0, 2-pass iterative with the real engine): it cushions the
  fragile ALL8 marginally (OOS ret −26.6%→−24.9%, dd 51.5%→50.6%) and
  DEGRADES the robust schemes (ma_cross+macd OOS calmar 0.11→0.04, dd
  23.8%→29.1%; reg120 OOS calmar 1.57→1.18). The drawdowns are MARKET
  direction, not position concentration — the overlay's low-position
  buy encouragement just adds exposure in falling markets. Any
  production "encourage sell when large / buy when low" util must beat
  the scheme's own no-overlay Calmar on the OOS segment, not just
  raise total return.
- **A static BUY-side regime gate is a regime bet**: dipbuy60 (buys
  only below SMA60) is IS-spectacular (ALL8 om 7.27 ca 1.06) and
  OOS-disastrous (−32.4%); trendbuy60 is IS-negative and OOS-
  spectacular (ca 3.8-4.8). The eras flip the sign — never ship a
  single-era gate as a config default; regime_matched
  (thesis-matched) is the defensible form.
- **ALL8 equal blend (the current production mixed behavior) is
  fragile**: OOS ret −26.6% dd 51.5% (9/10 codes negative) despite a
  HIGH OOS omega 4.02 — omega of per-exit returns stayed positive
  while the open-position path drew down. Judge combs on Calmar/DD +
  per-code wins per segment, never omega alone.
- **Regime-matching does NOT rescue reversion families**: rev5 (all 5
  reversion-ish families, buys below SMA) OOS ret −29.1% — reversion
  buys below a falling SMA are knife-catching. The gate is only sound
  where the family thesis matches the regime (trend families above
  SMA). The reversion families' OOS problem is a SELECTION problem
  (exclude or de-weight), not a gating problem.

### Method notes for reproducing

- The harness reuses the production fetch SQL / blend semantics /
  tune_signals / engine / loss classes verbatim; results are
  trainer-comparable. It does NOT apply exec delays (mixed-mode
  production doesn't either — only AlgoBase.run_backtest does).
- The IS/OOS split mirrors `_split_is_oos` (per-code positional 80/20,
  ≥60 rows per side else full) — each segment backtests standalone
  (position resets at the boundary), same as the trainer. IS =
  2020-01-01..2025-07-04, OOS = 2025-07-07..2026-11-16 at frac 0.2.
- The overlay is a 2-pass approximation (pass-1 position path from the
  real engine, rescale signals, re-run; iterate) — not an in-engine
  loop; production implementation would be an engine feature (the
  POSITION_AWARE caution in Part 2 D applies).
- Every conclusion above is at INDEX scope on the 10 study indices
  with flat ±100 replay and default trading params (min_hp 5, no exec
  delays, threshold 5) — re-measure before generalizing to etf/stock
  or to trainer-tuned Set B params. Numbers quoted are the
  2026-11-16 evening snapshot (the second run; see snapshot
  sensitivity).

## Part 4 — the nearby-date cluster study (2026-11-16): the 1st signal day vs the best buy/sell date

Hypothesis (user-directed): when signals sit in nearby dates, the FIRST
one is usually unstable and after a few days the best buy/sell date
reveals itself. Measured at three levels on the same harness cache
(`temp_scripts/sig_cluster_study.py` — modes wait / cluster / engine;
CSVs `temp_scripts/sig_cluster_*.csv`; cluster = same-side family
events within a 5-trading-row window per code, the K=5 absorb
convention; forward metric = the repo's dir_ave blend
0.10/0.15/0.50/0.15/0.10 over 0/3/5/10/20d, only events with the full
20d future realized).

### Study A — wait-cost curves (per family, population level)

The forward edge is highest ON the signal day and decays MONOTONICALLY
with waiting — for every event-driven family:

- BUY quality (dir_ave from t+d): momentum d0 +2.57%@74% → d2 +1.75% →
  d5 +0.82%; crowdedness +1.86%@70% → +1.61% → +1.18%; rf_break +1.89%
  → +1.33% → +1.06%; ma_cross +1.20%@60% → +0.80% → +0.30%; rebound
  +1.34% → +0.80% → +0.39%. The slow reversion tails (mov_rsi,
  bollinger) show only a tiny d1–d2 confirmation hump (mov_rsi +0.69%@
  57% → +0.81%@58% → +0.78%@61%; hit rate +3–4pp, mean ~+0.1pp).
- The ENTRY COST of waiting is real: price drifts UP after buy signals
  (the measured continuation) — momentum buys +1.29% dearer by d2,
  +2.80% by d5; rf_break +1.01% by d2; crowdedness +0.71% by d2; ma_cross
  +0.63% by d2. Only mov_rsi / macd / bollinger re-visit (≤ +0.2% by d2).
- SELL quality decays even faster: crowdedness sells +1.32%@69% →
  +0.92%@64% (d2) → +0.25%@54% (d5) → NEGATIVE by d10; the price FALLS
  while you wait (sell-side drift −0.34% by d1, −1.44% by d5 — waiting
  to sell hands the move back). The one exception: **bollinger day-0
  sells measure NEGATIVE** (−0.75%@49% — the band breach keeps running
  for a couple of days) and waiting 2–3 days reduces the damage (−0.21%
  by d2) — the equity asymmetry again (tops persist).

**Verdict: day 0 is the best buy date on average; waiting is a cost,
not a confirmation.**

### Study B — cross-family clusters: SIZE is the edge variable, not the day

Cluster size distribution (buy clusters): 832 solo (1 family), 422
two-family, 229 three-family, then a long tail (the crash/rally days
when everything fires). Forward edge by cluster size × entry policy:

| | solo | 2-family | 3-family | 4+ |
|---|---|---|---|---|
| BUY, enter at 1st event | **−0.33%@44%** | +1.35%@68% | +2.16%@69% | +0.72%@51% |
| BUY, enter at 2nd event | — | +0.15%@52% | +1.85%@71% | +1.18%@59% |
| BUY, enter at 3rd event | — | — | +0.75%@56% | +1.39%@61% |
| SELL, enter at 1st event | **−0.42%@45%** | +1.06%@63% | +1.10%@66% | −0.81%@48% |
| SELL, enter at 2nd event | — | +0.38%@58% | +0.65%@65% | +0.03%@57% |

Three findings, in priority order:

1. **Solo signals carry NO edge** — a single family firing alone
   measures negative on BOTH sides. The instability the hypothesis
   senses is real, but it is a MEMBERSHIP property (nobody joined), not
   a timing property.
2. **Within a confirmed cluster, the FIRST event is still the best
   entry** — m1 > m2 > m3 everywhere (the first event day captures the
   turn; by the 2nd event the price has already moved).
3. The 4+ sells turn negative (−0.81%) — by the time 4+ families all
   fired SELL the decline is mature; late mega-cluster exits are poor.

**Verdict: the best buy/sell date is day 0 of a CONFIRMED (≥2-family)
cluster. The fix for solo instability is co-occurrence, not waiting.**

### Study C — engine validation (causal policies on the finalists)

Causal implementations (no lookahead) on the Part-3 finalist schemes,
IS / OOS:

- **No cluster policy improves the robust schemes.** ma_cross+macd
  reg120: base OOS ca 1.574; suppress-cluster-first buys (fire only at
  the 2nd+ event) 1.427; keep-only-1 0.257; keep-only-2 −0.345; wait-2
  0.644. ma_cross+crowdedness: base OOS ca 0.511; conf 0.396; only1
  0.683 (IS 1.87→0.99 — worse); only3 1.925 with IS 1.14 (a one-off
  OOS curiosity — the selection-on-OOS trap, not shippable). The
  staggered first-day entries ARE the edge optimum for a good comb.
- **Solo-scaling (fire the cluster-first event at half size, full size
  once a 2nd family joins — the date-preserving translation of the
  finding) also gains nothing consistently**: reg120 IS 0.31→0.40 but
  OOS 1.57→1.03; ma_cross+crowdedness IS 1.87→1.26; ALL8 ≈ flat.
- **On the fragile ALL8 the buy-side confirmation policies DO cushion
  the OOS loss** — only1 OOS ret −10.8% / only2 −7.5% vs base −26.6%
  (still negative): the cluster-first knife-catch buys were exactly the
  unstable population there. The scheme's problem remains SELECTION
  (Part 3), not timing.
- **Sell-side policies are uniformly harmful**: sell wait-2 / confirm /
  keep-only-2 all worsen every scheme (ALL8 S=only2 OOS dd 61%; reg120
  OOS ca 1.574→0.772 at best). Exits fire on the first sell event,
  immediately.

### Recommendation (what this means for the trained-config refactor)

1. **Do NOT build wait-N-days entry/exit policies** — measured cost on
   both sides (the trainer's Set B `buy_exec_delay`/`sell_exec_delay`
   grids will rediscover 0/0 on good combs; the Set-B tuning may still
   find small delays useful on specific families, but the population
   prior is 0).
2. **Cluster co-occurrence is the usable form of the insight**: the
   number of same-side families within a trailing W-row window is a
   proven edge discriminator (solo −0.33% vs 2-family +1.35% vs
   3-family +2.16%). If the trained config carries a comb param, express
   it as a cluster-aware CONFIDENCE feature (scale solo events down /
   confirmed events up) rather than a date filter — the engine test
   shows date-changing filters cost the robust schemes their best
   entries, while the fragile schemes' cushion comes from NOT trading
   solo knife-catches (better handled by Part-3 selection).
3. **bollinger sells are the one measured timing exception** (day-0
   negative, d2–d3 better) — a family-local exit-delay note, consistent
   with the equity asymmetry; do not generalize it.
4. **Consistency with the analysis tier**: the K=5 absorb + episode-
   first-day firing already encodes "nearby re-entries are one
   episode"; this study extends the validation to the comb level and
   adds membership (cluster size) as the missing confidence axis.

## Part 5 — the online combination methods, self-tested (2026-11-17)

The literature's canonical signal-combination frameworks (Lopez de
Prado meta-labeling, Elder triple screen, ensemble/stacking, signal
pools / confluence, IC and risk-based weighting), implemented causally
and self-tested on the same harness (10 indices, production engine +
losses, IS = 2020-01..2025-07 / OOS = 2025-07..2026-11). What the
literature recommends vs what MEASURED:

### M1 Meta-labeling (Lopez de Prado) — the balance-improver

A per-side secondary model (RandomForest + LogisticRegression,
features ALL TRAILING at event time: same-side cluster counts in the
trailing 5-row window, close/SMA60/120/255 ratios, SMA60/255 slope
proxy, 20d/5d returns, vol20/vol252 ratio, |ret1|, family one-hot;
label = sign-aligned dir_ave > 0) trained on IS events only
(buy n=3442 base rate 60.2%, sell n=2270 base rate 58.8%), applied to
OOS events. Policies: filter (drop p < tau) and size (BUY confidence ×
max(2p−1, 0); exits never scaled down).

- Population OOS: filter does NOT lift mean event quality (base buys
  +1.84%@64.7% → p≥0.5 +1.79%@66.2%, p≥0.6 +1.64%) — the model's
  discrimination is modest. Sells: base −0.06% → p≥0.6 +0.09%@57.3%
  (marginal).
- ENGINE (the real effect): on ma_cross+macd reg120 the p≥0.5 filter
  REBALANCES the segments — IS ca 0.313 → **1.025**, OOS 1.574 → 1.248
  (worst-segment Calmar ×3.3, both segments positive, trade count
  preserved). On ma_cross+crowdedness IS 1.87 → 2.05 but OOS 0.51 →
  0.28 (mixed). On ALL8 IS 0.51 → 1.06 but OOS still −0.72.
- **tau=0.6 overfits**: OOS trade count collapses (reg120 150 → 16),
  OOS ca −0.66 — the tighter the meta threshold, the more it is an
  IS artifact. Sizing by p is WORSE than filtering (OOS ca 0.51 on
  reg120) — consistent with Part 4 (exit/size manipulation hurt).
- Verdict: meta-labeling is the principled wrapper for exactly the
  Part-4 features (cluster state + trend + vol), and at a LOOSE
  threshold it is the one measured way to lift the robust winner's
  weakest segment. Ship only p≥0.5-style filtering with the
  trade-count floor watched.

### M2 Triple screen (Elder) — the strongest OOS lift, era-dependent

Screen 1 = higher-timeframe trend direction (SMA w rising: sma[t] >
sma[t−5]); screen 2 = the event fires. BUY events only when screen 1
is up; SELLs ungated (long-only strategy).

- Population OOS: **sma60-rising buys +3.00%@72.4%** vs base
  +1.84%@64.7% — the largest buy lift measured anywhere in this whole
  study (sma255 version: +1.98%, mild).
- Engine: reg120 OOS ca **3.80** (ret +23.2%, dd 6.1%);
  ma_cross+crowdedness OOS ca **4.85** (ret +26.8%, dd 5.5%); ALL8 OOS
  turns POSITIVE (+11.1%, ca 0.40) — the ONLY thing that made ALL8
  OOS-positive. But the IS side is NEGATIVE everywhere (reg120 −0.34;
  ma_cross+crowdedness −0.07; ALL8 −0.23) — the same era flip as
  Part 3's trendbuy60 (the IS era's edge was dip-buying; the screen
  suppresses it).
- Verdict: the best OOS economy in the study and the natural companion
  of regime_matched (level gate vs slope gate — regime_matched is
  IS-balanced / OOS good, triple_sma60 is OOS-dominant / IS bad). Do
  NOT ship either as an unconditional default; the trained-config
  refactor should carry the screen as an explicit regime-conditional
  param (and the IS/OOS disagreement itself is the warning).

### M3 Regime-switched quality weights — mixed

Per-bar weights per (family, regime) (regime = close vs SMA120),
learned from IS per-regime family edges. ma_cross+crowdedness: OOS ca
0.511 → 0.759 (better) with IS 1.87 → 1.44 (worse) — balance-improving
there; reg120: OOS 1.574 → 0.128 (kills the OOS edge). Learnt weights
again ≤ equal (consistent with Part 3's search failures) — the only
use is balance, and only sometimes.

### M4 Inverse-vol weights — no effect

Static weights ∝ 1/std(IS event returns): ≈ base or worse on every
scheme (reg120 OOS ca 1.574 → −0.233). Honest negative.

### What "combining signals" reduced to, empirically (Parts 3-5)

1. **Family SELECTION dominates everything** (Part 3): the ma_cross+macd
   pair, thesis-aware, beats every weighting scheme.
2. **Regime-matched gating** (Part 3) is the best robust comb form for
   the winner; **triple screen** (Part 5) is its OOS-heavy mirror.
3. **Meta-labeling at a loose threshold** (Part 5) is the measured way
   to lift the winner's weakest segment without touching dates.
4. Everything else the literature offers — tuned weights (Dirichlet,
   per-side, quality, IC-cousin, regime-switched, inverse-vol),
   voting/veto/confluence rules (netting already is one), entry/exit
   waiting, position overlays — measured ≤ equal on this data.
5. The vote/average/stacking family the literature recommends is
   LARGELY EQUIVALENT to what the collector already does (weighted
   netting IS the average; majority IS its sign) — the study confirms
   the collector's design and shows where the real edge lives
   (selection + regime matching + loose meta-filtering).

### Sources (online research behind Part 5)

- Meta-labeling: [waylandz AI Quant — Meta-Labeling Method](https://waylandz.com/quant-book-en/Meta-Labeling-Method);
  [What Works in Trading — Meta-Labeling](https://whatworksintrading.substack.com/p/meta-labeling-the-technique-that);
  [Medium — ML Meta-Labeling walkthrough](https://medium.com/mlearning-ai/momentum-trading-use-machine-learning-to-boost-your-day-trading-skill-meta-labeling-509f11d10184)
- Ensemble/stacking: [Mental Momentum Research — Ensemble & Stacking in Quant](https://research.mental-momentum.ai/r/ensemble-stacking-methods-quantitative-7xzgf4);
  [CFA Institute Research Foundation — Ensemble Learning in Investment](https://rpc.cfainstitute.org/research/foundation/2025/chapter-4-ensemble-learning-investment);
  [Build Alpha — Trading Signal Pools](https://www.buildalpha.com/trading-signal-pool);
  [Quant SE — combining signals](https://quant.stackexchange.com/questions/12792/how-to-combine-trading-signals-to-achieve-higher-capital-efficiency)
- Triple screen: [Investopedia — Triple Screen](https://www.investopedia.com/articles/trading/03/040903.asp);
  [Elder Triple Screen Method PDF](https://tradingwriters.com/wp-content/uploads/2026/05/Elder-Triple-Screen-Method.pdf);
  [Trading Setups Review — Elder Impulse System](https://www.tradingsetupsreview.com/trading-impulse-system-alexander-elder)

## Part 6 — the self-adaptive comb utilities (2026-11-17): no tuned params, common stats only

The user-directed follow-up: MORE comb utilities, parameters NOT
fine-tuned — self-adaptive by COMMON STATISTICS (conventional windows,
1-sigma bands, the repo's own floors/gate bars) — such that final
returns increase a lot vs the naive comb (equal-weight sum of
confidences). Scripts: `temp_scripts/sig_adaptive_study.py` +
`sig_adaptive_robust.py`; CSV `sig_adaptive_results.csv`. All utilities
are CAUSAL (trailing completed information only) and production-shaped
(they slot into the collector blend / per-family sig columns).

### The utilities

- **U1 rolling-edge family weights** — per family, the mean SIGN-ALIGNED
  realized forward return (the repo's dir_ave blend) of its own events
  whose 20d forward window COMPLETED before the bar and whose event
  date is inside the trailing window (one season = 91 calendar days, or
  one year = 365). Weight ∝ max(edge, 0), normalized per bar; families
  with < 5 completed trailing events (the repo's sample floor) inherit
  the mean known weight. The regime adaptation IS the statistic — the
  season-window snapshots show it working: mov_rsi edge −0.034 and
  bollinger −0.030 by 2025-10 (auto-de-weighted in the adverse regime)
  while rf_break/momentum/ma_cross rise to +0.03..+0.06 by 2026-06.
- **U2 quantile event sizing** — each event's recorded bp confidence is
  percentile-ranked within its OWN family's trailing-year events (the
  mov_rsi per-code percentile convention applied to confidence);
  size = 0.5 + 0.5×pct (the starvation-scale idea). Grounded by the
  diagnostic: recorded bp confidence DOES predict outcome — Spearman
  vs sign-aligned dir_ave: mov_rsi +0.63, momentum +0.42, bollinger
  +0.41, crowdedness +0.39, rf_break +0.30, macd +0.25, rebound +0.24,
  ma_cross +0.15 (all p≈0). **The production flat replay ignores
  evidence the analysis tier already stamps on every event.**
- **U3 vol-state exposure** — per code, EWMA(20) vol z-score vs its own
  trailing 255d (the stats.market_regimes convention, shifted 1): buys
  × 0.5 when z ≥ +1 (stress), × 1.25 when z ≤ −1 (calm), × 1 inside the
  1-sigma band. Exits never scaled.
- **U4 equity-curve guard (2-pass)** — pass 1 runs the U1..U3 comb; the
  strategy's own pooled daily PnL path gates pass-2 new buys: × 0.5
  while the trailing 60-trading-day slope is negative (a quarter
  window), shifted 1 day.

### Results vs the naive sum (ALL8, engine + regime losses)

| config | FULL ret / ca | IS ret / ca | OOS ret / ca / dd |
|---|---|---|---|
| naive_sum (equal sum) | −6.3% / −0.12 | +11.2% / 0.51 | −26.6% / −0.52 / 51.5% |
| U1_edge_season | −4.5% / −0.09 | +13.2% / 0.63 | −23.7% / −0.45 / 52.7% |
| U1+U2 | −1.8% / −0.03 | +14.2% / 0.58 | −24.2% / −0.44 / 55.0% |
| U1+U2+U3 | +3.6% / 0.06 | +11.9% / 0.46 | −20.7% / −0.39 / 53.4% |
| U1+U2+U3+U4 | +9.6% / 0.22 | +7.9% / 0.32 | −7.2% / −0.15 / 48.7% |
| **pair_reg120+U1+U2+U3** | **+36.9% / 2.38** | +11.9% / 0.65 | **+24.2% / 2.77 / 8.7%** |
| **pair_reg120+U1+U2+U3+U4** | **+36.6% / 2.53** | +12.0% / 0.57 | **+25.9% / 3.67 / 7.0%** |
| **mc_pair+U1+U2+U3** (ma_cross+crowdedness) | **+47.6% / 5.13** | +16.1% / 1.62 | **+22.7% / 2.17 / 10.5%** |

Selection + adaptation COMPOSE: the utilities alone on the naive
selection (ALL8) lift full return −6.3% → +9.6%; on the right
selection they deliver **+47.6% full / +22.7% OOS vs the naive sum's
−6.3% / −26.6%** — a ~54pp full-return and ~49pp OOS swing with ZERO
tuned parameters. Adaptation cannot rescue naive selection
(all8_reg120+U1: OOS −29.7% — gating + weights without selection still
fails), and selection without adaptation leaves the OOS swing on the
table (plain pair_reg120: OOS +16.5% vs +25.9% with the stack).

### Robustness

- Split stability (oos_frac 0.1/0.2/0.3/0.4): pair_reg120+U1U2U3 OOS
  ret +8.0% / +24.2% / +26.3% / +27.2% — positive in EVERY cut
  including the worst recent window where naive is −15.9%;
  mc_pair+U1U2U3 −1.3% / +22.7% / +33.1% / +36.2%. The naive sum is
  NEGATIVE at every cut (−15.9 / −26.6 / −15.2 / −11.0).
- Per-code OOS (0.2 split): pair 8/10 wins vs naive (3/10 negative);
  mc_pair 9/10 wins; naive 9/10 codes NEGATIVE.

### Implementation cautions (the two bugs this study hit)

- **Guard ordering**: an equity guard that scales the family sig
  columns AFTER the blend already computed signal_confidence is a
  NO-OP — the engine reads the blended column. The pass-2 guard must
  transform the columns BEFORE the final blend. (First run measured
  identical numbers with and without U4 because of exactly this.)
- **2-pass state must be keyed by values, not frame identity** — the
  pass-2 frames are copies; per-(code, date, family) dicts survive
  copying, id()-keyed caches do not.
- The U1 edge needs COMPLETED forward windows — an event only feeds the
  edge 20 traded days after firing; families late-starting codes
  (931594/931994) spend their first year on the floor fallback (equal
  weight), which is the safe default.

### Production shape (for the trained-config refactor)

These utilities are the self-adaptive form of the trained-config param
groups: U1 = the weights group (window convention = the param, no
searched values), U2 = the sizing group (uses the stamped evidence),
U3 = the regime overlay (1σ bands), U4 = the position-aware util done
RIGHT (it de-risks from realized PnL, passes the OOS Calmar bar — the
Part-2 D overlay failed because it scaled by POSITION STATE; U4 scales
by STRATEGY PERFORMANCE). Recommend the trained config carry: family
selection (Part 3) + the regime gate (Part 3) + U1 window {season,
year} + U2 on/off + U3 on/off + U4 on/off — six booleans/conventions,
zero continuous tuned params.

## Part 7 — the creative batch (2026-11-17): breadth, dynamic Kelly, stacking, comb-of-combs, crash stop

Seven more comb utilities from the online research (contrarian
capitulation breadth, rolling fractional Kelly, stacking ensembles),
all self-adaptive by common stats, on the same harness
(`temp_scripts/sig_creative_study.py` + `sig_creative_round2.py`; CSVs
`sig_creative_results.csv` / `sig_creative_round2.csv`). Baselines:
naive sum (−6.3% full / −26.6% OOS) and the Part-6 champions
(P6_pair +36.9% / +24.2%; P6_mc +47.6% / +22.7%).

### The utilities and what they measured

- **V1 breadth sizing** (contrarian capitulation breadth): cross-code
  event breadth per date (# codes with a same-side family event in the
  trailing week), buys × (0.5 + 0.5×breadth pct), sells × (1.5 −
  0.5×breadth pct) — market-wide capitulation = the strongest buys;
  late mega-cluster sells = the weakest exits (the Part-4 s4+ finding).
  On the finalists: P6_mc FULL +47.6% → **+48.2% ca 6.14**, IS 16.1 →
  17.3, OOS dd 10.5 → 9.0 — improves BOTH segments. A keeper.
- **V2 rolling relative Kelly** (the trainer's own KELLY_CAP 0.20 ×
  KELLY_FRACTION 0.25 on season-window event μ/σ², normalized to
  [0.25, 2.0]): ≈ no-op (P6_pair OOS ca 2.77 → 2.93) — the relative
  multipliers cluster near 1 because family edges are similar-scale.
  Honest near-negative: adds machinery, no return.
- **V3 EWMA edge weights** (halflife 10 events — faster adaptation than
  U1's windowed mean): pair OOS ca 2.77 → **4.51, dd 8.7 → 5.2%** at
  IS 6.7% — the best pure-OOS pair variant; the speed/adaptation
  trade-off is real (faster adaptation buys OOS robustness with IS
  balance).
- **V4 consistency weights** (edge × hit rate): ≈ P6 base. No-op.
- **V5 stacking combiner** (GBM/Ridge per side predicting sign-aligned
  dir_ave from the Part-5 features, filter at the NATURAL 0 bar — no
  threshold tuning): the GBM on naive selection shows the classic
  overfit signature (IS +28.0% / OOS −29.3%) — **stacking on naive
  selection learns the IS era's reversion edge and dies OOS**. The
  Ridge filter on the pair is balanced (IS 16.6 / OOS 16.0) but ≤ the
  unfiltered champion. Verdict: stacking does not beat the
  self-adaptive utilities here; if used at all, Ridge-class only, and
  the IS/OOS disagreement is the tripwire.
- **V6 comb-of-combs** (average the two Part-6 finalists' blended
  signals per bar): FULL **+50.0% ca 6.14**, IS +19.2% (vs 16.1 for
  the better member — diversification ADDS return), OOS +24.5% ca
  2.77. Adding the naive comb as a third member HURTS (OOS dd
  20.7%) — comb-of-combs must combine only champions.
- **V7 vol-scaled crash stop** (2-pass fixed point: exit when unrealized
  PnL < −2σ×√10 of position value, the code's own trailing 20d vol,
  ≥ min_hp rows after entry): 81–139 pass-1 stops converge to 3–9 and
  the engine results are IDENTICAL to the base — on signal-driven combs
  the stops never bind (signals already exit first). On the naive
  comb the OOS drawdown is a sustained adverse trend, not a discrete
  crash — stops do not fix it. Honest no-op; do not build for this
  strategy.

### The meta-combs (round 2) and the champion

| config | FULL ret / ca | IS ret / ca | OOS ret / ca / dd |
|---|---|---|---|
| naive sum | −6.3% / −0.12 | +11.2% / 0.51 | −26.6% / −0.52 / 51.5% |
| P6_mc (Part 6) | +47.6% / 5.13 | +16.1% / 1.62 | +22.7% / 2.17 / 10.5% |
| V6 mean(pair, mc) | +50.0% / 6.14 | +19.2% / 1.48 | +24.5% / 2.77 / 8.9% |
| **V8c mean(pair+breadth, mc+breadth)** | **+46.1% / 7.55** | **+18.4% / 1.69** | **+24.8% / 3.76 / 6.6%** |
| V8a mean(pair_ewma, mc+breadth) | +44.8% / 6.41 | +16.5% / 1.48 | +25.4% / 3.48 / 7.3% |
| V8b mean(pair, mc, pair_ewma, pair_cons) | +50.0% / 4.63 | +16.8% / 1.05 | +28.5% / 3.45 / 8.3% |

Robustness: every meta-comb is OOS-positive at every split cut
(worst window frac 0.1: naive −15.9% vs V8a +6.7%, V6 +4.8%); V8a
OOS ca 3.48 / 5.36 / 5.43 at fracs 0.2/0.3/0.4; per-code OOS: V8a
6/10 wins vs P6_pair with only 2/10 negative codes.

### The full ladder (what "combining signals" is worth, empirically)

| step | FULL ret | OOS ret |
|---|---|---|
| naive equal sum of all families | −6.3% | −26.6% |
| + selection (ma_cross+crowdedness) | +47.6% | +22.7% |
| + self-adaptive stack (U1-U3) | +47.6% → same selection | +22.7% |
| + breadth finishing | +48.2% | +23.3% |
| + comb-of-combs (V8c) | +46.1% (ca 7.55) | +24.8% (dd 6.6%) |

The jump from naive is worth ~52pp of full-series return and ~50pp of
OOS return with dd cut 51.5% → 6.6% — achieved with ZERO tuned
parameters (every constant is a calendar/season/year convention, a
1-sigma band, the repo's own floors/gate bars/Kelly constants, or a
natural zero bar).

### Sources (online research behind Part 7)

- Breadth / capitulation: [AAII — Arms Index (TRIN) for Market Breadth](https://insights.aaii.com/p/using-the-arms-index-trin-for-market);
  [Market Internals: TICK, TRIN & A/D](https://journalplus.co/learn/glossary/market-internals);
  [Investopedia — Capitulation](https://www.investopedia.com/terms/c/capitulation.asp);
  [Schwab — Breadth Check](https://www.schwab.com/learn/story/breadth-check-strength-and-weakness-trend-tracker);
  [Alpha Architect — Pitfalls When Assessing Market-Timing Strategies](https://alphaarchitect.com/pitfalls-when-assessing-market-timing-strategies)
- Dynamic Kelly: [TradersPost — Kelly Criterion Position Sizing](https://blog.traderspost.io/article/kelly-criterion-position-sizing-automated-trading);
  [ScienceDirect — Sizing the risk: Kelly, VIX, and hybrid approaches](https://www.sciencedirect.com/science/article/pii/S0950705126010579);
  [Quanterlab — Fixed, Volatility-Targeted, and Kelly](https://quanterlab.com/articles/foundations-position-sizing)
- Stacking ensembles: [CFA Institute — Ensemble Learning in Investment](https://rpc.cfainstitute.org/research/foundation/2025/chapter-4-ensemble-learning-investment);
  [scikit-learn — Ensembles](https://scikit-learn.org/stable/modules/ensemble.html);
  [IBM — What is Gradient Boosting?](https://www.ibm.com/think/topics/gradient-boosting)

## Part 8 — analysis-signal mutual overlap rate (2026-11-17)

Full overlap matrices at three granularities
(`temp_scripts/sig_overlap_matrix.py`; CSVs `sig_overlap_family.csv`,
`sig_overlap_subtype.csv`, `sig_overlap_schemes.csv`). Metrics:
containment both ways |A∩B|/|A| and |A∩B|/|B|, Jaccard, per-side
Jaccard, ±3-row soft overlap. NOTE: same-day same-side events carry the
IDENTICAL forward return by construction (the asset's own dir_ave), so
"quality correlation" is trivially 1 — the diversification metric is
the overlap rate itself.

### Family level (the strategy's pickup view)

- Same-day Jaccard peaks at just **0.139** (mov_rsi×bollinger); the
  reversion trio sits at 0.08–0.14; ma_cross×macd 0.051; and
  **mov_rsi×macd / bollinger×macd are EXACTLY 0.000** (zero same-day
  co-firing in the whole study). All 28 pairs < 0.14 — at DAY
  granularity the families are near-independent.
- The ±3-row soft metric exposes the TEMPORAL co-location inside a
  thesis: every bollinger event has a mov_rsi event within 3 rows
  (soft 1.00), every momentum event has one (1.00), every macd event
  has a mov_rsi event within 3 rows (1.00 — though only 9% of mov_rsi
  events sit near a macd event; the dense-into-sparse direction is a
  density artifact). Interpretation: theses co-locate in TIME, families
  co-fire on the SAME DAY rarely — the cluster-confirmation study
  (Part 4) measured exactly this structure.
- Buy/sell sides differ: rf_break has no sells (sellJ 0.00 vs
  everything), and its buy overlap with the reversion trio (0.06-0.11)
  is what makes it a distinct capitulation source.

### Sub-type level (within family, 456 pairs)

- Only **9 of 456** sub-type pairs reach Jaccard ≥ 0.5, 64 sit in
  0.15..0.5, **383 are < 0.15** — the sub-type inventory is largely
  independent populations.
- The measured twins confirm the biz-skill flags precisely:
  **mom5_1pct × momshort_1pct Jaccard 0.82** ("momshort ≈ mom5"),
  rf window neighbours rf60/120_floor_deep 0.69 (containment 0.89 —
  the smaller window's events nearly contained), rf252/504_roof_deep
  0.69, rsi10_1pct × rsi14_1pct 0.41. The nested-widest-first carving
  holds (window neighbours overlap but never merge).
- Practical: a comb that weights families is implicitly weighting these
  sub populations once each — the twins (mom5/momshort, rf window
  neighbours) are the only double-counting inside a family, and the
  carve already assigns each day to its deepest claim.

### Comb trade overlap (executed decisions)

- P6_pair's trades are **74% contained** in the naive ALL8's (Jaccard
  0.24) — the finalists are strict SUBSELECTIONS of the naive trade
  set, not different traders.
- **P6_pair × P6_mc Jaccard 0.35** (containment 0.75/0.40): 65% of
  mc's trades are unique to mc — the two finalists trade substantially
  different days, which is WHY averaging them (Part 7's comb-of-combs)
  diversified and improved Calmar rather than just re-weighting the
  same trades.
- Rule of thumb for the trained-config refactor: check the trade-set
  Jaccard of any two candidate combs before combining them — combining
  combs whose trade sets overlap > ~60% adds exposure, not
  diversification (the naive third member in Part 7's V6 test hurt
  exactly because of this).

## Part 9 — the risk study (2026-11-17): beyond return

The REPO'S OWN risk pipeline (`strategy._risks.compute.compute_risk_seq`
— the function the RiskRunner upserts: exponential rolling-window loss
score over 1/30/90/365d windows, losing-month streak penalty, per-period
distribution signals, concentration, top drawdowns, the
LITTLE/LOW/MODERATE/ELEVATED/HIGH grade) run IN-MEMORY per comb per code
(no DB writes), plus pooled-path metrics (Sortino, Ulcer, CVaR5,
underwater time, drawdown duration, profit factor, streaks, turnover).
Script `temp_scripts/sig_risk_study.py`; CSV `sig_risk_results.csv`.
(2026-11-20: the ORACLE mode is a second STRUCTURAL LITTLE route in
`_risk_grade` — the perfect-foresight replay is the risk floor regardless
of score; its score + factor rows stay computed as diagnostics. The
former oracle MODERATE was entirely the losing-month streak's +1.0
crossing the LOW bound, with the gain-dominated asymmetry discounts
floored at 0 giving no offsetting credit.)

### The official risk score separates naive from everything else 8-12×

| comb | score mean/max (FULL) | grades FULL | score mean (OOS) | grades OOS |
|---|---|---|---|---|
| naive_sum | **206.2** / 379 | 9 HIGH, 1 ELEV | 206.8 | 8 HIGH, 1 ELEV, 1 MOD |
| P6_pair | 21.3 / 59.8 | 10 HIGH | 25.9 | 4 HIGH, 2 ELEV, **4 MODERATE** |
| P6_mc | 27.0 / 138 | 9 HIGH, 1 ELEV | 75.1 | 4 HIGH, 2 ELEV, 4 MOD |
| V6 pair+mc | 20.3 / 84.5 | 9 HIGH, 1 ELEV | 72.1 | 6 HIGH, 2 ELEV, 2 MOD |
| V8a | 18.2 / 76.6 | 9 HIGH, 1 ELEV | 41.0 | 6 HIGH, 2 ELEV, 2 MOD |
| **V8c** | **16.7** / 56.7 | 9 HIGH, 1 ELEV | 47.6 | 5 HIGH, 2 ELEV, 3 MOD |

The official grade scale is absolute and punishing (every comb grades
HIGH full-series) — the RELATIVE 12× reduction naive → V8c is the
finding. P6_pair is the most DEFENSIVE OOS profile (the only comb with
MODERATE codes — its regime gate keeps it out of the market, OOS
time-in-market 91.8% vs 99.7% for the rest), but pays with the longest
full-series underwater duration (1264 trading days, Ulcer 8.9%).

### Pooled-path risk metrics

| comb (FULL / OOS) | Sortino | Sharpe | Ulcer% | CVaR5% cap | UW% | DD dur | PF* | LStreak | TiM% |
|---|---|---|---|---|---|---|---|---|---|
| naive | −0.07 / −0.81 | −0.06 / −0.73 | 7.4 / 8.9 | 2.9 / 6.5 | 94 / 84 | 930 / 96 | 3.4 / 4.0 | 37 / 10 | 99.9 |
| P6_pair | 1.10 / 2.39 | 0.77 / 1.60 | 8.9 / 2.9 | 1.6 / 2.2 | 96 / 84 | 1264 / 99 | 0.56* / 1.4 | 52 / 13 | 96.9 / 91.8 |
| P6_mc | 1.57 / 2.15 | 1.03 / 1.41 | 3.3 / 3.5 | 1.4 / 2.2 | 93 / 83 | 946 / 99 | 1.95 / 1.83 | 21 / 14 | 99.8 |
| **V8c** | **1.61 / 2.61** | **1.07 / 1.70** | 3.5 / **2.25** | 1.4 / **1.93** | 94 / 84 | 1216 / 95 | 1.24 / 1.31 | 25 / 18 | 99.8 |

\* PF is computed on per-exit RETURN RATES (unweighted by position
size) — P6_pair's 0.56 full with a positive total is the trend-following
profile: many small-rate losses on big positions, few large-rate wins
(payoff 1.04, win rate 34.8%, skew +0.73). Compare combs, not absolutes.

Key findings beyond return:

1. **V8c dominates the OOS risk surface**: best Sortino 2.61, Sharpe
   1.70, Ulcer 2.25% (naive 8.85%), CVaR5 1.93% of peak capital (naive
   6.52%) — while holding the best full-series official score (16.7).
2. **The naive comb's pathology is EXPOSURE, not trades**: 99.9%
   time-in-market, 37-trade losing streak, 930-day underwater duration,
   NEGATIVE Sortino/Sharpe — despite win rate 65% and right-skew +1.45
   (its returns come from a few tail episodes; everything between
   bleeds). Its HIGH × 9-10 grades are structural.
3. **Fat tails are structural**: per-exit kurtosis 5.9-8.1 on every comb
   (episode-driven populations) — no comb fixes kurtosis; position
   sizing (U2/U3) is the only lever, and it shows up in Ulcer/CVaR, not
   kurtosis.
4. **Turnover/fees**: naive 171-211 SELLs/yr (fee drag 1.21% of capital
   full) vs combs 120-200 (0.4-1.6%) — the adaptive stack does not
   raise turnover; the breadth/EWMA variants add ~10-20%.
5. **Trainer recommendation**: `compute_risk_seq` is a pure in-memory
   function — the trained-config refactor should run it inside the
   Set-B evaluation and carry the official risk_score as a SECOND hard
   constraint (or the tiebreaker) beside the DD cap: the combs differ
   8-12× on it while Calmar alone barely separates them.

## Part 10 — the wide-universe validation (2026-11-17): 508 indices

The champion combs re-run on the FULL index universe (508 codes with
>=252 OHLC rows, 841k bars, 352k pickup events — median 1668 rows/code;
crowdedness covers 407 codes) — the genuine OUT-OF-UNIVERSE test, since
every earlier part tuned and ranked on the 10 study indices.
Script `temp_scripts/sig_wide_study.py`; CSVs `sig_wide_matrix.csv` /
`sig_wide_risk.csv` / `sig_wide_percode.csv`. Scale-safe algorithm
replacements REQUIRED at 50x the event pool (keep these forms when
extending further):
- U1 edge series via DAY DIFFERENCE ARRAYS (+quality at
  completion_date+1, −quality at event_date+window+1, prefix-summed
  per family) — exact, O(events + dates); the 10-code insort version
  goes quadratic.
- U2 quantile sizing via per-(family, code) bisected date lists (the
  per-event full-family scan is O(n²) at this scale).

### Results (FULL / IS / OOS ret; OOS ca / dd)

| comb | FULL | IS | OOS | OOS dd |
|---|---|---|---|---|
| naive_sum | +7.3% | +12.2% | **−13.8%** | 17.1% |
| **P6_pair** | **+18.0%** | +10.3% | **+9.8%** | 12.1% |
| P6_mc | +15.2% | +9.8% | +0.2% | 11.1% |
| V6 pair+mc | +19.1% | +13.4% | +4.7% | 11.9% |
| V8a | +21.2% | +14.5% | +6.6% | 12.5% |
| V8c | +20.7% | +14.3% | +6.5% | 12.2% |

Per-code OOS return distribution (508 codes — the decisive statistic):

| comb | median | q25 | q75 | % codes positive |
|---|---|---|---|---|
| naive_sum | **−8.88%** | −19.5% | −0.4% | 18.9% |
| **P6_pair** | **+4.27%** | −0.7% | +11.2% | **66.1%** |
| P6_mc | −0.70% | −8.0% | +4.2% | 40.7% |
| V6 | +1.45% | −3.1% | +7.5% | 56.5% |
| V8a | +2.66% | −1.5% | +9.2% | 61.6% |
| V8c | +2.75% | −1.5% | +9.1% | 62.6% |

Official risk (per-code score): naive OOS mean 203.7 / **median 276**;
P6_pair OOS **median 4.9** (43 LOW + 104 MODERATE + 3 LITTLE = 150/508
codes below HIGH; naive has 11); V8a/V8c OOS median ~8.

### What transferred and what did not

1. **The naive-vs-adaptive story transfers completely**: naive is
   OOS-negative (−13.8%; median per-code −8.9%; 81% of codes negative)
   and every adaptive comb is OOS-positive — now measured on 498 codes
   the tuning never saw.
2. **The champion RANKING shifts**: P6_pair (regime-gated
   ma_cross+macd) is the wide-universe champion on every statistic
   (OOS ret, per-code median, % positive codes, OOS risk median), while
   **P6_mc's 10-index edge does NOT transfer** (OOS +22.7% → +0.2%;
   per-code median −0.7%) — crowdedness's coverage (407/508 codes) and
   10-code selection luck. The meta-combs are the robust middle: all
   three OOS-positive with positive medians even without mc.
3. **Selection must be validated on the wide universe before it is
   shipped into a trained config**: the 10-index champion (mc) is not
   the wide champion (pair). The trained-config refactor should treat
   the wide-universe run as the acceptance gate for any comb param.
4. The wide universe is a harder risk test: champion OOS dd ~12% (vs
   6.6-10.5% on 10 codes) — pooled-capital drawdowns aggregate 508
   names.

### Runtime reference

508 codes x 1668 bars: fetch+cache 23s, lookups 26s, 6 combs x 3
segments engine matrix ~2.5 min, per-code OOS + risk (compute_risk_seq
x ~6k calls) ~5.5 min — 9 min total on one host, with the two
scale-safe algorithms above. Everything else from Parts 3-9 runs
unchanged.

## Part 11 — the zero-weight filter study (2026-11-17): when to set a family's weight to 0

The U1 weight zeroes a family when its trailing completed-event edge
crosses the bar. This part studies the filter itself: predictive power,
lag, flapping, and the bar/window/hysteresis/floor variants — all bars
are the repo's own constants (0 and the 0.25% buy gate), all windows
calendar conventions. Script `temp_scripts/sig_zero_weight_study.py`;
CSVs `sig_zero_diag.csv` / `sig_zero_variants.csv`. Engine matrix: the
P6_pair transform on the WIDE universe (508 codes), the Part-10
acceptance metrics.

### Diagnostics: the window decides whether zeroing predicts or lags

- **Year window (365d) = PREDICTIVE**: mov_rsi zeroed periods have
  P(next-91d edge < 0) = **0.88** vs 0.30 when active — the year-scale
  edge captures persistent regime breaks (7 episodes, mean 81d zeroed,
  1.9 transitions/yr — stable).
- **Short windows (63/91d) = CONTRARIAN**: mov_rsi P(bad | zeroed)
  0.23-0.24 vs 0.43-0.41 when active — INVERTED. A season-window
  zeroing fires AFTER the damage (the trailing mean has already taken
  the loss) and just before the family's performance mean-reverts;
  zeroing then removes exactly the recovery trades. macd/bollinger
  flap hardest at short windows (8.7-9.9 transitions/yr at w63).
- Families that essentially never zero: momentum, rebound, crowdedness
  (0 episodes at every window — their season edges never went negative);
  ma_cross/rf_break rarely (the gate bars rarely bind).

### Variant matrix (P6_pair transform, wide universe, OOS acceptance)

| variant | OOS ret / ca / dd | per-code median / pos | trades (full) |
|---|---|---|---|
| naive (no filter) | −13.8% / −0.81 / 17.1% | −8.9% / 18.9% | 59,955 |
| soft bar0 w31 | +10.3% / 0.81 / 12.7% | +4.2% / 65.9% | 33,657 |
| soft bar0 w91 | +9.8% / 0.81 / 12.1% | +4.3% / 66.1% | 26,885 |
| soft bar0 w365 | +9.7% / 0.82 / 11.8% | +4.2% / 67.5% | 32,256 |
| soft bar0.25% w91 | +9.0% / 0.80 / 11.3% | +3.8% / 67.9% | 8,808 |
| hard bar0 w91 | +9.0% / 0.75 / 12.1% | +3.1% / 62.2% | 28,072 |
| hard bar0.25% w91 | +9.0% / 0.80 / 11.3% | +3.8% / 67.9% | 8,812 |
| **hysteresis w91 (zero < 0, restore > 0.25%)** | **+10.4% / 0.86 / 12.1%** | **+4.8% / 70.9%** | **14,480** |
| floor-half w91 | +9.8% / 0.80 / 12.3% | +3.9% / 67.9% | 38,282 |
| starved-zero w91 | +9.8% / 0.81 / 12.1% | +4.3% / 66.1% | 26,856 |

### Conclusions — the zero-weight rule for the trained config

1. **Zero the family when its trailing edge < 0; restore it ONLY when
   the edge recovers above the repo's +0.25% buy gate** — hysteresis
   beats every alternative on all three acceptance metrics (OOS calmar
   0.86, per-code median +4.8%, 70.9% of codes positive) at HALF the
   turnover of plain soft-zeroing. The mechanism: hysteresis suppresses
   exactly the flapping that the diagnostics show at short windows
   (8-10 transitions/yr) without locking a family out after a transient
   dip.
2. **Hard (binary) gates lose to soft weight decay** (hard_bar0 pos
   62.2% vs soft 66.1%) — a family near its bar should fade, not
   switch.
3. **Raising the bar to 0.25% cuts trades ~3x at equal return** —
   higher per-trade efficiency but lower OOS return (concentration into
   fewer families); ship it only as a turnover throttle, not an edge
   improvement.
4. **Window: 91-365 all near-neutral for the engine** (the pair's own
   regime gate does the heavy lifting), but the DIAGNOSTIC says the
   year window is the only one whose zero-state PREDICTS the next
   window's failure (0.88 vs 0.30); short windows are contrarian. If
   the zero filter is a standalone decision (not inside a gated comb),
   use the year window; inside a regime-gated comb, the season window
   plus hysteresis is fine.
5. **Floor-half (zeroed families trade at half weight) ≈ soft zero** —
   keeping a half-line open neither helps nor hurts; starved-zero
   (families with < 5 completed events start at 0) is ≈ neutral because
   by the time a comb trades, most families have enough history.
6. Every variant beats the naive sum by ~24pp OOS — the zero filter's
   EXISTENCE matters far more than its exact form; hysteresis is the
   best measured form of it.

### Re-study on the repo's conventional windows (20/60/252 TRADING ROWS)

The Part-11 windows were calendar conventions (31/63/91/182/365 days);
re-run on the repo's own trading-row windows (the 255→252 standard
year). Script `sig_zero_weight_study2.py`; CSVs `sig_zero2_diag.csv` /
`sig_zero2_variants.csv`. The edge series and sizing windows are now
union-calendar ROWS (the scale-safe difference-array form unchanged).

Diagnostics:
- **w=20: the zero filter NEVER fires** (0 episodes on every family —
  with FLOOR=5 a 20-row window rarely assembles a measurable edge) →
  w20 degenerates to near-equal weights; OOS per-code positivity 61.6%
  (worst window). A 20-row window is NOT a valid zero-filter window.
- **w=60: fires often and CONTRARIAN** (mov_rsi 28 episodes, macd 32,
  8-9 transitions/yr; P(bad|zero) 0.21-0.31 vs P(bad|active) 0.47-0.61
  for mov_rsi/bollinger) — zeroed before recoveries, exactly the
  whipsaw hysteresis was built for.
- **w=252: predictive for the persistent families** (mov_rsi
  P(bad|zero)=0.83 vs 0.34 active; stable 3.4 trans/yr) — the standard
  year window is the only conventional one whose zero-state predicts
  the next period. macd is INVERTED at every window (0.22-0.52 vs
  0.42-0.48) — its zeroing is contrarian; per-family zero-state
  diagnostics should gate the filter, not a blanket rule.

Variant matrix (P6_pair, wide universe):

| variant | OOS ret / ca / dd | per-code median / pos | trades |
|---|---|---|---|
| soft bar0 w20 | +9.3% / 0.74 / 12.6% | +2.9% / 61.6% | 41,088 |
| soft bar0 w60 | +10.0% / 0.81 / 12.4% | +4.5% / 67.5% | 19,924 |
| **soft bar0 w252** | **+10.1% / 0.85 / 12.0%** | **+4.8% / 71.5%** | 27,888 |
| **soft bar0.25% w252** | **+10.2% / 0.86 / 11.9%** | +4.8% / **71.9%** | **20,008** |
| hard bar0 w252 | +9.2% / 0.79 / 11.6% | +3.4% / 68.9% | 29,255 |
| hyst w60 | +7.3% / 0.73 / **9.9%** | +3.5% / 63.4% | 19,638 |
| hyst w252 | +9.4% / 0.82 / 11.5% | +3.7% / 68.3% | 25,977 |
| floor-half w252 | +10.6% / 0.81 / 13.1% | +4.1% / 64.4% | 39,050 |
| starved-zero w252 | +10.1% / 0.85 / 12.0% | +4.8% / 71.5% | 27,859 |
| naive | −13.8% / −0.81 / 17.1% | −8.9% / 18.9% | 59,955 |

U1-stack re-check (the Part-6 stack re-based): pair_U1_w252 OOS +10.1%
ca 0.85 on **3,663 trades** (w20: +9.3% on 8,900 — the year window cuts
pair turnover 59% at equal-or-better return); mc_U1 OOS +0.3-0.8% at
EVERY window — mc's 10-index edge does not transfer at any window
(consistent with Part 10).

Conventional-window conclusions (supersede the Part-11 calendar
conclusions where they differ):

1. **Window = 252 trading rows** (the standard year) — the only
   conventional window that is both engine-neutral-to-positive AND
   diagnostic-predictive; w20 is structurally inert, w60 flaps and is
   contrarian.
2. **Hysteresis matters only at flappy windows** (its w60 variant is
   the most defensive — dd 9.9% — but costs return; at w252 there is
   little flapping left to suppress and the plain soft bar ≥ hyst).
3. **Best balanced shipped form: soft bar-0.25% at w252** (OOS +10.2%,
   ca 0.86, 71.9% of codes positive, turnover −28%) — with the caveat
   that the 0.25% bar is a turnover throttle; plain bar-0 at w252 is
   the max-per-code-median form (+4.8%).
4. Keep the per-family zero-state diagnostic next to the config: a
   family whose zeroing measures contrarian (macd) should be excluded
   from the zero filter.

## Part 12 — mean/variance self-adaptive weights + filter (2026-11-17)

The Part-11 filter used the trailing edge MEAN only. This part makes
weights and the zero filter adapt to BOTH moments — the t-statistic
t = μ·√n/σ over the conventional 252-row completed-event window
(variance via a second day-difference array of q²), per-event Sharpe
μ/σ, t-hysteresis (deactivate t<0, restore t>1 — the repo's pooled t≥1
leg as the gate), and streaming EWMA moments (halflife 63 rows,
gap-decayed Welford). Script `temp_scripts/sig_moments_study.py`; CSVs
`sig_moments_diag.csv` / `sig_moments_results.csv`. Engine matrix:
P6_pair transform on the wide universe.

| variant | FULL ret / ca / tr | IS ret / ca | OOS ret / ca / dd | per-code med / pos |
|---|---|---|---|---|
| naive | +7.3% / 0.30 / 60.0k | +12.2% / 0.68 | −13.8% / −0.81 / 17.1% | −8.9% / 18.9% |
| mean_w252 | +20.4% / 0.99 / 27.9k | +13.0% / 0.74 | +10.1% / 0.85 / 12.0% | +4.8% / 71.5% |
| mean_bar25_w252 | +20.4% / 0.99 / 20.0k | +13.4% / 0.77 | +10.2% / 0.86 / 11.9% | +4.8% / 71.9% |
| **tstat_w252** | **+20.7% / 0.99 / 26.9k** | +13.6% / 0.76 | +10.1% / 0.85 / 11.9% | **+4.9% / 72.2%** |
| tstat_bar1_w252 | +20.9% / 0.99 / 26.1k | **+13.7% / 0.77** | +10.1% / 0.85 / 11.9% | +4.9% / 71.9% |
| sharpe_w252 | +20.5% / 0.99 / 27.9k | +13.2% / 0.74 | +10.1% / 0.85 / 12.0% | +4.7% / 71.5% |
| t_hyst_w252 | +17.6% / 0.96 / 29.2k | +10.7% / 0.67 | +9.2% / 0.79 / 11.5% | +3.4% / 68.9% |
| ewma_sharpe_h63 | +9.5% / 0.96 / 19.9k | +3.6% / 0.49 | +7.7% / 0.84 / **9.2%** | +3.8% / 68.5% |
| ewma_mu_h63 | ≈ ewma_sharpe | ≈ | ≈ | ≈ |
| mc_mean / mc_tstat_w252 | +17.9/+18.9% | +14.5/+15.2% | +0.3/+0.5% | −0.2% / ~45% |

Findings:

1. **t-stat weights are the best balanced shipped form** — the
   variance term helps at the margins (per-code median +4.9% vs +4.8%,
   positivity 72.2% vs 71.5%, IS +13.6% vs +13.0%, 1k fewer trades)
   and one statistic implements BOTH the weight and the zero filter
   (t ≤ 0 → weight 0). tstat_bar1 (only MORE significant than the
   repo's pooled floor earns weight) is the best IS variant with the
   same OOS profile.
2. **Binary hysteresis on t loses to the graded t fade** (OOS +9.2% vs
   +10.1%) — significance-weighted fading is better than switching.
3. **EWMA moments (halflife 63 rows) are the DEFENSIVE variant**: they
   trade the IS era away (IS +3.6%) for the best OOS drawdown of any
   weight variant (9.2% vs 11.9%) at OOS Calmar parity (0.84). The
   fast/slow adaptation trade-off from Part 7's V3 confirmed at wide
   scale. sharpe_w252 ≈ mean_w252 (per-event σ barely reorders the
   families beyond what the window already does).
4. **The t-filter diagnostics at w252**: mov_rsi stays predictive
   (P(bad|t≤0)=0.83 vs 0.34), macd stays INVERTED (0.22 vs 0.42) —
   consistent with Part 11; per-family zero-state gating remains the
   standing caveat. Flapping is modest (3.2-3.6 transitions/yr).
5. **The snapshots show the adaptation working**: mov_rsi t +2.6
   (2022-04) → +15.7 (2024-08) → −11.5 (2026-11); momentum +30.8 →
   +33.9 → +32.7 (always significant); crowdedness +33-43 throughout —
   the t-stat swings far harder than the mean (significance, not
   level), which is exactly why noisy families fade.
6. **mc is moments-invariant**: t-stat does not rescue it (OOS +0.5% vs
   +0.3%) — its failure is selection (Part 10), not weighting.

Recommendation for the trained config: **w_fam ∝ max(t_fam, 0) at the
252-row window** (tstat_w252), with the 0.25% bar as the turnover
throttle where needed, the EWMA-halflife-63 form as the defensive
alt when drawdown matters more than IS balance, and the per-family
zero-state diagnostic (macd inverted) kept beside the config.

## Part 13 — the SHIPPED implementation (2026-11-17)

Parts 3-12 are now PRODUCTION code (UI-verified the same day):

- **`strategy/factors_and_algos/_comb/`** — the segregated comb package:
  `config.py` (pydantic `CombParams` + `DEFAULT_COMB` = the champion:
  gate120 + tstat@252 + U2(365d) + U3 + U4, breadth off; tolerant
  `coerce_comb`; `resolve_comb` = the ONE precedence point code < DB
  row < `--comb-json`), `data_definitions/` (SignalEvent / WeightTable /
  GuardState), `events.py` (extraction + dir_ave quality + union
  calendar), `edge.py` (difference-array moments + EWMA streams, mode
  dispatch equal|mean|mean_bar|tstat|tstat_bar1|ewma),
  `transforms.py` (RegimeGate BUY-only thesis sets / QuantileSizing /
  VolStateScaling / BreadthFinisher), `guard.py` (EquityGuard 2-pass
  state), `pipeline.py` (the ONLY orchestrator; stage order documented).
  Import rules: collector imports ONLY the facade; guard/pipeline never
  import the engine; config sourcing stays in portfolio/__main__.
- **Collector seam** (`algo_signal_collector.py`): `_blend_signals`
  delegates to CombPipeline when `params["comb"]` is enabled (bp stash
  from `hist_confidence`; `algo_w_<fam>` per-bar weight columns;
  re-entry hygiene drops stale `algo_conf_*`/`algo_w_*` for the FT
  stress re-run); `run_backtest` drives the U4 2-pass via the in-memory
  `_comb_guard` params key and reads `conf_threshold` from params;
  `build_signal_reason` uses per-bar `algo_w_` weights (UI `__MIX__`
  shape unchanged, 103 distinct weight pairs observed on 000001).
- **`--comb-json`** CLI arg on `python -m strategy.singleton_trading`
  (validated at startup; `{"enabled": false}` restores the equal blend).
  Comb is DEFAULT ON for all mixed runs.
- **Trainer (Part 9 shipped)**: `_optm_engine/risk_score.py`
  (`official_risk_score`, in-memory `compute_risk_seq`) wired into
  `evaluate_set_b`; `_preference` = (rank, loss, risk_score);
  `persist.upsert_best_params` stamps `params_version: 2`. Verified:
  1440/1440 Set-B trials carry risk_score; winner logs
  `official_risk=1.3622`.
- **UI**: `TrainConfigsDialog.fmtVal` renders nested params as JSON;
  `algo_configs.sql` params comment documents the comb block.
- **Port-fidelity evidence** (`temp_scripts/comb_port_check.py` +
  `comb_ui_reference.py` + `comb_db_compare.py` + `comb_reason_check.py`
  + `comb_train_check.py`): study-harness vs production A/B identical
  except the early-history mean-known fallback scope (study spans the
  8-family census, production the selected families — 2-3 rows per
  code, Feb-Mar 2020 only, ≤0.1pp return impact); U4 guarded dates
  795/795 overlap; the UI-driven run's 178 decisions are BIT-EXACT vs
  the reference; single-code 000001 champion run = 79B/99S, buy cost
  335.93, pnl/capital +11.23%.
- **Deviation discovered**: the study harness SQL predates the reject
  tier — production correctly drops negative-confidence rows
  (`confidence >= 0`); 54 macd reject rows on 000001 now exist. Any
  future study re-run must filter them or it will diverge from
  production.
- **cudf note**: the strategy fetch frames' OBJECT python-date columns
  (pre-existing `rows_to_df` contract) keep this pipeline CPU-fallback
  heavy; the comb adds only small classes (`ewm().std()` unsupported →
  CPU; du `drop_duplicates`/`merge` slow paths) while REDUCING total
  fallback count vs the equal blend. NEVER build lookup frames from
  python-date lists (cudf auto-converts ctor datetimes to `[s]` and the
  merge against the object column raises) — build them from the big
  frame's own (code, date) columns.

## Part 14 — the Set C anti-collapse funnel + mixed Set B trim (2026-11-17, UI-verified)

The first mixed training (run 18, macd+mov_rsi on 000001) exposed two
trainer defects, both fixed and re-verified from the UI the same day:

1. **IS-Calmar top-K collapse** — plain top-K filled every slot with
   near-identical gate-OFF cells (run 18: cells 66-85 were all
   equal/ewma + gate-off + vol-on; the thr 2.5/5.0 cells measured
   IDENTICALLY — 100/100 same trades), so the regime-gated thesis —
   the study's strongest measured comb form — never reached the OOS
   stage that is supposed to choose between theses. Winner degenerated
   to a near-naive cell (OOS ret −9.4%, official risk 192).
   **Fix (`trainer.optimize_set_c`)**: STRUCTURAL DEDUPE (one variant
   per weight-mode × gate × vol-state; thr variants collapse, ties
   prefer thr 5.0) → 90 cells become 30 variants; then GATE-DIVERSE
   TOP-K (the best variant of EACH gate family off/120/255 takes a
   slot first, breach-ranked leaders skipped, remainder by global
   rank). IS prunes WITHIN a thesis; the OOS Set-B stage chooses
   BETWEEN theses — exactly the Parts 3/5 warning made structural.
2. **Mixed Set-B grid waste** — `buy/sell_exec_delay` are NO-OPs on
   the collector path (only `AlgoBase.run_backtest` shifts per-family
   signals), so 280 of 288 grid points were duplicates. **Fix
   (`space.set_b_grid(mixed=True)`)**: the mixed grid is the
   `min_holding_period` axis only (8 points); persisted Set-B keys
   simply lack the delay keys — the loader's 0/0 defaults reproduce
   the graded behavior.

Measured after the fix (000001, ft 10, fee 0.002, runs 21/22 + UI Run
Strategy; trainer wall time 5.5 min for 2 families / 11 min for 10 —
was 33+ min):

| portfolio | naive equal blend | trained (funnel fix) |
|---|---|---|
| ma_cross+macd | +13.62% (242 dec, cap 713) | **+15.40%** (163 dec, cap 353; winner mean_bar/gate120/thr10/hp7) |
| all-10 families | +17.88% (456 dec, cap 928) | **+27.28%** (250 dec, cap 277; winner equal/gate120/vol/U2+U4/thr5/hp13) |

Both trainings picked a GATE-120 winner with every gate-off candidate
grading negative OOS — the funnel is what lets the OOS stage see the
gated thesis at all. UI basis: trained all-10 +26.36% vs naive +16.83%
on the same page. The trained row is the complex nested comb JSON
(`params.comb` + `config_source` provenance on the run identity,
`params_version: 3`).

Operational notes: the auto-run after training can fail with an empty
HTTP 500 when GPU VRAM is exhausted (the strategy pre-check needs ≥16
GiB free; the resident `server_cluster.llm` host holding ~30 GiB is
the usual holder — `POST /v1/models/offload-all-to-disk` on 8767 frees
it; the host has no RAM route, so the next request cold-loads);
re-fetch the exact run URL or click Run Strategy again. A hard-killed
training leaves its `training_runs` row 'running' — flip it to
'failed' by hand (one-time temp script).

## Part 15 — the ad hoc action module (2026-11-18): self-proposed trim

The strategy's SELF-PROPOSED actions — buy/sell the singleton strategy
proposes itself on bars where NO family signal fired (user-directed;
first action = the position-aware, profit-aware TRIM). Production code
in `strategy/factors_and_algos/_comb/adhoc.py` +
`data_definitions/trim_action.py` (`TrimAction`), config group
`CombParams.adhoc_actions` (`AdhocActionsCfg`), collector seam =
`AlgoSignalCollector.run_backtest` → `_apply_adhoc_actions`; UI reason
prefix `__ADHOC__<json>__<human>` parsed by `data_viz` `mixReason.ts`.

Semantics (defaults; every constant a config field):

- Position unit: lots = total_qty/100 (one full-confidence BUY);
  "multiple buys" ⇔ lots > 1. Per-code book.
- Profit state (causal, pass-A daily rows): pnl_ratio = total_pnl /
  capital_deployed (realized + unrealized MTM).
- Profit-aware cap: pnl_ratio < 0.05 (loss OR little gain) → 1.0 lot;
  ≥ 0.05 (healthy) → 2.0 lots.
- Trigger (small rise once stable, all trailing): 0 < r5 ≤ +3%
  (K=5 window) AND close ≥ SMA5 AND vol5 ≤ its own 60-row median.
- Trim: sells min((lots−cap)/lots, 50%) as an injected negative
  `signal_confidence` (partial SELL — engine sells conf/100 of the
  book); conf must clear the blend conf_threshold (natural
  dead-band); cooldown 5 rows; family bars never overridden (zero-signal
  bars only); engine min_holding_period still gates.
- 2-pass protocol: pass A = engine on the final blended+tuned frame
  (stub reasons) → per-code daily rows → SHADOW walk (shadow
  qty/pnl updated per planned trim — consecutive trims size against
  the already-trimmed book) → inject → final engine run (wrapped
  reason fn renders the `__ADHOC__` payload).
- Approximation (documented): the shadow models only the trims'
  effect; family BUY/SELL decisions are identical between the passes
  (a SELL-only injection never changes buys) — family sells sell a
  fraction of a slightly different absolute qty in the final pass.
  Same genre as the equity guard's 2-pass.
- FT interaction: trim bars carry ft_stressed_conf 0/0 (the stressed
  re-blend has no family signal on those bars — annotation only,
  baseline decisions unchanged).

Design grounding: the Part 2/3 position-STATE overlay failed because
its buy encouragement added exposure in falling markets; this module
never buys and scales the cap by STRATEGY PERFORMANCE (the U4 lesson —
sell into strength only). SELL-only-into-strength ≈ scale-out
discipline; the loss-state low cap is the anti-martingale convention.

Standing cautions:

1. Default ON for mixed Run Strategy runs (user direction); the
   trainer's Set C grid pins `adhoc_actions.enabled=False` — the
   training landscape stays frozen at the Part 10-14 stack until the
   module beats the no-overlay OOS Calmar bar (Part 2 D). Re-enable
   in the grid only after that study.
2. The module is NOT yet OOS-validated (no Part-3-style engine matrix
   has measured it) — treat any regime where it underperforms as a
   candidate for tuning the cap tiers via `--comb-json`, not for
   removing the guards (dead-band/cooldown/min_hp are the Part 2 D
   churn guards).
3. Disable per run: `--comb-json '{"adhoc_actions": {"enabled":
   false}}'`; per config: the `adhoc_actions` group in the
   algo_configs row (resolve_comb precedence code < DB < CLI).
4. UI-verified 2026-11-18 (Run Strategy, 000001 index, all-10 mixed,
   ft10, seq 17972): 124 buys UNCHANGED, sells 126→127 — the one new
   row is the trim (SELL 2020-05-19, qty 27.47 of 127.47 units =
   1.275 lots, cap 1.0 at pnl +1.9% < the 5% bar → LOW tier, r5
   +0.24%, sell frac = overshoot = 21.5%, realized +0.41 — sold into
   the rise, position lands at exactly 100 units = the cap). Total
   return on that single-code path +26.36% → +24.49% (the trim's
   compounding cost — the honest price of the overlay; judge it on
   the OOS Calmar bar above, not this one path). The run's stored
   `params.comb.adhoc_actions` carries the full group; the
   `__ADHOC__` reason renders via the extended `mixReason.ts` parser
   (DecisionTable's no-mix fallbacks now show the parsed human tail,
   not the raw prefix).

## Part 16 — the REJECT-tier offset check + refactor (2026-11-18)

The user question: can a NO-ACTION rejection signal (the analysis
tier's negative-confidence rows, engines/reject.py) have a NEGATIVE
effect by CANCELLING other families' positive signals — and is that
offsetting optimized in the training model? Studies
`temp_scripts/reject_census_singleton.py` +
`reject_offset_study.py` + `reject_transfer_robust.py`; per-event CSV
`reject_offset_results.csv`; functional checks
`reject_refactor_check.py`.

### The check answers (verified in code + live DB)

1. **Today rejects CANNOT cancel anything**: the ONE guard
   `confidence >= 0` at `analysis_source.fetch_signal_data` drops them
   before any blend — binary, mixed, comb and trainer all flow through
   that fetch. Netting only happens among picked-up positive-side
   events.
2. **The guard was load-bearing and fragile**: `apply_signals` signed
   by ACTION alone — a leaked "no-buy" reject would have replayed as a
   full-size BUY (sign semantics live in the confidence SIGN). Fixed:
   the replay mask `(is_buy|is_sell) & hist_confidence.fillna(-1) >= 0`
   (sign-safety, defense in depth; bit-identical while the guard
   holds — checked PASS on real frames).
3. **The offsetting was NOT trained** (no cancel param anywhere in
   Set A/B/C) — because no cancel semantics existed.
4. **The tier is in soft-launch**: live census 0 rows (the −2.0%
   high-confidence bar + the 20-row birth probation; negative cells
   only started recording 2026-11-16). S1 projection from
   history_signal_performance: ~6.7k cells clear the −2.0% bar
   index-scope (164 on the 10 study codes) and age out of probation ≈
   week of 2026-12-31 — mass: mov_rsi sell 3117 / bollinger sell 1207
   / rf_break buy 993 / mov_rsi buy 784 / bollinger buy 423 / macd
   168. The question goes LIVE then.

### The transfer study (would cross-family offsets help or hurt?)

Historical per-bar reject state is NOT reconstructible (negative
cells emitted nothing before 2026-11-16), so the measurable necessary
condition: does one family's negative trailing side-state (t ≤ 0 over
its own completed events, w252, per-code) transfer to OTHER families'
same-side events? 7,349 events, 10 indices:

- **BUYS get BETTER under exposure**: 0 negative others +1.89%@68.1%
  → ≥2 others +2.90%@71.5%; era-stable (early +1.20→+1.57%, late
  +2.30→+5.26%@81.5%). A per-code reversion washout is the
  capitulation context where complementary families' buys do BEST —
  a cross-family reject veto would cancel exactly the best buys. The
  user's suspected negative effect is REAL.
- **Sells flat** (no relation either way). **Own-family control**:
  t_own≤0 buys +1.995% ≈ t_own>0 +1.843% — even family-local per-bar
  suppression keyed on the winners' trailing state shows no
  event-level edge (the family-level tstat WEIGHT is the form that
  works — pooled, Part 12).
- Pooled-across-codes state (R2/R3): mostly no exposure; the one
  family with mass (bollinger's whole-family bad era, n=58) reads
  worse — family-WIDE bad eras ≠ per-code washouts; reject rows are
  per-cell (per-code) evidence, the per-code reading is the relevant
  one.

### The shipped design (measured-grounded)

- **Cross-family reject offsets are STRUCTURALLY EXCLUDED** — not a
  mode, not a config field, not a grid axis. Never re-add without new
  measurements contradicting the transfer study.
- **Family-local same-side self-suppression** is the only legal
  semantics: `_comb/reject.py` `RejectOffset` (pipeline stage 0,
  pre-gate, after the EventDataset build — the edge statistics learn
  from the UNSUPPRESSED population, so weight-fading and rejection
  stay independent). Config group `CombParams.reject`
  (`RejectCfg.enabled`, DEFAULT OFF — the adhoc precedent: dormant
  seam while unmeasured). A BUY reject zeroes the family's own
  positive `sig_` that bar; the opposite side and other families are
  untouched; nothing is ever invented.
- **The fetch CARRIES rejects as evidence**: a second DISTINCT-ON
  LEFT JOIN (`rej_action` / `rej_confidence` columns) — the positive
  pickup join untouched (bit-identical `hist_*`), the replay
  sign-safe. The collector stashes them per family (only when
  `reject.enabled` — zero default-path overhead) into
  `CombPipeline.blend(rej_stash=...)`.
- **The trainer optimizes the offsetting exactly when there is
  evidence**: `set_c_comb_grid(has_reject_rows=...)` — the trainer
  computes availability from the fetched frames
  (`NestedTrainer._reject_evidence_present`); with rows present every
  cell gains a reject-ON twin (90→180 cells; the structural-dedupe
  key gains the reject flag) and a reject-ON winner must beat its
  reject-OFF twin through the SAME preference/DD-cap/OOS funnel (the
  Part 2 D acceptance bar, structural). With no rows (today) the grid
  is UNCHANGED.
- Verified: `reject_refactor_check.py` A-D all PASS (bit-identity,
  sign-safety, offset semantics, end-to-end blend). UI-verified the
  same day (000001, all-10 mixed, ft10): force re-run through the
  strategist reproduced the stored run EXACTLY (+26.19%, 120B/124S,
  P&L +66.76, cost 245.59 — behavior-neutral default path); UI Train
  Model run 25 (started after the edit) logged the new `rej=off`
  cell axis on the UNCHANGED 90-cell grid with every cell calmar
  identical to the pre-edit run 24 (winner trial#55 both), and the
  trained row persists `comb.reject = {"enabled": false}`.

### Standing cautions

1. **Re-validate when real rows flow (~2026-12-31)**: the transfer
   study is a necessary-condition proxy (winners' trailing state, not
   failed cells' per-bar rejects — a different, unmeasurable-today
   population). Once cells age out, re-run the engine matrix for
   `reject.enabled` on/off before trusting any trained reject-ON
   winner; watch `n_trades` for population collapse.
2. Keep the SQL guard AND the apply mask together — the invariant is
   "a reject is never replayed" enforced twice (fetch + apply).
3. Binary mode has NO reject behavior (comb-stage feature, like
   vol_state/guard) — a single family's rejects cannot affect its own
   binary replay.
4. Study harnesses MUST filter `confidence >= 0` on positive pickups
   (the Part 13 deviation note, now doubled by the reject mirror
   join).

## Part 17 — the NO-ACTION overlay mirror (2026-11-18)

The day-level sibling of Part 16, shipped the same day (user-directed
"ensure the no action can get used in singleton strategy"): the
NO-ACTION overlay marks (`analysis_signals.no_action_signals` —
"do NOT take this action at this price" ON FIRED POSITIVE DAYS,
`engines/no_action`, the sibling skill `signals-no-action`) joined the
strategy through the SAME five seams, verbatim:

- **Fetch** (`analysis_source.py`): a THIRD own-DISTINCT-ON LEFT
  JOIN (`na_action` / `na_confidence` from `no_action_signals`; no
  portfolio axis, negative-bp by CHECK). The positive pickup and the
  reject mirror are untouched — bit-identical.
- **Offset** (`_comb/no_action.py`): `NoActionOffset` — a mark on
  (code, date, family, side) zeroes the family's OWN same-side
  `sig_<family>` that bar. The semantic difference from a reject: a
  mark BY CONSTRUCTION sits on a FIRED day, so the suppression
  cancels the marked fired event itself — exactly the tier's claim
  (the calibrated boll_squeeze_breakdown: marked fired buys −0.27%
  vs kept +2.24% aligned blend, monotone in the squeeze cut).
- **Config**: `CombParams.no_action` (`NoActionCfg.enabled`, DEFAULT
  OFF — the dormant-seam precedent), tolerance via `coerce_comb`,
  `resolve_comb` precedence unchanged.
- **Pipeline**: stage (0b), immediately after `RejectOffset` —
  pre-blend pre-gate, AFTER the EventDataset build (edge stats learn
  from the unsuppressed population). The two offsets are independent
  and idempotent (both zero the same side).
- **Trainer**: `set_c_comb_grid(has_reject_rows=...,
  has_no_action_rows=...)` — nested rej×na twins (both evidences
  present ⇒ 90→360 cells); `_no_action_evidence_present` gates on
  non-null `na_action` in the fetched frames; `_cell_group` and the
  progress log carry the `na=` flag. An ON winner must beat its OFF
  twin through the same DD-cap/OOS/official-risk funnel.

Standing cautions (inheriting Part 16's, plus the tier's own):

1. **Cross-family no-action offsets are structurally absent** — the
   Part-16 transfer finding applies verbatim (cross-family vetoes
   cancel the best buys), and the tier is family-local by design.
2. Binary mode has NO no-action behavior (comb-stage feature).
3. The mark population was ONE calibrated rule (boll_squeeze_breakdown
   on bollinger, ~5% of that family's fired days) until 2026-11-27,
   when the per-family noise study grew the active set to ELEVEN rules
   over EIGHT families (3,715 marks, every family < 2.3% of its fired
   days — skill signals-no-action). Re-run the engine matrix when the
   tier's active set grows (`NO_ACTION_ACTIVE_RULES`) before trusting
   trained na-ON winners on new rules; watch `n_trades` for
   population collapse. THE CONSUMPTION LOG LINE (2026-11-27):
   `NoActionOffset.apply` logs one line per blend pass —
   `[comb] no-action suppression (marked fired days zeroed):
   <family>:<side> <n>, …` — the run-log face of "no signals on the
   marked days" (first UI verification, 000015 · the 11-family
   portfolio: `macd:buy 1, macd:sell 4, crowdedness:buy 19, …`; the
   marked families' contributions on their own marked dates went 9 ->
   0). Config facts verified the same day: the mixed DEFAULT_COMB has
   no-action ON; a trained row can turn it OFF per code (000001's
   2026-11-18 row does); the 2026-11-27 trainings of the 11-family
   portfolio on the 10 study indices all selected na-ON winners that
   the TRAIN GATE then rejected in favour of the default (no config
   written) — retrain after the marks exist.
4. The lowest-sub_type-wins DISTINCT tiebreak applies to the na
   mirror like the other two joins — a mark keyed at a losing
   sub_type still suppresses that (code, date, side) family cell
   (the day-level context claim covers the family's same-side event).
5. Study harnesses reusing the fetch now carry `na_*` columns —
   positive-pickup filters are unaffected (the marks never touch
   `hist_*`).

**2026-11-18 same-day update (user-directed "set model config to
adapt the no action")**: `DEFAULT_COMB` now carries
`no_action=NoActionCfg(enabled=True)` — the STANDING mixed strategy
suppresses marked fired events out of the box; the `NoActionCfg`
schema default stays OFF (stale/coerce fallbacks and the trainer's
own cell constructors unchanged), and a trained algo_configs row
still overrides group-wise via `resolve_comb` precedence
(code < DB < CLI). First UI verification (training run 30,
000991 · bollinger+macd): the fetched frames carried marks
(6 `boll_squeeze_breakdown` rows) so the Set C grid grew 90→180
with `na=on` twins (`rej=off` constant — the reject tier is still
empty); the na-OFF twin won through the same DD-cap/OOS funnel and
the trained row (`params_version` 4) persists
`comb.no_action {enabled: false}` — the axis works (explored +
persisted); the verdict is per-population, and the spawned run-once
(seq 18055, `config_source` = the trained row) plus the
TrainConfigsDialog rendering verified the full chain.

## Part 18 — the signal-amplification path, measured (2026-11-19): shipped no-op on the study scope, the strength sweep, and the verdicts

(REMOVED 2026-12-09, user-directed: the whole signal-amplification
feature — the analysis tier package + tables, the page, the comb stage
3b, and the oracle replay's separate ConfidenceAmplifier — is gone.
This part stays as the measurement record for why the stage was a
dormant no-op at shipped configs; do not re-introduce it without a new
study that beats the no-op verdict.)

The SIGNAL AMPLIFICATION tier (built 2026-11-18,
`analysis/analysis_signals/signal_amplification/` — the close-only
families' OHLCV-anatomy strengthener: flush_washout / gap_reclaim /
breakout_confirm / spike_blowoff / exhaustion_gap AMPLIFY, dry_rebound
DISCOUNTS; `amplify_bp = base_bp × (1 + 0.5·min(depth, 2))` capped
±600bp; the AMP_BINDINGS matrix binds 9 families; evidence per
(code, family, amplifier) on the rules rows, n ≥ 3 + delta sign =
`is_valid`) enters the strategy as comb stage 3b
(`_comb/amplifier.py`): the fetch carries the per-(code, date) Σ
amplify_bp per side (`amp_bp_buy` / `amp_bp_sell` — a dedicated
JSONB-lateral mirror, bit-identical positive pickup), the collector
stashes it when `comb.amplifier.enabled` (DEFAULT ON, schema v4,
`resolve_comb` precedence), and the transform scales the family's OWN
signed sig by `1 + clamp(Σbp/2000, [×0.5, ×1.5])` (the U3 band
convention) before the weighted blend — per-event evidence sizing,
family-local both sides, never weights, never dates. The engine
converts confidence to size (BUY qty = conf; SELL conf/100 of the
book) — the "amplified signal carries more size" channel. The trainer
does NOT explore it (Set C cells inherit the ON default; no
reject/no-action-style twin axis). Port parity shipped with the stage:
`temp_scripts/comb_amp_check.py`.

### The yield study (`temp_scripts/amp_yield_study.py` + `amp_yield_*.csv`, 2026-11-19)

The Part-3 harness verbatim (production fetch + CombPipeline champion
stack + 2-pass equity guard + engine + regime losses +
`compute_risk_seq`; the 10 study indices; parity vs the fetch mirror
9,946 day rows / 0 mismatches). Variants: off / blanket (shipped) /
valid (only evidence-`is_valid` bindings contribute bp) / valid_n5
(is_valid AND n ≥ 5).

1. **The mass is thin and the evidence mass is ~zero on the study
   codes**: 702 of ~6,400 event bars (~11%) sit on an amplifier day;
   17/155 (code, family, amplifier) bindings are evidence-valid, and 6
   of 9 families have literally 0% valid bp mass (ma_cross 25.6% /
   momentum 30.2% / macd 9.8% are the only ones with any) — the
   tier's 698 valid configs live mostly on the ~500-code universe,
   not the 10 study codes. Typical per-family factors ×1.06–1.15 (the
   ±600bp cap almost never binds).
2. **Blanket (shipped) is a measured NO-OP**: blended |conf| moves
   ≤ ×1.08 (p90) on amp-day events — the netting blend divides by ALL
   families' weights, so a per-family ×1.1 dilutes to ≤ ×1.08
   consolidated; 2 killed / 3 created at the 5.0 dust gate; engine
   ±2 decisions of 1,321; OOS calmar −0.214 → −0.213. Passes the
   Part 2 D no-harm bar BY ROUNDING — no harm, no yield.
3. **The strict validity gate FAILS as an improvement** (OOS calmar
   −0.216; 0/10 per-code wins): the gate strips UNMEASURED mass
   (validity 0% = never assembled n≥3 on these codes, not disproven)
   and lands on the off baseline. The optimization ceiling
   (blanket vs off) is itself noise, so NO gate variant can matter on
   this scope.
4. **A trainer ON/OFF axis is NOT justified** (the Part 16/17
   availability-gated twin pattern pays only when the axis has mass):
   an ON winner would have to beat OFF between configurations that
   differ by ±2 trades — grid compute spent selecting noise.

### The strength sweep (`temp_scripts/amp_strength_study.py` + `amp_strength_*.csv`, 2026-11-19, user-directed "more buy and sell means confidence therefore more quantity")

Same harness; the shipped bp→factor mapping swept by patching the
`_comb/amplifier.py` module constants per variant (study-only,
restored in finally — `_factor` reads AMP_FACTOR_DIVISOR / FLOOR / CAP
at call time; they are NOT config fields): s1 shipped (div 2000, band
[0.5, 1.5]) / s2 (1000, [0.25, 1.75]) / s3 (500, [0.10, 2.0]) / s4
(250, [0.05, 3.0]); a typical 150bp binding → ×1.08 / ×1.15 / ×1.30 /
×1.60.

1. **The dial works, super-linearly**: amp-day threshold crossings
   +3/−2 (s1) → +24/−10 (s4), 10 sign flips, blended |conf| p90
   ×1.08 → ×1.65. But the effective action surface stays ~190 bars ≈
   3% of all event bars: p50 = ×1.00 at EVERY strength — ~73% of
   amp-day event bars fire a family with NO same-side bp that day
   (the amp day belongs to another family's binding) or are already
   zeroed by the gate/no-action stages.
2. **The quantity channel is structurally damped**: the blend's
   denominator sums ALL families' weights, so average BUY fill qty
   moves just +0.2 units (+2%) at 8× strength. Amplification is a
   trigger/cushion nudger, not a size multiplier. Moving SIZE
   materially requires bypassing the denominator — a post-blend
   consolidated-scaling design change, cross-family by construction
   (the Part 16 offset caution's territory): do not build without its
   own transfer study + user direction.
3. **Strength buys an OOS cushion and pays in full-series quality**:
   OOS improves MONOTONE with strength (calmar −0.214 → −0.166 at s4,
   ret +1.3pp, official risk −25%, per-code median −4.35% → −3.89%)
   while omega decays monotone (3.16 → 3.03) and FULL calmar drops
   past s2 (0.91 → 0.88–0.89, dd 0.35 at s3). The per-code pattern
   (median better, wins only 4/10) = negative codes LESS negative —
   crisis-anatomy days de-risked (the tier's own grounding); IS flat
   everywhere — the mechanism is regime-conditional (adverse-regime
   cushion, not an edge engine).
4. **Sweet spots if kept hotter than shipped**: s2 (div 1000) is the
   conservative all-metrics-≥-off point on both segments; s3 (div
   500) maximizes the risk benefit (OOS official risk 136) for a
   −0.03 FULL calmar cost; s4 is past the knee. Any standing strength
   change must become a config field + pass its own OOS matrix — the
   constants are code today.

### Standing cautions

1. Keep the stage DEFAULT ON at shipped strength (measured no-harm,
   user-directed); spend nothing on the validity gate or a trainer
   axis on this evidence.
2. Re-run both studies when (a) the tier's evidence matures on the
   study codes (bindings assemble n≥3 verdicts), (b) the strategy
   scope runs codes where valid evidence exists, or (c) a rebuild
   shifts the amplifier populations (the tier re-measures nightly —
   snapshot sensitivity; it runs AFTER the families in the daily
   pipeline because its evidence reads their history_signals).
3. Single-window caveat: one OOS window (2025-07..2026-11), 10 codes,
   one snapshot — the OOS cushion is one regime's reading.

## Part 19 — the oracle CONFIDENCE SCALING + its own optimizer (2026-11-20; DEMISED 2026-11-21)

**2026-11-21 DEMISE (user-directed "demise the oracle dedicated
strategy, but use the existing optimization for regular signals" —
reversing the same day's isolation directive):** the dedicated oracle
optimizer (`_oracle/optimizer.py` + `__main__.py`, the hand-pin
convention) is DELETED; the nested `conf_scale` group is flattened to
top-level `DEFAULT_PARAMS` keys (`grade_power` / `grade_floor` /
`null_conf` / `exit_mode`, identity defaults) declared on
`OracleSignalAlgo.TUNABLE_SPACE` — the EXISTING `_optm_engine` trainer
optimizes them (Set A Omega, always BINARY, oracle alone; mixed
selections carrying oracle are rejected at parse). The full-fidelity
flags stay False ("show them all" — no gates/min-confidence; Set B
stays a single point). The risk ORACLE hard route is demised too: the
LITTLE criteria are magnitude-native now (loss-magnitude share < 0.10 +
worst losing month < 0.05 of the P&L volume — the former per-trade
count/CV gates were size-blind against graded sizing; oracle qualifies
through the calculation). Digest: `docs/oracle_demise_2026-11-21.md`.
The historical record of the demised optimizer follows.

User direction: "adjust oracle signal confidence ... max profits and
min risks, just confidence scaling; do not change other modules; the
oracle optimization engine is totally isolated from Omega/Calmar."
Everything lives in `strategy/factors_and_algos/_oracle/` ONLY
(scaling.py, optimizer.py, `__main__.py`, algo.py edits):

- **`scaling.py`** — `ConfidenceScaleCfg` (pydantic: `grade_power`,
  `grade_floor`, `null_conf`, `exit_mode`) + `ConfidenceScale` — the
  replay's grade→confidence transform (curve → null fill → exit mode →
  floor → event mask; identity = bit-identical to the raw-grade
  replay). Fidelity invariant: scaling changes MAGNITUDE only — every
  graded pivot still fires at its own date.
- **`optimizer.py` + `python -m strategy.factors_and_algos._oracle`** —
  the isolated engine: exhaustive 60-config grid, production
  fetch/run_backtest seam, DIRECT metrics computed locally (Σpnl/Σcapital;
  pooled-equity max DD) — NO `_optm_engine` imports (no Omega/Calmar
  losses), no persistence; CSV → `temp_scripts/oracle_conf_scale_results.csv`;
  champion rule = max FULL return within identity-DD +0.5pp; built-in
  identity guard (PASS). Champion pinned BY HAND in
  `DEFAULT_PARAMS["conf_scale"]` — re-run after every
  analysis.oracle_signals grammar change (weekly snapshot sensitivity).
- **`exit_mode` RETIRED from `TUNABLE_SPACE`** (now empty): exit
  semantics are confidence scaling, owned by the oracle optimizer.
  Precedence: `conf_scale.exit_mode` > legacy top-level `exit_mode`
  (the 2026-11-19/20 trained rows — applies only when no group is
  present) > "swing".
- **Measured (2,648 pivots, 10 indices, 19s)**: champion p=1.5 + full
  exits = FULL +207.7% dd 5.7% / OOS +66.7% dd 4.5% (identity p=1.0
  swing: +198.0% / 7.8% / +59.8% / 6.9%) — dominates on every metric,
  10/10 codes positive; min-DD p=2.0 swing (dd 4.6%, ret/dd 40.5).
  The 2026-11-19 concave-winner (p=0.5) is INVERTED on the v7.1 grade
  population (now worst on both return and dd — boosting small grades
  = size on weak pivots). Curve shape ≫ floor/null (near-inert);
  convex+swing LOSES return vs identity (partial exits scaled by
  grade^1.5 leave residual book) — the exit interaction is decisive.
  Digest: `docs/oracle_confidence_scale_study_2026-11-20.md`.
- Verified end-to-end from the UI: identity-defaults run reproduced
  pre-edit behavior exactly (seq 22264 oracle_ft10, +65.14% on 000001,
  risk LITTLE), and the champion run follows the same path with scaled
  reasons (`[scale ...]` suffix on every decision reason).
- **Round 2 (2026-11-20, user-directed "push realized pnl to 700+,
  compare the naive")**: `ConfidenceScaleCfg` gained SIDE-SPLIT knobs
  (`buy_power`/`sell_power`/`buy_floor`/`sell_floor`, None = shared;
  bf100+sf100 ≡ the naive flat ±100 replay) and the optimizer gained
  `--grid pnl` (`build_pnl_grid()`, ranked by ABSOLUTE realized PnL
  with naive + identity reference cells). The 000001 diagnosis
  (`temp_scripts/oracle_champion_missed_study.py`) showed full exits
  liquidating the book on conf-13..21 pivots (the 2022-10-25 and
  2025-05-09 missed rallies; flat 47% of the window, +42.2% up-moves
  missed) — a balanced p1.5+swing re-pin intervened (seq 22266,
  +64.65%). The FINAL standing pin is the 700+ pnl cell (user
  directive, seq 22267: realized pnl +792.53 stored, LITTLE):
  `buy_power 0.25 / buy_floor 100 / sell_power 4 / swing` — every BUY
  at full size, convex sells persist the book. REVERTED the same day
  by user direction ("undo last session change") — the STANDING pin is
  the balanced p1.5+swing (seq 22268: 000001 +64.65% / realized
  +234.96 / LITTLE; pooled +195.6% / dd 4.9%). LEVERAGE DISCLOSURE
  (standing): absolute-pnl pins ride a 7-9.6× deployed book — the
  Total Return card collapses (~+20% on 000001 vs identity's +71%,
  pooled 123% vs 198%) and dd ~6×; the balanced p1.5+swing cell
  (pooled +195.6% / dd 4.9%) is the efficiency optimum, one edit away.
  Naive-vs-identity pooled: near-identical absolute pnl (17.1k both) —
  the grade buys CAPITAL EFFICIENCY (163%→198% return), not pnl mass.

(2026-11-20: the oracle mode was a SEPARATE isolated module — its study
knowledge lives in `docs/oracle_*.md` digests, not in this skill.
2026-11-21: the isolation is DEMISED — see the Part 19 preamble and
`docs/oracle_demise_2026-11-21.md`; the existing trainer owns the
oracle's confidence-scaling knobs and the risk LITTLE is calculated.)

## Part 20 — the pairwise coefficient matrix study (2026-12-09; 10-index verdict by user direction)

USER PROPOSAL, four rounds the same day: "a pairwise matrix where every
signal type has a coefficient with another signal type, range -10..10,
the signal type with ITSELF is 1.0 — final confidence is the individual
signal confidences multiplied by the pairwise matrix, summed" → "the
signal itself does not need to be 1.0, it ranges -10..10 as well" →
"since its elements have wider flexibility it should be equal or better
than the 1-self diagonal matrix; if failed, must be training optimization
err" → "since no action has already recorded negative signal confidence,
let contain M from 0.0 to 10.0 and test again, compare" → "only 10 index
is enough to draw conclusion". SCOPE: every number below is the 10-index
TEST scope (the wide-universe pass was started on user-neutral
initiative and STOPPED by that last direction — no wide number exists).
Study-only: nothing shipped, DB read-only. Scripts + outputs:
`temp_scripts/sig_pairwise_*`.

**Readings of the sentence** (9 nightly families → 81 cells = 9 self + 36
pairs).

- **LINEAR** `c = Σ_j (Σ_i M_ij) x_j` ("x·M, then sum") IS a per-family
  weight vector — the COLUMN SUMS: 9 identifiable numbers however many
  cells M carries (verified: two matrices with equal column sums →
  identical decisions, 2,561 of them).
- **QUADRATIC** `x'Mx` is degenerate (x_i² > 0 — a SELL reads as a BUY).
- **INTERACTION** (what was measured): `c = Σ_i M_ii x_i + Σ_{i≠j} M_ij
  x_i y_j / 100` — the self cell is the family's own weight on its SIGNED
  confidence, y the partner's PRESENCE (same-day event, or the most recent
  event inside a trailing K=5 window). Nested fits: diag-only (9 params) /
  pairs-only with self = 1 (36 — round 1 verbatim) / full (45 — round 2).
- **SCALES**: `sum` (a lone event at self = 1 is FULL size) and `avg` (÷N
  — the identity is EXACTLY the production blend `Σ w·sig / Σ|w|`, the
  denominator summed over ALL selected families firing or not
  (`_comb/pipeline.py::_blend_weighted`); naive_equal 0.852296 both).
- **BASES**: `raw` (every comb stage OFF) and `champ` (the DEFAULT_COMB
  stages + the no-action overlay stay ON; the matrix replaces only the
  blend — the base the [0, 10] rationale refers to).

**Findings.**

1. **Census** (16,836 bars, 2020-01-02 → 2026-12-08; 29.5% carry an event):
   same-day co-fires are thin — 79.6% of event bars are singletons, 12.0%
   have ≥ 2 families on the same side, 8.4% mixed sides. The stable edge
   is the 5-row cluster, not the same day: same-side families in the
   window 1 → 4+ move aligned forward return +0.67 → +3.09% IS and +0.85 →
   +3.28% OOS (hit 58 → 78% / 59 → 82%); the same-day version is NOT
   monotone OOS (+1.80 → +2.13 → +2.01 → +1.15%). All 17 family-side edges
   are positive in both halves. Pair-lift IS → OOS: same-day pearson −0.08;
   K=5 +0.35 (sign agreement 0.90, but only 10 pairs with n ≥ 20). Ridge
   pairwise terms add +0.65pp R² in sample and ≈ 0 OOS; the ridge-estimated
   matrix through the exact path: raw/sum 1.81 / 0.67 (identity 1.60 / 0.78).
2. **Pair coefficients are near-inert at self = 1** (the ±100 clip
   saturates a same-side co-fire): uniform m ∈ [−0.25, 1] → raw/sum OOS
   Calmar 0.70–0.82, champ/sum 2.04–2.38 (identities 0.78 / 2.09); only
   |m| ≥ 2 hurts (m = 10 gives the same rows as m = 2).
3. **The real gain is the EXIT SCALE, not the matrix** (identity matrix,
   exact path; IS / OOS / FULL Calmar, max dd): naive_equal (= the avg
   identity) 0.852 / −0.198 / 0.463 (dd 21.7 / 42.9 / 42.5%);
   DEFAULT_COMB 0.907 / 0.512 / 1.207 (20.7 / 26.5 / 26.6%); raw/sum
   identity 1.604 / 0.776 / 1.648 (9.8 / 18.9 / 17.4%); champ/avg identity
   0.722 / 0.716 / 1.404 (24.6 / 25.5 / 30.0%); champ/sum identity
   2.045 / 2.092 / 2.210 (7.7 / 8.5 / 12.3%) — OOS 80% of codes positive
   (median +10.3%) against DEFAULT_COMB's 50% (median −1.5%). The hybrid
   scales locate it: full EXITS alone (`avg_in_sum_out`) ≈ the summed
   scale (champ 1.670 / 3.959), full ENTRIES alone (`sum_in_avg_out`) ≈
   the averaged one (champ 0.848 / 0.425). Cause: the production blend
   divides by Σ|w| over all 9 families, so a lone full-confidence SELL
   exits ≈ 1/9 of the book. Not uniform across periods (sum identity WFA:
   w1_test −0.453 against naive −0.547; w2_test +1.990 against +2.416) —
   it buys drawdown. NOT SHIPPED: a candidate Set C axis ("exit
   normalization"), still owing the wide-universe acceptance.
4. **In sample the nesting requirement holds.** Fast-path Calmar per bound
   — 72 fits (diag / pairs / cold start / staged = diag → pairs → all / 12
   random restarts, 10 sweeps); columns identity → diag-only → pairs-only →
   cold → staged → best restart → worst restart:
   [-10,10] avg K1 0.852 → 3.973 → 2.407 → 4.455 → 4.678 → 4.684 → 2.700;
   sum K1 1.604 → 4.059 → 2.661 → 5.305 → 4.662 → 4.864 → 3.417; avg K5
   0.852 → 3.973 → 2.160 → 5.494 → 5.303 → 5.548 → 2.169; sum K5 1.604 →
   4.059 → 4.775 → 4.622 → 5.657 → 5.968 → 3.646. [0,10] best restart
   4.155 / 3.998 / 4.489 / 4.706. ZERO fits worse than the identity on
   either bound or base. Fits worse than a NESTED sub-model (the user's
   "optimizer error"): cold start 1 of 4 configs ([-10,10] sum K5: 4.622
   under pairs-only 4.775), 0 of 4 on [0,10]; staged 0 of 4 everywhere;
   random restarts 1–5 per config (random starts, 6 sweeps). The first
   pass's apparent failure was a cold start read mid-run against a
   converged diagonal fit. The objective is plateaus (a pair-cell slice:
   15 distinct values over 81 points, longest run 35), and coordinate
   ascent gets more per evaluation than the global optimizers: Optuna TPE,
   2,000 trials, 4.10 (avg K1) / 3.67 (sum K1); scipy differential
   evolution, 2,925 evaluations, 3.51 / 3.13; against the best restart
   4.68 / 4.86 and one cold start 4.45 / 5.31 (TPE on [0,10]: 3.12, DE
   2.87). TPE is bound by its own model fitting (2,000 trials ≈ 5–8 min;
   DE 100 s). TRAINER RULE: stage nested, multistart, assert the nesting
   invariant; never cold-start coordinate ascent on this loss.
5. **The matrix is not identified.** Different training windows learn
   contradictory self-weights (avg staged fit: rows 0–50% → ma_cross 9.0,
   rebound 2.5, crowdedness 0, mov_rsi 0; rows 0–65% → ma_cross 9.0,
   crowdedness 8.5, mov_rsi 8.25, rebound −0.25; rows 0–80% → ma_cross 10,
   mov_rsi 10, crowdedness 1.8). Pair-cell sign agreement across windows
   0.36–0.50 (chance), across restarts 0.54–0.70; the best K=1 and K=5
   fits correlate at −0.07 / +0.11 on the pair cells. The in-sample
   optimum is mostly FAMILY SELECTION (the best [0,10] fits zero 5 of 9
   families, although every family's edge is positive in both halves).
6. **Out of sample the fit does not transfer** (exact path; IS = rows
   0–80% = 2020-01-02 → 2025-07-23; OOS = 2025-07-24 → 2026-12-08).
   POPULATION of fitted matrices (diag, pairs, cold, staged, best restart,
   shrink ×3 toward the identity; avg / sum × K1 / K5), OOS Calmar — raw
   base: [-10,10] n = 32, mean 0.238, median 0.255, worst −0.414, best
   0.653; [0,10] mean 0.359, median 0.268, worst −0.232, best 1.335;
   identities 0.776 (sum) / −0.198 (avg); DEFAULT_COMB 0.512.
   Spearman(IS Calmar, OOS Calmar) = −0.22 / 0.00 — in-sample Calmar is NOT
   a selection rule (the highest in-sample fits are often the worst out of
   sample). Only 15/32 and 17/32 beat their own identity; 4/32 and 9/32
   beat DEFAULT_COMB. Walk-forward agrees: fitted −0.93 … −0.98 in w1_test
   against the identities' −0.55 / −0.45, and 0.92 … 2.00 in w2_test
   against 2.42 / 1.99. The one standout ([0,10] avg K5 best restart: OOS
   1.335 at dd 10.4%, FULL 4.347) is best-of-≈50: its sibling trainers on
   the same configuration score 0.33–0.58 and its own shrunk versions
   0.16–0.41.
7. **On the shipped stack (no-action ON)**, 16 fitted matrices per bound:
   [-10,10] OOS mean 1.655 / median 1.781 / worst −0.210 / best 2.873;
   [0,10] mean 1.512 / median 1.558 / worst +0.375 / best 2.750;
   Spearman(IS, OOS) −0.65 / −0.59; 14/16 beat DEFAULT_COMB on both bounds
   — but so does the plain identity (sum 2.092, avg 0.716), and only 9/16
   and 8/16 beat their own identity. The avg-scale fits all land at
   0.98–2.87 with dd 5.8–15.7%: the diagonal-only fits push self-weights to
   9–10, which in the ÷9 scale IS the summed scale — the matrix
   rediscovers full-size exits, then picks families differently on each
   bound ([-10,10]: macd 10, mov_rsi 1; [0,10]: mov_rsi 6.5, ma_cross 8,
   macd 1) for the same out-of-sample result. Where the scale is already
   right (sum) every full fit is WORSE than the identity (−0.21 … 0.85);
   the round-1 model verbatim (self = 1, pairs only) scores 2.565
   ([-10,10]) / 1.990 ([0,10]) against the identity's 2.092 — a wash.
8. **[0, 10] against [-10, 10]** (round 3). In sample the constraint costs
   real fit — 0.49 / 1.31 / 0.92 / 1.26 Calmar (raw avg K1 / sum K1 / avg
   K5 / sum K5), 0.86 / 0.44 on the shipped stack (avg / sum), 0.25–1.06
   on the two walk-forward train windows — because the free optimum leans
   on NEGATIVE PAIR cells (13–19 of 36 negative on raw, 14–17 on the shipped
   stack; clipping them drops the free optimum by 1.58 / 2.08 / 2.13 / 2.80
   Calmar; the [0,10] trainer then beats that projection by 0.35–1.53, so
   the nesting invariant holds for the constrained optimizer too). Out of
   sample it is a WASH with a better tail: raw mean 0.36 against 0.24,
   median 0.27 against 0.26, worst −0.23 against −0.41; shipped stack mean
   1.51 against 1.66, median 1.56 against 1.78, worst +0.38 against −0.21;
   head-to-head twins 16/32 (raw) and 7/16 with 1 tie (shipped stack); of
   the 8 raw twins that differ by ≥ 0.25, 6 favour [0,10] (all K=5 — e.g.
   sum K5 staged −0.179 → +0.508). Restarts cluster (spread 2.64–4.16
   against 2.70–4.68 on avg K1). So the negative range is where the
   in-sample overfit concentrates and the constraint is a sound
   regularizer — but it is not an out-of-sample advantage, and on the
   no-action base itself the free variant averaged slightly higher.

**Verdict.** Not a better solution. (a) As written, the proposal is a
weight vector. (b) Its measurable improvement over today's config comes
from carrying the summed scale (full-size exits), which needs no matrix.
(c) The pairwise cells are near-inert at self = 1, not identified, and
their in-sample optimum ranks at or below chance out of sample. (d) The
one requirement that does hold — the flexible matrix is never worse than
the identity IN SAMPLE — is satisfied by an adequate optimizer and says
nothing about transfer. Consistent with Parts 3, 5 and 11 (IS weight
tuning; tuned weights ≤ equal).

**Addendum — individual-entry monotonicity + the identity family**
(user follow-up the same day; `temp_scripts/sig_pairwise_mono.py` →
`sig_pairwise_mono.csv` / `_summary.txt`; 1,982 single-entry sweeps, 5,946
exact rows, 10-index scope, engine work pooled).

- **Self-weight dials (M_ii = c, rest identity)**: per-family OOS curves
  are SMOOTH — median |Spearman(c, OOS)| 0.74–1.00 — so one dial at a
  time is stable. But the in-sample slope predicts the OOS slope for only
  4–7 of 9 families, and the OOS argmax sits at a BOUNDARY (c = 0 or 8)
  for 7–9 of 9: raw/sum wants mov_rsi / volatility / rebound REDUCED,
  champ/avg wants ma_cross / crowdedness AMPLIFIED (OOS 5.11 / 2.45 at
  c = 8 against the identity's 0.72) — opposite readings on the two
  scales, and stark IS/OOS disagreements (raw/avg rf_break: IS argmax 0,
  OOS argmax 8; mov_rsi: IS 8, OOS 0). Individual monotonicity ≠ tunable:
  the direction is the unidentified part (finding 5).
- **Pair cells individually**: median OOS swing over the 36 cells 0.05
  (raw/sum K1) to 0.52 (champ/sum K5) Calmar, max 1.14; monotone OOS in
  only 6–24 of 36 sweeps; IS slope agrees with OOS slope in 18–22 of 36
  ≈ chance. A FEW cells are monotone in BOTH halves — ma_cross ×
  volatility on the summed scale (Spearman +0.89 IS / +0.94–0.96 OOS at
  K = 1, both bases), ma_cross × momentum on raw/avg (+0.99 / +0.99) —
  candidate single-coefficient interactions, but they were found by
  scanning OOS: pre-register before trusting (deflated-trials logic).
- **The identity family c·I** is the well-behaved part: avg scales are
  monotone-improving OOS up to c = 5 (raw +0.676, champ +2.270 against
  the identities' −0.198 / +0.716; Spearman +1.00 — the exit-size dial
  AGAIN, reachable by a plain global scale with zero tuning), raw/sum is
  FLAT at +0.776 for c ≥ 1 (the ±100 clip saturates — more scale is
  inert), champ/sum has a mild interior peak at c = 0.75 (+2.404 vs the
  identity's +2.092). Caveats carried from the main study: one OOS
  period (the summed scale lost w1_test), and "OOS argmax" readings are
  selection, not deployable rules.

**Addendum 2 — per-index parameters (user directive the same day: "diff
index should have diff params sets — make sure the study is just for
methodology, not applying the same set of parameters/configs across
multiple indexes").** The whole Part-20 matrix work is METHODOLOGY
evidence only: no fitted matrix from it is a deployable or shared
parameter set, and production resolves configs per trained row. The
per-index variant was then measured end to end
(`temp_scripts/sig_pairwise_percode.py` → `..._percode.csv`,
`sig_pairwise_percode_portfolio.py` → `..._percode_portfolio.csv`):

- **Per-index fits differ, as the directive expects**: each index fitted
  on its own rows (diag-only, 9 params on ~1,350 IS bars) learns a
  self-weight vector with median pairwise correlation across indexes of
  only +0.06 … +0.20 — genuine per-index parameter sets.
- **Scored per index**, the fits are BIMODAL: raw/sum diag/full beat the
  per-index identity on 6–7 of 10 but the median OOS Calmar is WORSE
  (+50.2 / +51.3 vs +51.4 — extremes on both sides: 931071 identity
  0.35 → fitted 103.5, while 930708 full collapses 116.5 → 0.03);
  champ/sum 8/10 better (+0.18 / +0.30 vs −0.35 median); raw/avg 1/10.
- **Scored at PORTFOLIO level** (each code blended with its own fitted
  diagonal through the pooled exact path — the deployment shape), the
  per-index tuning LOSES to the shared identity everywhere while posting
  the best in-sample Calmars of the whole study (+7.0 … +7.7 vs ~4
  pooled): raw/sum OOS −0.404 vs identity +0.776; champ/sum +0.321 vs
  +2.092; raw/avg −0.683 vs −0.198. Fewer events per parameter per index
  (~340) overfits harder than the pooled fit.
- Conclusion unchanged and STRENGTHENED: the matrix parameterization
  fails as a shared set AND as per-index sets. The per-index-params
  principle itself is untouched — production already resolves per-row
  params — but THIS parameterization has no evidenced content to tune
  per index; the only evidenced dial remains the exit scale (a global,
  identity-level property).

## Part 21 — the convolution (trigger-delay) kernel study (2026-12-09)

USER PROPOSAL: "add a convolution matrix — another set of coefficients as
trigger delay between 0 to 5 days, because seen often on the 1st signal
trigger there will be inertia to drop/rise for a few small days. Design the
convo matrix first to reflect the semantics, then test." Study-only, 10-index
TEST scope, exact production path (`temp_scripts/sig_convo_study.py` →
`sig_convo_census.csv` / `sig_convo_results.csv` / `sig_convo_summary.txt`).

**Semantics first (from the engine read)**: BUY days PYRAMID (qty =
confidence added to the position; each buy resets the 5-bar min-hold gate),
SELL days partially exit (conf/100 x book, gated by min-holding); events are
episode-first/sparse so kernel overlap is genuine convolution; per-day
confidence below the 5.0 dust threshold is skipped. A CONSERVATION kernel
(weights sum to 1 over lags 0..5) therefore turns one event into a scale-in /
staged exit — total size unchanged, pure timing — and the identity kernel
[1,0,0,0,0,0] is exactly today's model.

**Census of post-trigger drift** (aligned forward return, IS + OOS): the
user's inertia is mostly a FLAT FIRST DAY, not an adverse one — lag-1 drift
is ~0 to ±0.5% on nearly every family-side, and the favorable move then
BUILDS over days 2-5 (e.g. momentum buys IS +0.37% / +1.11% / +1.64% /
+2.06% / +2.33% at lags 1-5). True adverse-first-day inertia exists only
patchily (momentum sells IS lag1 −0.18%; ma_cross sells OOS adverse through
lag 5). So delay kernels mostly trade timing, not price improvement.

**Kernel library** (conservation, 6 lags; low-dim — the Part-20 lesson):
uniform `uni_w` (w = 2..6), wait-then-scale `laguni_d` (uniform on lags
d..d+2, d = 1..3), front-loaded `geo_l` (l = .3/.5/.7), pure delay `onehot_d`
(d = 1..3), plus two side-split probes (uni6-buys+I-sells and mirror).

**Results (exact path)**:

- raw/avg: every kernel HURTS (identity −0.198 is the best row) — the avg
  scale already stages exits; extra spreading only dilutes.
- raw/sum (identity OOS 0.776): mild spreading helps — uni2 +0.972 /
  geo0.5 +0.835; longer spreads and pure delays hurt monotonically
  (onehot3 −0.022; side-splits both hurt: staged-exit-only 0.443,
  scale-in-only 0.141).
- champ/sum (identity OOS 2.092): nearly every spread kernel beats the
  identity — geo0.5 +2.695 / uni3 +2.690 / uni5 +2.635 / uni2 +2.469, dd
  down ~1pp; pure delays hurt (onehot3 1.148).
- **Per-family separable fit** (the model is separable before the family
  sum, so each family's kernel is picked independently by the IS fast-path
  loss among 15 candidates — the clean, non-coupled fit the matrix never
  had): composed OOS **+1.164** (raw/sum) and **+2.908** (champ/sum) against
  identity 0.776 / 2.092 — the largest honest (IS-only-selected) OOS gain
  measured in Parts 20-21, with IS→OOS rank preserved (IS 1.711 / 2.428).
  champ picks: bollinger laguni1, crowdedness geo0.7, ma_cross I, macd uni2,
  momentum onehot1, mov_rsi geo0.7, rebound onehot2, rf_break onehot3,
  volatility onehot1 — mostly MILD spread/delay; the trend family
  (ma_cross) keeps the identity.

**Caveats carried**: 10-index scope, ONE OOS window, greedy pick among 15
kernels per family (the composed row is honest, the kernel-library boundary
is not), engine-state interplay (spread buys push the min-hold exit gate out
up to the spread window). Next steps if promoted: walk-forward w1/w2, the
wide-universe pass, and a Set C axis design (per-family kernel id as a
trained-config group; identity default = today) — the walk-forward has
now RUN (addendum below): the axis fails it in every funnel-reachable
configuration.

**Harness note**: the first run crashed on a missing `oos|raw` capture —
the census reads OOS frames; capture both segments before any frame walk.

**ADDENDUM — selection-loss consistency check (same day, user-directed:
"does the fast-path IS Calmar rank the 15 kernels the same as the
exact-path IS Calmar for at least the top-3 per family? If not, the +0.8
OOS gain is selected on the wrong loss"; study only,
`temp_scripts/sig_convo_selcheck.py` → `sig_convo_selcheck*.csv` /
`_summary.txt`). Both selection losses measured for all 270
(base, family, kernel) points:

- **raw base: fully consistent** — 9/9 argmin agreement, 3/3 top-3
  overlap, per-family Spearman +1.00 (the guard-less base has nothing to
  re-run; fast ≈ exact). fit_fast and fit_exact compositions are
  IDENTICAL there and both score OOS +1.164 vs identity +0.776 — that
  +0.39 survives, selected on the right loss.
- **champ base (the shipped stack): the concern is confirmed** — 4/9
  argmin disagreements (momentum onehot1→uni6, mov_rsi geo0.7→onehot1,
  rebound onehot2→laguni1, rf_break onehot3→geo0.3; rf_break Spearman
  +0.19 with 0/3 top-3 overlap). The equity guard / ad-hoc passes react
  to the blend-changed PnL path; the captured stage-5 fast path freezes
  them. (The pooled 270-point Spearman +0.98 is dominated by the raw
  half — do not read it per family.)
- **Recomposition through the exact path**: fit_exact reaches higher IS
  (+3.037 vs fit_fast +2.428) and LOWER OOS — **+2.041 vs the identity
  kernel's +2.092**. The champ headline (+2.908, "+0.8 OOS gain") was a
  SELECTION artifact of the mis-specified fast loss and is WITHDRAWN.
- Net standing evidence after the check: per-family kernels are
  loss-consistent and +0.39 OOS only on the guard-less raw/sum base
  (not the deployment configuration); on the shipped stack the
  correctly-selected composition is an identity-level wash, and the
  grid's global mild-spread rows (uni3/geo0.5) were picked by scanning
  OOS — unhonest evidence. The burden of proof is back to "no gain on
  the shipped stack"; the walk-forward / wide gates still apply to any
  future promotion attempt.
- **FIX APPLIED (user-directed "do the fix")**: `sig_convo_study.py`'s
  separable fit now selects each family's kernel on the EXACT-path IS
  Calmar (production objective); the re-run reproduces the selcheck
  composition bit-for-bit — raw/sum +1.164 OOS (picks unchanged: the raw
  base is loss-consistent), champ/sum +2.041 OOS at IS +3.037 with the
  corrected picks (momentum uni6, mov_rsi onehot1, rebound laguni1,
  rf_break geo0.3). The digest
  `docs/signal_combination_studies_2026-12-09.md` §9/§10/§11 were
  corrected to the same verdict (§10's greedy-fit rule now reads "always
  on the EXACT-path loss").

**ADDENDUM — min-hold re-arming ablation (same day, user-directed: "every
BUY re-arms the 5-bar exit gate, so a conservation kernel delays the exit
by up to k days; re-run the fit with min_holding_period = 1 and check
whether the picks and gain survive; if the gain collapses it was
exit-delay, a simpler axis")**. `temp_scripts/sig_convo_minhold_ablation{,2,3}.py`
→ `..._ablation{,2,3}.csv`; hp explicit per exact row, the hp1 fit re-run
under BOTH selection losses (fast → superseded by ablation3's exact-loss
selection, the corrected loss per the selcheck above).

- **Replication control**: the Part-21 hp5 picks re-measured reproduce
  bit-exactly (raw/sum +1.164, champ/sum +2.908 — the latter known
  fast-loss-selected; the exact-loss hp5 composition is +2.041 per the
  selcheck).
- **VERDICT — the kernel gain is ENTRY-TIMING, not exit-gate re-arming**:
  with the gate disarmed (hp1, exact-loss selection on both bases), the
  composed per-family kernels still beat the identity kernel OOS —
  raw/sum +0.991 vs +0.543 (**+0.448**), champ/sum +1.821 vs +1.145
  (**+0.676**). SURVIVES on both bases. The hp1 picks are mostly pure
  mild delays (onehot1/onehot2, macd uni5; ma_cross and rf_break stay I)
  — consistent with the census (day 1 is free, the move builds later).
- **Picks are gate-regime-specific**: 15/18 picks moved between the hp5
  fit and the hp1 fit, and the hp1-fitted picks collapse when evaluated
  at hp5 (raw +0.281, champ +1.645) — the entanglement was real, it just
  was not the driver of the gain.
- **The simpler axis is real but NOT in-sample tunable**: identity kernel,
  min_hold ∈ {1,2,3,5,8} — sharp interior OOS peak at hp=3 (raw/sum
  +2.437 vs +0.776 at the shipped 5, dd 8.2% vs 18.9%, ret +19.9%;
  champ/sum +2.233 vs +2.092) — but the IS Calmar prefers hp=5 on BOTH
  bases (raw 1.604 vs 1.332; champ 2.045 vs 1.792). A trainer would keep
  5; the shipped default is an unexamined constant whose neighborhood is
  materially better on this one OOS window — the Part-20 IS→OOS failure
  mode at single-parameter scale.
- **Composition**: champ/sum geo0.5 at hp3 = OOS +4.063 (ret +21.5%, dd
  5.3%) — the best row of Parts 20-21, but doubly OOS-selected (kernel
  and gate both picked by scanning OOS): evidence-grade none by this
  record's own standard. raw/sum composes the other way — min_hold=3
  alone (+2.437) beats every kernel combination there.
- Standing gates unchanged: one OOS window, 10 indices; walk-forward
  w1/w2 + wide before any Set C axis; and note the IS-only trainer gate
  would reject BOTH the kernel and the min-hold finding — any promotion
  needs a gate robust to IS/OOS disagreement (e.g. w1/w2 walk-forward
  ranked), which is itself a trainer-design decision.

**ADDENDUM — the owed WALK-FORWARD (run 2026-12-09, same day;
`temp_scripts/sig_convo_walkforward.py` → `sig_convo_wf{,_hp1}_*` —
fits CSV / picks JSON / results CSV / summary per arm)**: per-family
EXACT-loss selection on the trainer's TRAIN windows (w1 rows 0–50% →
test 50–65%; w2 rows 0–65% → test 65–80%), composed blend re-measured
exactly on train + test; baselines = the identity kernel, naive_equal,
DEFAULT_COMB on the same segments; per-window picks logged against the
published IS picks. Run at BOTH min-hold settings, because the ablation
above proved picks are gate-regime-specific:

- **hp5 (the shipped, funnel-reachable configuration) — the fit FAILS
  the walk-forward gate.** raw/sum loses to its identity in BOTH test
  windows (w1 −0.552 vs −0.453; w2 +1.981 vs +1.990) — the honest
  single-window OOS +0.39 was period luck (the OOS window sits on the
  w2 side of the regime); champ/sum loses w1 (−0.575 vs −0.491), wins
  w2 (+1.855 vs +1.671). In w1_test both fits rank at/near the BOTTOM,
  below their identities and naive. In sample the selection always
  beats the identity (fit > identity on all four TRAIN segments — the
  fitter works); transfer fails, and the per-window picks match the
  published IS picks only 2–6 of 9 — the kernel id per family is
  UNIDENTIFIED across windows, the Part-20 matrix finding repeated in
  kernel space.
- **hp1 (the ablation's arm) — the only configuration that survives**:
  the fit selected at hp1 beats its identity in both windows — w1
  marginally (raw −0.422 vs −0.430; champ −0.421 vs −0.492, every row
  still negative) and w2 decisively (raw +3.696 vs +2.446; champ +3.314
  vs +2.037). But the existing funnel cannot assemble it: Set C fits
  the blend at the Set-B default hp 5 (and the identity kernel's IS
  prefers hp 5 on both bases — 1.604 vs 1.363 raw, 2.045 vs 0.908
  champ), while Set B tunes hp ON THE FIXED hp5-fit blend, where IS is
  a near-tie (1.711 at hp5 vs 1.723 at hp1) whose either break ships a
  form at-or-below the identity out of sample (hp5 fails the
  walk-forward per the previous bullet; the hp5-fit blend re-run at hp1
  collapses — OOS +0.709 vs identity +0.776, the ablation's cross-hp
  collapse direction confirmed). Picks stay unstable at hp1 too (1–2 of
  9 match the hp5 IS picks; champ's differ w1 vs w2).
- **VERDICT — the per-family convo kernel axis is NOT a candidate Set C
  axis**: it fails the walk-forward gate at every configuration the
  funnel can assemble and survives only at one the funnel cannot select
  — the Part-20 IS→OOS failure mode at configuration level. The digest
  `docs/signal_combination_studies_2026-12-09.md` §9/§11/§12 carry the
  same verdict (kernels demoted below the cluster coefficient in §11;
  §12's gates now measured, not owed). The only still-standing
  provisional axis from Parts 20–21 remains the exit scale, itself
  walk-forward-mixed and owing the wide-universe pass.
- Harness notes: the hp5 tie-ins reproduced the published IS/OOS rows
  exactly (fit +1.711/+1.164 and +3.037/+2.041 against identities
  1.604/0.776 and 2.045/2.092); the hp1 identity tie-ins reproduced the
  ablation3 rows exactly (1.363/0.543, 0.908/1.145). The hp1 FIT
  tie-ins in the wf output deliberately hold the HP5 IS picks (a
  by-design mismatch — the ablation already measured that cross-hp pick
  moves collapse); use the identity rows as the hp1 harness check.

**ADDENDUM 2 — bootstrap CIs on the pooled Calmar (run 2026-12-09,
review point 4; `temp_scripts/sig_boot_study.py` →
`sig_boot_results.csv` / `sig_boot_deltas.csv` /
`sig_boot_summary.txt`)**: the §6/§9 OOS point Calmars come from ONE
~337-bar window over 10 codes — attach intervals before reading any
gap as real. Protocol: re-measure the §6 four (naive_equal,
DEFAULT_COMB, raw/champ summed identities) + the §9 exact-selected
fits on the exact path, whose tie-ins reproduce ALL 18 published rows;
capture per-code daily cumulative-PnL paths; the pooled Calmar reduces
to Σpnl / maxDD of the cross-code aggregated curve (capital cancels);
B=10,000 PAIRED replicates — same resample indices across models — of
(a) code resampling (multinomial) and (b) circular stationary blocks
(mean L=21, sensitivity 10/42), plus Clopper–Pearson intervals on %
positive:

- The §6 HEADLINE GAP IS NOT DECISIVE: champ identity − DEFAULT_COMB
  OOS +1.580 with code CI [−0.369, +4.345] (P(Δ>0) 93%) and time CI
  [−0.091, +6.943] (96%, stable at L=10/42: 95%/98%) — the CI spans
  zero at 10 codes. What IS decisive: champ − naive +2.290 (P=100%
  under BOTH schemes), and the breadth medians — champ +10.3%
  [+0.4%, +32.0%] is the ONLY §6 model whose per-code median CI
  excludes 0, naive −13.8% [−34.6%, +6.7%] / 30% [7%, 65%] is
  decisively bad, DEFAULT_COMB −1.5% [−14.9%, +25.5%] / 50% [19%, 81%].
  The raw identity's +0.264 over DEFAULT_COMB is noise (56% / 72%).
  So: breadth headline, aggregate Calmar as direction — exactly the
  review's ask; no gate verdict changes and the exit scale stays
  provisional.
- The §9 fit rows sit INSIDE NOISE on OOS: raw fit − identity +0.389
  (code [−0.632, +1.016] 78% / time [−0.331, +2.244] 88%); champ fit −
  identity −0.050 (55% / 58%, the wash with an interval). The fit's
  only statistically-decisive edge is its IS one (champ +0.992, code
  [+0.056, +1.764] 98% / time [+0.107, +1.880] 99%) — the overfit
  direction. Corroborates the walk-forward demotion (previous
  addendum).
- Method cautions: the MARGINAL time-block CI of a Calmar ratio
  explodes (block resampling jitters the drawdown denominator — champ
  OOS [−0.45, +10.4]) — always report PAIRED ΔCalmar CIs on SHARED
  resample indices; breadth med/pct_pos must be computed from
  `_per_code_summary`'s 4dp-rounded pnl/capital or the mirror fails
  its published tie-ins; resample day-vectors (whole rows across all
  codes), never per-code series independently — same-day cross-code
  correlation is the structure being preserved.

**Better ideas, ranked by evidence per unit complexity** (online research;
sources below). 1. Exit normalization (finding 3) — zero new parameters.
2. If a cluster term is wanted, ONE coefficient on the 5-row same-side
cluster count (the census's stable edge), not 36 cells. 3. If a matrix is
kept: cells in [0, 10], rank-1/2 factorized (factorization machines —
dense w_ij overfit under sparsity), shrunk toward the identity, selected
on OOS through the deflated-Sharpe / PBO funnel already in the trainer
(≈ 10² trials here). 4. Optimizers: nested staged + multistart; TPE and DE
are weaker per evaluation on plateau objectives. 5. The principled
alternative to in-sample fitting is ONLINE weighting on realized event
outcomes — specialists / sleeping experts with Fixed-Share, or dynamic
model averaging — which tracks regime shifts instead of fitting one
window.

### Harness cautions (all hit in this study)

- `OXPICIOUS_GPU=off` + `NUMBA_NUM_THREADS=1` per worker process (else a
  CUDA context per process and a load average near 280).
- NEVER evaluate the engine in the parent process between two forks —
  libgomp aborts the second fork ("fork() called from a process already
  using GNU OpenMP"). Route every evaluation through a worker, including
  the fitter's starting loss and one-off probes; the exact rows fan out
  over a pool too (130 rows in 40 s against ~10 min sequential).
- Checkpoint after every phase and support `--resume`; a result file
  written only at the very end loses an hour of fits to one late bug.
- `pkill -f` from the agent shell must use the `[s]ig_pairwise` bracket
  trick, or the pattern matches the calling shell and kills it.

### Sources (online research behind Part 20)

- Genre, Kenny, Meyler & Timmermann (2013), Combining expert forecasts:
  can anything beat the simple average?, IJF 29(1) — few combination
  schemes beat the simple average; gains fail a reality check.
  https://www.sciencedirect.com/science/article/abs/pii/S016920701200088X
- Smith & Wallis (2009), A simple explanation of the forecast combination
  puzzle, OBES 71(3) — the estimation error of the weights can exceed the
  gain from leaving equal weights.
  https://onlinelibrary.wiley.com/doi/abs/10.1111/j.1468-0084.2008.00541.x
- DeMiguel, Garlappi & Uppal (2009), Optimal versus naive
  diversification, RFS 22(5) — none of 14 optimized schemes consistently
  beats 1/N out of sample.
- Rendle (2010), Factorization Machines, ICDM — dense pairwise
  interaction weights overfit under sparsity; factorize them.
  https://www.ismll.uni-hildesheim.de/pub/pdfs/Rendle2010FM.pdf
- Herbster & Warmuth (1998), Tracking the best expert, Machine Learning
  32 — Fixed-Share tracks the best expert per segment.
  https://link.springer.com/content/pdf/10.1023/A:1007424614876.pdf ;
  Freund, Schapire, Singer & Warmuth (1997), Using and combining
  predictors that specialize, STOC — specialists / sleeping experts.
- Koop & Korobilis (2012), Forecasting inflation using dynamic model
  averaging, International Economic Review 53(3).
  https://onlinelibrary.wiley.com/doi/abs/10.1111/j.1468-2354.2012.00704.x
- Bailey & López de Prado (2014), The deflated Sharpe ratio, JPM 40(5) —
  deflate the best in-sample result by the number (and variance) of
  trials. https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf
- Ding (2010), The fundamental law of active management: time series,
  SSRN 1625834; Ding & Martin (2017), … Redux, J. Empirical Finance 43 —
  a combination's IR depends on the IC covariance, not on breadth alone.
  https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1625834

### Files (temp_scripts)

`sig_pairwise_study.py` (readings, census, sweeps, sizing decomposition;
`--wide` = the universe pass, never completed), `sig_pairwise_optstudy.py`
(`--lo` = the cell lower bound, `--champ-fits` = the shipped-stack base,
`--resume`, `--no-global`), `sig_pairwise_compare.py` →
`sig_pairwise_compare.md`, `sig_pairwise_verdict.py` →
`sig_pairwise_verdict.txt`. Outputs: `sig_pairwise_results*.csv`,
`sig_pairwise_optstudy_{fits,results}*` (no suffix = [-10,10], `_pos` =
[0,10], `_champ` = the shipped stack).

Bootstrap addendum: `sig_boot_study.py` (exact-path re-measurement +
per-code path capture + the two bootstrap schemes, `--reps` / `--hp`;
its `sig_boot_core_test.py` unit-tests the pooled-path helpers) →
`sig_boot_results.csv` (per model × segment: point Calmar/ret/dd +
breadth + both CI pairs), `sig_boot_deltas.csv` (paired ΔCalmar +
block-length sensitivity), `sig_boot_summary.txt` (the doc-ready
tables).

## Part 18 — the param-set removal (2026-12-10): A/B/C → the fixed champion + the Set C lab

User-directed ("the three param sets look very messy, study if they can
just be removed ... ok to be aggressive in py sql and ui, then implement
the recommended param set up as minimal"). Production config is now the
FIXED champion; the trainer is an OFFLINE LAB over ONE structural set.

### The evidence (three independent lines)

1. **Production record**: since the 2026-11-19 train gate landed, EVERY
   portfolio study was rejected — "default retained" on runs 44–68
   (the only shipped rows ever were 2 oracle rows, inert by replay
   contract). The 9 pre-gate (2026-11-17/18) trained rows carried
   measured-inferior shapes (gate-OFF, hp grid edges) and were DELETED
   from `strategy.algo_configs` (one-time `temp_scripts/
   cleanup_stale_algo_configs.py`; 11 rows incl. the 2 oracle — 8,848
   default rows remain).
2. **The untouched-holdout re-run on the CURRENT 14-family portfolio**
   (`temp_scripts/sig_paramset_removal_study.py` +
   `sig_paramset_removal.csv`; dev 85% / holdout 15%,
   2025-11-26..2026-12-08): the exact production funnel re-derived a
   winner (tstat_bar1/gate255, seed 42) that TIED the champion on its
   own dev-OOS (calmar 0.469 vs 0.466) and collapsed on the holdout
   (ret −12.5% dd 32.4% calmar −0.386) while the untrained champion
   held (−6.9% / 25.1% / −0.274); the naive comb floored (−30.4% /
   47.2%). All holdout configs negative — an adverse long-only regime;
   the RANKING is the finding. Repeated the 2026-11-19 study's verdict
   (champion 1.63 vs every selection ≤ 1.01).
3. **The online literature** converged with Parts 3–12: the
   forecast-combination puzzle (Bates–Granger 1969 → Smith–Wallis 2009
   → Claeskens 2016; review arXiv:2205.04216) — covariance-estimated
   pairwise weight matrices lose to equal/diagonal weights OOS;
   DSR/PBO (Bailey & López de Prado, SSRN 2460551 / 2326253) — count
   every trial, carry the minimum; the defensible shapes are
   structural booleans + regime branches.

### The pairwise-matrix answer (measured, no)

Three genuine pairwise-matrix weight schemes were implemented causally
inside the production blend (champion conventions otherwise unchanged;
trailing 252 union rows, K=5 floor): thesis-cluster-equal (trailing
same-day same-side co-firing Jaccard → single-linkage clusters at the
Part-8 twin bar 0.5 → equal per cluster), inverse-degree (w ∝
1/(1+ΣJ)), and Bradley–Terry head-to-head strengths (completed-quality
comparisons, Zermelo). Verdict: NONE separates from the champion on the
untouched holdout (−6.3..−6.8% vs −6.9%, = noise) and all three buy
their extra full-series return with ~10–14pp MORE drawdown (47–51% vs
37.1%). Structural reason (Part 8): same-day family Jaccards are all
< 0.14 — the trailing pairwise matrix is nearly DIAGONAL; the diagonal
statistics are already the champion's t-stat weights. Pairwise/conflict
information is only useful as an explicit ABSTAIN (the no-action
overlay + reject tier already ship that shape).

### What was removed (py sql ui)

- **py**: `space.py` Set A/B machinery (`SET_A_EXEC_SPACE`,
  `SET_B_SPACE/_DEFAULTS/_GRID_STEPS`, `COMMON_SPACE`, suggesters,
  `set_b_grid`, `_repair_params`, `snap_categorical_params`) — Set C
  grid + `fixed_execution_params()` (imports `STRATEGY_PARAMS`
  min_holding_period, ONE source) remain; `objective.py`
  `evaluate_set_a` / Optuna closures / categorical snap; `trainer.py`
  Set A TPE / top-K extraction / Kelly (`analytical_kelly`, caps) /
  Set B grid → the minimal funnel (Set C grid → ONE OOS grading per
  candidate at the fixed params → final selection; PBO + train gate
  kept; loss tags `set_c_calmar`/`set_b_calmar` unchanged);
  `loss/omega.py` deleted; `KellyResult` + kelly fields deleted
  (DB column `training_runs.kelly` stays, written NULL);
  `backtester.AlgoBacktester` deleted (mixed-only); trainer `__main__`
  MIXED-ONLY (≥2 families; oracle rejected; `--trials`/`--seed`/
  `--params-json` args removed — accepted-and-ignored legacy `run()`
  arg kept for studies).
- **orchestration**: `strategy_weekend` tier = ONE step (the plain
  incremental index-universe run — the weekend catch-up; same
  `--algo` list as `strategy_daily` step 1); `strategy/weekend_run/`
  package + its service_config deleted; the trainer's service_config
  deleted (UI Train Model resolves by area prefix, not service_config);
  maintainer job docstrings/descriptions updated.
- **DB**: the 11 stale non-default `algo_configs` rows deleted (above).
- **UI**: `modelParamSets.ts` → the fixed-params + Set C metadata
  (SET_A/SET_B machinery dropped); `TrainConfigsDialog` settled view =
  two blocks (Fixed execution params / Set C); `trials` removed from
  the train plumbing (api-client `trainStrategyModel`, Express route +
  `runTrainingScript`, the page call).

### The recommended minimal setup (shipped)

- **Production config** = `DEFAULT_COMB` (tstat@252 + gate120 +
  U2/U3/U4 + no-action ON) + `conf_threshold 1.0` (2026-12-10
user-directed "update conf threshold to 1"; formerly 5.0 — the
run-18 study measured the neighborhood metrically inert, thr 2.5 ≡
5.0 identical trades, and only RAISING it to 20/50 hurt OOS, so the
loosening is evidence-tolerated) +
  `min_holding_period 5` — zero tuned params; every constant a repo
  convention.
- **The trainer** = the offline structural lab: Set C grid → OOS →
  **train gate** (the piece that protected production all along); a
  gate-passing row is the only way a trained config ever ships. Future
  lab proposals should stay STRUCTURAL (selection/gate/booleans) and
  re-validate on the wide universe (Part 10's acceptance bar) — never
  continuous per-family weights (Parts 3/5/12 + the pairwise verdict).
- Verified: fresh-interpreter import check (all touched modules +
  removed names gone + lazy names resolve; `fixed_execution_params`
  → `{'min_holding_period': 5}`); the UI Train Model path (see the
  run log replay + train-info gate verdict).

### Part 18 addendum (2026-12-10, later the same day): conf_threshold 1.0 + the remaining Set C

User-directed "update conf threshold to 1, summarize the remaining set C
setup, and update related skills and guides":

- **conf_threshold 5.0 → 1.0** — the ONE production constant is
  `SIGNAL_CONFIDENCE_THRESHOLD` (`_algo/tuning.py`; the collector's
  blend dust gate + the binary replay both fall back to it;
  `portfolio.py` `_TRAINED_PORTFOLIO_KEYS` lets a trained row override).
  The Set C grid axis (`space.SET_C_CONF_THRESHOLDS`) pins to the same
  1.0 and the trainer's dedupe tie-break + train-gate default single-
  source on it. Consequence: signals with blended |conf| in [1, 5) now
  fire instead of being zeroed — a LOOSENING, the direction the
  evidence tolerates (run 18: thr 2.5 ≡ 5.0 identical trades — the
  blended confidences rarely land in that band; only thr 20/50 hurt
  OOS). Config-fingerprint consequence: the resolved params of every
  portfolio run change, so the next incremental nightly starts NEW runs
  (old runs kept inactive) — the designed config-change behavior.
  Display mirrors updated: `modelParamSets.ts`
  (`FIXED_PARAM_KEYS` note + `CHAMPION_FALLBACK_PARAMS_MIXED`) and
  `TrainConfigsDialog`'s champion fallback cell.

- **The remaining Set C setup (the trainer's whole searched space)** —
  `space.set_c_comb_grid`, one exhaustive curated STRUCTURAL grid:
  - Axes: weight mode {tstat, tstat_bar1, mean_bar, equal, ewma} ×
    regime gate {120, 255, OFF} × vol-state {ON, OFF} × conf_threshold
    {1.0 — pinned} = **30 base cells**, ×2 with live reject-tier rows
    (family-local same-side self-suppression twin) and ×2 with live
    no-action marks (marked-fired-day suppression twin) → up to 120.
    Pinned ON: quantile evidence sizing, equity guard. Pinned OFF:
    breadth, ad-hoc actions (until the module beats the no-overlay OOS
    Calmar bar), cross-family offsets (measured harmful, structurally
    absent).
  - Funnel: exhaustive IS grading (Calmar + official-risk tiebreak) →
    structural dedupe (thr collapses; ties prefer the pinned thr) →
    gate-diverse top-5 (each gate family's best variant takes a slot —
    IS prunes WITHIN a thesis) → ONE OOS grading per candidate at the
    FIXED execution params (min_holding_period 5 from STRATEGY_PARAMS)
    → final selection → **untouched-tail train gate** vs the fixed
    champion (gate 120 + tstat@252 + U1-U4 + no-action ON, conf 1.0,
    hp 5). A ship requires a STRICT gate pass; ties retain the default.
  - Production config when nothing ships (the standing state): the
    fixed champion — `DEFAULT_COMB` + conf_threshold 1.0 +
    min_holding_period 5. Zero tuned parameters; the trainer is the
    offline lab that must EARN every deviation through the gate.

## Part 19 — Set C refactored to the best-practice conflicting-signal form (2026-12-10)

User-directed ("go online gather info about multiple conflicting signal
training optimization, and refactor the set C to as industry best
practice"). The online evidence converged with the repo's own Parts
3-12 and the grid collapsed accordingly (``space.py``):

### What the research said (citations in the module docstring)

- **Regime-first is the strongest conflicting-signal structure** —
  regime detection BEFORE weighting/selection, with persistence as ONE
  discrete parameter: jump models with a transition penalty beat HMM
  switching OOS with costs (Sharpe 0.78 vs 0.51, ~5x lower turnover;
  churn is why regime systems fail live) [P arXiv:2402.05272]; plain
  moving-average timing survives international replication [P
  Han/Yang/Zhou]. Matches the repo's regime-matched gate (Part 3) —
  the thesis gate stays the PRIMARY axis.
- **Meta-labeling is the canonical take-vs-skip conflict answer**
  (secondary model on the primary's metadata: side, confidence,
  disagreement count, vol), with the threshold tuned on purged,
  embargoed OOS — an arbitrary cutoff is the documented failure mode
  [P AFML; P Hudson & Thames]. Part 5 M1 measured it lifting the
  winner's weakest segment (IS 0.31→1.02 on reg120). The strongest
  NEXT axis — joins only with a production port + new measured
  evidence, one axis per cycle.
- **Conflict → abstain, not weights**: conservative-prediction
  abstention maps to "no trade" [P arXiv:2310.11815]; Dempster-Shafer
  assigns conflict to belief SETS (abstain) [P Sentz & Ferson]. The
  repo's no-action/reject availability twins ARE that shape — kept;
  pairwise conflict matrices: no credible OOS evidence [negative],
  and raising the disagreement dust threshold measured harmful
  (Part 3) — a conflict-dust axis is explicitly excluded.
- **Weight-estimator search is negative-EV**: the forecast-combination
  puzzle (equal beats estimated OOS; estimation-error variance —
  Stock & Watson 2004, Smith & Wallis 2009, Claeskens 2016) plus
  DSR/PBO trial-count discipline (expected max Sharpe ≈ 3.26 after
  1,000 null trials; every cell searched inflates the bar — Bailey &
  López de Prado). Matches Parts 3/5/12 (tuned weights never beat
  equal/keeper OOS; tstat ≈ mean ≈ sharpe within noise).
- **Protocol**: selection on OOS only; the untouched holdout is touched
  EXACTLY once vs the fixed champion — a holdout failure ships the
  champion, never a re-search (a reused holdout is a selection set);
  PBO/DSR are reported diagnostics on a small curated grid, not
  vetoes; Calmar-primary + risk tiebreak defensible for long-only.

### The refactored grid (Set C v2, ``space.py``)

| axis | was | now | why |
|---|---|---|---|
| weight mode | tstat, tstat_bar1, mean_bar, equal, ewma | **tstat, equal** | keeper + null control; the other 3 stay legal `WeightsCfg` values for lab studies, out of the search |
| gate window | 120, 255, off | **120, off** | measured-best + control; 255's OOS-stage wins never survived the untouched gate in either funnel replica (11-19, 12-10) |
| vol-state | on, off | on, off | keeper + control (unchanged) |
| conf_threshold | pinned 1.0 | pinned 1.0 | user-directed pin, unchanged |
| abstain twins | availability-gated | availability-gated | conflict→abstain is the measured shape; evidence-gated, not free |

Trial budget: 8 base cells → 16 with no-action marks (the standing
state) → 32 with reject marks too; the former grid was 30/60/120 — a
3.75× trial reduction per the DSR discipline. The shipped champion
(tstat/gate120/U3-on) REMAINS in the grid, so a gate win is a real
improvement over it, not a regression against an unreachable point.

Plus: ``attach_pbo`` now logs an explicit WARNING at PBO > 0.5
(diagnostic visibility — never a veto; the untouched-tail gate stays
the only ship decision). Ship rule unchanged. UI caption updated
(tstat/equal × 120/OFF). Verified: grid-shape check (8/16/32, champion
cell present), import check, tsc/eslint, and a UI Train Model run on
the refactored grid (run #70).

## Part 22 — the training-loss reliability study (2026-12-10): why "Train Model" shows no decay, and what actually transfers

User question after run #71 (UI, 000001, the 16-cell v2 grid): "actually
run the model config and check training loss, should be able to see
smooth decay; otherwise the training is bad, restudy training design and
param set". This part is MEASUREMENT only — nothing in production was
changed; the proposals at the end are pending user confirmation.

### Method (all with the production machinery, DB read-only)

Scripts `temp_scripts/sig_train_loss_{landscape,meta,meta_scores,meta_econ,analysis}.py`
(+ `run_loss_shards.sh`); outputs and charts under
`temp_scripts/sig_trainloss/` (`analysis_summary.txt` is the ledger).
Scope = the 10 TEST indices, the 14-family portfolio, the trainer's own
positional split (IS = first 68% of rows, untouched gate = last 15%),
the trainer's own `_run_backtests` / `_aggregate` / `CALMAR_LOSS`. The
landscape = the full 60-cell structural grid (5 weight modes × gate
{120, 255, off} × vol-state × no-action) + the exact champion + its
no-trim twin, 124 evaluations; the offline pooled paths reproduce the
production bundles to 9e-07, and g00 on 000001 reproduces run #71's
trial 0 exactly.

### Finding 1 — no decay is possible, by construction

The trainer is an EXHAUSTIVE SCAN: one loss per cell, no optimizer, no
state carried between trials. "Best ↓" is a running MINIMUM — run #71's
curve sits inside the band a RANDOM cell order produces at 16/16
positions (chart_A_trace). The apparent downward drift is the nested
enumeration (tstat block first and lowest; Spearman(order, loss) +0.47).
A decaying loss belongs to an iteratively FITTED model.

### Finding 2 — in-sample the loss is consistent; out-of-sample it reverses

Pooled over the 10 indices (rank correlation over cells):

| | 16 shipped cells | 60 cells |
|---|---|---|
| split-half across indices (IS) | +0.74 | +0.60 |
| split-half across time (IS halves / quarters) | +0.70 / +0.42 | +0.36 / +0.30 |
| **IS → untouched gate (pooled Calmar)** | **−0.34** | **−0.45** |

- IS Calmar differences are RETURN differences (−11.5%..+5.1% across
  the 60 cells at DD 22–31%); on the gate every grid cell loses (−20%
  to −26% at DD 40–47%) and the return order inverts: the IS-best cell
  (tstat_bar1/gate 255, +0.214) is gate-worst (−0.563).
- Noise vs signal: bootstrap SE of one cell's pooled IS Calmar 0.227 vs
  sd across cells 0.153 and median pairwise gap 0.159 — single-cell
  comparisons do not resolve at 10 indices.
- Learning curve of the selection (select on k indices' IS with the
  trainer's preference, score on the gate): regret vs the champion is
  positive at EVERY k and grows — same indices +0.051 (k=1) → +0.092
  (k=9), held-out +0.086 → +0.112; vs the no-trim default still
  +0.017 → +0.065 / +0.060 → +0.085. Winner's curse +0.41 → +0.74.
- The UI's single-index flow: the IS-selected cell beats the champion
  on that index's own gate in 2/10 indices (mean regret +0.033).
- CSCV PBO of the 16-cell grid: 0.24 (block return) / 0.34 (block
  Calmar).
- Per-trade edge is INDEX-specific: each index's mean per-exit t over
  all 60 cells runs +9.5 (000015) … −6.8 (931071) while the sd across
  cells inside an index is 1.14; index-pair rank correlation of the
  60-cell t-ranking averages −0.05 (min −0.88). There is no shared
  per-trade optimum to learn.

→ Every "default retained" gate verdict was the gate being RIGHT: a
Calmar-argmax over ≤32 structural cells on one index cannot find a
config better than the champion. This is a property of the problem, not
a trainer bug. Breadth does not rescue the selection (more indices make
it converge on the IS-best = gate-worst cell).

### Finding 3 — per-axis replication (pooled Calmar effect, on − off, IS vs gate)

| axis | pairs | IS | gate | sign agreement | verdict |
|---|---|---|---|---|---|
| regime gate 120 vs off | 20 | +0.145 | +0.040 | 20/20, corr +0.54 | replicates — keep |
| vol-state on vs off | 30 | +0.032 | +0.032 | 30/30 | replicates, small — keep |
| no-action on vs off | 30 | +0.006 | +0.002 | 30/30 (≈0) | INERT — doubles trials for nothing |
| regime gate 255 vs 120 | 20 | +0.029 | −0.040 | 0/20 | flips — dropping it (v2) was right |
| weight tstat vs equal | 12 | +0.216 | −0.049 | 0/12 | flips — the LARGEST in-sample effect does not transfer |
| ad-hoc trim on vs off (champion comb) | — | see below | see below | both segments | replicates — but the grid pins it OFF |

The ad-hoc trim is the one component that helps in both segments at
both thresholds: thr 1.0 IS Calmar +0.123 vs +0.012, gate −0.475
(−16.5% / DD 34.8%) vs −0.503 (−21.1% / 42.0%); thr 5.0 IS +0.383 vs
+0.186 (DD 22.4% vs 27.2%), gate −0.270 (−6.7% / 25.0%) vs −0.323
(−9.3% / 28.8%). It has no fitted parameters, so both segments are
honest for it. `space.set_c_comb_grid` pins `adhoc_actions` OFF while
the champion runs it ON — so the champion's exact cell is NOT in the
grid (correcting Part 19's "champion cell present": only the trim-less
twin is), and the train gate weighs trim-less candidates against a
trimmed champion.

### Finding 4 — the blend threshold: 1.0 is the worst point measured (corrects the Part 18 addendum premise)

Champion comb, 10 test indices pooled:

| thr | IS Calmar | IS ret | IS DD | IS dec | gate Calmar | gate ret | gate DD | gate dec |
|---|---|---|---|---|---|---|---|---|
| 1.0 | +0.123 | +2.9% | 23.2% | 2952 | −0.475 | −16.5% | 34.8% | 919 |
| 2.0 | +0.207 | +4.7% | 22.8% | 2740 | −0.445 | −13.9% | 31.2% | 848 |
| 3.0 | +0.238 | +5.3% | 22.1% | 2494 | −0.386 | −11.0% | 28.5% | 770 |
| 5.0 | +0.383 | +8.6% | 22.4% | 1974 | −0.270 | −6.7% | 25.0% | 638 |
| 8.0 | +0.285 | +6.6% | 23.3% | 1251 | −0.419 | −12.9% | 30.8% | 275 |

Lowering 5.0 → 1.0 adds ~50% decisions and is monotonically worse on
BOTH segments — and not by dilution alone: in-sample profit +286 → +115
on ~20% MORE deployed capital, gate loss −169 → −465 (absolute P&L;
return −5.7 pts in-sample, −9.8 pts on the gate; gate DD crosses the
trainer's own 25% cap). The Part 18 addendum's premise
("blended confidences rarely land in [1, 5)", from the single-index
run-18 study) does not hold on the 14-family portfolio: at 1.0 a third
of all decisions sit in that band. The 5.0 gate row reproduces the Part
18 removal study's holdout (−6.9% / 25.1% / −0.274) independently.
Because every landscape cell ran at 1.0, the pooled grid sits almost
entirely in the DD-penalty band (IS 12/16 and 44/60 cells over the cap,
gate 16/16 and 60/60).

### Finding 5 — where a real training curve exists (and where it stops paying)

- A logistic take/skip meta-label on FAMILY EVENTS (label = sign-aligned
  forward 0/3/5/10/20-row blend > 0; features = family identity, side,
  confidence, same/opposite counts, trend) has genuine fitted-model
  curves: capacity curve train 0.667 → 0.601 while validation bottoms at
  0.634 at 50 boosting rounds then rises to 0.655 (the overfitting
  U); and a BREADTH learning curve — fit on m indices, score the other
  indices' gate events: AUC 0.614 (m=1) → 0.646 → 0.649 → 0.666 (m=5) →
  0.665 (m=7). Skill is modest and real: OOS AUC 0.582 [0.557, 0.605],
  gate 0.670 [0.644, 0.696]; within side BUY 0.636–0.659, SELL
  0.663–0.719; gain over the prior log-loss −0.045 [−0.054, −0.035] on
  the gate (9/10 indices), −0.011 [−0.020, −0.000] on OOS (6/10). It
  comes from event + family identity alone (gate AUC 0.675; market-state
  features alone 0.535, adding them gains nothing).
- But it does NOT translate into strategy profit by naive event
  skipping (`sig_train_loss_meta_econ.py`: disliked family events nulled
  before the trainer's split + backtest; the no-filter control
  reproduces the champion bundle to 0.0e+00). At thr 5.0 the gate
  Calmar moves −0.270 → −0.271 / −0.258 / −0.242 / −0.198 for cutoffs
  0.40 / 0.50 / 0.60 / 0.70 only by trading less (gate DD 25.0% →
  26.6%, in-sample return +8.6% → +2.8%); better on 6 / 2 / 6 / 4 of 10
  indices. At thr 1.0 it recovers part of the low-threshold damage
  (gate −16.5% → −9.3% at 0.70) — again by exposure. A hit-rate label
  is the wrong target for a strategy whose edge is payoff asymmetry;
  the honest next study is TRADE-level meta-labeling (label = the
  strategy's own trade outcome on the champion's decisions, purged /
  embargoed CV). No production port is justified by this evidence.

### Corrections to earlier parts

- Part 18 addendum: the 5.0 → 1.0 loosening is NOT evidence-tolerated —
  measured harmful on both segments (Finding 4).
- Part 19: "the champion cell remains in the grid" holds only for the
  trim-less twin; the ad-hoc trim is pinned OFF in the grid (Finding 3).
- Part 19 / Part 5 M1: meta-labeling's measured edge is event-level
  only; a strategy-level port has NOT been demonstrated (Finding 5).

### Rules this study fixes (apply from now on)

- Never read "Best ↓" in the Training Logs as a converging training
  loss; it is the running minimum of a finite scan.
- A grid axis earns its place only with an IS → untouched-gate
  replication test on the pooled TEST scope (sign agreement across its
  toggle pairs) — the acceptance bar for every future axis.
- Any change to `SIGNAL_CONFIDENCE_THRESHOLD` (or any blend constant)
  needs the pooled threshold sweep on the TEST scope first — a
  single-index neighborhood study does not generalize to the portfolio.
- The 25% DD cap is unreachable at pooled scope when the gate is an
  adverse long-only regime: read pooled runs by RANKING, never by the
  absolute loss.

### Proposals — PENDING user confirmation (none implemented)

- **P1** restore `conf_threshold` to 5.0 (reverses the user's own
  2026-12-10 direction — hence not done unilaterally).
- **P2** Set C → the replication-confirmed axes only: weight mode
  {tstat, equal} × gate {120, off} × vol-state {on, off} × ad-hoc trim
  {on, off}; no-action pinned (inert). 16 cells, every axis a real,
  replicating choice, champion's exact cell inside the grid.
- **P3** present the run as what it is: a structural confirmation with
  the per-axis IS-vs-gate replication table and PBO, not an
  optimization with a loss curve.
- **P4 (optional study, not a change)** trade-level meta-labeling as in
  Finding 5.

## Part 23 — the weight matrix is the ONE param (2026-12-10): the param set replaced by the pairwise weight matrix

User direction, in the order it was given: "study singleton strategy,
totally remove the signals param set, but just create a pairwise weight
matrix to optimize, in the weight matrix set non-diagonal entries to
zeros, only keep diagonal to [trained values], the optimization training
will be only training these params" → "let make it easy, can only choose
from 0.0, 0.5, 1.0, 2.0" → the blend is plain matrix-only netting →
"keep Kelly/optuna and training optimization … should be adaptive to the
num input signal types, only replace param set with a new naive matrix
to begin with" → "there should be only one param set" → "remove the
legacy and old naming, keep training method, refactor to center about
the new matrix param" → "let matrix be the default, and run it, and on
UI model config do refactor study how to show the matrix config and
training step and choices" → "do not need additional weights.mode, for
matrix on all diagonal entry to 1.0, it is equal, do not over-complicate
the design". This part is the CURRENT design. It supersedes the trainer
descriptions of Parts 14–19 (Set A / Set B / Set C — keep them as the
measurement record) and Part 22's proposals P2 / P3; P1 (conf_threshold
5.0) had already landed the same day.

### The param (`_comb/data_definitions/weight_matrix.py`)

- Shape: a square matrix over the portfolio's signal families,
  `{families: [...], values: {row: {col: weight}}}`. Only the DIAGONAL
  is non-zero — cell `(f, f)` is family `f`'s weight; a non-zero
  off-diagonal entry fails validation, and so does a diagonal entry
  outside the vocabulary (`extra="forbid"`; a stale shape such as the
  former weight-mode group must NOT coerce silently into the naive
  matrix).
- Vocabulary: `MATRIX_WEIGHT_LEVELS = (0.0, 0.5, 1.0, 2.0)` — family off
  / half weight / unit weight / double weight. N families give `4 ** N`
  diagonals (2 → 16, 3 → 64, 4 → 256, 9 → 262,144, 14 → 268 M).
- The blend (`_comb/pipeline.py` stage 5 — the ONLY stage the default
  runs): `conf = Σ wᵢ·sigᵢ / Σ wᵢ`, clipped ±100, netted by sign. A
  weight of 0 switches the family off; only the RATIOS between weights
  matter ((1, 2) ≡ (0.5, 1)); an all-zero diagonal never trades (conf
  0). The `__MIX__` reason carries each family's weight and share.
- The NAIVE matrix: every diagonal entry 1.0 — the plain equal-weight
  average, i.e. exactly the pre-matrix equal blend. It is the starting
  point of every training (trial 0), the gate's benchmark and the
  production default. An EMPTY matrix (`WeightMatrix()` — no families)
  IS the naive matrix over whatever families a run selects; that is
  what the default config stores.
- There is deliberately NO weight mode / kind flag next to the matrix:
  the matrix alone says everything (an identity matrix is "equal").

### What changed, what stayed

- **Schema** (`_comb/config.py`): `params.comb.weights` is the matrix
  itself. The weight-mode group (tstat / equal / ewma …), `_comb/edge.py`
  and the per-date weight table (`data_definitions/weight_table.py`)
  are deleted. `DEFAULT_COMB = CombParams()` — the naive matrix with
  EVERY optional stage OFF (regime gate, evidence sizing, vol-state,
  equity guard, breadth finishing, the self-proposed trim, reject,
  no-action). The stages keep their code and their on/off switches
  (`--comb-json`, a hand-authored row); nothing new was added.
  `PARAMS_VERSION = 6`; a stored pre-matrix weight-mode group fails the
  matrix schema and `coerce_comb` falls back to the naive matrix with a
  logged warning.
- **Trainer** (`_optm_engine/`): `NestedTrainer` → `MatrixTrainer`
  (`training/trainer.py`), `space.py` → `param_set.py`
  (`MatrixParamSet`), the grading named by span (`objective.py`
  `grade_search` / `grade_oos` / `in_sample_returns`). Optuna, the
  Omega loss (`loss/omega.py`) and the analytical Kelly are back; the
  old grid result class and the structure check are gone. The package
  name `_optm_engine` stays — it is the entry point the UI submits.
  The five steps and the gate are the Part 1 table.
- **Search budget — adaptive to the number of families**
  (`MatrixParamSet.auto_trials`): every matrix when the space is at
  most `EXHAUSTIVE_MAX = 64` (a complete search — no sampler can beat
  it; the naive matrix first, the rest in level order); above that
  `max(MIN_AUTO_TRIALS 60, TRIALS_PER_FAMILY 12 × N)` TPE trials (4 →
  60, 8 → 96, 9 → 108, 14 → 168), never more than the space.
  `--trials` overrides, `--seed` reproduces a TPE run. The UI passes
  neither. At least TWO families are required, and `oracle` is
  rejected: a 1×1 matrix has no effect once the blend normalizes by
  the weight sum.
- **Everything else is FIXED, never searched** (`param_set.py`): the
  blend `conf_threshold` (`_algo.tuning.SIGNAL_CONFIDENCE_THRESHOLD`,
  5.0) and the execution params (`strategy.singleton_trading
  .STRATEGY_PARAMS` → `min_holding_period` 5). A tried cell is
  `{"comb": <CombParams dump with the matrix>, "conf_threshold": 5.0}`
  plus the fixed execution key — what a trained row stores.
- **Top-K** collapses rescaled duplicates by the scale-invariant key
  (`effective_key` — the rounded shares; `select_finalists`), so every
  finalist is a distinct blend.
- **Kelly is reported only.** The engine sizes a BUY by its confidence
  and never reads `buy_notional`, so the Kelly fraction enters no
  grade — it is a suggested size on the finalist's in-sample trades
  (f* = μ/σ² → cap 20% → × 0.25; under 3 trades → no size).
- **Ship rule** (`__main__.py`): `ship = gate_pass is not False`. On a
  gate PASS the trained row is upserted (FT-less `portfolio:<families>`
  name) and the post-training `strategy.singleton_trading --force` run
  follows; on a FAIL nothing is written and nothing runs.

### DB (`database/sql/strategy/training_trials.sql`, `training_runs.sql`)

- `training_trials` REBUILT — one row per tried matrix:
  `run_id, trial_no, matrix, search_metrics, search_loss,
  constraint_ok, no_trades, oos_metrics` (finalists only); PK
  `(run_id, trial_no)`, 8 hash partitions on `run_id`, index
  `(run_id, search_loss)`. `loss_type` and `grid_idx` are gone.
- `training_runs` renamed: `best_a_metrics → search_metrics`,
  `best_b_metrics → oos_metrics`, `full_series_metrics → report`
  (`{full_series, gate, pbo}`), `grid_size → space_size`; added
  `winner_matrix`; dropped `best_a_params` / `best_b_params`.
- One-time migration `temp_scripts/migrate_matrix_trainer_schema.py`:
  the old-shape data was exported FIRST to
  `temp_scripts/db_backups/training_history_pre_matrix_20261210.json`
  (22 MB: 70 run rows + 28,141 trial rows); run headers stay (status,
  dates, `log_text`), their trial rows were dropped.
  INCIDENT: the first attempt renamed the old table aside and recreated
  it, but the old PK constraint name (`pk_training_trials`) came along
  → `DuplicateTable`, and `get_db_connection()` is AUTOCOMMIT, so the
  rename had already committed (a half-migrated state). The rewrite runs
  in a real transaction (`conn.autocommit = False`, `SET lock_timeout`),
  DROPs the old table, applies the canonical DDL, re-applies only the
  `COMMENT ON` statements of the two other files, self-verifies the PK
  / index / 8 children, and is a no-op when re-run. The same clash was
  latent for `idx_training_trials_run` (`IF NOT EXISTS` would have
  skipped it).
- The two `database/sql_views/strategy/train-history/*.sql` templates
  and `data_viz/api/services/strategy/train-history.ts` read the new
  shape.

### UI (`data_viz/src/strategy/singleton/`)

- `weightMatrix.ts` (new; replaces `modelParamSets.ts`) — readers,
  labels and the display metadata of the matrix: `parseWeightMatrix`,
  `weightsOf` (the mirror of `WeightMatrix.weights_of`), `sharesOf`,
  `effectiveKey`, `isNaiveWeights`, `activeMatrix` (the matrix the NEXT
  run blends with: the trained row's, else the naive one),
  `MATRIX_LEVELS_TEXT`, `FIXED_PARAM_KEYS`, `TRAINING_STEP_INFO` (the
  tiles' popovers that explain Optuna / Omega / Calmar / Kelly / the
  gate). It is never a source of config values.
- Model Configs (`TrainConfigsDialog.tsx`): TRAINING STEPS strip of the
  latest run → the WEIGHT MATRIX grid (one row per family, the diagonal
  cells, a share row `share · Σ N.n`) → CHOICES → FIXED PARAMS → raw
  JSON → the default / trained config cards. A single-family or oracle
  selection shows an info alert instead (nothing to train).
- Training Logs (`TrainLogsDialog.tsx`): run selector → the steps strip
  → ONE table of TRIED MATRICES (trial, one weight column per family,
  then the in-sample Omega columns, then the out-of-sample Calmar
  columns for the finalists; the winner row selected). The Set A / Set
  C / finalists / Structure tabs are gone. A pre-matrix run keeps its
  header and lists no matrices.
- `TrainRunReport.tsx` `TrainingSteps` renders both strips: five tiles
  Search → Top-K → Kelly → Grade → Gate with the gate verdict chip
  (TRAINED MATRIX SHIPPED / NAIVE MATRIX RETAINED) and the PBO line; it
  also renders "not run yet" so the method is shown where the user
  decides to click.
- Shared kit: `StepStrip` (`src/shared/components/step-strip/`) is new
  — `MacroChainStrip` was re-pointed onto it (DOM identical);
  `ExpandedTable` gained an optional `cellPx` (compact cells for wide
  matrices). Run-history labels read `matrix naive` / `matrix
  <diagonal>`; pre-matrix rows read `comb <mode> (pre-matrix)`.

### Production effect

- Every MIXED portfolio (index, stock, debt) runs the NAIVE matrix —
  the equal blend — until a matrix ships from Train Model. No stored
  `algo_configs` row carried a `comb` block at the time of the change
  (8,848 rows, all defaults), so nothing else moved.
- The default stack's optional stages are OFF in production from
  2026-12-10. The last COMMITTED default (params_version 4) ran the
  regime gate, evidence sizing, equity guard, vol-state, the ad-hoc
  trim and the no-action overlay ON (reject and breadth OFF), and the
  same-day "fixed champion" that preceded the matrix kept that shape
  (gate 120 + tstat@252 + U1–U4 + no-action, Part 19). They can be
  re-enabled per run (`--comb-json`) or per config row, never by the
  trainer.
- Single-family (BINARY) runs and the portfolio's Phase 1 sub-algo runs
  use a binary collector with no comb block — the matrix shapes ONLY
  the blended portfolio run.
- A changed default config is a changed fingerprint: the first run after
  the change starts a NEW portfolio run per code and keeps the old one
  as inactive history. (The same applies to the nightly portfolio
  NAME: the index universe's live runs sat under the former 11-family
  name — `options_vix` / `options_wall` were removed 2026-12-09 — so
  the 9-family name had no runs and every code came out `new`; the
  old-name runs are untouched, still active under their own name.)

### Verification (2026-12-10, from the UI)

- Import check of 39 modules + 4 facades green. Two runtime crashes
  that only a real run shows: `NameError: c` in the Kelly log line and
  an undefined `sec_type` in the post-training run path — both fixed,
  pyflakes clean on the touched modules.
- `GET /singleton/train-info`: trial order, trial 0 = naive,
  off-diagonal 0, rescaled duplicates identical, graded rows = the
  finalist count, gate block present.
- Index 000001, Train Model (all three kept the naive matrix):

| run | families | tried / space | distinct | winner | OOS Calmar | gate: trained vs naive (Calmar) | verdict |
|---|---|---|---|---|---|---|---|
| #74 | 2 (ma_cross, macd) | 16 / 16 — complete | 8 | #7 `[0.5 · 1]` | 2.139 | −0.446 vs −0.337 | naive retained |
| #75 | 9 | 108 / 262,144 TPE | 68 | #39 `[2 2 0 1 1 1 2 2 0.5]` | 5.525 | −0.870 vs −0.864 | naive retained |
| #76 | 14 (the user's own run) | 168 / 268 M TPE | 100 | #97 | 5.713 | −0.845 vs −0.816 | naive retained |

  In every run NO matrix passed the 55% positive-months rule
  in-sample (the winners sit at 37.5–50%), so the search ranked by the
  deficit; the OOS Calmar looked excellent and the untouched tail said
  otherwise — the Part 22 finding again. The 2-family space contains the
  all-zero matrix (1 no-trade trial). TPE re-proposed an identical
  matrix four times in #75 (trials 101–104) — no duplicate detection.
- Single-code incremental run (000001, 9 families, the ▼ button):
  `weights=matrix(naive, 0 families)`, every stage off, every family's
  `__MIX__` share 1/9, new run 37377 (`params_version` 6).
- **The universe run** — `strategy_daily` step 1 triggered from
  `/config/orchestration` at 13:53 (the per-step Run button; monitor
  audit + heartbeat caught it), normal exit after 34 min. Portfolio
  step: 523 codes → `up_to_date 1, new 508` (14 without bars), 185,053
  decisions + 817,141 daily rows; the risk pass re-scored 4,658 runs.
  Verified afterwards: 509 active runs under the 9-family name, every
  one `params_version` 6 with the empty (naive) matrix and no stage
  on; 509 risk rows; the `__MIX__` reason on 000300 / 000688 / 931071
  shows each family at weight 0.1111 (two families at 100 blend to
  22.22). The Run selector reads `matrix naive · v6 · mhp 5` for the
  new run and `comb tstat (pre-matrix) · v5` for the old one.
  Two things in that run are NOT the matrix's doing, and are expected
  on a first pass after the day's other changes: the single-family
  `bollinger` / `ma_cross` runs came out `new` for 476 / 494 codes
  because their live runs still carried the Set A/B trained keys of
  the 11 rows the morning's cleanup deleted (the loader is unchanged);
  and `momentum` (261 codes) / `crowdedness` (54) were rebuilt in
  place at unchanged params — their recompute no longer matched the
  stored rows, which is the signal sources revising history since the
  2026-12-08 run (the routine stored-head rebuild: 4–40 per family on
  that run, 3–12 on 2026-12-05 — more here because two nights of
  analysis had accumulated).
- `npm run check` + eslint clean; both dialogs checked in dark and
  light; the Macro chain strip unchanged after the `StepStrip` move.

### Cautions for the next change

- **Which security a shipped matrix reaches.** The UI trains ONE
  security and upserts the row for that security only, while
  `portfolio_params` resolves a universe run's comb from the FIRST
  code's row of the run. A matrix therefore steers a universe run only
  if it was trained on that run's first code. Decide the intended scope
  (per security, or one matrix for the portfolio) before the first ship.
- **An unavailable gate ships ungated.** `--gate-frac 0`, or a gate
  tail under 60 rows for any code of the study, drops the gate and the
  winner ships on the OOS grade alone (logged as such).
- **The all-zero diagonal** is the one matrix that never trades (loss
  1000 — always ranked last). It can only reach the finalists when
  fewer than K distinct matrices trade.
- **"Best so far" in Training Logs is a running minimum** (Part 22
  rule): a complete search converges by construction, and a TPE search
  is the best of the tried ones — neither is a fitted model's loss.
- A single-family or oracle selection is rejected by Python, not
  disabled on the `Train Model` button.

## Part 24 — the TODAY KERNELS + the custom gate-only family (2026-12-13)

User-directed, verbatim: "add these kernel: only Today, one valuation
kernel (taking valuation data to scale cheapness, cheaper to increase
the confidence to buy, opposite for sell), one risk kernel (higher the
risk, less buy, opposite for sell), one position kernel (store a rolling
position that on low position to encourage buy, otherwise discourage buy
but more sell), then add custom signal to gate kernel (no accumulative
not added to history convolutional kernel)".

### What they are

Three TODAY KERNELS — confidence SCALERS that read today only. They are
not action sources (the gate stays the only one) and never feed a
history lag kernel: after the gate / history / amplify stage has
produced the base confidence, each kernel contributes a signed score
(−1..+1, 0 = no reading) and the weighted tilt

    tilt   = w_val · cheapness  −  w_risk · risk  −  w_pos · level
    conf   = base × (1 + tilt)   for a BUY
           = base × (1 − tilt)   for a SELL          (clipped ±100)

so a positive tilt (cheap / low risk / light book) makes a BUY bigger
and a SELL smaller; the opposite states do the opposite. A confidence
that leaves its own side floors at 0 — a tilt scales a decision down to
nothing but never flips its side. Each kernel has a WEIGHT in
KERNEL_WEIGHT_LEVELS; 0 = inert, and inert is the DEFAULT, so an
untrained kernel behaves exactly as before this part.

### Sources — what each kernel reads (`_kernel/sources.py`, `_kernel/fetch.py`)

- **VALUATION** — `analysis_signals.valuation.pct_rank` (the curve's
  own-history trailing percentile). Index / etf / stock default to the
  PE curve; debt to the policy-bank spread. `HIGH_IS_CHEAP` curves
  (spread_treasury, spread_policy, the equity-bond / bond-equity
  premiums) read mirrored: cheapness = 2·rank − 1; a PE-like curve
  reads 1 − 2·rank (a high PE percentile = expensive).
- **RISK** — `analysis_signals.risk.pct_rank` (default
  roof_floor_gap · range_position_252d): risk = 2·rank − 1 (a high
  percentile = risky).
- A kernel that NAMES a curve (`valuation_type` / `risk_type` +
  `risk_sub_type`) reads neutral when the frame carries another curve;
  `None` codes mean "the scope's default".
- The curves are read through `database/sql_views/strategy/kernel/
  {valuation_rank,risk_rank}.sql` (scope passed as an argument, no
  CASE) and carried as-of on the unified frame per code (forward fill;
  older than `STALE_BARS` = 63 bars → no reading). The first ~250 bars
  of a series carry no reading (the percentile's trailing window).
- **POSITION** — no table: the strategy's OWN rolling book, replayed
  bar by bar under the engine's own rules (`_kernel/position.py
  PositionTrack`, ONE host-numpy boundary):
  level = clip(2·lots / reference − 1, −1, +1), reference = max(one
  full lot, the trailing-252-bar PEAK of the held position). An empty
  book reads −1, a book at its trailing peak +1.

### Wiring (`algo_signal_collector.py`, `portfolio.py`)

`PortfolioRunner.portfolio_params` resolves the kernel and calls
`collector.set_kernel_sources_cfg(kernel)` BEFORE the fetch (the
runner's fetch callable carries no params). `_fetch_mixed` ends in
`_attach_kernel_sources`, which fetches the curves ONLY when the
kernel's valuation or risk weight is > 0 — the default path pays
nothing and logs `… amplify=1 today=off`; a live kernel logs
`today{valuation:0.5, risk:0.5, position:0.5}`. The blend is
`KernelPipeline.blend(df, families, conf_threshold=…,
min_holding_period=…)` — the position kernel needs both engine rules to
replay the book.

Evidence rides the `__MIX__` reason JSON as `kernel.today = {val, risk,
pos, tilt, scale}` (`scale` is the factor applied to THIS decision:
1 + tilt for a BUY, 1 − tilt for a SELL) and the human note gains
`· today tilt +0.32 ×1.32`.

### The trainer — Stage D (`_kernel/train/search.py`, `__main__.py`)

- STAGE ORDER is gate → history → amplify → **today**. Stage D sweeps
  one coordinate per today kernel whose SOURCE the study's frames carry
  (the trainer fetches with `KernelParams.sources_probe()` — both
  source kernels on — then keeps a kernel when its rank column has any
  reading; the position kernel always has data). Without any, the stage
  is SKIPPED with the reason "no today kernel has source data on this
  study's frames" and the Stage-C winner stands.
- Seed: the Stage-C winner with the today kernels inert. Same sweep
  mechanics and budget rule as A/B/C; trial labels `D s1 today[risk]=0.5`.
- The custom family (below) is today-only: it has a GATE coordinate and
  NO lag coordinate in any arrangement (`KernelSpace.accumulated` = the
  families minus `TODAY_ONLY_FAMILIES`); the full-naive baseline's lag
  rows never carry it.
- The whole search still ships only through the unchanged OOS gate vs
  the gate-only baseline (Calmar + block-bootstrap CI) — a today kernel
  reaches production only if the complete winner passes.

### The persisted shape (`_kernel/config.py`)

`KernelParams` gains `valuation` / `risk` / `position` blocks
(`ValuationKernelCfg(weight, valuation_type)`, `RiskKernelCfg(weight,
risk_type, risk_sub_type)`, `PositionKernelCfg(weight, window=252)`;
weights ≥ 0 and finite). `params_dump()` DROPS every today block whose
weight is 0, and `params_version` is 8 iff a block is carried, else 7.
Consequences: an all-inert kernel is the byte-identical v7 payload, so
the config FINGERPRINT of every untrained portfolio does not move and
its live run stays "up to date" (verified: the nightly comb on 000001,
run incrementally from the page, answered "up to date … written 0" for
all nine families and the comb). `coerce_kernel` never raises on a
stored row: absent / `null` / weight-0 / garbage blocks resolve inert
(one invalid block is dropped alone, the others survive).

### The custom family (`strategy/factors_and_algos/_custom/`)

`analysis_signals.custom_signals`' POSITIVE fires (confidence ≥ 0 — the
NO-ACTION rows stay out) as the selectable family `custom`
(`ALGO_REGISTRY["custom"]`, `ALGO_ABBR["custom"]` — the registry tier
beats the generic label-tier family algo, which read nothing for the
type). `strategy/kernel/custom_fires.sql` aggregates the day's fires
per (code, day, side); `_net` keeps the side with MORE fires (the
evidence of a representative fire rides along), an exact tie carries no
evidence and no signal. It is in the data-driven signal tag menu
(`strategy/signal-families/signal_families.sql` unions the fires), so
the page's default ALL selection carries it — 15 families on the index
scope. The nightly `--algo` lists were deliberately NOT changed.

### UI (`data_viz/src/strategy/`)

`KernelPayload` (+ the API mirror in `api/services/strategy/
train-history.ts`) carries optional `valuation?` / `risk?` / `position?`
blocks; `kernels.ts` reads them (`activeTodayKernels`, `hasTodayKernels`,
`fmtToday`) and `isNeutralKernel` is false once a today kernel is live.
The staged strip has SEVEN tiles (Stage D · Today between Amplify and
Grade; Grade / Ship gate renumbered 6 / 7) — TrainConfigsDialog is
`maxWidth="xl"` since (seven tiles at `lg` narrowed to ~135 px each).
TrainLogsDialog's Stage D panel reuses `StageDetail` + `sweepColumns`
with a `today` option (three today-weight columns under their own
group). The DecisionTable breakdown and the chart tooltip render the
today evidence through the shared `fmtTodayEvidence`.

### Verification (2026-12-13/14, through the real stack)

- `temp_scripts/kernel_today_check_2026-12-13.py` — 47/47: bit-identity
  of the blend with the today kernels inert vs the pre-change blend;
  the position tracker vs a brute-force oracle rebuilt from the engine's
  own decisions; tilt semantics; custom gate-only; the staged sweep on a
  stub study; the persisted shape. No `[cudf fallback]` line originates
  in the new modules (`CUDF_FALLBACK_TRACE=1` attributes each line to
  `file:line`).
- Train Model from the page, index 000001, `custom,ma_cross` → run
  #153: Stage A swept `gate[custom]`; Stage B had 5 lag coordinates, all
  `ma_cross`; Stage D ran 9 evaluations ("today kernels with data:
  valuation, risk, position"), none committed; ship gate FAIL → nothing
  upserted, and the stored `best_params` is the v7 payload (no today
  blocks).
- A real Run Strategy with a live today kernel (a TEMPORARY fixture
  config row on the throwaway key, built with the trainer's own
  `upsert_best_params`): `today{valuation:0.5, risk:0.5, position:0.5}`,
  370 decisions (194 BUY / 176 SELL), 369 carrying today evidence; the
  tooltip's numbers close (gate 33.33 × scale 0.672 = the BUY's 22.4);
  a read-only mirror of the run's compute path reproduces it exactly
  (inert: 362 decisions) with 0 evidence inconsistencies.

### Cautions for the next change

- **A UI verification run on a NON-nightly comb displaces that code's
  Portfolio row — and it does NOT heal at the next nightly.** The sync
  takes each code's newest ACTIVE comb run by `created_at`, and the
  nightly comb's run is extended / rebuilt IN PLACE (same seq, same
  `created_at`). Retire the verification's run the system's own way
  (`strategy_identity.is_active = FALSE` on the run and its children —
  `set_active.sql`; rows kept) and let the next singleton invocation's
  tail sync refresh the table.
- **Scaled-down SELLs become partial exits**, so later SELL signals keep
  firing as decisions: decision counts RISE under a live today kernel
  (362 → 370 above). Compare a today kernel by the OOS gate, not by
  trade count — and remember Part 3 / Part 2-D: a position overlay
  measured badly before; that is why these kernels ship only through
  the trainer.
- **`apply_signals` takes the family's UNSLICED frame.** On a
  boolean-sliced cudf frame the shared base's `pd.Series(conf,
  index=…).where(…)` leaves gathered rows NaN — a check-harness bug
  class that looks exactly like a sign inversion.
- **Script rewrites flip line endings.** Reading a CRLF source in Python
  text mode and writing it back turns it LF; edit sources with the edit
  tool (git normalizes the diff either way, but leave files as found).
- **In-app browser automation on an occluded page:** a hidden document
  runs no animation frames, so locator clicks time out at their
  actionability wait — a page-side `element.click()` on the
  snapshot-proven element still runs the page's own handler; ECharts
  needs `chart.getZr().flush()` to paint. `netstat` on Windows does not
  list the WSL cluster's listeners (`ss -ltnp` inside WSL does).

### Open decisions (the user's)

- Whether the nightly `--algo` lists should carry `custom` (the page's
  default selection already does).
- The default RISK curve's rows belong to the in-flight Risks work; a
  scope without them simply skips the risk kernel (Stage D names it).
- The custom NO-ACTION rows are not consumed by the strategy.

---

## Part 25 — Gate control, demand-based training, compute/CUDA & singleton run hooks (2026-12-14)

User-directed four-part study + refactor: (1) whether the multi-step
training process needs refactoring with the expanded kernel param space,
(2) hooking both Portfolio and Forecast up to the singleton run,
(3) compute optimization and ensuring CUDA usage, and (4) enforcing
that the gate kernel has ultimate control over whether a signal
triggers while history and the three today kernels act strictly as
amplifiers behind the gate.

### 1. Gate control vs amplification invariants (I1–I4)

Empirical check on real index data (`temp_scripts/singleton_study_2026-12-14.py`)
found two violations in the Part 21/24 blend:

- **Sub-threshold lift**: `fired = (gate_raw != 0)` let history add
  `amplify * hist_raw` onto a sub-threshold gate (`0 < |gate_raw| < 5.0`)
  and push it across `conf_threshold` — creating 32 extra trades on the
  shipped 14-family kernel and 105 on a skewed 10-family kernel.
- **Today-kernel veto**: scaling a fired decision by `(1 ± tilt)` could
  drop `|conf|` below `conf_threshold` (or to 0), cancelling 52–256
  already-fired gate signals on live today weights.

Both are now enforced as hard invariants in `_kernel/pipeline.py` and
`_kernel/position.py`:

- **I1 (gate alone triggers)**: `fired = |gate_raw| >= conf_threshold`
  (when `threshold > 0`, else `gate_raw != 0`). Neither history nor
  today kernels can lift a sub-threshold gate into a trade.
- **I2 (every fired gate trades)**: `_clamp_to_gate` clamps today-scaled
  magnitude on fired bars to `[conf_threshold, 100.0]` on the gate's own
  side — today kernels attenuate down to the threshold floor, never
  cancel/veto below it.
- **I3 (never flip side)**: no amplifier changes the sign of `gate_raw`.
- **I4 (magnitude-only + honest evidence)**: `kernel_scale` records
  `|conf| / |base|` (the actual applied factor after clamping), and
  `build_signal_reason` surfaces that applied scale in `kernel.today.scale`.

### 2. Demand-based staged trainer + evaluation reuse

With 15 families (15 gate coords + 70 history lag coords + 1 amplify +
3 today = 89 coords), equal-share budgeting (`remaining // stages_left`)
starved Stage B (210 evals/sweep) while stranding budget in Stage C
(6 evals total) and Stage D (9 evals/sweep). Refactored in
`_kernel/train/{search,evaluate}.py` and `algo_signal_collector.py`:

- **Demand-based stage caps** (`_stage_budget_end`): each stage receives
  `cap = min(max_sweeps * sweep_size, max(remaining - reserve, share))`,
  where `reserve` holds one full sweep for each remaining stage (falling
  back to equal shares on tight budgets so no stage is starved).
- **Single-pass 1-coord stages**: Stage C (`len(coords) == 1`) runs 1
  sweep instead of repeating an unchanged coordinate.
- **Exact mid-coordinate cap**: the budget check runs inside the
  candidate-value loop (`if self.n_evals >= budget_end: break`) so
  eval counts never overshoot `max_evals`.
- **Per-segment `FamilySignalCache`**: installed on `AlgoSignalCollector`
  per training segment so `algo.apply_signals` (previously 39% of eval
  time) computes each family once per segment instead of once per trial.
- **Exact `KernelStudy.memo`**: caches backtest + daily rows keyed on
  `(segment, engine_key, code, blake2b(signal_confidence))` so distinct
  kernel candidates that produce identical decision vectors skip the
  backtest entirely (54/402 hits on Train Model #154).
- **Search-only fast path**: IS search evals pass `search=True`,
  skipping `__MIX__` JSON reason serialization (`_no_reason`) and
  `official_risk_score` (18% of eval time; still computed on OOS and
  full-series grading).

### 3. Compute optimization & CUDA split

- **15-family signal stage stays on CUDA (`cudf.pandas`)**: verified via
  `temp_scripts/cuda_scale_probe_2026-12-14.py` — at 60 codes (101,220
  rows, 15 families), `apply_signals` + blend completes in **0.53 s**
  with GPU util reaching **22%** (mean 16%, VRAM +88 MiB) and **0**
  `[cudf fallback]` lines.
- **`KernelPipeline.blend()` → single host NumPy core**: the old
  ~200-op per-column cuDF/grouped_shift path ran below cuDF router
  breakeven and cost 277.6 ms/eval at 1,687 rows. Unwrapping `sig_*`
  once into host NumPy delivers **73.8×** speedup at 1,687 rows
  (3.8 ms), **49.3×** at 168k rows (123.8 ms), **8.8×** at 1.69M rows
  (901.6 ms), and **4.0×** even at 8.43M rows (5,389 ms vs 21,715 ms),
  bit-identical on gate-ruled bars with 0 `[cudf fallback]` lines.
- **`PositionTrack` → `@cached_njit` CPU numba**: sequential rolling
  book walk compiled in `_kernel/position.py` (`_position_walk_kernel`,
  array-backed monotonic deque, registered in `NumbaCache`). Kept on CPU
  numba rather than CuPy per the `cudf-dtypes` FMA parity rule for
  recursive threshold-gated float chains; exact parity vs Python twin.

### 4. Singleton run tail hooks — Portfolio + Forecast

- **Portfolio daily-guard bug fixed** (`strategy/portfolio/classify.py`):
  `classified_today()` previously queried `max(updated_at)::date`, which
  `bulk_upsert_async` did not bump on conflict, causing a ~13 s
  3,825-row re-classification on every singleton run. Now reads
  `max(classified_date)` and skips cleanly once classified today.
- **Forecast hooked to singleton tail** (`strategy/forecast_next_day/sync.py`,
  `strategy/singleton_trading/__main__.py`): `ForecastService` shares
  the per-code forecast core between the CLI and `ForecastSyncRunner`.
  At the tail of `singleton_trading` (right after `PortfolioSyncRunner`),
  `ForecastSyncRunner.sync_after_run` runs awaited and best-effort ONLY
  when the run's `strategy_name` matches the nightly portfolio
  (`StrategyFreshness.strategy_name(sec_type)`).
- **Narrow anchor-only purge**
  (`database/sql_writes/strategy/forecast_next_day/writer/forecast_next_day/purge_anchors.sql`):
  the hook purges ONLY `(code, anchor_date)` for the refreshed codes'
  current anchor (`purge="anchors"`), leaving earlier historical
  anchors intact. Never reuse the CLI's `--force` `purge_scope.sql`
  inside the run hook (the first draft did and dropped `index/000001`'s
  11 prior anchors before it was caught and narrowed).

### Verification (2026-12-14)

- `temp_scripts/kernel_gate_control_check_2026-12-14.py`: **58/58**
  checks passed (I1–I4 invariants, position walk, demand budget on both
  normal & tight budgets, exact cap, memo/cache parity, narrow purge).
- `temp_scripts/kernel_ab_2026-12-14.py`: **43/43** A/B checks passed
  (bit-identical gate-ruled output, njit==Python exact parity, 73.8×→4.0×
  blend speedups across 1.7k–8.43M rows, 0 fallback lines).
- `temp_scripts/cuda_scale_probe_2026-12-14.py`: 0.24 s (10 codes /
  16.9k rows) and 0.53 s (60 codes / 101.2k rows, GPU util 22% max,
  0 `[cudf fallback]` lines).
- **UI Train Model #154** (`index/000001`, 15 families, budget 400):
  89 s total (51 s search ≈ 125 ms/eval vs ~720 ms before; 36 s PBO/DSR),
  Stage A 135 evals (3 sweeps), Stage B 249 evals (full 210-eval sweep 1
  over all 70 coords), Stage C 6 evals (1 sweep), Stage D 9 evals,
  54/402 memo hits, gate FAIL → nothing shipped.
- **UI Run Strategy (incremental, `index/000300`)**: 2 s wall time,
  Portfolio classification skipped as current, Forecast hook refreshed
  33 rows in 1.0 s while preserving all 8 anchor groups (identical
  per-anchor counts before/after); Forecast page renders `run at
  2026-Dec-14 02:16:00` and `000300` rows. `tsc --noEmit` and `eslint`
  exit 0.

---

## Part 26 — the trainer on disk-cached numba / CUDA kernels (2026-12-14)

User-directed: "Double check training process and improve computation
efficiency for optimization and recall that numba and cudf cuda
presence, also add njit cache for compiled code reuse". Part 25 left the
per-trial evaluation on the collector + engine Python path (a whole-frame
merge per family per trial, per-bar Python loops, per-decision dicts, the
Sharpe tier); the 51 s search of run #154 was that path. The search now
runs on compiled kernels that are bit-identical to it.

### Where each stage runs (and why)

| stage | backend | why |
|---|---|---|
| family signals (`algo.apply_signals`) | GPU — `cudf.pandas` | the heavy rolling / groupby vector work; computed ONCE per segment |
| per-trial blend + backtest + pooled DD | CPU `@cached_njit(parallel=True)` | ~0.3 ms/eval at 1–10 codes, ~1.2 ms at 60; arrays are tiny and the sweep is sequential by construction (each trial sees the last commit), so kernel-launch latency would dominate a GPU path; CPU IEEE keeps the threshold / dust boundaries exact |
| CSCV PBO | GPU `@cached_cuda_jit` (CPU `prange` twin) | 400 trials × 12,870 splits = 1.7e9 element steps, embarrassingly parallel: one thread per (split, trial) |
| GateBootstrap (10k reps) | CPU `@cached_njit(parallel=True)` | the CI bound is a SHIP input; CUDA's `pow` is not libm's |
| ledger / ship / hooks | unchanged | — |

### The pieces (`_kernel/numba_kernels.py`, `train/evaluate.py`)

- **`SegmentArrayCache`** (`evaluate.py`) — built ONCE per segment: the
  family signals merged onto each code's unified frame ONCE, then every
  column the kernels read packed into contiguous host arrays (`sigs
  (F, N)`, OHLC, `ft_delta_abs`, the last-day projected sell, the tradable
  mask, cheapness / risk scores, a pre-indexed union date axis). Reusable
  output buffers ride the cache; a trial never touches a DataFrame.
  `grade(..., search=True)` routes here; every other grade (OOS,
  full-series, the risk score) keeps the reference path.
- **`blend_segment_njit`** — the gate + five lags + amplify + three today
  kernels over all codes (I1–I4 of Part 25); history is computed only on
  fired bars. A `prange` body must be a separate `@cached_njit` helper
  (`_blend_single_code_njit`) — a conditionally-allocated deque inside the
  parallel loop does not compile (`unexpected cycle in lookup()`).
- **`backtest_segment_njit`** — `backtest_single_code` +
  `compute_daily_rows` without dicts / reason JSON / Sharpe; codes the memo
  already graded are skipped in the kernel (`skip_code`).
- **`pool_and_drawdown_njit`** — the pooled daily equity + max DD in one
  scatter pass (`equity_max_drawdown` / `pooled_levels` semantics).
- **`cscv_span_calmar_cpu` / `cscv_span_calmar_cuda`** — replay
  `TrialDiagnostics._span_calmar` op-for-op over half-complement split
  pairs (6,435 pairs carry both orientations = all 12,870 splits);
  `cscv_pbo_under_count` dispatches (CUDA → CPU twin, one-shot logged).
  `TrialDiagnostics.cscv_pbo_reference` is the kept NumPy loop (the A/B
  oracle); `split_mixed_segments` is now a whole-frame
  `cumcount`/`transform` slice (the per-code `pd.concat` loop emitted ~30
  `[cudf fallback]` lines per study).
- **`stationary_indices_njit` + `bootstrap_delta_stats_njit`** — the
  bootstrap's index recurrence and per-replicate Δ statistics fused, no
  `(chunk, T)` temporaries, same RNG draws.
- **`NumbaCache.prewarm()` is INCREMENTAL** (`_common/numba_cache.py`):
  warmed descriptions are tracked, `register` is deduped by description,
  `cuda_is_available` is `lru_cache`d — so a domain entry point imports
  its kernel modules AFTER `bootstrap_runtime()` and calls `prewarm()`
  again to warm only the new ones (`train/__main__.py`: 7 kernels;
  `singleton_trading/__main__.py`: the position walk). Cold compile of the
  strategy set is 5.2–6.3 s; from `<repo>/.cache/numba` it is **0.10–0.13 s**
  (per kernel 5–23 ms).
- Two small trainer corrections found on the double-check:
  `KernelSpace.space_size` counted the amplification as a 4-level weight
  coordinate — it is its 7-level grid (×7, report-only); the Stage-B seed
  candidate is no longer evaluated when the global budget is already
  spent.
- **The fast path's memo is memory-bounded** (`KernelStudy.MEMO_MAX_CELLS`,
  50M float64 cells ≈ 400 MB): an entry keeps the code's daily
  `total_pnl` slice, 10.8 KB per (trial, code) at 1,350 rows — 4 MB at
  1 code / 43 MB at 10, but ~5 GB at the important-stocks scope the
  compiled kernels now make reachable. Past the cap new entries are not
  stored and duplicates simply re-evaluate (a millisecond each).

### The exactness contract (the part that matters for the next kernel)

Every kernel replaces a reference that still exists and is verified
**bit-identical** against it — decision columns, pooled level paths,
Calmar vectors, bootstrap CIs. Four traps each cost a failing run:

1. **Divide, do not multiply by the reciprocal** — the blend's
   `g_sum / gate_total` vs `g_sum * (1 / gate_total)` differ in the last
   ulp.
2. **Python 3.12's builtin `sum()` is Neumaier-compensated.** A kernel's
   running `+=` over the SELL `realized_pnl` values is one ulp off it on
   most lists (17,301 of 20,000 random ones) — enough to flip a 4-dp
   rounding (3 of 60 trials). `_sum_step` / `_sum_close` replicate it; the
   Python side must keep using `sum()` over the study's codes IN ORDER
   (empty codes ride the list at their own position with 0.0).
3. **The daily rows normalize on the first BUY's STORED fill price**
   (`float(first_buy["fill_price"])`, the 6-dp decision value) — the trade
   loop used the raw fill.
4. **A carried-state reduction has no bit-exact per-block shortcut.** A
   first CSCV form collapsed each block to four scalars — exact in real
   arithmetic, one ulp off in floating point (`(peak − cash) − C` vs
   `peak − (C + cash)`), a rank flip waiting on a near-tie. Replay the
   loop instead; it is still 1,000× faster than the NumPy version.

CUDA specifics (the `cudf-dtypes` FMA rule holds): the CSCV kernel holds
only add / subtract / compare / divide — no multiplication, so NVVM's
`fmad=true` has nothing to contract, and its output is verified equal to
the CPU twin bit for bit; a CUDA kernel cannot call an `njit` helper — the
shelf's impl / `cached_njit(inline="always")` / `cuda.jit(device=True)`
pattern (`_under_one_pair_impl`). numba's `round(x, n)` matched CPython's
on 400k realistic values and on every decision compared.

### Verification (2026-12-14, final code)

- `temp_scripts/verify_fastpath_equiv_2026-12-14.py` — **17/17**: decision
  columns byte-identical over 60 random kernels × the 10 test codes
  (197,658 non-zero decisions); same-seed staged searches identical to the
  reference on 1 code (120 evals) and 10 codes (60 evals) — every trial's
  label / loss / Calmar / trades / pnl / capital / trough date / per-code
  block, the winner, the stage summaries, the memo hit-miss sequence and
  the pooled IS level paths (bit for bit); the memo switched OFF (cell
  budget 0) and CAPPED (10,000 cells) both reproduce the reference
  trajectory over 200 evals with the budget respected (the memo is an
  optimization only); the numba Neumaier replica == `sum()` on 20,000
  random lists; a 400-eval search on the 10 test codes in **0.7–3 s**
  (1.8–7 ms/eval; the box is shared with the nightly / LLM host).
  `[cudf fallback]`: 2 lines, both the pre-existing
  `analysis_source.py:317` pair.
- `temp_scripts/verify_cscv_exact_2026-12-14.py` — **19/19**: span Calmar
  vectors bit-identical to `_span_calmar` on 5 random shapes + the real
  400-trial matrix (5,148,000 values, 0 differing); CUDA == CPU twin;
  production `cscv_pbo` == the reference loop. Timing at 400 trials:
  **reference 32.5 s → CUDA 24.5 ms (1,328×, GPU utilization 85% mean / 90%
  max over a sustained loop) → CPU twin 234 ms (139×)**.
- `temp_scripts/verify_numba_train_2026-12-14.py` — **11/11** (six-kernel
  grade parity, `GateBootstrap(10k)` CI bit-parity vs the NumPy reference,
  budget exactness, PBO on 400 real trials);
  `kernel_gate_control_check_2026-12-14.py` — **58/58**.
- Per-evaluation cost (warm): 1 code 0.28 ms, 10 codes 0.33 ms, 60 codes
  1.23 ms — vs the reference path's 88–94 ms (1 code) and 780–800 ms (10
  codes): **44× / 109×**.
- **UI Train Model run #156** (`index/000001`, 15 families, 400 evals,
  the service-spawned process): **spawned 03:27:59 → finished 03:28:09 =
  10 s end-to-end** (run #154 before this part: 89 s) — prewarm from the
  disk cache 0.1 s + 0.3 s, the whole search ≈ 1–2 s (was 51 s), grade +
  gate + bootstrap + PBO / DSR ≈ 1 s (was 36 s); 400 trial rows
  persisted; gate FAIL → nothing shipped; Training Logs renders #156
  (Stage A 135 / 20 committed, B 247 / 7, C 6 / 1, D 9 / 0, PBO 0, DSR
  0.9771).
- **UI Run Strategy — incremental** (`index/000300`, the nightly's 9
  families, final code): spawned 03:34:16 → finished 03:34:35; the
  position walk prewarmed from disk in 11 ms; all nine families + the comb
  "up to date 1 … written 0" (the stored nightly decisions reproduced
  exactly); classification current; forecast hook re-forecast the current
  anchor (33 rows) with all 8 anchor groups intact; the run's
  `[cudf fallback]` mix identical to the previous run's (3 lines).

### Cautions for the next change

- **The main "Run Strategy" button is the FORCE re-run** (it opens "Existing
  strategy run detected … Force Re-run?"); the incremental run is the ▼
  menu's "Run — incremental only". A page-driven check of a non-nightly
  path must start from the ▼ menu (Part 24's displaced-Portfolio-row
  caution stands).
- The page's default family selection is ALL recorded families (15 on the
  index scope); the nightly comb is the 9 families of
  `scripts/orchestration/strategy_daily.json` (`StrategyFreshness`).
- Editing `numba_kernels.py` (even a docstring) invalidates the module's
  numba cache entries — the next fresh process recompiles once (~5 s);
  run `NumbaCache.prewarm()` after landing such an edit so the user's next
  run reads the cache.
- The memo's duplicates still SPEND budget (they are free in compute, not
  in evaluations). `temp_scripts/memo_hits_by_stage_2026-12-14.py` replays
  a seeded search's trials through the blend: seed 42 on 000001 → 63
  duplicates of 400 (Stage A 21, B 41, C 1); seed 7 → 10 (A 9, B 0, C 1).
  Two sources: REVERTS (a later sweep re-trying a coordinate's original
  value while nothing else moved) and Stage B's first coordinates — with
  the history all-zero except the cell being tried, the single weight
  normalizes away exactly (`w·sig / w` for w ∈ {0.5, 1, 2}: powers of two),
  so 2 of every 3 alternatives repeat the first until the first Stage-B
  commit. A duplicate can never commit (its loss was already seen and not
  an improvement), so both sources are pure no-ops — see the open
  decision below.

### Open decisions (the user's)

- Whether a duplicate candidate should stop consuming evaluation budget
  (count BACKTESTS, not candidates, against `--max-evals`): exact — no
  commit decision changes — and it would hand Stage B ~10–17% more
  distinct kernels per budget; it moves the search trajectory for a given
  seed and needs the Training Logs' stage tiles to show "n duplicates
  free", so it is left as a proposal.

## Part 27 — Train Model chains final code-trend run, UI Refresh replaces Run Strategy, two-task orchestration & all signals/kernels (2026-12-14)

User-directed: *"Train model btn while on trains also in the final run through
the code trend with the finished model config params; then delete the run
strategy btn and the incremental strategy run is just a refresh btn after Train
model btn; also check orchestration that train model vs incremental run are two
diff task, and incremental run is a daily task; all kernels and signals should
be included, including custom signals"*.

### Regression fixed first (from Part 26's vectorized `split_mixed_segments`)

- **Root cause**: `rows_to_df` returns a REAL `pandas.DataFrame` (not a
  cudf.pandas proxy), while `AnalysisSignalAlgoBase.apply_signals`
  (`analysis_source.py:311`) constructed `pd.Series(conf, index=df.index)` as a
  cudf.pandas proxy Series. On a sliced real DataFrame with a non-zero or
  gapped index (produced by `split_mixed_segments`'s `frame.loc[mask]` without
  `pd.concat`), real pandas's `__setitem__` failed index alignment against the
  proxy Series — turning ALL OOS rows into NaN (runs #155/#156 graded 0 OOS
  trades instead of 51/61) and shifting/NaN-filling codes 2..N of multi-code
  IS splits.
- **Fix**:
  1. `analysis_source.py` derives `signed` directly from `(is_buy.astype(float) - is_sell.astype(float)) * conf` (stays in `df`'s exact realm; also eliminates the last 2 `[cudf fallback] pandas.Series` lines → **0 fallbacks** in the entire training run).
  2. `algo_signal_collector.py`'s kernel-disabled fallback derives `blended` from `df[f"sig_{algo_names[0]}"] * 0.0`.
  3. `evaluate.py::split_mixed_segments` calls `.reset_index(drop=True)` on both IS and OOS slices.
- **Verification**: `verify_fastpath_equiv_2026-12-14.py` extended with 10-code IS+OOS split content parity vs the former per-code loop → **19/19 PASS** (0 NaN, 245,709 non-zero decisions byte-identical); `fallback_audit_train_2026-12-14.py` → **0 `[cudf fallback]` lines**.

### Changes landed

1. **Train Model chains the final code-trend run (`strategy/factors_and_algos/_kernel/train/__main__.py`)**:
   - `_run_trained_strategy` (`strategy.singleton_trading --force --fault-tolerance 10`) now runs at the end of Train Model on **both** gate PASS (using the newly upserted trained kernels) and gate FAIL (keeping `algo_configs` untouched and running with the retained active config), skipped only under `--no-run` or `--no-upsert`.
   - When `trainTag` settles in the UI, `SingletonStrategyPage` invalidates `/api/strategy/singleton/` and reloads `backtest`, `risks`, and `runHistory` so the code-trend chart immediately renders the new run.
2. **Per-code kernel resolution (`strategy/factors_and_algos/loader.py`, `portfolio.py`)**:
   - Added `load_algo_configs_batch` and updated `PortfolioRunner.build_algo_portfolio` to resolve `strategy.algo_configs` per code and group codes sharing identical resolved params (neutral codes stay in one batch; each trained code runs with its own trained gate + 5 history lags + amplify + valuation/risk/position today kernels instead of reading only `codes[0]`).
3. **Singleton UI (`data_viz/src/strategy/`)**:
   - Deleted `RunSplitButton.tsx` and `PkConfirmModal.tsx` (removed Run Strategy button and PK confirm modal).
   - Added reused `@/components/RefreshButton` (`label="Refresh"`) right after `TrainSplitButton` in `RunControls.tsx` to trigger the incremental strategy run (`POST /api/strategy/singleton/run?force=false`).
   - `TrainSplitButton` disables only its main Train click (keeping ▼ Model Configs / Training Logs accessible) in Oracle mode or with `<2` families.
4. **Orchestration & all signals/kernels**:
   - Two distinct tasks with separate `service_config` files:
     - `strategy.singleton_trading` (`freq: "daily"`, priority 70, `scripts/orchestration/strategy_daily.json` + Saturday catch-up `strategy_weekend.json`, no `--force`).
     - `strategy.factors_and_algos._kernel.train` (new `database/sql/monitoring/static/service_config/strategy/factors_and_algos/_kernel/train.json`, `freq: "on_demand"`, priority 0, NOT on any daily tier; `excluded_parallel_services: []` so UI Train Model can chain `strategy.singleton_trading`).
   - Updated `strategy_daily.json` (steps 1 & 4), `strategy_weekend.json` (step 1), and morning checks (`daily_data_checks/strategy/singleton_trading{,_stock}.json`) to ALL recorded signals including `custom` and money-flow:
     - **index (15)**: `ad,bollinger,cmf,crowdedness,custom,ma_cross,macd,mfi,momentum,mov_rsi,rebound,rf_break,seesaw,volatility,vwap`
     - **stock `--codes important` (13)**: `ad,bollinger,cmf,custom,ma_cross,macd,mfi,momentum,mov_rsi,rebound,rf_break,volatility,vwap`
     - **debt (3)**: `debt_rf_reject,debt_rf_touch,debt_rf_trendline_reject` (unchanged).
   - `StrategyFreshness` reads `strategy_daily.json` directly and matches the morning checks across all 3 sec_types.


