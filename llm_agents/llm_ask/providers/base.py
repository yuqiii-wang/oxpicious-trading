"""llm_agents.llm_ask.providers.base — Abstract provider contract.

``BaseLlmAskProvider`` defines the contract every plain-LLM provider
implements on top of the shared client plumbing
(``llm_agents._core.base.BaseLlmProvider``: API-key resolution from the
project-root ``.env``, the retrying JSON transport, and the POST
helpers). The domain half kept here:

  * ``ask`` — assemble the system+user messages (today's date anchored,
    the lang-aware default system prompt unless overridden), call the
    subclass ``_chat_complete``, and normalize the reply into an
    ``AskResult``. Optional images (``AskOptions.images``, PNG data
    URLs) are attached as multimodal ``image_url`` parts ONLY when the
    model accepts image input (``core.vision`` config); with a
    text-only model they are dropped with a warning and the ask
    proceeds text-only — image input is optional, never fatal;
  * the ``chat_timeout`` knob and the model-resolution convention
    (explicit option → the class DEFAULT_MODEL → the secrets
    registry's row for the provider).

Subclasses implement ``_chat_complete`` — a PLAIN chat completion: no
tools, no web search, ever. Register them in
``llm_agents.llm_ask.providers.registry`` to expose them through
``get_provider`` / the CLI.
"""
from __future__ import annotations

import abc
import datetime
import logging
from dataclasses import replace
from typing import Any, ClassVar, Dict, Optional, Sequence

from llm_agents._core.base import BaseLlmProvider
from llm_agents._core.errors import LlmProviderError, is_balance_exhausted
from llm_agents.llm_ask.core.errors import LlmAskError
from llm_agents.llm_ask.core.models import (
    SHANGHAI_TZ, AskOptions, AskResult, ChatCompletion,
)
from llm_agents.llm_ask.core.prompts import ask_system_prompt
from llm_agents.llm_ask.core.vision import model_accepts_images

logger = logging.getLogger(__name__)


