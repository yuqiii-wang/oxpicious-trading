"""llm_agents.online_search_summary.providers.zhipu — ZhiPu BigModel provider.

Studied reference (docs.bigmodel.cn/cn/guide/tools/web-search +
/api-reference/工具-api/网络搜索; RE-STUDIED 2026-12-14 — the request/
response contract below is unchanged, the new part is ENGINE ROUTING):

  * Standalone Web Search API — ``POST
    https://open.bigmodel.cn/api/paas/v4/web_search`` (Bearer auth).
    Request: ``search_query`` (required, recommended <= 70 chars),
    ``search_engine`` (search_std / search_pro / search_pro_sogou /
    search_pro_quark), ``search_intent`` (bool, intent recognition
    first), ``count`` (1-50, default 10), ``search_domain_filter``,
    ``search_recency_filter`` (oneDay / oneWeek / oneMonth / oneYear /
    noLimit), ``content_size`` (medium / high), ``request_id``.
    Response: ``{id, created, request_id, search_intent[],
    search_result[]}`` where each ``search_intent`` item is ``{query,
    intent, keywords}`` and each ``search_result`` item is ``{title,
    content, link, media, icon, refer, publish_date}``. NOTE: the
    response does NOT echo ``search_engine`` — the dispatched engine is
    recorded from our own walk (see ``SearchResponse.engine``).
  * Search-in-chat summary — ``POST .../v4/chat/completions`` with
    ``tools=[{"type": "web_search", "web_search": {...}}]``:
    ``enable=true`` activates the search, ``search_result=true`` echoes
    the retrieved results on the response message (``message.web_search``),
    and ``search_prompt`` is an instruction template whose literal
    ``{search_result}`` placeholder receives the formatted results. The
    generated answer cites sources inline as ``[来源：ref_N]``.
  * Billing (the 搜索引擎说明 table): each engine bills ITS OWN resource
    pack (资源包) first, then the pay-as-you-go balance — search_std
    0.01 CNY/call, search_pro 0.03, search_pro_sogou / search_pro_quark
    0.05. A call whose engine has no pack left AND no balance fails
    with error 1113 余额不足或无可用资源包. The account's packs are
    consumed ONLY by requesting exactly those engines — hence the
    pack-first rotation + engine walk below (user-directed 2026-12-14:
    the Search-Std 500次 and Search-Pro-Quark/Sogou 250次 packs sat
    unused because every call went out search_pro, which has no pack).

``search``    — the standalone Web Search API above, dispatched down the
pack-first engine walk (``ENGINE_POOL`` round-robin, ``ENGINE_CHAIN``
fallback; an explicit ``opts.engine`` pins the head of the walk).
``summarize`` — compose two-step (search, then a plain LLM call over the
formatted references) BY DEFAULT — the search and the LLM answer stay
separated and the citation tags are under our control, so refs cannot go
missing. ``mode="native"`` opts into the one-shot search-in-chat, which
falls back to compose whenever the response's reference echo is missing
or does not cover the answer's citations.
"""
from __future__ import annotations

import datetime
import logging
import uuid
from typing import Any, ClassVar, Dict, List, Optional, Tuple

from llm_agents._core.errors import LlmProviderError, is_balance_exhausted
from llm_agents.online_search_summary.core.citations import (
    extract_cited_refs, normalize_refer, parse_publish_date,
)
from llm_agents.online_search_summary.core.errors import OnlineSearchError
from llm_agents.online_search_summary.core.models import (
    SHANGHAI_TZ, SearchHit, SearchIntent, SearchOptions, SearchResponse,
    SearchSummary,
)
from llm_agents.online_search_summary.core.prompts import native_search_prompt
from llm_agents.online_search_summary.providers.base import (
    BaseOnlineSearchProvider,
)

logger = logging.getLogger(__name__)


