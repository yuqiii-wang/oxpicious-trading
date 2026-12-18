-- Small-cap rotation — the target table's stored dates (the incremental
-- planner's anti-join side). The DATE column reads back as python
-- datetime.date objects natively (asyncpg) — no epoch round-trip.
-- args: (none)
    SELECT date
    FROM analysis.smallcap_rotation
