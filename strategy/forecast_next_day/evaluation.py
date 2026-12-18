"""ForecastCellEvaluator + EpisodeGate — the synthetic day's EVENTS
(strategy.forecast_next_day.evaluation).

THE PICKUP CONTRACT, PROJECTED (2026-12-14 — the forecast's signal is
the strategy's own, user-directed "refactor so that the signal is actual
from strategy singleton"). The singleton strategy never reads a rule
cell: it picks up ``analysis_signals.history_signals`` — each family's
episode-FIRST days — and sizes them by their own-history rank. So a
breach on the synthetic day is an EVENT only when the analysis tier
would have recorded one there:

  1. THE CELL FIRE — each active cell (the anchor's day context, the
     live tier's context-match gate) against the synthetic value: the
     live tier's breach contract (sell breaches above its bar, buy
     below), the projected confidence the live ``rules_confidence_bp``
     formula.
  2. THE CARVE — the engines' nested widest-first carving: of the tail
     cells an axis breaches the same day only the DEEPEST records the
     day (mov_rsi / momentum / volatility / mfi: the smallest tail pct;
     bollinger: the largest k). The carve reads EVERY configured tail of
     the axis, live cell or not — an inactive deeper tail still claims
     the day.
  3. THE EPISODE FIRST DAY — the shared K-absorb
     (``analysis.trends.episodes.EpisodeDetector``): a breach day is a
     FIRST day only when the candidate's carved mask has not held within
     the previous ``REENTRY_EXIT_DAYS`` traded rows — a band-walk's
     continuation days are the SAME episode, whose first day already
     fired. mov_rsi is TREND-AWARE (``TREND_AWARE_REENTRY``): a
     re-entry two or more rows later in a different trend is a fresh
     episode in that trend's cell.
  4. THE PICKUP — one event per (code, date, family): the lowest
     ``signal_sub_type`` code of the day's events (the strategy fetch's
     DISTINCT ON), sized by its confidence's own-history rank — the
     kernel's input stage (``_kernel.normalize``): ``100 · (floor +
     (1 − floor) · rank)`` over the same family's earlier same-side
     events on the code.

The projected confidence mirrors the live tier's rules_confidence_bp
(``live/live_signals/config/breach.py``):

    confidence_bp = base_pct × (1 + depth_factor × min(depth, cap))
                    × sample_scale × 100, clamped ±10000

with the DEPTH UNIT per family = the engines' own normalizers (RSI
points /10, σ units /1, the momentum + volatility axes' own trailing σ,
the gdepth /0.08, the macd histogram in its trailing σ).

Bars are AS OF the synthetic day: every adaptive tail is the quantile
over the axis's REAL values strictly BEFORE that day — the anchor
included (the engine's bar at t reads the trailing window ending at
t−1). Until 2026-12-14 the bars dropped the anchor row (the window
ended one row early).

THE TAIL DIRECTIONS are the engines' own masks (``tail_breaches``):
mov_rsi / momentum / mfi buy the BOTTOM tail and sell the TOP;
volatility is INVERTED — the spike BUY breaches the TOP tail, the crush
SELL the BOTTOM. The forecast read volatility through the common
buy-below / sell-above rule until 2026-12-14 (a "spike buy" recorded
while vol sat BELOW the top-tail bar; the first run of the refactor
produced no volatility event at all), fixed against the engine's
``buy_deep = value > bar_t``.

Not-evaluable cells (bar kinds outside the scenario space, the
vol-adaptive momentum axes, the fswing twins) contribute nothing — never
invented. The analysis tier's no-action / invalidation module and its
reject tier are not re-played here: a synthetic event is the detector's
verdict before those filters (a documented limit).

Plain host math per code (the sanctioned per-group boundary — this
module never builds frames).
"""
from __future__ import annotations

import bisect
import logging
import statistics
from datetime import date, timedelta
from typing import Mapping, Optional, Sequence, Tuple

from pydantic import BaseModel

from _common.lookback import MAX_LOOKBACK
from _common.labels import (
    ACTION_CODE,
    REGIME_CODE,
    SIGNAL_SUB_TYPE_CODE,
    TREND_CODE,
)

from analysis.analysis_signals import config as sig_cfg
from analysis.trends import REENTRY_EXIT_DAYS

from strategy.factors_and_algos._kernel.config import NormalizeCfg
from strategy.forecast_next_day.values import ScenarioValues

logger = logging.getLogger(__name__)

# the engines' depth normalizers (the confidence formula's per-family
# unit — see the module docstring)
RSI_DEPTH_UNIT = 10.0
MFI_DEPTH_UNIT = sig_cfg.MFI_DEPTH_SCALE
GDEPTH_DEPTH_UNIT = 0.08

# the ma_cross gdepth windows that ride the scenario space (the cross /
# retest / breadth sub types are event or market-level semantics, not
# close-derivable bars)
MA_GAP_WINDOWS = (120, 252)

# the momentum FIXED anchors (the vol-adaptive short/mid/long axes are
# upstream-chosen lookbacks — not close-derivable for a synthetic day)
MOMENTUM_ANCHOR_ROWS = {"mom5": 5, "mom20": 20}
MOMENTUM_ANCHOR_AXES = {"mom5": "5days", "mom20": "20days"}
MOMENTUM_ROWS_AXIS = {5: "5days", 20: "20days"}

# the vol family's direction-gate constants (the engine's own)
VOL_SPIKE_LEG_WINDOW = sig_cfg.VOL_SPIKE_LEG_WINDOW
VOL_CRUSH_HIGH_WINDOW = sig_cfg.VOL_CRUSH_HIGH_WINDOW
VOL_CRUSH_HIGH_FRAC = sig_cfg.VOL_CRUSH_HIGH_FRAC

#: The carved-tail families — every tail an axis may breach the same day
#: — and the engines' full tail grid each one carves over.
CARVED_TAILS: dict[str, tuple] = {
    "mov_rsi": tuple(sig_cfg.RSI_TAIL_PCTS),
    "momentum": tuple(sig_cfg.MOMENTUM_TAIL_PCTS),
    "volatility": tuple(sig_cfg.VOL_TAIL_PCTS),
    "mfi": tuple(sig_cfg.MFI_TAIL_PCTS),
}

