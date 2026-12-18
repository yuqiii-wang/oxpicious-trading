"""Incremental missing-date run for the strategy runner — the write-side
contract behind ONE LIVE RUN per (strategy_name, sec_type, code, config).

WHAT THIS REPLACES (2026-11-28)
    The runner used to key its skip on the whole OHLC period
    (strategy_name, sec_type, code, start_date, end_date). The analysis
    horizon advances every trading day, so that key was always new: every
    nightly "incremental" run rebuilt the full history, inserted a NEW
    strategy_identity row per code and deactivated yesterday's (measured
    2026-11-25: 523 index codes, 0 skipped, ~5.8M strategy_daily rows
    rewritten, the risk pass recomputing every superseded run).

THE VERDICTS (decided BEFORE any fetch / backtest — up-to-date codes cost
nothing): see :class:`IncrementalPlanner`.

    up_to_date  the live run's period already covers the code's bars AND
                its risk row exists → skipped before any fetch (a run left
                without its risk row — a crash between the tail write and
                the risk pass — is picked up again)
    extend      same config, period behind → recompute, verify, write the tail
    rebuild     --force with an unchanged config, or a period that no longer
                matches the bars → purge the run's rows, regenerate in place
    new         no live run, or the config fingerprint differs (a retrain)
                → a new seq; the old run is deactivated and kept as history
    no_data     the code has no bar at or before the horizon

WHY THE RUN IS RECOMPUTED IN MEMORY AND ONLY THE WRITE IS INCREMENTAL
    Three facts rule out an append-only run: the engine reserves its last
    bar for a provisional LAST DAY SELL (undone and re-decided the next
    night); bar arrival is staggered (a lagging code's last signal lands
    the following night); and every signal source table revises history —
    analysis_signals.history_signals without any bound. So the runner
    recomputes the whole run (exact by construction), then
    :class:`HeadDiff` verifies the STORED rows before the live run's
    end_date against that recompute:
      - identical → only dates >= end_date are rewritten (one small
        transaction per group of codes, decision_no continuing);
      - only the EVIDENCE text of some head decisions differs
        (``signal_value`` / ``signal_reason`` — the analysis tier
        re-stamps them without moving a position) → the same tail write
        plus a two-column UPDATE on those head rows; still byte-identical
        to a full rebuild;
      - the position path differs → the run is rebuilt in place through
        the bulk helpers (a source revision is never patched around).

CONFIG FINGERPRINT
    sha256 of the canonical JSON of the resolved params — the same dict
    strategy_identity.params already persists — so a retrained
    algo_configs row (new ``config_source`` / keys) starts a NEW run while
    an unchanged config extends the live one.

SQL lives in files: reads under database/sql_views/strategy/incremental/,
writes under database/sql_writes/strategy/_common/incremental/. No frame
compute rides this module — plans and row comparisons are plain python.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import logging
from enum import Enum
from typing import Any, Dict, List, Mapping, Optional, Sequence

from pydantic import BaseModel, Field

from _common.sql_views import frag, render_sql_view
from _common.sql_writes import load_sql_write, render_sql_write
from strategy._common.constants import SEC_TYPE_BASIC_STATS_TABLE
from strategy._common.upsert import (
    DAILY_COLUMNS,
    DECISION_COLUMNS,
    insert_strategy_results,
)

logger = logging.getLogger(__name__)

__all__ = [
    "Verdict",
    "LiveRun",
    "CodeBars",
    "CodePlan",
    "RunPlan",
    "RunOutcome",
    "StoredDecision",
    "StoredRun",
    "RunResults",
    "EvidenceUpdate",
    "HeadVerdict",
    "ExtendWrite",
    "EVIDENCE_COLUMNS",
    "IncrementalPlanner",
    "StoredRunLoader",
    "HeadDiff",
    "TailWriter",
    "config_fingerprint",
    "fingerprint_of_stored",
]


# ---------------------------------------------------------------------------
# Verdicts + plan models
# ---------------------------------------------------------------------------
class Verdict(str, Enum):
    """What the runner does with one (strategy, sec_type, code)."""

    UP_TO_DATE = "up_to_date"
    EXTEND = "extend"
    REBUILD = "rebuild"
    NEW = "new"
    NO_DATA = "no_data"


class LiveRun(BaseModel):
    """The code's active baseline run (the one extended in place)."""

    seq_id: int
    code: str
    start_date: datetime.date
    end_date: datetime.date
    fingerprint: str


