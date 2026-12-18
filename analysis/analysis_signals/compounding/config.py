"""Constants of the COMPOUNDING pass (analysis.analysis_signals.compounding).

The pass is the pipeline's POST-FAMILY step (2026-12-15, user-directed
after the co-fire study of the same day: "add is_compounding in
signal_rules … then implement above study"). Same-side co-occurrence
COMPOUNDS — the fired day-sides carrying n detection families measure a
monotonely steeper forward blend than a lone family's (buy +0.31% lone
-> +0.68% / +1.02% / +1.36% at n = 2 / 3 / 4+, 7 of 7 years, inside
every market-breadth band; sells the same shape) — so every standalone
TRADING cell gets a CO-FIRE TWIN: the same rule, its population the
plain cell's triggers on the (code, date) day-sides where at least one
OTHER detection family fires the SAME side, carrying its own measured
evidence. The constants live here (not in the parent config) because
they are NOT a family rule definition: the monthly rules-review gate
fingerprints the families' own definitions, and a twin is derived
anew from the store on every pass.
"""
from __future__ import annotations

from _common.labels import ACTION_CODE, SIGNAL_SUB_TYPE_CODE

# a day-side COMPOUNDS when at least this many detection families fire
# the SAME side on the (code, date) — the plain cell's own family plus
# at least one OTHER family (the study's n >= 2 cohort)
MIN_FAMILIES = 2

# the pass's definition stamp on every twin (rule_params.compounding.
# version) — bump when the twin's DEFINITION changes (the partner
# scope, the population rule), never for a wording change. 2 = the
# PAIR RULES ride the block (compounding.pairs — the "<signal-1> +
# <signal-2>" rules, 2026-12-15); the any-family population is unchanged
# 3 = the OPTIONS CO-FIRE WINDOW (2026-12-16): a pair whose bearer or
# partner is an options family counts the partner's same-side signal
# within the prior OPTIONS_PAIR_WINDOW_ROWS traded rows, and the wall
# breaches join as a partner-only family; every other pair and twin is
# unchanged
COMPOUNDING_VERSION = 4
# 4 = the OPTIONS EUPHORIA-PEAK SELL FLAG joins the observational
# partner fires (2026-12-16, user-directed "on vix peak must consider
# buy or sell if underlying observed significant rise or fall"):
# ovix_euphoria_peak's wait rows partner regular SELL cells through the
# options window beside the wall breaches; every other pair and twin is
# unchanged

# the definition sentence carried on every twin (rule_params.compounding.
# definition) — the pass's one-line contract
DEFINITION = ("co-fire twin: the plain cell's triggers on the (code, date) "
              "day-sides where another detection family fires the same side")

# THE OPTIONS CO-FIRE WINDOW (2026-12-16, user-directed "options wall and
# vix by what combination with that regular signals can give a good
# result ... implement signals rules as compounding"; study
# temp_scripts/options_compound_study/, doc
# docs/options_compounding_study_2026-12-16.md). An options signal and a
# regular Short-Term-Movs signal almost never fire the SAME day (the
# 2026-12-15 same-day pair grain listed 0 options pairs on the index
# underlyings) — the co-fire is an EPISODE relation: the partner's
# same-side signal lies within the prior W traded rows of the code's own
# grid. W = 2 x REENTRY_EXIT_DAYS (the episode absorb of every family):
# index underlyings, regular BUY events with an options_vix BUY in the
# prior 10 rows +1.58% (70% hit) vs +0.78% without; the spike cell with a
# Bollinger BUY +3.11% (81%) vs +1.32%, with Momentum +4.30% vs +0.68%;
# positive on all three codes, 5-6 of 6-7 years (w=0 / 5 / 10 / 20 all
# measured — a plateau over 5..10, dilution at 20). Applies ONLY to a
# pair whose bearer or partner is an options family (OPTIONS_FAMILIES);
# every regular x regular pair keeps the same-day grain
OPTIONS_PAIR_WINDOW_ROWS = 10

