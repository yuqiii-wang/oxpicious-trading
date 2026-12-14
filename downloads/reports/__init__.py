"""downloads.reports — the FINANCIAL-REPORT archive tier.

Per-exchange one-shot full-backfill services for the periodic-report
corpora builds.financial_report parses:

  · downloads.reports.szse.archive — SZ stock periodic reports
    (temps/szse_stock_reports) + SZ ETF/fund quarterly+H1/FY reports
    (temps/szse_etf_reports)
  · downloads.reports.sse.archive — SS stock top-10-holder payloads
    (temps/sse_stock_holders) + SS fund H1/FY reports
    (temps/sse_fund_reports)

Archive mode drives the EXISTING fetch layers with their per-code
freshness skips bypassed and pagination run to exhaustion — the
incremental services (quarterly/semiannual tiers) keep both shortcuts
and own the ongoing refreshes; the archive identities are once-tier
jobs whose success satisfies their window.
"""
