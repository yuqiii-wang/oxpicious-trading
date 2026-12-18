"""analysis.signal_rules_audit — the CONTINUOUS valuation / risk
per-year audit step.

The 2026-12-16 audit widening (user-directed: the audit covers all the
signal rules). This step audits the continuous VALUATION and RISK
tiers' month-end forecast runs (``analysis_signals.valuation_performance``
/ ``analysis_signals.risk_performance`` — the dated forecast runs of
``analysis.analysis_signals.valuation`` / ``analysis.analysis_signals.risks``)
into ``analysis_signals.valuation_audit`` / ``analysis_signals.risk_audit``:
one row per sec_type per YEAR period per rule (type × sub type) per
TARGET × HORIZON, carrying

  - the CENSUS block (grain rule × period, repeated across the rule's
    target/horizon rows by construction): n_curves / n_runs / per-side
    run counts (the side in force on the run's month end);
  - the SEPARATION block (grain rule × target × horizon): over the
    codes with COMPLETE windows (fwd_rows >= horizon_rows) on BOTH
    sides — does the primary side's forward high beat the opposite
    side's (valuation: the cheap side's vs the expensive side's; risk:
    the high side's vs the low side's), and the forward-low mirror —
    the 2026-12-06 valuation study's reading, re-measured per period.

A run belongs to the year of its RUN DATE (the month end the forecast
was made on). Incremental contract = the census grid's: a COMPLETE year
computes once; the trailing current year + --grace-years complete
years recompute every run (the live windows extend as rows arrive);
``--force`` targets every run-bearing year; years in the tables no
longer run-bearing are purge-only staleness. Equity sec_types only
(the fetch view's scope).

COMPUTE LAYOUT (the cudf-dtypes contract): the census / per-code-side
/ pooled aggregates run whole-frame (``groupby().agg`` + hash merges —
GPU). The result frame materializes through ONE ``host_array`` unwrap
per column + the REAL DataFrame ctor (the sanctioned host boundary)
and converts at the write boundary via ``sanitize_for_db_insert``.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import (
    epoch_col_to_dt64,
    host_array,
    safe_columns,
)
from _common.db_commons import (
    bulk_upsert_async,
    get_existing_keys_async,
)
from _common.sql_writes import load_sql_write

from analysis._common import sanitize_for_db_insert
from analysis.signal_rules_audit.config import ContinuousKindSpec
from analysis.signal_rules_audit.periods import PeriodGrid, period_bounds
from analysis.signal_rules_audit.steps import fetch_frame

_RUNS_VIEW = "analysis/signal_rules_audit/steps/continuous_runs"


def _host_cnt(series, n: int) -> np.ndarray:
    """Count column → host int64 (missing group / absent column → 0)."""
    if series is None:
        return np.zeros(n, dtype="int64")
    return host_array(
        series.fillna(0).astype("int64").to_numpy()).astype("int64")


def _host_num(series, n: int) -> np.ndarray:
    """Measure column → host float64 (missing group / absent column
    → NaN)."""
    if series is None:
        return np.full(n, np.nan)
    return host_array(series.astype("float64").to_numpy()).astype("float64")


def _existing_years(entries: set) -> set[int]:
    """get_existing_keys_async(["period"]) entries → plain year ints."""
    out: set[int] = set()
    for entry in entries:
        out.add(int(entry[0] if isinstance(entry, (tuple, list)) else entry))
    return out


class ContinuousAuditStep:
    """One continuous tier's per-year audit (parameterized by its
    ContinuousKindSpec — the valuation and the risk instance differ
    only in the kind stamp, the audit table and the side-column
    vocabulary)."""

    def __init__(self, spec: ContinuousKindSpec) -> None:
        self.spec = spec
        self.title = spec.table

    async def run(self, conn, read_conn, sec_type: int, sec_label: str,
                  force: bool, grace_years: int) -> int:
        runs = await fetch_frame(read_conn, _RUNS_VIEW, sec_type=sec_type)
        if runs.empty:
            print(f"[{self.title}] no continuous runs at "
                  f"sec_type={sec_label} — nothing to audit")
            return 0

        # Frame-boundary casts (the cudf-dtypes contract): the nullable
        # SQL numerics land as object columns via rec_cols — coerce
        # once here; dates ride epoch float8 → datetime64[us].
        runs["side"] = pd.to_numeric(runs["side"], errors="coerce")
        runs["fwd_high"] = pd.to_numeric(runs["fwd_high"], errors="coerce")
        runs["fwd_low"] = pd.to_numeric(runs["fwd_low"], errors="coerce")
        runs["fwd_rows"] = pd.to_numeric(
            runs["fwd_rows"], errors="coerce").astype("int64")
        runs["horizon_rows"] = pd.to_numeric(
            runs["horizon_rows"], errors="coerce").astype("int64")
        runs["date"] = epoch_col_to_dt64(runs["date_epoch"],
                                         index=runs.index)
        runs["year"] = runs["date"].dt.year.astype("int64")

        kind_runs = runs[runs["kind"] == self.spec.kind]
        if kind_runs.empty:
            print(f"[{self.title}] no runs of kind "
                  f"{self.spec.kind} at sec_type={sec_label} — nothing "
                  f"to audit")
            return 0
        # The view normalizes both tiers' rule columns to
        # rule_type/rule_sub_type (the UNION's shared names); the spec's
        # type_col/sub_col name the TARGET table's columns — rename once
        # here so every groupby/emit below speaks the table's vocabulary.
        kind_runs = kind_runs.rename(columns={
            "rule_type": self.spec.type_col,
            "rule_sub_type": self.spec.sub_col,
        })

        run_years = {int(v) for v in host_array(
            kind_runs["year"].unique()).tolist()}
        existing = _existing_years(await get_existing_keys_async(
            conn, self.spec.table, ["period"]))

        grid = PeriodGrid(event_years=frozenset(run_years),
                          grace_years=grace_years, force=force)
        targets = grid.targets(existing)
        # Periods still materialized but no longer run-bearing (a
        # purged scope) are stale — purge, never recompute.
        stale = sorted(existing - run_years)
        if stale:
            print(f"[{self.title}] purging {len(stale)} stale period(s) "
                  f"with no runs: {stale}")
            await self._purge_periods(conn, sec_type, stale)

        if not targets:
            print(f"[{self.title}] all periods up to date — nothing to "
                  f"compute")
            return 0
        print(f"[{self.title}] sec_type={sec_label}: {len(targets)} "
              f"target year(s) of {len(run_years)} run-bearing; "
              f"{len(kind_runs):,} forecast runs")
        written = 0
        for period in targets:
            written += await self._run_period(
                conn, kind_runs[kind_runs["year"] == period], sec_type,
                period, *period_bounds(period))
        return written

    async def _run_period(self, conn, year_slice: pd.DataFrame,
                          sec_type: int, period: int, period_start,
                          period_end) -> int:
        rows = self.compute(year_slice, sec_type, period, period_start,
                            period_end)
        if not rows:
            return 0
        purge_sql = load_sql_write(
            f"analysis/signal_rules_audit/steps/"
            f"{self.spec.table.split('.', 1)[1]}/purge_period")
        await conn.execute(purge_sql, sec_type, period)
        written = await bulk_upsert_async(
            conn, self.spec.table, rows, key_columns=[
                "sec_type", "period", self.spec.type_col,
                self.spec.sub_col, "target", "horizon"])
        print(f"[{self.title}] period {period}: {len(rows)} rule row(s)")
        return written

    async def _purge_periods(self, conn, sec_type: int,
                             periods: list[int]) -> None:
        purge_sql = load_sql_write(
            f"analysis/signal_rules_audit/steps/"
            f"{self.spec.table.split('.', 1)[1]}/purge_period")
        await conn.executemany(
            purge_sql, [(sec_type, period) for period in periods])

    # ------------------------------------------------------------------
    # Compute
    # ------------------------------------------------------------------

    def compute(self, year_slice: pd.DataFrame, sec_type: int, period: int,
                period_start, period_end) -> list[dict]:
        """One period's per-rule census + separation rows (whole-frame,
        GPU; the materialization is the sanctioned host boundary)."""
        spec = self.spec
        if year_slice.empty:
            return []
        rule_cols = [spec.type_col, spec.sub_col]
        rh_cols = rule_cols + ["target", "horizon"]

        # CENSUS (grain rule × period — repeated across the rule's
        # target/horizon rows at the merge below).
        side = year_slice["side"]
        counted = year_slice.assign(
            is_pos=(side == float(spec.side_pos)).astype("int64"),
            is_neg=(side == float(spec.side_neg)).astype("int64"),
            is_null=side.isna().astype("int64"),
        )
        census = counted.groupby(rule_cols).agg(
            n_curves=("code", "nunique"),
            n_runs=("code", "size"),
            **{spec.n_pos: ("is_pos", "sum")},
            **{spec.n_neg: ("is_neg", "sum")},
            n_side_null=("is_null", "sum"),
        ).reset_index()

        # SEPARATION — complete windows only (fwd_rows >= horizon_rows;
        # the live windows still growing understate the extremes).
        comp = year_slice[year_slice["fwd_rows"]
                          >= year_slice["horizon_rows"]]
        sep = None
        pooled = None
        if not comp.empty:
            # Per (code, side) complete-window means (fwd_high and
            # fwd_low read the same window rows — both defined or both
            # NULL together).
            cms = comp.groupby(rh_cols + ["code", "side"]).agg(
                mh=("fwd_high", "mean"), ml=("fwd_low", "mean"),
            ).reset_index()
            pos = cms[cms["side"] == float(spec.side_pos)][
                rh_cols + ["code", "mh", "ml"]]
            neg = cms[cms["side"] == float(spec.side_neg)][
                rh_cols + ["code", "mh", "ml"]]
            both = pos.merge(neg, on=rh_cols + ["code"],
                             suffixes=("_pos", "_neg"))
            if not both.empty:
                ok = (both["mh_pos"].notna() & both["ml_pos"].notna()
                      & both["mh_neg"].notna() & both["ml_neg"].notna())
                separable = both[ok]
                if not separable.empty:
                    # The win flags ride as int columns; the grouped
                    # mean of the flag IS the share.
                    sep = separable.assign(
                        **{spec.sep_pos_share: (
                            separable["mh_pos"]
                            > separable["mh_neg"]).astype("int64")},
                        **{spec.sep_neg_share: (
                            separable["ml_neg"]
                            < separable["ml_pos"]).astype("int64")},
                    ).groupby(rh_cols).agg(
                        n_sep_codes=("code", "size"),
                        **{spec.sep_pos_share: (spec.sep_pos_share,
                                                "mean")},
                        **{spec.sep_neg_share: (spec.sep_neg_share,
                                                "mean")},
                    ).reset_index()
            # Pooled complete-window means per side.
            pm = comp.groupby(rh_cols + ["side"]).agg(
                ph=("fwd_high", "mean"), pl=("fwd_low", "mean"),
            ).reset_index()
            pp = pm[pm["side"] == float(spec.side_pos)][
                rh_cols + ["ph", "pl"]]
            pn = pm[pm["side"] == float(spec.side_neg)][
                rh_cols + ["ph", "pl"]]
            pooled = pp.merge(pn, on=rh_cols, suffixes=("_pos", "_neg"))

        # Rows: every (rule, target, horizon) combo the period's runs
        # carry, the census + separation + pooled blocks merged on.
        real_pd = getattr(pd, "_fsproxy_slow", pd)
        combos = year_slice[rh_cols].drop_duplicates()
        out = combos
        for frame, keys in ((census, rule_cols),
                            (sep if sep is not None else None, rh_cols),
                            (pooled if pooled is not None else None,
                             rh_cols)):
            if frame is not None and not frame.empty:
                out = out.merge(frame, on=keys, how="left")

        n = len(out)
        columns = {
            "sec_type": np.full(n, sec_type, "int64"),
            "period": np.full(n, period, "int64"),
            "period_start": np.full(
                n, np.datetime64(period_start, "D")
                .astype("datetime64[us]")),
            "period_end": np.full(
                n, np.datetime64(period_end, "D")
                .astype("datetime64[us]")),
            spec.type_col: _host_cnt(out[spec.type_col], n),
            spec.sub_col: _host_cnt(out[spec.sub_col], n),
            "target": _host_cnt(out["target"], n),
            "horizon": _host_cnt(out["horizon"], n),
            "n_curves": _host_cnt(_col(out, "n_curves"), n),
            "n_runs": _host_cnt(_col(out, "n_runs"), n),
            spec.n_pos: _host_cnt(_col(out, spec.n_pos), n),
            spec.n_neg: _host_cnt(_col(out, spec.n_neg), n),
            "n_side_null": _host_cnt(_col(out, "n_side_null"), n),
            "n_sep_codes": _host_cnt(_col(out, "n_sep_codes"), n),
            spec.sep_pos_share: _host_num(
                _col(out, spec.sep_pos_share), n),
            spec.sep_neg_share: _host_num(
                _col(out, spec.sep_neg_share), n),
            spec.mean_high_pos: _host_num(
                _col(out, "ph_pos"), n),
            spec.mean_high_neg: _host_num(
                _col(out, "ph_neg"), n),
            spec.mean_low_pos: _host_num(
                _col(out, "pl_pos"), n),
            spec.mean_low_neg: _host_num(
                _col(out, "pl_neg"), n),
        }
        frame = real_pd.DataFrame(columns)[self._output_columns()]
        numerics = [
            "sec_type", "period", spec.type_col, spec.sub_col, "target",
            "horizon", "n_curves", "n_runs", spec.n_pos, spec.n_neg,
            "n_side_null", "n_sep_codes", spec.sep_pos_share,
            spec.sep_neg_share, spec.mean_high_pos, spec.mean_high_neg,
            spec.mean_low_pos, spec.mean_low_neg,
        ]
        return sanitize_for_db_insert(
            frame, numeric_cols=numerics, round_to=4,
            date_cols=["period_start", "period_end"])

    def _output_columns(self) -> list[str]:
        spec = self.spec
        return [
            "sec_type", "period", "period_start", "period_end",
            spec.type_col, spec.sub_col, "target", "horizon",
            "n_curves", "n_runs", spec.n_pos, spec.n_neg, "n_side_null",
            "n_sep_codes", spec.sep_pos_share, spec.sep_neg_share,
            spec.mean_high_pos, spec.mean_high_neg, spec.mean_low_pos,
            spec.mean_low_neg,
        ]


def _col(frame: pd.DataFrame, name: str):
    """The named column, or None when the merge didn't land it (one
    host columns read — never a per-check ``in df.columns``)."""
    return frame[name] if name in safe_columns(frame) else None
