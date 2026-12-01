"""llm_agents.kg_rerank.reads — the three jev read shapes over one
candidate list (see the package docstring). Each returns a
:data:`~llm_agents.kg_rerank.models.ReadOutcome`: a relevance per
candidate (and the mass on an explicit none-match option), so the
verdict's filter and order — :class:`~llm_agents.kg_rerank.reranker.
KgReranker` — are decided over one shape whatever produced them.

The serving contract each read rides (``POST /v1/systemone``): ONE
forward PER QUESTION, so a request's question count is its cost; a
choice/score read is over the option LETTERS (A, B, C …), never the
label texts; the option label is dropped from the prompt.

  * :class:`ChoiceRead` — the round's specified mechanism: the
    candidates ARE the choices. The letter read is position-biased (the
    jev skill's measured rule), and with letters assigned in engine
    order the read would only echo the engine — so the read DEBIASES
    (``RerankConfig.debias``): ``rotate`` averages K deterministic
    letter orders; ``prior`` divides out a per-option-count LETTER
    PRIOR (a cached null read — the same question with uninformative
    options, whose distribution is the letters' own bias) raised to
    ``prior_power``; ``prior+rotate`` does both. All of a read's
    rotations ride ONE request.
  * :class:`NoulPerItemRead` — one yes/no read per candidate (the
    repo's jev rule #1: yes/no is the model's calibrated strength; all
    of the harness's per-item precedents decompose k-way picks into
    nouls), one request.
  * :class:`FusedRead` — the mean of the two (the choice read's
    relative "best-ness" + the noul read's absolute relevance).
"""
from __future__ import annotations

import asyncio
import logging
import random
from abc import ABC, abstractmethod
from hashlib import sha1
from typing import TYPE_CHECKING, Any, ClassVar, Dict, List, Mapping, \
    Optional, Sequence, Tuple

from llm_agents.kg.service import KgGateCandidate
from llm_agents.kg_rerank.face import CandidateFace
from llm_agents.kg_rerank.models import ReadOutcome, RerankConfig

if TYPE_CHECKING:  # the host package — never imported at module load
    from server_cluster.llm.client import LocalModelHostClient
    from server_cluster.llm.data_definitions.jev_api import SystemOneResponse

logger = logging.getLogger(__name__)

# The choice read's option labels (positional — an entity name may hold
# whitespace, which the serving validator rejects as a label) and its
# explicit none-match option.
_NONE_LABEL = "none"

# The letter prior's floor: a letter the null read all but never
# chooses is divided at no less than this (a 1e-9 prior would turn
# float noise in the far tail into "evidence").
_PRIOR_FLOOR = 1e-4
_PRIOR_PLACEHOLDER = "(candidate)"
_PRIOR_STATE: Dict[str, Any] = {
    "decision": "knowledge-graph result rerank — letter prior"}
_PRIOR_CACHE: Dict[Tuple[int, str], List[float]] = {}

# Rotation search bound: a seeded shuffle may repeat an order already
# chosen (2 candidates have only 2 orders).
_MAX_ORDER_DRAWS = 12

TEXTS: Dict[str, Dict[str, str]] = {
    "en": {
        "choice": (
            "A semantic search over a trading-data knowledge graph "
            "returned the candidates below for the query in the state. "
            "Which ONE candidate best answers the query's business "
            "meaning? Judge each by what it actually holds — its "
            "description and tags — not by merely sharing a keyword "
            "with the query. Choose the last option only when no "
            "candidate answers it."),
        "choice_none": (
            "NONE of the candidates answers the query — the result is "
            "noise for it"),
        "noul": (
            "Does the entity below answer the query in the state — "
            "does what it holds match the query's business meaning? "
            "Judge by its description and tags, not by merely sharing "
            "a keyword with the query."),
    },
    "zh": {
        "choice": (
            "知识图谱语义检索为状态中的查询返回了下面这些候选实体。"
            "哪一个候选最符合查询的业务含义？按实体实际承载的内容"
            "（描述与标签）判断，而不是仅看是否与查询共享关键词。"
            "仅当没有任何候选能回答查询时才选最后一项。"),
        "choice_none": "没有任何候选能回答该查询——结果与查询无关",
        "noul": (
            "下面的实体能否回答状态中的查询——它承载的内容是否符合"
            "查询的业务含义？按描述与标签判断，而不是仅看是否与查询"
            "共享关键词。"),
    },
}


