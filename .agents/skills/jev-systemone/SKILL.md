# Skill: jev-systemone

---
name: jev-systemone
description: How to call and study the Jev decision models (System One) —
the resident local-model host's `POST /v1/systemone` contract
(`onejev-1.6-4b`, calibrated probabilities in one forward), the
validated HTTP client method, the deep-agent decision submodule that
consumes it, and the serving contracts any change to
`server_cluster/llm` jev code must keep. Use whenever code or an agent
needs a calibrated probability / typed decision (yes-no, option pick,
score level), anything mentions jev, System One, systemone, or
JevDecisionEngine, or a systemone response/error needs debugging.
---

# jev-systemone — the System One decision contract

## What jev is

The resident local-model host (`server_cluster/llm`, `127.0.0.1:8767`,
always-on under the stream watchdog) serves **OneJev1.6-4B** as
`onejev-1.6-4b` — a Jev decision model: it answers TYPED QUESTIONS
about a state with CALIBRATED PROBABILITIES from ONE forward pass of
the decision prompt (last-position logits restricted to the answer's
token set). It is the System One counterparty of the generative
System Two LLMs: ~0.1s, local GPU, zero provider spend, deterministic
(same request → byte-identical floats; no sampling anywhere).

The host serves the OTHER models by DIFFERENT requests — this is not
a generic LLM server: `/v1/tokenization/segment` → the segmenter,
`/v1/systemone` → jev, `/v1/chat/completions` → dummy-1 (the langgraph
simulation) plus jev's secondary prose surface. Do not build decision
logic on the chat surface; the decision contract is `/v1/systemone`.

## The contract

```jsonc
// POST /v1/systemone  (Bearer lmh-dummy)
{"state": {"task": "...", "ticker": "000001", "rsi14": 71.2},
 "questions": {
   "overbought": {"type": "noul",
                  "instructions": "RSI at 71 means overbought"},
   "action": {"type": "choice", "instructions": "Which action?",
              "criteria": {"add": "add to the position",
                           "hold": "keep unchanged",
                           "trim": "reduce", "exit": "close"}},
   "conviction": {"type": "score", "instructions": "Evidence strength?",
                  "criteria": ["none", "weak", "moderate", "strong"]}}}
// → 200  (the host validated this BEFORE returning it)
{"model": "onejev-1.6-4b",
 "answers": {
   "overbought": {"noul": 0.566},
   "action": {"probabilities": {"add": 0.485, "hold": 0.13,
                                 "trim": 0.11, "exit": 0.277}},
   "conviction": {"score": 1.643,
                  "level_probabilities": {"none": 0.209, "weak": 0.174,
                    "moderate": 0.382, "strong": 0.235}}}}
```

Question types — `noul` → P(yes); `choice` → one probability per
option label (dict criteria); `score` → the expected 0-based level +
per-level probabilities (list criteria, first→last). The host ENFORCES
the response contract server-side (`SystemOneRequest.validate_response`
in `server_cluster/llm/data_definitions/jev_api.py`): answer keys ==
question keys, labels == criteria exactly, every distribution finite,
in [0,1] and summing to 1 (tol 1e-6), the expected score inside
`[0, len(levels)-1]`; a backend breach → HTTP 500
`code=contract_violation`, never a malformed 200. The client
re-validates the same way.

Errors arrive in the OpenAI envelope: bad request bodies → 400
(non-empty labels required, ≤26 options/levels, choice dict / score
list types, noul carries no criteria, int criteria rejected), unknown
model → 404, `media` → 400 text-only, weights not loaded → 503 with a
`POST /v1/models/onejev-1.6-4b/load` retry hint.

## How to call it (the only sanctioned way)

Use the client method — never hand-roll the POST in pipelines/agents
(the method carries the validation and the error discipline):

```py
from server_cluster.llm.client import LocalModelHostClient

client = LocalModelHostClient()  # env LOCAL_MODEL_HOST_URL → :8767
response = client.systemone(
    state={"task": "decide whether to add", "rsi14": 71.2},
    questions={
        "overbought": {"type": "noul",
                       "instructions": "RSI 71 means overbought"},
        "conviction": {"type": "score", "instructions": "How strong?",
                       "criteria": ["none", "weak", "moderate",
                                    "strong"]}},
    read_timeout_s=20.0)
p = response.answers["overbought"].noul          # float in [0, 1]
levels = response.answers["conviction"]          # ScoreAnswer
# raises LocalModelHostError on transport/HTTP failure AND on any
# contract breach (host down, malformed answer) — fail-soft callers
# treat both the same way
```