#: The families whose re-entry into a different trend starts a fresh
#: episode (the engines' ``TREND_AWARE_REENTRY``).
TREND_AWARE_FAMILIES: tuple = ("mov_rsi",)

# the confidence record clamp (the live tier's CONFIDENCE_CAP_BP)
CONFIDENCE_CAP_BP = 10_000


def sub_type_window(sub_type: str) -> Optional[int]:
    """The FIRST integer run of the sub_type label (rsi14 / boll20 /
    ma120_gap — the live tier's parser)."""
    digits = ""
    for ch in sub_type:
        if ch.isdigit():
            digits += ch
        elif digits:
            break
    return int(digits) if digits else None


def mfi_tail_window(sub_type: str) -> Optional[int]:
    """The window of an mfi TAIL sub type (mfi14_1pct → 14) — None for
    every other shape. The fswing twins (mfi14_fswing / mfi10_fswing)
    SHARE the tail cells' rolling_quantile bar_def kind but trigger on
    swing patterns, not tail breaches: the sub_type shape is what gates
    their scenario evaluability (the live tier's same-named parser)."""
    if not sub_type.startswith("mfi") or not sub_type.endswith("pct"):
        return None
    digits = ""
    for ch in sub_type[3:]:
        if ch.isdigit():
            digits += ch
        elif digits:
            break
    return int(digits) if digits else None


def tail_pct_of(sub_type: str) -> Optional[int]:
    """The tail pct of a carved-tail sub type (``rsi14_2pct`` /
    ``hv20_5pct`` / ``mfi14_1pct`` → 2 / 5 / 1) — None for any other
    shape."""
    tail = sub_type.rsplit("_", 1)[-1]
    return int(tail[:-3]) if tail.endswith("pct") else None


