"""ForecastService + ForecastSyncRunner — the singleton strategy's own
σ-scenario test and the run's hook into it
(strategy.forecast_next_day.sync).

THE FORECAST IS THE STRATEGY'S OWN (2026-12-14, user-directed "refactor
so that the signal is actual from strategy singleton, i.e., strategy
singleton daily incremental run will also test the diff 6 std scenarios
as assumed next day, and record the result to forecast; ensure daily
task is updated to do so, and on UI Forecast should see the model config
what the constituent factors are in use that activate the buy/sell
action; refactor the whole forecast logic"). Until that date the
forecast evaluated the RULES-era rule cells on its own and read the
nightly run's stored position state; now one pass — the tail hook of
every ``strategy.singleton_trading`` run of the nightly portfolio
(:class:`ForecastSyncRunner`, the ``PortfolioSyncRunner`` precedent) or
the ``strategy.forecast_next_day`` CLI (the nightly tier's safety-net
pass / the page's Run Forecast button) — decides each σ scenario the
way the strategy itself would:

THE DAILY SCOPE IS THE WATCH LIST (2026-12-16, user-directed "do
selected run only from watch list; ... set up a weekly task to run full
other codes on weekend"): the hook narrows each sec_type's run codes to
the ``strategy.watch_list`` rows of that sec_type and the nightly
tier's safety-net steps pass ``--codes watch`` — the full universe
re-forecasts once a week in the Saturday ``strategy_weekend`` tier's
standalone ``strategy.forecast_next_day`` steps (plain incremental, no
purge). Measured 2026-12-15: a full-universe pass is minutes (index 494
codes 1m38s–2m18s, stock important 355 codes 1m53s–3m59s, debt 79 codes
~27s, all-current no-op ~3s) — the split buys a leaner nightly chain
and watched codes that refresh in seconds, at the price of non-watched
codes' anchors lagging up to a week (the page flags the lag).

  1. THE STRATEGY'S FRAME — :class:`~strategy.forecast_next_day.
     strategy_frames.StrategyFrameReader` resolves each code's kernel
     (the run's own Phase-2 grouping) and reads the collector's own
     fetch + apply: every family's normalized signal on every real bar,
     the continuous dims' curves.
  2. THE SYNTHETIC DAY'S EVENTS — the scenario-evaluable families'
     picked-up events at the projected close (``evaluation``: the cell
     fire → the engines' carve → the episode first-day K-absorb → the
     pickup's lowest sub type → the own-history rank).
  3. THE DECISION — the REAL kernel blend over the real frame plus the
     synthetic row, the engine's dust filter and its execution gate
     (``decision``); the ``__MIX__`` evidence and a :class:`ModelConfig`
     snapshot ride the decision row.

The debt scope rides the same path: its three Roof/Floor rules are the
families, their synthetic-day fires the events (flat ±100 — the debt
algos record no evidence), the blend and the book the same.

INCREMENTAL: a code is skipped when its registered anchor IS its current
anchor AND its decision rows were made under the code's current model
config (``ModelConfig.same_decision`` — the decision logic version and
the INPUTS HORIZON are part of that identity) — so a new bar, a legacy
row of the retired logic, a retrain, a bump of ``FORECAST_LOGIC_VERSION``
(a change in HOW a scenario is decided), or a signals tier that has
recorded a bar it had not, re-forecasts the code; ``--force``
re-forecasts the whole scope after the scope purge. The hook never uses
the scope purge: it rewrites each code's CURRENT anchor through the
narrow ``purge_anchors`` write, leaving the earlier anchors — the
forecast history — alone.

THE INPUTS HORIZON. The strategy's frame carries the events the
``analysis_signals`` step RECORDED — a run between a bar's landing and
that step's next pass (an evening UI run; the nightly chain is ordered
after it) sees a frame one bar behind the anchor, and the trend too.
Such a decision is exactly what the strategy itself would decide at
that moment, so it registers — stamped with the horizon it could see
(``ModelConfig.inputs_through``, the code's latest ``trend_days`` date,
capped at the anchor; shown on the page when it lags) — and the next
pass after the tier catches up re-registers it. The volatility panel
(another step) is the one lagging input that is close-derivable:
``values.VolPanelGap`` extends it to the anchor by the panel's own
formulas, so the volatility bars, the episode K-window's last row and
the ewma seed never stop a row early.

Every run of the nightly portfolio re-reads the signal path for its
WHOLE scope, whether or not the incremental planner found a code's run
up to date: the forecast depends on the current rule cells, event
history and kernel, never on a stored run.
"""
from __future__ import annotations

