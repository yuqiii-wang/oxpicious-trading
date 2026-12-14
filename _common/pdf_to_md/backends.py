"""The four PDF→Markdown backends — one class per mode over the
:class:`PdfToMdBackend` ABC (a new mode is a subclass, never a branch
in shared code).

The LLM lane (:class:`Pymupdf4LlmWithLlmBackend`) speaks to the resident
local-model host's ``POST /v1/pdf/parse`` through
``server_cluster.llm.client.LocalModelHostClient`` — the PDF never
leaves the machine: PyMuPDF renders the pages, the host's
PP-DocLayoutV2 reads each page's layout (block boxes + reading order)
and its StructEqTable VLM reads each TABLE block. The page's native
text layer (PyMuPDF spans) fills the text blocks — exact glyphs, no
OCR drift on born-digital reports.

The hybrid lane (:class:`HybridBackend`, NO LLM) is a two-engine
document: markitdown renders the bulk, and only the PAGES OF INTEREST
(located by regex over each page's native text layer, plus the
TEXT-LESS pages — scanned / image-bodied, invisible to the regex until
OCR reads them) plus ``context_pages`` on either side get the exact
pymupdf4llm lane. Which engine did which pages is RECORDED — a
provenance comment line before every stretch in the .md, and the same
page ranges in the log line.

OCR (:mod:`.ocr`) rides the exact-text lane: pymupdf4llm decides per
page whether a page needs OCR (an image carrying text, a text layer
that is mostly U+FFFD) and hands it to the ``ocr_function`` this module
installs — the resident local-model host's PaddleOCR-VL, the GPU OCR
the repo already serves. A born-digital page never reaches it.
"""
from __future__ import annotations

import logging
import re
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .models import (PDF_PARSE_PROVIDER, PDF_PARSE_SECRET_TYPE,
                     PdfToMdConfig)
from .ocr import OCR_LABEL, OcrEngine, build_ocr_engine
from .onnx_policy import LayoutRuntimePolicy

logger = logging.getLogger(__name__)

# PP-DocLayoutV2 classes that are running page furniture — never part of
# the document's content flow.
_LAYOUT_SKIP_LABELS = frozenset({
    "header", "footer", "number", "aside_text", "seal"})

# PP-DocLayoutV2 class → markdown heading level.
_LAYOUT_HEADING_LEVELS: Dict[str, int] = {
    "doc_title": 1,
    "paragraph_title": 2,
    "figure_title": 4,
}

# The layout classes left as a placeholder line (their content is an
# image / a formula the text lane cannot render).
_LAYOUT_PLACEHOLDER_LABELS: Dict[str, str] = {
    "image": "[image]", "chart": "[chart]", "formula": "[formula]"}


class PdfToMdBackend(ABC):
    """One conversion mode: PDF bytes in, Markdown text out."""

    def __init__(self, config: PdfToMdConfig) -> None:
        self.config = config

    @abstractmethod
    def convert_text(self, pdf_path: Path) -> str:
        """The document's Markdown. Raises on a failure the mode cannot
        recover from (the converter's caller decides the fallback)."""


class MarkitdownBackend(PdfToMdBackend):
    """``markitdown`` — the fast lane (see the package docstring). The
    ``MarkItDown`` instance is built lazily on the first conversion
    (its import pulls pdfminer / magika)."""

    def __init__(self, config: PdfToMdConfig) -> None:
        super().__init__(config)
        self._markitdown = None

    def _client(self):
        """The lazily built ``MarkItDown`` (its import pulls pdfminer /
        magika) — shared by the whole-document conversion and the hybrid
        lane's page-run conversions."""
        if self._markitdown is None:
            from markitdown import MarkItDown

            self._markitdown = MarkItDown()
        return self._markitdown

    def convert_text(self, pdf_path: Path) -> str:
        return self._client().convert(str(pdf_path)).text_content

    def convert_page_range(self, pdf_path: Path, first: int,
                           last: int) -> str:
        """``markitdown`` over the INCLUSIVE 0-based page range
        ``[first, last]`` only → those pages' text in order. This
        markitdown build (0.1.5) emits no page boundaries in a
        whole-document conversion, so a page-attributed caller (the
        hybrid lane) converts page RUNS one call each — a run's call
        applies markitdown's own form-style / plain-text decision per
        run rather than per document."""
        import io

        import pymupdf

        doc = pymupdf.open(pdf_path)
        try:
            part = pymupdf.open()
            part.insert_pdf(doc, from_page=first, to_page=last)
            data = part.tobytes(garbage=3, deflate=True)
            part.close()
        finally:
            doc.close()
        return self._client().convert_stream(
            io.BytesIO(data), file_extension=".pdf").text_content


