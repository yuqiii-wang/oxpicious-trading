"""The news classification engine (text.news_classify.classifier).

Class-first rule chains over text.news origins and items:

  * ``NewsOriginClassifier``  — source → (news_type, provider_type) via
    ordered per-axis rules (exact map → official-media guard → social
    guard → semantic default). The registry sync
    (text.news_audit ProviderRegistryStep) is the writer; the frame API
    serves whole-frame reads.
  * ``NewsScopeClassifier``   — title + industry/sector tags → the
    label_dim 'news_scope_kind' code (market_all / market_recap /
    industry / sector), the per-item twin of text.news_text_daily's
    scope rows. Owns the broad-market recap title rule (moved here from
    builds/text/keywords.py 2026-11-29 — builds.text re-imports it).
  * ``NewsCategoryHintClassifier`` — source + title → a deterministic
    news_category code for the fake-news detector's low-confidence
    fallback (announcements pin 99 other, ai_daily pins analysis, zhihu
    asking-titles pin discussion; everything else stays 99).

cudf contract: the frame APIs are pure whole-frame Series ops — isin /
lowered ``str.contains`` / scalar-broadcast ``Series.where`` chains —
no host-ndarray hybrids, no ``.map(dict)`` (the exact map resolves
through a tiny lookup MERGE, the numba-safe form). Frames carry int64
label codes end-to-end; rule names never ride a frame.
"""
from __future__ import annotations

import re
from abc import ABC, abstractmethod
from typing import Sequence

import pandas as pd
from pydantic import BaseModel

from _common.labels import NEWS_SCOPE_KIND_CODE

from text.news_classify.config import (
    AI_DIGEST_HINT_CODE,
    AI_DIGEST_SOURCE_EXACT,
    ANNOUNCEMENT_HINT_CODE,
    ANNOUNCEMENT_SOURCE_EXACT,
    ASKING_TITLE_HINT_CODE,
    ASKING_TITLE_RE,
    DEFAULT_NEWS_TYPE_CODE,
    DEFAULT_PROVIDER_TYPE_CODE,
    HINT_DEFAULT_CODE,
    OFFICIAL_MEDIA_NEWS_TYPE_CODE,
    OFFICIAL_MEDIA_PROVIDER_TYPE_CODE,
    OFFICIAL_MEDIA_SOURCE_SUBSTRINGS,
    SOURCE_NEWS_TYPE,
    SOURCE_PROVIDER_TYPE,
    SOCIAL_MEDIA_NEWS_TYPE_CODE,
    SOCIAL_MEDIA_PROVIDER_TYPE_CODE,
    SOCIAL_MEDIA_SOURCE_SUBSTRINGS,
)

# ---------------------------------------------------------------------------
# General daily broad-market recaps (the recap title rule)
# ---------------------------------------------------------------------------
# A recap item IS a broad-market view, but its body name-drops sectors and 15
# of the 21 catalog sectors precede BROAD in rule order, so the earliest-match
# rule almost never picks a BROAD industry for it. Title shape decides: a
# broad-market term AND a market-session term in the TITLE (calibrated
# 2026-10-03 against all 25 866 distinct text.news titles — every match is a
# market recap/analysis/commentary piece; 查询 excludes the single-stock
# quote-lookup posts 「…股票行情…走势查询」). Moved here from
# builds/text/keywords.py 2026-11-29 (the scope classifier's first rule);
# builds.text re-imports the public names.

BROAD_MARKET_RECAP_INDUSTRY_ID = "BROAD_SSE"
_BROAD_RECAP_TERM = r"A\s*股|股市|大盘|沪指|上证指数|股票市场"
_BROAD_RECAP_SESSION_TERM = r"行情|市场|走势|收盘|收评|午评|开盘|复盘"
_BROAD_RECAP_QUOTE_LOOKUP = r"查询"


def is_general_broad_recap_title(title: str) -> bool:
    """True when *title* names a general daily broad-market recap item."""
    return bool(re.search(_BROAD_RECAP_TERM, title)
                and re.search(_BROAD_RECAP_SESSION_TERM, title)
                and not re.search(_BROAD_RECAP_QUOTE_LOOKUP, title))


