"""Reader + evaluator for the holder-entity type rule (holder_type_rules.json).

``database/sec_statics/holder_type_rules.json`` is the single hand-editable
source of record for the holder entity class — ``stats.sec_holders.type`` /
``sub_type`` and their mirror ``stats.sec_holder_positions.holder_type`` /
``sub_type`` (label_dim domains ``sec_owner_type`` / ``sec_owner_sub_type``).
No classification vocabulary lives in Python: this module is the ONE small
interpreter over the JSON (the role ``classification.py`` plays for the
index rulesets), and ``builds.financial_report`` only feeds it names.

Principle (user-directed 2026-12-05, "人寿保险 should be insurance but
labelled as fund"): a holder's type is the business class of whoever OWNS
the account. A pooled product (fund / asset-management plan / trust plan /
pension plan / wealth product) is its own owner — ``fund`` — even when the
printed name starts with the product's custodian bank / broker or its
manager; an institution's own account (insurer 传统 / 分红 / 万能 accounts,
自有资金) keeps the institution's class.

Evaluation (:meth:`HolderTypeRuleSet.classify`):

  1. the name is normalized (rank prefix ``N、``, trailing 注N marks and
     glued share counts stripped) and split on the dash family into
     segments — ``head`` = the first, ``tail`` = the rest;
  2. every segment gets a business IDENTITY from the ordered
     ``business_identity`` table (fund_manager / asset_manager / broker /
     bank / insurance, or none);
  3. ``overrides`` pins exact holder ids; then ``rules`` is an ordered
     first-match list — each rule's ``when`` conditions AND together, its
     ``then`` names the type (a label, or ``$identity`` for the identity
     that satisfied the condition) and optionally a sub_type;
  4. a rule that names no sub_type gets the STATE-OWNED mirror: the
     ``state_owned`` flag (the 国有法人 nature, or an explicit state-owned
     name token) maps the type to its ``state_<business>`` sub_type.

The natures are the holder's OBSERVED 股东性质 values across its position
rows (the registry grain has no nature of its own — the build aggregates
them). A malformed rule file raises :class:`ValueError` at load: a silent
fallback would rewrite the whole registry to the default class.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Annotated, Dict, FrozenSet, Iterable, Literal, Optional, Tuple

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from _common.labels import SEC_OWNER_SUB_TYPE_CODE, SEC_OWNER_TYPE_CODE

DATA_FILE = Path(__file__).resolve().parent / "holder_type_rules.json"

# a label of the label_dim domain the rule file names (validated against
# the Python mirror of the vocabulary at load)
OwnerType = str
OwnerSubType = str
# a named set under the rule file's "natures" key
NatureSetName = Literal["person", "organization", "fund_product"]
# the reference tokens a rule's "then.type" may carry besides a label
IDENTITY_REF = "$identity"
NATURE_BUSINESS_REF = "$nature_business"


def _compile_pattern(value: object) -> re.Pattern[str]:
    """Compile one regex string (the pydantic AfterValidator target)."""
    if isinstance(value, re.Pattern):
        return value
    if not isinstance(value, str):
        raise ValueError("pattern must be a string")
    try:
        return re.compile(value)
    except re.error as exc:
        raise ValueError(f"bad regex {value!r}: {exc}") from exc


def _check_type(label: str) -> None:
    if label not in SEC_OWNER_TYPE_CODE:
        raise ValueError(
            f"unknown sec_owner_type label {label!r} "
            f"(known: {', '.join(SEC_OWNER_TYPE_CODE)})")


def _check_sub_type(label: str) -> None:
    if label not in SEC_OWNER_SUB_TYPE_CODE:
        raise ValueError(
            f"unknown sec_owner_sub_type label {label!r} "
            f"(known: {', '.join(SEC_OWNER_SUB_TYPE_CODE)})")


def _any_match(patterns: Tuple[re.Pattern[str], ...], text: str) -> bool:
    return any(p.search(text) for p in patterns)


Pattern = Annotated[re.Pattern[str], AfterValidator(_compile_pattern)]
PatternList = Tuple[Pattern, ...]


class HolderTypeVerdict(BaseModel):
    """One holder's resolved entity class."""

    model_config = ConfigDict(frozen=True)

    type: OwnerType
    sub_type: Optional[OwnerSubType]
    rule_id: str

    @property
    def type_code(self) -> int:
        """The static.label_dim ``sec_owner_type`` SMALLINT code."""
        return SEC_OWNER_TYPE_CODE[self.type]

    @property
    def sub_type_code(self) -> Optional[int]:
        """The ``sec_owner_sub_type`` SMALLINT code (None = not state-owned)."""
        return (
            SEC_OWNER_SUB_TYPE_CODE[self.sub_type]
            if self.sub_type is not None else None)