class Pymupdf4LlmBackend(PdfToMdBackend):
    """``pymupdf4llm`` — the native text layer, NO LLM: the exact-text
    lane whose shape builds.financial_report's holder extractor parses;
    the hybrid mode runs it for the exact pages and short PDFs.
    The import is lazy (the module is heavy and not every caller
    converts).

    OCR (:mod:`.ocr`) rides this lane: pymupdf4llm's per-page OCR
    decision runs over every page converted here — a page with no
    usable native text (a scanned / image-bodied page, a text layer
    that is mostly U+FFFD) is read by the configured engine and becomes
    page text before the layout pass. A born-digital page never reaches
    the engine, so the lane's cost on a text PDF is unchanged.

    The layout engine's RUNTIME (how many threads its ONNX models use,
    which device runs them) is :class:`onnx_policy.LayoutRuntimePolicy`
    — installed before the first conversion here, so every session the
    engine builds is capped (the engine builds them lazily, at its
    first use).
    """

    def __init__(self, config: PdfToMdConfig) -> None:
        super().__init__(config)
        #: the pages (0-based) the LAST conversion's OCR read — empty
        #: when OCR is off or nothing needed it. The hybrid lane's
        #: provenance record reads it after its exact-lane call.
        self.ocr_pages: Tuple[int, ...] = ()
        #: ``auto`` is the converter's call (it may hand the conversion
        #: to the GPU runtime, :mod:`.gpu_runtime`); a backend that
        #: converts in THIS process runs cuda only when told so.
        self._layout = LayoutRuntimePolicy(
            threads=config.layout_threads,
            device="cuda" if config.layout_device == "cuda" else "cpu")

    def convert_text(self, pdf_path: Path) -> str:
        self._layout.install()
        import pymupdf4llm

        keywords, engine = self._ocr_keywords()
        text: str = pymupdf4llm.to_markdown(str(pdf_path), **keywords)
        self._record_ocr(engine, pdf_path.name)
        return text

    def convert_pages(self, pdf_path: Path,
                      pages: Iterable[int]) -> Dict[int, str]:
        """``pymupdf4llm`` over the given 0-based ``pages`` ONLY →
        ``{page: markdown}``, ONE ``page_chunks`` call on the document
        (the hybrid lane's exact stretch). Text and tables are identical
        to the whole-document lane; the HEADING LEVELS are ranked over
        the header font sizes of the pages parsed (this pymupdf4llm
        ranks them per call), so they can sit shallower than the
        whole-document lane's."""
        self._layout.install()
        import pymupdf4llm

        self.ocr_pages = ()
        wanted = sorted(set(pages))
        if not wanted:
            return {}
        keywords, engine = self._ocr_keywords()
        chunks: List[Dict] = pymupdf4llm.to_markdown(
            str(pdf_path), pages=wanted, page_chunks=True, **keywords)
        self._record_ocr(engine, pdf_path.name)
        # the chunk's 1-based page_number → this module's 0-based pages
        return {int(chunk["metadata"]["page_number"]) - 1: chunk["text"]
                for chunk in chunks}

    # --------------------------------------------------------------- OCR
    def _ocr_keywords(self) -> Tuple[Dict[str, Any], Optional[OcrEngine]]:
        """The ``to_markdown`` keywords for ONE document's OCR: a fresh
        engine hands pymupdf4llm its ``ocr_function`` (its per-page OCR
        decision calls it). With OCR off, ``use_ocr=False`` — the
        decision never runs, and pymupdf4llm's own engine search (and
        its 'RapidOCR is missing' warning) is skipped either way."""
        engine = build_ocr_engine(self.config)
        if engine is None:
            return {"use_ocr": False}, None
        return engine.kwargs(), engine

    def _record_ocr(self, engine: Optional[OcrEngine], name: str) -> None:
        """The conversion's OCR record: the pages the engine read become
        :attr:`ocr_pages`; a document that asked the engine for a read
        logs one line (one that needed no OCR logs nothing)."""
        self.ocr_pages = tuple(engine.read_pages) if engine is not None else ()
        if engine is None or not (engine.reads or engine.failed):
            return
        pages = _page_ranges(self.ocr_pages) or "none"
        if engine.failed is not None:
            logger.warning(
                "[pdf2md] %s: OCR gave up — %s (read pages %s, %d lines "
                "in %.1fs); the document's other pages convert without "
                "OCR", name, engine.failed, pages, engine.lines,
                engine.seconds)
        else:
            logger.info(
                "[pdf2md] %s: OCR read pages %s — %d lines in %.1fs "
                "(%s, local-model host)", name, pages, engine.lines,
                engine.seconds, OCR_LABEL)


