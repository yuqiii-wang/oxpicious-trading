"""builds.market_regimes.incremental — the warm-start (incremental) build.

The DEFAULT run mode of builds.market_regimes (the wholesale rebuild
stays available as ``--force`` / ``--code``): the registry is ADVANCED
row by row instead of being deleted and re-materialized every night.

Why it is safe. The detector (compute.py) is causal — a trailing EWMA
and trailing z windows, both shifted one row — so a code's rows depend
only on its own past. A recompute fed the last INC_WINDOW_DAYS calendar
days reproduces the full-history values from the INC_HIST_ROWS-th row of
the window on (measured on all four sec_types: max diff exactly 0.0 on
index / ETF / industry, one single-ulp row on stock — see config.py),
which splits every code's recomputed rows into a warm-up region (never
written) and an EXACT region (audited + written).

Why it still catches history rewrites. The old build went wholesale
because ETF adj_close back-adjustments (and source corrections) rewrite
price history. Here every stored row of the exact region is re-derived
each run and compared with the stored copy (the DRIFT AUDIT: keys,
regime label, the recorded build parameters, the evidence within
INC_DRIFT_ATOL). A code whose stored rows no longer reproduce is rebuilt
WHOLE from its full history — so a back-adjustment costs one code's
rebuild, not the table's. Stale codes (stored, no longer in the active
universe) are purged, as the scope purge used to drop them.

What it costs. The wholesale run deleted + re-inserted ~9.2M rows a
night (the stock leg's purge alone was ~13 minutes of throttled chunks)
to add ~8K rows; this reads a window (~55% of the stock history), one
cheap per-code aggregate, the audit band's stored rows, and writes only
what is new.

Crash safety. Writes go in code-aligned chunks, each ONE transaction:
the deletes for the chunk's codes + the COPY of their rows and spans. A
code is never left half-populated, and an interrupted run resumes on the
next one (per-code scope detection picks up the codes still missing
rows) — where the wholesale run left the scope EMPTY until it finished.

Spans. stats.market_regime_spans is advanced with the states. A rebuilt
code's spans are replaced whole. A code that only gains rows has the
stored spans from its SPANS ANCHOR on re-derived — the later of where
its recompute is exact from and its last stored span's start, so only
the tail a new row can change is touched — and the first re-derived run
CONTINUES the last stored span when the regime is unchanged: it takes
over the old span's start_date, and its trading-day count is the tail's
PLUS the previous span's MINUS the rows the two share (a span straddling
the anchor already contains the tail's band rows — adding the two counts
outright double-counted 180 spans on the first live run).

Guard. The registry is protected by its primary key — a wrong append
cannot even commit. The spans are not, so after writing them the run
re-derives the sec_type's spans from the registry in SQL and must find
them equal (:meth:`MarketRegimesIncremental._verify_spans`); a
disagreement is logged at ERROR and raised as a caution row (Monitor ->
Cautions) rather than persisting unnoticed.
"""
from __future__ import annotations

import datetime
import logging
import time
from dataclasses import dataclass

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from _common.build_commons import rec_cols
from _common.caution_log import flush as _caution_flush
from _common.caution_log import record_service_error
from _common.db_commons import (
    DEFAULT_CHUNK_PAUSE_S,
    DEFAULT_COMMIT_CHUNK_ROWS,
    DEFAULT_MAX_REPLICA_LAG_MB,
    _chunk_keys_by_weight,
    _throttle_between_chunks_async,
    analyze_tables_async,
    csv_copy_from_frame_async,
    resolve_chunk_pause_s,
)
from _common.df_utils import epoch_col_to_dt64, host_array, host_unique
from _common.labels import SEC_TYPE_CODE
from _common.sql_views import render_sql_view
from _common.sql_writes import render_sql_write
from builds.market_regimes.compute import (
    SPANS_FRAME_COLUMNS,
    attach_build_parameters,
    compute_market_regimes,
    compute_regime_spans,
    spans_write_frame,
    states_write_frame,
)
from builds.market_regimes.config import (
    BUILD_PARAMETERS,
    FULL_HISTORY_FROM,
    INC_DRIFT_ATOL,
    INC_DRIFT_RTOL,
    INC_HIST_ROWS,
    INC_MASS_DRIFT_SHARE,
    INC_STALE_PURGE_MAX_SHARE,
    INC_STALE_PURGE_MIN,
    INC_WINDOW_DAYS,
    MARKET_REGIME_SPANS_COLUMNS,
    MARKET_REGIMES_COLUMNS,
    SPANS_TABLE,
    TABLE,
)
from builds.market_regimes.fetch import (
    SOURCE_KEYS,
    fetch_active_codes,
    fetch_regime_source,
)

logger = logging.getLogger(__name__)

_VIEWS = "builds/market_regimes/incremental/"
_WRITES = "builds/market_regimes/incremental/"

_EVIDENCE = ("vol", "vol_z", "amt_z")
_PARAMETERS = tuple(BUILD_PARAMETERS)
# The audit's payload columns: regime label, evidence, recorded calibration.
_AUDIT_COLUMNS = ["code", "date", "regime", *_EVIDENCE, *_PARAMETERS]
# registry_code_stats / stored_spans SELECT orders.
_REGISTRY_COLUMNS = ("code", "hi", "n_rows")
_SPAN_COLUMNS = ("code", "regime", "start_date", "end_date", "span_days")
_GROUP_KEYS = ["sec_type_id", "code"]
_KEYS = ["code", "date"]
_SPAN_SORT_KEYS = ["sec_type_id", "code", "start_date"]
# spans_canonical_check result columns — all must be 0.
_SPAN_CHECK_COUNTS = ("only_stored", "only_derived", "differing")

# Above this many rows touched the planner statistics are refreshed (the
# post-bulk-write rule); a normal night writes a few thousand.
_ANALYZE_ABOVE_ROWS = 500_000


