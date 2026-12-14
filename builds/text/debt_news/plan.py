"""builds.text.debt_news.plan — the debt big-move detection plan.

Reads the debt family's headline series (stats.v_debt_daily), the credit
legs of stats.debt_credit_curve and the CFETS-SHCH CDS indexes
(stats.debt_cds — user-directed 2026-12-07 "check and implement news and
ai daily to run that on large fluctuations of CDS Indexes (CFETS-SHCH
CDS指数)") and plans ONE ask per EVENT DATE: a date enters when the debt
market genuinely moved there, an episode cooldown keeps the FIRST day of
each run, and each ask's question embeds the day's moves (the ai_daily
movers' date-embedded question pattern).

Detection (calibrated on the 2026-12-03 probe
``temp_scripts/debt_news_archive_plan_2026-12-03.py`` — 55 events over
2020-2026, every one a real story; the probe's cruder any-scan revert
filter also kept five transient-pair revert-backs — 2020-10-15,
2021-02-08, 2021-10-08, 2023-09-27, 2025-02-05 — that greedy pairing
correctly drops; the CDS legs calibrated on the 2026-12-07 probe
``temp_scripts/probe_cds_calibration.py`` — 21 event dates over the
family's 249 sessions, including the 2026-09-28 民企/长三角/科创
3Y-5Y widening and the 2026-11-09 民企 5.3bp jump the user named):

* move ENTRY per series — a policy step (7d OMO rate, LPR) is any change
  (steps that revert within ``OMO_REVERT_ROWS`` sessions are the
  transient holiday 14D ops, dropped); a treasury/credit-curve yield
  move enters at |Δ| >= ``CURVE_MIN_BBP``; a money-market fixing
  (SHIBOR / FDR007) at |Δ| >= ``FIXING_MIN_BBP`` except on the LAST
  session of a quarter (the mechanical window-dressing spike); a CDS
  index move enters at |Δ| >= ``CDS_MIN_BBP`` — per (index, date) the
  largest |Δ| benchmark tenor (1Y/3Y/5Y) rides, the term structure
  moving as one. Each series' first stored day is a level baseline,
  never a move.
* ask QUALIFICATION per date — a policy change, one curve move
  >= ``SINGLE_BIG_BBP``, one fixing move >= ``SINGLE_BIG_FIXING_BBP``,
  one CDS move >= ``CDS_SINGLE_BIG_BBP``, or the date's curve moves
  summing to >= ``COMBINED_MIN_BBP`` / its CDS moves to
  >= ``CDS_COMBINED_MIN_BBP``. Fixings ride along as question CONTEXT
  once they entered (a lone 40-50bp O/N swing is calendar noise, the
  >= 80bp squeezes are real events).
* episode cooldown — a qualifying date is planned only when it sits
  >= ``COOLDOWN_SESSIONS`` interbank sessions after the previously
  planned one (stats.debt_calendar is the session scale), so a multi-day
  episode asks once, on its first day.

The questions are asked and stored by ``__main__`` through the EXISTING
llm qa flow (llm_agents.online_search_summary summarize + store) — this
module is read-only planning.
"""
from __future__ import annotations

import datetime
from typing import Dict, List, Optional, Set, Tuple

from pydantic import BaseModel

from _common.sql_views import render_sql_view

# The llm.llm_qa category every stored row lands under (the AI page's
# free-text category column; the movers flow uses 'market_daily').
CATEGORY = "debt"

# --- move-entry thresholds (bp) ---------------------------------------------
CURVE_MIN_BBP = 5.0        # treasury / credit yield: a big daily move
FIXING_MIN_BBP = 40.0      # SHIBOR / FDR007: enters as context at this size
CDS_MIN_BBP = 3.0          # CFETS-SHCH CDS index (1Y/3Y/5Y): a big daily move
OMO_REVERT_ROWS = 40       # sessions: an OMO step reverted inside this is a
                           # transient holiday 14D op (the debt-market skill's
                           # policy-regime filter), never a policy event
# --- ask-qualification gates (bp) -------------------------------------------
SINGLE_BIG_BBP = 10.0          # one curve move this big qualifies alone
SINGLE_BIG_FIXING_BBP = 80.0   # one fixing squeeze this big qualifies alone
COMBINED_MIN_BBP = 15.0        # or the date's curve moves sum to this
CDS_SINGLE_BIG_BBP = 5.0       # one CDS index move this big qualifies alone
CDS_COMBINED_MIN_BBP = 8.0     # or the date's CDS index moves sum to this
# --- episode cooldown ---------------------------------------------------------
COOLDOWN_SESSIONS = 5      # interbank sessions between planned asks


