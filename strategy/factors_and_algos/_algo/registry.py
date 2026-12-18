"""Algo registry — the single source of truth for all algo configuration.

Adding or removing an algo only requires changes in THIS FILE:
  1. Add the algo's dotted path to ``ALGO_REGISTRY``
  2. Add its abbreviation to ``ALGO_ABBR`` (used in portfolio naming)
  3. (Optionally) change ``DEFAULT_ALGO``

Since the 2026-11-07 signals-picked-up refactor, EVERY analysis signal
family (static.label_dim 'signal_type') is ALSO selectable through
``get_algo`` as a generic pickup algo — no registry entry needed (see
``get_algo``). ``ALGO_REGISTRY`` stays for families that own a dedicated
algo package (macd's reason phrasing).
"""
from __future__ import annotations

from importlib import import_module

from strategy.factors_and_algos._algo.base import AlgoBase

# ---------------------------------------------------------------------------
#  ALGO_REGISTRY — name → dotted path of the algo package
#  Each algo package (e.g. strategy.factors_and_algos.macd) must expose
#  an ``ALGO`` singleton instance in its __init__.py.
# ---------------------------------------------------------------------------
ALGO_REGISTRY: dict[str, str] = {
    "macd": "strategy.factors_and_algos.macd",
    # The ORACLE mode (2026-11-19): the hindsight local-min/max pivot
    # tier (analysis.oracle_signals source, each pivot at the analysis
    # tier's gap-proportional favorable-move grade). A SOLO mode with its
    # own isolated module set — signals / model config / trainer
    # (``_oracle``; see ``SOLO_ALGOS`` below) — so this registry entry
    # (dedicated fetch + reason phrasing) stays the mode's ONLY footprint
    # outside its package.
    "oracle": "strategy.factors_and_algos._oracle",
    # The CUSTOM rules tier (2026-12-13, user-directed "add custom signal
    # to gate kernel"): the Analysis Signals "Custom" page's fires. A
    # dedicated entry because its events live in analysis_signals
    # .custom_signals, not history_signals — the generic family pickup
    # below would read nothing for signal_type 20. In a mixed portfolio
    # it rides the gate kernel at t only (a today-only family: never a
    # history lag input).
    "custom": "strategy.factors_and_algos._custom",
    # ChinaBond yield-curve Roof/Floor Trendlines rules (sec_type='debt',
    # 2026-12-03; house debt axiom: yield high = BUY, yield low = SELL).
    "debt_rf_reject": "strategy.factors_and_algos._debt.reject",
    "debt_rf_touch": "strategy.factors_and_algos._debt.touch",
    "debt_rf_trendline_reject": "strategy.factors_and_algos._debt.trendline_reject",
}

# ---------------------------------------------------------------------------
#  ALGO_ABBR — name → short abbreviation (for portfolio strategy_name)
#  Keeps the DB strategy_name compact in UI/logs (e.g. "portfolio:macd*0.5").
# ---------------------------------------------------------------------------
ALGO_ABBR: dict[str, str] = {
    "macd": "macd",
    "oracle": "oracle",
    "custom": "custom",
    "debt_rf_reject": "debt_rf_reject",
    "debt_rf_touch": "debt_rf_touch",
    "debt_rf_trendline_reject": "debt_rf_trendline_reject",
}

# ---------------------------------------------------------------------------
#  DEFAULT_ALGO — the algo used when --algo is omitted from the CLI
# ---------------------------------------------------------------------------
DEFAULT_ALGO: str = "macd"


# ---------------------------------------------------------------------------
#  SOLO_ALGOS — name → the dotted path of the module that TRAINS it, for
#  the algos that are a MODE of their own (2026-12-14, user-directed
#  "explicitly isolate the signals and model config and training
#  optimization in implementation as diff module to ensure no
#  intervention").
#
#  A solo algo is never blended with a signal family and is never trained
#  by the kernel trainer: its signals, its model config and its training
#  optimization live in their own package. The run / train parsers read
#  THIS declaration — the one place a mode's isolation is stated — never
#  a hardcoded name.
# ---------------------------------------------------------------------------
SOLO_ALGOS: dict[str, str] = {
    # The hindsight oracle: strategy/factors_and_algos/_oracle —
    # signals.py (the pickup of analysis.oracle_signals), config.py (the
    # model config), train/ (its exhaustive trainer).
    "oracle": "strategy.factors_and_algos._oracle.train",
}


def solo_conflict(names) -> str | None:
    """The first solo algo in ``names`` that rides beside another name
    — None when the selection is a legal one (a solo algo alone, or no
    solo algo at all)."""
    listed = list(names)
    for name in listed:
        if name in SOLO_ALGOS and len(listed) > 1:
            return name
    return None


def solo_trainer_of(name: str) -> str | None:
    """The dotted module path that trains ``name`` when it is a solo
    mode, else None (a signal family is trained by the kernel trainer
    over its portfolio)."""
    return SOLO_ALGOS.get(name)


def register_algo(name: str, dotted_path: str) -> None:
    """Register an algo package by dotted path (runtime extensibility seam)."""
    ALGO_REGISTRY[name] = dotted_path


def get_algo(name: str) -> AlgoBase:
    """Return the algo's ``ALGO`` singleton instance for ``name``.

    Two resolution tiers (signals-picked-up era, 2026-11-07):
      1. ``ALGO_REGISTRY`` — a dedicated algo package (e.g. macd, with
         its own reason phrasing) exposes an ``ALGO`` singleton.
      2. the analysis signal FAMILIES vocabulary (static.label_dim
         'signal_type' labels: mov_rsi / bollinger / ma_cross / ... /
         macd) — a generic :class:`FamilySignalAlgo` pickup instance,
         cached per family. Every family with recorded
         ``analysis_signals.history_signals`` events is selectable
         without a dedicated package.

    Both tiers return a concrete :class:`AlgoBase` subclass instance
    exposing the standard algo surface (fetch_signal_data,
    apply_signals, build_signal_reason, run_backtest, compute_daily_rows,
    build_params, DEFAULT_PARAMS, REQUIRED_COLUMNS, ALGO_PARAM_KEYS,
    ALGO_NAME, POSITION_AWARE).

    Raises ``KeyError`` if the name is neither registered nor a signal
    family. Raises ``AttributeError`` if a registered package does not
    expose an ``ALGO`` singleton.
    """
    if name in ALGO_REGISTRY:
        module = import_module(ALGO_REGISTRY[name])
        return module.ALGO
    # Generic analysis-family tier — the label vocabulary decides.
    from _common.labels import SIGNAL_TYPE_CODE
    if name in SIGNAL_TYPE_CODE:
        from strategy.factors_and_algos._algo.analysis_source import family_algo
        return family_algo(name)
    raise KeyError(
        f"unknown algo '{name}'; registered: {sorted(ALGO_REGISTRY)}; "
        f"analysis signal families: {sorted(SIGNAL_TYPE_CODE)}"
    )


def short_name(algo_name: str) -> str:
    """Abbreviate an algo name for the portfolio strategy_name (readability).

    The DB ``strategy_name`` column is TEXT, so the full name would work too,
    but abbreviations keep the name compact in UI/logs.
    """
    return ALGO_ABBR.get(algo_name, algo_name)


__all__ = [
    "ALGO_REGISTRY",
    "ALGO_ABBR",
    "DEFAULT_ALGO",
    "SOLO_ALGOS",
    "register_algo",
    "get_algo",
    "short_name",
    "solo_conflict",
    "solo_trainer_of",
]