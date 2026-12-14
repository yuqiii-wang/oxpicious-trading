"""The ORACLE mode's signal algo (2026-11-19, user-directed "set up a
mode oracle for optimization ... base on only oracle signals").

MODULE ISOLATION (the defining property of this package):

  - The oracle mode lives HERE and only here — its own package under
    ``factors_and_algos``, its own signal source table
    (``analysis.oracle_signals`` — the hindsight local-min/max pivot
    tier built by ``analysis.oracle_signals``), its own apply mapping
    (the oracle's own forward-trend grade as base confidence). It
    does NOT subclass :class:`AnalysisSignalAlgoBase` (that
    contract's source is ``analysis_signals.history_signals``), does
    NOT import the comb stack, and carries NO reject / no-action
    mirrors (the oracle tier has no such tiers). The ONLY
    edits outside this package are the registry entry
    (``_algo/registry.py`` — the designed extension seam: "adding an
    algo only requires changes in this file") and the UI mode toggle.
  - OPTIMIZATION: none. The dedicated oracle optimizer is DEMISED
    (2026-11-21, user-directed) and the kernel trainer
    (``_kernel.train``, 2026-12-12) REJECTS oracle — it trains the
    convolution kernels of a mixed signal-family portfolio (at
    least two families), and oracle is never blended (the run/train
    parsers reject mixed selections carrying oracle). The replay runs
    on the algo's ``DEFAULT_PARAMS``; a hand-authored ``algo_configs``
    row may still set the confidence-scaling knobs — the declared
    ``TUNABLE_SPACE`` documents them, nothing searches them.

HINDSIGHT DISCLOSURE (kept honest in every reason string):

  The oracle's pivots are PERFECT-FORESIGHT labels — a pivot is only
  knowable ``window_days`` (5) bars after it forms, and its grade
  (the forward trend — 20 traded rows since the 2026-11-20 user
  directive "let future look only be 20d not 60d") + the swing
  target (the next opposite
  pivot) are knowable even later. The oracle MODE therefore replays
  an upper-bound reference strategy, not a tradable one; it exists to
  train/measure what the ideal local-extreme timing is worth.

THE ORACLE'S OWN FAVORABLE-MOVE GRADE (grammar v5, 2026-11-19 —
user-directed "should look future 60d if there are big rise/drop
trend, should tune down action confidence even take no action" +
"should consider before and after local min/max rises and falls";
the replay consumes the STORED grade since the same day's "new oracle
confidence column" decision):

  The analysis tier grades every placed pivot by its favorable
  excursion on EITHER side — a buy by the biggest rise within the
  next 20 traded rows OR the biggest drop within the 20 rows before
  it, a sell by the biggest drop after / biggest rise before (the
  max favorable excursion on both sides; all windows 20, both
  directions — the 2026-11-21 unification) — each leg graded 0..100 on
  its own LINEAR ramp from the 2% no-action floor to the 10% full
  bar and combined as the WEIGHTED SUM 0.3 * pre-action leg +
  0.7 * forward leg (user-directed "let rises/drops before action
  date with confidence weighted 30%, while future rises/drops
  weighted 70%"; calibrated by temp_scripts/oracle_forward60_study.py
  + temp_scripts/oracle_backward_leg_study.py,
  docs/oracle_forward60_confidence_study_2026-11-19.md +
  docs/oracle_backward_leg_study_2026-11-19.md; a zero weighted
  grade — both legs below the floor — means the pivot emits NOTHING —
  the 2020-01 small-gap chop buys are not in the table at all, while
  the v5 run-up-validated tops 000001's 2020-11-09 / 2024-02-27 /
  2025-05-14 grade on their backward share). The replay:

      signal_confidence = ± oracle_confidence (signed by the side,
      then through the replay's CONFIDENCE SCALING — scaling.py;
      identity = the raw grade as-is)
      -> NULL grade  = an UNREALIZED frontier window whose backward
         leg also misses the floor: unknown is not small — replay at
         FULL size 100 (the flat-replay convention; a frontier row
         whose backward leg GRADES emits its 30% share — the tail
         re-grades upward as the forward realizes)
      -> the ext-based swing stays ``signal_value`` (the evidence the
         grade was scaled from; percent fraction)
      -> engine semantics: BUY qty = confidence, SELL qty_sold =
         conf/100 × the book — small falls exit partially, large
         falls fully (``exit_mode`` "full" = never scale an exit down,
         the meta-labeling convention) — one axis of the confidence
         scaling, whose four knobs (curve power / floor / null size /
         exit mode) are declared flat on ``TUNABLE_SPACE`` below
         (documentation only — no trainer searches them since
         2026-12-10; a hand-authored algo_configs row may set them)

FULL-FIDELITY REPLAY (grammar v6, 2026-11-20, user-directed "should
load exact the same signals from analysis oracle"): the replay
consumes EVERY graded pivot AT THE PIVOT'S OWN DATE — the generic
dust filter (``conf_threshold`` / tune_signals), the exec-date
delays (``buy_exec_delay`` / ``sell_exec_delay``) and the SELL
holding gate (``min_holding_period``, pinned 1) are structurally
OFF (the AlgoBase fidelity flags, honored by the FT stress pass; the
matrix trainer searches none of these axes), and the 2026-11-19
first-sell filter is REMOVED. The only
decisions still absent from the pivot stream are sells while the
book is flat (the leading sells before the code's first buy) —
untradable from flat, not a filter.

  The 2026-11-19 swing-proportional scale (the per-code smallest-
  positive-swing anchor × power law) is SUPERSEDED by the stored
  grade: both express "confidence proportional to the following
  move", but the grade measures the honest forward excursion (20
  traded rows since 2026-11-20; 60 in the v4/v5 era)
  (not just the ride to the next placed pivot) and is validated
  against the no-action floor.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import safe_columns
from _common.labels import ORACLE_ACTION_CODE, SEC_TYPE_CODE
from _common.sql_views import render_sql_view
from strategy._common.debt_series import DebtSeriesLoader
from strategy.factors_and_algos._algo.base import AlgoBase
from strategy.factors_and_algos._algo.fetch_base import (
    basic_stats_table,
    rows_to_df,
)
from strategy.factors_and_algos._oracle.scaling import ConfidenceScale

__all__ = ["OracleSignalAlgo"]


class OracleSignalAlgo(AlgoBase):
    """Pick up the hindsight oracle's pivot actions and replay them at
    the oracle's own forward-trend grade.

        Signals are PICKED UP from ``analysis.oracle_signals`` (never
        recomputed): a local min takes a BUY, a local max a SELL — each
        already validated by the oracle's favorable-move grading (v5: a
        pivot whose BOTH favorable legs miss the 2% no-action floor is
        not in the table at all). The pivot math itself has no params (it
        lives in analysis.oracle_signals); the replay's only parametric
        surface is its CONFIDENCE SCALING (scaling.py) — the four knobs
        are declared flat on ``TUNABLE_SPACE`` below. Nothing optimizes
        them: the dedicated oracle optimizer is DEMISED (2026-11-21)
        and the weight-matrix trainer rejects oracle (2026-12-10); a
        hand-authored ``algo_configs`` row may set them. The
        full-fidelity flags below keep every graded pivot reaching the
        engine at the pivot's own date — scaling changes a pivot's
        magnitude, never the signal population.
        """

    ALGO_NAME = "oracle"

    # FULL-FIDELITY REPLAY (2026-11-20, user-directed "should load exact
    # the same signals from analysis oracle"): the replay consumes every
    # graded pivot AT THE PIVOT'S OWN DATE — the generic dust filter
    # (``conf_threshold`` / tune_signals), the exec-date delays
    # (``buy_exec_delay`` / ``sell_exec_delay``) and the SELL holding
    # gate (``min_holding_period`` — pinned 1 in ``run_backtest``, so a
    # stale value like the 2026-11-20 row's 3 is overridden) are
    # structurally OFF. The matrix trainer searches none of these axes.
    DUST_FILTER = False
    TUNES_EXEC_DELAYS = False
    TUNES_MIN_HOLDING = False

    # Event columns the fetch carries (NULL on non-pivot bars). The
    # swing-target DATE stays out of the frame (the reason phrasing
    # needs only its price — a date column in rows_to_df's numeric
    # conversion renders nan).
    REQUIRED_COLUMNS: tuple = (
        "oracle_action",       # static.label_dim 'oracle_action' code
        "oracle_window_days",  # the pivot order (5)
        "oracle_ext_price",    # the swing-target close (NULL at frontier)
        "oracle_confidence",   # the v5 favorable-move grade 0..100
                               # (NULL = a backward-dust unrealized
                               # frontier window)
    )

    # No model params beyond the confidence scaling: the pivot math +
    # the grade live in analysis.oracle_signals; the scaling knobs are
    # the TUNABLE_SPACE below.
    ALGO_PARAM_KEYS: tuple = ()
    # The replay's confidence-scaling knobs (scaling.py) declared FLAT —
    # the same top-level key surface ``ConfidenceScale.from_params``
    # already honors (``exit_mode`` rode it since the 2026-11-20 group
    # retirement). DOCUMENTATION ONLY: nothing searches this space — the
    # dedicated oracle optimizer is DEMISED (2026-11-21) and the
    # weight-matrix trainer rejects oracle (2026-12-10). Bounds mirror
    # the ``ConfidenceScaleCfg`` pydantic validation, so a value a
    # hand-authored ``algo_configs`` row carries from here can never
    # fail the transform. The defaults ARE the identity (the 2026-11-20
    # standing pin).
    TUNABLE_SPACE: dict = {
        "grade_power": {"type": "float", "low": 0.25, "high": 4.0},
        "grade_floor": {"type": "float", "low": 0.0, "high": 100.0},
        "null_conf": {"type": "float", "low": 0.0, "high": 100.0},
        "exit_mode": {"type": "categorical", "choices": ["swing", "full"]},
    }
    DEFAULT_PARAMS: dict = {
        # Documentation-only constants (never read by code): the pickup
        # source and the confidence rule (the grade itself is computed
        # by the analysis tier per run — 2% floor / 10% full linear).
        "signal_source": "analysis.oracle_signals",
        "confidence_ref": (
            "the oracle's own favorable-move grade (the weighted sum "
            "0.3 * pre-action leg + 0.7 * forward leg, each leg "
            "ramped 2% no-action floor / 10% full); NULL grade = a "
            "backward-dust unrealized frontier window, replays "
            "full size"
        ),
        # The replay's confidence scaling (scaling.py) — FLAT top-level
        # keys: the four knobs are ``TUNABLE_SPACE`` entries nothing
        # searches (the dedicated optimizer is demised, the matrix
        # trainer rejects oracle); these defaults own the values unless
        # a hand-authored ``algo_configs`` row sets them. The defaults
        # ARE the identity (grade as-is, swing
        # exits). ``ConfidenceScale.from_params`` reads these keys when
        # no legacy ``conf_scale`` group is present.
        "grade_power": 1.0,
        "grade_floor": 0.0,
        "null_conf": 100.0,
        "exit_mode": "swing",
    }

    # ------------------------------------------------------------------
    # Fetch — OHLC + the oracle's pivot rows
    # ------------------------------------------------------------------
    async def fetch_signal_data(
        self, conn, sec_type: str, codes: list,
    ) -> pd.DataFrame:
        """Fetch OHLC LEFT JOINed with the oracle's pivot actions.

        Joins ``stats.<sec_type>_basic_stats`` (the full OHLC series —
        fill prices + daily rows need every bar) with
        ``analysis.oracle_signals`` (PK ``(sec_type, code, date)`` —
        one pivot row per date by construction, no DISTINCT ON
        needed). Non-pivot bars carry NULL ``oracle_*`` columns;
        :meth:`apply_signals` maps them to a zero signal.
        """
        if not codes:
            return pd.DataFrame()
        if sec_type == "debt":
            ohlc = await DebtSeriesLoader(conn).fetch_ohlc_df(codes)
            if ohlc.empty:
                return ohlc
            view = render_sql_view(
                "strategy/debt/oracle_signals",
                sec_type_code=SEC_TYPE_CODE["debt"],
                codes=sorted(codes),
            )
            o_rows = await conn.fetch(view.sql, *view.params)
            if not o_rows:
                out = ohlc.copy()
                for col in self.REQUIRED_COLUMNS:
                    out[col] = np.nan
                return out
            o_df = rows_to_df(o_rows, list(self.REQUIRED_COLUMNS))
            merged = ohlc.merge(o_df, on=["code", "date"], how="left")
            return merged.sort_values(["code", "date"]).reset_index(drop=True)
        sql = f"""
            SELECT
                $1::text AS sec_type,
                b.code, b.date,
                b.open  AS open_price,
                b.high  AS high_price,
                b.low   AS low_price,
                b.close AS close_price,
                o.action       AS oracle_action,
                o.window_days  AS oracle_window_days,
                o.ext_price    AS oracle_ext_price,
                o.confidence   AS oracle_confidence
            FROM {basic_stats_table(sec_type)} b
            LEFT JOIN analysis.oracle_signals o
              ON o.code = b.code AND o.date = b.date
             AND o.sec_type = $3::smallint
            WHERE b.code = ANY($2::text[])
            ORDER BY b.code, b.date ASC
        """
        rows = await conn.fetch(
            sql, sec_type, sorted(codes), SEC_TYPE_CODE[sec_type],
        )
        numeric_cols = [
            "open_price", "high_price", "low_price", "close_price",
            *self.REQUIRED_COLUMNS,
        ]
        return rows_to_df(rows, numeric_cols)

    # ------------------------------------------------------------------
    # Apply — pivot row -> the oracle's graded signed signal_confidence
    # ------------------------------------------------------------------
    def apply_signals(self, df: pd.DataFrame, params: dict) -> pd.DataFrame:
        """Map the picked-up pivot rows onto the engine's signal columns.

          - ``signal_confidence`` = the oracle's OWN favorable-move
            grade (v5: the WEIGHTED SUM of the pivot's two legs'
            linear-ramp grades — 0.3 x the backward-20-row move into
            it + 0.7 x the forward-20-row move after it (the
            2026-11-20 user directive "let future look only be 20d
            not 60d" + the 2026-11-21 unification "also only look
            back 20d not 60d"), each leg ramped
            2% no-action floor / 10% full; a zero weighted grade
            means the pivot is not in the table at all), signed by
            the pivot's action (buy positive, sell negative). A NULL
            grade is a backward-dust unrealized frontier window —
            unknown is not small, replay full size. Every graded
            pivot passes through UNFILTERED (grammar v6 full
            fidelity — no dust threshold, no exec delays, no
            first-sell filter; the engine's own flat-book sell skip
            is the only drop).
          - ``signal_value`` = the ext-based swing (the evidence the
            grade was scaled from; percent fraction).
        """
        if df.empty:
            df = df.copy()
            df["signal_confidence"] = pd.Series(dtype=float)
            df["signal_value"] = pd.Series(dtype=float)
            return df

        is_buy = df["oracle_action"] == ORACLE_ACTION_CODE["buy"]
        is_sell = df["oracle_action"] == ORACLE_ACTION_CODE["sell"]
        is_event = is_buy | is_sell

        ext = df["oracle_ext_price"]
        if "yield_pct" in safe_columns(df):
            # Debt oracle stores positive yields in ext_price (polarity flipped
            # via 1/y): BUY at yield high profits when yield falls to ext_price;
            # SELL at yield low avoids a yield rise to ext_price.
            yld = df["yield_pct"]
            swing = 1.0 - ext / yld
            swing = swing.where(is_buy, ext / yld - 1.0)
        else:
            close = df["close_price"]
            # side-aligned rise/fall, NaN where the swing is unknown (the
            # frontier) — stays the recorded evidence (signal_value)
            swing = ext / close - 1.0        # buy: the rise to the next max
            swing = swing.where(is_buy, 1.0 - ext / close)  # sell: the fall
        # THE ORACLE'S OWN GRADE -> replay confidence, through the
        # replay's CONFIDENCE SCALING (scaling.py — the oracle mode's
        # own parametric surface, its four knobs declared on
        # TUNABLE_SPACE; set only by a hand-authored row — nothing
        # optimizes the oracle). Identity by default: the
        # stored grade as-is,
        # NULL (an unrealized frontier window) replays full size —
        # unknown is not small. (One whole-frame transform —
        # cudf-native, no per-group loops.)
        scale = ConfidenceScale.from_params(params)
        conf = scale.apply(df["oracle_confidence"], is_buy, is_sell)
        signed = (
            conf.where(is_buy, -conf)
            .where(is_event, 0.0)
            .fillna(0.0)
        )

        df = df.copy()
        df["signal_confidence"] = signed
        df["signal_value"] = swing.fillna(0.0)
        return df

    # ------------------------------------------------------------------
    # Reason — the oracle's own phrasing (hindsight disclosed)
    # ------------------------------------------------------------------
    def build_signal_reason(
        self, row, side: str, params: dict, confidence: float,
    ) -> str:
        """Phrase the picked-up pivot (the hindsight disclosure rides
        every reason string)."""

        def _fmt(v) -> str:
            try:
                f = float(v)
            except (TypeError, ValueError):
                return "NA"
            return f"{f:.4f}" if f == f else "NA"

        def _pct(v) -> str:
            try:
                f = float(v)
            except (TypeError, ValueError):
                return "NA"
            return f"{f * 100:+.2f}%" if f == f else "NA"

        try:
            window = int(float(row.get("oracle_window_days")))
        except (TypeError, ValueError):
            window = 0
        ext_price = row.get("oracle_ext_price")
        target = (
            f"swing {_pct(row.get('signal_value'))} to target "
            f"{_fmt(ext_price)}"
            if ext_price is not None and _fmt(ext_price) != "NA"
            else "swing unknown (frontier pivot)"
        )
        scale = ConfidenceScale.from_params(params)
        scale_note = (
            f" [{scale.cfg.describe()}]"
            if not scale.cfg.is_identity else ""
        )
        return (
            f"oracle {side}: HINDSIGHT order-{window} local "
            f"{'min' if side.lower() == 'buy' else 'max'} pivot picked up "
            f"from analysis.oracle_signals — {target} "
            f"-> conf {confidence:.1f}/100 "
            f"(the oracle's favorable-move grade — 30% pre-action / "
            f"70% forward 20-row legs, 2% floor / 10% full)"
            f"{scale_note}"
        )
