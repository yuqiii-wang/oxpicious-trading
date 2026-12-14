"""Reader for the macro classification static JSON.

``database/sec_statics/macro_classification.json`` is the single hand-editable
source of record for stats.macro_classification (the same role the
sec_classification/ shard tree plays for stats.sec_classification — one file
instead of a shard tree, the universe is enumerated series by series: the US
+ Global daily-quote series and the CN PBoC policy side). Layout:

    {
      "catalog": { "<sector_id>": { "label": ..., "industries": {
                     "<industry_id>": { "label": ..., "slug": ... } } } },
      "items":   { "<code>": { "name", "sector_id", "industry_id",
                               "macro_source", "unit" } }
    }

JSON object insertion order is the display order — the build derives
stats.macro_classification.sort_order from the ``items`` declaration order
and the nav renders it verbatim (preserveOrder). This module is the SINGLE
reader (builds.classification.sector_industry.macro); it tolerates a missing
or malformed file by returning None (the build logs and skips).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional

DATA_FILE = Path(__file__).resolve().parent / "macro_classification.json"


def load_macro_classification() -> Optional[Dict[str, Any]]:
    """Return {"catalog": ..., "items": ...}, or None when absent/malformed."""
    if not DATA_FILE.is_file():
        return None
    try:
        with DATA_FILE.open("r", encoding="utf-8") as f:
            state = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None
    if not isinstance(state, dict):
        return None
    catalog = state.get("catalog")
    items = state.get("items")
    if not isinstance(catalog, dict) or not isinstance(items, dict):
        return None
    return {"catalog": catalog, "items": items}
