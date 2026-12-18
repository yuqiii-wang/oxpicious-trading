"""SSE financial-report archive entry point (once tier).

    python -m downloads.reports.sse.archive

The one-shot full backfill of the SSE periodic-report corpora:

  1. SS stock top-10-holder structured payloads (XBRL query — the
     structured latest snapshot stays; fast: ~8 s per code)
     → temps/sse_stock_holders/
  2. SS stock periodic reports (Q1/H1/Q3/FY PDFs + beside-the-PDF .md)
     for the importance-rank <= 1 universe → temps/sse_stock_reports/
     (2026-12-13: the listed-company disclosure PDFs are crawled after
     all — the Aliyun acw_sc__v2 challenge on the /disclosure/listedinfo/
     paths is solved in-process by the runner)
  3. SS fund periodic reports (半年报/年报 PDFs + beside-the-PDF .md)
     for the importance-rank <= 1 universe → temps/sse_fund_reports/

Archive mode bypasses the per-code freshness skips (30-day payloads,
90-day report corpora) and paginates each code's announcement history
to exhaustion. The ongoing INCREMENTAL refreshes stay with the quarterly
(downloads.stock.sse.holders, downloads.stock.sse.reports) and
semiannual (downloads.etf.sse.reports) services; this identity is a
downloads_once archive job whose success satisfies its window. Pacing
inherits the configured anti-bot sleeps (180 s per PDF) — override only
via --sleep-sec when directed.
"""
from __future__ import annotations

import argparse

from downloads._common import DEFAULT_START_DATE, DownloadJob

from _common.log_setup import setup_logging  # noqa: E402
logger = setup_logging("reports_sse_archive")

# This identity's own chunk-ledger key (monitor.non_daily_progress /
# non_daily_task_state) — all corpora of the archive share it.
SERVICE = "downloads.reports.sse.archive"


class SseFinancialReportsArchiveDownload(DownloadJob):
    """DownloadJob for the SSE financial-report archive (holder payloads
    + stock-report PDFs + fund-report PDFs, one-shot full pass)."""

    title = "SSE financial reports archive"
    description = (
        "One-shot full backfill of the SSE periodic-report corpora "
        "(stock top-10-holder XBRL payloads + stock Q1/H1/Q3/FY report "
        "PDFs + fund 半年度/年报 report PDFs, all with beside-the-PDF "
        ".md) for the important universe — freshness skips bypassed, "
        "pagination to exhaustion."
    )

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--codes", type=str, action="append", default=None,
            help="Process only these codes (bare or suffixed). Repeatable. "
                 "Default: the runners' own universes (important SS stocks "
                 "for holders + stock reports; important SS ETFs for fund "
                 "reports).",
        )
        parser.add_argument(
            "--sleep-sec", type=float, default=None,
            help="Override the inter-request sleep (default: the "
                 "configured anti-bot pacing — keep unless directed).",
        )
        parser.add_argument(
            "--start-date", type=str, default=DEFAULT_START_DATE,
            help="Report corpora: only reports at/after this date "
                 "(default: the global backfill horizon).",
        )
        parser.add_argument(
            "--pdf-md-mode", type=str, default=None,
            choices=["markitdown", "pymupdf4llm", "pymupdf4llm_llm",
                     "hybrid"],
            help="The PDF→Markdown lane for the beside-the-PDF .md. "
                 "Default: each corpus's own lane (stock + fund reports "
                 "pymupdf4llm — the exact-text lane the financial_report "
                 "parser builds on; hybrid for funds when unset would be "
                 "the runner's default — the archive pins pymupdf4llm "
                 "for both PDF corpora).",
        )

    def run(self) -> None:
        from _common.non_daily_progress import MultiCorpusRun
        from downloads.stock.sse.holders.runner import SseStockHolders
        from downloads.stock.sse.reports.runner import SseStockReports
        from downloads.etf.sse.reports.runner import SseEtfReports

        logger.info(
            "[archive] SSE financial reports: holder payloads first "
            "(fast), then the stock-report corpus, then the fund-report "
            "corpus (archive mode: no freshness skip, full pagination)"
        )
        holders = SseStockHolders()
        stocks = SseStockReports()
        funds = SseEtfReports()
        holder_universe = holders.load_universe(codes=self.args.codes)
        stock_universe = stocks.load_universe(codes=self.args.codes)
        fund_universe = funds.load_universe(codes=self.args.codes)
        # ONE chunk ledger for all corpora (monitor.non_daily_progress,
        # under this identity): the stocks' and the funds' codes are
        # namespaced apart (holders:<code> / stock:<code> / fund:<code>),
        # so a resume across chain passes keeps every corpus's progress,
        # and the run header closes once, after the last corpus.
        run = MultiCorpusRun.open(SERVICE, "code", {
            "holders": [code for (code, _name) in holder_universe if code],
            "stock": [code for (code, _name) in stock_universe if code],
            "fund": [code for (code, _name) in fund_universe if code],
        })
        success = False
        try:
            holders_result = holders.run(
                sleep_sec=self.args.sleep_sec,
                archive=True,
                universe=holder_universe,
                ledger=run.corpus("holders"),
            )
            logger.info("[archive] sse stock holders: %s", holders_result)

            stock_result = stocks.run(
                sleep_sec=self.args.sleep_sec,
                start_date=self.args.start_date,
                pdf_md_mode=self.args.pdf_md_mode or "pymupdf4llm",
                archive=True,
                universe=stock_universe,
                ledger=run.corpus("stock"),
            )
            logger.info("[archive] sse stock reports: %s", stock_result)

            fund_result = funds.run(
                sleep_sec=self.args.sleep_sec,
                start_date=self.args.start_date,
                pdf_md_mode=self.args.pdf_md_mode or "pymupdf4llm",
                archive=True,
                universe=fund_universe,
                ledger=run.corpus("fund"),
            )
            logger.info("[archive] sse fund reports: %s", fund_result)
            success = (holders_result.get("failed", 0) == 0
                       and stock_result.get("failed", 0) == 0
                       and fund_result.get("failed", 0) == 0)
        finally:
            # a failed / aborted pass keeps its done chunks: the next
            # chain pass resumes past them
            run.finish(success=success)


if __name__ == "__main__":
    SseFinancialReportsArchiveDownload().execute()
