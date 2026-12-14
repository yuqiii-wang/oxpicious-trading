"""The valuation pipeline's incremental scope — PER KEY, exact
(analysis.analysis_signals.valuation.incremental).

The table is one row per (sec_type, code, date, valuation_type). A
row's existence is a pure function of its source row: the level comes
straight from the source (analysis.pe / the curve registry) and the
trailing rank is immutable for past rows (NULL in the warm-up head).
So the run computes the whole frame and writes exactly the rows whose
(code, date) key the target lacks:

  EQUITY — one NOT-EXISTS read per (sec_type, valuation type) off the
    type's own source — analysis.pe for pe, analysis.pe_ratio for
    pe_ratio, the pe ⋈ treasury INNER JOIN for the equity-bond premium
    (its row exists where both legs publish — the join IS its source)
    (database/sql_views/analysis/analysis_signals/valuation/incremental/
    equity_missing_keys.sql): a never-built code lands its whole
    history, a staggered late source row lands with the next pass, and
    an interior hole (a backdated source row that arrived after newer
    dates were built) is found like any other missing key. Per-key
    detection is exact — target keys == source keys is the steady state.

  DEBT — the same difference in memory: the step's frames are the
    source (the series registry is not a queryable column), so the
    stored (code, date) keys are fetched per valuation type and the
    frames are filtered against them
    (database/sql_views/analysis/analysis_signals/valuation/incremental/
    debt_target_keys.sql).

  FIRST FILL — a scope (sec_type + valuation type [+ the run's codes])
    that holds no row yet skips the key read (equity_scope_exists.sql):
    every computed row is missing by definition, so materializing the
    whole source as keys (the stock scope's ~7M) before the merge buys
    nothing — the plan is ``all_missing`` and the mask passes the frame
    through.

The --force clear is valuation-type-scoped: the sec_type's rows of the
type the run rebuilds (plus only the run's codes when ``--codes``
narrowed the run — a narrowed run must not wipe codes it does not
rebuild)."""
from __future__ import annotations

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict

from _common.db_commons import chunked_purge_async
from _common.sql_views import frag, render_sql_view

from analysis.analysis_signals.valuation import config

_VIEW_ROOT = "analysis/analysis_signals/valuation/incremental/"

TABLE = "analysis_signals.valuation"


