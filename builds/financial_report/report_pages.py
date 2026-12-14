"""The report's markdown split into its PAGES — where a holder table lives.

The build reads a report as ONE markdown text; the rescue
(:mod:`builds.financial_report.llm_locate`) needs the page a piece of
text sits on, both to ask the Jev page-relevance read about a PAGE and to
send the LLM only the pages that carry the holder tables.

Where a page boundary comes from, in order of reliability:

  1. the converter's PROVENANCE MARKERS — the hybrid lane writes
     ``<!-- page 58/63: pymupdf4llm -->`` before every exact page and
     ``<!-- pages 6-54/63: markitdown -->`` before every markitdown run
     (:mod:`_common.pdf_to_md`). An exact page is one chunk with its PDF
     page number; a markitdown run has no boundary inside it;
  2. the FOLIO the report prints at the foot of every page (``64``,
     ``~ 59 ~``, ``42 / 174``, ``第 58 页 共 65 页``) — the boundary of
     last resort: inside a markitdown run, and the whole document of a
     markdown the converter wrote WITHOUT provenance (the whole-document
     pymupdf4llm lane). The chunk that ENDS at a folio carries that
     folio's number (the foot of page N closes page N).

A chunk's ``number`` is the PDF page number when a marker gave it, else
the printed folio, else the first page of the run it sits in (None when
nothing is known). ``engine`` names the lane that rendered the chunk.
"""
from __future__ import annotations

import re
from typing import List, Optional

from pydantic import BaseModel

# the hybrid lane's provenance markers (0-based inclusive pages there,
# 1-based here)
_RE_PAGE_MARKER = re.compile(
    r"^<!--\s*page\s+(\d+)\s*/\s*\d+\s*:\s*([A-Za-z0-9_\-]+)\s*-->\s*$")
_RE_RUN_MARKER = re.compile(
    r"^<!--\s*pages\s+(\d+)\s*-\s*(\d+)\s*/\s*\d+\s*:\s*([A-Za-z0-9_\-]+)\s*-->\s*$")
_RE_SUMMARY_MARKER = re.compile(r"^<!--\s*pdf2md\b.*-->\s*$")
# a folio line (the extractor's own furniture rule — the same spellings)
_RE_FOLIO = re.compile(
    r"[\s~～\-—–/，,]*第?\s*(\d+)\s*页?"
    r"(?:\s*[/共]\s*\d+\s*页?|\s*[，,、]?\s*共\s*\d+\s*页?)?"
    r"[\s~～\-—–/，,]*")

EXACT_ENGINE = "pymupdf4llm"
ROUGH_ENGINE = "markitdown"


class ReportPage(BaseModel):
    """One page (or page run) of the report's markdown: the half-open md
    LINE range ``[first_line, last_line)`` and the page it names."""

    number: Optional[int]      # the PDF page, else the printed folio, else the run's first page
    first_line: int            # 0-based, inclusive
    last_line: int             # exclusive
    engine: str                # the lane that rendered it ("" when unknown)
    numbered: bool = False     # True when ``number`` is a PDF page number

    @property
    def label(self) -> str:
        """The page as the logs and the Jev state name it."""
        if self.number is None:
            return f"lines {self.first_line + 1}-{self.last_line}"
        return (f"page {self.number}" if self.numbered
                else f"folio {self.number}")


class ReportPager:
    """``ReportPager(md).pages`` — the markdown's page chunks in print
    order; ``text(page)`` — one chunk's markdown."""

    def __init__(self, md: str) -> None:
        self.lines: List[str] = md.splitlines()
        self.pages: List[ReportPage] = self._split()

    def text(self, page: ReportPage) -> str:
        return "\n".join(self.lines[page.first_line:page.last_line])

    # ------------------------------------------------------------------
    # internals
    # ------------------------------------------------------------------

    def _split(self) -> List[ReportPage]:
        """The page chunks: by provenance marker where the converter wrote
        them, by folio line inside a markitdown run and through a markdown
        that carries no provenance at all."""
        out: List[ReportPage] = []
        start = 0
        number: Optional[int] = None
        engine = ""
        numbered = False
        has_provenance = any(
            _RE_PAGE_MARKER.match(line.strip()) or _RE_RUN_MARKER.match(line.strip())
            for line in self.lines)
        for idx, line in enumerate(self.lines):
            stripped = line.strip()
            m = _RE_PAGE_MARKER.match(stripped) or _RE_RUN_MARKER.match(stripped)
            if m:
                if idx > start:
                    out.extend(self._folio_split(
                        start, idx, number, engine, numbered))
                start = idx + 1
                # a markitdown RUN opens with its first page; an exact page
                # is numbered itself
                number = int(m.group(1))
                engine = m.group(3) if m.re is _RE_RUN_MARKER else m.group(2)
                numbered = m.re is _RE_PAGE_MARKER
                if (m.re is _RE_RUN_MARKER and int(m.group(1)) == int(m.group(2))):
                    numbered = True     # a one-page run is one exact page
                continue
            if _RE_SUMMARY_MARKER.match(stripped) and idx == start:
                start = idx + 1       # the summary line names no page
                continue
            if not has_provenance and stripped and not stripped.startswith("|") \
                    and not stripped.startswith("<!--"):
                fm = _RE_FOLIO.fullmatch(stripped)
                if fm and fm.group(1) != "0":
                    # the foot of a page closes it: the chunk up to and
                    # INCLUDING the folio is that folio's page
                    out.append(ReportPage(
                        number=int(fm.group(1)), first_line=start,
                        last_line=idx + 1, engine="", numbered=False))
                    start = idx + 1
        if start < len(self.lines):
            out.extend(self._folio_split(start, len(self.lines), number, engine, numbered))
        return [p for p in out if any(l.strip() for l in self.lines[p.first_line:p.last_line])] or [
            ReportPage(number=number, first_line=0, last_line=len(self.lines),
                       engine=engine, numbered=numbered)]

    def _folio_split(self, start: int, end: int, number: Optional[int],
                     engine: str, numbered: bool) -> List[ReportPage]:
        """One stretch (a markitdown run, or the text before the first
        marker) split at the folios the report prints, when it prints them
        as lines of their own; a stretch without them is one chunk."""
        out: List[ReportPage] = []
        pos = start
        for idx in range(start, end):
            stripped = self.lines[idx].strip()
            if (not stripped or stripped.startswith(("|", "<!--"))
                    or (engine == EXACT_ENGINE and numbered)):
                continue        # an exact page is never cut — its marker bounds it
            fm = _RE_FOLIO.fullmatch(stripped)
            if not fm or fm.group(1) == "0":
                continue
            if idx + 1 > pos:
                out.append(ReportPage(
                    number=number if not out else None, first_line=pos,
                    last_line=idx + 1, engine=engine,
                    numbered=numbered and not out))
            pos = idx + 1
        if pos < end:
            out.append(ReportPage(
                number=number if not out else None, first_line=pos, last_line=end,
                engine=engine, numbered=numbered and not out))
        return out
