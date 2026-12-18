"""The COMPOUNDING pass (analysis.analysis_signals.compounding.runner).

The pipeline's POST-FAMILY step: after the family loop of ``python -m
analysis.analysis_signals`` has written the families' own rows, this
pass measures and writes the co-fire twins of the scope's PLAIN trading
cells (see engine.py for what a twin is):

  1. reads the day grids (read route), the plain trading cells and the
     fired events (primary — this schema's own tables),
  2. measures (CompoundingEngine) — twins + their dated snapshots,
     each twin's evidence block carrying its PAIR RULES (cell x partner
     family, the "<signal-1> + <signal-2>" rules: compounding.pairs; a
     pair across an options family rides the OPTIONS CO-FIRE WINDOW —
     engine.py, config.OPTIONS_PAIR_WINDOW_ROWS),
    3. runs the FRAME CHECK: wherever a plain cell's own snapshot was
     taken on the same horizon as the pass's grid, the pass's
     re-measured plain population must reproduce it (n and dir_ave to 4
     decimals). A mismatching cell's twin is WITHHELD — a twin is exact
     or absent. Two mismatch classes, told apart in the log: LEFTOVER
       triggers (the pass finds MORE than the snapshot measured —
       history_signals keeps a re-picked rule's old rows; < 0.1% of the
       cells per family on index / stock, ~0.5-1.5% on the rebuilt ETF
       universe, 2026-12-15) are an INFO line; FEWER triggers or a moved
       mean is a GRID DRIFT WARN naming the family (a family fetch whose
       day grid moved under config.FAMILY_GRIDS),
  4. WIPES the scope's existing twins (signal_rules … is_compounding;
     chunked_purge_async) and re-inserts them per code chunk with the
     INSERT … SELECT write (the plain row's rule_entry + rule_params
     copied at write time; a fresh signal_rule_id per emission),
  5. upserts the twins' snapshots (history_signal_performance under the
     same flag — never purged, the families' own snapshot lifecycle).

A no-op incremental run skips the pass (the twins' own freshness probe
— freshness.sql, the family_freshness shape) so ~10^4-10^5 twin rows
are not rewritten for nothing; --force always runs it. The family
loop's rule wipes remove the family's twins with its plain rows (same
predicate), so a family that ran in this invocation always gets its
twins back.
"""
from __future__ import annotations

import json
import logging
from collections import Counter, defaultdict
from datetime import date

from _common.db_commons import (
    chunked_purge_async,
    copy_or_upsert_split_async,
)
from _common.df_utils import host_array
from _common.labels import SEC_TYPE_CODE, SIGNAL_TYPE_CODE, \
    SIGNAL_TYPE_LABEL
from _common.sql_views import render_sql_view
from _common.sql_writes import render_sql_write

from analysis.analysis_signals.run import PERF_PK, PERF_TABLE, RULES_TABLE

from .config import (FAMILY_GRIDS, GRID_BASE_ALL, GRID_BASE_CLEAN,
                     GRID_MA_GAP, GRID_RF_ESTIMATES, WRITE_CODE_CHUNK)
from .data_definitions import PassDigest, TwinSpec
from .engine import CompoundingEngine, CompoundingResult
from .fetch import CompoundingFetch

logger = logging.getLogger("analysis_signals")

_INSERT_ACTION = "analysis/analysis_signals/compounding/insert_twins"
_OPTIONS_VIX = SIGNAL_TYPE_CODE["options_vix"]
# the frame check's equality band on dir_ave_pct (the snapshot's own
# 4-decimal rounding)
_FRAME_TOLERANCE_PCT = 1e-4

# the frame check's read: the plain cells' snapshots on the pass's own
# horizons (the twins' verdicts are compared against them)
_STORED_SQL = """
SELECT code, signal_type, signal_sub_type, trend, regime_state, action,
       date, n_episodes, dir_ave_pct
FROM analysis_signals.history_signal_performance
WHERE sec_type = $1 AND NOT is_in_portfolio AND NOT is_compounding
  AND date = ANY($2::date[])
"""