class ZhipuSearchProvider(BaseOnlineSearchProvider):
    """ZhiPu BigModel implementation (open.bigmodel.cn, zhipu web search)."""

    name = "zhipu"
    API_KEY_ENV_VARS = ("GLM_ONLINE_SEARCH_KEY", "ZHIPU_API_KEY",
                        "BIGMODEL_API_KEY")
    # Per-op balance-exhaustion fallbacks (2026-12-06, user-directed
    # "if zhipu is used up, try TENCENT" + "search vs llm should be
    # separated as two diff ops, ok from diff src diff providers"): the
    # SEARCH op falls back to a DIFFERENT SOURCE (zhihu content search,
    # its own key — tencent serves no search API) and the LLM op to a
    # DIFFERENT PROVIDER (tencent TokenHub chat). The compose flow
    # composes the two chains independently.
    SEARCH_FALLBACK_PROVIDER_NAME = "zhihu"
    FALLBACK_CHAT_PROVIDER_NAME = "tencent"
    # The DB secret registry's credential family for THIS provider
    # (static.secret_config.secret_type — provider decodes via
    # ext_http_source for web_search rows).
    SECRET_TYPE = "web_search"
    ENGINES = {
        "search_std": "basic, zhipu self-developed (0.01 CNY/call)",
        "search_pro": "multi-engine, lowest empty-result rate (0.03)",
        "search_pro_sogou": "Tencent ecosystem + Zhihu (0.05)",
        "search_pro_quark": "vertical content (0.05)",
    }
    # Pack-first engine routing (2026-12-14, user-directed re-study: the
    # Search-Std 500次 and Search-Pro-Quark/Sogou 250次 resource packs sat
    # unused because every call went out the former search_pro default —
    # which has NO pack, and the run crashed 1113 余额不足或无可用资源包 on
    # 2026-12-04 when the balance ran dry). The default dispatch ROTATES
    # round-robin across ENGINE_POOL (the engines the account holds packs
    # for) and, on a 1113, walks down ENGINE_CHAIN — pay-per-call
    # search_pro LAST, after every pack engine. An explicit engine
    # (``--engine`` / ``opts.engine``) pins the head of the walk instead.
    ENGINE_POOL: ClassVar[Tuple[str, ...]] = (
        "search_std", "search_pro_quark", "search_pro_sogou")
    ENGINE_CHAIN: ClassVar[Tuple[str, ...]] = ENGINE_POOL + ("search_pro",)
    DEFAULT_ENGINE = "search_std"
    # Per-process memo: engines this process saw 1113 on (no pack AND no
    # balance for THAT engine) — the walk skips them without re-probing.
    ENGINE_BALANCE_EXHAUSTED: ClassVar[set] = set()
    _engine_cursor: int = 0

    SEARCH_URL = "https://open.bigmodel.cn/api/paas/v4/web_search"
    CHAT_URL = "https://open.bigmodel.cn/api/paas/v4/chat/completions"
    # The docs' examples use glm-4-air for search-in-chat; glm-5.3-flash
    # is the project default (accepts the same tools config). Override
    # per call/CLI when needed.
    DEFAULT_MODEL = "glm-5.3-flash"

    # ------------------------------------------------------------------
    # Parsing helpers (shared by search + summarize response shapes)
    # ------------------------------------------------------------------
    @staticmethod
    def _parse_hits(items: Any) -> List[SearchHit]:
        if not isinstance(items, list):
            return []
        hits: List[SearchHit] = []
        for i, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                continue
            title = (item.get("title") or "").strip()
            if not title:
                continue
            raw_date = item.get("publish_date")
            raw_date = str(raw_date).strip() if raw_date else None
            hits.append(SearchHit(
                refer=normalize_refer(item.get("refer"), i),
                title=title,
                content=(item.get("content") or "").strip() or None,
                link=(item.get("link") or "").strip() or None,
                media=(item.get("media") or "").strip() or None,
                icon=(item.get("icon") or "").strip() or None,
                publish_date=parse_publish_date(raw_date),
                publish_date_raw=raw_date or None,
            ))
        return hits

    @staticmethod
    def _parse_intents(items: Any) -> List[SearchIntent]:
        if not isinstance(items, list):
            return []
        return [SearchIntent(
            query=(it or {}).get("query"),
            intent=(it or {}).get("intent"),
            keywords=(it or {}).get("keywords"),
        ) for it in items if isinstance(it, dict)]

    def _search_payload(self, query: str, opts: SearchOptions,
                        engine: str) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "search_query": query,
            "search_engine": engine,
            "search_intent": bool(opts.intent),
            "count": opts.count,
            "search_recency_filter": opts.recency,
            "content_size": opts.content_size,
            "request_id": opts.request_id or str(uuid.uuid4()),
        }
        if opts.domain:
            payload["search_domain_filter"] = opts.domain
        return payload

    # ------------------------------------------------------------------
    # Engine routing — the pack-first walk (module docstring, billing)
    # ------------------------------------------------------------------
    def _engine_candidates(self, engine: Optional[str]) -> List[str]:
        """The engine walk ONE search dispatch takes, exhausted dropped.

        An explicit *engine* pins the head (the operator's ``--engine``);
        None rotates round-robin across :data:`ENGINE_POOL` — the cursor
        advances per dispatch so the pack usage spreads evenly — and the
        remaining :data:`ENGINE_CHAIN` engines follow. Engines this
        process already saw 1113 on are skipped.
        """
        exhausted = self.ENGINE_BALANCE_EXHAUSTED
        if engine:
            pinned = self.resolve_engine(engine)
            ordered = [pinned] + [e for e in self.ENGINE_CHAIN
                                  if e != pinned]
        else:
            pool = [e for e in self.ENGINE_POOL if e not in exhausted]
            if pool:
                type(self)._engine_cursor += 1
                i = (type(self)._engine_cursor - 1) % len(pool)
                ordered = (pool[i:] + pool[:i]
                           + [e for e in self.ENGINE_CHAIN
                              if e not in self.ENGINE_POOL])
            else:
                ordered = list(self.ENGINE_CHAIN)
        return [e for e in ordered if e not in exhausted]

    def _next_engine(self, engine: Optional[str]) -> str:
        """The ONE engine a coupled/native dispatch goes out on (the head
        of the walk); raises when every engine is exhausted."""
        candidates = self._engine_candidates(engine)
        if not candidates:
            raise OnlineSearchError(
                f"{self.name}: every search engine is balance-exhausted")
        return candidates[0]

    async def _search_with_chain(
        self, query: str, opts: SearchOptions,
    ) -> Tuple[str, Dict[str, Any]]:
        """POST the standalone search down the engine walk.

        A balance-exhaustion failure (1113 — the just-tried engine has no
        pack left AND the balance is dry) marks the engine in the memo
        and tries the next; every other error keeps its transport retry
        semantics and raises. When the walk empties the LAST 1113
        re-raises — the base ``search`` template reads it and routes the
        whole search op to its zhihu fallback.
        """
        last_error: Optional[LlmProviderError] = None
        for engine in self._engine_candidates(opts.engine):
            try:
                data = await self._post_json_async(
                    self.SEARCH_URL, self._search_payload(query, opts,
                                                          engine),
                    timeout=self.search_timeout)
                return engine, data
            except LlmProviderError as e:
                if not is_balance_exhausted(e):
                    raise
                self.ENGINE_BALANCE_EXHAUSTED.add(engine)
                logger.warning("    [%s] engine %s has no pack/balance left "
                               "(1113) — walking to the next engine",
                               self.name, engine)
                last_error = e
        if last_error is not None:
            raise last_error
        # No candidate at all: synthesize the exhaustion signal so the
        # base search template routes this op to its zhihu fallback.
        raise LlmProviderError(
            f"{self.name}: every search engine is balance-exhausted",
            code="1113", provider=self.name)

    @staticmethod
    def _message(data: Dict[str, Any]) -> Dict[str, Any]:
        """choices[0].message of a chat completion ({} when absent)."""
        choices = data.get("choices") or []
        return (choices[0].get("message") or {}
                if isinstance(choices[0], dict) else {})

    @staticmethod
    def _created(data: Dict[str, Any]) -> Optional[datetime.datetime]:
        if isinstance(data.get("created"), int):
            return datetime.datetime.fromtimestamp(
                data["created"], tz=SHANGHAI_TZ)
        return None

    # ------------------------------------------------------------------
    # Contract implementation
    # ------------------------------------------------------------------
    async def search_direct(
        self, query: str,
        opts: Optional[SearchOptions] = None) -> SearchResponse:
        opts = opts or SearchOptions()
        opts.validate()
        if len(query) > 70:
            logger.warning("    [%s] search_query longer than the recommended "
                           "70 chars (%d) — provider may truncate",
                           self.name, len(query))
        engine, data = await self._search_with_chain(query, opts)
        hits = self._parse_hits(data.get("search_result"))
        logger.info("    [%s] engine=%s hits=%d request_id=%s", self.name,
                    data.get("search_engine") or engine, len(hits),
                    data.get("request_id"))
        return SearchResponse(
            hits=hits,
            intents=self._parse_intents(data.get("search_intent")),
            provider=self.name,
            # The API does not echo search_engine — record the engine our
            # walk actually dispatched (the artifacts' per-ask audit).
            engine=data.get("search_engine") or engine,
            request_id=data.get("request_id"),
            created=self._created(data))

    async def _chat_complete_direct(
        self, messages, *, model: str,
        request_id: Optional[str] = None,
    ) -> Tuple[str, Dict[str, Any]]:
        payload: Dict[str, Any] = {
            "model": model,
            "messages": list(messages),
            "stream": False,
        }
        if request_id:
            payload["request_id"] = request_id
        data = await self._post_json_async(self.CHAT_URL, payload,
                                           timeout=self.chat_timeout)
        message = self._message(data)
        return (message.get("content") or ""), (data.get("usage") or {})

    async def _summarize(
        self, query: str, *, model: Optional[str] = None,
        opts: Optional[SearchOptions] = None,
        mode: str = "compose",
        lang: str = "zh",
    ) -> SearchSummary:
        """Compose (search -> plain LLM summary) by default; ``native``
        opts into the one-shot search-in-chat. Native falls back to
        compose when the echo is missing OR does not cover the answer's
        citations — the refs-missing failure mode of the coupled flow."""
        if mode not in ("native", "compose"):
            raise ValueError(f"mode must be native|compose, got {mode!r}")
        if mode == "compose":
            return await self.summarize_via_compose(query, model=model,
                                                    opts=opts, lang=lang)

        opts = opts or SearchOptions()
        opts.validate()
        model = model or self.DEFAULT_MODEL
        # Built per call: carries the output contract (subtitle >= 5 EN
        # words / >= 8 ZH chars, refs + keywords on every key point), the
        # answer language, and today's date. The literal {search_result}
        # placeholder is substituted by ZhiPu server-side and survives.
        search_prompt = native_search_prompt(lang)
        web_search_cfg: Dict[str, Any] = {
            "enable": True,
            "search_engine": self._next_engine(opts.engine),
            "search_result": True,          # echo message.web_search refs
            "search_prompt": search_prompt,
            "count": opts.count,
            "search_recency_filter": opts.recency,
            "content_size": opts.content_size,
        }
        if opts.domain:
            web_search_cfg["search_domain_filter"] = opts.domain
        payload: Dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": query}],
            "tools": [{"type": "web_search", "web_search": web_search_cfg}],
            "stream": False,
            "request_id": opts.request_id or str(uuid.uuid4()),
        }
        data = await self._post_json_async(self.CHAT_URL, payload,
                                           timeout=self.chat_timeout)
        message = self._message(data)
        answer = (message.get("content") or "").strip()
        if not answer:
            raise OnlineSearchError(
                f"{self.name}: chat completion returned no content "
                f"(request_id={data.get('request_id')})")
        # search_result=true echoes the retrieved references, but WHERE
        # depends on the model: glm-4-air puts them on the message
        # (message.web_search), glm-5.x at the top level of the response
        # (data.web_search). Accept both field spellings in both places.
        raw_hits = (message.get("web_search")
                    or message.get("search_result")
                    or data.get("web_search")
                    or data.get("search_result"))
        hits = self._parse_hits(raw_hits)
        if not hits:
            logger.warning("    [%s] native summary carried no web_search "
                           "references — falling back to compose mode",
                           self.name)
            return await self.summarize_via_compose(query, model=model,
                                                    opts=opts, lang=lang)
        cited = extract_cited_refs(answer)
        # The echo is the ONLY ref source in native mode: when the answer
        # cites tags the echo never returned, those refs would be missing
        # — redo the ask over an explicit search so every cited tag has a
        # reference row.
        tags = {h.refer for h in hits}
        missing = [t for t in cited if t not in tags]
        if missing:
            logger.warning("    [%s] native summary cites %s absent from "
                           "the %d echoed references — falling back to "
                           "compose mode", self.name, ", ".join(missing),
                           len(hits))
            return await self.summarize_via_compose(query, model=model,
                                                    opts=opts, lang=lang)
        logger.info("    [%s] native summary model=%s hits=%d cited=%s "
                    "request_id=%s", self.name, model, len(hits),
                    cited or "none", data.get("request_id"))
        return SearchSummary(
            question=query, answer=answer, hits=hits,
            provider=self.name, model=model,
            engine=web_search_cfg["search_engine"], mode="native",
            request_id=data.get("request_id"), created=self._created(data),
            usage=data.get("usage"))
