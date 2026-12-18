"""The SCENARIO DECISION — the singleton strategy's own blend and
execution gate applied to one synthetic next-day bar
(strategy.forecast_next_day.decision).

THE SIGNAL IS THE STRATEGY'S OWN (2026-12-14, user-directed "refactor so
that the signal is actual from strategy singleton, i.e., strategy
singleton daily incremental run will also test the diff 6 std scenarios
as assumed next day, and record the result to forecast"). A σ scenario
is decided exactly the way the nightly run would decide its bar — there
is no second reading of the rule cells here:

  1. THE BLEND — the code's REAL blended frame (the collector's own
     ``apply_signals`` output: every family's normalized signal
     ``algo_conf_<family>`` on every real bar, the continuous dims' rank
     columns) with ONE synthetic row appended carrying each family's
     synthetic-day signal (the picked-up events of the scenario day;
     0 for a family that fires nothing), plus ONE DUMMY ROW after it.
     The dummy row makes the synthetic bar an ordinary tradable bar: the
     engine and the position kernel's book walk reserve each code's LAST
     bar (the provisional final liquidation), so without it a last
     synthetic row could never be read as a decision. The frame then
     runs through the REAL ``KernelPipeline.blend`` with the code's
     resolved kernel — the gate, the day-potential history (it reads the
     REAL lagged signals at t-1..t-5), the amplify / nullify decision and
     the continuous scalers — and the engine's own dust filter
     (``tune_signals``). The synthetic row's ``signal_confidence`` IS
     the strategy's verdict under that scenario.

  2. THE BOOK — :class:`EngineBook` mirrors the engine's position book
     (``strategy._trading.engine.backtest_single_code``) rule for rule
     over the real bars' confidences, EXCLUDING the anchor bar — in the
     real run it is the reserved last bar, its signal still pending —
     then applies that pending signal (tomorrow's re-run re-decides it)
     and reads the synthetic bar the way the engine would: a BUY always
     fills, a SELL only into a non-empty book held
     ``min_holding_period`` bars past the last BUY, never as dust.

  3. THE EVIDENCE — the collector's own reason builder writes the
     ``__MIX__`` payload of the synthetic bar (each family's gate share
     and signal, the kernel state / scores / day potentials / continuous
     tilts) — the same text the trade_decision rows carry, so the UI's
     one decision-evidence renderer serves both.

Only the tail of the real frame rides the blend (the history reads five
lag rows) unless the position kernel is live: its book is a sequential
state, so a live position dim re-blends the code's WHOLE frame (the
state entering the synthetic bar is then the state the real blend
reached).

cudf note (cudf-dtypes): the per-scenario frame materializes ONCE
through the REAL DataFrame ctor from host arrays unwrapped once via
``host_array`` (the sanctioned per-group host boundary — the collector's
own ``rows_to_df`` convention); the kernel pipeline is itself a
whole-frame host numpy core, so nothing here crosses a GPU boundary.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Callable, Mapping, Optional, Sequence

import numpy as np
import pandas as pd
from pydantic import BaseModel

from _common.df_utils import host_array, safe_columns

from strategy.factors_and_algos._algo.tuning import (
    SIGNAL_CONFIDENCE_THRESHOLD,
    tune_signals,
)
from analysis.analysis_signals.compounding.config import MIN_FAMILIES
from strategy.factors_and_algos._kernel.config import KernelParams
from strategy.factors_and_algos._kernel.data_definitions import (
    HISTORY_LAGS,
    RANK_COL_PREFIX,
    SEARCHED_HISTORY_DESCRIPTORS,
    STATE_GATE,
    STATE_INACTIVE,
    TODAY_ONLY_FAMILIES,
)
from strategy.factors_and_algos._kernel.gate_dims import (
    cofire_values,
    dim_share_col,
    is_detection_family,
    is_gate_family,
    parse_gate_dim,
    rule_dim_of_column,
)
from strategy.factors_and_algos._kernel.pipeline import KernelPipeline
from strategy.factors_and_algos._kernel.position import PositionTrack
from strategy.factors_and_algos._kernel.sources import CONTINUOUS_DIMS, POSITION_DIM
from strategy.singleton_trading import STRATEGY_PARAMS

#: Real rows a tail-limited blend carries: the anchor, the history's lag
#: rows (``max(HISTORY_LAGS)`` read from the synthetic bar) and margin.
TAIL_ROWS: int = 2 + max(HISTORY_LAGS)

#: The per-family signal / confidence / gate-share columns of the
#: collector's blended frame (``_blend_signals`` renames ``sig_<f>``
#: to ``algo_conf_<f>``; the kernel pipeline writes ``algo_w_<f>``).
SIG_PREFIX: str = "sig_"
CONF_PREFIX: str = "algo_conf_"
WEIGHT_PREFIX: str = "algo_w_"

#: The engine's dust SELL skip (``qty_sold < 0.01`` in the engine loop —
#: the position kernel's book keeps the same rule).
_DUST_QTY: float = 0.01

#: The frame columns the blend and the engine's tradability read.
_OHLC_COLS: tuple = ("high_price", "low_price", "close_price")


def host_frame(columns: Mapping[str, np.ndarray]) -> pd.DataFrame:
    """A REAL-pandas frame built from host arrays (the ``rows_to_df``
    convention): under cudf.pandas the proxied ctor hands small frames to
    CPU pandas anyway, and a real frame keeps the kernel pipeline's
    column unwraps on the host fast path."""
    ctor = getattr(pd.DataFrame, "_fsproxy_slow", None)
    if ctor is None:
        return pd.DataFrame(dict(columns))
    return ctor(dict(columns))


class EngineBook:
    """The engine's position book, rule for rule
    (``strategy/_trading/engine.py`` ``backtest_single_code``): long
    only, BUY ``qty = confidence`` (one lot = one full-confidence BUY =
    100 units), SELL ``(confidence / 100) × the book`` — gated by
    ``min_holding_period`` bars since the last BUY, only into a
    non-empty book, never as dust (under 0.01 units).

    The position dim's own walk (``_kernel.position``) keeps a
    REFERENCE book — the un-scaled walk, the level it reads since
    2026-12-15; this is the ENGINE's book instead: the real run's tuned
    confidences replayed, the state the engine holds ENTERING a bar is
    what decides whether that bar's SELL can execute."""

    __slots__ = ("lots", "last_buy_idx")

    lots: float
    last_buy_idx: Optional[int]

    def __init__(self, lots: float = 0.0,
                 last_buy_idx: Optional[int] = None) -> None:
        self.lots = float(lots)
        self.last_buy_idx = last_buy_idx

    @classmethod
    def replay(cls, confidence: np.ndarray, tradable: np.ndarray,
               min_holding_period: int) -> "EngineBook":
        """The book after the real bars' (already dust-tuned)
        confidences — only the bars the engine would trade (a valid
        OHLC and not the code's reserved last bar: the caller passes
        ``PositionTrack.tradable_mask``)."""
        book = cls()
        min_hp = int(min_holding_period)
        for i in np.flatnonzero(tradable).tolist():
            book.step(float(confidence[i]), int(i), min_hp)
        return book

    def copy(self) -> "EngineBook":
        return EngineBook(self.lots, self.last_buy_idx)

    def can_sell(self, idx: int, confidence: float,
                 min_holding_period: int) -> bool:
        """The engine's SELL gate at bar ``idx`` for a SELL signal of
        magnitude ``confidence``."""
        if self.last_buy_idx is None or self.lots <= 0.0:
            return False
        if idx - self.last_buy_idx < int(min_holding_period):
            return False
        # ``qty_sold = (confidence / 100) × total_qty`` with the engine's
        # ``total_qty`` in confidence units (= 100 × lots) — so the
        # engine's ``qty_sold < 0.01`` is ``confidence × lots`` here, the
        # position kernel's own ``mag * lots`` rule.
        return confidence * self.lots >= _DUST_QTY

    def step(self, confidence: float, idx: int,
             min_holding_period: int) -> Optional[str]:
        """Apply one bar's signal the way the engine would and return the
        side it traded (``'buy'`` / ``'sell'``), None when the bar does
        not trade (no signal, NaN, or a gated SELL)."""
        conf = float(confidence)
        if conf != conf:                       # NaN never trades
            return None
        if conf > 0.0:
            self.lots += conf / 100.0
            self.last_buy_idx = int(idx)
            return "buy"
        if conf < 0.0 and self.can_sell(idx, -conf, min_holding_period):
            self.lots -= (-conf / 100.0) * self.lots
            if self.lots < 0.0:
                self.lots = 0.0
            return "sell"
        return None


