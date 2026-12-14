"""builds.text.macro_news.plan — the macro big-move detection plan.

Reads the macro panel's daily moves (stats.macro_basic_stats +
stats.us_index + stats.us_treasury) and plans ONE ask per EVENT DATE: a
date enters when the macro market genuinely moved there, an episode
cooldown keeps the FIRST day of each run, and each ask's question embeds
the day's moves (the ai_daily movers' date-embedded question pattern).

Detection (calibrated on the 2026-12-04 probe
``temp_scripts/macro_news_archive_plan_2026-12-04.py`` — 281 events over
2020-2026 after the filters below on the probe's move-day calendar, 367
on the shipped planner's full panel calendar; every one a real macro
story: the 2024-08-05 carry unwind, the 2024-12-18 hawkish Fed, the
2025-04 tariff shock days, the 2025-11-05 AI selloff):

* move ENTRY per series at its per-asset floor — the instruments' floors
  scale with each asset's own volatility (gold p95 ≈ 2% vs natgas p95
  ≈ 7.5% vs ETH p95 ≈ 9.3%), the US curve tenors enter at
  ``CURVE_ENTRY_BBP`` (the debt planner's curve treatment); each series'
  first stored day is a level baseline, never a move;
* ask QUALIFICATION per date — one instrument move >= its ``big`` floor,
  or one curve move >= ``CURVE_BIG_BBP``, or the date's entered
  instrument moves summing >= ``COMBINED_PCT`` (a broad risk-on/off day
  no single index caps), or the date's curve moves summing >=
  ``CURVE_COMBINED_BBP`` (a CPI/Fed-shock day). Smaller entered moves
  ride along as question CONTEXT;
* panel-era bound — the plan starts at the LAST watched series' first
  stored row (2020-01-03: the US panel's start; WTI alone reaches back
  to 1996 and before the bound every early "macro day" is a
  lone-instrument oil story with no panel behind it);
* episode cooldown — a qualifying date is planned only when it sits
  >= ``COOLDOWN_SESSIONS`` panel sessions after the previously planned
  one (the union calendar is the session scale), so a multi-day episode
  asks once, on its first day.

The planner returns the FULL event universe (the panel era to the latest
stored bar — never a recent-date window): which of these event dates are
still missing is the ``QaNewsBuild`` engine's question (the per-category
stored-question skip), so the same event date always yields the same
question text and a gap anywhere in the history converges on a later
run.

The questions are asked and stored by ``__main__`` through the EXISTING
LLM qa flow (llm_agents.online_search_summary summarize + store) — this
module is read-only planning.
"""
from __future__ import annotations

import datetime
from typing import Dict, List, Optional

from pydantic import BaseModel

from _common.sql_views import render_sql_view

# The llm.llm_qa category every stored row lands under (the AI page's
# free-text category column; the movers flow uses 'market_daily', the
# debt news build 'debt'). Four inactive September dev-fixture rows carry
# the value already — the engine's skip set reads active rows only.
CATEGORY = "macro"

# --- watched series ----------------------------------------------------------
class InstrumentSpec(BaseModel):
    """One watched pct series: its table key, the Chinese label the
    question text carries and its entry/big floors (in %, calibrated
    per asset's own volatility — see the module docstring)."""

    code: str                     # the instrument_moves.sql 'series' key
    label: str
    entry_pct: float              # a notable move — rides as context
    big_pct: float                # a move this big qualifies alone


INSTRUMENT_SERIES: List[InstrumentSpec] = [
    InstrumentSpec(code="Au99.99", label="上海金99.99", entry_pct=1.5, big_pct=3.0),
    InstrumentSpec(code="Ag99.99", label="上海银99.99", entry_pct=3.0, big_pct=5.0),
    InstrumentSpec(code="GC", label="COMEX黄金主力", entry_pct=1.5, big_pct=3.0),
    InstrumentSpec(code="SI", label="COMEX白银主力", entry_pct=2.5, big_pct=5.0),
    InstrumentSpec(code="NG", label="NYMEX天然气主力", entry_pct=4.0, big_pct=8.0),
    InstrumentSpec(code="CL", label="NYMEX原油WTI主力", entry_pct=3.0, big_pct=5.0),
    InstrumentSpec(code="BTC", label="比特币", entry_pct=4.0, big_pct=8.0),
    InstrumentSpec(code="ETH", label="以太坊", entry_pct=5.0, big_pct=10.0),
    InstrumentSpec(code="SPX", label="标普500", entry_pct=1.5, big_pct=2.5),
    InstrumentSpec(code="IXIC", label="纳斯达克综合", entry_pct=2.0, big_pct=3.0),
    InstrumentSpec(code="DJI", label="道琼斯工业", entry_pct=1.5, big_pct=2.5),
    InstrumentSpec(code="DXY", label="美元指数", entry_pct=0.8, big_pct=1.2),
]