class SeriesSpec(BaseModel):
    """One watched v_debt_daily series: its view key, family and the
    Chinese label the question text carries."""

    series: str                     # the series_moves.sql 'series' key
    kind: str                       # 'policy' | 'curve' | 'fixing'
    label: str


class CreditLeg(BaseModel):
    """One watched debt_credit_curve leg (a (curve, tenor) label-code pair)."""

    curve_code: int                 # static.label_dim 'credit_curve' code
    tenor_code: int                 # static.label_dim 'bond_tenor' code
    series: str                     # the event key (e.g. mtn_aaa_1y)
    label: str


class CdsSpec(BaseModel):
    """One watched stats.debt_cds index (CFETS-SHCH CDS指数)."""

    index_code: int                 # static.label_dim 'cds_index' code
    series: str                     # the event key (e.g. cds_high_grade)
    label: str


CDS_INDEXES: List[CdsSpec] = [
    CdsSpec(index_code=0, series="cds_high_grade",
            label="CFETS-SHCH-GTHT高等级CDS指数"),
    CdsSpec(index_code=1, series="cds_private_ent",
            label="CFETS-SHCH民企CDS指数"),
    CdsSpec(index_code=2, series="cds_yrd",
            label="CFETS-SHCH-CBR长三角区域CDS指数"),
    CdsSpec(index_code=3, series="cds_sci_tech",
            label="CFETS-SHCH-CBR科创CDS指数"),
    CdsSpec(index_code=4, series="cds_carbon_neutral",
            label="CFETS-SHCH-CBR碳中和CDS指数"),
]

# Benchmark tenors watched across the CDS term structure (1Y, 3Y, 5Y).
CDS_TENORS: Dict[int, str] = {
    17: "1年期",
    19: "3年期",
    21: "5年期",
}


V_DEBT_SERIES: List[SeriesSpec] = [
    SeriesSpec(series="omo_rate", kind="policy", label="7天逆回购利率"),
    SeriesSpec(series="lpr_1y", kind="policy", label="1年期LPR"),
    SeriesSpec(series="lpr_5y", kind="policy", label="5年期LPR"),
    SeriesSpec(series="cb_1y", kind="curve", label="1年期国债收益率"),
    SeriesSpec(series="cb_5y", kind="curve", label="5年期国债收益率"),
    SeriesSpec(series="cb_10y", kind="curve", label="10年期国债收益率"),
    SeriesSpec(series="cb_30y", kind="curve", label="30年期国债收益率"),
    SeriesSpec(series="shibor_o_n", kind="fixing", label="隔夜SHIBOR"),
    SeriesSpec(series="shibor_1w", kind="fixing", label="1周SHIBOR"),
    SeriesSpec(series="fdr_007", kind="fixing", label="FDR007回购定盘利率"),
]

# Both legs ride the SAME tenor code (one credit_curve_moves render).
CREDIT_LEGS: List[CreditLeg] = [
    CreditLeg(curve_code=0, tenor_code=17, series="mtn_aaa_1y",
              label="1年期中短期票据(AAA)收益率"),
    CreditLeg(curve_code=9, tenor_code=17, series="ncd_aaa_1y",
              label="1年期同业存单(AAA)收益率"),
]

_SPEC_BY_SERIES: Dict[str, SeriesSpec] = {s.series: s for s in V_DEBT_SERIES}


class MoveEvent(BaseModel):
    """One series' move on one date (the question-text building block)."""

    date: datetime.date
    series: str
    label: str
    kind: str
    value_pct: float
    delta_bp: float


class PlannedAsk(BaseModel):
    """One event date's ask: the embedded question and its moves."""

    date: datetime.date
    question: str
    moves: List[MoveEvent]


def kind_of(series: str) -> str:
    """The family of a series key ('policy' | 'curve' | 'fixing' | 'cds')."""
    if series.startswith("cds_"):
        return "cds"
    spec = _SPEC_BY_SERIES.get(series)
    return spec.kind if spec is not None else "curve"  # credit legs


def _direction(spec_kind: str, delta_bp: float) -> str:
    """The question's direction verb — policy rates 上调/下调, market
    yields/fixings/CDS 上行/下行."""
    if spec_kind == "policy":
        return "上调" if delta_bp > 0 else "下调"
    return "上行" if delta_bp > 0 else "下行"


