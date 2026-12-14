"""``python -m _common.pdf_to_md`` — the standalone PDF→Markdown
converter.

    python -m _common.pdf_to_md <pdf-or-dir> [--mode MODE] [--force]
                                          [--table-native] [--dpi N]
                                          [--page-pattern REGEX ...]
                                          [--no-page-patterns]
                                          [--context-pages N]
                                          [--ocr-engine {host,none}]
                                          [--no-scan-pages]

``<path>`` is one PDF file or a directory (its ``*.pdf`` files). The .md
is written beside each PDF. ``--mode`` picks the lane:
``hybrid`` (DEFAULT — markitdown renders the bulk, pymupdf4llm renders
only the pages of interest — the holder sections by default — ±
``--context-pages`` plus the text-less pages; short PDFs and an empty
rule set (``--no-page-patterns``) take whole-document pymupdf4llm; the
.md records which engine did which pages) | ``markitdown`` |
``pymupdf4llm`` | ``pymupdf4llm_llm`` (the local-model host's
PDF-Extract-Kit layout + table lane). The LLM lane resolves its
endpoint from the secrets registry.

OCR: the pymupdf4llm lane decides per page whether a page needs OCR
and reads it with the local-model host's PaddleOCR-VL (``--ocr-engine
host``, the default); ``--ocr-engine none`` switches it off.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Tuple

from _common.log_setup import setup_logging

logger = setup_logging("pdf_to_md")


class PdfToMdCli:
    """The converter's CLI (class-first: the parsed args are fields,
    ``run()`` does the work)."""

    def __init__(self) -> None:
        self.parser = argparse.ArgumentParser(
            prog="_common.pdf_to_md",
            description="PDF → Markdown (markitdown | pymupdf4llm | "
                        "pymupdf4llm_llm | hybrid)")
        self._build_parser()
        self.args = self.parser.parse_args()
        self.path = Path(self.args.path)

    def _build_parser(self) -> None:
        from _common.pdf_to_md import DEFAULT_MODE, PdfToMdConfig

        p = self.parser
        p.add_argument("path", help="A PDF file or a directory of PDFs.")
        p.add_argument("--mode", default=DEFAULT_MODE,
                       choices=["markitdown", "pymupdf4llm",
                                "pymupdf4llm_llm", "hybrid"],
                       help="The conversion lane (default: %(default)s — "
                            "markitdown bulk + pymupdf4llm exact on the "
                            "pages of interest; whole-document pymupdf4llm "
                            "for short PDFs).")
        p.add_argument("--force", action="store_true", default=False,
                       help="Regenerate even when the .md is fresh.")
        p.add_argument("--table-native", action="store_true", default=False,
                       help="LLM lane: locate tables with the layout "
                            "model but read them with PyMuPDF's native "
                            "extraction (exact text).")
        p.add_argument("--dpi", type=int, default=150,
                       help="LLM lane: page render DPI (default 150).")
        p.add_argument("--page-pattern", action="append", default=None,
                       metavar="REGEX",
                       help="Hybrid lane: a regex locating a page of "
                            "interest (repeatable; replaces the default "
                            "holder-section patterns). Matched per page on "
                            "the native text layer, whitespace-insensitive.")
        p.add_argument("--no-page-patterns", action="store_true",
                       default=False,
                       help="Hybrid lane: run with NO page rules — the "
                            "whole-document pymupdf4llm fallback.")
        p.add_argument("--context-pages", type=int,
                       default=PdfToMdConfig.model_fields[
                           "context_pages"].default,
                       help="Hybrid lane: pages of context on each side of "
                            "a page of interest that also get the exact "
                            "lane (default: %(default)s).")
        p.add_argument("--short-pdf-pages", type=int,
                       default=PdfToMdConfig.model_fields[
                           "short_pdf_pages"].default,
                       help="Hybrid lane: a PDF of at most this many pages "
                            "converts with whole-document pymupdf4llm "
                            "instead of the two-lane split (0 disables; "
                            "default: %(default)s).")
        p.add_argument("--ocr-engine", default="host",
                       choices=["host", "none"],
                       help="The OCR behind the pymupdf4llm lane's "
                            "per-page OCR decision (default: %(default)s "
                            "— the local-model host's PaddleOCR-VL; none = "
                            "OCR off).")
        p.add_argument("--no-scan-pages", action="store_true",
                       default=False,
                       help="Hybrid lane: do NOT route text-less pages "
                       "(scanned / image-bodied) to the exact lane — "
                       "they render through markitdown, which reads "
                       "nothing of them.")
        p.add_argument("--config-stdin", action="store_true", default=False,
                       help="Read the converter's whole configuration as "
                            "JSON from stdin and ignore the options above "
                            "(the GPU runtime's internal hand-off — "
                            "_common/pdf_to_md/gpu_runtime.py; not a "
                            "user switch).")

    def run(self) -> int:
        from _common.pdf_to_md import (DEFAULT_PAGE_PATTERNS, PdfToMarkdown,
                                       PdfToMdConfig)
        from _common.pdf_to_md.gpu_runtime import (GpuRuntime,
                                                    RuntimeParentWatch)
        from _common.pdf_to_md.onnx_policy import LayoutRuntimePolicy
        from _common.pdf_to_md.vram_lane import EXIT_YIELD, GpuLane, LaneYield

        if self.args.config_stdin:
            config = PdfToMdConfig.model_validate_json(sys.stdin.read())
        else:
            if self.args.no_page_patterns:
                patterns: Tuple[str, ...] = ()
            elif self.args.page_pattern:
                patterns = tuple(self.args.page_pattern)
            else:
                patterns = DEFAULT_PAGE_PATTERNS
            config = PdfToMdConfig(
                mode=self.args.mode, dpi=self.args.dpi,
                use_table_vlm=not self.args.table_native,
                page_patterns=patterns,
                context_pages=self.args.context_pages,
                short_pdf_pages=self.args.short_pdf_pages,
                ocr_engine=self.args.ocr_engine,
                scan_pages=not self.args.no_scan_pages)
        lane = None
        if GpuRuntime.in_runtime():
            # The runtime's child. The card comes FIRST and this child
            # decides itself whether it may hold it — the pre-check, the
            # lease and the arena budget are its own (vram_lane), so every
            # converter that starts a child is governed: admitted → the
            # layout models on CUDA inside the budget; not → on the CPU,
            # capped, and the hand-off still completes. The layout runtime
            # goes in before any model is built, so every ONNX session of
            # this process (the layout engine's, markitdown's file-type
            # detector's) is capped and on the decided device; and the
            # child stops with its parent.
            lane = GpuLane()
            lane.admit()
            LayoutRuntimePolicy(threads=config.layout_threads,
                                device=lane.device,
                                gpu_mem_limit=lane.arena_bytes).install()
            RuntimeParentWatch().start()
        converter = PdfToMarkdown(config=config)
        try:
            if self.path.is_dir():
                n = converter.convert_dir(self.path, force=self.args.force)
                logger.info("%d PDF(s) under %s converted (%s)", n,
                            self.path, self.args.mode)
            else:
                md = converter.convert(self.path, force=self.args.force)
                logger.info("%s -> %s (%s)", self.path.name, md.name,
                            self.args.mode)
        except LaneYield as yielded:
            # the card is needed elsewhere: the reports converted so far
            # stay, the exit code hands the rest back to the parent
            logger.warning("[pdf2md] GPU lane: giving the card up (%s) — "
                           "%d of %d report(s) done under %s", yielded.reason,
                           self._done_count(self.path), len(list(self.path.glob("*.pdf")))
                           if self.path.is_dir() else 1, self.path)
            return EXIT_YIELD
        finally:
            if lane is not None:
                lane.release()
        return 0

    @staticmethod
    def _done_count(path: Path) -> int:
        """The reports of *path* whose .md is written."""
        if not path.is_dir():
            return 0
        return sum(1 for pdf in path.glob("*.pdf")
                   if pdf.with_suffix(".md").exists()
                   and pdf.with_suffix(".md").stat().st_mtime >= pdf.stat().st_mtime)


if __name__ == "__main__":
    sys.exit(PdfToMdCli().run())
