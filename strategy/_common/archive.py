"""--archive run mode for the StrategyRunner-driven strategies — the
(source keys vs target keys) compare that repairs the stored runs.

User-directed 2026-12-16: every strategy task gains ``--archive``
(default False). The strategy tasks are DB→DB — no staged files — so
their source-of-record is the UPSTREAM DB TABLE(S) they read. For the
singleton runs the runner drives (:class:`strategy._common.runner.
StrategyRunner`) that is ``analysis_signals.history_signals`` — the
event table the collector's fetch picks the families' triggers up from.

WHAT THE COMPARE DECIDES
    A key-grain compare only (the targets are derived decisions — never
    a value compare): every SOURCE ``(date, code)`` event key the run's
    families fired whose date lies inside the code's live run's stored
    ``strategy.strategy_daily`` span and that has NO stored daily row is
    MISSING — the run's stored coverage does not reproduce its source.
    The engine's generic fetch (:class:`_common.archive_compare.
    ArchiveComparison`) cannot express this target (the daily rows key
    on ``(seq_id, trade_date)`` behind a ``strategy_identity`` join with
    the run's own algo scope), so the comparison runs at the
    ``(date, code)`` grain HERE — the two dedicated views under
    ``database/sql_views/strategy/archive/`` — and the plan feeds the
    existing verdict computation: a code the plan flags gets EXTEND
    instead of UP_TO_DATE, and the extend pass's whole-run recompute +
    :class:`~strategy._common.incremental.HeadDiff` verification
    escalates to an in-place REBUILD when the stored head diverges. The
    plan NEVER purges anything (upsert/rebuild only); target keys with
    no source key — the daily rows of the non-event trading days — are
    REPORTED (db-only), never deleted.

WHAT IT DELIBERATELY DOES NOT SEE
    * source event dates BEFORE the stored span's first daily row (the
      pre-first-BUY stretch a run legitimately holds no daily rows for)
    * a missing daily row on a trading day NO family fired on (the
      source carries no key there either — the key-grain contract)
    * families whose algo does not read history_signals (oracle reads
      analysis.oracle_signals, custom reads analysis_signals
      .custom_signals, the debt algos own their sources): their codes do
      not resolve to a signal_type and the plan logs them out; a run
      with NO resolvable family logs the no-op reason and repairs
      nothing.
    * the bars axis — that coverage IS the planner's existing verdict
      (live period vs code_bars); archive adds the EVENT axis the
      planner cannot see for an up-to-date code.

Cudf rules: whole-frame fetches (the DbSourceAdapter frame shape),
whole-frame merges with ``indicator`` — no per-group python loops;
the final ``{code: dates}`` dict is the small python boundary.
"""
from __future__ import annotations

import logging
from typing import Dict, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

__all__ = ["RunSourceCoverageCompare"]


