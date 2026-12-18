"""llm_agents.online_search_summary.providers.base — Abstract provider contract.

``BaseOnlineSearchProvider`` defines the contract every online-search(+summary)
provider implements on top of the shared client plumbing
(``llm_agents._core.base.BaseLlmProvider``: API-key resolution from the
project-root ``.env``, the retrying JSON transport, and the POST
helpers). The domain half kept here:

  * the search-engine vocabulary (``ENGINES`` / ``DEFAULT_ENGINE`` /
    ``resolve_engine``);
  * per-call ``search_timeout`` / ``chat_timeout`` knobs;
  * ``summarize_via_compose`` — a provider-agnostic search-then-summarize
    flow following the documented ``{search_result}`` prompt pattern, with
    the citation tags under our control so refs always align.

Subclasses implement ``search_direct`` (their own web-search transport),
the transport behind ``_chat_complete_direct`` (their own plain LLM
completion) and the flow behind ``_summarize``; the ``search`` /
``_chat_complete`` templates wrap those transports with the per-op
BALANCE-EXHAUSTION FALLBACK (2026-12-06, user-directed "if zhipu is used
up, try TENCENT" + "search vs llm should be separated as two diff ops,
ok from diff src diff providers"): SEARCH and LLM are independent ops,
each with its own chain — the search op falls back to a DIFFERENT SOURCE
(``SEARCH_FALLBACK_PROVIDER_NAME``; zhipu web_search -> zhihu), the LLM
op to a DIFFERENT PROVIDER (``FALLBACK_CHAT_PROVIDER_NAME``, the llm_ask
registry's chat provider; zhipu/zhihu -> tencent). The first exhaustion
marks the failing transport's label in the shared ``BALANCE_EXHAUSTED``
memo and that op re-dispatches alone. Register providers in
``llm_agents.online_search_summary.providers.registry`` to expose them
through ``get_provider`` / the CLI.
"""
from __future__ import annotations

import abc
import datetime
import logging
from dataclasses import replace
from typing import Any, ClassVar, Dict, Optional, Sequence, Tuple

from llm_agents._core.base import BaseLlmProvider
from llm_agents._core.errors import LlmProviderError, is_balance_exhausted
from llm_agents.online_search_summary.core.errors import OnlineSearchError
from llm_agents.online_search_summary.core.citations import format_references
from llm_agents.online_search_summary.core.date_scan import DateScanner
from llm_agents.online_search_summary.core.models import (
    SHANGHAI_TZ, SearchHit, SearchOptions, SearchResponse, SearchSummary,
)
from llm_agents.online_search_summary.core.prompts import (
    stale_refs_check_block, summary_system_prompt,
)

logger = logging.getLogger(__name__)


def _record_exhaustion_caution(op: str, source: str, error: Exception,
                               fallback: Optional[str]) -> None:
    """A balance-exhausted flip is a MUST-HUMAN-CHECK caution (critical).

    The source's account balance / resource packs ran out mid-op — no
    code path recovers that, the op only continues because a DIFFERENT
    source/provider took over (the per-op fallback chains). The escalation
    to critical lives in caution_log's record_service_error (the text
    carries the 1113/balance signatures); this wrapper only keeps the
    flip fire-and-forget — a caution write must never kill the flow.
    """
    try:
        from _common.caution_log import record_service_error
        record_service_error(
            f"{source} {op} source exhausted ({error}) — the account "
            "balance / resource packs need a human top-up"
            + (f"; {op} fell back to {fallback}" if fallback else ""),
            dedupe_key=f"balance-exhausted:{source}:{op}",
            detail={"op": op, "source": source, "fallback": fallback,
                    "error": str(error)},
        )
    except Exception:  # noqa: BLE001 — a caution must never raise
        pass


