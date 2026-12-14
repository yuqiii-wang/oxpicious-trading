"""server_cluster.llm.batching.items — one unit of scheduled work, and
the exceptions the dispatch raises or consumes.

A request becomes one or more :class:`BatchItem` objects (an OCR image,
one System One question, a segmentation request). An item carries what
the planner needs to schedule it (:class:`ItemSpec`: its LENGTH — the
bucketing key — and its estimated device-memory cost) and the
:class:`concurrent.futures.Future` its requester awaits: the executor
resolves each item's future the moment THAT item is done, so items of
one batch complete independently and each HTTP request is answered as
soon as its own items are.
"""
from __future__ import annotations

import itertools
import uuid
from concurrent.futures import Future, InvalidStateError
from typing import Generic, Hashable, TypeVar

from pydantic import BaseModel, Field

T_payload = TypeVar("T_payload")
T_result = TypeVar("T_result")

#: Creation order — the arrival tie-breaker (two items can land on the
#: same clock tick; "oldest first" must still mean "arrived first").
_SEQUENCE = itertools.count()


class ItemSpec(BaseModel):
    """What the planner needs to know about one item to schedule it."""

    length: int = Field(
        ge=0,
        description="The bucketing key — the item's expected work in the "
        "lane's own unit (estimated prompt tokens, characters, images). "
        "Only items of one compatibility class are compared, so the unit "
        "needs no meaning across lanes.")
    cost_bytes: int = Field(
        ge=0,
        description="Estimated transient device memory to run the item "
        "(weights excluded — they are resident once the model is "
        "loaded). The VRAM budget admits items while the batch's total "
        "fits; an out-of-memory split is the safety net under a wrong "
        "estimate.")


class BatchItem(Generic[T_payload, T_result]):
    """One unit of scheduled work (see the module docstring)."""

    __slots__ = ("item_id", "lane", "key", "payload", "spec", "enqueued_at",
                 "seq", "future", "attempts", "solo")

    def __init__(self, *, lane: str, key: Hashable,
                 payload: T_payload, spec: ItemSpec,
                 enqueued_at: float) -> None:
        self.item_id = f"{lane}-{uuid.uuid4().hex[:10]}"
        #: The lane (backend kind's request surface) — the policy key.
        self.lane = lane
        #: The compatibility class INSIDE the lane: only items with equal
        #: keys may share a batch (same prompt mode, sampling, ...).
        self.key = key
        self.payload = payload
        self.spec = spec
        #: monotonic arrival time — the too-long-wait override's clock,
        #: kept across re-queues so a retried item stays as old as it is.
        self.enqueued_at = enqueued_at
        #: Creation order: the arrival tie-breaker (kept across re-queues).
        self.seq = next(_SEQUENCE)
        self.future: Future[T_result] = Future()
        self.attempts = 0
        #: Set when a multi-item batch failed as a whole: the item then
        #: always runs alone (its own failure must not sink the others).
        self.solo = False

    def __repr__(self) -> str:  # debugging aid only
        return (f"<BatchItem {self.item_id} length={self.spec.length} "
                f"attempts={self.attempts}{' solo' if self.solo else ''}>")

    @property
    def cancelled(self) -> bool:
        return self.future.cancelled()

    def done(self) -> bool:
        return self.future.done()

    def waited(self, now: float) -> float:
        return max(0.0, now - self.enqueued_at)

    def resolve(self, result: T_result) -> None:
        """Complete the item — a no-op when its requester went away."""
        if self.future.cancelled():
            return
        try:
            self.future.set_result(result)
        except InvalidStateError:
            pass

    def fail(self, exc: BaseException) -> None:
        """Fail the item — a no-op when its requester went away."""
        if self.future.cancelled():
            return
        try:
            self.future.set_exception(exc)
        except InvalidStateError:
            pass


class QueueFullError(RuntimeError):
    """The lane's queue is at ``max_pending`` — the server refuses the
    request at once (429 ``host_busy``) rather than queueing behind an
    unbounded backlog."""


class ModelOutOfMemoryError(RuntimeError):
    """One item alone did not fit in device memory — the server answers
    503 ``out_of_memory``; the batch cap was lowered first."""


class SchedulerStoppedError(RuntimeError):
    """The scheduler stopped (host shutdown) with the item still queued."""


class BatchOutOfMemory(RuntimeError):
    """SCHEDULER-INTERNAL: a batch failed on device memory — it is split
    and retried, and the lane's cap drops (never reaches a requester)."""


class BatchFailed(RuntimeError):
    """SCHEDULER-INTERNAL: a multi-item batch failed as a whole on
    something else — the items are retried alone so one bad item fails
    alone (never reaches a requester)."""
