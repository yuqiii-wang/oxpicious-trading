"""BigMoveDay — data definition.

One observed big-drop / big-rise day of the watched index
(:mod:`downloads.macro.zhihu.news.big_moves`)."""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import Any, Dict

SIDE_RISE = "rise"
SIDE_DROP = "drop"


@dataclass(frozen=True)
class BigMoveDay:
    """One trading date whose index move reached the big-move floor."""
    date: datetime.date
    change_pct: float             # signed daily change, percent

    @property
    def side(self) -> str:
        """``rise`` or ``drop`` — the query wording follows the direction."""
        return SIDE_RISE if self.change_pct > 0 else SIDE_DROP

    def to_dict(self) -> Dict[str, Any]:
        return {"date": self.date.isoformat(),
                "change_pct": self.change_pct, "side": self.side}
