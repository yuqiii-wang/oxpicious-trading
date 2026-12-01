"""builds.market_regimes — daily market-REGIME state build (ETF+Index+Stock).

Populates stats.market_regimes (see
database/sql/stats/market_regimes.sql): one row per (sec_type,
code, TRADING date) — the DAILY 4-state regime label (calm / hot /
panic / quiet) derived from two no-look-ahead trailing legs (the px_vol
log_level convention): vol_z = z of the code's EWMA realized
return-volatility vs its own trailing moments, amt_z = z of
log(trading_amount) vs its own trailing moments — both SHIFTED 1 row.
The same run also MATERIALIZES the derived stats.market_regime_spans
shading table (one row per CONTIGUOUS same-regime run — the former
per-query VIEW the /api/analysis/market-regimes endpoint reads).
REPLACES builds.market_hypes (the boolean episode detector over the
dropped stats.mov_ave_market_hypes).

Phase-A study basis: docs/market_regimes_study.md + temp_scripts/
study_market_regimes_weights.py (index mov_rsi/mov_std: the regime
split carries materially different forward behavior — reversal means
5-9x stronger in hot/panic than calm; the taxonomy's bars are the
study's chosen calibration).

Module layout (cross_stats convention):
  config.py      — pure constants (tables, detector params, incremental
                   windows / tolerances, source view names)
  fetch.py       — DB reads only (per-sec_type source: full history or a
                   warm-start window)
  compute.py     — pure pandas/cudf compute (features -> label -> spans)
                   + the shared write-boundary helpers
  incremental.py — the DEFAULT run: scope detection, warm-start
                   recompute, drift audit, code-aligned chunked writes
                   (registry + derived spans advanced row by row)
  runner.py      — orchestration + the WHOLESALE path's DELETE-scope /
                   chunked COPY writes (--force / --code)
  __main__.py    — thin CLI (--force / --sec-type / --code)

Rebuild semantics. The detector is causal (trailing windows, both legs
shifted), so the DEFAULT run is INCREMENTAL (incremental.py): each code
is recomputed from a warm-start window and only its missing rows are
written — bit-identical to a full recompute from the window's
INC_HIST_ROWS-th row on. Because ETF adj_close back-adjustments (and
source corrections) DO rewrite price history, the stored rows of that
exact region are audited against the recompute every run; a code whose
rows no longer reproduce is rebuilt WHOLE from its FULL history, so a
history rewrite costs the affected codes, never the table. --force (and
--code) takes the wholesale path instead: every requested scope's rows
recomputed from the FULL per-code history, --force additionally
truncating both tables upfront.
"""
# cudf.pandas activation — must run before pandas first import (the
# config / fetch / compute / runner submodules import pandas at module
# scope; importing this package activates the hook first).
from _common.df_utils._activate import activate

activate()

from builds.market_regimes.config import (  # noqa: E402
    MARKET_REGIME_SPANS_COLUMNS,
    MARKET_REGIMES_COLUMNS,
    MARKET_REGIMES_DESCRIPTION,
    REGIMES,
    SPANS_TABLE,
    TABLE,
)
from builds.market_regimes.runner import (  # noqa: E402
    MarketRegimesRunner,
)

__all__ = [
    "MARKET_REGIME_SPANS_COLUMNS",
    "MARKET_REGIMES_COLUMNS",
    "MARKET_REGIMES_DESCRIPTION",
    "REGIMES",
    "SPANS_TABLE",
    "TABLE",
    "MarketRegimesRunner",
]
