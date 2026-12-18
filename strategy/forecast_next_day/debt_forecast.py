"""Debt next-day ±kσ yield-scenario forecast (``strategy.forecast_next_day.debt_forecast``).

Projects six next-day yield scenarios (±1σ/±2σ/±3σ from the trailing-20d
population σ of daily yield changes ``dy_t = y_t - y_{t-1}`` in percentage
points) for each ChinaBond curve × tenor series, and evaluates the three
strictly-causal Roof/Floor Trendlines rules (``debt_rf_reject``,
``debt_rf_touch``, ``debt_rf_trendline_reject``) against the anchor session's
already-known 60d OLS channel and 120d anchor trendline bands.

House debt axiom: yield HIGH = BUY (cheap bond), yield LOW = SELL (rich bond).

THE EVENTS ARE THE STRATEGY'S (2026-12-14): each fired rule IS a debt
FAMILY's event of the synthetic day — the three rules are the nightly
debt portfolio's algos, and their replay is flat ±100 (the debt algos
record no breach evidence, so the signal normalization passes them
through). The kernel blend, the engine's book and the execution gate
are the shared path's (``sync.ForecastService``); a rule's own state
machine is its K-absorb — a trigger is a stance transition, never a
continuation day.
"""
from __future__ import annotations

import math
import statistics
from datetime import date
from typing import Dict, List, Sequence, Tuple

from pydantic import BaseModel, ConfigDict

from _common.labels import REGIME_CODE, ROOF_FLOOR_METHOD_CODE, TREND_CODE
from _common.sql_views import render_sql_view
from strategy._common.debt_series import split_debt_filter_args
from strategy.factors_and_algos._debt.algo import (
    RF_RULE_FLOOR_ZONE,
    RF_RULE_ROOF_ZONE,
    RF_RULE_SLOPE_LOOKBACK,
    RF_RULE_WARMUP_ROWS,
)
from strategy.forecast_next_day import (
    DIRECTIONS,
    RETURNS_WINDOW,
    SIGMA_MULTS,
)
from strategy.forecast_next_day.evaluation import FiredSignal
from strategy.forecast_next_day.scenarios import ScenarioSpec

_INPUTS_VIEW = "strategy/debt/roof_floor_inputs"
_MIN_BAND_SPAN = 1e-6
_MIN_YIELD_PCT = 0.01

# Evidence-grade basis points for debt RF triggers (100bp baseline; +50bp when
# the 60d channel midline 10-session slope confirms the side's sharpener).
_BASE_CONF_BP = 100
_SLOPE_SHARPENER_BP = 50

#: The debt event's day context: the rules carry no trend / regime split
#: (the pooled stamps).
_CONTEXT_TREND = TREND_CODE["all"]
_CONTEXT_REGIME = REGIME_CODE["all"]


class DebtRuleAnchorState(BaseModel):
    """One curve's anchor-day state for a single Roof/Floor rule."""

    model_config = ConfigDict(frozen=True)

    stance: int = 0          # -1 flat/sell, +1 long/buy, 0 warmup/unset
    at_roof: bool = False
    at_floor: bool = False
    in_roof_zone: bool = False
    in_floor_zone: bool = False
    anchor_roof: float | None = None
    anchor_floor: float | None = None


class DebtCurveContext(BaseModel):
    """One debt curve × tenor series's anchor inputs for forecast evaluation."""

    model_config = ConfigDict(frozen=True)

    code: str
    anchor_date: date
    dates: List[date]
    yields: List[float]
    slope_falling: bool | None = None
    reject_state: DebtRuleAnchorState
    touch_state: DebtRuleAnchorState
    trendline_state: DebtRuleAnchorState


def _band_pos(y: float, roof: float | None, floor: float | None) -> float | None:
    if roof is None or floor is None:
        return None
    if not (math.isfinite(y) and math.isfinite(roof) and math.isfinite(floor)):
        return None
    span = roof - floor
    if span <= _MIN_BAND_SPAN:
        return None
    return (y - floor) / span


