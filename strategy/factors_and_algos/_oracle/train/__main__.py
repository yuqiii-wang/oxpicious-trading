"""CLI entry: ``python -m strategy.factors_and_algos._oracle.train``.

THE ORACLE'S OWN TRAINER — the "Train Model" of the Singleton page's
ORACLE mode. It is NOT the kernel trainer and shares nothing with it
beyond the engine, the official risk read and the ledger tables: the
two are separate modules with separate configs, and neither can reach
the other's (``_oracle`` imports no ``_kernel``; the kernel trainer
rejects oracle).

WHY IT IS A DIFFERENT KIND OF TRAINING (2026-12-14, user-directed
"the oracle signal training model config in strategy singleton is
totally diff ... since the confidence and signals are all static and
constant already known in prior"): a signal-family portfolio is
LEARNED — its kernels are searched over interacting family weights for
the best risk-adjusted path. The oracle's inputs are STATIC: its
signals are the analysis tier's hindsight pivots and the model config
maps them onto the replay (``_oracle.config``) — a closed space, so the
training is an EXHAUSTIVE, deterministic replay of every point of it.
No stages, no sweeps, no shuffle, no budget.

WHAT IT MAXIMIZES (2026-12-15, user-directed "fix oracle buy/sell
confidence so that its PNL and returns are much higher ... build a
dedicated training for oracle only"): the PNL / RETURN the page shows
— the median per-code annualized return of the model's account, the
summed account PNL as the tiebreak — under one guard, no code's
account drawing down more than 25% of its peak wealth
(``_oracle.train.evaluate.OracleGrade``). Not the kernel trainer's
Calmar: that objective rewarded shrinking the replay.

The method, end to end:

  1. FETCH ONCE — the static pivot frame through the oracle's own
     signal source. The study is purely in-memory from here.
  2. SPLIT — each code's rows into TRAINING (the search span) and TEST (the
     gate span, the last ``--test-frac``), carved before the grid and
     never touched by it.
  3. BASELINE — the PRODUCTION DEFAULT model (the compounding account
     — what an untrained oracle runs) on IS: trial 0, the point every
     candidate must beat.
  4. THE GRID — every other point of the model config's space replayed
     on IS (the account's variants, the positive fixed lots, the 192
     point grade curve). A point whose mapping reproduces a
     ``signal_confidence`` column already replayed reuses that replay
     (the static-input reuse — identical inputs, identical backtest to
     the last digit). The winner is the lowest loss, ties broken by the
     higher account PNL, then the earlier trial — so the default keeps
     its seat on a tie.
  5. GRADE — the winner and the default on the test span: the same objective +
     the official risk score as tiebreak.
  6. TRAIN GATE — the winner ships ONLY on a STRICT TEST win over the
     default. A tie, a loss, or the default itself winning the grid
     writes NOTHING — the oracle keeps the default.
  7. SHIP — the winner's model payload is upserted into
     ``strategy.algo_configs`` under the ``oracle`` strategy name (the
     ``oracle_model`` block), and — as every Singleton training does —
     the finished training's final result is a REAL strategy run: the
     run-once CLI (``strategy.singleton_trading --algo oracle``,
     ``--force``, the pinned default fault tolerance) is spawned per
     code for the trained scope, so the run history records the
     finished model. Per code because a binary run resolves its params
     from its first code's row: one child per code loads each code's
     own model. ``--no-run`` skips; skipped under ``--no-upsert`` too.

``--test-frac 0`` disables the gate (study mode — the training winner ships
ungated).

Bootstrap-first layout: the ``--gpu`` mode is pre-scanned from argv
BEFORE activation (the full argparse runs later inside execute()), so
the module top calls ``bootstrap_runtime(_gpu_mode_from_argv())``.

Examples
--------
    python -m strategy.factors_and_algos._oracle.train \\
        --algo oracle --sec-type index --codes 000001
"""
from __future__ import annotations

import asyncio
import subprocess
import sys

# GPU mode pre-scanned from argv — the module-level imports below pull
# pandas, so activation MUST happen right here with the requested mode
# before them.
from _common.data_pipeline import bootstrap_runtime



def _frames_span(dfs: dict) -> dict:
    """A per-code frame set's DATE SPAN — ``{"start", "end"}`` (the
    earliest first row and the latest last row across the codes; the
    report's record of the training window)."""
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

