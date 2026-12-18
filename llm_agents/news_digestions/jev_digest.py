"""llm_agents.news_digestions.jev_digest — Jev (System One) digestion.

The generative digestion (``agent.py``) spends a provider chat call per
article to write the summary AND the sentiment. The Jev path answers the
SENTIMENT with the resident local decision model instead
(``POST /v1/systemone``, model ``onejev-1.6-4b`` — ~0.1 s, local GPU,
zero provider spend, deterministic): typed questions over a compact fact
state (title/source/industry/word_count, per the jev skill's "state
carries compact facts, not prose"):

  * ``bullish``   — noul  "该新闻对相关行业构成利好"   → P(利好)
  * ``bearish``   — noul  "该新闻对相关行业构成利空"   → P(利空)
  * ``intensity`` — score ["忽略", "轻微", "明显", "重大"] → expected 0..3
  * one noul per VERDICT READ (``VERDICT_READS`` — a registry, not a
    branch: each read is a proposition + its gate and lands on the row as
    its raw ``p_<key>`` + its gated bool ``is_<key>``):
      - ``stimulus`` → ``p_stimulus`` / ``is_stimulus``
      - ``market``   → ``p_market``   / ``is_market``
      - ``industry`` → ``p_industry`` / ``is_industry``
      - ``funding``  → ``p_funding``  / ``is_funding``
  * one SCORE read per IMPORTANCE ask (``with_importance`` — the
    policy-importance rank, 2026-12-07): score ["普通", "部委级", "中央级"]
    → expected 0..2, stored raw as ``importance_score`` and mapped to
    ``importance_rank`` (the static.label_dim 'news_importance' code: 0
    general, 1 ministry, 2 central — 中央经济工作会议-class top-tier
    meetings and top-leadership economic statements rank 2; the mapping
    is importance_rank_of's calibrated thresholds 1.0 / 1.5).

THE KEYWORD GATES (2026-12-07, user-directed "do keywords combination to
do init filter, then by jev to set up"): the funding and importance reads
are SELECTIVE — an article reaches them only when its title/content
matches a ``static.keyword_maps`` row of the family (category_type
'funding' / 'official', seeded under database/sql/static/keyword_maps/
statics/11_seed_funding.sql + 12_seed_official.sql). The match rides the
work queue (``store.fetch_pending_articles``' ``match_funding`` /
``match_official`` columns — the same EXISTS the backfill queue view
carries), and ``digest_article(read_funding=…, read_importance=…)``
skips the gated reads it is not asked for: a below-gate article keeps
``p_funding`` / ``importance_score`` NULL forever (never queued by the
backfill — that is the init filter's saving), while widening the
vocabulary admits it on a later backfill. The ungated reads (sentiment,
stimulus, market, industry) run on EVERY digested article as before.
(The 2026-12-07 kw-gate economics study measured a keyword gate as a net
loss for the STIMULUS/MARKET/INDUSTRY verdicts — those stay ungated;
funding and importance are different shapes: an article that never names
new money or an official body essentially cannot carry them, so the
gate's recall cost is near zero while it skips the bulk of the corpus.)

The two sentiment nouls follow the jev skill's measured rule (yes/no is
this model's strong suit; k-way choices read position-biased), so the
direction is the DIFFERENCE of two independent reads and the magnitude
is scaled by the expected intensity:

  sentiment_level = (P(利好) − P(利空)) · 5 · (0.35 + 0.65 · intensity/3)

A weak-impact read therefore lands near 0 even when the direction is
clear — a ±5 on an 忽略-intensity headline would overstate it. The
``summary`` column is NOT NULL, and jev is NOT a prose model, so the
summary is a deterministic template carrying the calibrated numbers
(direction, both probabilities, intensity label, the title) — honest
about what the row contains. ``llm_model`` records ``onejev-1.6-4b``.

THE FOUR VERDICTS are orthogonal tests over the article (the first three
replaced the former finance-RELEVANCE bool ``is_fin_relevant``,
2026-12-07; ``funding`` shipped the same day behind its keyword gate):

  * ``stimulus`` — the CATALYST test: does the article carry concrete
    content that could stimulate some industry's market. It deliberately
    rejects ceremonial reporting (statesmen's meetings, greetings,
    party-building, administrative trivia, event-free commentary) while
    keeping policy measures, data releases, regulatory actions,
    companies' material changes, major price moves and industry-reshaping
    tech events, whichever industry they hit — and it ranks daily market
    recaps low (a recap is the market's REACTION, not a catalyst).
  * ``market`` — the market-RELEVANCE test: is the article ABOUT the
    market — financial-market news and analysis, policy documents and
    data, industry and company developments, AND investor discussions
    (行情复盘 / 后市讨论 / 问答). A daily market recap is market-relevant
    without being a stimulus, so the two flags cross-cut: market ∧
    stimulus = event news, market ∧ ¬stimulus = discussion / commentary,
    ¬market ∧ stimulus = an industry event with no market framing.
  * ``industry`` — the INDUSTRY-relevance test: is a specific industry /
    sector / 板块 (or the companies in it) the SUBJECT — real-economy
    industry news (operations, products and technology, supply-demand,
    prices, industry policy) AND investor / practitioner / netizen
    discussion of the sector, its stocks and its technology, news and
    forum registers alike. It rejects what has no single industry as its
    subject: market-wide pieces (index, breadth, 大盘 recaps — even when
    they enumerate sectors), economy-wide macro and ceremonial reporting.
    It cross-cuts both other flags (a sector recap is industry without
    being a stimulus; an industry event may carry no market framing).
  * ``funding`` — the FUNDING-inflow test (keyword-gated): does the
    article EXPLICITLY report new capital about to flow — state-backed
    or government-guidance funds investing a specific industry (国家大
    基金 / 国调基金 / 险资 / 社保基金 / 汇金), an industry fund's funded
    launch, a company's funded expansion or material acquisition, an
    explicit market-entry arrangement (增量资金入市) — vs ordinary market
    talk that never names new money. It cross-cuts ``stimulus`` (a
    stimulus policy need not carry money; a fund's investment is money
    without being policy).

The IMPORTANCE read (keyword-gated, score) is the policy-importance
RANK, not a bool: how senior the official source is (中央级 / 部委级 /
普通) — 中央经济工作会议-class top-tier meetings and top-leadership
economic statements rank 2, ministry policy moves 1, ordinary market
information 0.

MEASURED on onejev-1.6-4b (``temp_scripts/probe_stimulus_wording.py`` /
``probe_stimulus_heldout.py`` / ``probe_market_wording*.py`` /
``probe_market_heldout.py`` / ``probe_industry_wording.py`` /
``probe_industry_heldout.py`` / ``probe_industry_round3.py`` — the
stimulus and market reads on a 221-article hand-labeled anchor sample
plus held-out title-pattern samples; the industry read on 349 anchors
(322 hand-labeled articles + 31 written for the registers the corpus is
thin on) plus six held-out bands):

  * gates are NOT the 0.5 noise floor — each read carries its own,
    calibrated on the anchors and checked on the held-out samples
    (numbers beside each constant below);
  * the stimulus proposition's probabilities are COMPRESSED (stimulus
    median ~0.4, ceremonial ~0.09–0.22 — 0.5 would keep only a third);
  * a POSITIVE enumeration of what counts outranks every negated
    exclusion list tried ("而不是礼节性会晤…", AUC 0.95 vs 0.97), and a
    separate "is it merely ceremonial / merely a recap" veto read adds
    nothing on top of the gates; the short bare propositions under-read
    their subject (the industry read's positive median 0.54 vs 0.77);
  * the stimulus and market reads ride the sentiment request's own state:
    a verdict-specific ``task`` framing looked better on the anchor
    sample but did not hold on the held-out one, and cost a second
    forward. The INDUSTRY read is the exception that proves the rule —
    it must judge from the TEXT, so it drops the article's industry TAG
    from its state (``VerdictRead.drop_state_fields``): the tag is the
    classifier's guess, the very thing an industry-relevance read is
    meant to check. With it in the state a short market flash read 0.68
    "industry" (0.19 blanked), and blanking it lifted the anchor AUC
    0.975 → 0.983 (non-industry p90 0.40 → 0.31);
  * wording a register in is what admits it: the industry proposition
    brings deep ENGINEERING Q&A (人形机器人设计, 昇腾推理优化) over the
    gate only through "技术进展" + "从业者" (0.29-0.38 without → 0.35-0.46
    with) at no cost on the reject side, while a broader variant ("行业
    分析 … 技术社区") bought +3 anchors for 6x the macro leakage.

  * ``JevDigestionConfig`` — the typed knobs of the reads.
  * ``VerdictRead`` / ``Verdict`` — one registered verdict read and its
    typed outcome for one article.
  * ``JevDigestionEngine`` — one article → one store-shaped row (async;
    the sanctioned sync client rides ``asyncio.to_thread``).
  * ``digest_new_articles_jev`` — the builds.text side task: digest the
    articles a news build just wrote and upsert their digestion rows
    (fail-soft — a host outage logs a warning, never fails the build).
    The fake-news detector (``fake_news.py``) rides EVERY row here too,
    same as the CLI loop.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from pydantic import BaseModel, Field

from llm_agents.news_digestions.agent import truncate_content
from llm_agents.news_digestions.fake_news import FakeNewsDetector
from llm_agents.news_digestions.store import fetch_pending_articles, upsert_digestions

logger = logging.getLogger(__name__)

JEV_MODEL = "onejev-1.6-4b"

INTENSITY_LEVELS = ["忽略", "轻微", "明显", "重大"]
# Magnitude floor: a confident direction on an 忽略-intensity read still
# lands near ±1.75 instead of ±5 (see module docstring).
INTENSITY_FLOOR = 0.35
MAX_CONTENT_CHARS = 4000  # jev reads a fact state — no long prose needed

# -- the market-STIMULUS read (the catalyst test) --------------------------
# A POSITIVE enumeration of the concrete content classes (a negated
# exclusion list measured worse).
STIMULUS_QUESTION = ("该新闻包含可能刺激市场的实质性内容：具体的政策措施、"
                     "经济数据发布、监管处罚或批准、公司重大经营或财务变化、"
                     "价格的重大变动、改变行业格局的技术或产品事件")
# Calibrated 2026-12-07 (module docstring): this proposition's
# probabilities are compressed well below the 0.5 noise floor; ceremonial
# items read ~0.09-0.22. Anchors at this gate: 51/55 stimulus kept, 1/31
# non-stimulus through; held-out: every pure 会见 / 出席 / 致辞 item
# rejected (highest such read 0.217).
STIMULUS_MIN_P = 0.23

# -- the market-RELEVANCE read ---------------------------------------------
# Names BOTH registers — the official one (news, policy documents, data)
# and the investor one (recaps, outlook, Q&A): either register alone
# under-read the other's material.
MARKET_QUESTION = ("该文属于财经新闻或投资者讨论：涉及股市、债市、基金、期货、"
                   "宏观经济、政策、行业或公司动态，包括政策文件、数据发布、"
                   "行情复盘、后市展望和相关观点")
# Calibrated 2026-12-07 (module docstring). Anchors at this gate: 50/55
# stimulus + 113/135 discussion / analysis items kept (the band's
# remainder is off-market), 1/31 ceremonial through (a macro-policy
# dialogue); held-out: daily recaps 120/120, concrete-event titles
# 111/120, purely ceremonial items below 0.25. The retired finance-
# relevance bool kept 72% of the market-relevant anchors at 3/31.
MARKET_MIN_P = 0.40

# -- the INDUSTRY-relevance read -------------------------------------------
# Names both registers (news AND investor / practitioner / netizen
# discussion) and the concrete content classes. "技术进展" + "从业者" is
# what brings deep ENGINEERING Q&A (人形机器人设计, 昇腾推理优化) over the
# gate — without them those read 0.29-0.38 (probe_industry_round3).
INDUSTRY_QUESTION = ("该文属于行业新闻或行业讨论：以某个具体行业或板块为主题，"
                     "内容包括该行业的公司动态、产品与技术进展、经营业绩、"
                     "产能供需、价格走势、行业政策，以及投资者、从业者和网友"
                     "在论坛、问答社区对该行业及其技术的讨论")
# Calibrated 2026-12-07 (module docstring), on the TAG-LESS state. Anchors
# at this gate: 84/101 industry kept, 5/184 non-industry through, 1/64
# multi-topic digests; held-out: tech forum Q&A 117/120, real-economy
# industry news 35/41, market-wide recaps 9/120 through, macro 1/103, and
# the ceremonial band's 5 through are a CEO's congressional hearing and a
# minister meeting an automaker's chairman (pattern mislabels — industry
# material).
INDUSTRY_MIN_P = 0.40

# -- the FUNDING-inflow read (keyword-gated) --------------------------------
# A POSITIVE enumeration of what counts, like the stimulus proposition.
# Runs ONLY on articles the funding keyword gate admits (module docstring:
# a static.keyword_maps category_type 'funding' match — below-gate
# articles are never read, so the gate's vocabulary bounds the read's
# reach, and this proposition only separates real inflow news from the
# vocabulary's own false positives).
FUNDING_QUESTION = ("该新闻明确表明有新增资金将要流入：国家队或政府背景资金"
                    "投资某个行业（如国家大基金、国调基金、险资、社保基金、"
                    "汇金增持）、产业资本宣布增资扩产或重大收购、基金大额"
                    "发行募资、或明确的增量资金入市安排")
# Calibrated 2026-12-07 on the live corpus (probe_funding_importance_gates
# + probe_gates_anchor): gate-matched RECENT articles — recaps / 晨报 that
# the vocabulary admits but carry no inflow event — read <= 0.251, while
# the real inflow anchors read above (险资举牌 0.641, 吸引增量资金入市
# 0.392); the gate breaks at 0.35, inside the measured 0.25-0.39 gap.
# KNOWN MISS (recorded): a 大基金减持 (OUTflow) discussion read 0.803 —
# the read keys on the inflow FRAMING (增量资金进场 talk) more than the
# flow's direction; the raw p_funding is stored, so a recalibration is a
# re-gate, never a re-read.
FUNDING_MIN_P = 0.35

# -- the policy-IMPORTANCE read (keyword-gated, score) ----------------------
# Code order = ascending importance: importance_rank =
# importance_rank_of(importance_score) — the calibrated thresholds map
# the raw expected level onto the 'news_importance' code (0 general /
# 1 ministry / 2 central).
IMPORTANCE_LEVELS = ["普通", "部委级", "中央级"]
# The score read's instructions name the three levels' content classes
# (the jev skill: state compact facts; the criteria list carries the
# labels, the instructions carry what each level MEANS).
IMPORTANCE_QUESTION = ("该新闻所涉政策或事件的重要性等级。"
                       "中央级=中央经济工作会议、政治局会议、中央财经委员会、"
                       "国务院常务会议等中央层级会议，最高层领导人的重要经济"
                       "表态，或重大刺激政策；"
                       "部委级=央行、发改委、财政部、证监会、金融监管总局等"
                       "部委出台的具体政策措施或重要数据发布；"
                       "普通=一般市场资讯、行情复盘或个体公司日常动态")


def importance_rank_of(score: float) -> int:
    """The expected importance level → its 'news_importance' rank code,
    through the CALIBRATED thresholds (probe_gates_anchor 2026-12-07: the
    国务院常务会议-class anchors read 1.70-1.90, ministry policy items
    ~0.7-1.3, recaps / routine trivia <= 0.86 — round() would tier the
    recaps 部委级, so the ranks break at 1.0 and 1.5):
    score >= 1.5 → 2 中央级, >= 1.0 → 1 部委级, else 0 普通. The ONE
    mapping behind importance_rank — the pipeline row and the backfill's
    re-read both go through it, so a re-read never contradicts a pipeline
    row; a recalibration is a re-map over the stored importance_score
    (a re-read only when the question itself changes)."""
    level = float(score)
    if level >= 1.5:
        return 2
    if level >= 1.0:
        return 1
    return 0


# Deterministic policy-importance refinements (2026-12-08 live corpus audit):
#   1. Official PBoC rate/policy notice pipelines (pboc_lpr, pboc_oma) carry
#      terse boilerplate titles ("公开市场业务公告 [2024]第6号") that jev
#      scores 0.75-0.98 (< 1.0) despite being ministry-level policy moves;
#      floor them at rank >= 1 (pboc_omo daily reverse-repo ops stay unfloored).
#   2. Direct PRC central-meeting communiqués from official gov pipelines
#      ("中共中央政治局召开会议", "中央经济工作会议在北京举行",
#      "主持召开国务院常务会议", etc.) floor at rank 2 when score >= 1.20
#      (excluding foreign Politburos and diplomatic/trivia titles, and NOT
#      matching ministry follow-up interviews like "某部谈落实...").
#   3. Dual-agenda rank-2 central economic meetings (e.g. December Politburo
#      communiqués pairing economic work with party discipline: p_stimulus
#      0.178-0.228 while is_market=True) preserve is_stimulus=True when
#      p_stimulus >= 0.15 so the Stimulus News filter never drops them.
_CENTRAL_COMMUNIQUE_TITLE_RE: re.Pattern[str] = re.compile(
    r"(中共)?中央政治局(召开会议|会议|常委会)"
    r"|中央经济工作会议(在北京举行|召开|举行)"
    r"|中央金融工作会议"
    r"|中央财经委员会.{0,8}会议"
    r"|主持召开国务院常务会议"
)
_CENTRAL_MEETING_STIMULUS_RE: re.Pattern[str] = re.compile(
    r"(中共中央政治局|中央政治局|政治局会议|政治局常委会"
    r"|中央经济工作会议|中央金融工作会议|中央财经委员会"
    r"|国务院常务会议|国常会)"
)
_FOREIGN_OR_TRIVIA_EXCLUDE_RE: re.Pattern[str] = re.compile(
    r"(越共|古共|老共|老挝|朝鲜|越南|古巴|会见|会谈|致电|贺电|吊电|不叫)"
)


class ImportanceRankResolver(BaseModel):
    """Deterministic policy-importance rank & dual-agenda stimulus resolver.

    Applied identically by ``JevDigestionEngine.digest_article``,
    ``JevDigestionEngine.read_importance``, and ``VerdictBackfill``'s
    reconciliation pass. Raw ``importance_score`` / ``p_stimulus`` are never
    mutated — only the derived discrete columns (``importance_rank``,
    ``is_stimulus``) resolve through this class.
    """

    pboc_ministry_sources: Tuple[str, ...] = Field(
        default=("pboc_lpr", "pboc_oma"),
        description="Official PBoC policy/rate notice sources floored at "
                    "ministry rank (>= 1).",
    )
    official_central_sources: Tuple[str, ...] = Field(
        default=("gov", "gov_yaowen", "gov_policy", "ndrc"),
        description="Official PRC gov pipelines eligible for the direct "
                    "central-meeting communiqué rank-2 floor.",
    )
    central_title_floor_score: float = Field(
        default=1.20, ge=0.0, le=2.0,
        description="Minimum raw importance_score required before the direct "
                    "central-meeting title floor promotes a row to rank 2.",
    )
    central_stimulus_min_p: float = Field(
        default=0.15, ge=0.0, le=1.0,
        description="Minimum raw p_stimulus for rank-2 market-relevant "
                    "central economic meetings to preserve is_stimulus=True.",
    )

    def resolve_rank(
        self,
        score: float,
        *,
        source: Optional[str] = None,
        title: Optional[str] = None,
    ) -> int:
        rank = importance_rank_of(score)
        src = (source or "").strip()
        ttl = title or ""
        if src in self.pboc_ministry_sources and rank < 1:
            rank = 1
        if (
            src in self.official_central_sources
            and rank < 2
            and float(score) >= self.central_title_floor_score
            and _CENTRAL_COMMUNIQUE_TITLE_RE.search(ttl)
            and not _FOREIGN_OR_TRIVIA_EXCLUDE_RE.search(ttl)
        ):
            rank = 2
        return rank

    def resolve_stimulus_flag(
        self,
        *,
        is_stimulus: bool,
        p_stimulus: Optional[float],
        is_market: bool,
        importance_rank: Optional[int],
        title: Optional[str],
    ) -> bool:
        if is_stimulus:
            return True
        if (
            importance_rank == 2
            and is_market
            and p_stimulus is not None
            and float(p_stimulus) >= self.central_stimulus_min_p
        ):
            ttl = title or ""
            if (
                _CENTRAL_MEETING_STIMULUS_RE.search(ttl)
                and not _FOREIGN_OR_TRIVIA_EXCLUDE_RE.search(ttl)
            ):
                return True
        return False


IMPORTANCE_RESOLVER = ImportanceRankResolver()


class VerdictRead(BaseModel):
    """One registered jev noul verdict the digestion row carries: the
    proposition, its gate and (by convention) its two columns — the raw
    read ``p_<key>`` and the gated bool ``is_<key>``."""

    key: str = Field(description="Question key AND column stem (the "
                                 "row's p_<key> / is_<key> columns).")
    question: str = Field(description="The noul proposition (the jev "
                                      "skill: noul is the safe read).")
    min_p: float = Field(ge=0.0, le=1.0,
                         description="The gate: the read at/above it "
                         "rounds the bool to True.")
    drop_state_fields: Tuple[str, ...] = Field(
        default=(), description="State facts this read must NOT see: it "
        "rides a copy of the state with them blanked (its own request; "
        "still one forward per question).")

    @property
    def p_column(self) -> str:
        return f"p_{self.key}"

    @property
    def bool_column(self) -> str:
        return f"is_{self.key}"


# The registry. A new verdict = one entry here + its columns in the DDL /
# store contract + its write action + a line in the backfill queue view
# (a KEYWORD-GATED verdict — funding — additionally rides the gate: its
# read runs only when the queue's match flag says the article is a
# candidate).
STIMULUS_READ = VerdictRead(key="stimulus", question=STIMULUS_QUESTION,
                            min_p=STIMULUS_MIN_P)
MARKET_READ = VerdictRead(key="market", question=MARKET_QUESTION,
                          min_p=MARKET_MIN_P)
# Drops the article's industry TAG — the classifier's guess, the very
# thing an industry-relevance read is meant to check (module docstring).
INDUSTRY_READ = VerdictRead(key="industry", question=INDUSTRY_QUESTION,
                            min_p=INDUSTRY_MIN_P,
                            drop_state_fields=("industry",))
FUNDING_READ = VerdictRead(key="funding", question=FUNDING_QUESTION,
                           min_p=FUNDING_MIN_P)
VERDICT_READS: Tuple[VerdictRead, ...] = (STIMULUS_READ, MARKET_READ,
                                          INDUSTRY_READ, FUNDING_READ)


class Verdict(BaseModel):
    """The typed outcome of one verdict read for one article."""

    key: str = Field(description="The read's key (which registered read).")
    p: float = Field(ge=0.0, le=1.0, description="The raw jev noul read.")
    flag: bool = Field(description="The read at/above the read's gate.")

    @property
    def p_column(self) -> str:
        return f"p_{self.key}"

    @property
    def bool_column(self) -> str:
        return f"is_{self.key}"


class JevDigestionConfig(BaseModel):
    """Typed knobs of the jev digestion read."""

    model: str = Field(default=JEV_MODEL, description="systemone model id")
    max_content_chars: int = Field(default=MAX_CONTENT_CHARS,
                                   ge=200, description="Title/body head the "
                                   "state's `headline` field may carry")
    intensity_floor: float = Field(default=INTENSITY_FLOOR, ge=0.0, le=1.0)
    read_timeout_s: float = Field(default=20.0, gt=0.0,
                                  description="Per-request read timeout "
                                  "(keep SHORT inside pipeline runs). A "
                                  "COLD model load outruns it — 16-30 s "
                                  "measured 2026-12-14 — which is why a "
                                  "batch warms the model up first "
                                  "(JevDigestionEngine.warm_up).")


class JevDigestionEngine:
    """One text.news article → one text.news_digestions row via jev."""

    def __init__(self, config: Optional[JevDigestionConfig] = None):
        self.config = config or JevDigestionConfig()

    # -- the read ---------------------------------------------------------

    def _build_state(self, article: Dict[str, Any]) -> Dict[str, Any]:
        """Compact fact state — typed fields beat a paragraph (jev skill)."""
        date = article["date"]
        return {
            "task": "评估这篇新闻对相关行业的情绪影响",
            "title": truncate_content(article.get("title"),
                                      self.config.max_content_chars // 2),
            "headline": truncate_content(article.get("content"),
                                         self.config.max_content_chars),
            "source": article.get("source") or "",
            "industry": article.get("industry_id") or "",
            "date": date.isoformat() if hasattr(date, "isoformat") else str(date),
            "word_count": int(article.get("word_count") or 0),
        }

    @staticmethod
    def _verdict_questions(reads: Iterable[VerdictRead]) -> Dict[str, Dict[str, Any]]:
        return {read.key: {"type": "noul", "instructions": read.question}
                for read in reads}

    @staticmethod
    def _verdict_plan(
        state: Dict[str, Any], reads: Iterable[VerdictRead],
    ) -> List[Tuple[Dict[str, Any], Tuple[VerdictRead, ...]]]:
        """The request plan for the given verdict reads:
        [(state, the reads asked on it)]. The first entry is the given
        state with the reads that see every fact; each distinct drop-set
        then gets ONE copy of the state with those fields BLANKED (set to
        "" — kept as a key: an untagged article carries ``industry: ""``,
        and that is the exact state the gates were calibrated on). The
        pipeline row and the backfill's re-read both run this plan, so a
        re-read never diverges from the row. Each question is its own
        forward whatever the request — a second request costs a round
        trip, never a forward."""
        reads = tuple(reads)
        plan = [(state, tuple(r for r in reads if not r.drop_state_fields))]
        for drop in dict.fromkeys(r.drop_state_fields for r in reads
                                  if r.drop_state_fields):
            plan.append(({**state, **{field: "" for field in drop}},
                         tuple(r for r in reads if r.drop_state_fields == drop)))
        return [entry for entry in plan if entry[1]]

    def _questions(self, verdicts: Iterable[VerdictRead] = (),
                   with_importance: bool = False
                   ) -> Dict[str, Dict[str, Any]]:
        questions: Dict[str, Dict[str, Any]] = {
            "bullish": {"type": "noul",
                        "instructions": "该新闻对相关行业构成利好"},
            "bearish": {"type": "noul",
                        "instructions": "该新闻对相关行业构成利空"},
            "intensity": {"type": "score",
                          "instructions": "该新闻对相关行业的影响强度",
                          "criteria": list(INTENSITY_LEVELS)},
        }
        questions.update(self._verdict_questions(verdicts))
        if with_importance:
            # The policy-importance score read rides the same batch (its
            # own forward either way — batching is correct now).
            questions["importance"] = {
                "type": "score",
                "instructions": IMPORTANCE_QUESTION,
                "criteria": list(IMPORTANCE_LEVELS),
            }
        return questions

    def _read_sync(self, state: Dict[str, Any],
                   questions: Optional[Dict[str, Dict[str, Any]]] = None
                   ) -> Dict[str, Any]:
        """The blocking systemone call (client side validates the contract;
        any breach raises LocalModelHostError like any other failure).
        ``questions`` overrides the full batch (the backfill's
        verdict-only reads) — same per-question forwards either way."""
        from server_cluster.llm.client import LocalModelHostClient

        response = LocalModelHostClient().systemone(
            state=state, questions=questions or self._questions(),
            read_timeout_s=self.config.read_timeout_s)
        return {key: answer.model_dump()
                for key, answer in response.answers.items()}

    def probe(self) -> None:
        """Liveness probe for the backfill's outage wait: ONE tiny read
        through the same client call every digestion uses — it succeeds
        only when the host is up AND its weights answer (a host that is
        still loading answers 503). Raises LocalModelHostError otherwise."""
        self._read_sync({"task": "liveness probe"},
                        {"ok": {"type": "noul", "instructions": "一加一等于二"}})

    async def warm_up(self, budget_s: float = 180.0) -> bool:
        """Cold-start guard before a batch of reads.

        The host pages jev's weights in ON the first request, and a
        cold load takes 16-30 s (measured 2026-12-14: 20.6 s to ready on
        a quiet GPU, 30.5 s while other pipelines shared it) — longer
        than the reads' 20 s ``read_timeout_s``. Without this guard the
        first articles of a batch that starts after an idle offload (the
        host's ``idle_offload_s`` is 10 min) fail soft on a read
        timeout and wait for the next run (observed 2026-12-14; the
        nightly normally dodges it only because the image stage's 60 s
        gate timeout loads the model first).

        The admin load route answers once the weights are in (it
        carries its own long timeout, ``budget_s``); ONE probe read
        then proves they answer. Never raises: False when the host is
        down or the load failed — the batch then runs exactly as
        before and fails per article."""
        from server_cluster.llm.client import LocalModelHostClient  # noqa: PLC041

        client = LocalModelHostClient()
        t0 = time.perf_counter()
        try:
            await asyncio.to_thread(client.load, self.config.model, budget_s)
            await asyncio.to_thread(self.probe)
        except Exception as exc:  # noqa: BLE001 — the reads own the fail-soft
            logger.warning("    [jev-digest] warm-up failed (%s: %s) — "
                           "the reads run anyway", type(exc).__name__, exc)
            return False
        logger.info("    [jev-digest] %s ready (%.1fs)", self.config.model,
                    time.perf_counter() - t0)
        return True

    # -- article → row -----------------------------------------------------

    @staticmethod
    def verdict(read: VerdictRead, p: float) -> Verdict:
        """The ONE gate behind each ``is_<key>`` — the pipeline row and the
        backfill's re-read both round through it, so a re-read never
        contradicts a pipeline row."""
        return Verdict(key=read.key, p=float(p), flag=bool(p >= read.min_p))

    async def digest_article(self, article: Dict[str, Any], *,
                             read_funding: bool = True,
                             read_importance: bool = True) -> Dict[str, Any]:
        """Digest one fetched text.news row into a store-shaped dict.

        The keyword-gated reads default ON: the callers that carry the
        gate (``digest_new_articles_jev``, the CLI's jev ``run``) pass the
        queue's ``match_funding`` / ``match_official`` flags, and a
        below-gate article skips that read — its ``p_funding`` /
        ``importance_score`` stay NULL (the "not a candidate" marker the
        backfill never queues on). A caller without a gate keeps the
        full read.

        Raises LocalModelHostError on transport/contract failure — the
        caller decides the fail-soft policy (the side task logs and
        continues; the CLI counts the article as failed).
        """
        reads = [read for read in VERDICT_READS
                 if read.key != "funding" or read_funding]
        plan = self._verdict_plan(self._build_state(article), reads)
        # The sentiment questions ride the first state together with the
        # verdict reads that see every fact; a read that must not see one
        # (the industry tag) gets its own tag-less request. The importance
        # score read rides the same batch when the gate admits the article.
        answers = await asyncio.to_thread(
            self._read_sync, plan[0][0],
            self._questions(plan[0][1], with_importance=read_importance))
        for variant_state, reads_ in plan[1:]:
            answers.update(await asyncio.to_thread(
                self._read_sync, variant_state,
                self._verdict_questions(reads_)))
        p_bull: float = answers["bullish"]["noul"]
        p_bear: float = answers["bearish"]["noul"]
        score: float = answers["intensity"]["score"]
        verdicts = [self.verdict(read, float(answers[read.key]["noul"]))
                    for read in reads if read.key in answers]
        intensity_norm = min(max(score / (len(INTENSITY_LEVELS) - 1), 0.0), 1.0)
        level = round((p_bull - p_bear) * 5.0 * (
            self.config.intensity_floor
            + (1.0 - self.config.intensity_floor) * intensity_norm), 2)
        level = max(-5.0, min(5.0, level))

        if level > 0.5:
            direction = "偏利好"
        elif level < -0.5:
            direction = "偏利空"
        else:
            direction = "中性"
        intensity_label = INTENSITY_LEVELS[
            min(int(round(score)), len(INTENSITY_LEVELS) - 1)]
        summary = (f"Jev 情绪判定：{direction}"
                   f"（P(利好)={p_bull:.2f}，P(利空)={p_bear:.2f}，"
                   f"影响强度={intensity_label}）。"
                   f"{str(article.get('title') or '')[:120]}")
        row: Dict[str, Any] = {
            "news_id": article["news_id"],
            "date": article["date"],
            "industry_id": article.get("industry_id"),
            "summary": summary,
            "sentiment_level": level,
            # Orthogonal component reads (stored alongside the composed
            # product — aggregations weight them independently; see the
            # text.news_digestions banner for the composition).
            "p_bullish": float(p_bull),
            "p_bearish": float(p_bear),
            "intensity_score": float(score),
            "llm_model": self.config.model,
        }
        # The verdict reads + their bools (jev-only: the generative chat
        # path writes neither and leaves the row to the backfill).
        for v in verdicts:
            row[v.p_column] = v.p
            row[v.bool_column] = v.flag
        if read_importance:
            # The keyword-gated importance pair — the raw expected level
            # and its resolved rank (the components pattern: a gate or rule
            # change re-maps the stored score without a re-read).
            imp_score = float(answers["importance"]["score"])
            row["importance_score"] = imp_score
            row["importance_rank"] = IMPORTANCE_RESOLVER.resolve_rank(
                imp_score,
                source=article.get("source"),
                title=article.get("title"),
            )
            if "is_stimulus" in row:
                row["is_stimulus"] = IMPORTANCE_RESOLVER.resolve_stimulus_flag(
                    is_stimulus=bool(row["is_stimulus"]),
                    p_stimulus=row.get("p_stimulus"),
                    is_market=bool(row.get("is_market")),
                    importance_rank=row["importance_rank"],
                    title=article.get("title"),
                )
        return row

    async def read_verdicts(self, article: Dict[str, Any],
                            keys: Iterable[str]) -> Dict[str, Verdict]:
        """The named verdict reads ALONE (their own forwards, no sentiment
        batch) — the backfill's per-row read. Same state plan, questions
        and gates ``digest_article`` writes, so a re-read is byte-identical
        to the pipeline's. Returns {key: Verdict}; raises
        LocalModelHostError like the full read (the caller owns the
        fail-soft policy)."""
        wanted = [read for read in VERDICT_READS if read.key in set(keys)]
        verdicts: Dict[str, Verdict] = {}
        for state, reads in self._verdict_plan(self._build_state(article),
                                               wanted):
            answers = await asyncio.to_thread(
                self._read_sync, state, self._verdict_questions(reads))
            verdicts.update(
                (read.key, self.verdict(read, float(answers[read.key]["noul"])))
                for read in reads)
        return verdicts

    async def read_importance(self, article: Dict[str, Any]) -> Tuple[float, int]:
        """The policy-importance score read ALONE (its own forward, no
        sentiment batch) — the backfill's per-row read. Same state and
        question ``digest_article(read_importance=True)`` writes, so a
        re-read rounds byte-identically to the pipeline row. Returns
        (importance_score, importance_rank); raises LocalModelHostError
        like the other reads (the caller owns the fail-soft policy)."""
        answers = await asyncio.to_thread(
            self._read_sync, self._build_state(article), {
                "importance": {"type": "score",
                               "instructions": IMPORTANCE_QUESTION,
                               "criteria": list(IMPORTANCE_LEVELS)},
            })
        score = float(answers["importance"]["score"])
        return score, IMPORTANCE_RESOLVER.resolve_rank(
            score,
            source=article.get("source"),
            title=article.get("title"),
        )


async def digest_new_articles_jev(
    conn,
    news_ids: Sequence[int],
    *,
    concurrency: int = 4,
    config: Optional[JevDigestionConfig] = None,
) -> Dict[str, int]:
    """builds.text side task: jev-digest the given news_ids.

    Fetches the full article rows still missing a digestion row
    (idempotent — an article digested by an earlier run is skipped),
    warms the model up (``JevDigestionEngine.warm_up``), runs the
    engine under a small semaphore and upserts each row as it
    completes. Returns {digested, failed, pending}. Raises nothing
    except on a dead DB connection — a jev failure is per-article.

    ``concurrency`` stays small and the host's jev lane stays
    single-item (``systemone.max_batch = 1``) ON PURPOSE — the
    2026-12-14 batch study (``temp_scripts/text_gpu_study/jev_ocr``):

    * The lane runs one forward at a time, so articles in flight only
      queue: 9.8 forwards/s with 1 in flight, 10.6 with 4, no more with
      8 (a quiet GPU; 104 ms per forward, near the raw model's floor).
      The stage's cost is the 11.6 forwards an article needs, 84.8% of
      their prompt tokens the same article state re-prefilled per
      question — a caller-side pool cannot touch that.
    * Opening the lane's batch (``max_batch`` 4) buys 1.5-1.7x and
      costs exactness: only 38-44% of the reads stay bit-identical
      (|dp| up to 0.021 on the intensity score, 0.008 on the gated
      nouls), the gates above were calibrated on single reads, and
      0.3-4.7% of the stored reads sit within that drift of a gate. A
      re-read must reproduce the stored row byte for byte (the
      backfill's contract), so the batched lane is not a good choice
      here.
    * Sharing the state between a request's questions (prefill the
      common prefix once, read each question's tail against the cached
      state — ``JevBackend._systemone_locked``) is the other lever on
      those tokens: 1.3x serial, 3.3x with the tails batched, and not
      exact either (50 / 72 of 169 reads bit-identical, |dp| up to
      0.016, the rounded sentiment level moving on 12 / 7 of 16
      articles). Kept as the plain per-question forward for the same
      reason.
    """
    articles: List[Dict[str, Any]] = await fetch_pending_articles(
        conn, news_ids=list(news_ids))
    if not articles:
        return {"digested": 0, "failed": 0, "pending": 0}
    engine = JevDigestionEngine(config)
    detector = FakeNewsDetector()
    # the weights in VRAM before the first read's 20 s clock starts
    # (a cold load outruns it — the detector rides the same model)
    await engine.warm_up()
    sem = asyncio.Semaphore(max(1, concurrency))

    async def run_one(article: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        async with sem:
            try:
                # The keyword gates (module docstring): the queue's match
                # flags say whether the funding / importance reads run at
                # all — a below-gate article keeps those columns NULL.
                return await detector.annotate_row(
                    await engine.digest_article(
                        article,
                        read_funding=bool(article.get("match_funding", True)),
                        read_importance=bool(article.get("match_official",
                                                         True))),
                    article, conn=conn)
            except Exception as exc:  # one bad read never kills the build
                failed_article = article["news_id"]
                logger.warning("    [jev-digest] news_id=%s failed: %s: %s",
                               failed_article, type(exc).__name__, exc)
                return None

    rows = await asyncio.gather(*(run_one(a) for a in articles))
    digested = [row for row in rows if row is not None]
    if digested:
        # ONE store pass for the whole batch: the upsert, the search_tsv
        # write and the lexicon-DF refresh each run once (the per-article
        # call re-ran the whole-table ts_stat for every digested article).
        await upsert_digestions(conn, digested)
    ok = len(digested)
    pending = await fetch_pending_articles(conn, news_ids=list(news_ids))
    return {"digested": ok, "failed": len(articles) - ok, "pending": len(pending)}