class BaseLlmAskProvider(BaseLlmProvider):
    """Abstract plain-LLM ask provider (chat completion, no search tools).

    Subclasses implement the transport-specific ``_chat_complete`` method;
    the shared plumbing (API key from the project ``.env``, the retrying
    JSON transport, POST helpers) is inherited from ``BaseLlmProvider``,
    and this base offers ``ask`` — the one-question-one-answer flow every
    caller uses. Register new providers in ``PROVIDERS`` to expose them
    through ``get_provider`` / the CLI.
    """

    DEFAULT_MODEL: ClassVar[Optional[str]] = None

    # The balance-exhaustion fallback (2026-12-06, user-directed "if zhipu
    # is used up, try TENCENT"): the registry label this provider re-
    # dispatches an ask to when the primary's account proves out of money
    # (_core.errors.is_balance_exhausted — zhipu 1113, tencent
    # 401008/HTTP 402). None = no fallback. The flip memo is the shared
    # BALANCE_EXHAUSTED set on BaseLlmProvider: the FIRST exhaustion
    # marks the failing transport's label and every later ask in this
    # process routes straight to the fallback (one probe per dead key,
    # never a per-ask retry hammer).
    FALLBACK_PROVIDER_NAME: ClassVar[Optional[str]] = None
    _FALLBACK_PROVIDERS: ClassVar[Dict[str, "BaseLlmAskProvider"]] = {}

    def _secrets_default_model(self) -> Optional[str]:
        """The secrets registry's model for THIS provider (the newest
        active llm row of ``name``, is_default first) — the hardcoded
        model constants' successor (2026-11-27)."""
        from llm_agents._core.secret_config import get_default_model

        return get_default_model(self.name, self.SECRET_TYPE)

    # -- balance-exhaustion fallback ---------------------------------------
    @classmethod
    def _fallback_ask_provider(cls) -> Optional["BaseLlmAskProvider"]:
        """The fallback provider instance (the registry's class for
        FALLBACK_PROVIDER_NAME), built once per process; None when this
        provider declares no fallback. Lazy registry import — the
        registry imports this module."""
        name = cls.FALLBACK_PROVIDER_NAME
        if not name:
            return None
        inst = cls._FALLBACK_PROVIDERS.get(name)
        if inst is None:
            from llm_agents.llm_ask.providers.registry import get_provider

            inst = get_provider(name)()
            cls._FALLBACK_PROVIDERS[name] = inst
        return inst

    @staticmethod
    def _fallback_opts(opts: AskOptions) -> AskOptions:
        """The knobs the fallback re-dispatches with: the model NAME is
        provider-specific (glm-5.3-flash means nothing to TokenHub), so
        it is cleared and the fallback resolves its OWN model (its
        DEFAULT_MODEL / secrets registry row) — system, lang, images and
        the rest ride through unchanged."""
        return replace(opts, model=None)

    def __init__(self, *, api_key: Optional[str] = None,
                 chat_timeout: float = 180.0,
                 max_attempts: int = 3) -> None:
        super().__init__(api_key=api_key, max_attempts=max_attempts)
        self.chat_timeout = chat_timeout

    # -- abstract contract -----------------------------------------------
    @abc.abstractmethod
    async def _chat_complete(
        self, messages: Sequence[Dict[str, Any]], *, model: str,
        request_id: Optional[str] = None,
        temperature: Optional[float] = None,
    ) -> ChatCompletion:
        """Plain LLM completion -> normalized ChatCompletion.

        NO tools attached — this package never does online search. User
        messages may carry multimodal content parts (text + image_url)
        when ``ask`` attached images.
        """

    # -- shared ask flow ---------------------------------------------------
    async def ask(self, question: str,
                  opts: Optional[AskOptions] = None, *,
                  context: Optional[str] = None) -> AskResult:
        """Answer one question with a plain chat completion.

        Builds the system+user messages (today's Shanghai date anchored in
        the user message, ``ask_system_prompt`` unless ``opts.system``
        overrides it, optional ``context`` text between the date anchor
        and the question — the chart-adviser flow renders the plot info
        there), calls ``_chat_complete``, and returns the normalized
        ``AskResult``. ``opts.images`` (data URLs) become image parts when
        the resolved model accepts them; otherwise they are dropped.
        """
        opts = opts or AskOptions()
        opts.validate()
        # No hardcoded model: explicit option → the class DEFAULT_MODEL
        # (a subclass MAY still pin one) → the secrets registry's
        # newest active llm row for THIS provider (2026-11-27 — the
        # glm-5.3-flash constants are gone).
        model = (opts.model or self.DEFAULT_MODEL
                 or self._secrets_default_model())
        if not model:
            raise LlmAskError(
                f"{self.name}: no chat model configured — pass model, or "
                "set an active llm row for this provider in "
                "static.secret_config (Config → Secrets tab)")
        user_msg = (
            f"今天的日期是{datetime.datetime.now(SHANGHAI_TZ):%Y-%m-%d}。\n\n"
            + (f"{context}\n\n" if context else "")
            + f"用户问题：{question}")
        images = tuple(opts.images)
        if images and not model_accepts_images(self.name, model):
            logger.warning(
                "[%s] dropping %d image(s): model %s has no image input "
                "(see core/vision.py) — proceeding text-only",
                self.name, len(images), model)
            images = ()
        if images:
            user_content: Any = [
                {"type": "text", "text": user_msg},
                *[{"type": "image_url",
                   "image_url": {"url": image}} for image in images],
            ]
        else:
            user_content = user_msg
        # Balance-exhaustion fallback (the template half of ask): a
        # flipped primary routes straight to the fallback (one probe per
        # dead key per process), a flipped fallback fails fast, and the
        # FIRST live exhaustion flips the failing transport's label and
        # re-dispatches this ask.
        fallback = self._fallback_ask_provider()
        if fallback is not None and fallback.name in self.BALANCE_EXHAUSTED:
            raise LlmProviderError(
                f"{self.name}: provider balance exhausted and the fallback "
                f"{fallback.name} is exhausted too — no llm available")
        if fallback is not None and self.name in self.BALANCE_EXHAUSTED:
            logger.info("    [%s] balance exhausted — ask routed to %s",
                        self.name, fallback.name)
            return await fallback.ask(question, self._fallback_opts(opts),
                                      context=context)
        try:
            completion = await self._chat_complete(
                [{"role": "system", "content": opts.system or ask_system_prompt(opts.lang)},
                 {"role": "user", "content": user_content}],
                model=model, request_id=opts.request_id,
                temperature=opts.temperature)
        except LlmProviderError as e:
            if fallback is None or not is_balance_exhausted(e):
                raise
            self.BALANCE_EXHAUSTED.add(e.provider or self.name)
            logger.warning("    [%s] provider balance exhausted (%s) — "
                           "asks fall back to %s for the rest of this "
                           "process", self.name, e, fallback.name)
            return await fallback.ask(question, self._fallback_opts(opts),
                                      context=context)
        answer = completion.content.strip()
        if not answer:
            raise LlmAskError(
                f"{self.name}: chat completion returned no content "
                f"(request_id={completion.request_id})")
        logger.info("    [%s] ask model=%s chars=%d images=%d/%d "
                    "request_id=%s",
                    self.name, model, len(answer), len(images),
                    len(opts.images), completion.request_id)
        return AskResult(
            question=question, answer=answer, provider=self.name, model=model,
            request_id=completion.request_id, created=completion.created,
            usage=completion.usage)