def _walk_rule_to_anchor(
    yields: Sequence[float],
    roofs: Sequence[float | None],
    floors: Sequence[float | None],
    mode: str,
) -> DebtRuleAnchorState:
    """Walk the exact strictly-causal stance machine up to the anchor row so
    next-day synthetic evaluation starts from the true live stance + prior
    roof/floor-zone flags."""
    n = len(yields)
    if n == 0:
        return DebtRuleAnchorState()

    stance = 0
    prev_at_roof = False
    prev_at_floor = False
    prev_in_roof_zone = False
    prev_in_floor_zone = False

    at_roof = False
    at_floor = False
    in_roof_zone = False
    in_floor_zone = False

    for i in range(n):
        pos = _band_pos(yields[i], roofs[i - 1], floors[i - 1]) if i > 0 else None
        at_roof = pos is not None and pos >= 1.0
        at_floor = pos is not None and pos <= 0.0
        in_roof_zone = pos is not None and pos >= RF_RULE_ROOF_ZONE
        in_floor_zone = pos is not None and pos <= RF_RULE_FLOOR_ZONE

        if mode == "reject":
            buy_trig = (not at_roof) and prev_at_roof and (pos is not None)
            sell_trig = (not at_floor) and prev_at_floor and (pos is not None)
        else:
            buy_trig = in_roof_zone and (not prev_in_roof_zone)
            sell_trig = in_floor_zone and (not prev_in_floor_zone)

        if i == RF_RULE_WARMUP_ROWS:
            stance = -1
        elif i > RF_RULE_WARMUP_ROWS and stance != 0:
            if stance == -1 and buy_trig and not sell_trig:
                stance = 1
            elif stance == 1 and sell_trig:
                stance = -1

        prev_at_roof = at_roof
        prev_at_floor = at_floor
        prev_in_roof_zone = in_roof_zone
        prev_in_floor_zone = in_floor_zone

    # If the series has at least warmup rows and ends right at warmup, next day
    # is warmup + 1 so stance is initialized (-1).
    if n == RF_RULE_WARMUP_ROWS:
        stance = -1

    return DebtRuleAnchorState(
        stance=stance,
        at_roof=at_roof,
        at_floor=at_floor,
        in_roof_zone=in_roof_zone,
        in_floor_zone=in_floor_zone,
        anchor_roof=roofs[-1],
        anchor_floor=floors[-1],
    )


async def fetch_debt_curve_contexts(
    conn, codes: Sequence[str],
) -> Dict[str, DebtCurveContext]:
    """Load debt yield + 60d channel / 120d trendline history and build one
    :class:`DebtCurveContext` per code."""
    if not codes:
        return {}
    sorted_codes, curves, tenors = split_debt_filter_args(codes)
    view = render_sql_view(
        _INPUTS_VIEW,
        codes=sorted_codes,
        curves=curves,
        tenors=tenors,
        channel_method=ROOF_FLOOR_METHOD_CODE["channel"],
        trendline_method=ROOF_FLOOR_METHOD_CODE["trendline"],
    )
    rows = await conn.fetch(view.sql, *view.params)
    if not rows:
        return {}

    grouped: Dict[str, list] = {}
    for r in rows:
        grouped.setdefault(str(r["code"]), []).append(r)

    out: Dict[str, DebtCurveContext] = {}
    for code, grp in grouped.items():
        dates = [r["date"] for r in grp]
        yields = [float(r["yield_pct"]) for r in grp]
        ch60_r = [
            float(r["ch60_roof"]) if r["ch60_roof"] is not None else None
            for r in grp
        ]
        ch60_f = [
            float(r["ch60_floor"]) if r["ch60_floor"] is not None else None
            for r in grp
        ]
        tl120_r = [
            float(r["tl120_roof"]) if r["tl120_roof"] is not None else None
            for r in grp
        ]
        tl120_f = [
            float(r["tl120_floor"]) if r["tl120_floor"] is not None else None
            for r in grp
        ]

        slope_falling: bool | None = None
        if len(grp) > RF_RULE_SLOPE_LOOKBACK:
            r_cur, f_cur = ch60_r[-1], ch60_f[-1]
            r_past = ch60_r[-1 - RF_RULE_SLOPE_LOOKBACK]
            f_past = ch60_f[-1 - RF_RULE_SLOPE_LOOKBACK]
            if None not in (r_cur, f_cur, r_past, f_past):
                slope_falling = 0.5 * (r_cur + f_cur) <= 0.5 * (r_past + f_past)

        out[code] = DebtCurveContext(
            code=code,
            anchor_date=dates[-1],
            dates=dates,
            yields=yields,
            slope_falling=slope_falling,
            reject_state=_walk_rule_to_anchor(yields, ch60_r, ch60_f, "reject"),
            touch_state=_walk_rule_to_anchor(yields, ch60_r, ch60_f, "touch"),
            trendline_state=_walk_rule_to_anchor(
                yields, tl120_r, tl120_f, "reject",
            ),
        )
    return out


