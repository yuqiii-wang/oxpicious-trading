"""llm_agents._core.errors — Shared provider exception type.

The single exception every llm_agents provider transport raises; the
per-agent historical names (``OnlineSearchError``,
``LlmAskError``) are aliases of this class, so existing imports and
``except`` clauses keep catching everything the shared transport raises.
"""
from __future__ import annotations

from typing import Optional


class LlmProviderError(RuntimeError):
    """Provider call failed (transport, HTTP, or API error body).

    ``status`` carries the HTTP status when one was received; ``code`` the
    provider error code (e.g. ZhiPu 1113 balance exhausted, 1701
    concurrency limit, 1702 engine unavailable, 1703 empty result);
    ``provider`` the transport label whose credential/key raised
    ("zhipu" / "tencent" — the balance-exhaustion fallback dispatches on
    it, so a search-only provider's DELEGATED chat failure marks the
    delegate's account, not the wrapper's).
    """

    def __init__(self, message: str, *, status: Optional[int] = None,
                 code: Optional[str] = None,
                 provider: Optional[str] = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.provider = provider


# The provider answers that mean the ACCOUNT is out of money — balance /
# resource pack exhausted (distinct from rate limits, which retry): ZhiPu
# signals it as HTTP 429 + error code 1113 (余额不足或无可用资源包), the
# Tencent TokenHub trial exhaustion as code 401008 / HTTP 402. These are
# the codes the balance-exhaustion fallback dispatches on.
EXHAUSTED_PROVIDER_CODES = frozenset({"1113", "401008"})
EXHAUSTED_PROVIDER_STATUSES = frozenset({402})


def is_balance_exhausted(exc: BaseException) -> bool:
    """True when *exc* is a provider account-out-of-money error — the
    signal the per-provider fallback chains (zhipu -> tencent chat,
    zhipu -> zhihu search) dispatch on. Rate limits and other API errors
    are NOT exhaustion: they keep their retry/re-raise semantics."""
    return (isinstance(exc, LlmProviderError)
            and ((exc.code is not None
                  and exc.code in EXHAUSTED_PROVIDER_CODES)
                 or (exc.status is not None
                     and exc.status in EXHAUSTED_PROVIDER_STATUSES)))


class LlmRequestBudgetExceeded(LlmProviderError):
    """One logical LLM call outran its overall WALL-CLOCK budget — the
    transport's retry ladder was terminated at *budget* seconds instead
    of playing every attempt out (the per-attempt read timeout bounds
    each try; the budget bounds the whole call).

    The caller-side contract: a request this heavy means the INPUT is
    too big for one call — terminate (done here) and REFACTOR the input
    into smaller tasks rather than retrying the same payload (the
    deep-agent planning session does exactly that: batched proposals,
    and a slimmed init message when even the first batch overruns).
    Duck-typable from layer-pure modules via the ``budget_exceeded``
    attribute (they cannot import this class without breaking
    layering)."""

    budget_exceeded = True

    def __init__(self, message: str, *, budget: float) -> None:
        super().__init__(message)
        self.budget = budget
