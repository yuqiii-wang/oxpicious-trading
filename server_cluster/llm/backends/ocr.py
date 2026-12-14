"""server_cluster.llm.backends.ocr — an OCR / vision-language
transcription model (kind ``ocr``) served through HF transformers.

PaddleOCR-VL (PaddlePaddle's 0.9B document-parsing VLM, ``model_type
paddleocr_vl`` — natively supported by the installed transformers as
``AutoModelForImageTextToText``) turns IMAGE FILES into their extracted
TEXT: the images go through ``AutoProcessor`` (NaViT dynamic
resolution, the chat template's ``<|IMAGE_START|><|IMAGE_PLACEHOLDER|>
<|IMAGE_END|>`` slot), one ``generate()`` per image under the model
lock, greedy by default (transcription is deterministic — the model
card serves it at temp 0).

The native contract is :meth:`transcribe` behind ``POST /v1/ocr``
(images as base64 / data URLs / multipart uploads → per-image text +
real tokenizer usage); the host's chat surface stays text-only (this
backend is not wired there — the jev backends own that route). The
model's published ``generation_config`` ships ``use_cache: false``;
serving passes ``use_cache=True`` so long transcriptions keep the KV
cache (a page of layout tokens without one is quadratic).

The request scheduler's continuous lane (``batching.config``) runs this
backend as a SESSION (:meth:`transcribe_continuous_locked` over
:class:`_ContinuousSession`): the batch is a shared KV cache whose
finished rows are evicted at once and into which newly queued images
are admitted between decode steps, each requester answered the moment
its own image stops. The session decodes greedily (a sampled batch key
falls back to the static batch) and the loop mechanics are the
2026-11-30 probe's, validated against the one-by-one transcripts on the
real weights.

load/offload machinery is the shared lifecycle (see ``.base``): bf16 on
CUDA with a CUDA→CPU fallback at load, the weights loading STRAIGHT onto
the GPU (``device_map``, see ``.direct_loader``) with the disk → CPU
RAM → GPU route as the fallback; an idle model leaves VRAM and RAM
outright after ``idle_offload_s`` (offload to disk — there is no RAM
tier); lock-serialized inference.
``_warmup`` runs ONE tiny transcription forward on a generated blank
image with the lock ALREADY held by ``ModelBackend.load`` — it calls
the locked internals directly, never :meth:`transcribe` (whose
``run_locked`` would re-acquire and self-deadlock; the same trap the
jev warm-up notes).
"""
from __future__ import annotations

import logging
import re
import time
from io import BytesIO
from pathlib import Path
from typing import (Any, Callable, Dict, List, Optional, Sequence, Tuple)

from ..config import ModelBackendSpec
from ..data_definitions.batching_api import OcrImageJob, OcrTranscript
from ..data_definitions.chat_api import Usage
from ..data_definitions.ocr_api import OcrElement
from .base import DTYPE_MAP, ModelBackend
from .direct_loader import DirectWeightLoader

logger = logging.getLogger(__name__)

# The spotting decode's coordinate vocabulary: bare ``<|LOC_n|>`` value
# tokens (special=False in the tokenizer, so skip_special_tokens keeps
# them) in runs of EIGHT — the quad corners TL→TR→BR→BL, each axis
# normalized 0–1000 to the input image's extent.
OCR_LOC_TOKEN_RE = re.compile(r"<\|LOC_(\d+)\|>")
OCR_LOC_RUN_RE = re.compile(r"(?:<\|LOC_\d+\|>\s*){8}")


class _SessionRow:
    """One image decoding inside a continuous session: its tokens so
    far, its cache alignment (the left-pad width the merged cache gave
    it and the mrope delta its OWN prefill computed) and its usage
    accounting."""

    __slots__ = ("job", "size", "ids", "prompt_len", "delta", "pads",
                 "produced")

    def __init__(self, job: OcrImageJob, size: Tuple[int, int],
                 ids: List[int]) -> None:
        self.job = job
        #: the ORIGINAL image size (the spotting parse maps back to it —
        #: the 2x upscale the spotting read may apply is not part of it)
        self.size = size
        self.ids = ids
        self.prompt_len = len(ids)
        self.delta = 0.0
        self.pads = 0
        self.produced = 0


