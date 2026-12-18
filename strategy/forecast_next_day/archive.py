"""``--archive`` for ``strategy.forecast_next_day`` — the source-vs-target
frontier compare that defeats the anchor-current skip.

User-directed 2026-12-16: the forecast task's source-of-record is the
UPSTREAM input side — the analysis_signals events the strategy frame
reads (``analysis_signals.history_signals``, the nightly portfolio's
gate families with the collector's event-leg predicates) plus the
singleton runs the forecast mirrors. The TARGET —
``strategy.forecast_next_day`` — legitimately holds NO row per source
event day: it registers each code's CURRENT anchor per pass (PK
``(anchor_date, sec_type, code, direction, sigma_mult, trigger_no)``),
so a per-day key compare would flag every event day as missing —
degenerate. The plan is therefore the FRONTIER compare at the
``(date, code)`` grain: a code whose newest source event date sits PAST
its newest registered anchor (or that has events but no registered rows
at all) is STALE — a decision was never registered for the events the
tier has since recorded — and the plan hands those codes to
:class:`~strategy.forecast_next_day.sync.ForecastService` so the
anchor-current skip is DEFEATED for exactly those codes (user-directed
2026-12-16 "the plan's codes/dates defeat the anchor-current skip for
those codes only").

What it deliberately cannot see (documented): a backfilled OLD-dated
event under an unchanged frontier (the registered anchor already covers
that date — the decision row exists), and value drift inside the
registered rows (key-grain only — never a value compare). Both stay
with the existing re-forecast triggers (a new bar, a legacy row, a
retrain, a FORECAST_LOGIC_VERSION bump, the inputs horizon identity).
The plan never purges — the service's own narrow ``purge_anchors``
rewrite of the CURRENT anchor is the only delete, exactly as in a
plain run; db-only registered anchors (a code registered with no
source events) are REPORTED, never deleted.
"""
from __future__ import annotations

import logging
from typing import Optional, Sequence

logger = logging.getLogger(__name__)

__all__ = ["ForecastArchivePlan"]


class ForecastArchivePlan:
    """The forecast's ``--archive`` compare (one sec_type's scope).

    ``run()`` returns the STALE codes — those the anchor-current skip
    must not skip. Empty when every registered anchor covers its code's
    source frontier (or the families carry no comparable
    history_signals source).
    """

    def __init__(
        self,
        conn,
        *,
        sec_type: str,
        families: Sequence[str],
        codes: Sequence[str],
        log: Optional[logging.Logger] = None,
    ) -> None:
        self._conn = conn
        self._sec_type = sec_type
        self._families = tuple(families)
        self._codes = list(codes)
        self._log = log or logger

    def _signal_type_codes(self) -> tuple:
        """The families' signal_type codes — only the families whose
        algo reads ``analysis_signals.history_signals`` (oracle /
        custom / the debt algos own other sources and log out)."""
        from strategy.factors_and_algos._algo.registry import get_algo

        resolved: list = []
        skipped: list = []
        for name in self._families:
            algo = get_algo(name)
            code = int(getattr(algo, "SIGNAL_TYPE_CODE", -1))
            # ARCHIVE_SOURCE_EXCLUDED (CustomSignalAlgo): a resolvable
            # SIGNAL_TYPE_CODE whose events live in custom_signals — the
            # compare's history_signals slice holds none of them.
            if code >= 0 and not getattr(
                    algo, "ARCHIVE_SOURCE_EXCLUDED", False):
                resolved.append(code)
            else:
                skipped.append(name)
        if skipped:
            self._log.info(
                "[archive] %s: no comparable history_signals source (the "
                "algo owns its source table) — not part of the plan",
                ", ".join(skipped),
            )
        return tuple(sorted(set(resolved)))

    async def run(self) -> list:
        from _common.labels import ACTION_CODE, SEC_TYPE_CODE
        from _common.sql_views import render_sql_view
        from strategy.forecast_next_day.fetch import ForecastFetch

        type_codes = self._signal_type_codes()
        if not type_codes or not self._codes:
            self._log.info(
                "[archive] no comparable source for sec_type=%s — nothing "
                "to compare (the anchor-current skip stands)",
                self._sec_type,
            )
            return []

        view = render_sql_view(
            "strategy/forecast_archive/source_event_frontier",
            sec_type=SEC_TYPE_CODE[self._sec_type],
            signal_types=list(type_codes),
            actions=[ACTION_CODE["buy"], ACTION_CODE["sell"]],
            codes=self._codes,
        )
        rows = await self._conn.fetch(view.sql, *view.params)
        frontier = {
            r["code"]: r["last_event_date"]
            for r in rows
        } if rows else {}

        # the target side: the codes' newest registered decision anchor
        # (the incremental skip's own read — reused, not re-modeled)
        existing = await ForecastFetch(self._conn).fetch_existing_anchors(
            self._sec_type, self._codes)

        stale = sorted(
            code for code, event_date in frontier.items()
            if (prior := existing.get(code)) is None
            or prior.anchor_date < event_date
        )
        n_db_only = sum(
            1 for code in existing if code not in frontier
        )
        self._log.info(
            "[archive] analysis_signals.history_signals frontier vs "
            "strategy.forecast_next_day registered anchors (sec_type=%s, "
            "%d code(s)): %d with a source frontier, %d stale (a "
            "registered anchor behind its newest input event), %d "
            "db-only (registered with no source events — report-only, "
            "never deleted)",
            self._sec_type, len(self._codes), len(frontier), len(stale),
            n_db_only,
        )
        if stale:
            self._log.info(
                "[archive] stale codes: %s", ", ".join(stale[:12])
                + (" …" if len(stale) > 12 else ""))
        return stale
