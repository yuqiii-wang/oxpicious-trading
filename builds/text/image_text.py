"""builds.text.image_text — the news image → embedded-text enricher.

For each CONTENT image found in a news item/comment's src content (the
zhihu ``comment_img`` anchors — stickers, icons, avatars and ads are
pre-filtered before any download or model call; the 2026-11-21 artifact
census: image markup in content is ONLY ``<a>`` anchors — ``comment_img``
content shots, ``comment_sticker`` emoticons with ``data-sticker-id`` +
``data-width="0"``, ``member_mention`` links; zero ``<img>`` tags, and
avatars exist only at item level where the parser never carries them):

1. the resident local decision model (jev, ``POST /v1/systemone`` with
   ``media`` — vision reads wired 2026-11-21) answers the calibrated
   yes/no "is this a text screenshot" over the image itself,
2. on a confident yes the OCR model (PaddleOCR-VL, ``POST /v1/ocr``)
   transcribes it, and the anchor is REMOVED from the content (the URL
   is KEPT — it rides the fence's info string) while the transcription
   is appended as the fenced block

    ````ocr <url>
    <transcribed lines>
    ````

— a 4-backtick fence (survives 3-backtick runs inside a transcription)
whose info string carries the source URL. The image bytes are NEVER
stored: they live in memory for the duration of the read, keyed by
sha256 only as an in-run dedupe. The data_viz UI renders the block as
the distinct 图片文字 (OCR) panel — a different visual family from the
quote blockquote. Gate-no / failed-download / empty-transcription
images keep their anchor untouched (still viewable on the original
page).

Fail-soft by contract: any per-image failure (download, gate read, OCR)
leaves the content unmodified and counts into the stats — the build
never fails on this phase (the host being down warns once, like the jev
digestion side task).

Stage shape (2026-12-14, the batch study ``temp_scripts/
text_gpu_study/jev_ocr``): images, not rows, are the unit of
concurrency — a gate pool keeps the jev lane's queue fed, an OCR lead
lets the gate read ahead while OCR is busy, and an OCR pool holds
exactly the ocr lane's session capacity (4), so the gate of the next
images overlaps the OCR of the previous ones. Neither lane's BATCH mode
is the lever here: OCR's continuous session already decodes 4 images
together (2.6x), and the jev gate is kept a single-item read (see
``ImageTextConfig``). ACROSS runs the stage is incremental through
``NewsImageStore`` (``text.news_images``): a settled image skips the
gate and the OCR and its fence rebuilds from the stored reading — the
nightly stage's ~7.5 minutes of re-OCR collapse to the seconds the
changed images need.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import html
import io
import json
import logging
import re
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import requests
from PIL import Image
from pydantic import BaseModel, Field, ValidationError, field_validator

from _common.labels import NEWS_IMAGE_STATE_CODE

logger = logging.getLogger(__name__)

# The fence: FOUR backticks — a transcription containing a 3-backtick
# run cannot close it early (the UI splitter matches the same shape).
FENCE_OPEN = "````ocr"
FENCE_CLOSE = "````"

# Keep the gate vocabulary IN SYNC with temp_scripts/self_test_jev.py —
# the battery's anchor probes exercise this exact request (the question
# texts are part of the serving contract; edits shift every verdict).
# THREE-way classification over TWO noul reads (the jev skill: k-way
# choice reads are position-biased — decompose into nouls, the residual
# is "other"): text screenshot / stats chart / other.
IMAGE_GATE_TASK = "判断附件图片是否为文字截图"
IMAGE_GATE_NOUL = ("该图片是文字截图（聊天记录、文章、文档等以文字为主的"
                   "内容），而非照片、图表或表情包")
IMAGE_GATE_QUESTION = "text_screenshot"
IMAGE_CHART_NOUL = ("该图片是统计图表（柱状图、折线图、饼图等数据图表），"
                    "而非文字截图、照片或表情包")
IMAGE_CHART_QUESTION = "stats_chart"

# The cloud comprehension read (charts): a data URL over this many
# base64 chars gets ONE JPEG re-encode, then the comprehension skips
# (the llm_ask payload cap's discipline — drop-oversized, 4M chars).
CLOUD_IMAGE_MAX_CHARS = 4 * 1024 * 1024

# The chart comprehension prompt (strict JSON — the model owns the
# schema; the fence-tolerant parser below absorbs prose leakage).
COMPREHEND_SYSTEM = (
    "你是数据图表解读助手。只输出一个JSON对象，不要输出任何其他文字。")
COMPREHEND_INSTRUCTION = (
    "解读这张数据图表截图，只输出一个JSON对象，结构："
    '{"kind": "line|bar|pie|table|mixed", "title": "图表标题", '
    '"summary": "图表要点总结，不超过60字", '
    '"points": [{"label": "数据点标签", "value": 数值, '
    '"series": "所属系列"}]}。'
    "points 只放关键数据点（5到12个，按图中顺序），value 用数字；"
    "多系列图用 series 区分；无法确定的值不要编造。")
COMPREHEND_MAX_TOKENS = 4096  # glm-5.3-flash's reasoning eats budget
# before the visible content (the ai_daily lesson: five empty replies
# at 200; dense 分时 charts truncated mid-JSON even at 2048 — the
# 2026-11-22 sweep's unparseable-reply diagnostics)

# zhimg hotlinks need a browser-ish UA and the zhihu referer; the bytes
# are capped at the local-model host's per-image payload cap (ocr_api).
DOWNLOAD_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/126.0 Safari/537.36"),
    "Referer": "https://www.zhihu.com/",
}
MAX_DOWNLOAD_BYTES = 16 * 1024 * 1024

# The content-image allowlist (the pre-filter's core): ONLY these
# anchors are candidates. comment_sticker / member_mention / avatar /
# ad markup never enters the lane by construction.
CONTENT_ANCHOR_RE = re.compile(
    r'<a\b[^>]*\bclass=["\']comment_img["\'][^>]*>[\s\S]*?</a>',
    re.IGNORECASE)
# Counted for the stats (visible proof the pre-filter works) — skipped.
STICKER_ANCHOR_RE = re.compile(r'\bclass=["\']comment_sticker["\']',
                               re.IGNORECASE)
# Future sources: generic image tags ride the same dimension guard.
IMG_TAG_RE = re.compile(r'<img\b[^>]*>', re.IGNORECASE)


def _attr(tag: str, name: str) -> Optional[str]:
    """One attribute value off a raw HTML tag (double or single
    quoted), or None."""
    match = re.search(rf'\b{name}=["\']([^"\']*)["\']', tag,
                      re.IGNORECASE)
    return match.group(1) if match else None


def _int_attr(tag: str, name: str) -> Optional[int]:
    raw = _attr(tag, name)
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


class ImageRef(BaseModel):
    """One content-image candidate parsed out of a content string."""

    url: str
    width: Optional[int] = None
    height: Optional[int] = None
    span: str = Field(description="The raw anchor/tag HTML — removed "
                       "from the content once parsed to text.")


class OcrReading(BaseModel):
    """One layout-mode OCR read: the clean transcription, the original
    image dims, and the spotted lines (``None`` when the model's read
    carried no spotting coordinates — the plain path)."""

    text: str
    width: int
    height: int
    truncated: bool = False
    elements: Optional[List[Dict[str, Any]]] = None


class ChartPoint(BaseModel):
    """One critical data point the comprehension read extracted."""

    label: str = Field(min_length=1, description="The point's label "
                       "(axis tick / slice / row header).")
    value: float = Field(description="The numeric value.")
    series: Optional[str] = Field(
        default=None, description="The series it belongs to "
        "(multi-series charts).")


class ChartComprehension(BaseModel):
    """The cloud vision read of a stats chart: a short summary plus the
    critical data points — enough for the UI's ROUGH reconstruction
    (exact pixels/series styling are deliberately not recovered)."""

    kind: str = Field(
        default="mixed", description="line | bar | pie | table | mixed.")
    title: Optional[str] = Field(default=None, description="The chart's "
                                 "title, when the image names one.")
    summary: str = Field(min_length=1, description="One or two "
                         "sentences — the chart's takeaway.")
    points: List[ChartPoint] = Field(
        default_factory=list, description="The critical data points, "
        "reading order (the reconstruction renders these only).")

    @field_validator("kind")
    @classmethod
    def _known_kind(cls, value: str) -> str:
        allowed = {"line", "bar", "pie", "table", "mixed"}
        return value if value in allowed else "mixed"


class ImageReading(BaseModel):
    """What one image's read produced, before it is tied to any row —
    shared by every row that carries the same bytes (see
    ``NewsImageTextEnricher._block_for``): a text screenshot's
    transcription, or a stats chart's comprehension."""

    text: Optional[OcrReading] = None
    chart: Optional[ChartComprehension] = None


