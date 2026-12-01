"""Data definitions of the zhihu news downloader — one file per dataclass
(the ``downloads.macro.ai_daily.data_definitions`` convention)."""

from downloads.macro.zhihu.news.data_definitions.big_move_day import (
    SIDE_DROP,
    SIDE_RISE,
    BigMoveDay,
)
from downloads.macro.zhihu.news.data_definitions.period_window import (
    MONTHLY,
    MONTHLY_GRACE_DAYS,
    WEEKLY,
    WEEKLY_GRACE_DAYS,
    PeriodWindow,
)

__all__ = [
    "BigMoveDay",
    "PeriodWindow",
    "SIDE_DROP",
    "SIDE_RISE",
    "MONTHLY",
    "MONTHLY_GRACE_DAYS",
    "WEEKLY",
    "WEEKLY_GRACE_DAYS",
]
