"""Reader for the hand-curated top-rank code lists (importance_rules/).

Importance ranks 0 and 1 of every sec_type are HAND-CURATED, not computed:
``database/sec_statics/importance_rules/<sec_type>_<rank>_rank.json``
(index_0_rank.json, index_1_rank.json, etf_0_rank.json, …) each hold a
hardcoded map of high-priority codes to their EXCHANGE — plus, for stocks,
an optional ``include_index_constituents`` list of index codes whose latest
constituents (``stats.sec_composition``) are always included in that rank.
The monthly builder (``builds.classification.importance``) reads them via
:class:`ImportanceRulesStore` (and its module-level delegates
:func:`load_curated_ranks`, :func:`load_curated_exchanges`,
:func:`load_curated_index_constituents`) and assigns the listed ranks
verbatim — a curated code overrides whatever the quantitative ladder would
say, and the computed ladder never assigns ranks 0-1 (it starts at 2).

File shape::

    {
      "comment": "<free-text, what belongs here / who curated it>",
      "include_index_constituents": ["000300", "000688"],
      "codes": {"000001": "SS", "399001": "SZSE", …}
    }

``codes`` maps every curated code to its exchange — the DOWNLOAD-SERVICE
assignment key written to ``stats.sec_importance_ranks.exchange`` by the
monthly build. Values use the sec_classification exchange vocabulary
(SS / SZ / GEM / STAR / BJ / HK / OVERSEAS) plus the finer hand-curated
marker ``SZSE`` = SZSE-exchange-PUBLISHED index that csindex.com.cn does
not serve (the SZSE downloader/streamer owns the code). A legacy LIST form
``"codes": ["000001", …]`` is still accepted (exchange falls back to
sec_classification per code).

``include_index_constituents`` (stock rank files only) names bare 6-digit
index codes (e.g. ``000300`` 沪深300, ``000688`` 科创50). On each build,
``builds.classification.importance`` expands them from each index's latest
snapshot in ``stats.sec_composition`` so index rebalances stay in sync
automatically; stocks already listed in a lower rank (rank 0) keep that
lower rank, and constituent exchanges come from ``stats.sec_classification``
unless overridden in ``codes``.

Codes use the sec_classification format: index/ETF bare 6-digit, stock WITH
exchange suffix (e.g. 600519.SS). Missing files are tolerated (empty list —
the builder then simply leaves ranks 0-1 unassigned that month).
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Dict, List, Tuple

from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parent / "importance_rules"

SEC_TYPES: Tuple[str, ...] = ("index", "etf", "stock")
CURATED_RANKS: Tuple[int, ...] = (0, 1)


class CuratedCodeEntry(BaseModel):
    """One explicitly curated code + optional exchange override."""

    model_config = ConfigDict(frozen=True)

    code: str
    exchange: str = ""


class CuratedRankFile(BaseModel):
    """Parsed contents of one ``<sec_type>_<rank>_rank.json`` rule file."""

    model_config = ConfigDict(frozen=True)

    sec_type: str
    rank: int
    entries: Tuple[CuratedCodeEntry, ...] = Field(default_factory=tuple)
    include_index_constituents: Tuple[str, ...] = Field(default_factory=tuple)


class ImportanceRulesStore:
    """Reader for the ``database/sec_statics/importance_rules/`` JSON tree."""

    def __init__(self, data_dir: Path = DATA_DIR) -> None:
        self._data_dir = data_dir

    def rank_path(self, sec_type: str, rank: int) -> Path:
        """Path of the curated-list JSON for one (sec_type, rank)."""
        return self._data_dir / f"{sec_type}_{rank}_rank.json"

    def read_rank_file(self, sec_type: str, rank: int) -> CuratedRankFile:
        """Parse one curated JSON into a :class:`CuratedRankFile`.

        Accepts the dict form ``{"codes": {code: exchange}}`` (exchange may
        be ``None`` — falls back to sec_classification per code) and the
        legacy list form ``{"codes": [code, …]}`` / bare ``[code, …]``, plus
        the optional ``"include_index_constituents": ["000300", …]`` list on
        stock rank files. An unparseable or missing file yields empty tuples
        with a warning — curation gaps must not fail the monthly build.
        """
        path = self.rank_path(sec_type, rank)
        if not path.is_file():
            logger.warning(
                "curated rank file missing: %s "
                "(ranks %d of %s stay unassigned)",
                path.name, rank, sec_type,
            )
            return CuratedRankFile(sec_type=sec_type, rank=rank)

        try:
            data: object = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning(
                "curated rank file unreadable (%s): %s",
                path.name, exc,
            )
            return CuratedRankFile(sec_type=sec_type, rank=rank)

        raw_codes: object = data.get("codes", []) if isinstance(data, dict) else data
        entries: List[CuratedCodeEntry] = []
        if isinstance(raw_codes, dict):
            for raw_code, raw_exch in raw_codes.items():
                code = str(raw_code).strip()
                if code:
                    exch = (
                        raw_exch.strip().upper()
                        if isinstance(raw_exch, str) and raw_exch.strip()
                        else ""
                    )
                    entries.append(CuratedCodeEntry(code=code, exchange=exch))
        elif isinstance(raw_codes, list):
            for raw_code in raw_codes:
                code = str(raw_code).strip()
                if code:
                    entries.append(CuratedCodeEntry(code=code))

        index_codes: List[str] = []
        if isinstance(data, dict) and "include_index_constituents" in data:
            raw_indices = data.get("include_index_constituents")
            if sec_type != "stock":
                logger.warning(
                    "curated rank file %s sets include_index_constituents "
                    "on non-stock sec_type %s — ignored",
                    path.name, sec_type,
                )
            elif isinstance(raw_indices, list):
                seen_idx: set[str] = set()
                for raw_idx in raw_indices:
                    idx_code = str(raw_idx).strip()
                    if idx_code and idx_code not in seen_idx:
                        seen_idx.add(idx_code)
                        index_codes.append(idx_code)
            else:
                logger.warning(
                    "curated rank file %s: include_index_constituents must "
                    "be a list of index codes — ignored",
                    path.name,
                )

        return CuratedRankFile(
            sec_type=sec_type,
            rank=rank,
            entries=tuple(entries),
            include_index_constituents=tuple(index_codes),
        )

    def load_curated_ranks(self) -> Dict[Tuple[str, int], List[str]]:
        """Load every curated top-rank explicit code list: {(sec_type, rank): [codes, …]}.

        A code listed in BOTH rank files of its type keeps the LOWER rank
        (0 wins) with a warning.
        """
        out: Dict[Tuple[str, int], List[str]] = {}
        for sec_type in SEC_TYPES:
            claimed: Dict[str, int] = {}
            for rank in CURATED_RANKS:
                rule = self.read_rank_file(sec_type, rank)
                codes: List[str] = []
                for entry in rule.entries:
                    if entry.code in claimed:
                        logger.warning(
                            "code %s listed in BOTH %s rank %d and rank %d — "
                            "keeping rank %d",
                            entry.code, sec_type, claimed[entry.code],
                            rank, claimed[entry.code],
                        )
                        continue
                    codes.append(entry.code)
                out[(sec_type, rank)] = codes
                for code in codes:
                    claimed[code] = rank
        return out

    def load_curated_exchanges(self) -> Dict[str, str]:
        """Load the curated per-code exchange overrides: {code: exchange}.

        Only codes whose curated entry carries a non-empty exchange are
        returned (empty/legacy entries fall back to sec_classification's
        exchange at build time). A code listed under both ranks of its type
        keeps the rank-0 entry, mirroring :meth:`load_curated_ranks`.
        """
        out: Dict[str, str] = {}
        for sec_type in SEC_TYPES:
            for rank in CURATED_RANKS:
                path = self.rank_path(sec_type, rank)
                if not path.is_file():
                    continue
                rule = self.read_rank_file(sec_type, rank)
                for entry in rule.entries:
                    if entry.exchange and entry.code not in out:
                        out[entry.code] = entry.exchange
        return out

    def load_curated_index_constituents(self) -> Dict[Tuple[str, int], List[str]]:
        """Load per-(sec_type, rank) index-constituent inclusion rules.

        Returns ``{(sec_type, rank): [index_code, …]}`` for stock rank files
        that declare ``include_index_constituents`` (only non-empty entries
        are included).
        """
        out: Dict[Tuple[str, int], List[str]] = {}
        for sec_type in SEC_TYPES:
            for rank in CURATED_RANKS:
                path = self.rank_path(sec_type, rank)
                if not path.is_file():
                    continue
                rule = self.read_rank_file(sec_type, rank)
                if rule.include_index_constituents:
                    out[(sec_type, rank)] = list(rule.include_index_constituents)
        return out


_DEFAULT_STORE = ImportanceRulesStore()


def curated_rank_path(sec_type: str, rank: int) -> Path:
    """Path of the curated-list JSON for one (sec_type, rank)."""
    return _DEFAULT_STORE.rank_path(sec_type, rank)


def load_curated_ranks() -> Dict[Tuple[str, int], List[str]]:
    """Load every curated top-rank list: {(sec_type, rank): [codes, …]}."""
    return _DEFAULT_STORE.load_curated_ranks()


def load_curated_exchanges() -> Dict[str, str]:
    """Load the curated per-code exchange overrides: {code: exchange}."""
    return _DEFAULT_STORE.load_curated_exchanges()


def load_curated_index_constituents() -> Dict[Tuple[str, int], List[str]]:
    """Load per-(sec_type, rank) index-constituent inclusion rules."""
    return _DEFAULT_STORE.load_curated_index_constituents()
