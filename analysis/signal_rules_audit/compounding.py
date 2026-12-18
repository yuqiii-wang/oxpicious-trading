"""analysis.signal_rules_audit — the COMPOUNDING axis census step.

The 2026-12-16 audit widening (user-directed: the audit covers all the
signal rules — the continuous valuation/risk tiers and the compounding
axis included). This step audits the co-fire twins
(``analysis_signals.signal_rules.is_compounding`` TRUE, the 2026-12-15
axis) beside their plain bearer cells, and the twins' PAIR RULES
(``rule_params.compounding.pairs[]`` — the "<signal-1> + <signal-2>"
evidence entries), into:

  - ``analysis_signals.signal_compounding_audit``       (per family)
  - ``analysis_signals.signal_compounding_pairs_audit`` (per ordered
    bearer × partner family pair)

CURRENT-STATE grain (the side-balance ladder's, not the year census'):
twins exist only since 2026-12-15, so a per-year split would be one
year — the tables carry no period and every run purges + rewrites the
scope (computed_at stamps the run).

Population: the standalone trading tier of signal_rules
(is_in_portfolio FALSE, action IN (buy, sell)) — the plain bearers
(is_compounding FALSE, is_valid TRUE) and the twins (is_compounding
TRUE, the twin's own is_valid verdict) — each with its LATEST dated
snapshot from history_signal_performance (the same key,
is_compounding matched), plus the twins' pairs arrays unnested.

COMPUTE LAYOUT (the cudf-dtypes contract): the per-family /
per-partner aggregates and the label → code mapping run whole-frame
(``groupby().agg`` + ONE hash ``merge`` against a tiny lookup frame —
never ``.map``: the label strings are the cuDF string fault class and
the numba state lottery applies after bootstrap's kernel prewarm).
Unknown partner labels' pairs are dropped and logged (the family
registry is the vocabulary of record). Every result frame materializes
through ONE ``host_array`` unwrap per column + the REAL DataFrame ctor
(the sanctioned host boundary) and converts at the write boundary via
``sanitize_for_db_insert``.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import host_array, host_unique, safe_columns
from _common.labels import SIGNAL_TYPE_CODE
from _common.db_commons import bulk_upsert_async
from _common.sql_writes import load_sql_write

from analysis._common import sanitize_for_db_insert
from analysis.signal_rules_audit.config import (
    COMPOUNDING_AUDIT_TABLE,
    COMPOUNDING_PAIRS_AUDIT_TABLE,
)
from analysis.signal_rules_audit.steps import fetch_frame

_CELLS_VIEW = "analysis/signal_rules_audit/steps/compounding_cells"
_PAIRS_VIEW = "analysis/signal_rules_audit/steps/compounding_pairs"

_CELLS_PURGE = ("analysis/signal_rules_audit/steps/"
                "signal_compounding_audit/purge_scope")
_PAIRS_PURGE = ("analysis/signal_rules_audit/steps/"
                "signal_compounding_pairs_audit/purge_scope")

_AUDIT_COLUMNS = [
    "sec_type", "signal_type", "n_plain_cells", "plain_dir_ave_pct",
    "n_twin_cells", "n_twin_valid", "twin_dir_ave_pct", "twin_hit_rate",
    "n_pairs", "n_pairs_valid", "pair_lift_pct", "pair_beat_share",
    "n_option_pairs", "as_of",
]
_AUDIT_NUMERICS = [
    "sec_type", "signal_type", "n_plain_cells", "plain_dir_ave_pct",
    "n_twin_cells", "n_twin_valid", "twin_dir_ave_pct", "twin_hit_rate",
    "n_pairs", "n_pairs_valid", "pair_lift_pct", "pair_beat_share",
    "n_option_pairs",
]
_PAIRS_COLUMNS = [
    "sec_type", "signal_type", "partner_signal_type",
    "n_pairs", "n_pairs_valid", "mean_with_dir_ave_pct",
    "mean_without_dir_ave_pct", "mean_lift_pct", "beat_share",
    "n_option_pairs",
]
_PAIRS_NUMERICS = [
    "sec_type", "signal_type", "partner_signal_type",
    "n_pairs", "n_pairs_valid", "mean_with_dir_ave_pct",
    "mean_without_dir_ave_pct", "mean_lift_pct", "beat_share",
    "n_option_pairs",
]


def _epoch_to_date(epoch_seconds: float) -> object:
    """Epoch seconds (host float, NaN-able) -> python date | None."""
    if not np.isfinite(epoch_seconds):
        return None
    return (np.datetime64(int(epoch_seconds), "s")
            .astype("datetime64[D]").astype(object))


def _host_cnt(series, n: int) -> np.ndarray:
    """Count column → host int64 (missing family / absent column → 0)."""
    if series is None:
        return np.zeros(n, dtype="int64")
    return host_array(
        series.fillna(0).astype("int64").to_numpy()).astype("int64")


def _host_num(series, n: int) -> np.ndarray:
    """Measure column → host float64 (missing family / absent column
    → NaN)."""
    if series is None:
        return np.full(n, np.nan)
    return host_array(series.astype("float64").to_numpy()).astype("float64")


def _col(frame: pd.DataFrame, name: str):
    """The named column, or None when the merge didn't land it (one
    host columns read — never a per-check ``in df.columns``)."""
    return frame[name] if name in safe_columns(frame) else None


class CompoundingAuditStep:
    """The compounding axis census → signal_compounding_audit +
    signal_compounding_pairs_audit (current-state per scope)."""

    title = "signal_compounding_audit(+pairs)"

    async def run(self, conn, read_conn, sec_type: int,
                  sec_label: str) -> int:
        cells = await fetch_frame(read_conn, _CELLS_VIEW, sec_type=sec_type)
        pairs = await fetch_frame(read_conn, _PAIRS_VIEW, sec_type=sec_type)
        if cells.empty and pairs.empty:
            print(f"[{self.title}] no compounding cells / pairs at "
                  f"sec_type={sec_label} — nothing to audit")
            return 0

        # Frame-boundary casts (the cudf-dtypes contract): nullable SQL
        # numerics land as object columns via rec_cols — coerce once
        # here, then every aggregate stays GPU.
        if not cells.empty:
            cells["dir_ave_pct"] = pd.to_numeric(cells["dir_ave_pct"],
                                                 errors="coerce")
            cells["hit_rate"] = pd.to_numeric(cells["hit_rate"],
                                              errors="coerce")
            cells["as_of_epoch"] = pd.to_numeric(cells["as_of_epoch"],
                                                 errors="coerce")
            cells["valid_i"] = cells["is_valid"].astype("int64")
        if not pairs.empty:
            pairs["n"] = pd.to_numeric(pairs["n"],
                                       errors="coerce").astype("int64")
            pairs["with_dir_ave_pct"] = pd.to_numeric(
                pairs["with_dir_ave_pct"], errors="coerce")
            pairs["without_dir_ave_pct"] = pd.to_numeric(
                pairs["without_dir_ave_pct"], errors="coerce")
            pairs["window_rows"] = pd.to_numeric(
                pairs["window_rows"], errors="coerce").astype("int64")
            pairs["valid_i"] = pairs["valid"].astype("int64")
            pairs = self._map_partners(pairs)

        plain = cells[~cells["is_twin"]] if not cells.empty else cells
        twins = cells[cells["is_twin"]] if not cells.empty else cells

        plain_agg = (
            plain.groupby("signal_type")
            .agg(n_plain_cells=("code", "size"),
                 plain_dir_ave_pct=("dir_ave_pct", "mean"))
            .reset_index()
            if not plain.empty
            else None
        )
        twin_agg = (
            twins.groupby("signal_type")
            .agg(n_twin_cells=("code", "size"),
                 n_twin_valid=("valid_i", "sum"),
                 twin_dir_ave_pct=("dir_ave_pct", "mean"),
                 twin_hit_rate=("hit_rate", "mean"),
                 as_of_epoch=("as_of_epoch", "max"))
            .reset_index()
            if not twins.empty
            else None
        )
        pair_fam_agg, pair_pair_agg = self._pair_aggregates(pairs)

        # Family rows: the union of what any population carries — a
        # family with plain cells but no twins still audits its plain
        # side (the columns it cannot carry stay NULL).
        fams = sorted({int(v) for v in host_unique(cells["signal_type"])}
                      if not cells.empty else set())
        if not pair_pair_agg.empty:
            fams = sorted(set(fams) | {
                int(v) for v in host_unique(pair_pair_agg["signal_type"])})
        if not fams:
            print(f"[{self.title}] no compounding population at "
                  f"sec_type={sec_label} — nothing to audit")
            return 0

        audit_rows = self._family_rows(fams, sec_type, plain_agg, twin_agg,
                                       pair_fam_agg)
        pair_rows = ([] if pair_pair_agg.empty
                     else self._pair_rows(pair_pair_agg, sec_type))

        purge_sql = load_sql_write(_CELLS_PURGE)
        await conn.execute(purge_sql, sec_type)
        written = await bulk_upsert_async(
            conn, COMPOUNDING_AUDIT_TABLE, audit_rows,
            key_columns=["sec_type", "signal_type"])
        if pair_rows:
            purge_pairs = load_sql_write(_PAIRS_PURGE)
            await conn.execute(purge_pairs, sec_type)
            written += await bulk_upsert_async(
                conn, COMPOUNDING_PAIRS_AUDIT_TABLE, pair_rows,
                key_columns=["sec_type", "signal_type",
                             "partner_signal_type"])
        print(f"[{self.title}] sec_type={sec_label}: {written} row(s) "
              f"({len(fams)} families, {len(pair_rows)} ordered pairs)")
        return written

    def _map_partners(self, pairs: pd.DataFrame) -> pd.DataFrame:
        """Partner LABEL → signal_type code via ONE hash merge against
        the label registry (unknown labels dropped + logged)."""
        labels = host_unique(pairs["partner_label"])
        known = sorted(lbl for lbl in labels if lbl in SIGNAL_TYPE_CODE)
        unknown = sorted(set(labels) - set(known))
        if unknown:
            dropped = int(host_array(
                (~pairs["partner_label"].isin(known)).astype("int64")
                .to_numpy()).sum())
            print(f"[{self.title}] WARNING: {dropped} pair row(s) with "
                  f"unknown partner label(s) {unknown} — dropped (the "
                  f"family registry is the vocabulary of record)")
        # PROXIED ctor on purpose: the lut hash-merges against the proxied
        # pairs frame on the GPU side — a real-pandas frame in a proxied
        # merge forces the slow path, and the REVERSE hybrid (a real frame
        # merging a proxied one) raises "all inputs must be Index"
        # (2026-12-17 caution). real_pd stays for the final row
        # materialization only.
        lut = pd.DataFrame({
            "partner_label": known,
            "partner_signal_type": np.array(
                [SIGNAL_TYPE_CODE[lbl] for lbl in known], dtype="int64"),
        })
        return pairs.merge(lut, on="partner_label", how="inner")

    def _pair_aggregates(self, pairs: pd.DataFrame):
        """Per bearer family + per (bearer, partner) pair-rule
        aggregates (whole-frame, GPU)."""
        if pairs.empty:
            empty_fam = pd.DataFrame(columns=[
                "signal_type", "n_pairs", "n_pairs_valid",
                "pair_lift_pct", "pair_beat_share", "n_option_pairs"])
            empty_pair = pd.DataFrame(columns=[
                "signal_type", "partner_signal_type", "n_pairs",
                "n_pairs_valid", "mean_with_dir_ave_pct",
                "mean_without_dir_ave_pct", "mean_lift_pct", "beat_share",
                "n_option_pairs"])
            return empty_fam, empty_pair

        pairs = pairs.assign(
            n_option=(pairs["window_rows"] > 0).astype("int64"))
        valid = pairs[pairs["valid_i"] == 1]
        # The lift + beat read the VALID pairs whose both populations
        # are measured (a pair whose rest population is empty carries
        # no without reading).
        measured = (valid["with_dir_ave_pct"].notna()
                    & valid["without_dir_ave_pct"].notna())
        lift = valid.assign(
            lift=(valid["with_dir_ave_pct"]
                  - valid["without_dir_ave_pct"]),
            measured=measured.astype("int64"),
            beat=(measured
                  & (valid["with_dir_ave_pct"]
                     > valid["without_dir_ave_pct"])).astype("int64"),
        )
        measured_lift = lift[lift["measured"] == 1]

        fam = pairs.groupby("signal_type").agg(
            n_pairs=("n", "size"),
            n_pairs_valid=("valid_i", "sum"),
            n_option_pairs=("n_option", "sum"),
        ).reset_index()
        fam_lift = measured_lift.groupby("signal_type").agg(
            pair_lift_pct=("lift", "mean"),
            pair_beat_share=("beat", "mean"),
        ).reset_index()
        fam_out = fam.merge(fam_lift, on="signal_type", how="left")

        pair_key = ["signal_type", "partner_signal_type"]
        pr = pairs.groupby(pair_key).agg(
            n_pairs=("n", "size"),
            n_pairs_valid=("valid_i", "sum"),
            n_option_pairs=("n_option", "sum"),
        ).reset_index()
        pr_lift = measured_lift.groupby(pair_key).agg(
            mean_lift_pct=("lift", "mean"),
            beat_share=("beat", "mean"),
        ).reset_index()
        pr_means = measured_lift.groupby(pair_key).agg(
            mean_with_dir_ave_pct=("with_dir_ave_pct", "mean"),
            mean_without_dir_ave_pct=("without_dir_ave_pct", "mean"),
        ).reset_index()
        pr_out = (pr.merge(pr_lift, on=pair_key, how="left")
                    .merge(pr_means, on=pair_key, how="left"))
        return fam_out, pr_out

    def _family_rows(self, fams: list[int], sec_type: int,
                     plain_agg: pd.DataFrame | None,
                     twin_agg: pd.DataFrame | None,
                     pair_fam_agg: pd.DataFrame | None) -> list[dict]:
        """Materialize the family rows: the aggregates hash-merge onto
        the family list (GPU), then ONE host unwrap per column + the
        REAL DataFrame ctor (the sanctioned host boundary)."""
        real_pd = getattr(pd, "_fsproxy_slow", pd)
        fam_arr = np.array(fams, dtype="int64")
        n = len(fams)
        # PROXIED ctor on purpose: merged hash-merges the proxied agg
        # frames (GPU). A real-pandas frame merged with a proxied agg is
        # the banned mid-flow hybrid — pandas raises "all inputs must be
        # Index" (2026-12-17 caution). real_pd is used only for the final
        # host materialization below.
        merged = pd.DataFrame({"signal_type": fam_arr})
        for agg in (plain_agg, twin_agg, pair_fam_agg):
            if agg is not None and not agg.empty:
                merged = merged.merge(agg, on="signal_type", how="left")

        as_of_epoch = _host_num(_col(merged, "as_of_epoch"), n)
        columns = {
            "sec_type": np.full(n, sec_type, "int64"),
            "signal_type": fam_arr,
            "n_plain_cells": _host_cnt(_col(merged, "n_plain_cells"), n),
            "plain_dir_ave_pct": _host_num(
                _col(merged, "plain_dir_ave_pct"), n),
            "n_twin_cells": _host_cnt(_col(merged, "n_twin_cells"), n),
            "n_twin_valid": _host_cnt(_col(merged, "n_twin_valid"), n),
            "twin_dir_ave_pct": _host_num(
                _col(merged, "twin_dir_ave_pct"), n),
            "twin_hit_rate": _host_num(_col(merged, "twin_hit_rate"), n),
            "n_pairs": _host_cnt(_col(merged, "n_pairs"), n),
            "n_pairs_valid": _host_cnt(_col(merged, "n_pairs_valid"), n),
            "pair_lift_pct": _host_num(_col(merged, "pair_lift_pct"), n),
            "pair_beat_share": _host_num(
                _col(merged, "pair_beat_share"), n),
            "n_option_pairs": _host_cnt(
                _col(merged, "n_option_pairs"), n),
            "as_of": np.array(
                [_epoch_to_date(v) for v in as_of_epoch.tolist()],
                dtype="object"),
        }
        frame = real_pd.DataFrame(columns)[_AUDIT_COLUMNS]
        return sanitize_for_db_insert(frame, numeric_cols=_AUDIT_NUMERICS,
                                      date_cols=["as_of"])

    def _pair_rows(self, pr_out: pd.DataFrame,
                   sec_type: int) -> list[dict]:
        """Materialize the ordered-pair rows (the same host boundary)."""
        real_pd = getattr(pd, "_fsproxy_slow", pd)
        n = len(pr_out)
        columns = {
            "sec_type": np.full(n, sec_type, "int64"),
            "signal_type": _host_cnt(pr_out["signal_type"], n),
            "partner_signal_type": _host_cnt(
                pr_out["partner_signal_type"], n),
            "n_pairs": _host_cnt(pr_out["n_pairs"], n),
            "n_pairs_valid": _host_cnt(pr_out["n_pairs_valid"], n),
            "mean_with_dir_ave_pct": _host_num(
                pr_out["mean_with_dir_ave_pct"], n),
            "mean_without_dir_ave_pct": _host_num(
                pr_out["mean_without_dir_ave_pct"], n),
            "mean_lift_pct": _host_num(pr_out["mean_lift_pct"], n),
            "beat_share": _host_num(pr_out["beat_share"], n),
            "n_option_pairs": _host_cnt(pr_out["n_option_pairs"], n),
        }
        frame = real_pd.DataFrame(columns)[_PAIRS_COLUMNS]
        return sanitize_for_db_insert(frame, numeric_cols=_PAIRS_NUMERICS)