class Pymupdf4LlmWithLlmBackend(PdfToMdBackend):
    """``pymupdf4llm_llm`` — PyMuPDF rendering + the local-model host's
    PDF-Extract-Kit (layout + table) over ``/v1/pdf/parse`` (see the
    module docstring). A host outage falls back to
    :class:`Pymupdf4LlmBackend` when ``fallback_to_local`` is set."""

    def __init__(self, config: PdfToMdConfig) -> None:
        super().__init__(config)
        self._client = None
        self._path = "/v1/pdf/parse"
        self._model: Optional[str] = None
        self._fallback = Pymupdf4LlmBackend(config)

    # ----------------------------------------------------------- endpoint
    def _resolve_client(self):
        """The host client: the config's overrides, then the secrets
        registry's ``pdf_parse`` row (api_url + model + Bearer), then
        the client's own env / loopback default."""
        if self._client is not None:
            return self._client
        from server_cluster.llm.client import LocalModelHostClient

        api_url = self.config.api_url
        model = self.config.model_name
        api_key = self.config.api_key
        if api_url is None or model is None or api_key is None:
            endpoint = self._registry_endpoint()
            if endpoint is not None:
                api_url = api_url or endpoint.api_url
                model = model or endpoint.model_name
                api_key = api_key or endpoint.api_key
        base_url, path = self._split_url(api_url)
        self._client = LocalModelHostClient(
            base_url, bearer=api_key or "lmh-dummy",
            read_timeout_s=self.config.read_timeout_s)
        self._path = path
        self._model = model
        return self._client

    @staticmethod
    def _registry_endpoint():
        """The ``pdf_parse`` serving row from ``static.secret_config``
        (fail-soft: None when the registry is unreachable)."""
        try:
            from llm_agents._core.secret_config import get_serving_endpoint

            return get_serving_endpoint(PDF_PARSE_PROVIDER,
                                        PDF_PARSE_SECRET_TYPE)
        except Exception as exc:  # noqa: BLE001 — registry is optional
            logger.debug("[pdf2md] secrets registry unavailable: %r", exc)
            return None

    @staticmethod
    def _split_url(api_url: Optional[str]) -> Tuple[Optional[str], str]:
        """``http://host:port/v1/pdf/parse`` → (base URL, path); a None
        URL → (None, the default path) so the client's own env / loopback
        default applies."""
        path = "/v1/pdf/parse"
        if not api_url:
            return None, path
        if api_url.rstrip("/").endswith(path):
            return api_url[: -len(path)], path
        return api_url.rstrip("/"), path

    # ----------------------------------------------------------- convert
    def convert_text(self, pdf_path: Path) -> str:
        from server_cluster.llm.client import LocalModelHostError

        try:
            return self._convert_with_host(pdf_path)
        except LocalModelHostError as exc:
            if not self.config.fallback_to_local:
                raise
            logger.warning(
                "[pdf2md] %s: the local-model host is unreachable (%s) "
                "— falling back to plain pymupdf4llm", pdf_path.name, exc)
            return self._fallback.convert_text(pdf_path)

    def _convert_with_host(self, pdf_path: Path) -> str:
        import pymupdf

        self._resolve_client()
        doc = pymupdf.open(pdf_path)
        try:
            pages = self._render_pages(doc)
            layouts = self._layout_batches(pages)
            parts: List[str] = []
            for page, blocks in zip(doc, layouts):
                parts.append(self._render_page(page, blocks))
            return "\n\n".join(p for p in parts if p.strip())
        finally:
            doc.close()

    # ------------------------------------------------------------- pages
    def _render_pages(self, doc) -> List["pymupdf.Pixmap"]:
        return [page.get_pixmap(dpi=self.config.dpi) for page in doc]

    def _layout_batches(self, pages: Sequence["pymupdf.Pixmap"]
                        ) -> List[List[Dict]]:
        """The layout blocks per page, pages posted in batches of
        ``batch_size`` (the host's per-request image cap is 16). Each
        page travels as PNG bytes — what the host client's image
        encoder takes."""
        out: List[List[Dict]] = []
        step = self.config.batch_size
        for start in range(0, len(pages), step):
            batch = pages[start:start + step]
            images = [self._pixmap_png(pix) for pix in batch]
            response = self._client.pdf_parse(
                images=images, task="layout",
                threshold=self.config.layout_threshold,
                model=self._model,
                read_timeout_s=self.config.read_timeout_s)
            for page in response.pages:
                # the typed PdfLayoutBlock → its wire-shape dict (the
                # page renderer is a plain function of {label, bbox, …})
                out.append([b.model_dump() for b in (page.blocks or [])])
        return out

    @staticmethod
    def _pixmap_png(pix) -> bytes:
        """A rendered page / crop as PNG bytes."""
        return pix.tobytes("png")

    # ------------------------------------------------------------- blocks
    def _render_page(self, page, blocks: List[Dict]) -> str:
        """One page → its Markdown: the layout blocks in reading order
        (they arrive sorted by ``order``), native text per block; a
        page the layout model read as EMPTY falls back to the page's
        whole text layer."""
        import pymupdf

        native_chars = len(page.get_text().strip())
        if not blocks:
            return self._native_text(page, page.rect)
        scale = 72.0 / self.config.dpi
        parts: List[str] = []
        for block in blocks:
            label = block["label"]
            if label in _LAYOUT_SKIP_LABELS:
                continue
            rect = pymupdf.Rect(*[v * scale for v in block["bbox"]])
            rect = rect & page.rect
            if label == "table":
                parts.append(self._render_table(page, rect))
            elif label in _LAYOUT_PLACEHOLDER_LABELS:
                parts.append(_LAYOUT_PLACEHOLDER_LABELS[label])
            else:
                text = self._native_text(page, rect)
                if not text.strip():
                    continue
                level = _LAYOUT_HEADING_LEVELS.get(label)
                parts.append(f"{'#' * level} {text.strip()}"
                             if level else text)
        body = "\n\n".join(p for p in parts if p.strip())
        if not body and native_chars:
            # the layout found nothing useful — keep the page's text
            body = self._native_text(page, page.rect)
        return body

    @staticmethod
    def _native_text(page, rect, *, sort: bool = True) -> str:
        """The native text layer inside ``rect`` (PyMuPDF blocks →
        lines → spans, reading-order sorted; block boundaries become
        blank lines). Empty for a scanned page."""
        parts: List[str] = []
        for b in page.get_text("blocks", clip=rect, sort=sort):
            text = b[4].strip()
            if text:
                parts.append(text)
        return "\n\n".join(parts)

    def _render_table(self, page, rect) -> str:
        """One TABLE block → markdown. The VLM lane when enabled (a
        table with no ruling lines — what PyMuPDF's find_tables cannot
        see — is what the VLM is for); a VLM failure or an EMPTY VLM
        read falls back to the native table extraction, and a page
        without ruling lines to plain native text."""
        native = self._native_table(page, rect)
        if self.config.use_table_vlm:
            vlm = self._vlm_table(page, rect)
            if vlm:
                return vlm
        return native or self._native_text(page, rect)

    def _native_table(self, page, rect) -> str:
        """PyMuPDF's ``find_tables`` clipped to the block — the exact
        text (the shape the holder extractor parses)."""
        try:
            found = page.find_tables(clip=rect)
        except Exception as exc:  # noqa: BLE001 — a bad table is not fatal
            logger.debug("[pdf2md] find_tables failed on %s: %r",
                         page.number, exc)
            return ""
        tables = [t for t in found.tables if t.col_count >= 1]
        if not tables:
            return ""
        return "\n\n".join(t.to_markdown() for t in tables)

    def _vlm_table(self, page, rect) -> str:
        """The table crop → the host's table VLM → markdown (empty on
        any failure — the caller falls back to the native table)."""
        from server_cluster.llm.client import LocalModelHostError

        try:
            pix = page.get_pixmap(clip=rect, dpi=self.config.dpi)
            response = self._client.pdf_parse(
                images=[self._pixmap_png(pix)], task="table",
                output_format=self.config.table_output_format,
                max_tokens=self.config.table_max_tokens,
                model=self._model,
                read_timeout_s=self.config.read_timeout_s)
        except LocalModelHostError as exc:
            logger.warning("[pdf2md] table VLM read failed on page %s: "
                           "%s", page.number, exc)
            return ""
        page_result = response.pages[0]
        text = (page_result.text or "").strip()
        if not text:
            return ""
        if page_result.finish_reason == "length":
            logger.warning("[pdf2md] table VLM hit the token budget on "
                           "page %s — keeping the partial read", page.number)
        return text