# Imported AFTER the GPU decision so cudf.pandas patches pandas first
# (the engine + the oracle's own modules pull pandas).
from _common.code_scope import CodeScope, TEST_INDEX_CODES  # noqa: E402
from _common.log_setup import setup_logging  # noqa: E402
from strategy._common.constants import DEFAULT_BUY_NOTIONAL  # noqa: E402
from strategy._common.strategy_base import StrategyPipeline  # noqa: E402
from strategy._trading.constants import (  # noqa: E402
    DEFAULT_FAULT_TOLERANCE,
    FEE_RATE,
    SLIPPAGE_BAND,
)
from strategy.factors_and_algos._oracle.algo import OracleSignalAlgo  # noqa: E402
from strategy.factors_and_algos._oracle.config import (  # noqa: E402
    ORACLE_PARAMS_VERSION,
    OracleModelConfig,
)
from strategy.factors_and_algos._oracle.signals import OracleSignalSource  # noqa: E402
from strategy.factors_and_algos._oracle.train import persist  # noqa: E402
from strategy.factors_and_algos._oracle.train.data_definitions import (  # noqa: E402
    METHOD,
    RunOutcome,
    STAGE_BASELINE,
    TrialRecord,
)
from strategy.factors_and_algos._oracle.train.evaluate import (  # noqa: E402
    OracleGrade,
    OracleReplay,
    OracleStudy,
    split_train_test,
)
from strategy.factors_and_algos._oracle.train.space import OracleSpace  # noqa: E402

logger = setup_logging("_oracle.train")

#: The one algo this trainer optimizes, and the strategy name its
#: trained row is stored under (the ft-less config name the binary run
#: loads its params under — the run identity gets the ``_ft{N}``
#: suffix).
ORACLE_ALGO: str = OracleSignalAlgo.ALGO_NAME

#: Progress lines every this many grid points.
_PROGRESS_EVERY: int = 32

#: The objective in words — rides the ledger header (``statics``).
_OBJECTIVE: str = (
    "the median per-code annualized return of the model's account (the "
    "page's own reading: end equity on the assumed start cash 100, "
    "compounded over the run's span), the summed account PNL as the "
    "tiebreak, under the guard that no code's account draws down more "
    f"than {OracleGrade.MAX_DD_LIMIT:.0%} of its peak wealth"
)


def _parse_algo_arg(raw: str) -> str:
    """The ``--algo`` value must be the oracle ALONE.

    Oracle is SOLO-ONLY (2026-11-21, user-directed "the optimization
    only optimizes on oracle only if on oracle mode, not to load other
    signals"): a selection carrying a signal family beside it — or no
    oracle at all — is not this trainer's subject (the kernel trainer
    owns the families) and is rejected. A legacy ":weight" suffix is
    tolerated and ignored.
    """
    names = [
        part.split(":", 1)[0].strip()
        for part in raw.split(",") if part.split(":", 1)[0].strip()
    ]
    if names != [ORACLE_ALGO]:
        raise SystemExit(
            f"the oracle trainer optimizes ONLY the oracle model — "
            f"pass '--algo {ORACLE_ALGO}' (signal families are trained "
            f"by strategy.factors_and_algos._kernel.train); "
            f"got '--algo {raw}'"
        )
    return ORACLE_ALGO


def _preference(bundle: dict) -> tuple:
    """The ranking tuple — lower wins: the loss (the negated median
    annualized return under the drawdown guard), then the higher account
    PNL, then the lower official risk score (a missing score ranks
    worst — a tiebreak only)."""
    risk = bundle.get("risk_score")
    return (float(bundle.get("loss") or 0.0),
            -float(bundle.get("account_pnl") or 0.0),
            float(risk) if risk is not None else float("inf"))


