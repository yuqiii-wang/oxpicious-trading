"""Entry point for analysis.pe_and_dividends.pe — the PE PROCESS.

Run via ``python -m analysis.pe_and_dividends.pe``.

(2026-12-17, user-directed "split analysis.pe_and_dividends to two main
processes to pe and dividends, pe is a weekly analysis task, dividend is
a monthly analysis task".) The WEEKLY analysis task over the shared
pe_and_dividends machinery (analysis_weekly tier): the 'pe' stage only,
across all four sec_types (index / etf / stock / industry — 'industry'
last). Writes:

  - analysis.pe — per-(sec_type, code, date) raw PE (invalid values
    masked), per-key incremental (the 2026-12-07 caution-19708 probe);
  - analysis.pe_pct — monthly trailing percentile bands of the pe
    series (pe/pct_bands.py);
  - analysis.pe_pct_streaks — band-break excursion streaks
    (pe/pct_streaks.py — wholesale rebuild per sec_type, episodes shift
    with new data);
  - analysis.pe_ratio — the PE ratio vs the SSE Composite benchmark
    (pe/ratio.py — PK-incremental, benchmark-intersected dates);
  - analysis.pe_codes — the per-code summary the /codes endpoint reads.

The dividend-side stages (yields / estimation curve / delivery audit)
are the MONTHLY dividends process — ``analysis.pe_and_dividends.dividends``.

Cadence: WEEKLY — the arrangement's calendar-weekly boundary (due 7
days after the last normal exit, the first trading night at/after
re-drives it) in the non-daily pass behind analysis_daily (its build
sources are in by then). The index/industry pe stages additionally
self-gate on NEW source pe (fetch.pe_stage_due — their only pe source
is the weekly CSIndex peg merge; a run fired before/after a failed
merge skips those stages rather than fetch-and-write-nothing), so
pe:index / pe:industry trail the bars frontier by up to ~8 days by
design. The etf/stock pe sources are daily builds — a weekly run fills
the week's missing keys in one pass. --force / --code / --archive
bypass the gate.

--archive mode (user-directed 2026-12-16, _common.archive_compare):
the FULL-history source-vs-DB key compare for the pe stage per
sec_type — see _common/runner.py (_detect_archive_pe_plans).
"""
from __future__ import annotations

# Runtime bootstrap — pre-check → silence warnings → cudf.pandas hook →
# UTF-8 stdout. MUST run before the pandas-importing modules below
# (the pe / dividends package __init__ files are import-light on
# purpose so this bootstrap is always first under python -m).
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

from analysis.pe_and_dividends._common.runner import PeDividendsProcess


class PeAnalysis(PeDividendsProcess):
    """The WEEKLY PE process — the 'pe' stage only (see runner.py)."""

    title = "ANALYZE PE (INDEX + ETF + STOCK + INDUSTRY, WEEKLY)"
    stages = frozenset({"pe"})


if __name__ == "__main__":
    PeAnalysis().execute()
