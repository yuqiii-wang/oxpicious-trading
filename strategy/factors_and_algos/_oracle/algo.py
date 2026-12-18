"""The ORACLE MODE's signal algo — the ADAPTER between the Singleton's
algo contract and the oracle's isolated modules.

THE ORACLE'S ISOLATED MODULE SET (2026-12-14, user-directed: "the
oracle signal training model config in strategy singleton is totally
diff ... need to explicitly isolate the signals and model config and
training optimization in implementation as diff module to ensure no
intervention"). Three modules own the three concerns; this file owns
NONE of them — it only satisfies :class:`AlgoBase` by delegating:

    ``signals.py``   [1] THE SIGNALS — :class:`OracleSignalSource`:
                     the pickup of ``analysis.oracle_signals`` (fetch,
                     the event sides, the swing evidence)
    ``config.py``    [2] THE MODEL CONFIG — :class:`OracleModelConfig`:
                     how a pivot becomes the replayed confidence — the
                     COMPOUNDING SWING ACCOUNT (all-in at a run's
                     lowest-priced BUY pivot, all-out at its sell pivot,
                     the net-negative swings not taken; 2026-12-15,
                     user-directed) or the former fixed-lot grade curve
    ``train/``       [3] THE TRAINING OPTIMIZATION —
                     ``python -m strategy.factors_and_algos._oracle.train``:
                     the exhaustive search over the model config

ISOLATION (the defining property of this package): the oracle mode
lives HERE and only here. It does NOT subclass
:class:`AnalysisSignalAlgoBase` (that contract's source is
``analysis_signals.history_signals``), does NOT import the kernel
machinery (``_kernel`` — the convolution kernels, the signal
normalization, the kernel trainer) and is never blended: any
multi-name selection carrying the oracle is rejected at parse, and the
kernel trainer rejects it outright. It carries NO reject / no-action
mirrors (the oracle tier has no such tiers). The ONLY edits outside
this package are the registry entry (``_algo/registry.py`` — the
designed extension seam), the replay-fidelity flags every algo may
declare on :class:`AlgoBase` (``DUST_FILTER`` / ``TUNES_EXEC_DELAYS`` /
``TUNES_MIN_HOLDING`` / ``FT_CONFIDENCE_COLUMN``) and the UI mode
toggle.

HINDSIGHT DISCLOSURE (kept honest in every reason string): the
oracle's pivots are PERFECT-FORESIGHT labels — a pivot is only
knowable ``window_days`` (5) bars after it forms, and its grade + the
swing target (the next opposite pivot) are knowable even later. The
oracle MODE therefore replays an upper-bound reference strategy, not a
tradable one; it exists to measure what the ideal local-extreme
timing is worth. The compounding account leans on that foresight twice
more, and says so: it waits in cash for a run's lowest-priced BUY
pivot, and it sits out the swings that lose after the fills.

WHAT THE ADAPTER DOES: signals are PICKED UP, never recomputed — a
local min takes a BUY, a local max a SELL, each at the pivot's own
date; the model config maps them onto the engine's confidence
(``config.py``). One mapping emits TWO confidence columns, because
the engine sizes a BUY BY its confidence and the account's BUY
confidence is a quantity:

    ``signal_confidence``          the ENGINE's — what it sizes from.
                                   A signal family's is a lot count in
                                   [0, 100]; the account's BUY is the
                                   all-in quantity (it exceeds 100 as
                                   the account grows), its SELL -100.
    ``oracle_model_confidence``   the MODEL's own signed 0-100
                                   confidence on the same rows — what
                                   the reason string quotes and the FT
                                   annotation reads
                                   (``FT_CONFIDENCE_COLUMN``): all-in
                                   / all-out = 100, a dropped swing
                                   = no row.

FULL-FIDELITY REPLAY (grammar v6, 2026-11-20, user-directed "should
load exact the same signals from analysis oracle"): the replay
consumes EVERY graded pivot AT THE PIVOT'S OWN DATE — the generic dust
filter (``conf_threshold`` / tune_signals), the exec-date delays
(``buy_exec_delay`` / ``sell_exec_delay``) and the SELL holding gate
(``min_holding_period``, pinned 1) are structurally OFF (the flags
below, honored by the FT stress pass). What may still not reach the
engine: a pivot the MODEL sizes to nothing (a run's non-entry BUY
pivots, every pivot of a dropped swing) and sells while the book is
flat — the model's own taking, disclosed in the reason text.
"""
from __future__ import annotations

import pandas as pd

from strategy.factors_and_algos._algo.base import AlgoBase
from strategy.factors_and_algos._oracle.config import (
    MODEL_CONFIDENCE_COLUMN,
    ORACLE_PARAM_SPACE,
    OracleModelConfig,
)
from strategy.factors_and_algos._oracle.signals import OracleSignalSource