# the post-write linkage audit: twins of the scope without a snapshot on
# the as-of date their compounding block names (must be 0)
_ORPHAN_SQL = """
SELECT count(*)
FROM analysis_signals.signal_rules r
WHERE r.sec_type = $1 AND r.is_compounding AND r.code = ANY($2::text[])
  AND NOT EXISTS (
      SELECT 1 FROM analysis_signals.history_signal_performance p
      WHERE p.code = r.code AND p.sec_type = r.sec_type
        AND p.signal_type = r.signal_type
        AND p.signal_sub_type = r.signal_sub_type
        AND p.trend = r.trend AND p.regime_state = r.regime_state
        AND p.action = r.action AND p.is_compounding
        AND p.date::text = r.rule_params->'compounding'->>'as_of')
"""


def family_grid_codes() -> dict[int, str]:
    """signal_type code -> the DAY GRID its engine measures on
    (config.FAMILY_GRIDS; every family not named rides the clean base
    grid)."""
    from analysis.analysis_signals.engines.signal_families import (
        SIGNAL_FAMILY_ENTRIES,
    )
    return {
        SIGNAL_TYPE_CODE[label]: FAMILY_GRIDS.get(label, GRID_BASE_CLEAN)
        for label in SIGNAL_FAMILY_ENTRIES
    }


def trend_split_families() -> frozenset[int]:
    """The signal_type codes of the families whose cells split by the
    day's trend (RuleEntry.USES_TREND_SPLIT over the registry); every
    other family stamps the pooled 'all' trend on its cells."""
    from analysis.analysis_signals.engines.signal_families import (
        SIGNAL_FAMILY_ENTRIES,
    )
    return frozenset(
        SIGNAL_TYPE_CODE[cls.FAMILY]
        for entries in SIGNAL_FAMILY_ENTRIES.values() for cls in entries
        if cls.USES_TREND_SPLIT
    )


