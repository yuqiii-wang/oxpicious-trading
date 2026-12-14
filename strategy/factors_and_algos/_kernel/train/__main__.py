"""CLI entry: ``python -m strategy.factors_and_algos._kernel.train``.

The "Train Model" entry point for the UI strategy page (2026-12-12,
user-directed: the Optuna/Omega/Kelly weight-matrix trainer is REMOVED —
this is its replacement). Drives the CONVOLUTION-KERNEL trainer on a
MIXED portfolio — ``--algo macd,mov_rsi``, at least TWO families — and
persists the trained kernels under the FT-LESS ``portfolio:...``
strategy name so the next "Run Strategy" uses them automatically at any
fault tolerance.

THE PARAM (one per candidate): the gate kernel (a weight per family at
t), the five history 1-D kernels (t-1 .. t-5, a weight per family per
lag), the amplification factor and — since 2026-12-13 — the three TODAY
kernels' weights (valuation / risk / position, confidence scalers that
read today only) — searched by the HIERARCHICAL STAGED COORDINATE SWEEP
(:mod:`.search`, the training-method study: why coordinate sweeps are
the right optimizer for a discrete, non-strictly-monotonic loss, and
why the stages run in order) over the closed level vocabulary
0 / 0.5 / 1 / 2 (amplification over its 7-level calibration grid
0 / 0.25 / 0.5 / 0.75 / 1 / 1.5 / 2, decay λ ∈ 0.5 / 0.75 / 0.9 / 1.0).

The method, end to end:

  1. BASELINES — the gate-only naive kernel (the production default:
     today's equal-weight blend) and the full-naive kernel (all lag
     weights 1.0, amplification 1.0) graded on the IN-SAMPLE span.
  2. STAGE A — FAMILY SELECTION: coordinate sweeps over the GATE
     weights alone, history off — which families carry useful
     independent information at t. The gate-only naive kernel seeds
     the stage.
  3. STAGE B — TEMPORAL STRUCTURE: the Stage-A gate FROZEN, coordinate
     sweeps over the HISTORY weights (per the ``--arrangement``
     temporal profile, FREE by default) — which (lag, family) cells
     demonstrate additional predictive value. Seeded from the better
     of the Stage-A winner and that gate with the naive history on.
  4. STAGE C — AMPLIFICATION: gate + history FROZEN, the factor sweeps
     its calibration grid — how hard an agreeing history pushes.
  5. STAGE D — TODAY KERNELS (2026-12-13, user-directed "only Today"):
     everything the earlier stages fixed FROZEN, the valuation / risk /
     position weights sweep (0 / 0.5 / 1 / 2) — how hard cheapness, risk
     and the strategy's own rolling position scale the decision the
     gate/history made. Seeded inert (weight 0): a today kernel ships
     only on a strict improvement. A kernel whose source curve has no
     data on the study's frames gets no coordinate.
  6. GRADE — the winner and the gate-only baseline on the
     OUT-OF-SAMPLE span (last ``--oos-frac`` of each code's rows,
     carved before the sweep and never touched by it): Calmar + the
     official risk score as tiebreak.
  7. TRAIN GATE — the winner ships ONLY on a STRICT OOS win over the
     gate-only baseline (the preference: loss, then risk score) ANDed
     with the BLOCK-BOOTSTRAP CI support on the differential annualized
     return (``bootstrap.py``: the paired stationary bootstrap's 95% CI
     lower bound above 0 — a positive point whose interval spans 0 is
     weak evidence and does not ship; the report carries the Δ
     cumulative / annualized / drawdown / Calmar CIs under both the
     stationary and the moving-block bootstrap). A tie, a loss or an
     unsupported win writes NOTHING — the portfolio keeps its current
     config (the default kernel, or whatever an earlier training
     shipped). Report-only diagnostics ride the run report: the CSCV
     Probability of Backtest Overfitting across the sweep's trial
     family and the winner's Deflated Sharpe Ratio.
  8. SHIP — the winner's params are upserted into
     ``strategy.algo_configs`` (the ``kernel`` block; params_version 8
     when it carries a today-kernel block, else the unchanged v7
     payload) and — user-directed 2026-11-18, kept — the FINAL RESULT of
     a finished training is a REAL strategy run: the run-once CLI
     (``strategy.singleton_trading``, ``--force``, the pinned default
     fault tolerance) is spawned for the same (algo, sec-type, codes),
     so the run history records the trained strategy with no browser
     open. ``--no-run`` skips; skipped under ``--no-upsert`` too, and
     on a gate FAIL.

THE CUSTOM RULES (2026-12-13) join the study as the ``custom`` family
(``--algo ma_cross,macd,custom``): a Stage A gate coordinate like any
family, and NO Stage B lag coordinate — a today-only family is never
accumulated into the history kernels (user-directed "no accumulative
not added to history convolutional kernel").

The evaluation budget (``--max-evals``) is global across the stages
and ALLOCATED BY DEMAND (2026-12-14): a stage's cap is the smaller of
its own full demand (sweeps × alternatives × coordinates) and the
larger of (what is left minus one reserved sweep for every later stage)
and (an equal share of what is left) — the equal shares of the first
form left Stage B (70 coordinates x 3 alternatives a sweep) truncated
mid-sweep while Stages C / D could not spend theirs; a budget too small
for a stage's sweep degrades to equal shares with every stage funded.
Every evaluation lands in
``strategy.training_trials`` with the stage that evaluated it. Search
evaluations reuse each other exactly: a candidate whose blend
reproduces an already-graded decision column reuses that grade (the
evaluation memo), and skip the per-decision reason text and the
official risk score, which only the OOS / full-series grades read.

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
        --arrangement decay --seed 42 \\
        --statics-json '{"fee_rate": 0.001, "slippage_band": 0.03}'
"""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from typing import Optional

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
)
from strategy.factors_and_algos._kernel.data_definitions import (  # noqa: E402
    TODAY_KERNELS,
    TODAY_ONLY_FAMILIES,
)
from strategy.factors_and_algos._kernel.fetch import (  # noqa: E402
    RISK_RANK_COL,
    VALUATION_RANK_COL,
)
from strategy.factors_and_algos._kernel.train.evaluate import (  # noqa: E402
    KernelStudy,
    SegmentBacktester,
    grade,
    split_is_oos,
    split_mixed_segments,
)
from strategy.factors_and_algos._kernel.train.persist import (  # noqa: E402
    upsert_best_params_for_codes,
)
from strategy.factors_and_algos._kernel.train.search import (  # noqa: E402
    CoordinateSweepSearch,
    KernelSpace,
)
from strategy.factors_and_algos._kernel.train import training_store  # noqa: E402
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


