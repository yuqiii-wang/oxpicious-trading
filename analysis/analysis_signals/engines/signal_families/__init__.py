"""The signal family registry (analysis.analysis_signals.engines.
signal_families) — the detection families, each a set of RuleEntry
subclasses (engines/rule_base.py).

  mov_rsi       RSI percentile tails (per-code adaptive quantile bars)
                + the Wilder failure-swing pattern entries (2026-11-19:
                trough → bounce → re-dip holding → cross of the bounce
                high, BUY-only, riding the same tail3 bars)
  bollinger     fixed-±kσ band breach (z computed in-engine)
  ma_cross      price-vs-MA events: the conditioned reclaim, the
                failed-rally retest, the raw-gap breach (buy-only) +
                the market-level breadth rules (Zweig thrust / 9:1
                days, 2026-10-16)
  options_wall  the strike-wall breach FLAGS (2026-12-15, the
                options -> underlying study): the close crossing the
                largest near-term open-interest strike (put / call
                wall) as OBSERVATIONAL wait rows — no wall event clears
                the bar, the family records context flags and never
                trades; data-driven universe (the option underlyings
                on the measured venues)
  options_vix   the vol-index panic family (2026-12-15, the same
                study): the derivative chain's implied-vol EVENTS as
                rule cells on the UNDERLYING — the ATR break WITH a
                vol response BUY, the vol spike gated by realized vol
                elevated BUY, the vol-collapse SELL (exit timing), the
                panic peak BUY; trigger features on the options-valid
                subsequence, response on the base close grid; regime-
                free with the trend split; same data-driven universe
  momentum      log-return tail breaches over the vol-adaptive
                momentum lookbacks (per-code adaptive quantile bars)
  rf_break      the roof/floor Donchian breakout (the prior day's
                window-extreme level — a STRUCTURAL bar; 2026-10-16)
  rebound       the drop→rebound→resolution family (2026-10-26): the
                ma-spread rebound study's graduates as rule cells —
                the big drop from the trailing-Wd high activates the
                episode, the trough-break (capitulation BUY), the
                stall just below the last high (failed-reclaim SELL,
                exit timing) and the full reclaim (continuation BUY)
                are the causal resolutions (the PE-conditioned variant
                half unlinked 2026-11-01 — the plain population only)
  macd          the classic MACD crossover family (2026-10-26): the
                typical-EMA study's product — the classic 12/26/9
                spans (the tech_stats ema12/ema26 replaced the nearby
                non-standard span 10 the same day) and the classic
                signal-line crossover as a rule cell: cross-up BUY /
                cross-down SELL (exit timing), the value source
                computing the construction in its fetch from the base
                closes
  crowdedness   the pool-level crowding tail family (2026-11-16): the
                nightly market crowdedness composite (analysis.
                market_crowdedness) as rule cells ON THE INDEX ITSELF
                — BUY below the pool's own bottom crowding tail (the
                crowd washed out — reversion), SELL above the top
                (exit timing); two axes (the raw score day spike +
                the ma5 ONLINE read) x the nested tail grid, per-code
                adaptive quantile bars; data-driven universe (the
                codes with crowdedness rows — index only)
  volatility    the realized-volatility leverage-effect tail family
                (2026-11-18): the analysis.volatility panel as rule
                cells — spike BUY when a vol axis (hv_20 / ewma_vol)
                pierces its own trailing top-q adaptive tail with
                price below its 5-rows-ago close (the fear leg — vol
                peaks cluster at price troughs, the capitulation
                washout), crush SELL when it sinks below its bottom
                tail with price within 2% of its trailing-60-row high
                (complacency at the top, exit timing); per-code
                adaptive quantile bars, nested tail carving;
                data-driven universe (the codes with volatility rows
                — index only while the panel's run scope is the study
                indices)
  hedge_pairs   the PORTFOLIO family (fresh 2026-10-24): the typical
                negative-correlation trio — two offset-opposite leg
                curves + the broad market, all three in their own RSI
                capitulation tails the same day (the co-wash BUY of
                the inverse-vol long-long pair) + the blow-off mirror
                as the equity-asymmetry check; one registry entry
                owns the pair-native cells, the mov_rsi SOURCE layer
                at the market + leg codes (the is_in_portfolio TRUE
                tier) and all wipe scopes
  seesaw        the Stock-Bond See-Saw (股债跷跷板) family (2026-12-07):
                the flight-to-quality wash as standalone cells — the
                index in its own RSI bottom-tail capitulation (the
                mov_rsi bar machinery) while the code's OWN see-saw
                gauge is ON (the rolling corr of its daily return with
                the 10Y CGB yield change above the gauge bar — the
                debt_stock_bond_seesaw / hedge-pairs-DEBT definition);
                ALL-BUY (the blow-off sell measured negative twice),
                at-least tail populations, the gauge candidates the
                strongest-first ladder; index-only universe, not
                live-wired. The reverse direction (equity → bond)
                lives in the debt scope of Short-Term Movs
                (analysis.debt_seesaw_signal, the SeesawSignalStep).
  money_flow   the four volume-weighted money-flow families (2026-12-07)
                over the ma-spread pipeline's money_flow value table
                (analysis.mov_ave_money_flow), EACH its own signal type
                so the Short-Term Movs pick strip can disable the ones a
                security's source cannot compute:
                vwap (15) the rolling / month-anchored VWAP crosses, the
                sigma-band stretch, the bounce and the reject; mfi (16)
                the Money Flow Index tail grid, failure swing and
                divergence; cmf (17) the Chaikin Money Flow buffered
                cross + divergence; ad (18) the A/D-line divergence, the
                Chaikin oscillator cross and the trend mismatch. vwap /
                mfi need turnover only; cmf / ad also the published
                high/low. Universe = the requested --codes scope
                intersected with the codes whose money-flow rows carry
                the family's inputs (fetch/inputs._money_flow.
                resolve_money_flow_universe)

The hedge_pairs universe is data-driven — ALL INDUSTRY PAIRS
since 2026-11-07 (user-directed "for hedge pairs add all industries"):
every unordered pair of the pool-'all' industry composites, the
freshest offsets score/rho as nullable metadata, the pinned showcase
pair first (fetch/inputs._hedge_pairs.resolve_hedge_pair_universe;
--codes is ignored for the family; the run walks HP_PAIR_CHUNK
chunks).
"""
from __future__ import annotations

