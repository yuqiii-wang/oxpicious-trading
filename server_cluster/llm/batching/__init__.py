"""server_cluster.llm.batching — the local-model host's request
scheduler: the QUEUE every inference request enters, the POLICY that
rearranges it into batches, and the per-lane WORKERS that run them.

Isolated on purpose. This package's core (``items`` / ``queue``-in-
``scheduler`` / ``planner`` / ``vram`` / ``config``) imports neither the
host's routers, manager or backends nor torch at module load — it knows
a model only through the structural :class:`~.scheduler.LockingModel`
(one lock, one lock-held runner) and a lane only through
:class:`~.scheduler.BatchExecutor` (measure a payload, classify it, run
a batch). ``adapters`` is the ONE bridge: the per-kind executors over
the real backends (import it explicitly — the core stays importable
without them).

What it does, in one pass:

* a request becomes item(s) in its model lane's queue
  (:meth:`BatchExecutor.submit` → asyncio future per item);
* the lane's worker takes the model lock and, WITH IT HELD, forms the
  next batch from everything queued so far — length-similar items
  together, shortest bucket first, the item that has waited too long
  first (``planner``);
* the batch is admitted only while its estimated cost fits the free
  device memory (``vram``) — little free memory, one item at a time;
* each item's future completes the moment that item is done.

    BatchingService        the (model, lane) registry over one VRAM ledger
    BatchExecutor          the lane contract (spec_of / batch_key / run)
    ModelScheduler         QueuedScheduler | DirectScheduler
    BatchPlanner           the policy, pure
    BatchItem, ItemSpec    one unit of work
    BatchingConfig         the knobs (HostConfig.batching)
"""
from __future__ import annotations

from .config import BatchingConfig, LanePolicy, default_lane_policies
from .items import (BatchFailed, BatchItem, BatchOutOfMemory, ItemSpec,
                    ModelOutOfMemoryError, QueueFullError,
                    SchedulerStoppedError)
from .planner import BatchPlanner, PlannedBatch
from .scheduler import (AdmissionController, BatchContext, BatchExecutor,
                        BatchingService, DirectScheduler, LockingModel,
                        ModelScheduler, QueuedScheduler, batch_failure)
from .vram import (NullVramProbe, TorchVramProbe, VramBudget, VramProbe,
                  VramReading)

__all__ = [
    "AdmissionController", "BatchContext", "BatchExecutor", "BatchFailed",
    "BatchItem", "BatchOutOfMemory", "BatchPlanner", "BatchingConfig",
    "BatchingService", "DirectScheduler", "ItemSpec", "LockingModel",
    "LanePolicy", "ModelOutOfMemoryError", "ModelScheduler",
    "NullVramProbe", "PlannedBatch", "QueueFullError", "QueuedScheduler",
    "SchedulerStoppedError", "TorchVramProbe", "VramBudget", "VramProbe",
    "VramReading", "batch_failure", "default_lane_policies",
]
