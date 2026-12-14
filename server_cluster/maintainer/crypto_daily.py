"""server_cluster.maintainer.crypto_daily — the every-day crypto fire.

User-directed 2026-12-05 ("crypto is 24/7, so should download every day
not just weekday"): the crypto bars (the Binance-mirror BTC/ETH daily
klines inside ``downloads.macro.gold_silver``) are UTC-day bars on a
24/7 market, but both surfaces that land them fire TRADING days only —
the nightly chain (``downloads_daily`` step 31 → ``builds_daily``
step 12) skips weekends and CN holidays whole, so Friday's UTC bar
waited for Monday night. This job is the NON-TRADING-DAY half of the
cadence: a :class:`~server_cluster.maintainer.weekend_tier.
SaturdayTierJob` subclass with the inverse gate (``_skip_reason``) —
it fires every day at 12:00 Asia/Shanghai (own fire group) and drives
``scripts/orchestration/crypto_daily.json`` only on days the chain
cannot reach. Trading-day nights stay the chain's own steps: a daily
noon run would only duplicate them (the chain's 21:00 fire captures
the same closed UTC day).

12:00 China = 04:00 UTC, twelve hours after the previous UTC day
closed — every fire lands exactly the one closed UTC day the same
night's chain pass would have. The hour also keeps clear of the long
fire groups it must not collide with (the serial scheduler misses a
later fire whenever an earlier group still holds the thread): the
07:15 backfill's morning chain and the Saturday 20:00 weekend group
(the 8h PE crawl) both start well before or after noon.

The tier is two steps: the gold_silver download (a FULL-history
overwrite per instrument — every fire, here or the chain's, carries
every prior gap, so a missed fire self-heals; the SGE/COMEX legs of
the same service simply re-write their newest rows on a weekend, a
no-op upsert) then ``builds.macro`` — without it the weekend CSVs
would sit in temps until the next trading night's build and the Macro
tab would show no weekend crypto bars.

The drive is the shared tier-drive pattern (adopt-or-start
arrange+force through the monitor area's orchestration runner, polled
to its exit under a wait cap); one ``monitor.service_audit`` row per
pass, trading-day skips included, with the missed-fire tripwire on
(an every-day cadence has no "next Saturday" to absorb a missed fire).

``MAINTAINER_CRYPTO_DAILY_AT`` (env, ``HH:MM`` China time) overrides
the fire time for testing;
``MAINTAINER_CRYPTO_DAILY_TIER_TIMEOUT_S`` (env, seconds) the wait cap.
"""
from __future__ import annotations

import logging
import os
from datetime import date

from _common._holidays_and_weekdays import is_trading_day
from server_cluster.maintainer.weekend_tier import SaturdayTierJob

logger = logging.getLogger(__name__)

__all__ = ["FIRE_AT_ENV", "TIER_TIMEOUT_ENV", "DEFAULT_TIER_TIMEOUT_S",
           "DEFAULT_FIRE_AT", "TIER_FILE", "AUDIT_SERVICE",
           "AUDIT_EXIT_REASON", "CryptoDailyJob"]

FIRE_AT_ENV = "MAINTAINER_CRYPTO_DAILY_AT"
TIER_TIMEOUT_ENV = "MAINTAINER_CRYPTO_DAILY_TIER_TIMEOUT_S"
# The tier is ~14 full-history requests at the 30s anti-bot pacing
# (~8 min) + the builds.macro incremental upsert (~minutes); 2h leaves
# room for a priority hold inside the one pass — a non-trading day
# holds nothing after it.
DEFAULT_TIER_TIMEOUT_S = 2 * 3600.0

DEFAULT_FIRE_AT = "12:00"

# The tier file this job drives (scripts/orchestration/<stem>.json).
TIER_FILE = "crypto_daily"

AUDIT_SERVICE = "server_cluster.maintainer.crypto_daily"
AUDIT_EXIT_REASON = "crypto daily tier"


class CryptoDailyJob(SaturdayTierJob):
    """The every-day crypto bars fire — drive the ``crypto_daily`` tier
    file (the gold_silver download, then the macro build) through the
    monitor area's orchestration runner on the days the nightly chain
    cannot reach."""

    name = "crypto_daily"
    description = ("Every day 12:00 (China time), driving on NON-trading "
                   "days only: drives scripts/orchestration/"
                   "crypto_daily.json — downloads.macro.gold_silver (the "
                   "Binance-mirror BTC/ETH daily klines are UTC-day bars "
                   "on a 24/7 market) then builds.macro — through the "
                   "monitor area's /orchestration runner (arrange+force "
                   "— the job is the cadence) and polls the run to its "
                   "exit under a 2h wait cap. Trading-day nights are the "
                   "nightly chain's own downloads_daily step 31 → "
                   "builds_daily step 12, so those days skip (force "
                   "bypasses); a missed fire self-heals — every fetch "
                   "overwrites the full history per instrument.")

    tier_file = TIER_FILE
    fire_at_env = FIRE_AT_ENV
    tier_timeout_env = TIER_TIMEOUT_ENV
    default_fire_at = DEFAULT_FIRE_AT
    default_tier_timeout_s = DEFAULT_TIER_TIMEOUT_S
    label = "crypto daily"
    audit_service = AUDIT_SERVICE
    audit_reason = AUDIT_EXIT_REASON
    missed_fire_guard = True
    # The inverse gate — every-day cadence (the base SaturdayTierJob's
    # weekly freq reads the Saturday trio, not this job).
    freq = "daily"

    def _skip_reason(self, today: date) -> str | None:
        """The inverse of the chain's gate: a TRADING day skips (the
        chain's downloads_daily step 31 → builds_daily step 12 own the
        crypto bars that night); a non-trading day — weekend or CN
        holiday — drives. Fail-closed like the chain's gate: an
        unreadable holiday table reads as a trading day (the next
        fire's full-history overwrite heals the gap)."""
        try:
            if not is_trading_day(today):
                return None
        except Exception:  # noqa: BLE001 — fail closed
            logger.exception("trading-day check failed — failing closed")
            return f"trading-day check failed ({today.isoformat()})"
        return f"trading day ({today.isoformat()})"
