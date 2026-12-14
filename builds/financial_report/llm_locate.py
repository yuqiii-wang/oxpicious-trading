"""LLM fallback for builds.financial_report — locate the holder section
by MD titles when the keyword pass fails.

Two-step contract (the user-directed design: "optionally make llm request
if certain keywords failed, by md titles, to dynamically ask llm to
locate required info"):

  1. LOCATE — send the MD heading outline (one line each, numbered);
     the model returns strict JSON ``{"heading_idx": <n>}`` picking the
     heading whose section should hold the top-10 holders table. The
     extractor re-runs from that heading's vicinity.
  2. EXTRACT — when the re-run still finds no table, send the chosen
     section's raw text (truncated to the house context cap) and ask
     for strict JSON rows ``[{"name": ..., "shares": ..., "ratio": ...,
     "nature": ...}]``.

House LLM conventions apply: cloud chat via ``LlmRuntimeConfig.load()`` →
``build_chat_provider`` (the builds.text.image_text recipe), temperature
0, strict-JSON with ONE stricter retry, fail-soft — a fallback failure
never fails the build, it logs and the report stays un-parsed.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Optional

logger = logging.getLogger(__name__)

# Truncation cap for section text sent to the model (the house
# MAX_CONTEXT_CHARS convention, llm_agents._core.text_caps).
MAX_SECTION_CHARS = 8000
MAX_HEADING_LINES = 200

LOCATE_PROMPT = (
    "以下是某一份证券定期报告的Markdown标题大纲。请找出最可能包含"
    "「前10名股东持股情况」或「前十名基金份额持有人」表格的小节标题序号。"
    "只返回JSON：{\"heading_idx\": <序号>}，不要其他文字。\n\n"
)

EXTRACT_PROMPT = (
    "以下是一份证券定期报告的片段。请提取「前10名股东/持有人」表格的每一行，"
    "返回严格JSON数组，每行一个对象："
    '{"name": "持有人名称", "shares": 数量数字或null, "ratio": 百分比数字或null, '
    '"nature": "股东性质原文或null"}。只返回JSON，不要其他文字。\n\n'
)


class LlmSectionLocator:
    """Heading-outline LLM locator + structured-row extractor (fail-soft)."""

    def __init__(self) -> None:
        self._provider = None
        self._model: Optional[str] = None

    async def _ensure_provider(self) -> bool:
        """Load the cloud chat provider once (False on any failure)."""
        if self._provider is not None:
            return True
        try:
            from llm_agents.deep_agents.llm_config import (
                LlmRuntimeConfig, build_chat_provider,
            )

            cfg = await LlmRuntimeConfig.load()
            self._provider = build_chat_provider(
                cfg.provider if cfg else "zhipu",
                api_key=cfg.api_key if cfg else None,
                api_url=cfg.api_url if cfg else None,
            )
            self._model = cfg.model_name if cfg else None
            return True
        except Exception as exc:  # noqa: BLE001 — fail-soft
            logger.warning("[llm-locate] provider unavailable: %s", exc)
            return False

    async def locate_heading(self, headings: list[str]) -> Optional[int]:
        """Ask the model which outline heading holds the holder table.
        Returns the 0-based heading index or None (any failure → None)."""
        if not headings or not await self._ensure_provider():
            return None
        numbered = "\n".join(
            f"{i}: {h[:80]}" for i, h in enumerate(headings[:MAX_HEADING_LINES])
        )
        reply = await self._chat(LOCATE_PROMPT + numbered)
        if reply is None:
            return None
        m = re.search(r"\{[^{}]*\}", reply, re.S)
        if not m:
            return None
        try:
            idx = int(json.loads(m.group(0)).get("heading_idx"))
        except (ValueError, TypeError):
            return None
        if 0 <= idx < len(headings):
            return idx
        return None

    async def extract_rows(self, section_text: str) -> Optional[list[dict]]:
        """Ask the model to structure the holder rows out of *section_text*.
        Returns the raw JSON dicts or None (any failure → None)."""
        if not section_text or not await self._ensure_provider():
            return None
        if len(section_text) > MAX_SECTION_CHARS:
            section_text = section_text[:MAX_SECTION_CHARS] + "…[截断]"
        reply = await self._chat(EXTRACT_PROMPT + section_text)
        if reply is None:
            return None
        m = re.search(r"\[.*\]", reply, re.S)
        if not m:
            return None
        try:
            rows = json.loads(m.group(0))
        except ValueError:
            return None
        return rows if isinstance(rows, list) else None

    async def _chat(self, prompt: str) -> Optional[str]:
        """One chat completion, strict-JSON with ONE stricter retry."""
        assert self._provider is not None
        for attempt in (1, 2):
            try:
                reply = await self._provider.chat_complete(
                    [{"role": "user", "content": prompt}],
                    model=self._model,
                    temperature=0.0,
                    max_tokens=4096,
                )
                text = _reply_text(reply)
                if text and ("{" in text or "[" in text):
                    return text
            except Exception as exc:  # noqa: BLE001 — fail-soft
                logger.warning("[llm-locate] chat attempt %d failed: %s",
                               attempt, exc)
        return None


def _reply_text(reply) -> Optional[str]:
    """Best-effort content extraction from a provider reply envelope."""
    if isinstance(reply, str):
        return reply
    if isinstance(reply, dict):
        choices = reply.get("choices") or []
        if choices and isinstance(choices[0], dict):
            msg = choices[0].get("message") or {}
            return msg.get("content")
        return reply.get("content")
    content = getattr(reply, "content", None)
    return content if isinstance(content, str) else None


def heading_outline(md: str) -> list[str]:
    """The MD heading outline (#+ lines), one entry per heading."""
    return [
        m.group(1).strip()
        for m in re.finditer(r"^#{1,6}\s+(.+)$", md, re.M)
    ]


def section_text_at(md: str, heading_idx: int, chars: int = MAX_SECTION_CHARS) -> str:
    """The raw MD from outline heading *heading_idx* up to the next heading
    of the same or higher level (bounded to *chars*)."""
    matches = list(re.finditer(r"^#{1,6}\s+(.+)$", md, re.M))
    if heading_idx >= len(matches):
        return ""
    start = matches[heading_idx].start()
    level = len(matches[heading_idx].group(0)) - len(
        matches[heading_idx].group(0).lstrip("#"))
    end = len(md)
    for m in matches[heading_idx + 1:]:
        m_level = len(m.group(0)) - len(m.group(0).lstrip("#"))
        if m_level <= level:
            end = m.start()
            break
    return md[start:min(end, start + chars)]