class NormalizeSpec(BaseModel):
    """Rank-prefix / trailing-artifact patterns stripped before matching."""

    model_config = ConfigDict(frozen=True)

    strip_prefix: PatternList = ()
    strip_suffix: PatternList = ()


class NatureMaps(BaseModel):
    """The named nature sets + the business-nature → type map."""

    model_config = ConfigDict(frozen=True)

    person: FrozenSet[str] = frozenset()
    organization: FrozenSet[str] = frozenset()
    fund_product: FrozenSet[str] = frozenset()
    business: Dict[str, OwnerType] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _known_types(self) -> "NatureMaps":
        for nature, label in self.business.items():
            _check_type(label)
        return self

    def named(self, name: NatureSetName) -> FrozenSet[str]:
        """One named nature set (person / organization / fund_product)."""
        return getattr(self, name)


class BusinessIdentity(BaseModel):
    """One ordered identity row: the business tokens naming a class."""

    model_config = ConfigDict(frozen=True)

    type: OwnerType
    why: str = ""
    patterns: PatternList = ()

    @model_validator(mode="after")
    def _known_type(self) -> "BusinessIdentity":
        _check_type(self.type)
        return self

    def identify(self, text: str) -> Optional[OwnerType]:
        """The label when ``text`` carries one of this row's tokens."""
        return self.type if _any_match(self.patterns, text) else None


class StateOwnedSpec(BaseModel):
    """The state-ownership flag + the state_<business> mirror per type."""

    model_config = ConfigDict(frozen=True)

    why: str = ""
    natures: FrozenSet[str] = frozenset()
    nature_applies_to_types: FrozenSet[OwnerType] = frozenset()
    name_patterns: PatternList = ()
    sub_type_by_type: Dict[OwnerType, OwnerSubType] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _known(self) -> "StateOwnedSpec":
        for owner_type in self.nature_applies_to_types:
            _check_type(owner_type)
        for owner_type, sub_type in self.sub_type_by_type.items():
            _check_type(owner_type)
            _check_sub_type(sub_type)
        return self

    def mirror(self, owner_type: OwnerType) -> Optional[OwnerSubType]:
        """The state_<business> sub_type of one owner type (None = no state form)."""
        return self.sub_type_by_type.get(owner_type)


class OverrideEntry(BaseModel):
    """A hand-pinned (type, sub_type) for one exact holder id."""

    model_config = ConfigDict(frozen=True)

    type: OwnerType
    sub_type: Optional[OwnerSubType] = None

    @model_validator(mode="after")
    def _known(self) -> "OverrideEntry":
        _check_type(self.type)
        if self.sub_type is not None:
            _check_sub_type(self.sub_type)
        return self


class OverridesSpec(BaseModel):
    """Exact holder ids pinned ahead of every rule."""

    model_config = ConfigDict(frozen=True)

    why: str = ""
    entries: Dict[str, OverrideEntry] = Field(default_factory=dict)


class MatchEvidence(BaseModel):
    """What a satisfied ``when`` hands its ``then``: the identity (and the
    business nature's type) the outcome may reference."""

    model_config = ConfigDict(frozen=True)

    identity: Optional[OwnerType] = None
    nature_business: Optional[OwnerType] = None


class HolderTypeWhen(BaseModel):
    """The AND-ed conditions of one rule (all optional)."""

    model_config = ConfigDict(frozen=True)

    natures_any: Optional[NatureSetName] = None
    natures_none: Optional[NatureSetName] = None
    natures_business: bool = False
    text_any: PatternList = ()
    text_none: PatternList = ()
    segments_min: Optional[int] = None
    segments_max: Optional[int] = None
    head_any: PatternList = ()
    head_none: PatternList = ()
    tail_any: PatternList = ()
    tail_none: PatternList = ()
    head_identity: Optional[bool] = None
    identity: Optional[bool] = None
    tail_identity_any: FrozenSet[OwnerType] = frozenset()
    text_identity_any: FrozenSet[OwnerType] = frozenset()

    @model_validator(mode="after")
    def _known_types(self) -> "HolderTypeWhen":
        for owner_type in self.tail_identity_any | self.text_identity_any:
            _check_type(owner_type)
        return self

    def matches(
        self,
        holder: "HolderText",
        natures: FrozenSet[str],
        nature_maps: NatureMaps,
    ) -> Optional[MatchEvidence]:
        """The evidence when every condition holds, else None."""
        n_segments = len(holder.segments)
        if self.segments_min is not None and n_segments < self.segments_min:
            return None
        if self.segments_max is not None and n_segments > self.segments_max:
            return None
        if self.natures_any is not None and not (natures & nature_maps.named(self.natures_any)):
            return None
        if self.natures_none is not None and (natures & nature_maps.named(self.natures_none)):
            return None
        if self.text_any and not _any_match(self.text_any, holder.text):
            return None
        if self.text_none and _any_match(self.text_none, holder.text):
            return None
        if self.head_any and not _any_match(self.head_any, holder.head):
            return None
        if self.head_none and _any_match(self.head_none, holder.head):
            return None
        if self.tail_any and not any(_any_match(self.tail_any, seg) for seg in holder.tail):
            return None
        if self.tail_none and any(_any_match(self.tail_none, seg) for seg in holder.tail):
            return None
        if self.head_identity is not None and (holder.head_identity is not None) != self.head_identity:
            return None
        if self.identity is not None and (holder.identity is not None) != self.identity:
            return None
        identity: Optional[OwnerType] = None
        if self.tail_identity_any:
            identity = next(
                (owner_type for _, owner_type in holder.tail_identities
                 if owner_type in self.tail_identity_any),
                None,
            )
            if identity is None:
                return None
        if self.text_identity_any:
            identity = next(
                (owner_type for owner_type in holder.identities
                 if owner_type in self.text_identity_any),
                None,
            )
            if identity is None:
                return None
        nature_business: Optional[OwnerType] = None
        if self.natures_business:
            nature_business = next(
                (nature_maps.business[nature] for nature in sorted(natures)
                 if nature in nature_maps.business),
                None,
            )
            if nature_business is None:
                return None
        return MatchEvidence(identity=identity, nature_business=nature_business)


