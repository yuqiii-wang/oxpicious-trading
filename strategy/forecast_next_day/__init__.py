"""strategy.forecast_next_day — the ±kσ next-day scenario DECISION.

The nightly companion of the singleton strategy — and since 2026-12-14
its own tail hook (``sync.ForecastSyncRunner``: every
``strategy.singleton_trading`` run of the nightly portfolio decides the
scenarios for its whole scope right after its risks + portfolio sync, so
a single-code Run Strategy refreshes that code's forecast at once): per
(anchor bar date, code) the trailing-20d population σ of daily returns
projects SIX next-day closes (±1σ/±2σ/±3σ) and each scenario records
WHAT THE SINGLETON STRATEGY WOULD DECIDE under that close — the
strategy's own signal path, never a second reading of the rule cells:

  - the synthetic day's picked-up FAMILY EVENTS (``evaluation``: the
    active cells' fire → the engines' carve → the episode first-day
    K-absorb → the pickup's lowest sub type → the own-history rank);
  - the REAL kernel blend (``decision``: the code's resolved gate /
    history / continuous kernels over its real signal frame + the
    synthetic row), the engine's dust filter and its execution gate;
  - the decision's evidence (the collector's own ``__MIX__`` text, the
    constituent events) and the model config it was made under.

Results land in ``strategy.forecast_next_day`` (the Strategy → Forecast
page's table). The standalone CLI (``__main__``) runs the same service
— the nightly tier's safety-net pass and the page's Run Forecast
button.

Module layout (class-first; pydantic payloads at the boundaries):

  scenarios.py       the σ ladder — the six ScenarioSpec projections
  values.py          ScenarioValues — the synthetic-day value recompute
                     (Wilder RSI / boll z / momentum anchors / MA gaps /
                     hv20 / ewma / macd cross / mfi / vwap dev) from the
                     REAL histories
  evaluation.py      ForecastCellEvaluator (the active cells vs the
                     scenario values), the engines' carve, EpisodeGate
                     (the K-absorb), OwnHistoryRanker + pick_events (the
                     picked-up FamilyEvent)
  strategy_frames.py StrategyFrameReader — the strategy's own signal
                     path (the collector's fetch + kernel blend), read
                     without the engine
  decision.py        ScenarioDecisionBlender — the REAL KernelPipeline
                     over the real frame + the synthetic row; EngineBook
                     — the engine's execution gate
  strategy_link.py   NightlyPortfolio — the nightly portfolio's identity
                     (the tier JSON's --algo list: the selection and the
                     strategy_name)
  sync.py            ForecastService — the per-scope scenario test +
                     register write (the ONE implementation the CLI and
                     the singleton run's hook drive); ForecastSyncRunner
                     — that hook
  writer.py          ForecastWriter — the upsert boundary with the
                     ForecastRow contract + ModelConfig (the model-config
                     snapshot)
  debt_forecast.py   the debt twin: the yield-σ ladder + the three
                     Roof/Floor rules as the debt families' events

Scope: a PASSED argument, never a constant here — ``--sec-type`` (index
by default) x ``--codes`` (``_common.code_scope.CodeScope``): no
``--codes`` = the sec_type's FULL universe, every code with a close row
(the nightly / dev scope since 2026-11-29, user-directed "next day
forecast ... should have included all indexes"); ``--codes test`` = the
named test scope (test runs only); ``--codes A B`` = explicit codes. A
code with fewer closes than the σ ladder needs is skipped, never
invented. The SCENARIO-EVALUABLE families are those whose trigger
values derive from the synthetic close (mov_rsi, bollinger, momentum
FIXED anchors, volatility, ma_cross GAP variants, macd — and since
2026-12-08 the money-flow pair: vwap's stretch band and mfi's tail
grid; the crosses / slope legs / fswing / divergence cells of those
families stay kind-skipped per cell). rf_break (3-day persistence),
rebound (episode machinery), crowdedness (non-close upstream data),
custom and seesaw, and the money-flow families whose every trigger
reads the day's PUBLISHED RANGE (cmf / ad — the flow multiplier needs
the range a synthetic close has none of) cannot fire on a synthetic
day: they still sit in the gate (a real event on a lag day feeds the
history) and the model config lists them as not evaluable.

Cudf note: this module is NOT a frame pipeline — per code it walks a
few thousand scalar closes (the sanctioned per-group host boundary) and
re-blends a small real frame through the host numpy kernel core;
cudf.pandas is still activated by the entry point per house convention
(harmless here, mandatory shape for every pipeline ``__main__``).
"""
from __future__ import annotations

# the forecast's own register
FORECAST_TABLE = "strategy.forecast_next_day"

# the σ ladder: ±kσ for k in SIGMA_MULTS, both directions
SIGMA_MULTS: tuple[int, ...] = (1, 2, 3)
DIRECTIONS: tuple[str, ...] = ("down", "up")

# the trailing window of daily close-to-close returns the σ ladder
# measures (population std, ddof=0 — the bollinger σ convention)
RETURNS_WINDOW = 20

