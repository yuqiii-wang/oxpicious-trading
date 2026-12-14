"""ForecastService + ForecastSyncRunner — the forecast's ONE per-code
implementation and the singleton run's hook into it
(strategy.forecast_next_day.sync).

THE FORECAST ↔ SINGLETON RUN RELATIONSHIP (2026-12-14, user-directed
"study and implement forecast and portfolio to get hooked up to
singleton run"): the forecast reads the nightly mixed portfolio's
POSITION STATE (``strategy/forecast_next_day/position_state`` — the
latest trade_decision per code of the run's own strategy_name), so it
is current only as of that run's last write. Until 2026-12-14 the link
ran ONE way — the forecast could SPAWN a strategy run when the nightly
portfolio was behind the bar horizon (``strategy_link.StrategyFreshness``,
kept) — while a strategy run never refreshed the forecast: a single-code
Run Strategy from the page left that code's forecast rows at the last
sec_type-wide pass. The nightly chain was covered only by tier ordering
(step 1 singleton → step 2 forecast).

Now every ``strategy.singleton_trading`` invocation that ran the
forecast's OWN portfolio (its strategy_name equals the nightly comb's
for that sec_type) re-forecasts exactly the codes it wrote, right after
the risks + portfolio sync — the ``PortfolioSyncRunner.sync_after_run``
precedent: awaited, best-effort, a failure logs and never fails the
finished strategy run. A run under any OTHER strategy (oracle, a single
family, a different family selection) is not what the forecast reads and
changes nothing: it is skipped. In the nightly chain the hook does step
2's work inside step 1 and the forecast tier then finds every anchor
current ("0 to forecast, N current, skipped") — no double compute.

The hook REGENERATES its codes' CURRENT anchor (those rows are purged
and rewritten through the narrow ``purge_anchors`` write — never the
CLI's ``--force`` SCOPE purge): the run just rewrote their decisions, so
the position state the forecast reads may have changed even on an
unchanged anchor. Earlier anchors — the forecast history — are left
alone. (The hook's first form reused the scope purge: one run deleted a
code's whole forecast history, 2026-12-14.)
"""
from __future__ import annotations

import logging
import time
from datetime import date
from pathlib import Path
from typing import Mapping, Optional, Sequence

from asyncpg import Connection

from _common.labels import SEC_TYPE_CODE

from strategy.forecast_next_day.debt_forecast import (
    DebtForecastEvaluator,
    DebtSigmaLadder,
    fetch_debt_curve_contexts,
)
from strategy.forecast_next_day.evaluation import (
    ForecastCellEvaluator,
    PositionState,
    ScenarioBars,
)
from strategy.forecast_next_day.fetch import (
    ForecastFetch,
    build_scenario_bars,
)
from strategy.forecast_next_day.scenarios import SigmaLadder
from strategy.forecast_next_day.strategy_link import StrategyFreshness
from strategy.forecast_next_day.values import ScenarioValues
from strategy.forecast_next_day.writer import ForecastRow, ForecastWriter

logger = logging.getLogger(__name__)


