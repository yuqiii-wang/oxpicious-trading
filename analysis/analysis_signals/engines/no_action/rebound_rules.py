"""rebound's no-action rules (engines/no_action/rebound_rules.py).

`rebound_squeeze_buy` (NO BUY — SHIPPED 2026-11-27, the per-family
noise study; quiet_market.py) — a capitulation / reclaim trigger out
of a COMPRESSED 20-row close range: the drop->rebound machine fired
on a market that is sitting still.

`rebound_volcontr_buy` (NO BUY — SHIPPED 2026-11-27, second batch; the
rebound family study; quiet_market.py) — a CAPITULATION trough break
inside a VOLATILITY LULL: the 20-row realized vol contracted against
its own 60-row level. Measured in production form on the capitulation
buys: -1.06% / 29% hit vs kept +1.17% / 61% (1.3% of fired buys;
pooled CI [+109,+306], within-cell +201bp [+49,+279], 12/14 codes;
harm monotone across horizons 3d -0.45% -> 20d -2.43%). It separates
in 5/7 years — NOT in 2021 (10 marks, +1.44%) and 2025 (13 marks,
+1.73%), both thin. The same lull on RECLAIM buys measures fine
(+0.53% / 70%), so the rule is scoped to the capitulation sub types;
its overlap with `rebound_squeeze_buy` is near zero (0.1% both).

`rebound_pe_deadzone` (NO BUY — RETIRED 2026-11-19: the marked buys
measured BETTER, +1.57% vs kept +1.27%, 4/6 years — the variant-era
fwd60 evidence does not transfer to the gate-passing plain
population) — MEASURED (the 2026-10-26 barbell study): the
capitulation bounce is cheap20 +6.64% fwd20 (the valuation floor)
and rich20 +2.18% but +6.46% fwd60 (the knife takes a month to
stop, the snapback real) — while MIDDLE PE has NO 60d edge at all.
A capit trigger at middle PE is the dead zone: not cheap enough to
be the floor, not rich enough for the violent snapback. The pe-boost
PK axis that productized this was UNLINKED 2026-11-01 (the variant
rows are gone) — the MEASUREMENT stands, unencoded; this rule
re-expresses it as overlay advice.

The PE percentile is re-derived independently: today's PE among
the code's own PRIOR PE readings within the 5y lookback cap
(>= NO_ACTION_PE_MIN_PERIODS observations in the window, strictly
prior values — no look-ahead). The frame
still carries the `pe` column (the rebound fetch LEFT JOINs
stats.index_valuation). This is the module's ONE sanctioned host
boundary (a per-code gather/index algorithm — sorted insertion
over prior-only values, host_array in, host ndarray back into the
frame); a NaN PE (no valuation row) never marks — no evidence, no
claim.
"""
from __future__ import annotations

from bisect import insort, bisect_left
from collections import deque
from typing import ClassVar

import numpy as np
import pandas as pd

from _common.df_utils import host_array, safe_columns
from _common.lookback import MAX_LOOKBACK

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.no_action.base import NoActionRule
from analysis.analysis_signals.engines.no_action.quiet_market import (
    QuietRangeBuy,
    VolLullBuy,
)


def pe_percentile(codes: np.ndarray, dates_us: np.ndarray,
                  pe: np.ndarray, min_periods: int) -> np.ndarray:
    """The prior-only PE percentile per (code, row): pe[t] ranked
    among the code's STRICTLY PRIOR valid PE readings within the 5y
    lookback cap (``MAX_LOOKBACK.days`` calendar days ending at t —
    older readings evicted; was all-prior since 2026-10), 0..1, NaN
    before ``min_periods`` in-window prior observations or at a NaN
    PE. Rows are walked in (code, date) order regardless of the
    frame's own ordering (a lexsort permutation) — the host boundary
    core: per code a value-sorted list ranks the day and a
    date-ordered deque evicts the expired readings."""
    n = len(codes)
    code_id = np.empty(n, dtype=np.int64)
    ids: dict[str, int] = {}
    for i in range(n):
        c = str(codes[i])
        code_id[i] = ids.setdefault(c, len(ids))
    order = np.lexsort((dates_us, code_id))
    out = np.full(n, np.nan, dtype="float64")
    prior: list[list[float]] = [[] for _ in range(len(ids))]
    dates: list[deque] = [deque() for _ in range(len(ids))]
    cutoff_us = float(MAX_LOOKBACK.days) * 86_400_000_000.0
    for i in order:
        v = pe[i]
        if np.isnan(v):
            continue  # no valuation row — no claim either way
        ci = code_id[i]
        lst, seen = prior[ci], dates[ci]
        oldest = dates_us[i] - cutoff_us
        while seen and seen[0][0] < oldest:
            _, old_v = seen.popleft()
            del lst[bisect_left(lst, old_v)]
        if len(lst) >= min_periods:
            out[i] = bisect_left(lst, v) / len(lst)
        insort(lst, float(v))
        seen.append((int(dates_us[i]), float(v)))
    return out