class CodeBars(BaseModel):
    """The code's replayable bar range (capped at the analysis horizon)."""

    code: str
    first_date: datetime.date
    last_date: datetime.date


class CodePlan(BaseModel):
    """One code's verdict + what it was decided on."""

    code: str
    verdict: Verdict
    live: Optional[LiveRun] = None
    bars: Optional[CodeBars] = None


class RunPlan(BaseModel):
    """The per-code plan of one run_one_sec_type call (input order kept)."""

    strategy_name: str
    sec_type: str
    horizon: Optional[datetime.date] = None
    fingerprint: str
    plans: Dict[str, CodePlan]

    def counts(self) -> Dict[Verdict, int]:
        """Number of codes per verdict (only non-zero verdicts)."""
        out: Dict[Verdict, int] = {}
        for p in self.plans.values():
            out[p.verdict] = out.get(p.verdict, 0) + 1
        return out

    def summary(self) -> str:
        """The one-line plan reading the runner logs."""
        c = self.counts()
        return ", ".join(
            f"{v.value} {c[v]}" for v in Verdict if c.get(v)
        ) or "no codes"

    def codes(self, *verdicts: Verdict) -> List[str]:
        """Codes carrying one of ``verdicts``, in input order."""
        want = set(verdicts)
        return [p.code for p in self.plans.values() if p.verdict in want]


class RunOutcome(BaseModel):
    """What one run_one_sec_type call did — the risk pass consumes
    ``touched_seq_ids`` (every run written: extended, rebuilt, new)."""

    strategy_name: str
    sec_types: List[str]
    n_codes: int = 0
    n_up_to_date: int = 0
    n_no_data: int = 0
    n_extended: int = 0
    n_rebuilt: int = 0
    n_new: int = 0
    n_deactivated: int = 0
    n_decisions_written: int = 0
    n_daily_written: int = 0
    #: kept head decisions whose evidence text was refreshed in place
    n_evidence_updated: int = 0
    touched_seq_ids: List[int] = Field(default_factory=list)

    def merge(self, other: "RunOutcome") -> "RunOutcome":
        """Fold ``other`` into ``self`` (the multi-sec_type / multi-phase
        roll-up); ``strategy_name`` keeps the first non-empty label."""
        if not self.strategy_name:
            self.strategy_name = other.strategy_name
        for st in other.sec_types:
            if st not in self.sec_types:
                self.sec_types.append(st)
        for name in ("n_codes", "n_up_to_date", "n_no_data", "n_extended",
                     "n_rebuilt", "n_new", "n_deactivated",
                     "n_decisions_written", "n_daily_written",
                     "n_evidence_updated"):
            setattr(self, name, getattr(self, name) + getattr(other, name))
        for seq_id in other.touched_seq_ids:
            if seq_id not in self.touched_seq_ids:
                self.touched_seq_ids.append(seq_id)
        return self

    def summary(self) -> str:
        """The one-line outcome reading the runner logs."""
        return (f"{self.n_codes} code(s): up to date {self.n_up_to_date}, "
                f"extended {self.n_extended}, rebuilt {self.n_rebuilt}, "
                f"new {self.n_new}, no bars {self.n_no_data}"
                + (f", deactivated {self.n_deactivated}" if self.n_deactivated else "")
                + f" | written {self.n_decisions_written:,} decision + "
                  f"{self.n_daily_written:,} daily row(s)"
                + (f", evidence refreshed on {self.n_evidence_updated:,} head decision(s)"
                   if self.n_evidence_updated else ""))


