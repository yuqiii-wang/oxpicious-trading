"""ForecastWriter — the forecast register's write boundary
(strategy.forecast_next_day.writer).

The row contract is the pydantic ForecastRow — the strategy.forecast_
next_day table's columns verbatim (typed payloads cross the module
boundary, ``model_dump()`` at the write boundary). Two row kinds share
the grain:

  - the DECISION row (trigger_no 0): what the singleton strategy would
    decide under the σ scenario — its action, confidence, kernel state
    and scores, the execution reading, the ``__MIX__`` evidence and the
    :class:`ModelConfig` snapshot it was made under;
  - a CONSTITUENT row (trigger_no 1..n): one picked-up family event
    that fed the gate that day, with its breach evidence and its gate
    share / contribution.

Rows upsert through the shared ``bulk_upsert_async`` helper (the
table's full PK as the conflict keys — a re-run of the same anchor
overwrites in place); the pre-write purges ride ForecastFetch.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Callable, Mapping, Optional, Sequence

from asyncpg import Connection
from pydantic import BaseModel, ConfigDict, Field

from _common.labels import (
    ACTION_CODE,
    FORECAST_DIRECTION_CODE,
    SEC_TYPE_CODE,
    SIGNAL_SUB_TYPE_CODE,
    SIGNAL_TYPE_CODE,
)

from strategy.forecast_next_day import (
    FORECAST_LOGIC_VERSION,
    FORECAST_TABLE,
)
from strategy.factors_and_algos._algo.tuning import (
    SIGNAL_CONFIDENCE_THRESHOLD,
)
from strategy.factors_and_algos._kernel.gate_dims import (
    KIND_COMPOUNDING,
    KIND_CUSTOM_RULE,
    gate_family_names,
    parse_gate_dim,
)
from strategy.forecast_next_day.decision import ScenarioDecision
from strategy.forecast_next_day.evaluation import (
    FamilyEvent,
    evaluable_families,
)
from strategy.forecast_next_day.scenarios import ScenarioSpec
from strategy.singleton_trading import STRATEGY_PARAMS

# the table's full PK (bulk_upsert's conflict keys)
FORECAST_PK = [
    "anchor_date", "sec_type", "code", "direction", "sigma_mult",
    "trigger_no",
]


def _dim_evaluable(name: str, evaluable: Callable[[str], bool]) -> bool:
    """A gate dim's scenario-evaluability — a family reads its own; an
    INDIVIDUAL CUSTOM RULE never (the rules read the day's turnover /
    range / breadth — nothing a projected close derives); a CO-FIRE dim
    rides its bearer family (its synthetic signal IS the family's on a
    co-fire day-side)."""
    if ":" not in name:
        return bool(evaluable(name))
    dim = parse_gate_dim(name)
    if dim is None:
        return False
    if dim.kind == KIND_CUSTOM_RULE:
        return False
    if dim.kind == KIND_COMPOUNDING:
        return bool(evaluable(dim.family))
    return bool(evaluable(name))


class FamilyWeight(BaseModel):
    """One gate DIM of a model config (2026-12-15: the gate blends DIMS
    — the families plus the individual custom rules and the co-fire dims
    the kernel names): its kernel weight, its share of the gate's weight
    total, and whether the forecast can evaluate it on a synthetic day
    FOR THE CODE (``ModelConfig.for_inputs_through`` reads it off the
    code's own active cells: a family whose trigger does not derive from
    the close — or that has no close-derivable cell on this code — stays
    outside every scenario; an individual custom rule is never
    close-derivable, a co-fire dim rides its bearer family)."""

    name: str
    weight: float
    share: float
    evaluable: bool


class ModelConfig(BaseModel):
    """The model config a forecast decision was made under — what the
    page shows beside an action (user-directed 2026-12-14 "on UI
    Forecast should see the model config what the constituent factors
    are in use that activate the buy/sell action"): the code's resolved
    kernel, the engine's gates, the provenance of the ``algo_configs``
    row it resolved from, and the gate's families."""

    strategy_name: str
    #: the resolved kernel as a run's params carry it
    #: (``KernelParams.params_dump``: gate, history, amplify, the
    #: continuous dims, the normalization)
    kernel: dict
    conf_threshold: float
    min_holding_period: int
    params_version: Optional[int] = None
    #: ``algo_configs`` provenance (the trained / default row the kernel
    #: resolved from) — the run's own ``config_source`` stamp
    config_source: Optional[dict] = None
    families: list[FamilyWeight] = []
    #: the DECISION LOGIC version the forecast ran under
    #: (:data:`~strategy.forecast_next_day.FORECAST_LOGIC_VERSION`) —
    #: part of the decision identity, so a row made under an older
    #: evaluation logic is re-forecast by the next pass
    logic: int = FORECAST_LOGIC_VERSION
    #: THE INPUTS HORIZON — the last bar whose family events + trend the
    #: analysis_signals step had recorded for the code when the decision
    #: was made, capped at the anchor (the debt scope: the anchor — its
    #: families carry no stored events). Part of the decision identity:
    #: a run between a bar's landing and the tier's next pass decides on
    #: a frame one bar behind, and is re-forecast once the tier catches
    #: up though anchor and kernel are unchanged (``None`` only on a
    #: config that has not been stamped for a code — never stored).
    inputs_through: Optional[date] = None
    #: THE TRIGGER READINGS of the decision's synthetic bar (the
    #: Model-config-trigger UI's data; never part of the decision
    #: identity — ``same_decision`` compares the kernel + gates only):
    #: the history kernel's lag-day readings, per descriptor per lag day
    #: the buy / sell reading (``{desc: {str(lag): {buy, sell}}}``;
    #: empty when the history is off — it read nothing),
    history_readings: Optional[dict] = None
    #: the continuous dims' reference readings — the analysis valuation /
    #: risk curves' as-of own-history rank the synthetic bar carries
    #: forward, under the dotted registry names (``{dim: rank}``),
    dim_readings: Optional[dict] = None
    #: and the position level entering the synthetic bar — the SIMPLIFIED
    #: walk: since the last sell (a full exit, the book resets to zero)
    #: the buys accumulated on the 100 base (one full-confidence BUY =
    #: 100 units). Not the kernel's reference walk — the trigger
    #: display's reading
    position_level: Optional[float] = None

    @classmethod
    def of(
        cls, strategy_name: str, params: Mapping, kernel,
        selection: Sequence[str], evaluable: Callable[[str], bool],
    ) -> "ModelConfig":
        """The snapshot of one resolved run config over the gate's DIMS:
        the family dims (an EMPTY gate map the naive gate — every FAMILY
        dim of the selection at unit weight; one the map does not name is
        out of the gate at weight 0; a rules-only family such as custom
        carries none since "remove custom (netted)") plus the dim keys
        the kernel names (the individual custom rules ``custom:<sub_type>``
        — never close-derivable — and the co-fire dims
        ``compounding:<family>`` — evaluable exactly when their bearer
        family is). The shares read over the DIM total (the family dims'
        alone when no dim is named)."""
        weights, dim_keys = kernel.gate_dim_weights_of(list(selection))
        total = float(sum(weights.values()))
        names = gate_family_names(selection) + dim_keys
        families = [
            FamilyWeight(
                name=name, weight=weights.get(name, 0.0),
                share=(weights.get(name, 0.0) / total) if total > 0.0 else 0.0,
                evaluable=_dim_evaluable(name, evaluable),
            )
            for name in names
        ]
        source = params.get("config_source")
        version = params.get("params_version")
        # the EFFECTIVE gates: a trained row's keys when it carries them,
        # else the engine's own defaults (what the blend reads)
        threshold = params.get("conf_threshold", SIGNAL_CONFIDENCE_THRESHOLD)
        return cls(
            strategy_name=strategy_name,
            kernel=dict(params.get("kernel") or {}),
            conf_threshold=float(threshold or SIGNAL_CONFIDENCE_THRESHOLD),
            min_holding_period=int(
                params.get("min_holding_period")
                or STRATEGY_PARAMS["min_holding_period"]),
            params_version=(int(version) if version is not None else None),
            config_source=(dict(source) if isinstance(source, dict) else None),
            families=families,
            logic=FORECAST_LOGIC_VERSION,
        )

    def for_inputs_through(
        self, through: date, cells: Optional[Sequence[dict]] = None,
    ) -> "ModelConfig":
        """The snapshot stamped for ONE code: the inputs horizon its
        decision could see (the config is built per kernel group; the
        horizon is per code), and — given the code's active rule cells —
        each gate dim's scenario-evaluability read off THOSE cells
        (``evaluation.evaluable_families``): a family with no
        close-derivable cell on the code is "n/a" there even when the
        family is evaluable elsewhere (a co-fire dim rides its bearer
        family; an individual custom rule is never close-derivable).
        Without cells (the debt scope — every family replays) the
        group's flags stand."""
        config = self.model_copy(update={"inputs_through": through})
        if cells is None:
            return config
        evaluable = evaluable_families(cells)
        return config.model_copy(update={
            "families": [
                f.model_copy(update={
                    "evaluable": _dim_evaluable(f.name, evaluable.__contains__),
                })
                for f in config.families
            ],
        })

    def identity(self) -> str:
        """The canonical text of WHAT DECIDES: the decision logic version
        + the kernel + the two engine gates + the inputs horizon. Two
        configs with the same identity make the same decision on the same
        signals — the incremental skip compares a stored decision's
        config against the code's current one by it (a retrain
        re-forecasts an unchanged anchor; a new default config_version
        stamp alone does not; a logic bump re-forecasts everything once;
        a tier that has caught up a bar re-forecasts the codes it had
        lagged)."""
        return json.dumps({
            "logic": self.logic,
            "kernel": self.kernel,
            "conf_threshold": self.conf_threshold,
            "min_holding_period": self.min_holding_period,
            "inputs_through": (
                self.inputs_through.isoformat()
                if self.inputs_through else None),
        }, sort_keys=True, separators=(",", ":"), default=str)

    @staticmethod
    def same_decision(stored_json: Optional[str],
                      current: "ModelConfig") -> bool:
        """True when a stored decision row's config makes the same
        decisions as ``current`` (None / a legacy row's NULL / a row of
        an older logic version never does)."""
        if not stored_json:
            return False
        try:
            stored = json.loads(stored_json) if isinstance(
                stored_json, str) else dict(stored_json)
            stored_identity = json.dumps({
                "logic": stored.get("logic"),
                "kernel": stored.get("kernel"),
                "conf_threshold": stored.get("conf_threshold") or 0.0,
                "min_holding_period": stored.get("min_holding_period") or 0,
                "inputs_through": stored.get("inputs_through"),
            }, sort_keys=True, separators=(",", ":"), default=str)
        except (TypeError, ValueError):
            return False
        return stored_identity == current.identity()


class ForecastRow(BaseModel):
    """One strategy.forecast_next_day row.

    trigger_no 0 is the scenario DECISION row; 1..n carry one
    constituent family event each. The scenario constants are
    denormalized on every row."""

    # pydantic reserves the bare ``model_config`` name for its own
    # config: the column rides the field under an alias, and the writer
    # dumps ``by_alias`` — the DB payload keeps the table's column name.
    model_config = ConfigDict(populate_by_name=True)

    anchor_date: date
    sec_type: int
    code: str
    direction: int
    sigma_mult: int
    trigger_no: int
    base_close: float
    sigma_20d_pct: float
    forecast_close: float
    forecast_change_pct: float
    # -- the strategy's decision (trigger_no 0) ------------------------
    action: Optional[int] = None
    confidence: Optional[float] = None
    kernel_state: Optional[int] = None
    gate_score: Optional[float] = None
    hist_score: Optional[float] = None
    kernel_scale: Optional[float] = None
    position_open: Optional[bool] = None
    would_execute: Optional[bool] = None
    signal_reason: Optional[str] = None
    #: the table's ``model_config`` column (the ModelConfig snapshot's
    #: JSON text; NULL on the pre-2026-12-14 rows)
    model_config_json: Optional[str] = Field(
        default=None, alias="model_config")
    # -- one constituent family event (trigger_no > 0) ------------------
    signal_type: Optional[int] = None
    signal_sub_type: Optional[int] = None
    signal_value: Optional[float] = None
    signal_threshold: Optional[float] = None
    signal_excess_pct: Optional[float] = None
    confidence_bp: Optional[int] = None
    gate_weight: Optional[float] = None
    contribution: Optional[float] = None
    # -- the day context --------------------------------------------------
    trend_state: Optional[int] = None
    regime_state: Optional[int] = None
    strategy_name: str
    # the run-time stamp — carried in the payload so the shared upsert's
    # DO UPDATE refreshes it on every re-registration of the anchor
    # (created_at stays the DB default: the FIRST registration only)
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
    )

    @classmethod
    def _scenario(cls, spec: ScenarioSpec, sec_type: int,
                  strategy_name: str) -> dict:
        return dict(
            anchor_date=spec.anchor_date,
            sec_type=sec_type,
            code=spec.code,
            direction=FORECAST_DIRECTION_CODE[spec.direction],
            sigma_mult=spec.sigma_mult,
            base_close=round(spec.base_close, 4),
            sigma_20d_pct=round(spec.sigma_20d * 100.0, 8),
            forecast_close=round(spec.forecast_close, 4),
            forecast_change_pct=round(spec.forecast_change_pct, 8),
            strategy_name=strategy_name,
        )

    @classmethod
    def decision(
        cls, spec: ScenarioSpec, sec_type: int, strategy_name: str,
        verdict: ScenarioDecision, model_config_json: str,
        trend_state: int, regime_state: int,
    ) -> "ForecastRow":
        """The trigger_no 0 row — the singleton strategy's verdict under
        the scenario (the scenario registers even when it decides
        nothing)."""
        return cls(
            **cls._scenario(spec, sec_type, strategy_name),
            trigger_no=0,
            action=(ACTION_CODE[verdict.action]
                    if verdict.action is not None else None),
            confidence=verdict.confidence,
            kernel_state=verdict.kernel_state,
            gate_score=verdict.gate_score,
            hist_score=verdict.hist_score,
            kernel_scale=verdict.kernel_scale,
            position_open=verdict.position_open,
            would_execute=verdict.would_execute,
            signal_reason=verdict.signal_reason,
            model_config_json=model_config_json,
            trend_state=trend_state,
            regime_state=regime_state,
        )

    @classmethod
    def constituent(
        cls, spec: ScenarioSpec, sec_type: int, strategy_name: str,
        trigger_no: int, event: FamilyEvent, gate_weight: float,
    ) -> "ForecastRow":
        """One constituent row (trigger_no >= 1): a picked-up family
        event of the scenario day and what it added to the gate."""
        signed = event.signal
        return cls(
            **cls._scenario(spec, sec_type, strategy_name),
            trigger_no=trigger_no,
            signal_type=SIGNAL_TYPE_CODE[event.type_key],
            signal_sub_type=SIGNAL_SUB_TYPE_CODE[event.signal_sub_type],
            action=ACTION_CODE[event.action],
            signal_value=event.signal_value,
            signal_threshold=event.signal_threshold,
            signal_excess_pct=event.signal_excess_pct,
            confidence_bp=event.confidence_bp,
            confidence=round(event.magnitude, 4),
            gate_weight=round(gate_weight, 4),
            contribution=round(gate_weight * signed, 4),
            trend_state=event.trend_state,
            regime_state=event.regime_state,
        )


class ForecastWriter:
    """The register's upsert (the purges are ForecastFetch's)."""

    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    async def upsert(self, rows: Sequence) -> int:
        """Upsert the rows on the table's full PK (a re-run of the same
        anchor overwrites in place). Returns the row count."""
        from _common.db_commons import bulk_upsert_async
        if not rows:
            return 0
        await bulk_upsert_async(
            self._conn, FORECAST_TABLE,
            # by_alias: the model-config column keeps its table name
            [r.model_dump(by_alias=True) for r in rows],
            key_columns=FORECAST_PK,
        )
        return len(rows)


__all__ = ["FORECAST_PK", "FamilyWeight", "ForecastRow",
           "ForecastWriter", "ModelConfig"]