class ScenarioDecision(BaseModel):
    """What the singleton strategy decides on one synthetic next-day bar."""

    #: the consolidated action — 'buy' / 'sell' / None (the gate stayed
    #: under the dust threshold, or the families netted out)
    action: Optional[str]
    #: the strategy's consolidated |signal_confidence| (0 = no action)
    confidence: float
    #: the blend's decision state at the synthetic bar (the
    #: ``_kernel.data_definitions`` STATE_* codes: 0 inactive / 1 gate /
    #: 2 amplify / 3 nullify)
    kernel_state: int
    #: the kernel's raw gate / day-potential history scores
    gate_score: float
    hist_score: float
    #: the factor the continuous kernels applied (|conf| / |base|);
    #: None when the continuous stage did not run
    kernel_scale: Optional[float] = None
    #: the engine's book entering the synthetic day (after the anchor
    #: bar's own pending decision)
    position_open: bool
    #: the engine's execution reading (a BUY always fills; a SELL only
    #: through the holding gate into a non-empty book)
    would_execute: bool
    signal_value: float
    #: the collector's own ``__MIX__`` reason text of the synthetic bar
    signal_reason: str
    #: every gate DIM's share at the synthetic bar — the families plus
    #: the dim keys the kernel names (the individual custom rules
    #: ``custom:<sub_type>``, the co-fire dims ``compounding:<family>``;
    #: 2026-12-15 the gate blends DIMS)
    gate_shares: dict[str, float]
    #: THE TRIGGER READINGS of the synthetic bar (the Model-config-trigger
    #: UI's data): the history kernel's lag-day readings — per descriptor,
    #: per lag day, the buy / sell reading the ``kernel_pot_*`` evidence
    #: columns carry (empty when the history is off — it read nothing)
    history_readings: dict = {}
    #: the continuous dims' reference readings — the analysis valuation /
    #: risk curves' as-of own-history rank the synthetic bar carries
    #: forward (the ``kernel_rank_*`` columns; dotted dim names). Empty
    #: when the fetch carried no rank for the dim
    dim_readings: dict = {}
    #: the position level entering the synthetic bar — the SIMPLIFIED
    #: walk: since the last sell (a full exit, the book resets to zero)
    #: the buys accumulated on the 100 base (one full-confidence BUY =
    #: 100 units; the engine's lot convention). Not the kernel's own
    #: reference book — the trigger display's reading
    position_level: float = 0.0


