"""server_cluster.llm.batching.adapters — the ONE bridge between the
scheduling core and the host's backends.

The core (``items`` / ``planner`` / ``vram`` / ``scheduler``) knows a
lane only as a :class:`~.scheduler.BatchExecutor`; this module writes
the three over the real backends — each one says how to MEASURE its
jobs (the length the batches are bucketed on, the device-memory cost
admission sums), which jobs MAY share a batch, and how to RUN one —
and nothing else. The backends' side is equally thin: one lock-held
entry point per backend taking jobs (``segment_locked`` /
``answer_locked`` + ``answer_many_locked`` / ``transcribe_locked``),
plus the OCR session (``transcribe_continuous_locked``) behind the
lane's ``continuous`` policy — the executor hands it the context's
``take_waiting`` hook so the running batch can drain the queue between
decode steps.

A SINGLE-item batch is the pre-scheduler path exactly — each executor
hands one job to the backend's one-by-one code, so a lane at
``max_batch: 1`` serves what it always served. A multi-item batch is
the batched path of the backend.

The cost model below (device memory per item, weights excluded — they
are resident once the model loads) is calibrated on the 2026-11-30
probes: OCR KV 17.9 KiB/token measured; OneJev ~0.2 GiB transient per
650-token row. An estimate is an estimate: the out-of-memory ladder
(``AdmissionController``) is what makes a wrong one safe.
"""
from __future__ import annotations

import json
import logging
from io import BytesIO
from typing import (Dict, Hashable, List, Optional, Sequence, Tuple,
                    Type, TypeVar, cast)

from ..backends.jev import JevBackend
from ..backends.ocr import OcrBackend
from ..backends.tokenization import TokenizationBackend
from ..data_definitions.batching_api import (
    OcrImageJob, OcrTranscript, SegmentJob, SegmentResult,
    SystemOneQuestionJob, SystemOneRead)
from ..manager import ModelManager
from .config import BatchingConfig
from .items import BatchItem, ItemSpec
from .scheduler import (BatchContext, BatchExecutor, BatchingService,
                        batch_failure)

logger = logging.getLogger(__name__)

_MIB = 2 ** 20

# --- StructBERT tagger ------------------------------------------------------
#: One <= 512-token bf16 row of a chunk through the BERT-base forward.
SEGMENT_BYTES_PER_TEXT = 2 * _MIB

# --- PaddleOCR-VL -----------------------------------------------------------
#: One merged image token per 28x28 px, inside the processor's pixel
#: window (the spotting processor's lifted max, and its 2x upscale of a
#: small image, included).
OCR_TOKEN_PIXELS = 28 * 28
OCR_MIN_PIXELS = 112_896
OCR_MAX_PIXELS = 1_003_520
OCR_SPOT_MAX_PIXELS = 1_605_632
#: KV cache: 18 layers x 2 KV heads x 128 x 2 bytes x 2 (K, V).
OCR_BYTES_PER_TOKEN = 18 * 1024
#: The vision tower's transient per image (about a 1 MP page).
OCR_BYTES_PER_IMAGE = 96 * _MIB

# --- OneJev -----------------------------------------------------------------
#: Characters of state + question text per prompt token — the CJK figure
#: on purpose: a Chinese article state tokenizes at 1.81 chars per token
#: (median; the tokenizer's own count of the host's templated digestion
#: prompts, 2026-12-14), English prose at about 4. The earlier 3.5
#: under-sized Chinese text reads about 2x for the VRAM admission. An
#: estimate must not sit UNDER the real row — an under-estimate is caught
#: only by an out-of-memory split; an over-estimate merely admits fewer
#: rows at once.
JEV_CHARS_PER_TOKEN = 1.8
#: One merged image token per 32x32 px (patch 16, merge 2); the
#: processor's lower pixel bound and its (practically unbounded)
#: longest edge.
JEV_TOKEN_PIXELS = 32 * 32
JEV_MIN_PIXELS = 65_536
JEV_MAX_PIXELS = 16_777_216
#: ~0.2 GiB transient per 650-token row (the linear-attention
#: reference kernels' fp32 chunk temporaries included).
JEV_BYTES_PER_TOKEN = int(0.36 * _MIB)
JEV_BYTES_PER_ROW = 64 * _MIB
JEV_BYTES_PER_IMAGE = 150 * _MIB


def _image_size(data: bytes) -> Tuple[int, int]:
    """(width, height) off the image header — the pixels stay undecoded
    (the estimate runs on the requester's thread at submit)."""
    from PIL import Image

    with Image.open(BytesIO(data)) as image:
        return image.size


