"""text._common.md_frontmatter — the downloader .md front-matter parser.

One shared parser for the per-article ``.md`` files the downloads.macro.*
crawlers write (gov-family articles + pboc announcements): a pseudo-YAML
``---``/``---`` block of ``key: value`` lines, then the body sections the
loaders slice themselves. The block is NOT valid YAML in general (repr()
escapes make multi-line values single-line, e.g. ``date_raw``), so it is
parsed line-by-line here instead of with a YAML library.

The decode contract — why ``ast.literal_eval``: the writers emit
``f"key: {value!r}"``, so a quoted value IS a Python string literal.
Decoding it with ``ast.literal_eval`` recovers the ORIGINAL string for
every escape repr() may produce — ``\\n`` ``\\t`` ``\\r`` ``\\\\`` quote
escapes, ``\\xXX``, ``\\uXXXX`` and ``\\UXXXXXXXX`` unicode escapes,
``\\N{...}`` named escapes — instead of hard-coding an escape-table regex.
That byte-exact recovery is load-bearing: ``text.news`` keys on
``md5(title)``, and a title kept half-decoded (the 2026-11-30 incident:
U+2002 stored as a literal ``\\u2002`` sequence) upserts a phantom
duplicate beside the real article. Bare (unquoted) values and inline
lists (``[a, b]``) stay raw strings — repr() never escapes them and the
consumers read them verbatim.

Shared in ``text/_common`` (2026-12-01, extracted from
``builds.text.loaders._parsing``) so every text-corpus consumer parses
these files one way.
"""
from __future__ import annotations

import ast
import re
from typing import Dict

_FM_LINE_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*):\s*(.*)$")


class MdFrontmatterParser:
    """Line-by-line parser of the downloader .md pseudo-YAML front-matter.

    The first ``---``/``---`` block wins; anything before/after is
    ignored. A ``key: 'value'`` / ``key: "value"`` line is decoded with
    ``ast.literal_eval`` (the full repr escape set — see the module
    docstring), falling back to the bare quote-strip when a value is not
    a valid literal (hand-edited files). Bare values and inline lists
    are kept verbatim.
    """

    @classmethod
    def parse(cls, md_text: str) -> Dict[str, str]:
        fm: Dict[str, str] = {}
        lines = md_text.splitlines()
        if not lines or lines[0].strip() != "---":
            return fm
        for line in lines[1:]:
            if line.strip() == "---":
                break
            m = _FM_LINE_RE.match(line)
            if not m:
                continue
            value = m.group(2).strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                try:
                    decoded = ast.literal_eval(value)
                except (ValueError, SyntaxError, MemoryError, RecursionError):
                    decoded = None
                if isinstance(decoded, str):
                    fm[m.group(1)] = decoded
                    continue
                # A quoted-but-not-a-string literal (or a failed decode) —
                # keep the legacy bare strip so the key still lands.
                value = value[1:-1]
            fm[m.group(1)] = value
        return fm


def parse_frontmatter(md_text: str) -> Dict[str, str]:
    """The package-facing convenience (the historical call shape)."""
    return MdFrontmatterParser.parse(md_text)