def _run_trained_strategy(sec_type: str, code: str) -> int:
    """Spawn the run-once CLI for one code — the finished training's
    final result is a real oracle run, identical to the page's Refresh
    BY CONSTRUCTION (the same entry point, ``--force`` + the pinned
    default fault tolerance). The child inherits stdio so its output
    streams into the same job log; its exit code is propagated."""
    cmd = [
        sys.executable, "-m", "strategy.singleton_trading",
        "--algo", ORACLE_ALGO,
        "--sec-type", sec_type,
        "--codes", code,
        "--force",
        "--fault-tolerance", str(DEFAULT_FAULT_TOLERANCE),
    ]
    logger.info(f"\n=== post-training run (final result = an oracle "
                 f"strategy run): {' '.join(cmd[1:])} ===")
    completed = subprocess.run(cmd)
    logger.info(f"=== post-training run exit code "
                 f"{completed.returncode} ===")
    return completed.returncode


def _fmt(bundle: dict) -> str:
    """One grade bundle on a log line — the page's own reading."""
    ann = bundle.get("annualized")
    return (f"loss {bundle.get('loss')} · annualized "
            f"{(ann * 100 if ann is not None else float('nan')):.1f}% · "
            f"account pnl {bundle.get('account_pnl')} · worst dd "
            f"{(bundle.get('max_dd_pct') or 0.0) * 100:.1f}% · risk "
            f"{bundle.get('risk_score')} · exits {bundle.get('n_trades')}")


