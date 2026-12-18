"""CLI entry: ``python -m strategy.factors_and_algos._kernel.train``.

The "Train Model" entry point for the UI strategy page (2026-12-12,
user-directed: the Optuna/Omega/Kelly weight-matrix trainer is REMOVED —
this is its replacement). Drives the CONVOLUTION-KERNEL trainer on a
MIXED portfolio — ``--algo macd,mov_rsi``, at least TWO families — and
persists the trained kernels under the FT-LESS ``portfolio:...``
strategy name so the next "Run Strategy" uses them automatically at any
fault tolerance.

THE PARAM (one per candidate): the gate kernel (a weight per family at
t), the history kernel's DESCRIPTOR TENSOR (t-1 .. t-10 × descriptor ×
side — a weight per (lag day, descriptor, side); the trainer sweeps the
``count`` / ``total`` / ``max`` descriptors, 60 coordinates since
2026-12-15, user-directed "for history potential, let only do count,
total, and max, remove other factors" — the registry's ``any`` /
``mean`` stay readable in a stored kernel and get no coordinate; the
tensor arrived the same day, user-directed "need add dim such as signal
count, total confidence, etc, and let extend to 10d history" — it was
the t-1 .. t-5 × buy / sell day-potential matrix, 2026-12-14
user-directed "simplify the matrix ... aggregate them per day to as
t-1, ..., t-5 a day buy/sell potential kernel matrix"; the study: skill
Part 33), the
amplification factor and — since 2026-12-13 — the CONTINUOUS kernels'
weights (the processors of continuous data that read today only; since
2026-12-14 EVERY DIM IS A RULE: a weight per valuation curve, per risk
curve and for the position) — searched by the HIERARCHICAL STAGED
COORDINATE SWEEP (:mod:`.search`, the training-method study: why
coordinate sweeps are the right optimizer for a discrete,
non-strictly-monotonic loss, and why the stages run in order). A
SIGNAL's gate weight moves within the nine-step vocabulary 0 / 0.25 /
0.5 / 0.75 / 1 / 1.25 / 1.5 / 1.75 / 2 (2026-12-14, user-directed — the
custom rules + the Short-Term Movs families), the other kernel weights
within 0 / 0.5 / 1 / 2, the amplification over its 7-level calibration
grid 0 / 0.25 / 0.5 / 0.75 / 1 / 1.5 / 2.

The method, end to end:

  0. SIGNAL NORMALIZATION (2026-12-14, user-directed "add signal
     normalization before strategy run and training start") — the
     kernels' INPUT stage, before anything is graded: the ONE fetch
     sizes every family's events by their recorded confidence's
     own-history percentile rank (own family, side and code — causal,
     expanding; ``_kernel.normalize``) inside a band that keeps every
     event firing alone, so all signal types weigh the same from the
     beginning. Every baseline and every candidate below reads the same
     normalized signals; the stage itself is never searched.

  1. BASELINES — the gate-only naive kernel (the production default:
     the equal-weight blend) and the full-naive kernel (every lag day's
     ``total`` buy / sell weight 1.0, amplification 1.0) graded on the
     IN-SAMPLE span.
  2. STAGE A — FAMILY SELECTION: coordinate sweeps over the GATE
     weights alone, history off — which families carry useful
     independent information at t. The gate-only naive kernel seeds
     the stage.
  3. STAGE B — TEMPORAL STRUCTURE: the Stage-A gate FROZEN, coordinate
     sweeps over the DESCRIPTOR TENSOR's (lag day, descriptor, side)
     weights — which days' readings, of which kind, demonstrate
     additional predictive value. Seeded from the better of the Stage-A
     winner and that gate with the naive history on (the ``total`` cells
     at unit weight; every other descriptor starts inert).
  4. STAGE C — SCALING (2026-12-14; it was two stages — the
     amplification, then the continuous kernels — until the
     user-directed "too many training steps, reduce the complications"):
     gate + history FROZEN, every CONFIDENCE SCALER is calibrated — the
     amplification factor (how hard an agreeing history pushes; its
     7-level grid) and the CONTINUOUS KERNELS' dims (the 2026-12-13
     user-directed "only Today" kernels — how hard cheapness, risk and
     the strategy's own rolling position scale the decision the
     gate/history made; one dim per valuation curve, per risk curve and
     the position since 2026-12-14, user-directed "every dim is mapped
     to a rule"): the amplification at the dims inert, then the dims'
     coordinate sweeps (0 / 0.5 / 1 / 2 each), then the amplification
     again at the chosen dims. Seeded inert (weight 0): a dim ships only
     on a strict improvement. A dim whose source curve has no data on
     the study's frames gets no coordinate.
  5. GRADE — the winner and the gate-only baseline on the
     TEST span (last ``--test-frac`` of each code's rows,
     carved before the sweep and never touched by it): Calmar + the
     official risk score as tiebreak.
  6. TRAIN GATE (ADVISORY since 2026-12-16, user-directed "ship on
     every training") — the winner's test record against the gate-only
     baseline (the preference: loss, then risk score) ANDed with the
     BLOCK-BOOTSTRAP CI support on the differential annualized return
     (``bootstrap.py``: the paired stationary bootstrap's 95% CI lower
     bound above 0) is still computed and recorded — the run report's
     ``report.gate``, the job log and the UI's verdict chip — but it no
     longer blocks the ship: under the strict gate the walk-forward
     shipped 0 of 10 studies (the trained kernel ties the naive blend
     block by block), so Train Model could never refresh the model
     config. Report-only diagnostics ride the run report: the CSCV
     Probability of Backtest Overfitting across the sweep's trial
     family and the winner's Deflated Sharpe Ratio.
  7. SHIP — the winner's params are upserted into
     ``strategy.algo_configs`` (the ``kernel`` block; params_version 12 —
     11 for a kernel of ``total`` history rows — a trained payload lists
     every continuous dim explicitly, inert or live) on EVERY completed
     study, and — user-directed 2026-11-18, kept —
     the FINAL RESULT of a finished training is a REAL strategy run: the
     run-once CLI (``strategy.singleton_trading``, ``--force``, the
     pinned default fault tolerance) is spawned for the same (algo,
     sec-type, codes), so the run history records the trained strategy
     with no browser open. The one exception: a winner parameter-
     identical to the gate-only baseline (the sweep committed nothing)
     writes nothing — the config already is that kernel. ``--no-run``
     skips; skipped under ``--no-upsert`` too.

THE CUSTOM RULES (2026-12-13) join the study as the ``custom`` family
(``--algo ma_cross,macd,custom``): a Stage A gate coordinate like any
family, and never a Stage B input — a today-only family is never
accumulated into a day's readings (user-directed "no accumulative
not added to history convolutional kernel").

THE WALK-FORWARD PROTOCOL (2026-12-16, user-directed "refactor the
training that starting from having accumulated history data for 5
years, then start making prediction of next 20d for buy/sell, then, do
incremental by 20d forward ..., study what this means to OOS and IS ...;
then do a exponential decaying weights where the most recent test
results are heavier, while just the earliest 5 year is the lightest ...
ensure only the incremental is added rather than whole dataset
re-computation"; ``--protocol walkforward``, the default — ``--protocol
split`` is the former single-holdout protocol of steps 5-6 above, the
rollback; ``train.walkforward`` holds the design):

  5'. FOLDS (2026-12-16, user-directed "only 4 future steps by a stride
     of 60d, a total of 240d, for the lookback implement a min of 5
     years, then extend to a max 8 years, earlier than 8 years can just
     forget the data"): the test blocks are the LAST
     ``--wf-blocks`` (4) x ``--wf-block-rows`` (60) trading rows of the
     date axis — 240 rows through the latest bar. Fold ``k`` trains on
     the code's TRAILING LOOKBACK before its boundary — at least
     ``--wf-min-lookback-rows`` (the house 5-year cap, 1260 rows) and at
     most ``--wf-max-lookback-rows`` (8 years, 2016 rows) of them;
     earlier rows are forgotten and a code with less than the minimum
     never trains. Fold 0 runs the full sweep (baselines → Stage A → B
     → C); folds 1..K each take the previous fold's winner RE-SWEPT
     (``--wf-sweeps`` passes, ``--wf-max-evals`` its own budget) on the
     rows its window gained. The last fold trains through the latest
     bar — its own trailing window — and its kernel is the one that
     ships.
  6'. TEST. Trading starts at the first boundary (the first test
     block's first date): the out-of-sample record is the STITCHED walk
     — one book from a flat start there through the latest bar, every
     test block decided by the kernel that had not seen it. It is
     graded
     (i) with EXPONENTIAL DECAY — each day's PnL weighed
     ``2 ** (-age / --wf-half-life)`` from the latest bar (default
     half-life 126 trading days), the most recent blocks the heaviest
     and the fold-0 lookback window under the final kernel (graded
     beside them, ``--wf-grade walk``) the lightest — and (ii) as the
     flat-start TEST SEGMENT alone: the former protocol's holdout
     semantics, with the official risk score and the block-bootstrap CI
     on the Δ annualized return.
  7'. GATE (ADVISORY — 2026-12-16, user-directed "ship on every
     training"): the strict win over the gate-only baseline on the
     decay-weighted walk AND the CI support on the stitched test segment
     is still computed and recorded (the report + the UI's verdict
     chip), but the kernel ships on every completed study regardless —
     the walk-forward shipped 0 of 10 studies under the strict gate.

WHAT THE WALK-FORWARD MAKES OF TRAINING AND TEST. Training stops being
one span — every fold has its own, the trailing lookback before its
boundary — and test stops being one holdout tested as a whole: it is
four 60-row decisions in sequence, each made by a kernel that had not
seen the rows. The test is no longer "does the winner hold on the last
17 months", it is "does the training procedure hold, block after
block". The former protocol also computed the test signals on the test
slice alone (cold start); the walk reads them off the full series, as a
live run does.

ONLY THE INCREMENTAL IS COMPUTED. The signals are packed ONCE for the
whole series (the families' GPU pass — a per-fold segment cache would
rerun it per fold); a kernel's confidence column is blended once (the
blend is causal, so every fold reads a prefix of the same column); the
engine and the pooled path carry their state across boundaries while a
code's window start is unchanged (a later fold computes only its 60 new
rows; a fold whose window slid — the 8-year cap — re-runs fresh from
its window start); one coordinate's alternatives run in ONE batched
numba call. A fold's grade is bit-identical to the reference grade on
the same window frames, and an extension to a run from the window start
(``temp_scripts/verify_walk_forward_parity_2026-12-16.py``).
The engine itself stays CPU numba (the FMA rule); cudf.pandas packs the
signals and the gate bootstrap / CSCV PBO run on the GPU.

The evaluation budget (``--max-evals``, default
:data:`DEFAULT_MAX_EVALS` = 1400) is global across the stages and
ALLOCATED BY DEMAND (2026-12-14): a stage's cap is the smaller of its
own full demand (a sweep stage's sweeps × alternatives × coordinates;
the scaling stage's amplification blocks + its dims sweeps) and the
larger of (what is left minus what every later stage needs to run once)
and (an equal share of what is left) — the equal shares of the first
form left Stage B truncated mid-sweep while the small stages could not
spend theirs; a budget too small for a stage's sweep degrades to equal
shares with every stage funded. With the nine-step gate vocabulary and
the history descriptor tensor the default budget fits every stage's
whole demand on the index nightly's 15 families (Stage A 360 + Stage B
540 + Stage C 120, plus the baselines — the cap leaves headroom; Stage B
was 900 while the tensor swept five descriptors, 600 with the ten-cell
day matrix, and the per-family history before that — 70 coordinates, a
630-eval demand — was budget-stopped in 8 of the 10 staged runs
recorded before 2026-12-14). Every evaluation lands in
``strategy.training_trials`` with the stage that evaluated it. Search
evaluations reuse each other exactly: a candidate whose blend
reproduces an already-graded decision column reuses that grade (the
evaluation memo), and skip the per-decision reason text and the
official risk score, which only the test / full-series grades read.

Everything a candidate needs is fetched ONCE before the sweep; the
study is purely in-memory (no strategy rows are written during it).
One ``strategy.training_runs`` header row per code of the study
('running' before the sweep, 'completed'/'failed' after) — the ledger
is best-effort and must never kill a finished study.

Bootstrap-first layout with one wrinkle: the ``--gpu`` mode must be
pre-scanned from argv BEFORE activation (the full argparse runs later
inside execute()), so the module top calls
``bootstrap_runtime(_gpu_mode_from_argv())`` and execute() skips the
already-completed bootstrap.

Examples
--------
    python -m strategy.factors_and_algos._kernel.train \\
        --algo ma_cross,macd --sec-type index --codes 000300

    python -m strategy.factors_and_algos._kernel.train \\
        --algo macd,mov_rsi --sec-type index --codes 000300 \\
        --seed 42 \\
        --statics-json '{"fee_rate": 0.001, "slippage_band": 0.03}'
"""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import time
from typing import List, Optional