# --- the hybrid lane (NO LLM) ----------------------------------------------
# The two engines' labels, as the provenance record names them.
_ROUGH_LABEL = "markitdown"
_EXACT_LABEL = "pymupdf4llm"

# --- heading alignment ------------------------------------------------------
# markitdown (0.1.5) emits NO markdown headings at all — a section heading
# is a bare text line — while pymupdf4llm derives '#' levels from font
# sizes (and ranks them per call: a page-subset call sits ~1 level
# shallower than the whole-document lane). The alignment convention is the
# TEXT-DEPTH scheme that reproduces the NATIVE whole-document lane's
# observed levels on Chinese periodic reports (2026-12-02 probes: fund
# native '## §1 重要提示及目录' / '### 9.2 期末…', stock native
# '### （一）股东情况表'):
_ALIGN_RULES: Tuple[Tuple[re.Pattern, int], ...] = (
    (re.compile(r"^第[一二三四五六七八九十百零\d]{1,4}节[\s　]+"), 2),
    (re.compile(r"^§\s*\d{1,2}[\s　]+"), 2),
    (re.compile(r"^\d{1,2}(?:\.\d{1,2}){1,2}[\s　]+"), 3),
    (re.compile(r"^[（(][一二三四五六七八九十]{1,3}[)）][\s　]*"), 3),
)
# a promoted/leveled line must look like a heading, not a data row or a
# table-of-contents entry
_HEADING_HAS_CJK = re.compile(r"[\u4e00-\u9fff]")
_HEADING_MAX_CHARS = 120
_HEADING_TOC_DOTS = re.compile(r"\.{4,}")

