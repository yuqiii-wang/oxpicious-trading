"""The vol panel's incremental scope — PER CODE (analysis.volatility.
incremental).

The panel is one row per (sec_type, code, date). A code is BEHIND when
its newest bar is past its newest stored row — or when it carries MORE
bars than the panel holds rows (an INTERIOR hole: a backdated bar that
landed after newer dates were already built). The run computes the whole
frame and writes exactly the scope's rows: each behind code's rows past
its BUILT-THROUGH date — a never-built code lands its full history, a
late-landing bar lands with the next pass — and a holey code's whole
history (the upsert is idempotent). Until 2026-11-29 the check was
DATE-grain over the scope (a date any scoped code carried counted as
built), which could neither backfill a newly scoped code nor fill a late
code's bar: it left 6 of the 10 then-scoped indices without their
2026-11-25 row, and both gaps matter since the index run covers every
index code (user-directed: the 10 study indices are the test scope only;
development runs include all indices).

Conn-scoped + run-scoped: the sec_type, the code scope and the bars
table are constant for one run. :meth:`IncrementalPlanner.plan` reads the
two per-code frontiers (two small GROUP BY reads), :meth:`IncrementalPlanner.
mask` marks the frame, :meth:`IncrementalPlanner.purge` is the --force
clear. Layout per cudf-dtypes: the mask is a handful of elementwise
``isin`` & compare passes over whole-frame columns — no merge, no host
core, every Series shares the frame's own index.
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
from pydantic import BaseModel

from _common.db_commons import chunked_purge_async
from _common.sql_views import frag, render_sql_view

TABLE = "analysis.volatility"

# a never-built (or rewritten) code's built-through sentinel: every bar
# of the code is past it (no NaT rider — a pure comparison on a dense
# datetime column)
NEVER_BUILT = date(1970, 1, 1)


class IncrementalPlan(BaseModel):
    """One run's per-code incremental scope.

    ``built_through`` maps every scoped code that already has target rows
    to its newest stored date; ``behind`` maps the codes to build to
    their newest bar date (a code absent from ``built_through`` is never
    built — its whole history is in the scope); ``rewrite`` names the
    behind codes whose whole history is in the scope although they have
    rows (an interior hole — fewer stored rows than bars)."""

    built_through: dict[str, date]
    behind: dict[str, date]
    rewrite: frozenset[str] = frozenset()

    @property
    def never_built(self) -> list[str]:
        return sorted(set(self.behind) - set(self.built_through))

    @property
    def is_noop(self) -> bool:
        return not self.behind

    def built_through_of(self, code: str) -> date:
        """The date a behind code's in-scope rows must fall past (the
        never-built sentinel for a new or rewritten code)."""
        if code in self.rewrite:
            return NEVER_BUILT
        return self.built_through.get(code, NEVER_BUILT)

    def summary(self) -> str:
        text = (
            f"{len(self.behind)} code(s) behind their bars "
            f"({len(self.never_built)} never built)"
        )
        if self.rewrite:
            text += f", {len(self.rewrite)} with an interior hole, rewritten"
        return text + " — building each code's rows past its built-through"


class IncrementalPlanner:
    """The vol panel's conn-scoped incremental planner: the frontiers
    read, the frame mask, the --force purge — for one sec_type's code
    scope."""

    def __init__(self, conn, bars_table: str, codes: list[str]) -> None:
        self._conn = conn
        self._bars_table = bars_table
        self._codes = list(codes)

    # -- the scope ----------------------------------------------------------

    async def plan(self, sec_code: int) -> IncrementalPlan:
        """Every scoped code's newest bar date + bar count vs its newest
        stored row + row count: the BEHIND codes are those whose bars run
        past their stored rows, that have no stored row at all, or that
        carry more bars than stored rows (an interior hole)."""
        source = await self._frontier(
            "analysis/volatility/incremental/source_frontier",
            bars_table=frag(self._bars_table),
        )
        built_through = await self._frontier(
            "analysis/volatility/incremental/target_frontier",
            sec_type=sec_code,
        )
        behind: dict[str, date] = {}
        rewrite: set[str] = set()
        for code, (last_date, n_bars) in source.items():
            built_date, n_built = built_through.get(code, (NEVER_BUILT, 0))
            if last_date > built_date:
                behind[code] = last_date
            elif n_bars > n_built:
                behind[code] = last_date
                rewrite.add(code)
        return IncrementalPlan(
            built_through={code: last for code, (last, _) in built_through.items()},
            behind=behind, rewrite=frozenset(rewrite),
        )

    async def _frontier(self, view: str, **args) -> dict[str, tuple[date, int]]:
        rendered = render_sql_view(view, codes=list(self._codes), **args)
        rows = await self._conn.fetch(rendered.sql, *rendered.params)
        return {r["code"]: (r["last_date"], int(r["n_rows"])) for r in rows}

    # -- the frame mask -----------------------------------------------------

    def mask(self, frame: pd.DataFrame, plan: IncrementalPlan) -> pd.Series:
        """Boolean mask of the frame rows to write: each behind code's
        rows past its built-through date (every row of a never-built or
        rewritten code). Codes sharing a built-through date are marked in
        ONE ``isin`` & compare pass (the codes of a daily run share a
        handful of dates), so the pass count is the distinct-date count,
        never the code count."""
        if plan.is_noop:
            raise ValueError(
                "no code is behind its bars — check IncrementalPlan."
                "is_noop before masking the frame"
            )
        groups: dict[date, list[str]] = {}
        for code in plan.behind:
            groups.setdefault(plan.built_through_of(code), []).append(code)
        mask: pd.Series | None = None
        for last, group in groups.items():
            part = frame["code"].isin(group) \
                & (frame["date"] > np.datetime64(last, "us"))
            mask = part if mask is None else (mask | part)
        return mask

    # -- the --force purge ---------------------------------------------------

    async def purge(self, sec_code: int, *, narrowed: bool) -> int:
        """--force: delete the rows the run rebuilds — the WHOLE sec_type
        for the universe scope, only the scoped codes when ``--codes``
        narrowed the run (a narrowed run must not wipe codes it does not
        rebuild)."""
        if narrowed:
            return await chunked_purge_async(
                self._conn, TABLE,
                where_sql="sec_type = $1 AND code = ANY($2::text[])",
                params=(sec_code, self._codes),
            )
        return await chunked_purge_async(
            self._conn, TABLE, where_sql="sec_type = $1",
            params=(sec_code,),
        )
