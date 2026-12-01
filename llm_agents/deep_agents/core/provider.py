"""llm_agents.deep_agents.core.provider — ZhiPu chat completions with tools.

Same endpoint as ``llm_agents.llm_ask.providers.zhipu`` (``POST
https://open.bigmodel.cn/api/paas/v4/chat/completions``, Bearer auth)
minus that package's no-tools contract: here the payload CARRIES the
``tools`` declarations, so the model can answer with ``tool_calls``
(OpenAI-style function calling: each call is
``{"id", "type": "function", "function": {"name", "arguments": "<json>"}}``).
The raw assistant message dict — ``content`` and/or ``tool_calls`` —
is returned as-is; the agent loop interprets it.
"""
from __future__ import annotations

import uuid
from typing import Any, Dict, Optional, Sequence

from llm_agents._core.base import BaseLlmProvider
from llm_agents._core.errors import LlmProviderError
from llm_agents.deep_agents.limits import run_limits


class ZhipuChatProvider(BaseLlmProvider):
    """ZhiPu BigModel chat provider whose replies may carry tool_calls.

    Every request carries a per-request OUTPUT ceiling (``max_tokens``):
    no single reply — runaway synthesis, degenerate repetition, a model
    stuck re-emitting its context — can grow unbounded. It is a LOOSE
    guard, not a length prescription (a full research finding is
    ~2-4k tokens; the default leaves multiples of headroom). It rides
    the provider instance, so every caller through it (the agent loop,
    each spawned child, the planner session) is capped identically.

    The ceiling resolves PER REQUEST: an explicit ctor
    ``max_output_tokens`` pins it; otherwise the static deep_agent_config's
    ``max_output_tokens`` applies (limits.run_limits() — config edits
    take effect without restarting the daemon; the class constant is
    the fail-soft default).

    The MODEL is never hardcoded (2026-11-27 — the DEFAULT_MODEL class
    constants are gone): an explicit ctor ``model`` (the active
    secret_config row's model_name, injected at agent start) pins it;
    otherwise the secrets registry resolves the newest active llm row
    OF THIS PROVIDER'S label at construction
    (``_core.secret_config.get_default_model`` — the is_default row
    first). No model anywhere → the FIRST request raises (set the
    credential on the Config → Secrets tab, or pass a model).
    """

    name = "zhipu"
    API_KEY_ENV_VARS = ("GLM_ONLINE_SEARCH_KEY", "ZHIPU_API_KEY",
                        "BIGMODEL_API_KEY")

    CHAT_URL = "https://open.bigmodel.cn/api/paas/v4/chat/completions"
    # ONE attempt's HTTP read timeout — 2026-11-08 live probe: the plan
    # proposal's first batch (big system + data block, reasoning
    # generation) regularly exceeds 120s at provider peak latency and
    # died 3x (deterministic re-read of the same prompt), degrading the
    # run to no-plan; 300s matches the documented default budget
    # (run_limits().llm_request_timeout_sec 300s/600s bounds the whole
    # ladder, so the 3-attempt shrink still caps total wall time).
    chat_timeout = 300.0
    # The default per-request output ceiling (see class docstring).
    DEFAULT_MAX_TOKENS = 8192

    def __init__(self, *, api_key: Optional[str] = None,
                 max_attempts: int = 3,
                 max_output_tokens: Optional[int] = None,
                 api_url: Optional[str] = None,
                 model: Optional[str] = None,
                 label: Optional[str] = None) -> None:
        # ``label`` = the configured provider type (the static.secret_config
        # row's ext_llm_provider label resolved at agent start) — the audit
        # rows record WHICH type served the tokens instead of the class
        # constant ("dummy" test/sim runs stop reading as "zhipu").
        super().__init__(api_key=api_key, max_attempts=max_attempts,
                         audit_name=label)
        # None = resolve per request from the static deep_agent_config
        # (run_limits().max_output_tokens); an explicit value pins it.
        self.max_output_tokens = (
            None if max_output_tokens is None
            else max(1, int(max_output_tokens)))
        # The chat endpoint: an explicit api_url (the static.llm_config
        # row's endpoint, injected at agent start) overrides the class
        # default; blank/None keeps CHAT_URL.
        self.chat_url = (api_url if api_url and api_url.strip()
                         else self.CHAT_URL)
        # The chat model: explicit wins, else the secrets registry's
        # newest active llm row for the CONFIGURED label (the class's
        # own name when unlabeled). None = no row names a model — the
        # first request raises (chat_complete).
        self.default_model = (model if model and str(model).strip()
                              else self._resolve_default_model(label))

    def _resolve_default_model(self, label: Optional[str]) -> Optional[str]:
        from llm_agents._core.secret_config import get_default_model

        return get_default_model((label or "").strip().lower() or self.name)

    async def chat_complete(
        self, messages: Sequence[Dict[str, Any]], *,
        model: Optional[str] = None,
        tools: Optional[Sequence[Dict[str, Any]]] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> Dict[str, Any]:
        """One chat completion; returns the assistant ``message`` dict.

        Args:
            messages: the running conversation (system / user /
                assistant / tool messages, OpenAI roles).
            model: model id (the ctor-resolved default when None —
                explicit ctor model, else the secrets registry's row
                for this provider).
            tools: chat-completion tool declarations (the McpToolClient
                schemas); None sends no ``tools`` key.
            temperature: sampling temperature within [0, 1].
            max_tokens: per-request output ceiling — the provider's
                ``max_output_tokens`` when None.

        Returns:
            ``choices[0].message`` — ``{"role": "assistant",
            ``content": str | None, "tool_calls": [...] | None}``.
        """
        resolved_model = model or self.default_model
        if not resolved_model:
            raise LlmProviderError(
                f"{self.name}: no chat model resolved — pass a model "
                f"explicitly, or set an active llm row for this provider "
                f"in static.secret_config (Config → Secrets tab).")
        payload: Dict[str, Any] = {
            "model": resolved_model,
            "messages": list(messages),
            "stream": False,
            "request_id": str(uuid.uuid4()),
            "max_tokens": (max(1, int(max_tokens)) if max_tokens is not None
                           else (self.max_output_tokens
                                 if self.max_output_tokens is not None
                                 else run_limits().max_output_tokens)),
        }
        if tools:
            payload["tools"] = list(tools)
        if temperature is not None:
            payload["temperature"] = temperature
        # The per-request WALL-CLOCK budget (the run limits'
        # llm_request_timeout_sec — default 300s): the transport's
        # retry ladder terminates at the budget, each attempt's read
        # timeout shrinking to the remainder. Resolved per request like
        # the output ceiling — config edits apply without a restart.
        # The caller-side contract of an overrun: the input is too
        # heavy for one call; refactor it into smaller tasks (never
        # resend the same payload hoping for a faster round).
        data = await self._post_json_async(
            self.chat_url, payload,
            timeout=self.chat_timeout,
            budget=run_limits().llm_request_timeout_sec)
        choices = data.get("choices") or []
        message = (choices[0].get("message") or {}
                   if isinstance(choices[0], dict) else {})
        if not isinstance(message, dict):
            message = {}
        # Surface WHY the reply ended (2026-11-13, run-4597f052): a
        # reply that hit the per-request output ceiling MID tool-call
        # ships a cut arguments string — the loop's tool seam reads
        # this key to teach the model the CAUSE ("hit max tokens")
        # instead of a bare JSON error, so it resends the same call
        # with shorter arguments instead of guessing. Fail-soft: a
        # provider shape without finish_reason simply omits the key.
        finish = (choices[0].get("finish_reason")
                  if isinstance(choices[0], dict) else None)
        if finish:
            message["finish_reason"] = str(finish)
        return message


class TencentChatProvider(ZhipuChatProvider):
    """Tencent chat provider — the SAME OpenAI-compatible
    transport (Bearer auth, ``model`` / ``messages`` / optional
    ``tools``), pointed at the Tencent TokenHub unified MaaS gateway
    (hunyuan models served alongside the other TokenHub families, one
    key and one bill). Everything — key resolution, the retry ladder,
    the per-request output ceiling, the model resolution from the
    secrets registry — is inherited; only the identity (audit label +
    env chain) and the built-in endpoint differ. The seeded DEFAULT
    llm secret_config row (is_default) is this provider's: hy4-flash
    is the general chat lane's model until a credential edit says
    otherwise."""

    name = "tencent"
    API_KEY_ENV_VARS = ("HUNYUAN_API_KEY", "TENCENT_HUNYUAN_API_KEY",
                        "TOKENHUB_API_KEY")

    CHAT_URL = "https://tokenhub.tencentmaas.com/v1/chat/completions"
