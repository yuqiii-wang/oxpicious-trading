"""server_cluster.llm.batching.config — the request scheduler's typed
knobs (composed into ``HostConfig.batching``).

The scheduler owns every request to a model's lane: a request becomes
one or more ITEMS in that lane's queue, and each dispatch takes items
off the queue UNDER THE MODEL LOCK — so everything that queued while
the model was busy is in view when the next batch is formed. Three rules
decide what that batch is; each is one field here:

* LENGTH-SIMILAR BATCHES (``bucket_ratio``) — waiting items of one
  compatibility class are split into length buckets whose longest item
  is at most ``bucket_ratio`` times the shortest, and a batch never
  mixes buckets. A mixed batch pads every row to its longest member, so
  every short item costs a long one's compute: draining 32 short + long
  OneJev reads (2026-11-30 probe) ran 21 items/s mixed against 34
  items/s bucketed (12.9 one by one).
* SHORTEST BUCKET FIRST — among the buckets ready to go the shortest
  goes: its batch finishes sooner, so more requests complete early.
  Left alone that starves long items under a steady stream of short
  ones, hence:
* THE TOO-LONG-WAIT OVERRIDE (``max_queue_wait_s``) — an item that has
  already waited this long is dispatched FIRST at the next opportunity,
  together with whatever same-bucket items are already waiting — even
  as a batch of one.

Per-lane ``max_batch`` is the batch-size cap AND the switch. 1 keeps
every item on the exact pre-scheduler single-item path. Raising it
changes the numerics: a bf16 batched forward depends on the batch
composition (OneJev answer probabilities move by up to ~0.011 — the
self-test's chart anchor reads 0.5039 against its 0.5 floor — and OCR
transcripts can flip a token at a near-tie; the 2026-11-30 probes), so
a lane whose outputs gate thresholds stays at 1 until those thresholds
are re-validated for batched reads.

The 2026-12-14 batch study on the REAL workloads
(``temp_scripts/text_gpu_study/jev_ocr``) is that rule measured:

* ``systemone`` at ``max_batch`` 4 (a side instance running the
  digestion workload, against the resident single path, quiet GPU):
  1.5-1.7x — 15.5-16.8 forwards/s against 9.8-10.6 — and nothing more
  at 8. The single path is bit-for-bit repeatable (185/185 reads equal
  over two runs); the batched reads are not: 38-44% stay identical,
  |dp| reaches 0.021 on a score read and 0.008 on the gated nouls, and
  0.3-4.7% of the stored gate reads sit within that drift of their
  gate. Under GPU contention the gap widens (2.3 forwards/s single
  against 10-14 batched) — a lane that must run on a GPU shared with
  the cudf pipelines is the one case worth re-validating for.
* ``ocr`` at ``max_batch`` 4 is where batching pays: 8 real screenshots
  took 117 s one by one and 45 s as rounds of 4 single-image requests
  (75.7 -> 199.4 tok/s), 7 of 8 transcripts identical. One request
  CARRYING several images is the slow form (1.43x against 2.04-2.62x):
  a static batch waits for its longest image and joins no running
  decode — callers send one image per request and keep the lane's four
  slots filled.
"""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class LanePolicy(BaseModel):
    """One lane's dispatch policy (a lane = one backend kind's request
    surface: ``segment`` / ``systemone`` / ``ocr``)."""

    max_batch: int = Field(
        default=1, ge=1,
        description="Items per batch at most. 1 = every item runs alone "
        "on the exact pre-scheduler path; the VRAM budget can only "
        "lower it. Raise it only for a lane whose outputs tolerate the "
        "batch-composition numerics (see the module docstring).")
    max_queue_wait_s: Optional[float] = Field(
        default=None, gt=0.0,
        description="Lane override of the too-long-wait age; None "
        "inherits the host-wide max_queue_wait_s.")
    continuous: bool = Field(
        default=False,
        description="Run the lane as a CONTINUOUS session: while a batch "
        "decodes, finished items are evicted at once (instead of burning "
        "steps as pads) and the queue's waiting items of the same batch "
        "key are admitted between decode steps, until the admission "
        "window (continuous_max_s) closes. Only the OCR transcription "
        "lane implements the session loop; a sampled batch key never "
        "enters it (the loop's token choice is greedy).")


def default_lane_policies() -> dict[str, LanePolicy]:
    """The checked-in lane policies: the calibrated reads and the
    segmenter single-item (opening ``systemone`` is a threshold
    re-validation, not a speed knob — the module docstring's measured
    list), the OCR transcription lane batched AND continuous (its
    greedy transcripts matched the one-by-one path on every row of the
    2026-11-30 probe; the evict+admit session is the same probe's
    fastest scheme, and 2026-12-14 measured it at 2.6x on real
    screenshots)."""
    return {
        "segment": LanePolicy(max_batch=1),
        "systemone": LanePolicy(max_batch=1),
        "ocr": LanePolicy(max_batch=4, continuous=True),
    }


class BatchingConfig(BaseModel):
    """The host's request-scheduling policy (see the module docstring)."""

    enabled: bool = Field(
        default=True,
        description="False = the pre-scheduler dispatch: every request "
        "runs alone, at once, on the request's own threadpool thread — "
        "no queue, no rearrangement (the kill-switch).")
    max_queue_wait_s: float = Field(
        default=2.0, gt=0.0,
        description="THE TOO-LONG-WAIT OVERRIDE: an item that has "
        "waited this many seconds goes first at the next dispatch, even "
        "as a batch of one. It bounds what rearrangement may add — the "
        "item still waits for the batch already running.")
    bucket_ratio: float = Field(
        default=1.5, ge=1.0,
        description="LENGTH-SIMILAR BATCHES: a batch's longest item is "
        "at most this times its shortest (1.0 = only equal lengths "
        "batch together).")
    max_pending: int = Field(
        default=256, ge=1,
        description="Items waiting per lane at most; a submit past it "
        "is refused at once with 429 host_busy instead of queueing "
        "behind an unbounded backlog.")
    vram_margin_gib: float = Field(
        default=2.0, ge=0.0,
        description="Device memory the admission keeps free for the "
        "GPU's other tenants (the cudf pipelines share it): a batch is "
        "admitted only while its estimated cost fits in what is free "
        "minus this — little free memory means one item at a time.")
    oom_recover_batches: int = Field(
        default=8, ge=1,
        description="After an out-of-memory split the lane's batch cap "
        "stays halved until this many clean batches at the cap have run "
        "— then it grows back one step (probing upward as memory frees).")
    continuous_max_s: float = Field(
        default=30.0, gt=0.0,
        description="How long a continuous session keeps ADMITTING new "
        "items off the queue; the window bounds a session's growth — a "
        "row already running always decodes to its own end, the window "
        "never cuts one short.")
    lanes: dict[str, LanePolicy] = Field(
        default_factory=default_lane_policies,
        description="Per-lane policy; a lane absent here runs with the "
        "LanePolicy defaults.")

    def policy_of(self, lane: str) -> LanePolicy:
        return self.lanes.get(lane, LanePolicy())
