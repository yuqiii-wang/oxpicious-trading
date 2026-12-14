"""server_cluster.llm.routers.pdf_parse — the PDF-parse router (thin:
HTTP/wire concerns only, over the pdf_parse backend).

``POST /v1/pdf/parse`` — PAGE / TABLE-CROP IMAGES in, structured parse
output out:

    {"images": [{"data": "data:image/png;base64,<payload>"}],
     "task": "layout",                      # layout | table
     "output_format": "markdown",           # table task: md | html | latex
     "threshold": 0.4,                      # layout task (optional)
     "model": "pdf-extract-kit-1.0",        # optional routing extension
     "max_tokens": 4096}                    # table task (optional)
    → 200 {"model": "pdf-extract-kit-1.0", "task": "layout",
           "pages": [{"index": 0, "width": 1240, "height": 1754,
                      "blocks": [{"bbox": [x1, y1, x2, y2], "label": "text",
                                  "score": 0.98, "order": 0}, ...],
                      "text": null, "finish_reason": "stop",
                      "usage": {...}}],
           "usage": {...}}

Two wire forms carry the images — both decoded into the same
:class:`~..data_definitions.pdf_parse_api.PdfParseRequest` (the JSON
body above with base64 / data URLs, or ``multipart/form-data`` uploads
— each file part is one image; the optional non-file ``task`` /
``output_format`` / ``threshold`` fields override the defaults). The
response contract is validated before it leaves the host
(:meth:`PdfParseRequest.validate_response` — one result per image,
ordered indexes, the summed usage). The credential gate runs at handler
top like every model-consuming route. Inference runs via
``asyncio.to_thread`` (one locked batch under the model lock).
"""
from __future__ import annotations

import asyncio
import base64
import logging
from typing import Any, List, Optional, Tuple

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from ..backends.pdf_parse import PdfParseBackend
from ..data_definitions.chat_api import Usage
from ..data_definitions.pdf_parse_api import (PdfLayoutBlock,
                                              PdfParsePageResult,
                                              PdfParseRequest)
from ..manager import ModelManager
from .deps import check_bearer
from .errors import model_load_failed, openai_error

logger = logging.getLogger(__name__)

router = APIRouter(tags=["pdf_parse"])


def _resolve_pdf_parse_backend(manager: ModelManager, model: Optional[str]
                               ) -> Tuple[PdfParseBackend | None, str | None]:
    """The named pdf_parse backend, the sole registered one, or None
    with a reason string — the router maps (None, reason) to the
    error."""
    ids = [mid for mid in manager.ids()
           if isinstance(manager.get(mid), PdfParseBackend)]
    if model is not None:
        if model not in manager or not isinstance(manager.get(model),
                                                  PdfParseBackend):
            return None, (f"`{model}` is not a registered pdf_parse "
                          f"model (registered: {ids or 'none'}).")
        return manager.get(model), None
    if not ids:
        return None, "no pdf_parse model is registered on this host."
    if len(ids) > 1:
        return None, (f"multiple pdf_parse models registered ({ids}) — "
                      "pass the `model` extension field.")
    return manager.get(ids[0]), None


async def _parse_request(request: Request
                         ) -> Tuple[Optional[PdfParseRequest], Optional[str]]:
    """JSON body → PdfParseRequest, or multipart file uploads → the
    same request (each file part one image, base64-wrapped for the
    shared decode path; the optional ``task`` / ``output_format`` /
    ``threshold`` fields override the defaults). (None, reason) on any
    validation breach."""
    content_type = (request.headers.get("content-type") or "").lower()
    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        files: List[bytes] = []
        fields: dict[str, str] = {}
        for key, value in form.multi_items():
            if hasattr(value, "read"):  # an UploadFile part
                files.append(await value.read())
            elif isinstance(value, str):
                fields[key] = value
        if not files:
            return None, "multipart request carried no file parts."
        try:
            body = PdfParseRequest.model_validate({
                "images": [{"data": base64.b64encode(raw).decode("ascii")}
                           for raw in files],
                **{k: v for k, v in fields.items() if k in (
                    "task", "output_format", "threshold", "model",
                    "max_tokens")},
            })
        except Exception as exc:  # noqa: BLE001 — pydantic ValidationError
            return None, f"invalid request body — {exc}"
        return body, None
    try:
        raw = await request.json()
    except Exception:  # noqa: BLE001 — malformed JSON
        return None, "invalid JSON request body"
    try:
        return PdfParseRequest.model_validate(raw), None
    except Exception as exc:  # noqa: BLE001 — pydantic ValidationError
        return None, f"invalid request body — {exc}"


@router.post("/v1/pdf/parse")
async def pdf_parse(request: Request) -> Any:
    manager: ModelManager = request.app.state.manager
    denied = check_bearer(request, request.app.state.config, manager)
    if denied is not None:
        return denied

    body, reason = await _parse_request(request)
    if body is None:
        return openai_error(400, reason)
    backend, reason = _resolve_pdf_parse_backend(manager, body.model)
    if backend is None:
        return openai_error(404, reason, code="model_not_found")
    try:
        images = body.decoded_images()
    except ValueError as exc:
        return openai_error(400, str(exc))

    manager.note_request(backend.model_id)
    try:
        results = await asyncio.to_thread(
            backend.parse, [raw for raw, _mime in images],
            task=body.task, output_format=body.output_format,
            threshold=body.threshold, max_tokens=body.max_tokens)
    except Exception as exc:  # noqa: BLE001 — surfaced as 503
        manager.note_request(backend.model_id, error=True)
        logger.exception("pdf parse failed for %s", backend.model_id)
        return model_load_failed(backend.model_id, exc)
    pages = [
        PdfParsePageResult(
            index=i, width=width, height=height,
            blocks=None if blocks is None else [
                PdfLayoutBlock.model_validate(b) for b in blocks],
            text=text, finish_reason=finish, usage=Usage(**usage))
        for i, (width, height, blocks, text, finish, usage)
        in enumerate(results)]
    usage = Usage(
        prompt_tokens=sum(p.usage.prompt_tokens for p in pages),
        completion_tokens=sum(p.usage.completion_tokens for p in pages),
        total_tokens=sum(p.usage.total_tokens for p in pages),
    )
    try:
        response = body.validate_response(backend.model_id, body.task,
                                          pages, usage)
    except ValueError as exc:  # includes pydantic ValidationError
        manager.note_request(backend.model_id, error=True)
        logger.exception("pdf parse contract breach for %s",
                         backend.model_id)
        return openai_error(
            500, f"model `{backend.model_id}` broke the pdf parse "
            f"response contract: {exc}",
            etype="internal_error", code="contract_violation")
    return JSONResponse(status_code=200, content=response.model_dump())
