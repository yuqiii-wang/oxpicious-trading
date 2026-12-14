"""Risk-orchestration runner — ``RiskRunner.compute_and_upsert_risks``.

For each sec_type: resolve the (seq_id, code) runs in scope, pull their
decisions / close prices / daily unrealized series / total_buy_cost, run
the pure ``compute_risk_seq`` / ``compute_risk_periods`` computations,
then upsert the risk tables via the ``strategy._risks.upsert`` module
functions.

SCOPE (2026-11-28) — ``seq_ids``: the runs a strategy run just touched
(extended / rebuilt / new). The incremental runner recomputes a live run
in place, so the pass no longer walks the superseded inactive history:
the measured nightly used to recompute ~15,000 seqs (growing ~5,800 a
night) for ~6,000 runs that actually changed. Without ``seq_ids`` the
legacy scope (every seq of the sec_type / codes / strategy_name, active
and deactivated) still resolves for callers that want a full recompute.

LOADING — one query per input per CHUNK of runs (decisions, daily
unrealized, total_buy_cost, close prices) instead of ~4 per seq (~2,092
round trips per 523-code pass); a chunk holds at most _LOAD_CHUNK runs,
so the pass never holds a whole universe's daily series in memory. Each
seq's computation receives exactly the inputs the former per-seq loaders
returned (same columns, same span, same float conversions — A/B'd
identical on 66 runs across 18 strategies) — ``compute.py`` /
``upsert.py`` are untouched.

DELETE-THEN-UPSERT for the ``--force`` mode and the touched-runs scope:
a period or factor a recomputed run no longer has never lingers.

Called by ``strategy.singleton_trading`` after each backtest run so the
risks of every run it wrote are fresh — there is no standalone
``python -m strategy._risks`` entry point.

SQL lives in files: reads under database/sql_views/strategy/risks/
(runner_*), the purge actions under database/sql_writes/strategy/
_risks/runner/. No frame compute rides this module.
"""
from __future__ import annotations

import datetime
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from pydantic import BaseModel, Field

from _common.sql_views import frag, render_sql_view
from _common.sql_writes import load_sql_write

from strategy._common.constants import SEC_TYPE_BASIC_STATS_TABLE
from strategy._common.db import print_build_header
from strategy._common.fetch import fetch_strategy_seqs
from strategy._risks.compute import (
    compute_risk_seq, compute_risk_periods,
)
from strategy._risks.upsert import (
    upsert_risk_seq, upsert_risk_periods, upsert_risk_factors,
)

import logging
logger = logging.getLogger(__name__)

#: One run in scope: (seq_id, code, strategy_name).
SeqPair = Tuple[int, str, str]
#: A close-price read: (code, first decision exec_date, last exec_date).
SpanKey = Tuple[str, datetime.date, datetime.date]

#: Runs per bulk chunk — bounds what the pass holds in memory (a run's
#: daily series is ~1,500 rows) while keeping the round trips per pass
#: in the dozens instead of the thousands.
_LOAD_CHUNK = 300


class ComputedRiskRows(BaseModel):
    """One chunk's computed risk rows (the three upsert payloads)."""

    risk_seq: List[Dict[str, Any]] = Field(default_factory=list)
    risk_period: List[Dict[str, Any]] = Field(default_factory=list)
    risk_factor: List[Dict[str, Any]] = Field(default_factory=list)


class RiskInputs(BaseModel):
    """Everything one sec_type pass reads, grouped per seq."""

    decisions: Dict[int, List[Dict[str, Any]]] = Field(default_factory=dict)
    daily_unrealized: Dict[int, List[Dict[str, Any]]] = Field(default_factory=dict)
    total_buy_cost: Dict[int, float] = Field(default_factory=dict)
    close_prices: Dict[SpanKey, List[Dict[str, Any]]] = Field(default_factory=dict)
    #: seq_id → the (code, lo, hi) span its close prices were read over.
    seq_span: Dict[int, SpanKey] = Field(default_factory=dict)