def _format_move(m: MoveEvent) -> str:
    """Format one move clause: yields/fixings in %, CDS indexes in bp."""
    unit = "bp" if m.kind == "cds" else "%"
    return (f"{m.label}{_direction(m.kind, m.delta_bp)}"
            f"{abs(m.delta_bp):.1f}bp至{m.value_pct:.2f}{unit}")


def build_question(event_date: datetime.date, moves: List[MoveEvent]) -> str:
    """The date-embedded why-did-the-debt-market-move question (the
    movers ask's pattern: the premise carries the day's measured moves,
    the search finds the contemporaneous news)."""
    parts = [_format_move(m) for m in moves]
    return (f"{event_date.year}年{event_date.month}月{event_date.day}日"
            f"中国债市出现显著变动：{'；'.join(parts)}。"
            f"请解释当天债市显著变动背后的原因。")


def _date_qualifies(moves: List[MoveEvent]) -> bool:
    """The date-level gate: policy change, one big single move, or a real
    combined curve/CDS move (fixings count only for their own big gate — a
    lone 40-50bp O/N swing is calendar noise)."""
    curve_total = 0.0
    cds_total = 0.0
    for m in moves:
        if m.kind == "policy":
            return True
        if m.kind == "fixing":
            if abs(m.delta_bp) >= SINGLE_BIG_FIXING_BBP:
                return True
            continue
        if m.kind == "cds":
            if abs(m.delta_bp) >= CDS_SINGLE_BIG_BBP:
                return True
            cds_total += abs(m.delta_bp)
            continue
        if abs(m.delta_bp) >= SINGLE_BIG_BBP:
            return True
        curve_total += abs(m.delta_bp)
    return curve_total >= COMBINED_MIN_BBP or cds_total >= CDS_COMBINED_MIN_BBP


