"""server_cluster.llm.backends.jev — a Jev decision model
(kind ``jev``) served through HF transformers.

Jev models (TypeSafe's "System One" paradigm; OneJev is the OmniJev
open family fine-tuned from Qwen3.5) answer TYPED QUESTIONS about a
state with calibrated probabilities — the ``/v1/systemone`` API — the
counterpart of generative System-Two LLMs. This backend serves BOTH:

* the native System One contract (:meth:`systemone`) — one forward of
  the decision prompt, the last-position logits restricted to each
  answer's token set, softmax → calibrated probabilities:
  ``noul`` → P(yes) over the yes/no tokens; ``choice`` → one
  probability per option (A/B/C/...); ``score`` → the expected level
  over the ordered level tokens. Media (images) ride the SAME
  per-question forward when the weights carry an image processor
  (``AutoProcessor`` — the model is multimodal): the request's images
  become content parts at the ``<image:N>`` placeholder positions of
  the state text, and the probability read is unchanged on top of the
  vision-conditioned logits. A tokenizer-only weights dir keeps the
  text-only serving (``vision_ready`` False → the router 400s media).
* the generic OpenAI chat surface (:meth:`chat` / :meth:`chat_stream`)
  — a Jev model is still a Qwen text model, and the standard
  completion API stays useful for prose asks; the decision endpoint is
  the primary contract.

Prompt note: the fine-tune's exact decision slot format
(``onejev-slot-v2``) lives in the flide serving package; until it is
ported the prompt states the task, the typed questions and the lettered
options and demands a bare letter answer — the probability read (first
generated position over the answer tokens) follows the published
"calibrated probability in a single forward pass" behavior.

load/dtype/CUDA-fallback/streaming machinery (unchanged from this
file's ``chat_transformers.py`` predecessor): ``AutoTokenizer`` +
``AutoModelForImageTextToText`` first, ``AutoModelForCausalLM``
fallback; bf16 on CUDA (the repo's studied default) with a CUDA→CPU
fallback; the weights load STRAIGHT onto the GPU (``device_map``, see
``.direct_loader``) with the disk → CPU RAM → GPU route as the
fallback, and an idle model leaves VRAM and RAM outright after
``idle_offload_s`` (offload to disk — there is no RAM tier);
``apply_chat_template`` → ``model.generate`` under the model lock
(greedy at ``temperature == 0``, the model's generation_config defaults
when sampling is omitted); ``stop`` strings via ``StopStringCriteria``;
``TextIteratorStreamer`` in a worker thread with the lock held for the
whole stream. Requires transformers new enough for the model's
``model_type`` (the OneJev weights need >= 5.x; a too-old install
surfaces as this backend's error state with an actionable message,
never taking the host down).
"""
from __future__ import annotations

import logging
import math
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

from ..config import ModelBackendSpec
from ..data_definitions.batching_api import (SystemOneQuestionJob,
                                             SystemOneRead)
from .base import DTYPE_MAP, ModelBackend
from .direct_loader import DirectWeightLoader

logger = logging.getLogger(__name__)

# Worker-thread staleness bound for the streamer queue: a hung generate
# would otherwise block a reader forever; the bound only frees a wedged
# stream — real generation of this size always beats it comfortably.
_STREAM_TIMEOUT_S = 600.0

# The System One answer vocabularies: noul reads yes/no, choice/score
# read lettered options.
_NOUL_LABELS = ("yes", "no")
_CHOICE_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"

# The allocator's UNUSED cache (reserved - allocated) a single-path read
# may leave on the device before it hands the blocks back to the driver —
# see ``JevBackend._logits_after_prompt``.
_UNUSED_CACHE_RELEASE_BYTES = 2 * 1024 ** 3


class StreamDone(Dict[str, Any]):
    """The terminal stream event: finish_reason + usage."""


def _softmax(values: Sequence[float]) -> List[float]:
    """Numerically stable softmax — the probability read's core."""
    top = max(values)
    exps = [math.exp(v - top) for v in values]
    total = sum(exps)
    return [e / total for e in exps]


