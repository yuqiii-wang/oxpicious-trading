"""Reader for the per-industry stats-audit lookback period JSON.

``database/sec_statics/stats_lookback_periods.json`` is the single
hand-editable source of record for the PROFESSIONALLY GUIDED lookback
period (in years) a history-counted statistic takes per industry:
"how unusual is today's metric vs its own history" for a 水务/POWER_GRID
security reads the annual production cycle, for a BROAD index the
Five-Year-Plan horizon, for LIVESTOCK the hog cycle — instead of the
house 5-year default. Layout:

    {
      "version": 1,
      "updated_at": "2026-12-16",
      "note": "…",
      "periods": { "<industry_id>": { "years": 1 | null,
                                      "basis": "annual water-year cycle" },
                   … }
    }

``years`` is float years (1 = annual cycle); ``null`` marks an industry
with NO professional/cycle window — the consumer falls back to
``_common.lookback.MAX_LOOKBACK`` (and always clamps to it: a period
longer than the cap is recorded as evidence but never read past it).
Keys are the ``industry_id`` values of the sec_classification catalog
(an id shared by two sectors, e.g. PV, is stored once). Sourced from the
per-industry web study of 2026-12-16 (one research agent per sector
family); edited by hand afterwards. This module is the single reader; it
tolerates a missing/malformed file by returning None.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional

from _common.lookback import MAX_LOOKBACK

DATA_FILE = Path(__file__).resolve().parent / "stats_lookback_periods.json"


def load_stats_lookback_periods() -> Optional[Dict[str, Any]]:
    """Return the parsed {"version", "periods", ...} dict, or None when
    absent/malformed. ``periods`` maps industry_id → {"years", "basis"}."""
    if not DATA_FILE.is_file():
        return None
    try:
        with DATA_FILE.open("r", encoding="utf-8") as f:
            state = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None
    if not isinstance(state, dict) or not isinstance(state.get("periods"), dict):
        return None
    return state


def years_for(industry_id: str) -> Optional[float]:
    """The professional period for ``industry_id`` in years, or None when
    the industry is absent from the file or carries ``years: null`` —
    both mean "use the house MAX_LOOKBACK default". The RAW studied value
    (evidence, may exceed the cap)."""
    state = load_stats_lookback_periods()
    if state is None:
        return None
    entry = state["periods"].get(industry_id)
    if not isinstance(entry, dict):
        return None
    years = entry.get("years")
    return float(years) if isinstance(years, (int, float)) else None


def capped_years_for(industry_id: str) -> float:
    """The industry's professional period CLAMPED to the house cap
    (``MAX_LOOKBACK.years``) — the compute-safe read. An industry with no
    professional window (null/absent) reads as the cap itself."""
    years = years_for(industry_id)
    if years is None:
        return float(MAX_LOOKBACK.years)
    return min(float(MAX_LOOKBACK.years), years)


__all__ = ["load_stats_lookback_periods", "years_for", "capped_years_for"]
