"""server_cluster.maintainer.stage_completeness — the stage data-
completeness reading.

The data face of the nightly chain's run order (downloads → builds →
analysis → strategy): which dates and which CODES are missing from
each stage's key datasets, read at the moment a stage gate stands
before a downstream tier — the counterpart to the service gate's
"did the upstream services finish" (a service can exit 0 while its
session landed partial: the pre-check engine's own note, "presence is
not completeness: a session with a partial universe reads present").

One declarative item per dataset under
``database/sql/monitoring/static/stage_completeness/<stage>/<item>.json``
pointing at a gap-row SQL view under
``database/sql_views/server_cluster/maintainer/stage_completeness/...``
with the UNIFORM contract: zero rows = complete; one row per gap,
columns ``(gap_date, gap_code, detail)`` — ``gap_code IS NULL`` = a
missing DATE (the expected session wholly absent), non-NULL = a
missing CODE (a previous-session code absent from the frontier session
under the 0.9 partial-load ratio, or a code whose own frontier lags the
table's by more than the 1-day stagger slack).

:class:`StageCompletenessReader` runs the items of one stage (or all)
over ONE asyncpg connection under a statement timeout + wall-clock
budget (the DailyDataCheckJob discipline — the 2026-12-07 07:00 pass
wedged 7.8h on an unbounded statement), fails an item soft
(``check_failed``, never the pass down), and persists every reading to
``server_cluster/_state/stage_completeness.json`` (the nightly-
pipeline state-file pattern) — the face ``GET /stage-completeness``
serves and the merged schedule panel shows.

The StageGate data phase (:mod:`.pipeline`) consumes
:meth:`StageCompletenessReader.read`: gaps re-run the owning tiers
in-queue (one round — the arranged drive repairs missing DATES via the
pre-checks; missing-CODE repair stays with backfill_latest's purge +
force path, never a purge inside the nightly chain), and persistent
gaps proceed with a warning caution — data gaps never block a tier.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from _common._holidays_and_weekdays import (expected_publish_session,
                                            last_business_day)
from _common.db_commons import get_db_connection_async
from _common.sql_views import render_sql_view

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[2]

# The stage config tree + the reading's persisted state (the
# nightly_pipeline.json pattern).
CONFIG_DIR = (_REPO_ROOT / "database" / "sql" / "monitoring" / "static"
              / "stage_completeness")
_STATE_DIR = Path(__file__).resolve().parents[1] / "_state"
_STATE_FILE = _STATE_DIR / "stage_completeness.json"

# The stages in run order — the config tree's subdirectories and the
# reading's stage sections.
STAGES: tuple[str, ...] = ("downloads", "builds", "analysis", "strategy")

# Statement timeout on the shared read connection (a POOLED connection —
# set on acquire, reset on release) and the whole-read wall-clock
# budget. Every view is a bounded frontier query (seconds); the caps
# exist so one wedged statement fails its item, never the gate or the
# endpoint (the daily_check discipline, tighter budget — the gate reads
# at most the eight frontier views).
_STATEMENT_TIMEOUT = "5min"
_READ_BUDGET_S = 10 * 60

# Gap-row sample cap per item (the daily check's _DETAIL_SAMPLE
# convention — enough to eyeball, never the list).
_SAMPLE_CAP = 10

# The expected session the date-grain views judge: the latest CLOSED
# session as of now (the backfill_latest convention, eod_hour=15 — the
# bars' publish cushion), with the session before it for the coverage
# comparison. At the 21:00 chain fire this is today's session; from a
# morning check, yesterday's.
_EOD_HOUR = 15


class StageCompletenessConfig(BaseModel):
    """One dataset's gap check from the static tree (the
    DailyCheckConfig shape plus the queueing field)."""

    item: str = Field(description="The dotted item identity "
                      "<stage>.<item> (path-derived).")
    stage: str = Field(description="The run-order stage the item "
                       "belongs to (downloads | builds | analysis | "
                       "strategy).")
    view: str = Field(description="The sql_views path of the item's "
                      "gap-row view (zero rows = complete).")
    params: dict = Field(default_factory=dict,
                         description="Static slot args the view "
                         "declares (most are argless).")
    needs_session: bool = Field(
        default=False,
        description="The reader injects ``session`` / ``prev`` (the "
        "expected closed session + the one before it, as date objects)")
    tier: str = Field(description="The chain tier whose re-run fills "
                      "this item's gaps (the gate's in-queue repair "
                      "target).")
    notes: str | None = Field(default=None,
                              description="What the item checks and "
                              "what a gap means.")

    @classmethod
    def load_stage(cls, stage: str) -> list["StageCompletenessConfig"]:
        """One stage's configs in path order; a malformed file is
        logged and skipped (never takes the gate down)."""
        configs: list[StageCompletenessConfig] = []
        for path in sorted((CONFIG_DIR / stage).glob("*.json")):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                configs.append(cls.model_validate({
                    "item": f"{stage}.{path.stem}",
                    "stage": stage,
                    **raw,
                }))
            except (OSError, ValueError) as exc:
                logger.warning("stage completeness config unreadable "
                               "(%s): %s", path.name, exc)
        return configs

    @classmethod
    def load_all(cls) -> list["StageCompletenessConfig"]:
        """Every stage's configs, in run order (the daily check's
        append set)."""
        out: list[StageCompletenessConfig] = []
        for stage in STAGES:
            out.extend(cls.load_stage(stage))
        return out


class StageGapOutcome(BaseModel):
    """One item's verdict — the gate's and the panel's face."""

    item: str
    stage: str
    tier: str
    state: str = Field(description="complete | gaps | check_failed")
    missing_dates: int = 0
    missing_codes: int = 0
    sample: list[dict[str, Any]] = Field(default_factory=list)
    notes: str | None = None

    @property
    def has_gaps(self) -> bool:
        return self.state == "gaps"