# the definition sentence of an options cell's own twin (its population
# is the window co-fire — the same-day one is empty)
DEFINITION_OPTIONS = (
    f"co-fire twin: the options cell's triggers on the (code, date) "
    f"day-sides where another signal family fired the same side within "
    f"the prior {OPTIONS_PAIR_WINDOW_ROWS} traded rows (the options "
    f"co-fire window)")

# the OBSERVATIONAL options events as PARTNER fires (never a twin
# bearer): their rows are wait rows (action wait), so they carry no
# side in fired_events — the fetch maps each to its own direction:
#   ow_put_breach       BUY   the close crossing BELOW the put wall
#                             (the capitulation side a regular BUY
#                             compounds with)
#   ow_call_breach      SELL  the close crossing ABOVE the call wall
#   ovix_euphoria_peak  SELL  the vol index at a statistical extreme
#                             (the stored vol_z_20 >= 2.0) reached by a
#                             significant rise, on an UP leg (2026-12-16,
#                             user-directed "on vix peak must consider buy
#                             or sell if underlying observed significant
#                             rise or fall"; the bar re-measured 2026-12-17
#                             from the vol-ATH level to the z-extreme test
#                             — the consider-sell context a regular SELL
#                             compounds with; the standalone SELL measured
#                             out AGAIN: -1.31%/event, hit 52% — tops
#                             continue)
OBSERVATION_SIDE: dict[int, int] = {
    SIGNAL_SUB_TYPE_CODE["ow_put_breach"]: ACTION_CODE["buy"],
    SIGNAL_SUB_TYPE_CODE["ow_call_breach"]: ACTION_CODE["sell"],
    SIGNAL_SUB_TYPE_CODE["ovix_euphoria_peak"]: ACTION_CODE["sell"],
    # the 2026-12-17 wall rules study's wait rows (the trading
    # graduate ow_exit_flush_low needs no mapping — a real buy fire):
    #   ow_exit_noise_low   SELL  the corridor's sub-fluctuation EXIT_LOW
    #                             (the continuation flag a regular SELL
    #                             compounds with)
    #   ow_put_reclaim      BUY   the close back INSIDE the put wall
    #                             after a breach (the support
    #                             re-established side)
    #   ow_call_relose      SELL  the close back INSIDE the call wall
    #                             after a breach (the resistance
    #                             re-established side)
    SIGNAL_SUB_TYPE_CODE["ow_exit_noise_low"]: ACTION_CODE["sell"],
    SIGNAL_SUB_TYPE_CODE["ow_put_reclaim"]: ACTION_CODE["buy"],
    SIGNAL_SUB_TYPE_CODE["ow_call_relose"]: ACTION_CODE["sell"],
}

# SQL write chunk (codes per INSERT … SELECT statement) — the fetch
# chunk convention (fetch.inputs._shared._FETCH_CODE_CHUNK): every
# statement stays on its own codes' hash partitions
WRITE_CODE_CHUNK = 32

# WHICH DAY GRID each family's own engine measures on. A twin's
# population must be measured on the same one (its triggers' "h traded
# days after" and the day's trend classification both depend on the
# rows around them). Verified 2026-12-15 on the all-index universe: per
# grid the pass reproduces the plain cells' own stored snapshots
# exactly (n and dir_ave to 4 decimals); on a foreign grid the four
# groups below mismatched by 5-25% of their cells.
GRID_BASE_CLEAN = "base_clean"        # close rows, the OHLC-estimated excluded — the default
GRID_BASE_ALL = "base_all"            # every close row (money_flow_inputs admits no exclusion)
GRID_MA_GAP = "ma_gap"                # the mov_ave gap table's own (code, date) population
GRID_RF_ESTIMATES = "rf_estimates"    # the roof/floor estimates table's breakout-method rows
FAMILY_GRIDS: dict[str, str] = {
    "vwap": GRID_BASE_ALL,
    "mfi": GRID_BASE_ALL,
    "cmf": GRID_BASE_ALL,
    "ad": GRID_BASE_ALL,
    "ma_cross": GRID_MA_GAP,
    "rf_break": GRID_RF_ESTIMATES,
}
