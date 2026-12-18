"""The oracle trainer's evaluation: the split, the replay, the grade.

See the package docstring for the isolation and the static-input reuse.
Every evaluation runs purely in-memory against fetch-once data (no
strategy_identity / trade_decision rows are written) and forces the
final liquidation so PnL includes the mark-out of the open position —
clean and comparable across candidates.

THE GRADE IS THE ORACLE'S OWN (2026-12-15, user-directed "fix oracle
buy/sell confidence so that its PNL and returns are much higher"): it
ranks a model by the PNL / RETURN the page shows, not by the kernel
trainer's Calmar. Per code a model's replay is read the way the page
reads a run — the end equity (cash + the open position at the last
close, net of fees) on the assumed start cash of 100, compounded over
the daily rows' span (``annualized``), the worst peak-to-trough
drawdown of that account (``dd_pct``) — and across codes the objective
is the MEDIAN annualized return (the page's card; scale-free, so one
volatile code cannot speak for the study), the summed account PNL as
the tiebreak, under a hard constraint: no code's account may draw down
more than 25% of its peak wealth. The former definition — Calmar of the
pooled path, the kernel trainer's — rewarded SHRINKING the replay (the
2026-12-14 run on 000001 shipped a model that sized DOWN); an oracle
exists to show what perfect timing is worth, so its trainer maximizes
the return and keeps only the drawdown as the guard.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from _common.df_utils import host_array
from strategy._risks.compute import compute_risk_seq
from strategy._trading.constants import TRADING_DAYS_PER_YEAR
from strategy._trading.engine import (
    compute_daily_rows,
    compute_total_buy_cost,
    run_backtest,
)
from strategy.factors_and_algos._oracle import ALGO
from strategy.factors_and_algos._oracle.config import START_CASH, OracleModelConfig

__all__ = [
    "MIN_SEGMENT_ROWS",
    "OracleGrade",
    "OracleReplay",
    "OracleStudy",
    "decision_signature",
    "split_train_test",
]

#: Below this many rows on either side a code cannot be split
#: meaningfully — both its segments run on the full series.
MIN_SEGMENT_ROWS: int = 60


def split_train_test(dfs: Dict[str, pd.DataFrame], test_frac: float):
    """Split each code's series into TRAINING (the search span) / TEST
    (the gate span) rows — the per-code positional rule.

    Slices are materialized as COPIES (a shared view would let
    overlapping segments bleed state into each other)."""
    if test_frac <= 0.0:
        return dfs, dfs
    train_dfs, test_dfs = {}, {}
    for code, df in dfs.items():
        n = len(df)
        cut = int(round(n * (1.0 - test_frac)))
        if cut < MIN_SEGMENT_ROWS or (n - cut) < MIN_SEGMENT_ROWS:
            print(f"  warning: {code} too short to split ({n} rows) — "
                  f"both segments use the full series")
            train_dfs[code] = df
            test_dfs[code] = df
            continue
        train_dfs[code] = df.iloc[:cut].copy()
        test_dfs[code] = df.iloc[cut:].copy()
    return train_dfs, test_dfs


def _no_reason(row, side: str, params: dict, confidence: float) -> str:
    """The study's reason builder — the reason text is per-decision
    prose a search never reads."""
    return ""


def decision_signature(frame: pd.DataFrame) -> bytes:
    """A mapped frame's DECISION signature: the exact bytes of its
    ``signal_confidence`` column. The engine reads nothing else off the
    signal layer (``signal_value`` is evidence only), so equal
    signatures mean equal backtests — the static-input reuse's key."""
    conf = np.ascontiguousarray(
        host_array(frame["signal_confidence"]), dtype=np.float64)
    return hashlib.blake2b(conf.tobytes(), digest_size=16).digest()


def _close_price_records(df: pd.DataFrame) -> list:
    """``[{"date", "close_price"}, ...]`` records for compute_risk_seq."""
    dates = host_array(df["date"])
    closes = host_array(df["close_price"])
    out = []
    for d, c in zip(dates, closes):
        day = d.item() if hasattr(d, "item") else d
        out.append({"date": day, "close_price": float(c)})
    return out