# ---------------------------------------------------------------------------
# Origin rules (source → one label code)
# ---------------------------------------------------------------------------

class OriginTypeRule(ABC):
    """One ordered origin-classification rule.

    ``classify`` is the scalar form: the FIRST rule whose ``classify``
    returns a code wins. ``frame_codes`` is the vectorized twin for the
    whole-frame path — an int64-capable Series carrying the rule's code
    where it matches and NaN where it does not (the ``Series.where``
    chain consumes exactly that shape).
    """

    name: str

    @abstractmethod
    def classify(self, source: str) -> int | None:
        """The rule's code for *source*, or None when it does not match."""

    @abstractmethod
    def frame_codes(self, sources: pd.Series) -> pd.Series:
        """Code-per-row (NaN = no match) over a lowered-ready source column."""


class ExactSourceRule(OriginTypeRule):
    """Exact source → code map (the pipeline-owned sources)."""

    def __init__(self, name: str, mapping: dict[str, int]):
        self.name = name
        self.mapping = mapping

    def classify(self, source: str) -> int | None:
        return self.mapping.get(source)

    def frame_codes(self, sources: pd.Series) -> pd.Series:
        # The numba-safe lookup form: a tiny code frame MERGED on the
        # source key (never Series.map(dict) — cudf-dtypes), index kept
        # via a reset/restore round-trip since hash joins drop it.
        lut = pd.DataFrame({
            "src": list(self.mapping.keys()),
            "code": list(self.mapping.values()),
        })
        joined = (
            pd.DataFrame({"src": sources})
            .reset_index()
            .merge(lut, how="left", left_on="src", right_on="src")
            .set_index("index")
        )
        return joined["code"].astype("float64").rename("code")


class SubstringSourceRule(OriginTypeRule):
    """One fixed code for every source whose LOWERED text contains any
    of the family's needles (the official-media / social guards)."""

    def __init__(self, name: str, needles: tuple[str, ...], code: int):
        self.name = name
        self.needles = tuple(n.lower() for n in needles)
        self.code = code

    def classify(self, source: str) -> int | None:
        lowered = source.lower()
        return self.code if any(n in lowered for n in self.needles) else None

    def frame_codes(self, sources: pd.Series) -> pd.Series:
        lowered = sources.str.lower()
        mask = lowered.str.contains(self.needles[0], regex=False)
        for needle in self.needles[1:]:
            mask = mask | lowered.str.contains(needle, regex=False)
        codes = pd.Series(float("nan"), index=sources.index, dtype="float64")
        return codes.where(~mask, float(self.code))


class DefaultSourceRule(OriginTypeRule):
    """The semantic DEFAULT every unmapped source falls through to —
    always the chain's terminal rule."""

    def __init__(self, name: str, code: int):
        self.name = name
        self.code = code

    def classify(self, source: str) -> int | None:
        return self.code

    def frame_codes(self, sources: pd.Series) -> pd.Series:
        return pd.Series(float(self.code), index=sources.index, dtype="float64")


class NewsOriginClassification(BaseModel):
    """Typed outcome of one origin classify (mirrors the registry sync's
    NewsProviderOriginRow type columns; the rule names make every
    written code auditable back to the rule table that produced it)."""

    source: str
    news_type: int
    provider_type: int
    news_type_rule: str
    provider_type_rule: str