class PersistedReading(BaseModel):
    """The last reading, as the state file and the GET endpoint carry
    it."""

    checked_at: datetime
    outcomes: list[StageGapOutcome] = Field(default_factory=list)

    @property
    def total_gap_items(self) -> int:
        return sum(1 for o in self.outcomes if o.has_gaps)


def expected_sessions(lag: int = 0) -> tuple[date, date]:
    """(session, prev) — the latest closed session and the one before
    it (the backfill_latest convention), stepped back ``lag`` closed
    sessions. lag=0 is the reading's default (the daily check / the
    endpoint); the nightly chain's downloads-stage gate reads lag=1 —
    the gated builds tier is the FIRST loader of the latest closed
    session's bars (downloads fetch files; the basic_stats rows land in
    builds_daily, after the gate), so judging the latest closed session
    at the 21:00 fire is a guaranteed false gap (observed every night
    since the data phase landed 2026-12-09: a no-op downloads re-run
    plus a recurring caution)."""
    session = expected_publish_session(eod_hour=_EOD_HOUR)
    for _ in range(lag):
        session = last_business_day(session - timedelta(days=1))
    prev = last_business_day(session - timedelta(days=1))
    return session, prev


class StageCompletenessReader:
    """The gap views' executor + the reading's persistence (one class
    — the gate, the endpoint and the daily check share it)."""

    def read_sync(self, stage: str | None = None,
                  sessions: tuple[date, date] | None = None
                  ) -> PersistedReading:
        """One reading over one or every stage, persisted. Sync face
        (the gate's thread / the endpoint's threadpool) — asyncpg under
        a short-lived ``asyncio.run`` loop, the PassAudit shape.
        ``sessions`` overrides the expected (session, prev) pair (the
        downloads-stage gate's one-session-back reading)."""
        return asyncio.run(asyncio.wait_for(
            self._read_async(stage, sessions), timeout=_READ_BUDGET_S))

    async def _read_async(self, stage: str | None,
                          sessions: tuple[date, date] | None = None,
                          ) -> PersistedReading:
        stages = (stage,) if stage is not None else STAGES
        configs: list[StageCompletenessConfig] = []
        for st in stages:
            configs.extend(StageCompletenessConfig.load_stage(st))
        session, prev = sessions if sessions is not None \
            else expected_sessions()
        outcomes: list[StageGapOutcome] = []
        conn = await get_db_connection_async()
        try:
            await conn.execute(f"SET statement_timeout = "
                               f"'{_STATEMENT_TIMEOUT}'")
            try:
                for cfg in configs:
                    outcomes.append(
                        await self._read_one(conn, cfg, session, prev))
            finally:
                await conn.execute("RESET statement_timeout")
        finally:
            await conn.close()
        reading = PersistedReading(
            checked_at=datetime.now(timezone.utc), outcomes=outcomes)
        self._persist(reading)
        return reading

    @staticmethod
    async def _read_one(conn, cfg: StageCompletenessConfig,
                        session: date, prev: date) -> StageGapOutcome:
        """One item's verdict from its gap view (zero rows =
        complete; ``gap_code IS NULL`` rows = missing dates)."""
        try:
            args = dict(cfg.params)
            if cfg.needs_session:
                args["session"] = session
                args["prev"] = prev
            view = render_sql_view(cfg.view, **args)
            rows = await conn.fetch(view.sql, *view.params)
        except Exception as exc:  # noqa: BLE001 — one item's read
            logger.exception("stage completeness read failed for %s "
                             "(view %s)", cfg.item, cfg.view)
            return StageGapOutcome(
                item=cfg.item, stage=cfg.stage, tier=cfg.tier,
                state="check_failed",
                sample=[{"error": f"{type(exc).__name__}: {exc}"}],
                notes=cfg.notes)
        missing_dates = [r for r in rows if r["gap_code"] is None]
        missing_codes = [r for r in rows if r["gap_code"] is not None]
        sample = [
            {
                "date": (r["gap_date"].isoformat()
                         if r["gap_date"] is not None else None),
                "code": r["gap_code"],
                "detail": r["detail"],
            }
            for r in rows[:_SAMPLE_CAP]
        ]
        state = "gaps" if rows else "complete"
        return StageGapOutcome(
            item=cfg.item, stage=cfg.stage, tier=cfg.tier,
            state=state,
            missing_dates=len(missing_dates),
            missing_codes=len(missing_codes),
            sample=sample, notes=cfg.notes)

    @staticmethod
    def _persist(reading: PersistedReading) -> None:
        """Best-effort atomic write of the reading (the pipeline state
        pattern — a lost write degrades the panel's freshness, never
        the gate)."""
        try:
            _STATE_DIR.mkdir(parents=True, exist_ok=True)
            tmp = _STATE_FILE.with_suffix(".json.tmp")
            tmp.write_text(
                json.dumps(reading.model_dump(mode="json"), indent=2)
                + "\n", encoding="utf-8")
            tmp.replace(_STATE_FILE)
        except OSError as exc:
            logger.warning("stage completeness state write failed: %s",
                           exc)

    @staticmethod
    def load_persisted() -> PersistedReading | None:
        """The last persisted reading (the GET face) — None before the
        first read; an unreadable file is logged and None'd."""
        try:
            raw = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
            return PersistedReading.model_validate(raw)
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as exc:
            logger.warning("stage completeness state unreadable: %s",
                           exc)
            return None