class _ContinuousSession:
    """One continuous decode session over a shared merged KV cache
    (mechanism validated on the real weights — the 2026-11-30 probe's
    ``ContinuousRunner``): rows prefill ONE AT A TIME into a batch-1
    cache merged into the running one (left-pad alignment; the mrope
    deltas stay per row), every decode step advances ALL rows with
    EXPLICIT 3D position ids (the new token's text position plus the
    row's delta — the (3, B, 1) shape the mrope rotary expects), and a
    finished row is EVICTED the moment it stops
    (``DynamicCache.batch_select_indices``) instead of burning steps as
    a pad. Images that arrive while the model is generating join it
    between steps; a short row never waits for the batch's longest."""

    def __init__(self, model: Any, device: str, tokenizer: Any, *,
                 budget: int, eos: int, pad_id: int) -> None:
        self._model = model
        self._base = model.model  # the base model owning rope_deltas
        self._device = device
        self._tokenizer = tokenizer
        self._budget = budget
        self._eos = eos
        self._pad_id = pad_id
        self._cache: Any = None
        self._length = 0  # the uniform cache length across active rows
        self.rows: List[_SessionRow] = []

    # ------------------------------------------------------------- rows
    def prefill(self, job: OcrImageJob, image: Any, size: Tuple[int, int],
                processor: Any) -> _SessionRow:
        """One image's prefill as a batch of one, merged into the running
        cache (or starting it). A prefill passes no cache, so the model
        recomputes the mrope deltas fresh — the row keeps its own."""
        import torch

        messages = [{"role": "user", "content": [
            {"type": "image", "image": image},
            {"type": "text", "text": job.prompt},
        ]}]
        inputs = processor.apply_chat_template(
            messages, add_generation_prompt=True, tokenize=True,
            return_dict=True, return_tensors="pt")
        prep = {k: v.to(self._device) for k, v in inputs.items()}
        self._base.rope_deltas = None  # force a fresh delta computation
        with torch.inference_mode():
            out = self._model(**prep, use_cache=True)
        assert out.past_key_values is not None
        length = int(prep["input_ids"].shape[-1])
        got = int(out.past_key_values.get_seq_length())
        if got != length:
            raise RuntimeError(
                f"prefill cache length {got} != prompt length {length}")
        delta = float(self._base.rope_deltas[0, 0])
        row = _SessionRow(job, size, prep["input_ids"][0].tolist())
        self._merge(row, out.past_key_values, delta)
        return row

    def _merge(self, row: _SessionRow, cache_1: Any, delta: float) -> None:
        """Merge a row's batch-1 cache into the session's: the running
        rows left-pad (zero K/V under mask 0) when the new row's prompt
        is the longer, the new row left-pads otherwise; the deltas stay
        per row."""
        import torch
        from transformers import DynamicCache

        p = row.prompt_len
        if self._cache is None:
            self._cache = cache_1
            self._length = p
            row.pads = 0
            row.delta = delta
            self.rows.append(row)
            return
        grow = max(0, p - self._length)
        if grow:
            for layer in self._cache.layers:
                k, v = layer.keys, layer.values
                zk = torch.zeros((k.shape[0], k.shape[1], grow, k.shape[3]),
                                 dtype=k.dtype, device=k.device)
                zv = torch.zeros((v.shape[0], v.shape[1], grow, v.shape[3]),
                                 dtype=v.dtype, device=v.device)
                layer.keys = torch.cat([zk, k], dim=-2)
                layer.values = torch.cat([zv, v], dim=-2)
            for other in self.rows:
                other.pads += grow
            self._length += grow
        pads = self._length - p
        if pads:
            for layer in cache_1.layers:
                k, v = layer.keys, layer.values
                zk = torch.zeros((1, k.shape[1], pads, k.shape[3]),
                                 dtype=k.dtype, device=k.device)
                zv = torch.zeros((1, v.shape[1], pads, v.shape[3]),
                                 dtype=v.dtype, device=v.device)
                layer.keys = torch.cat([zk, k], dim=-2)
                layer.values = torch.cat([zv, v], dim=-2)
        merged = DynamicCache()
        for index, (a, b) in enumerate(zip(self._cache.layers,
                                           cache_1.layers)):
            merged.update(torch.cat([a.keys, b.keys], dim=0),
                          torch.cat([a.values, b.values], dim=0), index)
        self._cache = merged
        row.pads = pads
        row.delta = delta
        self.rows.append(row)

    # ------------------------------------------------------------ decode
    def step(self) -> None:
        """One decode step for every active row."""
        import torch

        rows = self.rows
        count = len(rows)
        input_ids = torch.tensor([[row.ids[-1]] for row in rows],
                                 dtype=torch.long, device=self._device)
        mask = torch.zeros((count, self._length + 1),
                           dtype=torch.long, device=self._device)
        for index, row in enumerate(rows):
            mask[index, row.pads:] = 1
        positions = (mask.cumsum(-1) - 1).clamp(min=0)
        pos_last = positions[:, -1:]
        deltas = torch.tensor([[row.delta] for row in rows],
                              dtype=pos_last.dtype, device=self._device)
        position_ids = (pos_last.view(1, count, 1).expand(3, count, 1)
                        + deltas.view(1, count, 1))
        cache_position = torch.arange(self._length, self._length + 1,
                                      device=self._device)
        with torch.inference_mode():
            out = self._model(
                input_ids=input_ids, attention_mask=mask,
                position_ids=position_ids,
                past_key_values=self._cache,
                cache_position=cache_position, use_cache=True)
        assert out.past_key_values is not None
        self._cache = out.past_key_values
        self._length += 1
        nexts = out.logits[:, -1, :].argmax(-1).tolist()
        for index, row in enumerate(rows):
            row.ids.append(nexts[index])
            row.produced += 1

    def evict(self) -> List[_SessionRow]:
        """Remove the rows that stopped (their EOS, or the token budget
        spent) from the cache and the row list; returns them finished."""
        import torch

        done = {index for index, row in enumerate(self.rows)
                if row.ids[-1] == self._eos
                or row.produced >= self._budget}
        if not done:
            return []
        finished = [row for index, row in enumerate(self.rows)
                    if index in done]
        keep = [index for index in range(len(self.rows))
                if index not in done]
        if keep:
            if len(keep) < len(self.rows):
                self._cache.batch_select_indices(
                    torch.tensor(keep, device=self._device))
            self.rows = [self.rows[index] for index in keep]
        else:
            self._cache = None
            self.rows = []
            self._length = 0
        return finished

    # -------------------------------------------------------- transcripts
    def transcript(self, row: _SessionRow) -> OcrTranscript:
        """The finished row's transcript: its generated tokens up to the
        EOS, decoded; the spotting rows keep the element parse."""
        ids = row.ids[row.prompt_len:]
        trimmed: List[int] = []
        for token in ids:
            if token == self._eos:
                break
            trimmed.append(token)
        text = self._tokenizer.decode(trimmed, skip_special_tokens=True)
        elements: Optional[List[Dict[str, Any]]] = None
        if row.job.layout:
            text, elements = OcrBackend._parse_spotting(text, *row.size)
        count = len(trimmed)
        return OcrTranscript(
            text=text,
            finish_reason="length" if row.produced >= self._budget
            else "stop",
            usage=Usage(prompt_tokens=row.prompt_len,
                        completion_tokens=count,
                        total_tokens=row.prompt_len + count),
            elements=None if elements is None else [
                OcrElement.model_validate(e) for e in elements])