class NewsOriginClassifier:
    """source → (news_type, provider_type) via two ordered rule chains."""

    def __init__(self,
                 news_type_rules: Sequence[OriginTypeRule],
                 provider_type_rules: Sequence[OriginTypeRule]):
        self.news_type_rules = list(news_type_rules)
        self.provider_type_rules = list(provider_type_rules)

    @classmethod
    def standard(cls) -> "NewsOriginClassifier":
        """The canonical rule order — exact pipeline map first, then the
        OFFICIAL-MEDIA guard, then the SOCIAL guard, then the semantic
        default (official beats social: the outlet, not a platform
        handle, decides the family)."""
        return cls(
            news_type_rules=[
                ExactSourceRule("pipeline_exact", SOURCE_NEWS_TYPE),
                SubstringSourceRule("official_media",
                                    OFFICIAL_MEDIA_SOURCE_SUBSTRINGS,
                                    OFFICIAL_MEDIA_NEWS_TYPE_CODE),
                SubstringSourceRule("social_platform",
                                    SOCIAL_MEDIA_SOURCE_SUBSTRINGS,
                                    SOCIAL_MEDIA_NEWS_TYPE_CODE),
                DefaultSourceRule("web_article_default",
                                  DEFAULT_NEWS_TYPE_CODE),
            ],
            provider_type_rules=[
                ExactSourceRule("pipeline_exact", SOURCE_PROVIDER_TYPE),
                SubstringSourceRule("official_media",
                                    OFFICIAL_MEDIA_SOURCE_SUBSTRINGS,
                                    OFFICIAL_MEDIA_PROVIDER_TYPE_CODE),
                SubstringSourceRule("social_platform",
                                    SOCIAL_MEDIA_SOURCE_SUBSTRINGS,
                                    SOCIAL_MEDIA_PROVIDER_TYPE_CODE),
                DefaultSourceRule("web_default",
                                  DEFAULT_PROVIDER_TYPE_CODE),
            ],
        )

    def _classify_axis(self, source: str,
                       rules: Sequence[OriginTypeRule]) -> tuple[int, str]:
        for rule in rules:
            code = rule.classify(source)
            if code is not None:
                return code, rule.name
        raise RuntimeError(  # pragma: no cover — DefaultSourceRule is terminal
            "origin rule chain has no terminal default rule")

    def classify(self, source: str) -> NewsOriginClassification:
        news_type, nt_rule = self._classify_axis(source, self.news_type_rules)
        provider_type, pt_rule = self._classify_axis(
            source, self.provider_type_rules)
        return NewsOriginClassification(
            source=source, news_type=news_type, provider_type=provider_type,
            news_type_rule=nt_rule, provider_type_rule=pt_rule,
        )

    def classify_frame(self,
                       frame: pd.DataFrame,
                       source_col: str = "source") -> pd.DataFrame:
        """Whole-frame origin classify — a two-column frame (int64 codes)
        aligned to *frame*'s index; the vectorized twin of
        :meth:`classify` (same rules, same first-hit-wins order)."""
        return pd.DataFrame({
            "news_type": self._chain_frame(
                frame[source_col], self.news_type_rules,
                DEFAULT_NEWS_TYPE_CODE),
            "provider_type": self._chain_frame(
                frame[source_col], self.provider_type_rules,
                DEFAULT_PROVIDER_TYPE_CODE),
        }, index=frame.index)

    @staticmethod
    def _chain_frame(sources: pd.Series,
                     rules: Sequence[OriginTypeRule],
                     default_code: int) -> pd.Series:
        """First-hit-wins over the reversed rule chain: later rules only
        fill rows no earlier rule matched (NaN)."""
        codes = pd.Series(int(default_code), index=sources.index,
                          dtype="int64")
        for rule in reversed(rules[:-1]):  # the terminal default is the init
            rule_codes = rule.frame_codes(sources)
            codes = codes.where(
                rule_codes.isna(),
                rule_codes.fillna(0).astype("int64"),
            )
        return codes


# ---------------------------------------------------------------------------
# Item scope rules (title + tags → news_scope_kind)
# ---------------------------------------------------------------------------