class DebtSigmaLadder:
    """Additive ±kσ yield-change ladder for ChinaBond yield curves.

    Uses the trailing-20-session population std of daily yield changes
    ``dy_t = y_t - y_{t-1}`` (in percentage points, e.g. 0.025 = 2.5bp).
    ``ScenarioSpec.sigma_20d`` is stored as ``sigma_dy / 100.0`` so
    ``ForecastRow.sigma_20d_pct`` (= ``sigma_20d * 100``) stores the exact
    yield-change σ in percentage points; ``forecast_change_pct`` stores the
    signed yield shift ``forecast_yield - base_yield`` in percentage points.
    """

    def sigma_20d_yield(self, yields: Sequence[float]) -> float | None:
        if len(yields) < RETURNS_WINDOW + 1:
            return None
        diffs = [
            float(yields[i]) - float(yields[i - 1])
            for i in range(len(yields) - RETURNS_WINDOW, len(yields))
        ]
        sigma = statistics.pstdev(diffs)
        return sigma if sigma > 0.0 else None

    def scenarios(
        self, code: str, anchor: date, yields: Sequence[float],
    ) -> List[ScenarioSpec]:
        sigma_dy = self.sigma_20d_yield(yields)
        if sigma_dy is None:
            return []
        base = float(yields[-1])
        out: List[ScenarioSpec] = []
        for direction in DIRECTIONS:
            sign = -1.0 if direction == "down" else 1.0
            for mult in SIGMA_MULTS:
                delta = sign * mult * sigma_dy
                proj = max(_MIN_YIELD_PCT, base + delta)
                out.append(ScenarioSpec(
                    anchor_date=anchor,
                    code=code,
                    direction=direction,
                    sigma_mult=mult,
                    base_close=base,
                    sigma_20d=sigma_dy / 100.0,
                    forecast_close=proj,
                    forecast_change_pct=proj - base,
                ))
        return out


class DebtForecastEvaluator:
    """Evaluate the three Roof/Floor Trendlines rules under one synthetic
    next-day yield scenario — each fire is its rule's family event."""

    # the pooled day context every debt event stamps
    trend_state: int = _CONTEXT_TREND
    regime_state: int = _CONTEXT_REGIME

    def __init__(self, ctx: DebtCurveContext) -> None:
        self._ctx = ctx

    def _confidence_bp(self, action: str) -> int:
        sf = self._ctx.slope_falling
        if action == "buy" and sf is True:
            return _BASE_CONF_BP + _SLOPE_SHARPENER_BP
        if action == "sell" and sf is False:
            return _BASE_CONF_BP + _SLOPE_SHARPENER_BP
        return _BASE_CONF_BP

    def _make_signal(
        self,
        sub_type: str,
        action: str,
        synth_yield: float,
        threshold: float,
    ) -> FiredSignal:
        excess = synth_yield - threshold
        return FiredSignal(
            signal_type="debt_rf",
            signal_sub_type=sub_type,
            action=action,
            signal_value=round(synth_yield, 6),
            signal_threshold=round(threshold, 6),
            signal_excess_pct=(
                round(excess / abs(threshold) * 100.0, 6)
                if threshold != 0.0 else None
            ),
            confidence_bp=self._confidence_bp(action),
            trend_state=_CONTEXT_TREND,
            regime_state=_CONTEXT_REGIME,
        )

    def _eval_rule(
        self,
        sub_type: str,
        mode: str,
        state: DebtRuleAnchorState,
        synth_yield: float,
    ) -> FiredSignal | None:
        if state.stance == 0:
            return None
        roof, floor = state.anchor_roof, state.anchor_floor
        pos = _band_pos(synth_yield, roof, floor)
        if pos is None or roof is None or floor is None:
            return None

        at_roof = pos >= 1.0
        at_floor = pos <= 0.0
        in_roof_zone = pos >= RF_RULE_ROOF_ZONE
        in_floor_zone = pos <= RF_RULE_FLOOR_ZONE

        if mode == "reject":
            buy_trig = (not at_roof) and state.at_roof
            sell_trig = (not at_floor) and state.at_floor
            buy_thr = roof
            sell_thr = floor
        else:
            buy_trig = in_roof_zone and (not state.in_roof_zone)
            sell_trig = in_floor_zone and (not state.in_floor_zone)
            span = roof - floor
            buy_thr = floor + RF_RULE_ROOF_ZONE * span
            sell_thr = floor + RF_RULE_FLOOR_ZONE * span

        if state.stance == -1 and buy_trig and not sell_trig:
            return self._make_signal(sub_type, "buy", synth_yield, buy_thr)
        if state.stance == 1 and sell_trig:
            return self._make_signal(sub_type, "sell", synth_yield, sell_thr)
        return None

    def evaluate(self, synth_yield: float) -> List[FiredSignal]:
        out: List[FiredSignal] = []
        checks: Tuple[Tuple[str, str, DebtRuleAnchorState], ...] = (
            ("debt_rf_reject", "reject", self._ctx.reject_state),
            ("debt_rf_touch", "touch", self._ctx.touch_state),
            ("debt_rf_trendline_reject", "reject", self._ctx.trendline_state),
        )
        for sub_type, mode, state in checks:
            sig = self._eval_rule(sub_type, mode, state, synth_yield)
            if sig is not None:
                out.append(sig)
        return out


__all__ = [
    "DebtCurveContext",
    "DebtForecastEvaluator",
    "DebtRuleAnchorState",
    "DebtSigmaLadder",
    "fetch_debt_curve_contexts",
]