class ScenarioDecisionBlender:
    """One code's scenario decider: built once from the code's REAL
    blended frame (one code, sorted by date) + the kernel its run
    resolved, it decides each σ scenario by appending the synthetic bar
    and re-running the strategy's blend.

    ``families`` is the frame's gate families in the collector's
    selection order (the families whose ``algo_conf_<family>`` column
    the blend wrote); ``reason_fn`` is the collector's own
    ``build_signal_reason`` (it reads the run's params for the kernel
    weights)."""

    def __init__(
        self,
        code_frame: pd.DataFrame,
        families: Sequence[str],
        params: Mapping[str, Any],
        kernel: KernelParams,
        *,
        reason_fn: Callable,
    ) -> None:
        self._params = dict(params)
        self._kernel = kernel
        self._reason_fn = reason_fn
        self._families = list(families)
        self.n = len(code_frame)
        self._threshold = float(
            params.get("conf_threshold", SIGNAL_CONFIDENCE_THRESHOLD)
            or SIGNAL_CONFIDENCE_THRESHOLD
        )
        self._min_hp = int(
            params.get("min_holding_period")
            or STRATEGY_PARAMS["min_holding_period"]
        )
        columns = safe_columns(code_frame)

        # Which real rows ride every blend: the whole frame when the
        # position kernel is live (a sequential book), the tail else.
        position_live = kernel.enabled and kernel.dim_weight(POSITION_DIM) > 0.0
        tail = (
            code_frame if position_live
            else code_frame.iloc[max(0, self.n - TAIL_ROWS):]
        )
        self._code = str(host_array(tail["code"])[-1])
        dates = np.asarray(host_array(tail["date"]), dtype="datetime64[us]")
        self._dates = dates
        self._ohlc: dict[str, np.ndarray] = {}
        for col in _OHLC_COLS:
            arr = (
                np.asarray(host_array(tail[col]), dtype=np.float64)
                if col in columns
                else np.full(len(tail), np.nan, dtype=np.float64)
            )
            self._ohlc[col] = arr
        self._real_sig: dict[str, np.ndarray] = {}
        for fam in self._families:
            col = f"{CONF_PREFIX}{fam}"
            raw = np.asarray(host_array(tail[col]), dtype=np.float64)
            self._real_sig[fam] = np.where(np.isnan(raw), 0.0, raw)
        # The gate's DIM columns the real frame carries (the custom
        # rules' per-side dims ``sig_custom_<sub>_<side>`` — the SHARED
        # grammar ``rule_dim_of_column`` — and the co-fire dims
        # ``sig_compounding_<family>``; the collector derives them when
        # the run's kernel is on): each dim key's real-row signal array.
        # The synthetic row's values ride ``rule_signals`` (the rules)
        # and the co-fire derivation over the synthetic day's family
        # signals (:meth:`decide`).
        self._dim_cols: dict[str, str] = {}
        for col in sorted(columns):
            dim = rule_dim_of_column(col)
            if dim is not None:
                self._dim_cols[dim.key] = col
            elif col.startswith("sig_compounding_"):
                self._dim_cols[
                    f"compounding:{col[len('sig_compounding_'):]}"] = col
        self._real_dim: dict[str, np.ndarray] = {}
        for key, col in self._dim_cols.items():
            raw = np.asarray(host_array(tail[col]), dtype=np.float64)
            self._real_dim[key] = np.where(np.isnan(raw), 0.0, raw)
        # The continuous dims' rank columns — the synthetic bar carries
        # the anchor's last published reading forward (tomorrow's curve
        # rank is unknowable at the anchor; the as-of join convention).
        rank_cols = sorted(c for c in columns if c.startswith(RANK_COL_PREFIX))
        self._rank_anchor: dict[str, float] = {}
        for col in rank_cols:
            self._rank_anchor[col] = float(
                np.asarray(host_array(tail[col]), dtype=np.float64)[-1]
            )
        # The rank columns' registry names (the columns carry the dots as
        # underscores) — the dim readings stamp under their dotted names.
        self._rank_names: dict[str, str] = {
            spec.rank_col: spec.name
            for spec in CONTINUOUS_DIMS if spec.rank_col
        }

        # The engine's book entering the ANCHOR bar: the real bars before
        # it, dust-tuned exactly as the engine sees them.
        full_sig = np.asarray(
            host_array(code_frame["signal_confidence"]), dtype=np.float64,
        )
        tuned = host_frame({
            "signal_confidence": full_sig.copy(),
            "signal_value": np.zeros(self.n, dtype=np.float64),
        })
        tune_signals(tuned, threshold=self._threshold)
        tuned_sig = np.asarray(
            host_array(tuned["signal_confidence"]), dtype=np.float64,
        )
        self._book0 = EngineBook.replay(
            tuned_sig, PositionTrack.tradable_mask(code_frame),
            self._min_hp,
        )
        anchor_ok = True
        for col in _OHLC_COLS:
            v = self._ohlc[col][-1]
            if not (v == v and v > 0.0):
                anchor_ok = False
        self._anchor_tradable = anchor_ok
        # The SIMPLIFIED position level entering the synthetic bar (the
        # trigger display's reading — not the engine's book, not the
        # kernel's reference walk): since the last sell — a sell is a
        # full exit, the book resets to zero — the buys accumulated on
        # the 100 base (one full-confidence BUY = 100 units, the engine's
        # lot convention). Only the bars the engine would trade step it
        # (the tradable mask excludes the reserved last bar), then the
        # anchor bar's own pending signal (the strategy re-decides it
        # before the new bar).
        tradable = PositionTrack.tradable_mask(code_frame)
        level = 0.0
        for i in np.flatnonzero(tradable).tolist():
            v = float(tuned_sig[i])
            if v != v:
                continue
            if v > 0.0:
                level += v
            elif v < 0.0:
                level = 0.0
        if self._anchor_tradable:
            v = float(tuned_sig[-1])
            if v > 0.0:
                level += v
            elif v < 0.0:
                level = 0.0
        self._position_level = round(level, 2)

    # ------------------------------------------------------------------
    def _tail_rows(self) -> int:
        return len(self._dates)

    def decide(
        self, synth_date: date, synth_close: float,
        signals: Mapping[str, float],
        rule_signals: Optional[Mapping[str, float]] = None,
    ) -> ScenarioDecision:
        """The strategy's decision on the synthetic bar ``synth_date``
        closing at ``synth_close``: ``signals`` maps a family to its
        synthetic-day signal (signed: BUY positive, SELL negative); a
        family absent from it fires nothing that day.
        ``rule_signals`` maps a gate DIM key (the individual custom
        rules ``custom:<sub_type>``) to its synthetic-day signal — the
        rules' own fires beside the netted family's. The CO-FIRE dims
        (``compounding:<family>``) are derived here from the synthetic
        day's family signals, the same rule the collector's blend
        applies: the family's signal where ``MIN_FAMILIES`` partners
        fire the same side, else 0."""
        n_tail = self._tail_rows()
        code = self._code
        two = np.array([synth_close, synth_close], dtype=np.float64)
        data: dict[str, np.ndarray] = {
            "code": self._code_column(n_tail),
            "date": np.concatenate([
                self._dates,
                np.array([
                    np.datetime64(synth_date, "us"),
                    np.datetime64(synth_date + timedelta(days=1), "us"),
                ], dtype="datetime64[us]"),
            ]),
        }
        for col, arr in self._ohlc.items():
            data[col] = np.concatenate([arr, two])
        for fam in self._families:
            value = float(signals.get(fam, 0.0))
            data[f"{SIG_PREFIX}{fam}"] = np.concatenate([
                self._real_sig[fam],
                np.array([value, 0.0], dtype=np.float64),
            ])
        # The gate's dim columns — the real rows' stored arrays, the
        # synthetic row's own dim values (the rules', the derived
        # co-fires), the dummy row 0.
        dim_values: dict[str, float] = {
            key: float(value)
            for key, value in (rule_signals or {}).items()}
        partners = [f for f in self._families if is_detection_family(f)]
        bearers = [f for f in partners if f not in TODAY_ONLY_FAMILIES]
        if len(partners) >= 2 and bearers:
            partner_signals = {
                f: float(signals.get(f, 0.0)) for f in partners}
            for fam, value in cofire_values(
                    {f: partner_signals[f] for f in bearers},
                    partner_signals, MIN_FAMILIES).items():
                dim_values[f"compounding:{fam}"] = value
        for key, col in self._dim_cols.items():
            data[col] = np.concatenate([
                self._real_dim[key],
                np.array([dim_values.get(key, 0.0), 0.0], dtype=np.float64),
            ])
        for col, value in self._rank_anchor.items():
            data[col] = np.concatenate([
                np.full(n_tail, value, dtype=np.float64),
                np.array([value, value], dtype=np.float64),
            ])
        frame = host_frame(data)
        at = n_tail                              # the synthetic row
        if self._kernel.enabled and self._families:
            frame = KernelPipeline(self._kernel).blend(
                frame, self._families,
                conf_threshold=self._threshold,
                min_holding_period=self._min_hp,
            )
        else:
            frame = self._equal_weight_blend(frame)
        tune_signals(frame, threshold=self._threshold)

        def read(col: str) -> float:
            return float(np.asarray(
                host_array(frame[col]), dtype=np.float64,
            )[at])

        conf = read("signal_confidence")
        if conf != conf:
            conf = 0.0
        book = self._book0.copy()
        # The anchor bar's own pending signal: the real run reserved its
        # last bar, tomorrow's re-run re-decides it before the new bar.
        if self._anchor_tradable:
            book.step(read_tail_conf(frame, n_tail - 1), self.n - 1,
                      self._min_hp)
        position_open = book.lots > 0.0
        if conf > 0.0:
            action, would_execute = "buy", True
        elif conf < 0.0:
            action = "sell"
            would_execute = book.can_sell(self.n, -conf, self._min_hp)
        else:
            action, would_execute = None, False

        if self._kernel.enabled and self._families:
            state = int(read("kernel_state"))
            gate = read("kernel_gate")
            hist = read("kernel_hist")
            scale = (read("kernel_scale")
                     if "kernel_scale" in safe_columns(frame) else None)
            # The family dims' shares — a RULE_DIM_FAMILIES member
            # (custom since "remove custom (netted)") carries none — then
            # the gate's named DIM keys beside them: the blend wrote each
            # resolved dim's share column (a dim whose column the frame
            # dropped carries none; it is out of the gate).
            shares = {
                fam: read(f"{WEIGHT_PREFIX}{fam}")
                for fam in self._families if is_gate_family(fam)
            }
            for key in sorted(self._kernel.gate):
                if ":" not in key:
                    continue
                dim = parse_gate_dim(key)
                if dim is None:
                    continue
                share_col = dim_share_col(dim)
                if share_col in safe_columns(frame):
                    shares[key] = read(share_col)
        else:
            state = STATE_GATE if conf != 0.0 else STATE_INACTIVE
            gate, hist, scale = conf, 0.0, None
            share = (1.0 / len(self._families)) if self._families else 0.0
            shares = {fam: share for fam in self._families}

        # THE TRIGGER READINGS — the Model-config-trigger UI's data beside
        # the weights: the history kernel's lag-day readings on the FULL
        # grid (every searched descriptor × lag day, explicit 0.0 where
        # nothing fired — the blend stamps the grid since 2026-12-15; a
        # history that is off read nothing, still explicit zeros), the
        # continuous dims' reference ranks (the analysis valuation / risk
        # curves' as-of own-history rank the synthetic bar carries
        # forward — every registry dim of the scope, the collector's
        # import hook) and the simplified position level (the init's
        # walk).
        history_readings: dict = {
            desc: {str(lag): {"buy": 0.0, "sell": 0.0}
                   for lag in HISTORY_LAGS}
            for desc in SEARCHED_HISTORY_DESCRIPTORS}
        dim_readings: dict = {}
        for col in safe_columns(frame):
            if col.startswith("kernel_pot_"):
                desc, side, lag = _parse_pot_col(col)
                value = read(col)
                day = (history_readings.setdefault(desc, {})
                       .setdefault(str(lag), {}))
                day[side] = round(value, 2) if value == value else 0.0
            elif col.startswith(RANK_COL_PREFIX):
                v = read(col)
                name = self._rank_names.get(col)
                if name is not None and v == v:
                    dim_readings[name] = round(float(v), 4)

        row = {
            col: (np.asarray(host_array(frame[col]))[at])
            for col in safe_columns(frame)
        }
        # The collector's own post-blend rename: ``build_signal_reason``
        # reads each family's signal as ``algo_conf_<family>`` (the blend
        # consumed it as ``sig_<family>``).
        for fam in self._families:
            row[f"{CONF_PREFIX}{fam}"] = row[f"{SIG_PREFIX}{fam}"]
        side = "BUY" if conf > 0.0 else ("SELL" if conf < 0.0 else "NONE")
        return ScenarioDecision(
            action=action,
            confidence=round(abs(conf), 4),
            kernel_state=state,
            gate_score=_finite(gate),
            hist_score=_finite(hist),
            kernel_scale=(None if scale is None else _finite(scale)),
            position_open=position_open,
            would_execute=bool(would_execute),
            signal_value=_finite(read("signal_value")),
            signal_reason=self._reason_fn(
                row, side, self._params, abs(conf)),
            gate_shares={k: _finite(v) for k, v in shares.items()},
            history_readings=history_readings,
            dim_readings=dim_readings,
            position_level=self._position_level,
        )

    # ------------------------------------------------------------------
    def _code_column(self, n_tail: int) -> np.ndarray:
        arr = np.empty(n_tail + 2, dtype=object)
        arr[:n_tail] = self._code
        arr[n_tail:] = self._code
        return arr

    def _equal_weight_blend(self, frame: pd.DataFrame) -> pd.DataFrame:
        """The collector's kernel-disabled fallback verbatim
        (``AlgoSignalCollector._blend_signals``): the plain equal-weight
        average of the families' signals, clipped to ±100 — no gate
        share columns, no kernel evidence."""
        blended = np.zeros(len(frame), dtype=np.float64)
        weight = (1.0 / len(self._families)) if self._families else 0.0
        for fam in self._families:
            raw = np.asarray(
                host_array(frame[f"{SIG_PREFIX}{fam}"]), dtype=np.float64,
            )
            blended = blended + weight * np.where(np.isnan(raw), 0.0, raw)
        blended = np.clip(blended, -100.0, 100.0)
        frame["signal_confidence"] = blended
        frame["signal_value"] = np.abs(blended)
        return frame


def read_tail_conf(frame: pd.DataFrame, idx: int) -> float:
    """One frame row's (already dust-tuned) confidence as a float — NaN
    reads 0 (the engine's ``float(sig or 0)``)."""
    value = float(np.asarray(
        host_array(frame["signal_confidence"]), dtype=np.float64,
    )[idx])
    return value if value == value else 0.0


def _finite(value: float) -> float:
    return float(value) if value == value else 0.0


def _parse_pot_col(col: str) -> tuple[str, str, int]:
    """A ``kernel_pot_*`` evidence column's (descriptor, side, lag) — the
    ``total`` descriptor keeps the bare ``kernel_pot_<side>_<lag>`` name
    a run has always carried; another descriptor names itself
    (``kernel_pot_<desc>_<side>_<lag>``)."""
    parts = col[len("kernel_pot_"):].split("_")
    lag = int(parts[-1])
    side = parts[-2]
    desc = "_".join(parts[:-2]) if len(parts) > 2 else "total"
    return desc, side, lag