class RiskInputLoader:
    """Bulk reader of one sec_type pass's inputs — one query per input.

    Conn-scoped; ``load`` takes the pass's runs and returns the grouped
    :class:`RiskInputs`.
    """

    def __init__(self, conn) -> None:
        self._conn = conn

    async def load(self, sec_type: str, pairs: Sequence[SeqPair]) -> RiskInputs:
        inputs = RiskInputs()
        seq_ids = sorted({int(s) for s, _, _ in pairs})
        if not seq_ids:
            return inputs

        view = render_sql_view("strategy/risks/runner_decisions",
                               seq_ids=seq_ids)
        for r in await self._conn.fetch(view.sql, *view.params):
            row = dict(r)
            inputs.decisions.setdefault(int(row.pop("seq_id")), []).append(row)

        # LATERAL-per-seq view: one PK probe of strategy_daily per member —
        # the deduped seq_ids set above is required (a duplicate member
        # would duplicate that seq's rows).
        view = render_sql_view("strategy/risks/runner_daily_unrealized",
                               seq_ids=seq_ids)
        for r in await self._conn.fetch(view.sql, *view.params):
            inputs.daily_unrealized.setdefault(int(r["seq_id"]), []).append({
                "trade_date": r["trade_date"],
                "unrealized_pnl": float(r["unrealized_pnl"]),
            })

        view = render_sql_view("strategy/risks/runner_total_buy_cost",
                               seq_ids=seq_ids)
        for r in await self._conn.fetch(view.sql, *view.params):
            if r["total_buy_cost"] is not None:
                inputs.total_buy_cost[int(r["seq_id"])] = float(r["total_buy_cost"])

        # Close prices over each seq's decision span (the price-based
        # drawdown stats); identical spans of one code are read once.
        spans: Dict[SpanKey, None] = {}
        for seq_id, code, _name in pairs:
            dates = [d["exec_date"]
                     for d in inputs.decisions.get(int(seq_id), [])
                     if d.get("exec_date")]
            if not dates:
                continue
            key: SpanKey = (code, min(dates), max(dates))
            inputs.seq_span[int(seq_id)] = key
            spans.setdefault(key)
        if spans:
            keys = list(spans)
            if sec_type == "debt":
                from _common.df_utils import host_array, py_date_array
                from strategy._common.debt_series import DebtSeriesLoader

                needed_codes = sorted({k[0] for k in keys})
                df_debt = await DebtSeriesLoader(self._conn).fetch_ohlc_df(
                    needed_codes,
                )
                if not df_debt.empty:
                    d_codes = host_array(df_debt["code"])
                    d_dates = py_date_array(df_debt["date"])
                    d_close = host_array(df_debt["close_price"])
                    by_code: Dict[str, List[Dict[str, Any]]] = {}
                    for c, dt, px in zip(d_codes, d_dates, d_close):
                        by_code.setdefault(str(c), []).append(
                            {"date": dt, "close_price": float(px)}
                        )
                    for code_k, lo_k, hi_k in keys:
                        series = by_code.get(code_k, [])
                        inputs.close_prices[(code_k, lo_k, hi_k)] = [
                            pt for pt in series
                            if lo_k <= pt["date"] <= hi_k
                        ]
            else:
                view = render_sql_view(
                    "strategy/risks/runner_close_prices",
                    bars_table=frag(SEC_TYPE_BASIC_STATS_TABLE[sec_type]),
                    codes=[k[0] for k in keys],
                    lo=[k[1] for k in keys],
                    hi=[k[2] for k in keys],
                )
                for r in await self._conn.fetch(view.sql, *view.params):
                    inputs.close_prices.setdefault(
                        (r["code"], r["lo"], r["hi"]), []).append(
                            {"date": r["date"], "close_price": float(r["close_price"])})
        return inputs


