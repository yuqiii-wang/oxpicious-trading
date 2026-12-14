"""Holder registry for builds.financial_report — entity matching + the
rule-driven holder-type inference against stats.sec_holders.

holder_id = the normalized canonical name (name-as-id — reports print
full legal names, so the id is stable; a rename is a different entity).
The normalization (:func:`normalize_holder_name`) is the ONE implementation
shared by every path that forms an id (the keyword extractor, the SSE
structured payload, the registry resolve), so the same printed holder lands
on ONE id whichever report printed it:

  * whitespace next to CJK / fullwidth text is dropped (PDF text inserts
    spurious line breaks inside Chinese names), Latin word boundaries keep
    single spaces (``HKSCC NOMINEES<br>LIMITED`` stays two words, ``UBS
    (LUX) EQUITY FUND`` keeps the spaces around its brackets, and a
    line-wrapped ``NOMINEE`` / ``S`` is one word);
  * full-width parentheses / percent fold to half-width;
  * the DASH FAMILY folds to the full-width hyphen (``－`` U+FF0D — the
    form most reports print): em dash / en dash / ASCII hyphen are the same
    account separator in other reports, and left verbatim they split one
    holder across ids (42 id pairs / 540 position rows on 2026-12-05);
  * the printed TABLE ARTIFACTS never enter an id — the rank prefix
    (``5、`` / ``3.``), the footnote marker (``注2``), a trailing punctuation
    scrap, a fused trailing digit run (the same shapes the type rule's
    ``normalize`` spec lists in database/sec_statics/holder_type_rules.json),
    and the ``#`` a report's footnote mark converts to ahead of the name
    (``#黄维钦`` — 56 rows under their own ids on 2026-12-06).

The entity CLASS is not decided here. It is the verdict of the JSON rule
``database/sec_statics/holder_type_rules.json``
(:class:`database.sec_statics.holder_type_rules_store.HolderTypeRuleSet`
— the single hand-editable source of record for the ``sec_owner_type`` /
``sec_owner_sub_type`` codes on ``stats.sec_holders.type`` / ``sub_type``
and their mirror on the position rows). This module feeds that rule a
holder name plus the 股东性质 natures observed for it, and owns the
name-as-id matching and the is_self test. A verdict is re-derived on
every resolve — never read back from the registry — so a holder's type
always follows the current rule (``builds.financial_report
--reclassify`` re-derives the whole stored registry after a rule edit).

The resolve-time verdict sees only the one row's nature; the rule wants
the holder's WHOLE nature set, so the build follows the position write
with the type pass (:class:`builds.financial_report.reclassify.
HolderReclassifier`) for exactly the holders it wrote.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from database.sec_statics.holder_type_rules_store import HolderTypeRuleSet

# the buyback account / the company itself
RE_BUYBACK = re.compile(r"回购专用证券账户|回购专用")

# CJK ideographs + CJK punctuation + full-width forms + general punctuation
# (quotes, dashes): whitespace next to any of these is a line-break artifact.
_CJK = "\u4e00-\u9fff\u3000-\u303f\uff00-\uffef\u2000-\u206f"

# invisible / no-break characters the PDF converter leaves in cells
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\ufeff"), None)

# full-width → half-width folds; the dash family → the full-width hyphen
_FOLD = str.maketrans({
    "（": "(", "）": ")", "％": "%", "＃": "#",
    "\u2014": "\uff0d", "\u2013": "\uff0d", "-": "\uff0d",
})

# the printed table artifacts that must never enter an id: a leading scrap /
# the rank prefix (``5、`` / ``3.`` — or a bare rank fused onto the name,
# ``1中兴新``), the footnote marker (``注2`` / ``(注2)``), a trailing
# punctuation scrap, a digit run fused onto the name end by a split number
# cell; the ``#`` a report's footnote mark converts to (full-width folded)
# ahead of the name
_RE_LEADING_SCRAP = re.compile(r"^[\s、.．#]+")
_RE_RANK_PREFIX = re.compile(
    r"^(?:(?:[1-9]|1[0-2])(?=[\u4e00-\u9fff])|\d{1,2}\s*[、.．])")
_RE_FOOTNOTE_SUFFIX = re.compile(r"(?:[(]?注\d{1,2}[)]?\s*)+$")
# the alias a report prints after the name — ``(以下简称“深铁集团”)`` /
# ``(简称“中兴新”)``: the same entity's plain name in the other reports
_RE_ALIAS_TAIL = re.compile(r"[(](?:以下)?简称[^()]*[)]$")
_RE_TRAILING_SCRAP = re.compile(r"[\s、.．－—–\-]+$")
_RE_FUSED_DIGITS = re.compile(r"(?:\d{1,3}(?:,\d{3})+|\d{7,})$")

# Latin corporate words a PDF line wrap cut in the middle (``NATIO`` /
# ``NAL``, ``INTERNATION`` / ``AL``): the halves rejoin when they make one
# of these; two real words (``HONG KONG``) do not
_LATIN_WORDS = frozenset(
    "INTERNATIONAL NATIONAL CORPORATION SECURITIES LIMITED UNLIMITED HOLDINGS "
    "INVESTMENT MANAGEMENT ASSOCIATION FOUNDATION INSURANCE FINANCIAL GLOBAL "
    "NOMINEES TRUSTEE CUSTODIAN COMPANY PARTNERS PARTNERSHIP AUTHORITY "
    "UNIVERSITY SOVEREIGN BERKSHIRE HATHAWAY VANGUARD GREENWOODS OVERSEAS".split())
_RE_LATIN_PAIR = re.compile(r"([A-Za-z]{3,}) ([A-Za-z]{2,})")


def _heal_latin_wrap(text: str) -> str:
    """Rejoin a Latin word the report's line wrap broke in two."""
    def _join(m: "re.Match[str]") -> str:
        halves = m.group(1) + m.group(2)
        return halves if halves.upper() in _LATIN_WORDS else m.group(0)
    return _RE_LATIN_PAIR.sub(_join, text)


