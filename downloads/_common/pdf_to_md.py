"""PDF → Markdown conversion for the report downloaders.

A thin backwards-compatible re-export: the implementation was
consolidated 2026-12-02 into the shared ``_common.pdf_to_md`` package
(one converter, FOUR modes — ``markitdown``, ``pymupdf4llm``, the
local-model host's ``pymupdf4llm_llm`` lane and the NO-LLM ``hybrid``
lane — plus the CLI
``python -m _common.pdf_to_md``). New callers import from
``_common.pdf_to_md``; this module stays so the existing
``from downloads._common.pdf_to_md import PdfToMarkdown`` sites keep
working. See ``_common/pdf_to_md/__init__.py`` for the modes and the
beside-the-PDF cache contract (the DOWNLOAD tier owns the conversion;
builds.financial_report only reads the .md corpus).
"""
from __future__ import annotations

from _common.pdf_to_md import (DEFAULT_MODE, PdfToMarkdown, PdfToMdConfig,
                               PdfToMdMode)

__all__ = ["DEFAULT_MODE", "PdfToMarkdown", "PdfToMdConfig", "PdfToMdMode"]
