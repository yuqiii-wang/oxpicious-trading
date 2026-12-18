"""ArticleTaggingResult — data definition.

What ONE tagging pass over the in-scope articles did
(:class:`builds.text.keywords.ArticleTagger`)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List


@dataclass(frozen=True)
class ArticleTaggingResult:
    """The tagged article rows plus how each one got its tags.

    ``derived`` rows went through the extraction (they carry ``keywords``);
    ``carried`` rows kept their stored tags because their derivation could
    not have moved (no ``keywords`` — the stored keyword rows stand).
    """

    rows: List[Dict[str, Any]]
    derived: int
    carried: int