class HolderTypeThen(BaseModel):
    """A rule's outcome: the type (a label or a reference) and optionally
    a sub_type — an OMITTED ``sub_type`` means the state-owned mirror."""

    model_config = ConfigDict(frozen=True)

    type: str
    sub_type: Optional[OwnerSubType] = None

    @model_validator(mode="after")
    def _known(self) -> "HolderTypeThen":
        if self.type not in (IDENTITY_REF, NATURE_BUSINESS_REF):
            _check_type(self.type)
        if self.sub_type is not None:
            _check_sub_type(self.sub_type)
        return self

    @property
    def pins_sub_type(self) -> bool:
        """True when the rule names its sub_type (the mirror is skipped)."""
        return "sub_type" in self.model_fields_set

    def resolve_type(self, evidence: MatchEvidence) -> OwnerType:
        """The outcome's owner type for one satisfied rule."""
        if self.type == IDENTITY_REF:
            owner_type = evidence.identity
        elif self.type == NATURE_BUSINESS_REF:
            owner_type = evidence.nature_business
        else:
            return self.type
        if owner_type is None:
            raise ValueError(f"rule outcome {self.type!r} needs the matching identity / nature")
        return owner_type


class HolderTypeRule(BaseModel):
    """One ordered rule: ``when`` conditions → ``then`` outcome."""

    model_config = ConfigDict(frozen=True)

    id: str
    why: str = ""
    when: HolderTypeWhen = Field(default_factory=HolderTypeWhen)
    then: HolderTypeThen


class HolderText(BaseModel):
    """A holder name prepared for the rule evaluation: the normalized text
    and its segments with their business identities. ``head_identity`` /
    ``identity`` are the FIRST identity row that matches (the segment's
    class); ``tail_identities`` lists EVERY identity row each non-head
    segment carries and ``identities`` every row the whole text carries
    (a client's segment may also name its manager)."""

    model_config = ConfigDict(frozen=True)

    holder_id: str
    text: str
    segments: Tuple[str, ...]
    head: str
    tail: Tuple[str, ...]
    head_identity: Optional[OwnerType]
    tail_identities: Tuple[Tuple[int, OwnerType], ...]
    identity: Optional[OwnerType]
    identities: Tuple[OwnerType, ...]