# GPU mode pre-scanned from argv — the module-level imports below pull
# pandas, so activation MUST happen right here with the requested mode
# before them.
from _common.data_pipeline import bootstrap_runtime


def _gpu_mode_from_argv(default: str = "auto") -> str:
    """Minimal argv pre-scan for --gpu {auto,on,off} (full parse later)."""
    argv = sys.argv[1:]
    for i, a in enumerate(argv):
        if a == "--gpu" and i + 1 < len(argv):
            mode = argv[i + 1]
            return mode if mode in ("auto", "on", "off") else default
        if a.startswith("--gpu="):
            mode = a.split("=", 1)[1]
            return mode if mode in ("auto", "on", "off") else default
    return default


bootstrap_runtime(_gpu_mode_from_argv())

# Imported AFTER the GPU decision so cudf.pandas patches pandas first.
import pandas as pd  # noqa: E402

from _common.code_scope import CodeScope, TEST_INDEX_CODES  # noqa: E402
from _common.df_utils import safe_columns  # noqa: E402
from _common.lookback import MAX_LOOKBACK  # noqa: E402
from _common.log_setup import setup_logging  # noqa: E402
from _common.numba_cache import NumbaCache  # noqa: E402
from strategy._common.constants import DEFAULT_BUY_NOTIONAL  # noqa: E402
from strategy._common.strategy_base import StrategyPipeline  # noqa: E402
from strategy._trading.constants import (  # noqa: E402
    DEFAULT_FAULT_TOLERANCE,
    FEE_RATE,
    SLIPPAGE_BAND,
)
from strategy.factors_and_algos import (  # noqa: E402
    AlgoSignalCollector,
    portfolio_name,
)
from strategy.factors_and_algos._kernel.config import (  # noqa: E402
    KernelParams,
    NormalizeCfg,
)
from strategy.factors_and_algos._kernel.gate_dims import (  # noqa: E402
    available_gate_dims,
    is_gate_family,
)
from strategy.factors_and_algos._kernel.data_definitions import (  # noqa: E402
    DEFAULT_HISTORY_DESCRIPTOR,
    TODAY_ONLY_FAMILIES,
)
from strategy.factors_and_algos._kernel.sources import (  # noqa: E402
    CONTINUOUS_DIMS,
    score_dims_for,
)
from strategy.factors_and_algos._kernel.train.evaluate import (  # noqa: E402
    KernelStudy,
    SegmentBacktester,
    grade,
    split_train_test,
    split_mixed_segments,
)
from strategy.factors_and_algos._kernel.train.persist import (  # noqa: E402
    upsert_best_params_for_codes,
)
from strategy.factors_and_algos._kernel.train.search import (  # noqa: E402
    ADMISSION_SWEEPS,
    DEFAULT_SEED,
    STAGE_ORDER,
    CoordinateSweepSearch,
    KernelSpace,
    sweep_no_action_admission,
)
from strategy.factors_and_algos._kernel.train import training_store  # noqa: E402
from strategy.factors_and_algos._kernel.train.loss import CALMAR_LOSS  # noqa: E402
from strategy.factors_and_algos._kernel.train.walkforward import (  # noqa: E402
    DEFAULT_WF_BLOCKS,
    TRAIN_LOOKBACK_MAX_ROWS,
    FoldPlan,
    WalkForwardCfg,
    WalkForwardEvaluator,
)
from strategy.factors_and_algos._kernel.train.bootstrap import (  # noqa: E402
    BootstrapCfg,
    GateBootstrap,
    TrialDiagnostics,
    is_union_axis_keys,
)
import strategy.factors_and_algos._kernel.numba_kernels  # noqa: E402, F401
import strategy.factors_and_algos._kernel.position  # noqa: E402, F401

# Prewarm strategy @cached_njit / @cached_cuda_jit kernels from
# <repo>/.cache/numba (incremental — skips kernels already warmed by
# bootstrap_runtime).
NumbaCache.prewarm()

logger = setup_logging("_kernel.train")

#: The default evaluation budget (``--max-evals``): every stage's WHOLE
#: demand on the index nightly's gate dims plus headroom — Stage A 816
#: (the 34 gate dims of the 15-family nightly — its 14 FAMILY dims (the
#: custom family carries none since "remove custom (netted)", 2026-12-15:
#: it joins the gate through its individual rule dims), the 6 per-side
#: custom-rule dims (the netted 3 split per side, 2026-12-17) and the 14
#: co-fire dims — × 8 alternatives × 3 sweeps; 744 at the three netted
#: rule dims, 768 while the netted custom family still rode the gate,
#: 360 with the 15 families alone), Stage B 540 (the history
#: descriptor tensor: 10 lag days × the 3 searched descriptors × 2
#: sides × 3 alternatives × 3 sweeps — 900 while five descriptors were
#: swept and 600 with the ten-cell day matrix before that), Stage C 120
#: (the amplification blocks + three sweeps over twelve continuous
#: dims), plus the baselines and the no-action ADMISSION sweep's own
#: ~113 evals (the 7 admitted rules' weight line searches over the
#: nine-step vocabulary, on the graded clones of ONE base pack — its
#: own budget, outside this cap). A CAP: the search ends when no sweep
#: can improve, so the headroom is never spent.
DEFAULT_MAX_EVALS: int = 1700

#: The walk-forward's per-fold search (``--wf-sweeps``): ONE pass of each
#: stage over the previous fold's winner — a re-sweep, not a new search
#: (fold 0 runs the run's own ``--sweeps``). The later folds' budget
#: (``--wf-max-evals``) defaults to ``--max-evals``.
DEFAULT_WF_SWEEPS: int = 1

#: The decay half-life (``--wf-half-life``) in trading days: each day's
#: PnL weighs ``2 ** (-age / 126)`` on the walk-forward's grade — the 240
#: test rows then carry ≈ 73 % of the weight, the fold-0 lookback window
#: (a full 8-year one) ≈ 27 %.
DEFAULT_WF_HALF_LIFE: int = 126

#: The walk-forward's test-block stride (``--wf-block-rows``) in trading
#: days: each block is decided by the fold trained through the block
#: before it. 60 since the 2026-12-16 resources study
#: (``temp_scripts/walk_forward_resources_2026-12-16.py``): the gate
#: verdicts unchanged (ships 0/10, CI ok 0/10, the block-level tie) at
#: ~40 % of the training compute (median 1.5 s vs 3.6 s a code; the UI
#: click 43 s -> ~20 s) — the trainer is on-demand, so the interactive
#: wait is the cost. The CPU has 4x headroom and the engine's batches are
#: mean ~4.3 candidates x 1 code of serial walkers, so neither more cores
#: nor a CUDA engine would move it (the FMA-rule shape).
DEFAULT_WF_BLOCK_ROWS: int = 60


def _run_trained_strategy(algo_arg: str, sec_type: str, codes: list[str]) -> int:
    """Spawn the run-once CLI (``strategy.singleton_trading``) for the
    freshly trained kernels — the FINAL RESULT of a finished training is
    a real strategy run (user-directed 2026-11-18), identical to the
    UI's "Run Strategy" button BY CONSTRUCTION: the same entry point,
    the same argument surface (``--force`` + the pinned default fault
    tolerance).

    ``--force`` purges + regenerates the scope, so the run history gains
    a NEW seq record even when an identical run exists. The child
    inherits stdio so its output streams into the same job log; its
    exit code is propagated (a failed run fails the whole command
    honestly — the training_runs row stays 'completed', the study
    itself succeeded). The blocking wait runs in a thread so the
    trainer's loop stays live.

    Returns the child's exit code (0 = the run wrote its history rows)."""
    cmd = [
        sys.executable, "-m", "strategy.singleton_trading",
        "--algo", algo_arg,
        "--sec-type", sec_type,
        "--codes", *codes,
        "--force",
        "--fault-tolerance", str(DEFAULT_FAULT_TOLERANCE),
    ]
    logger.info(f"\n=== post-training run (final result = a Run Strategy "
          f"execution): {' '.join(cmd[1:])} ===")
    completed = subprocess.run(cmd)
    logger.info(f"=== post-training run exit code {completed.returncode} ===")
    if completed.returncode != 0:
        from _common.caution_log import record
        record(
            "service", "error",
            "Post-training strategy run failed — run history has no record "
            "of this training",
            dedupe_key="_kernel.train:post-train-run-failed",
            detail={
                "algo": algo_arg, "sec_type": sec_type, "codes": codes,
                "exit_code": completed.returncode,
            },
        )
    return completed.returncode


def _split_unified(dfs: dict, test_frac: float):
    """Per-code positional training/test split of the UNIFIED frames (the
    evaluation frames run_evaluation reads; the per-algo frames get the
    same split via ``split_mixed_segments``)."""
    return split_train_test(dfs, test_frac)


