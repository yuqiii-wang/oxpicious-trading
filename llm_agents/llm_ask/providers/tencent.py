"""llm_agents.llm_ask.providers.tencent — Tencent plain chat provider.

The SAME plain chat contract as :mod:`.zhipu` (no tools ever attached,
``choices[0].message.content`` normalized into the ``ChatCompletion``)
over the Tencent TokenHub unified MaaS gateway's OpenAI-compatible
surface: ``POST https://tokenhub.tencentmaas.com/v1/chat/completions``
(Bearer auth) with ``model`` / ``messages`` / ``stream: false``. Only
the identity (audit label + env chain) and the built-in endpoint
differ — the transport, the model resolution (the secrets registry's
newest active llm row of the ``tencent`` label — the seeded DEFAULT
general chat row: hy4-flash) and the answer normalization are
inherited.
"""
from __future__ import annotations

from llm_agents.llm_ask.providers.zhipu import ZhipuLlmAskProvider


class TencentLlmAskProvider(ZhipuLlmAskProvider):
    """Tencent TokenHub implementation (tokenhub.tencentmaas.com,
    the hy4 chat models)."""

    name = "tencent"
    API_KEY_ENV_VARS = ("HUNYUAN_API_KEY", "TENCENT_HUNYUAN_API_KEY",
                        "TOKENHUB_API_KEY")
    # The fallback CHAIN ends here: tencent is the terminal fallback
    # (zhipu -> tencent) — no self-fallback inherited from the zhipu
    # class; an exhausted tencent fails the ask outright.
    FALLBACK_PROVIDER_NAME = None

    CHAT_URL = "https://tokenhub.tencentmaas.com/v1/chat/completions"
