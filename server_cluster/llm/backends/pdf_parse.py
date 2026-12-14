"""server_cluster.llm.backends.pdf_parse — the PDF parsing kit
(kind ``pdf_parse``) served through HF transformers.

PDF-Extract-Kit 1.0 (OpenDataLab) is a BUNDLE of task models under
``models/``; this backend serves the two the PDF→Markdown pipeline
needs, as two request tasks behind ``POST /v1/pdf/parse``:

* ``layout`` — PP-DocLayoutV2 (``models/Layout/PP-DocLayoutV2``):
  natively supported by the installed transformers
  (``PPDocLayoutV2ForObjectDetection`` + ``PPDocLayoutV2ImageProcessor``).
  One 800x800 forward per page image → the page's blocks in the 25-class
  document taxonomy with boxes, scores and the model's own
  ``order_logits`` reading order.
* ``table`` — StructEqTable (``models/TabRec/StructEqTable``, an
  InternVL2-1B fine-tune: table image → markdown / html / latex). Two
  quirks of this checkpoint shape the loader (verified by
  ``temp_scripts/probe_struct_eqtable.py``, 2026-12-02):
  1. its shipped tokenizer files are MISMATCHED — ``tokenizer.json`` /
     ``spiece.model`` are T5's Unigram vocab (77k) while the embedding
     matrix is 151655 wide — so the serving tokenizer is rebuilt from
     ``vocab.json`` + ``merges.txt`` (the Qwen2 BPE) with Qwen2's
     canonical pipeline and the added tokens pinned to
     ``added_tokens.json``'s ids;
  2. its remote code is transformers-4.44 era: under transformers 5
     the class needs ``all_tied_weights_keys``, and its ``chat()`` /
     ``generate()`` pass duplicated kwargs — so the backend drives
     ``language_model.generate`` itself (Hermes-2 template built by
     hand, image tokens spliced into the embeddings). The vision tower's
     only timm import is ``DropPath`` — a no-op shim stands in when timm
     is absent (identity at eval time).

The table model is HEAVY (1.9 GB) and only the ``table`` task needs it:
it loads lazily on the first ``table`` request (a ``layout``-only
workload never pays it) and leaves with the layout weights at offload.

load/offload machinery is the shared lifecycle (see ``.base``): bf16 on
CUDA with a CUDA→CPU fallback, the weights loading STRAIGHT onto the
GPU (``device_map``, see ``.direct_loader``); an idle model leaves VRAM
and RAM outright after ``idle_offload_s``; lock-serialized inference.
"""
from __future__ import annotations

import gc
import json
import logging
import sys
import time
import types
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..config import ModelBackendSpec
from ..data_definitions.pdf_parse_api import TABLE_PROMPTS
from .base import DTYPE_MAP, ModelBackend
from .direct_loader import DirectWeightLoader

logger = logging.getLogger(__name__)

# The kit's layout detector: the model's class thresholds (config.json
# `class_thresholds`, indexed by label id) are applied by the processor
# when a scalar is not given; a scalar request threshold wins.
LAYOUT_SUBDIR = Path("models") / "Layout" / "PP-DocLayoutV2"
TABLE_SUBDIR = Path("models") / "TabRec" / "StructEqTable"

# ImageNet normalization for the table model's vision tower (the
# checkpoint's preprocessor_config).
_TABLE_MEAN = (0.485, 0.456, 0.406)
_TABLE_STD = (0.229, 0.224, 0.225)
_TABLE_TILE = 448