class RiskRunner:
    """Conn-scoped orchestrator for the internal risk analytics (one
    asyncpg connection).

    ``conn`` + ``force`` are ctor state (constant across the calls within
    one run); the scope differs per call and stays method parameters.
    """

    def __init__(self, conn, *, force: bool = False) -> None:
        self.conn = conn
        self.force = force

    async def compute_and_upsert_risks(
        self,
        *,
        sec_types: list,
        codes_by_st: Optional[Dict[str, list]] = None,
        strategy_name: Optional[str] = None,
        seq_ids: Optional[Sequence[int]] = None,
    ) -> None:
        """Compute + upsert risk metrics.

        Scope:
          - ``seq_ids`` (the incremental runner's touched runs): exactly
            those seqs, across the listed ``sec_types``.
          - Otherwise the legacy scope per sec_type: with ``codes_by_st``
            None or the sec_type absent from it, ALL (seq_id, code) pairs
            of that sec_type; else only the listed codes — and
            ``strategy_name`` narrows it to one algo's seqs.

        With ``force=True`` or a ``seq_ids`` scope the runs' existing risk
        rows are deleted before re-inserting (delete-then-upsert);
        otherwise they are upserted in place.
        """
        t0 = time.time()
        if seq_ids is not None and not seq_ids:
            logger.info("\n  risks: no run was written — nothing to recompute.")
            return
        delete_first = bool(self.force) or seq_ids is not None
        print_build_header(
            "STRATEGY · INTERNAL RISKS",
            **{
                "sec_types": ", ".join(sec_types),
                "codes": (f"{len(seq_ids)} touched run(s)" if seq_ids is not None
                          else "(all)" if not codes_by_st
                          else "; ".join(f"{st}={len(c)}" for st, c in codes_by_st.items())),
                "mode": "delete + upsert" if delete_first else "upsert",
            }
        )

        pairs_by_st: Dict[str, List[SeqPair]] = {}
        if seq_ids is not None:
            pairs_by_st = await self._resolve_touched(sec_types, seq_ids)
        else:
            for st in sec_types:
                codes = (codes_by_st or {}).get(st, [])  # empty = all
                pairs = await fetch_strategy_seqs(
                    self.conn, st, codes or None, strategy_name)
                if not pairs:
                    logger.info(f"\n[{st}] no trade_decision data found; skipping.")
                    continue
                pairs_by_st[st] = pairs

        total_seq = 0
        total_per = 0
        loader = RiskInputLoader(self.conn)
        for st, pairs in pairs_by_st.items():
            logger.info(f"\n[{st}] Computing risk metrics for {len(pairs)} (seq, code) pair(s)...")

            n_seq = n_per = n_fac = 0
            # Chunked: a nightly pass touches ~6,000 runs (~9M daily rows
            # of input) — one chunk's inputs and rows live in memory at a
            # time, as the former per-seq path never held more than one.
            for start in range(0, len(pairs), _LOAD_CHUNK):
                chunk = pairs[start:start + _LOAD_CHUNK]
                rows = await self._compute_chunk(loader, st, chunk)

                if delete_first:
                    await self._purge([int(seq_id) for seq_id, _c, _n in chunk])

                # Strip the underscore-prefixed helper keys (totals + risk
                # factors carried for the per-period rollup / factor upsert)
                # — they are NOT strategy_risks columns.
                upsert_rows = [
                    {k: v for k, v in row.items() if not k.startswith("_")}
                    for row in rows.risk_seq
                ]
                n_seq += await upsert_risk_seq(self.conn, upsert_rows)
                n_per += await upsert_risk_periods(self.conn, rows.risk_period)
                n_fac += await upsert_risk_factors(self.conn, rows.risk_factor)
            total_seq += n_seq
            total_per += n_per
            logger.info(f"    -> [{st}] upserted {n_seq} risk_seq, {n_per} risk_period, "
                  f"{n_fac} risk_factor rows")

        elapsed = time.time() - t0
        logger.info(f"\n  risks done: {total_seq} risk_seq + {total_per} risk_period rows "
              f"({elapsed:.1f}s)")

    # ------------------------------------------------------------------
    async def _compute_chunk(
        self, loader: RiskInputLoader, sec_type: str, chunk: Sequence[SeqPair],
    ) -> "ComputedRiskRows":
        """Bulk-load one chunk's inputs and run the untouched risk
        computations per run (the per-seq log line kept as before)."""
        rows = ComputedRiskRows()
        # position_after rides the bulk view so the price-drawdown
        # computation can detect unzero holding periods, total_qty_before
        # so the FT amplified P&L can derive the baseline SELL confidence
        # = (qty / total_qty_before) * 100.
        data = await loader.load(sec_type, chunk)
        for seq_id, code, _seq_name in chunk:
            seq_id = int(seq_id)
            decisions = data.decisions.get(seq_id) or []
            if not decisions:
                continue
            # Daily close prices over the decisions' exec_date span, used for
            # the price-based drawdown stats.
            close_prices: Optional[list] = data.close_prices.get(
                data.seq_span.get(seq_id))
            # Daily unrealized_pnl series — read once and reused for both the
            # exponential risk score's unrealized-loss component (in
            # compute_risk_seq) and the per-period MTM change (in
            # compute_risk_periods).
            daily_rows = data.daily_unrealized.get(seq_id, [])
            # total_buy_cost (peak capital deployed) — the stable "% of
            # capital" denominator for the risk score's loss_fraction.
            total_buy_cost = data.total_buy_cost.get(seq_id, 0.0)
            rs = compute_risk_seq(
                seq_id, code, decisions, close_prices, daily_rows,
                total_buy_cost,
            )
            if rs is None:
                continue
            rows.risk_seq.append(rs)
            # Collect risk factor rows (one per contribution component).
            for f in rs.get("_risk_factors", []):
                rows.risk_factor.append({
                    "seq_id": seq_id, "code": code, **f,
                })
            # total_realized_pnl / total_abs_pnl are carried on rs with a
            # leading underscore (they were MOVED to strategy_results and are no
            # longer strategy_risk_seq columns). Use them for the per-period
            # rollup, then strip the underscore keys before upsert.
            rows.risk_period.extend(compute_risk_periods(
                seq_id, code, decisions,
                rs["_total_abs_pnl"], rs["_total_realized_pnl"],
                daily_rows,
            ))
            dd1 = rs['drawdown_1st_date']
            dd1v = rs['drawdown_1st_val']
            logger.info(f"    -> seq={seq_id} code={code}: "
                  f"concentration={rs['concentration_ratio']:.4f} "
                  f"dd1={dd1} val={dd1v} "
                  f"drop_unzero={rs['deepest_drop_since_unzero_pos']:.4f} "
                  f"drop_buy={rs['deepest_drop_since_last_buy']:.4f} "
                  f"risk_score={rs['risk_score']:.2f} "
                  f"grade={rs['risk_grade']}")
        return rows

    # ------------------------------------------------------------------
    async def _resolve_touched(
        self, sec_types: Sequence[str], seq_ids: Sequence[int],
    ) -> Dict[str, List[SeqPair]]:
        """The touched runs grouped by sec_type (a run outside
        ``sec_types`` is logged and dropped — its close prices would come
        from another sec_type's table)."""
        view = render_sql_view("strategy/risks/runner_seqs",
                               seq_ids=sorted({int(s) for s in seq_ids}))
        out: Dict[str, List[SeqPair]] = {st: [] for st in sec_types}
        dropped = 0
        for r in await self.conn.fetch(view.sql, *view.params):
            st = r["sec_type"]
            if st not in out:
                dropped += 1
                continue
            out[st].append((int(r["seq_id"]), r["code"], r["strategy_name"]))
        if dropped:
            logger.warning(f"  risks: {dropped} touched run(s) outside sec_types "
                           f"{list(sec_types)} — skipped.")
        return {st: pairs for st, pairs in out.items() if pairs}

    async def _purge(self, seq_ids: List[int]) -> None:
        """Drop the runs' existing risk rows ahead of the recompute."""
        if not seq_ids:
            return
        args = [(s,) for s in seq_ids]
        for table in ("strategy_risk_period", "strategy_risk_factors",
                      "strategy_risks"):
            await self.conn.executemany(
                load_sql_write(f"strategy/_risks/runner/{table}/delete_seq"), args)