class NewsScopeClassifier:
    """Per-item market-breadth scope — the label_dim 'news_scope_kind'
    code, from the article's industry/sector tags + title shape.

    Priority (first match wins):
      1. general broad-market recap title      → market_recap
      2. industry tag, other than BROAD_SSE    → industry
      3. BROAD_SSE tag without a recap title   → market_all (broad-market
         commentary that is not a session recap)
      4. sector tag only (no industry)         → sector
      5. nothing tagged                        → market_all

    The scalar/whole-frame twins share the same rule order; the frame
    path recomputes the recap regex over the title column (same
    patterns, so scalar and vectorized agree by construction).
    """

    def __init__(self, broad_industry_id: str = BROAD_MARKET_RECAP_INDUSTRY_ID):
        self.broad_industry_id = broad_industry_id

    def classify(self, title: str, industry_id: str | None,
                 sector_id: str | None) -> int:
        if is_general_broad_recap_title(title):
            return NEWS_SCOPE_KIND_CODE["market_recap"]
        industry = industry_id or ""
        if industry and industry != self.broad_industry_id:
            return NEWS_SCOPE_KIND_CODE["industry"]
        if industry == self.broad_industry_id:
            return NEWS_SCOPE_KIND_CODE["market_all"]
        if sector_id:
            return NEWS_SCOPE_KIND_CODE["sector"]
        return NEWS_SCOPE_KIND_CODE["market_all"]

    def classify_frame(self, frame: pd.DataFrame) -> pd.Series:
        """int64 scope codes over a frame carrying ``title``,
        ``industry_id``, ``sector_id`` (nulls allowed in the tags)."""
        title = frame["title"].fillna("")
        industry = frame["industry_id"].fillna("")
        sector = frame["sector_id"].fillna("")
        recap = (title.str.contains(_BROAD_RECAP_TERM, regex=True)
                 & title.str.contains(_BROAD_RECAP_SESSION_TERM, regex=True)
                 & ~title.str.contains(_BROAD_RECAP_QUOTE_LOOKUP, regex=True))
        has_industry = industry != ""
        is_broad = industry == self.broad_industry_id
        has_sector_only = (sector != "") & ~has_industry
        codes = pd.Series(int(NEWS_SCOPE_KIND_CODE["market_all"]),
                          index=frame.index, dtype="int64")
        codes = codes.where(~has_sector_only,
                            int(NEWS_SCOPE_KIND_CODE["sector"]))
        codes = codes.where(~has_industry,
                            int(NEWS_SCOPE_KIND_CODE["industry"]))
        codes = codes.where(~(is_broad & ~recap),
                            int(NEWS_SCOPE_KIND_CODE["market_all"]))
        codes = codes.where(~recap, int(NEWS_SCOPE_KIND_CODE["market_recap"]))
        return codes


# ---------------------------------------------------------------------------
# Category hint rules (source + title → news_category fallback)
# ---------------------------------------------------------------------------

class NewsCategoryHintClassifier:
    """Deterministic discourse-category hints — the fake-news detector's
    FALLBACK when its jev argmax gates out below confidence (never a
    replacement for a confident read). Priority:

      1. ai_daily                → analysis (the digest is analysis by
                                 construction)
      2. announcement sources    → other (out of the discourse taxonomy —
                                 the structural 97-100%-99 shape)
      3. zhihu asking-title      → discussion (the 明天怎么走 shape)
      4. everything else         → other (the taxonomy's honest 99)
    """

    def __init__(self) -> None:
        self._announcements = sorted(ANNOUNCEMENT_SOURCE_EXACT)
        self._ai_digest = sorted(AI_DIGEST_SOURCE_EXACT)

    def classify(self, source: str, title: str) -> int:
        if source in AI_DIGEST_SOURCE_EXACT:
            return AI_DIGEST_HINT_CODE
        if source in ANNOUNCEMENT_SOURCE_EXACT:
            return ANNOUNCEMENT_HINT_CODE
        if (source == "zhihu" and ASKING_TITLE_RE.search(title)):
            return ASKING_TITLE_HINT_CODE
        return HINT_DEFAULT_CODE

    def classify_frame(self, frame: pd.DataFrame) -> pd.Series:
        """int64 hint codes over a frame carrying ``source`` and
        ``title`` — the vectorized twin of :meth:`classify`."""
        source = frame["source"]
        title = frame["title"].fillna("")
        codes = pd.Series(int(HINT_DEFAULT_CODE), index=frame.index,
                          dtype="int64")
        codes = codes.where(
            ~title.str.contains(ASKING_TITLE_RE.pattern, regex=True)
            | (source != "zhihu"),
            ASKING_TITLE_HINT_CODE)
        codes = codes.where(
            ~source.isin(self._announcements), ANNOUNCEMENT_HINT_CODE)
        codes = codes.where(~source.isin(self._ai_digest), AI_DIGEST_HINT_CODE)
        return codes