import logging
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence

from asyncpg import Connection

from _common.code_scope import WATCH_CODES, CodeScope
from _common.df_utils import host_array
from _common.labels import ACTION_CODE, SEC_TYPE_CODE, TREND_CODE

from strategy._trading.constants import DEFAULT_FAULT_TOLERANCE
from strategy.forecast_next_day import SCENARIO_FAMILIES
from strategy.forecast_next_day.debt_forecast import (
    DebtForecastEvaluator,
    DebtSigmaLadder,
    fetch_debt_curve_contexts,
)
from strategy.forecast_next_day.decision import (
    ScenarioDecisionBlender,
)
from strategy.forecast_next_day.evaluation import (
    EpisodeGate,
    FamilyEvent,
    ForecastCellEvaluator,
    OwnHistoryRanker,
    RecentBreachScanner,
    ScenarioBars,
    pick_events,
)
from strategy.forecast_next_day.fetch import ForecastFetch
from strategy.forecast_next_day.scenarios import SigmaLadder
from strategy.forecast_next_day.strategy_frames import (
    StrategyFrameBatch,
    StrategyFrameReader,
)
from strategy.forecast_next_day.strategy_link import NightlyPortfolio
from strategy.forecast_next_day.values import ScenarioValues, VolPanelGap
from strategy.forecast_next_day.writer import (
    ForecastRow,
    ForecastWriter,
    ModelConfig,
)

logger = logging.getLogger(__name__)

#: The trend-aware K-absorb's lookback behind a batch's earliest anchor.
_TREND_LOOKBACK = timedelta(days=31)


def _new_stats(sec_type: str) -> dict:
    return {
        "sec_type": sec_type, "codes": 0, "skipped": 0, "rows": 0,
        "scenarios": 0, "decisions": 0, "events": 0, "buy": 0,
        "sell": 0, "blocked_sells": 0, "fired": {},
        # the codes decided while the signals tier lagged their anchor
        "lagging_inputs": 0,
    }


def _decision_config_json(base_config, decision) -> str:
    """One decision's model config JSON — the code's resolved config
    with THE TRIGGER READINGS its synthetic bar stamped in (the history
    kernel's lag-day readings, the continuous dims' reference ranks and
    the simplified position level; the Model-config-trigger UI's data —
    never part of the decision identity)."""
    return base_config.model_copy(update={
        "history_readings": decision.history_readings,
        "dim_readings": decision.dim_readings,
        "position_level": decision.position_level,
    }).model_dump_json()


