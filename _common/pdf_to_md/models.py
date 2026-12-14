"""The PDF→Markdown module's typed configuration (pydantic — repo
convention for typed payloads)."""
from __future__ import annotations

from typing import Literal, Optional, Tuple

from pydantic import BaseModel, Field

from .onnx_policy import (DEFAULT_LAYOUT_DEVICE, DEFAULT_LAYOUT_THREADS,
                          LayoutDevice)

#: The four conversion modes (see the package docstring).
PdfToMdMode = Literal["markitdown", "pymupdf4llm", "pymupdf4llm_llm",
                      "hybrid"]

#: The hybrid mode's default pages-of-interest — the periodic-report holder
#: sections builds.financial_report parses (stock H1/FY: 前10名股东持股情况
#: and its 无限售 sibling; fund H1/FY: 期末上市基金前十名持有人 /
#: 前10名基金份额持有人). MIRRORS the heading regexes of
#: builds/financial_report/extractors.py — keep the two in step (a heading
#: form added there must be added here too, or its page stays markitdown
#: rough text the holder parser cannot read). Matched per page with all
#: whitespace removed (Chinese text layers wrap phrases anywhere), so the
#: patterns never rely on ``\s+``.
DEFAULT_PAGE_PATTERNS: Tuple[str, ...] = (
    r"前\s*(?:10|十)\s*名(?!无限售)股东持股情况",
    r"前\s*(?:10|十)\s*名无限售条件股东持股情况",
    r"(?:期末上市基金)?前\s*(?:10|十)\s*名(?:基金份额)?持有人",
)

#: The mode every consumer defaults to — the NO-LLM hybrid (user-directed
#: 2026-12-02): markitdown for the bulk, the exact-text lane on the pages
#: of interest, whole-document pymupdf4llm for short PDFs. The exact-text
#: lane itself (``pymupdf4llm``) stays the shape the holder-table parser
#: was built on — the hybrid's exact pages and short-PDF path ARE it.
#: A page with no usable native text (scanned / image-bodied) is read by
#: the exact lane's OCR — the resident local-model host's PaddleOCR-VL
#: (``ocr_engine``, fail-soft); no chat / layout LLM is involved.
DEFAULT_MODE: PdfToMdMode = "hybrid"

#: The LLM lane's secrets-registry family (static.secret_config
#: secret_type) and provider label.
PDF_PARSE_SECRET_TYPE = "pdf_parse"
PDF_PARSE_PROVIDER = "local"

#: The OCR engine's secrets-registry family and provider label — the
#: exact-text lane's OCR engine resolves its endpoint, its model id and
#: the Bearer through this row (``ocr`` → /v1/ocr), like the LLM lane.
OCR_SECRET_TYPE = "ocr"
OCR_PROVIDER = "local"

#: The engines behind pymupdf4llm's per-page OCR decision (see
#: ``ocr.py``): ``host`` = the resident local-model host's PaddleOCR-VL,
#: ``none`` = OCR off.
PdfToMdOcrEngine = Literal["host", "none"]


