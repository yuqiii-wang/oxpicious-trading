"""llm_agents.kg_rerank.models — the typed knobs and payloads of the KG
search reranker (see the package docstring).

:data:`RerankConfig` is built by the HARNESS from its run-limit knobs
(``deep_agents/limits.py`` — ``jev_kg_*``); the defaults here are the
module's own, so a caller with no knobs gets the measured shape.
"""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

ReadShape = Literal["choice", "noul", "fused"]
Debias = Literal["none", "rotate", "prior", "prior+rotate"]
FaceDetail = Literal["lean", "named", "rich"]
Language = Literal["en", "zh"]
OrderPolicy = Literal["none", "ties", "full"]


class RerankConfig(BaseModel):
    """The reranker's knobs — how the candidates are read, how the read
    is debiased, where the filter cuts. The defaults are the MEASURED
    shape (``temp_scripts/probe_kg_rerank_live.py``, the 186-query
    golden set, 2026-11-27): the per-item noul read over the named
    face, the engine's order kept except inside its score ties, and
    the one floor pair at which that read passes the bar on every
    group (accept 0.10 / ok 0.25 — it passes by filtering ~1%). No
    read beat the engine's order; the stage is OFF in the harness by
    default (``jev_kg_gate``) — these are what turning it on runs."""

    read: ReadShape = Field(
        default="noul",
        description="noul = one yes/no read per candidate — the safe "
                    "shape: it never false-rejected on the golden set. "
                    "choice = one choice question whose options are the "
                    "candidates — the originally specified mechanism, "
                    "measured harmful (it false-rejects correct results: "
                    "R@4 0.86 vs the engine's 0.90 at its best; its "
                    "'none match' option wins against right answers it "
                    "cannot see the names of). fused = the mean of the "
                    "two.")
    debias: Debias = Field(
        default="prior+rotate",
        description="The choice read's letter-bias correction: none = "
                    "the raw read in engine order; rotate = average "
                    "over deterministic letter orders; prior = divide "
                    "out the per-option-count letter prior; prior+"
                    "rotate = both.")
    rotations: int = Field(
        default=3, ge=1, le=6,
        description="Letter orders the choice read averages (1 = the "
                    "engine order only).")
    prior_power: float = Field(
        default=1.0, ge=0.0, le=2.0,
        description="How hard the letter prior is divided out (the "
                    "exponent on the null read's per-letter mass: 1.0 = "
                    "full correction, 0.5 = half — the prior read is "
                    "more peaked than a real one).")
    face: FaceDetail = Field(
        default="named",
        description="What the model reads per candidate: lean = kind + "
                    "summary (the pre-round gate's face — measured the "
                    "worst: the judge cannot see the name); named = + "
                    "the entity name (the measured best); rich = + tags "
                    "+ the engine's provenance line (measured worse on "
                    "misspelled / plural queries — the tags carry the "
                    "correct spelling the query lacks).")
    language: Language = Field(
        default="en", description="The question texts' language.")
    accept_floor: float = Field(
        default=0.10, ge=0.0, le=1.0,
        description="A candidate ships at or above this relevance "
                    "(0.10 = the measured bar-passing cut for the noul "
                    "read; 0.15 filters ~18-23% of golden candidates "
                    "and costs one group its MRR).")
    ok_floor: float = Field(
        default=0.25, ge=0.0, le=1.0,
        description="The read's own floor: a read whose strongest mass "
                    "(any candidate, or the none-match option) sits "
                    "below it is 'unavailable' — the engine order "
                    "ships. The reads spread their mass across related "
                    "candidates and read low on real-run queries (the "
                    "right table often 0.2-0.3), so the single-pick "
                    "floor (0.6) does not fit.")
    order: OrderPolicy = Field(
        default="ties",
        description="How the verdict's order follows the read: full = "
                    "the kept candidates purely by relevance; ties = the "
                    "engine's order stands and the read only orders "
                    "candidates the engine scored IDENTICALLY (its own "
                    "tie-break is alphabetical); none = filter only.")
    anchor: bool = Field(
        default=True,
        description="A candidate whose name is exactly a query word is "
                    "never filtered and leads the order (the engine's "
                    "'a table that NAMES the ask' rule, extended to the "
                    "filter).")
    timeout_s: float = Field(
        default=6.0, gt=0.0,
        description="The whole rank call's wall-clock budget (each "
                    "host request carries the same read timeout). Keep "
                    "it SHORT — the read rides a tool call inside an "
                    "agent loop.")
    candidate_max: int = Field(
        default=16, ge=2, le=16,
        description="Candidates one read judges (the choice option cap "
                    "is 26 incl. the none option; 16 = the engine's "
                    "own node cap).")
    tags_max: int = Field(
        default=6, ge=0, le=20,
        description="Trader tags a candidate's face carries.")
    summary_max: int = Field(
        default=160, ge=20, le=400,
        description="Description head a candidate's face carries.")
    query_max: int = Field(
        default=400, ge=20,
        description="Query text the state carries.")
    item_state: bool = Field(
        default=False,
        description="The noul read's variant: one request per "
                    "candidate with the entity as TYPED STATE fields "
                    "(the jev skill: 'a few typed fields beat a "
                    "paragraph') instead of one request with the "
                    "entity in each question's text.")
    model: Optional[str] = Field(
        default=None,
        description="The host's jev model id; None = its single "
                    "registered jev model.")
    inspect: bool = Field(
        default=False,
        description="Also record each letter order's OWN relevances on "
                    "the outcome (``ReadOutcome.per_order``) — the "
                    "shuffle-stability telemetry; off in the serving "
                    "path.")


class ReadOutcome(BaseModel):
    """One read's raw result over a candidate list: the relevance per
    candidate name (kept and dropped alike — the verdict's filter and
    order are decided over it), the mass on 'none of them match' (0.0
    for a read with no such option) and what the read spent."""

    relevance: Dict[str, float] = Field(
        default_factory=dict,
        description="Candidate name → relevance in [0, 1].")
    reject: float = Field(
        default=0.0, ge=0.0, le=1.0,
        description="Mass on the explicit none-match option.")
    n_forwards: int = Field(
        default=0, ge=0,
        description="Model forwards the read spent (one per question).")
    model: Optional[str] = Field(
        default=None, description="The served jev model id.")
    per_order: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Inspect only (``RerankConfig.inspect``): the "
                    "choice read under each letter order — ``order`` = "
                    "the candidate names in letter order, ``values`` = "
                    "the relevance per name plus the none-match mass — "
                    "the shuffle-stability evidence.")