def _split_unified(dfs: dict, oos_frac: float):
    """Per-code positional IS/OOS split of the UNIFIED frames (the
    evaluation frames run_evaluation reads; the per-algo frames get the
    same split via ``split_mixed_segments``)."""
    return split_is_oos(dfs, oos_frac)


def _today_available(dfs: dict) -> tuple:
    """Which today kernels have source data on the study's frames.

    The valuation and risk kernels need their curve's rank on the frames
    (the fetch carries it); the position kernel reads the strategy's own
    book and always has data. A kernel with no data gets no Stage D
    coordinate — every candidate would tie its seed, pure spend. Returns
    the names in :data:`TODAY_KERNELS`' order.
    """
    present = ["position"]
    for name, col in (("valuation", VALUATION_RANK_COL),
                      ("risk", RISK_RANK_COL)):
        for frame in dfs.values():
            if col in safe_columns(frame) and bool(frame[col].notna().any()):
                present.append(name)
                break
    return tuple(name for name in TODAY_KERNELS if name in present)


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
    """The OOS preference tuple: (loss, risk score) — lower wins; a
    missing risk score ranks worst (a tiebreak only)."""
    risk = bundle.get("risk_score")
    return (float(bundle.get("loss") or 0.0),
            float(risk) if risk is not None else float("inf"))


def _gate_uncertainty(args, oos_winner: dict, oos_baseline: dict,
                      paths_c, paths_b) -> Optional[dict]:
    """The gate's uncertainty bundle: paired block-bootstrap CIs on the
    candidate-vs-baseline differential (bootstrap.py). Skips itself when
    either side never traded on the gate span — the caller's gate then
    falls back to the point rule with a logged note."""
    if oos_winner.get("no_trades") or oos_baseline.get("no_trades"):
        return {"skipped_reason": "no trades on the gate span"}
    boot = GateBootstrap(BootstrapCfg(
        reps=int(args.boot_reps), block=int(args.boot_block),
        seed=int(args.seed) if args.seed is not None else 0,
    ))
    return boot.run(
        (paths_c["dates"], paths_c["levels"]),
        (paths_b["dates"], paths_b["levels"]),
        float(oos_winner.get("capital") or 0.0),
        float(oos_baseline.get("capital") or 0.0),
    )