def normalize_holder_name(holder_name: str) -> str:
    """The name-as-id normalization (ONE implementation shared by the
    extractor and the registry): drop whitespace next to CJK / fullwidth
    text, collapse the rest to single spaces, fold full-width parens /
    percent and the dash family, then strip the printed table artifacts
    (rank prefix, footnote marker, a leading ``#``, trailing scrap). Never
    returns an empty string for a non-empty input — the base-normalized text
    stands when the artifact strip would consume the whole name."""
    text = (holder_name or "").translate(_INVISIBLE).strip()
    text = text.translate(_FOLD)
    text = re.sub(rf"(?<=[{_CJK}])\s+|\s+(?=[{_CJK}])", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = _heal_latin_wrap(text)
    # a line-wrapped plural / possessive (``NOMINEE`` / ``S`` on the next
    # line of the cell) is one word
    text = re.sub(r"(?<=[A-Za-z]) ([A-Z])(?=[\s()|]|$)", r"\1", text)
    base = text
    for _ in range(3):
        stripped = _RE_RANK_PREFIX.sub(
            "", _RE_LEADING_SCRAP.sub("", text), count=1)
        stripped = _RE_FUSED_DIGITS.sub(
            "", _RE_TRAILING_SCRAP.sub(
                "", _RE_ALIAS_TAIL.sub("", _RE_FOOTNOTE_SUFFIX.sub("", stripped))))
        if stripped == text:
            break
        text = stripped
    text = _RE_TRAILING_SCRAP.sub("", text).strip()
    return text or base


class HolderRegistry:
    """Match holder entities and resolve their rule verdicts; the resolved
    rows are what :class:`builds.financial_report.upsert.HolderUpsert`
    writes to stats.sec_holders."""

    def __init__(
        self,
        rule_set: HolderTypeRuleSet,
        existing: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> None:
        # {holder_id: {name, type, sub_type, aliases}} — loaded by the
        # pipeline from the DB; only the stored aliases are reused (the
        # type is always the rule's current verdict).
        self.rule_set = rule_set
        self.existing = existing or {}

    def resolve(
        self,
        holder_name: str,
        holder_nature: Optional[str] = None,
        sec_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Resolve one verbatim holder name → the registry row dict
        (holder_id / name / type / sub_type as label_dim codes / aliases)."""
        holder_id = self.normalize(holder_name)
        prior = self.existing.get(holder_id)
        natures: List[str] = [holder_nature] if holder_nature else []
        verdict = self.rule_set.classify(holder_id, natures)
        return {
            "holder_id": holder_id,
            "name": holder_id,
            "type": verdict.type_code,
            "sub_type": verdict.sub_type_code,
            "aliases": self._merged_aliases(holder_id, prior, holder_name),
        }

    @staticmethod
    def normalize(holder_name: str) -> str:
        """The canonical name-as-id (see :func:`normalize_holder_name`)."""
        return normalize_holder_name(holder_name)

    @staticmethod
    def _merged_aliases(
            holder_id: str, prior: Optional[Dict[str, Any]], verbatim: str,
    ) -> List[str]:
        aliases = list((prior or {}).get("aliases") or [])
        for variant in (holder_id, verbatim.strip()):
            if variant and variant not in aliases:
                aliases.append(variant)
        return aliases

    def is_self(self, holder_id: str, sec_name: Optional[str]) -> bool:
        """TRUE for the security itself or its buyback account."""
        if RE_BUYBACK.search(holder_id):
            return True
        if sec_name and sec_name.strip() and sec_name.strip() in holder_id:
            return True
        return False
