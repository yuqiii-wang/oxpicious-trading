"""server_cluster.llm.batching.planner — the scheduling policy.

Pure: (the waiting items, the clock, the caps, the free device memory)
→ the next batch. No threads, no model, no torch — the two rules the
host's request scheduling is about live here and are checked without
either (``temp_scripts/verify_lm_host_batching.py``):

REARRANGEMENT INTO LENGTH-SIMILAR BATCHES. The waiting items split by
compatibility class (same lane, same batch key — items that may share
one forward), and each class splits into LENGTH BUCKETS: the items
sorted by length, swept into runs whose longest member is at most
``bucket_ratio`` times the run's shortest. A batch is drawn from ONE
bucket, oldest first — so the batch the model runs next is whatever
similar-length work has accumulated, not whatever happened to arrive
first. Among the buckets that could go next the SHORTEST goes first.

THE TOO-LONG-WAIT OVERRIDE. Shortest-first alone would let a steady
stream of short requests keep a long one waiting forever. So when the
OLDEST waiting item has already waited ``max_queue_wait_s``, the next
batch is drawn from THAT item's bucket whatever its length — and if no
similar-length item is waiting beside it, that batch is the one item
alone.

Device memory bounds the draw: items are admitted oldest-first while
the batch's estimated cost fits the free budget (the first item always
is — a single item that truly does not fit fails alone, after the cap
was lowered; it never blocks the items behind it).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Hashable, Iterator, Mapping, Optional, Sequence

from .config import BatchingConfig, LanePolicy
from .items import BatchItem


@dataclass(frozen=True)
class _Bucket:
    """One compatibility class's items of similar length, oldest first."""

    lane: str
    key: Hashable
    items: tuple[BatchItem, ...]
    length: int  # the bucket's LONGEST item


class PlannedBatch:
    """The planner's decision for one dispatch."""

    __slots__ = ("items", "lane", "key", "starved", "bucket_size",
                 "bucket_length", "waited_s")

    def __init__(self, *, items: Sequence[BatchItem], lane: str,
                 key: Hashable, starved: bool, bucket_size: int,
                 bucket_length: int, waited_s: float) -> None:
        #: The items to run, oldest first.
        self.items: tuple[BatchItem, ...] = tuple(items)
        self.lane = lane
        self.key = key
        #: True = the too-long-wait override chose this batch.
        self.starved = starved
        #: The bucket's full size (before the batch cap / the VRAM draw).
        self.bucket_size = bucket_size
        self.bucket_length = bucket_length
        #: How long the oldest waiting item had waited.
        self.waited_s = waited_s

    def __repr__(self) -> str:  # debugging aid only
        return (f"<PlannedBatch {self.lane} items={len(self.items)} "
                f"bucket={self.bucket_size}@<= {self.bucket_length} "
                f"starved={self.starved}>")


class BatchPlanner:
    """The scheduling policy (see the module docstring)."""

    def __init__(self, config: BatchingConfig) -> None:
        self._config = config

    def policy(self, lane: str) -> LanePolicy:
        """The lane's policy (its entry, else the defaults)."""
        return self._config.policy_of(lane)

    def max_wait_s(self, lane: str) -> float:
        """The lane's too-long-wait age (its override, else the host's)."""
        policy = self.policy(lane)
        return (self._config.max_queue_wait_s
                if policy.max_queue_wait_s is None
                else policy.max_queue_wait_s)

    def form(self, waiting: Sequence[BatchItem], now: float, *,
             lane_caps: Optional[Mapping[str, int]] = None,
             available_bytes: Optional[int] = None) -> PlannedBatch:
        """The next batch out of ``waiting`` (non-empty). ``lane_caps``
        are learned batch-size ceilings under the configured ones (the
        out-of-memory ladder); ``available_bytes`` the free budget."""
        if not waiting:
            raise ValueError("form() needs at least one waiting item")
        caps = lane_caps or {}
        buckets = self._buckets(waiting)
        oldest = min(waiting, key=_arrival)
        starved = oldest.waited(now) >= self.max_wait_s(oldest.lane)
        if starved:
            chosen = next(bucket for bucket in buckets
                          if any(item is oldest for item in bucket.items))
        else:
            chosen = min(buckets, key=lambda bucket: (
                bucket.length, bucket.items[0].enqueued_at,
                bucket.items[0].seq))
        policy = self._config.policy_of(chosen.lane)
        cap = min(policy.max_batch, caps.get(chosen.lane, policy.max_batch))
        items = draw_within(chosen.items[:cap], available_bytes)
        return PlannedBatch(
            items=items, lane=chosen.lane, key=chosen.key,
            starved=starved, bucket_size=len(chosen.items),
            bucket_length=chosen.length, waited_s=oldest.waited(now))

    def _buckets(self, waiting: Sequence[BatchItem]) -> list[_Bucket]:
        """Compatibility class → length buckets (an item marked solo is
        its own bucket)."""
        classes: dict[tuple[str, Hashable], list[BatchItem]] = {}
        buckets: list[_Bucket] = []
        for item in waiting:
            if item.solo:
                buckets.append(_Bucket(
                    item.lane, item.key, (item,), item.spec.length))
            else:
                classes.setdefault((item.lane, item.key), []).append(item)
        for (lane, key), items in classes.items():
            for run in self._length_runs(items):
                buckets.append(_Bucket(
                    lane, key, tuple(run),
                    max(item.spec.length for item in run)))
        return buckets

    def _length_runs(self, items: Sequence[BatchItem]
                     ) -> Iterator[list[BatchItem]]:
        """Sorted by length and swept into runs no longer than
        ``bucket_ratio`` × the run's shortest; oldest-first inside."""
        ratio = self._config.bucket_ratio
        ordered = sorted(items, key=lambda item: (
            item.spec.length, item.enqueued_at))
        start = 0
        for end in range(1, len(ordered) + 1):
            if end == len(ordered) or (
                    ordered[end].spec.length
                    > ordered[start].spec.length * ratio):
                yield sorted(ordered[start:end], key=_arrival)
                start = end


def _arrival(item: BatchItem) -> tuple[float, int]:
    """Arrival order: the clock first, creation order on a tie."""
    return (item.enqueued_at, item.seq)


def draw_within(items: Sequence[BatchItem],
                available_bytes: Optional[int]) -> list[BatchItem]:
    """Oldest-first while the estimated cost fits; the first item always
    (one item that does not fit fails alone — it never holds the queue)."""
    if available_bytes is None:
        return list(items)
    total = 0
    for index, item in enumerate(items):
        if index and total + item.spec.cost_bytes > available_bytes:
            return list(items[:index])
        total += item.spec.cost_bytes
    return list(items)
