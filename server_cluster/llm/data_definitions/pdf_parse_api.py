"""server_cluster.llm.data_definitions.pdf_parse_api — the PDF-parse
API payloads (``POST /v1/pdf/parse``).

PDF-Extract-Kit 1.0 turns PAGE / TABLE-CROP IMAGES into structured
parse output, under two tasks:

* ``layout`` — PP-DocLayoutV2: the page's blocks (25-class document
  taxonomy: doc_title, paragraph_title, text, table, formula, image,
  header, footer, footnote, ...) with their boxes and the model's
  reading order — :class:`PdfLayoutBlock` per block;
* ``table`` — StructEqTable (InternVL2-1B): a table crop's content in
  ``output_format`` (markdown / html / latex) — the ``text`` member.

Images travel exactly like the OCR contract's (base64 / data URLs in
the JSON body or multipart uploads — the router decodes both into the
same request; the image input type and decode helpers are the ocr
module's). The response envelope is ``{"model", "task", "pages":
[{index, width, height, blocks, text, finish_reason, usage}],
"usage"}`` and :meth:`PdfParseRequest.validate_response` is the full
contract check (one result per submitted image, ordered indexes,
summed usage).
"""
from __future__ import annotations

from typing import List, Literal, Optional, Tuple

from pydantic import AliasChoices, BaseModel, Field

from .chat_api import Usage
from .ocr_api import OcrImageInput

PdfParseTask = Literal["layout", "table"]
TableOutputFormat = Literal["markdown", "html", "latex"]

MAX_IMAGES_PER_REQUEST = 16

# The table-recognition prompt per output format (the StructEqTable
# model card's canonical phrasing).
TABLE_PROMPTS: dict[str, str] = {
    "markdown": ("Please output the markdown format of the table in "
                 "the image."),
    "html": "Please output the html format of the table in the image.",
    "latex": "Please output the latex format of the table in the image.",
}


class PdfLayoutBlock(BaseModel):
    """One detected page block: its axis-aligned box in ORIGINAL-image
    pixel space, the layout class label, the detection score and the
    model's reading-order rank (0 = first)."""

    bbox: Tuple[int, int, int, int] = Field(
        description="(x1, y1, x2, y2) — original-image pixels.")
    label: str = Field(description="PP-DocLayoutV2 class (text, "
                       "paragraph_title, table, ...).")
    score: float = Field(ge=0.0, le=1.0)
    order: int = Field(ge=0, description="Reading-order rank, 0-based.")


class PdfParseRequest(BaseModel):
    """The ``POST /v1/pdf/parse`` body."""

    images: List[OcrImageInput] = Field(
        min_length=1, max_length=MAX_IMAGES_PER_REQUEST,
        description=f"1..{MAX_IMAGES_PER_REQUEST} page / table-crop "
        "images; each is parsed independently.")
    task: PdfParseTask = Field(
        default="layout",
        description="``layout``: the page's blocks + reading order "
        "(PP-DocLayoutV2); ``table``: a table crop's content "
        "(StructEqTable).")
    output_format: TableOutputFormat = Field(
        default="markdown",
        description="The ``table`` task's output format.")
    threshold: Optional[float] = Field(
        default=None, ge=0.0, le=1.0,
        description="The ``layout`` task's score threshold (None = the "
        "model's configured default).")
    model: Optional[str] = Field(
        default=None, description="Route to a registered pdf_parse "
        "model id (omitted → the single registered one).")
    max_tokens: Optional[int] = Field(
        default=None, ge=1,
        validation_alias=AliasChoices("max_tokens",
                                      "max_completion_tokens"),
        description="Completion budget per image for the ``table`` task "
        "(the modern max_completion_tokens alias binds to the same "
        "field).")

    model_config = {"populate_by_name": True}

    def decoded_images(self) -> List[Tuple[bytes, str]]:
        """All images decoded up front (the 400 boundary — a bad image
        fails the request before any model work)."""
        return [image.decoded() for image in self.images]

    def validate_response(self, model_id: str, task: PdfParseTask,
                          pages: List["PdfParsePageResult"],
                          usage: Usage) -> "PdfParseResponse":
        """The full response contract check: one result per submitted
        image, ordered indexes, per-result usage present, the summed
        usage matching. Raises ValueError (incl. pydantic
        ValidationError) on any breach."""
        if len(pages) != len(self.images):
            raise ValueError(
                f"expected {len(self.images)} pages (one per image), "
                f"got {len(pages)}")
        for i, page in enumerate(pages):
            if page.index != i:
                raise ValueError(
                    f"result index {page.index} out of order "
                    f"(expected {i})")
        summed = Usage(
            prompt_tokens=sum(p.usage.prompt_tokens for p in pages),
            completion_tokens=sum(
                p.usage.completion_tokens for p in pages),
            total_tokens=sum(p.usage.total_tokens for p in pages),
        )
        if (usage.prompt_tokens != summed.prompt_tokens
                or usage.completion_tokens != summed.completion_tokens
                or usage.total_tokens != summed.total_tokens):
            raise ValueError(
                f"response usage {usage.model_dump()} does not equal "
                f"the summed per-page usage {summed.model_dump()}")
        return PdfParseResponse(model=model_id, task=task, pages=pages,
                                usage=usage)


class PdfParsePageResult(BaseModel):
    """One image's parse result: the image's pixel size, the ``layout``
    blocks (``None`` on the ``table`` task), the ``table`` text
    (``None`` on ``layout``), finish_reason and the usage."""

    index: int = Field(ge=0)
    width: int = Field(ge=1)
    height: int = Field(ge=1)
    blocks: Optional[List[PdfLayoutBlock]] = None
    text: Optional[str] = None
    finish_reason: Literal["stop", "length"] = "stop"
    usage: Usage


class PdfParseResponse(BaseModel):
    """The ``POST /v1/pdf/parse`` response envelope."""

    model: str
    task: PdfParseTask
    pages: List[PdfParsePageResult]
    usage: Usage