from analysis.analysis_signals.engines.rule_base import RuleEntry
from analysis.analysis_signals.engines.signal_families.boll_std import (
    BollBandEntry,
)
from analysis.analysis_signals.engines.signal_families.crowdedness import (
    CrowdTailEntry,
)
from analysis.analysis_signals.engines.signal_families.hedge_pairs import (
    HedgePairTrioEntry,
)
from analysis.analysis_signals.engines.signal_families.macd import (
    MacdCrossEntry,
)
from analysis.analysis_signals.engines.signal_families.ma_cross import (
    MaBreadthEntry,
    MaCrossReclaimEntry,
    MaRetestEntry,
    MaGdepthEntry,
)
from analysis.analysis_signals.engines.signal_families.money_flow import (
    AdEntry,
    CmfEntry,
    MfiEntry,
    VwapEntry,
)
from analysis.analysis_signals.engines.signal_families.momentum import (
    MomentumTailEntry,
)
from analysis.analysis_signals.engines.signal_families.options_vix import (
    OvixPanicEntry,
)
from analysis.analysis_signals.engines.signal_families.options_wall import (
    WallBreachFlagEntry,
    WallCorridorEntry,
)
from analysis.analysis_signals.engines.signal_families.mov_rsi import (
    RsiFailureSwing,
    RsiTailEntry,
)
from analysis.analysis_signals.engines.signal_families.rf_break import (
    RoofFloorEntry,
)
from analysis.analysis_signals.engines.signal_families.rebound import (
    ReboundEntry,
)
from analysis.analysis_signals.engines.signal_families.seesaw import (
    SeeSawWashEntry,
)
from analysis.analysis_signals.engines.signal_families.volatility import (
    VolatilityTailEntry,
)
from analysis.analysis_signals import config as _cfg
from analysis.analysis_signals.engines.no_action.entry import (
    NO_ACTION_ENTRIES,
)

# registry order = pipeline order (the signal_type label's canonical
# ordering); each family's entries run over ONE shared fetch
SIGNAL_FAMILY_ENTRIES: dict[str, list[type[RuleEntry]]] = {
    "mov_rsi": [RsiTailEntry, RsiFailureSwing],
    "bollinger": [BollBandEntry],
    "ma_cross": [MaCrossReclaimEntry, MaRetestEntry, MaGdepthEntry,
                 MaBreadthEntry],
    "options_wall": [WallBreachFlagEntry, WallCorridorEntry],
    "options_vix": [OvixPanicEntry],
    "momentum": [MomentumTailEntry],
    "rf_break": [RoofFloorEntry],
    "rebound": [ReboundEntry],
    "macd": [MacdCrossEntry],
    "crowdedness": [CrowdTailEntry],
    "volatility": [VolatilityTailEntry],
    "vwap": [VwapEntry],
    "mfi": [MfiEntry],
    "cmf": [CmfEntry],
    "ad": [AdEntry],
    "seesaw": [SeeSawWashEntry],
    "hedge_pairs": [HedgePairTrioEntry],
}

# the NO-ACTION rule entries (2026-12-13 migration, user-directed):
# each standalone family's invalidation rules as INDEPENDENT sub
# signal type rules — the negatives' entry appended LAST (registry
# order = pipeline order: the marks need every family trigger fired
# this run, so the entry is FIRED_AWARE and runs after the positives).
# Gated on the tier's config switch (--no-no-action filters them out
# in run_family); the portfolio family is out of scope as it always
# was.
if _cfg.NO_ACTION_ENABLED:
    for _na_label, _na_entry in NO_ACTION_ENTRIES.items():
        SIGNAL_FAMILY_ENTRIES.setdefault(_na_label, []).append(_na_entry)

# the PORTFOLIO families (label → the portfolio_type label their
# groups ride in analysis_signals.portfolio_signal_rules): the family
# writes the portfolio tier tables in the same run as its rules —
# portfolio_signal_rules (one row per portfolio, wiped + rewritten),
# history_portfolio_signal_performance (the dated benefit audit,
# upsert-only) and portfolio_history_signals (the event tier with the
# member association; force purges the (sec_type, portfolio_type)
# scope, incremental upserts past max date)
FAMILY_PORTFOLIO_TYPE: dict[str, str] = {
    "hedge_pairs": "neg_corr_hedge_pair",
}


def family_label(label: str) -> str:
    """Accept 'boll_std'/'bollinger' style aliases for CLI input."""
    return "bollinger" if label in ("boll_std", "bollinger") else label


__all__ = [
    "RuleEntry",
    "SIGNAL_FAMILY_ENTRIES",
    "FAMILY_PORTFOLIO_TYPE",
    "family_label",
]