class IncrementalScope(BaseModel):
    """Scope detection's verdict for one sec_type.

    ``window_codes`` carry a stored history long enough to warm-start
    from (fetched over the window only); ``full_codes`` have no usable
    stored history (new to the registry, or too few stored rows) and are
    fetched whole; ``stale_codes`` are stored but outside the active
    universe. ``stale_purge_held`` flags a stale set too large to be real
    delistings — a universe-read problem — whose purge is skipped.
    """

    sec_type: str
    window_codes: list[str]
    full_codes: list[str]
    stale_codes: list[str]
    window_lo: datetime.date | None
    stale_purge_held: bool = False


class IncrementalReport(BaseModel):
    """What one sec_type's incremental run read, audited and wrote."""

    skipped: bool = False
    n_active: int = 0
    n_window_codes: int = 0
    n_full_codes: int = 0
    n_starved_codes: int = 0
    source_rows: int = 0
    audited_codes: int = 0
    audited_rows: int = 0
    orphan_rows: int = 0
    drifted_codes: list[str] = Field(default_factory=list)
    appended_rows: int = 0
    appended_codes: int = 0
    rebuilt_codes: int = 0
    rebuilt_rows: int = 0
    purged_codes: int = 0
    spans_written: int = 0
    wall_s: float = 0.0


@dataclass(frozen=True)
class _Audit:
    """The drift audit's outcome for one sec_type.

    ``new_keys`` are the (code, date) of exact-region rows with no stored
    twin (the rows to append); ``stored_spans`` the audited codes' stored
    spans ending on/after their audit anchor; ``span_base`` maps each
    stored active code to the first date its recompute is exact from (a
    window-fetched code's audit anchor, a full-fetched code's first row).
    """

    drifted: list[str]
    new_keys: pd.DataFrame
    stored_spans: pd.DataFrame
    span_base: dict[str, datetime.date]
    codes: int
    stored_rows: int
    orphan_rows: int
    label_mismatch: int
    param_mismatch: int
    evidence_mismatch: int
    max_abs_diff: dict[str, float]


@dataclass(frozen=True)
class _WritePlan:
    """The four write frames (table column order) plus the code lists and
    per-code anchors the chunk writer needs."""

    sec_type: str
    append_states: pd.DataFrame
    replace_states: pd.DataFrame
    append_spans: pd.DataFrame
    replace_spans: pd.DataFrame
    # Stored codes that only gain rows.
    append_codes: list[str]
    # Codes rebuilt whole: drifted + new to the registry.
    replace_codes: list[str]
    # Stored codes outside the active universe (rows deleted, none written).
    stale_codes: list[str]
    # Stored rows DELETED per code (rebuilt + stale) — the chunk weights.
    delete_weights: dict[str, int]
    # Per append code: the date from which its spans are re-derived.
    span_anchor: dict[str, datetime.date]
    # (code, regime, start_date) of a stored span the re-derived first run
    # takes over although it ENDS before the spans anchor (the anchor
    # delete leaves it alone) — removed by primary key instead.
    absorbed: list[tuple[str, int, datetime.date]]

def _py_date(value: np.datetime64) -> datetime.date:
    """python ``date`` from one host datetime64 scalar (day resolution)."""
    return np.datetime64(value, "D").astype(object)


def _py_dates(values: np.ndarray) -> list[datetime.date]:
    """python ``date`` list from a host datetime64 array."""
    return [_py_date(v) for v in values]


def _expected(name: str) -> float | int:
    """The value a stored parameter column must hold for the row to belong
    to the current calibration (the bars are NUMERIC(6,4) — compare
    against the written, rounded value)."""
    value = BUILD_PARAMETERS[name]
    return round(value, 4) if name.endswith("_bar") else value


def _concat(frames: list[pd.DataFrame]) -> pd.DataFrame:
    """Concatenate the NON-empty frames (an empty frame's object columns
    would poison the result's dtypes); the single frame itself when only
    one is left, an empty frame when none."""
    parts = [f for f in frames if not f.empty]
    if not parts:
        return pd.DataFrame()
    if len(parts) == 1:
        return parts[0]
    return pd.concat(parts, ignore_index=True)


def _close(a: pd.Series, b: pd.Series, atol: float) -> pd.Series:
    """Stored vs recomputed evidence agreement: equal, both NULL, or
    within atol + rtol. A NaN never compares equal to a value (a NaN
    comparison is False), so a one-sided NULL is a mismatch."""
    return ((a == b) | (a.isna() & b.isna())
            | ((a - b).abs() <= atol + INC_DRIFT_RTOL * b.abs()))


def _empty_audit() -> _Audit:
    return _Audit([], pd.DataFrame(columns=_KEYS), pd.DataFrame(), {}, 0,
                  0, 0, 0, 0, 0, {e: 0.0 for e in _EVIDENCE})


def _empty_spans() -> pd.DataFrame:
    return pd.DataFrame(columns=list(MARKET_REGIME_SPANS_COLUMNS))


def _first_dates(frame: pd.DataFrame) -> dict[str, datetime.date]:
    """code -> its earliest date in the frame (a host walk over the small
    per-code aggregate)."""
    first = (
        frame.groupby("code", sort=False)["date"].min()
        .rename("_first").reset_index())
    codes = host_array(first["code"].to_numpy()).tolist()
    dates = np.asarray(host_array(first["_first"].to_numpy()))
    return dict(zip(codes, _py_dates(dates)))