def _label_token_candidates(tokenizer: Any, label: str) -> List[int]:
    """The candidate FIRST token ids of one answer label (with and
    without a leading space — tokenizers differ on word-initial
    encoding; the max logit across candidates wins). Candidates whose
    first token is whitespace-only are dropped unless they are all
    there is: a leading-space encoding of a CJK label starts with a
    bare space token, and that SHARED candidate would correlate every
    label's read through one logit (the 2026-11-11 self-test: all CJK
    options forced to a uniform distribution)."""
    ids: List[int] = []
    for text in (label, f" {label}"):
        try:
            enc = tokenizer.encode(text, add_special_tokens=False)
        except Exception:  # noqa: BLE001 — exotic vocabs
            enc = []
        if enc:
            ids.append(enc[0])
    meaningful = [tid for tid in set(ids)
                  if tokenizer.decode([tid]).strip()]
    return sorted(meaningful or set(ids))


def _label_scores(logits_row: Sequence[float],
                  candidates_per_label: Sequence[Sequence[int]]) -> List[float]:
    """Per-label score = the max logit across the label's candidate
    first tokens (pure — unit-probed without a model)."""
    scores: List[float] = []
    for candidates in candidates_per_label:
        scores.append(max(logits_row[tid] for tid in candidates))
    return scores


