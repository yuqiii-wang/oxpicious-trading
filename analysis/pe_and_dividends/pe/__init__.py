"""PE-side logic for analysis.pe_and_dividends.

  - pe.compute     — clean_pe: raw PE with the invalid-value rule
                     applied (PE <= 0 / NULL → NaN)
  - pe.config      — analysis.pe identity + the pe_pct[_streaks]
                     bands-and-streaks settings
  - pe.pct_bands   — monthly trailing percentile BANDS of pe
                     (analysis.pe_pct)
  - pe.pct_streaks — band-break excursion STREAKS audited against those
                     bands (analysis.pe_pct_streaks — the
                     mov_ave_high_low_pct[_streaks] pattern)
  - pe.__main__    — the WEEKLY PE process entry point (the 'pe' stage;
                     2026-12-17 process split)

Import-light ON PURPOSE: ``python -m analysis.pe_and_dividends.pe``
imports this package BEFORE pe/__main__.py can run its cudf.pandas
bootstrap, so this file must never pull in a pandas-importing module
(consumers import from the sibling modules — pe.compute etc. —
directly).
"""