class SystemOneReader:
    """The async face over the SYNC host client (``LocalModelHostClient``
    — the sanctioned call; it validates the response contract): one
    ``systemone`` request per :meth:`ask`, run in a worker thread. The
    injected client is duck-typed (a stub returns the same answer
    objects), so the reads are testable without a host."""

    def __init__(self, client: "LocalModelHostClient", *,
                 model: Optional[str] = None,
                 read_timeout_s: float = 600.0) -> None:
        self._client = client
        self._model = model
        self._read_timeout_s = read_timeout_s

    @property
    def model(self) -> Optional[str]:
        return self._model

    async def ask(
            self, state: Optional[Dict[str, Any]],
            questions: Dict[str, Dict[str, Any]],
    ) -> "SystemOneResponse":
        return await asyncio.to_thread(
            self._client.systemone, state=state, questions=questions,
            model=self._model, read_timeout_s=self._read_timeout_s)


class RerankRead(ABC):
    """One jev read shape over a candidate list."""

    key: ClassVar[str] = ""

    def __init__(self, config: RerankConfig, face: CandidateFace) -> None:
        self._config = config
        self._face = face

    @classmethod
    def for_config(cls, config: RerankConfig,
                   face: CandidateFace) -> "RerankRead":
        """The configured read shape."""
        if config.read == "choice":
            return ChoiceRead(config, face)
        if config.read == "noul":
            return NoulPerItemRead(config, face)
        return FusedRead(config, face)

    @abstractmethod
    async def read(
            self, reader: SystemOneReader, state: Mapping[str, Any],
            candidates: Sequence[KgGateCandidate],
    ) -> ReadOutcome:
        """The read over the candidates, in the order given."""


class ChoiceRead(RerankRead):
    """ONE choice question whose options are the candidates (+ an
    explicit none-match option), read under ``rotations`` deterministic
    letter orders and debiased — see the module docstring."""

    key: ClassVar[str] = "choice"

    async def read(
            self, reader: SystemOneReader, state: Mapping[str, Any],
            candidates: Sequence[KgGateCandidate],
    ) -> ReadOutcome:
        n = len(candidates)
        orders = self._orders(state, candidates)
        texts = TEXTS[self._config.language]
        questions = {
            f"r{k}": {
                "type": "choice", "instructions": texts["choice"],
                "criteria": {
                    **{f"c{j + 1}": self._face.line(candidates[index])
                       for j, index in enumerate(order)},
                    _NONE_LABEL: texts["choice_none"]},
            }
            for k, order in enumerate(orders)}
        response = await reader.ask(dict(state), questions)
        spent = len(orders)
        prior = None
        if self._config.debias.startswith("prior"):
            prior, fresh = await self._prior(reader, n)
            spent += int(fresh)
        totals = [0.0] * n
        reject_total = 0.0
        per_order: List[Dict[str, float]] = []
        for k, order in enumerate(orders):
            probabilities = response.answers[f"r{k}"].probabilities
            values = [float(probabilities.get(f"c{j + 1}", 0.0))
                      for j in range(n)]
            values.append(float(probabilities.get(_NONE_LABEL, 0.0)))
            if prior is not None:
                values = [value / (p ** self._config.prior_power)
                          for value, p in zip(values, prior)]
            total = sum(values)
            if total <= 0.0:
                continue
            values = [value / total for value in values]
            for j, index in enumerate(order):
                totals[index] += values[j]
            reject_total += values[n]
            if self._config.inspect:
                per_order.append({
                    "order": [candidates[index].name
                              for index in order],
                    "values": {
                        **{candidates[index].name: round(values[j], 6)
                           for j, index in enumerate(order)},
                        _NONE_LABEL: round(values[n], 6)}})
        share = 1.0 / len(orders)
        return ReadOutcome(
            relevance={candidate.name: round(totals[index] * share, 6)
                       for index, candidate in enumerate(candidates)},
            reject=round(reject_total * share, 6),
            n_forwards=spent,
            model=response.model, per_order=per_order)

    # ------------------------------------------------------------ orders
    def _orders(
            self, state: Mapping[str, Any],
            candidates: Sequence[KgGateCandidate],
    ) -> List[Tuple[int, ...]]:
        """The letter orders to read: the engine order first, then (per
        ``debias`` / ``rotations``) its reverse and seeded shuffles —
        deterministic for the same query + candidate set, so a repeated
        request reads byte-identical floats."""
        n = len(candidates)
        count = (1 if self._config.debias in ("none", "prior")
                 else max(1, self._config.rotations))
        engine = tuple(range(n))
        orders: List[Tuple[int, ...]] = [engine]
        if n < 2 or count < 2:
            return orders
        orders.append(tuple(reversed(engine)))
        seed = "|".join([str(state.get("query") or ""),
                         *(candidate.name for candidate in candidates)])
        drawn = 1
        while len(orders) < count and drawn <= _MAX_ORDER_DRAWS:
            digest = sha1(seed.encode("utf-8") + bytes([drawn])).digest()
            order = list(engine)
            random.Random(int.from_bytes(digest[:8], "big")).shuffle(order)
            if tuple(order) not in orders:
                orders.append(tuple(order))
            drawn += 1
        return orders[:count]

    # ------------------------------------------------------------- prior
    async def _prior(self, reader: SystemOneReader,
                     n: int) -> Tuple[List[float], bool]:
        """The LETTER PRIOR for ``n`` candidates (+ the none option): the
        same choice question with every option the same uninformative
        placeholder — whatever mass a letter keeps is its own bias.
        Deterministic, so one null read per option count serves the
        process (cached). Returns ``(prior, fresh)`` — ``fresh`` = the
        null read ran on this call (one forward)."""
        key = (n, self._config.language)
        cached = _PRIOR_CACHE.get(key)
        if cached is not None:
            return cached, False
        texts = TEXTS[self._config.language]
        criteria = {f"c{j + 1}": _PRIOR_PLACEHOLDER for j in range(n)}
        criteria[_NONE_LABEL] = _PRIOR_PLACEHOLDER
        response = await reader.ask(
            dict(_PRIOR_STATE),
            {"prior": {"type": "choice", "instructions": texts["choice"],
                       "criteria": criteria}})
        probabilities = response.answers["prior"].probabilities
        prior = [max(float(probabilities.get(f"c{j + 1}", 0.0)),
                     _PRIOR_FLOOR) for j in range(n)]
        prior.append(max(float(probabilities.get(_NONE_LABEL, 0.0)),
                         _PRIOR_FLOOR))
        _PRIOR_CACHE[key] = prior
        logger.info("kg rerank: letter prior for %d options: %s", n,
                    " ".join(f"{value:.3f}" for value in prior))
        return prior, True


