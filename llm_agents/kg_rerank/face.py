"""llm_agents.kg_rerank.face — WHAT the model reads for one candidate.

The serving prompt renders a choice option as ``<letter>. <description>``
and drops the label, and a noul read sees only its question's text and
the shared state — so whatever the judge is to know about an entity
must be IN the text it reads. :class:`CandidateFace` builds that text
from a :class:`~llm_agents.kg.service.KgGateCandidate` at three detail
levels (``RerankConfig.face``): the entity's kind + description head
(the pre-round gate's whole face), its NAME (the strongest single cue
the old gate never saw), and — rich — its trader tags plus the
engine's own provenance line (why the search surfaced it).
"""
from __future__ import annotations

import re
from typing import Any, Dict, FrozenSet, List, Sequence

from llm_agents.kg.service import KgGateCandidate
from llm_agents.kg_rerank.models import RerankConfig

# A query WORD: a run of name characters (an entity name is letters,
# digits, '_', '-' and the schema '.'; a slash-path view name cannot be
# a word). Anything else separates words.
_QUERY_WORD_RE = re.compile(r"[A-Za-z0-9_.\-]+")
_WORD_TRIM = ".-_"

# An anchored name must be at least this long — a 1-character "word"
# is punctuation noise, not a table's name.
_ANCHOR_MIN_LEN = 2


def anchor_names(query: str,
                 candidates: Sequence[KgGateCandidate]) -> FrozenSet[str]:
    """The EXACT-NAME anchors among the candidates: an entity whose bare
    name (after the schema dot) or full name is exactly a query word.
    The engine's own structural rule — "a table that NAMES the ask is
    never outranked by connectivity alone" — extended to the filter: a
    named entity is never dropped by the read and is pinned first (the
    caller asked for it by name)."""
    words = set()
    for raw in _QUERY_WORD_RE.findall(query or ""):
        word = raw.strip(_WORD_TRIM).casefold()
        if len(word) >= _ANCHOR_MIN_LEN:
            words.add(word)
    if not words:
        return frozenset()
    anchored: List[str] = []
    for candidate in candidates:
        full = candidate.name.casefold()
        bare = full.rsplit(".", 1)[-1].rsplit("/", 1)[-1]
        if full in words or bare in words:
            anchored.append(candidate.name)
    return frozenset(anchored)


class CandidateFace:
    """The per-candidate text the model reads, at the configured detail."""

    def __init__(self, config: RerankConfig) -> None:
        self._config = config

    @property
    def config(self) -> RerankConfig:
        return self._config

    def line(self, candidate: KgGateCandidate) -> str:
        """One candidate as ONE line — a choice option's text, or the
        entity facts a per-item question names. Never empty."""
        detail = self._config.face
        kind = candidate.kind.strip()
        summary = " ".join(candidate.summary.split())[
            :self._config.summary_max].strip()
        if detail == "lean":
            head = ": ".join(part for part in (kind, summary) if part)
            return head or candidate.name
        named = candidate.name + (f" ({kind})" if kind else "")
        line = f"{named} — {summary}" if summary else named
        if detail == "rich":
            extras = []
            tags = [tag for tag in candidate.tags if tag][
                :self._config.tags_max]
            if tags:
                extras.append("tags: " + ", ".join(tags))
            matched = " ".join(candidate.matched.split())[:200].strip()
            if matched:
                extras.append("matched: " + matched)
            if extras:
                line += " | " + " | ".join(extras)
        return line

    def facts(self, candidate: KgGateCandidate) -> Dict[str, Any]:
        """The candidate as TYPED fields — the per-item state variant of
        the noul read (``RerankConfig.item_state``)."""
        return {
            "name": candidate.name,
            "kind": candidate.kind,
            "summary": " ".join(candidate.summary.split())[
                :self._config.summary_max].strip(),
            "tags": [tag for tag in candidate.tags if tag][
                :self._config.tags_max],
            "matched": " ".join(candidate.matched.split())[:200].strip(),
        }
