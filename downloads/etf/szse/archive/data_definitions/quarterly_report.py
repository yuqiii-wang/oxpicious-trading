"""QuarterlyReport — data definition.

Migrated verbatim from :mod:`downloads.etf.szse.archive.reports` (one file per ``@dataclass``)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class QuarterlyReport:
    """A single quarterly report announcement from the annList API."""
    etf_code: str        # bare 6-digit code, e.g. "160812"
    etf_name: str        # fund name, e.g. "长盛同益LOF"
    year: int            # report year, e.g. 2026
    quarter: int         # 1-4 (legacy quarterly mode; unused for H1/FY)
    title: str           # full announcement title
    publish_date: str    # YYYY-MM-DD
    attach_path: str     # path under PDF_BASE_URL, e.g. "/download/..."
    attach_id: str       # announcement uuid (unique id)
    # --include-holders-reports extension (2026-12-02): 半年度/年度 fund
    # reports carry the 前十名基金份额持有人 table (quarterly ones don't).
    # "H1" for 中期/半年度报告, "FY" for 年度报告; None = legacy quarterly.
    period_tag: Optional[str] = None

    @property
    def tag(self) -> str:
        if self.period_tag:
            return f"{self.etf_code}_{self.year}{self.period_tag}"
        return f"{self.etf_code}_{self.year}Q{self.quarter}"

    @property
    def period(self) -> str:
        """The report period alone (2026Q2 | 2026H1 | 2026FY) — the
        chunk ledger's unit key under the fund's code
        (monitor.non_daily_progress, parent_key = the code)."""
        if self.period_tag:
            return f"{self.year}{self.period_tag}"
        return f"{self.year}Q{self.quarter}"

    @property
    def ordinal(self) -> int:
        """Within-year order for start-date cutoff comparisons
        (Q1 < H1 < Q3 < FY; legacy quarterlies keep their quarter)."""
        if self.period_tag == "H1":
            return 2
        if self.period_tag == "FY":
            return 4
        return self.quarter

    @property
    def pdf_filename(self) -> str:
        return f"{self.tag}.pdf"
