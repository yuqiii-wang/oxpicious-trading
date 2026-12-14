"""XlsFetch — data definition.

The outcome of one file's fetch (``PbocStatsDownload.download_xls``): the
local path plus whether it was a cache hit or a (re-)download. ``was_cached``
is reported by the fetch itself because the cache verdict is URL-keyed (the
local copy's meta sidecar ``source_url`` must equal the discovered link) —
a caller recomputing it off the filename alone would read a re-fetched file
as cached."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class XlsFetch:
    """One downloaded / cached xls file."""
    path: Path
    was_cached: bool
