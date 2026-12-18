"""The kernel trainer's grading loss — Calmar under a drawdown cap.

ONE loss (the former two-regime Omega/Calmar pair is REMOVED with the
Optuna trainer — the coordinate sweep needs a single deterministic
grade): Calmar = total return / max drawdown on the evaluated segment,
with the hard constraint max DD ≤ 25% of peak capital.

The badness-ORDERING template is inherited from the former
``_optm_engine.loss.base.RegimeLoss`` (invariants any coordinate search
needs on a discrete landscape — a candidate must always rank worse than
any valid one, and a never-trading kernel set must rank worse than
ANYTHING that trades):

    valid candidate    → −Calmar                          (≤ 0)
    violating candidate→ 100 + 20·deficit − discount      (∈ [90, 120])
    no trades          → NO_TRADE_LOSS                    (1000)

For violating candidates the loss is graded by the normalized CONSTRAINT
DEFICIT first (how far the candidate sits from feasibility) and the
metric second — on a discrete landscape a flat penalty would give the
sweep zero signal toward the feasible region (candidates near the
boundary and candidates far under it would tie, and the sweep would
wander). The ``discount`` term is clamped to [0, GRADING_CAP] so a
pathological ratio can never push a violating candidate above the
no-trade penalty or below a valid one.

WHY CALMAR (and not a raw max-return loss): the kernels act through
sign flips, so the loss is piecewise constant in the weights — a raw
return objective in-sample degenerates to the loudest bull segment
(the 2026-11 study's measured failure). Calmar forces capital
    preservation into every comparison; the OOS gate (``__main__``) keeps
    the in-sample winner honest.

MEASURED (2026-12-15 — the training-objective study, the production
staged sweep on each of the 10 test indices): an annualized-RETURN
objective — the CAGR on peak capital deployed, or the page's notional
base under a stacking guard — reaches the SAME in-sample page-ann
(median 30.6–30.9% under all three objectives) and does WORSE out of
sample (median OOS page-ann −8.0% / −15.3% against Calmar's −0.4%) and
ships less (1 / 0 of 10 codes against Calmar's 2). The objective stays
Calmar; the annualized faces ride every grade report-only
(:func:`annualized_faces`).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar, Dict, Iterable, List


# ---------------------------------------------------------------------------
# Evaluation input
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class LossEvaluation:
    """Aggregated cross-code backtest outputs the loss grades."""

    #: Pooled per-exit return rates R_t (one per SELL, all codes).
    returns: List[float]
    #: Aggregated max drawdown in the same normalized PnL units.
    max_dd_abs: float
    #: Σ realized PnL across codes (incl. the final-liquidation SELL).
    total_pnl: float
    #: Peak capital deployed across codes (compute_total_buy_cost).
    total_capital: float
    #: Total BUY + SELL decision count across codes.
    n_decisions: int

    @property
    def n_trades(self) -> int:
        return len(self.returns)

    @property
    def total_return(self) -> float:
        """Total PnL / peak capital (0.0 when nothing was deployed)."""
        if self.total_capital <= 0.0:
            return 0.0
        return self.total_pnl / self.total_capital

    @property
    def max_dd_pct(self) -> float:
        """Max drawdown as a fraction of peak capital (0.0 guard)."""
        if self.total_capital <= 0.0:
            return 0.0
        return self.max_dd_abs / self.total_capital


# ---------------------------------------------------------------------------
# Metric primitives (the former loss/metrics.py, the Calmar subset)
# ---------------------------------------------------------------------------
def trade_returns(decisions: List[dict]) -> List[float]:
    """Per-exit return rates R_t = realized_pnl / cost basis of sold qty.

    Every SELL decision (including the forced final liquidation) exits
    ``qty`` units bought at the weighted-avg ``normalized_mean_buy_price``
    (both in normalized units, anchor = 100 at the first BUY), so
    ``R_t = realized_pnl / ((qty / 100) × normalized_mean_buy_price)``
    is a pure return rate comparable across securities. Exits with a
    non-positive denominator (dust qty / missing cost basis) are skipped.
    """
    out: List[float] = []
    for d in decisions:
        if d.get("side") != "SELL":
            continue
        qty = float(d.get("qty") or 0.0)
        basis = float(d.get("normalized_mean_buy_price") or 0.0)
        denom = (qty / 100.0) * basis
        if denom <= 0.0:
            continue
        out.append(float(d.get("realized_pnl") or 0.0) / denom)
    return out


def equity_max_drawdown(
    per_code_daily: Iterable[List[dict]],
) -> Dict[str, object]:
    """Max peak-to-trough drawdown of the cross-code aggregated equity.

    Equity curve = Σ total_pnl across codes per trade_date (sorted).
    The running peak starts at 0 (breakeven), so a curve that dips
    negative immediately still records the loss as drawdown. Returns
    ``{"max_dd", "peak_equity", "trough_date", "n_days"}`` where
    ``max_dd`` is in the same normalized PnL units as total_pnl.
    """
    by_date: Dict[object, float] = {}
    for daily_rows in per_code_daily:
        for row in daily_rows:
            d = row.get("trade_date")
            if d is None:
                continue
            by_date[d] = by_date.get(d, 0.0) + float(
                row.get("total_pnl") or 0.0)
    if not by_date:
        return {"max_dd": 0.0, "peak_equity": 0.0, "trough_date": None,
                "n_days": 0}

    dates = sorted(by_date)
    peak = 0.0
    max_dd = 0.0
    trough_date = None
    for d in dates:
        v = by_date[d]
        if v > peak:
            peak = v
        dd = peak - v
        if dd > max_dd:
            max_dd = dd
            trough_date = d
    return {"max_dd": max_dd, "peak_equity": peak, "trough_date": trough_date,
            "n_days": len(dates)}


# ---------------------------------------------------------------------------
# The annualized faces (report-only — no search reads them)
# ---------------------------------------------------------------------------
#: Trading days per year — the annualization base the strategy page's
#: backtest uses (``data_viz/api/services/strategy/backtest.ts``).
TRADING_DAYS_PER_YEAR: int = 252

#: The page's normalization base: one full first BUY deploys exactly 100
#: normalized money, whatever the book stacks behind it.
ONE_LOT_NOTIONAL: float = 100.0


def annualized_return(pnl: float, base: float, n_days: int) -> float:
    """``(1 + pnl / base)^(252 / n_days) − 1`` — the page's compounding
    (``annualized = (equity_level / 100)^(252 / n_trading_days) − 1``)
    taken on ``base``: 0.0 when nothing was deployed or no daily row
    exists, −1.0 when the base is lost."""
    if base <= 0.0 or n_days <= 0:
        return 0.0
    ratio = 1.0 + pnl / base
    if ratio <= 0.0:
        return -1.0
    return ratio ** (TRADING_DAYS_PER_YEAR / float(n_days)) - 1.0


def annualized_faces(total_pnl: float, total_capital: float,
                     n_days: int) -> Dict[str, Any]:
    """The annualized-return faces of one grade, both report-only:

    ``ann_return``          the PAGE metric — the return on the one-lot
                            notional (base 100). The engine has no capital
                            budget (a BUY's qty is its confidence and every
                            BUY restarts the holding clock), so the book
                            stacks without limit behind that base: this
                            face grows with the stacking and is NOT a
                            return on capital.
    ``ann_return_capital``  the same PnL compounded on the PEAK CAPITAL
                            DEPLOYED — what the ship gate's bootstrap
                            tests (``bootstrap.py`` scales each path by
                            its own peak capital), the scale-aware face.

    ``n_days`` is the pooled span with a daily row (the first BUY to the
    last close). A no-trade grade carries zeros."""
    days = int(n_days)
    return {
        "n_days": days,
        "ann_return": round(annualized_return(total_pnl, ONE_LOT_NOTIONAL,
                                              days), 6),
        "ann_return_capital": round(
            annualized_return(total_pnl, total_capital, days), 6),
    }


def excess_faces(alpha_pnl: float, beta_pnl: float, total_capital: float,
                 n_days: int) -> Dict[str, Any]:
    """The ALPHA/BETA faces of one grade (2026-12-16, user-directed
    "refactor the grading to alpha vs beta ... alpha means extra profit
    from the fluctuation") — report beside the raw faces:

    ``beta_pnl``             the MARKET BASELINE's own PnL — the
                             buy-and-hold chord of the underlying over
                             the graded span (per 60-row block in the
                             walk-forward), what any holder gets for
                             free.
    ``alpha_pnl``            the strategy's PnL less that baseline — the
                             extra profit from trading the fluctuation.
                             In a continuously falling block a flat book
                             sits at the alpha ceiling (+|gap|, pure
                             avoidance); a fully-invested book earns
                             alpha 0 — it merely matched holding.
    ``*_return``             each on the PEAK CAPITAL DEPLOYED (the
                             same base ``ann_return_capital`` uses).
    ``*_ann_return_capital`` the annualized forms (the compounding
                             convention of :func:`annualized_return`).

    All report-only — the search reads the bundle's ``loss`` / ``calmar``
    (the α Calmar the walk-forward's grades carry)."""
    cap = float(total_capital)
    days = int(n_days)
    alpha_return = (round(alpha_pnl / cap, 6) if cap > 0.0 else 0.0)
    beta_return = (round(beta_pnl / cap, 6) if cap > 0.0 else 0.0)
    return {
        "alpha_pnl": round(alpha_pnl, 4),
        "beta_pnl": round(beta_pnl, 4),
        "alpha_return": alpha_return,
        "beta_return": beta_return,
        "alpha_ann_return_capital": round(
            annualized_return(alpha_pnl, cap, days), 6),
        "beta_ann_return_capital": round(
            annualized_return(beta_pnl, cap, days), 6),
    }


# ---------------------------------------------------------------------------
# The loss
# ---------------------------------------------------------------------------
class CalmarLoss:
    """The kernel trainer's loss — minimize −Calmar under a 25% DD cap.

    Stateless; a module-level singleton is safe. ``evaluate`` implements
    the ordering template once (class docstring).
    """

    NO_TRADE_LOSS: ClassVar[float] = 1000.0
    CONSTRAINT_PENALTY: ClassVar[float] = 100.0
    CONSTRAINT_DEFICIT_WEIGHT: ClassVar[float] = 20.0
    GRADING_CAP: ClassVar[float] = 10.0

    #: Hard constraint: max drawdown (as a fraction of peak capital)
    #: must NEVER exceed 25%.
    MAX_DD_LIMIT: ClassVar[float] = 0.25
    #: Cap for the degenerate zero-drawdown Calmar — keeps the loss finite.
    CALMAR_CAP: ClassVar[float] = 1e6

    metric_name: ClassVar[str] = "calmar"

    # ------------------------------------------------------------------
    def metric(self, ev: LossEvaluation) -> float:
        """Calmar = total return / max drawdown, clamped to ±CALMAR_CAP.

        A zero-drawdown positive return is the degenerate best case →
        +cap; zero-drawdown negative → −cap; exactly zero return → 0.
        """
        dd = ev.max_dd_pct
        ret = ev.total_return
        if dd <= 0.0:
            if ret > 0.0:
                return self.CALMAR_CAP
            if ret < 0.0:
                return -self.CALMAR_CAP
            return 0.0
        return max(min(ret / dd, self.CALMAR_CAP), -self.CALMAR_CAP)

    def constraint_ok(self, ev: LossEvaluation) -> bool:
        return ev.max_dd_pct <= self.MAX_DD_LIMIT

    def constraint_deficit(self, ev: LossEvaluation) -> float:
        """How far the drawdown breaches the 25% cap, normalized [0, 1].

        A 30% DD (deficit 0.2) ranks better than a 45% DD (deficit 0.8)
        — the gradient a sweep follows back under the cap.
        """
        deficit = (ev.max_dd_pct - self.MAX_DD_LIMIT) / self.MAX_DD_LIMIT
        return min(max(deficit, 0.0), 1.0)

    def evaluate(self, ev: LossEvaluation) -> Dict[str, Any]:
        """Score one evaluation into a loss bundle (the template).

        Bundle keys: ``loss`` (minimized), ``calmar``, ``n_trades``,
        ``constraint_ok``, ``no_trades``, ``constraint_deficit``,
        ``total_return``, ``max_dd_pct``, ``violation``.
        """
        if ev.n_trades == 0:
            return {
                "loss": self.NO_TRADE_LOSS,
                self.metric_name: 0.0,
                "n_trades": 0,
                "constraint_ok": False,
                "no_trades": True,
                "constraint_deficit": 1.0,
                "total_return": round(ev.total_return, 6),
                "max_dd_pct": round(ev.max_dd_pct, 6),
                "violation": False,
            }
        value = self.metric(ev)
        ok = self.constraint_ok(ev)
        deficit = 0.0 if ok else self.constraint_deficit(ev)
        if ok:
            loss = -value
        else:
            discount = min(max(value, 0.0), self.GRADING_CAP)
            loss = (
                self.CONSTRAINT_PENALTY
                + self.CONSTRAINT_DEFICIT_WEIGHT * deficit
                - discount
            )
        return {
            "loss": round(loss, 6),
            self.metric_name: round(value, 6),
            "n_trades": ev.n_trades,
            "constraint_ok": ok,
            "no_trades": False,
            "constraint_deficit": round(deficit, 4),
            "total_return": round(ev.total_return, 6),
            "max_dd_pct": round(ev.max_dd_pct, 6),
            "violation": ev.max_dd_pct > self.MAX_DD_LIMIT,
        }


#: Module-level singleton (stateless).
CALMAR_LOSS = CalmarLoss()


__all__ = ["CALMAR_LOSS", "CalmarLoss", "LossEvaluation",
           "annualized_faces", "annualized_return", "excess_faces",
           "equity_max_drawdown", "trade_returns"]
