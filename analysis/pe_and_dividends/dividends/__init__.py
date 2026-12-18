"""Dividend-side logic for analysis.pe_and_dividends.

  - dividends.compute — trailing-12m DPS (event-based rolling 365d
                        sum), the index dividend_yield (cap-weighted
                        constituent-yield aggregation) and the
                        etf/stock dividend_yield (trailing-12m DPS /
                        close, merge_asof)
  - dividends.config  — analysis.dividends identity + the trailing-12m
                        dividend window
  - dividends.tech_stats — the dividend price estimation curve stage
                        (analysis.dividend_est, ETF only)
  - dividends.deliveries — the rolling 5y dividend delivery audit stage
                        (analysis.dividend_deliveries)
  - dividends.__main__ — the MONTHLY dividends process entry point
                        (the 'dividends' / 'tech' / 'deliveries'
                        stages; 2026-12-17 process split)

Import-light ON PURPOSE: ``python -m analysis.pe_and_dividends.dividends``
imports this package BEFORE dividends/__main__.py can run its cudf.pandas
bootstrap, so this file must never pull in a pandas-importing module
(consumers import from the sibling modules — dividends.compute etc. —
directly).
"""
