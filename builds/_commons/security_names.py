"""Exchange security-name normalization shared by the options builds.

The exchanges rename a security for the ONE session around its
dividend / rights event and revert the name the next session — SSE
prefixes ETF and option short names with ``XD`` (除息, ex-dividend) or
``XR`` (除权, ex-rights). The marker is display state of that day, not
part of the security's identity: the 2026-12-02 listing read the 510050
underlying as ``XD50ETF(510050)`` while every other session reads
``50ETF(510050)``, and the raw name flowing into stats.options_terms
underlying_name made the UI's DISTINCT (code, name) underlying list
carry 510050 twice. Strip the marker where a name is derived from an
exchange short name; the identity columns (codes) never carry it.
"""
from __future__ import annotations

import re

# The one-day event markers, anchored at the name head (a legitimate
# name never begins with XD / XR followed by a non-marker body).
_EX_DATE_MARKER = re.compile(r"^(XD|XR)")


def strip_ex_date_marker(name: str) -> str:
    """Drop a leading XD / XR ex-dividend / ex-rights session marker.

    Tiny pure helper — a scalar rename-marker strip for the name fields
    the builders derive from exchange short names.
    """
    return _EX_DATE_MARKER.sub("", name, count=1)