def quarter_ends(calendar: List[datetime.date]) -> Set[datetime.date]:
    """The last session of each quarter (the fixings' mechanical
    window-dressing day, excluded from move entry)."""
    ends: Set[datetime.date] = set()
    bucket: Optional[Tuple[int, int]] = None
    last: Optional[datetime.date] = None
    for d in calendar:
        current = (d.year, (d.month - 1) // 3)
        if bucket is not None and current != bucket and last is not None:
            ends.add(last)
        bucket = current
        last = d
    if bucket is not None and last is not None:
        ends.add(last)
    return ends


class DebtMovePlanner:
    """Conn-scoped planner: fetch the series' daily moves, apply the
    detection rules, return the date-ordered asks."""

    def __init__(self, conn) -> None:
        self._conn = conn

    async def _fetch_calendar(self) -> List[datetime.date]:
        view = render_sql_view("builds/text/debt_news/session_dates")
        rows = await self._conn.fetch(view.sql, *view.params)
        return [r["date"] for r in rows]

    async def _fetch_moves(self) -> Dict[str, List[MoveEvent]]:
        """{series key: date-ordered entered moves} — entry thresholds
        applied, first rows dropped. The credit legs land under their leg
        keys (kind 'curve'); quarter-end fixings and transient OMO
        reverts are dropped by the caller's filters."""
        out: Dict[str, List[MoveEvent]] = {}
        view = render_sql_view("builds/text/debt_news/series_moves")
        for r in await self._conn.fetch(view.sql, *view.params):
            if r["is_first"]:
                continue
            spec = _SPEC_BY_SERIES.get(r["series"])
            if spec is None:
                continue
            dbp = round(float(r["dbp"]), 4)
            if spec.kind == "policy":
                if dbp == 0:
                    continue
            elif spec.kind == "fixing":
                if abs(dbp) < FIXING_MIN_BBP:
                    continue
            else:
                if abs(dbp) < CURVE_MIN_BBP:
                    continue
            out.setdefault(spec.series, []).append(MoveEvent(
                date=r["date"], series=spec.series, label=spec.label,
                kind=spec.kind, value_pct=round(float(r["v"]), 6),
                delta_bp=dbp))
        return out

    async def _fetch_credit_moves(self) -> Dict[str, List[MoveEvent]]:
        """The credit legs' entered moves, keyed by leg series."""
        out: Dict[str, List[MoveEvent]] = {}
        legs_by_code = {leg.curve_code: leg for leg in CREDIT_LEGS}
        view = render_sql_view(
            "builds/text/debt_news/credit_curve_moves",
            curve_codes=[leg.curve_code for leg in CREDIT_LEGS],
            tenor_code=CREDIT_LEGS[0].tenor_code)
        for r in await self._conn.fetch(view.sql, *view.params):
            if r["is_first"]:
                continue
            leg = legs_by_code[int(r["credit_curve"])]
            dbp = round(float(r["dbp"]), 4)
            if abs(dbp) < CURVE_MIN_BBP:
                continue
            out.setdefault(leg.series, []).append(MoveEvent(
                date=r["date"], series=leg.series, label=leg.label,
                kind="curve", value_pct=round(float(r["v"]), 6),
                delta_bp=dbp))
        return out

    async def _fetch_cds_moves(self) -> Dict[str, List[MoveEvent]]:
        """The CDS indexes' entered moves, keyed by index series — per
        (index, date) the LARGEST |dbp| benchmark tenor rides (the term
        structure moves as one; the biggest tenor states it)."""
        out: Dict[str, List[MoveEvent]] = {}
        spec_by_code = {s.index_code: s for s in CDS_INDEXES}
        best: Dict[tuple, MoveEvent] = {}
        view = render_sql_view(
            "builds/text/debt_news/cds_moves",
            index_codes=[s.index_code for s in CDS_INDEXES],
            tenor_codes=list(CDS_TENORS))
        for r in await self._conn.fetch(view.sql, *view.params):
            if r["is_first"]:
                continue
            spec = spec_by_code[int(r["cds_index"])]
            dbp = round(float(r["dbp"]), 4)
            if abs(dbp) < CDS_MIN_BBP:
                continue
            key = (r["date"], spec.series)
            cur = best.get(key)
            if cur is None or abs(dbp) > abs(cur.delta_bp):
                best[key] = MoveEvent(
                    date=r["date"], series=spec.series, label=spec.label,
                    kind="cds",
                    value_pct=round(float(r["v"]), 4), delta_bp=dbp)
        for (d, series), ev in best.items():
            out.setdefault(series, []).append(ev)
        return out

    @staticmethod
    def _drop_transient_omo(
            moves: Dict[str, List[MoveEvent]],
            pos: Dict[datetime.date, int]) -> None:
        """Drop OMO 7d steps reverted within OMO_REVERT_ROWS sessions —
        the transient holiday 14D operations riding the omo_rate column
        (+step then -step back), never policy events. Greedy PAIRING over
        session positions: a step consumed by its equal-magnitude
        opposite inside the window drops BOTH legs (so a real cut whose
        revert-candidate belongs to a later transient pair survives, and
        the transient pair's revert-back never reads as a policy event)."""
        omo = moves.get("omo_rate")
        if not omo:
            return
        dropped: Set[int] = set()
        for i, ev in enumerate(omo):
            if i in dropped:
                continue
            p = pos[ev.date]
            for j in range(i + 1, len(omo)):
                later = omo[j]
                if j in dropped:
                    continue
                if pos[later.date] - p > OMO_REVERT_ROWS:
                    break
                if later.delta_bp == -ev.delta_bp:
                    dropped.add(i)
                    dropped.add(j)
                    break
        moves["omo_rate"] = [ev for i, ev in enumerate(omo)
                             if i not in dropped]

    @staticmethod
    def _drop_quarter_end_fixings(
            moves: Dict[str, List[MoveEvent]],
            q_ends: Set[datetime.date]) -> None:
        """Fixing moves on a quarter's last session are the mechanical
        window-dressing spike — drop them from entry."""
        for series, events in moves.items():
            if kind_of(series) != "fixing":
                continue
            moves[series] = [ev for ev in events if ev.date not in q_ends]

    async def build(self) -> List[PlannedAsk]:
        """The date-ordered asks: entered moves -> the transient /
        quarter-end filters -> per-date gate -> episode cooldown (keep
        the FIRST day of each run)."""
        moves = await self._fetch_moves()
        credit = await self._fetch_credit_moves()
        moves.update(credit)
        cds = await self._fetch_cds_moves()
        moves.update(cds)
        calendar = await self._fetch_calendar()
        pos = {d: i for i, d in enumerate(calendar)}
        self._drop_transient_omo(moves, pos)
        self._drop_quarter_end_fixings(moves, quarter_ends(calendar))

        by_date: Dict[datetime.date, List[MoveEvent]] = {}
        for events in moves.values():
            for ev in events:
                by_date.setdefault(ev.date, []).append(ev)
        planned: List[PlannedAsk] = []
        last_kept_pos: Optional[int] = None
        for d in sorted(by_date):
            day_moves = sorted(by_date[d], key=lambda m: -abs(m.delta_bp))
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