class OracleReplay:
    """The production oracle replay, in memory.

    The same two steps a strategy run takes through the oracle's own
    algo — :meth:`apply` maps the pivot frame onto the replay
    confidence, :meth:`backtest` hands it to the signal-agnostic engine
    — reached directly, with the reason text skipped. The engine params
    are the study's statics (fee / slippage / the pinned BUY-fill
    stress) beside the model.

    THE HOLDING GATE IS PINNED to 1: the oracle's full-fidelity replay
    never blocks a pivot exit (``OracleSignalAlgo.TUNES_MIN_HOLDING`` is
    False — the production path overrides any stored value the same
    way). The dust filter is structurally off for the same reason, so
    every pivot a model takes reaches the engine whatever its size.
    """

    def __init__(self, sec_type: str, statics: dict) -> None:
        self.sec_type = sec_type
        self.statics = dict(statics)

    def eval_params(self, model: OracleModelConfig) -> dict:
        """The engine params one model is graded at: the algo's default
        params, the model's own trained payload (read back through the
        SAME block a shipped row carries) and the study statics. The
        final liquidation is forced so every candidate's PnL includes
        the open position's mark-out. ONE dict for the mapping AND the
        engine — the account sizes against the very fills the engine
        makes."""
        return {
            **ALGO.DEFAULT_PARAMS,
            **model.trained_params(),
            "fee_rate": self.statics.get("fee_rate"),
            "slippage_band": self.statics.get("slippage_band"),
            "buy_notional": self.statics.get("buy_notional"),
            "fault_tolerance": self.statics.get("fault_tolerance", 0.0),
            "skip_final_liquidation": False,
        }

    def apply(self, frame: pd.DataFrame, params: dict) -> pd.DataFrame:
        """The confidence mapping alone — the frame carrying
        ``signal_confidence``."""
        return ALGO.apply_signals(frame, params)

    def backtest(
        self, frame: pd.DataFrame, params: dict, code: str,
    ) -> List[Dict[str, Any]]:
        """The engine on an already-mapped frame. ``frame`` is ONE code's
        rows: the engine walks every code the frame carries (its
        ``codes`` argument is not a filter), so a multi-code frame here
        would replay every code under this one's name."""
        engine_params = {**params, "min_holding_period": 1}
        return run_backtest(
            frame, engine_params, self.sec_type, [code],
            signal_reason_fn=_no_reason)

    @staticmethod
    def daily_rows(frame: pd.DataFrame, decisions: list, anchor: float):
        return compute_daily_rows(frame, decisions, anchor)


def _empty() -> dict:
    """A code that replayed to nothing on a segment — a fresh result
    each call (the memo stores these objects; never share one)."""
    return {"decisions": [], "daily_rows": [], "pnl": 0.0, "capital": 0.0}