def _frames_span(dfs: dict) -> dict:
    """A per-code frame set's DATE SPAN — ``{"start", "end"}`` (the
    earliest first row and the latest last row across the codes; the
    split protocol's report record, what the UI shows as the training
    window)."""
    starts, ends = [], []
    for df in dfs.values():
        if df is None or df.empty:
            continue
        dates = df["date"]
        starts.append(dates.iloc[0])
        ends.append(dates.iloc[-1])
    if not starts:
        return {}
    return {"start": str(min(starts)), "end": str(max(ends))}


def _dims_available(dfs: dict, sec_type: str) -> tuple:
    """Which continuous dims have source data on the study's frames.

    A curve dim needs its rank on the frames (the fetch carries it); the
    position dim reads the strategy's own book and always has data. A dim
    with no data gets no Stage C coordinate — every candidate would tie
    its seed, pure spend. Returns the names in the registry's order.
    """
    present = ["position"]
    for spec in score_dims_for(sec_type):
        for frame in dfs.values():
            if spec.rank_col in safe_columns(frame) and bool(
                    frame[spec.rank_col].notna().any()):
                present.append(spec.name)
                break
    return tuple(spec.name for spec in CONTINUOUS_DIMS
                 if spec.name in present)


def _parse_selection(raw: str) -> dict:
    """Parse the --algo CLI value into ``{family: 1.0}``.

    Mirrors ``strategy.singleton_trading.__main__._parse_algo_arg`` (the
    same tolerant comma list; legacy ":weight" suffixes stripped) — kept
    local because importing another package's ``__main__`` would re-run
    its bootstrap. The weights live in the trained KERNELS, never here.
    At least TWO families: the kernels combine FAMILIES (a single
    family's flat ±100 replay saturates the confidence — the gate would
    always fire the raw event and the history could neither amplify a
    saturated signal nor change a nullify). ``custom`` (the custom rules)
    is a family like any other — it rides the gate only. ORACLE is
    SOLO-ONLY and can never join a blend, so it is rejected outright
    (the oracle replay is the reference benchmark, not a trained model).
    """
    selection: dict = {}
    for part in raw.split(","):
        name = part.split(":", 1)[0].strip()
        if name:
            selection[name] = 1.0
    if not selection:
        raise ValueError(f"--algo '{raw}' parsed to an empty selection")
    if "oracle" in selection:
        raise SystemExit(
            "oracle cannot be trained: it is the perfect-foresight "
            "reference replay (solo-only, execution pinned at run time) "
            f"— got '--algo {raw}'"
        )
    if len(selection) < 2:
        raise SystemExit(
            "training optimizes the convolution KERNELS over the input "
            "signal families — pass at least TWO ('--algo ma_cross,macd'); "
            "a single family's flat ±100 replay saturates the confidence, "
            f"leaving the kernels nothing to shape. Got '--algo {raw}'"
        )
    return selection


def _preference(bundle: dict) -> tuple:
    """The test preference tuple: (loss, risk score) — lower wins; a
    missing risk score ranks worst (a tiebreak only)."""
    risk = bundle.get("risk_score")
    return (float(bundle.get("loss") or 0.0),
            float(risk) if risk is not None else float("inf"))


def _gate_uncertainty(args, test_winner: dict, test_baseline: dict,
                      paths_c, paths_b, alpha_paths=None) -> Optional[dict]:
    """The gate's uncertainty bundle: paired block-bootstrap CIs on the
    candidate-vs-baseline differential (bootstrap.py), plus — under the
    walk-forward — the ALPHA series' own CIs (the winner's test book
    less the market chords: does the trading beat buy-and-hold, the
    grading's beta baseline). Skips itself when either side never
    traded on the gate span — the caller's gate then falls back to the
    point rule with a logged note."""
    if test_winner.get("no_trades") or test_baseline.get("no_trades"):
        return {"skipped_reason": "no trades on the gate span"}
    boot = GateBootstrap(BootstrapCfg(
        reps=int(args.boot_reps), block=int(args.boot_block),
        seed=int(args.seed) if args.seed is not None else 0,
    ))
    return boot.run(
        (paths_c["dates"], paths_c["levels"]),
        (paths_b["dates"], paths_b["levels"]),
        float(test_winner.get("capital") or 0.0),
        float(test_baseline.get("capital") or 0.0),
        alpha=(None if alpha_paths is None
               else (alpha_paths["dates"], alpha_paths["levels"])),
        alpha_capital=float(test_winner.get("capital") or 0.0),
    )


def _ci_support(uncertainty: Optional[dict]) -> Optional[bool]:
    """The binding CI (2026-12-16, the alpha/beta grading): the
    STATIONARY bootstrap's ALPHA annualized return — the winner's test
    book less the market chords — with its 95% CI lower bound strictly
    above 0: the strategy beats buy-and-hold, the baseline the grading
    measures skill against. (The Δ-vs-naive rows stay in the bundle as
    recorded evidence.) None = not computable."""
    if not uncertainty or "skipped_reason" in uncertainty:
        return None
    row = (uncertainty.get("stationary") or {}).get("alpha_annualized") or {}
    low = row.get("ci_low")
    return None if low is None else float(low) > 0.0


def _trial_diagnostics(search, study, winner_trial_no: int) -> dict:
    """The report-only diagnostics over the sweep's trial family: CSCV
    PBO + the winner's Deflated Sharpe (bootstrap.TrialDiagnostics).
    Best-effort — a diagnostics failure never fails the study."""
    try:
        trial_paths = search.trial_returns
        if not trial_paths:
            return {"note": "trial paths were not captured"}
        capitals = {
            int(rec["trial_no"]):
                float((rec.get("search_metrics") or {}).get("capital") or 0.0)
            for rec in search.trial_records
        }
        diag = TrialDiagnostics()
        matrix, trial_nos = diag.trial_matrix(
            trial_paths, capitals, is_union_axis_keys(study.dfs))
        out: dict = {"n_trials_axis": len(trial_nos)}
        out["pbo"] = diag.cscv_pbo(matrix)
        if winner_trial_no in trial_nos:
            col = trial_nos.index(winner_trial_no)
            out["dsr"] = diag.deflated_sharpe(matrix[:, col], matrix)
        else:
            out["dsr"] = {"skipped": "the winner trial never traded on IS"}
        out["note"] = ("report-only diagnostics over the sweep's trial "
                       "family — DSR is the multiple-testing-adjusted "
                       "Sharpe; neither value changes a ship decision")
        return out
    except Exception as exc:  # noqa: BLE001 — diagnostics must not kill a study
        return {"note": f"diagnostics failed: {type(exc).__name__}: {exc}"}


