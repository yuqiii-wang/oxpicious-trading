"""The PDF→Markdown converter facade — the class the downloaders hold.

``PdfToMarkdown`` owns one mode's backend and the beside-the-PDF cache:
the .md is written NEXT TO the PDF (``<stem>.md``) and regenerated only
when missing or older than the PDF (``force`` overrides). The
``convert`` / ``convert_dir`` contract is the one
``downloads/_common/pdf_to_md.py`` always exposed, so the three report
downloaders call it unchanged; ``convert_text`` is the no-cache form.

WHERE the conversion runs (:mod:`.gpu_runtime`): a converter whose
config leaves ``layout_device=auto`` and finds the GPU runtime installed
hands each conversion to that runtime's child process — the layout
models on the CUDA provider, every thread pool capped; without a runtime
(or when the child fails) the capped CPU lane runs in this process. The
artefact is the same either way.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Optional

from .backends import PdfToMdBackend, build_backend
from .gpu_runtime import GpuRuntime
from .models import PdfToMdConfig, PdfToMdMode
from .vram_lane import LaneYield, yield_requested

logger = logging.getLogger(__name__)


class PdfToMarkdown:
    """PDF→MD converter with a beside-the-PDF cache — one instance per
    mode (the backend is built once, at construction)."""

    def __init__(self, mode: Optional[PdfToMdMode] = None, *,
                 config: Optional[PdfToMdConfig] = None) -> None:
        if config is not None and mode is not None and mode != config.mode:
            raise ValueError(
                f"conflicting modes: mode={mode!r} but config.mode="
                f"{config.mode!r}")
        if config is None:
            config = PdfToMdConfig()
        if mode is not None:
            config = config.model_copy(update={"mode": mode})
        #: The effective configuration (the mode included).
        self.config = config
        self._backend: PdfToMdBackend = build_backend(config)
        #: The GPU runtime a conversion is handed to — None when the
        #: config says cpu, this process is itself the runtime, or the
        #: runtime's pre-check failed (then: a caution row on a GPU host,
        #: the background set-up, and the capped CPU lane runs here; the
        #: next directory re-checks, so a runtime the set-up finishes
        #: meanwhile is picked up — and one that fails a hand-off is let
        #: go of the same way, :meth:`_drop_runtime`).
        self._runtime: Optional[GpuRuntime] = GpuRuntime.resolve(
            config.layout_device, auto_setup=config.gpu_auto_setup)

    @property
    def mode(self) -> PdfToMdMode:
        return self.config.mode

    @property
    def layout_device(self) -> str:
        """Where the layout models of the next conversion run — ``cuda``
        when it is handed to the GPU runtime, else ``cpu`` (capped)."""
        return "cuda" if self._runtime is not None else "cpu"

    def convert_text(self, pdf_path: Path) -> str:
        """The document's Markdown (no cache — the caller does what it
        wants with the text) — converted in THIS process."""
        return self._backend.convert_text(Path(pdf_path))

    def convert(self, pdf_path: Path, *, force: bool = False) -> Path:
        """Convert *pdf_path* to ``<stem>.md`` beside it (cache-first:
        skipped when the cached .md is at least as new as the PDF,
        unless ``force``). Returns the .md path."""
        pdf_path = Path(pdf_path)
        md_path = pdf_path.with_suffix(".md")
        if not force and self._cache_fresh(pdf_path, md_path):
            return md_path
        if self._runtime is not None:
            if self._runtime.convert(pdf_path, self.config, force=force):
                return md_path
            self._drop_runtime()
        logger.info("[pdf2md] converting %s (%s)", pdf_path.name,
                    self.mode)
        md = self.convert_text(pdf_path)
        self._write(md_path, md)
        return md_path

    @staticmethod
    def _write(md_path: Path, text: str) -> None:
        """The .md lands whole or not at all: it is written beside its
        final name first and renamed over. A runtime child that has to
        leave the card at once (:mod:`.vram_lane`'s emergency exit, or
        its parent's death) must never leave a half-written file that
        would pass for a fresh one (a stray ``.md.part`` converts over)."""
        part = md_path.with_name(md_path.name + ".part")
        part.write_text(text, encoding="utf-8")
        os.replace(part, md_path)

    def _drop_runtime(self) -> None:
        """After a hand-off that failed: a runtime whose pre-check no
        longer passes (removed or broken under this process) is let go
        of, so the next directory asks for it again —
        :meth:`GpuRuntime.resolve` re-checks and picks up what the
        set-up built."""
        if self._runtime is not None and not self._runtime.healthy:
            logger.info("[pdf2md] the GPU runtime is let go of — the "
                        "next directory asks for it again")
            self._runtime = None

    def convert_dir(self, pdf_dir: Path, *, force: bool = False) -> int:
        """Convert every report PDF under *pdf_dir* (cache-first) — the
        per-code sweep's repair pass (cached PDFs whose .md is missing
        from an older run get converted here). PDFs smaller than
        ``min_pdf_bytes`` are skipped (the downloaders' empty markers);
        one bad PDF is logged and does not stop the sweep. Returns the
        count converted (cache hits included).

        The GPU runtime takes the whole directory in ONE child process
        (the layout models are loaded once per directory); the count is
        then the directory's eligible PDFs. A runtime this converter was
        built without is asked for again here — its pre-check is cached,
        so this costs a subprocess only every ``PRECHECK_RETRY_S``. (The
        child itself decides whether the card has room for it —
        :mod:`.vram_lane`; a child that finds none converts on the CPU
        and this hand-off still succeeds.)"""
        n = 0
        pdf_dir = Path(pdf_dir)
        if not pdf_dir.is_dir():
            return n
        if self._runtime is None:
            self._runtime = GpuRuntime.resolve(
                self.config.layout_device, auto_setup=self.config.gpu_auto_setup)
        if self._runtime is not None:
            if self._runtime.convert(pdf_dir, self.config, force=force):
                return sum(1 for pdf in pdf_dir.glob("*.pdf")
                           if pdf.stat().st_size >= self.config.min_pdf_bytes)
            self._drop_runtime()
        for pdf in sorted(pdf_dir.glob("*.pdf")):
            if pdf.stat().st_size < self.config.min_pdf_bytes:
                continue  # empty markers
            reason = yield_requested()
            if reason is not None:
                # the runtime's child gives the card up between two
                # reports (:mod:`.vram_lane`) — the .md written so far stay
                raise LaneYield(reason)
            try:
                self.convert(pdf, force=force)
                n += 1
            except Exception as exc:  # noqa: BLE001 — one bad PDF
                logger.warning("[pdf2md] %s failed: %s", pdf.name, exc)
        return n

    @staticmethod
    def _cache_fresh(pdf_path: Path, md_path: Path) -> bool:
        if not md_path.exists():
            return False
        return md_path.stat().st_mtime >= pdf_path.stat().st_mtime
