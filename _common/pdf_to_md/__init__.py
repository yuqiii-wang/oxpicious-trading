"""PDF → Markdown conversion — the shared module (consolidated
2026-12-02 out of ``downloads/_common/pdf_to_md.py``, which now
re-exports it).

One converter, four MODES — each a backend class over
:class:`backends.PdfToMdBackend` (the DEFAULT is ``hybrid``,
``DEFAULT_MODE``):

  * ``markitdown``        — Microsoft's markitdown (pdfminer-pdfium
                            under the hood). The FAST lane (seconds per
                            report); its raw output tears names out of
                            table rows, so it suits reading, not the
                            holder-table parser.
  * ``pymupdf4llm``       — pymupdf4llm on the native PDF text layer
                            (NO LLM): font-size headings, pipe tables
                            from PyMuPDF's ``find_tables``. The
                            exact-text lane builds.financial_report's
                            holder extractor parses; the hybrid mode's
                            exact pages and short-PDF path run it.
                            Its per-page OCR decision is served too:
                            a page with no usable native text (a
                            scanned / image-bodied page, a text layer
                            that is mostly U+FFFD) is read by the
                            resident local-model host's PaddleOCR-VL
                            through pymupdf4llm's ``ocr_function`` hook
                            (``ocr.py``, ``ocr_engine``) — a
                            born-digital page never reaches it.
  * ``pymupdf4llm_llm``   — the local-model host's PDF-Extract-Kit
                            behind ``POST /v1/pdf/parse``: PyMuPDF
                            renders the pages, the resident
                            PP-DocLayoutV2 reads each page's LAYOUT
                            (blocks + reading order), and the resident
                            StructEqTable VLM reads each TABLE block's
                            content; the native text layer fills the
                            text blocks. Falls back to plain
                            ``pymupdf4llm`` when the host is
                            unreachable (``fallback_to_local``).
  * ``hybrid``            — the DEFAULT. NO LLM, the two-lane
                            document: markitdown renders the bulk,
                            pymupdf4llm renders only the PAGES OF
                            INTEREST (regex over each page's native
                            text layer — the holder sections by
                            default, ``DEFAULT_PAGE_PATTERNS``) ±
                            ``context_pages``, plus the TEXT-LESS
                            pages (``scan_pages`` — scanned /
                            image-bodied, read by the exact lane's
                            OCR); a PDF of at most
                            ``short_pdf_pages`` pages — or an EMPTY
                            rule set — takes the whole-document native
                            lane instead. The .md
                            records which engine did which pages
                            (provenance comments per stretch + a
                            summary line, and the OCR-read pages on a
                            second line), and every stretch is aligned
                            to ONE heading convention (markitdown
                            emits no headings — its section lines are
                            promoted to and pymupdf4llm's headings
                            re-leveled by the text-depth scheme: 第N节/§N
                            → ##, N.M(.K) → ###, （一） → ###).

The .md file is written NEXT TO the PDF (``<stem>.md``) and
regenerated only when missing or older than the PDF — a temps artifact
like the PDF itself (never deleted; re-runs overwrite in place, the
temps-backfill contract).

The RUNTIME (user-directed 2026-12-13: "do not use large num of threads,
it crashes the system sometimes"): the layout engine's ONNX sessions and
numpy's BLAS pool are capped at ONE thread each
(:mod:`onnx_policy.LayoutRuntimePolicy` — pymupdf4llm 2.2 otherwise opens
thread pools sized to the machine: 97 threads and 22 cores per report
conversion on the 24-core host), and the layout models run on the GPU
when the GPU runtime is installed (:mod:`gpu_runtime` — the conversion
is handed to a child process of an environment carrying the
``onnxruntime-gpu`` wheel; a peak of 8 threads, about one core, 1.5–2.5
GB of VRAM inside a budget). Without the runtime, or when its child
fails, the capped CPU lane converts in the calling process. The .md is
the same either way up to the layout model's floating-point differences
(0.6% of lines on the study's reports).

THE CARD is shared and the lane is its least important tenant
(user-directed 2026-12-14; :mod:`vram_lane`): the runtime's child is
admitted only onto memory SPARE beyond the house's 8 GiB reserve, holds
it inside a budgeted ONNX arena, is the only such child on the card at a
time, and gives it up — at the next report, or at once in an emergency —
when the card runs short. A child that finds no room still completes its
directory, on the capped CPU inside the runtime.

The DOWNLOAD tier owns this conversion (user-directed 2026-12-02: the
report downloaders produce the .md beside each downloaded PDF;
builds.financial_report only READS the .md corpus — a missing .md at
build time is repaired by re-running the owning downloader, never
converted in the build).

The endpoint of the LLM lane resolves from the secrets registry
(``static.secret_config`` row ``secret_type = pdf_parse`` — its api_url
+ model id + Bearer, the ``Config → Secrets`` tab's row), then the
``LOCAL_MODEL_HOST_URL`` env var, then the loopback default. The OCR
engine resolves the same way through the registry's ``ocr`` row. A
host outage never stops a conversion: the OCR costs one request per
document and leaves the page without OCR text.
"""
from __future__ import annotations

from .converter import PdfToMarkdown
from .models import DEFAULT_MODE, DEFAULT_PAGE_PATTERNS, PdfToMdConfig, \
    PdfToMdMode

__all__ = ["PdfToMarkdown", "PdfToMdConfig", "PdfToMdMode",
           "DEFAULT_MODE", "DEFAULT_PAGE_PATTERNS"]