class OracleGrade:
    """The oracle trainer's grade — the PNL / RETURN the page shows,
    under a hard drawdown cap (the module docstring).

    The badness ordering a search on a discrete landscape needs — a
    candidate must always rank worse than any valid one, and a model
    that never trades must rank worse than ANYTHING that trades:

        valid candidate     → −median annualized return      (≤ 0 for a
                                                             model that
                                                             makes money)
        violating candidate → 100 + 20·deficit − discount (∈ [90, 120])
        no trades           → 1000

    The bundle keeps the key names the Training pages read off any
    Singleton run (``annualized`` / ``total_return`` / ``max_dd_pct`` /
    ``calmar`` / ``n_trades`` / ``risk_score``) so an oracle run renders
    on the same strip; each carries the ACCOUNT's meaning here.
    """

    NO_TRADE_LOSS: float = 1000.0
    CONSTRAINT_PENALTY: float = 100.0
    CONSTRAINT_DEFICIT_WEIGHT: float = 20.0
    #: The discount's cap on the objective — an annualized return of
    #: 1000% (a hindsight account compounds fast; the cap only keeps
    #: the violating band finite).
    GRADING_CAP: float = 10.0
    #: Hard constraint: no code's account draws down more than this
    #: fraction of its peak wealth.
    MAX_DD_LIMIT: float = 0.25
    #: Keeps a zero-drawdown ratio finite.
    RATIO_CAP: float = 1e6

    @staticmethod
    def account_stats(res: dict) -> Optional[Dict[str, Any]]:
        """One code's replay read the way the page reads a run: the end
        equity on the start cash, its annualized return, the account's
        worst drawdown. None when the code replayed to nothing."""
        daily = res.get("daily_rows") or []
        if not daily:
            return None
        last = daily[-1]
        equity = float(last["cash"]) + float(last["position_value"])
        n_days = len(daily)
        ratio = 1.0 + equity / START_CASH
        annualized = (
            ratio ** (TRADING_DAYS_PER_YEAR / n_days) - 1.0
            if ratio > 0.0 else -1.0)
        wealth = START_CASH + np.asarray(
            [float(row["total_pnl"]) for row in daily], dtype="float64")
        peak = np.maximum.accumulate(np.maximum(wealth, START_CASH))
        dd_pct = float(np.max((peak - wealth) / peak))
        decisions = res.get("decisions") or []
        return {
            "equity": equity,
            "pnl": float(res.get("pnl") or 0.0),
            "capital": float(res.get("capital") or 0.0),
            "n_days": n_days,
            "annualized": annualized,
            "total_return": equity / START_CASH,
            "dd_pct": dd_pct,
            "n_decisions": len(decisions),
            "n_exits": sum(1 for d in decisions if d["side"] == "SELL"),
        }

    def evaluate(
        self, per_code: Dict[str, dict], frames: Dict[str, pd.DataFrame],
        *, with_risk: bool,
    ) -> Dict[str, Any]:
        """Score one model's per-code replays into the grade bundle.

        ``with_risk`` adds the mean official risk score (the test
        tiebreak; a search commits on the loss alone — the score is pure
        spend there, and stays None on a no-trade or violating grade).
        """
        stats: Dict[str, Dict[str, Any]] = {}
        for code, res in per_code.items():
            s = self.account_stats(res)
            if s is not None:
                stats[code] = s
        n_decisions = sum(len(res["decisions"]) for res in per_code.values())

        if not stats:
            bundle: Dict[str, Any] = {
                "loss": self.NO_TRADE_LOSS,
                "annualized": 0.0,
                "total_return": 0.0,
                "max_dd_pct": 0.0,
                "calmar": 0.0,
                "n_trades": 0,
                "constraint_ok": False,
                "no_trades": True,
                "constraint_deficit": 1.0,
                "violation": False,
            }
        else:
            anns = np.asarray([s["annualized"] for s in stats.values()])
            rets = np.asarray([s["total_return"] for s in stats.values()])
            ann_median = float(np.median(anns))
            worst_dd = max(s["dd_pct"] for s in stats.values())
            ok = worst_dd <= self.MAX_DD_LIMIT
            deficit = 0.0 if ok else min(
                max((worst_dd - self.MAX_DD_LIMIT) / self.MAX_DD_LIMIT,
                    0.0), 1.0)
            if ok:
                loss = -ann_median
            else:
                loss = (self.CONSTRAINT_PENALTY
                        + self.CONSTRAINT_DEFICIT_WEIGHT * deficit
                        - min(max(ann_median, 0.0), self.GRADING_CAP))
            calmar = (
                max(min(ann_median / worst_dd, self.RATIO_CAP), -self.RATIO_CAP)
                if worst_dd > 0.0 else (
                    self.RATIO_CAP if ann_median > 0.0
                    else -self.RATIO_CAP if ann_median < 0.0 else 0.0))
            bundle = {
                "loss": round(loss, 6),
                "annualized": round(ann_median, 6),
                "annualized_mean": round(float(anns.mean()), 6),
                "annualized_min": round(float(anns.min()), 6),
                "annualized_max": round(float(anns.max()), 6),
                "total_return": round(float(np.median(rets)), 6),
                "max_dd_pct": round(worst_dd, 6),
                "calmar": round(calmar, 6),
                "n_trades": int(sum(s["n_exits"] for s in stats.values())),
                "constraint_ok": ok,
                "no_trades": False,
                "constraint_deficit": round(deficit, 4),
                "violation": not ok,
            }
        bundle.update({
            "pnl": round(sum(s["pnl"] for s in stats.values()), 4),
            "account_pnl": round(
                sum(s["equity"] for s in stats.values()), 4),
            "n_decisions": n_decisions,
            "per_code": {
                code: {"pnl": round(s["pnl"], 4),
                       "account_pnl": round(s["equity"], 4),
                       "annualized": round(s["annualized"], 6),
                       "dd_pct": round(s["dd_pct"], 6),
                       "capital": round(s["capital"], 4),
                       "n_decisions": s["n_decisions"]}
                for code, s in stats.items()
            },
        })
        bundle["risk_score"] = (
            self._official_risk(per_code, frames)
            if with_risk and not bundle["no_trades"]
            and not bundle["violation"] else None)
        return bundle

    @staticmethod
    def _official_risk(
        per_code: Dict[str, dict], frames: Dict[str, pd.DataFrame],
    ) -> Optional[float]:
        """Mean official ``risk_score`` across codes (lower is better) —
        the repo's own risk pipeline run in-memory per code."""
        scores: List[float] = []
        for code, res in per_code.items():
            decisions = res.get("decisions") or []
            frame = frames.get(code)
            if not decisions or frame is None or frame.empty:
                continue
            row = compute_risk_seq(
                seq_id=0,
                code=code,
                decisions=decisions,
                close_prices=_close_price_records(frame),
                daily_rows=res.get("daily_rows") or [],
                total_buy_cost=res.get("capital") or 0.0,
            )
            if row is not None:
                scores.append(float(row["risk_score"]))
        if not scores:
            return None
        return round(sum(scores) / len(scores), 4)


