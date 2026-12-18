"""Persist the oracle trainer's results — the TRAINED model config and
the training PROCESS.

Two targets, both the Singleton's own tables (the oracle writes under
its own ``strategy_name``; it never touches a portfolio's rows):

  - ``strategy.algo_configs`` — the winner's model payload upserted as
    a TRAINED row (``is_default = FALSE``) on ``[train_date,
    9999-12-31]`` for the code. The next oracle run picks it up through
    the loader (``ORDER BY start_date DESC`` prefers it to the reserved
    default row). The DEFAULT row is never touched — default and
    trained coexist so the UI can show both; re-training the same day
    updates that day's row, a later day inserts a new one (history).
  - ``strategy.training_runs`` + ``strategy.training_trials`` — the
    ledger: one 'running' header per code BEFORE the study (a crashed
    run stays visible), flipped to completed / failed with the outcome
    after, and one trial row per evaluated model under every header.

Every statement is a ``database/sql_writes`` action file (layout in
that tree's README) — no inline SQL. The ledger writes are
BEST-EFFORT: a persistence failure must never kill a study that already
completed in memory (the caller logs and records a caution).
"""
from __future__ import annotations

import datetime
import json
from typing import List, Optional

from _common.sql_writes import load_sql_write, render_sql_write
from strategy.factors_and_algos._oracle.train.data_definitions import (
    RunOutcome,
    TrialRecord,
)

__all__ = [
    "finish_run",
    "insert_trials",
    "start_run",
    "upsert_trained_model",
]

#: Action files — this module's own tree under database/sql_writes/.
_UPSERT_TRAINED = (
    "strategy/factors_and_algos/_oracle/train/persist/algo_configs/"
    "upsert_trained")
_START_RUN = (
    "strategy/factors_and_algos/_oracle/train/persist/training_runs/start")
_FINISH_RUN = (
    "strategy/factors_and_algos/_oracle/train/persist/training_runs/finish")
_INSERT_TRIALS = (
    "strategy/factors_and_algos/_oracle/train/persist/training_trials/insert")

_DEFAULT_END = datetime.date(9999, 12, 31)


def _jsonify(obj) -> str:
    """A JSONB cell's text — a date in a metric bundle rides as text."""
    return json.dumps(obj, default=str)


async def upsert_trained_model(
    conn,
    sec_type: str,
    code: str,
    strategy_name: str,
    params: dict,
    train_date: Optional[datetime.date] = None,
) -> None:
    """Upsert the trained model payload as a TRAINED algo_configs row
    (``[train_date, 9999-12-31]``, ``is_default = FALSE``)."""
    write = render_sql_write(
        _UPSERT_TRAINED,
        sec_type, code, strategy_name,
        train_date or datetime.date.today(), _DEFAULT_END,
        json.dumps(params),
    )
    await conn.execute(write.sql, *write.params)


async def start_run(
    conn,
    sec_type: str,
    sec_code: str,
    strategy_name: str,
    trials: int,
    seed: Optional[int],
    test_frac: float,
    statics: dict,
    gpu_mode: str,
) -> int:
    """Insert the 'running' header row; return its run_id.

    ``statics`` carries the study inputs beside the execution statics —
    the study-shape record the UI's run header renders."""
    write = render_sql_write(
        _START_RUN,
        sec_type, sec_code, strategy_name,
        int(trials), seed, float(test_frac), _jsonify(statics), gpu_mode,
    )
    return await conn.fetchval(write.sql, *write.params)


async def finish_run(
    conn,
    run_id: int,
    status: str,
    outcome: Optional[RunOutcome] = None,
    error_text: Optional[str] = None,
    log_text: Optional[str] = None,
) -> None:
    """Flip the header row to 'completed' / 'failed' with the outcome.

    ``outcome`` (completed) is the study's outcome; None (failed) leaves
    the outcome cells NULL (NULL::jsonb beats 'null'::jsonb for the UI).
    """
    if outcome is not None:
        data = outcome.model_dump()
        cells = (
            data["winner_trial_no"], data["space_size"],
            _jsonify(data["best_params"]),
            _jsonify(data["winner_kernel"]),
            _jsonify(data["search_metrics"]),
            _jsonify(data["test_metrics"]),
            _jsonify(data["report"]),
        )
    else:
        cells = (None, None, None, None, None, None, None)
    write = render_sql_write(
        _FINISH_RUN, run_id, status, error_text, *cells, log_text)
    await conn.execute(write.sql, *write.params)


async def insert_trials(
    conn, run_id: int, records: List[TrialRecord],
) -> int:
    """Bulk-insert the evaluated models' rows under one run header.

    Returns the row count handed to the batch (a re-insert under the
    same header is skipped by the ON CONFLICT — trial numbers are unique
    within a run)."""
    rows = [
        (
            run_id,
            int(rec.trial_no),
            _jsonify(rec.model),
            _jsonify(rec.metrics),
            float(rec.loss),
            bool(rec.metrics.get("constraint_ok")),
            bool(rec.metrics.get("no_trades")),
            rec.stage,
        )
        for rec in records
    ]
    if not rows:
        return 0
    await conn.executemany(load_sql_write(_INSERT_TRIALS), rows)
    return len(rows)
