"""llm_agents.kg_rerank — the KG search RERANKER (2026-11-27): the jev
(System One) read that turns a knowledge-graph search result into a
FILTERED, REORDERED list before the render enters an LLM request.

An INDEPENDENT module, the sibling of ``llm_agents.kg``: it imports
the kg candidate / verdict types and the resident host's jev client
(lazily) and NOTHING from ``deep_agents`` — the knobs stay with the
harness (``deep_agents/limits.py``), which builds the
:data:`models.RerankConfig` and hands it in; the kg service keeps
taking an injected judge (``kg.service.KgGateJudge``).

The stage sits AFTER the engine's traversal and its chain logging
(chain-cache identity is the engine's own edge list — never the
reranked one) and BEFORE the render:

    engine rank → [jev read] → filter + reorder → render → LLM

  * the CANDIDATES are the result's provisioned items (the ranked
    entities: name, kind, a description head, the trader tags, the
    engine's provenance line). The entity NAME rides the text the
    model reads — the serving prompt renders a choice option as
    ``<letter>. <description>`` and drops the label, so the pre-round
    gate (kind + summary only) could never see it.
  * the READS (:mod:`reads`) — three shapes over one candidate list,
    each returning a relevance per candidate:
      - ``choice``  — ONE choice question whose options ARE the
        candidates (+ an explicit ``none`` option): the mechanism the
        round was specified with. The letter read is position-biased
        (the jev skill's measured rule: "A dominates"), so the read
        debiasess — a per-option-count LETTER PRIOR from a cached null
        read is divided out, and K deterministic letter orders
        (rotations) are averaged.
      - ``noul``    — one yes/no read PER candidate (the repo's jev
        rule #1 — yes/no is the model's calibrated strength), all in
        one request.
      - ``fused``   — the mean of the two.
  * the FILTER (:class:`reranker.KgReranker`): candidates at or above
    the accept floor ship, IN RANK ORDER (best first — the lean tier
    renders the head, so the order IS what the LLM sees); none clears
    → ``rejected`` (the tool sends its synonym-loop nudge); a
    candidate whose bare name is exactly a query word is ANCHORED —
    never filtered, pinned first (the engine's own "a table that NAMES
    the ask" rule, extended to the filter).
  * FAIL-SOFT, like the gate it supersedes: a disabled read, a host
    error, a timeout or a below-floor read lands as ``unavailable``
    and the caller ships the UNGATED engine order — the stage can
    never blank or shuffle a result it could not read.

MEASURED (2026-11-27, ``temp_scripts/probe_kg_rerank_live.py`` — the
186-query golden set, engine level, the real onejev model; and
``probe_kg_rerank_noise.py`` on real-run queries) — NO READ BEAT THE
ENGINE'S ORDER, so the harness ships the stage OFF (``jev_kg_gate``):

  * the engine order: R@4 0.905, MRR 0.803 (ns0 0.906/0.755, ns2
    0.933/0.901, variant 0.742/0.633);
  * ``choice`` (the mechanism the round was specified with): harmful.
    Its best (rich face, 3 orders averaged) is R@4 0.864 / MRR 0.780
    with 6 false rejects; the lean / named faces false-reject 29-38
    results (R@4 0.39-0.50) — the "none match" option wins against
    right answers;
  * ``noul``: never false-rejected, neutral — it passes the bar (no
    group > 0.01 below the engine) only where it filters ~1%
    (accept 0.10 / ok 0.25: R@4 0.910 / MRR 0.802, ns2 +0.04 MRR,
    variant +0.014, ns0 -0.009); filtering 18-23% costs one group its
    MRR;
  * order: ``full`` is the worst (MRR 0.759, the top node moved in 54
    results); ``ties`` is the only defensible one;
  * the letter prior is FLAT at every option count (0.07-0.15) — the
    documented "A dominates" bias does not exist for this question;
    the order instability across letter orders (Spearman ~0.70, top-1
    agreement ~0.77) is read noise the prior cannot remove;
  * on REAL-RUN queries the noul read lands 0.10-0.28 for noise AND
    for the right table alike (the ``volatility`` table for a
    volatility query: 0.27) and declines on half of them; where it
    acts the tie-break is sometimes clearly right (``macd``: the
    alphabetical ``market_crowdedness_hot_tech`` leader dropped, the
    analysis_signals.* tables first) and sometimes questionable;
  * cost: ~0.65 s per lane warm (one forward per candidate), with
    multi-second spikes on a contended / cold host (18 s observed
    cold).
"""
from __future__ import annotations

from llm_agents.kg_rerank.face import CandidateFace, anchor_names
from llm_agents.kg_rerank.models import RerankConfig, ReadOutcome
from llm_agents.kg_rerank.reads import (
    ChoiceRead, FusedRead, NoulPerItemRead, RerankRead, SystemOneReader,
)
from llm_agents.kg_rerank.reranker import KgReranker

__all__ = [
    "CandidateFace", "ChoiceRead", "FusedRead", "KgReranker",
    "NoulPerItemRead", "ReadOutcome", "RerankConfig", "RerankRead",
    "SystemOneReader", "anchor_names",
]