class OracleStudy:
    """Fetch-once study state: the per-code frames of each segment, the
    replay and the static-input memo.

    :meth:`evaluate` grades one model on a segment ("train" the search
    span / "test" the gate span). A SEARCH evaluation consults the memo
    — a model whose mapping reproduces a ``signal_confidence`` column
    already replayed for that code on that segment reuses that replay;
    every number the grade reads is identical to an unmemoized run.
    """

    def __init__(
        self, replay: OracleReplay, codes: List[str],
        dfs: Dict[str, pd.DataFrame], test_dfs: Dict[str, pd.DataFrame],
        grade: Optional[OracleGrade] = None,
    ) -> None:
        self.replay = replay
        self.codes = list(codes)
        self.dfs = dfs
        self.test_dfs = test_dfs
        self.grade = grade or OracleGrade()
        self.memo: Dict[tuple, dict] = {}
        self.memo_hits: int = 0
        self.memo_misses: int = 0

    def evaluate(
        self, model: OracleModelConfig, segment: str = "train",
        *, frames: Optional[Dict[str, pd.DataFrame]] = None,
        search: bool = False,
    ) -> Dict[str, Any]:
        """Grade ``model`` on ``segment``: the grade bundle (the ledger
        stores it). ``segment`` names the study's own span ("train" the
        search span / "test" the gate span); ``frames`` overrides it with
        another per-code set (the full-series report passes the whole
        frames under ``segment="full"``). ``search=True`` marks a grid
        evaluation — no official risk score, and the memo is consulted.
        """
        params = self.replay.eval_params(model)
        if frames is None:
            frames = self.dfs if segment == "train" else self.test_dfs
        per_code: Dict[str, dict] = {}
        for code in self.codes:
            frame = frames.get(code)
            if frame is None or frame.empty:
                per_code[code] = _empty()
                continue
            mapped = self.replay.apply(frame, params)
            key = (segment, code, decision_signature(mapped))
            hit = self.memo.get(key) if search else None
            if hit is not None:
                self.memo_hits += 1
                per_code[code] = hit
                continue
            self.memo_misses += 1
            decisions = self.replay.backtest(mapped, params, code)
            decisions.sort(key=lambda d: d["exec_date"])
            for i, d in enumerate(decisions, start=1):
                d["decision_no"] = i
            if not decisions:
                res = _empty()
            else:
                first_buy = next(
                    (d for d in decisions if d["side"] == "BUY"), None)
                anchor = (float(first_buy["fill_price"])
                          if first_buy else None)
                res = {
                    "decisions": decisions,
                    "daily_rows": (
                        self.replay.daily_rows(frame, decisions, anchor)
                        if anchor is not None else []),
                    "pnl": sum(float(d.get("realized_pnl") or 0.0)
                               for d in decisions if d["side"] == "SELL"),
                    "capital": compute_total_buy_cost(decisions),
                }
            if search:
                self.memo[key] = res
            per_code[code] = res
        return self.grade.evaluate(per_code, frames, with_risk=not search)