class CompoundingPass:
    """Measures and writes one (sec_type, codes) scope's co-fire twins."""

    def __init__(self, conn, read_conn, sec_type: str, codes: list[str], *,
                 force: bool = False) -> None:
        self._conn = conn
        self._read_conn = read_conn
        self._sec_type = sec_type
        self._codes = sorted(codes)
        self._st = SEC_TYPE_CODE[sec_type]
        self._force = force

    async def is_current(self, horizon: date) -> bool:
        """The pass's freshness verdict (family_is_current's shape over
        the twins' tier): live twins in the scope AND their snapshots
        reach the base frame's data horizon."""
        # analysis/analysis_signals/compounding/freshness
        view = render_sql_view(
            "analysis/analysis_signals/compounding/freshness",
            sec_type=self._st, codes=self._codes,
        )
        row = await self._conn.fetchrow(view.sql, *view.params)
        return bool((row["rules_n"] or 0) > 0 and row["built_date"] is not None
                    and row["built_date"] >= horizon)

    # -- the measurement (no writes) -------------------------------------
    async def measure(self) -> CompoundingResult | None:
        """Fetch + measure (+ the frame check); None when the pass had
        nothing to do (a fresh skip, an empty scope)."""
        fetch = CompoundingFetch(self._conn, self._read_conn,
                                 self._sec_type, self._codes)
        base = await fetch.base_prices()
        if base.empty:
            logger.warning("[compounding] no base price rows in the "
                           "scope — skip")
            return None
        horizon = host_array(base["date"]).max() \
            .astype("datetime64[D]").astype("O")
        if not self._force and await self.is_current(horizon):
            logger.info(f"[compounding] {self._sec_type}: twins already "
                        f"measured through {horizon} — skip")
            return None
        cells = await fetch.plain_cells()
        events = await fetch.fired_events()
        logger.info(f"[compounding] {self._sec_type}: {len(fetch.codes)} "
                    f"codes, {len(cells):,} plain trading cells, "
                    f"{len(events):,} fired events, base through "
                    f"{horizon}")
        family_grid = family_grid_codes()
        # the grids the scope's plain cells actually need (each family's
        # events measure on its own engine's day grid)
        needed = {GRID_BASE_CLEAN}
        if not cells.empty:
            needed = {family_grid.get(int(st), GRID_BASE_CLEAN)
                      for st in host_array(cells["signal_type"])}
        grids = {}
        if GRID_BASE_ALL in needed:
            grids[GRID_BASE_ALL] = base
        if GRID_BASE_CLEAN in needed:
            grids[GRID_BASE_CLEAN] = base.loc[
                ~base["ohl_est"].fillna(False).astype("bool")] \
                .drop(columns=["ohl_est"]).reset_index(drop=True)
        elif GRID_BASE_ALL in needed:
            grids[GRID_BASE_ALL] = base.drop(columns=["ohl_est"])
        if GRID_MA_GAP in needed:
            grids[GRID_MA_GAP] = await fetch.ma_gap_prices()
        if GRID_RF_ESTIMATES in needed:
            grids[GRID_RF_ESTIMATES] = await fetch.rf_estimate_prices()
        engine = CompoundingEngine(
            grids, events, cells, sec_type=self._sec_type,
            sec_type_code=self._st, codes=fetch.codes,
            family_grid=family_grid,
            split_families=trend_split_families(),
        )
        result = engine.measure()
        d = result.digest
        logger.info(f"[compounding] measured: {d.n_cell_events:,} cell "
                    f"events ({d.n_cofire_events:,} co-fire day-sides) -> "
                    f"{d.n_twins:,} twins ({d.n_valid:,} valid; "
                    f"{d.n_pairs:,} pair rules, {d.n_pairs_valid:,} "
                    f"valid), {d.n_starved_skipped:,} under the sample "
                    f"floor; options window: {d.n_options_twins:,} "
                    f"options twins, {d.n_options_pairs:,} window pairs")
        await self._frame_check(result)
        return result

    async def _frame_check(self, result: CompoundingResult) -> None:
        """Withhold a twin whose cell's re-measured PLAIN population does
        not reproduce the plain cell's own snapshot on the same horizon
        (the pass is then not measuring on that engine's frame). Twins
        and their snapshot rows leave together; a cell with no plain
        snapshot on the pass's horizon (its family not yet measured
        there) is unchecked and kept."""
        twins, perf_rows = result.twins, result.perf_rows
        if not twins:
            return
        stored = await self._load_stored(
            sorted({t.compounding.as_of for t in twins}, key=str))
        checked: Counter = Counter()
        bad: Counter = Counter()
        # the two mismatch classes: EXTRA triggers (the pass finds MORE
        # than the snapshot measured — history_signals keeps a re-picked
        # rule's old triggers, the incremental write never deletes) and
        # OTHER (fewer triggers, or the same count at a different mean —
        # impossible under leftovers: the day grid itself moved)
        leftover: Counter = Counter()
        grid_drift: Counter = Counter()
        unchecked: Counter = Counter()
        keep: list[bool] = []
        for t in twins:
            b = t.compounding
            s = stored.get((t.code, t.signal_type, t.signal_sub_type,
                            t.trend, t.regime_state, t.action, b.as_of))
            if s is None:
                unchecked[t.signal_type] += 1
                keep.append(True)
                continue
            checked[t.signal_type] += 1
            exact = (int(s[0]) == b.plain.n
                     and abs(float(s[1]) - b.plain.dir_ave_pct)
                     <= _FRAME_TOLERANCE_PCT)
            keep.append(exact)
            if not exact:
                bad[t.signal_type] += 1
                if b.plain.n > int(s[0]):
                    leftover[t.signal_type] += 1
                else:
                    grid_drift[t.signal_type] += 1
        n_bad = sum(bad.values())
        result.twins = [t for t, k in zip(twins, keep) if k]
        result.perf_rows = [r for r, k in zip(perf_rows, keep) if k]
        d = result.digest
        d.n_twins = len(result.twins)
        d.n_frame_withheld = n_bad
        d.n_valid = sum(t.is_valid for t in result.twins)
        # a withheld twin's pair rules leave with it
        d.n_pairs = sum(len(t.compounding.pairs) for t in result.twins)
        d.n_pairs_valid = sum(
            sum(p.valid for p in t.compounding.pairs) for t in result.twins)
        d.n_options_twins = sum(t.signal_type == _OPTIONS_VIX
                                for t in result.twins)
        d.n_options_pairs = sum(
            sum(p.window_rows > 0 for p in t.compounding.pairs)
            for t in result.twins)
        families = sorted(set(checked) | set(bad) | set(unchecked))
        logger.info("[compounding] frame check (twins reproducing the plain "
                    "cell's own snapshot): "
                    + "; ".join(
                        f"{SIGNAL_TYPE_LABEL.get(f, f)} "
                        f"{checked[f] - bad[f]:,}/{checked[f]:,}"
                        + (f" (+{unchecked[f]:,} unchecked)" if unchecked[f] else "")
                        for f in families))
        for f in sorted(bad):
            line = (f"[audit] compounding: {SIGNAL_TYPE_LABEL.get(f, f)} — "
                    f"{bad[f]:,} twin(s) WITHHELD: the pass's re-measured "
                    f"plain population does not reproduce the stored "
                    f"snapshot ({checked[f] - bad[f]:,} of {checked[f]:,} "
                    f"checked cells exact)")
            if grid_drift[f]:
                logger.warning(
                    line + f" — {grid_drift[f]:,} of them with FEWER "
                            f"triggers or a moved mean: a GRID DRIFT, the "
                            f"family's day grid moved under the pass (see "
                            f"config.FAMILY_GRIDS)")
            else:
                # the leftover class only: history_signals keeps a
                # re-picked rule's old triggers (the incremental write
                # never deletes) — withheld cell by cell
                logger.info(line + " — leftover triggers of a re-picked "
                                   "rule (history never deletes)")

    async def _load_stored(self, horizons: list) -> dict[tuple, tuple]:
        rows = await self._conn.fetch(_STORED_SQL, self._st, horizons)
        return {
            (r["code"], r["signal_type"], r["signal_sub_type"],
             r["trend"], r["regime_state"], r["action"], r["date"]):
            (r["n_episodes"], float(r["dir_ave_pct"]))
            for r in rows
        }

    async def run(self) -> PassDigest | None:
        """One pass over the scope: measure, frame-check, wipe, write.
        None when it had nothing to do."""
        result = await self.measure()
        if result is None:
            return None
        d = result.digest
        twins = result.twins
        # the scope's existing twins go first (the families' own rows are
        # never touched); re-inserted per code chunk below
        n_wiped = await chunked_purge_async(
            self._conn, RULES_TABLE,
            where_sql="sec_type = $1 AND is_compounding "
                      "AND code = ANY($2)",
            params=(self._st, self._codes), key_column="code",
        )
        n_written = await self._write_twins(twins)
        if result.perf_rows:
            await copy_or_upsert_split_async(
                self._conn, PERF_TABLE, result.perf_rows,
                key_columns=PERF_PK, date_column="date",
            )
        if n_written != len(twins):
            logger.warning(
                f"[audit] compounding: wrote {n_written} twins for "
                f"{len(twins)} measured — {len(twins) - n_written} "
                f"plain cells left the trading set between the read and "
                f"the write (re-measured by the next pass)")
        # the twins' own AUDIT (check 10's shape — every rule row carries
        # a performance snapshot): no twin may stand without its snapshot
        # on the as-of date its block names
        orphan = await self._conn.fetchval(_ORPHAN_SQL, self._st,
                                           self._codes)
        if orphan:
            logger.warning(
                f"[audit] compounding · perf-linkage: {orphan:,} twin(s) "
                f"without a snapshot on their as-of date")
        logger.info(f"[compounding] wrote {n_written:,} twins "
                    f"({n_wiped:,} stale wiped; {d.n_pairs:,} pair rules, "
                    f"{d.n_pairs_valid:,} valid) + "
                    f"{len(result.perf_rows):,} snapshots as of "
                    f"{d.as_of}; twin/snapshot linkage violations: "
                    f"{orphan:,}")
        return d

    async def _write_twins(self, twins: list[TwinSpec]) -> int:
        """INSERT … SELECT per code chunk (the plain row's rule copied at
        write time; signal_rule_id from the column default)."""
        if not twins:
            return 0
        by_code: dict[str, list[TwinSpec]] = defaultdict(list)
        for t in twins:
            by_code[t.code].append(t)
        codes = sorted(by_code)
        n = 0
        for i in range(0, len(codes), WRITE_CODE_CHUNK):
            chunk = codes[i:i + WRITE_CODE_CHUNK]
            specs = [t.model_dump(mode="json")
                     for c in chunk for t in by_code[c]]
            write = render_sql_write(
                _INSERT_ACTION, self._st,
                json.dumps(specs, ensure_ascii=False), chunk,
            )
            status = await self._conn.execute(write.sql, *write.params)
            try:
                n += int(status.rsplit(" ", 1)[-1])
            except ValueError:
                pass
        return n


async def run_compounding_pass(conn, read_conn, sec_type: str,
                               codes: list[str], *,
                               force: bool = False) -> PassDigest | None:
    """The family loop's closing step (analysis.analysis_signals.__main__
    — after every family has written its rows)."""
    if not codes:
        logger.warning("[compounding] empty code scope — skip")
        return None
    return await CompoundingPass(conn, read_conn, sec_type, codes,
                                 force=force).run()