def _ci_support(uncertainty: Optional[dict]) -> Optional[bool]:
    """The binding CI: the STATIONARY bootstrap's Δ annualized return,
    95% CI lower bound strictly above 0 — the persistent-improvement
    evidence the point win cannot carry alone. None = not computable."""
    if not uncertainty or "skipped_reason" in uncertainty:
        return None
    row = (uncertainty.get("stationary") or {}).get("delta_annualized") or {}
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
    history → Stage C amplify → Stage D today kernels → OOS grade →
    train gate → ship + run)."""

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
        parser.add_argument("--arrangement", choices=("free", "shared", "decay"),
                            default="free",
                            help="The kernels' TEMPORAL ARRANGEMENT (the "
                                 "arrangement study): 'free' = five "
                                 "independent per-lag kernels (any "
                                 "profile), 'shared' = one kernel applied "
                                 "at every lag (flat episode sum), 'decay' "
                                 "= one kernel with a geometric lag decay "
                                 "λ (recent lags weigh more). All three "
                                 "persist the same free 5-lag kernel "
                                 "shape. Default: free.")
        parser.add_argument("--sweeps", type=int, default=3,
                            help="Coordinate sweep passes PER STAGE (A "
                                 "gate / B history / C amplify; "
                                 "non-strict monotonicity: a later sweep "
                                 "re-tries a coordinate in the context "
                                 "earlier commits built). Default: 3.")
        parser.add_argument("--max-evals", type=int, default=400,
                            help="Hard cap on in-sample evaluations "
                                 "(each one full backtest over the "
                                 "study's codes), GLOBAL across the "
                                 "stages — allocated by each stage's "
                                 "demand (its sweeps x alternatives x "
                                 "coordinates) with one sweep reserved "
                                 "for every later stage, never below an "
                                 "equal share. Default: 400.")
        parser.add_argument("--seed", type=int, default=None,
                            help="Coordinate-shuffle seed (reproducible "
                                 "sweep order). Default: none.")
        parser.add_argument(
            "--statics-json", type=str, default=None,
            help="Static (non-optimized) execution params as a JSON object: "
                 "fee_rate, slippage_band, buy_notional. Defaults come from "
                 "strategy/_trading/constants.py.",
        )
        parser.add_argument("--oos-frac", type=float, default=0.2,
                            help="Fraction of each code's rows reserved as "
                                 "the OUT-OF-SAMPLE span (the train gate's "
                                 "segment — carved before the sweep, never "
                                 "touched by it). The sweep runs on the "
                                 "remaining in-sample rows. 0 disables the "
                                 "gate (everything ships ungated — study "
                                 "mode). Clamped to [0, 0.5]. Default: 0.2.")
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
            "boot_reps": min(max(int(self.args.boot_reps), 200), 200_000),
            "boot_block": max(2, int(self.args.boot_block)),
            "arrangement": self.args.arrangement,
            "sweeps": int(self.args.sweeps),
            "max_evals": int(self.args.max_evals),
        }
        if self.args.statics_json:
            overrides = json.loads(self.args.statics_json)
            if not isinstance(overrides, dict):
                raise TypeError("--statics-json must be a JSON object")
            self.statics.update(overrides)

        self.oos_frac = min(max(float(self.args.oos_frac), 0.0), 0.5)
        self.sweeps = max(1, int(self.args.sweeps))
        self.max_evals = max(10, int(self.args.max_evals))
        self.boot_reps = min(max(int(self.args.boot_reps), 200), 200_000)
        self.boot_block = max(2, int(self.args.boot_block))

    async def run(self) -> None:
        conn = self.conn
        args = self.args
        statics = self.statics
        oos_frac = self.oos_frac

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
        # that reads them — the trainer cannot know its winner yet).
        collector.set_kernel_sources_cfg(KernelParams.sources_probe())
        strategy_name = portfolio_name(selection)
        logger.info(f"\n=== kernel training '{strategy_name}' on "
              f"{args.sec_type} {codes} ===")
        logger.info(f"  families ({len(families)}): {families}")
        logger.info(f"  fixed: fee {statics.get('fee_rate')} · "
              f"slippage {statics.get('slippage_band')} · "
              f"ft {statics.get('fault_tolerance')} · conf_threshold and "
              f"min_holding_period at the production defaults")
        logger.info("  method: baselines (gate-only naive / full-naive) → "
              "STAGE A gate sweeps — family selection, history off → "
              "STAGE B history sweeps — temporal structure, gate frozen → "
              "STAGE C amplification → STAGE D today kernels — valuation "
              "/ risk / position, everything else frozen → grade (OOS) → "
              "train gate vs the gate-only baseline → ship + run")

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

        # The search space over the study's families. A custom-rule
        # family rides the gate and never a lag kernel; a today kernel
        # gets its Stage D coordinate only when its source curve has
        # data on these frames (the position kernel always does).
        today_available = _today_available(dfs)
        space = KernelSpace(
            families=families, arrangement=args.arrangement,
            today_available=today_available)
        logger.info(f"  arrangement: {args.arrangement} · "
              f"{len(space.coordinates)} coordinates · "
              f"space {self._fmt_space_size(space)} · "
              f"today kernels with data: "
              f"{', '.join(today_available) or 'none'} · "
              f"sweeps: {self.sweeps}/stage · max-evals: {self.max_evals} · "
              f"seed: {args.seed} · oos-frac: {oos_frac:.2f}")

        is_dfs, oos_dfs = _split_unified(dfs, oos_frac)
        segments = split_mixed_segments(collector, oos_frac)
        backtester = SegmentBacktester(collector, segments)
        if oos_frac > 0.0:
            logger.info(f"  spans: sweep on IS, train gate on OOS (last "
                  f"{oos_frac:.0%} of each code's rows, untouched by the "
                  f"sweep) — the kernels ship only on a strict OOS win "
                  f"over the gate-only baseline, ANDed with the "
                  f"block-bootstrap CI support on the Δ annualized "
                  f"return ({self.boot_reps} reps, mean block "
                  f"L={self.boot_block})")
        study = KernelStudy(
            backtester=backtester, sec_type=args.sec_type, codes=codes,
            dfs=is_dfs, oos_dfs=oos_dfs, statics=statics,
        )

        # ------------------------------------------------------------------
        #  Training-process persistence: 'running' header rows (one per
        #  code) BEFORE the study, so crashed runs stay visible in the
        #  UI; flipped to completed/failed + trials after the study.
        # ------------------------------------------------------------------
        run_ids = [
            await training_store.start_training_run(
                conn, args.sec_type, code, strategy_name,
                trials=self.max_evals, seed=args.seed,
                oos_frac=oos_frac, statics=statics, gpu_mode=args.gpu,
            )
            for code in codes
        ]

        # ------------------------------------------------------------------
        #  The method: coordinate sweep (IS), then the OOS grade + gate.
        # ------------------------------------------------------------------
        search = CoordinateSweepSearch(
            study, space, seed=args.seed, max_sweeps=self.sweeps,
            max_evals=self.max_evals, log=lambda msg: logger.info(msg),
            capture_trial_paths=True,
        )
        try:
            outcome = search.run()
        except Exception as exc:
            log_text = "\n".join(search.log_lines)
            for run_id in run_ids:
                await training_store.finish_training_run(
                    conn, run_id, "failed",
                    error_text=f"{type(exc).__name__}: {exc}",
                    log_text=log_text,
                )
            raise

        # ------------------------------------------------------------------
        #  Grade (OOS): the winner AND the gate-only baseline — the ship
        #  comparator is the production default (what the portfolio runs
        #  untrained). Full-series bundles: report only. On a gated study
        #  the two OOS grades also capture their pooled daily level
        #  paths — the gate's bootstrap reads them.
        # ------------------------------------------------------------------
        winner_cfg = space.freeze(outcome["draft"])
        baseline_cfg = space.naive_gate_only()
        oos_paths = oos_base_paths = None
        if oos_frac > 0.0:
            oos_winner, oos_paths = grade(study, winner_cfg, segment="oos",
                                          capture_pooled=True)
            oos_baseline, oos_base_paths = grade(study, baseline_cfg,
                                                 segment="oos",
                                                 capture_pooled=True)
        else:
            oos_winner = grade(study, winner_cfg, segment="oos")
            oos_baseline = grade(study, baseline_cfg, segment="oos")
        full_winner = grade(study, winner_cfg, segment="full", frames=dfs)
        full_baseline = grade(study, baseline_cfg, segment="full", frames=dfs)
        search.log_lines.extend([
            f"  grade (OOS) winner   : loss {oos_winner['loss']} · calmar "
            f"{oos_winner.get('calmar')} · ret {oos_winner.get('total_return')}"
            f" · dd {oos_winner.get('max_dd_pct')} · risk "
            f"{oos_winner.get('risk_score')} · trades {oos_winner.get('n_trades')}",
            f"  grade (OOS) baseline : loss {oos_baseline['loss']} · calmar "
            f"{oos_baseline.get('calmar')} · ret {oos_baseline.get('total_return')}"
            f" · dd {oos_baseline.get('max_dd_pct')} · risk "
            f"{oos_baseline.get('risk_score')} · trades {oos_baseline.get('n_trades')}",
            f"  full-series winner   : calmar {full_winner.get('calmar')} "
            f"(ret {full_winner.get('total_return')}, dd "
            f"{full_winner.get('max_dd_pct')}) — report only",
        ])
        for line in search.log_lines[len(search.log_lines) - 3:]:
            logger.info(line)

        # ------------------------------------------------------------------
        #  The train gate: STRICT OOS win over the gate-only baseline
        #  (preference: loss, then risk score), now ANDed with the
        #  bootstrap CI support — the stationary Δ annualized return's
        #  95% CI lower bound must sit above 0 (a positive point whose
        #  interval spans 0 is weak evidence and does not ship;
        #  user-directed 2026-12-12). A tie, a loss or an unsupported
        #  win ships NOTHING — the portfolio keeps its current config.
        #  When the uncertainty layer cannot compute (no trades / empty
        #  paths), the point rule stands alone with a logged note.
        # ------------------------------------------------------------------
        gate_pass = None
        uncertainty = None
        if oos_frac > 0.0:
            point_win = _preference(oos_winner) < _preference(oos_baseline)
            uncertainty = _gate_uncertainty(
                args, oos_winner, oos_baseline, oos_paths, oos_base_paths)
            ci_ok = _ci_support(uncertainty)
            if ci_ok is None:
                gate_pass = point_win
                note = (f"CI support unavailable "
                        f"({(uncertainty or {}).get('skipped_reason') or 'no paths'})"
                        f" — the point rule stands alone")
            else:
                gate_pass = point_win and ci_ok
                row = uncertainty["stationary"]["delta_annualized"]
                note = (f"Δann {uncertainty['level']:.0%} CI "
                        f"[{row.get('ci_low')}, {row.get('ci_high')}] "
                        f"(stationary, L={uncertainty['block']}, "
                        f"{uncertainty['reps']} reps) · CI support "
                        f"{'yes' if ci_ok else 'NO'}"
                        + ("" if point_win else " · point win NO"))
            search.log_lines.append(
                f"  train gate: {'PASS' if gate_pass else 'FAIL'} — winner "
                f"{_preference(oos_winner)} vs baseline "
                f"{_preference(oos_baseline)} (loss, risk) · {note}")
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
            "oos_metrics": oos_winner,
            "oos_baseline": oos_baseline,
            "best_params": {
                # The persisted shape: a today kernel Stage D left inert
                # carries no block (the trained row keeps the unchanged
                # v7 payload and its version — portfolio_params dumps the
                # same way, so the run's fingerprint matches the row).
                "kernel": winner_cfg.params_dump(),
                "conf_threshold": study.eval_params(winner_cfg)
                    ["conf_threshold"],
                "min_holding_period": study.eval_params(winner_cfg)
                    ["min_holding_period"],
                "params_version": winner_cfg.params_version,
            },
            # The ledger carries the FULL kernel shape (every today
            # kernel's block, inert or not — the Training Logs show all).
            "winner_kernel": winner_cfg.model_dump(),
            "report": {
                "gate": {
                    "passed": gate_pass,
                    "winner": oos_winner,
                    "baseline": oos_baseline,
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
                # the Training Logs' Stage A/B/C tiles read these.
                "stages": outcome.get("stages") or {},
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
        s_m, o_m = outcome["search_metrics"], outcome["oos_metrics"]
        logger.info(f"\n=== training summary (winner: trial "
              f"#{outcome['winner_trial_no']} of {outcome['n_evals']} "
              f"evaluated) ===")
        logger.info(f"  winner kernels = "
              f"{self._fmt_kernel(winner_cfg, space.families)}")
        logger.info(f"  search (IS)     = calmar {s_m.get('calmar')} "
              f"(loss {s_m.get('loss')}, ret {s_m.get('total_return')}, "
              f"dd {s_m.get('max_dd_pct')}, trades {s_m.get('n_trades')})")
        logger.info(f"  grade (OOS)     = calmar {o_m.get('calmar')} "
              f"(ret {o_m.get('total_return')}, dd {o_m.get('max_dd_pct')}, "
              f"risk {o_m.get('risk_score')})")

        # ------------------------------------------------------------------
        #  Ship rule: the trained row is written only on a gate PASS
        #  (or with the gate switched off by --oos-frac 0). A gate FAIL
        #  writes nothing — the portfolio keeps its CURRENT config: the
        #  default kernel, or whatever an earlier training shipped.
        #  --no-upsert still wins over both.
        # ------------------------------------------------------------------
        ungated = oos_frac <= 0.0
        ship = ungated or bool(gate_pass)
        if args.no_upsert:
            logger.info("\n--no-upsert: best params NOT written to algo_configs.")
        elif not ship:
            logger.info("\n[train-gate] best params NOT written to "
                  "algo_configs — the winner did not beat the gate-only "
                  "baseline on the untouched OOS span; nothing is written "
                  "and the portfolio keeps its current config (the default "
                  "kernel, or a kernel an earlier training shipped).")
        else:
            n = await upsert_best_params_for_codes(
                conn, args.sec_type, codes, strategy_name,
                outcome["best_params"],
            )
            logger.info(f"\n[algo_configs] upserted the trained kernels for "
                  f"{n} code(s) ({args.sec_type}, strategy '{strategy_name}', "
                  f"trained row [today, ∞], is_default=FALSE"
                  + (" — UNGATED (--oos-frac 0)" if ungated else "")
                  + f", params_version {winner_cfg.params_version}"
                  + ") — next Run Strategy will use them.")

        # ------------------------------------------------------------------
        #  FINAL RESULT of a finished training = a real strategy run through
        #  the code trend with the finished active model config params
        #  (2026-12-14, user-directed: "Train model btn while on trains also
        #  in the final run through the code trend with the finished model
        #  config params"). On a gate PASS, algo_configs holds the newly
        #  shipped trained kernels; on a gate FAIL, algo_configs is kept
        #  untouched (earlier trained row or neutral kernel default) and the
        #  final run executes with that retained active config so the code
        #  trend always reflects the finished model config. Skipped only
        #  under --no-run or --no-upsert (study / dry-run modes).
        # ------------------------------------------------------------------
        if args.no_run:
            logger.info("\n--no-run: post-training strategy run SKIPPED "
                  "(study only — run history gets no record).")
        elif args.no_upsert:
            logger.info("\n--no-upsert: post-training strategy run SKIPPED "
                  "(dry-run mode — algo_configs was not updated).")
        else:
            if not ship:
                logger.info("\n[train-gate] gate FAIL — running post-training "
                      "strategy through the code trend with the retained "
                      "active model config (strategy.algo_configs unchanged).")
            run_rc = await asyncio.to_thread(
                _run_trained_strategy, args.algo, args.sec_type, codes)
            if run_rc != 0:
                # Propagate honestly: the training's final result FAILED,
                # so the command fails even though the study completed.
                raise SystemExit(run_rc)

    # ------------------------------------------------------------------
    @staticmethod
    def _fmt_space_size(space: KernelSpace) -> str:
        return f"{space.space_size():.2g}"

    @staticmethod
    def _fmt_kernel(cfg, families: list) -> str:
        """One-line render of the trained kernels (the summary log): the
        gate face, the active lag faces, the amplification and the today
        kernels that carry weight."""
        gate = cfg.gate or {f: 1.0 for f in families}
        parts = [f"gate{{{', '.join(f'{f}:{gate.get(f, 0.0):g}' for f in families)}}}"]
        for k in cfg.history:
            if any(v != 0.0 for v in k.weights.values()):
                parts.append(
                    f"t-{k.lag}{{{', '.join(f'{f}:{k.weights[f]:g}' for f in families if k.weights.get(f))}}}")
        parts.append(f"amp {cfg.amplify:g}")
        today = {name: w for name, w in cfg.today_weights().items() if w > 0.0}
        if today:
            parts.append(
                "today{" + ", ".join(f"{name}:{w:g}" for name, w in today.items()) + "}")
        today_only = [f for f in families if f in TODAY_ONLY_FAMILIES]
        if today_only:
            parts.append(f"[{', '.join(today_only)} ride the gate only]")
        return " ".join(parts)


if __name__ == "__main__":
    KernelTrainStrategy().execute()
