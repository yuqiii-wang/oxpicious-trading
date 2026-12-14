"""The OCR engine behind pymupdf4llm's ``ocr_function`` hook — the
exact-text lane's read of a page whose content is NOT in its native
text layer.

pymupdf4llm decides PER PAGE whether a page needs OCR (its own
``analyze_page``: an image that carries text — a scanned page, a page
whose body is a pasted picture — or a text layer that is mostly U+FFFD)
and hands such a page to the ``ocr_function`` it was given: a callable
``(page, dpi, language, keep_ocr_text)`` that must write the recognized
lines back onto the PAGE as positioned text, because the layout,
reading-order and table passes all run over the page's text afterwards.
Given none it looks for RapidOCR / Tesseract on its own and, finding
neither (this repo's conda env has neither), prints ``Warning:
RapidOCR is missing. …`` and leaves the page without its text.

:class:`HostOcrEngine` supplies that callable over the resident
local-model host's PaddleOCR-VL — ``POST /v1/ocr`` with ``layout=True``,
the model's text-spotting read (per-line text + bounding box in the
image's own pixel space) — the GPU OCR the repo already serves
(``builds.text.image_text`` reads screenshots through the same
endpoint). The page walk stays pymupdf4llm's own ``exec_ocr_full`` (the
one its RapidOCR lane runs): it renders the page WITHOUT its legible
text (native glyphs are never re-read), hands that pixmap to the engine
and inserts each returned line at its box with a CJK fallback font
scaled to the box — the exact-text lane then reads it like any other
page text.

Fail-soft by contract (a helper outage must never stop a pipeline): an
unreachable host, a failed read or a bad page leaves the page as it was
— no OCR text, the pre-hook behavior — and costs ONE request per
document: the first failure opens the engine's circuit and every later
page of that conversion skips the host.
"""
from __future__ import annotations

import io
import logging
import time
from abc import ABC, abstractmethod
from typing import (TYPE_CHECKING, Any, Callable, Dict, List, Optional,
                    Tuple)

from pydantic import BaseModel

from .models import OCR_PROVIDER, OCR_SECRET_TYPE, PdfToMdConfig

if TYPE_CHECKING:
    import numpy as np
    import pymupdf
    from server_cluster.llm.client import LocalModelHostClient

logger = logging.getLogger(__name__)

#: The host's OCR surface — what the secrets registry's ``ocr`` row
#: names in its api_url (the same host the pdf_parse lane addresses).
OCR_PATH = "/v1/ocr"

#: How the provenance records name the engine.
OCR_LABEL = "paddleocr-vl"

#: pymupdf4llm's ``full_ocr`` engine shape: (box, text, score) — the box
#: is four corner points TL→TR→BR→BL in the render's pixels.
FullOcrLine = Tuple[List[Tuple[int, int]], str, float]


class OcrLine(BaseModel):
    """One recognized line of a rendered page: its axis-aligned box in
    the render's own pixel space ``(x1, y1, x2, y2)`` and its text."""

    bbox: Tuple[int, int, int, int]
    text: str


class OcrEngine(ABC):
    """One DOCUMENT conversion's OCR engine — a rendered page image
    (``H x W x 3`` uint8) in, its text lines out. One instance per
    ``pymupdf4llm.to_markdown`` call: the failure circuit and the page /
    line / time accounting it keeps cover one document.

    The two callables pymupdf4llm takes are built here —
    :meth:`full_ocr` (the engine shape its ``exec_ocr_full`` page walk
    calls) and :meth:`ocr_function`` (the ``ocr_function`` parameter
    itself). Neither raises out of a failed read: the page stays as it
    was and the circuit opens for the rest of the document.
    """

    def __init__(self, config: PdfToMdConfig) -> None:
        self.config = config
        #: the page (0-based) the current read belongs to
        self._page = -1
        #: the pages (0-based) whose read produced lines — the
        #: provenance record of the OCR'd text
        self.read_pages: List[int] = []
        #: the engine reads made (a page whose culled render was empty
        #: never reaches :meth:`read_lines`)
        self.reads = 0
        self.lines = 0
        self.seconds = 0.0
        #: the first failure's description — set once; every later read
        #: returns nothing without asking the engine
        self.failed: Optional[str] = None

    @abstractmethod
    def read_lines(self, image: "np.ndarray") -> List[OcrLine]:
        """The rendered page image → its text lines. Raises on a failure
        the engine cannot recover from (:meth:`full_ocr` contains it)."""

    # ------------------------------------------------- pymupdf4llm's side
    def kwargs(self) -> Dict[str, Any]:
        """The ``to_markdown`` keywords that install this engine as
        pymupdf4llm's OCR."""
        return {"ocr_function": self.ocr_function()}

    def ocr_function(self) -> Callable[..., None]:
        """pymupdf4llm's ``ocr_function``: ``(page, dpi, language,
        keep_ocr_text)`` → the page's recognized lines written back onto
        it. The page walk is pymupdf4llm's own ``exec_ocr_full`` (what
        its RapidOCR lane runs — ``pymupdf4llm.ocr.exec_ocr_interface``,
        the module its engine APIs import it from): it renders the page
        without its legible text, hands that pixmap to :meth:`full_ocr`
        and inserts each returned line at its box. A failure inside the
        walk is recorded and swallowed — the page keeps its native text
        only."""
        from pymupdf4llm.ocr.exec_ocr_interface import exec_ocr_full

        engine = self

        def ocr_page(page: "pymupdf.Page", dpi: int = 150,
                     language: Optional[str] = None,
                     keep_ocr_text: bool = False) -> None:
            engine._page = page.number
            try:
                exec_ocr_full(page, engine.full_ocr, dpi=dpi,
                              language=language,
                              keep_ocr_text=keep_ocr_text)
            except Exception as exc:  # noqa: BLE001 — an OCR read only
                engine._fail(f"{type(exc).__name__}: {exc}")
        return ocr_page

    def full_ocr(self, image: "np.ndarray") -> List[FullOcrLine]:
        """pymupdf4llm's ``full_ocr`` engine shape over
        :meth:`read_lines``: ``[(box, text, score)]``, the box its four
        corner points TL→TR→BR→BL in the image's pixels. The score is
        the constant 1.0 — a generative read carries no detector
        confidence and the page walk ignores it. A failed read opens
        the circuit and yields ``[]`` (the page walk then leaves the
        page untouched)."""
        if self.failed is not None:
            return []
        started = time.perf_counter()
        try:
            lines = self.read_lines(image)
        except Exception as exc:  # noqa: BLE001 — contained here
            self._fail(f"{type(exc).__name__}: {exc}")
            lines = []
        self.seconds += time.perf_counter() - started
        self.reads += 1
        if lines:
            self.read_pages.append(self._page)
            self.lines += len(lines)
        out: List[FullOcrLine] = []
        for line in lines:
            x1, y1, x2, y2 = line.bbox
            out.append(([(x1, y1), (x2, y1), (x2, y2), (x1, y2)],
                        line.text, 1.0))
        return out

    def _fail(self, reason: str) -> None:
        """Open the circuit — the FIRST failure of the document is the
        one recorded."""
        if self.failed is None:
            self.failed = f"page {self._page}: {reason}"