class KernelTrainStrategy(StrategyPipeline):
    """``python -m strategy.factors_and_algos._kernel.train`` — the
    convolution-kernel trainer (baselines → Stage A gate → Stage B
    history → Stage C scaling grid → test grade → train gate (ADVISORY
    verdict — the kernels ship on every completed study, 2026-12-16) →
    ship + run)."""

    component = "_kernel_train"

    def add_arguments(self, parser) -> None:
        parser.add_argument("--algo", default="ma_cross,macd",
                            help="Signal families of the portfolio to train "
                                 "(registry names), a comma list of at least "
                                 "TWO ('ma_cross,macd') — the trainer "
                                 "optimizes the convolution kernels over "
                                 "them, persisted under the 'portfolio:...' "
                                 "strategy_name. oracle cannot be trained "
                                 "(the reference replay). Default: "
                                 "ma_cross,macd.")
        parser.add_argument("--sec-type", choices=("index", "etf", "stock", "debt"),
                            default="index")
        parser.add_argument("--codes", nargs="+", required=True,
                            help="Security code(s) to train on — the PASSED "
                                 "scope (_common.code_scope.CodeScope): "
                                 "explicit codes, 'test' (the named test "
                                 "scope, the 10 study indices), or 'all' "
                                 "(the sec_type's full universe — the "
                                 "study's cost is linear in the code "
                                 "count).")
        parser.add_argument("--sweeps", type=int, default=3,
                            help="Coordinate sweep passes PER SWEEP STAGE "
                                 "(A gate / B history / the C dims — its "
                                 "amplification grid is fixed; non-strict "
                                 "monotonicity: a later "
                                 "sweep re-tries a coordinate in the context "
                                 "earlier commits built). Default: 3.")
        parser.add_argument("--max-evals", type=int, default=DEFAULT_MAX_EVALS,
                            help="Evaluation budget — each one full backtest "
                                 "over the study's codes — GLOBAL across the "
                                 "stages: allocated by each sweep stage's "
                                 "demand (its sweeps x alternatives x "
                                 "coordinates) with what every later stage "
                                 "needs to run once reserved, never below an "
                                 "equal share. Stage C's amplification "
                                 "blocks always run; its dims sweep takes "
                                 "what is left. Default: 600.")
        parser.add_argument("--seed", type=int, default=DEFAULT_SEED,
                            help="Coordinate-shuffle seed — the same study "
                                 "replays the same sweep order on the same "
                                 "data (the order is material: the winner's "
                                 "in-sample page-annualized return spread "
                                 "5-15 pp across seeds on the test indices, "
                                 "and no seed wins out of sample by "
                                 "design). Pass another seed to draw "
                                 "another order deliberately. Default: "
                                 f"{DEFAULT_SEED}.")
        parser.add_argument(
            "--statics-json", type=str, default=None,
            help="Static (non-optimized) execution params as a JSON object: "
                 "fee_rate, slippage_band, buy_notional. Defaults come from "
                 "strategy/_trading/constants.py.",
        )
        parser.add_argument("--test-frac", "--oos-frac", type=float,
                            default=0.2, dest="test_frac",
                            help="UNDER --protocol split (and when the "
                                 "series is too short for a walk-forward): "
                                 "fraction of each code's rows reserved as "
                                 "the TEST span (the train gate's "
                                 "segment — carved before the sweep, never "
                                 "touched by it). The sweep runs on the "
                                 "remaining training rows. 0 disables the "
                                 "gate under EITHER protocol (everything "
                                 "ships ungated — study mode). Clamped to "
                                 "[0, 0.5]. Default: 0.2. (--oos-frac is "
                                 "the legacy spelling.)")
        parser.add_argument("--protocol", choices=("walkforward", "split"),
                            default="walkforward",
                            help="THE TEST PROTOCOL. walkforward (default, "
                                 "2026-12-16): the last --wf-blocks (4) x "
                                 "--wf-block-rows (60) rows are the test "
                                 "blocks — 240 trading rows through the "
                                 "latest bar — each decided by the fold "
                                 "trained on the TRAILING LOOKBACK before "
                                 "its boundary (min --wf-min-lookback-rows, "
                                 "max --wf-max-lookback-rows; earlier rows "
                                 "forgotten) — the stitched walk graded "
                                 "with exponential decay + the flat-start "
                                 "test segment. split: the former single "
                                 "holdout (the last --test-frac of each "
                                 "code's rows, tested as a whole) — the "
                                 "rollback. A series with fewer than 3 "
                                 "test blocks falls back to the split. "
                                 "Default: walkforward.")
        parser.add_argument("--wf-blocks", type=int, default=DEFAULT_WF_BLOCKS,
                            help="Walk-forward: the number of test blocks "
                                 "anchored at the latest bar (user-directed "
                                 "2026-12-16: \"only 4 future steps by a "
                                 "stride of 60d, a total of 240d\"). "
                                 "Default: "
                                 f"{DEFAULT_WF_BLOCKS}.")
        parser.add_argument("--wf-min-lookback-rows", type=int,
                            default=MAX_LOOKBACK.rows,
                            help="Walk-forward: the MINIMUM training "
                                 "lookback — a fold trains on a code's "
                                 "trailing rows before its boundary only "
                                 "when at least this many exist (the house "
                                 "5-year lookback cap, "
                                 f"{MAX_LOOKBACK.rows} trading rows); a "
                                 "code with less never trains. Default: "
                                 f"{MAX_LOOKBACK.rows}.")
        parser.add_argument("--wf-max-lookback-rows", type=int,
                            default=TRAIN_LOOKBACK_MAX_ROWS,
                            help="Walk-forward: the MAXIMUM training "
                                 "lookback — a fold's window is the code's "
                                 "last this-many rows before its boundary; "
                                 "rows earlier than the window are "
                                 "forgotten (user-directed 2026-12-16: 8 "
                                 "years, "
                                 f"{TRAIN_LOOKBACK_MAX_ROWS} trading rows). "
                                 "Default: "
                                 f"{TRAIN_LOOKBACK_MAX_ROWS}.")
        parser.add_argument("--wf-block-rows", type=int,
                            default=DEFAULT_WF_BLOCK_ROWS,
                            help="Walk-forward: a test block's rows "
                                 "(trading days) — each block is decided "
                                 "by the fold trained through the block "
                                 "before it. Default: "
                                 f"{DEFAULT_WF_BLOCK_ROWS}.")
        parser.add_argument("--wf-half-life", type=int,
                            default=DEFAULT_WF_HALF_LIFE,
                            help="Walk-forward: the EXPONENTIAL DECAY "
                                 "half-life of the grade in trading days — "
                                 "each day's PnL weighs "
                                 "2 ** (-age / half-life) from the latest "
                                 "bar (the most recent test blocks the "
                                 "heaviest, the lookback window the "
                                 "lightest). 0 grades unweighted. Default: "
                                 f"{DEFAULT_WF_HALF_LIFE}.")
        parser.add_argument("--wf-grade", choices=("walk", "test", "oos"),
                            default="walk",
                            help="Walk-forward: 'walk' grades the whole "
                                 "path — the fold-0 lookback window at its "
                                 "decayed (lightest) weight beside the test "
                                 "blocks; 'test' grades the test blocks "
                                 "only (the legacy spelling 'oos' is "
                                 "accepted). The bootstrap CI always reads "
                                 "the test blocks. Default: walk.")
        parser.add_argument("--wf-sweeps", type=int, default=DEFAULT_WF_SWEEPS,
                            help="Walk-forward: coordinate sweep passes per "
                                 "stage for the folds AFTER fold 0 (the "
                                 "previous fold's winner re-swept; fold 0 "
                                 "runs the run's own --sweeps). Default: "
                                 f"{DEFAULT_WF_SWEEPS}.")
        parser.add_argument("--wf-max-evals", type=int, default=None,
                            help="Walk-forward: evaluation budget of EACH "
                                 "fold after fold 0 (default: the "
                                 "run's --max-evals). A kernel graded at an "
                                 "earlier fold is a dictionary hit or an "
                                 "extension over the new block's rows (a "
                                 "fresh window run where the 8-year cap "
                                 "slid the window), so the compute is far "
                                 "below the count.")
        parser.add_argument("--boot-reps", type=int, default=10_000,
                            help="Block-bootstrap replicates behind the train "
                                 "gate's uncertainty layer (the paired "
                                 "stationary / moving-block CIs on the "
                                 "candidate-vs-baseline differential). "
                                 "Default: 10000.")
        parser.add_argument("--boot-block", type=int, default=21,
                            help="Mean block length (trading days) of the "
                                 "gate's block bootstrap — one trading "
                                 "month, the standing convention; the "
                                 "report carries a 10/42-day sensitivity "
                                 "beside it. Default: 21.")
        parser.add_argument("--gpu", choices=("auto", "on", "off"), default="auto",
                            help="cudf.pandas acceleration mode. Default: auto.")
        parser.add_argument("--no-upsert", action="store_true",
                            help="Do not write the winning kernels to "
                                 "algo_configs (study/dry-run only).")
        parser.add_argument("--no-run", action="store_true",
                            help="Skip the post-training strategy run (the "
                                 "finished training's final result is a "
                                 "run-once execution by default; this flag "
                                 "keeps the invocation study-only).")
        self.add_archive_arg(parser)

    def apply_args(self) -> None:
        # The code scope is the PASSED --codes value (_common.code_scope.
        # CodeScope) — never a constant here. Explicit codes and 'test'
        # resolve now; 'all' needs the connection and resolves at the top
        # of run(). Dedup + validate BEFORE any DB work.
        self.scope = CodeScope.parse(self.args.codes)
        if self.scope.is_test and self.args.sec_type != "index":
            logger.error("error: --codes test is the INDEX test scope")
            sys.exit(2)
        if self.args.sec_type == "stock" and self.scope.is_all:
            logger.error(
                "error: stock training is enabled for important stocks "
                "(importance_rank <= 1) only — pass --codes important or "
                "explicit rank 0-1 stock codes"
            )
            sys.exit(2)
        self.codes = (
            [] if self.scope.kind in ("all", "important")
            else sorted(TEST_INDEX_CODES) if self.scope.is_test
            else sorted(set(self.scope.codes))
        )
        if self.scope.kind not in ("all", "important") and not self.codes:
            logger.error("error: no codes provided")
            sys.exit(2)

        # The walk-forward protocol's parameters (``--wf-*``) — never
        # searched: the protocol, as ``--test-frac`` is. Parsed before the
        # statics (they are recorded in them).
        half = int(self.args.wf_half_life)
        wf_grade = self.args.wf_grade
        if wf_grade == "oos":  # the legacy spelling
            wf_grade = "test"
        self.wf_cfg = WalkForwardCfg(
            n_blocks=max(1, int(self.args.wf_blocks)),
            block_rows=max(2, int(self.args.wf_block_rows)),
            min_lookback_rows=max(1, int(self.args.wf_min_lookback_rows)),
            max_lookback_rows=max(1, int(self.args.wf_max_lookback_rows)),
            half_life_rows=half if half > 0 else None,
            grade_training=wf_grade == "walk",
        )
        self.wf_sweeps = max(1, int(self.args.wf_sweeps))

        # Statics: execution-cost assumptions — fixed inputs, not searched.
        # fault_tolerance is pinned at the production default so every
        # candidate is graded under the same BUY-fill stress runs use;
        # ft_annotate=False skips the per-trial post-hoc stressed-conf
        # annotation (pure study overhead — the engine stress stays on).
        self.statics: dict = {
            "fee_rate": FEE_RATE,
            "slippage_band": SLIPPAGE_BAND,
            "buy_notional": DEFAULT_BUY_NOTIONAL,
            "fault_tolerance": DEFAULT_FAULT_TOLERANCE,
            "ft_annotate": False,
            # Study inputs ride the same JSONB (the ledger's study-shape
            # record the UI's run header renders; "method" picks the
            # Training Logs' strip shape — staged vs the pre-staged flat
            # sweep).
            "method": "hierarchical",
            # The stages this run executed, in order — the study-shape
            # record the Training Logs' step strip is built from (runs
            # recorded before it carry the two scaler stages).
            "stages": list(STAGE_ORDER),
            "boot_reps": min(max(int(self.args.boot_reps), 200), 200_000),
            "boot_block": max(2, int(self.args.boot_block)),
            "sweeps": int(self.args.sweeps),
            "max_evals": int(self.args.max_evals),
            # The loss the sweep minimized (the ledger's record — an
            # annualized-return objective measured no better in-sample
            # and worse out of sample, 2026-12-15; loss.py's docstring).
            "objective": CALMAR_LOSS.metric_name,
            # The INPUT stage the study's signals were normalized by —
            # the ledger's study-shape record (never searched; every
            # candidate and baseline reads the same normalized signals).
            "normalize": NormalizeCfg().model_dump(),
            # The NO-ACTION consumption state the study evaluated under
            # (2026-12-16, user-directed "integrate no action to
            # singleton strategy in Model config ... set up rules to
            # ensure high confidence evidence shall then ship"): the
            # custom family's admitted-marks suppression ON — every
            # candidate AND the baseline grade the suppressed stream
            # (the algo's ALGO_PARAM_KEYS carries the block to
            # apply_signals), and the ship writes the same block into
            # best_params. Since 2026-12-17 (user-directed "bring all
            # custom signals to strategy singleton to get optimized")
            # the block's per-rule ``rules`` admission flags are
            # SEARCHED — the admission stage's winner overwrites this
            # seed before the baselines run.
            "no_action": {"enabled": True},
            # The TEST PROTOCOL the run graded under (the ledger's
            # study-shape record): "walkforward" with its parameters, or
            # "split" (the former single holdout).
            "protocol": str(self.args.protocol),
            "walkforward": self.wf_cfg.model_dump(),
            "wf_sweeps": int(self.wf_sweeps),
            # The SHIP POLICY the run wrote under (the ledger's study-shape
            # record — the UI reads it to render a run's ship outcome with
            # the semantics of its own era): "on-complete" since 2026-12-16
            # (user-directed "ship on every training" — the train gate's
            # verdict is advisory, every completed study upserts the
            # winner's kernels); absent on runs recorded before, whose
            # gate FAIL really did retain the previous config.
            "ship": "on-complete",
        }
        if self.args.statics_json:
            overrides = json.loads(self.args.statics_json)
            if not isinstance(overrides, dict):
                raise TypeError("--statics-json must be a JSON object")
            self.statics.update(overrides)

        self.test_frac = min(max(float(self.args.test_frac), 0.0), 0.5)
        self.sweeps = max(1, int(self.args.sweeps))
        self.max_evals = max(10, int(self.args.max_evals))
        self.boot_reps = min(max(int(self.args.boot_reps), 200), 200_000)
        self.boot_block = max(2, int(self.args.boot_block))
        # The fold budget defaults to the run's own once it is known.
        if self.args.wf_max_evals is None:
            self.wf_max_evals = self.max_evals
        else:
            self.wf_max_evals = max(10, int(self.args.wf_max_evals))
        self.statics["wf_max_evals"] = int(self.wf_max_evals)

    async def run(self) -> None:
        conn = self.conn
        args = self.args
        statics = self.statics
        test_frac = self.test_frac

        if args.archive:
            # --archive is a DECLARED NO-OP here (user-directed
            # 2026-12-16: declare on every task; no-op with the reason
            # where the compare cannot decide anything). Training is a
            # FULL deterministic sweep each run — the staged trainer
            # replays every kernel coordinate over the study's codes and
            # rewrites algo_configs / training_runs / training_trials
            # wholesale — so there is no incremental target whose
            # history a source-vs-DB key compare could narrow; the
            # flag is NOT passed to the post-training singleton run
            # either (that spawn carries --force already, and
            # --archive + --force is exit 2).
            logger.info(
                "[archive] not applicable: training is a full "
                "deterministic sweep (nothing incremental to diff); "
                "running the plain sweep")

        # --codes all: the sec_type's full universe, resolved now that
        # the connection is open (the PASSED scope — never a constant)
        codes = self.codes
        if self.scope.kind in ("all", "important"):
            codes = await self.scope.resolve(conn, args.sec_type)
            if not codes:
                logger.error(f"error: no {args.sec_type} codes with data "
                             f"to train on")
                sys.exit(2)
            logger.info(f"scope: {self.scope.describe()} — {len(codes)} "
                        f"{args.sec_type} code(s)")
        elif args.sec_type == "stock":
            from strategy._common.fetch import validate_important_stock_codes

            try:
                await validate_important_stock_codes(conn, codes)
            except ValueError as exc:
                logger.error(f"error: {exc}")
                sys.exit(2)

        # The portfolio: the trainer optimizes the convolution kernels
        # over its families and persists under the ft-less
        # 'portfolio:...' name — the same key a mixed Run Strategy loads
        # its kernel config from.
        selection = _parse_selection(args.algo)
        families = sorted(selection)
        collector = AlgoSignalCollector(selection)
        # The study's ONE fetch carries every curve a candidate may read:
        # the valuation and risk source curves ride the frame whatever
        # weights the sweep tries (a run fetches them only for a kernel
        # that reads them — the trainer cannot know its winner yet), and
        # it NORMALIZES the families' events (the probe kernel's stage,
        # on at its default) before the search starts.
        probe = KernelParams.sources_probe(args.sec_type)
        collector.set_kernel_sources_cfg(probe)
        strategy_name = portfolio_name(selection)
        logger.info(f"\n=== kernel training '{strategy_name}' on "
              f"{args.sec_type} {codes} ===")
        logger.info(f"  families ({len(families)}): {families}")
        logger.info(f"  signal normalization: {probe.normalize.describe()}"
              " — each event sized by its recorded confidence's "
              "own-history percentile rank (own family, side and code; "
              "causal, expanding); every baseline and candidate reads "
              "the same normalized signals")
        logger.info(f"  fixed: fee {statics.get('fee_rate')} · "
              f"slippage {statics.get('slippage_band')} · "
              f"ft {statics.get('fault_tolerance')} · conf_threshold and "
              f"min_holding_period at the production defaults (measured "
              f"flat in-sample, 2026-12-15 — never searched) · objective: "
              f"{CALMAR_LOSS.metric_name} under the "
              f"{CALMAR_LOSS.MAX_DD_LIMIT:.0%} drawdown cap")
        logger.info("  method: baselines (gate-only naive / full-naive) → "
              "STAGE A gate sweeps — family selection, history off → "
              "STAGE B history sweeps — the descriptor tensor's (lag "
              "day, descriptor, side) weights, gate frozen → "
              "STAGE C scaling — the amplification grid, then the "
              "continuous dims' sweeps (the valuation / risk curves, the "
              "position), everything else frozen → grade (test) → train "
              "gate vs the gate-only baseline (ADVISORY verdict) → ship "
              "+ run")

        # Fetch ONCE — every backtest runs purely in-memory. Mixed mode
        # populates the collector's per-algo frames as a fetch side
        # effect (the unified df carries only OHLC + keys).
        df = await collector.fetch_signal_data(conn, args.sec_type, codes)
        if df.empty:
            logger.error("error: fetched data is empty — check codes/sec_type")
            sys.exit(2)
        dfs = {code: g for code, g in df.groupby("code", sort=False)}
        missing = [c for c in codes if c not in dfs]
        if missing:
            logger.info(f"warning: no data for codes {missing} (skipped)")
        codes = [c for c in codes if c in dfs]

        # The search space over the study's families. The gate's DIMS
        # (``_kernel.gate_dims``): the families, the individual custom
        # rules (the custom family's own frame carries their columns)
        # and the co-fire dims (derived at pack time from the families'
        # signals) — one Stage A coordinate each. A custom-rule family
        # rides the gate and never a day's readings; a continuous dim
        # gets its Stage C coordinate only when its source curve has
        # data on these frames (the position dim always does).
        dims_available = _dims_available(dfs, args.sec_type)
        gate_dims = [d.key for d in available_gate_dims(families)]
        space = KernelSpace(
            families=families, dims_available=dims_available,
            gate_dims=gate_dims)
        logger.info(f"  space: {len(space.coordinates)} coordinates "
              f"({len(gate_dims)} gate dims — {len(space.gate_family_dims)} "
              f"family dims of {len(families)} selected, "
              f"{len(gate_dims) - len(space.gate_family_dims)} custom-rule / "
              f"co-fire dims + "
              f"{sum(1 for c in space.coordinates if c[0] == 'day')} "
              f"history (lag day × descriptor × side) + 1 amplify + "
              f"{len(dims_available)} continuous) · "
              f"space {self._fmt_space_size(space)} · "
              f"continuous dims with data: "
              f"{', '.join(dims_available) or 'none'} · "
              f"sweeps: {self.sweeps}/stage · max-evals: {self.max_evals} · "
              f"seed: {args.seed} · test-frac: {test_frac:.2f}")

        # ------------------------------------------------------------------
        #  The TEST PROTOCOL. The walk-forward needs a date axis long
        #  enough for its test blocks; otherwise the positional split
        #  stands in (logged) — the rollback's own path.
        # ------------------------------------------------------------------
        use_walk = False
        n_dates = int(df["date"].nunique())
        wf_folds = FoldPlan.folds_on_axis(n_dates, self.wf_cfg)
        if args.protocol == "walkforward":
            if wf_folds >= int(self.wf_cfg.min_blocks):
                use_walk = True
            else:
                logger.info(
                    f"  walk-forward: the date axis ({n_dates} rows) hosts "
                    f"only {wf_folds} test block(s) of "
                    f"{self.wf_cfg.block_rows} rows within the "
                    f"{self.wf_cfg.min_lookback_rows}-row minimum lookback "
                    f"— fewer than {self.wf_cfg.min_blocks}; the positional "
                    f"split stands in")
        if use_walk:
            train_dfs = test_dfs = dfs
            ledger_test_frac = (
                wf_folds * self.wf_cfg.block_rows / float(n_dates))
            ledger_trials = self.max_evals + wf_folds * self.wf_max_evals
        else:
            train_dfs, test_dfs = _split_unified(dfs, test_frac)
            ledger_test_frac = test_frac
            ledger_trials = self.max_evals
        segments = split_mixed_segments(collector, test_frac)
        backtester = SegmentBacktester(collector, segments)
        if use_walk:
            graded = ("the fold-0 lookback window at its lightest weight "
                      "beside the blocks" if self.wf_cfg.grade_training
                      else "the test blocks only")
            logger.info(f"  protocol: WALK-FORWARD — {wf_folds} test block(s) "
                        f"of {self.wf_cfg.block_rows} rows over the last "
                        f"{wf_folds * self.wf_cfg.block_rows} rows (through "
                        f"the latest bar); each block is decided by the fold "
                        f"trained on the trailing lookback before its "
                        f"boundary — min {self.wf_cfg.min_lookback_rows} rows "
                        f"(5y), max {self.wf_cfg.max_lookback_rows} rows "
                        f"(8y), earlier rows forgotten; the walk is graded "
                        f"with an exponential decay of half-life "
                        f"{self.wf_cfg.half_life_rows or 'none'} row(s) "
                        f"({graded}), the test rows also as a "
                        f"flat-start test segment (the CI + the risk score) — "
                        f"the gate's strict-win verdict over the "
                        f"gate-only baseline (ANDed with the block-bootstrap "
                        f"CI support on the Δ annualized return, "
                        f"{self.boot_reps} reps, mean block "
                        f"L={self.boot_block}) is ADVISORY — the kernels "
                        f"ship on every completed study · fold budget "
                        f"{self.wf_max_evals} evals x {self.wf_sweeps} sweep(s)")
        elif test_frac > 0.0:
            logger.info(f"  protocol: split — sweep on the training span, "
                        f"train gate on the test span "
                        f"(last {test_frac:.0%} of each code's rows, untouched "
                        f"by the sweep) — the gate's strict test win over the "
                        f"gate-only baseline (ANDed with the block-bootstrap "
                        f"CI support on the Δ annualized return, "
                        f"{self.boot_reps} reps, mean block "
                        f"L={self.boot_block}) is ADVISORY — the kernels "
                        f"ship on every completed study")
        study = KernelStudy(
            backtester=backtester, sec_type=args.sec_type, codes=codes,
            dfs=train_dfs, test_dfs=test_dfs, statics=statics,
        )

        # ------------------------------------------------------------------
        #  THE NO-ACTION ADMISSION STAGE (2026-12-17, user-directed
        #  "bring all custom signals to strategy singleton to get
        #  optimized", then "the no action also has weight"): the custom
        #  tier's admitted marks' per-rule WEIGHTS (the signal-weight
        #  vocabulary; 0 = the rule's marks out of the pool, >= 1 the
        #  full drop, in between a partial damp) swept greedily at the
        #  naive gate-only kernel over the FULL-series pack — BEFORE the
        #  baselines, the staged search and the walk's pack build, so
        #  the winning vector fixes the pack basis the whole study
        #  grades under (every array cache builds at it). An
        #  INPUT-STAGE decision (the normalize-sizing class): decided
        #  once per study on the full span, recorded as such, never
        #  re-decided per stage or fold. Ships into the run's
        #  ``no_action`` block beside the kernel.
        # ------------------------------------------------------------------
        admission_lines: list = []
        admission_winner = sweep_no_action_admission(
            study, families,
            log_line=lambda s: (logger.info(s),
                                admission_lines.append(s)),
        )
        if admission_winner is not None:
            study.admission = admission_winner
            statics["no_action"] = {
                "enabled": True,
                "rules": dict(admission_winner),
            }
            statics["no_action_admission"] = {
                "stage": "admission (full-span, before the baselines)",
                "sweeps": ADMISSION_SWEEPS,
                "log": admission_lines,
            }
        if use_walk:
            # ONE full-series pack for every fold (the families' GPU pass
            # runs once); the evaluator is the search's training grade.
            t0 = time.perf_counter()
            cache = study.get_array_cache(
                "full", study.eval_params(KernelParams(gate={})))
            if cache is None:
                raise SystemExit("walk-forward needs the array cache — "
                                 "the study's backtester is not a mixed one")
            study.walkforward = WalkForwardEvaluator(
                study, cache, self.wf_cfg, dfs)
            logger.info(f"  signal pack (cudf.pandas family pass, ONCE for "
                        f"the whole walk): {time.perf_counter() - t0:.1f}s · "
                        f"{cache.n_rows} rows · {len(cache.gate_dims)} gate "
                        f"dims · {len(cache.dims)} curve dims")
            walk_pack_seconds = time.perf_counter() - t0

        # ------------------------------------------------------------------
        #  Training-process persistence: 'running' header rows (one per
        #  code) BEFORE the study, so crashed runs stay visible in the
        #  UI; flipped to completed/failed + trials after the study.
        # ------------------------------------------------------------------
        run_ids = [
            await training_store.start_training_run(
                conn, args.sec_type, code, strategy_name,
                trials=ledger_trials, seed=args.seed,
                test_frac=ledger_test_frac, statics=statics, gpu_mode=args.gpu,
            )
            for code in codes
        ]

        # ------------------------------------------------------------------
        #  The method: coordinate sweep (training), then the test grade +
        #  gate.
        # ------------------------------------------------------------------
        search = CoordinateSweepSearch(
            study, space, seed=args.seed, max_sweeps=self.sweeps,
            max_evals=self.max_evals, log=lambda msg: logger.info(msg),
            capture_trial_paths=not use_walk,
        )
        walk_info: dict = {}
        if use_walk:
            walk_info["pack_seconds"] = round(walk_pack_seconds, 2)
        try:
            if use_walk:
                outcome = self._walk_forward(study, space, search, walk_info)
                # The ledger's log: fold 0's lines, one line per middle
                # fold, the last fold's lines — then everything appended
                # below (the grades, the gate, the diagnostics).
                search = walk_info["search"]
                search.log_lines = walk_info["log_lines"]
            else:
                outcome = search.run()
        except Exception as exc:
            lines = walk_info.get("log_lines") or search.log_lines
            log_text = "\n".join(lines)
            for run_id in run_ids:
                await training_store.finish_training_run(
                    conn, run_id, "failed",
                    error_text=f"{type(exc).__name__}: {exc}",
                    log_text=log_text,
                )
            raise

        # ------------------------------------------------------------------
        #  Grade (test): the winner AND the gate-only baseline — the ship
        #  comparator is the production default (what the portfolio runs
        #  untrained). Full-series bundles: report only. On a gated study
        #  the two test grades also capture their pooled daily level
        #  paths — the gate's bootstrap reads them.
        # ------------------------------------------------------------------
        winner_cfg = space.freeze(outcome["draft"])
        baseline_cfg = space.naive_gate_only()
        test_paths = test_base_paths = test_alpha_paths = None
        walk_winner = walk_baseline = walk_report = None
        if use_walk:
            # The walk-forward's test: the stitched walk (the α Calmar
            # decay-weighted grade, raw faces beside) + the flat-start
            # test segment (reference engine: the official risk score;
            # the bootstrap's paths, plus the winner's alpha path).
            (test_winner, test_baseline, test_paths, test_base_paths,
             test_alpha_paths, walk_winner, walk_baseline,
             walk_report) = self._walk_grade(
                study, space, outcome, walk_info, winner_cfg, baseline_cfg)
        elif test_frac > 0.0:
            test_winner, test_paths = grade(study, winner_cfg, segment="test",
                                            capture_pooled=True)
            test_baseline, test_base_paths = grade(study, baseline_cfg,
                                                   segment="test",
                                                   capture_pooled=True)
        else:
            test_winner = grade(study, winner_cfg, segment="test")
            test_baseline = grade(study, baseline_cfg, segment="test")
        full_winner = grade(study, winner_cfg, segment="full", frames=dfs)
        full_baseline = grade(study, baseline_cfg, segment="full", frames=dfs)

        def _face(bundle: dict) -> str:
            alpha = (f" · α pnl {bundle.get('alpha_pnl')} (β "
                     f"{bundle.get('beta_pnl')}, α ann on capital "
                     f"{bundle.get('alpha_ann_return_capital')})"
                     if bundle.get("alpha_pnl") is not None else "")
            return (f"loss {bundle['loss']} · calmar "
                    f"{bundle.get('calmar')} · ret {bundle.get('total_return')}"
                    f" · dd {bundle.get('max_dd_pct')} · risk "
                    f"{bundle.get('risk_score')} · trades "
                    f"{bundle.get('n_trades')} · ann {bundle.get('ann_return')}"
                    f" / on capital {bundle.get('ann_return_capital')}"
                    + alpha)

        grade_lines = []
        if use_walk:
            ev = study.walkforward
            inc = walk_report["incremental"]
            grade_lines.extend([
                f"  grade (walk α-calmar, decay-weighted, half-life "
                f"{ev.cfg.half_life_rows} rows) winner   : {_face(walk_winner)}",
                f"  grade (walk α-calmar, decay-weighted, half-life "
                f"{ev.cfg.half_life_rows} rows) baseline : {_face(walk_baseline)}",
                f"  walk weight shares: training block "
                f"{walk_report['weight_shares']['training']:.1%} · test "
                f"blocks {walk_report['weight_shares']['test']:.1%} · "
                f"{walk_report['plan']['n_folds']} test block(s) "
                f"{walk_report['plan']['first_test']} → "
                f"{ev.plan.test_ends[-1]}",
                f"  walk alpha/beta: {walk_report['alpha']['n_blocks']} "
                f"block(s) · α hit {walk_report['alpha']['hit_rate']} · "
                f"α mean {walk_report['alpha']['mean_alpha']} (up-blocks "
                f"{walk_report['alpha']['mean_alpha_up']} / down-blocks "
                f"{walk_report['alpha']['mean_alpha_down']}, the "
                f"avoidance credit) · worst "
                f"{walk_report['alpha']['worst_alpha']} · α total "
                f"{walk_report['alpha']['alpha_total']} vs β total "
                f"{walk_report['alpha']['beta_total']}",
                f"  walk incremental: {inc['evaluations']} kernel-fold "
                f"grade(s) · {inc['bundle_hits']} dictionary hit(s) · "
                f"{inc['blend_calls']} blend(s) ({inc['column_hits']} column "
                f"reuse(s)) · {inc['extensions']} extension(s) / "
                f"{inc['fresh']} from row 0 · engine rows computed "
                f"{inc['rows_computed']} vs {inc['rows_full_recompute']} "
                f"from scratch ({inc['rows_computed'] / max(1, inc['rows_full_recompute']):.0%})",
            ])
        grade_lines.extend([
            f"  grade (test) winner   : {_face(test_winner)}",
            f"  grade (test) baseline : {_face(test_baseline)}",
            f"  full-series winner   : calmar {full_winner.get('calmar')} "
            f"(ret {full_winner.get('total_return')}, dd "
            f"{full_winner.get('max_dd_pct')}, ann "
            f"{full_winner.get('ann_return')} / on capital "
            f"{full_winner.get('ann_return_capital')}) — report only",
        ])
        search.log_lines.extend(grade_lines)
        for line in grade_lines:
            logger.info(line)

        # ------------------------------------------------------------------
        #  The train gate's ADVISORY verdict (2026-12-16, user-directed
        #  "ship on every training"): the strict test win over the
        #  gate-only baseline (preference: loss, then risk score) ANDed
        #  with the bootstrap CI support is still computed and recorded —
        #  report.gate + this log line + the UI's verdict chip — but it no
        #  longer blocks the ship: the walk-forward shipped 0 of 10
        #  studies under it (the trained kernel ties the naive blend block
        #  by block), so every completed training now upserts the winner's
        #  kernels and the verdict rides as evidence. When the uncertainty
        #  layer cannot compute (no trades / empty paths), the point rule
        #  stands alone with a logged note.
        # ------------------------------------------------------------------
        gate_pass = None
        uncertainty = None
        # The point rule's two bundles: the decay-weighted walk grades
        # under the walk-forward, the test segment grades under the split.
        gate_winner = walk_winner if use_walk else test_winner
        gate_baseline = walk_baseline if use_walk else test_baseline
        if test_frac > 0.0:
            point_win = _preference(gate_winner) < _preference(gate_baseline)
            uncertainty = _gate_uncertainty(
                args, test_winner, test_baseline, test_paths, test_base_paths,
                alpha_paths=test_alpha_paths)
            ci_ok = _ci_support(uncertainty)
            if ci_ok is None:
                gate_pass = point_win
                note = (f"CI support unavailable "
                        f"({(uncertainty or {}).get('skipped_reason') or 'no paths'})"
                        f" — the point rule stands alone")
            else:
                gate_pass = point_win and ci_ok
                row = (uncertainty["stationary"].get("alpha_annualized")
                       or uncertainty["stationary"]["delta_annualized"])
                d_row = uncertainty["stationary"]["delta_annualized"]
                note = (f"α ann {uncertainty['level']:.0%} CI "
                        f"[{row.get('ci_low')}, {row.get('ci_high')}] "
                        f"(vs buy-and-hold) · Δann CI "
                        f"[{d_row.get('ci_low')}, {d_row.get('ci_high')}] "
                        f"(vs naive) · stationary L={uncertainty['block']}, "
                        f"{uncertainty['reps']} reps · CI support "
                        f"{'yes' if ci_ok else 'NO'}"
                        + ("" if point_win else " · point win NO"))
            search.log_lines.append(
                f"  train gate{' (walk-forward)' if use_walk else ''} "
                f"(ADVISORY — the kernels ship regardless): "
                f"{'PASS' if gate_pass else 'FAIL'} — winner "
                f"{_preference(gate_winner)} vs baseline "
                f"{_preference(gate_baseline)} (loss, risk) · {note}")
            logger.info(search.log_lines[-1])

        # ------------------------------------------------------------------
        #  Report-only diagnostics over the sweep's trial family (CSCV
        #  PBO + the winner's Deflated Sharpe) + the Bonferroni line on
        #  the gate's Δ p — computed regardless of the gate, never
        #  deciding a ship.
        # ------------------------------------------------------------------
        diagnostics = _trial_diagnostics(
            search, study, int(outcome["winner_trial_no"]))
        pbo = diagnostics.get("pbo") or {}
        if uncertainty and pbo.get("n_trials"):
            row = (uncertainty.get("stationary") or {}).get(
                "delta_annualized") or {}
            if row.get("p_better") is not None:
                n = int(pbo["n_trials"])
                p_raw = 1.0 - float(row["p_better"])
                diagnostics["bonferroni"] = {
                    "p_raw": round(p_raw, 4),
                    "p_adj": round(min(1.0, p_raw * n), 4),
                    "n_trials": n,
                }
        if uncertainty or diagnostics:
            search.log_lines.append(
                f"  diagnostics: PBO {pbo.get('value', pbo.get('skipped', '–'))}"
                f" · DSR {(diagnostics.get('dsr') or {}).get('dsr', (diagnostics.get('dsr') or {}).get('skipped', '–'))}"
                f" · bootstrap {((uncertainty or {}).get('seconds'))}s"
                f" — report only")
            logger.info(search.log_lines[-1])

        outcome.update({
            "test_metrics": test_winner,
            "test_baseline": test_baseline,
            "best_params": {
                # The persisted shape (v11): a TRAINED kernel lists every
                # continuous dim explicitly — a dim the scaling stage
                # left inert carries weight 0 — and only the live day
                # rows (portfolio_params dumps the same way, so the run's
                # fingerprint matches the row).
                "kernel": winner_cfg.params_dump(),
                "conf_threshold": study.eval_params(winner_cfg)
                    ["conf_threshold"],
                "min_holding_period": study.eval_params(winner_cfg)
                    ["min_holding_period"],
                "params_version": winner_cfg.params_version,
                # The no-action consumption state (2026-12-16; the
                # per-rule ADMISSION flags trainable since 2026-12-17 —
                # the admission stage's winner rides statics.no_action
                # and ships with the kernels; the run's
                # _resolve_portfolio_params reads the row's block and
                # the custom family's apply_signals consumes it).
                "no_action": dict(self.statics.get("no_action")
                                  or {"enabled": True}),
            },
            # The ledger carries the FULL kernel shape (every continuous
            # kernel's block, inert or not — the Training Logs show all).
            "winner_kernel": winner_cfg.model_dump(),
            "report": {
                # The gate's two bundles: the decay-weighted walk grades
                # under the walk-forward (``report.walkforward`` carries
                # the test segment's beside them), the test segment grades
                # under the split.
                "gate": {
                    "passed": gate_pass,
                    "winner": gate_winner,
                    "baseline": gate_baseline,
                    # The uncertainty bundle (bootstrap CIs on the Δ —
                    # the Training Logs' Gate tile renders the table).
                    "uncertainty": uncertainty,
                },
                "full_series": {
                    "winner": full_winner,
                    "baseline": full_baseline,
                },
                # The hierarchical stages' blocks (search.py's outcome):
                # per-stage seed / evals / committed moves / winner —
                # the Training Logs' Stage A/B/C tiles read these. Under
                # the walk-forward these are the LAST fold's (the kernel
                # that ships); ``report.walkforward.folds`` carries every
                # fold's own.
                "stages": outcome.get("stages") or {},
                # The TRAINING SPAN's dates under the split protocol (the
                # training grade's first/last row across the codes) — the
                # walk-forward's folds carry each fold's own window
                # (train_start → trained_through) instead.
                **({} if use_walk
                   else {"train_span": _frames_span(train_dfs)}),
                # The walk-forward's record (``_walk_grade``): the plan,
                # the decay's weight shares, the per-fold rows (training grade,
                # the block's test PnL), the test segment grades, the
                # incremental engine's tally. Absent under the split.
                "walkforward": walk_report,
                # Report-only: CSCV PBO + Deflated Sharpe + Bonferroni.
                "diagnostics": diagnostics,
            },
            "space_size": min(int(outcome.get("space_size") or 0),
                              2 ** 31 - 1),
        })

        # ------------------------------------------------------------------
        #  Flip the header rows to 'completed' with the outcome, then
        #  bulk-insert the buffered trial rows (one per evaluated
        #  kernel) under EVERY run row — the study is cross-code, but
        #  the UI queries runs+trials per code. Best-effort (the
        #  training_store contract): the ledger is diagnostic — a write
        #  failure must not lose a finished study's outcome.
        # ------------------------------------------------------------------
        log_text = "\n".join(search.log_lines)
        n_rows = 0
        try:
            for run_id in run_ids:
                await training_store.finish_training_run(
                    conn, run_id, "completed", outcome=outcome,
                    log_text=log_text,
                )
                n_rows += await training_store.insert_trials(
                    conn, run_id, search.trial_records,
                )
        except Exception as exc:  # noqa: BLE001 — never kill a finished study
            from _common.caution_log import record

            logger.warning(f"[training] persisting the run history FAILED "
                           f"({type(exc).__name__}: {exc}) — the study's "
                           f"outcome is not affected")
            record(
                "service", "error",
                "Train Model could not persist its run history "
                "(strategy.training_runs / training_trials) — the header "
                "may stay 'running' with no trial rows",
                dedupe_key="_kernel.train:persist-failed",
                detail={"algo": args.algo, "sec_type": args.sec_type,
                        "codes": codes,
                        "error": f"{type(exc).__name__}: {exc}"[:2000]},
            )
        else:
            logger.info(f"[training] persisted {len(run_ids)} run row(s) + "
                  f"{n_rows} trial row(s) (one per evaluated kernel)")

        # ------------------------------------------------------------------
        #  Summary
        # ------------------------------------------------------------------
        s_m, o_m = outcome["search_metrics"], outcome["test_metrics"]
        logger.info(f"\n=== training summary (winner: trial "
              f"#{outcome['winner_trial_no']} of {outcome['n_evals']} "
              f"evaluated) ===")
        logger.info(f"  winner kernels = "
              f"{self._fmt_kernel(winner_cfg, space.families, space)}")
        logger.info(f"  search (training) = calmar {s_m.get('calmar')} "
              f"(loss {s_m.get('loss')}, ret {s_m.get('total_return')}, "
              f"dd {s_m.get('max_dd_pct')}, trades {s_m.get('n_trades')}, "
              f"ann {s_m.get('ann_return')} / on capital "
              f"{s_m.get('ann_return_capital')})")
        logger.info(f"  grade (test)    = calmar {o_m.get('calmar')} "
              f"(ret {o_m.get('total_return')}, dd {o_m.get('max_dd_pct')}, "
              f"risk {o_m.get('risk_score')}, ann {o_m.get('ann_return')} / "
              f"on capital {o_m.get('ann_return_capital')})")
        if walk_report is not None:
            logger.info(f"  walk-forward    = {walk_report['plan']['n_folds']} "
                  f"test block(s) · {walk_report['n_evals_total']} trial(s) "
                  f"over {len(walk_report['folds'])} fold(s) · "
                  f"{walk_report['folds'][-1]['seconds']:.1f}s in the last "
                  f"fold")

        # ------------------------------------------------------------------
        #  Ship rule (2026-12-16, user-directed "ship on every training"):
        #  the winner's kernels are upserted on EVERY completed study —
        #  the train gate's test verdict (above) is advisory evidence, not
        #  a blocker (under it the walk-forward shipped 0 of 10 studies
        #  and Train Model could never refresh the model config). The one
        #  exception: a winner parameter-identical to the gate-only
        #  baseline — the sweep committed nothing, so the row would be a
        #  no-op duplicate of the default kernel. --no-upsert still wins
        #  over both (study / dry-run mode).
        # ------------------------------------------------------------------
        ungated = test_frac <= 0.0
        noop_winner = winner_cfg.model_dump() == baseline_cfg.model_dump()
        ship = (not args.no_upsert) and not noop_winner
        if args.no_upsert:
            logger.info("\n--no-upsert: best params NOT written to algo_configs.")
        elif noop_winner:
            logger.info("\n[train-gate] the sweep committed nothing — the "
                  "winner is parameter-identical to the gate-only baseline; "
                  "NOT written to algo_configs (the config is already that "
                  "kernel — nothing to refresh).")
        else:
            n = await upsert_best_params_for_codes(
                conn, args.sec_type, codes, strategy_name,
                outcome["best_params"],
            )
            logger.info(f"\n[algo_configs] upserted the trained kernels for "
                  f"{n} code(s) ({args.sec_type}, strategy '{strategy_name}', "
                  f"trained row [today, ∞], is_default=FALSE"
                  + (f" — SHIPPED ON COMPLETE (the test gate verdict "
                     f"{'PASS' if gate_pass else 'FAIL'} is advisory)"
                     if gate_pass is False else "")
                  + (f", UNGATED (--test-frac 0)" if ungated else "")
                  + f", params_version {winner_cfg.params_version}"
                  + ") — next Run Strategy will use them.")

        # ------------------------------------------------------------------
        #  FINAL RESULT of a finished training = a real strategy run through
        #  the code trend with the finished active model config params
        #  (2026-12-14, user-directed: "Train model btn while on trains also
        #  in the final run through the code trend with the finished model
        #  config params"). Since 2026-12-16 the training's own kernels ship
        #  on EVERY completed study, so the final run executes them (the
        #  test gate verdict rides as advisory). Skipped only under --no-run
        #  or --no-upsert (study / dry-run modes).
        # ------------------------------------------------------------------
        if args.no_run:
            logger.info("\n--no-run: post-training strategy run SKIPPED "
                  "(study only — run history gets no record).")
        elif args.no_upsert:
            logger.info("\n--no-upsert: post-training strategy run SKIPPED "
                  "(dry-run mode — algo_configs was not updated).")
        else:
            if noop_winner:
                logger.info("\n[train-gate] nothing new shipped — running "
                      "post-training strategy with the retained active "
                      "model config (strategy.algo_configs unchanged).")
            run_rc = await asyncio.to_thread(
                _run_trained_strategy, args.algo, args.sec_type, codes)
            if run_rc != 0:
                # Propagate honestly: the training's final result FAILED,
                # so the command fails even though the study completed.
                raise SystemExit(run_rc)

    # ------------------------------------------------------------------
    # The walk-forward protocol
    # ------------------------------------------------------------------
    def _fold_record(self, ev: WalkForwardEvaluator, space: KernelSpace,
                     outcome: dict, fold: int,
                     previous: Optional[KernelParams],
                     seconds: float) -> dict:
        """One fold's ledger row (``report.walkforward.folds``): the
        TRAINING WINDOW it fitted on (``train_start`` → ``trained_through``
        — the fold's trailing lookback, the earliest active code's window
        start on the union date axis), the test block its kernel decides
        (none for the shipping fold), its own search's counts, its
        training grade faces and how many coordinates moved against the
        previous fold's kernel (None on fold 0)."""
        plan = ev.plan
        cache = ev.cache
        bundle = outcome["search_metrics"]
        draft = outcome["draft"]
        changed = None
        if previous is not None:
            changed = sum(
                1 for coord in space.coordinates
                if abs(space.get(draft, coord) - space.get(previous, coord))
                > 1e-9)
        train_start = None
        act = plan.active[fold]
        if act.any():
            slots = [int(cache.date_axis_idx[int(s)])
                     for s, a in zip(plan.starts[fold], act) if a]
            train_start = cache.axis_dates[min(slots)]
        return {
            "fold": int(fold),
            "train_start": train_start,
            "trained_through": cache.axis_dates[plan.axis_bounds[fold] - 1],
            "test_start": (plan.test_starts[fold]
                           if fold < plan.n_folds else None),
            "test_end": (plan.test_ends[fold]
                         if fold < plan.n_folds else None),
            "n_evals": int(outcome["n_evals"]),
            "n_committed": int(outcome["n_committed"]),
            "kernel_changed": changed,
            "seconds": round(float(seconds), 2),
            "train": {key: bundle.get(key) for key in (
                "loss", "calmar", "total_return", "max_dd_pct", "n_trades",
                "n_days", "ann_return", "ann_return_capital",
                "alpha_pnl", "alpha_ann_return_capital")},
        }

    def _walk_forward(self, study: KernelStudy, space: KernelSpace,
                      search0: CoordinateSweepSearch, info: dict) -> dict:
        """The walk-forward's folds (``--protocol walkforward``):
        fold 0 — the lookback-window search (``search0``: baselines →
        Stage A → B → C on the code's trailing lookback before the first
        test block) — then folds 1..K, each the previous fold's winner
        RE-SWEPT by its own search (``run_fold``) on the rows the new
        boundary added to its window. ``study.fold`` is moved before
        each fold (the search's in-sample grade reads it).

        ``info`` (progress survives an exception) takes the ledger's log
        lines (fold 0's, one line per middle fold, the last fold's), the
        current search, the per-fold records (``_fold_record``; the test
        PnLs land in them at the grade) and the fold winners. Returns the
        LAST fold's outcome — the kernel that ships."""
        args = self.args
        ev: WalkForwardEvaluator = study.walkforward
        plan = ev.plan
        log_lines: List[str] = []
        info.update({"log_lines": log_lines, "search": search0})
        kernels: List[KernelParams] = []
        records: List[dict] = []

        def quiet(msg: str) -> None:
            # A middle fold's evaluation lines stay out of the job log
            # (every fold logs its line in the summary loop below).
            if not msg.startswith("    eval #"):
                logger.info(msg)

        study.fold = 0
        logger.info(f"  fold 0/{plan.n_folds}: the lookback — baselines → "
                    f"Stage A → B → C on the trailing window before the "
                    f"first block (min {self.wf_cfg.min_lookback_rows} / max "
                    f"{self.wf_cfg.max_lookback_rows} rows, through "
                    f"{ev.cache.axis_dates[plan.axis_bounds[0] - 1]})")
        t0 = time.perf_counter()
        outcome = search0.run()
        kernels.append(space.freeze(outcome["draft"]))
        records.append(self._fold_record(
            ev, space, outcome, 0, None, time.perf_counter() - t0))
        log_lines.extend(search0.log_lines)
        search = search0
        for k in range(1, plan.n_folds + 1):
            last = k == plan.n_folds
            study.fold = k
            search = CoordinateSweepSearch(
                study, space, seed=args.seed, max_sweeps=self.wf_sweeps,
                max_evals=self.wf_max_evals,
                log=(lambda msg: logger.info(msg)) if last else quiet,
                capture_trial_paths=last,
            )
            info["search"] = search
            t0 = time.perf_counter()
            outcome = search.run_fold(kernels[-1], k)
            seconds = time.perf_counter() - t0
            record = self._fold_record(
                ev, space, outcome, k, kernels[-1], seconds)
            kernels.append(space.freeze(outcome["draft"]))
            records.append(record)
            span = (f"→ decides {record['test_start']} → "
                    f"{record['test_end']}" if not last else
                    "— the SHIPPING kernel")
            line = (f"  fold {k}/{plan.n_folds}: trained "
                    f"{record['train_start']} → {record['trained_through']} "
                    f"{span} · "
                    f"{record['n_evals']} evals · {record['n_committed']} "
                    f"committed · {record['kernel_changed']} coordinate(s) "
                    f"moved · training α-calmar {record['train']['calmar']} "
                    f"(α ann on capital "
                    f"{record['train']['alpha_ann_return_capital']}"
                    f" · raw ann {record['train']['ann_return']} / on capital "
                    f"{record['train']['ann_return_capital']}) · "
                    f"{seconds:.1f}s")
            logger.info(line)
            if last:
                log_lines.extend(search.log_lines)
            else:
                log_lines.append(line)
        info.update({"records": records, "kernels": kernels})
        return outcome

    def _walk_grade(self, study: KernelStudy, space: KernelSpace,
                    outcome: dict, info: dict, winner_cfg: KernelParams,
                    baseline_cfg: KernelParams) -> tuple:
        """The walk-forward's TEST — ``(test_winner, test_baseline,
        test_paths, test_base_paths, test_alpha_paths, walk_winner,
        walk_baseline, walk_report)``:

        * the STITCHED column (fold ``k``'s kernel on test block ``k``,
          the final kernel on the fold-0 lookback window) and the
          gate-only baseline's own column, each read as the walk-forward
          record (``WalkForwardEvaluator.path_of``: the fold-0 lookback
          window under the kernel — the final one's fold-0 grade — and
          ONE book that starts flat at the first boundary and runs
          through the latest bar with the kernel swapped every block);
        * the TEST SEGMENT through the reference engine
          (``reference_test``: the official risk score) — the bootstrap's
          two pooled paths ride it, plus the winner's ALPHA path (the
          test book less the market chords — the CI's skill series);
        * the DECAY-WEIGHTED walk grades in ALPHA space
          (``weighted_grade``: the α Calmar objective, the raw faces
          beside; the test segment's risk score set beside them for the
          gate's tiebreak);
        * ``report.walkforward``: the plan, the decay's weight shares,
          the per-fold records with their block's test PnL and the
          block's BETA (the underlying's own gap) / ALPHA beside it, the
          test segment grades, the test-blocks-only grades, the block
          alpha summary, and the incremental engine's tally."""
        ev: WalkForwardEvaluator = study.walkforward
        plan = ev.plan
        cfg = ev.cfg
        records = info["records"]
        kernels = info["kernels"]
        t0 = time.perf_counter()
        path_w = ev.path_of(winner_cfg, kernels[:-1])
        path_b = ev.path_of(baseline_cfg, [baseline_cfg] * plan.n_folds)
        test_winner = ev.reference_test(path_w, winner_cfg)
        test_baseline = ev.reference_test(path_b, baseline_cfg)
        walk_winner = ev.weighted_grade(path_w)
        walk_baseline = ev.weighted_grade(path_b)
        walk_winner["risk_score"] = test_winner.get("risk_score")
        walk_baseline["risk_score"] = test_baseline.get("risk_score")
        test_paths = {"dates": path_w.test_dates, "levels": path_w.test_levels}
        test_base_paths = {"dates": path_b.test_dates,
                           "levels": path_b.test_levels}
        # The winner's ALPHA path — the test book less the market chords'
        # (the gate bootstrap's skill series: does the trading beat
        # buy-and-hold).
        test_alpha_paths = {"dates": path_w.test_dates,
                            "levels": path_w.test_levels
                                      - path_w.market_test_levels}
        level = 0.0
        betas: List[float] = []
        alphas: List[float] = []
        for k in range(plan.n_folds):
            record = records[k]
            record["test_pnl"] = path_w.test_block_pnl[k]
            record["test_pnl_baseline"] = path_b.test_block_pnl[k]
            beta = round(float(path_w.market_block_pnl[k]), 4)
            alpha = round(float(path_w.test_block_pnl[k]) - beta, 4)
            record["test_beta"] = beta
            record["test_alpha"] = alpha
            betas.append(beta)
            alphas.append(alpha)
            level += float(path_w.test_block_pnl[k])
            record["test_level"] = round(level, 4)
        # The block ALPHA summary: the extra profit from the fluctuation
        # per block, split by the block's own direction — a falling
        # block's alpha is the avoidance credit (its ceiling the flat
        # book's +|gap|), a rising block's the capture above holding.
        up = [a for a, b in zip(alphas, betas) if b > 0]
        down = [a for a, b in zip(alphas, betas) if b < 0]
        alpha_summary = {
            "n_blocks": len(alphas),
            "hit_rate": (round(sum(1 for a in alphas if a > 0.0)
                               / len(alphas), 4) if alphas else None),
            "mean_alpha": (round(sum(alphas) / len(alphas), 4)
                           if alphas else None),
            "mean_alpha_up": (round(sum(up) / len(up), 4) if up else None),
            "mean_alpha_down": (round(sum(down) / len(down), 4)
                                if down else None),
            "worst_alpha": round(min(alphas), 4) if alphas else None,
            "best_alpha": round(max(alphas), 4) if alphas else None,
            "alpha_total": round(sum(alphas), 4),
            "beta_total": round(sum(betas), 4),
        }
        walk_report = {
            "cfg": cfg.model_dump(),
            "plan": {**plan.describe(),
                     "test_starts": list(plan.test_starts),
                     "test_ends": list(plan.test_ends)},
            "weight_shares": ev.weight_shares(),
            "folds": records,
            "test_segment": {"winner": test_winner, "baseline": test_baseline},
            # The block alpha/beta tallies (the per-block skill record).
            "alpha": alpha_summary,
            # The test blocks graded alone (beside the protocol's whole
            # path) — what the decay makes of the walk without the
            # training years.
            "grade_test_only": (
                {"winner": ev.weighted_grade(path_w, include_training=False),
                 "baseline": ev.weighted_grade(path_b, include_training=False)}
                if cfg.grade_training else None),
            "incremental": {
                **ev.stats, "memo_cells": int(ev.memo_cells),
                "seconds": {
                    "signal_pack": info.get("pack_seconds"),
                    "folds": [record["seconds"] for record in records],
                    "test": round(time.perf_counter() - t0, 2)}},
            "n_evals_total": int(sum(r["n_evals"] for r in records)),
        }
        return (test_winner, test_baseline, test_paths, test_base_paths,
                test_alpha_paths, walk_winner, walk_baseline, walk_report)

    # ------------------------------------------------------------------
    @staticmethod
    def _fmt_space_size(space: KernelSpace) -> str:
        return f"{space.space_size():.2g}"

    @staticmethod
    def _fmt_kernel(cfg, families: list, space: "KernelSpace") -> str:
        """One-line render of the trained kernels (the summary log): the
        gate face (the family dims, then the dim keys the map names — the
        individual custom rules, the co-fire dims), the history tensor's
        live cells, the amplification and the continuous kernels that
        carry weight. A ``total`` cell keeps the former day-row face
        (``t-3{buy:1, sell:0.5}``); another descriptor names itself
        (``t-3:mean{…}``)."""
        gate = cfg.gate or {f: 1.0 for f in space.families}
        dim_keys = sorted(k for k in gate if ":" in k)
        family_dims = [f for f in space.families if is_gate_family(f)]
        parts = [f"gate{{{', '.join(
            f'{f}:{gate.get(f, 0.0):g}' for f in family_dims + dim_keys)}}}"]
        for lag, desc, buy, sell in cfg.history_cells():
            name = f"t-{lag}" if desc == DEFAULT_HISTORY_DESCRIPTOR \
                else f"t-{lag}:{desc}"
            parts.append(f"{name}{{buy:{buy:g}, sell:{sell:g}}}")
        parts.append(f"amp {cfg.amplify:g}")
        continuous = cfg.live_dim_weights()
        if continuous:
            parts.append(
                "continuous{"
                + ", ".join(f"{name}:{w:g}" for name, w in continuous.items())
                + "}")
        today_only = [f for f in families if f in TODAY_ONLY_FAMILIES]
        if today_only:
            parts.append(f"[{', '.join(today_only)} ride the gate only]")
        return " ".join(parts)


if __name__ == "__main__":
    KernelTrainStrategy().execute()
