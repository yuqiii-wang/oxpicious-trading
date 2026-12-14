"""Issuers — load sec_issuers.json + match ETF manager / name to issuer_id.

sec_issuers.json is a curated, hand-editable registry of security issuers
(ETF fund managers / issuers, stock companies).  Each entry has:
  issuer_id    — stable slug (PK in stats.sec_issuers)
  name        — short display name (e.g. 南方, 华夏, 国泰君安)
  type        — fund_manager / broker / asset_manager / insurance / bank / ...
  aliases     — short-name prefixes matched against ETF names (longest wins)
  full_names  — legal entity names matched against the CSV `管理人` column

Matching priority for ETFs:
  1. CSV `管理人` exact match against full_names  (most reliable)
  2. ETF name prefix match against aliases        (longest alias wins)
  3. NULL                                         (no curated issuer)

The matched alias is also returned so the caller can strip it from the ETF
name (plus the standard legal suffix) to test whether the cleaned name
exactly equals the parent index name — that equality is the criterion for
parent_index_is_primary = TRUE for ETFs.

NOTE: The DB upsert of stats.sec_issuers has been MOVED to builds.sec_info
(``builds.sec_info.upsert.upsert_issuers``).  This module now contains only
the in-memory loaders + matchers used by builds.classification to populate
the logical ``sec_classification.issuer_id`` reference — no DB writes.
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional, Tuple

from builds.classification.sector_industry.paths import ISSUERS_JSON_PATH

import logging
logger = logging.getLogger(__name__)


def load_issuers() -> List[Dict[str, Any]]:
    """Load sec_issuers.json. Returns a list of issuer dicts (empty on failure)."""
    if not os.path.isfile(ISSUERS_JSON_PATH):
        logger.warning(f"    [WARN] {ISSUERS_JSON_PATH} not found — issuer_id will be NULL")
        return []
    try:
        with open(ISSUERS_JSON_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        issuers = data.get("issuers", [])
        logger.info(f"    [ISSUERS] Loaded {len(issuers)} issuers from "
              f"{os.path.basename(ISSUERS_JSON_PATH)}")
        return issuers
    except Exception as e:
        logger.warning(f"    [WARN] Failed to load {ISSUERS_JSON_PATH}: {e}")
        return []


def build_issuer_matchers(
    issuers: List[Dict[str, Any]],
) -> Tuple[Dict[str, str], List[Tuple[str, str]]]:
    """Build lookup structures from the issuers list.

    Returns:
        full_name_to_id   — {legal_entity_name: issuer_id} for exact 管理人 matching
        alias_pairs       — [(alias, issuer_id), ...] sorted by alias length DESC
                            so the longest prefix match wins (国泰君安 before 国泰)
    """
    full_name_to_id: Dict[str, str] = {}
    for o in issuers:
        for fn in o.get("full_names", []):
            full_name_to_id[fn] = o["issuer_id"]

    alias_pairs: List[Tuple[str, str]] = []
    for o in issuers:
        # Always include the short `name` as an alias too, so an issuer whose
        # JSON entry omits `aliases` still matches by its display name.
        seen = set()
        for a in [o.get("name", "")] + o.get("aliases", []):
            a = (a or "").strip()
            if a and a not in seen:
                seen.add(a)
                alias_pairs.append((a, o["issuer_id"]))
    # Longest alias first — ensures "国泰君安" wins over "国泰" when the ETF
    # name starts with "国泰君安...".
    alias_pairs.sort(key=lambda x: len(x[0]), reverse=True)
    return full_name_to_id, alias_pairs


def match_etf_issuer(
    etf_name: str,
    manager: str,
    full_name_to_id: Dict[str, str],
    alias_pairs: List[Tuple[str, str]],
) -> Tuple[Optional[str], Optional[str]]:
    """Find the issuer_id for an ETF and the alias that matched its name prefix.

    Returns (issuer_id, matched_alias).  matched_alias is the alias string that
    was stripped from the ETF name prefix (None if no alias matched, e.g. when
    only the CSV `管理人` full_name matched).  Both are None when no issuer is
    found.
    """
    etf_name = str(etf_name or "")
    manager = str(manager or "")

    # 1. Exact full-name match on the CSV `管理人` column (most reliable).
    if manager and manager in full_name_to_id:
        issuer_id = full_name_to_id[manager]
        # Still try to find the alias that prefixes the ETF name so the caller
        # can strip it for the primary-name test.
        for alias, oid in alias_pairs:
            if oid == issuer_id and etf_name.startswith(alias):
                return issuer_id, alias
        return issuer_id, None

    # 2. Longest-alias prefix match on the ETF name.
    for alias, oid in alias_pairs:
        if etf_name.startswith(alias):
            return oid, alias

    return None, None


# Standard Chinese ETF legal-name suffix.  The full legal suffix is
# '交易型开放式指数证券投资基金' (sometimes followed by '(QDII)' or '(LOF)').
# Stripping everything from '交易型' onward removes '证券' (from '证券投资
# 基金') which would otherwise falsely match FIN/BROKERS keyword rules.
_ETF_LEGAL_SUFFIX_MARKER = "交易型"

# LOF (Listed Open-End Fund) suffix variants.  LOF-type funds use 'LOF' or
# '上市开放式基金' as their legal suffix instead of '交易型开放式指数'.
# These must be stripped so the remaining text (the index/theme name) can be
# matched against classification keywords.  Example: '申万环保LOF' → '环保'.
_LOF_SUFFIX_MARKERS = ("LOF", "上市开放式基金", "lof", "Lof")


def clean_etf_name_for_index_match(
    etf_name: str,
    matched_alias: Optional[str],
) -> str:
    """Strip the issuer/manager prefix and legal suffix from an ETF/LOF name.

    Used to test whether the remaining text exactly equals the parent index
    name (the criterion for parent_index_is_primary = TRUE for ETFs), and to
    produce a clean name for keyword-based classification fallback.

    Handles two legal-suffix families:
      * ETF: '交易型开放式指数证券投资基金' — strip from '交易型' onward.
      * LOF: 'LOF' / '上市开放式基金' — strip the LOF marker and everything
        after it, leaving the theme/industry keywords (e.g. '申万环保LOF' →
        after issuer strip '申万' → '环保LOF' → after LOF strip → '环保').

    Examples:
        '南方中证全指食品交易型开放式指数证券投资基金' → '中证全指食品'
        '华夏上证50交易型开放式指数证券投资基金'       → '上证50'
        '易方达中证港股通内地金融交易型...'             → '中证港股通内地金融'
        '申万环保LOF'                                  → '环保'
    """
    s = str(etf_name or "")
    # Strip the matched issuer/manager prefix (if any).
    if matched_alias and s.startswith(matched_alias):
        s = s[len(matched_alias):]
    # Strip the ETF legal suffix (everything from '交易型' onward).
    idx = s.find(_ETF_LEGAL_SUFFIX_MARKER)
    if idx > 0:
        s = s[:idx]
    # Strip LOF suffix: remove 'LOF' / '上市开放式基金' and everything after.
    for marker in _LOF_SUFFIX_MARKERS:
        lof_idx = s.find(marker)
        if lof_idx > 0:
            s = s[:lof_idx]
            break
    # Strip trailing qualifiers that sometimes follow the index name.
    for tail in ("(QDII)", "(LOF)", "（QDII）", "（LOF）"):
        if s.endswith(tail):
            s = s[: -len(tail)]
    return s.strip()


# NOTE: upsert_issuers() has been MOVED to builds.sec_info.upsert.
# builds.classification no longer writes stats.sec_issuers — it only uses the
# in-memory matchers above to populate the logical sec_classification.issuer_id
# reference.  Run `python -m builds.sec_info` to (re)build stats.sec_issuers.
