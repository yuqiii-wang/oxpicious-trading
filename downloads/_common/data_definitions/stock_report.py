"""StockReport — one periodic-report announcement shared by the holder
downloaders (SZSE stock reports, SSE fund reports).

The periodic-report titles follow two conventions this model unifies:
stocks say ``2026年三季度报告`` / ``2026年半年度报告`` / ``2026年年度报告``
(no ``第X季度`` for Q3; no Q2/Q4 quarterlies — the H1 / FY reports cover
them), funds say ``2026年第2季度报告`` / ``2026年中期报告`` /
``2025年年度报告``. ``period_tag`` (Q1..Q3 / H1 / FY) is the on-disk
filename marker; ``ordinal`` (1-4) is the within-year order the
start-date cutoffs compare.
"""
from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel

# Title period patterns → (ordinal, tag suffix), checked in order so
# 半年度 (which contains 年度) is classified H1 before the FY pattern.
PERIOD_PATTERNS: tuple[tuple[re.Pattern[str], int, str], ...] = (
    (re.compile(r"第\s*[一1]\s*季度"), 1, "Q1"),
    (re.compile(r"半年度|中期报告"), 2, "H1"),
    (re.compile(r"第?\s*[三3]\s*季度"), 3, "Q3"),
    (re.compile(r"年\s*度"), 4, "FY"),
)

# The report period's own year, e.g. "2026年" — fund annual titles carry
# the PERIOD year ("2025年年度报告" publishes in 2026).
RE_YEAR = re.compile(r"(\d{4})\s*年")

# Titles containing any of these substrings are excluded even when the
# period regexes match (summaries / corrections / revisions, not the
# full report).
EXCLUDE_TITLE_TOKENS = ("摘要", "更新", "更正", "取消", "补充", "修订",
                        "提示性", "英文版", "废止")

TAG_ORDINAL: dict[str, int] = {"Q1": 1, "H1": 2, "Q3": 3, "FY": 4}


class StockReport(BaseModel):
    """One periodic-report announcement from an exchange list API."""

    code: str              # bare 6-digit code, e.g. "000002" / "510300"
    name: str              # issuer short name
    year: int              # report period year, e.g. 2026
    ordinal: int           # within-year order 1-4 (Q1 < H1 < Q3 < FY)
    period_tag: str        # filename marker: Q1 | H1 | Q3 | FY
    title: str             # cleaned announcement title
    publish_date: str      # YYYY-MM-DD (announcement publish date)
    attach_path: str       # path under the service's pdf_base role URL

    @property
    def tag(self) -> str:
        return f"{self.code}_{self.year}{self.period_tag}"

    @property
    def period(self) -> str:
        """The report period alone (2026H1 | 2026FY | …) — the chunk
        ledger's unit key under the code (monitor.non_daily_progress,
        parent_key = the code)."""
        return f"{self.year}{self.period_tag}"

    @property
    def pdf_filename(self) -> str:
        return f"{self.tag}.pdf"

    @classmethod
    def from_title(
        cls,
        code: str,
        name: str,
        title_plain: str,
        attach_path: str,
        publish_date: str,
    ) -> Optional["StockReport"]:
        """Classify a cleaned title into a StockReport (None = not a full
        periodic report — summaries / corrections / other announcements)."""
        if any(tok in title_plain for tok in EXCLUDE_TITLE_TOKENS):
            return None
        if not attach_path:
            return None
        year_m = RE_YEAR.search(title_plain)
        if not year_m:
            return None
        year = int(year_m.group(1))
        for pattern, ordinal, period_tag in PERIOD_PATTERNS:
            if pattern.search(title_plain):
                return cls(
                    code=code,
                    name=name,
                    year=year,
                    ordinal=ordinal,
                    period_tag=period_tag,
                    title=title_plain,
                    publish_date=publish_date,
                    attach_path=attach_path,
                )
        return None