# the md heading convention the alignment writes
_MD_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")


def _heading_depth(text: str) -> Optional[int]:
    """The alignment heading level for a heading-shaped *text* line
    (None = not a heading the convention recognizes)."""
    stripped = text.strip()
    if (not stripped or len(stripped) > _HEADING_MAX_CHARS
            or not _HEADING_HAS_CJK.search(stripped)
            or _HEADING_TOC_DOTS.search(stripped)):
        return None
    for pattern, level in _ALIGN_RULES:
        if pattern.match(stripped):
            return level
    return None


def _align_headings(text: str) -> str:
    """One lane's md aligned to the heading convention: a markitdown
    section line (bare text) is PROMOTED to its '#' heading; a
    pymupdf4llm heading is RE-LEVELED to the convention (smoothing out
    the subset call's shallower ranking). Lines the convention does not
    recognize — un-numbered titles, no-CJK lines, TOC dot-leader entries —
    pass through untouched."""
    out: List[str] = []
    for line in text.splitlines():
        heading = _MD_HEADING.match(line)
        if heading is not None:
            depth = _heading_depth(heading.group(2))
            if depth is not None:
                line = f"{'#' * depth} {heading.group(2)}"
        elif not line.lstrip().startswith("|"):
            depth = _heading_depth(line)
            if depth is not None:
                line = f"{'#' * depth} {line.strip()}"
        out.append(line)
    return "\n".join(out)