__all__ = ["ALGO", "OracleSignalAlgo"]

_HINDSIGHT = "perfect foresight, not tradable"


def _fmt(v) -> str:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return "NA"
    return f"{f:.4f}" if f == f else "NA"


def _pct(v) -> str:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return "NA"
    return f"{f * 100:+.2f}%" if f == f else "NA"


def _num(v) -> float:
    """A frame scalar as a plain float (NaN when absent / NULL)."""
    try:
        return float(v)
    except (TypeError, ValueError):
        return float("nan")


class OracleSignalAlgo(AlgoBase):
    """Pick up the hindsight oracle's pivot actions and replay them
    through the oracle model's confidence.

    A thin adapter: the fetch is the signal source's, the mapping is
    the model config's. The full-fidelity flags below keep every
    pivot the model takes reaching the engine at the pivot's own date.
    """

    ALGO_NAME = "oracle"

    # FULL-FIDELITY REPLAY: the generic dust filter (``conf_threshold``
    # / tune_signals), the exec-date delays (``buy_exec_delay`` /
    # ``sell_exec_delay``) and the SELL holding gate
    # (``min_holding_period`` — pinned 1 by the runner, so a stale
    # stored value is overridden) are structurally OFF. Nothing
    # searches these axes.
    DUST_FILTER = False
    TUNES_EXEC_DELAYS = False
    TUNES_MIN_HOLDING = False
    # The FT annotation reads the MODEL's own 0-100 confidence: the
    # account's engine confidence is the all-in QUANTITY (it outgrows
    # the ledger's NUMERIC(8,4) FT cells and is not a confidence).
    FT_CONFIDENCE_COLUMN: str | None = MODEL_CONFIDENCE_COLUMN

    # Event columns the fetch carries (NULL on non-pivot bars) — the
    # signal source's own contract.
    REQUIRED_COLUMNS: tuple = OracleSignalSource.EVENT_COLUMNS

    # No model params beyond the confidence mapping: the pivot math +
    # the grade live in analysis.oracle_signals, the mapping is the
    # model config's (``config.py``). Its declared knobs ride
    # ``TUNABLE_SPACE`` — the axes the oracle's OWN trainer
    # (``_oracle.train``) discretizes.
    ALGO_PARAM_KEYS: tuple = ()
    TUNABLE_SPACE: dict = ORACLE_PARAM_SPACE
    # The default model's params payload (``config.py``) — a default
    # ``algo_configs`` row stores exactly this.
    DEFAULT_PARAMS: dict = OracleModelConfig.default_params()

    #: The signals — stateless.
    _SOURCE: OracleSignalSource = OracleSignalSource()

    # ------------------------------------------------------------------
    # Fetch — OHLC + the oracle's pivot rows
    # ------------------------------------------------------------------
    async def fetch_signal_data(
        self, conn, sec_type: str, codes: list,
    ) -> pd.DataFrame:
        """Fetch OHLC LEFT JOINed with the oracle's pivot actions —
        the signal source's one read."""
        return await self._SOURCE.fetch(conn, sec_type, codes)

    # ------------------------------------------------------------------
    # Apply — pivot row -> the oracle model's confidences
    # ------------------------------------------------------------------
    def apply_signals(self, df: pd.DataFrame, params: dict) -> pd.DataFrame:
        """Map the picked-up pivot rows onto the engine's signal columns.

          - ``signal_confidence`` = the model's engine confidence,
            signed by the pivot's action (buy positive, sell negative).
          - ``oracle_model_confidence`` = the model's own signed 0-100
            confidence on the same rows (the curve model: the same
            column — its engine confidence IS a confidence).
          - ``signal_value`` = the ext-based swing (the evidence the
            grade was scaled from; percent fraction).
          - the model's per-decision evidence columns
            (``config.EVIDENCE_COLUMNS``) for the reason string.

        The fixed-lot curve is one whole-frame transform (cudf-native,
        no per-group loops); the swing models are the model config's
        one host boundary pass.
        """
        if df.empty:
            df = df.copy()
            df["signal_confidence"] = pd.Series(dtype=float)
            df[MODEL_CONFIDENCE_COLUMN] = pd.Series(dtype=float)
            df["signal_value"] = pd.Series(dtype=float)
            return df

        model = OracleModelConfig.from_params(params)
        is_buy, is_sell = OracleSignalSource.sides(df)
        swing = OracleSignalSource.swing(df, is_buy)

        out = df.copy()
        out["signal_value"] = swing.fillna(0.0)
        if model.uses_curve:
            conf = model.confidence_of(df["oracle_confidence"], is_buy, is_sell)
            signed = (
                conf.where(is_buy, -conf)
                .where(is_buy | is_sell, 0.0)
                .fillna(0.0)
            )
            out["signal_confidence"] = signed
            out[MODEL_CONFIDENCE_COLUMN] = signed
            return out

        mapping = model.confidence_path(df, params, is_buy, is_sell)
        out["signal_confidence"] = mapping.engine
        out[MODEL_CONFIDENCE_COLUMN] = mapping.model
        for col, arr in mapping.evidence.items():
            out[col] = arr
        return out

    # ------------------------------------------------------------------
    # Reason — the oracle's own phrasing (hindsight disclosed)
    # ------------------------------------------------------------------
    def build_signal_reason(
        self, row, side: str, params: dict, confidence: float,
    ) -> str:
        """Phrase the picked-up pivot (the hindsight disclosure rides
        every reason string)."""
        model = OracleModelConfig.from_params(params)
        if not model.uses_curve:
            return self._swing_reason(model, row, side)
        return self._curve_reason(model, row, side, confidence)

    @staticmethod
    def _curve_reason(
        model: OracleModelConfig, row, side: str, confidence: float,
    ) -> str:
        """The fixed-lot curve's reason — the grade and its scaling."""
        try:
            window = int(float(row.get("oracle_window_days")))
        except (TypeError, ValueError):
            window = 0
        ext_price = row.get("oracle_ext_price")
        target = (
            f"swing {_pct(row.get('signal_value'))} to target "
            f"{_fmt(ext_price)}"
            if ext_price is not None and _fmt(ext_price) != "NA"
            else "swing unknown (frontier pivot)"
        )
        scale_note = (
            f" [{model.describe()}]" if not model.is_identity else "")
        return (
            f"oracle {side}: HINDSIGHT order-{window} local "
            f"{'min' if side.lower() == 'buy' else 'max'} pivot picked up "
            f"from analysis.oracle_signals — {target} "
            f"-> conf {confidence:.1f}/100 "
            f"(the oracle's favorable-move grade — 30% pre-action / "
            f"70% forward 20-row legs, 2% floor / 10% full)"
            f"{scale_note}"
        )

    @staticmethod
    def _swing_reason(model: OracleModelConfig, row, side: str) -> str:
        """A swing model's reason — which pivot of which run, what the
        account did with it, and the swing's hindsight outcome."""
        try:
            window = int(float(row.get("oracle_window_days")))
        except (TypeError, ValueError):
            window = 0
        run_buys = _num(row.get("oracle_run_buys"))
        run_txt = (
            f" of a run of {int(run_buys)} BUY pivot(s)"
            if run_buys == run_buys else "")
        net = _num(row.get("oracle_swing_net"))
        is_open = _num(row.get("oracle_swing_open")) == 1.0
        if net != net or is_open:
            outcome = ("swing outcome UNREALIZED — the open frontier "
                       "swing, taken: unknown is not small")
        else:
            outcome = (f"swing to its sell pivot nets {_pct(net)} after "
                       f"the fills + fee")
        ext_price = row.get("oracle_ext_price")
        pivot = (
            f"oracle {side}: HINDSIGHT order-{window} local "
            f"{'min' if side.lower() == 'buy' else 'max'} pivot picked up "
            f"from analysis.oracle_signals"
        )
        account = model.sizing == "wealth"
        if side.lower() == "buy":
            where = ("the LOWEST-priced BUY pivot" if model.entry == "lowest"
                     else "the first BUY pivot")
            if account:
                wealth = _num(row.get("oracle_account_wealth"))
                action = (
                    f" — {where}{run_txt} (the account waited in cash for "
                    f"it) → ALL-IN: the whole wealth {_fmt(wealth)} at the "
                    f"worst-case fill (qty {_fmt(row.get('signal_confidence'))}"
                    f" = 100/100 confidence), ALL-OUT at the swing's sell "
                    f"pivot; {outcome}")
            else:
                action = (
                    f" — a BUY pivot{run_txt} → 100 units at the worst-case "
                    f"fill, a full exit at the swing's sell pivot; {outcome}")
        else:
            action = (
                f" — the swing's exit → "
                + ("ALL-OUT of the account" if account else "the full lot")
                + f" at the worst-case fill (100/100 confidence); {outcome}")
        return (
            f"{pivot}{action} [{model.describe()}] ({_HINDSIGHT})"
        )


# The registry's contract: one ALGO singleton per package. It lives HERE
# (the package face is lazy — PEP 562 — and resolves ``ALGO`` to this
# object, so the registry and the trainer share one instance).
ALGO = OracleSignalAlgo()