class OcrBackend(ModelBackend):
    """One OCR transcription model (kind ``ocr``) — see module
    docstring."""

    def __init__(self, spec: ModelBackendSpec,
                 default_idle_offload_s: float) -> None:
        super().__init__(spec, default_idle_offload_s)
        model_dir = spec.resolved_path()
        if model_dir is None or not Path(model_dir).is_dir():
            raise ValueError(
                f"{self.model_id}: the ocr kind requires an existing "
                f"model directory (got {spec.path!r})")
        self._model_dir = Path(model_dir)
        # Resolved at load time (device availability / dtype mapping).
        self._processor = None
        self._spotting_processor = None
        self._tokenizer = None
        self._model = None
        self._resolved_device = "cpu"
        self._resolved_dtype = spec.dtype
        self._loader = DirectWeightLoader(self.model_id)

    # ------------------------------------------------------------ lifecycle
    def _load(self) -> None:
        import torch
        from transformers import AutoProcessor

        device = self._resolve_device()
        self._resolved_device = device
        dtype_name = DTYPE_MAP.get(self.spec.dtype.lower(),
                                   "torch.bfloat16")
        dtype = getattr(torch, dtype_name.split(".", 1)[1])

        t0 = time.perf_counter()
        self._processor = AutoProcessor.from_pretrained(self._model_dir)
        self._tokenizer = self._processor.tokenizer
        # The spotting recipe's processor (README: max_pixels lifted to
        # 2048*28*28 so thin screenshot lines survive); the default
        # processor keeps serving the plain OCR path. A kwarg rejection
        # (older transformers) falls back to the default processor —
        # spotting still works, the boxes just quantize coarser.
        try:
            self._spotting_processor = AutoProcessor.from_pretrained(
                self._model_dir, max_pixels=1605632)
        except Exception as exc:  # noqa: BLE001 — capability, not failure
            logger.info(
                "local model host: %s — per-call max_pixels rejected "
                "(%s); spotting reuses the default processor",
                self.model_id, exc)
            self._spotting_processor = self._processor
        # The serving dtype goes into the loader (same reason as the jev
        # backend's _load; this model's config already says bfloat16),
        # and the route is the loader's: straight onto the GPU, the CPU
        # route as the fallback (DirectWeightLoader).
        model = self._loader.load(self._model_dir, device, dtype,
                                  self._load_model_class)
        model = model.to(dtype).to(device).eval()
        self._model = model
        self._resolved_dtype = dtype_name
        logger.info(
            "local model host: %s weights on %s (%s) via %s in %.1fs",
            self.model_id, device, dtype_name, self._loader.last_path,
            time.perf_counter() - t0)

    @staticmethod
    def _load_model_class(model_dir: Path, dtype, **loader_kwargs):
        """The OCR weights through ``AutoModelForImageTextToText`` —
        the serving ``dtype`` and the loader route's kwargs
        (``device_map`` on the straight-to-GPU route) go to the loader
        (see :meth:`_load` and ``.direct_loader``)."""
        from transformers import AutoModelForImageTextToText

        return AutoModelForImageTextToText.from_pretrained(
            model_dir, dtype=dtype, **loader_kwargs)

    def _unload(self) -> None:
        """Drop every reference to the weights — the next load() re-reads
        them from disk."""
        import gc

        self._model = None
        self._processor = None
        self._spotting_processor = None
        self._tokenizer = None
        gc.collect()

    def _warmup(self) -> None:
        """One minimal transcription forward — the served contract's
        exact path (templated image message + generate) on a generated
        blank image, run with the lock ALREADY held by
        ``ModelBackend.load`` (deliberately NOT :meth:`transcribe` —
        its ``run_locked`` re-acquires and self-deadlocks; the jev
        warm-up trap)."""
        from PIL import Image

        blank = Image.new("RGB", (64, 64), "white")
        self._transcribe_locked([blank], prompt="OCR:", temperature=0.0,
                                max_tokens=None)
        logger.info("local model host: %s warmed up (blank-image "
                    "transcription)", self.model_id)

    # --------------------------------------------------------------- inference
    def _sampling_kwargs(self, temperature: Optional[float],
                         ) -> Dict[str, Any]:
        """greedy on temperature 0/None (the OCR default — the model
        card serves it at temp 0); explicit sampling otherwise
        (transformers rejects sampling args alongside do_sample=False)."""
        kwargs: Dict[str, Any] = {}
        if temperature is not None and temperature > 0.0:
            kwargs.update(do_sample=True, temperature=float(temperature))
        else:
            kwargs.update(do_sample=False)
        return kwargs

    def _build_inputs(self, image: Any, prompt: str,
                      processor: Any = None) -> Dict[str, Any]:
        """One image + prompt → the model's device-resident input dict
        (the processor's chat template expands the image into the
        ``<|IMAGE_*|>`` token slots). ``processor`` overrides the
        default (the spotting path passes its max_pixels-lifted one).
        Lock held by caller."""
        processor = processor or self._processor
        assert processor is not None and self._model is not None
        messages = [{"role": "user", "content": [
            {"type": "image", "image": image},
            {"type": "text", "text": prompt},
        ]}]
        inputs = processor.apply_chat_template(
            messages, add_generation_prompt=True, tokenize=True,
            return_dict=True, return_tensors="pt")
        return {k: v.to(self._resolved_device) for k, v in inputs.items()}

    def transcribe(self, images: List[Any], *, prompt: str,
                   temperature: Optional[float] = 0.0,
                   max_tokens: Optional[int] = None,
                   layout: bool = False,
                   ) -> List[Tuple[str, str, Dict[str, int],
                                   Optional[List[Dict[str, Any]]]]]:
        """OCR contract: images in (PIL images or raw bytes of one of
        the supported raster formats), per-image transcription out —
        ``(text, finish_reason, usage, elements)`` per image, submission
        order preserved. The whole batch runs under ONE lock acquisition
        (each image is its own forward; a multi-image request keeps
        the GPU for its span). ``layout`` (the request's spotting mode)
        reads per-line boxes: ``elements`` carries
        ``{"bbox": (x1, y1, x2, y2), "text": str}`` dicts in ORIGINAL
        pixel space (reading order), ``None`` when the model's output
        carried no spotting coordinates — the ``text`` member stays the
        plain transcription either way."""
        return self.run_locked(lambda: self._transcribe_locked(
            images, prompt=prompt, temperature=temperature,
            max_tokens=max_tokens, layout=layout))

    def _transcribe_locked(self, images: List[Any], *, prompt: str,
                           temperature: Optional[float],
                           max_tokens: Optional[int],
                           layout: bool = False,
                           ) -> List[Tuple[str, str, Dict[str, int],
                                           Optional[List[Dict[str, Any]]]]]:
        import torch
        from PIL import Image

        assert self._processor is not None and self._model is not None
        budget = max_tokens or self.spec.max_new_tokens
        results: List[Tuple[str, str, Dict[str, int],
                            Optional[List[Dict[str, Any]]]]] = []
        for image in images:
            if isinstance(image, (bytes, bytearray)):
                image = Image.open(BytesIO(bytes(image)))
            orig_w, orig_h = image.size
            if layout:
                image = self._spotting_prepare(image)
            inputs = self._build_inputs(
                image, prompt,
                processor=self._spotting_processor if layout else None)
            input_len = int(inputs["input_ids"].shape[-1])
            kwargs: Dict[str, Any] = {
                "max_new_tokens": budget,
                "use_cache": True,  # the published generation_config
                # ships use_cache: false — serving keeps the KV cache.
            }
            kwargs.update(self._sampling_kwargs(temperature))
            with torch.inference_mode():
                out = self._model.generate(**inputs, **kwargs)
            new_ids = out[0][input_len:]
            text = self._tokenizer.decode(
                new_ids, skip_special_tokens=True)
            elements: Optional[List[Dict[str, Any]]] = None
            if layout:
                text, elements = self._parse_spotting(
                    text, orig_w, orig_h)
            finish = ("length" if int(new_ids.shape[-1]) >= budget
                      else "stop")
            usage = {
                "prompt_tokens": input_len,
                "completion_tokens": int(new_ids.shape[-1]),
                "total_tokens": input_len + int(new_ids.shape[-1]),
            }
            results.append((text, finish, usage, elements))
        self.touch()
        return results

    # --------------------------------------------- scheduler entry points
    def transcribe_locked(self, jobs: Sequence[OcrImageJob]
                          ) -> List[OcrTranscript]:
        """The request scheduler's lock-held entry — one job per image.
        A single job runs the one-by-one path (:meth:`_transcribe_locked`)
        exactly; several run as ONE batch (:meth:`_transcribe_many_locked`
        — every job of a batch carries the same prompt / layout /
        sampling / budget, the lane's batch key). Lock held by caller."""
        if len(jobs) == 1:
            job = jobs[0]
            text, finish, usage, elements = self._transcribe_locked(
                [job.data], prompt=job.prompt, temperature=job.temperature,
                max_tokens=job.max_tokens, layout=job.layout)[0]
            return [OcrTranscript(
                text=text, finish_reason=finish, usage=Usage(**usage),
                elements=None if elements is None else [
                    OcrElement.model_validate(e) for e in elements])]
        return self._transcribe_many_locked(jobs)

    def _transcribe_many_locked(self, jobs: Sequence[OcrImageJob]
                                ) -> List[OcrTranscript]:
        """Several images as ONE batch: every image its own conversation
        row, LEFT-padded through the processor's batched template call,
        ONE ``generate`` for the batch — a row stops at its own EOS while
        the others keep decoding. Per-row accounting is the row's own:
        its true prompt length (the padding excluded) and the tokens it
        generated before its EOS (the batch's trailing pads stripped).
        Greedy transcripts matched the one-by-one path on every row of
        the 2026-11-30 probe; a sampled read samples per row as it would
        alone. Lock held by caller."""
        import torch
        from PIL import Image

        assert self._processor is not None and self._model is not None
        layout = jobs[0].layout
        processor = self._spotting_processor if layout else self._processor
        tokenizer = processor.tokenizer
        conversations: List[List[Dict[str, Any]]] = []
        sizes: List[Tuple[int, int]] = []
        for job in jobs:
            image = Image.open(BytesIO(job.data))
            sizes.append(image.size)
            if layout:
                image = self._spotting_prepare(image)
            conversations.append([{"role": "user", "content": [
                {"type": "image", "image": image},
                {"type": "text", "text": job.prompt},
            ]}])
        side = tokenizer.padding_side
        tokenizer.padding_side = "left"
        try:
            inputs = processor.apply_chat_template(
                conversations, add_generation_prompt=True, tokenize=True,
                return_dict=True, return_tensors="pt",
                processor_kwargs={"padding": True})
        finally:
            tokenizer.padding_side = side
        inputs = {k: v.to(self._resolved_device) for k, v in inputs.items()}
        padded_len = int(inputs["input_ids"].shape[-1])
        prompt_lengths = inputs["attention_mask"].sum(-1).tolist()
        budget = jobs[0].max_tokens or self.spec.max_new_tokens
        pad_id = (tokenizer.pad_token_id
                  if tokenizer.pad_token_id is not None else 0)
        kwargs: Dict[str, Any] = {
            "max_new_tokens": budget,
            "use_cache": True,  # the published generation_config
            # ships use_cache: false — serving keeps the KV cache.
            "pad_token_id": pad_id,
        }
        kwargs.update(self._sampling_kwargs(jobs[0].temperature))
        with torch.inference_mode():
            out = self._model.generate(**inputs, **kwargs)
        results: List[OcrTranscript] = []
        for job, size, row, prompt_length in zip(
                jobs, sizes, out, prompt_lengths):
            new_ids = row[padded_len:]
            pads = (new_ids == pad_id).nonzero()
            if pads.numel():
                new_ids = new_ids[:int(pads[0])]
            text = tokenizer.decode(new_ids, skip_special_tokens=True)
            elements: Optional[List[Dict[str, Any]]] = None
            if job.layout:
                text, elements = self._parse_spotting(text, *size)
            count = int(new_ids.shape[-1])
            results.append(OcrTranscript(
                text=text,
                finish_reason="length" if count >= budget else "stop",
                usage=Usage(
                    prompt_tokens=int(prompt_length),
                    completion_tokens=count,
                    total_tokens=int(prompt_length) + count),
                elements=None if elements is None else [
                    OcrElement.model_validate(e) for e in elements]))
        return results

    # ----------------------------------------------------- continuous session
    def transcribe_continuous_locked(self, jobs: Sequence[OcrImageJob],
                                     *, admit: Callable[[int],
                                                       Sequence[OcrImageJob]],
                                     finish: Callable[[OcrImageJob,
                                                       OcrTranscript],
                                                      None],
                                     lane_cap: int,
                                     admit_window_s: float) -> None:
        """The request scheduler's CONTINUOUS entry — the batch is not
        frozen while it runs: every job of ``jobs`` becomes a decoding
        row of one shared KV cache; between decode steps ``admit(limit)``
        may hand over more jobs (the scheduler's waiting items of this
        batch key), and the moment a row stops ``finish(job, transcript)``
        fires — its requester is answered then, not when the session
        ends. Greedy reads only: a sampled batch key falls back to the
        static batch (the session's token choice is argmax), everything
        else runs greedy. Rows ALWAYS decode to their own end —
        ``admit_window_s`` bounds how long new arrivals may keep joining,
        never a running row. Lock held by caller."""
        from PIL import Image

        assert self._processor is not None and self._model is not None
        if self._sampling_kwargs(jobs[0].temperature).get("do_sample"):
            reads = self.transcribe_locked(jobs)
            for job, read in zip(jobs, reads):
                finish(job, read)
            logger.info(
                "local model host: %s — a sampled ocr key served as a "
                "static batch (continuous sessions decode greedily)",
                self.model_id)
            return
        tokenizer = self._tokenizer
        assert tokenizer is not None
        budget = jobs[0].max_tokens or self.spec.max_new_tokens
        session = _ContinuousSession(
            self._model, self._resolved_device, tokenizer,
            budget=budget,
            eos=(tokenizer.eos_token_id
                 if tokenizer.eos_token_id is not None else -1),
            pad_id=(tokenizer.pad_token_id
                    if tokenizer.pad_token_id is not None else 0))

        def launch(job: OcrImageJob) -> None:
            image = Image.open(BytesIO(job.data))
            size = image.size
            if job.layout:
                image = self._spotting_prepare(image)
            session.prefill(job, image, size,
                            self._spotting_processor if job.layout
                            else self._processor)

        for job in jobs:
            launch(job)
        deadline = time.monotonic() + float(admit_window_s)
        while True:
            for row in session.evict():
                finish(row.job, session.transcript(row))
            if not session.rows:
                more = admit(lane_cap)
                if not more:
                    break
                for job in more:
                    launch(job)
                continue
            if time.monotonic() < deadline and len(session.rows) < lane_cap:
                for job in admit(lane_cap - len(session.rows)):
                    launch(job)
            session.step()
        self.touch()

    # ----------------------------------------------------- spotting parse
    @staticmethod
    def _spotting_prepare(image: Any) -> Any:
        """The README's spotting recipe: a small screenshot upscales 2x
        (LANCZOS) so thin lines survive the model's quantized read. The
        coordinate map back needs NO scale factor — the ``<|LOC_n|>``
        values are normalized to the input image's extent, and the
        upscale is aspect-preserving, so LOC/1000 × ORIGINAL dimension
        lands on the original pixel either way."""
        from PIL import Image

        width, height = image.size
        if width < 1500 and height < 1500:
            return image.resize((width * 2, height * 2),
                                Image.Resampling.LANCZOS)
        return image

    @staticmethod
    def _parse_spotting(text: str, orig_w: int, orig_h: int
                        ) -> Tuple[str, Optional[List[Dict[str, Any]]]]:
        """The spotting decode → (plain text, elements). The output is
        per-line text followed by EIGHT ``<|LOC_n|>`` tokens (the quad
        corners TL→TR→BR→BL, each axis 0–1000); the tokenizer's
        ``skip_special_tokens`` decode already stripped the
        ``<|LOC_BEGIN|>/<|LOC_SEP|>/<|LOC_END|>`` wrappers, leaving the
        bare value tokens. Quads reduce to axis-aligned boxes in
        original-pixel space. No location tokens at all → the read was
        not a spotting one: ``(text, None)`` — the caller's plain path."""
        runs = list(OCR_LOC_RUN_RE.finditer(text))
        if not runs:
            return text, None
        elements: List[Dict[str, Any]] = []
        cursor = 0
        for run in runs:
            line = text[cursor:run.start()].strip()
            cursor = run.end()
            if not line:
                continue
            values = [int(v) for v in OCR_LOC_TOKEN_RE.findall(run.group(0))]
            xs = [values[i] for i in (0, 2, 4, 6)]
            ys = [values[i] for i in (1, 3, 5, 7)]
            x1 = max(0, min(int(round(min(xs) / 1000 * orig_w)), orig_w))
            y1 = max(0, min(int(round(min(ys) / 1000 * orig_h)), orig_h))
            x2 = max(0, min(int(round(max(xs) / 1000 * orig_w)), orig_w))
            y2 = max(0, min(int(round(max(ys) / 1000 * orig_h)), orig_h))
            if x2 <= x1 or y2 <= y1:
                continue
            elements.append({"bbox": (x1, y1, x2, y2), "text": line})
        elements.sort(key=lambda e: (e["bbox"][1], e["bbox"][0]))
        # The layout path's plain member is the CLEAN reading-order
        # transcription — no <|LOC_n|> literals — so search / the
        # caller's plain fallback get usable text either way.
        clean = "\n".join(str(e["text"]) for e in elements)
        return clean, elements

    # --------------------------------------------------------------- status
    def _status_detail(self) -> dict:
        detail = super()._status_detail()
        detail.update({
            "path": str(self._model_dir),
            "resolved_device": self._resolved_device,
            "resolved_dtype": self._resolved_dtype,
            "load_path": self._loader.last_path,
            "loaded": self._model is not None,
        })
        return detail