def _ocr_image_tokens(data: bytes, layout: bool) -> int:
    """PaddleOCR-VL's prompt tokens for one image, before any model
    runs: its pixels inside the processor's window, one token per
    28x28 (the spotting mode's 2x upscale of a small image included)."""
    width, height = _image_size(data)
    if layout and width < 1500 and height < 1500:
        width, height = width * 2, height * 2
    ceiling = OCR_SPOT_MAX_PIXELS if layout else OCR_MAX_PIXELS
    return max(1, min(max(width * height, OCR_MIN_PIXELS), ceiling)
               // OCR_TOKEN_PIXELS)


def _jev_image_tokens(data: bytes) -> int:
    width, height = _image_size(data)
    return max(1, min(max(width * height, JEV_MIN_PIXELS),
                      JEV_MAX_PIXELS) // JEV_TOKEN_PIXELS)


def _state_chars(state: Optional[Dict[str, object]]) -> int:
    if not state:
        return 0
    return len(json.dumps(state, ensure_ascii=False, default=str))


class SegmentExecutor(BatchExecutor[SegmentJob, SegmentResult]):
    """The word segmenter lane (``TokenizationBackend``): one job per
    request. Several jobs of a batch run as ONE engine call over their
    concatenated texts (order preserved, split back per request) — so
    the engine's forward chunks fill across requests."""

    lane = "segment"

    def __init__(self, backend: TokenizationBackend) -> None:
        super().__init__()
        self._backend = backend

    def spec_of(self, job: SegmentJob) -> ItemSpec:
        chunk = min(job.batch_size or self._backend.spec.batch_size,
                    len(job.texts))
        return ItemSpec(
            length=sum(len(text) for text in job.texts),
            cost_bytes=SEGMENT_BYTES_PER_TEXT * max(1, chunk))

    def batch_key(self, job: SegmentJob) -> Hashable:
        # A chunk's size is the request's own: requests asking for
        # different chunk sizes never share an engine call.
        return job.batch_size

    def run(self, items: Sequence[BatchItem[SegmentJob, SegmentResult]],
            context: BatchContext) -> None:
        jobs = [item.payload for item in items]
        chunk = jobs[0].batch_size or self._backend.spec.batch_size
        available = context.available_bytes()
        if available is not None:
            # The chunk is the lane's unit of batching, so IT shrinks
            # with the free device memory — little free memory, small
            # chunks (down to one text at a time).
            chunk = max(1, min(chunk, available // SEGMENT_BYTES_PER_TEXT))
        texts = [text for job in jobs for text in job.texts]
        words = self._backend.segment_locked(texts, chunk_size=chunk)
        start = 0
        for item, job in zip(items, jobs):
            end = start + len(job.texts)
            item.resolve(SegmentResult(words=words[start:end]))
            start = end


class SystemOneExecutor(BatchExecutor[SystemOneQuestionJob, SystemOneRead]):
    """The Jev decision lane (``JevBackend``): one job per QUESTION — the
    contract's per-question conditioning, so a read's questions are
    independent work and batch like any other."""

    lane = "systemone"

    def __init__(self, backend: JevBackend) -> None:
        super().__init__()
        self._backend = backend

    def spec_of(self, job: SystemOneQuestionJob) -> ItemSpec:
        criteria = job.question.criteria or ()
        texts = (criteria.values() if isinstance(criteria, dict)
                 else criteria)
        chars = (len(job.question.instructions) + _state_chars(job.state)
                 + sum(len(str(text)) for text in texts))
        images = job.media or ()
        image_tokens = sum(_jev_image_tokens(raw) for raw, _mime in images)
        tokens = chars / JEV_CHARS_PER_TOKEN + image_tokens
        return ItemSpec(
            # 4 "characters" per image token keeps a media read on the
            # same scale as the text it carries.
            length=int(chars + 4 * image_tokens),
            cost_bytes=int(JEV_BYTES_PER_ROW + tokens * JEV_BYTES_PER_TOKEN
                           + JEV_BYTES_PER_IMAGE * len(images)))

    def batch_key(self, job: SystemOneQuestionJob) -> Hashable:
        # Text reads batch among themselves; a media read only with
        # reads carrying the SAME number of images (one processor
        # batch, every row shaped alike).
        return ("media", len(job.media)) if job.media else ("text",)

    def run(self, items: Sequence[BatchItem[SystemOneQuestionJob,
                                             SystemOneRead]],
            context: BatchContext) -> None:
        jobs = [item.payload for item in items]
        try:
            reads = [self._backend.answer_locked(jobs[0])] \
                if len(jobs) == 1 else self._backend.answer_many_locked(jobs)
        except Exception as exc:
            if len(items) == 1:
                raise  # the scheduler fails the item with THIS error
            raise batch_failure(exc) from exc
        for item, read in zip(items, reads):
            item.resolve(read)


class OcrExecutor(BatchExecutor[OcrImageJob, OcrTranscript]):
    """The OCR transcription lane (``OcrBackend``): one job per IMAGE —
    the unit the batch is formed on (its length is the image's prompt
    tokens). With the lane's ``continuous`` policy on, the batch is a
    SESSION: finished images are answered at once and the queue's
    waiting images of the same key are admitted into the running decode
    until the admission window closes. A retried item (a solo re-run
    after a batch failure) always takes the static path — one continuous
    failure must not loop."""

    lane = "ocr"

    def __init__(self, backend: OcrBackend, *,
                 continuous: bool = False,
                 admit_window_s: float = 30.0) -> None:
        super().__init__()
        self._backend = backend
        self._continuous = continuous
        self._admit_window_s = admit_window_s

    def spec_of(self, job: OcrImageJob) -> ItemSpec:
        tokens = _ocr_image_tokens(job.data, job.layout)
        budget = job.max_tokens or self._backend.spec.max_new_tokens
        return ItemSpec(
            length=tokens,
            # the worst case is bounded: the prompt + the whole token
            # budget's KV, the vision tower's transient
            cost_bytes=OCR_BYTES_PER_IMAGE
            + OCR_BYTES_PER_TOKEN * (tokens + budget))

    def batch_key(self, job: OcrImageJob) -> Hashable:
        # One generate() call serves a batch: prompt, spotting mode,
        # sampling and token budget are the call's own arguments.
        return (job.prompt, job.layout, job.temperature, job.max_tokens)

    def run(self, items: Sequence[BatchItem[OcrImageJob, OcrTranscript]],
            context: BatchContext) -> None:
        jobs = [item.payload for item in items]
        if self._continuous and all(item.attempts == 0 for item in items):
            self._run_continuous(items, jobs, context)
            return
        self._run_static(items, jobs)

    def _run_continuous(self,
                        items: Sequence[BatchItem[OcrImageJob,
                                                  OcrTranscript]],
                        jobs: List[OcrImageJob],
                        context: BatchContext) -> None:
        """The continuous session: the backend resolves each item the
        moment its image stops (``finish``); items it admits off the
        queue are held against the VRAM budget for the rest of the
        run."""
        by_job: Dict[int, BatchItem[OcrImageJob, OcrTranscript]] = {
            id(job): item for item, job in zip(items, jobs)}

        def admit(limit: int) -> List[OcrImageJob]:
            wave = context.take_waiting(limit)
            if wave:
                context.hold(sum(item.spec.cost_bytes for item in wave))
                for item in wave:
                    by_job[id(item.payload)] = item
            return [item.payload for item in wave]

        try:
            self._backend.transcribe_continuous_locked(
                jobs, admit=admit,
                finish=lambda job, read: by_job[id(job)].resolve(read),
                lane_cap=context.lane_cap,
                admit_window_s=self._admit_window_s)
        except Exception as exc:
            if len(items) == 1 and not context.admitted:
                raise  # the scheduler fails the item with THIS error
            raise batch_failure(exc) from exc

    def _run_static(self,
                    items: Sequence[BatchItem[OcrImageJob, OcrTranscript]],
                    jobs: List[OcrImageJob]) -> None:
        """The static batch (the continuous policy off, or a retry)."""
        try:
            reads = self._backend.transcribe_locked(jobs)
        except Exception as exc:
            if len(items) == 1:
                raise  # the scheduler fails the item with THIS error
            raise batch_failure(exc) from exc
        for item, read in zip(items, reads):
            item.resolve(read)


T_executor = TypeVar("T_executor", bound=BatchExecutor)


class LaneService(BatchingService):
    """The host's batching service with the typed lane handles the
    routers use (``segment`` / ``systemone`` / ``ocr``): a handle is the
    lane's executor bound to its model's scheduler — submit through it
    and the future is the lane's own result type. A backend registered
    after start-up (a test's stub injected into the manager) gets its
    scheduler on first use."""

    def __init__(self, config: BatchingConfig) -> None:
        super().__init__(config)
        self._executors: dict[tuple[str, str], BatchExecutor] = {}

    def segment(self, backend: TokenizationBackend) -> SegmentExecutor:
        return self._handle(backend, SegmentExecutor)

    def systemone(self, backend: JevBackend) -> SystemOneExecutor:
        return self._handle(backend, SystemOneExecutor)

    def ocr(self, backend: OcrBackend) -> OcrExecutor:
        policy = self._config.policy_of("ocr")
        return self._handle(
            backend, OcrExecutor,
            continuous=self._config.enabled and policy.continuous,
            admit_window_s=self._config.continuous_max_s)

    def _handle(self, backend: TokenizationBackend | JevBackend
                | OcrBackend, cls: Type[T_executor],
                **kwargs: object) -> T_executor:
        key = (backend.model_id, cls.lane)
        executor = self._executors.get(key)
        if executor is None:
            executor = cls(backend, **kwargs)
            self.register(backend.model_id, executor, backend,
                          device=backend.spec.device)
            self._executors[key] = executor
        return cast(T_executor, executor)


_LANE_NAMES = ("segment", "systemone", "ocr")


def build_batching(config: BatchingConfig, manager: ModelManager
                   ) -> LaneService:
    """The host's service over a manager's backends: one scheduler per
    schedulable backend (the other kinds — the dummy simulation, the
    PDF kit — keep their direct dispatch)."""
    service = LaneService(config)
    for model_id in manager.ids():
        backend = manager.get(model_id)
        if isinstance(backend, TokenizationBackend):
            service.segment(backend)
        elif isinstance(backend, JevBackend):
            service.systemone(backend)
        elif isinstance(backend, OcrBackend):
            service.ocr(backend)
    unknown = sorted(set(config.lanes) - set(_LANE_NAMES))
    if unknown:
        logger.warning("local model host: batching.lanes names unknown "
                       "lane(s) %s — known: %s", unknown, list(_LANE_NAMES))
    return service
