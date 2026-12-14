"""server_cluster.llm.batching.scheduler — the per-lane dispatch worker
and the executor contract a lane fulfils.

ONE WORKER PER LANE. Its loop is a single step repeated: take the
model's lock (``LockingModel.run_locked`` — the same lifecycle lock
every inference path, the admin actions and the idle watchdog already
serialize on), and WITH THE LOCK HELD form the next batch out of
everything queued so far and run it. Forming under the lock is the
point of the rearrangement: requests keep queueing while the model is
busy, and the batch it runs next is chosen from all of them at the
moment the model is actually free — never from a snapshot taken before.

    submit(payload) ──► item ──► queue ──► [lock] form ──► executor.run
                           │                              (lock held)
                           └────────◄ item.future ◄────────┘ per item, the
                                                     moment THAT item is done

The requester awaits only its own items' futures
(:meth:`BatchExecutor.submit` returns them as asyncio futures), so a
request is answered as soon as its items complete — whatever the rest
of its batch is doing.

What the worker guarantees, whatever the executor does:

* every item taken off the queue ends resolved, failed, or re-queued;
* an item NEVER waits behind a failed one — the too-long-wait override
  picks the oldest, the device-memory draw always admits the first;
* a multi-item batch that fails as a whole is retried item by item, so
  one bad item fails alone;
* a batch that runs out of device memory is split: the lane's ceiling
  drops to half (:class:`AdmissionController`), the items go back to the
  FRONT of the queue as old as they were, and the override runs them
  next;
* the model's own failure (a load error) fails everything waiting with
  that error — the same answer each would have got alone;
* a CONTINUOUS lane (the executor opts in) drains the queue into the
  batch that is RUNNING: between decode steps its executor calls
  ``BatchContext.take_waiting`` and everything admitted is settled by
  the very same rules — success, the out-of-memory split, or the solo
  retry — exactly like the items the dispatch formed;
* the idle watchdog never offloads a model that has a request waiting
  (a submit stamps the model as in use).

:class:`DirectScheduler` is the ``batching.enabled: false`` dispatch —
every request alone, at once, on the request's own threadpool thread:
the pre-scheduler behavior behind the same interface.
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from abc import ABC, abstractmethod
from contextlib import AbstractContextManager
from typing import (Callable, ClassVar, Generic, Hashable, List, Optional,
                    Protocol, Sequence, TypeVar, runtime_checkable)

from .config import BatchingConfig
from .items import (BatchFailed, BatchItem, BatchOutOfMemory, ItemSpec,
                    ModelOutOfMemoryError, QueueFullError,
                    SchedulerStoppedError)
from .planner import BatchPlanner, PlannedBatch, draw_within
from .vram import (NullVramProbe, TorchVramProbe, VramBudget, VramProbe,
                   gib, is_out_of_memory, release_device_cache)

logger = logging.getLogger(__name__)

T_payload = TypeVar("T_payload")
T_result = TypeVar("T_result")
T_return = TypeVar("T_return")


@runtime_checkable
class LockingModel(Protocol):
    """What the scheduler needs from the model a lane serves: its
    lifecycle lock, the lock-held runner and the use stamp
    (``backends.base.ModelBackend`` is the implementation — named here
    structurally so the scheduling core imports no backend)."""

    @property
    def lock(self) -> threading.Lock:
        """The per-model lifecycle lock."""

    def run_locked(self, fn: Callable[[], T_return]) -> T_return:
        """Run ``fn`` under the lock with the weights ensured loaded."""

    def touch(self) -> None:
        """Stamp `last use = now` (restarts the idle-offload countdown)."""


def batch_failure(exc: BaseException) -> Exception:
    """Classify a batch-wide failure for the scheduler: a device
    out-of-memory becomes :class:`BatchOutOfMemory` (the allocator's
    cache is released first — the split retry claims the same memory
    again), anything else :class:`BatchFailed`."""
    if is_out_of_memory(exc):
        release_device_cache()
        return BatchOutOfMemory(str(exc))
    return BatchFailed(repr(exc))


class BatchContext:
    """What a running batch may consult (the model lock is held)."""

    def __init__(self, budget: VramBudget, probe: VramProbe,
                 own_reservation: int = 0, *,
                 take_waiting: Optional[Callable[
                     [int, Optional[int]],
                     List[BatchItem[Hashable, Hashable]]]] = None,
                 lane_cap: int = 1) -> None:
        self._budget = budget
        self._probe = probe
        self._own = own_reservation
        self._take = take_waiting
        self._holds: List[AbstractContextManager] = []
        #: The items take_waiting admitted into the running batch — the
        #: scheduler settles them with the batch it formed (success, the
        #: out-of-memory split, or the solo retry).
        self.admitted: List[BatchItem[Hashable, Hashable]] = []
        #: The lane's effective batch cap (the configured ∩ the learned).
        self.lane_cap = max(1, int(lane_cap))

    def available_bytes(self) -> Optional[int]:
        """Free device memory the batch may still grow into — its own
        reservation not deducted (that memory IS this batch's);
        ``None`` where no device memory is budgeted."""
        return None if self._probe.read() is None else (
            self._budget.available_bytes(self._probe) + self._own)

    def take_waiting(self, limit: int
                     ) -> List[BatchItem[Hashable, Hashable]]:
        """Admit up to ``limit`` compatible waiting items into the
        RUNNING batch (a continuous lane's hook — its executor calls
        this between decode steps; the dispatch side owns the lane, the
        batch key, the cap and the memory draw). Empty when the dispatch
        is direct (nothing to drain from)."""
        if self._take is None or limit <= 0:
            return []
        items = self._take(limit, self.available_bytes())
        self.admitted.extend(items)
        return items

    def hold(self, cost_bytes: int) -> None:
        """Extend the batch's device-memory reservation over items it
        admitted (the formed batch's reservation does not cover them) —
        what take_waiting admitted counts against the budget from here
        to the end of the run."""
        if cost_bytes > 0:
            reservation = self._budget.reserve(cost_bytes)
            reservation.__enter__()
            self._holds.append(reservation)

    def release(self) -> None:
        """Exit every hold — the scheduler calls this whatever the run
        did, so the ledger cannot leak."""
        while self._holds:
            self._holds.pop().__exit__(None, None, None)


class BatchExecutor(ABC, Generic[T_payload, T_result]):
    """The one thing a lane gives the scheduler: how to measure a
    payload, which payloads may share a batch, and how to run one.

    The executor knows the scheduling core only through
    :class:`BatchItem` (resolve / fail its futures) and
    :class:`BatchContext` — never the queue, the planner or the worker.
    """

    #: The lane — the backend kind's request surface; the policy key.
    lane: ClassVar[str]

    def __init__(self) -> None:
        self._scheduler: Optional[ModelScheduler[T_payload, T_result]] = None

    # ------------------------------------------------------------ abstract
    @abstractmethod
    def spec_of(self, payload: T_payload) -> ItemSpec:
        """Length + cost of one payload. Runs on the REQUESTER's thread
        at submit: cheap, CPU-only — no model, no lock."""

    @abstractmethod
    def batch_key(self, payload: T_payload) -> Hashable:
        """The compatibility class INSIDE the lane: only equal keys may
        share a batch (same prompt mode, sampling, ...)."""

    @abstractmethod
    def run(self, items: Sequence[BatchItem[T_payload, T_result]],
            context: BatchContext) -> None:
        """Run ONE batch, the model lock held and the weights loaded.
        Resolve each item's future the moment that item is done.

        * An item's OWN failure (an undecodable image, ...) fails that
          item alone — never the batch;
        * a failure of the batch as a whole propagates: raise
          ``batch_failure(exc)`` (a device out-of-memory is split and
          retried, anything else is retried item by item);
        * a single-item batch may simply let the exception go.
        """

    # ------------------------------------------------------------------ api
    def attach(self, scheduler: "ModelScheduler[T_payload, T_result]"
               ) -> None:
        """Bind the dispatch strategy (the batching service's job)."""
        self._scheduler = scheduler

    def submit(self, payload: T_payload) -> asyncio.Future[T_result]:
        """Queue one payload; the future its requester awaits (call from
        the event loop's thread). Raises :class:`QueueFullError` when
        the lane's queue is at its cap."""
        if self._scheduler is None:
            raise RuntimeError(
                f"{type(self).__name__} is not registered with a "
                f"batching service")
        return self._scheduler.submit(payload)

    def submit_many(self, payloads: Sequence[T_payload]
                    ) -> list[asyncio.Future[T_result]]:
        """A REQUEST's items, entered together (see
        :meth:`QueuedScheduler.enqueue_many`); their futures, in order."""
        if self._scheduler is None:
            raise RuntimeError(
                f"{type(self).__name__} is not registered with a "
                f"batching service")
        return self._scheduler.submit_many(payloads)

    def stats(self) -> dict[str, object]:
        return self._scheduler.stats() if self._scheduler is not None else {}


class ModelScheduler(ABC, Generic[T_payload, T_result]):
    """A lane's dispatch strategy — how ``submit`` turns a payload into
    a future. Two implementations: queued (the scheduler) and direct
    (the kill-switch)."""

    def __init__(self, executor: BatchExecutor[T_payload, T_result],
                 backend: LockingModel) -> None:
        self._executor = executor
        self._backend = backend

    def _item(self, payload: T_payload) -> BatchItem[T_payload, T_result]:
        return BatchItem(
            lane=self._executor.lane, key=self._executor.batch_key(payload),
            payload=payload, spec=self._executor.spec_of(payload),
            enqueued_at=time.monotonic())

    @abstractmethod
    def submit(self, payload: T_payload) -> asyncio.Future[T_result]:
        """Queue (or run) one payload; the future its requester awaits."""

    def submit_many(self, payloads: Sequence[T_payload]
                    ) -> list[asyncio.Future[T_result]]:
        """A REQUEST's items (several questions, several images). The
        default submits one by one; the queued scheduler overrides it to
        enter them as one unit."""
        return [self.submit(payload) for payload in payloads]

    def start(self) -> None:
        """Begin dispatching (idempotent)."""

    def stop(self) -> None:
        """Stop dispatching; nothing queued may be left unanswered."""

    def stats(self) -> dict[str, object]:
        return {}


class QueuedScheduler(ModelScheduler[T_payload, T_result]):
    """The dispatch worker (see the module docstring)."""

    def __init__(self, executor: BatchExecutor[T_payload, T_result],
                 backend: LockingModel, *, name: str,
                 config: BatchingConfig, budget: VramBudget,
                 probe: VramProbe,
                 clock: Callable[[], float] = time.monotonic) -> None:
        super().__init__(executor, backend)
        self._name = name
        self._planner = BatchPlanner(config)
        self._admission = AdmissionController(config.oom_recover_batches)
        self._max_pending = config.max_pending
        self._budget = budget
        self._probe = probe
        self._clock = clock
        self._cond = threading.Condition()
        self._queue: list[BatchItem[T_payload, T_result]] = []
        self._halt = threading.Event()
        self._thread: threading.Thread | None = None
        self._counters = {"submitted": 0, "batches": 0, "items": 0,
                          "largest_batch": 0, "starved": 0,
                          "oom_splits": 0, "solo_retries": 0,
                          "admitted": 0, "max_wait_ms": 0, "aborted": 0}

    # ------------------------------------------------------------------ api
    def submit(self, payload: T_payload) -> asyncio.Future[T_result]:
        return asyncio.wrap_future(self.enqueue(payload).future)

    def submit_many(self, payloads: Sequence[T_payload]
                    ) -> list[asyncio.Future[T_result]]:
        return [asyncio.wrap_future(item.future)
                for item in self.enqueue_many(payloads)]

    def enqueue(self, payload: T_payload) -> BatchItem[T_payload, T_result]:
        return self.enqueue_many([payload])[0]

    def enqueue_many(self, payloads: Sequence[T_payload]
                     ) -> list[BatchItem[T_payload, T_result]]:
        """Put a REQUEST's items on the lane's queue as ONE unit: they
        are appended under a single lock hold, so the worker never forms
        a batch around part of a request — its items reach the planner
        together and batch together. Thread-safe, no event loop needed
        (``submit`` is this plus the asyncio bridge). All-or-nothing at
        the queue cap: :class:`QueueFullError` and nothing entered."""
        items = [self._item(payload) for payload in payloads]
        with self._cond:
            if self._halt.is_set():
                raise SchedulerStoppedError(
                    "local model host: the scheduler is stopping")
            if len(self._queue) + len(items) > self._max_pending:
                raise QueueFullError(
                    f"local model host: {self._name} has "
                    f"{len(self._queue)} request(s) waiting and this one "
                    f"needs {len(items)} more (the cap is "
                    f"{self._max_pending}) — retry later")
            self._queue.extend(items)
            self._counters["submitted"] += len(items)
            self._cond.notify_all()
        # A queued request is use: the idle watchdog must not offload the
        # model under it while the worker waits for the lock.
        self._backend.touch()
        return items

    def start(self) -> None:
        with self._cond:
            if self._thread is not None:
                return
            self._halt.clear()
            self._thread = threading.Thread(
                target=self._run, name=f"lmh-batch-{self._name}",
                daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._halt.set()
        with self._cond:
            self._cond.notify_all()
        self._abort_waiting(SchedulerStoppedError(
            "local model host: the scheduler stopped before the request "
            "ran"))

    def stats(self) -> dict[str, object]:
        lane = self._executor.lane
        with self._cond:
            out: dict[str, object] = dict(self._counters)
            out["queued"] = len(self._queue)
        out["lane_cap"] = self._lane_cap(lane)
        return out

    # ---------------------------------------------------------------- worker
    def _run(self) -> None:
        while not self._halt.is_set():
            with self._cond:
                while not self._queue and not self._halt.is_set():
                    self._cond.wait(0.5)
                if self._halt.is_set():
                    return
            try:
                self._backend.run_locked(self._dispatch_locked)
            except Exception as exc:  # noqa: BLE001 — the model itself
                # failed before a batch formed (a load error): every
                # waiting item gets that answer, as it would have alone.
                self._abort_waiting(exc)

    def _dispatch_locked(self) -> None:
        """One dispatch, the model lock held and the weights loaded:
        form the batch from everything queued so far, run it, settle
        every item taken."""
        with self._cond:
            waiting = [item for item in self._queue if not item.cancelled]
            self._queue = waiting  # a cancelled item is dropped here
            if not waiting:
                return
            plan = self._planner.form(
                waiting, self._clock(), lane_caps=self._admission.caps(),
                available_bytes=self._budget.available_bytes(self._probe))
            for item in plan.items:
                self._queue.remove(item)
            self._note_dispatch(plan)
        self._run_batch(plan)

    def _run_batch(self, plan: PlannedBatch) -> None:
        items = list(plan.items)
        cost = sum(item.spec.cost_bytes for item in items)
        context = BatchContext(
            self._budget, self._probe, cost,
            take_waiting=self._admissions(plan.lane, plan.key),
            lane_cap=self._lane_cap(plan.lane))
        failure: Optional[BaseException] = None
        try:
            with self._budget.reserve(cost):
                self._executor.run(
                    items, context)
        except Exception as exc:  # noqa: BLE001 — the batch failed as a whole
            # An executor's own classification stands; anything else is
            # classified here (a raw device OOM is a split, not a retry).
            failure = (exc if isinstance(exc, (BatchOutOfMemory, BatchFailed))
                       else batch_failure(exc))
            if failure is not exc:
                failure.__cause__ = exc
        finally:
            context.release()
        items.extend(context.admitted)
        if isinstance(failure, BatchOutOfMemory):
            self._on_out_of_memory(plan.lane, items)
            return
        if failure is not None:
            self._on_batch_failed(plan.lane, items, failure)
            return
        grown = self._admission.note_clean(
            plan.lane, len(plan.items), self._planner.policy(plan.lane).max_batch)
        if grown is not None:
            logger.info("local model host: %s — clean batches at the cap: "
                        "lane %s batch ceiling back up to %d",
                        self._name, plan.lane, grown)
        for item in items:
            if not item.done():
                item.fail(RuntimeError(
                    f"{type(self._executor).__name__} left an item "
                    f"unresolved"))

    def _on_out_of_memory(self, lane: str,
                          items: Sequence[BatchItem[T_payload, T_result]]
                          ) -> None:
        ceiling = self._admission.note_oom(lane, len(items))
        pending = [item for item in items if not item.done()]
        if len(items) == 1 or not pending:
            for item in pending:
                item.fail(ModelOutOfMemoryError(
                    f"local model host: {self._name} ran out of device "
                    f"memory on a single request (free budget "
                    f"{gib(self._budget.available_bytes(self._probe))})"))
            self._bump("oom_splits")
            logger.warning(
                "local model host: %s — a single request ran out of "
                "device memory; lane %s stays capped at %d", self._name,
                lane, ceiling)
            return
        self._bump("oom_splits")
        logger.warning(
            "local model host: %s — a %d-item batch ran out of device "
            "memory; splitting and retrying (lane %s capped at %d until "
            "%d clean batches at the cap)", self._name, len(items),
            lane, ceiling, self._admission.recover_batches)
        self._requeue(pending)

    def _on_batch_failed(self, lane: str,
                         items: Sequence[BatchItem[T_payload, T_result]],
                         failure: BaseException) -> None:
        """A batch failed as a whole on something other than device
        memory: several items go back to run ALONE (so only a bad item
        fails); one item fails with the executor's original error."""
        pending = [item for item in items if not item.done()]
        if len(items) == 1 or not pending:
            for item in pending:
                item.fail(failure.__cause__ or failure)
            return
        self._bump("solo_retries")
        logger.warning(
            "local model host: %s — a %d-item batch failed as a whole "
            "(%r); retrying its items alone so only a bad item fails",
            self._name, len(items), failure.__cause__ or failure)
        self._requeue(pending, solo=True)

    # ------------------------------------------------------------- settling
    def _lane_cap(self, lane: str) -> int:
        """The lane's effective batch cap: the configured policy under
        the learned out-of-memory ceiling."""
        policy = self._planner.policy(lane).max_batch
        return min(policy, self._admission.caps().get(lane, policy))

    def _admissions(self, lane: str, key: Hashable
                    ) -> Callable[[int, Optional[int]],
                                  List[BatchItem[T_payload, T_result]]]:
        """The running batch's admission hook (a continuous lane's
        executor calls ``BatchContext.take_waiting`` between decode
        steps): the OLDEST compatible items first — same lane, same
        batch key, never a solo-flagged retry — while their estimated
        cost fits what is free, up to the limit asked (the executor asks
        for the room the cap leaves). The admitted items are settled
        with the batch that took them."""
        def take(limit: int,
                 available_bytes: Optional[int]
                 ) -> List[BatchItem[T_payload, T_result]]:
            if limit <= 0:
                return []
            with self._cond:
                if not self._queue:
                    return []
                matching = [item for item in self._queue
                            if not item.cancelled and not item.solo
                            and item.lane == lane and item.key == key]
                drawn = draw_within(matching[:limit], available_bytes)
                for item in drawn:
                    self._queue.remove(item)
                self._counters["admitted"] += len(drawn)
            if drawn:
                logger.info(
                    "local model host: %s admitted %d waiting request(s) "
                    "into the running batch (lane=%s)", self._name,
                    len(drawn), lane)
            return drawn
        return take

    def _requeue(self, items: Sequence[BatchItem[T_payload, T_result]],
                 *, solo: bool = False) -> None:
        """Put items back at the FRONT — they are the oldest — as old as
        they were (the too-long-wait override runs them next)."""
        with self._cond:
            for item in items:
                item.attempts += 1
                item.solo = item.solo or solo
            self._queue[0:0] = list(items)
            self._cond.notify_all()

    def _abort_waiting(self, exc: BaseException) -> None:
        """Fail everything still queued with one exception — the model
        itself failed to serve, or the scheduler is stopping."""
        with self._cond:
            waiting, self._queue = self._queue, []
            self._counters["aborted"] += len(waiting)
        for item in waiting:
            item.fail(exc)
        if waiting:
            logger.warning(
                "local model host: %s — %d queued request(s) failed "
                "before running (%r)", self._name, len(waiting), exc)

    def _note_dispatch(self, plan: PlannedBatch) -> None:
        waited_ms = int(plan.waited_s * 1000)
        with self._cond:
            counters = self._counters
            counters["batches"] += 1
            counters["items"] += len(plan.items)
            counters["largest_batch"] = max(
                int(counters["largest_batch"]), len(plan.items))
            counters["max_wait_ms"] = max(
                int(counters["max_wait_ms"]), waited_ms)
            counters["starved"] += int(plan.starved)
        line = ("local model host: %s dispatch lane=%s items=%d "
                "bucket=%d@<=%d starved=%s waited=%dms")
        args = (self._name, plan.lane, len(plan.items), plan.bucket_size,
                plan.bucket_length, plan.starved, waited_ms)
        # INFO only when the dispatch shows the policy at work: a real
        # batch, or the too-long-wait override running ONE item ahead of
        # shorter work on a lane that could have batched it. A
        # single-item lane under load is "starved" on every dispatch —
        # that is plain oldest-first service, not news (563 such lines
        # in three minutes on the resident host, 2026-12-03).
        can_batch = self._planner.policy(plan.lane).max_batch > 1
        if len(plan.items) > 1 or (plan.starved and can_batch):
            logger.info(line, *args)
        else:
            logger.debug(line, *args)

    def _bump(self, counter: str) -> None:
        self._counters_add(counter, 1)

    def _counters_add(self, counter: str, delta: int) -> None:
        with self._cond:
            self._counters[counter] += delta


class DirectScheduler(ModelScheduler[T_payload, T_result]):
    """The ``batching.enabled: false`` dispatch — the pre-scheduler
    behavior: every request runs ALONE, at once, on the request's own
    threadpool thread under the model lock (``asyncio.to_thread`` of a
    single-item batch)."""

    def __init__(self, executor: BatchExecutor[T_payload, T_result],
                 backend: LockingModel, *, budget: VramBudget,
                 probe: Optional[VramProbe] = None) -> None:
        super().__init__(executor, backend)
        self._budget = budget
        self._probe = probe if probe is not None else NullVramProbe()

    def submit(self, payload: T_payload) -> asyncio.Future[T_result]:
        item = self._item(payload)
        asyncio.get_running_loop().run_in_executor(None, self._serve, item)
        return asyncio.wrap_future(item.future)

    def _serve(self, item: BatchItem[T_payload, T_result]) -> None:
        try:
            self._backend.run_locked(
                lambda: self._executor.run([item], BatchContext(
                    self._budget, self._probe)))
        except Exception as exc:  # noqa: BLE001 — the item's own answer
            item.fail(ModelOutOfMemoryError(str(exc))
                      if is_out_of_memory(exc) else exc)
        if not item.done():
            item.fail(RuntimeError(
                f"{type(self._executor).__name__} left an item unresolved"))


class AdmissionController:
    """The out-of-memory ladder's memory. The VRAM estimate decides a
    batch's size; when the estimate is wrong and a batch runs out of
    device memory, the lane's ceiling drops to half — the ONE thing
    guaranteed to fit where n did not — and climbs back one step after
    ``recover_batches`` clean batches at the ceiling (so a lane squeezed
    by a cudf pipeline recovers when the memory comes back)."""

    def __init__(self, recover_batches: int) -> None:
        self.recover_batches = max(1, int(recover_batches))
        self._caps: dict[str, int] = {}
        self._clean: dict[str, int] = {}
        self._lock = threading.Lock()

    def caps(self) -> dict[str, int]:
        """The lanes' learned ceilings (absent = never hit the limit)."""
        with self._lock:
            return dict(self._caps)

    def note_oom(self, lane: str, size: int) -> int:
        """An n-item batch ran out of memory: the lane's ceiling drops
        to n // 2 (at least 1). Returns the new ceiling."""
        with self._lock:
            ceiling = min(self._caps.get(lane, size), max(1, size // 2))
            self._caps[lane] = ceiling
            self._clean[lane] = 0
            return ceiling

    def note_clean(self, lane: str, size: int, configured: int
                   ) -> Optional[int]:
        """A batch ran clean: after ``recover_batches`` clean batches AT
        the ceiling it grows one step (up to the configured max) — the
        returned value is the new ceiling, None while nothing changed."""
        with self._lock:
            ceiling = self._caps.get(lane)
            if ceiling is None:
                return None
            if size < ceiling:
                self._clean[lane] = 0  # a partial batch proves nothing
                return None
            streak = self._clean.get(lane, 0) + 1
            if streak >= self.recover_batches and ceiling < configured:
                ceiling += 1
                self._caps[lane] = ceiling
                self._clean[lane] = 0
                return ceiling
            self._clean[lane] = streak
            return None


class _StatsSource(Protocol):
    """What the service needs from a registered scheduler."""

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def stats(self) -> dict[str, object]: ...


class BatchingService:
    """The host's ONE batching facade: the (model, lane) → scheduler
    registry over one shared device-memory ledger. ``register`` binds an
    executor to its model (the choice of queued or direct dispatch is
    made here alone); a registration after :meth:`start` starts at
    once."""

    def __init__(self, config: BatchingConfig, *,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._config = config
        self._clock = clock
        self._budget = VramBudget(int(config.vram_margin_gib * 2 ** 30))
        self._schedulers: dict[tuple[str, str], _StatsSource] = {}
        self._running = False

    @property
    def budget(self) -> VramBudget:
        return self._budget

    def register(self, model_id: str,
                 executor: BatchExecutor[T_payload, T_result],
                 backend: LockingModel, *, device: str = "cpu"
                 ) -> ModelScheduler[T_payload, T_result]:
        key = (model_id, executor.lane)
        if key in self._schedulers:
            raise ValueError(
                f"{model_id}/{executor.lane} is already registered")
        scheduler: ModelScheduler[T_payload, T_result]
        if self._config.enabled:
            probe: VramProbe = (TorchVramProbe()
                                if device.startswith("cuda")
                                else NullVramProbe())
            scheduler = QueuedScheduler(
                executor, backend, name=f"{model_id}/{executor.lane}",
                config=self._config, budget=self._budget, probe=probe,
                clock=self._clock)
        else:
            scheduler = DirectScheduler(executor, backend,
                                        budget=self._budget)
        self._schedulers[key] = scheduler
        executor.attach(scheduler)
        if self._running:
            scheduler.start()
        return scheduler

    def start(self) -> None:
        self._running = True
        for scheduler in self._schedulers.values():
            scheduler.start()

    def stop(self) -> None:
        self._running = False
        for scheduler in self._schedulers.values():
            scheduler.stop()

    def stats(self) -> dict[str, dict[str, dict[str, object]]]:
        """model_id → lane → the scheduler's counters."""
        out: dict[str, dict[str, dict[str, object]]] = {}
        for (model_id, lane), scheduler in self._schedulers.items():
            out.setdefault(model_id, {})[lane] = scheduler.stats()
        return out

    def keys(self) -> list[tuple[str, str]]:
        """The registered (model_id, lane) pairs."""
        return list(self._schedulers)