class ForecastService:
    """The forecast's per-code computation + register write — the one
    implementation both the CLI pipeline (``__main__``) and the singleton
    run's hook (:class:`ForecastSyncRunner`) drive, on a caller-owned
    connection."""

    def __init__(self, conn: Connection) -> None:
        self.fetch = ForecastFetch(conn)
        self.writer = ForecastWriter(conn)

    # ------------------------------------------------------------------
    async def _purge(
        self, sec_label: str, anchors: Mapping[str, date],
        mode: Optional[str],
    ) -> None:
        """The pre-write delete, by mode: ``"scope"`` = the todo codes'
        every row (the CLI's --force), ``"anchors"`` = exactly each todo
        code's given anchor rows (the run hook)."""
        ordered = sorted(anchors)
        if mode == "scope":
            await self.fetch.purge_scope(sec_label, ordered)
        elif mode == "anchors":
            await self.fetch.purge_anchors(
                sec_label, ordered, [anchors[c] for c in ordered])
        elif mode not in (None, False):
            raise ValueError(
                f"unknown forecast purge mode {mode!r} — 'scope' / 'anchors'")

    # ------------------------------------------------------------------
    async def forecast_equity(
        self,
        sec_label: str,
        todo: Sequence[str],
        closes_by_code: Mapping[str, tuple[list, list]],
        anchors: Mapping[str, date],
        strategy_name: str,
        *,
        purge: Optional[str] = None,
    ) -> dict:
        """The σ ladder + scenario evaluation for ``todo`` (equity
        scopes: index / etf / stock). ``closes_by_code`` is the run's
        closes (oldest-first), ``anchors`` each todo code's anchor bar.
        ``purge`` names the pre-write delete: ``"scope"`` drops the todo
        codes' EVERY row (the CLI's ``--force``), ``"anchors"`` exactly
        their given anchor rows (the run hook — the codes' earlier
        anchors survive). A re-run of the same anchor overwrites in
        place; only a purge clears fired rows a previous pass registered
        beyond today's count. Returns
        ``{"codes", "rows", "scenarios", "fired": {family: n}}``."""
        if not todo:
            return {"codes": 0, "rows": 0, "scenarios": 0, "fired": {}}
        fetch = self.fetch
        await self._purge(sec_label, anchors, purge)
        sec_code = SEC_TYPE_CODE[sec_label]

        # the per-run reads (the TODO codes only); the anchor is the
        # confidence-base as-of bound, so the cells fetch runs per
        # anchor group (codes share the horizon in the usual aligned run)
        by_anchor: dict = {}
        for code in todo:
            by_anchor.setdefault(anchors[code], []).append(code)
        cells_by_code: dict = {}
        for anchor, group in sorted(by_anchor.items()):
            cells_by_code.update(
                await fetch.fetch_active_cells(sec_label, group, anchor),
            )
        todo_list = list(todo)
        rsi_hist = await fetch.fetch_rsi_history(sec_label, todo_list)
        mom_hist = await fetch.fetch_momentum_history(sec_label, todo_list)
        vol_hist = await fetch.fetch_vol_history(sec_label, todo_list)
        ema_hist = await fetch.fetch_ema_history(sec_label, todo_list)
        mf_hist = await fetch.fetch_mfi_history(sec_label, todo_list)
        mf_inputs = await fetch.fetch_money_flow_inputs(sec_label, todo_list)
        bars_by_code = build_scenario_bars(
            cells_by_code, rsi_hist, mom_hist, vol_hist, mf_hist,
        )

        # the day context + the pickup preconditions
        trends: dict = {}
        regimes: dict = {}
        for anchor, group in sorted(by_anchor.items()):
            t, r = await fetch.fetch_day_context(sec_label, group, anchor)
            trends.update(t)
            regimes.update(r)
        positions = await fetch.fetch_position_state(
            strategy_name, sec_label, closes_by_code,
        )

        # the σ ladder + the scenario evaluation per code
        ladder = SigmaLadder()
        rows: list[ForecastRow] = []
        fired_by_family: dict[str, int] = {}
        for code in todo_list:
            dates, closes = closes_by_code[code]
            specs = ladder.scenarios(code, anchors[code], closes)
            if not specs:
                logger.warning(
                    "[%s] underivable σ ladder (%d closes) — skipped",
                    code, len(closes),
                )
                continue
            ewma_series = [
                v for v in vol_hist.get(code, {}).get("ewma_vol", [])
                if v is not None
            ]
            ema12, ema26 = ema_hist.get(code, ([], []))
            values = ScenarioValues(
                closes, ema12, ema26,
                ewma_series[-1] if ewma_series else None,
                mf_rows=mf_inputs.get(code),
            )
            evaluator = ForecastCellEvaluator(
                cells_by_code.get(code, []),
                bars_by_code.get(code, ScenarioBars(
                    rsi={}, momentum={}, momentum_sigma={},
                    volatility={}, volatility_sigma={},
                )),
                trends.get(code),
                regimes.get(code, 0),
            )
            position = positions.get(code) or PositionState(
                ladder_len=len(closes),
            )
            sigma_pct = specs[0].sigma_20d * 100.0
            logger.info(
                "[%s] anchor %s close %.2f σ20 %.4f%% — %d active "
                "cells, trend=%s regime=%s, position_open=%s",
                code, anchors[code], closes[-1], sigma_pct,
                len(cells_by_code.get(code, [])),
                trends.get(code), regimes.get(code, 0),
                position.position_open,
            )
            for spec in specs:
                fired = evaluator.evaluate(
                    values, spec.forecast_close, position,
                )
                rows.append(ForecastRow.summary(spec, sec_code,
                                                strategy_name))
                for trigger_no, sig in enumerate(fired, start=1):
                    rows.append(ForecastRow.fired(
                        spec, sec_code, strategy_name, trigger_no, sig,
                    ))
                    fired_by_family[sig.signal_type] = \
                        fired_by_family.get(sig.signal_type, 0) + 1

        n_rows = await self.writer.upsert(rows)
        n_summary = sum(1 for r in rows if r.trigger_no == 0)
        return {"codes": len(todo_list), "rows": int(n_rows),
                "scenarios": int(n_summary),
                "fired": dict(sorted(fired_by_family.items()))}

    # ------------------------------------------------------------------
    async def forecast_debt(
        self,
        sec_label: str,
        todo: Sequence[str],
        contexts: Mapping,
        anchors: Mapping[str, date],
        strategy_name: str,
        *,
        purge: Optional[str] = None,
    ) -> dict:
        """The debt twin: the yield-σ ladder + the three Roof/Floor rules
        per curve×tenor series (``todo``). Same contract as
        :meth:`forecast_equity`; ``fired`` is keyed by signal sub type."""
        if not todo:
            return {"codes": 0, "rows": 0, "scenarios": 0, "fired": {}}
        await self._purge(sec_label, anchors, purge)
        sec_code = SEC_TYPE_CODE[sec_label]
        positions = await self.fetch.fetch_position_state(
            strategy_name, sec_label,
            {code: (contexts[code].dates, contexts[code].yields)
             for code in todo},
        )

        ladder = DebtSigmaLadder()
        rows: list[ForecastRow] = []
        fired_by_sub: dict[str, int] = {}
        for code in todo:
            ctx = contexts[code]
            specs = ladder.scenarios(code, ctx.anchor_date, ctx.yields)
            if not specs:
                logger.warning(
                    "[%s] underivable yield σ ladder (%d rows) — skipped",
                    code, len(ctx.yields),
                )
                continue
            evaluator = DebtForecastEvaluator(ctx)
            position = positions.get(code) or PositionState(
                ladder_len=len(ctx.yields),
            )
            for spec in specs:
                fired = evaluator.evaluate(spec.forecast_close, position)
                rows.append(ForecastRow.summary(spec, sec_code, strategy_name))
                for trigger_no, sig in enumerate(fired, start=1):
                    rows.append(ForecastRow.fired(
                        spec, sec_code, strategy_name, trigger_no, sig,
                    ))
                    fired_by_sub[sig.signal_sub_type] = (
                        fired_by_sub.get(sig.signal_sub_type, 0) + 1
                    )

        n_rows = await self.writer.upsert(rows)
        n_summary = sum(1 for r in rows if r.trigger_no == 0)
        return {"codes": len(todo), "rows": int(n_rows),
                "scenarios": int(n_summary),
                "fired": dict(sorted(fired_by_sub.items()))}