# the scenario-evaluable families (trigger values derivable at the
# synthetic day from the close + the real history) — the active_cells
# and event_confidences reads filter to these signal_type codes;
# per-cell evaluability is still decided by the bar_def kind in
# evaluation.py (and the mfi tail cells' sub_type shape — the fswing
# twins share the rolling_quantile kind but trigger on swing patterns,
# not tail breaches)
SCENARIO_FAMILIES: tuple[str, ...] = (
    "bollinger", "ma_cross", "macd", "mfi", "momentum", "mov_rsi",
    "vwap", "volatility",
)

# the nightly mixed portfolio's families that are NOT scenario-
# evaluable (never invented): rf_break needs 3-day persistence beyond
# the band, rebound is episode machinery, crowdedness reads upstream
# builds whose synthetic-day values cannot be derived from a close, the
# custom rules and seesaw read the day's turnover / range / breadth,
# and cmf / ad read the day's PUBLISHED RANGE (the money-flow multiplier
# (2*close-high-low)/(high-low) — a synthetic close has no range, so
# their crosses / divergences / oscillator structures cannot project)
SKIPPED_FAMILIES: tuple[str, ...] = (
    "ad", "cmf", "crowdedness", "custom", "rebound", "rf_break",
    "seesaw",
)

# the per-code trailing close rows fetched (covers the bar windows —
# the 5y lookback cap, was 2520 — + the 252d MA gap windows + the
# Wilder/EMA recursion warmup, one 252-row margin over their sum)
from _common.lookback import MAX_LOOKBACK as _MAX_LOOKBACK

CLOSE_ROW_LIMIT = _MAX_LOOKBACK.rows + 2 * 252

# the single source of the nightly portfolio's CLI args — the
# orchestration tier file is canonical (the forecast reads its non-oracle
# strategy.singleton_trading step's arguments verbatim; no duplicated
# family list)
NIGHTLY_TIER_JSON = "scripts/orchestration/strategy_daily.json"

# The forecast's DECISION LOGIC version — stamped into every decision
# row's model_config and compared by the incremental skip
# (``writer.ModelConfig.same_decision``): a decision made under an older
# evaluation logic is stale even at an unchanged anchor + model config,
# so the next pass (the run's tail hook or the forecast tier)
# re-forecasts it — a logic fix never needs the scope-purging ``--force``
# to land. Bump it with every change to HOW a scenario is decided.
#   1  the strategy's-own-signal refactor (2026-12-14)
#   2  the volatility tail directions fixed against the engine (the
#      spike BUY reads the TOP tail again — it had been inverted since
#      the rule-cell era) + the K-absorb window on the family's own
#      history calendar (2026-12-14)
#   3  the carve's axis-bar lookup fixed (``evaluation._axis_bars`` had
#      re-keyed the bars so that NO carved-tail event — mov_rsi /
#      momentum / volatility / mfi — survived; only bollinger / macd /
#      vwap constituents had been registering) + the INPUTS HORIZON
#      (``writer.ModelConfig.inputs_through``) in the decision identity:
#      a decision made while the analysis_signals step lagged the anchor
#      re-forecasts once the tier catches up + the volatility panel's
#      missing tail rows derived off the close ladder
#      (``values.VolPanelGap``) (2026-12-14)
#   4  the INPUT stage's rank pools bounded to the 5y lookback cap
#      (``OwnHistoryRanker`` anchors the pool at the anchor bar −
#      MAX_LOOKBACK.days, mirroring the kernel stage's own cap; was the
#      code's whole event history) + the bar windows' 5y cap
#      (2026-12-15)
#   5  the decision rows stamp THE TRIGGER READINGS (the
#      Model-config-trigger UI's data; the decisions themselves are
#      unchanged): the history kernel's lag-day readings, the continuous
#      dims' reference ranks off the analysis valuation / risk curves,
#      and the simplified position level (the buys accumulated since the
#      last full-exit sell, on the 100 base) — the whole register
#      re-forecasts once so every row carries them (2026-12-15)
#   6  the trigger readings on the FULL grid: the blend stamps every
#      searched descriptor on every lag day (explicit 0.0 where a day
#      read nothing — it was cell-by-cell, so a non-live cell's lag day
#      carried no reading at all) and the collector imports the rank
#      reference for EVERY registry dim of the scope (it was the
#      kernel's live dims only) — the whole register re-forecasts once
#      so every HISTORY / CONTINUOUS KERNELS row carries a confidence
#      value (2026-12-15)
FORECAST_LOGIC_VERSION: int = 6

__all__ = [
    "FORECAST_TABLE",
    "SIGMA_MULTS",
    "DIRECTIONS",
    "RETURNS_WINDOW",
    "SCENARIO_FAMILIES",
    "SKIPPED_FAMILIES",
    "CLOSE_ROW_LIMIT",
    "NIGHTLY_TIER_JSON",
    "FORECAST_LOGIC_VERSION",
]
