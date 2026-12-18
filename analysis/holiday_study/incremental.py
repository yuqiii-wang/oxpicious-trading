"""The holiday study's incremental scope — PER SESSION, per (sec_type,
scope) (analysis.holiday_study.incremental).

A session is in the run's scope when the scope's source covers it, the
published trading calendar holds it as a session, and the target lacks
it — plus the newest ``config.REFRESH_SESSIONS`` sessions on every
incremental run: bar arrival is staggered (about 310 of 523 index codes
land their newest bar a day late), so a session first written on its own
night can carry an incomplete cross-section and is rewritten once the
scope's bars are complete. The turnover gap of each written row is
measured against freshly read turnover, never against stored rows.
--force puts every calendar session the source covers in the scope.

Conn-free and frame-free: plain host-side set arithmetic over the small
session lists (a scope holds ~243 sessions a year)."""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel


class SessionPlan(BaseModel):
    """One (sec_type, scope) slice's write scope."""

    candidates: tuple[date, ...]
    n_missing: int
    n_refresh: int

    @property
    def is_noop(self) -> bool:
        return not self.candidates

    def summary(self) -> str:
        if self.is_noop:
            return "every session current — nothing to do"
        text = f"{len(self.candidates)} candidate session(s)"
        if self.n_refresh:
            text += (f" ({self.n_missing} missing + {self.n_refresh} "
                     "newest refreshed)")
        if self.candidates:
            text += (f": {self.candidates[0]} .. {self.candidates[-1]}")
        return text


class SessionPlanner:
    """The holiday study's session planner: the source's sessions and
    the target's -> the sessions to write."""

    @staticmethod
    def plan(
        calendar_sessions: list[date],
        have: set[date],
        *,
        force: bool,
        refresh_sessions: int,
    ) -> SessionPlan:
        """``calendar_sessions`` are the source's sessions the published
        calendar holds, ascending; ``have`` the sessions the target
        already stores for the (sec_type, scope)."""
        if force:
            return SessionPlan(
                candidates=tuple(calendar_sessions),
                n_missing=len(calendar_sessions), n_refresh=0)
        missing = [d for d in calendar_sessions if d not in have]
        # refresh_sessions=0 (the archive mode's "drop the newest-N
        # refresh hedge") must select NOTHING — `[-0:]` slices the WHOLE
        # list, which would turn the archive plan into a full-history
        # recompute.
        newest = (set(calendar_sessions[-refresh_sessions:])
                  if refresh_sessions else set())
        candidates = tuple(sorted(newest.union(missing)))
        return SessionPlan(
            candidates=candidates,
            n_missing=len(missing),
            n_refresh=len(candidates) - len(missing))