class ForecastSyncRunner:
    """The singleton run's forecast hook: re-forecast the codes a run of
    the forecast's own portfolio just wrote (the module docstring holds
    the contract). Runs on the caller's connection; nothing here closes
    it."""

    def __init__(
        self, conn: Connection, repo_root: Optional[Path] = None,
    ) -> None:
        self._conn = conn
        self._freshness = StrategyFreshness(
            repo_root or Path(__file__).resolve().parents[2])
        self._service = ForecastService(conn)

    # ------------------------------------------------------------------
    def owns(self, sec_type: str, strategy_name: str) -> bool:
        """True when ``strategy_name`` IS the forecast's portfolio for
        ``sec_type`` — the nightly comb's name (the identity the
        forecast's rows carry and whose position state it reads). False
        for any other strategy, and for a sec_type the nightly tier
        runs no mixed portfolio for (no forecast exists to refresh)."""
        try:
            return strategy_name == self._freshness.strategy_name(sec_type)
        except ValueError:
            return False

    async def sync_after_run(
        self,
        runs: Mapping[str, tuple[str, Sequence[str]]],
    ) -> dict[str, Optional[dict]]:
        """The hook: ``runs`` maps each sec_type the invocation wrote to
        ``(strategy_name, codes)``. Best-effort — a forecast failure
        must never turn a finished strategy run into a failed one (the
        forecast tier re-runs the scope anyway); it logs loudly instead.
        Returns the per-sec_type summary (None where nothing ran)."""
        out: dict[str, Optional[dict]] = {}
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
        self, sec_type: str, strategy_name: str,
        codes: Sequence[str],
    ) -> Optional[dict]:
        """Re-forecast ``codes`` for ``sec_type`` when the run is the
        forecast's portfolio; None (logged) when it is not."""
        if not codes:
            return None
        if not self.owns(sec_type, strategy_name):
            logger.info(
                "[forecast-sync] %s: run '%s' is not the forecast's "
                "portfolio — its forecast rows are left to the forecast "
                "tier (the forecast reads the nightly comb's positions)",
                sec_type, strategy_name,
            )
            return None
        started = time.perf_counter()
        if sec_type == "debt":
            contexts = await fetch_debt_curve_contexts(
                self._conn, list(codes))
            anchors = {
                code: ctx.anchor_date
                for code, ctx in contexts.items()
                if ctx.yields
            }
            summary = await self._service.forecast_debt(
                sec_type, sorted(anchors), contexts, anchors,
                strategy_name, purge="anchors",
            )
        else:
            closes_by_code = await self._service.fetch.fetch_closes(
                sec_type, list(codes))
            anchors = {
                code: dates[-1]
                for code, (dates, _closes) in closes_by_code.items()
                if _closes
            }
            summary = await self._service.forecast_equity(
                sec_type, sorted(anchors), closes_by_code, anchors,
                strategy_name, purge="anchors",
            )
        logger.info(
            "[forecast-sync] %s: re-forecast %d of %d run code(s) — %d "
            "row(s), %d fired signal(s) %s in %.1fs (strategy '%s')",
            sec_type, summary["codes"], len(codes), summary["rows"],
            sum(summary["fired"].values()), summary["fired"] or "—",
            time.perf_counter() - started, strategy_name,
        )
        return summary


__all__ = ["ForecastService", "ForecastSyncRunner"]