class MarketRegimesIncremental:
    """Conn-scoped warm-start build of stats.market_regimes (+ the derived
    stats.market_regime_spans) for ONE sec_type per :meth:`run` call
    (one asyncpg connection; the writes are serial on it).

    Steps: scope (per-code footprint vs the active universe) -> load
    (window + full fetches) -> compute -> audit (stored vs recomputed on
    the exact region; drifted codes are re-fetched whole) -> plan ->
    write (code-aligned chunks, one transaction each).
    """

    def __init__(self, conn) -> None:
        self.conn = conn

    # ------------------------------------------------------------------
    #  Orchestration
    # ------------------------------------------------------------------

    async def run(self, sec_type: str) -> IncrementalReport:
        t0 = time.time()
        report = IncrementalReport()

        # ---- universe --------------------------------------------------
        active = await fetch_active_codes(self.conn, sec_type)
        report.n_active = len(active)
        if not active:
            # The wholesale build wrote nothing on an empty universe; do
            # the same — never let a bad universe read empty the registry.
            report.skipped = True
            report.wall_s = time.time() - t0
            logger.warning(
                "[mri1/5] %s: EMPTY active universe — skipping the "
                "sec_type (nothing read, nothing written)", sec_type)
            return report

        # ---- [mri1/5] scope -------------------------------------------
        registry = await self._registry_stats(sec_type)
        scope = self._scope(sec_type, active, registry)
        logger.info(
            "[mri1/5] %s registry: %s stored code(s); %s active — %s "
            "window-fetched (stored history > %d rows), %s full-fetched "
            "(new / short history), %s stale; window floor %s "
            "(%s days)%s",
            sec_type, f"{len(registry):,}", f"{len(active):,}",
            f"{len(scope.window_codes):,}", INC_HIST_ROWS,
            f"{len(scope.full_codes):,}", f"{len(scope.stale_codes):,}",
            scope.window_lo, f"{INC_WINDOW_DAYS:,}",
            " — STALE PURGE HELD: too many to be delistings, check the "
            "universe source" if scope.stale_purge_held else "")

        # ---- [mri2/5] load + compute ----------------------------------
        t = time.time()
        window_df = await fetch_regime_source(
            self.conn, sec_type, codes=scope.window_codes,
            date_from=scope.window_lo)
        full_df = await fetch_regime_source(
            self.conn, sec_type, codes=scope.full_codes)
        starved = self._starved_codes(window_df, registry)
        if starved:
            # Too few STORED rows inside the window to warm-start from:
            # load these codes' whole history instead (exact everywhere).
            logger.info(
                "[mri2/5] %s window-fetched code(s) hold <= %d stored "
                "rows inside the window (long suspension / lagging "
                "registry) — full-history fetch instead",
                f"{len(starved):,}", INC_HIST_ROWS)
            refill = await fetch_regime_source(self.conn, sec_type,
                                               codes=starved)
            window_df = window_df[~window_df["code"].isin(starved)]
            full_df = _concat([full_df, refill])
            starved_set = set(starved)
            scope.window_codes = [c for c in scope.window_codes
                                  if c not in starved_set]
            scope.full_codes = sorted(set(scope.full_codes) | starved_set)
        report.n_window_codes = len(scope.window_codes)
        report.n_full_codes = len(scope.full_codes)
        report.n_starved_codes = len(starved)
        t_load = time.time() - t

        t = time.time()
        out = self._compute(window_df, full_df)
        t_compute = time.time() - t
        report.source_rows = len(out)
        logger.info(
            "[mri2/5] %s source row(s) (window %s + full-history %s) "
            "loaded in %.1fs; regime states computed in %.1fs",
            f"{len(out):,}", f"{len(window_df):,}", f"{len(full_df):,}",
            t_load, t_compute)
        del window_df, full_df

        # ---- [mri3/5] audit + whole-history refill of drifted codes ----
        t = time.time()
        audit = (await self._audit(sec_type, out, registry, active)
                 if not out.empty else _empty_audit())
        out, n_refetched = await self._refetch_drifted(
            sec_type, out, audit.drifted, scope.window_codes)
        report.audited_codes = audit.codes
        report.audited_rows = audit.stored_rows
        report.orphan_rows = audit.orphan_rows
        report.drifted_codes = list(audit.drifted)
        logger.info("[mri3/5] audit + refill in %.1fs (%s drifted code(s) "
                    "re-fetched whole)", time.time() - t, f"{n_refetched:,}")

        # ---- [mri4/5] plan ---------------------------------------------
        plan = self._plan(sec_type, out, audit, scope, registry)
        report.appended_rows = len(plan.append_states)
        report.appended_codes = len(plan.append_codes)
        report.rebuilt_codes = len(plan.replace_codes)
        report.rebuilt_rows = len(plan.replace_states)
        report.purged_codes = len(plan.stale_codes)
        logger.info(
            "[mri4/5] plan: append %s row(s) over %s code(s) (+%s span "
            "row(s)); rebuild %s code(s) whole (%s row(s), %s span "
            "row(s)); purge %s stale code(s)",
            f"{len(plan.append_states):,}", f"{len(plan.append_codes):,}",
            f"{len(plan.append_spans):,}", f"{len(plan.replace_codes):,}",
            f"{len(plan.replace_states):,}", f"{len(plan.replace_spans):,}",
            f"{len(plan.stale_codes):,}")

        # ---- [mri5/5] write --------------------------------------------
        report.spans_written = await self._write(plan)
        if report.spans_written:
            await self._verify_spans(sec_type)
        report.wall_s = time.time() - t0
        logger.info(
            "[mri5/5] %s incremental run done: %s row(s) appended over "
            "%s code(s), %s code(s) rebuilt, %s code(s) purged, %s span "
            "row(s) written — wall time %.1fs",
            sec_type, f"{report.appended_rows:,}",
            f"{report.appended_codes:,}", f"{report.rebuilt_codes:,}",
            f"{report.purged_codes:,}", f"{report.spans_written:,}",
            report.wall_s)
        return report

    # ------------------------------------------------------------------
    #  [mri1/5] Scope
    # ------------------------------------------------------------------

    async def _registry_stats(self, sec_type: str) -> pd.DataFrame:
        """The registry's per-code footprint for the sec_type —
        [code, hi (datetime64[us]), n_rows (int64)]."""
        view = render_sql_view(
            _VIEWS + "registry_code_stats",
            sec_type=SEC_TYPE_CODE[sec_type])
        rows = await self.conn.fetch(view.sql, *view.params)
        cols = dict(zip(_REGISTRY_COLUMNS, rec_cols(rows).values()))
        if not rows:
            return pd.DataFrame(columns=list(_REGISTRY_COLUMNS))
        cols["hi"] = epoch_col_to_dt64(cols["hi"])
        return pd.DataFrame(cols, columns=list(_REGISTRY_COLUMNS))

    def _scope(
        self, sec_type: str, active: set[str], registry: pd.DataFrame,
    ) -> IncrementalScope:
        """Split the universe by the registry footprint: a code with more
        than INC_HIST_ROWS stored rows warm-starts from the window, any
        other active code is fetched whole, stored codes outside the
        universe are stale. The window floor trails the registry's NEWEST
        row (not today's), so a lagging registry still loads every row it
        is missing."""
        if registry.empty:
            return IncrementalScope(
                sec_type=sec_type, window_codes=[],
                full_codes=sorted(active), stale_codes=[], window_lo=None)
        reg = registry.assign(
            _active=registry["code"].isin(sorted(active)),
            _long=registry["n_rows"] > INC_HIST_ROWS,
        )
        window_codes = host_unique(
            reg.loc[reg["_active"] & reg["_long"], "code"])
        stored_active = host_unique(reg.loc[reg["_active"], "code"])
        stale_codes = host_unique(reg.loc[~reg["_active"], "code"])
        short_stored = host_unique(
            reg.loc[reg["_active"] & ~reg["_long"], "code"])
        newest = host_array(registry["hi"].to_numpy()).max()
        return IncrementalScope(
            sec_type=sec_type,
            window_codes=window_codes,
            full_codes=sorted((active - set(stored_active))
                              | set(short_stored)),
            stale_codes=stale_codes,
            window_lo=_py_date(newest) - datetime.timedelta(
                days=INC_WINDOW_DAYS),
            stale_purge_held=(
                len(stale_codes)
                > max(INC_STALE_PURGE_MIN,
                      INC_STALE_PURGE_MAX_SHARE * len(registry))),
        )

    # ------------------------------------------------------------------
    #  [mri2/5] Load + compute
    # ------------------------------------------------------------------

    def _starved_codes(
        self, window_df: pd.DataFrame, registry: pd.DataFrame,
    ) -> list[str]:
        """Window-fetched codes holding <= INC_HIST_ROWS STORED rows inside
        the window (rows dated on/before the code's last stored row): a
        windowed recompute could not offer them one exact stored row to
        audit, and their new rows would start inside the warm-up."""
        if window_df.empty:
            return []
        w = window_df[_KEYS].merge(
            registry[["code", "hi"]], on="code", how="inner")
        stored = (
            w.assign(_s=(w["date"] <= w["hi"]).astype("int64"))
             .groupby("code", sort=False)["_s"].sum()
             .rename("_n").reset_index()
        )
        return host_unique(
            stored.loc[stored["_n"] <= INC_HIST_ROWS, "code"])

    def _compute(
        self, window_df: pd.DataFrame, full_df: pd.DataFrame,
    ) -> pd.DataFrame:
        """Source frames -> the computed states frame: the source columns
        + regime / evidence + the recorded parameters, sorted by
        (sec_type_id, code, date), plus two passengers — ``_win`` (1 =
        window-fetched row, 0 = full-history row) and ``_pos`` (the row's
        0-based position inside its code: the warm-up / exact split)."""
        parts: list[pd.DataFrame] = []
        if not window_df.empty:
            parts.append(window_df.assign(_win=np.int64(1)))
        if not full_df.empty:
            parts.append(full_df.assign(_win=np.int64(0)))
        if not parts:
            return pd.DataFrame(
                columns=[*SOURCE_KEYS, "price", "trading_amount", "regime",
                         *_EVIDENCE, *_PARAMETERS, "_win", "_pos"])
        src = _concat(parts).sort_values(SOURCE_KEYS).reset_index(drop=True)
        out = attach_build_parameters(compute_market_regimes(src))
        out["_pos"] = out.groupby(_GROUP_KEYS, sort=False).cumcount()
        return out

    # ------------------------------------------------------------------
    #  [mri3/5] Audit
    # ------------------------------------------------------------------

    async def _audit(
        self, sec_type: str, out: pd.DataFrame, registry: pd.DataFrame,
        active: set[str],
    ) -> _Audit:
        """Compare the stored rows of every active stored code's exact
        region with the fresh recompute.

        The audit anchor of a window-fetched code is the date of its
        INC_HIST_ROWS-th row (its first exact one); a full-fetched code is
        exact everywhere, so its anchor is the beginning of time. Stored
        rows from the anchor on are read back (one primary-key range per
        code) and joined to the recompute: a stored row without a
        recomputed twin is an ORPHAN, a recomputed row without a stored
        twin is NEW, and a pair must agree on the regime label, the
        recorded parameters and the evidence. Any disagreement marks the
        code DRIFTED.
        """
        # (an empty registry — the sec_type's first run — has object-typed
        # columns: no frame op on it, every active code is simply new)
        stored_active = (
            registry if registry.empty
            else registry[registry["code"].isin(sorted(active))])
        if stored_active.empty:
            region = out.loc[
                (out["_win"] == 0) | (out["_pos"] >= INC_HIST_ROWS),
                _KEYS]
            return _Audit([], region, pd.DataFrame(), {}, 0, 0, 0, 0, 0,
                          0, {e: 0.0 for e in _EVIDENCE})
        anchors = out.loc[
            (out["_win"] == 1) & (out["_pos"] == INC_HIST_ROWS),
            ["code", "date"]].rename(columns={"date": "_anchor"})
        per_code = stored_active[["code"]].merge(
            anchors, on="code", how="left")
        codes = host_array(per_code["code"].to_numpy()).tolist()
        anchor_h = np.asarray(host_array(per_code["_anchor"].to_numpy()))
        anchor_py = [
            FULL_HISTORY_FROM if np.isnat(a) else _py_date(a)
            for a in anchor_h]
        # Where each code's recompute is exact from: the audit anchor of a
        # window-fetched code, the first row of a full-fetched one.
        span_base = {
            c: _py_date(a)
            for c, a in zip(codes, anchor_h) if not np.isnat(a)}
        span_base.update(_first_dates(out.loc[out["_win"] == 0, _KEYS]))

        sec = SEC_TYPE_CODE[sec_type]
        stored = await self._fetch_stored_states(sec, codes, anchor_py)
        stored_spans = await self._fetch_stored_spans(sec, codes, anchor_py)

        # The exact region: every row of a full-fetched code, and from
        # the audit anchor on (= position >= INC_HIST_ROWS) otherwise.
        region = out.loc[
            (out["_win"] == 0) | (out["_pos"] >= INC_HIST_ROWS),
            _AUDIT_COLUMNS]
        if stored.empty:
            return _Audit([], region[_KEYS], stored_spans, span_base,
                          0, 0, 0, 0, 0, 0, {e: 0.0 for e in _EVIDENCE})

        stored = stored.astype({"regime": "int16"})
        region_keys = region[_KEYS]
        stored_keys = stored[_KEYS]
        joined = region_keys.merge(
            stored_keys.assign(_stored=np.int64(1)),
            on=_KEYS, how="left")
        new_keys = joined.loc[joined["_stored"].isna(), _KEYS]
        orphans = stored_keys.merge(
            region_keys.assign(_rc=np.int64(1)), on=_KEYS, how="left")
        orphan_rows = int(orphans["_rc"].isna().sum())
        pair = stored.merge(region, on=_KEYS, how="inner",
                            suffixes=("_s", "_r"))

        label_bad = pair["regime_s"] != pair["regime_r"]
        param_masks = [pair[f"{name}_s"] != _expected(name)
                       for name in _PARAMETERS]
        param_bad = param_masks[0]
        for mask in param_masks[1:]:
            param_bad = param_bad | mask
        close = {e: _close(pair[f"{e}_s"], pair[f"{e}_r"],
                           INC_DRIFT_ATOL[e]) for e in _EVIDENCE}
        evidence_bad = ~(close["vol"] & close["vol_z"] & close["amt_z"])
        max_abs_diff = {
            e: self._max_abs_diff(pair[f"{e}_s"], pair[f"{e}_r"])
            for e in _EVIDENCE}

        bad = label_bad | param_bad | evidence_bad
        drifted = sorted(
            set(host_unique(pair.loc[bad, "code"]))
            | set(host_unique(orphans.loc[orphans["_rc"].isna(), "code"])))
        n_label = int(label_bad.sum())
        n_param = int(param_bad.sum())
        n_evidence = int(evidence_bad.sum())
        n_codes = len(host_unique(stored["code"]))
        mass = n_codes > 0 and len(drifted) > INC_MASS_DRIFT_SHARE * n_codes
        log = logger.warning if mass else logger.info
        log(
            "[mri3/5] audit: %s stored code(s), %s stored row(s) "
            "re-derived — orphan row(s) %s, label mismatch %s, parameter "
            "mismatch %s, evidence mismatch %s (max abs diff vol %.1e / "
            "vol_z %.1e / amt_z %.1e) -> %s drifted code(s)%s",
            f"{n_codes:,}", f"{len(stored):,}", f"{orphan_rows:,}",
            f"{n_label:,}", f"{n_param:,}", f"{n_evidence:,}",
            max_abs_diff["vol"], max_abs_diff["vol_z"],
            max_abs_diff["amt_z"], f"{len(drifted):,}",
            " — MASS DRIFT: a whole-universe source rewrite or a "
            "calibration change (every drifted code is rebuilt from its "
            "full history; this run costs a full rebuild)" if mass else "")
        if drifted:
            logger.info("[mri3/5] drifted: %s%s", ", ".join(drifted[:12]),
                        " …" if len(drifted) > 12 else "")
        return _Audit(drifted, new_keys, stored_spans, span_base, n_codes,
                      len(stored), orphan_rows, n_label, n_param,
                      n_evidence, max_abs_diff)

    async def _fetch_stored_states(
        self, sec_code: int, codes: list[str], anchors: list[datetime.date],
    ) -> pd.DataFrame:
        view = render_sql_view(
            _VIEWS + "stored_states", sec_type=sec_code, codes=codes,
            anchors=anchors)
        rows = await self.conn.fetch(view.sql, *view.params)
        cols = dict(zip(_AUDIT_COLUMNS, rec_cols(rows).values()))
        if not rows:
            return pd.DataFrame(columns=_AUDIT_COLUMNS)
        cols["date"] = epoch_col_to_dt64(cols["date"])
        return pd.DataFrame(cols, columns=_AUDIT_COLUMNS)

    async def _fetch_stored_spans(
        self, sec_code: int, codes: list[str], anchors: list[datetime.date],
    ) -> pd.DataFrame:
        view = render_sql_view(
            _VIEWS + "stored_spans", sec_type=sec_code, codes=codes,
            anchors=anchors)
        rows = await self.conn.fetch(view.sql, *view.params)
        cols = dict(zip(_SPAN_COLUMNS, rec_cols(rows).values()))
        if not rows:
            return pd.DataFrame(columns=list(_SPAN_COLUMNS))
        cols["start_date"] = epoch_col_to_dt64(cols["start_date"])
        cols["end_date"] = epoch_col_to_dt64(cols["end_date"])
        return pd.DataFrame(cols, columns=list(_SPAN_COLUMNS))

    @staticmethod
    def _max_abs_diff(a: pd.Series, b: pd.Series) -> float:
        """max |a - b| over the rows where both are defined (host numpy;
        the audit's diagnostic scale, 0.0 when nothing is defined)."""
        a_h = np.asarray(host_array(
            a.to_numpy(dtype="float64", na_value=np.nan)))
        b_h = np.asarray(host_array(
            b.to_numpy(dtype="float64", na_value=np.nan)))
        d = np.abs(a_h - b_h)
        finite = d[np.isfinite(d)]
        return float(finite.max()) if finite.size else 0.0

    async def _refetch_drifted(
        self, sec_type: str, out: pd.DataFrame, drifted: list[str],
        window_codes: list[str],
    ) -> tuple[pd.DataFrame, int]:
        """Swap the drifted WINDOW-fetched codes' rows in ``out`` for a
        full-history recompute — a rebuild must start from the code's real
        first row, not from a warm-up. (Drifted full-fetched codes are
        already whole.) Returns the new states frame and how many codes
        were re-fetched."""
        need_full = sorted(set(drifted) & set(window_codes))
        if not need_full:
            return out, 0
        t = time.time()
        refill = await fetch_regime_source(self.conn, sec_type,
                                           codes=need_full)
        refill = attach_build_parameters(compute_market_regimes(
            refill.sort_values(SOURCE_KEYS).reset_index(drop=True)))
        merged = _concat([out[~out["code"].isin(need_full)],
                          refill.assign(_win=np.int64(0))])
        merged = merged.sort_values(SOURCE_KEYS).reset_index(drop=True)
        merged["_pos"] = merged.groupby(_GROUP_KEYS, sort=False).cumcount()
        logger.info(
            "[mri3/5] %s drifted window-fetched code(s) re-fetched whole "
            "and recomputed (%s row(s)) in %.1fs",
            f"{len(need_full):,}", f"{len(refill):,}", time.time() - t)
        return merged, len(need_full)

    # ------------------------------------------------------------------
    #  [mri4/5] Plan
    # ------------------------------------------------------------------

    def _plan(
        self, sec_type: str, out: pd.DataFrame, audit: _Audit,
        scope: IncrementalScope, registry: pd.DataFrame,
    ) -> _WritePlan:
        """Split the run into the four write frames.

          append — exact-region rows with no stored twin, for stored
            codes that did NOT drift (their stored rows stand);
          replace — every row of the codes rebuilt whole: drifted codes
            and codes new to the registry (nothing stored to keep).
        """
        drifted = set(audit.drifted)
        in_out = set(host_unique(out["code"])) if not out.empty else set()
        stored = (set(host_unique(registry["code"]))
                  if not registry.empty else set())
        replace_codes = sorted(drifted | (in_out - stored))
        # Appends are STORED codes only: a code new to the registry has
        # no stored twin for any row, so every row would read as "new" —
        # it belongs to the rebuild set alone (writing it both ways would
        # COPY its rows twice inside one transaction).
        append_codes = (
            sorted((set(host_unique(audit.new_keys["code"])) - drifted)
                   & stored)
            if not audit.new_keys.empty else [])
        stale_codes = [] if scope.stale_purge_held else list(
            scope.stale_codes)

        if out.empty:
            return _WritePlan(
                sec_type, pd.DataFrame(), pd.DataFrame(), _empty_spans(),
                _empty_spans(), [], replace_codes, stale_codes,
                self._stored_rows(registry, replace_codes + stale_codes),
                {}, [])

        replace_src = out[out["code"].isin(replace_codes)]
        append_src = (
            out.merge(audit.new_keys, on=_KEYS, how="inner")
            if not audit.new_keys.empty else out.iloc[0:0])
        append_src = append_src[append_src["code"].isin(append_codes)]
        span_anchor = self._span_anchor(append_codes, audit)
        append_spans, absorbed = self._append_spans(
            out, append_codes, audit, span_anchor)
        return _WritePlan(
            sec_type=sec_type,
            append_states=states_write_frame(append_src),
            replace_states=states_write_frame(replace_src),
            append_spans=append_spans,
            replace_spans=spans_write_frame(
                compute_regime_spans(replace_src)),
            append_codes=append_codes,
            replace_codes=replace_codes,
            stale_codes=stale_codes,
            delete_weights=self._stored_rows(
                registry, replace_codes + stale_codes),
            span_anchor=span_anchor,
            absorbed=absorbed,
        )

    @staticmethod
    def _stored_rows(
        registry: pd.DataFrame, codes: list[str],
    ) -> dict[str, int]:
        """Stored row count per code (the delete volume a rebuilt or
        purged code's chunk must account for)."""
        if not codes or registry.empty:
            return {}
        hit = registry[registry["code"].isin(codes)]
        found = host_array(hit["code"].to_numpy()).tolist()
        n_rows = host_array(hit["n_rows"].to_numpy()).tolist()
        return dict(zip(found, [int(n) for n in n_rows]))

    def _span_anchor(
        self, append_codes: list[str], audit: _Audit,
    ) -> dict[str, datetime.date]:
        """Per append code, the date from which its stored spans are
        re-derived: the later of where its recompute is exact from
        (``audit.span_base``) and its last stored span's start — so only
        the tail a new row can change is touched — but never later than
        the code's earliest new row (a full-fetched code may have gained
        rows older than its last stored span)."""
        if not append_codes:
            return {}
        per_code = pd.DataFrame({
            "code": append_codes,
            "_base": np.array([audit.span_base[c] for c in append_codes],
                              dtype="datetime64[us]"),
        })
        if not audit.stored_spans.empty:
            last_start = (
                audit.stored_spans.groupby("code", sort=False)
                ["start_date"].max().rename("_last_start").reset_index())
            per_code = per_code.merge(last_start, on="code", how="left")
            per_code = per_code.assign(_base=per_code["_base"].where(
                per_code["_last_start"].isna()
                | (per_code["_base"] >= per_code["_last_start"]),
                per_code["_last_start"]))
        first_new = (
            audit.new_keys.groupby("code", sort=False)["date"].min()
            .rename("_first_new").reset_index())
        per_code = per_code.merge(first_new, on="code", how="left")
        per_code = per_code.assign(_anchor=per_code["_base"].where(
            per_code["_first_new"].isna()
            | (per_code["_base"] <= per_code["_first_new"]),
            per_code["_first_new"]))
        dates = np.asarray(host_array(per_code["_anchor"].to_numpy()))
        return dict(zip(append_codes, _py_dates(dates)))

    def _append_spans(
        self, out: pd.DataFrame, append_codes: list[str], audit: _Audit,
        span_anchor: dict[str, datetime.date],
    ) -> tuple[pd.DataFrame, list[tuple[str, int, datetime.date]]]:
        """The spans to write for the codes that only gain rows: the
        collapse of each code's rows from its spans anchor on, with the
        first run continuing the stored span it starts inside. Returns
        the write frame + the absorbed spans the anchor delete does not
        cover."""
        if not append_codes:
            return _empty_spans(), []
        per_code = pd.DataFrame({
            "code": append_codes,
            "_spans_anchor": np.array(
                [span_anchor[c] for c in append_codes],
                dtype="datetime64[us]"),
        })
        rows = out.loc[out["code"].isin(append_codes),
                       _KEYS + ["sec_type_id", "regime"]]
        tail = rows.merge(per_code, on="code", how="inner")
        tail = tail.loc[
            tail["date"] >= tail["_spans_anchor"]].drop(
            columns=["_spans_anchor"])
        if tail.empty:
            return _empty_spans(), []
        tail = tail.sort_values(SOURCE_KEYS).reset_index(drop=True)
        islands = compute_regime_spans(tail)
        stored = audit.stored_spans
        if stored.empty or islands.empty:
            return spans_write_frame(islands), []

        # The latest stored span starting before each code's spans anchor
        # is the run the re-derived first run continues (same regime) or
        # follows (different regime). _outside marks a span that also ENDS
        # before the anchor — beyond the anchor delete's reach.
        old = stored.merge(
            per_code[["code", "_spans_anchor"]], on="code", how="inner")
        before = old.loc[old["start_date"] < old["_spans_anchor"]]
        if before.empty:
            return spans_write_frame(islands), []
        latest = before.groupby("code", sort=False)["start_date"].transform(
            "max")
        prev = before.loc[before["start_date"] == latest]
        prev = prev.assign(_outside=prev["end_date"] < prev["_spans_anchor"])
        prev = prev[["code", "regime", "start_date", "end_date",
                     "span_days", "_outside"]].rename(columns={
                         "regime": "regime_prev", "start_date": "start_prev",
                         "end_date": "end_prev",
                         "span_days": "days_prev"})
        # The previous span's rows the re-derived tail already holds. A
        # span STRADDLING the anchor contains the first run's band rows,
        # so its trading-day count overlaps the tail's: the continued
        # span's count is tail + previous - overlap (the canonical check
        # — spans must equal a fresh gaps-and-islands — caught the double
        # count on the first live run, 2026-11-26).
        covered = tail[_KEYS].merge(
            prev[["code", "end_prev"]], on="code", how="inner")
        covered = (
            covered.assign(
                _c=(covered["date"] <= covered["end_prev"])
                .astype("int64"))
            .groupby("code", sort=False)["_c"].sum()
            .rename("_covered").reset_index())

        first_run, rest = self._split_first_run(islands)
        merged = (
            first_run.merge(prev, on="code", how="left")
            .merge(covered, on="code", how="left"))
        regime_prev = merged["regime_prev"].astype("float64")
        absorb = (regime_prev.notna()
                  & (merged["regime"].astype("float64") == regime_prev))
        # Every first run stays; an absorbed one takes over the previous
        # span's start and trading-day count.
        days = (merged["span_days"] + merged["days_prev"].fillna(0.0)
                - merged["_covered"].fillna(0.0)).astype("int64")
        first_run = merged.assign(
            start_date=merged["start_date"].where(
                ~absorb, merged["start_prev"]),
            span_days=merged["span_days"].where(~absorb, days),
        )
        take = absorb & merged["_outside"]
        absorbed = [
            (c, int(r), _py_date(s))
            for c, r, s in zip(
                host_array(first_run.loc[take, "code"].to_numpy()).tolist(),
                host_array(first_run.loc[take, "regime_prev"].to_numpy(
                    dtype="float64", na_value=np.nan)).tolist(),
                np.asarray(host_array(
                    first_run.loc[take, "start_prev"].to_numpy())),
            )
        ]
        spans = _concat([rest, first_run[list(SPANS_FRAME_COLUMNS)]])
        spans = spans.sort_values(_SPAN_SORT_KEYS).reset_index(drop=True)
        return spans_write_frame(spans), absorbed

    @staticmethod
    def _split_first_run(
        islands: pd.DataFrame,
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        """(the first run of each code, the remaining runs) — the island
        frame's columns, in its (sec_type_id, code, start_date) order."""
        cols = list(SPANS_FRAME_COLUMNS)
        is_first = (
            islands.groupby("code", sort=False)["start_date"].transform(
                "min") == islands["start_date"])
        return islands.loc[is_first, cols], islands.loc[~is_first, cols]

    # ------------------------------------------------------------------
    #  [mri5/5] Write
    # ------------------------------------------------------------------

    async def _write(self, plan: _WritePlan) -> int:
        """Apply the plan in code-aligned chunks of ~one commit-chunk of
        state rows each, ONE transaction per chunk: the chunk's whole-code
        deletes (rebuilds, stale purge), its span-tail deletes, then the
        COPY of its rows and spans. A code is committed whole or not at
        all, and the bulk-write rule's between-chunk throttle stays on.
        Returns the span rows written."""
        weighted = self._chunk_weights(plan)
        if not weighted:
            logger.info("[mri5/5] nothing to write — the registry and "
                        "its spans are up to date")
            return 0
        chunks = _chunk_keys_by_weight(weighted, DEFAULT_COMMIT_CHUNK_ROWS)
        pause_s = resolve_chunk_pause_s(len(chunks), DEFAULT_CHUNK_PAUSE_S)
        sec = SEC_TYPE_CODE[plan.sec_type]
        n_states = n_spans = n_deleted = 0
        for i, chunk in enumerate(chunks, start=1):
            await _throttle_between_chunks_async(
                self.conn, DEFAULT_MAX_REPLICA_LAG_MB, pause_s)
            in_chunk = set(chunk)
            deleted_before = n_deleted
            rebuilt = [c for c in plan.replace_codes if c in in_chunk]
            stale = [c for c in plan.stale_codes if c in in_chunk]
            appended = [c for c in plan.append_codes if c in in_chunk]
            absorbed = [t for t in plan.absorbed if t[0] in in_chunk]
            async with self.conn.transaction():
                for codes in (rebuilt, stale):
                    if codes:
                        n_deleted += await self._delete(
                            _WRITES + "market_regimes/delete_codes",
                            sec, codes)
                        n_deleted += await self._delete(
                            _WRITES + "market_regime_spans/delete_codes",
                            sec, codes)
                if appended:
                    n_deleted += await self._delete(
                        _WRITES + "market_regime_spans/delete_from_anchor",
                        sec, appended,
                        [plan.span_anchor[c] for c in appended])
                if absorbed:
                    n_deleted += await self._delete(
                        _WRITES + "market_regime_spans/delete_by_key",
                        sec, [t[0] for t in absorbed],
                        [t[1] for t in absorbed],
                        [t[2] for t in absorbed])
                n_add = await self._copy(
                    TABLE, plan.append_states, chunk,
                    MARKET_REGIMES_COLUMNS)
                n_rep = await self._copy(
                    TABLE, plan.replace_states, chunk,
                    MARKET_REGIMES_COLUMNS)
                n_sp = await self._copy(
                    SPANS_TABLE, plan.append_spans, chunk,
                    MARKET_REGIME_SPANS_COLUMNS)
                n_sp += await self._copy(
                    SPANS_TABLE, plan.replace_spans, chunk,
                    MARKET_REGIME_SPANS_COLUMNS)
            n_states += n_add + n_rep
            n_spans += n_sp
            logger.info(
                "[mri5/5] chunk %s/%s: %s code(s) — appended %s row(s), "
                "rebuilt %s row(s), deleted %s row(s), spans %s row(s)",
                f"{i:,}", f"{len(chunks):,}", f"{len(chunk):,}",
                f"{n_add:,}", f"{n_rep:,}", f"{n_deleted - deleted_before:,}",
                f"{n_sp:,}")
        if n_states + n_deleted > _ANALYZE_ABOVE_ROWS:
            await analyze_tables_async(self.conn, [TABLE, SPANS_TABLE])
        logger.info(
            "[mri5/5] wrote %s state row(s) + %s span row(s) over %s "
            "chunk(s); deleted %s row(s)",
            f"{n_states:,}", f"{n_spans:,}", f"{len(chunks):,}",
            f"{n_deleted:,}")
        return n_spans

    async def _verify_spans(self, sec_type: str) -> None:
        """Post-write guard: the shading table must equal a fresh
        gaps-and-islands collapse of the registry for the sec_type.

        The states are protected by their primary key — a wrong append
        cannot even commit. The spans are not: a wrong merge there is
        silent in the run's own log (the first live run, 2026-11-26,
        double-counted span_days on 180 continued spans and only this
        query saw it). A disagreement is logged at ERROR and raised as a
        caution row (Monitor -> Cautions) instead of persisting
        unnoticed; nothing is patched here — a reported mismatch is a
        bug to fix, then repair from the registry."""
        t = time.time()
        view = render_sql_view(
            _VIEWS + "spans_canonical_check",
            sec_type=SEC_TYPE_CODE[sec_type])
        row = await self.conn.fetchrow(view.sql, *view.params)
        counts = {name: int(row[name]) for name in _SPAN_CHECK_COUNTS}
        logger.info(
            "[mri5/5] %s spans canonical check: only_stored %s / "
            "only_derived %s / differing %s (%.1fs)", sec_type,
            f"{counts['only_stored']:,}", f"{counts['only_derived']:,}",
            f"{counts['differing']:,}", time.time() - t)
        if not any(counts.values()):
            return
        logger.error(
            "[mri5/5] %s: stats.market_regime_spans DISAGREES with "
            "stats.market_regimes — %s", sec_type,
            ", ".join(f"{k}={v:,}" for k, v in counts.items()))
        record_service_error(
            f"stats.market_regime_spans disagrees with a fresh collapse "
            f"of stats.market_regimes ({sec_type}): "
            + ", ".join(f"{k}={v:,}" for k, v in counts.items()),
            dedupe_key=f"market-regimes:spans-canonical:{sec_type}",
            detail={"sec_type": sec_type, **counts},
            severity="error",
        )
        # The run may exit right after this — outlive the daemon writer.
        _caution_flush(timeout_s=5.0)

    @staticmethod
    def _chunk_weights(plan: _WritePlan) -> list[tuple[str, int]]:
        """(code, rows touched) for every code the plan writes — the
        chunker's weights: state rows written, or the stored rows a
        rebuild / purge deletes when those are more."""
        weights: dict[str, int] = {}
        for frame in (plan.append_states, plan.replace_states):
            if frame.empty:
                continue
            counts = (
                frame.groupby("code", sort=False).size()
                .rename("_n").reset_index())
            codes = host_array(counts["code"].to_numpy()).tolist()
            n_rows = host_array(counts["_n"].to_numpy()).tolist()
            for code, n in zip(codes, n_rows):
                weights[code] = weights.get(code, 0) + int(n)
        for code, n in plan.delete_weights.items():
            weights[code] = max(weights.get(code, 0), n)
        return sorted(weights.items())

    async def _delete(
        self, action: str, sec_code: int, *params: object,
    ) -> int:
        """Execute one sql_writes DELETE action; returns the rows deleted."""
        write = render_sql_write(action, sec_code, *params)
        status = await self.conn.execute(write.sql, *write.params)
        return int(status.rsplit(" ", 1)[-1]) if status else 0

    async def _copy(
        self, table: str, frame: pd.DataFrame, chunk: list[str],
        columns: tuple[str, ...],
    ) -> int:
        """COPY the frame's rows of the chunk's codes (conflict-free by
        construction: appended keys are absent, rebuilt codes were just
        deleted in this transaction)."""
        if frame.empty:
            return 0
        part = frame[frame["code"].isin(chunk)]
        if part.empty:
            return 0
        return await csv_copy_from_frame_async(
            self.conn, table, part, columns=list(columns))