class BaseOnlineSearchProvider(BaseLlmProvider):
    """Abstract online-search(+summary) provider.

    SEARCH and LLM are TWO INDEPENDENT OPERATIONS here, each with its own
    provider chain and its own balance-exhaustion fallback (2026-12-06,
    user-directed: "search vs llm should be separated as two diff ops, ok
    from diff src diff providers"):

      * the SEARCH op — ``search_direct`` (the provider's own web-search
        transport) behind the ``search`` template; the chain is
        zhipu web_search -> zhihu content search (DIFFERENT SOURCE:
        tencent serves no search API). Falls back as one search;
      * the LLM op — ``_chat_complete_direct`` (the provider's own chat
        transport) behind the ``_chat_complete`` template; the chain is
        zhipu chat -> tencent TokenHub chat (DIFFERENT PROVIDER), the
        same chain the llm_ask ask family rides. Falls back as one chat.

    A compose summarize composes the two chains independently — a
    search-only outage degrades search to zhihu while zhipu chat keeps
    summarizing, a chat-only outage degrades summarization to tencent
    while zhipu keeps searching. A ``native`` (coupled search-in-chat)
    summarize that dies with the account recomposes itself from the two
    independent chains. The flip memo is the shared ``BALANCE_EXHAUSTED``
    set on ``BaseLlmProvider`` — one probe per dead key per process, then
    every dispatch routes straight to the fallback. Register providers in
    ``llm_agents.online_search_summary.providers.registry`` to expose
    them through ``get_provider`` / the CLI.
    """

    ENGINES: ClassVar[Dict[str, str]] = {}
    DEFAULT_ENGINE: ClassVar[Optional[str]] = None

    # The per-op fallback declarations: SEARCH_FALLBACK_PROVIDER_NAME is
    # the same-family (search-capable) registry label the SEARCH op
    # re-dispatches to (zhipu -> zhihu); FALLBACK_CHAT_PROVIDER_NAME is
    # the llm_ask registry label the LLM op re-dispatches to
    # (zhipu/zhihu -> tencent). None = terminal (no fallback for that
    # op). Both draw their fallbacks from DIFFERENT sources/providers —
    # the chains are independent.
    SEARCH_FALLBACK_PROVIDER_NAME: ClassVar[Optional[str]] = None
    FALLBACK_CHAT_PROVIDER_NAME: ClassVar[Optional[str]] = None
    _SEARCH_FALLBACKS: ClassVar[Dict[str, "BaseOnlineSearchProvider"]] = {}
    _CHAT_FALLBACKS: ClassVar[Dict[str, Any]] = {}

    def __init__(self, *, api_key: Optional[str] = None,
                 search_timeout: float = 30.0,
                 chat_timeout: float = 600.0,  # 2026-12-08, user-directed "extend to 600 secs": the qa_news batch asks were ReadTimeout-ing at 180.0
                 max_attempts: int = 3) -> None:
        super().__init__(api_key=api_key, max_attempts=max_attempts)
        self.search_timeout = search_timeout
        self.chat_timeout = chat_timeout

    # -- engines ----------------------------------------------------------
    def resolve_engine(self, engine: Optional[str]) -> str:
        engine = engine or self.DEFAULT_ENGINE
        if engine not in self.ENGINES:
            raise ValueError(f"{self.name}: unknown engine {engine!r} "
                             f"(known: {sorted(self.ENGINES)})")
        return engine

    # -- fallback plumbing -------------------------------------------------
    def _inner_chat_label(self) -> Optional[str]:
        """The transport label this provider's ``_chat_complete_direct``
        routes INTO when it is a delegate (search-only providers); None
        when the chat transport is this provider's own. The chat
        template's memo checks cover BOTH labels — a zhihu delegated-chat
        failure is zhipu's account running out, not zhihu's."""
        return None

    @classmethod
    def _search_fallback_provider(cls) -> Optional["BaseOnlineSearchProvider"]:
        """The SEARCH-op fallback instance (same-family registry by
        SEARCH_FALLBACK_PROVIDER_NAME), built once per process; None when
        undeclared. Lazy registry import — the registry imports this
        module."""
        name = cls.SEARCH_FALLBACK_PROVIDER_NAME
        if not name:
            return None
        inst = cls._SEARCH_FALLBACKS.get(name)
        if inst is None:
            from llm_agents.online_search_summary.providers.registry import (
                get_provider,
            )

            inst = get_provider(name)()
            cls._SEARCH_FALLBACKS[name] = inst
        return inst

    @classmethod
    def _chat_fallback_delegate(cls) -> Optional[Any]:
        """The chat-leg fallback delegate (the llm_ask registry's chat
        provider by FALLBACK_CHAT_PROVIDER_NAME), built once per process;
        None when undeclared. Lazy import both for the cycle (llm_ask's
        payload imports this family's registry) and because the delegate
        families differ — its ``_chat_complete`` returns a ChatCompletion
        object, adapted to this family's (content, usage) tuple in
        ``_chat_via_delegate``."""
        name = cls.FALLBACK_CHAT_PROVIDER_NAME
        if not name:
            return None
        inst = cls._CHAT_FALLBACKS.get(name)
        if inst is None:
            from llm_agents.llm_ask.providers.registry import (
                get_provider as get_ask_provider,
            )

            inst = get_ask_provider(name)()
            cls._CHAT_FALLBACKS[name] = inst
        return inst

    async def _chat_via_delegate(
        self, delegate: Any, messages: Sequence[Dict[str, str]], *,
        request_id: Optional[str] = None,
    ) -> Tuple[str, Dict[str, Any]]:
        """One chat completion THROUGH the delegate: the model name is
        provider-specific, so the delegate resolves its OWN (its
        DEFAULT_MODEL / secrets registry row) — the summary prompts and
        message shapes are shared. Returns the family's
        (content, usage) tuple."""
        model = (getattr(delegate, "DEFAULT_MODEL", None)
                 or delegate._secrets_default_model())
        if not model:
            raise LlmProviderError(
                f"{self.name}: chat fallback {delegate.name} has no model "
                "configured (its secrets registry llm row is missing)")
        completion = await delegate._chat_complete(
            messages, model=model, request_id=request_id)
        return completion.content, dict(completion.usage or {})

    # -- abstract contract -----------------------------------------------
    @abc.abstractmethod
    async def search_direct(
        self, query: str,
        opts: Optional[SearchOptions] = None) -> SearchResponse:
        """The provider's OWN standalone web search -> normalized hits
        (+ intents). Callers go through the ``search`` template, which
        adds the search-op exhaustion fallback."""

    @abc.abstractmethod
    async def _chat_complete_direct(
        self, messages: Sequence[Dict[str, str]], *, model: str,
        request_id: Optional[str] = None,
    ) -> Tuple[str, Dict[str, Any]]:
        """The provider's OWN plain LLM completion -> (content, usage).
        No tools attached. Callers go through the ``_chat_complete``
        template, which adds the chat-leg exhaustion fallback."""

    @abc.abstractmethod
    async def _summarize(
        self, query: str, *, model: Optional[str] = None,
        opts: Optional[SearchOptions] = None,
        mode: str = "compose",
        lang: str = "zh",
    ) -> SearchSummary:
        """The provider's summarize strategy; mode selects it.

        Default ``compose`` — the documented two-step where ``search``
        and the LLM answer stay separated (refs cannot go missing).
        ``native`` is the provider's coupled one-shot, when it has one.

        *lang* sets the answer language (default Chinese) and is folded
        into the summary prompts along with the output contract: every key
        point must carry a subtitle (>= 5 English words or >= 8 Chinese
        chars), an inline [来源：ref_N] citation, and keywords.
        """

    # -- templates (the fallback dispatch) ---------------------------------
    async def _chat_complete(
        self, messages: Sequence[Dict[str, str]], *, model: str,
        request_id: Optional[str] = None,
    ) -> Tuple[str, Dict[str, Any]]:
        """Plain LLM completion with the chat-leg balance fallback: on
        the account-out-of-money signal (zhipu 1113, tencent
        401008/HTTP 402 — never a rate limit) the failing transport's
        label flips in the shared memo and this and every later chat call
        in the process re-dispatch to the declared chat delegate with its
        own model. Both-exhausted fails fast with a clear error."""
        delegate = self._chat_fallback_delegate()
        labels = {self.name}
        inner = self._inner_chat_label()
        if inner:
            labels.add(inner)
        if delegate is not None and delegate.name in self.BALANCE_EXHAUSTED:
            raise LlmProviderError(
                f"{self.name}: chat source exhausted and the chat fallback "
                f"{delegate.name} is exhausted too — no llm available")
        if delegate is not None and labels & self.BALANCE_EXHAUSTED:
            return await self._chat_via_delegate(delegate, messages,
                                                 request_id=request_id)
        try:
            return await self._chat_complete_direct(
                messages, model=model, request_id=request_id)
        except LlmProviderError as e:
            if delegate is None or not is_balance_exhausted(e):
                raise
            self.BALANCE_EXHAUSTED.add(e.provider or self.name)
            _record_exhaustion_caution("chat", e.provider or self.name, e,
                                       delegate.name)
            logger.warning("    [%s] chat balance exhausted (%s) — chat "
                           "falls back to %s for the rest of this process",
                           self.name, e, delegate.name)
            return await self._chat_via_delegate(delegate, messages,
                                                 request_id=request_id)

    async def summarize(
        self, query: str, *, model: Optional[str] = None,
        opts: Optional[SearchOptions] = None,
        mode: str = "compose",
        lang: str = "zh",
    ) -> SearchSummary:
        """Search + summarize. ``compose`` strategies are already the two
        independent ops (their legs carry the ``search`` /
        ``_chat_complete`` templates), so only a COUPLED strategy can
        surface account exhaustion here — a ``native`` one-shot that died
        with the account recomposes itself from the two independent
        chains (search op -> its fallback source, LLM op -> its fallback
        provider). Non-exhaustion errors keep their raise semantics."""
        try:
            return await self._summarize(query, model=model, opts=opts,
                                         mode=mode, lang=lang)
        except LlmProviderError as e:
            if not is_balance_exhausted(e):
                raise
            self.BALANCE_EXHAUSTED.add(e.provider or self.name)
            _record_exhaustion_caution("summarize", e.provider or self.name,
                                       e, None)
            logger.warning("    [%s] coupled summarize exhausted (%s) — "
                           "recomposing from the independent search + chat "
                           "chains", self.name, e)
            return await self.summarize_via_compose(query, model=model,
                                                    opts=opts, lang=lang)

    async def search(
        self, query: str,
        opts: Optional[SearchOptions] = None) -> SearchResponse:
        """Standalone web search with the SEARCH-op balance fallback: on
        the account-out-of-money signal the failing transport's label
        flips in the shared memo and this and every later search in the
        process re-dispatch to the declared search fallback — a
        DIFFERENT SOURCE (zhipu web_search -> zhihu content search).
        Provider-specific opts (the engine name) are cleared for the
        fallback; both-exhausted fails fast with a clear error."""
        fb = self._search_fallback_provider()
        if fb is not None and fb.name in self.SEARCH_BALANCE_EXHAUSTED:
            raise LlmProviderError(
                f"{self.name}: search source exhausted and the search "
                f"fallback {fb.name} is exhausted too — no search "
                "available")
        if fb is not None and self.name in self.SEARCH_BALANCE_EXHAUSTED:
            logger.info("    [%s] search source exhausted — search routed "
                        "to %s", self.name, fb.name)
            return await fb.search(query,
                                   opts=self._search_fallback_opts(opts))
        try:
            return await self.search_direct(query, opts=opts)
        except LlmProviderError as e:
            if fb is None or not is_balance_exhausted(e):
                raise
            self.SEARCH_BALANCE_EXHAUSTED.add(e.provider or self.name)
            _record_exhaustion_caution("search", e.provider or self.name, e,
                                       fb.name)
            logger.warning("    [%s] search balance exhausted (%s) — "
                           "search falls back to %s (different source) for "
                           "the rest of this process", self.name, e,
                           fb.name)
            return await fb.search(query,
                                   opts=self._search_fallback_opts(opts))

    @staticmethod
    def _search_fallback_opts(
            opts: Optional[SearchOptions]) -> Optional[SearchOptions]:
        """The search knobs the fallback re-dispatches with: the ENGINE
        name is provider-specific (search_pro means nothing to zhihu) —
        cleared so the fallback resolves its own default; count /
        recency / ref_recency_days ride through."""
        if opts is None:
            return None
        return replace(opts, engine=None)

    # -- shared composition flow -------------------------------------------
    async def summarize_hits_via_compose(
        self, query: str, hits: Sequence[SearchHit], *,
        model: Optional[str] = None,
        system_prompt: Optional[str] = None,
        lang: str = "zh",
        engine: Optional[str] = None,
        request_id: Optional[str] = None,
        created: Optional[datetime.datetime] = None,
        context: Optional[str] = None,
        anchor_date: Optional[datetime.date] = None,
    ) -> SearchSummary:
        """Compose summarization over PRE-FETCHED hits (no search here).

        For flows that control their own retrieval: they search first,
        filter the hits to the question's time range, then hand the
        survivors here; citation tags are rebuilt from the filtered set
        so refs always align. ``context`` is optional caller-supplied
        text anchored between the date and the search results (the AI
        Ask chart adviser passes its plot-info block there).

        ``anchor_date`` is the date the QUESTION is about, for asks about
        a PAST time point (the coverage backfill's why-did-X-move-on-D
        questions): the whole-text date scan anchors on it instead of
        today — a reference whose entire text only mentions years older
        than the anchor year is the stale one — and the user message
        pins the target date with an explicit no-post-dated-sources
        instruction. None (default) keeps the exact today-anchored
        behavior.

        The WHOLE-TEXT DATE SCAN double check rides every call: a
        reference whose entire text (title + snippet) only mentions
        years older than the scan anchor's year — the undated snippet
        describing 2023 while the question is about 2026 — is named in a
        caution block appended to the user message (the model must
        double check it before citing it for the asked state); the
        flagged tags ride back on the summary as ``stale_text_refs``."""
        model = model or getattr(self, "DEFAULT_MODEL", None)
        if not model:
            raise OnlineSearchError(
                f"{self.name}: no chat model configured for compose mode")
        if not hits:
            raise OnlineSearchError(
                f"{self.name}: no references to summarize for {query!r}")
        references = format_references(hits)
        today = datetime.datetime.now(SHANGHAI_TZ)
        scan_anchor = anchor_date or today.date()
        scanner = DateScanner()
        stale_refs = [
            (h.refer, scan.sample_years())
            for h in hits
            if (scan := scanner.scan(
                f"{h.title}\n{h.content or ''}")).is_all_older(
                scan_anchor)
        ]
        check_block = stale_refs_check_block(
            stale_refs, today.date(), anchor=scan_anchor)
        if stale_refs:
            logger.info("    [%s] whole-text date scan: %d/%d reference(s) "
                        "only mention pre-%d years — double-check block "
                        "appended (%s)", self.name, len(stale_refs),
                        len(hits), scan_anchor.year,
                        ", ".join(t for t, _ in stale_refs))
        user_msg = (
            f"今天的日期是{today:%Y-%m-%d}。\n\n"
            + (f"问题所问的目标日期是{anchor_date:%Y-%m-%d}；引用来源的发布"
               f"时间不得晚于该日期。\n\n" if anchor_date else "")
            + (f"{context}\n\n" if context else "")
            + f"网络搜索结果：\n\n{references}\n\n"
            + (f"{check_block}\n\n" if check_block else "")
            + f"用户问题：{query}")
        content, usage = await self._chat_complete(
            [{"role": "system",
              "content": system_prompt or summary_system_prompt(lang)},
             {"role": "user", "content": user_msg}],
            model=model, request_id=request_id)
        return SearchSummary(
            question=query, answer=content, hits=list(hits),
            provider=self.name, model=model, engine=engine, mode="compose",
            request_id=request_id, created=created, usage=usage,
            stale_text_refs=[t for t, _ in stale_refs] or None)

    async def summarize_via_compose(
        self, query: str, *, model: Optional[str] = None,
        opts: Optional[SearchOptions] = None,
        system_prompt: Optional[str] = None,
        lang: str = "zh",
    ) -> SearchSummary:
        """Two-step composition usable by ANY provider: ``search`` then a
        plain ``_chat_complete`` whose user message embeds the formatted
        references (the documented ``{search_result}`` pattern, with the
        citation tags under our control so refs always align).

        When ``opts.ref_recency_days`` > 0 the POST-SEARCH pre-filter
        drops references published before that window — a stronger
        guarantee than the engine's own coarse recency knob (the recency
        DOUBLE CHECK) — and the survivors, renumbered, are what the
        summary LLM sees; when the filter empties the hit set the flow
        raises no-references like an empty search would."""
        opts = opts or SearchOptions()
        resp = await self.search(query, opts)
        hits = resp.hits
        if opts.ref_recency_days > 0 and hits:
            # storage.matching is pure (core.models only) — but importing
            # it pulls the package facade, so keep the import at this
            # seam like the rest of the search stack's lazy edges.
            from llm_agents.online_search_summary.storage.matching import (
                RefRecencyFilter,
            )
            outcome = RefRecencyFilter(
                window_days=opts.ref_recency_days).apply(hits)
            if outcome.n_dropped:
                logger.info(
                    "    [%s] ref pre-filter (-%dd): dropped %d/%d "
                    "reference(s) as stale, %d survive",
                    self.name, opts.ref_recency_days, outcome.n_dropped,
                    len(hits), len(outcome.hits))
            hits = outcome.hits
        if not hits:
            raise OnlineSearchError(
                f"{self.name}: search returned no references for {query!r}")
        return await self.summarize_hits_via_compose(
            query, hits, model=model, system_prompt=system_prompt,
            lang=lang, engine=resp.engine,
            request_id=resp.request_id or opts.request_id,
            created=resp.created)