def linear_quantile(sorted_vals: list, q: float) -> float:
    """Linear-interpolated quantile over a pre-sorted list — pandas'
    default (the engines' grouped_rolling_quantile semantics; the live
    tier's _linear_quantile verbatim)."""
    pos = q * (len(sorted_vals) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = pos - lo
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac


def tail_bars(
    prior: Sequence, tail_pcts: tuple,
    window: int, min_periods: int, buy_is_bottom: bool,
) -> dict:
    """The SHIFTED trailing-window tail bars of one axis AS OF a target
    day: ``prior`` is the axis's REAL value history strictly before that
    day (oldest-first, None allowed), the linear quantile runs over the
    trailing ``window`` of its None-free values, keyed ``(tail_pct,
    'buy'|'sell')`` — {} under ``min_periods``. ``buy_is_bottom`` selects
    the side convention: mov_rsi / momentum / mfi breach the BOTTOM tail
    on buy (buy bar = q, sell bar = 1−q); volatility is INVERTED (the
    spike BUY breaches the TOP tail — buy bar = 1−q)."""
    vals = [v for v in prior if v is not None]
    if len(vals) < min_periods:
        return {}
    vals = sorted(vals[-window:])
    out: dict = {}
    for pct in tail_pcts:
        q = pct / 100.0
        bottom = linear_quantile(vals, q)
        top = linear_quantile(vals, 1.0 - q)
        out[(pct, "buy")] = bottom if buy_is_bottom else top
        out[(pct, "sell")] = top if buy_is_bottom else bottom
    return out


def trailing_sigma(prior: Sequence, window: int,
                   min_periods: int) -> Optional[float]:
    """The axis's own trailing σ AS OF a target day over ``prior`` (the
    values strictly before it) — the momentum / volatility depth
    normalizer convention."""
    vals = [v for v in prior if v is not None]
    if len(vals) < min_periods:
        return None
    return statistics.stdev(vals[-window:])


def breaches(value: float, bar: float, action: str) -> bool:
    """The live tier's breach test for the FIXED-bar families (bollinger,
    vwap): sell breaches ABOVE its bar, buy BELOW (the ABOVE_ACTION
    convention)."""
    return value > bar if action == "sell" else value < bar


def tail_breaches(family: str, value: float, bar: float,
                  action: str) -> bool:
    """The engines' ADAPTIVE-tail breach test per family (the ``buy_deep``
    / ``sell_deep`` masks of the tail engines). mov_rsi / momentum / mfi
    buy the BOTTOM tail and sell the TOP; volatility is INVERTED — the
    spike BUY breaches the TOP tail and the crush SELL the BOTTOM (the
    engine's own comment: the sides are not mirror populations). The
    forecast read volatility through the common rule until 2026-12-14 —
    a "spike buy" recorded when vol sat BELOW the top-tail bar."""
    if (action == "sell") == (family == "volatility"):
        return value < bar
    return value > bar


def cell_in_scenario_space(cell: Mapping) -> bool:
    """Whether a synthetic day can evaluate this active cell AT ALL: the
    (family, bar kind) pairs :meth:`ForecastCellEvaluator.evaluate`
    routes, minus the sub types outside the close-derivable space (the
    vol-adaptive momentum axes, the volatility axes other than hv20 /
    ewma, the mfi fswing twins, every ma_cross sub type but the BUY
    120 / 252 gaps). ``evaluate`` and the model config's per-family
    scenario-evaluability (:func:`evaluable_families`) read this ONE
    predicate — a family a code has no such cell for is "n/a" on that
    code's config even when the family is evaluable elsewhere. Which
    codes carry such a cell is the analysis tier's nightly verdict, so
    the flag follows the cells: on the evening of 2026-12-14 no index
    code carried an ma_cross gap cell (a family-wide flag then called
    ma_cross evaluable on every index code while it could not fire
    there); after the next signals pass most index codes did."""
    family = cell["signal_type"]
    kind = (cell.get("bar_def") or {}).get("kind")
    sub = cell["signal_sub_type"]
    if kind == "rolling_quantile":
        if family == "mov_rsi":
            return (cell.get("window") or sub_type_window(sub)) is not None
        if family == "mfi":
            return mfi_tail_window(sub) is not None
        if family == "momentum":
            return sub.rsplit("_", 1)[0] in MOMENTUM_ANCHOR_ROWS
        if family == "volatility":
            return sub.rsplit("_", 1)[0] in ("hv20", "ewma")
        return False
    if kind == "fixed_sigma":
        return (family == "bollinger"
                and sub_type_window(sub) is not None)
    if kind == "gap_pct":
        # gdepth is BUY-ONLY
        return (family == "ma_cross"
                and sub_type_window(sub) in MA_GAP_WINDOWS
                and cell.get("action") == ACTION_CODE["buy"])
    if kind == "macd_cross":
        return family == "macd"
    if kind == "vwap_stretch":
        return family == "vwap" and cell.get("k") is not None
    return False


def evaluable_families(cells: Sequence[Mapping]) -> set:
    """The families a synthetic day can evaluate for ONE code — those
    with at least one active cell inside the scenario space."""
    return {cell["signal_type"] for cell in cells
            if cell_in_scenario_space(cell)}


class ScenarioBars(BaseModel):
    """One code's bars + depth normalizers AS OF the synthetic day —
    everything the cells' bar_defs resolve against. Every axis a cell of
    the code names carries the family's FULL tail grid (the carve reads
    every configured tail, live cell or not)."""

    # mov_rsi: (window, tail_pct, 'buy'|'sell') → the RSI tail bar
    rsi: dict[tuple, float]
    # momentum: (rows, tail_pct, side) → the logret tail bar
    momentum: dict[tuple, float]
    # momentum depth normalizer per anchor rows
    momentum_sigma: dict[int, float]
    # volatility: ('hv20'|'ewma', tail_pct, side) → the vol tail bar
    volatility: dict[tuple, float]
    volatility_sigma: dict[str, float]
    # mfi: (window, tail_pct, 'buy'|'sell') → the MFI tail bar
    mfi: dict[tuple, float] = {}

    @classmethod
    def build(
        cls, cells: Sequence[dict],
        rsi: tuple, momentum: tuple, volatility: tuple, money_flow: tuple,
    ) -> "ScenarioBars":
        """The bars as of the synthetic day from one code's REAL
        histories (each ``(dates, columns)`` — the whole history is
        ``prior``: the synthetic day sits one row past its last row).
        The axes are demand-driven (only those a cell names); the tail
        grid of each is the engine's full one."""
        rsi_windows = set()
        mom_rows = set()
        vol_axes = set()
        mfi_windows = set()
        for cell in cells:
            family = cell["signal_type"]
            sub = cell["signal_sub_type"]
            if family == "mov_rsi" and (cell.get("bar_def") or {}).get(
                    "kind") == "rolling_quantile":
                window = cell.get("window") or sub_type_window(sub)
                if window:
                    rsi_windows.add(int(window))
            elif family == "momentum":
                rows = MOMENTUM_ANCHOR_ROWS.get(sub.rsplit("_", 1)[0])
                if rows:
                    mom_rows.add(rows)
            elif family == "volatility" and sub.rsplit("_", 1)[0] in (
                    "hv20", "ewma"):
                vol_axes.add(sub.rsplit("_", 1)[0])
            elif family == "mfi" and mfi_tail_window(sub) is not None:
                window = cell.get("window") or mfi_tail_window(sub)
                if window:
                    mfi_windows.add(int(window))

        def columns(history: tuple, name: str) -> list:
            return (history[1].get(name) or []) if history else []

        rsi_bars: dict = {}
        for w in sorted(rsi_windows):
            for key, bar in tail_bars(
                columns(rsi, f"rsi_{w}days"), CARVED_TAILS["mov_rsi"],
                sig_cfg.RSI_BAR_WINDOW_DAYS, sig_cfg.RSI_BAR_MIN_PERIODS,
                buy_is_bottom=True,
            ).items():
                rsi_bars[(w, *key)] = bar
        mom_bars: dict = {}
        mom_sigma: dict = {}
        for rows in sorted(mom_rows):
            history = columns(
                momentum, f"logret_{MOMENTUM_ROWS_AXIS[rows]}")
            sigma = trailing_sigma(
                history, sig_cfg.MOMENTUM_BAR_WINDOW_DAYS,
                sig_cfg.MOMENTUM_BAR_MIN_PERIODS)
            if sigma is not None:
                mom_sigma[rows] = sigma
            for key, bar in tail_bars(
                history, CARVED_TAILS["momentum"],
                sig_cfg.MOMENTUM_BAR_WINDOW_DAYS,
                sig_cfg.MOMENTUM_BAR_MIN_PERIODS, buy_is_bottom=True,
            ).items():
                mom_bars[(rows, *key)] = bar
        vol_bars: dict = {}
        vol_sigma: dict = {}
        for prefix in sorted(vol_axes):
            col = "hv_20" if prefix == "hv20" else "ewma_vol"
            history = columns(volatility, col)
            for key, bar in tail_bars(
                history, CARVED_TAILS["volatility"],
                sig_cfg.VOL_BAR_WINDOW_DAYS, sig_cfg.VOL_BAR_MIN_PERIODS,
                buy_is_bottom=False,
            ).items():
                vol_bars[(prefix, *key)] = bar
            sigma = trailing_sigma(
                history, sig_cfg.VOL_BAR_WINDOW_DAYS,
                sig_cfg.VOL_BAR_MIN_PERIODS)
            if sigma is not None:
                vol_sigma[prefix] = sigma
        mfi_bars: dict = {}
        for w in sorted(mfi_windows):
            for key, bar in tail_bars(
                columns(money_flow, f"mfi_{w}"), CARVED_TAILS["mfi"],
                sig_cfg.MFI_BAR_WINDOW_DAYS, sig_cfg.MFI_BAR_MIN_PERIODS,
                buy_is_bottom=True,
            ).items():
                mfi_bars[(w, *key)] = bar
        return cls(rsi=rsi_bars, momentum=mom_bars,
                   momentum_sigma=mom_sigma, volatility=vol_bars,
                   volatility_sigma=vol_sigma, mfi=mfi_bars)


class FiredSignal(BaseModel):
    """One cell's breach on the synthetic day — the event candidate's
    signal half. ``bar_def`` / ``window`` / ``k`` ride along for the
    carve and the episode gate (never stored)."""

    signal_type: str
    signal_sub_type: str
    action: str                      # the cell's own side: 'buy' | 'sell'
    signal_value: float
    signal_threshold: float
    signal_excess_pct: Optional[float] = None
    confidence_bp: int
    trend_state: int = 0
    regime_state: int = 0
    bar_def: dict = {}
    window: Optional[int] = None
    k: Optional[float] = None


class FamilyEvent(BaseModel):
    """One family's PICKED-UP event on the synthetic day — what the
    strategy's fetch would carry on that bar, at the size it replays
    it."""

    family: str
    #: the event's ``signal_type`` when it differs from its gate family —
    #: the debt rules are SUB types of ``debt_rf`` (a debt portfolio's
    #: gate families ARE the three rule names); empty = the family itself
    signal_type: str = ""
    signal_sub_type: str
    action: str                      # 'buy' | 'sell' — the event's own side
    confidence_bp: int              # the projected breach confidence
    signal_value: float
    signal_threshold: float
    signal_excess_pct: Optional[float] = None
    #: the NORMALIZED magnitude the strategy replays (the own-history
    #: rank mapped onto the band; 100 under the flat replay)
    magnitude: float
    #: the own-history percentile rank the magnitude encodes
    norm_rank: Optional[float] = None
    trend_state: int = 0
    regime_state: int = 0

    @property
    def signal(self) -> float:
        """The family's ``sig_<family>`` value on the synthetic bar —
        the magnitude signed by the event's side."""
        return self.magnitude if self.action == "buy" else -self.magnitude

    @property
    def type_key(self) -> str:
        """The label key of the event's ``signal_type``."""
        return self.signal_type or self.family


class ForecastCellEvaluator:
    """The synthetic-day cell evaluation: one code's active cells vs
    one scenario's synthetic close (the live tier's breach contract,
    the anchor's day context)."""

    def __init__(
        self,
        cells: list,
        bars: ScenarioBars,
        trend_state: Optional[int],
        regime_state: int,
    ) -> None:
        self.cells = cells
        self.bars = bars
        self.trend_state = trend_state
        self.regime_state = regime_state

    # -- the shared projected confidence --------------------------------

    @staticmethod
    def _confidence_bp(cell: dict, depth_norm: float) -> int:
        """The projected breach confidence (the rules_confidence_bp
        formula verbatim — see the module docstring)."""
        conf = cell.get("confidence") or {}
        base_pct = float(conf.get("base_pct") or 0.0)
        factor = float(conf.get("depth_factor") or 0.0)
        cap = float(conf.get("depth_cap") or 2.0)
        scale = float(conf.get("sample_scale") or 1.0)
        depth = min(depth_norm, cap)
        return int(min(max(round(
            base_pct * (1.0 + factor * depth) * scale * 100.0,
        ), -CONFIDENCE_CAP_BP), CONFIDENCE_CAP_BP))

    # -- helpers ---------------------------------------------------------

    def _fired(self, cell: dict, value: float, threshold: float,
               depth_unit: float) -> FiredSignal:
        excess = value - threshold
        return FiredSignal(
            signal_type=cell["signal_type"],
            signal_sub_type=cell["signal_sub_type"],
            action=cell["action_label"],
            signal_value=round(value, 6),
            signal_threshold=round(threshold, 6),
            signal_excess_pct=(
                round(excess / abs(threshold) * 100.0, 6)
                if threshold != 0.0 else None
            ),
            confidence_bp=self._confidence_bp(
                cell, abs(excess) / depth_unit),
            trend_state=self.trend_state
            if self.trend_state is not None else TREND_CODE["unknown"],
            regime_state=self.regime_state,
            bar_def=dict(cell.get("bar_def") or {}),
            window=cell.get("window"),
            k=(float(cell["k"]) if cell.get("k") is not None
               else (cell.get("bar_def") or {}).get("k")),
        )

    # -- the evaluation ---------------------------------------------------

    def evaluate(self, values: ScenarioValues,
                 synth_close: float) -> list:
        """Every active cell that breaches under the synthetic close
        (after the day-context gate and the family's direction gates),
        in cell order — BEFORE the carve and the episode gate. Cells
        outside the scenario space (:func:`cell_in_scenario_space`), and
        those whose value / bar is underivable, contribute nothing."""
        closes = values.closes
        n = len(closes)
        fear = (
            n > VOL_SPIKE_LEG_WINDOW
            and synth_close < closes[n - VOL_SPIKE_LEG_WINDOW]
        )
        prior_high = (
            max(closes[n - VOL_CRUSH_HIGH_WINDOW:])
            if n >= VOL_CRUSH_HIGH_WINDOW else None
        )
        out: list = []
        for cell in self.cells:
            # THE RULES-ERA GATE — the day-context cell match (the live
            # evaluator's contract; the anchor's own context approximates
            # tomorrow's)
            if self.trend_state is None:
                continue
            if cell["trend"] not in (self.trend_state, TREND_CODE["all"]):
                continue
            if cell["regime_state"] not in (
                    self.regime_state, REGIME_CODE["all"]):
                continue
            bar_def = cell.get("bar_def") or {}
            family = cell["signal_type"]
            # outside the scenario space — never evaluated (the same
            # predicate the model config's evaluability reads); the
            # family then names its one evaluation
            if not cell_in_scenario_space(cell):
                continue
            if family == "mov_rsi":
                fired = self._eval_rsi(cell, bar_def, values, synth_close)
            elif family == "bollinger":
                fired = self._eval_boll(cell, bar_def, values, synth_close)
            elif family == "momentum":
                fired = self._eval_momentum(cell, bar_def, values,
                                            synth_close)
            elif family == "volatility":
                fired = self._eval_volatility(
                    cell, bar_def, values, synth_close, fear, prior_high)
            elif family == "ma_cross":
                fired = self._eval_gap(cell, bar_def, values, synth_close)
            elif family == "macd":
                fired = self._eval_macd(cell, values, synth_close)
            elif family == "vwap":
                fired = self._eval_vwap_stretch(
                    cell, bar_def, values, synth_close)
            elif family == "mfi":
                fired = self._eval_mfi(cell, bar_def, values, synth_close)
            else:
                continue
            if fired is not None:
                out.append(fired)
        return out

    # -- the carve --------------------------------------------------------

    def carve(self, fired: Sequence) -> list:
        """The engines' nested widest-first carving on the synthetic day:
        of the tail cells an axis breaches only the deepest one's event
        survives. The breach set is read off the axis's FULL tail grid
        against the synthetic value (the fired cell's own value — every
        cell of the axis measures the same axis), so an inactive deeper
        tail still claims the day. The independent-candidate families
        (ma_cross gaps, the vwap stretch ks) carry no carve — each live
        cell IS its own winning candidate; macd is a cross event."""
        out: list = []
        for sig in fired:
            family = sig.signal_type
            keep = True
            if family in CARVED_TAILS:
                grid = CARVED_TAILS[family]
                axis = self._axis_bars(family, sig)
                breached = [
                    pct for pct in grid if (pct, sig.action) in axis
                    and tail_breaches(family, sig.signal_value,
                                      axis[(pct, sig.action)], sig.action)
                ]
                pct = tail_pct_of(sig.signal_sub_type)
                keep = (pct is not None and bool(breached)
                        and min(breached) == pct)
            elif family == "bollinger" and sig.k is not None:
                ks = [
                    k for k in sig_cfg.BOLL_KS
                    if breaches(sig.signal_value,
                                -k if sig.action == "buy" else k, sig.action)
                ]
                keep = bool(ks) and max(ks) == float(sig.k)
            if keep:
                out.append(sig)
        return out

    def _axis_bars(self, family: str, sig: FiredSignal) -> dict:
        """The fired cell's axis bars as of the synthetic day, re-keyed
        ``(tail_pct, side) → bar`` for the carve."""
        sub = sig.signal_sub_type
        prefix = sub.rsplit("_", 1)[0]
        if family == "mov_rsi":
            axis = sig.window or sub_type_window(sub)
            source = self.bars.rsi
        elif family == "momentum":
            axis = MOMENTUM_ANCHOR_ROWS.get(prefix)
            source = self.bars.momentum
        elif family == "volatility":
            axis = prefix
            source = self.bars.volatility
        else:                                   # mfi
            axis = sig.window or mfi_tail_window(sub)
            source = self.bars.mfi
        return {(k[1], k[2]): bar for k, bar in source.items()
                if k[0] == axis}

    # -- per-family evaluations -------------------------------------------

    def _eval_rsi(self, cell: dict, bar_def: dict, values: ScenarioValues,
                  synth_close: float) -> Optional[FiredSignal]:
        window = cell.get("window") \
            or sub_type_window(cell["signal_sub_type"])
        if window is None:
            return None
        value = values.rsi(window, synth_close)
        if value is None:
            return None
        pct = int(bar_def["tail_pct"])
        bar = self.bars.rsi.get((window, pct, cell["action_label"]))
        if bar is None:
            return None
        if not tail_breaches("mov_rsi", value, bar, cell["action_label"]):
            return None
        return self._fired(cell, value, bar, RSI_DEPTH_UNIT)

    def _eval_boll(self, cell: dict, bar_def: dict,
                   values: ScenarioValues, synth_close: float,
                   ) -> Optional[FiredSignal]:
        window = sub_type_window(cell["signal_sub_type"])
        if window is None:
            return None
        value = values.boll_z(window, synth_close)
        if value is None:
            return None
        k = float(bar_def["k"])
        side = cell["action_label"]
        bar = k if side == "sell" else -k
        if not breaches(value, bar, side):
            return None
        return self._fired(cell, value, bar, 1.0)

    def _eval_momentum(self, cell: dict, bar_def: dict,
                       values: ScenarioValues,
                       synth_close: float) -> Optional[FiredSignal]:
        # only the FIXED anchors are close-derivable (mom5 / mom20)
        rows = MOMENTUM_ANCHOR_ROWS.get(
            cell["signal_sub_type"].rsplit("_", 1)[0])
        if rows is None:
            return None
        value = values.momentum_logret(rows, synth_close)
        if value is None:
            return None
        pct = int(bar_def["tail_pct"])
        side = cell["action_label"]
        bar = self.bars.momentum.get((rows, pct, side))
        sigma = self.bars.momentum_sigma.get(rows)
        if bar is None or sigma is None:
            return None
        if not tail_breaches("momentum", value, bar, side):
            return None
        return self._fired(cell, value, bar, sigma)

    def _eval_volatility(self, cell: dict, bar_def: dict,
                         values: ScenarioValues, synth_close: float,
                         fear: bool, prior_high: Optional[float],
                         ) -> Optional[FiredSignal]:
        prefix = cell["signal_sub_type"].rsplit("_", 1)[0]
        if prefix not in ("hv20", "ewma"):
            return None
        value = (values.hv20(synth_close) if prefix == "hv20"
                 else values.ewma_vol(synth_close))
        if value is None:
            return None
        pct = int(bar_def["tail_pct"])
        side = cell["action_label"]
        bar = self.bars.volatility.get((prefix, pct, side))
        sigma = self.bars.volatility_sigma.get(prefix)
        if bar is None or sigma is None:
            return None
        # the DIRECTION GATES (the engine's own): the spike BUY needs
        # the fear leg (price below its 5-rows-ago close); the crush
        # SELL needs the stretch leg (within FRAC of the prior 60-row
        # high — a naked low-vol sell would fire through every calm
        # uptrend)
        if side == "sell":
            if prior_high is None \
                    or synth_close < prior_high * VOL_CRUSH_HIGH_FRAC:
                return None
        elif not fear:
            return None
        # the engine's INVERTED tails: spike BUY above the top-tail bar,
        # crush SELL below the bottom-tail bar
        if not tail_breaches("volatility", value, bar, side):
            return None
        return self._fired(cell, value, bar, sigma)

    def _eval_gap(self, cell: dict, bar_def: dict, values: ScenarioValues,
                  synth_close: float) -> Optional[FiredSignal]:
        window = sub_type_window(cell["signal_sub_type"])
        if window not in MA_GAP_WINDOWS:
            return None
        value = values.ma_gap(window, synth_close)
        if value is None:
            return None
        bar = float(bar_def["below"])
        # gdepth is BUY-ONLY (deep gaps ABOVE the MA measured negative)
        if cell["action"] != ACTION_CODE["buy"]:
            return None
        if value > bar:
            return None
        return self._fired(cell, value, bar, GDEPTH_DEPTH_UNIT)

    def _eval_macd(self, cell: dict, values: ScenarioValues,
                   synth_close: float) -> Optional[FiredSignal]:
        state = values.macd_state(synth_close)
        if state is None:
            return None
        side = cell["action_label"]
        crossed = state.cross_dn if side == "sell" else state.cross_up
        if not crossed:
            return None
        # the recorded value = the histogram as a pct of close; the
        # reference is 0.0 (the cross itself); the depth unit = the
        # trailing σ of the histogram in the SAME pct-of-close units
        sigma_pct = state.sigma_hist / synth_close * 100.0
        return self._fired(cell, state.hist_pct, 0.0, sigma_pct)

    def _eval_vwap_stretch(self, cell: dict, bar_def: dict,
                           values: ScenarioValues,
                           synth_close: float) -> Optional[FiredSignal]:
        """The money-flow stretch band at the synthetic day: the close's
        σ-depth in the volume-weighted band (values.vwap_dev) against
        the cell's FIXED ±k (the k rides rule_params top level — the
        fixed_sigma convention)."""
        k = cell.get("k")
        if k is None:
            return None
        window = int(bar_def.get("window") or cell.get("window")
                     or sub_type_window(cell["signal_sub_type"]) or 0)
        if window < 2:
            return None
        value = values.vwap_dev(window, synth_close)
        if value is None:
            return None
        side = cell["action_label"]
        bar = float(k) if side == "sell" else -float(k)
        if not breaches(value, bar, side):
            return None
        # the depth unit is the band σ itself (the live tier's
        # vwap_stretch DEPTH_NORM_UNIT 1.0 — the same convention)
        return self._fired(cell, value, bar, 1.0)

    def _eval_mfi(self, cell: dict, bar_def: dict, values: ScenarioValues,
                  synth_close: float) -> Optional[FiredSignal]:
        """The mfi tail cells at the synthetic day: the recomputed
        MFI(window) against the per-code ADAPTIVE percentile tail over
        the REAL stored MFI history (the mov_rsi rolling_quantile
        construction). The fswing twins share the bar_def kind but
        trigger on swing patterns — the tail sub_type shape gates."""
        window = mfi_tail_window(cell["signal_sub_type"])
        if window is None:
            return None
        value = values.mfi(window, synth_close)
        if value is None:
            return None
        pct = int(bar_def["tail_pct"])
        side = cell["action_label"]
        bar = self.bars.mfi.get((window, pct, side))
        if bar is None:
            return None
        if not tail_breaches("mfi", value, bar, side):
            return None
        return self._fired(cell, value, bar, MFI_DEPTH_UNIT)


class RecentBreachScanner:
    """Was a fired cell's CANDIDATE mask true on the code's recent real
    days? — the episode K-absorb's input. For each of the last
    ``REENTRY_EXIT_DAYS`` traded rows before the synthetic day (the
    anchor is gap 1) a family's carved mask is rebuilt from the STORED
    real value of that day and the day's own shifted bars (the same
    quantile over the values strictly before it), so a band-walk in
    progress reads as the continuation it is. Every history is
    ``(dates, columns)``; positions resolve BY DATE, so a history whose
    row calendar differs from the close ladder's (an estimated bar, a
    no-turnover row) still lands on the right day."""

    def __init__(
        self,
        *,
        closes: Sequence,
        prices: Sequence,
        rsi: tuple,
        momentum: tuple,
        volatility: tuple,
        money_flow: tuple,
        trends: Sequence,
    ) -> None:
        self._dates = list(closes)
        self._prices = list(prices)
        self._hist = {
            "mov_rsi": rsi or ((), {}), "momentum": momentum or ((), {}),
            "volatility": volatility or ((), {}),
            "mfi": money_flow or ((), {}),
        }
        self._trends = sorted(trends)
        self._values = ScenarioValues(self._prices)
        self._bars_memo: dict = {}
        # the close ladder's last row — the synthetic day's predecessor
        self._anchor = self._dates[-1] if self._dates else None

    # the families whose episode window counts on their OWN history's
    # calendar (the engine's frame IS the family's rows — its row calendar
    # can differ from the close ladder's by an estimated bar)
    _HISTORY_WINDOWS: dict[str, str] = {
        "mov_rsi": "mov_rsi", "momentum": "momentum",
        "volatility": "volatility", "mfi": "mfi", "vwap": "mfi",
    }

    # -- the K window ------------------------------------------------------

    def _window_days(self, sig: FiredSignal) -> list:
        """The K rows before the synthetic day on the ENGINE's own
        calendar: the family's history rows at-or-before the anchor for
        the stored-axis families, the close ladder's for the rest."""
        hist = self._HISTORY_WINDOWS.get(sig.signal_type)
        if hist is not None and self._anchor is not None:
            dates = self._hist[hist][0]
            n = bisect.bisect_right(dates, self._anchor)
            return list(dates[max(0, n - REENTRY_EXIT_DAYS):n])
        n = len(self._dates)
        return self._dates[max(0, n - REENTRY_EXIT_DAYS):]

    def last_mask(self, sig: FiredSignal) -> Optional[Tuple[int, Optional[int]]]:
        """``(gap rows, trend that day)`` of the most recent real day
        inside the K window on which ``sig``'s candidate mask held —
        None when none did (the synthetic day is an episode FIRST day)."""
        window = self._window_days(sig)
        for offset in range(len(window)):
            day = window[-1 - offset]
            pos = bisect.bisect_left(self._dates, day)
            if pos >= len(self._dates) or self._dates[pos] != day:
                # a history row off the close ladder (an estimated bar the
                # ladder excludes): the stored-axis masks still read it;
                # only the close-derived direction gates cannot
                pos = -1
            if self.mask_on(sig, day, pos):
                return offset + 1, self._trend_on(day)
        return None

    def mask_on(self, sig: FiredSignal, day: date, idx: int) -> bool:
        """The fired cell's candidate mask on one real day. ``idx`` is the
        day's close-ladder position (the close-derived direction gates
        read it); -1 = the day is off the close ladder, where those gates
        read False."""
        family = sig.signal_type
        sub = sig.signal_sub_type
        side = sig.action
        if family == "mov_rsi":
            window = sig.window or sub_type_window(sub)
            if not window:
                return False
            return self._tail_mask("mov_rsi", f"rsi_{window}days", sig,
                                   day, buy_is_bottom=True,
                                   window=sig_cfg.RSI_BAR_WINDOW_DAYS,
                                   min_periods=sig_cfg.RSI_BAR_MIN_PERIODS)
        if family == "momentum":
            prefix = sub.rsplit("_", 1)[0]
            if prefix not in MOMENTUM_ANCHOR_ROWS:
                return False
            return self._tail_mask(
                "momentum", f"logret_{MOMENTUM_ANCHOR_AXES[prefix]}",
                sig, day, buy_is_bottom=True,
                window=sig_cfg.MOMENTUM_BAR_WINDOW_DAYS,
                min_periods=sig_cfg.MOMENTUM_BAR_MIN_PERIODS)
        if family == "volatility":
            prefix = sub.rsplit("_", 1)[0]
            if prefix not in ("hv20", "ewma"):
                return False
            gate = (self._fear(idx) if side == "buy"
                    else self._stretched(idx))
            if not gate:
                return False
            return self._tail_mask(
                "volatility", "hv_20" if prefix == "hv20" else "ewma_vol",
                sig, day, buy_is_bottom=False,
                window=sig_cfg.VOL_BAR_WINDOW_DAYS,
                min_periods=sig_cfg.VOL_BAR_MIN_PERIODS)
        if family == "mfi":
            window = sig.window or mfi_tail_window(sub)
            if not window:
                return False
            return self._tail_mask("mfi", f"mfi_{window}", sig, day,
                                   buy_is_bottom=True,
                                   window=sig_cfg.MFI_BAR_WINDOW_DAYS,
                                   min_periods=sig_cfg.MFI_BAR_MIN_PERIODS)
        if family == "bollinger":
            z = self._boll_z(idx, sub_type_window(sub))
            if z is None:
                return False
            ks = [k for k in sig_cfg.BOLL_KS
                  if breaches(z, -k if side == "buy" else k, side)]
            return bool(ks) and max(ks) == float(sig.k)
        if family == "ma_cross" and sig.bar_def.get("kind") == "gap_pct":
            window = sub_type_window(sub)
            if window not in MA_GAP_WINDOWS or side != "buy":
                return False
            gap = self._ma_gap(idx, window)
            return gap is not None and gap <= float(sig.bar_def["below"])
        if family == "vwap" and sig.bar_def.get("kind") == "vwap_stretch":
            return self._stored_mask("vwap", "vwap_20_dev", day,
                                     -float(sig.k) if side == "buy"
                                     else float(sig.k), side)
        return False        # macd is a cross event — its own K=5 absorb

    # -- the carved adaptive tails ---------------------------------------

    def _tail_mask(self, family: str, col: str, sig: FiredSignal,
                   day: date, *, buy_is_bottom: bool, window: int,
                   min_periods: int) -> bool:
        dates, columns = self._hist[family]
        series = columns.get(col)
        if not series:
            return False
        prior = bisect.bisect_left(dates, day)
        if prior >= len(dates) or dates[prior] != day:
            return False                 # the axis has no row that day
        value = series[prior]
        if value is None:
            return False
        memo_key = (family, col, prior)
        bars = self._bars_memo.get(memo_key)
        if bars is None:
            bars = tail_bars(series[:prior], CARVED_TAILS[family], window,
                             min_periods, buy_is_bottom)
            self._bars_memo[memo_key] = bars
        if not bars:
            return False
        side = sig.action
        breached = [
            pct for pct in CARVED_TAILS[family]
            if (pct, side) in bars
            and tail_breaches(family, value, bars[(pct, side)], side)
        ]
        pct = tail_pct_of(sig.signal_sub_type)
        return (pct is not None and bool(breached)
                and min(breached) == pct)

    def _stored_mask(self, family: str, col: str, day: date, bar: float,
                     side: str) -> bool:
        """A fixed-bar family's mask from its STORED value (the vwap
        band's dev)."""
        dates, columns = self._hist["mfi"]     # the money-flow table
        series = columns.get(col)
        if not series:
            return False
        pos = bisect.bisect_left(dates, day)
        if pos >= len(dates) or dates[pos] != day or series[pos] is None:
            return False
        return breaches(series[pos], bar, side)

    # -- the close-derived readings of a real day ------------------------

    def _boll_z(self, idx: int, window: Optional[int]) -> Optional[float]:
        if not window or idx + 1 < window:
            return None
        return self._values.boll_z_on(idx, window)

    def _ma_gap(self, idx: int, window: int) -> Optional[float]:
        if idx + 1 < window:
            return None
        return self._values.ma_gap_on(idx, window)

    def _fear(self, idx: int) -> bool:
        """The vol spike's fear leg on a real day: the close below its
        5-rows-ago close."""
        return idx >= VOL_SPIKE_LEG_WINDOW and self._prices[idx] < \
            self._prices[idx - VOL_SPIKE_LEG_WINDOW]

    def _stretched(self, idx: int) -> bool:
        """The vol crush's stretch leg on a real day: within FRAC of the
        prior 60-row high (the window shifted 1 — never including the
        day)."""
        if idx < VOL_CRUSH_HIGH_WINDOW:
            return False
        prior_high = max(self._prices[idx - VOL_CRUSH_HIGH_WINDOW:idx])
        return self._prices[idx] >= prior_high * VOL_CRUSH_HIGH_FRAC

    def _trend_on(self, day: date) -> Optional[int]:
        """The latest trend_days classification at-or-before ``day``."""
        dates = [d for d, _ in self._trends]
        pos = bisect.bisect_right(dates, day)
        return self._trends[pos - 1][1] if pos else None


class EpisodeGate:
    """The episode FIRST-DAY gate on the synthetic day's carved breaches
    (the shared K-absorb — ``analysis.trends.episodes.EpisodeDetector``):
    a candidate whose carved mask held within the previous
    ``REENTRY_EXIT_DAYS`` traded rows is a CONTINUATION of an episode
    whose first day already fired — no new event. A trend-aware family's
    re-entry two or more rows later in a different trend is fresh
    (tomorrow's trend is approximated by the anchor's own — the
    evaluator's day context)."""

    def __init__(self, scanner: RecentBreachScanner,
                 synth_trend: Optional[int]) -> None:
        self._scanner = scanner
        self._synth_trend = synth_trend

    def first_days(self, fired: Sequence) -> list:
        out: list = []
        for sig in fired:
            last = self._scanner.last_mask(sig)
            if last is None:
                out.append(sig)
                continue
            gap, trend = last
            if (sig.signal_type in TREND_AWARE_FAMILIES and gap >= 2
                    and trend is not None
                    and self._synth_trend is not None
                    and trend != self._synth_trend):
                out.append(sig)
        return out


class OwnHistoryRanker:
    """Sizes a synthetic event the way the strategy's INPUT stage sizes
    a real one (``_kernel.normalize.SignalNormalizer``): the own-history
    weak-precedence percentile rank of its recorded confidence among the
    SAME family's earlier SAME-side events on the code — ``(1 + #earlier
    ≤ it) / (1 + #earlier)`` in (0, 1] — mapped onto the band
    ``100 · (floor + (1 − floor) · rank)``. The stage off, or a family
    without evidence, replays flat 100.

    Each pool is bounded to the 5y lookback cap of the anchor
    (``MAX_LOOKBACK.days``; 2026-12-15 — the pool was the code's whole
    event history before): pool entries are ``(dates, confidences)``
    pairs (the confidences ascending, the dates aligned) and an anchor
    date drops the events older than the cap before any ranking."""

    def __init__(self, normalize: NormalizeCfg,
                 pools: Mapping, anchor: Optional[date] = None) -> None:
        self._cfg = normalize
        self._pools: dict = {}
        oldest = (anchor - timedelta(days=MAX_LOOKBACK.days)
                  if anchor is not None else None)
        for key, pool in (pools or {}).items():
            if isinstance(pool, tuple) and len(pool) == 2:
                dates, confs = pool
                if oldest is not None:
                    pairs = [(d, c) for d, c in zip(dates, confs)
                             if d >= oldest]
                    confs = sorted(c for _, c in pairs)
                else:
                    confs = sorted(confs)
                self._pools[key] = confs
            else:                       # legacy plain confidence list
                self._pools[key] = sorted(pool)

    def magnitude(self, family: str, action: str, confidence_bp: int,
                  ) -> Tuple[float, Optional[float]]:
        """``(magnitude, rank)`` — rank None under the flat replay or a
        band with no width."""
        if not self._cfg.enabled:
            return 100.0, None
        pool = self._pools.get((family, action)) or ()
        if pool:
            at_or_below = bisect.bisect_right(pool, confidence_bp)
            rank = (1.0 + at_or_below) / (1.0 + len(pool))
        else:
            rank = 1.0              # the code's first event of its side
        floor = float(self._cfg.floor)
        magnitude = 100.0 * (floor + (1.0 - floor) * rank)
        return magnitude, (rank if floor < 1.0 else None)


def pick_events(first_days: Sequence,
                 ranker: OwnHistoryRanker) -> dict:
    """The picked-up FAMILY EVENTS of the synthetic day: per family the
    lowest ``signal_sub_type`` code among its first-day breaches (the
    strategy fetch's DISTINCT ON), sized by the ranker."""
    by_family: dict = {}
    for sig in first_days:
        low = by_family.get(sig.signal_type)
        code = SIGNAL_SUB_TYPE_CODE.get(sig.signal_sub_type)
        if low is None or (code is not None
                           and (low[0] is None or code < low[0])):
            by_family[sig.signal_type] = (code, sig)
    out: dict = {}
    for family, (_code, sig) in by_family.items():
        magnitude, rank = ranker.magnitude(
            family, sig.action, sig.confidence_bp)
        out[family] = FamilyEvent(
            family=family,
            signal_sub_type=sig.signal_sub_type,
            action=sig.action,
            confidence_bp=sig.confidence_bp,
            signal_value=sig.signal_value,
            signal_threshold=sig.signal_threshold,
            signal_excess_pct=sig.signal_excess_pct,
            magnitude=magnitude,
            norm_rank=rank,
            trend_state=sig.trend_state,
            regime_state=sig.regime_state,
        )
    return out


__all__ = [
    "CARVED_TAILS", "CONFIDENCE_CAP_BP", "EpisodeGate", "FamilyEvent",
    "FiredSignal", "ForecastCellEvaluator", "MA_GAP_WINDOWS",
    "MOMENTUM_ANCHOR_AXES", "MOMENTUM_ANCHOR_ROWS", "MOMENTUM_ROWS_AXIS",
    "OwnHistoryRanker",
    "RecentBreachScanner", "ScenarioBars", "breaches", "linear_quantile",
    "mfi_tail_window", "pick_events", "sub_type_window", "tail_bars",
    "tail_breaches", "tail_pct_of", "trailing_sigma",
]