def _match_views(page_text: str) -> Tuple[str, str]:
    """A page's text in the two views the page patterns match against:
    whitespace runs collapsed to single spaces (``foo\\s+bar`` patterns)
    and all whitespace removed (Chinese text layers wrap phrases
    anywhere)."""
    return (re.sub(r"\s+", " ", page_text),
            re.sub(r"\s+", "", page_text))


def _page_ranges(pages: Iterable[int]) -> str:
    """0-based page numbers → a 1-based run-compressed list:
    ``[1, 7, 8, 75]`` → ``"2, 8-9, 76"``."""
    runs: List[Tuple[int, int]] = []
    for page in sorted(set(pages)):
        if runs and page == runs[-1][1] + 1:
            runs[-1] = (runs[-1][0], page)
        else:
            runs.append((page, page))
    return ", ".join(
        f"{first + 1}-{last + 1}" if first != last else str(first + 1)
        for first, last in runs)


def _provenance_marker(first: int, last: int, total: int,
                       label: str) -> str:
    """The provenance line before one engine's stretch (0-based inclusive
    ``[first, last]``): ``<!-- page 72/81: pymupdf4llm -->`` for a single
    page, ``<!-- pages 7-69/81: markitdown -->`` for a run."""
    pages = (f"page {first + 1}" if first == last
             else f"pages {first + 1}-{last + 1}")
    return f"<!-- {pages}/{total}: {label} -->"


