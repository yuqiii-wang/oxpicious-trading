"""Config for analysis.analysis_signals.valuation — one frozen config: the table, the
valuation type codes, the per-type trailing-rank windows and the
identity-registry copy live here. The debt windows are IMPORTED from
analysis.debt_analytics so the spread rank stays the policy-bound
calibration the studies measured (single source of truth — drift here
would silently diverge the valuation rank from the shipped policy-bound
band semantics)."""
from __future__ import annotations

from dataclasses import dataclass

from _common.labels import SEC_TYPE_CODE, VALUATION_TYPE_CODE
from analysis.debt_analytics.config import (
    POLICY_BOUND_MIN_OBS,
    POLICY_BOUND_WINDOW,
    DebtAnalyticsConfig,
    CONFIG as DEBT_CONFIG,
)

# --- output table (database/sql/analysis/analysis_signals/valuation.sql) --
TABLE = "analysis_signals.valuation"
ANALYSIS_NAME = "valuation"
ANALYSIS_DESCRIPTION = (
    "The Analysis Signals 'Valuation' page's substrate (run scope: every "
    "code of the enabled sec_types its valuation type publishes for — "
    "equity scopes from analysis.pe / analysis.pe_ratio, debt from the "
    "ChinaBond curve registry): per (sec_type, code, date, "
    "valuation_type) the valuation LEVEL (pe / the PE ratio vs the SSE "
    "Composite benchmark / spread to treasury / spread to the OMO "
    "policy step / the equity-bond premium 股债性价比 — 100/PE minus the "
    "10Y CGB yield in bp, the debt-analytics equity-premium definition — "
    "/ the reverse bond-equity premium 债股性价比 — the series' raw yield "
    "minus the SSE Composite's earnings yield in bp) — the level rule's "
    "curve reads it — plus the level's own-history trailing percentile "
    "rank (NULL inside the warm-up head). The rules step writes the "
    "page's rule rows (analysis_signals.valuation_rules: one rule per valuation "
    "type x valuation sub type, each naming its curve and its forecast "
    "evaluation); the evaluation step writes "
    "analysis_signals.valuation_performance — the DATED FORECAST RUNS: a run "
    "stands on each month end and states, per (target, horizon "
    "1y / 2y / 3y / 5y), the high / low the TARGET curve reaches over "
    "the next horizon rows after that date (empty below one month of "
    "rows; the targets are the rule's own curve and, since 2026-12-07, "
    "the security's underlying movement curve with no benchmark)"
)

# --- valuation types (static.label_dim 'valuation_type') ------------------
# The page's TYPE pick — WHICH valuation measure a rule's curve reads.
TYPE_PE = VALUATION_TYPE_CODE["pe"]
TYPE_PE_RATIO = VALUATION_TYPE_CODE["pe_ratio"]
TYPE_SPREAD_TREASURY = VALUATION_TYPE_CODE["spread_treasury"]
TYPE_SPREAD_POLICY = VALUATION_TYPE_CODE["spread_policy"]
TYPE_EQUITY_BOND_PREMIUM = VALUATION_TYPE_CODE["equity_bond_premium"]
TYPE_BOND_EQUITY_PREMIUM = VALUATION_TYPE_CODE["bond_equity_premium"]

# --- the rules-definition version -------------------------------------------
# The monthly premium review pass (analysis.analysis_signals.valuation_monthly)
# fingerprints each tracked type's rule DOCUMENT plus the substrate
# constants the curve is computed from (the benchmark legs, the windows
# below). A change to the computation that the documents do NOT carry —
# a formula edit inside a step, a fetch-shape change — must BUMP THIS so
# the next monthly pass reads the definition as adjusted and reruns the
# full history performance. Documented text edits (a note, an
# expectation clause) ride the documents themselves and are seen without
# a bump.
RULES_VERSION = 1

# --- the equity-bond premium (股债性价比) benchmark legs -------------------
# The RISK-FREE leg of the equity-side premium rides the debt-analytics
# equity-premium step's own benchmark column (config.erp_benchmark,
# 'cb_10y' — single source of truth; the treasury fetch frame carries it).
ERP_TREASURY_COL = DEBT_CONFIG.erp_benchmark
# The EQUITY leg of the debt-side reverse premium — the SSE Composite's
# PE (analysis.pe, sec_type index): the pe_ratio stage's benchmark code,
# IMPORTED (never a copied literal — the two benchmarks must not drift).
from analysis.pe_and_dividends.pe.config import (  # noqa: E402
    PE_RATIO_BENCHMARK_CODE as ERP_EQUITY_BENCHMARK_CODE,
)

# --- the sec_types the pipeline covers, in run order ---------------------
# Equity first (each independent), debt last (its sources are the bond
# tables; the registry derives at run time).
SEC_TYPES = ("index", "etf", "stock", "industry", "debt")

# --- the equity PE trailing rank ------------------------------------------
# 756 rows (~3 interbank years) with a 252-row minimum — the same window
# the debt family's ERP percentile uses (erp_window/erp_min_obs), so the
# equity and the ERP readings stay comparable.
PE_WINDOW = 756
PE_MIN_OBS = 252

# --- the debt spreads' trailing rank --------------------------------------
# The policy-bound calibration verbatim (504 / 404): the spread rank the
# 政策利率边界 study measured and the Short-Term Movs debt panel ships.
DEBT_WINDOW = POLICY_BOUND_WINDOW
DEBT_MIN_OBS = POLICY_BOUND_MIN_OBS


@dataclass(frozen=True)
class ValuationConfig:
    """Every knob of the two steps (the defaults ARE the shipped
    definitions documented in the table's DDL)."""

    pe_window: int = PE_WINDOW
    pe_min_obs: int = PE_MIN_OBS
    debt_window: int = DEBT_WINDOW
    debt_min_obs: int = DEBT_MIN_OBS
    # The debt step rides the SHARED debt-analytics config object: the
    # registry builder (build_yield_observation_frame) and the OMO step
    # (PolicyBoundStep) read their tenor / carry settings from it.
    debt: DebtAnalyticsConfig = DEBT_CONFIG


# The row contract of analysis_signals.valuation (the two steps emit frames in
# this column order; the writers project onto it). ONE row per source
# level — `value` NOT NULL, `pct_rank` NaN (-> NULL) inside the trailing
# window's warm-up head.
OUT_COLUMNS = ("sec_type", "code", "date", "valuation_type", "value",
               "pct_rank")

SEC_TYPE_CODES = {st: SEC_TYPE_CODE[st] for st in SEC_TYPES}