class HolderTypeRuleSet(BaseModel):
    """The parsed rule file — validates the vocabulary and evaluates."""

    model_config = ConfigDict(frozen=True)

    version: int
    comment: str = ""
    normalize: NormalizeSpec = Field(default_factory=NormalizeSpec)
    segment_separator: Pattern
    natures: NatureMaps = Field(default_factory=NatureMaps)
    business_identity: Tuple[BusinessIdentity, ...] = ()
    state_owned: StateOwnedSpec = Field(default_factory=StateOwnedSpec)
    overrides: OverridesSpec = Field(default_factory=OverridesSpec)
    rules: Tuple[HolderTypeRule, ...] = ()

    @model_validator(mode="after")
    def _consistent(self) -> "HolderTypeRuleSet":
        rule_ids = [rule.id for rule in self.rules]
        if len(set(rule_ids)) != len(rule_ids):
            raise ValueError(f"rule ids must be unique: {rule_ids}")
        for rule in self.rules:
            for name in (rule.when.natures_any, rule.when.natures_none):
                if name is not None and name not in NatureMaps.model_fields:
                    raise ValueError(f"rule {rule.id!r}: unknown nature set {name!r}")
        return self

    # ------------------------------------------------------------------
    # name preparation
    # ------------------------------------------------------------------
    def _normalized_text(self, holder_id: str) -> str:
        """The id with its rank prefix / trailing artifacts stripped."""
        text = holder_id.strip()
        for _ in range(4):
            before = text
            for pattern in self.normalize.strip_prefix:
                text = pattern.sub("", text, count=1)
            for pattern in self.normalize.strip_suffix:
                text = pattern.sub("", text, count=1)
            if text == before:
                break
        return text

    def _identify(self, text: str) -> Optional[OwnerType]:
        """The first business_identity row whose token ``text`` carries."""
        return next(iter(self._identify_all(text)), None)

    def _identify_all(self, text: str) -> Tuple[OwnerType, ...]:
        """Every business_identity row whose token ``text`` carries."""
        return tuple(
            row.type for row in self.business_identity if row.identify(text) is not None)

    def prepare(self, holder_id: str) -> HolderText:
        """Normalize + segment one holder id, with every identity filled."""
        text = self._normalized_text(holder_id)
        segments = tuple(s for s in self.segment_separator.split(text) if s) or ("",)
        head, tail = segments[0], segments[1:]
        return HolderText(
            holder_id=holder_id,
            text=text,
            segments=segments,
            head=head,
            tail=tail,
            head_identity=self._identify(head),
            tail_identities=tuple(
                (pos, owner_type)
                for pos, seg in enumerate(tail, start=1)
                for owner_type in self._identify_all(seg)),
            identity=self._identify(text),
            identities=self._identify_all(text),
        )

    # ------------------------------------------------------------------
    # evaluation
    # ------------------------------------------------------------------
    def _is_state_owned(
        self, holder: HolderText, natures: FrozenSet[str], owner_type: OwnerType,
    ) -> bool:
        """The state-ownership flag for one resolved type: an explicit
        state-owned name token, or the 国有法人 nature (which describes the
        NOMINAL holder — never applied to a class it is not declared for)."""
        if _any_match(self.state_owned.name_patterns, holder.text):
            return True
        return (
            bool(natures & self.state_owned.natures)
            and owner_type in self.state_owned.nature_applies_to_types)

    def classify(self, holder_id: str, natures: Iterable[str] = ()) -> HolderTypeVerdict:
        """Resolve one holder id (with its observed natures) to its verdict."""
        observed = frozenset(
            nature.strip() for nature in natures
            if isinstance(nature, str) and nature.strip())
        holder = self.prepare(holder_id)
        pinned = (
            self.overrides.entries.get(holder_id)
            or self.overrides.entries.get(holder.text))
        if pinned is not None:
            return HolderTypeVerdict(
                type=pinned.type, sub_type=pinned.sub_type, rule_id="overrides")
        for rule in self.rules:
            evidence = rule.when.matches(holder, observed, self.natures)
            if evidence is None:
                continue
            # "$identity" names the identity that satisfied the condition:
            # a tail client, else the head, else the whole text.
            if rule.then.type == IDENTITY_REF and evidence.identity is None:
                evidence = MatchEvidence(
                    identity=holder.head_identity or holder.identity)
            owner_type = rule.then.resolve_type(evidence)
            sub_type = (
                rule.then.sub_type if rule.then.pins_sub_type
                else self.state_owned.mirror(owner_type)
                if self._is_state_owned(holder, observed, owner_type)
                else None)
            return HolderTypeVerdict(type=owner_type, sub_type=sub_type, rule_id=rule.id)
        raise ValueError(
            f"no rule matched holder {holder_id!r} — the last rule must be unconditional")


class HolderTypeRuleStore:
    """Reader for ``holder_type_rules.json`` (re-read on mtime change).

    Unlike the curated-list stores, a missing or malformed rule file
    RAISES: every holder type is derived from this file, so a silent
    fallback would rewrite the registry to the default class.
    """

    def __init__(self, data_file: Path = DATA_FILE) -> None:
        self._data_file = data_file
        self._cached: Optional[Tuple[float, HolderTypeRuleSet]] = None

    def load(self) -> HolderTypeRuleSet:
        """The parsed + validated rule set."""
        if not self._data_file.is_file():
            raise ValueError(f"holder type rule file missing: {self._data_file}")
        mtime = self._data_file.stat().st_mtime
        if self._cached is not None and self._cached[0] == mtime:
            return self._cached[1]
        raw: object = json.loads(self._data_file.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"{self._data_file.name}: top level must be an object")
        rule_set = HolderTypeRuleSet.model_validate(raw)
        self._cached = (mtime, rule_set)
        return rule_set


_DEFAULT_STORE = HolderTypeRuleStore()


def load_holder_type_rules() -> HolderTypeRuleSet:
    """The holder-entity type rule set (the default store, mtime-cached)."""
    return _DEFAULT_STORE.load()