class ForecastService:
    """The strategy's σ-scenario test for a scope — the one
    implementation the CLI (``__main__``) and the singleton run's hook
    (:class:`ForecastSyncRunner`) drive, on a caller-owned connection."""

    def __init__(
        self,
        conn: Connection,
        *,
        selection: Mapping[str, float],
        fault_tolerance: float = DEFAULT_FAULT_TOLERANCE,
        kernel_overrides: Optional[dict] = None,
    ) -> None:
        self.conn = conn
        self.fetch = ForecastFetch(conn)
        self.writer = ForecastWriter(conn)
        self.reader = StrategyFrameReader(
            conn, selection=selection, fault_tolerance=fault_tolerance,
            kernel_overrides=kernel_overrides,
        )

    # ------------------------------------------------------------------
    @staticmethod
    def _cap(anchor: date, horizon: Optional[date]) -> date:
        """The anchor the strategy run can decide on: never past the
        analysis horizon the runner caps its bars at."""
        return anchor if horizon is None or horizon >= anchor else horizon

    @staticmethod
    def _evaluable(sec_type: str):
        """Which of the gate's families a synthetic day can evaluate."""
        if sec_type == "debt":
            return lambda family: True
        return lambda family: family in SCENARIO_FAMILIES

    # ------------------------------------------------------------------
    async def forecast(
        self, sec_type: str, codes: Sequence[str], *, force: bool = False,
        archive_codes: Optional[Sequence[str]] = None,
    ) -> dict:
        """Decide the six σ scenarios for ``codes`` and register them.

        ``force`` re-forecasts the whole scope after the scope purge
        (the CLI's ``--force``); the default skips the codes whose
        current anchor is already registered under their current model
        config and rewrites each other code's current anchor.
        ``archive_codes`` (the CLI's ``--archive`` — the
        strategy.forecast_next_day.archive frontier plan, user-directed
        2026-12-16) DEFEAT the anchor-current skip for exactly those
        codes: their registered anchor is behind the source event
        frontier, so they re-forecast however current the skip thinks
        them. The plan never purges — the narrow current-anchor rewrite
        below is the only delete, exactly as in a plain run."""
        started = time.perf_counter()
        conn = self.conn
        fetch = self.fetch
        stats = _new_stats(sec_type)
        scope = sorted(set(codes))
        if not scope:
            return stats

        # 1. the anchors — the last bar the strategy can decide on
        horizon = await fetch.fetch_analysis_horizon(sec_type)
        contexts: dict = {}
        closes_by_code: dict = {}
        anchors: Dict[str, date] = {}
        if sec_type == "debt":
            contexts = await fetch_debt_curve_contexts(conn, scope)
            anchors = {
                code: self._cap(ctx.anchor_date, horizon)
                for code, ctx in contexts.items() if ctx.yields
            }
        else:
            closes_by_code = await fetch.fetch_closes(sec_type, scope)
            anchors = {
                code: self._cap(dates[-1], horizon)
                for code, (dates, _closes) in closes_by_code.items()
                if dates
            }
        if not anchors:
            logger.warning("no close history for the run's codes — done")
            return stats

        # 2. each code's resolved kernel (the strategy run's own grouping)
        groups = await self.reader.kernel_groups(sec_type, sorted(anchors))

        # 3. the inputs horizon — the last bar the signals tier has
        #    recorded for each code (the decision identity's third leg)
        tier_horizon: Dict[str, date] = {}
        if sec_type != "debt":
            tier_horizon = await fetch.fetch_tier_horizon(
                sec_type, sorted(anchors), max(anchors.values()))
        through = {
            code: self._inputs_through(
                anchors[code], tier_horizon.get(code))
            for code in anchors
        }
        lagging = sorted(c for c in anchors if through[c] < anchors[c])
        stats["lagging_inputs"] = len(lagging)
        if lagging:
            logger.warning(
                "inputs horizon: %d of %d code(s) sit past their signals "
                "tier (analysis events + trend recorded through %s, "
                "latest anchor %s) — the run between a bar's landing and "
                "the tier's next pass; the pass after it re-forecasts them",
                len(lagging), len(anchors), through[lagging[0]],
                max(anchors.values()))

        # 4. the incremental skip (--archive defeats it for the plan's
        # codes only — their registered anchor is behind the source
        # event frontier; user-directed 2026-12-16)
        existing = (
            {} if force
            else await fetch.fetch_existing_anchors(sec_type, sorted(anchors))
        )
        archive_set = set(archive_codes or ())
        if archive_set:
            logger.info(
                "archive plan: %d stale code(s) re-forecast past the "
                "anchor-current skip", len(archive_set))
        evaluable = self._evaluable(sec_type)
        todo_groups: List[tuple] = []
        for params, kernel, group_codes in groups:
            model_config = ModelConfig.of(
                self.reader.strategy_name, params, kernel,
                self.reader.selection, evaluable,
            )
            anchored = [code for code in group_codes if code in anchors]
            todo = [
                code for code in anchored
                if force or code in archive_set or not self._is_current(
                    existing.get(code), anchors[code],
                    model_config.for_inputs_through(through[code]))
            ]
            stats["skipped"] += len(anchored) - len(todo)
            if todo:
                todo_groups.append((params, kernel, todo, model_config))
        stats["codes"] = sum(len(g[2]) for g in todo_groups)
        logger.info(
            "anchors: %d code(s) with data, %d to forecast (%d current, "
            "skipped)", len(anchors), stats["codes"], stats["skipped"],
        )
        if not todo_groups:
            return stats

        if force:
            await fetch.purge_scope(
                sec_type, sorted(c for g in todo_groups for c in g[2]))

        # 5. the strategy's frames + the scenario decisions, batch by batch
        for params, kernel, todo, model_config in todo_groups:
            async for batch in self.reader.read(
                    sec_type, (params, kernel, todo), horizon=horizon):
                if sec_type == "debt":
                    rows = self._forecast_debt_batch(
                        batch, contexts, anchors, through, params, kernel,
                        model_config)
                else:
                    rows = await self._forecast_equity_batch(
                        batch, closes_by_code, anchors, through, params,
                        kernel, model_config)
                written = sorted({r.code for r in rows})
                if written and not force:
                    # the CURRENT anchor only — earlier anchors (the
                    # forecast history) survive
                    await fetch.purge_anchors(
                        sec_type, written, [anchors[c] for c in written])
                await self.writer.upsert(rows)
                self._tally(stats, rows)

        stats["seconds"] = round(time.perf_counter() - started, 1)
        return stats

    @staticmethod
    def _inputs_through(
        anchor: date, tier_date: Optional[date]) -> date:
        """The horizon of the analysis inputs a decision can see, capped
        at the anchor: the signals tier's last recorded bar for the code
        — the frame's real events and the trend both stop there. A code
        the tier has not touched (no trend row) reads as the anchor: its
        frame is what it is."""
        if tier_date is None or tier_date >= anchor:
            return anchor
        return tier_date

    @staticmethod
    def _is_current(prior, anchor: date, model_config: ModelConfig) -> bool:
        """The incremental skip: the code's registered anchor IS this
        anchor and its decision rows were made under the same model
        config — the config stamped with the code's inputs horizon."""
        return (prior is not None and prior.anchor_date == anchor
                and ModelConfig.same_decision(
                    prior.model_config, model_config))

    @staticmethod
    def _tally(stats: dict, rows: Sequence) -> None:
        for r in rows:
            if r.trigger_no == 0:
                stats["scenarios"] += 1
                if r.action is not None:
                    stats["decisions"] += 1
                    stats["buy" if r.action == ACTION_CODE["buy"] else "sell"] += 1
                    if r.would_execute is False:
                        stats["blocked_sells"] += 1
            else:
                stats["events"] += 1
        stats["rows"] += len(rows)

    # ------------------------------------------------------------------
    # Equity scopes (index / etf / stock)
    # ------------------------------------------------------------------
    async def _forecast_equity_batch(
        self, batch: StrategyFrameBatch, closes_by_code: Mapping,
        anchors: Mapping[str, date], through: Mapping[str, date],
        params: Mapping, kernel, model_config: ModelConfig,
    ) -> List[ForecastRow]:
        fetch = self.fetch
        sec_type = batch.sec_type
        codes = [c for c in batch.codes
                 if c in anchors and batch.frame_of(c) is not None]
        if not codes:
            return []
        # the cells + the day context are AS OF each code's anchor (the
        # confidence base is anchored) — read per anchor group
        cells: dict = {}
        trends: dict = {}
        regimes: dict = {}
        by_anchor: dict = {}
        for code in codes:
            by_anchor.setdefault(anchors[code], []).append(code)
        for anchor, group in sorted(by_anchor.items()):
            cells.update(await fetch.fetch_active_cells(sec_type, group, anchor))
            trend, regime = await fetch.fetch_day_context(
                sec_type, group, anchor)
            trends.update(trend)
            regimes.update(regime)
        reads = {
            "cells": cells, "trends": trends, "regimes": regimes,
            "rsi": await fetch.fetch_rsi_history(sec_type, codes),
            "momentum": await fetch.fetch_momentum_history(sec_type, codes),
            "vol": await fetch.fetch_vol_history(sec_type, codes),
            "mf": await fetch.fetch_money_flow_history(sec_type, codes),
            "ema": await fetch.fetch_ema_history(sec_type, codes),
            "mf_inputs": await fetch.fetch_money_flow_inputs(sec_type, codes),
            "recent_trends": await fetch.fetch_recent_trends(
                sec_type, codes,
                min(anchors[c] for c in codes) - _TREND_LOOKBACK),
            "pools": {},
        }
        flat = await fetch.fetch_event_confidences(
            sec_type, codes, list(SCENARIO_FAMILIES))
        for (code, family, action), values in flat.items():
            reads["pools"].setdefault(code, {})[(family, action)] = values

        sec_code = SEC_TYPE_CODE[sec_type]
        strategy_name = self.reader.strategy_name
        rows: List[ForecastRow] = []
        for code in codes:
            rows.extend(self._forecast_equity_code(
                code, batch, params, kernel, model_config,
                closes_by_code.get(code, ([], [])), anchors[code],
                through.get(code), reads, sec_code, strategy_name))
        return rows

    def _forecast_equity_code(
        self, code: str, batch: StrategyFrameBatch, params: Mapping,
        kernel, model_config: ModelConfig, closes: tuple, anchor: date,
        inputs_through: Optional[date], reads: Mapping, sec_code: int,
        strategy_name: str,
    ) -> List[ForecastRow]:
        frame = batch.frame_of(code)
        dates, prices = closes
        # The ladder ends at the strategy frame's own last bar (the run
        # and the forecast anchor on the same row).
        frame_last = host_array(frame["date"])[-1].astype("datetime64[D]").item()
        if frame_last < anchor:
            anchor = frame_last
        if inputs_through is None or inputs_through > anchor:
            inputs_through = anchor
        n = sum(1 for d in dates if d <= anchor)
        dates, prices = dates[:n], prices[:n]
        cells = reads["cells"].get(code, [])
        base_config = model_config.for_inputs_through(inputs_through, cells)
        specs = SigmaLadder().scenarios(code, anchor, prices)
        if not specs:
            logger.warning(
                "[%s] underivable σ ladder (%d closes) — skipped",
                code, len(prices),
            )
            return []

        trend = reads["trends"].get(code)
        regime = reads["regimes"].get(code, 0)
        # the volatility panel reaches the anchor even when its own
        # analysis step has not run since the bar landed (values.
        # VolPanelGap derives the missing rows off the close ladder)
        vol = VolPanelGap(dates, prices).fill(reads["vol"].get(code), anchor)
        bars = ScenarioBars.build(
            cells, reads["rsi"].get(code), reads["momentum"].get(code),
            vol, reads["mf"].get(code))
        ewma = [
            v for v in (vol or ((), {}))[1].get("ewma_vol", [])
            if v is not None
        ]
        e12, e26 = reads["ema"].get(code, ([], []))
        values = ScenarioValues(
            prices, e12, e26, ewma[-1] if ewma else None,
            mf_rows=reads["mf_inputs"].get(code))
        evaluator = ForecastCellEvaluator(cells, bars, trend, regime)
        scanner = RecentBreachScanner(
            closes=dates, prices=prices,
            rsi=reads["rsi"].get(code), momentum=reads["momentum"].get(code),
            volatility=vol,
            money_flow=reads["mf"].get(code),
            trends=reads["recent_trends"].get(code, []),
        )
        gate = EpisodeGate(scanner, trend)
        ranker = OwnHistoryRanker(kernel.normalize,
                                  reads["pools"].get(code, {}),
                                  anchor=anchor)
        blender = ScenarioDecisionBlender(
            frame, batch.families, params, kernel,
            reason_fn=batch.reason_fn)

        context_trend = trend if trend is not None else TREND_CODE["unknown"]
        rows: List[ForecastRow] = []
        for spec in specs:
            fired = evaluator.evaluate(values, spec.forecast_close)
            events = pick_events(
                gate.first_days(evaluator.carve(fired)), ranker)
            usable = {family: event for family, event in events.items()
                      if family in batch.families}
            decision = blender.decide(
                anchor + timedelta(days=1), spec.forecast_close,
                {family: event.signal for family, event in usable.items()})
            rows.append(ForecastRow.decision(
                spec, sec_code, strategy_name, decision,
                _decision_config_json(base_config, decision),
                context_trend, regime))
            order = {family: i for i, family in enumerate(batch.families)}
            for trigger_no, (family, event) in enumerate(
                    sorted(usable.items(), key=lambda kv: order[kv[0]]),
                    start=1):
                rows.append(ForecastRow.constituent(
                    spec, sec_code, strategy_name, trigger_no, event,
                    decision.gate_shares.get(family, 0.0)))
        return rows

    # ------------------------------------------------------------------
    # The debt scope
    # ------------------------------------------------------------------
    def _forecast_debt_batch(
        self, batch: StrategyFrameBatch, contexts: Mapping,
        anchors: Mapping[str, date], through: Mapping[str, date],
        params: Mapping, kernel, model_config: ModelConfig,
    ) -> List[ForecastRow]:
        sec_code = SEC_TYPE_CODE[batch.sec_type]
        strategy_name = self.reader.strategy_name
        rows: List[ForecastRow] = []
        for code in batch.codes:
            ctx = contexts.get(code)
            frame = batch.frame_of(code)
            if ctx is None or frame is None:
                continue
            rows.extend(self._forecast_debt_code(
                code, ctx, frame, batch, params, kernel, model_config,
                anchors.get(code, ctx.anchor_date), through.get(code),
                sec_code, strategy_name))
        return rows

    def _forecast_debt_code(
        self, code: str, ctx, frame, batch: StrategyFrameBatch,
        params: Mapping, kernel, model_config: ModelConfig, anchor: date,
        inputs_through: Optional[date], sec_code: int, strategy_name: str,
    ) -> List[ForecastRow]:
        frame_last = host_array(frame["date"])[-1].astype("datetime64[D]").item()
        if frame_last < anchor:
            anchor = frame_last
        if inputs_through is None or inputs_through > anchor:
            inputs_through = anchor
        base_config = model_config.for_inputs_through(inputs_through)
        specs = DebtSigmaLadder().scenarios(code, anchor, ctx.yields)
        if not specs:
            logger.warning(
                "[%s] underivable yield σ ladder (%d rows) — skipped",
                code, len(ctx.yields))
            return []
        evaluator = DebtForecastEvaluator(ctx)
        blender = ScenarioDecisionBlender(
            frame, batch.families, params, kernel,
            reason_fn=batch.reason_fn)
        rows: List[ForecastRow] = []
        for spec in specs:
            events = {
                sig.signal_sub_type: FamilyEvent(
                    family=sig.signal_sub_type,
                    signal_type="debt_rf",   # the rules are debt_rf's sub types
                    signal_sub_type=sig.signal_sub_type,
                    action=sig.action, confidence_bp=sig.confidence_bp,
                    signal_value=sig.signal_value,
                    signal_threshold=sig.signal_threshold,
                    signal_excess_pct=sig.signal_excess_pct,
                    magnitude=100.0,        # the debt algos' flat replay
                    trend_state=sig.trend_state, regime_state=sig.regime_state,
                )
                for sig in evaluator.evaluate(spec.forecast_close)
                if sig.signal_sub_type in batch.families
            }
            decision = blender.decide(
                anchor + timedelta(days=1), spec.forecast_close,
                {family: event.signal for family, event in events.items()})
            rows.append(ForecastRow.decision(
                spec, sec_code, strategy_name, decision,
                _decision_config_json(base_config, decision),
                evaluator.trend_state, evaluator.regime_state))
            order = {family: i for i, family in enumerate(batch.families)}
            for trigger_no, (family, event) in enumerate(
                    sorted(events.items(), key=lambda kv: order[kv[0]]),
                    start=1):
                rows.append(ForecastRow.constituent(
                    spec, sec_code, strategy_name, trigger_no, event,
                    decision.gate_shares.get(family, 0.0)))
        return rows