class CurveSpec(BaseModel):
    """One watched US treasury curve tenor (its us_treasury column and
    the question label)."""

    series: str                   # the curve_moves.sql 'series' key
    label: str


CURVE_TENORS: List[CurveSpec] = [
    CurveSpec(series="us_2y", label="美国2年期国债收益率"),
    CurveSpec(series="us_5y", label="美国5年期国债收益率"),
    CurveSpec(series="us_10y", label="美国10年期国债收益率"),
    CurveSpec(series="us_30y", label="美国30年期国债收益率"),
]

# --- curve gates (bp) ---------------------------------------------------------
CURVE_ENTRY_BBP = 8.0        # a notable single-tenor day — rides as context
CURVE_BIG_BBP = 15.0         # one tenor move this big qualifies alone
CURVE_COMBINED_BBP = 20.0    # or the date's tenor moves sum to this
# --- instrument combined gate -------------------------------------------------
COMBINED_PCT = 6.0           # the date's entered instrument |moves| sum
# --- episode cooldown ---------------------------------------------------------
COOLDOWN_SESSIONS = 5        # panel sessions between planned asks

_SPEC_BY_CODE: Dict[str, InstrumentSpec] = {s.code: s for s in INSTRUMENT_SERIES}
_TENOR_BY_SERIES: Dict[str, CurveSpec] = {t.series: t for t in CURVE_TENORS}


class MoveEvent(BaseModel):
    """One series' move on one date (the question-text building block).

    ``delta`` is in % for instruments and bp for curve tenors (``kind``
    decides the unit); ``value`` is the close price or the par yield (%)."""

    date: datetime.date
    series: str
    label: str
    kind: str                     # 'instrument' | 'curve'
    value: float
    delta: float


class PlannedAsk(BaseModel):
    """One event date's ask: the embedded question and its moves."""

    date: datetime.date
    question: str
    moves: List[MoveEvent]


def _direction(kind: str, delta: float) -> str:
    """The question's direction verb — instruments 上涨/下跌, curve
    yields 上行/下行 (the debt planner's yield verbs)."""
    if kind == "curve":
        return "上行" if delta > 0 else "下行"
    return "上涨" if delta > 0 else "下跌"


def _move_text(move: MoveEvent) -> str:
    """One move's question fragment (debt pattern: label + direction +
    size + the level reached)."""
    if move.kind == "curve":
        return (f"{move.label}{_direction(move.kind, move.delta)}"
                f"{abs(move.delta):.1f}bp至{move.value:.2f}%")
    return (f"{move.label}{_direction(move.kind, move.delta)}"
            f"{abs(move.delta):.2f}%至{move.value:.2f}")


def build_question(event_date: datetime.date, moves: List[MoveEvent]) -> str:
    """The date-embedded why-did-the-macro-market-move question (the
    movers ask's pattern: the premise carries the day's measured moves,
    the search finds the contemporaneous news)."""
    return (f"{event_date.year}年{event_date.month}月{event_date.day}日"
            f"全球宏观市场出现显著变动："
            f"{'；'.join(_move_text(m) for m in moves)}。"
            f"请解释当天全球宏观市场显著变动背后的原因。")


def _date_qualifies(moves: List[MoveEvent]) -> bool:
    """The date-level gate: one instrument move >= its big floor, one
    curve move >= CURVE_BIG_BBP, the instrument moves summing to
    COMBINED_PCT, or the curve moves summing to CURVE_COMBINED_BBP."""
    inst_sum = 0.0
    curve_sum = 0.0
    for m in moves:
        if m.kind == "curve":
            if abs(m.delta) >= CURVE_BIG_BBP:
                return True
            curve_sum += abs(m.delta)
            continue
        spec = _SPEC_BY_CODE[m.series]
        if abs(m.delta) >= spec.big_pct:
            return True
        inst_sum += abs(m.delta)
    return inst_sum >= COMBINED_PCT or curve_sum >= CURVE_COMBINED_BBP


