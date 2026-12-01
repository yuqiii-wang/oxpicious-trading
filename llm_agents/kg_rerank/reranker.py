"""llm_agents.kg_rerank.reranker — :class:`KgReranker`: the judge object
the KG search path calls (the ``kg.service.KgGateJudge`` signature —
``(query, scope_label, candidates) → KgGateVerdict``). One read over
the candidates, then the FILTER and the ORDER (see the package
docstring):

  * below the ok floor — the read's strongest mass (any candidate or
    the none-match option) under ``ok_floor`` — → ``unavailable``;
  * the none-match option winning → ``rejected``;
  * the candidates at or above the accept floor ship, best first; the
    exact-name anchors always ship and lead (``face.anchor_names``);
  * nothing clears → ``rejected``;
  * any error or timeout → ``unavailable``.

``unavailable`` is the fail-soft contract: the caller renders the
engine's own order, untouched — the stage never blanks or shuffles a
result it could not read. NEVER RAISES.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Dict, List, Optional

from llm_agents.kg.service import KgGateCandidate, KgGateVerdict
from llm_agents.kg_rerank.face import CandidateFace, anchor_names
from llm_agents.kg_rerank.models import ReadOutcome, RerankConfig
from llm_agents.kg_rerank.reads import RerankRead, SystemOneReader

logger = logging.getLogger(__name__)

_SCOPE_MAX = 200
_NOTE_MAX = 200


def _default_client() -> Any:
    """The in-repo host client (``requests`` only — no fastapi/torch);
    the endpoint resolves env → default. Imported lazily so the module
    loads without the host package."""
    from server_cluster.llm.client import LocalModelHostClient

    return LocalModelHostClient()


def _order(kept: List[KgGateCandidate], scores: Dict[str, float],
           policy: str) -> List[KgGateCandidate]:
    """The kept candidates (in the engine's order) under an order
    policy. ``full`` — purely by the read's relevance (stable: equals
    keep the engine order). ``ties`` — the engine's order stands and
    the read only orders the candidates the engine scored IDENTICALLY
    (consecutive in its ranking, since it sorts by score; its own
    tie-break is alphabetical): the engine orders what it can measure,
    the read breaks what it cannot. A candidate with no engine score is
    its own group. ``none`` — the engine's order."""
    if policy == "full":
        return sorted(kept, key=lambda c: -scores[c.name])
    if policy != "ties":
        return list(kept)
    ordered: List[KgGateCandidate] = []
    group: List[KgGateCandidate] = []
    group_score: Optional[float] = None

    def flush() -> None:
        ordered.extend(sorted(group, key=lambda c: -scores[c.name]))

    for candidate in kept:
        score = candidate.score
        tied = bool(group) and score is not None \
            and group_score is not None and score == group_score
        if not tied and group:
            flush()
            group = []
        group.append(candidate)
        group_score = score
    if group:
        flush()
    return ordered