class PdfParseBackend(ModelBackend):
    """One PDF parsing kit (kind ``pdf_parse``) — see module
    docstring."""

    def __init__(self, spec: ModelBackendSpec,
                 default_idle_offload_s: float) -> None:
        super().__init__(spec, default_idle_offload_s)
        model_dir = spec.resolved_path()
        if model_dir is None or not Path(model_dir).is_dir():
            raise ValueError(
                f"{self.model_id}: the pdf_parse kind requires an "
                f"existing model directory (got {spec.path!r})")
        self._model_dir = Path(model_dir)
        # Resolved at load time (device availability / dtype mapping).
        self._layout_processor = None
        self._layout_model = None
        self._table_model = None
        self._table_tokenizer = None
        self._table_system_message = ""
        self._resolved_device = "cpu"
        # The table VLM's serving dtype (the layout detector serves in
        # its native float32 regardless).
        self._resolved_dtype = DTYPE_MAP.get(
            spec.dtype.lower(), "torch.bfloat16")
        self._loader = DirectWeightLoader(self.model_id)

    # ------------------------------------------------------------ lifecycle
    def _load(self) -> None:
        """The LAYOUT weights onto the device — in the model's NATIVE
        dtype (float32: PP-DocLayoutV2's published config, and its
        image processor emits float32 pixels — a bf16 cast would leave
        the two mismatched at the conv stem). The table model is NOT
        loaded here — it loads on the first ``table`` request
        (:meth:`_ensure_table_loaded`)."""
        import torch
        from transformers import PPDocLayoutV2ImageProcessor

        device = self._resolve_device()
        self._resolved_device = device

        layout_dir = self._model_dir / LAYOUT_SUBDIR
        t0 = time.perf_counter()
        self._layout_processor = (
            PPDocLayoutV2ImageProcessor.from_pretrained(layout_dir))
        model = self._loader.load(layout_dir, device, torch.float32,
                                  self._load_layout_class)
        model = model.to(device).eval()
        self._layout_model = model
        logger.info(
            "local model host: %s layout weights on %s (float32) via %s "
            "in %.1fs", self.model_id, device, self._loader.last_path,
            time.perf_counter() - t0)

    @staticmethod
    def _load_layout_class(model_dir: Path, dtype, **loader_kwargs):
        """The layout weights through ``PPDocLayoutV2ForObjectDetection``
        — the loader's dtype (the model's native float32, see
        :meth:`_load`) and the loader route's kwargs go to the loader
        (see ``.direct_loader``)."""
        from transformers import PPDocLayoutV2ForObjectDetection

        return PPDocLayoutV2ForObjectDetection.from_pretrained(
            model_dir, dtype=dtype, **loader_kwargs)

    def _ensure_table_loaded(self) -> None:
        """The TABLE weights onto the device (lazily — the first
        ``table`` request; idempotent). Lock held by caller."""
        if self._table_model is not None:
            return
        import torch

        device = self._resolved_device
        dtype_name = DTYPE_MAP.get(self.spec.dtype.lower(),
                                   "torch.bfloat16")
        dtype = getattr(torch, dtype_name.split(".", 1)[1])
        table_dir = self._model_dir / TABLE_SUBDIR
        t0 = time.perf_counter()
        self._install_timm_shim()
        model, tokenizer, system_message = self._load_table_model(
            table_dir, device, dtype)
        self._table_model = model
        self._table_tokenizer = tokenizer
        self._table_system_message = system_message
        logger.info(
            "local model host: %s table weights on %s (%s) in %.1fs",
            self.model_id, device, dtype_name,
            time.perf_counter() - t0)

    @staticmethod
    def _install_timm_shim() -> None:
        """A no-op ``timm.models.layers.DropPath`` when timm is absent —
        the InternVL vision tower's only timm import (identity at eval
        time, which is all serving does)."""
        try:
            import timm  # noqa: F401
            return
        except ImportError:
            pass
        import torch.nn as nn

        timm_mod = types.ModuleType("timm")
        timm_models = types.ModuleType("timm.models")
        timm_layers = types.ModuleType("timm.models.layers")

        class _DropPath(nn.Module):
            def __init__(self, drop_prob: float = 0.0,
                         scale_by_keep: bool = True) -> None:
                super().__init__()

            def forward(self, x):
                return x

        timm_layers.DropPath = _DropPath
        timm_models.layers = timm_layers
        timm_mod.models = timm_models
        sys.modules["timm"] = timm_mod
        sys.modules["timm.models"] = timm_models
        sys.modules["timm.models.layers"] = timm_layers

    @staticmethod
    def _load_table_model(table_dir: Path, device: str, dtype
                          ) -> Tuple[Any, Any, str]:
        """StructEqTable: the InternVL2-1B table model + its rebuilt
        tokenizer + the system message its template uses (see module
        docstring)."""
        import torch
        from transformers import AutoConfig
        from transformers.dynamic_module_utils import (
            get_class_from_dynamic_module)

        cfg = AutoConfig.from_pretrained(table_dir, trust_remote_code=True)
        cfg.vision_config.use_flash_attn = False
        cls = get_class_from_dynamic_module(
            "modeling_internvl_chat.InternVLChatModel", str(table_dir))
        if not hasattr(cls, "all_tied_weights_keys"):
            cls.all_tied_weights_keys = {}
        model = cls.from_pretrained(table_dir, config=cfg, dtype=dtype)
        model = model.to(device).eval()
        tokenizer = PdfParseBackend._build_table_tokenizer(table_dir)
        return model, tokenizer, model.system_message

    @staticmethod
    def _build_table_tokenizer(table_dir: Path) -> Any:
        """The table model's Qwen2 BPE tokenizer rebuilt from vocab.json
        + merges.txt (the shipped tokenizer.json / spiece.model are a
        mismatched T5 Unigram vocab), with Qwen2's canonical pipeline
        and the added tokens at added_tokens.json's ids."""
        from tokenizers import AddedToken, Regex, Tokenizer
        from tokenizers.decoders import ByteLevel
        from tokenizers.models import BPE
        from tokenizers.normalizers import NFC
        from tokenizers.pre_tokenizers import ByteLevel as ByteLevelPre
        from tokenizers.pre_tokenizers import Sequence as PreSeq
        from tokenizers.pre_tokenizers import Split
        from transformers import Qwen2TokenizerFast

        bpe = Tokenizer(BPE.from_file(
            vocab=str(table_dir / "vocab.json"),
            merges=str(table_dir / "merges.txt")))
        pattern = (r"(?i:'s|'t|'re|'ve|'m|'ll|'d)|[^\r\n\p{L}\p{N}]?"
                   r"\p{L}+|\p{N}"
                   r"| ?[^\s\p{L}\p{N}]+[\r\n]*|\s*[\r\n]+|\s+(?!\S)"
                   r"|\s+")
        bpe.normalizer = NFC()
        bpe.pre_tokenizer = PreSeq([
            Split(Regex(pattern), behavior="isolated"),
            ByteLevelPre(add_prefix_space=False, trim_offsets=True,
                         use_regex=True)])
        bpe.decoder = ByteLevel(add_prefix_space=True, trim_offsets=True,
                                use_regex=True)
        added = json.loads(
            (table_dir / "added_tokens.json").read_text(encoding="utf-8"))
        for token, _idx in sorted(added.items(), key=lambda kv: kv[1]):
            if bpe.token_to_id(token) is None:
                bpe.add_special_tokens([AddedToken(
                    token, special=True, normalized=False,
                    lstrip=False, rstrip=False)])
        tok = Qwen2TokenizerFast(
            tokenizer_object=bpe, unk_token="<|endoftext|>",
            pad_token="<|endoftext|>", eos_token="<|im_end|>",
            additional_special_tokens=list(added))
        for token, idx in added.items():
            got = tok.convert_tokens_to_ids(token)
            if got != idx:
                raise RuntimeError(
                    f"StructEqTable tokenizer: added token {token!r} "
                    f"got id {got}, the checkpoint expects {idx}")
        return tok

    def _unload(self) -> None:
        """Drop every reference to the weights — the next load() re-reads
        them from disk."""
        self._layout_model = None
        self._layout_processor = None
        self._table_model = None
        self._table_tokenizer = None
        gc.collect()

    def _offload_to_disk(self) -> None:
        """The weights out of memory entirely: the default (``_unload``
        + the CUDA cache emptying) after ``_ensure_table_loaded``'s
        state is reset too — a cold next ``table`` request reloads it
        (the layout weights come back with the model's own load)."""
        super()._offload_to_disk()

    def _warmup(self) -> None:
        """One minimal LAYOUT forward on a generated blank image — the
        served contract's exact path, run with the lock ALREADY held by
        ``ModelBackend.load`` (deliberately NOT :meth:`parse` — its
        ``run_locked`` would re-acquire and self-deadlock; the jev
        warm-up trap). The table model is deliberately left cold: it is
        1.9 GB and only the ``table`` task pays it."""
        from PIL import Image

        blank = Image.new("RGB", (640, 480), "white")
        self._layout_locked([blank], threshold=self.spec.layout_threshold)
        logger.info(
            "local model host: %s warmed up (blank-image layout forward)",
            self.model_id)

    # --------------------------------------------------------------- inference
    def parse(self, images: List[Any], *, task: str,
              output_format: str = "markdown",
              threshold: Optional[float] = None,
              max_tokens: Optional[int] = None,
              ) -> List[Tuple[int, int, Optional[List[Dict[str, Any]]],
                                Optional[str], str, Dict[str, int]]]:
        """PDF-parse contract: page / table-crop images in (PIL images
        or raw bytes of one of the supported raster formats), per-image
        results out — ``(width, height, blocks, text, finish_reason,
        usage)`` per image, submission order preserved. ``task``:
        ``layout`` → ``blocks`` (``text`` None); ``table`` → ``text``
        (``blocks`` None). The whole batch runs under ONE lock
        acquisition."""
        return self.run_locked(lambda: self._parse_locked(
            images, task=task, output_format=output_format,
            threshold=threshold, max_tokens=max_tokens))

    def _parse_locked(self, images: List[Any], *, task: str,
                      output_format: str, threshold: Optional[float],
                      max_tokens: Optional[int],
                      ) -> List[Tuple[int, int, Optional[List[Dict[str, Any]]],
                                        Optional[str], str, Dict[str, int]]]:
        from PIL import Image

        results: List[Tuple[int, int, Optional[List[Dict[str, Any]]],
                              Optional[str], str, Dict[str, int]]] = []
        decoded: List[Image.Image] = []
        for image in images:
            if isinstance(image, (bytes, bytearray)):
                image = Image.open(BytesIO(bytes(image)))
            decoded.append(image.convert("RGB") if image.mode != "RGB"
                           else image)
        if task == "layout":
            blocks_list = self._layout_locked(
                decoded, threshold=threshold)
            for image, blocks in zip(decoded, blocks_list):
                w, h = image.size
                results.append((w, h, blocks, None, "stop", {
                    "prompt_tokens": 0, "completion_tokens": 0,
                    "total_tokens": 0}))
        else:
            self._ensure_table_loaded()
            for image in decoded:
                text, finish, usage = self._table_locked(
                    image, output_format=output_format,
                    max_tokens=max_tokens)
                w, h = image.size
                results.append((w, h, None, text, finish, usage))
        return results

    # ------------------------------------------------------------- layout
    def _layout_locked(self, images: List[Any], *,
                       threshold: Optional[float]) -> List[List[Dict[str, Any]]]:
        """PP-DocLayoutV2 over a batch of page images → per image the
        blocks ``[{bbox, label, score, order}]`` in original-image
        pixels, reading order. Lock held by caller."""
        import torch

        assert self._layout_model is not None
        thr = self.spec.layout_threshold if threshold is None else threshold
        inputs = self._layout_processor(images=images, return_tensors="pt")
        inputs = {k: v.to(self._resolved_device) for k, v in inputs.items()}
        with torch.inference_mode():
            outputs = self._layout_model(**inputs)
        target_sizes = [(img.height, img.width) for img in images]
        post = self._layout_processor.post_process_object_detection(
            outputs, threshold=thr, target_sizes=target_sizes)
        id2label = self._layout_model.config.id2label
        out: List[List[Dict[str, Any]]] = []
        for page in post:
            scores = page["scores"].detach().cpu().tolist()
            labels = page["labels"].detach().cpu().tolist()
            boxes = page["boxes"].detach().cpu().tolist()
            orders = page["order_seq"].detach().cpu().tolist()
            blocks = [
                {"bbox": [int(round(v)) for v in box],
                 "label": id2label[label],
                 "score": round(float(score), 4),
                 "order": int(order)}
                for box, label, score, order
                in zip(boxes, labels, scores, orders)]
            blocks.sort(key=lambda b: b["order"])
            out.append(blocks)
        return out

    # -------------------------------------------------------------- table
    @staticmethod
    def _table_tiles(image: Any, max_tiles: int
                     ) -> Tuple[List[Any], Tuple[int, int]]:
        """The crop cut into a (cols, rows) grid of 448x448 tiles plus a
        whole-crop thumbnail. The grid is AT LEAST 2x2 — the model
        reads a dense table only from tiles (probe 2026-12-02 on a real
        report's 26x3 table: a single 448 thumbnail drops most cells; a
        2x2 grid + thumbnail reads it correctly; a 3x3 grid misaligns
        rows across tiles) — and grows with the crop's aspect ratio up
        to ``max_tiles``. InternVL's own aspect-ratio picker is NOT
        used: it resolves a near-square crop to ONE tile."""
        from PIL import Image

        size = _TABLE_TILE
        ratio = image.width / image.height
        target_ratios = sorted(
            {(i, j) for n in range(1, max_tiles + 1)
             for i in range(1, n + 1) for j in range(1, n + 1)
             if 4 <= i * j <= max_tiles},
            key=lambda r: r[0] * r[1])
        if not target_ratios:
            target_ratios = [(2, 2)]
        closest = min(target_ratios,
                      key=lambda r: abs(ratio - r[0] / r[1]))
        resized = image.resize(
            (closest[0] * size, closest[1] * size),
            Image.Resampling.BICUBIC)
        tiles = [
            resized.crop(((i % closest[0]) * size,
                          (i // closest[0]) * size,
                          (i % closest[0] + 1) * size,
                          (i // closest[0] + 1) * size))
            for i in range(closest[0] * closest[1])]
        if len(tiles) > 1:
            tiles.append(image.resize((size, size),
                                      Image.Resampling.BICUBIC))
        return tiles, closest

    def _table_locked(self, image: Any, *, output_format: str,
                      max_tokens: Optional[int]) -> Tuple[str, str, Dict[str, int]]:
        """StructEqTable over one table crop → ``(text, finish_reason,
        usage)``. Lock held by caller."""
        import torch

        assert self._table_model is not None
        model, tok = self._table_model, self._table_tokenizer
        tiles, _grid = self._table_tiles(image, self.spec.table_max_tiles)
        pixel_values = self._table_pixel_values(tiles)
        prompt = TABLE_PROMPTS[output_format]
        img_tokens = "<img>" + "<IMG_CONTEXT>" * (
            model.num_image_token * len(tiles)) + "</img>"
        query = (
            "<|im_start|>system\n" + self._table_system_message
            + "<|im_end|>\n<|im_start|>user\n" + img_tokens + "\n"
            + prompt + "<|im_end|>\n<|im_start|>assistant\n")
        enc = tok(query, return_tensors="pt")
        input_ids = enc["input_ids"].to(self._resolved_device)
        attention_mask = enc["attention_mask"].to(self._resolved_device)
        budget = max_tokens or self.spec.max_new_tokens
        eos_id = tok.convert_tokens_to_ids("<|im_end|>")
        img_ctx_id = tok.convert_tokens_to_ids("<IMG_CONTEXT>")
        with torch.inference_mode():
            vit_embeds = model.extract_feature(pixel_values)
            inputs_embeds = model.language_model.get_input_embeddings()(
                input_ids)
            batch, n, c = inputs_embeds.shape
            flat = inputs_embeds.reshape(batch * n, c)
            sel = input_ids.reshape(batch * n) == img_ctx_id
            flat[sel] = vit_embeds.reshape(-1, c).to(flat.device)
            out = model.language_model.generate(
                inputs_embeds=flat.reshape(batch, n, c),
                attention_mask=attention_mask,
                max_new_tokens=budget, do_sample=False,
                eos_token_id=eos_id, use_cache=True)
        new_ids = out[0]
        text = tok.decode(new_ids, skip_special_tokens=True)
        finish = ("length" if int(new_ids.shape[-1]) >= budget else "stop")
        usage = {
            "prompt_tokens": int(input_ids.shape[-1]),
            "completion_tokens": int(new_ids.shape[-1]),
            "total_tokens": int(input_ids.shape[-1])
            + int(new_ids.shape[-1]),
        }
        return text, finish, usage

    def _table_pixel_values(self, tiles: List[Any]) -> Any:
        """The tiles → one normalized, device-resident pixel tensor
        ``(n_tiles, 3, 448, 448)``."""
        import torch
        from torchvision import transforms as T
        from torchvision.transforms.functional import InterpolationMode

        tfm = T.Compose([
            T.Resize((_TABLE_TILE, _TABLE_TILE),
                     interpolation=InterpolationMode.BICUBIC),
            T.ToTensor(),
            T.Normalize(mean=_TABLE_MEAN, std=_TABLE_STD),
        ])
        return torch.stack([tfm(tile) for tile in tiles]).to(
            dtype=self._table_dtype(), device=self._resolved_device)

    def _table_dtype(self) -> Any:
        import torch

        dtype_name = DTYPE_MAP.get(self.spec.dtype.lower(),
                                   "torch.bfloat16")
        return getattr(torch, dtype_name.split(".", 1)[1])

    # --------------------------------------------------------------- status
    def _status_detail(self) -> dict:
        detail = super()._status_detail()
        detail.update({
            "path": str(self._model_dir),
            "resolved_device": self._resolved_device,
            # the two weight sets serve in their own dtypes: the layout
            # detector in its native float32, the table VLM in the
            # serving dtype.
            "layout_dtype": "torch.float32",
            "table_dtype": self._resolved_dtype,
            "load_path": self._loader.last_path,
            "loaded": self._layout_model is not None,
            "table_loaded": self._table_model is not None,
        })
        return detail