class OracleTrainStrategy(StrategyPipeline):
    """``python -m strategy.factors_and_algos._oracle.train`` — the
    oracle's exhaustive trainer (the default baseline → the grid → the
    test grade → the train gate → ship + run)."""

    component = "_oracle_train"

    def add_arguments(self, parser) -> None:
        parser.add_argument("--algo", default=ORACLE_ALGO,
                            help="Must be 'oracle' alone — this trainer "
                                 "optimizes ONLY the oracle model config "
                                 "(the confidence mapping over the static "
                                 "pivot stream). Default: oracle.")
        parser.add_argument("--sec-type", choices=("index", "etf", "stock", "debt"),
                            default="index")
        parser.add_argument("--codes", nargs="+", required=True,
                            help="Security code(s) to train on — the PASSED "
                                 "scope (_common.code_scope.CodeScope): "
                                 "explicit codes, 'test' (the named test "
                                 "scope, the 10 study indices), or 'all' "
                                 "(the sec_type's full universe).")
        parser.add_argument(
            "--statics-json", type=str, default=None,
            help="Static (non-optimized) execution params as a JSON object: "
                 "fee_rate, slippage_band, buy_notional. Defaults come from "
                 "strategy/_trading/constants.py.",
        )
        parser.add_argument("--test-frac", "--oos-frac", type=float,
                            default=0.2, dest="test_frac",
                            help="Fraction of each code's rows reserved as "
                                 "the OUT-OF-SAMPLE span (the train gate's "
                                 "segment — carved before the grid, never "
                                 "touched by it). The grid runs on the "
                                 "remaining in-sample rows. 0 disables the "
                                 "gate (the grid's winner ships ungated — "
                                 "study mode). Clamped to [0, 0.5]. "
                                 "Default: 0.2.")
        parser.add_argument("--gpu", choices=("auto", "on", "off"), default="auto",
                            help="cudf.pandas acceleration mode. Default: auto.")
        parser.add_argument("--no-upsert", action="store_true",
                            help="Do not write the winning model to "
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
        self.algo_name = _parse_algo_arg(self.args.algo)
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

        self.test_frac = min(max(float(self.args.test_frac), 0.0), 0.5)
        self.space = OracleSpace()
        # Statics: execution-cost assumptions — fixed inputs, never
        # searched. fault_tolerance is pinned at the production default
        # so every candidate is graded under the same BUY-fill stress
        # runs use. The study-shape record (the ledger's `statics`)
        # names the method, the objective and the grid's axes; the model's
        # params version stamps the ERA (the earlier trainer's 2026-12-14
        # run carries the same method tag without it).
        self.statics: dict = {
            "fee_rate": FEE_RATE,
            "slippage_band": SLIPPAGE_BAND,
            "buy_notional": DEFAULT_BUY_NOTIONAL,
            "fault_tolerance": DEFAULT_FAULT_TOLERANCE,
            "method": METHOD,
            "params_version": ORACLE_PARAMS_VERSION,
            "objective": _OBJECTIVE,
            "test_frac": self.test_frac,
            "grid": {name: list(axis)
                     for name, axis in self.space.axes().items()},
            "space_size": self.space.size(),
        }
        if self.args.statics_json:
            import json as _json

            overrides = _json.loads(self.args.statics_json)
            if not isinstance(overrides, dict):
                raise TypeError("--statics-json must be a JSON object")
            self.statics.update(overrides)

    async def run(self) -> None:
        conn = self.conn
        args = self.args
        statics = self.statics
        test_frac = self.test_frac
        space = self.space

        if args.archive:
            # --archive is a DECLARED NO-OP here (user-directed
            # 2026-12-16: declare on every task; no-op with the reason
            # where the compare cannot decide anything). The oracle
            # trainer is an EXHAUSTIVE deterministic replay — every model
            # of the closed confidence-mapping space is replayed once
            # over the static pivot stream and the winner ships — so
            # there is no incremental target whose history a source-vs-DB
            # key compare could narrow; the flag is NOT passed to the
            # post-training singleton run either (that spawn carries
            # --force already, and --archive + --force is exit 2).
            logger.info(
                "[archive] not applicable: the oracle training is an "
                "exhaustive deterministic grid (nothing incremental to "
                "diff); running the plain replay")

        # --codes all / important: the scope resolves now that the
        # connection is open (the PASSED scope — never a constant)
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

        default_model = OracleModelConfig()
        logger.info(f"\n=== oracle model training '{ORACLE_ALGO}' on "
                    f"{args.sec_type} {codes} ===")
        logger.info(f"  baseline: the production default — {default_model.knobs()}")
        logger.info(f"  model space: {space.size()} config(s) — the default "
                    f"first, then the account's variants, the positive fixed "
                    f"lots and the grade curve "
                    f"({', '.join(f'{k} x{len(a)}' for k, a in space.axes().items())})")
        logger.info(f"  objective: {_OBJECTIVE}")
        logger.info(f"  fixed: fee {statics.get('fee_rate')} · "
                    f"slippage {statics.get('slippage_band')} · "
                    f"ft {statics.get('fault_tolerance')} · holding gate "
                    f"pinned at 1 (the full-fidelity replay) · test-frac "
                    f"{test_frac:.2f}")
        logger.info("  method: static pivot stream → the default baseline → "
                    "the exhaustive grid on IS for the highest PNL / return "
                    "(a mapping that reproduces an already-replayed "
                    "confidence column reuses that replay) → grade (test) → "
                    "train gate vs the default → ship + run")

        # Fetch ONCE — the oracle's own signal source. Every replay
        # below runs purely in-memory.
        df = await OracleSignalSource().fetch(conn, args.sec_type, codes)
        if df.empty:
            logger.error("error: fetched data is empty — check codes/sec_type")
            sys.exit(2)
        dfs = {code: g for code, g in df.groupby("code", sort=False)}
        missing = [c for c in codes if c not in dfs]
        if missing:
            logger.info(f"warning: no data for codes {missing} (skipped)")
        codes = [c for c in codes if c in dfs]

        train_dfs, test_dfs = split_train_test(dfs, test_frac)
        study = OracleStudy(
            OracleReplay(args.sec_type, statics), codes, train_dfs, test_dfs)
        points = space.points()
        if test_frac > 0.0:
            logger.info(f"  spans: grid on the training span, train gate on the test span (last "
                        f"{test_frac:.0%} of each code's rows, untouched by "
                        f"the grid) — a model ships only on a strict test "
                        f"win over the default")

        # Training-process persistence: 'running' header rows (one per
        # code) BEFORE the study, so crashed runs stay visible.
        run_ids = [
            await persist.start_run(
                conn, args.sec_type, code, ORACLE_ALGO,
                trials=space.size(), seed=None, test_frac=test_frac,
                statics=statics, gpu_mode=args.gpu,
            )
            for code in codes
        ]

        log_lines: list = []
        try:
            # 1. BASELINE — the production default on IS (trial 0).
            baseline = points[0]
            base_is = study.evaluate(baseline, "train", search=True)
            records = [TrialRecord(
                trial_no=0, model=baseline.params_dump(),
                metrics=base_is, loss=float(base_is["loss"]),
                stage=STAGE_BASELINE)]
            logger.info(f"  baseline (IS) {baseline.knobs()}: {_fmt(base_is)}")
            log_lines.append(
                f"  baseline (IS) {baseline.knobs()}: {_fmt(base_is)}")

            # 2. THE GRID — every other point on IS; a tie keeps the
            #    earlier trial (the default keeps its seat).
            best_no, best_key, best_is = 0, _preference(base_is), base_is
            for trial_no, model in enumerate(points[1:], start=1):
                metrics = study.evaluate(model, "train", search=True)
                records.append(TrialRecord(
                    trial_no=trial_no, model=model.params_dump(),
                    metrics=metrics, loss=float(metrics["loss"]),
                    stage=None))
                key = _preference(metrics)
                if key < best_key:
                    best_no, best_key, best_is = trial_no, key, metrics
                if trial_no % _PROGRESS_EVERY == 0:
                    logger.info(
                        f"  grid {trial_no}/{len(points) - 1} · replays "
                        f"computed {study.memo_misses} · reused "
                        f"{study.memo_hits} · best so far trial "
                        f"#{best_no} ({points[best_no].knobs()})")
            winner = points[best_no]
            grid_replays = (study.memo_misses, study.memo_hits)
            logger.info(f"  grid (IS) winner: trial #{best_no} of "
                        f"{len(points)} — {winner.knobs()} · {_fmt(best_is)}"
                        f" · replays computed {grid_replays[0]}, "
                        f"reused {grid_replays[1]}")
            log_lines.append(
                f"  grid (IS) winner   : trial #{best_no} of "
                f"{len(points)} — {winner.knobs()} · {_fmt(best_is)}")
        except Exception as exc:
            for run_id in run_ids:
                await persist.finish_run(
                    conn, run_id, "failed",
                    error_text=f"{type(exc).__name__}: {exc}",
                    log_text="\n".join(log_lines))
            raise

        # 3. GRADE (test) — the winner AND the default; full-series
        #    bundles are report only.
        if test_frac > 0.0:
            test_winner = study.evaluate(winner, "test")
            test_baseline = study.evaluate(baseline, "test")
        else:
            test_winner = study.evaluate(winner, "train")
            test_baseline = study.evaluate(baseline, "train")
        full_winner = study.evaluate(winner, "full", frames=dfs)
        full_baseline = study.evaluate(baseline, "full", frames=dfs)
        log_lines.extend([
            f"  grade (test) winner  : {_fmt(test_winner)}",
            f"  grade (test) default : {_fmt(test_baseline)}",
            f"  full-series winner  : {_fmt(full_winner)} — report only",
        ])
        for line in log_lines[-3:]:
            logger.info(line)

        # 4. TRAIN GATE — a STRICT test win over the default.
        gate_pass = None
        if test_frac > 0.0:
            gate_pass = _preference(test_winner) < _preference(test_baseline)
            note = "" if best_no else (
                " · the default won the grid — nothing to ship")
            gate_line = (
                f"  train gate: {'PASS' if gate_pass else 'FAIL'} — winner "
                f"{_preference(test_winner)[:2]} vs default "
                f"{_preference(test_baseline)[:2]} (loss, account pnl){note}")
            log_lines.append(gate_line)
            logger.info(gate_line)

        outcome = RunOutcome(
            winner_trial_no=best_no,
            space_size=space.size(),
            best_params=winner.trained_params(),
            winner_kernel=winner.params_dump(),
            search_metrics=best_is,
            test_metrics=test_winner,
            report={
                "gate": {
                    "passed": gate_pass,
                    "winner": test_winner,
                    "baseline": test_baseline,
                },
                "full_series": {
                    "winner": full_winner,
                    "baseline": full_baseline,
                },
                "grid": {
                    "size": space.size(),
                    "axes": {name: list(axis)
                             for name, axis in space.axes().items()},
                    "replays_computed": grid_replays[0],
                    "replays_reused": grid_replays[1],
                },
                # The TRAINING SPAN's dates (the training grade's
                # first/last row across the codes — the UI's training
                # window line).
                "train_span": _frames_span(train_dfs),
                "objective": _OBJECTIVE,
                "note": (
                    "the oracle's exhaustive search — every model of the "
                    "closed confidence-mapping space replayed on the static "
                    "pivot stream for the highest PNL / return under the "
                    "drawdown guard; no stages, no bootstrap (the point "
                    "rule alone decides a ship)"),
            },
        )

        # 5. LEDGER — flip the headers to 'completed', insert the trial
        #    rows under EVERY run row. Best-effort.
        log_text = "\n".join(log_lines)
        n_rows = 0
        try:
            for run_id in run_ids:
                await persist.finish_run(
                    conn, run_id, "completed", outcome=outcome,
                    log_text=log_text)
                n_rows += await persist.insert_trials(
                    conn, run_id, records)
        except Exception as exc:  # noqa: BLE001 — never kill a finished study
            from _common.caution_log import record

            logger.warning(f"[training] persisting the run history FAILED "
                           f"({type(exc).__name__}: {exc}) — the study's "
                           f"outcome is not affected")
            record(
                "service", "error",
                "Oracle Train Model could not persist its run history "
                "(strategy.training_runs / training_trials) — the header "
                "may stay 'running' with no trial rows",
                dedupe_key="_oracle.train:persist-failed",
                detail={"sec_type": args.sec_type, "codes": codes,
                        "error": f"{type(exc).__name__}: {exc}"[:2000]},
            )
        else:
            logger.info(f"[training] persisted {len(run_ids)} run row(s) + "
                        f"{n_rows} trial row(s) (one per evaluated model)")

        logger.info(f"\n=== training summary (winner: trial "
                    f"#{best_no} of {len(points)}) ===")
        logger.info(f"  winner model = {winner.knobs()}")
        logger.info(f"  grid (IS)     = annualized "
                    f"{(best_is.get('annualized') or 0.0) * 100:.1f}% "
                    f"(loss {best_is.get('loss')})")
        logger.info(f"  grade (test)  = annualized "
                    f"{(test_winner.get('annualized') or 0.0) * 100:.1f}% "
                    f"(account pnl {test_winner.get('account_pnl')}, worst "
                    f"dd {(test_winner.get('max_dd_pct') or 0.0) * 100:.1f}%, "
                    f"risk {test_winner.get('risk_score')})")

        # 6. SHIP — the trained row is written only on a gate PASS (or
        #    with the gate switched off by --test-frac 0). The default is
        #    never stored as a trained row: it IS the default.
        ungated = test_frac <= 0.0
        ship = ungated or bool(gate_pass)
        if args.no_upsert:
            logger.info("\n--no-upsert: the winning model NOT written to "
                        "algo_configs.")
        elif winner.is_default:
            logger.info("\n[train-gate] nothing written to algo_configs — "
                        "the default model is the best; the oracle keeps "
                        "replaying it.")
        elif not ship:
            logger.info("\n[train-gate] the winning model NOT written to "
                        "algo_configs — it did not beat the default on "
                        "the untouched test span; nothing is written and "
                        "the oracle keeps the default.")
        else:
            for code in codes:
                await persist.upsert_trained_model(
                    conn, args.sec_type, code, ORACLE_ALGO,
                    winner.trained_params())
            logger.info(f"\n[algo_configs] upserted the trained oracle "
                        f"model for {len(codes)} code(s) ({args.sec_type}, "
                        f"strategy '{ORACLE_ALGO}', trained row "
                        f"[today, ∞], is_default=FALSE"
                        + (" — UNGATED (--test-frac 0)" if ungated else "")
                        + ") — the next oracle run replays it.")

        # 7. FINAL RESULT — a real oracle run through the code trend
        #    with the finished active model config: the newly shipped
        #    model on a ship, the default otherwise. One child per code
        #    (a binary run loads its params from its first code's row).
        #    Skipped under --no-run / --no-upsert.
        if args.no_run:
            logger.info("\n--no-run: post-training strategy run SKIPPED "
                        "(study only — run history gets no record).")
        elif args.no_upsert:
            logger.info("\n--no-upsert: post-training strategy run SKIPPED "
                        "(dry-run mode — algo_configs was not updated).")
        else:
            if not ship:
                logger.info("\n[train-gate] gate FAIL — running the "
                            "post-training oracle through the code trend "
                            "with the default model config.")
            for code in codes:
                run_rc = await asyncio.to_thread(
                    _run_trained_strategy, args.sec_type, code)
                if run_rc != 0:
                    # Propagate honestly: the training's final result
                    # FAILED, so the command fails even though the study
                    # completed.
                    raise SystemExit(run_rc)


if __name__ == "__main__":
    OracleTrainStrategy().execute()