class MacroMovePlanner:
    """Conn-scoped planner: fetch the panel's daily moves, apply the
    detection rules, return the date-ordered FULL event universe (the
    missing-date computation is the engine's, not the planner's)."""

    def __init__(self, conn) -> None:
        self._conn = conn
        self._first_rows: Dict[str, datetime.date] = {}  # the panel-era bound

    async def _fetch_instrument_moves(self) -> Dict[str, List[MoveEvent]]:
        """{code: date-ordered entered moves} — entry floors applied,
        first rows dropped (recorded for the panel-era bound)."""
        out: Dict[str, List[MoveEvent]] = {}
        view = render_sql_view(
            "builds/text/macro_news/instrument_moves")
        for r in await self._conn.fetch(view.sql):
            spec = _SPEC_BY_CODE.get(r["series"])
            if spec is None:
                continue
            if r["is_first"]:
                self._first_rows.setdefault(r["series"], r["date"])
                continue
            dpct = round(float(r["dpct"]), 4)
            if abs(dpct) < spec.entry_pct:
                continue
            out.setdefault(spec.code, []).append(MoveEvent(
                date=r["date"], series=spec.code, label=spec.label,
                kind="instrument", value=round(float(r["v"]), 6),
                delta=dpct))
        return out

    async def _fetch_curve_moves(self) -> Dict[str, List[MoveEvent]]:
        """{tenor: date-ordered entered moves} — the bp entry floor
        applied, first rows dropped (recorded for the panel-era bound)."""
        out: Dict[str, List[MoveEvent]] = {}
        view = render_sql_view(
            "builds/text/macro_news/curve_moves")
        for r in await self._conn.fetch(view.sql):
            tenor = _TENOR_BY_SERIES.get(r["series"])
            if tenor is None:
                continue
            if r["is_first"]:
                self._first_rows.setdefault(r["series"], r["date"])
                continue
            dbp = round(float(r["dbp"]), 4)
            if abs(dbp) < CURVE_ENTRY_BBP:
                continue
            out.setdefault(tenor.series, []).append(MoveEvent(
                date=r["date"], series=tenor.series, label=tenor.label,
                kind="curve", value=round(float(r["v"]), 6),
                delta=dbp))
        return out

    async def _fetch_calendar(self) -> List[datetime.date]:
        view = render_sql_view(
            "builds/text/macro_news/session_dates")
        rows = await self._conn.fetch(view.sql)
        return [r["date"] for r in rows]

    async def build(self) -> List[PlannedAsk]:
        """The date-ordered asks: entered moves -> per-date gate ->
        episode cooldown (keep the FIRST day of each run) -> the
        panel-era bound."""
        moves: Dict[str, List[MoveEvent]] = {}
        for source in (self._fetch_instrument_moves(),
                       self._fetch_curve_moves()):
            moves.update(await source)

        by_date: Dict[datetime.date, List[MoveEvent]] = {}
        for events in moves.values():
            for ev in events:
                by_date.setdefault(ev.date, []).append(ev)
        # The panel-era bound: the last watched series' first stored row
        # (the fetchers recorded them; a series with no rows
        # contributes nothing).
        plan_start = (max(self._first_rows.values())
                      if self._first_rows else None)

        calendar = await self._fetch_calendar()
        pos = {d: i for i, d in enumerate(calendar)}
        planned: List[PlannedAsk] = []
        last_kept_pos: Optional[int] = None
        for d in sorted(by_date):
            if plan_start is not None and d < plan_start:
                continue
            day_moves = sorted(by_date[d],
                               key=lambda m: -abs(m.delta))
            if not _date_qualifies(day_moves):
                continue
            if last_kept_pos is not None \
                    and pos[d] - last_kept_pos < COOLDOWN_SESSIONS:
                continue
            planned.append(PlannedAsk(
                date=d, question=build_question(d, day_moves),
                moves=day_moves))
            last_kept_pos = pos[d]
        return planned