class ForecastSyncRunner:
    """The singleton run's forecast hook: after a run of the nightly
    portfolio, decide the σ scenarios for the run's whole scope (the
    module docstring holds the contract). Runs on the caller's
    connection; nothing here closes it."""

    def __init__(
        self, conn: Connection, repo_root: Optional[Path] = None,
    ) -> None:
        self._conn = conn
        self._portfolio = NightlyPortfolio(
            repo_root or Path(__file__).resolve().parents[2])

    # ------------------------------------------------------------------
    def owns(self, sec_type: str, strategy_name: str) -> bool:
        """True when ``strategy_name`` IS the nightly mixed portfolio of
        ``sec_type`` — the identity the forecast decides under. False
        for any other strategy (oracle, a single family, another
        selection), and for a sec_type the nightly tier runs no mixed
        portfolio for."""
        try:
            return strategy_name == self._portfolio.strategy_name(sec_type)
        except ValueError:
            return False

    async def sync_after_run(
        self,
        runs: Mapping[str, tuple],
    ) -> dict:
        """The hook: ``runs`` maps each sec_type the invocation wrote to
        ``(strategy_name, codes)``. Best-effort — a forecast failure
        must never turn a finished strategy run into a failed one (the
        forecast tier re-runs the scope anyway); it logs loudly instead.
        Returns the per-sec_type summary (None where nothing ran)."""
        out: dict = {}
        for sec_type, (strategy_name, codes) in runs.items():
            try:
                out[sec_type] = await self.sync(
                    sec_type, strategy_name, list(codes))
            except Exception:
                logger.exception(
                    "[forecast-sync] FAILED after the singleton run "
                    "(sec_type=%s, strategy=%s, %d code(s)) — the "
                    "forecast rows stay at their previous state; the "
                    "forecast tier re-runs the scope",
                    sec_type, strategy_name, len(codes),
                )
                out[sec_type] = None
        return out

    async def sync(
        self, sec_type: str, strategy_name: str, codes: Sequence[str],
    ) -> Optional[dict]:
        """Decide the σ scenarios for ``codes`` under ``sec_type``'s
        nightly portfolio; None (logged) when the finished run is not
        that portfolio. The scope narrows to the WATCH LIST
        (``strategy.watch_list`` rows of the sec_type) — the daily
        forecast's scope since 2026-12-16; the full universe re-forecasts
        in the Saturday ``strategy_weekend`` tier's standalone steps."""
        if not codes:
            return None
        if not self.owns(sec_type, strategy_name):
            logger.info(
                "[forecast-sync] %s: run '%s' is not the nightly "
                "portfolio — its forecast rows are left to the forecast "
                "tier (the forecast decides under the nightly comb)",
                sec_type, strategy_name,
            )
            return None
        watched = await CodeScope.parse(WATCH_CODES).resolve(
            self._conn, sec_type)
        watch_set = set(watched)
        scoped = [c for c in codes if c in watch_set]
        if len(scoped) < len(codes):
            logger.info(
                "[forecast-sync] %s: watch-list scope — %d of %d run "
                "code(s); the full universe re-forecasts in the Saturday "
                "strategy_weekend tier",
                sec_type, len(scoped), len(codes),
            )
        if not scoped:
            return None
        codes = scoped
        started = time.perf_counter()
        stats = await ForecastService(
            self._conn, selection=self._portfolio.selection(sec_type),
        ).forecast(sec_type, codes)
        logger.info(
            "[forecast-sync] %s: %d scenario(s) across %d code(s) "
            "(%d current, skipped) — %d decision(s) (%d buy / %d sell, "
            "%d gated), %d constituent event(s), %d row(s) in %.1fs "
            "(strategy '%s'; %d code(s) with the signals tier behind "
            "their anchor)",
            sec_type, stats["scenarios"], stats["codes"],
            stats["skipped"], stats["decisions"], stats["buy"],
            stats["sell"], stats["blocked_sells"], stats["events"],
            stats["rows"], time.perf_counter() - started, strategy_name,
            stats.get("lagging_inputs", 0),
        )
        return stats


__all__ = ["ForecastService", "ForecastSyncRunner"]
