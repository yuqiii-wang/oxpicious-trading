"""THE ORACLE'S MODEL CONFIG — how a pivot becomes the replayed confidence.

[2 of 3] of the oracle's ISOLATED MODULE SET (see ``signals.py`` for the
set and the user direction behind it). This module owns the SHAPE, the
DEFAULT, the tolerant coercion of stale rows and the config-sourcing
precedence of the oracle's model — nothing else. It imports nothing from
the Singleton's kernel machinery: the oracle's model config is its own
thing (``algo_configs.params["oracle_model"]``) beside the portfolio's
``params["kernel"]`` block, and neither reads the other. Its one import
outside the package is the neutral execution layer's documented fill
formulas (``strategy._trading.formula`` — the very functions the engine
fills with), because the model below sizes and selects swings by their
outcome AFTER those fills.

THE MODEL (2026-12-15, user-directed "oracle should be much higher in
return for all its signals are lookback and are optimal; fix oracle
buy/sell confidence so that its PNL and returns are much higher"). What
was wrong with the former default — the stored grade replayed as fixed
lots (BUY qty = grade, a SELL exiting grade% of the book) — measured on
the 10 test indices through the production engine
(``temp_scripts/oracle_confidence_pnl_study_2026-12-15.py`` and
``oracle_confidence_models_study_2026-12-15.py``):

  * the PNL was small because the replay traded fixed 100-unit lots on a
    ~1-4x book and never re-deployed a profit, while the signal
    portfolios it is shown beside run 3-19x books (000001's best-PNL
    portfolio: 416 buys vs 126 sells, an 18.8x peak book) — and the
    page's Annualized Return compounds the end equity from an assumed
    start cash of 100, so it scales with the book;
  * no confidence mapping lifts a fixed-lot replay "much higher": its
    PNL-optimal form (full lots, only the BUY pivots whose own swing
    nets positive) measured +16% on 000001 and +21% pooled;
  * "every oracle signal is optimal" does not hold in the replay: after
    the engine's worst-case fill model and the fee, 13-46% of the
    order-5 swings LOSE (39% on 000001) — an all-in account taking
    every swing measured BELOW the former default on the low-volatility
    indices (000001: 18.6% annualized vs 21.5%).

So the model is a COMPOUNDING SWING ACCOUNT, and its two decisions are
the user's (2026-12-15: "Compounding account" + "Skip net-negative
swings"):

    ``sizing``  "wealth" — THE COMPOUNDING ACCOUNT (the default). An
                account that starts at the page's own start cash (100):
                each swing is ALL-IN — the BUY's confidence is the
                quantity that deploys the WHOLE current wealth at its
                fill — and its sell pivot is ALL-OUT. No borrowing: the
                exposure never exceeds the wealth. The page's Annualized
                Return is then the account's true CAGR (000001: PNL 492
                / 29.4% against the former 274 / 21.5%; the test scope's
                median 114.5% against 48.7%).
                "units"  — fixed lots, the replay until 2026-12-15: BUY
                qty = the stored grade through the ``scale`` curve, a
                SELL exits ``exit_mode`` of the book.
    ``entry``   which BUY pivot of a run takes the all-in: "lowest" (the
                default) = the run's lowest-priced BUY pivot — the
                account waits in cash for it, the oracle knows it is
                coming; "first" = the run's first BUY pivot.
    ``swings``  "positive" (the default) = a swing whose REALIZED
                outcome — its entry fill to its exit fill, after the
                fee — is net-negative is dropped: neither its BUY nor
                its SELL fires anything. The OPEN frontier swing (no
                sell pivot yet) has no outcome — unknown is not small —
                and is always taken; a later run re-decides it once its
                sell pivot forms (the runner's frontier rebuild).
                "all" = every swing is taken.

A RUN is the pivot stream's own structure: the consecutive BUY pivots
up to to the next SELL pivot — every BUY pivot of a run shares that one
exit. The stream is unbalanced (~1,600 BUY against ~1,000 SELL pivots on
the test scope: the analysis tier omits the sells that are not genuine
highs while small fluctuation minima keep their buys), so runs of two,
three, four BUY pivots are common.

WHAT "CONFIDENCE" MEANS PER SIZING. The engine sizes a BUY by its
confidence (qty = confidence) and a SELL as a fraction of the book. A
signal family's confidence is a fixed lot count (100 units); the
compounding account's BUY confidence is a QUANTITY — it exceeds 100 as
the account grows. So one mapping emits two columns: the ENGINE's
``signal_confidence`` (what the engine sizes from) and the MODEL's own
0-100 confidence (all-in / all-out = 100, a dropped swing = 0) — the
latter is what the reason string quotes, the FT annotation reads
(``MODEL_CONFIDENCE_COLUMN``) and the ledger's NUMERIC(8,4) cells can
hold. The engine quantity is kept inside the ledger's NUMERIC(12,4)
domain by ``LOT_CAP_QTY``: an account larger than that cap deploys the
cap and leaves the rest in cash.

FIDELITY. A pivot still fires only at its own bar and only as its side.
What the model may change is the MAGNITUDE, down to nothing: a BUY pivot
that is not its run's entry, and every pivot of a dropped swing, carry
no signal.

SOURCING (one place — :meth:`OracleModelConfig.from_params`): a TRAINED
row's explicit ``oracle_model`` block (written by the oracle's own
trainer, ``_oracle.train``) > the FLAT top-level keys (``DEFAULT_PARAMS``
carries ``sizing`` / ``entry`` / ``swings``) > a LEGACY payload (the
former nested ``conf_scale`` group or flat curve knobs, no ``sizing``
key — a fixed-lot model by construction) > the defaults. A stale or
hand-edited value outside the vocabulary never crashes a load: the key
falls back to its default with a logged warning (the tolerance
convention).

LAYOUT per cudf-dtypes: :meth:`OracleModelConfig.confidence_path` is ONE
sanctioned per-group host-numpy boundary core — the pivot stream's run
structure is a gather/index problem (a prefix rank per BUY pivot) and
the account path is inherently sequential in the runs. The columns are
unwrapped ONCE via ``host_array`` at entry; per code block everything is
plain host numpy (no per-row pandas); the arrays go back onto the frame
through column assignment at exit. No mid-flow hybrid.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, Literal, Tuple

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from _common.df_utils import host_array
from strategy._trading import formula as F
from strategy._trading.constants import FEE_RATE, SLIPPAGE_BAND

__all__ = [
    "CONFIDENCE_REF",
    "DEFAULT_ORACLE_MODEL",
    "EVIDENCE_COLUMNS",
    "LOT_CAP_QTY",
    "MODEL_CONFIDENCE_COLUMN",
    "MODEL_KEY",
    "ORACLE_PARAM_SPACE",
    "ORACLE_PARAMS_VERSION",
    "ConfidenceMapping",
    "ConfidenceScaleCfg",
    "ExitMode",
    "OracleModelConfig",
]

logger = logging.getLogger(__name__)

ExitMode = Literal["swing", "full"]
Sizing = Literal["units", "wealth"]
Entry = Literal["first", "lowest"]
Swings = Literal["all", "positive"]

#: The two sizings (``OracleModelConfig.sizing``).
SIZING_UNITS: str = "units"
SIZING_WEALTH: str = "wealth"
#: Which BUY pivot of a run takes the account (``.entry``).
ENTRY_FIRST: str = "first"
ENTRY_LOWEST: str = "lowest"
#: Which swings are taken (``.swings``).
SWINGS_ALL: str = "all"
SWINGS_POSITIVE: str = "positive"

#: Where the oracle's signals come from (``signals.SOURCE_TABLE``).
SOURCE: str = "analysis.oracle_signals"

#: The confidence rules a stored model can name.
CONFIDENCE_RULE: str = "favorable_move_grade"       # the fixed-lot curve
ACCOUNT_RULE: str = "all_in_swing_account"          # the compounding account

#: The rule in words — rides the default params payload (documentation
#: only, never read by code).
CONFIDENCE_REF: str = (
    "the compounding swing account: each swing (a run of BUY pivots up to "
    "the next SELL pivot of analysis.oracle_signals) is ALL-IN of the "
    "whole current wealth at its lowest-priced BUY pivot and ALL-OUT at "
    "its sell pivot, at the engine's worst-case fills; a swing whose "
    "realized outcome after the fee is net-negative is not taken; the "
    "open frontier swing (no sell pivot yet) is taken — unknown is not "
    "small. sizing=units replays the stored favorable-move grade as "
    "fixed lots instead"
)

#: params key carrying the model config block a TRAINED row holds.
MODEL_KEY = "oracle_model"

#: params key of the LEGACY nested scaling group — stale
#: ``algo_configs`` rows / old ``--params-json`` payloads. Nothing
#: writes it anymore; it is still read, under the explicit block.
LEGACY_GROUP_KEY = "conf_scale"

#: Version tag stamped on a TRAINED row's params payload. v1 (2026-12-14)
#: = the explicit ``oracle_model`` block over the grade curve. v2
#: (2026-12-15) = the block names its sizing / entry / swings (the
#: compounding account). A default row carries no tag (the loader reads
#: it as the current version) and no block: a row is TRAINED iff it
#: carries the block.
ORACLE_PARAMS_VERSION: int = 2

#: The model's declared knobs — the algo's ``TUNABLE_SPACE`` (the
#: AlgoBase contract marker) and the axes the oracle's trainer
#: discretizes (``_oracle.train.space``). Bounds mirror the
#: :class:`ConfidenceScaleCfg` validation exactly, so a value taken from
#: here always validates.
ORACLE_PARAM_SPACE: Dict[str, dict] = {
    "sizing": {"type": "categorical", "choices": [SIZING_UNITS, SIZING_WEALTH]},
    "entry": {"type": "categorical", "choices": [ENTRY_FIRST, ENTRY_LOWEST]},
    "swings": {"type": "categorical", "choices": [SWINGS_ALL, SWINGS_POSITIVE]},
    "grade_power": {"type": "float", "low": 0.25, "high": 4.0},
    "grade_floor": {"type": "float", "low": 0.0, "high": 100.0},
    "null_conf": {"type": "float", "low": 0.0, "high": 100.0},
    "exit_mode": {"type": "categorical", "choices": ["swing", "full"]},
}

#: The frame column carrying the MODEL's own signed 0-100 confidence
#: beside the engine's ``signal_confidence`` — the FT annotation reads
#: it (``OracleSignalAlgo.FT_CONFIDENCE_COLUMN``).
MODEL_CONFIDENCE_COLUMN: str = "oracle_model_confidence"

#: Per-decision evidence the mapping writes onto the frame and the reason
#: string reads back (NaN off the entry rows): the swing's net outcome
#: after the fee (a fraction; NaN = the open frontier swing), the account
#: wealth the entry deploys, the run's BUY-pivot count, and whether the
#: swing is still open.
EVIDENCE_COLUMNS: Tuple[str, ...] = (
    "oracle_swing_net",
    "oracle_account_wealth",
    "oracle_run_buys",
    "oracle_swing_open",
)

#: The account's start cash — the page's own assumption (the end equity
#: is compounded from 100).
START_CASH: float = 100.0

#: The ledger's numeric domain made a model constant, NOT a knob: the
#: decision / daily tables hold quantities in NUMERIC(12,4) (eight
#: integer digits). The compounding account never holds more units than
#: this per position — the rest of its wealth stays in cash — so no
#: history, however long or volatile, can overflow an upsert. A test
#: index's whole 6.6-year account peaks near 5e4 units; the cap is three
#: orders of magnitude clear of it.
LOT_CAP_QTY: float = 10_000_000.0


class ConfidenceScaleCfg(BaseModel):
    """The fixed-lot confidence mapping's knobs — interpretable, no search
    spaces. The curve of the ``sizing="units"`` model ONLY (inert under
    the compounding account).

    Ranges bound what a params dict may legally carry (the declared
    ``ORACLE_PARAM_SPACE`` mirrors them exactly, so a value taken from
    it always validates; a stale or hand-edited row outside them fails
    validation and falls back to identity — the tolerance convention).

    SIDE OVERRIDES (2026-11-20, user-directed "be creative, push
    realized pnl"): ``buy_power`` / ``sell_power`` / ``buy_floor`` /
    ``sell_floor`` default to ``None`` = use the shared knob — the
    entry and exit curves may differ. A ``buy_floor`` of 100 with
    ``sell_floor`` 100 IS the naive flat ±100 replay (every event at
    full size) — the built-in naive reference cell.
    """

    #: Power-law curve on the stored grade: conf = 100*(grade/100)^p.
    #: < 1 concave (boosts small grades), 1.0 linear (identity),
    #: > 1 convex.
    grade_power: float = Field(1.0, ge=0.25, le=4.0)
    buy_power: float | None = Field(None, ge=0.25, le=4.0)
    sell_power: float | None = Field(None, ge=0.25, le=4.0)
    #: Post-transform clamp floor on event bars (never drops a pivot;
    #: a 0.0 floor is the identity no-op).
    grade_floor: float = Field(0.0, ge=0.0, le=100.0)
    buy_floor: float | None = Field(None, ge=0.0, le=100.0)
    sell_floor: float | None = Field(None, ge=0.0, le=100.0)
    #: Replay size for NULL grades (a backward-dust unrealized
    #: frontier window — "unknown is not small", default full 100).
    null_conf: float = Field(100.0, ge=0.0, le=100.0)
    #: Sell-side handling: "swing" = the sell's own scaled grade exits
    #: that fraction of the book; "full" = SELLs always exit 100%.
    exit_mode: ExitMode = "swing"

    @property
    def is_identity(self) -> bool:
        """True when the transform reproduces the raw-grade replay."""
        return (
            self.grade_power == 1.0
            and self.grade_floor == 0.0
            and self.null_conf == 100.0
            and self.exit_mode == "swing"
            and self.buy_power is None
            and self.sell_power is None
            and self.buy_floor is None
            and self.sell_floor is None
        )

    def describe(self) -> str:
        """Compact disclosure for the reason string (identity = '')."""
        if self.is_identity:
            return ""
        parts = [f"p={self.grade_power:g}"]
        if self.buy_power is not None:
            parts.append(f"bp={self.buy_power:g}")
        if self.sell_power is not None:
            parts.append(f"sp={self.sell_power:g}")
        parts.append(f"floor={self.grade_floor:g}")
        if self.buy_floor is not None:
            parts.append(f"bf={self.buy_floor:g}")
        if self.sell_floor is not None:
            parts.append(f"sf={self.sell_floor:g}")
        parts.append(f"null={self.null_conf:g} exit={self.exit_mode}")
        return "scale " + " ".join(parts)

    def knobs(self) -> str:
        """The curve's knobs in one line, identity included (the run log /
        ledger face)."""
        parts = [f"p={self.grade_power:g}"]
        if self.buy_power is not None:
            parts.append(f"bp={self.buy_power:g}")
        if self.sell_power is not None:
            parts.append(f"sp={self.sell_power:g}")
        parts.append(f"floor={self.grade_floor:g}")
        if self.buy_floor is not None:
            parts.append(f"bf={self.buy_floor:g}")
        if self.sell_floor is not None:
            parts.append(f"sf={self.sell_floor:g}")
        parts.append(f"null={self.null_conf:g} exit={self.exit_mode}")
        return " ".join(parts)


def _legacy_scale(params: dict) -> ConfidenceScaleCfg:
    """The LEGACY read of a params dict — the nested ``conf_scale``
    group, else the flat top-level knobs, else the defaults.

    The flat keys merge over the parsed cfg per key; a value outside the
    :class:`ConfidenceScaleCfg` bounds fails the merged validation and
    the load keeps what it had (a bad row must never kill a run — the
    tolerance convention). Kept verbatim from the former
    ``_oracle.scaling.ConfidenceScale.from_params``.
    """
    raw = (params or {}).get(LEGACY_GROUP_KEY)
    has_group = isinstance(raw, dict)
    try:
        if isinstance(raw, str):
            raw = json.loads(raw)
            has_group = isinstance(raw, dict)
        cfg = (
            ConfidenceScaleCfg.model_validate(raw)
            if isinstance(raw, dict) else ConfidenceScaleCfg()
        )
    except Exception:
        cfg = ConfidenceScaleCfg()
        has_group = False
    if not has_group:
        src = params or {}
        updates: dict = {}
        for key in ("grade_power", "grade_floor", "null_conf"):
            if src.get(key) is not None:
                updates[key] = src[key]
        if src.get("exit_mode") in ("swing", "full"):
            updates["exit_mode"] = src["exit_mode"]
        if updates:
            try:
                cfg = ConfidenceScaleCfg.model_validate(
                    {**cfg.model_dump(), **updates}
                )
            except Exception:
                pass  # stale out-of-bounds row -> the defaults
    return cfg


def _is_legacy_payload(params: dict) -> bool:
    """A payload that predates the ``sizing`` key and names the grade
    curve — the nested ``conf_scale`` group or a flat curve knob. Such a
    payload was authored for the fixed-lot replay."""
    if params.get(LEGACY_GROUP_KEY) is not None:
        return True
    return any(params.get(key) is not None for key in (
        "grade_power", "grade_floor", "null_conf", "exit_mode"))


def _tolerant(key: str, value: Any, default: str, allowed: Tuple[str, ...]) -> str:
    """One categorical flat key: a value in the vocabulary, else the
    default (``None`` silently, an unknown value with a logged warning)."""
    if value is None:
        return default
    if value in allowed:
        return str(value)
    logger.warning("[oracle] ignoring invalid %s=%r — the default %s",
                   key, value, default)
    return default


def _pivot_fills(
    high: np.ndarray, low: np.ndarray, close: np.ndarray, dca: np.ndarray,
    rows: np.ndarray, band: float, ft: float,
) -> Tuple[np.ndarray, np.ndarray]:
    """The engine's BUY / SELL fill on the pivot rows — the engine's own
    formula functions in the engine's own operation order (the FT BUY
    stress shifts the bar's OHLC up by ``ft% x |Δclose|``), so the
    account sizes against the price the engine really fills at.

    ``rows`` are the block-local positions of the pivot bars; the loop
    is over the structural pivot list (a few hundred per code), not the
    bars.
    """
    buy = np.empty(rows.shape[0], dtype="float64")
    sell = np.empty(rows.shape[0], dtype="float64")
    for j, i in enumerate(rows.tolist()):
        h, lo, c = float(high[i]), float(low[i]), float(close[i])
        sell[j] = F.worst_case_sell_fill(h, lo, c, band=band)
        shift = (ft / 100.0) * float(dca[i]) if ft > 0.0 else 0.0
        if shift > 0.0:
            buy[j] = F.worst_case_buy_fill(h + shift, lo + shift, c + shift, band=band)
        else:
            buy[j] = F.worst_case_buy_fill(h, lo, c, band=band)
    return buy, sell


class ConfidenceMapping:
    """The columns one mapping puts on the pivot frame.

    ``engine`` is the signed ``signal_confidence`` the engine sizes from
    (BUY > 0, SELL < 0, 0 = no signal); ``model`` is the model's own
    signed 0-100 confidence on the same rows; ``evidence`` carries
    :data:`EVIDENCE_COLUMNS`. All plain host arrays — the adapter
    attaches them to the frame.
    """

    __slots__ = ("engine", "model", "evidence")

    def __init__(
        self, engine: np.ndarray, model: np.ndarray,
        evidence: Dict[str, np.ndarray],
    ) -> None:
        self.engine = engine
        self.model = model
        self.evidence = evidence


class OracleModelConfig(BaseModel):
    """THE ORACLE'S MODEL — the source it reads, the confidence rule it
    replays and the sizing it applies.

    Holds only config (classes configure, frames ride the pipeline —
    pydantic never enters frame compute; :meth:`confidence_of` is one
    whole-frame transform, :meth:`confidence_path` one host boundary
    pass). The source is the model's IDENTITY, fixed by design: the
    trainer searches the sizing / entry / swings and the grade curve.
    """

    model_config = {"extra": "forbid"}

    #: Where the signals come from (``signals.SOURCE_TABLE``).
    source: str = SOURCE
    #: The sizing: the compounding account (the default) or fixed lots.
    sizing: Sizing = SIZING_WEALTH
    #: Which BUY pivot of a run takes the account (wealth sizing).
    entry: Entry = ENTRY_LOWEST
    #: Which swings are taken.
    swings: Swings = SWINGS_POSITIVE
    #: The fixed-lot curve — the ``sizing="units"`` + ``swings="all"``
    #: model ONLY (inert otherwise).
    scale: ConfidenceScaleCfg = Field(default_factory=ConfidenceScaleCfg)

    # ------------------------------------------------------------------
    # Faces
    # ------------------------------------------------------------------
    @property
    def rule(self) -> str:
        """The confidence rule the model replays (its stored name)."""
        return (ACCOUNT_RULE if self.sizing == SIZING_WEALTH
                else CONFIDENCE_RULE)

    @property
    def is_default(self) -> bool:
        """True when the model IS the production default — the model an
        untrained oracle runs (a trainer never stores it as a trained
        row)."""
        return (
            self.sizing == SIZING_WEALTH
            and self.entry == ENTRY_LOWEST
            and self.swings == SWINGS_POSITIVE
        )

    @property
    def is_identity(self) -> bool:
        """True when the model is the LEGACY raw-grade replay — fixed
        lots at the stored grade, grade-fraction exits (the production
        default until 2026-12-15)."""
        return (
            self.sizing == SIZING_UNITS
            and self.swings == SWINGS_ALL
            and self.scale.is_identity
        )

    @property
    def uses_curve(self) -> bool:
        """True when the grade curve decides the confidence (the only
        model that reads ``oracle_confidence``)."""
        return self.sizing == SIZING_UNITS and self.swings == SWINGS_ALL

    def describe(self) -> str:
        """The reason string's disclosure of the model."""
        if self.uses_curve:
            return self.scale.describe()
        if self.sizing == SIZING_WEALTH:
            return f"compounding account · entry {self.entry} · swings {self.swings}"
        return "fixed lots · swings positive"

    def knobs(self) -> str:
        """The model's knobs in one line — the run log / ledger face."""
        if self.sizing == SIZING_WEALTH:
            return f"wealth entry={self.entry} swings={self.swings}"
        if self.swings == SWINGS_POSITIVE:
            return "units swings=positive"
        return "units " + self.scale.knobs()

    # ------------------------------------------------------------------
    # The fixed-lot curve (the legacy whole-frame mapping)
    # ------------------------------------------------------------------
    def confidence_of(
        self, grade: pd.Series, is_buy: pd.Series, is_sell: pd.Series,
    ) -> pd.Series:
        """Stored grade -> unsigned replay confidence (event bars only)
        — the ``sizing="units"`` + ``swings="all"`` model.

        ``grade`` is the frame's ``oracle_confidence`` column (0..100,
        NULL on the frontier); ``is_buy`` / ``is_sell`` are the pure
        boolean event masks (``OracleSignalSource.sides``). Returns the
        unsigned confidence with non-event bars at 0.0 — signing stays
        with the caller (``OracleSignalAlgo.apply_signals``).

        ONE whole-frame pass, cudf-native where-chains — no loops, no
        per-row state:

            1. curve      conf = 100 * (grade / 100) ** power (NULL
                          grades untouched — replaced at 2.)
            2. null fill  NULL grade -> null_conf
            3. exit mode  "full": SELL rows -> 100
            4. floor      conf = max(conf, floor) on that side's EVENT
                          bars only (never lowers, never zeroes)
            5. mask       non-event bars -> 0.0

        The identity path is BIT-IDENTICAL to the raw grade (power 1.0
        skips the pow entirely — no float round-trip through
        (g/100)^1*100).
        """
        cfg = self.scale
        p_buy = cfg.buy_power if cfg.buy_power is not None else cfg.grade_power
        p_sell = (
            cfg.sell_power if cfg.sell_power is not None else cfg.grade_power
        )
        f_buy = cfg.buy_floor if cfg.buy_floor is not None else cfg.grade_floor
        f_sell = (
            cfg.sell_floor if cfg.sell_floor is not None else cfg.grade_floor
        )

        def _curve(p: float) -> pd.Series:
            # Power 1.0 skips the pow entirely: the identity path stays
            # BIT-IDENTICAL to the raw grade (no float round-trip
            # through (g/100)^1*100). NaN grades propagate NaN (the
            # null fill at step 2 handles them).
            if p == 1.0:
                return grade.astype("float64")
            return (grade / 100.0).pow(p) * 100.0

        # 1. per-side curves (buy_power / sell_power override the
        #    shared grade_power on their side)
        if p_buy == p_sell:
            conf = _curve(p_buy)
        else:
            conf = _curve(p_buy).where(is_buy, _curve(p_sell))
        # 2. null fill — the frontier's raw replay size
        conf = conf.fillna(cfg.null_conf)
        # 3. exit mode — "full": SELLs always exit the whole book
        if cfg.exit_mode == "full":
            conf = conf.where(~is_sell, 100.0)
        # 4. per-side floors — clamp that side's event bars UP toward
        #    the floor (never down; np.maximum(s, scalar) is the
        #    verified cuDF-native clamp); a 0 floor is a no-op
        if f_buy > 0.0:
            conf = np.maximum(conf, f_buy).where(is_buy, conf)
        if f_sell > 0.0:
            conf = np.maximum(conf, f_sell).where(is_sell, conf)
        # 5. mask — non-event bars carry no signal
        return conf.where(is_buy | is_sell, 0.0).fillna(0.0)

    # ------------------------------------------------------------------
    # The swing models (the compounding account / positive fixed lots)
    # ------------------------------------------------------------------
    def confidence_path(
        self, df: pd.DataFrame, params: dict, is_buy: pd.Series,
        is_sell: pd.Series,
    ) -> ConfidenceMapping:
        """Map the pivot frame onto the swing models' confidence — every
        model but the fixed-lot curve.

        The frame arrives sorted by (code, date) (the fetch's order —
        the engine's own per-code order). Per code block, in plain host
        numpy: the engine's fills on the pivot bars, each BUY pivot's
        run (the SELL pivots strictly after it — a prefix rank), the
        run's entry, its realized outcome, the taken swings and — for
        the account — the wealth path over them. No pandas inside the
        block; the arrays go back onto the frame by the adapter.
        """
        codes = host_array(df["code"])
        n = int(codes.shape[0])
        engine = np.zeros(n, dtype="float64")
        model = np.zeros(n, dtype="float64")
        evidence: Dict[str, np.ndarray] = {
            col: np.full(n, np.nan) for col in EVIDENCE_COLUMNS}
        if n == 0:
            return ConfidenceMapping(engine, model, evidence)

        high = np.asarray(host_array(df["high_price"]), dtype="float64")
        low = np.asarray(host_array(df["low_price"]), dtype="float64")
        close = np.asarray(host_array(df["close_price"]), dtype="float64")
        # The engine executes a pivot only on a bar with a valid positive
        # OHLC, and never on a code's LAST bar (reserved for the final
        # liquidation). A NaN compare is False — a gap bar executes
        # nothing, exactly as the engine skips it.
        tradable = (high > 0.0) & (low > 0.0) & (close > 0.0)
        tradable[n - 1] = False
        if n > 1:
            # a row is INSIDE its code's series when the next row carries
            # the same code (the last row of a code fails this)
            tradable[:-1] &= codes[1:] == codes[:-1]
        buys = np.asarray(host_array(is_buy), dtype=bool) & tradable
        sells = np.asarray(host_array(is_sell), dtype=bool) & tradable

        # The engine's own execution statics, resolved the engine's way
        # (a params key, else the constants module).
        rate = float(params.get("fee_rate", FEE_RATE) or FEE_RATE)
        band = float(params.get("slippage_band", SLIPPAGE_BAND) or SLIPPAGE_BAND)
        ft = float(params.get("fault_tolerance", 0) or 0)

        # The per-code blocks: start of the first, every code change, and
        # the end — zip over the consecutive pairs.
        bounds = (
            np.flatnonzero(np.r_[True, codes[1:] != codes[:-1], True])
            if n > 1 else np.array([0, 1]))
        starts = bounds[:-1].tolist()
        ends = bounds[1:].tolist()
        for s, e in zip(starts, ends):
            self._map_block(
                s, e, high, low, close, buys, sells, rate, band, ft,
                engine, model, evidence)
        return ConfidenceMapping(engine, model, evidence)

    def _map_block(
        self, s: int, e: int, high: np.ndarray, low: np.ndarray,
        close: np.ndarray, buys: np.ndarray, sells: np.ndarray,
        rate: float, band: float, ft: float, engine: np.ndarray,
        model: np.ndarray, evidence: Dict[str, np.ndarray],
    ) -> None:
        """One code's block ``[s, e)`` — the run structure, then the
        model's own taking of it."""
        br = np.flatnonzero(buys[s:e])
        if br.size == 0:
            return  # no tradable BUY pivot: nothing can be held
        sr = np.flatnonzero(sells[s:e])
        m = e - s

        # |Δclose| per bar — what the engine's FT BUY-fill stress reads.
        dca = np.zeros(m, dtype="float64")
        if m > 1:
            delta = np.abs(np.diff(close[s:e]))
            dca[1:] = np.where(delta == delta, delta, 0.0)
        piv = np.sort(np.concatenate((br, sr)))
        buy_fill = np.full(m, np.nan)
        sell_fill = np.full(m, np.nan)
        fills_buy, fills_sell = _pivot_fills(
            high[s:e], low[s:e], close[s:e], dca, piv, band, ft)
        buy_fill[piv] = fills_buy
        sell_fill[piv] = fills_sell

        # Each BUY pivot's run = the SELL pivots AT OR BEFORE it, as an
        # inclusive prefix rank (a bar is never both sides, so that is
        # the rank of its run's exit among the sell pivots). Every BUY
        # pivot of a run shares that run's exit; a rank equal to the sell
        # count is the open frontier swing.
        ns = int(sr.shape[0])
        run_of_buy = (
            np.cumsum(sells[s:e], dtype=np.int64)[br] if ns > 0
            else np.zeros(br.shape[0], dtype=np.int64))
        has_exit = run_of_buy < ns
        exit_pos = (
            np.where(has_exit, sr[np.minimum(run_of_buy, ns - 1)], -1)
            if ns > 0 else np.full(br.shape[0], -1, dtype=np.int64))

        if self.sizing == SIZING_WEALTH:
            self._take_account(
                s, br, sr, run_of_buy, has_exit, exit_pos, buy_fill,
                sell_fill, rate, engine, model, evidence)
        else:
            self._take_positive_lots(
                s, br, sr, ns, run_of_buy, has_exit, exit_pos, buy_fill,
                sell_fill, rate, engine, model, evidence)

    def _take_account(
        self, s: int, br: np.ndarray, sr: np.ndarray, run_of_buy: np.ndarray,
        has_exit: np.ndarray, exit_pos: np.ndarray, buy_fill: np.ndarray,
        sell_fill: np.ndarray, rate: float, engine: np.ndarray,
        model: np.ndarray, evidence: Dict[str, np.ndarray],
    ) -> None:
        """The compounding account: one all-in per run at its entry, all
        out at the run's exit; a realized net-negative swing is dropped
        under ``swings="positive"``; the wealth compounds over the taken
        swings."""
        run_start = np.flatnonzero(
            np.r_[True, run_of_buy[1:] != run_of_buy[:-1]])
        run_len = np.diff(np.r_[run_start, run_of_buy.shape[0]])
        # each run's ORDINAL (a sell rank with no BUY pivot before it
        # skips an id, so the rank is not the ordinal)
        run_ord = np.repeat(np.arange(run_start.shape[0]), run_len)
        if self.entry == ENTRY_LOWEST:
            # the FIRST BUY pivot of each run that quotes its run's
            # lowest fill (ties keep the earliest)
            bfill = buy_fill[br]
            run_min = np.minimum.reduceat(bfill, run_start)
            pick = np.flatnonzero(bfill == np.repeat(run_min, run_len))
            entry_i = pick[np.r_[True, run_of_buy[pick[1:]] != run_of_buy[pick[:-1]]]]
        else:
            entry_i = run_start

        entry = br[entry_i]
        ex_has = has_exit[entry_i]
        ex_safe = np.where(ex_has, exit_pos[entry_i], 0)
        cost = (1.0 + rate) * buy_fill[entry]
        # the swing's growth of the deployed wealth: exit fill over the
        # fee-inclusive entry cost (1.0 where the swing is still open)
        growth = np.where(ex_has, sell_fill[ex_safe] / cost, 1.0)
        net = np.where(ex_has, growth - 1.0, np.nan)
        if self.swings == SWINGS_ALL:
            taken = np.ones(entry.shape[0], dtype=bool)
        else:
            # sign-exact win test (no ratio rounding at the boundary); an
            # open swing has no outcome — unknown is not small
            taken = (~ex_has) | (sell_fill[ex_safe] > cost)
        taken_i = np.flatnonzero(taken)
        if taken_i.size == 0:
            return

        # the account before each taken swing: the start cash compounded
        # over the taken swings before it
        wealth = START_CASH * np.concatenate(
            ([1.0], np.cumprod(growth[taken_i])[:-1]))
        e_pos = entry[taken_i]
        closed = ex_has[taken_i]
        x_pos = ex_safe[taken_i][closed]

        # the engine anchors normalized prices on the FIRST executed
        # BUY's fill; the all-in quantity deploys the (capped) wealth at
        # the entry's fill, fee included: qty x fill / anchor x (1+rate)
        anchor = buy_fill[e_pos[0]]
        deploy = np.minimum(
            wealth, LOT_CAP_QTY * (1.0 + rate) * buy_fill[e_pos] / anchor)
        engine[s + e_pos] = deploy * anchor / ((1.0 + rate) * buy_fill[e_pos])
        model[s + e_pos] = 100.0
        engine[s + x_pos] = -100.0
        model[s + x_pos] = -100.0

        evidence["oracle_swing_net"][s + e_pos] = net[taken_i]
        evidence["oracle_swing_net"][s + x_pos] = net[taken_i][closed]
        evidence["oracle_account_wealth"][s + e_pos] = wealth
        evidence["oracle_run_buys"][s + e_pos] = run_len[run_ord[entry_i]][taken_i]
        evidence["oracle_swing_open"][s + e_pos] = (~closed).astype("float64")

    def _take_positive_lots(
        self, s: int, br: np.ndarray, sr: np.ndarray, ns: int,
        run_of_buy: np.ndarray, has_exit: np.ndarray, exit_pos: np.ndarray,
        buy_fill: np.ndarray, sell_fill: np.ndarray, rate: float,
        engine: np.ndarray, model: np.ndarray,
        evidence: Dict[str, np.ndarray],
    ) -> None:
        """Fixed lots on the positive swings only: 100 units on every BUY
        pivot whose own swing (its fill to its run's exit fill, after the
        fee) nets positive, a full exit at the run's sell pivot — the
        fixed-lot PNL optimum, the account's reference cell."""
        ex_safe = np.where(has_exit, exit_pos, 0)
        cost = (1.0 + rate) * buy_fill[br]
        growth = np.where(has_exit, sell_fill[ex_safe] / cost, 1.0)
        if self.swings == SWINGS_ALL:
            take = np.ones(br.shape[0], dtype=bool)
        else:
            take = (~has_exit) | (sell_fill[ex_safe] > cost)
        take_i = np.flatnonzero(take)
        if take_i.size == 0:
            return
        b_pos = br[take_i]
        engine[s + b_pos] = 100.0
        model[s + b_pos] = 100.0
        if ns > 0:
            exits = np.unique(run_of_buy[take_i])
            exits = exits[exits < ns]
            engine[s + sr[exits]] = -100.0
            model[s + sr[exits]] = -100.0
        run_start = np.flatnonzero(
            np.r_[True, run_of_buy[1:] != run_of_buy[:-1]])
        run_len = np.diff(np.r_[run_start, run_of_buy.shape[0]])
        evidence["oracle_swing_net"][s + br] = np.where(
            has_exit, growth - 1.0, np.nan)
        evidence["oracle_run_buys"][s + br] = np.repeat(run_len, run_len)
        evidence["oracle_swing_open"][s + br] = (~has_exit).astype("float64")

    # ------------------------------------------------------------------
    # The params surface
    # ------------------------------------------------------------------
    def flat_params(self) -> Dict[str, Any]:
        """The model's own knobs as the FLAT top-level params keys a
        default row carries (``DEFAULT_PARAMS`` shape — the grade curve
        never rides it: a curve lives in the explicit block or a legacy
        row)."""
        return {
            "sizing": self.sizing,
            "entry": self.entry,
            "swings": self.swings,
        }

    @classmethod
    def default_params(cls) -> Dict[str, Any]:
        """The algo's ``DEFAULT_PARAMS`` — the default model's flat keys
        beside two documentation-only constants. A default
        ``algo_configs`` row stores exactly this (the loader merges a
        stored row OVER it, so a row that predates a key inherits the
        default for it)."""
        return {
            # Documentation-only constants (never read by code): the
            # pickup source and the confidence rule.
            "signal_source": SOURCE,
            "confidence_ref": CONFIDENCE_REF,
            **cls().flat_params(),
        }

    def params_dump(self) -> Dict[str, Any]:
        """The model as a TRAINED row's ``oracle_model`` block: the
        source, the sizing and its knobs, the grade curve — a side
        override left unset is left out (it means "the shared knob")."""
        out: Dict[str, Any] = self.model_dump()
        out["scale"] = {
            k: v for k, v in out["scale"].items() if v is not None}
        return out

    def trained_params(self) -> Dict[str, Any]:
        """The full ``algo_configs.params`` a trained row stores: the
        model block + the replay's pinned holding gate (the oracle's
        full-fidelity replay never blocks a pivot exit —
        ``min_holding_period`` 1) + the version tag. Execution statics
        (fee / slippage / buy_notional / fault tolerance) are
        per-study assumptions and never stored."""
        return {
            MODEL_KEY: self.params_dump(),
            "min_holding_period": 1,
            "params_version": ORACLE_PARAMS_VERSION,
        }

    @classmethod
    def from_params(cls, params: dict) -> "OracleModelConfig":
        """Tolerant load from a params dict (stale rows never crash).

        Precedence — see the module docstring: the explicit
        ``oracle_model`` block (a dict, or its JSON string as the JSONB
        cell arrives) > the flat keys > a legacy payload > the defaults.
        An invalid block falls THROUGH to the flat read with a logged
        warning; an out-of-vocabulary flat value falls back to that
        key's default.
        """
        params = params or {}
        stored = params.get(MODEL_KEY)
        if isinstance(stored, str) and stored.strip():
            try:
                stored = json.loads(stored)
            except (TypeError, ValueError):
                stored = None
        if isinstance(stored, dict):
            try:
                return cls.model_validate(stored)
            except Exception as exc:  # noqa: BLE001 — tolerate ANY stale shape
                logger.warning(
                    "[oracle] ignoring invalid %s block (%s) — the "
                    "row's flat keys / defaults", MODEL_KEY, exc)
        scale = _legacy_scale(params)
        # A payload that predates the sizing key and names the grade
        # curve is a fixed-lot model — every graded pivot fires.
        legacy = params.get("sizing") is None and _is_legacy_payload(params)
        sizing = _tolerant(
            "sizing",
            params.get("sizing") if params.get("sizing") is not None
            else (SIZING_UNITS if legacy else SIZING_WEALTH),
            SIZING_WEALTH, (SIZING_UNITS, SIZING_WEALTH))
        # An absent ``swings`` means the model's own default: every swing
        # under the fixed-lot curve (the curve IS the taking rule), only
        # the positive ones under the account.
        swings_default = SWINGS_ALL if sizing == SIZING_UNITS else SWINGS_POSITIVE
        return cls.model_validate({
            "sizing": sizing,
            "entry": _tolerant(
                "entry", params.get("entry"), ENTRY_LOWEST,
                (ENTRY_FIRST, ENTRY_LOWEST)),
            "swings": _tolerant(
                "swings", params.get("swings"), swings_default,
                (SWINGS_ALL, SWINGS_POSITIVE)),
            "scale": scale.model_dump(),
        })


#: The standing default: the COMPOUNDING SWING ACCOUNT — all-in at a
#: run's lowest-priced BUY pivot, all-out at its sell pivot, the
#: net-negative swings not taken. What an untrained oracle runs.
DEFAULT_ORACLE_MODEL = OracleModelConfig()
