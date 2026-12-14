"""server_cluster.llm.data_definitions.batching_api — the typed work
units the request scheduler dispatches (``server_cluster.llm.batching``).

A request reaches the scheduler as JOBS — the smallest unit the lane
batches on — and comes back as one result per job:

  POST /v1/tokenization/segment   one ``SegmentJob`` (the request)
  POST /v1/systemone              one ``SystemOneQuestionJob`` PER
                                  QUESTION (each is its own forward —
                                  the contract's per-question
                                  conditioning)
  POST /v1/ocr                    one ``OcrImageJob`` PER IMAGE

The jobs carry the request's decoded inputs (raw image bytes), so the
scheduler's length/cost estimate needs no model, and the backends'
lock-held entry points take nothing but a job.
"""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, Field

from .chat_api import Usage
from .jev_api import SystemOneAnswer, SystemOneQuestion
from .ocr_api import OcrElement


class SegmentJob(BaseModel):
    """One segmentation request: the texts, order preserved."""

    texts: List[str] = Field(min_length=1)
    batch_size: Optional[int] = Field(
        default=None, ge=1, description="Forward-chunk override; None = "
                                        "the model's configured size.")


class SegmentResult(BaseModel):
    """One word list per text, position-aligned."""

    words: List[List[str]]


class SystemOneQuestionJob(BaseModel):
    """One typed question about a state — ONE forward's worth of work
    (the per-question conditioning the ``/v1/systemone`` contract runs)."""

    key: str = Field(min_length=1, description="The answer's key — the "
                    "question's name in the request's ``questions``.")
    question: SystemOneQuestion
    state: Optional[Dict[str, Any]] = None
    media: Optional[List[Tuple[bytes, str]]] = Field(
        default=None, description="(raw bytes, sniffed mime) per image — "
                                  "the router's decode; every image rides "
                                  "this question's forward.")


class SystemOneRead(BaseModel):
    """One question's calibrated answer + the tokens its forward read."""

    answer: SystemOneAnswer
    prompt_tokens: int = Field(ge=0)


class OcrImageJob(BaseModel):
    """One image to transcribe (the request's per-image options — a
    batch only ever holds jobs with equal prompt / sampling / budget)."""

    data: bytes = Field(repr=False)
    prompt: str = Field(min_length=1)
    temperature: Optional[float] = None
    max_tokens: Optional[int] = Field(default=None, ge=1)
    layout: bool = False


class OcrTranscript(BaseModel):
    """One image's transcription (the ``/v1/ocr`` per-image result)."""

    text: str
    finish_reason: Literal["stop", "length"]
    usage: Usage
    elements: Optional[List[OcrElement]] = None