def parse_chart_comprehension(text: str) -> Optional[ChartComprehension]:
    """The LLM answer → ChartComprehension, the news_digestions
    strict-JSON recipe: strip ``` fences, take the outermost {...}
    span, json.loads, validate. None on anything else (the caller
    keeps the anchor)."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        payload = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None
    try:
        return ChartComprehension.model_validate(payload)
    except ValidationError:
        return None


class ImageTextConfig(BaseModel):
    """Typed knobs of the image → text enrichment.

    Two things here are deliberately NOT batched (the 2026-12-14 batch
    study, ``temp_scripts/text_gpu_study/jev_ocr``):

    * OCR stays ONE image per request.  One request carrying several
      images is one static batch in which every image waits for the
      longest and none joins a running decode: 1.43x against 2.04-2.62x
      for the same images sent as concurrent single-image requests into
      the lane's continuous session.
    * The jev gate stays a single-item read (the host's
      ``systemone.max_batch = 1``).  Its two vision forwards over a
      4-5 MP screenshot are compute-bound, so batching buys them
      nothing measured, and a batched forward is not bit-identical —
      the gate's 0.60 / 0.50 floors were calibrated on single reads.
    """

    gate_threshold: float = Field(
        default=0.6, ge=0.0, le=1.0,
        description="The jev noul p_yes floor for 'text screenshot' — "
        "below it the image is left untouched.")
    chart_gate_threshold: float = Field(
        default=0.5, ge=0.0, le=1.0,
        description="The jev noul p_yes floor for 'stats chart' — the "
        "chart question's own calibration band tops out lower than the "
        "text one (2026-11-22 probes: obvious charts read 0.50–0.53, "
        "non-charts 0.05–0.08); dominance (chart > text) still required.")
    gate_timeout_s: float = Field(
        default=60.0, gt=0.0,
        description="Per-image systemone read timeout — a jev read is "
        "sub-second uncontended, but a concurrent OCR forward on the "
        "same GPU can starve it past 20s (the 2026-11-21 backfill's "
        "gate timeouts); 60s bounds the wait without a retry lane.")
    ocr_timeout_s: float = Field(
        default=300.0, gt=0.0,
        description="Per-image OCR transcription timeout — a dense "
        "screenshot (1260x2844 market table) can transcribe for "
        "minutes under the host's 8192-token ceiling; the 2026-11-21 "
        "backfill measured 25 timeouts at 120s, zero at 300s.")
    download_timeout_s: float = Field(default=20.0, gt=0.0)
    gate_concurrency: int = Field(
        default=8, ge=1,
        description="Images in flight in the GATE phase (download + the "
        "jev read). The host runs the jev lane one forward at a time, so "
        "this does not speed a read up — it keeps that lane's queue fed "
        "while other images sit in OCR (the 2026-12-14 batch study: with "
        "the old 4-row pool all four slots sat in OCR together and the "
        "gate idled through 459 s of a 601 s stage). A gated image keeps "
        "its slot only until it holds an OCR lead permit "
        "(``ocr_lead``).")
    ocr_concurrency: int = Field(
        default=4, ge=1,
        description="Second-stage reads in flight — OCR, plus the rare "
        "cloud chart comprehension. 4 is the host ocr lane's max_batch: "
        "its continuous session decodes up to 4 images together at 2.6x "
        "the one-by-one throughput (measured 2026-12-14 on real "
        "screenshots: 117 s -> 45 s for 8). More OCR requests than this "
        "only queue behind the session; fewer leave the lane under-filled.")
    ocr_lead: int = Field(
        default=16, ge=1,
        description="Gated images (text or chart) that may WAIT for an "
        "OCR slot at most. A gated image takes a lead permit before it "
        "gives its gate slot back, so this is how far the gate may run "
        "ahead of the OCR lane: while the 4 OCR slots are busy the gate "
        "keeps reading the next images through its free slots and queues "
        "their screenshots here, instead of stalling until an OCR slot "
        "frees. (The 2026-12-14 verification run, with the lead equal to "
        "the gate pool: the gate stalled 30-50 s at a stretch whenever "
        "all eight slots held gated screenshots, and OCR then ran short "
        "of work.) Only downloaded bytes wait — at most 16 MiB each.")
    max_images_per_content: int = Field(
        default=4, ge=1,
        description="At most this many images embedded per content "
        "string (the rest keep their anchors).")
    max_ocr_chars: int = Field(
        default=1200, ge=100,
        description="Transcription tail cap per image (plain blocks).")
    max_layout_chars: int = Field(
        default=4800, ge=200,
        description="Layout block JSON-line budget per image — a "
        "coordinate line runs ~100 chars, so this covers ~40 lines; "
        "exceeding it falls back to the plain transcription block "
        "(1200 chars here made most real screenshots fall back — the "
        "2026-11-22 sweep's 26 plain reverts).")
    max_ocr_elements: int = Field(
        default=200, ge=1,
        description="Layout blocks: at most this many spotted lines "
        "(beyond it the block falls back to plain transcription).")
    comprehension_enabled: bool = Field(
        default=True,
        description="Chart-kind images get the cloud vision read (a "
        "glm-5.3-flash call per chart) — off leaves anchors untouched.")
    comprehension_model: str = Field(
        default="", description="Overrides the vision model id; EMPTY "
        "resolves through the secret registry (the llm row when its "
        "input_modality declares text+vision, else glm-5.3-flash).")
    comprehension_timeout_s: float = Field(
        default=120.0, gt=0.0,
        description="Per-chart cloud read timeout — the reasoning "
        "model's think time rides the same clock.")
    min_side_px: int = Field(
        default=120, ge=1,
        description="Dimension guard: a known width/height below this "
        "on any side is an icon/thumbnail/sticker — skipped.")


class ImagePools:
    """The image stage's three bounds, built from ``ImageTextConfig``:

    * ``gate``  — images in flight in the gate phase (download + read);
    * ``lead``  — gated images waiting for an OCR slot at most (how far
      the gate may run ahead of the OCR lane);
    * ``ocr``   — second-stage reads in flight (the host ocr lane's
      session capacity).

    One instance per ``enrich_rows`` call, shared by every row."""

    def __init__(self, config: ImageTextConfig) -> None:
        self.gate = asyncio.Semaphore(max(1, config.gate_concurrency))
        self.lead = asyncio.Semaphore(max(1, config.ocr_lead))
        self.ocr = asyncio.Semaphore(max(1, config.ocr_concurrency))


class NewsImageStore:
    """``text.news_images`` — the image stage's cross-run memory.

    One row per DISTINCT image, keyed by sha256 of the BYTES (gov.cn
    serves one poster under many URLs — 2026-12-14: 221 candidates were
    169 distinct images). ``is_ocr_done`` carries the settled outcome
    (the ``news_image_state`` code) and ``reading`` the payload a later
    run rebuilds a row's fence from — a NEW article arriving after its
    image was read still gets its block, with its own anchor URL (the
    blocks are per row, the readings per image). ``enrich_rows`` loads
    the table once at its start and flushes the newly settled images as
    ONE upsert at its end. A FAILED read records NOTHING — a transient
    host outage, a failed download or a failed cloud chart
    comprehension retries on the next run, the same contract as the
    in-run sha cache, which never caches failures either.
    """

    def __init__(self, conn: Any) -> None:
        self._conn = conn
        #: sha → (state code, reading payload dict-or-None); payload is
        #: the OcrReading / ChartComprehension dump for the two done
        #: states, None for gate_other / ocr_unusable
        self._settled: Dict[str, Tuple[int, Optional[Dict[str, Any]]]] = {}
        self._new_rows: List[Dict[str, Any]] = []

    async def load(self) -> int:
        """Every settled image so far (the table is small — ~60 rows a
        night at most). Returns the loaded count."""
        rows = await self._conn.fetch(
            "SELECT sha256, is_ocr_done, reading FROM text.news_images")
        self._settled = {
            row["sha256"]: (int(row["is_ocr_done"]),
                            self._payload(row["reading"]))
            for row in rows}
        return len(self._settled)

    @staticmethod
    def _payload(raw: Any) -> Optional[Dict[str, Any]]:
        """The JSONB cell → dict (asyncpg hands the raw string back;
        the writer side is ``json.dumps`` — the codec takes strings
        only, a dict input is a DataError)."""
        if raw is None:
            return None
        return raw if isinstance(raw, dict) else json.loads(raw)

    def settled(self, sha: str
                ) -> Optional[Tuple[int, Optional[Dict[str, Any]]]]:
        """(state code, reading payload) for these bytes, or None when
        the stage must read them (absent = never settled)."""
        return self._settled.get(sha)

    def record(self, sha: str, state_label: str, first_url: str,
               verdict: Dict[str, float],
               payload: Optional[Dict[str, Any]]) -> None:
        """One freshly settled image (buffered; ``flush`` writes)."""
        self._new_rows.append({
            "sha256": sha,
            "is_ocr_done": NEWS_IMAGE_STATE_CODE[state_label],
            "first_url": first_url,
            "verdict": json.dumps(verdict),
            "reading": None if payload is None else json.dumps(payload),
            "updated_at": datetime.now(timezone.utc),
        })

    async def flush(self) -> int:
        """The buffered rows as ONE upsert (idempotent — a re-read of
        the same bytes overwrites with the fresh reading). Returns the
        upserted count."""
        if not self._new_rows:
            return 0
        from _common.build_commons import bulk_upsert_async

        rows, self._new_rows = self._new_rows, []
        return await bulk_upsert_async(self._conn, "text.news_images",
                                       rows, key_columns=["sha256"])


class NewsImageTextEnricher:
    """Content images → jev gate → OCR → the ````ocr fenced block.

    One instance per build run: the sha256 cache spans the run's rows
    (the same bytes gate/OCR once), the counters reset per enrich_rows
    call (asyncio increments them synchronously — no preemption between
    awaits, no lock needed). What is shared between rows is each image's
    READ, never its block: a row builds its block from the shared
    reading with its own URL (``_block_for``). Images — not rows — are
    the unit of concurrency: every image of every row flows gate → OCR
    through the stage's three bounds (``ImagePools``), so the jev gate
    of the next images overlaps the OCR of the previous ones instead of
    waiting for a row slot (see ``enrich_rows``).
    """

    def __init__(self, config: Optional[ImageTextConfig] = None):
        self.config = config or ImageTextConfig()
        #: each image's read by sha — None for a gate-no / unusable /
        #: failed read; the same bytes are read once per run
        self._seen_sha: Dict[str, Optional[ImageReading]] = {}
        #: the gate+OCR read in flight per sha — the first caller of a
        #: not-yet-seen image runs it, every later caller awaits the same
        #: task (rows and images no longer wait on each other)
        self._reading: Dict[str, asyncio.Task[Optional[ImageReading]]] = {}
        self.counters: Dict[str, int] = defaultdict(int)

    # ------------------------------------------------------- extraction
    def extract_image_refs(self, content: str
                           ) -> Tuple[List[ImageRef], int]:
        """The content-image candidates + how many non-content anchors
        the pre-filter skipped (stickers etc.). Pure."""
        skipped = len(STICKER_ANCHOR_RE.findall(content))
        refs: List[ImageRef] = []
        for match in CONTENT_ANCHOR_RE.finditer(content):
            tag = match.group(0)
            url = (_attr(tag, "href") or "").strip()
            if not url.lower().startswith(("http://", "https://")):
                continue
            width = _int_attr(tag, "data-width")
            height = _int_attr(tag, "data-height")
            if self._too_small(width, height):
                skipped += 1
                continue
            refs.append(ImageRef(url=url, width=width, height=height,
                                 span=tag))
        for match in IMG_TAG_RE.finditer(content):
            tag = match.group(0)
            url = (_attr(tag, "src") or "").strip()
            if not url.lower().startswith(("http://", "https://")):
                continue
            width = _int_attr(tag, "width")
            height = _int_attr(tag, "height")
            if self._too_small(width, height):
                skipped += 1
                continue
            refs.append(ImageRef(url=url, width=width, height=height,
                                 span=tag))
        return refs, skipped

    def _too_small(self, width: Optional[int],
                   height: Optional[int]) -> bool:
        """The icon/thumbnail guard: declared dims below the floor on
        any side (absent dims pass — the jev gate backstops)."""
        dims = [d for d in (width, height) if d]
        return bool(dims) and min(dims) < self.config.min_side_px

    # ----------------------------------------------------------- reads
    def _download_sync(self, url: str) -> bytes:
        """The image bytes — browser-ish headers (zhimg hotlink
        protection), size-capped; never persisted."""
        response = requests.get(
            url, headers=DOWNLOAD_HEADERS,
            timeout=(5.0, self.config.download_timeout_s))
        response.raise_for_status()
        raw = response.content
        if not raw:
            raise ValueError("empty image payload")
        if len(raw) > MAX_DOWNLOAD_BYTES:
            raise ValueError(
                f"image payload of {len(raw)} bytes exceeds the "
                f"{MAX_DOWNLOAD_BYTES}-byte cap")
        return raw

    def _gate_sync(self, raw: bytes, ref: ImageRef) -> Dict[str, float]:
        """The jev vision read, THREE-way via TWO noul questions (the
        contract runs one forward per question, each conditioned on the
        image): ``{"text": P(text screenshot), "chart": P(stats
        chart)}`` — the residual is "other". Raises
        LocalModelHostError like any host failure."""
        from server_cluster.llm.client import LocalModelHostClient

        state: Dict[str, Any] = {
            "task": IMAGE_GATE_TASK,
            "image": "<image:0>",
            "width": ref.width,
            "height": ref.height,
        }
        response = LocalModelHostClient().systemone(
            state=state,
            questions={
                IMAGE_GATE_QUESTION: {
                    "type": "noul", "instructions": IMAGE_GATE_NOUL},
                IMAGE_CHART_QUESTION: {
                    "type": "noul", "instructions": IMAGE_CHART_NOUL},
            },
            media=[raw],
            read_timeout_s=self.config.gate_timeout_s)
        return {
            "text": float(
                response.answers[IMAGE_GATE_QUESTION].noul),
            "chart": float(
                response.answers[IMAGE_CHART_QUESTION].noul),
        }

    def _classify_gate(self, verdict: Dict[str, float]) -> str:
        """The two reads → ``text`` | ``chart`` | ``other``: each class
        needs ITS OWN floor (the chart question's calibration band tops
        out lower than the text one) plus dominance; a tie prefers text
        (charts with caption text must not hijack the text lane's
        calibrated verdict)."""
        p_text, p_chart = verdict["text"], verdict["chart"]
        if p_text >= self.config.gate_threshold and p_text >= p_chart:
            return "text"
        if (p_chart >= self.config.chart_gate_threshold
                and p_chart > p_text):
            return "chart"
        return "other"

    def _ocr_sync(self, raw: bytes) -> OcrReading:
        """The layout-mode OCR read (the model's text spotting —
        per-line boxes) + the original image dims for the block's
        coordinate space."""
        import io

        from PIL import Image
        from server_cluster.llm.client import LocalModelHostClient

        with Image.open(io.BytesIO(raw)) as image:
            width, height = image.size
        response = LocalModelHostClient().ocr(
            images=[raw], layout=True,
            read_timeout_s=self.config.ocr_timeout_s)
        result = response.texts[0]
        elements = None
        if result.elements is not None:
            elements = [
                {"bbox": list(e.bbox), "text": e.text}
                for e in result.elements]
        return OcrReading(
            text=result.text, width=width, height=height,
            truncated=result.finish_reason == "length",
            elements=elements)

    # ------------------------------------------------- chart comprehension
    def _vision_model_candidates(
        self, config: Optional[Any],
    ) -> List[str]:
        """The comprehension model's candidate chain, first-verified
        first-used: an explicit knob override, then the registry's
        vision-declared llm row, then the known-good defaults. The
        declarations are RANKING hints — the live probe decides."""
        from llm_agents.llm_ask.core.vision import default_vision_model

        candidates: List[str] = []
        if self.config.comprehension_model:
            candidates.append(self.config.comprehension_model)
        if config is not None and config.model_name:
            candidates.append(config.model_name)
        candidates.append("glm-5.3-flash")
        fallback = default_vision_model("zhipu")
        if fallback:
            candidates.append(fallback)
        candidates.append("glm-4v-flash")  # the free fallback
        seen: set = set()
        return [m for m in candidates if not (m in seen or seen.add(m))]

    def _comprehend_sync(self, raw: bytes) -> Optional[ChartComprehension]:
        """The cloud vision read: VERIFY the candidate model's
        multimodality with one tiny image+text probe BEFORE the real
        chart lands in a prompt (declarations are hints — glm-4.5v /
        glm-4v are vision-declared and error 1113 no-balance on this
        account), then comprehend the stats chart into a short summary
        + critical data points as STRICT JSON. None on any failure —
        the caller keeps the anchor."""
        from llm_agents.deep_agents.llm_config import (
            LlmRuntimeConfig, build_chat_provider)
        from llm_agents.llm_ask.core.vision_probe import VisionProbe

        async def _ask() -> Optional[ChartComprehension]:
            config = await LlmRuntimeConfig.load()
            probe = VisionProbe(
                provider_label=config.provider if config else "zhipu",
                api_key=config.api_key if config else None,
                api_url=config.api_url if config else None)
            data_url = self._chart_data_url(raw)
            if data_url is None:
                return None
            messages: Optional[List[Dict[str, Any]]] = None
            model: Optional[str] = None
            for candidate in self._vision_model_candidates(config):
                if not await asyncio.to_thread(probe.verified, candidate):
                    continue
                model = candidate
                messages = [
                    {"role": "system", "content": COMPREHEND_SYSTEM},
                    {"role": "user", "content": [
                        {"type": "text", "text": COMPREHEND_INSTRUCTION},
                        {"type": "image_url",
                         "image_url": {"url": data_url}},
                    ]},
                ]
                break
            if messages is None or model is None:
                logger.warning(
                    "    [image-text] no vision-capable LLM verified "
                    "(candidates: %s) — comprehension skipped",
                    ", ".join(self._vision_model_candidates(config)))
                return None
            provider = build_chat_provider(
                config.provider if config else "zhipu",
                api_key=config.api_key if config else None,
                api_url=config.api_url if config else None)
            reply = await provider.chat_complete(
                messages, model=model, temperature=0.0,
                max_tokens=COMPREHEND_MAX_TOKENS)
            text = str(reply.get("content") or "")
            comprehension = parse_chart_comprehension(text)
            if comprehension is None:
                # the diagnostic the first sweep lacked: 36 silent
                # parse failures were truncated/empty reasoning-model
                # replies invisible to the counters
                logger.warning(
                    "    [image-text] comprehension unparseable — "
                    "reply head: %r", text[:200])
            return comprehension

        return asyncio.run(_ask())

    def _chart_data_url(self, raw: bytes) -> Optional[str]:
        """The image bytes → the multimodal part's data URL. Over the
        payload cap: ONE JPEG re-encode (charts survive q85 fine),
        then None — the drop-oversized discipline."""
        from server_cluster.llm.data_definitions.ocr_api import (
            sniff_image_mime)

        mime = sniff_image_mime(raw)
        encoded = base64.b64encode(raw).decode("ascii")
        if len(encoded) > CLOUD_IMAGE_MAX_CHARS:
            image = Image.open(io.BytesIO(raw)).convert("RGB")
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=85)
            encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
            mime = "jpeg"
        if len(encoded) > CLOUD_IMAGE_MAX_CHARS:
            logger.warning("    [image-text] chart image over the "
                           "payload cap even after re-encode — skipped")
            return None
        return f"data:image/{mime};base64,{encoded}"

    async def _comprehend_chart(self, ref: ImageRef, raw: bytes
                                ) -> Optional[ChartComprehension]:
        """A chart-kind image → the cloud comprehension; None (anchor
        kept) when comprehension is off/failed/too slow."""
        if not self.config.comprehension_enabled:
            return None
        try:
            comprehension = await asyncio.wait_for(
                asyncio.to_thread(self._comprehend_sync, raw),
                timeout=self.config.comprehension_timeout_s)
        except asyncio.TimeoutError:
            self.counters["comprehension_failed"] += 1
            logger.warning("    [image-text] comprehension timed out "
                           "(%ss) %s",
                           self.config.comprehension_timeout_s, ref.url)
            return None
        except Exception as exc:  # noqa: BLE001 — per-image fail-soft
            self.counters["comprehension_failed"] += 1
            logger.warning("    [image-text] comprehension failed %s: "
                           "%s: %s", ref.url, type(exc).__name__, exc)
            return None
        if comprehension is None:
            self.counters["comprehension_failed"] += 1
            return None
        self.counters["charts"] += 1
        return comprehension

    def _block_for(self, ref: ImageRef, reading: ImageReading) -> str:
        """The fenced block of one image AS THIS ROW CARRIES IT: the
        row's own anchor URL rides the info string, whichever row's
        call read the image. Several rows often carry one image under
        different URLs (2026-12-14: 17 rows over four gov.cn posters,
        byte-identical) — the reading is shared, the block is not, so
        the content of a row never depends on which copy reached the
        gate first (a race under the stage's concurrency). The chart
        block's info string gains the ``chart`` kind token, its body is
        the comprehension JSON."""
        if reading.chart is not None:
            return (f"{FENCE_OPEN} {ref.url} chart\n"
                    f"{reading.chart.model_dump_json(exclude_none=True)}\n"
                    f"{FENCE_CLOSE}")
        assert reading.text is not None
        return self._build_block(ref, reading.text)

    async def _process_image(self, ref: ImageRef,
                             pools: ImagePools,
                             store: Optional[NewsImageStore] = None
                             ) -> Optional[str]:
        """One image AS THIS ROW CARRIES IT → the fenced block (the
        row's own URL in it), or None (gate no / any failure — the
        anchor stays). Raises nothing. The download shares the gate
        pool's bound; the read itself is one task per sha (see
        ``_read_image``) that every caller of the same bytes awaits,
        and each caller builds its own block from the shared reading.
        Bytes the store already settled skip the reads entirely — the
        block rebuilds from the stored reading."""
        try:
            async with pools.gate:
                raw = await asyncio.to_thread(self._download_sync, ref.url)
        except Exception as exc:  # noqa: BLE001 — per-image fail-soft
            self.counters["failed"] += 1
            logger.warning("    [image-text] download failed %s: %s: %s",
                           ref.url, type(exc).__name__, exc)
            return None
        sha = hashlib.sha256(raw).hexdigest()
        if sha in self._seen_sha:
            seen = self._seen_sha[sha]
            return None if seen is None else self._block_for(ref, seen)
        if store is not None:
            hit = store.settled(sha)
            if hit is not None:
                # settled on an earlier run — no gate, no OCR: the
                # fence rebuilds from the stored reading (None stays
                # None: gate-other / unusable keep their anchor)
                state_code, payload = hit
                self.counters["store_hits"] += 1
                reading = self._store_reading(state_code, payload)
                self._seen_sha[sha] = reading
                return None if reading is None else self._block_for(ref, reading)
        task = self._reading.get(sha)
        if task is None:
            task = asyncio.ensure_future(
                self._read_image(ref, raw, sha, pools, store))
            self._reading[sha] = task
        # shield: one caller going away must not cancel the read the
        # other callers of these bytes are awaiting
        reading = await asyncio.shield(task)
        return None if reading is None else self._block_for(ref, reading)

    def _store_reading(self, state_code: int,
                       payload: Optional[Dict[str, Any]]
                       ) -> Optional[ImageReading]:
        """A stored image → the shared reading. None for the two
        anchor-keeping states (gate_other / ocr_unusable — their
        payload is None by construction); a done state validates its
        payload back into the model it was dumped from."""
        if payload is None:
            return None
        if state_code == NEWS_IMAGE_STATE_CODE["text_ocr_done"]:
            return ImageReading(text=OcrReading.model_validate(payload))
        if state_code == NEWS_IMAGE_STATE_CODE["chart_done"]:
            return ImageReading(chart=ChartComprehension.model_validate(payload))
        return None

    async def _read_image(self, ref: ImageRef, raw: bytes, sha: str,
                          pools: ImagePools,
                          store: Optional[NewsImageStore] = None
                          ) -> Optional[ImageReading]:
        """The gate → OCR read of one not-yet-seen image → what the
        image says (shared by every row carrying these bytes); the
        FIRST caller of its sha runs it. Caches the reading by sha —
        except a transient failure, which is never cached (a host outage
        must not poison the dedupe for later rows) — and records it on
        the store (``record`` buffers, ``flush`` upserts) when it
        SETTLES: gate_other / unusable / a done read yes, a failed read
        or a failed cloud comprehension no (the next run retries them).

        The bounds are taken in order: gate slot → (gated images only)
        OCR lead permit → OCR slot. A gated image takes its lead permit
        BEFORE it gives its gate slot back, so the lead — not the gate
        pool — is what bounds how far the gate runs ahead of the OCR
        lane: while OCR is busy the gate keeps reading the next images
        through its free slots."""
        try:
            self.counters["downloaded"] += 1
            async with pools.gate:
                verdict = await asyncio.to_thread(
                    self._gate_sync, raw, ref)
                kind = self._classify_gate(verdict)
                if kind == "other":
                    self.counters["gate_no"] += 1
                    logger.info("    [image-text] gate other (text=%.3f "
                                "chart=%.3f) %s",
                                verdict["text"], verdict["chart"], ref.url)
                    if store is not None:
                        store.record(sha, "gate_other", ref.url, verdict, None)
                    self._seen_sha[sha] = None
                    return None
                chart = kind == "chart"
                self.counters["gate_chart" if chart else "gate_yes"] += 1
                await pools.lead.acquire()
            result: Optional[ImageReading]
            try:
                # the second-stage read — OCR, or the cloud chart
                # comprehension (a failed comprehension keeps the anchor:
                # no half-blocks, and it records nothing — the next run
                # retries it)
                async with pools.ocr:
                    if chart:
                        comprehension = await self._comprehend_chart(ref, raw)
                        if comprehension is None:
                            self._seen_sha[sha] = None
                            return None
                        if store is not None:
                            store.record(sha, "chart_done", ref.url, verdict,
                                         comprehension.model_dump())
                        result = ImageReading(chart=comprehension)
                    else:
                        ocr = await asyncio.to_thread(self._ocr_sync, raw)
                        if not self._transcription_usable(ocr.text):
                            self.counters["ocr_empty"] += 1
                            logger.info(
                                "    [image-text] unusable transcription %s",
                                ref.url)
                            if store is not None:
                                store.record(sha, "ocr_unusable", ref.url,
                                             verdict, None)
                            self._seen_sha[sha] = None
                            return None
                        if store is not None:
                            store.record(sha, "text_ocr_done", ref.url,
                                         verdict, ocr.model_dump())
                        result = ImageReading(text=ocr)
            finally:
                pools.lead.release()
            self.counters["blocks"] += 1
            self._seen_sha[sha] = result
            return result
        except Exception as exc:  # noqa: BLE001 — per-image fail-soft
            self.counters["failed"] += 1
            logger.warning("    [image-text] read failed %s: %s: %s",
                           ref.url, type(exc).__name__, exc)
            # NOT cached by sha — a transient host outage must not
            # poison the dedupe for later rows.
            return None
        finally:
            self._reading.pop(sha, None)

    def _transcription_usable(self, text: str) -> bool:
        """The junk guard: a real transcription carries a varied
        vocabulary — a phone status bar OCRs to a handful of tokens
        repeated hundreds of times ('上午9:24 HD HD HD …'), which would
        pollute the content and its search_tsv. Empty covers trivial;
        the uniqueness floor covers the repetition case."""
        stripped = text.strip()
        if not stripped:
            return False
        tokens = stripped.split()
        if len(tokens) > 12 and len(set(tokens)) <= 5:
            return False
        return True

    def _build_block(self, ref: ImageRef, reading: OcrReading) -> str:
        """The fenced block. Layout variant when the spotting read
        produced usable elements: the info string carries the URL AND
        the original dims (``<url> <W>x<H>`` — the UI's coordinate
        space), the body is JSON-lines ``[x1,y1,x2,y2,"text"]`` in
        original-pixel reading order. Anything else (no elements, over
        the caps) falls back to the plain transcription block."""
        lines = self._layout_lines(reading)
        if lines is not None:
            body = "\n".join(lines)
            if reading.truncated:
                body += "\n……（转写截断）"
            return (f"{FENCE_OPEN} {ref.url} "
                    f"{reading.width}x{reading.height}\n{body}\n"
                    f"{FENCE_CLOSE}")
        text = html.unescape(reading.text.strip())
        truncated = reading.truncated
        if len(text) > self.config.max_ocr_chars:
            text = text[:self.config.max_ocr_chars].rstrip()
            truncated = True
        if truncated:
            text += "……（转写截断）"
        return f"{FENCE_OPEN} {ref.url}\n{text}\n{FENCE_CLOSE}"

    def _layout_lines(self, reading: OcrReading
                      ) -> Optional[List[str]]:
        """The block's JSON lines when the spotted elements fit the
        caps — ``None`` sends the block down the plain path."""
        if not reading.elements or not reading.width or not reading.height:
            return None
        if len(reading.elements) > self.config.max_ocr_elements:
            return None
        lines: List[str] = []
        total = 0
        for element in reading.elements:
            x1, y1, x2, y2 = element["bbox"]
            line = json.dumps([x1, y1, x2, y2, element["text"]],
                              ensure_ascii=False)
            total += len(line) + 1
            if total > self.config.max_layout_chars:
                return None
            lines.append(line)
        return lines

    # -------------------------------------------------------- enrichment
    async def enrich_content(self, content: str,
                             pools: Optional[ImagePools] = None,
                             store: Optional[NewsImageStore] = None) -> str:
        """One content string → enriched (parsed anchors removed, the
        blocks appended) or unchanged. Fail-soft per image. The images
        of the content are read CONCURRENTLY through the stage's bounds
        (a caller enriching many strings passes the same ``pools`` —
        and the same ``store`` — to all of them, ``enrich_rows``); the
        blocks still land in anchor order. A lone call gets its own
        pools."""
        refs, skipped = self.extract_image_refs(content)
        self.counters["candidates"] += len(refs)
        self.counters["prefilter_skipped"] += skipped
        if not refs:
            return content
        if pools is None:
            pools = ImagePools(self.config)
        wanted = refs[:self.config.max_images_per_content]
        blocks = await asyncio.gather(
            *(self._process_image(ref, pools, store) for ref in wanted))
        parsed_spans = [ref.span for ref, block in zip(wanted, blocks)
                        if block]
        if not parsed_spans:
            return content
        blocks = [block for block in blocks if block]
        for span in parsed_spans:
            content = content.replace(span, "", 1)
        return content.rstrip() + "\n" + "\n".join(blocks)

    async def enrich_rows(self, rows: List[Dict[str, Any]],
                          *, key: str = "content",
                          store: Optional[NewsImageStore] = None
                          ) -> Dict[str, int]:
        """Enrich the given rows in place (rows whose content carries
        images only). Returns the phase stats — counters reset per
        call, the sha dedupe cache spans the run.

        There is no row pool. Rows used to be taken 4 at a time with
        each row reading its images one after the other, so whenever
        the in-flight rows sat in OCR (about 20 s per screenshot) the
        jev gate had nothing to do — 459 s of the 601 s stage of
        2026-12-13/14. Every row now starts at once and its images flow
        through ``ImagePools``: the gate pool keeps the jev lane's queue
        fed, the OCR lead lets the gate read ahead while OCR is busy,
        and the OCR pool holds exactly the ocr lane's session capacity.
        A row is rewritten when its own images are done; rows finish in
        any order (the output does not depend on it).

        With a ``store`` (``NewsImageStore`` over text.news_images) the
        stage is incremental ACROSS runs: the table loads once up
        front, bytes it already settled skip the gate and the OCR
        entirely (their fences rebuild from the stored reading — a
        ``store_hits`` stat, and the remaining gate/OCR work is only
        the images that changed), and the run's freshly settled images
        flush as one upsert at the end."""
        stats = {"rows": len(rows), "rows_scanned": 0,
                 "rows_changed": 0}
        self.counters = defaultdict(int)
        self._reading = {}
        pools = ImagePools(self.config)
        if store is not None:
            stats["store_loaded"] = await store.load()

        async def run_one(row: Dict[str, Any]) -> None:
            content = row.get(key)
            if not content or not isinstance(content, str):
                return
            if "comment_img" not in content and "<img" not in content:
                return  # fast reject — no image markup at all
            stats["rows_scanned"] += 1
            try:
                enriched = await self.enrich_content(content, pools, store)
            except Exception as exc:  # noqa: BLE001 — fail-soft
                stats["rows_failed"] = stats.get("rows_failed", 0) + 1
                logger.warning("    [image-text] row enrichment "
                               "failed: %s: %s",
                               type(exc).__name__, exc)
                return
            if enriched != content:
                row[key] = enriched
                stats["rows_changed"] += 1

        await asyncio.gather(*(run_one(row) for row in rows))
        if store is not None:
            stats["store_saved"] = await store.flush()
        stats.update(self.counters)
        return dict(stats)