class HostOcrEngine(OcrEngine):
    """The resident local-model host's PaddleOCR-VL over ``POST /v1/ocr``
    (see the module docstring): the page render travels as PNG bytes,
    the spotting read comes back as per-line ``{bbox, text}`` elements
    in the render's own pixel space. The host client resolves like the
    pdf_parse lane's: the config's overrides, then the secrets
    registry's ``ocr`` row (api_url + model id + Bearer), then the
    client's own env / loopback default; it is built lazily on the
    first read (a document with nothing to OCR never contacts the
    host)."""

    def __init__(self, config: PdfToMdConfig) -> None:
        super().__init__(config)
        self._client: Optional[LocalModelHostClient] = None
        self._model: Optional[str] = None

    # ------------------------------------------------------------ endpoint
    def _host(self) -> LocalModelHostClient:
        """The lazily built host client (see the class docstring)."""
        if self._client is not None:
            return self._client
        from server_cluster.llm.client import LocalModelHostClient

        api_url = self.config.api_url
        api_key = self.config.api_key
        model = self.config.ocr_model_name
        if api_url is None or api_key is None or model is None:
            endpoint = self._registry_endpoint()
            if endpoint is not None:
                api_url = api_url or endpoint.api_url
                api_key = api_key or endpoint.api_key
                model = model or endpoint.model_name
        self._client = LocalModelHostClient(
            self._base_url(api_url), bearer=api_key or "lmh-dummy",
            read_timeout_s=self.config.ocr_timeout_s)
        self._model = model
        return self._client

    @staticmethod
    def _registry_endpoint():
        """The ``ocr`` serving row from ``static.secret_config``
        (fail-soft: None when the registry is unreachable)."""
        try:
            from llm_agents._core.secret_config import get_serving_endpoint

            return get_serving_endpoint(OCR_PROVIDER, OCR_SECRET_TYPE)
        except Exception as exc:  # noqa: BLE001 — registry is optional
            logger.debug("[pdf2md] secrets registry unavailable: %r", exc)
            return None

    @staticmethod
    def _base_url(api_url: Optional[str]) -> Optional[str]:
        """``http://host:port/v1/ocr`` → the base URL; any other URL
        passes through unchanged, a None stays None (the client's own
        env / loopback default)."""
        if api_url and api_url.rstrip("/").endswith(OCR_PATH):
            return api_url.rstrip("/")[:-len(OCR_PATH)]
        return api_url

    # ---------------------------------------------------------------- read
    def read_lines(self, image: "np.ndarray") -> List[OcrLine]:
        from PIL import Image
        from server_cluster.llm.client import LocalModelHostError

        png = io.BytesIO()
        Image.fromarray(image).save(png, format="PNG")
        try:
            response = self._host().ocr(
                images=[png.getvalue()], layout=True, model=self._model,
                read_timeout_s=self.config.ocr_timeout_s)
        except LocalModelHostError as exc:
            self._fail(f"local-model host request failed — {exc}")
            return []
        result = response.texts[0]
        if result.finish_reason == "length":
            logger.warning("[pdf2md] OCR page %s: the spotting read hit "
                           "the token budget — keeping the partial read",
                           self._page)
        return [OcrLine(bbox=tuple(int(v) for v in element.bbox),
                        text=element.text)
                for element in result.elements or []]


_OCR_ENGINE_CLASSES = {"host": HostOcrEngine}


def build_ocr_engine(config: PdfToMdConfig) -> Optional[OcrEngine]:
    """The config's OCR engine for ONE document conversion — ``None``
    when OCR is off (``ocr_engine="none"``). A new engine each call:
    its failure circuit and its accounting cover one document."""
    if config.ocr_engine == "none":
        return None
    return _OCR_ENGINE_CLASSES[config.ocr_engine](config)