class NoulPerItemRead(RerankRead):
    """One yes/no read PER candidate — the repo's jev rule #1."""

    key: ClassVar[str] = "noul"

    async def read(
            self, reader: SystemOneReader, state: Mapping[str, Any],
            candidates: Sequence[KgGateCandidate],
    ) -> ReadOutcome:
        text = TEXTS[self._config.language]["noul"]
        if not self._config.item_state:
            # ONE request, one question per candidate, the entity's
            # facts in the question's text (the state is shared).
            questions = {
                f"i{k}": {"type": "noul", "instructions": (
                    f"{text}\nEntity: {self._face.line(candidate)}")}
                for k, candidate in enumerate(candidates)}
            response = await reader.ask(dict(state), questions)
            yes = [float(response.answers[f"i{k}"].noul)
                   for k in range(len(candidates))]
            model = response.model
        else:
            # One request per candidate, the entity as typed STATE
            # fields and the question text fixed.
            yes = []
            model = None
            for candidate in candidates:
                response = await reader.ask(
                    {**state, "entity": self._face.facts(candidate)},
                    {"relevant": {"type": "noul", "instructions": text}})
                yes.append(float(response.answers["relevant"].noul))
                model = response.model
        return ReadOutcome(
            relevance={candidate.name: round(value, 6)
                       for candidate, value in zip(candidates, yes)},
            reject=0.0, n_forwards=len(candidates), model=model)


class FusedRead(RerankRead):
    """The choice read and the per-item noul read, averaged (each
    normalized to unit mass first, so neither scale dominates)."""

    key: ClassVar[str] = "fused"

    def __init__(self, config: RerankConfig, face: CandidateFace) -> None:
        super().__init__(config, face)
        self._choice = ChoiceRead(config, face)
        self._noul = NoulPerItemRead(config, face)

    async def read(
            self, reader: SystemOneReader, state: Mapping[str, Any],
            candidates: Sequence[KgGateCandidate],
    ) -> ReadOutcome:
        choice, noul = await asyncio.gather(
            self._choice.read(reader, state, candidates),
            self._noul.read(reader, state, candidates))
        names = [candidate.name for candidate in candidates]
        left = _unit(choice.relevance, names)
        right = _unit(noul.relevance, names)
        return ReadOutcome(
            relevance={name: round((left[name] + right[name]) / 2.0, 6)
                       for name in names},
            reject=round(_unit({**choice.relevance, _NONE_LABEL:
                                choice.reject}, [*names, _NONE_LABEL])[
                                    _NONE_LABEL], 6),
            n_forwards=choice.n_forwards + noul.n_forwards,
            model=choice.model or noul.model)


def _unit(values: Mapping[str, float], names: Sequence[str]) -> Dict[str, float]:
    """``values`` over ``names`` rescaled to unit mass (all-zero stays
    zero)."""
    total = sum(max(0.0, float(values.get(name, 0.0))) for name in names)
    if total <= 0.0:
        return {name: 0.0 for name in names}
    return {name: max(0.0, float(values.get(name, 0.0))) / total
            for name in names}