class KgReranker:
    """The KG search reranker — one read over a result's candidates,
    then the filter and the order. INDEPENDENT of the agent harness:
    the caller configures it (a harness builds :class:`RerankConfig`
    from its run-limit knobs) and may inject the host client."""

    def __init__(self, config: Optional[RerankConfig] = None,
                 client: Any = None) -> None:
        self._config = config or RerankConfig()
        # None = no client yet — the default host client is built on
        # the first read, so a verdict-only use (a probe sweeping the
        # floors over saved outcomes) never touches the host package.
        self._client = client
        self._face = CandidateFace(self._config)

    @property
    def config(self) -> RerankConfig:
        return self._config

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = _default_client()
        return self._client

    # ------------------------------------------------------------ judge
    async def judge(
            self, query: str, scope_label: str,
            candidates: List[KgGateCandidate],
    ) -> KgGateVerdict:
        """The ``KgGateJudge`` face — :meth:`rank` under the callback's
        name, so a reranker instance IS the judge a gated service flow
        takes."""
        return await self.rank(query, scope_label, candidates)

    async def rank(
            self, query: str, scope_label: str,
            candidates: List[KgGateCandidate],
    ) -> KgGateVerdict:
        """One read over the candidates → the verdict. Never raises:
        the rank call is bounded by ``timeout_s`` in total and every
        failure lands as ``unavailable``."""
        started = time.monotonic()
        read = self._config.read
        scoped = candidates[:self._config.candidate_max]
        if not scoped:
            return KgGateVerdict(status="unavailable", read=read,
                                 note="no candidates")
        state = {
            "decision": "knowledge-graph result rerank",
            "query": (query or "").strip()[:self._config.query_max],
            "corpus": (scope_label or "").strip()[:_SCOPE_MAX],
        }
        reader = SystemOneReader(
            self.client, model=self._config.model,
            read_timeout_s=self._config.timeout_s)
        try:
            outcome = await asyncio.wait_for(
                RerankRead.for_config(self._config, self._face).read(
                    reader, state, scoped),
                timeout=self._config.timeout_s)
        except Exception as exc:  # noqa: BLE001 — the fail-soft contract
            note = type(exc).__name__
            if str(exc):
                note += f": {exc}"
            logger.info("kg rerank unavailable (%s)", note[:_NOTE_MAX])
            return KgGateVerdict(status="unavailable", read=read,
                                 error=note[:_NOTE_MAX],
                                 note=note[:_NOTE_MAX])
        verdict = self.verdict(query, scoped, outcome, self._config)
        logger.info(
            "kg rerank: read=%s %s in %dms — %s", read, verdict.status,
            round((time.monotonic() - started) * 1000),
            " ".join(f"{name.rsplit('.', 1)[-1]}({outcome.relevance.get(name, 0.0):.2f})"
                     for name in verdict.scores)
            + (f" none({outcome.reject:.2f})" if outcome.reject else ""))
        return verdict

    # ----------------------------------------------------------- filter
    @staticmethod
    def verdict(query: str, candidates: List[KgGateCandidate],
                outcome: ReadOutcome, config: RerankConfig,
                ) -> KgGateVerdict:
        """The read's outcome over the candidates → the verdict (pure:
        the floors and the anchor rule of ``config`` over ``outcome``;
        no read here — a probe sweeps the floors over saved outcomes
        through it)."""
        scores = {candidate.name: float(outcome.relevance.get(
            candidate.name, 0.0)) for candidate in candidates}
        best = max(scores.values(), default=0.0)
        top = max(best, outcome.reject)
        if top < config.ok_floor:
            return KgGateVerdict(
                status="unavailable", scores=scores, read=config.read,
                n_forwards=outcome.n_forwards,
                note=(f"below confidence floor ({top:.2f} < "
                      f"{config.ok_floor:.2f})"))
        engine_top = candidates[0].name
        if outcome.reject > best:
            return KgGateVerdict(
                status="rejected", scores=scores, read=config.read,
                n_forwards=outcome.n_forwards,
                note=(f"none-match option won ({outcome.reject:.2f}); "
                      f"engine top {engine_top}"))
        anchors = (anchor_names(query, candidates) if config.anchor
                   else frozenset())
        kept = [candidate for candidate in candidates
                if scores[candidate.name] >= config.accept_floor
                or candidate.name in anchors]
        if not kept:
            return KgGateVerdict(
                status="rejected", scores=scores, read=config.read,
                n_forwards=outcome.n_forwards,
                note=(f"nothing above the accept floor "
                      f"({config.accept_floor:.2f}); best {best:.2f}"))
        # The anchors lead, in the engine's own order among themselves;
        # the rest follow the order policy.
        kept = ([candidate for candidate in kept
                 if candidate.name in anchors]
                + [candidate for candidate
                   in _order(kept, scores, config.order)
                   if candidate.name not in anchors])
        moved = (kept[0].name != engine_top)
        note = (f"kept {len(kept)}/{len(candidates)}; top "
                f"{kept[0].name}"
                + (f" (was {engine_top})" if moved else ""))
        return KgGateVerdict(
            status="accepted", names=[c.name for c in kept], scores=scores,
            read=config.read, n_forwards=outcome.n_forwards,
            note=note[:_NOTE_MAX])