class HybridBackend(PdfToMdBackend):
    """``hybrid`` — the DEFAULT mode (user-directed 2026-12-02). NO LLM:
    markitdown renders the bulk of the document
    and pymupdf4llm renders only the pages of interest, in three steps
    (the user-directed 2026-12-02 design):

    0. SHORT-PDF TRADEOFF — a PDF of at most ``short_pdf_pages`` pages
       converts with WHOLE-document pymupdf4llm instead (one uniform
       heading scheme; the two-lane split saves nothing short of ~15-20
       pages, the breakeven at the measured per-page costs). The same
       native fallback covers EMPTY page patterns (user-directed
       2026-12-02: no keyword rules = no pages to locate = plain
       pymupdf4llm). The summary record notes which trigger fired.
    1. LOCATE — a page whose native text layer (PyMuPDF, ~ms per page)
       matches a ``page_patterns`` regex is a PAGE OF INTEREST, and it
       takes ``context_pages`` on either side into the exact set. The
       patterns deliberately do NOT run over markitdown's text: this
       markitdown build emits no page boundaries, so page-attributed
       markitdown text means one call per page at 3x its bulk speed
       (2026-12-02 probe: 0.17-0.24 s/page against 0.05-0.07 in a
       multi-page call) — which would leave the lane barely faster than
       plain pymupdf4llm. Both texts come from the same content stream,
       so the hits are the same. A TEXT-LESS page joins the exact set
       too, without context (``scan_pages``: fewer than
       ``textless_min_chars`` native characters over an image or a
       drawing — a scanned or image-bodied page). No pattern can see
       it and markitdown renders nothing of it; the exact lane's OCR
       (:mod:`.ocr`) reads it there. A born-digital page never reaches
       the OCR engine, so the rule costs a text PDF nothing.
    2. RENDER — pymupdf4llm over the exact pages in ONE ``page_chunks``
       call (:meth:`Pymupdf4LlmBackend.convert_pages`); markitdown over
       each contiguous run of the remaining pages
       (:meth:`MarkitdownBackend.convert_page_range`).
    3. ASSEMBLE in page order — the exact pages overwrite their
       markitdown stretch — and RECORD which engine did which pages: a
       provenance comment before every stretch plus one summary line at
       the top of the .md, and the same ranges in the log line. The
       pages the OCR read get a second comment line after the summary
       (``<!-- pdf2md ocr: pages 1, 288 | paddleocr-vl -->``). Every
       stretch also goes through :func:`_align_headings` (markitdown
       emits no headings; the alignment promotes its section lines to
       and re-levels pymupdf4llm's headings into ONE text-depth
       convention, the scheme the native lane shows on Chinese periodic
       reports).

    A table of contents page also matches the heading patterns — its
    stretch is upgraded too (a few seconds of pymupdf4llm; harmless).

    Measured 2026-12-02 (WSL conda, holder rows verified identical to
    the native lane on 13 reports): 510300_2024FY.pdf — 81 pages, 16.6s
    against 41s native (7.5s markitdown alone); 000002_2025FY.pdf — 298
    pages, 43s against 124s native. The bulk of the time is markitdown
    over the page runs (its table-dense pages cost ~2x its text pages).
    """

    def __init__(self, config: PdfToMdConfig) -> None:
        super().__init__(config)
        # EMPTY patterns are legal — the native fallback lane (see
        # ``convert_text``); only a MALFORMED pattern is an error.
        try:
            self._patterns = tuple(
                re.compile(pattern)
                for pattern in (config.page_patterns or ()))
        except re.error as exc:
            raise ValueError(
                f"hybrid page_patterns: invalid regex — {exc}") from exc
        self._rough = MarkitdownBackend(config)
        self._exact = Pymupdf4LlmBackend(config)

    def _is_page_of_interest(self, page_text: str) -> bool:
        collapsed, joined = _match_views(page_text)
        return any(pattern.search(collapsed) or pattern.search(joined)
                   for pattern in self._patterns)

    def _is_textless(self, page, native_text: str) -> bool:
        """A page whose content the patterns cannot see: fewer than
        ``textless_min_chars`` native characters (whitespace removed)
        over an image or a drawing — a scanned or image-bodied page
        (a blank page has neither and stays out of the exact set)."""
        if (len(re.sub(r"\s+", "", native_text))
                >= self.config.textless_min_chars):
            return False
        return bool(page.get_images() or page.get_drawings())

    def _locate(self, doc) -> Tuple[List[int], List[int]]:
        """One pass over the document's native text layers → (the pages
        of interest, the text-less pages)."""
        scan = (self.config.scan_pages
                and self.config.ocr_engine != "none")
        hits: List[int] = []
        textless: List[int] = []
        for page in doc:
            native = page.get_text()
            if self._is_page_of_interest(native):
                hits.append(page.number)
            elif scan and self._is_textless(page, native):
                textless.append(page.number)
        return hits, textless

    def _ocr_marker(self) -> str:
        """The OCR provenance line — the pages the exact lane's LAST
        conversion read by OCR (empty when none): a second comment line
        after the summary, so the summary line keeps its own format."""
        if not self._exact.ocr_pages:
            return ""
        return (f"<!-- pdf2md ocr: pages "
                f"{_page_ranges(self._exact.ocr_pages)} | {OCR_LABEL} -->")

    def _convert_native_whole(self, pdf_path: Path, total: int,
                              note: str) -> str:
        """The whole-document native fallback — the short-PDF tradeoff
        and the empty-page-patterns rule both land here. Provenance
        notes *note* (no ``|``), the text is plain pymupdf4llm
        (headings stay font-ranked — the native lane's own
        convention)."""
        logger.info(
            "[pdf2md] hybrid %s: %d pages — whole-document pymupdf4llm "
            "(%s)", pdf_path.name, total, note)
        text = self._exact.convert_text(pdf_path)
        parts = [f"<!-- pdf2md hybrid: {total} pages | {_EXACT_LABEL} "
                 f"1-{total} | {_ROUGH_LABEL} none | {note} -->"]
        marker = self._ocr_marker()
        if marker:
            parts.append(marker)
        parts.append(text)
        return "\n\n".join(parts)

    def convert_text(self, pdf_path: Path) -> str:
        import pymupdf

        doc = pymupdf.open(pdf_path)
        try:
            total = doc.page_count
            if (self.config.short_pdf_pages
                    and total <= self.config.short_pdf_pages):
                return self._convert_native_whole(
                    pdf_path, total,
                    f"short pdf <= {self.config.short_pdf_pages} pages")
            if not self._patterns:
                return self._convert_native_whole(
                    pdf_path, total, "no page patterns - pymupdf4llm "
                                     "fallback")
            hits, textless = self._locate(doc)
        finally:
            doc.close()

        pad = self.config.context_pages
        exact_pages = {near for hit in hits
                       for near in range(hit - pad, hit + pad + 1)
                       if 0 <= near < total}
        exact_pages.update(textless)
        exact = self._exact.convert_pages(pdf_path, exact_pages)
        ocr_marker = self._ocr_marker()

        # Page-order assembly — every page lands exactly once under its
        # engine: an exact page stands alone, the pages between two
        # exact ones form one markitdown run. Both engines' stretches
        # come out aligned to the one heading convention.
        stretches: List[Tuple[int, int, str]] = []  # (first, last, label)
        texts: List[str] = []
        page = 0
        while page < total:
            if page in exact_pages:
                last, label = page, _EXACT_LABEL
                text = exact.get(page, "")
            else:
                last = page
                while last + 1 < total and last + 1 not in exact_pages:
                    last += 1
                label = _ROUGH_LABEL
                text = self._rough.convert_page_range(pdf_path, page, last)
            stretches.append((page, last, label))
            texts.append(_align_headings(text))
            page = last + 1

        rough_pages = set(range(total)) - exact_pages
        exact_ranges = _page_ranges(exact_pages) or "none"
        rough_ranges = _page_ranges(rough_pages) or "none"
        logger.info(
            "[pdf2md] hybrid %s: %d pages — pages of interest %s (±%d)%s "
            "→ %s pages %s, %s pages %s", pdf_path.name, total,
            _page_ranges(hits) or "none", pad,
            f", text-less pages {_page_ranges(textless)}" if textless
            else "",
            _EXACT_LABEL, exact_ranges, _ROUGH_LABEL, rough_ranges)

        parts = [f"<!-- pdf2md hybrid: {total} pages | {_EXACT_LABEL} "
                 f"{exact_ranges} | {_ROUGH_LABEL} {rough_ranges} -->"]
        if ocr_marker:
            parts.append(ocr_marker)
        for (first, last, label), text in zip(stretches, texts):
            parts.append(_provenance_marker(first, last, total, label))
            if text.strip():
                parts.append(text.strip())
        return "\n\n".join(parts)


_BACKEND_CLASSES = {
    "markitdown": MarkitdownBackend,
    "pymupdf4llm": Pymupdf4LlmBackend,
    "pymupdf4llm_llm": Pymupdf4LlmWithLlmBackend,
    "hybrid": HybridBackend,
}


def build_backend(config: PdfToMdConfig) -> PdfToMdBackend:
    """The mode's backend (a config typo raises here, at construction —
    never mid-conversion)."""
    cls = _BACKEND_CLASSES.get(config.mode)
    if cls is None:
        raise ValueError(
            f"unknown pdf_to_md mode {config.mode!r} — known: "
            f"{sorted(_BACKEND_CLASSES)}")
    return cls(config)
