"""The risks pipeline's incremental scope — PER KEY, exact
(analysis.analysis_signals.risks.incremental).

Mirrors analysis.analysis_signals.valuation.incremental: one row per
(sec_type, code, date, risk_type, risk_sub_type). A row's existence is
a pure function of its source row (the balance level comes straight
from the margin source; the trailing rank is immutable for past rows),
so the run computes the whole frame and writes exactly the rows whose
(code, date) key the target lacks — per (risk type, risk sub type):
the curve grain IS the rule grain (2026-12-12), each sub type planned
and written on its own.

FIRST FILL: a scope (sec_type + risk type + sub type [+ the run's
codes]) holding no row yet skips the missing-key read
(risk_scope_exists.sql) and writes every computed row.

The --force clear is risk-type-AND-sub-type-scoped (plus only the run's
codes when --codes / --code narrowed the run)."""
from __future__ import annotations

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict

from _common.db_commons import chunked_purge_async
from _common.sql_views import SqlFragment, render_sql_view

from analysis.analysis_signals.risks import config

_VIEW_ROOT = "analysis/analysis_signals/risks/incremental/"

TABLE = "analysis_signals.risk"

#: The TREND risk type's (2, 2026-12-16) close table per sec_type — the
#: base-stats table the missing-keys view's trend arm LEFT JOINs (a
#: SQL FRAGMENT arg, never a parameter value). The other arms ignore it.
_CLOSE_TABLE_BY_SEC_TYPE: dict[int, str] = {
    0: "stats.etf_basic_stats",
    1: "stats.index_basic_stats",
    2: "stats.stock_basic_stats",
}


class RiskPlan(BaseModel):
    """One risk type's write scope for one sec_type."""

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
    """DB key rows -> [code, date] frame (epoch seconds -> datetime64[us])."""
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


async def missing_keys(conn, sec_type_code: int, type_code: int,
                       sub_type_code: int, codes: list[str],
                       source_window: int) -> RiskPlan:
    """The write scope — first-fill probe, else the NOT-EXISTS read off
    the rule's own source for this sec_type. ``source_window`` is the
    rule's ma-spread roof/floor period (the range-position rules each
    read their config.POSITION_RULES day range, the slope rules their
    config.SLOPE_RULES one; unused by the margin scope's arm)."""
    probe = render_sql_view(
        _VIEW_ROOT + "risk_scope_exists",
        sec_type=sec_type_code, risk_type=type_code,
        risk_sub_type=sub_type_code, codes=list(codes))
    rows = await conn.fetch(probe.sql, *probe.params)
    if rows and not rows[0]["has_rows"]:
        return RiskPlan(all_missing=True)
    rendered = render_sql_view(
        _VIEW_ROOT + "risk_missing_keys",
        sec_type=sec_type_code, risk_type=type_code,
        risk_sub_type=sub_type_code, codes=list(codes),
        # the market-mean margin curve's storage code (the
        # exchange_mean arm reads it; the other arms ignore the arg)
        mean_code=config.MARGIN_MEAN_CODE,
        source_window=source_window,
        # the trend arm's per-scope close table (a fragment). EVERY
        # render needs a real table — an empty fragment would break the
        # whole union's PARSE even on scopes whose WHERE filters the
        # arm out (industry / exchange never run the trend rule); the
        # equity map covers them, the index table is the neutral default
        close_table=SqlFragment(
            _CLOSE_TABLE_BY_SEC_TYPE.get(sec_type_code,
                                         "stats.index_basic_stats")))
    rows = await conn.fetch(rendered.sql, *rendered.params)
    return RiskPlan(keys=_keys_frame(rows))


async def purge(conn, sec_type_code: int, type_code: int,
                sub_type_code: int, codes: list[str] | None, *,
                narrowed: bool) -> int:
    """--force: delete the rows the run rebuilds — the sec_type's rows
    of THIS rule (risk type + sub type), only the scoped codes' when
    narrowed."""
    if narrowed:
        return await chunked_purge_async(
            conn, TABLE,
            where_sql="sec_type = $1 AND risk_type = $2 "
                      "AND risk_sub_type = $3 "
                      "AND code = ANY($4::text[])",
            params=(sec_type_code, type_code, sub_type_code,
                    list(codes or [])),
        )
    return await chunked_purge_async(
        conn, TABLE,
        where_sql="sec_type = $1 AND risk_type = $2 "
                  "AND risk_sub_type = $3",
        params=(sec_type_code, type_code, sub_type_code),
    )


def mask(computed: pd.DataFrame, plan: RiskPlan) -> pd.DataFrame:
    """The computed rows to write: the whole frame on a first fill, else
    the inner merge on (code, date) against the plan's missing keys."""
    if plan.all_missing:
        return computed
    if plan.is_noop:
        return computed.iloc[0:0]
    assert plan.keys is not None
    return computed.merge(
        plan.keys[["code", "date"]].reset_index(drop=True),
        on=["code", "date"], how="inner")