class RunSourceCoverageCompare:
    """One run's source-vs-target key coverage compare (``--archive``).

    Conn-scoped + run-scoped: the strategy name, sec_type, families and
    resolved codes are constant for one ``run_one_sec_type`` call. The
    ``run()`` answer is ``{code: (missing dates...)}`` — empty when the
    stored coverage reproduces the source (or the families carry no
    comparable history_signals source).
    """

    def __init__(
        self,
        conn,
        *,
        strategy_name: str,
        sec_type: str,
        families: Sequence[str],
        codes: Sequence[str],
        log: Optional[logging.Logger] = None,
    ) -> None:
        self._conn = conn
        self._strategy_name = strategy_name
        self._sec_type = sec_type
        self._families = tuple(families)
        self._codes = list(codes)
        self._log = log or logger

    # -- family resolution -------------------------------------------------
    def _signal_type_codes(self) -> Tuple[Tuple[str, ...], tuple]:
        """The families' ``signal_type`` codes — only the families whose
        algo reads ``analysis_signals.history_signals`` (the
        AnalysisSignalAlgoBase subclasses carry ``SIGNAL_TYPE_CODE``);
        oracle / custom / the debt algos own other sources and are
        logged out of the plan."""
        from strategy.factors_and_algos._algo.registry import get_algo

        resolved: list = []
        skipped: list = []
        for name in self._families:
            algo = get_algo(name)
            code = int(getattr(algo, "SIGNAL_TYPE_CODE", -1))
            # ARCHIVE_SOURCE_EXCLUDED (CustomSignalAlgo): a resolvable
            # SIGNAL_TYPE_CODE whose events live in custom_signals — the
            # compare's history_signals slice holds none of them, so
            # including it would report a false "nothing to repair".
            if code >= 0 and not getattr(
                    algo, "ARCHIVE_SOURCE_EXCLUDED", False):
                resolved.append(code)
            else:
                skipped.append(name)
        return tuple(skipped), tuple(sorted(set(resolved)))

    # -- the compare -------------------------------------------------------
    async def run(self) -> Dict[str, Tuple]:
        from _common.build_commons import rec_cols
        from _common.df_utils import to_dt64, to_py_dates
        from _common.sql_views import render_sql_view
        import pandas as pd

        skipped, type_codes = self._signal_type_codes()
        if skipped:
            self._log.info(
                "    [archive] %s: no comparable history_signals source "
                "(the algo owns its source table) — not part of the plan",
                ", ".join(skipped),
            )
        if not type_codes or not self._codes:
            self._log.info(
                "    [archive] no comparable source for '%s' [%s] — "
                "nothing to compare (the planner's own verdicts stand)",
                self._strategy_name, self._sec_type,
            )
            return {}

        from _common.labels import ACTION_CODE, SEC_TYPE_CODE

        src_view = render_sql_view(
            "strategy/archive/run_source_event_keys",
            sec_type=SEC_TYPE_CODE[self._sec_type],
            signal_types=list(type_codes),
            actions=[ACTION_CODE["buy"], ACTION_CODE["sell"]],
            codes=self._codes,
        )
        tgt_view = render_sql_view(
            "strategy/archive/run_target_daily_keys",
            strategy_name=self._strategy_name,
            sec_type=self._sec_type,
            codes=self._codes,
        )
        src_rows = await self._conn.fetch(src_view.sql, *src_view.params)
        tgt_rows = await self._conn.fetch(tgt_view.sql, *tgt_view.params)

        # -- frames (the DbSourceAdapter shape: rec_cols → real ctor;
        # rec_cols is {} on empty input, so empty sides get typed
        # empty frames) -------------------------------------------------
        if src_rows:
            src_cols = rec_cols(src_rows)
            src = pd.DataFrame({
                "date": pd.Series(src_cols["date"]),
                "code": pd.Series(src_cols["code"]),
            })
            src["date"] = to_dt64(src["date"], unit="ns")
        else:
            src = pd.DataFrame({
                "date": pd.Series([], dtype="datetime64[ns]"),
                "code": pd.Series([], dtype="object"),
            })
        if tgt_rows:
            tgt_cols = rec_cols(tgt_rows)
            tgt = pd.DataFrame({
                "code": pd.Series(tgt_cols["code"]),
                "start_date": pd.Series(tgt_cols["start_date"]),
                "end_date": pd.Series(tgt_cols["end_date"]),
                "trade_date": pd.Series(tgt_cols["trade_date"]),
            })
            for col in ("start_date", "end_date", "trade_date"):
                tgt[col] = to_dt64(tgt[col], unit="ns")
        else:
            tgt = pd.DataFrame({
                "code": pd.Series([], dtype="object"),
                "start_date": pd.Series([], dtype="datetime64[ns]"),
                "end_date": pd.Series([], dtype="datetime64[ns]"),
                "trade_date": pd.Series([], dtype="datetime64[ns]"),
            })
        for col in ("start_date", "end_date", "trade_date"):
            tgt[col] = to_dt64(tgt[col], unit="ns")

        daily = tgt.dropna(subset=["trade_date"])
        keys = (daily[["code", "trade_date"]]
                .rename(columns={"trade_date": "date"})
                .drop_duplicates())

        # -- the stored span per code (daily min/max; a run with NO daily
        # rows — the degenerate-loss case — reads its identity period) --
        spans = daily.groupby("code", as_index=False).agg(
            span_min=("trade_date", "min"), span_max=("trade_date", "max"))
        zero = (tgt[tgt["trade_date"].isna()]
                [["code", "start_date", "end_date"]]
                .drop_duplicates("code")
                .rename(columns={"start_date": "span_min",
                                 "end_date": "span_max"}))
        spans = pd.concat([spans, zero], ignore_index=True)

        # -- missing = source keys inside the span with no stored row ----
        src_keys = src.drop_duplicates()
        joined = src_keys.merge(spans, on="code", how="inner")
        in_span = ((joined["date"] >= joined["span_min"])
                   & (joined["date"] <= joined["span_max"]))
        marked = (joined[in_span][["date", "code"]]
                  .merge(keys, on=["date", "code"], how="left",
                         indicator=True))
        missing = marked.loc[marked["_merge"] == "left_only",
                             ["date", "code"]].drop(columns="_merge")

        # -- db-only = stored keys with no source key: REPORT ONLY -------
        db_marked = keys.merge(src_keys, on=["date", "code"], how="left",
                               indicator=True)
        n_db_only = int((db_marked["_merge"] == "left_only").sum())

        by_code: Dict[str, Tuple] = {}
        if not missing.empty:
            frame = to_py_dates(missing, ["date"])
            for rec in frame.to_dict(orient="records"):
                by_code.setdefault(rec["code"], []).append(rec["date"])
            by_code = {
                code: tuple(sorted(dict.fromkeys(dates)))
                for code, dates in by_code.items()
            }

        n_flag = sum(len(v) for v in by_code.values())
        self._log.info(
            "    [archive] analysis_signals.history_signals vs "
            "strategy.strategy_daily (live runs of '%s' [%s], families "
            "%s): source %d event key(s), target %d daily key(s), "
            "missing %d across %d code(s), db-only %d (report-only — "
            "the non-event trading days; never deleted)",
            self._strategy_name, self._sec_type,
            "+".join(sorted(set(type_codes))) or "-",
            len(src_keys), len(keys), n_flag, len(by_code), n_db_only,
        )
        if by_code:
            sample = ", ".join(
                f"{code}×{len(dates)}" for code, dates in
                list(sorted(by_code.items()))[:8])
            self._log.info(
                "    [archive] flagged (first 8): %s%s",
                sample, " …" if len(by_code) > 8 else "")
        return by_code