class ReboundPeDeadzone(NoActionRule):
    """NO BUY at a capitulation trigger in the middle-PE dead zone."""

    REASON: ClassVar[str] = "rebound_pe_deadzone"
    FAMILY: ClassVar[str | None] = "rebound"
    ACTIONS: ClassVar[tuple[str, ...]] = ("buy",)
    SUB_TYPES: ClassVar[tuple[str, ...]] = ("rebound_capit_60",
                                            "rebound_capit_252")
    CONTEXT_COLS: ClassVar[tuple[str, ...]] = ("_na_pe_pct",)

    def attach(self, frame: pd.DataFrame, ctx) -> None:
        if "_na_pe_pct" in set(safe_columns(frame)):
            return
        codes = host_array(frame["code"])
        dates_us = host_array(frame["date"]).astype("int64")
        pe = host_array(frame["pe"].to_numpy(dtype="float64",
                                             na_value=np.nan))
        frame["_na_pe_pct"] = pe_percentile(
            codes, dates_us, pe, cfg.NO_ACTION_PE_MIN_PERIODS)

    def condition(self, row: dict, ctxv: dict) -> bool:
        p = ctxv.get("_na_pe_pct")
        if p is None or np.isnan(p):
            return False
        lo, hi = cfg.NO_ACTION_PE_DEADZONE
        return lo <= p < hi

    def condition_params(self) -> dict:
        lo, hi = cfg.NO_ACTION_PE_DEADZONE
        return {
            "pe_pct": f"today's PE among the code's own prior "
                      f"readings (min {cfg.NO_ACTION_PE_MIN_PERIODS})",
            "deadzone": [lo, hi],
            "evidence": "measured 2026-10-26: cheap20 +6.64% fwd20 / "
                        "rich20 +6.46% fwd60 / middle +-1% no edge",
        }


class ReboundSqueezeBuy(QuietRangeBuy):
    """NO BUY at a rebound trigger out of a compressed close range —
    a quiet-market rebound (measured 2026-11-27: marked -0.01% vs
    kept +1.31%, 1.7% of fired buys, within-cell +73bp, 6/6 years):
    the capitulation / reclaim fired on a market that is sitting
    still."""

    REASON: ClassVar[str] = "rebound_squeeze_buy"
    FAMILY: ClassVar[str] = "rebound"


class ReboundVolLullBuy(VolLullBuy):
    """NO BUY at a CAPITULATION trigger inside a volatility lull — the
    20-row realized vol contracted against its own 60-row level: a
    capitulation is a volatility event, so a quiet trough break is a
    drift wearing a capitulation costume (measured 2026-11-27: -1.06%
    / 29% hit vs kept +1.17% / 61%, 1.3% of fired buys). Scoped to the
    capitulation sub types — the lull on reclaim buys measures fine."""

    REASON: ClassVar[str] = "rebound_volcontr_buy"
    FAMILY: ClassVar[str] = "rebound"
    SUB_TYPES: ClassVar[tuple[str, ...]] = ("rebound_capit_60",
                                            "rebound_capit_252")


__all__ = ["ReboundPeDeadzone", "ReboundSqueezeBuy", "ReboundVolLullBuy",
           "pe_percentile"]