class PdfToMdConfig(BaseModel):
    """The converter's knobs — one set for all three modes (the fields
    a mode does not use are simply ignored by it)."""

    mode: PdfToMdMode = Field(
        default=DEFAULT_MODE,
        description="hybrid (the DEFAULT — NO LLM: markitdown bulk, "
        "pymupdf4llm exact on the pages of interest, whole-document "
        "pymupdf4llm for short PDFs; pages with no native text are read "
        "by ocr_engine) | markitdown (fast, loose tables) | "
        "pymupdf4llm (native text layer, exact tables) | "
        "pymupdf4llm_llm (the local-model host's PDF-Extract-Kit "
        "layout + table lane).")
    min_pdf_bytes: int = Field(
        default=10_000, ge=0,
        description="``convert_dir`` skips PDFs smaller than this (the "
        "downloaders' 0-byte / stub markers).")
    # --- the hybrid lane (NO LLM) ------------------------------------------
    page_patterns: Tuple[str, ...] = Field(
        default=DEFAULT_PAGE_PATTERNS,
        description="Hybrid: regexes locating the PAGES OF INTEREST — a "
        "page matching any of them (its native text layer, whitespace-"
        "insensitive) gets the exact pymupdf4llm lane. Default: the "
        "holder-section headings builds.financial_report parses. An "
        "EMPTY set disables page location — the hybrid converts with "
        "whole-document pymupdf4llm (user-directed 2026-12-02 fallback; "
        "only a malformed regex is an error).")
    context_pages: int = Field(
        default=2, ge=0, le=50,
        description="Hybrid: pages of context BEFORE and AFTER each page of "
        "interest that also get the exact lane (a holder table straddles "
        "page breaks).")
    short_pdf_pages: int = Field(
        default=20, ge=0,
        description="Hybrid: the page-count tradeoff — a PDF with at most "
        "this many pages converts with WHOLE-document pymupdf4llm (no "
        "two-lane split: the markitdown bulk saves nothing on a short "
        "document and a single-lane md keeps one uniform heading scheme). "
        "0 disables the shortcut. Breakeven is ~15-20 pages at the "
        "measured per-page costs (2026-12-02).")
    scan_pages: bool = Field(
        default=True,
        description="Hybrid: a TEXT-LESS page (fewer than "
        "``textless_min_chars`` of native text over an image or a "
        "drawing — a scanned or image-bodied page) is a page of interest "
        "too, WITHOUT context padding. Its content is invisible to the "
        "page patterns until the exact lane's OCR reads it, and markitdown "
        "renders nothing of it. Only acted on while ``ocr_engine`` is on.")
    textless_min_chars: int = Field(
        default=20, ge=0,
        description="Hybrid: a page with fewer native characters than "
        "this (all whitespace removed) counts as text-less.")
    # --- the exact lane's OCR (pymupdf4llm / hybrid) ------------------------
    ocr_engine: PdfToMdOcrEngine = Field(
        default="host",
        description="The engine behind pymupdf4llm's PER-PAGE OCR "
        "decision — a page whose image carries text (scanned / "
        "image-bodied) or whose text layer is mostly U+FFFD. host = the "
        "resident local-model host's PaddleOCR-VL over POST /v1/ocr "
        "(layout mode: per-line text + box; the GPU OCR the repo already "
        "serves; fail-soft — a host outage costs ONE request per document "
        "and leaves the page without OCR text) | none = OCR off "
        "(pymupdf4llm's own engine search — and its 'RapidOCR is missing' "
        "warning — never runs either way).")
    ocr_model_name: Optional[str] = Field(
        default=None,
        description="Override the host's registered OCR model id (None = "
        "the secrets registry's ocr row, else the single registered one).")
    ocr_timeout_s: float = Field(
        default=300.0, gt=0,
        description="Per-page OCR read timeout against the host — a dense "
        "150-dpi page decodes 1,500-3,000 tokens (2026-12-04 probe: 25 s "
        "for a 112-line page, cold model load included).")
    # --- the LLM lane (pymupdf4llm_llm) ------------------------------------
    dpi: int = Field(
        default=150, ge=72, le=300,
        description="Page render resolution sent to the layout model.")
    batch_size: int = Field(
        default=4, ge=1, le=16,
        description="Pages per ``/v1/pdf/parse`` layout request.")
    layout_threshold: float = Field(
        default=0.4, ge=0.0, le=1.0,
        description="Layout score threshold (lower = more blocks, more "
        "noise).")
    use_table_vlm: bool = Field(
        default=True,
        description="Read TABLE blocks with the resident StructEqTable "
        "VLM; False = PyMuPDF's native ``find_tables`` on the block "
        "(exact text, the layout model only locates the table).")
    fallback_to_local: bool = Field(
        default=True,
        description="When the local-model host is unreachable in "
        "``pymupdf4llm_llm`` mode, warn and convert with plain "
        "``pymupdf4llm`` — a helper outage must never stop a pipeline.")
    table_output_format: str = Field(
        default="markdown",
        pattern="^(markdown|html|latex)$",
        description="The table VLM's output format.")
    table_max_tokens: Optional[int] = Field(
        default=None, ge=1,
        description="Per-table completion budget (None = the host's "
        "configured default).")
    read_timeout_s: float = Field(
        default=600.0, gt=0.0,
        description="Per-request read timeout against the host.")
    # --- the layout engine's runtime (pymupdf4llm / the hybrid's exact lane)
    layout_threads: int = Field(
        default=DEFAULT_LAYOUT_THREADS, ge=1, le=8,
        description="ONNX threads one layout-engine session may use. "
        "pymupdf4llm 2.2 runs every page through three ONNX models whose "
        "sessions otherwise open thread pools sized to the machine "
        "(93-94 threads, 22 cores per conversion on the 24-core host); "
        "the models' output does not depend on the count. 1 = no pool.")
    layout_device: LayoutDevice = Field(
        default=DEFAULT_LAYOUT_DEVICE,
        description="Where the layout models run. cpu = the CPU provider "
        "(capped) | cuda = the CUDA provider of an onnxruntime-gpu build, "
        "else the CPU, capped | auto (default) = cuda when the GPU runtime "
        "is available (an onnxruntime-gpu interpreter beside this "
        "environment), else cpu.")
    gpu_auto_setup: bool = Field(
        default=True,
        description="When the GPU runtime is missing or fails its pre-check "
        "on a host with an NVIDIA GPU, start scripts/"
        "pdf_gpu_runtime_setup.sh in the background (once per process, "
        "once per host) and go on converting on the capped CPU — the next "
        "directory hand-off uses the GPU once the runtime is ready. The "
        "pre-check's verdict is a caution row either way.")
    # --- endpoint overrides (None = resolve from the registry / env) -------
    api_url: Optional[str] = Field(
        default=None,
        description="Override the host's ``/v1/pdf/parse`` URL.")
    model_name: Optional[str] = Field(
        default=None,
        description="Override the host's registered model id.")
    api_key: Optional[str] = Field(
        default=None,
        description="Override the Bearer (the loopback host accepts any "
        "non-empty value while its auth_token is null).")

    @property
    def uses_llm_lane(self) -> bool:
        return self.mode == "pymupdf4llm_llm"