class ValuationPlan(BaseModel):
    """One valuation type's write scope for one sec_type.

    ``all_missing`` — the scope holds no target row: every computed row
    is written (``keys`` is None). Otherwise ``keys`` is the missing
    (code, date) frame [code, date] (datetime64[us], merge-ready against
    the step's output frame — KEYS only, never a copy of the frame:
    merging a frame against itself suffixes every shared column);
    ``is_noop`` when it is empty."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    all_missing: bool = False
    keys: pd.DataFrame | None = None

    @property
    def is_noop(self) -> bool:
        return not self.all_missing and (self.keys is None or self.keys.empty)

    def summary(self) -> str:
        if self.all_missing:
            return "target holds no row for this scope — writing every row"
        assert self.keys is not None
        n_codes = self.keys["code"].nunique() if not self.keys.empty else 0
        return (f"{len(self.keys):,} missing key(s) across "
                f"{n_codes} code(s)")


def _keys_frame(rows) -> pd.DataFrame:
    """DB key rows -> the [code, date] frame (epoch -> datetime64[us]).
    The epoch floats are SECONDS — cast [s] first, then upcast to [us]
    (a direct float64 -> [us] astype would read the values as
    MICROSECONDS and land every key in 1970)."""
    if not rows:
        return pd.DataFrame({"code": pd.Series(dtype="object"),
                             "date": pd.Series(dtype="datetime64[us]")})
    cols = {k: [r[k] for r in rows] for k in rows[0].keys()}
    cols["date"] = (
        np.asarray(cols.pop("date_epoch"), dtype="float64")
        .astype("datetime64[s]")
        .astype("datetime64[us]")
    )
    return pd.DataFrame(cols)


async def equity_missing_keys(conn, sec_type_code: int, type_code: int,
                              codes: list[str]) -> ValuationPlan:
    """The equity scopes' write scope — the first-fill probe, else the
    NOT-EXISTS read off the type's own source table (analysis.pe for
    pe, analysis.pe_ratio for pe_ratio, the pe ⋈ treasury join for the
    equity-bond premium — see the module docstring). The premium arm's
    risk-free leg column rides the config's ERP_TREASURY_COL (a
    fragment arg, never an inline column name)."""
    bench = frag(config.ERP_TREASURY_COL)
    probe = render_sql_view(
        _VIEW_ROOT + "equity_scope_exists",
        sec_type=sec_type_code, valuation_type=type_code, codes=list(codes))
    rows = await conn.fetch(probe.sql, *probe.params)
    if rows and not rows[0]["has_rows"]:
        return ValuationPlan(all_missing=True)
    rendered = render_sql_view(
        _VIEW_ROOT + "equity_missing_keys",
        sec_type=sec_type_code, valuation_type=type_code, codes=list(codes),
        benchmark=bench)
    rows = await conn.fetch(rendered.sql, *rendered.params)
    return ValuationPlan(keys=_keys_frame(rows))


async def debt_missing_keys(conn, sec_type_code: int, type_code: int,
                            computed: pd.DataFrame) -> ValuationPlan:
    """The DEBT scope's write scope for one valuation type: the stored
    (code, date) keys fetched, then the step's computed frame diffed
    against them in memory (host MultiIndex isin — the computed frames
    are REAL host frames, see the debt step's boundary note). An empty
    target is the first fill."""
    rendered = render_sql_view(
        _VIEW_ROOT + "debt_target_keys",
        sec_type=sec_type_code, valuation_type=type_code)
    rows = await conn.fetch(rendered.sql, *rendered.params)
    stored = _keys_frame(rows)
    if stored.empty:
        return ValuationPlan(all_missing=True)
    keys = computed[["code", "date"]].reset_index(drop=True)
    stored_keys = pd.MultiIndex.from_arrays(
        [stored["code"].to_numpy(), stored["date"].to_numpy()])
    computed_keys = pd.MultiIndex.from_arrays(
        [computed["code"].to_numpy(), computed["date"].to_numpy()])
    return ValuationPlan(keys=keys[~computed_keys.isin(stored_keys)])


async def purge(conn, sec_type_code: int, type_code: int,
                codes: list[str] | None, *, narrowed: bool) -> int:
    """--force: delete the rows the run rebuilds — the sec_type's rows
    of THIS valuation type, only the scoped codes' when the run is
    narrowed."""
    if narrowed:
        return await chunked_purge_async(
            conn, TABLE,
            where_sql="sec_type = $1 AND valuation_type = $2 "
                      "AND code = ANY($3::text[])",
            params=(sec_type_code, type_code, list(codes)),
        )
    return await chunked_purge_async(
        conn, TABLE,
        where_sql="sec_type = $1 AND valuation_type = $2",
        params=(sec_type_code, type_code),
    )


def mask(computed: pd.DataFrame, plan: ValuationPlan) -> pd.DataFrame:
    """The computed rows to write: the whole frame on a first fill, else
    the inner merge on the (code, date) key against the plan's missing
    keys. Works on the proxied equity frame (cudf-native hash join) and
    the debt steps' REAL host frames alike; dates must share the
    datetime64[us] unit on both sides (the DB key reads convert to [us]
    at _keys_frame). The merge takes the plan's KEY columns only, so no
    computed column is ever suffixed."""
    if plan.all_missing:
        return computed
    if plan.is_noop:
        return computed.iloc[0:0]
    assert plan.keys is not None
    return computed.merge(
        plan.keys[["code", "date"]].reset_index(drop=True),
        on=["code", "date"], how="inner")