Raw `requests.post` against the endpoint is for throwaway probes in
`temp_scripts/` only. The sync client inside async code: wrap with
`asyncio.to_thread` (the decision engine does; keep read timeouts
SHORT — the repair lane's pause window is run latency).

## Question design — the measured rules (2026-11-11/12 probes)

1. **Prefer `noul`.** The yes/no vocabulary is this model's strong
   suit (obvious propositions read 0.80 yes / 0.12 yes). Lettered
   multi-way choices read POSITION-BIASED (A dominates) — decompose a
   k-way pick into noul questions or keep choices small and
   semantically separated; treat 3+-way probabilities as soft evidence,
   never as a verdict, unless you have re-validated them for YOUR
   question shape.
2. **Labels are answer tokens.** Non-empty, ≤26 per question; the read
   uses the option LETTERS (A, B, C — what the prompt demands). Never
   two labels where one is a prefix of the other is no longer a
   serving hazard (letters fixed the token collision) but keep labels
   DISTINCT IN MEANING — a `buy`/`buy more` pair still answers as one
   concept split arbitrarily.
3. **State carries compact facts, not prose.** The read conditions on
   the state JSON — a few typed fields beat a paragraph (the decision
   lane's facts are the pattern). Each question gets its OWN forward —
   batching questions is correct now (2026-11-11: per-question
   conditioning replaced the one-row read that made every noul in a
   request identical).
4. **Chinese labels work** (`涨/跌/平` → 0.51/0.24/0.25 on a
   放量+上涨 state — the leading-space token artifact was fixed
   2026-11-11).
5. Deterministic and repeatable — safe to gate thresholds on it, but
   CALIBRATION ≠ ACCURACY: the weights are the OmniJev general release
   with the `onejev-slot-v2` slot format NOT ported (see the backend
   docstring) — validate a new question shape against obvious-anchor
   probes (the calibration-obvious block in
   `temp_scripts/self_test_jev.py`) before trusting it in a lane.
6. **A judgment-laden proposition reads COMPRESSED — calibrate ITS gate,
   never reuse the 0.5 noise floor.** The news market-stimulus read
   (`llm_agents.news_digestions.jev_digest` →
   `text.news_digestions.is_stimulus`, 2026-12-07; probes
   `temp_scripts/probe_stimulus_wording.py` on 221 hand-labeled
   articles, `probe_stimulus_heldout.py` on 370 held-out ones): real
   stimulus reads a median ~0.4, ceremonial items (statesmen's
   meetings, greetings, party-building) ~0.09–0.22 — the RANKING is
   excellent (AUC 0.97 stimulus vs ceremonial) but 0.5 kept only a
   third of the stimulus, so the gate is 0.23 (51/55 stimulus kept,
   1/31 non-stimulus through; on the held-out set the highest purely
   ceremonial read was 0.217). The same probes measured the WORDING: a
   POSITIVE enumeration of the concrete content classes ("包含…实质性
   内容：具体的政策措施、经济数据发布、监管处罚或批准、公司重大
   经营或财务变化、价格的重大变动、…技术或产品事件") outranks every
   alternative — a negated exclusion list ("…而不是礼节性会晤出访…",
   AUC 0.95), a bare "可能刺激市场…引发股价…变动" (13/31 ceremonial
   through at the same gate), and a separate "is it merely ceremonial"
   veto read (adds nothing); likewise a "该文仅是对行情的复盘" veto
   (`probe_stimulus_recap_veto.py` — it does recognize pure diaries,
   0.78–0.81, but on top of the gate removes only 5 more gray rows of
   35: the gate itself already drops ~9 of 10 daily-recap posts). The
   state's `task` framing is a weak
   lever: a stimulus-specific task looked better on the anchor sample
   (+0.02 AUC) but not on the held-out one, so the read rides the
   sentiment request's own state. Pattern-labeled validation sets are
   noisy by design — read the disagreements before trusting their pass
   rates (the held-out "misses" were mostly 大涨/新股 title matches on
   market diaries).
7. **A RELEVANCE read is a different shape from a catalyst read — and
   it must judge from the text, not from the tag it checks.** The news
   market-relevance and industry-relevance reads (`is_market`,
   `is_industry`, 2026-12-07; probes `temp_scripts/
   probe_market_wording*.py` / `probe_market_heldout.py` /
   `probe_industry_wording.py` / `probe_industry_heldout.py` /
   `probe_industry_round3.py`; the industry set: 349 anchors — 322
   hand-labeled articles + 31 written for the registers the corpus is
   thin on — plus six held-out title-pattern bands):
   * name BOTH registers in the proposition (official news AND
     forum / Q&A discussion — either alone under-read the other's
     material) and enumerate the content classes; the short bare
     propositions under-read their subject (industry positive median
     0.54 vs 0.77). Gates: market 0.40, industry 0.40.
   * drop the article's industry TAG from the industry read's state
     (`VerdictRead.drop_state_fields`, blanked to "" — the state an
     untagged article naturally has; a MISSING key is a different
     state). The tag is the classifier's guess, the very thing the read
     checks: with it in the state a short market flash read 0.68
     "industry" (0.19 blanked), and blanking it lifted the anchor AUC
     0.975 → 0.983. Each question is its own forward, so the tag-less
     read's second request costs a round trip, never a forward.
   * wording a register in is what admits it: deep ENGINEERING Q&A
     (人形机器人设计, 昇腾推理优化) crossed the industry gate only
     through "技术进展" + "从业者" (0.29–0.38 → 0.35–0.46) at no cost on
     the reject side; a broader variant ("行业分析 … 技术社区") bought
     +3 anchors for 6x the macro leakage. The read cannot tell a
     sector-subject piece from an index-led recap that ENUMERATES
     sectors by vocabulary — it correctly reads the latter ~0.1–0.3,
     and title-pattern "sector" bands are full of them.
   * final: industry anchors 84/101 kept, 5/184 non-industry through;
     held-out tech forum Q&A 117/120, real-economy industry news 35/41,
     market-wide recaps 9/120 through, macro 1/103.
8. **A KEYWORD pre-filter does not pay in front of these verdicts
   (measured 2026-12-07, NOT shipped).** Against the full corpus's
   stimulus verdicts (`temp_scripts/kw_gate_economics.py`,
   `kw_title_gates.py`, `kw_gate_ceiling.py`): the body-level keyword
   taxonomy (`static.keyword_maps`) passes 99% of articles (nothing to
   save) while its category presence drops 13–23% of the positives;
   the broadest TITLE vocabulary keeps 82% of the stimulus while still
   sending 90% of rows (and misses content-bearing articles whose
   stored title is a placeholder); and the best gate the taxonomy can
   express — mined greedily with the verdicts as the answer key —
   reaches only 80% recall at 58% of rows still read (ceiling 84%: 13%
   of positives carry no keyword row at all). Positives and negatives
   share the vocabulary (a recap and an industry piece both say
   银行/半导体); what separates them is framing — the judgement
   itself. A hard keyword gate can only skip reads by silently dropping
   true positives, and a jev read costs ~0.13 s of local GPU. Scope of
   the rule: FRAMING judgements over a finance-only corpus. A keyword
   gate does fit a read that is only meaningful when its vocabulary is
   present — the funding-inflow and policy-importance reads gate that
   way on `static.keyword_maps` categories (a below-gate row keeps its
   NULL by design).
9. **The GATED reads shipped with their own measured gates
   (2026-12-07, `probe_funding_importance_gates.py` — the recent-window
   gate-matched sample — and `probe_gates_anchor.py` — real historical
   anchors).** The FUNDING read (noul, `is_funding`): gate-matched
   recent articles that carry no inflow event (recaps / 晨报 the
   vocabulary admits) read ≤ 0.251 while the real inflow anchors read
   above (险资举牌 0.641, 吸引增量资金入市 0.392) — gate 0.35, inside
   the measured 0.25–0.39 gap. KNOWN MISS: a 大基金减持 (OUTflow)
   discussion read 0.803 — the read keys on the inflow FRAMING more
   than the flow's direction; the raw p_funding is stored so a
   recalibration is a re-gate, never a re-read. The IMPORTANCE read
   (score over [普通, 部委级, 中央级]): 国务院常务会议-class anchors
   read 1.70–1.90, ministry policy items ~0.7–1.3, recaps / routine
   trivia ≤ 0.86 — round() would tier the recaps 部委级, so
   `importance_rank_of` maps by thresholds (≥ 1.5 → 2 central,
   ≥ 1.0 → 1 ministry, else 0) instead of rounding; a recalibration
   re-maps the stored importance_score without re-reading.

## The deep-agent decision submodule

`llm_agents/deep_agents/langgraph/decision/` — System One judgments
inside the harness ("code filters first, the model judges only what passes"):

- `JevDecisionEngine` (`decision/engine.py`) — `decide_resume(...)`
  (noul "resume?" → the repair lane's verdict) and `decide_spawn(...)`
  (noul "spawn worthwhile?" → yes/no), each backed by a
  `DecisionTemplate` (`decision/templates.py`: `resume_judgment` /
  `node_spawn`; a new decision = one template subclass + one registry
  entry + one call site). NEVER raises, NEVER blocks long: every failure (host down,
  contract breach, below `jev_min_confidence`) lands as
  `JevDecision(ok=False)` and the caller's EXISTING lane judges. The
  repair worker uses the read as a FAST PATH that can never veto: only
  a confident YES applies the retry (zero provider spend, the verdict
  persists as a supervisor-review row); a no/below-floor read defers
  to the generative ask — the 2026-11-12 probes measured the
  operational reads near 0.5 (noise), and letting a decisive-no kill
  the lane's retry policy was rejected deliberately. The spawn gate
  may decline (confident no → the nudge lane judges) — skipping a
  spawn is bounded by design. Injection only:
  `SupervisorAgent(decision_engine=...)` /
  `DeepAgent(decision_engine=...)`); the composing layer wires
  `JevDecisionEngine.active()` (None unless `deep_agent_config.json`'s
  `jev_decisions` is on, `JEV_DECISIONS=0` env kill-switch for
  generative-lane probes — knobs `jev_min_confidence`, `jev_model`
  alongside).
- The question vocabulary (`decision/templates.py`) is part of the
  serving contract — changing the texts changes every verdict; keep
  them stable and re-probe when you must edit.
- The KG search read is NOT a template since 2026-11-27: it lives in
  the independent module `llm_agents/kg_rerank/` (a search result's
  candidates → a filtered, reordered list; `JevDecisionEngine.
  decide_kg_relevance` is its harness binding, aux lane `kg_rerank`).
  MEASURED on the 186-query golden set (`temp_scripts/
  probe_kg_rerank_live.py`): no read beat the engine's order — the
  choice read (the candidates as the options) FALSE-REJECTS correct
  results (its best R@4 0.86 vs the engine's 0.90; the "none match"
  option wins against right answers it cannot see the names of — the
  prompt drops the option LABEL, so a name must ride the description
  text), and the per-item noul read never false-rejected but is
  neutral (it clears the no-regression bar only where it filters ~1%)
  and on real-run queries lands 0.10-0.28 for noise and the right
  table alike. The stage ships OFF (`jev_kg_gate`). One nuance on rule
  1 from the same measurement: for this question the LETTER PRIOR is
  flat (a null read — the same question with identical placeholder
  options — gives 0.07-0.15 per option at 3..11 options, both
  languages), so the position bias is NOT a simple letter prior; the
  read's order is nonetheless unstable across letter orders (Spearman
  ~0.70, top-1 agreement ~0.77). noul remains the safe read. Details
  in `deep-agent-blueprint`.
- Thresholds live in `database/sql/monitoring/static/
  deep_agent_config.json` (the Run Limits panel edits it).

## Operations & verification

- Model in `error` state → almost always transformers: the OneJev
  weights need transformers ≥ 5.x (`qwen3_5`); upgrade, then let the
  watchdog restart the host (or `POST /v1/models/onejev-1.6-4b/load`).
- Serving changes (`server_cluster/llm/backends/jev.py`,
  `data_definitions/jev_api.py`, `routers/jev.py`) must keep:
  the per-question forward, the letter-token read for choice/score,
  the whitespace-candidate filter, the warmup via the systemone path
  (NOT `chat_stream` — the lock re-acquire self-deadlocked warmups
  before 2026-11-11), and the response validation. The regression
  battery (run through WSL conda):
  `python -u -I temp_scripts/self_test_jev.py` (live probes + wire
  invariants — must end `SELF-TEST CLEAN`),
  `python -u -I temp_scripts/verify_lm_host_systemone.py` (stub wire
  shape + math), `temp_scripts/test_jev_decision.py` (decision-lane
  stubs), `temp_scripts/probe_jev_decision_live.py` (real-model
  verdicts). Model-independent host checks:
  `verify_lm_host_segmentation.py` / `verify_lm_host_stream.py`.
- The request path runs through the host's request scheduler since
  2026-12-03 (`server_cluster/llm/batching/`): each question is ONE
  item on the model's `systemone` lane, run under the model lock by
  `answer_locked` (a batch of one) or `answer_many_locked` (several
  questions in one padded forward); the router answers when all of the
  request's items are done. Default `systemone.max_batch = 1` in
  `host_config.json` — KEEP IT unless every threshold is re-validated:
  a batched bf16 forward is not bit-identical (measured 2026-12-03,
  side instance: |Δp| up to 0.0075 on text reads, and the vision chart
  anchor reads 0.5000 in a 2-row batch vs 0.5039 single — against the
  0.5 floor). Single-item reads are bit-identical to the pre-scheduler
  path (all 20 self-test payloads equal the baseline). Checks:
  `verify_lm_host_batching.py` (the policy + the routes on stubs —
  must end `BATCHING VERIFICATION PASSED`),
  `probe_live_ocr_batching.py` (the live OCR lane under load),
  `probe_side_batching.py` (the opt-in lanes on real weights, side
  instance); after a serving change compare every self-test payload
  against `self_test_jev_out_baseline.json` (strip the `seconds`
  field).
- The 2026-12-14 batch study (`temp_scripts/text_gpu_study/jev_ocr/`:
  side instance + the real workloads on a quiet GPU) is why those
  defaults stay. `systemone` at `max_batch` 4 is 1.5-1.7x on the
  nightly digestion (9.8-10.6 → 15.5-16.8 forwards/s) and NOT exact:
  38-44% of 185 reads bit-identical, |Δp| mean 0.002 / p99 0.015 /
  max 0.021, 0 gate flips, while 0.3-4.7% of the stored reads sit
  within that drift of a gate; GPU contention widens it (single path
  2.2 vs batched 10-14 forwards/s). Sharing a request's state between
  its questions (one prefix prefill + per-question tails against the
  cached state) is 1.3x serial / 3.3x batched and not exact either
  (50 / 72 of 169 reads, |Δp| up to 0.016, the rounded sentiment level
  moving on 12 / 7 of 16 articles) — kept as a comment in
  `_systemone_locked`. `logits_to_keep=1` on the single path is not
  exact either (one bf16 ulp on some vocabulary entries, max |Δlogit|
  1.6e-02; the yes/no and letter entries were equal on the probes) and
  no faster on text, so `_logits_after_prompt` keeps the full-sequence
  logits and instead hands the allocator's UNUSED cache back to the
  driver once it tops 2 GiB (`_UNUSED_CACHE_RELEASE_BYTES`, checked
  after every single-path read; 18-31 ms): the logits are 248,320
  entries per prompt token — 0.3 GiB for a 700-token digestion prompt,
  2.3 GiB for a 5,000-token media read — and the allocator kept every
  freed block while the model stayed busy: 17 → 32 GB device memory
  during the 2026-12-14 image stage and 27.6 GB reserved ten minutes
  into a digestion stage with only jev + OCR loaded (every pipeline's
  8 GiB pre-check failed). OCR is where batching pays: the ocr lane's
  continuous session at `max_batch` 4 decodes four SINGLE-image
  requests together at 2.6x (117 s → 45 s for 8 real screenshots),
  while ONE request carrying several images is a static batch (1.43x)
  — send single-image requests (`builds.text.image_text` runs exactly
  gate pool 8 / OCR lead 16 / OCR pool 4). `JEV_CHARS_PER_TOKEN` is
  1.8 (CJK measured 1.81 chars/token), not 3.5.
- Editing `server_cluster/**` restarts EVERY cluster server, not just
  the host (one code fingerprint covers the tree), and the third
  restart inside 15 min puts a server into a 10-minute crash-loop
  backoff — down (2026-12-03: six servers dark for ~3 min). Land host
  edits in ONE batch, run `temp_scripts/check_lm_host_tree.sh` (the
  importability gate) before the supervisor's pass, and if the guard
  trips: `POST http://127.0.0.1:8773/residents/ensure-up` (the Fleet
  page's Ensure up — explicit intent clears the backoff).
