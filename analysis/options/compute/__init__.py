"""Pure pandas computation logic for analysis.options — package form.

One module per data source / greek (see the module docstrings for the
metric semantics and industry anchors):

  skewness.py   — oi_moneyness (OI-wtd mean moneyness, positioning)
  moneyness.py  — materialized oi_moneyness series + spot daily (the
                 /oi-moneyness-series read model, exact live-SQL parity)
  oi_stats.py   — plain put/call OI ratio correlation stats
  walls.py      — strength-scored OI wall zones with lifecycle
  bands.py      — options-implied bounded-fluctuation bands
                 (nearest-to-spot zones + approach/breach states
                 and prior-session-zone events)
  iv_skew.py    — IV skew stats (ATM/25d wings/risk reversal) + iv_smile
                 (OI-wtd 3rd moment of IV, pricing)
  vix.py        — 30d model-free implied-vol index per underlying
                 (CBOE VIX methodology off raw settlement prices;
                 _constant_maturity is the shared 30d / 90d interpolation)
  vol_index_stats.py — the VIX statistical guide (2026-12-09): rolling
                 z-scores, trailing-year percentile rank, the constant-90d
                 VIX3M twin + 30/90 term ratio, realized vol + VRP
  strike_walls.py — the options-walls statistical guide (2026-12-09): the
                 per-strike near-term OI wall + whole-chain GEX profile
                 and its daily call / put wall + gamma-pin headline
  vol_spot_corr.py — rolling corr of the vol index vs spot log-returns
                 (the VIX-vs-spot "fear gauge" relation)
  greek_delta.py — delta-weighted put/call OI ratio dpcr (PCR refinement,
                 neutral 0.5)
  greek_gamma.py — GEX-style call-minus-put gamma balance (neutral 0)
  greek_vega.py  — OTM-wing vega balance, the open-interest mirror of the
                 25d risk reversal (neutral 0)

The greek_* metrics are PAIR-level CALL-vs-PUT contrasts. theta/rho
have no industry-standard positioning skew (theta ≈ −½σ²S²Γ/365 is
collinear with gamma; rho ∝ T is negligible short-dated) and are
deliberately NOT computed.

GPU note: the pipeline is plain groupby/agg/cummax/rolling on ~1M rows;
the should_use_gpu import is included per project convention (the CPU
path handles this volume in seconds, so no cuDF-specific branch is
needed).
"""
from __future__ import annotations

from analysis.options.compute.bands import compute_options_bands
from analysis.options.compute.greek_delta import (
    compute_options_greek_delta_skew_stats,
)
from analysis.options.compute.greek_gamma import (
    compute_options_greek_gamma_skew_stats,
)
from analysis.options.compute.greek_vega import (
    compute_options_greek_vega_skew_stats,
)
from analysis.options.compute.iv_skew import (
    compute_options_iv_skew_stats,
    compute_options_iv_smile_corr_stats,
)
from analysis.options.compute.moneyness import (
    compute_options_moneyness_series,
)
from analysis.options.compute.oi_stats import compute_options_oi_stats
from analysis.options.compute.skewness import compute_options_skewness_stats
from analysis.options.compute.strike_walls import (
    StrikeWallsGexComputer,
    StrikeWallsGexParams,
    StrikeWallsGexResult,
)
from analysis.options.compute.vix import compute_options_vol_index
from analysis.options.compute.vol_index_stats import (
    VolIndexStatsComputer,
    VolIndexStatsParams,
    compute_vol_index_90d,
)
from analysis.options.compute.vol_spot_corr import (
    compute_options_vol_spot_corr,
)
from analysis.options.compute.walls import compute_options_walls

# Per-greek dispatch for the greek skew pipeline (__main__), keyed by
# the greek names in analysis.options.config.GREEK_NAMES.
GREEK_SKEW_COMPUTERS = {
    "delta": compute_options_greek_delta_skew_stats,
    "gamma": compute_options_greek_gamma_skew_stats,
    "vega": compute_options_greek_vega_skew_stats,
}

__all__ = [
    "compute_options_skewness_stats",
    "compute_options_oi_stats",
    "compute_options_walls",
    "compute_options_bands",
    "compute_options_iv_skew_stats",
    "compute_options_vol_index",
    "compute_options_vol_spot_corr",
    "compute_options_iv_smile_corr_stats",
    "compute_options_moneyness_series",
    "compute_options_greek_delta_skew_stats",
    "compute_options_greek_gamma_skew_stats",
    "compute_options_greek_vega_skew_stats",
    "GREEK_SKEW_COMPUTERS",
    "VolIndexStatsComputer",
    "VolIndexStatsParams",
    "compute_vol_index_90d",
    "StrikeWallsGexComputer",
    "StrikeWallsGexParams",
    "StrikeWallsGexResult",
]