# ---------------------------------------------------------------------------
# Config fingerprint
# ---------------------------------------------------------------------------
def _canonical_json(obj: Any) -> str:
    """Stable text of a JSON value (sorted keys, no whitespace)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def config_fingerprint(params: Mapping[str, Any]) -> str:
    """Fingerprint of the resolved params the run is about to use.

    The round trip through ``json.dumps`` → ``json.loads`` puts a live
    dict and a DB-read one on the same footing (tuples → lists, the same
    float reprs), so this and :func:`fingerprint_of_stored` agree on the
    same configuration.
    """
    return hashlib.sha256(
        _canonical_json(json.loads(json.dumps(params, default=str))).encode("utf-8")
    ).hexdigest()


def fingerprint_of_stored(params_json: str) -> str:
    """Fingerprint of a run's persisted ``params`` (JSONB text)."""
    return hashlib.sha256(_canonical_json(json.loads(params_json)).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Planner
# ---------------------------------------------------------------------------
class IncrementalPlanner:
    """Decides every code's :class:`Verdict` from two small queries.

    Conn-scoped + run-scoped: the strategy identity, the resolved params
    (fingerprint) and the analysis horizon are constant for one
    run_one_sec_type call; the codes are the method argument.
    """

    def __init__(
        self,
        conn,
        *,
        strategy_name: str,
        sec_type: str,
        params: Mapping[str, Any],
        horizon: Optional[datetime.date],
        force: bool,
        archive_repair: Optional[set] = None,
    ) -> None:
        self._conn = conn
        self._strategy_name = strategy_name
        self._sec_type = sec_type
        self._horizon = horizon
        self._force = force
        # The --archive plan's flagged codes (strategy._common.archive.
        # RunSourceCoverageCompare): their stored coverage does not
        # reproduce the source event keys, so they may never ride the
        # cheap UP_TO_DATE skip — the extend pass recomputes whole and
        # lets HeadDiff escalate to a rebuild (user-directed 2026-12-16).
        self._archive_repair = archive_repair or set()
        self._fingerprint = config_fingerprint(params)

    async def plan(self, codes: Sequence[str]) -> RunPlan:
        """Verdict per code (input order kept)."""
        if not codes:
            return RunPlan(strategy_name=self._strategy_name,
                           sec_type=self._sec_type, horizon=self._horizon,
                           fingerprint=self._fingerprint, plans={})
        live_view = render_sql_view(
            "strategy/incremental/active_runs",
            strategy_name=self._strategy_name, sec_type=self._sec_type,
            codes=list(codes),
        )
        live_rows = await self._conn.fetch(live_view.sql, *live_view.params)
        live_by_code: Dict[str, LiveRun] = {}
        for r in live_rows:
            fp = fingerprint_of_stored(r["params"])
            live_by_code[r["code"]] = LiveRun(
                seq_id=int(r["seq_id"]), code=r["code"],
                start_date=r["start_date"], end_date=r["end_date"],
                fingerprint=fp,
            )
        # A live run is up to date only once its risk row exists (see the
        # runs_with_risks view): a run left without one is re-touched so
        # the risk pass recomputes it.
        with_risks: set = set()
        if live_by_code:
            risk_view = render_sql_view(
                "strategy/incremental/runs_with_risks",
                seq_ids=sorted({l.seq_id for l in live_by_code.values()}),
            )
            with_risks = {
                int(r["seq_id"])
                for r in await self._conn.fetch(risk_view.sql, *risk_view.params)
            }

        if self._sec_type == "debt":
            from strategy._common.debt_series import split_debt_filter_args

            sorted_codes, curves, tenors = split_debt_filter_args(codes)
            bars_view = render_sql_view(
                "strategy/incremental/debt_code_bars",
                codes=sorted_codes, curves=curves, tenors=tenors,
                horizon=self._horizon,
            )
        else:
            bars_view = render_sql_view(
                "strategy/incremental/code_bars",
                bars_table=frag(SEC_TYPE_BASIC_STATS_TABLE[self._sec_type]),
                codes=list(codes), horizon=self._horizon,
            )
        bars_rows = await self._conn.fetch(bars_view.sql, *bars_view.params)
        bars_by_code: Dict[str, CodeBars] = {
            r["code"]: CodeBars(code=r["code"], first_date=r["first_date"],
                                last_date=r["last_date"])
            for r in bars_rows
        }

        plans: Dict[str, CodePlan] = {}
        for code in codes:
            plans[code] = self._verdict(code, live_by_code.get(code),
                                        bars_by_code.get(code), with_risks)
        return RunPlan(strategy_name=self._strategy_name,
                       sec_type=self._sec_type, horizon=self._horizon,
                       fingerprint=self._fingerprint, plans=plans)

    def _verdict(
        self,
        code: str,
        live: Optional[LiveRun],
        bars: Optional[CodeBars],
        with_risks: set,
    ) -> CodePlan:
        if bars is None:
            return CodePlan(code=code, verdict=Verdict.NO_DATA, live=live)
        if live is None or live.fingerprint != self._fingerprint:
            # no run yet, or the config changed since it was written (a
            # retrain) — a NEW run; the old one is deactivated and kept
            return CodePlan(code=code, verdict=Verdict.NEW, live=live, bars=bars)
        if self._force or live.start_date != bars.first_date \
                or live.end_date > bars.last_date:
            # same config: rebuild the run's rows in place (--force, or a
            # period that no longer matches the bars)
            return CodePlan(code=code, verdict=Verdict.REBUILD, live=live, bars=bars)
        if live.end_date >= bars.last_date and live.seq_id in with_risks:
            if code in self._archive_repair:
                # --archive flagged this run's stored coverage (a source
                # event key inside its stored span with no daily row):
                # recompute whole and verify — HeadDiff rebuilds in place
                # when the stored head diverges (the plan never purges;
                # user-directed 2026-12-16)
                return CodePlan(code=code, verdict=Verdict.EXTEND, live=live, bars=bars)
            return CodePlan(code=code, verdict=Verdict.UP_TO_DATE, live=live, bars=bars)
        # bars behind — or a run whose risk row never got written: the
        # extend pass rewrites the stored last day (identical when nothing
        # changed) and the risk pass recomputes it
        return CodePlan(code=code, verdict=Verdict.EXTEND, live=live, bars=bars)


# ---------------------------------------------------------------------------
# Stored rows of the runs being extended
# ---------------------------------------------------------------------------
class StoredDecision(BaseModel):
    """One stored trade_decision row of a run (the comparison shape)."""

    decision_no: int
    side: str
    exec_date: datetime.date
    qty: Optional[float] = None
    fill_price: Optional[float] = None
    normalized_fill_price: Optional[float] = None
    normalized_mean_buy_price: Optional[float] = None
    position_before: Optional[float] = None
    position_after: Optional[float] = None
    cash_before: Optional[float] = None
    cash_after: Optional[float] = None
    total_qty_before: Optional[float] = None
    total_qty_after: Optional[float] = None
    realized_pnl: Optional[float] = None
    slippage: Optional[float] = None
    fee: Optional[float] = None
    signal_value: Optional[float] = None
    signal_reason: Optional[str] = None
    ft_stressed_conf_up: Optional[float] = None
    ft_stressed_conf_down: Optional[float] = None


class StoredRun(BaseModel):
    """A live run's stored rows, keyed for the head comparison."""

    seq_id: int
    decisions: List[StoredDecision]
    daily_closes: Dict[datetime.date, float]

    def head_decision_count(self, boundary: datetime.date) -> int:
        """Stored decisions strictly before ``boundary`` (= the kept
        head; the stored numbering is dense, so this is also the last
        kept decision_no)."""
        return sum(1 for d in self.decisions if d.exec_date < boundary)


class StoredRunLoader:
    """Bulk reader of the stored rows of the runs about to be extended —
    two queries for the whole batch, never one per seq."""

    def __init__(self, conn) -> None:
        self._conn = conn

    async def load(self, seq_ids: Sequence[int]) -> Dict[int, StoredRun]:
        """``seq_id → StoredRun`` (empty for ids with no rows)."""
        ids = sorted(set(int(s) for s in seq_ids))
        out: Dict[int, StoredRun] = {i: StoredRun(seq_id=i, decisions=[],
                                                  daily_closes={})
                                     for i in ids}
        if not ids:
            return out
        dec_view = render_sql_view("strategy/incremental/stored_decisions",
                                   seq_ids=ids)
        for r in await self._conn.fetch(dec_view.sql, *dec_view.params):
            out[int(r["seq_id"])].decisions.append(
                StoredDecision.model_validate(dict(r)))
        # LATERAL-per-seq view: one PK probe of strategy_daily per member —
        # the deduped ids set above is required (a duplicate member would
        # duplicate that seq's rows).
        daily_view = render_sql_view("strategy/incremental/stored_daily_closes",
                                     seq_ids=ids)
        for r in await self._conn.fetch(daily_view.sql, *daily_view.params):
            close = r["close_price"]
            out[int(r["seq_id"])].daily_closes[r["trade_date"]] = (
                float(close) if close is not None else float("nan"))
        return out


# ---------------------------------------------------------------------------
# Head comparison
# ---------------------------------------------------------------------------
# Half of each column's storage scale (NUMERIC(p, s)): two values that
# round to the same stored number ARE the same stored row.
_TOL_6 = 5.5e-6
_TOL_4 = 5.5e-5
#: Decision columns that are EVIDENCE about a decision, never part of it:
#: the analysis tier re-stamps them (a cell's bp confidence is anchored to
#: its whole-history mean, so one new measurable episode rewrites the
#: reason text of every row of that cell) without moving a single
#: position. A stored head row that differs from the recompute ONLY here
#: is refreshed with a two-column UPDATE, never a run rebuild.
EVIDENCE_COLUMNS: tuple = ("signal_value", "signal_reason")
_DECISION_TOL: Dict[str, float] = {
    "qty": _TOL_4,
    "fill_price": _TOL_6,
    "normalized_fill_price": _TOL_6,
    "normalized_mean_buy_price": _TOL_6,
    "position_before": _TOL_4,
    "position_after": _TOL_4,
    "cash_before": _TOL_4,
    "cash_after": _TOL_4,
    "total_qty_before": _TOL_4,
    "total_qty_after": _TOL_4,
    "realized_pnl": _TOL_4,
    "slippage": _TOL_6,
    "fee": _TOL_6,
    "signal_value": _TOL_6,
    "ft_stressed_conf_up": _TOL_4,
    "ft_stressed_conf_down": _TOL_4,
}


def _num_equal(stored: Optional[float], value: Any, tol: float) -> bool:
    """Stored number vs the recomputed value at storage precision (None /
    NaN on either side must agree on both)."""
    if value is None or (isinstance(value, float) and value != value):
        return stored is None
    if stored is None:
        return False
    try:
        return abs(stored - float(value)) <= tol
    except (TypeError, ValueError):
        return False


def _path_equal(stored: StoredDecision, rec: Mapping[str, Any]) -> bool:
    """Same decision: side and every column that shapes the position path
    (qty, fills, cash, position, P&L, costs, the FT annotation)."""
    if stored.side != rec.get("side"):
        return False
    for col, tol in _DECISION_TOL.items():
        if col in EVIDENCE_COLUMNS:
            continue
        if not _num_equal(getattr(stored, col), rec.get(col), tol):
            return False
    return True


def _evidence_equal(stored: StoredDecision, rec: Mapping[str, Any]) -> bool:
    """Same evidence text (signal_value / signal_reason)."""
    return (_num_equal(stored.signal_value, rec.get("signal_value"),
                       _DECISION_TOL["signal_value"])
            and stored.signal_reason == rec.get("signal_reason"))


class EvidenceUpdate(BaseModel):
    """A stored head decision whose ONLY difference from the recompute is
    its evidence — refreshed in place with a two-column UPDATE."""

    decision_no: int
    signal_value: Optional[float] = None
    signal_reason: Optional[str] = None


class HeadVerdict(BaseModel):
    """The outcome of comparing a stored run's head with the recompute."""

    #: True when every stored head decision (position path) and daily close
    #: is reproduced — only dates >= the boundary need writing.
    matches: bool
    #: Head decisions to refresh (evidence text drifted, path identical).
    evidence_updates: List[EvidenceUpdate] = Field(default_factory=list)
    #: First stored date the recompute does NOT reproduce (when it does
    #: not match) — the runner logs it.
    first_divergence: Optional[datetime.date] = None


class HeadDiff:
    """Does the stored run before its end_date equal the recompute?"""

    @staticmethod
    def compare(
        stored: StoredRun,
        decisions: Sequence[Mapping[str, Any]],
        daily_rows: Sequence[Mapping[str, Any]],
        boundary: datetime.date,
    ) -> HeadVerdict:
        """Compare every stored decision and daily close strictly before
        ``boundary`` (the live run's end_date) with the recompute.

        Two grades of difference, with different consequences:
          - the POSITION PATH differs (a decision missing / extra, or any
            side / qty / fill / cash / position / P&L column) — the stored
            rows after that point are no longer what a full rebuild would
            write: ``matches`` is False and the runner rebuilds the run;
          - only the EVIDENCE differs (``signal_value`` / ``signal_reason``
            — the analysis tier re-stamps them without moving a position)
            — the run still matches, and the drifted head rows ride in
            ``evidence_updates`` to be refreshed with a two-column UPDATE.
            The result is byte-identical to a full rebuild without
            rewriting the run.

        ``decisions`` / ``daily_rows`` are the FULL recomputed run (the
        runner always recomputes whole); rows at or after ``boundary``
        are not compared (they are rewritten either way).
        """
        rec_by_date: Dict[datetime.date, Mapping[str, Any]] = {
            d["exec_date"]: d for d in decisions
        }
        rec_closes: Dict[datetime.date, float] = {
            r["trade_date"]: float(r["close_price"]) for r in daily_rows
        }
        updates: List[EvidenceUpdate] = []
        for s in stored.decisions:
            if s.exec_date >= boundary:
                continue
            rec = rec_by_date.get(s.exec_date)
            if rec is None:
                return HeadVerdict(matches=False, first_divergence=s.exec_date)
            if not _path_equal(s, rec):
                return HeadVerdict(matches=False, first_divergence=s.exec_date)
            if not _evidence_equal(s, rec):
                updates.append(EvidenceUpdate(
                    decision_no=s.decision_no,
                    signal_value=rec.get("signal_value"),
                    signal_reason=rec.get("signal_reason"),
                ))
        stored_dates = {s.exec_date for s in stored.decisions}
        for exec_date in rec_by_date:
            if exec_date < boundary and exec_date not in stored_dates:
                return HeadVerdict(matches=False, first_divergence=exec_date)
        for trade_date, close in stored.daily_closes.items():
            if trade_date >= boundary:
                continue
            rec_close = rec_closes.get(trade_date)
            if rec_close is None or abs(close - rec_close) > _TOL_6:
                return HeadVerdict(matches=False, first_divergence=trade_date)
        rec_head_dates = [d for d in rec_closes if d < boundary]
        if len(rec_head_dates) != sum(
                1 for d in stored.daily_closes if d < boundary):
            # the recompute has a daily row the stored run lacks (or vice
            # versa — an extra stored date was caught above)
            return HeadVerdict(matches=False, first_divergence=boundary)
        return HeadVerdict(matches=True, evidence_updates=updates)


# ---------------------------------------------------------------------------
# Writer
# ---------------------------------------------------------------------------
class RunResults(BaseModel):
    """The strategy_results row of a run (whole-run aggregates)."""

    start_date: datetime.date
    end_date: datetime.date
    total_buy_cost: Optional[float] = None
    first_buy_date: Optional[datetime.date] = None
    first_buy_fill_price: Optional[float] = None
    total_realized_pnl: float = 0.0
    total_abs_pnl: float = 0.0
    n_sells: int = 0
    n_buys: int = 0


class ExtendWrite(BaseModel):
    """One live run's tail rewrite: the recomputed rows from
    ``from_date`` on, the whole-run results row, and the head decisions
    whose evidence text is refreshed in place."""

    seq_id: int
    sec_type: str
    code: str
    from_date: datetime.date
    decisions: List[Dict[str, Any]]
    daily_rows: List[Dict[str, Any]]
    results: RunResults
    evidence_updates: List[EvidenceUpdate] = Field(default_factory=list)


#: trade_decision / strategy_daily insert columns in the action files'
#: order — DECISION_COLUMNS already starts with decision_no, DAILY_COLUMNS
#: with trade_date (both without the seq_id the writer prepends).
_DECISION_INSERT_COLS: tuple = ("seq_id", *DECISION_COLUMNS)
_DAILY_INSERT_COLS: tuple = ("seq_id", *DAILY_COLUMNS)
assert len(_DECISION_INSERT_COLS) == len(set(_DECISION_INSERT_COLS)), \
    "duplicate decision insert column"
assert len(_DAILY_INSERT_COLS) == len(set(_DAILY_INSERT_COLS)), \
    "duplicate daily insert column"

#: Rows per transaction — the nightly tail is a handful of rows per code,
#: so one group of codes commits together (a crash can never leave a run
#: truncated between its tail delete and its rewrite).
_MAX_ROWS_PER_TX = 20_000


class TailWriter:
    """Writes the incremental tail / the in-place rebuild of live runs.

    Plain-SQL rung: the extend path is a few rows per code, written with
    one transaction per group of codes. Anything larger (a rebuild) goes
    through the runner's bulk upsert helpers after :meth:`purge`.
    """

    def __init__(self, conn) -> None:
        self._conn = conn

    # -- extend ---------------------------------------------------------
    @staticmethod
    def build_extend(
        *,
        live: LiveRun,
        sec_type: str,
        decisions: Sequence[Mapping[str, Any]],
        daily_rows: Sequence[Mapping[str, Any]],
        stored: StoredRun,
        results: RunResults,
        evidence_updates: Sequence[EvidenceUpdate] = (),
    ) -> ExtendWrite:
        """The tail rewrite of ``live`` from its stored end_date on.

        ``decisions`` carries the recomputed run numbered over its whole
        length; the tail's numbers are shifted to continue after the kept
        stored head. Daily rows are passed as computed (their
        ``decision_no`` links refer to the recomputed numbering, which
        equals the stored one over the verified-identical head).
        ``evidence_updates`` are the kept head decisions whose evidence
        text the recompute re-stamped.
        """
        from_date = live.end_date
        last_kept = stored.head_decision_count(from_date)
        tail_decisions: List[Dict[str, Any]] = []
        renumber: Dict[int, int] = {}
        for i, d in enumerate(
                d for d in decisions if d["exec_date"] >= from_date):
            row = dict(d)
            row["decision_no"] = last_kept + 1 + i
            renumber[int(d["decision_no"])] = row["decision_no"]
            tail_decisions.append(row)
        daily_tail: List[Dict[str, Any]] = []
        for r in daily_rows:
            if r["trade_date"] < from_date:
                continue
            row = dict(r)
            no = row.get("decision_no")
            if no is not None:
                # the day's decision link follows the tail renumbering
                row["decision_no"] = renumber.get(int(no), no)
            daily_tail.append(row)
        return ExtendWrite(
            seq_id=live.seq_id, sec_type=sec_type, code=live.code,
            from_date=from_date, decisions=tail_decisions,
            daily_rows=daily_tail,
            results=results,
            evidence_updates=list(evidence_updates),
        )

    async def extend(self, writes: Sequence[ExtendWrite]) -> None:
        """Apply the tail rewrites: per group of runs, in ONE transaction
        — delete each run's risk row and its rows from its from_date,
        insert the recomputed tail, refresh the drifted head evidence,
        upsert the results row, move the period.

        DELETE ORDER IS A SCHEMA CONSTRAINT: strategy_daily (seq_id,
        decision_no) and nine strategy_risks (seq_id, …_decision_no)
        columns reference trade_decision with ON DELETE SET NULL, and
        seq_id is half of each of those keys and NOT NULL — a decision
        such a row still references cannot be deleted (NotNullViolation).
        So the run's risk row goes first, then its daily rows, then its
        decisions. The risk pass refills the risk row right after (the
        run is in the outcome's touched ids).
        """
        if not writes:
            return
        del_risk = load_sql_write(
            "strategy/_common/incremental/strategy_risks/delete_seq")
        del_dec = load_sql_write(
            "strategy/_common/incremental/trade_decision/delete_from")
        del_daily = load_sql_write(
            "strategy/_common/incremental/strategy_daily/delete_from")
        ins_dec = load_sql_write(
            "strategy/_common/incremental/trade_decision/insert")
        ins_daily = load_sql_write(
            "strategy/_common/incremental/strategy_daily/insert")
        upd_evidence = load_sql_write(
            "strategy/_common/incremental/trade_decision/update_evidence")
        for group in self._groups(writes):
            async with self._conn.transaction():
                await self._conn.executemany(
                    del_risk, [(w.seq_id,) for w in group])
                for w in group:
                    seq_id = w.seq_id
                    await self._conn.executemany(
                        del_daily, [(seq_id, w.from_date)])
                    await self._conn.executemany(
                        del_dec, [(seq_id, w.from_date)])
                    if w.decisions:
                        await self._conn.executemany(
                            ins_dec,
                            [self._decision_row(seq_id, d) for d in w.decisions],
                        )
                    if w.daily_rows:
                        await self._conn.executemany(
                            ins_daily,
                            [self._daily_row(seq_id, r) for r in w.daily_rows],
                        )
                    if w.evidence_updates:
                        # kept head rows whose evidence text the analysis
                        # tier re-stamped — two columns, in place
                        await self._conn.executemany(
                            upd_evidence,
                            [(u.signal_value, u.signal_reason, seq_id,
                              u.decision_no) for u in w.evidence_updates],
                        )
                    await insert_strategy_results(
                        self._conn, seq_id, w.sec_type, w.code,
                        start_date=w.results.start_date,
                        end_date=w.results.end_date,
                        total_buy_cost=w.results.total_buy_cost,
                        first_buy_date=w.results.first_buy_date,
                        first_buy_fill_price=w.results.first_buy_fill_price,
                        total_realized_pnl=w.results.total_realized_pnl,
                        total_abs_pnl=w.results.total_abs_pnl,
                        n_sells=w.results.n_sells,
                        n_buys=w.results.n_buys,
                    )
                    await self._update_period(
                        seq_id, w.results.start_date, w.results.end_date)

    # -- rebuild --------------------------------------------------------
    async def purge(self, seq_id: int) -> None:
        """Drop ONE run's child rows (decisions, daily, risks) ahead of
        its in-place regeneration; the identity row keeps its seq_id.

        Order is a schema constraint (see :meth:`extend`): the risk row
        goes before the daily rows, which go before the decisions."""
        for table in ("strategy_risks", "strategy_daily", "trade_decision",
                      "strategy_risk_period", "strategy_risk_factors"):
            w = render_sql_write(
                f"strategy/_common/incremental/{table}/delete_seq", seq_id)
            await self._conn.execute(w.sql, *w.params)

    async def finish_rebuild(
        self, seq_id: int, start_date: datetime.date, end_date: datetime.date,
    ) -> None:
        """Move a rebuilt run's period to the regenerated bar range."""
        await self._update_period(seq_id, start_date, end_date)

    # -- deactivate -----------------------------------------------------
    async def deactivate(self, seq_ids: Sequence[int]) -> None:
        """Deactivate runs whose recompute no longer decides anything
        (kept — never deleted)."""
        if not seq_ids:
            return
        w = load_sql_write(
            "strategy/_common/incremental/strategy_identity/set_active")
        await self._conn.executemany(w, [(int(s), False) for s in seq_ids])

    # -- internals ------------------------------------------------------
    async def _update_period(
        self, seq_id: int, start_date: datetime.date, end_date: datetime.date,
    ) -> None:
        # A twin row on the NEW natural key would violate the unique
        # index; it is the same strategy over the identical period, so
        # the live run supersedes it (always 0 in normal operation).
        twins = render_sql_write(
            "strategy/_common/incremental/strategy_identity/delete_period_twins",
            seq_id, start_date, end_date)
        status = await self._conn.execute(twins.sql, *twins.params)
        n_twins = _deleted_count(status)
        if n_twins:
            logger.warning(f"    [incremental] seq {seq_id}: removed "
                           f"{n_twins} twin run(s) on its new period key")
        upd = render_sql_write(
            "strategy/_common/incremental/strategy_identity/update_period",
            seq_id, start_date, end_date)
        await self._conn.execute(upd.sql, *upd.params)

    @staticmethod
    def _groups(
        writes: Sequence[ExtendWrite],
    ) -> List[List[ExtendWrite]]:
        groups: List[List[ExtendWrite]] = []
        cur: List[ExtendWrite] = []
        n_rows = 0
        for w in writes:
            w_rows = (len(w.decisions) + len(w.daily_rows)
                      + len(w.evidence_updates))
            if cur and n_rows + w_rows > _MAX_ROWS_PER_TX:
                groups.append(cur)
                cur, n_rows = [], 0
            cur.append(w)
            n_rows += w_rows
        if cur:
            groups.append(cur)
        return groups

    @staticmethod
    def _decision_row(seq_id: int, d: Mapping[str, Any]) -> tuple:
        return tuple(seq_id if c == "seq_id" else d.get(c)
                     for c in _DECISION_INSERT_COLS)

    @staticmethod
    def _daily_row(seq_id: int, r: Mapping[str, Any]) -> tuple:
        return tuple(seq_id if c == "seq_id" else r.get(c)
                     for c in _DAILY_INSERT_COLS)


def _deleted_count(status: str) -> int:
    """Row count of an asyncpg ``DELETE`` completion status."""
    try:
        return int(status.split()[-1])
    except (AttributeError, IndexError, ValueError):
        return 0