class JevBackend(ModelBackend):
    """One Jev decision model (kind ``jev``) — see module docstring."""

    def __init__(self, spec: ModelBackendSpec,
                 default_idle_offload_s: float) -> None:
        super().__init__(spec, default_idle_offload_s)
        model_dir = spec.resolved_path()
        if model_dir is None or not Path(model_dir).is_dir():
            raise ValueError(
                f"{self.model_id}: the jev kind requires an existing "
                f"model directory (got {spec.path!r})")
        self._model_dir = Path(model_dir)
        # Resolved at load time (device availability / dtype mapping).
        self._tokenizer = None
        self._processor = None  # image processor — vision reads only
        self._model = None
        self._resolved_device = "cpu"
        self._resolved_dtype = spec.dtype
        self._loader = DirectWeightLoader(self.model_id)

    # ------------------------------------------------------------ lifecycle
    def _load(self) -> None:
        import torch
        from transformers import AutoTokenizer

        device = self._resolve_device()
        self._resolved_device = device
        dtype_name = DTYPE_MAP.get(self.spec.dtype.lower(), "torch.bfloat16")
        dtype = getattr(torch, dtype_name.split(".", 1)[1])

        t0 = time.perf_counter()
        self._tokenizer = AutoTokenizer.from_pretrained(self._model_dir)
        self._processor = self._load_image_processor()
        # The serving dtype goes INTO the loader on purpose. Left
        # unspecified the loader resolves "auto" — the model config's
        # dtype first, the weights' second — and OneJev's config says
        # float32 although its weights are bf16: every weight was
        # upcast to fp32 (16.9 GiB for the 8.5 GiB model — the cold
        # load's 21-27 GiB RSS peak, profiled 2026-11-27) only for the
        # cast on the next line to undo it. bf16 -> fp32 -> bf16 is
        # exact, so the weights are unchanged either way.
        # The route is the loader's: straight onto the GPU, the CPU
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

    def _load_model_class(self, model_dir: Path, dtype, **loader_kwargs):
        """``AutoModelForImageTextToText`` first (conditional-generation
        multimodal architectures), then ``AutoModelForCausalLM`` — with
        an actionable error when the installed transformers knows neither
        (the config's ``model_type`` is named in the message). The
        serving ``dtype`` and the loader route's kwargs (``device_map``
        on the straight-to-GPU route) go to the loader — see
        :meth:`_load` and :mod:`.direct_loader`."""
        import json

        from transformers import AutoModelForCausalLM

        try:
            from transformers import AutoModelForImageTextToText

            return AutoModelForImageTextToText.from_pretrained(
                model_dir, dtype=dtype, **loader_kwargs)
        except Exception as exc:  # noqa: BLE001 — try the causal-lm mapping
            logger.info(
                "local model host: %s — AutoModelForImageTextToText "
                "unusable (%s); trying AutoModelForCausalLM",
                self.model_id, exc)
        try:
            return AutoModelForCausalLM.from_pretrained(
                model_dir, dtype=dtype, **loader_kwargs)
        except Exception as exc:  # noqa: BLE001
            model_type = "unknown"
            try:
                cfg = json.loads(
                    (model_dir / "config.json").read_text(
                        encoding="utf-8"))
                model_type = str(cfg.get("model_type", "unknown"))
            except Exception:  # noqa: BLE001 — the original error matters more
                pass
            raise RuntimeError(
                f"{self.model_id}: the installed transformers cannot load "
                f"model_type={model_type!r} from {model_dir} ({exc!r})"
                " — upgrade transformers or disable this model in "
                "host_config.json") from exc

    def _load_image_processor(self):
        """The weights' image processor when present — ``None`` (and a
        logged note) on a tokenizer-only weights dir, which keeps the
        serving text-only: media requests are rejected by the router
        (``vision_ready`` False) instead of failing at forward time.
        A processor_config.json that FAILS to load is loud (ERROR) —
        the weights are expected to be vision-capable, and the silent
        downgrade otherwise hides real breakage (the 2026-11-21 host
        restart served ~300 text-only 400s before anyone noticed)."""
        try:
            from transformers import AutoProcessor

            processor = AutoProcessor.from_pretrained(self._model_dir)
        except Exception as exc:  # noqa: BLE001 — absence is a mode, not a failure
            if (self._model_dir / "processor_config.json").is_file():
                logger.error(
                    "local model host: %s — processor_config.json "
                    "PRESENT but AutoProcessor failed (%s); media "
                    "reads are rejected as text-only until a reload — "
                    "reload the model",
                    self.model_id, exc)
            else:
                logger.info(
                    "local model host: %s — no image processor in the "
                    "weights (%s); media reads are rejected as "
                    "text-only", self.model_id, exc)
            return None
        if not hasattr(processor, "image_processor"):
            logger.info(
                "local model host: %s — the loaded processor carries "
                "no image processor; media reads are rejected as "
                "text-only", self.model_id)
            return None
        return processor

    @property
    def vision_ready(self) -> bool:
        """True when media (image) reads can be served — the weights
        loaded an image processor. The router checks this BEFORE
        dispatch and 400s media against a text-only backend."""
        return self._processor is not None

    def _unload(self) -> None:
        """Drop every reference to the weights — the next load() re-reads
        them from disk."""
        import gc

        self._model = None
        self._tokenizer = None
        self._processor = None
        gc.collect()

    def _warmup(self) -> None:
        """One minimal System One forward — the served contract's exact
        path (templated prompt + last-position logits), run with the
        lock ALREADY held by ``ModelBackend.load``. Deliberately NOT
        ``chat_stream``: it acquires the lock, and ``_warmup`` runs
        inside load()'s locked section — the re-acquire self-deadlocked
        every warm-up (latent while the weights could not load at all;
        exposed by the transformers 5.x upgrade)."""
        self._logits_after_prompt(
            [{"role": "user", "content": "ping"}])[0]
        logger.info("local model host: %s warmed up (systemone forward)",
                    self.model_id)

    # ------------------------------------------------------------ generation
    def _messages_dicts(self, messages) -> List[Dict[str, str]]:
        """The chat route's typed messages AND the systemone path's
        plain dicts (``_decision_prompt`` builds dicts — the wire shape
        apply_chat_template takes) both land here."""
        return [
            m if isinstance(m, dict) else
            {"role": m.role, "content": m.content}
            for m in messages
        ]

    def _sampling_kwargs(
        self, temperature: Optional[float], top_p: Optional[float],
    ) -> Dict[str, Any]:
        """greedy on temperature==0; the model's generation_config
        defaults when the request omits sampling; explicit sampling
        otherwise (transformers rejects sampling args alongside
        do_sample=False)."""
        import torch

        kwargs: Dict[str, Any] = {}
        if temperature is not None and temperature > 0.0:
            kwargs.update(
                do_sample=True, temperature=float(temperature),
                top_p=float(top_p) if top_p is not None else 1.0)
        elif temperature == 0.0:
            kwargs.update(do_sample=False)
        if kwargs.get("do_sample"):
            kwargs["pad_token_id"] = (
                self._tokenizer.pad_token_id
                or self._tokenizer.eos_token_id)
        return kwargs

    def _stop_criteria(self, stop: Optional[List[str]]):
        if not stop:
            return None
        from transformers import StopStringCriteria

        return StopStringCriteria(tokenizer=self._tokenizer,
                                  stop_strings=list(stop))

    @staticmethod
    def _trim_at_stop(text: str, stop: Optional[List[str]]) -> str:
        if not stop:
            return text
        cut = min((text.find(s) for s in stop if text.find(s) >= 0),
                  default=-1)
        return text[:cut] if cut >= 0 else text

    def _fill_images(self, messages, images: List[Any]
                     ) -> List[Dict[str, Any]]:
        """The decision prompt's ``{"type": "image"}`` parts filled with
        the PIL images in part order (the order ``_decision_prompt``
        returned). Lock not needed — pure."""
        pending = list(images)
        filled: List[Dict[str, Any]] = []
        for message in self._messages_dicts(messages):
            content = message.get("content")
            if not isinstance(content, list):
                filled.append(message)
                continue
            parts: List[Dict[str, Any]] = []
            for part in content:
                if isinstance(part, dict) and \
                        part.get("type") == "image" and pending:
                    parts.append({"type": "image",
                                  "image": pending.pop(0)})
                else:
                    parts.append(part)
            filled.append({**message, "content": parts})
        if pending:
            raise ValueError(
                f"{len(pending)} image(s) without an ``<image:N>`` "
                "slot in the decision prompt")
        return filled

    def _prepare_inputs(self, messages, images: Optional[List[Any]] = None):
        """The templated prompt → the device-resident input dict. Text
        reads template via the tokenizer as before; image reads fill the
        ``{"type": "image"}`` content parts with the PIL images (in
        the part order the decision prompt returned) and template
        through the processor — the same call shape the OCR backend
        proves out (the processor expands the parts into the model's
        image-token slots and adds ``pixel_values``)."""
        import torch

        assert self._tokenizer is not None and self._model is not None
        if images and self._processor is not None:
            filled = self._fill_images(messages, images)
            prompt = self._processor.apply_chat_template(
                filled, tokenize=True, add_generation_prompt=True,
                return_dict=True, return_tensors="pt")
        else:
            prompt = self._tokenizer.apply_chat_template(
                self._messages_dicts(messages),
                tokenize=True, add_generation_prompt=True, return_dict=True,
                return_tensors="pt")
        prompt = {k: v.to(self._resolved_device)
                  for k, v in prompt.items()}
        input_len = int(prompt["input_ids"].shape[-1])
        return prompt, input_len

    def _finish_and_usage(self, new_token_count: int, max_tokens: int,
                          text: str, input_len: int) -> Tuple[str, Dict]:
        finish = "length" if new_token_count >= max_tokens else "stop"
        usage = {
            "prompt_tokens": input_len,
            "completion_tokens": new_token_count,
            "total_tokens": input_len + new_token_count,
        }
        return finish, usage

    def chat(self, messages, *, temperature: Optional[float] = None,
             top_p: Optional[float] = None, max_tokens: Optional[int] = None,
             stop: Optional[List[str]] = None
             ) -> Tuple[str, str, Dict[str, int]]:
        """One full generation -> (text, finish_reason, usage dict)."""
        budget = max_tokens or self.spec.max_new_tokens

        def run() -> Tuple[str, str, Dict[str, int]]:
            import torch

            prompt, input_len = self._prepare_inputs(messages)
            kwargs: Dict[str, Any] = {"max_new_tokens": budget}
            kwargs.update(self._sampling_kwargs(temperature, top_p))
            criteria = self._stop_criteria(stop)
            if criteria is not None:
                kwargs["stopping_criteria"] = [criteria]
            with torch.inference_mode():
                out = self._model.generate(**prompt, **kwargs)
            new_ids = out[0][input_len:]
            text = self._tokenizer.decode(
                new_ids, skip_special_tokens=True)
            text = self._trim_at_stop(text, stop)
            finish, usage = self._finish_and_usage(
                int(new_ids.shape[-1]), budget, text, input_len)
            return text, finish, usage

        return self.run_locked(run)

    def chat_stream(self, messages, *, temperature: Optional[float] = None,
                    top_p: Optional[float] = None,
                    max_tokens: Optional[int] = None,
                    stop: Optional[List[str]] = None
                    ) -> Iterator[Dict[str, Any]]:
        """Generation as an event stream: ``{"type": "delta", "text"}``
        frames, then one ``StreamDone(finish_reason=..., usage=...)``.
        The model lock is held from the first frame to exhaustion — the
        route must consume the iterator fully (it does; client
        disconnects close the generator, releasing the lock). The
        generation runs in a worker thread; the streamed text is the
        tokenizer's incremental decode (a `stop` string mid-stream is
        NOT trimmed — only the non-stream path trims)."""
        from transformers import TextIteratorStreamer

        budget = max_tokens or self.spec.max_new_tokens
        lock = self.lock
        lock.acquire()
        try:
            self.ensure_loaded()
            import torch

            prompt, input_len = self._prepare_inputs(messages)
            streamer = TextIteratorStreamer(
                self._tokenizer, skip_prompt=True,
                skip_special_tokens=True, timeout=_STREAM_TIMEOUT_S)
            kwargs: Dict[str, Any] = {
                "max_new_tokens": budget, "streamer": streamer}
            kwargs.update(self._sampling_kwargs(temperature, top_p))
            criteria = self._stop_criteria(stop)
            if criteria is not None:
                kwargs["stopping_criteria"] = [criteria]

            result: Dict[str, Any] = {}

            def generate() -> None:
                # The worker owns exact accounting: the generate() output
                # row length gives the true new-token count for usage and
                # the finish_reason; end() here (beside generate's own)
                # guarantees the reader unblocks even on a generate error.
                try:
                    with torch.inference_mode():
                        out = self._model.generate(**prompt, **kwargs)
                    result["new_tokens"] = (
                        int(out[0].shape[-1]) - input_len)
                except BaseException as exc:  # noqa: BLE001 — surfaced below
                    result["error"] = repr(exc)
                finally:
                    streamer.end()

            worker = threading.Thread(
                target=generate, name=f"lmh-gen-{self.model_id}",
                daemon=True)
            worker.start()
            try:
                for delta in streamer:
                    if delta:
                        yield {"type": "delta", "text": delta}
            finally:
                worker.join(timeout=_STREAM_TIMEOUT_S)
            if "error" in result:
                raise RuntimeError(
                    f"{self.model_id}: generation failed ({result['error']})")
            finish, usage = self._finish_and_usage(
                int(result.get("new_tokens", 0)), budget, "", input_len)
            self.touch()
            yield StreamDone(finish_reason=finish, usage=usage)
        finally:
            lock.release()

    # --------------------------------------------------- system one (jev)
    @staticmethod
    def _decision_prompt(state: Optional[Dict[str, Any]],
                         questions: Dict[str, Any],
                         media_count: int = 0
                         ) -> Tuple[List[Dict[str, Any]], List[int]]:
        """The System One request → (one lettered-answer user message,
        the image order). See the module docstring's slot-format
        caveat. With media, the state text's ``<image:N>`` placeholders
        become ``{"type": "image"}`` parts at their positions — the
        part order IS the returned image order (the caller's images
        list must follow it); media no placeholder references ride as
        parts after the text. Out-of-range indexes clamp to the last
        media entry. Pure — the unit probe asserts its shape without a
        model."""
        import json as _json
        import re as _re

        lines: List[str] = [
            "You are answering typed decision questions. For each "
            "question reply with ONLY the letter of the answer "
            "(or YES / NO). No explanations."]
        if state:
            lines.append("\n# State\n" + _json.dumps(
                state, ensure_ascii=False, default=str))
        for key, q in questions.items():
            lines.append(f"\n# Question {key} ({q.type}): {q.instructions}")
            if q.type == "noul":
                lines.append("Answer YES or NO.")
                continue
            if q.type == "choice":
                pairs = list((q.criteria or {}).items())
                lines.append("\n".join(
                    f"{_CHOICE_LETTERS[i]}. {desc}"
                    for i, (_label, desc) in enumerate(pairs)))
            elif q.type == "score":
                lines.append("Levels, first to last:")
                lines.append("\n".join(
                    f"{_CHOICE_LETTERS[i]}. {level}"
                    for i, level in enumerate(q.criteria or [])))
        text = "\n".join(lines)
        if not media_count:
            return [{"role": "user", "content": text}], []
        parts: List[Dict[str, Any]] = []
        image_order: List[int] = []
        referenced: set = set()
        cursor = 0
        for match in _re.finditer(r"<image:(\d+)>", text):
            head = text[cursor:match.start()]
            if head:
                parts.append({"type": "text", "text": head})
            index = min(int(match.group(1)), media_count - 1)
            parts.append({"type": "image"})
            image_order.append(index)
            referenced.add(index)
            cursor = match.end()
        tail = text[cursor:]
        if tail:
            parts.append({"type": "text", "text": tail})
        for index in range(media_count):
            if index not in referenced:
                parts.append({"type": "image"})
                image_order.append(index)
        return [{"role": "user", "content": parts}], image_order

    def _logits_after_prompt(self, messages: List[Dict[str, Any]],
                             images: Optional[List[Any]] = None
                             ) -> Tuple[List[float], int]:
        """ONE forward of the templated prompt → (the last-position
        logits, the prompt's token count — the usage block's input for
        that read). ``images`` ride the same forward (vision-conditioned
        read). Lock held by caller.

        The lm_head runs over EVERY position — the full-sequence logits
        — because that keeps the read bit-identical to the pre-scheduler
        path. ``logits_to_keep=1`` (the batched path's form) does not:
        the last-position row moved by one bf16 ulp on some vocabulary
        entries of every probed prompt (2026-12-14, private copy, real
        digestion prompts and screenshots: max |Δlogit| 1.6e-02; the
        yes/no and letter entries happened to be equal, and text reads
        were no faster). Those logits are the read's price in device
        memory — 248,320 vocabulary entries per prompt token: 0.3 GiB
        for a 700-token digestion prompt, 2.3 GiB for a 5,000-token
        media read, more for a long article — and the allocator keeps
        every freed block while the model stays busy. The host sat on
        32 GB after the 2026-12-14 image stage and on 27.6 GB ten
        minutes into a digestion stage with only jev and OCR loaded,
        under every other pipeline's 8 GiB pre-check. So a read that
        leaves more than ``_UNUSED_CACHE_RELEASE_BYTES`` unused hands
        the cache back — 18-31 ms, no measurable re-warm on the next
        forward."""
        import torch

        prompt, input_len = self._prepare_inputs(messages, images)
        with torch.inference_mode():
            out = self._model(**prompt)
        row = out.logits[0, -1, :].tolist()
        del out, prompt
        if self._resolved_device.startswith("cuda") and (
                torch.cuda.memory_reserved() - torch.cuda.memory_allocated()
                >= _UNUSED_CACHE_RELEASE_BYTES):
            torch.cuda.empty_cache()
        return row, int(input_len)

    def systemone(self, state: Optional[Dict[str, Any]],
                  media: Optional[List[Dict[str, Any]]],
                  questions: Dict[str, Any]
                  ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, int]]:
        """The System One contract: typed questions in, calibrated
        answers out — ``noul`` → ``{noul: p_yes}``, ``choice`` →
        ``{probabilities: {option: p}}``, ``score`` →
        ``{score: expected_level}``. ``media`` — (raw bytes, sniffed
        mime) pairs, decoded by the router — is conditioned on when the
        weights carry an image processor; a text-only load raises
        ``ValueError`` (the router maps capability gaps to the 400
        before dispatch). Everything runs under the model lock in ONE
        forward pass per question — the images ride EVERY question's
        forward (each answer's read is its own instructions conditioned
        on the same media). Returns ``(answers, usage)`` — the
        usage dict is real tokenizer counts (the templated decision
        prompt of each question's forward; one answer-token read per
        question) for the response's usage block."""
        images = self._decode_media(media)
        return self.run_locked(lambda: self._systemone_locked(
            state, questions, images))

    def _decode_media(self, media: Optional[List[Dict[str, Any]]]
                      ) -> List[Any]:
        """The router's (raw bytes, sniffed mime) pairs → PIL RGB
        images (the processor's input). ``ValueError`` on a
        non-decodable payload or a text-only load."""
        if not media:
            return []
        if not self.vision_ready:
            raise ValueError(
                f"{self.model_id}: media read on a text-only load "
                "(the weights carry no image processor)")
        from io import BytesIO

        from PIL import Image

        images: List[Any] = []
        for raw, _mime in media:
            try:
                images.append(Image.open(BytesIO(raw)).convert("RGB"))
            except Exception as exc:  # noqa: BLE001 — surfaced as a 400
                raise ValueError(
                    f"media payload is not a decodable image: {exc}") from exc
        return images

    def _systemone_locked(self, state: Optional[Dict[str, Any]],
                          questions: Dict[str, Any],
                          images: Optional[List[Any]] = None
                          ) -> Tuple[Dict[str, Dict[str, Any]],
                                     Dict[str, int]]:
        """One forward PER QUESTION, the answer read from that
        question's own last-position logits. (The single-forward-for-
        all variant read EVERY answer off the same row: all noul
        questions in a request returned one shared p_yes — the
        2026-11-11 self-test finding; a question's probability must be
        conditioned on its own instructions.)

        The choice/score read is over the LETTER tokens (A, B, C, ...)
        the prompt demands — NOT the label texts: the model is primed
        to emit the letter, and the 2026-11-12 repair-verdict probes
        showed the label-text read measures a distribution the model
        never intends (uniform conservatism where the letter read
        discriminates). Answer KEYS stay the labels — the wire contract
        is unchanged.

        The state is re-prefilled on EVERY question's forward on
        purpose. Sharing it — prefill the questions' common prefix
        once, read each question's tail against the cached state — is
        1.3x serial and 3.3x with the tails in one batch (2026-12-14,
        private copy, 32 real digestion requests / 169 reads), but not
        bit-identical: 50 / 72 of the 169 reads equal, |Δp| mean 0.002
        and up to 0.016, the rounded sentiment level moving on 12 / 7
        of 16 articles. The same trade as the lane's batch
        (``answer_many_locked``): a read that gates thresholds stays on
        the plain forward until it is re-validated on the other path."""
        answers: Dict[str, Dict[str, Any]] = {}
        prompt_tokens = 0
        for key, q in questions.items():
            prompt_messages, image_order = self._decision_prompt(
                state, {key: q}, media_count=len(images or []))
            question_images = (
                [images[i] for i in image_order] if images else None)
            logits, input_len = self._logits_after_prompt(
                prompt_messages, question_images or None)
            prompt_tokens += input_len
            answers[key] = self._read_answer(key, q, logits)
        self.touch()
        completion_tokens = len(questions)
        usage = {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        }
        return answers, usage

    def _read_answer(self, key: str, q: Any,
                     logits: Sequence[float]) -> Dict[str, Any]:
        """One question's answer from the last-position logits of ITS
        OWN forward: the label token sets (yes/no for noul, the option
        LETTERS for choice/score — see ``_systemone_locked``), the max
        logit per label, the softmax. THE one home of the probability
        read — the single-item path, the pre-scheduler
        ``_systemone_locked`` and the batched path all read through it.
        Lock not needed — pure."""
        if q.type == "noul":
            labels: List[str] = list(_NOUL_LABELS)
            candidates = [_label_token_candidates(self._tokenizer, label)
                          for label in labels]
        else:
            labels = (list((q.criteria or {}).keys())
                      if q.type == "choice"
                      else [str(c) for c in (q.criteria or [])])
            if not labels:
                raise ValueError(
                    f"question `{key}` ({q.type}) carries no "
                    "criteria")
            candidates = [_label_token_candidates(self._tokenizer,
                                                  _CHOICE_LETTERS[i])
                          for i in range(len(labels))]
        probs = _softmax(_label_scores(logits, candidates))
        if q.type == "noul":
            return {"noul": probs[0]}  # labels are (yes, no)
        if q.type == "choice":
            return {"probabilities": dict(zip(labels, probs))}
        # score — the expected level over the ordered criteria
        expected = sum(i * p for i, p in enumerate(probs))
        return {
            "score": expected,
            "level_probabilities": dict(zip(labels, probs)),
        }

    # --------------------------------------------- scheduler entry points
    def answer_locked(self, job: SystemOneQuestionJob) -> SystemOneRead:
        """ONE question's read — the request scheduler's single-item
        path: exactly the per-question forward of
        ``_systemone_locked`` (the question's own prompt; the answer
        read from that forward's last-position logits). Lock held by
        caller."""
        images = self._decode_media(job.media)
        prompt_messages, image_order = self._decision_prompt(
            job.state, {job.key: job.question}, media_count=len(images))
        question_images = (
            [images[i] for i in image_order] if images else None)
        logits, input_len = self._logits_after_prompt(
            prompt_messages, question_images or None)
        return SystemOneRead(
            answer=self._read_answer(job.key, job.question, logits),
            prompt_tokens=input_len)

    def answer_many_locked(self, jobs: Sequence[SystemOneQuestionJob]
                           ) -> List[SystemOneRead]:
        """SEVERAL questions in ONE left-padded forward — the lane's
        OPT-IN batched path (``batching.lanes.systemone.max_batch`` >
        1; every job of a batch carries the same image count — the
        lane's batch key). Each question stays its own prompt ROW with
        its own conditioning, and its answer is read from that row's
        last-position logits, exactly as a single read is.

        The numerics differ from single-row forwards with the batch
        composition (bf16 GEMM tiling): probabilities move by up to
        ~0.011 (2026-11-30 probe) — a lane whose reads gate thresholds
        stays single-item until they are re-validated batched.
        ``logits_to_keep=1`` keeps the logits tensor at one position per
        row: a 16-row batch's full-sequence logits are 4.8 GiB against
        0.01 GiB. Lock held by caller."""
        import torch

        rows: List[Tuple[SystemOneQuestionJob, List[Dict[str, Any]],
                         List[Any]]] = []
        for job in jobs:
            images = self._decode_media(job.media)
            prompt_messages, image_order = self._decision_prompt(
                job.state, {job.key: job.question}, media_count=len(images))
            rows.append((job, prompt_messages,
                         [images[i] for i in image_order]))
        if rows[0][2]:
            inputs = self._batched_media_inputs(rows)
        else:
            inputs = self._batched_text_inputs(
                [messages for _job, messages, _images in rows])
        with torch.inference_mode():
            out = self._model(**inputs, logits_to_keep=1)
        logits = out.logits[:, -1, :].float().cpu().tolist()
        lengths = inputs["attention_mask"].sum(-1).tolist()
        return [
            SystemOneRead(
                answer=self._read_answer(job.key, job.question, row_logits),
                prompt_tokens=int(length))
            for (job, _messages, _images), row_logits, length
            in zip(rows, logits, lengths)]

    def _batched_text_inputs(self, prompts: Sequence[List[Dict[str, Any]]]
                             ) -> Dict[str, Any]:
        """Text-only prompt rows → one LEFT-padded device batch (the
        last position is every row's answer position; each row's real
        tokens keep their relative offsets — RoPE is relative — so the
        pads, masked out, change nothing a row attends to)."""
        import torch

        encoded = [
            self._tokenizer.apply_chat_template(
                self._messages_dicts(messages), tokenize=True,
                add_generation_prompt=True, return_dict=True,
                return_tensors="pt")
            for messages in prompts]
        lengths = [int(prompt["input_ids"].shape[-1]) for prompt in encoded]
        width = max(lengths)
        pad_id = int(self._tokenizer.pad_token_id
                     or self._tokenizer.eos_token_id)
        ids = torch.full((len(encoded), width), pad_id, dtype=torch.long)
        mask = torch.zeros((len(encoded), width), dtype=torch.long)
        for index, prompt in enumerate(encoded):
            start = width - lengths[index]
            ids[index, start:] = prompt["input_ids"][0]
            mask[index, start:] = 1
        return {"input_ids": ids.to(self._resolved_device),
                "attention_mask": mask.to(self._resolved_device)}

    def _batched_media_inputs(
            self, rows: Sequence[Tuple[SystemOneQuestionJob,
                                       List[Dict[str, Any]], List[Any]]]
            ) -> Dict[str, Any]:
        """Media prompt rows → one LEFT-padded device batch through the
        processor's batched template call (the processor expands each
        row's image parts into its image-token slots)."""
        conversations = [self._fill_images(messages, images)
                         for _job, messages, images in rows]
        tokenizer = self._processor.tokenizer
        side = tokenizer.padding_side
        tokenizer.padding_side = "left"
        try:
            inputs = self._processor.apply_chat_template(
                conversations, tokenize=True, add_generation_prompt=True,
                return_dict=True, return_tensors="pt",
                processor_kwargs={"padding": True})
        finally:
            tokenizer.padding_side = side
        return {k: v.to(self._resolved_device) for k, v in inputs.items()}

    # --------------------------------------------------------------- status
    def _status_detail(self) -> dict:
        detail = super()._status_detail()
        detail.update({
            "path": str(self._model_dir),
            "resolved_device": self._resolved_device,
            "resolved_dtype": self._resolved_dtype,
            "load_path": self._loader.last_path,
            "loaded": self._model is not None,
            "vision_ready": self._processor is not None,
        })
        return detail
