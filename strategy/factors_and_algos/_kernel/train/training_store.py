"""Persist the training PROCESS into ``strategy.training_runs`` +
``strategy.training_trials`` (see database/sql/strategy/training_runs.sql
and training_trials.sql).

Lifecycle per Train Model invocation:

  1. ``start_training_run``   — insert a ``status='running'`` header row
     BEFORE the study starts (a crashed run stays visible in the UI).
  2. the hierarchical staged search runs (baselines → Stage A gate →
     Stage B history → Stage C scaling), buffering ``trial_records``
     (one dict per evaluated kernel, carrying its stage code) and
     ``log_lines`` in memory — the study loop is synchronous, DB writes
     are async, so records are buffered.
  3. ``finish_training_run``  — flip the header to 'completed'/'failed'
     with the outcome (winner kernel + its training/test grades + the report
     bundle with the per-stage blocks + the captured log).
  4. ``insert_trials``        — bulk-insert the buffered trial rows.

One row per EVALUATED KERNEL in ``training_trials``: the kernel payload,
its training grade and loss (``search_metrics`` / ``search_loss``) and
the stage that evaluated it; the test grade rides the run header (only
the winner is graded on the test span).

All writes are best-effort: a persistence failure must never kill a
training run that already completed in memory (errors are printed and
swallowed by the caller, not raised here).
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

_START_SQL = """
    INSERT INTO strategy.training_runs
        (sec_type, sec_code, strategy_name, trials, seed, test_frac,
         statics, gpu_mode, status)
    VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb, $8, 'running')
    RETURNING run_id
"""

_FINISH_SQL = """
    UPDATE strategy.training_runs
       SET status = $2,
           finished_at = now(),
           error_text = $3,
           winner_trial_no = $4,
           space_size = $5,
           best_params = $6::jsonb,
           winner_kernel = $7::jsonb,
           search_metrics = $8::jsonb,
           test_metrics = $9::jsonb,
           report = $10::jsonb,
           log_text = $11
     WHERE run_id = $1
"""

_INSERT_TRIAL_SQL = """
    INSERT INTO strategy.training_trials
        (run_id, trial_no, kernel, search_metrics, search_loss,
         constraint_ok, no_trades, stage)
    VALUES ($1, $2, $3::jsonb, $4::jsonb, $5, $6, $7, $8)
    ON CONFLICT (run_id, trial_no) DO NOTHING
"""


def _jsonify(obj: Any) -> str:
    return json.dumps(obj, default=str)


async def start_training_run(
    conn,
    sec_type: str,
    sec_code: str,
    strategy_name: str,
    trials: int,
    seed: Optional[int],
    test_frac: float,
    statics: Dict[str, Any],
    gpu_mode: str,
) -> int:
    """Insert the 'running' header row; return its run_id.

    ``statics`` carries the study inputs beside the execution statics
    (arrangement, sweeps, max_evals) — the study-shape record the UI's
    run header renders.
    """
    return await conn.fetchval(
        _START_SQL,
        sec_type, sec_code, strategy_name,
        int(trials), seed, float(test_frac),
        _jsonify(statics), gpu_mode,
    )


async def finish_training_run(
    conn,
    run_id: int,
    status: str,
    outcome: Optional[dict] = None,
    error_text: Optional[str] = None,
    log_text: Optional[str] = None,
) -> None:
    """Flip the header row to 'completed'/'failed' with the outcome.

    ``outcome`` (completed) is the search outcome dict enriched with the
    test grade + report bundle by ``__main__``; None (failed) leaves the
    outcome cells NULL (NULL::jsonb beats 'null'::jsonb for the UI).
    """
    if outcome is not None:
        await conn.execute(
            _FINISH_SQL,
            run_id, status, error_text,
            outcome.get("winner_trial_no"),
            outcome.get("space_size"),
            _jsonify(outcome.get("best_params")),
            _jsonify(outcome.get("winner_kernel")),
            _jsonify(outcome.get("search_metrics")),
            _jsonify(outcome.get("test_metrics")),
            _jsonify(outcome.get("report")),
            log_text,
        )
    else:
        await conn.execute(
            _FINISH_SQL,
            run_id, status, error_text,
            None, None, None, None, None, None, None, log_text,
        )


async def insert_trials(
    conn,
    run_id: int,
    trial_records: List[Dict[str, Any]],
) -> int:
    """Bulk-insert the buffered trial rows (one per evaluated kernel).

    ``stage`` is the hierarchical stage that evaluated the trial
    (label_dim domain ``training_stage``: 0 baseline / 1 gate / 2
    history / 5 scaling — 3 amplify / 4 today are the two stages of
    runs recorded before the scalers merged); a record without one (a
    pre-staged ledger replay) inserts NULL.

    Returns the row count actually written (the ON CONFLICT skip
    included in the caller's accounting is harmless — trial numbers are
    unique within a run).
    """
    rows = []
    for rec in trial_records:
        metrics = rec.get("search_metrics") or {}
        stage = rec.get("stage")
        rows.append((
            run_id,
            int(rec["trial_no"]),
            _jsonify(rec.get("kernel")),
            _jsonify(metrics),
            float(rec.get("search_loss") or 0.0),
            bool(metrics.get("constraint_ok")),
            bool(metrics.get("no_trades")),
            int(stage) if stage is not None else None,
        ))
    if not rows:
        return 0
    await conn.executemany(_INSERT_TRIAL_SQL, rows)
    return len(rows)


__all__ = [
    "finish_training_run",
    "insert_trials",
    "start_training_run",
]
