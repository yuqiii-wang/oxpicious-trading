"""The CUSTOM rules as a strategy signal family — ``custom``.

The Analysis Signals "Custom" page's rules tier
(``analysis_signals.custom_signals``: open_close_gap, the EMA6-slope
rules, …) picked up by the Singleton Strategy (2026-12-13, user-directed
"add custom signal to gate kernel (no accumulative not added to history
convolutional kernel)"):

  - IN MIXED MODE the family joins the GATE KERNEL at t like any other
    family — and ONLY there. It is a TODAY-ONLY family
    (``_kernel.data_definitions.TODAY_ONLY_FAMILIES``): never
    accumulated into the history lag kernels. A custom-rule fire is
    a day-0 trigger; its lagged copies carry no episode information.
  - IN BINARY MODE (``--algo custom``) it runs alone like any family.

THE GATE'S DIMS (2026-12-15, user-directed "add individual custom rules
signals"; PER-SIDE since 2026-12-17, user-directed "bring all custom
signals to strategy singleton to get optimized"): beside the netted
family signal, the fetch carries each POSITIVE rule's OWN fires (the
view ``strategy/kernel/custom_rule_fires`` — one row per (code, date,
rule, side); the primary key guarantees one row per (code, date, rule,
action), so the netting is a fold) and ``apply_signals`` writes each
rule's own PER-SIDE signal columns ``sig_custom_<sub>_<side>`` — the
gate's ``custom:<sub>:<side>`` dims (``_kernel.gate_dims``), sized like
the family: the rule's recorded confidence ranked against the RULE's
own earlier fires of the same side on the same code (the signal
normalization's own-history percentile rank, per dim's series), flat
±``EVENT_CONFIDENCE`` when the stage is off. A rule that fired both
sides on a day nets to NO signal (the family's tie rule) — both of its
side dims read 0 there. The netted per-rule dim ``custom:<sub>`` this
replaced is retired: a stored gate map key is ignored with a one-time
warning (``_kernel.config``).

The pickup contract is the analysis-source base's
(:class:`strategy.factors_and_algos._algo.analysis_source.
AnalysisSignalAlgoBase`) — signals are PICKED UP, never recomputed; a
replayed event is a FLAT full-size replay (±``EVENT_CONFIDENCE``). This
subclass owns only what the custom tier's shape needs:

  - its events live in ``custom_signals``, not ``history_signals`` — the
    fetch reads the view ``strategy/kernel/custom_fires``: the POSITIVE
    fires counted per (code, date) on each side. The NEGATIVE-confidence
    rows (the NO-ACTION rules — NO BUY / NO SELL) are advice AGAINST an
    action, never replayable trades, and stay out of the fires pickup
    (the ``confidence >= 0`` guard, as the history_signals pickup);
  - SINCE 2026-12-16 (user-directed "integrate no action to singleton
    strategy in Model config ... set up rules to ensure high confidence
    evidence shall then ship to singleton") the ADMITTED no-action marks
    ride a SECOND view, ``strategy/kernel/custom_no_action_marks``: a
    mark ships only when its rule row on THAT security carries measured
    harm (gate passed + >= 10 marked days + the declined action's blend
    <= -0.25% — the admission contract lives whole in that view). The
    ``no_action`` params block ({"enabled": true, "rules": {...}}
    default — the per-rule admission WEIGHTS trainable since 2026-12-17,
    Stage A binary coordinates; a rule absent from ``rules`` is ON)
    applies them at apply time: the enabled rules' marks pool into the
    day-side admission, and the admitted side's fire counts zero and
    the same-side rule dims cancel BEFORE the net folds — the old comb
    ``NoActionOffset`` semantic (strictly family-local same-side, the
    marked fired events themselves cancel), re-based onto the kernels
    era. A day both sides marked nets to no signal; the fetch stays
    config-free (marks attach as raw flags, ``apply_signals`` decides);
  - a day may carry BOTH sides (a legal buy + sell pair — the two sides'
    qualifying stretches are different windows), so a day's signal is
    the NET of its fire counts: more buys → BUY, more sells → SELL, a
    tie → no signal. The evidence columns name the net side's
    representative rule (its lowest sub type code — the base pickup's
    convention).

cudf note: the netting is whole-frame ``where``-chains on the fetched
counts; the fetch itself is the base's (shared bars + one rendered
view, merged client-side). The rule fires' long rows pivot into the
per-rule columns by the same where-chain fold (one merge, no pivot op).
"""
from __future__ import annotations

import logging
from typing import Optional

import numpy as np
import pandas as pd

from _common.df_utils import host_array, safe_columns
from _common.labels import ACTION_CODE, SEC_TYPE_CODE, SIGNAL_TYPE_CODE
from _common.sql_views import render_sql_view
from strategy.factors_and_algos._algo.analysis_source import (
    AnalysisSignalAlgoBase,
)
from strategy.factors_and_algos._algo.fetch_base import rows_to_df
from strategy.factors_and_algos._kernel.gate_dims import (
    ADMITTED_RULE_SUB_TYPES,
    CUSTOM_RULE_SUB_TYPES,
    DIM_SIDES,
    parse_no_action_rules,
)
from strategy.factors_and_algos._kernel.normalize import (
        expanding_weak_rank,
    )

logger = logging.getLogger(__name__)

_FIRES_VIEW = "strategy/kernel/custom_fires"
_RULE_FIRES_VIEW = "strategy/kernel/custom_rule_fires"
_MARKS_VIEW = "strategy/kernel/custom_no_action_marks"

#: The per-(code, date) fire COUNTS the fetch carries beside the base's
#: ``hist_*`` evidence columns (``n_buy`` / ``n_sell``).
COUNT_COLUMNS: tuple = ("n_buy", "n_sell")

#: The numeric columns the fires view returns: the two counts + each
#: side's evidence for its representative rule.
_VIEW_NUMERIC: tuple = (
    "n_buy", "n_sell",
    "buy_sub_type", "buy_signal", "buy_reference", "buy_confidence",
    "sell_sub_type", "sell_signal", "sell_reference", "sell_confidence",
)

#: The base's evidence columns, each fed from the net side's
#: ``<side>_<field>`` column of the view.
_EVIDENCE_FIELDS: tuple = ("sub_type", "signal", "reference", "confidence")

#: The numeric columns the rule fires view returns (the long rows).
_RULE_VIEW_NUMERIC: tuple = (
    "signal_sub_type", "action", "confidence", "signal", "signal_reference",
)

#: The numeric columns the ADMITTED no-action marks view returns — per
#: admitted rule, the two 0/1 day-side flags (float64 through
#: ``rows_to_df``). The LONG form (one row per (code, date, rule),
#: 2026-12-17 — the per-rule admission marks the trainer's ADMISSION
#: sweeps): a rule's marks count toward the pooled day-side admission
#: only while its flag in ``params.no_action.rules`` is on (absent =
#: on), and the suppression stays family-local (the recorded 2026-12-16
#: semantic — an admitted day-side zeroes the family's own same-side
#: fires; all-on is bit-identical to the pooled view it replaced).
def _mark_cols(sub: int) -> tuple:
    return (f"na_{sub}_buy", f"na_{sub}_sell")


_MARKS_NUMERIC: tuple = tuple(
    col for sub in ADMITTED_RULE_SUB_TYPES for col in _mark_cols(sub))

#: The per-rule columns the fetch writes on the frame, per positive rule
#: — the rule's net side (+1 buy / −1 sell / NaN no fire or a same-day
#: tie) and that side's evidence. ``apply_signals`` turns them into the
#: gate's ``sig_custom_<sub_type>`` dim columns.
def _rule_cols(sub: int) -> tuple:
    return (
        f"rule_{sub}_action", f"rule_{sub}_confidence",
        f"rule_{sub}_signal", f"rule_{sub}_reference",
    )


RULE_COLUMNS: tuple = tuple(
    col for sub in CUSTOM_RULE_SUB_TYPES for col in _rule_cols(sub))


class CustomSignalAlgo(AnalysisSignalAlgoBase):
    """The ``custom`` signal family — the custom rules' fires, netted
    per day. Fetch + netting only; ``apply_signals`` and the event-field
    formatting are the base's."""

    SIGNAL_TYPE_CODE: int = SIGNAL_TYPE_CODE["custom"]
    ALGO_NAME: str = "custom"

    #: The params keys ``apply_signals`` reads — the mixed collector's
    #: overrides filter passes only these off the resolved portfolio
    #: params, so the ``no_action`` block reaches the suppression only
    #: through this declaration.
    ALGO_PARAM_KEYS: tuple = ("no_action",)

    #: The ``--archive`` source-coverage compares skip this algo: its
    #: events live in ``analysis_signals.custom_signals`` (the fetch
    #: below overrides the base's history_signals leg), not in the
    #: history_signals slice the compares read — so despite a resolvable
    #: SIGNAL_TYPE_CODE it has no comparable history_signals source.
    ARCHIVE_SOURCE_EXCLUDED: bool = True

    #: The gate dim signal columns ``apply_signals`` writes — one
    #: PER-SIDE column per positive rule since 2026-12-17 (user-directed
    #: "bring all custom signals to strategy singleton to get optimized"
    #: — the netted per-rule column it replaced let one weight cover
    #: both sides; the per-side columns carry the rule's sized
    #: confidence positive on its buy fires, negative on its sells, and
    #: 0 on a same-day tie, so the gate's ``custom:<sub>:<side>`` dims
    #: weigh a rule's sides independently). The collector merges them
    #: beside ``sig_custom``.
    SIGNAL_DIM_OUTPUTS: tuple = tuple(
        f"sig_custom_{sub}_{side}"
        for sub in CUSTOM_RULE_SUB_TYPES
        for side in DIM_SIDES
    )

    #: The default row's shape: WHERE the signals come from + the
    #: no-action consumption state (ON — the admitted marks suppress
    #: the marked side's own fires; the admission contract lives in the
    #: marks view, the per-rule ``rules`` WEIGHTS default 1 by absence).
    #: 2026-12-16, user-directed integration; the weights since 2026-12-17.
    DEFAULT_PARAMS: dict = {
        "signal_source": "analysis_signals.custom_signals",
        "no_action": {"enabled": True},
    }

    # ------------------------------------------------------------------
    # Fetch — OHLC + the custom tier's netted fires
    # ------------------------------------------------------------------
    async def fetch_signal_data(
        self, conn, sec_type: str, codes: list,
        bars: Optional[pd.DataFrame] = None,
    ) -> pd.DataFrame:
        """OHLC LEFT JOINed with the custom tier's positive fires.

        ``bars`` (the collector's mixed-mode dedupe): an already-fetched
        (sec_type, code, date, OHLC) frame for the SAME scope — the
        fires then run on their own and LEFT-merge onto it. Standalone
        (binary mode) the bars come from the base fetch: its
        ``history_signals`` leg is empty for this family (the custom
        events live in ``custom_signals``), so it returns exactly the
        OHLC series.
        """
        if not codes:
            return pd.DataFrame()
        if bars is None:
            bare = await super().fetch_signal_data(conn, sec_type, codes)
            if bare.empty:
                return bare
            bars = bare.drop(columns=list(self.REQUIRED_COLUMNS))
        return await self._fetch_events_merged(conn, sec_type, codes, bars)

    async def _fetch_events_merged(
        self, conn, sec_type: str, codes: list, bars: pd.DataFrame,
    ) -> pd.DataFrame:
        """The custom fires (per (code, date), both sides counted)
        LEFT-merged onto a bars frame, then netted into the base's
        ``hist_*`` evidence columns — and each positive rule's OWN
        fires folded into the per-rule columns (the gate's
        ``custom:<sub_type>`` dims). Non-fire bars carry NULL counts."""
        view = render_sql_view(
            _FIRES_VIEW,
            sec_type_code=SEC_TYPE_CODE[sec_type],
            buy_code=ACTION_CODE["buy"],
            sell_code=ACTION_CODE["sell"],
            codes=sorted(set(codes)),
        )
        rows = await conn.fetch(view.sql, *view.params)
        df = bars.copy()
        if rows:
            df = df.merge(
                rows_to_df(rows, list(_VIEW_NUMERIC)),
                on=["code", "date"], how="left",
            )
        else:
            for col in _VIEW_NUMERIC:
                df[col] = np.nan
        df = self._net(df)
        df = await self._fetch_marks(conn, sec_type, codes, df)
        return await self._fetch_rule_fires(conn, sec_type, codes, df)

    async def _fetch_marks(
        self, conn, sec_type: str, codes: list, df: pd.DataFrame,
    ) -> pd.DataFrame:
        """The ADMITTED no-action marks (the marks view — its header
        carries the whole admission contract) LEFT-merged as the raw 0/1
        day-side flags ``na_<sub>_buy`` / ``na_<sub>_sell`` — ONE PAIR
        PER ADMITTED RULE since 2026-12-17 (the view's LONG form, one
        row per (code, date, rule); the per-rule admission weights the
        trainer's ADMISSION stage sweeps ride these). Config-free: the marks
        ride the frame inert and ``apply_signals`` decides under the
        ``no_action`` params block. A day-side with no mark reads 0 (the
        merges FIRST — the flags are seeded after them, never before: a
        pre-seeded column collides in a merge and pandas suffixes it
        into ``na_6605_buy_x`` / ``na_6605_buy_y``)."""
        view = render_sql_view(
            _MARKS_VIEW,
            sec_type_code=SEC_TYPE_CODE[sec_type],
            buy_code=ACTION_CODE["buy"],
            sell_code=ACTION_CODE["sell"],
            codes=sorted(set(codes)),
        )
        rows = await conn.fetch(view.sql, *view.params)
        df = df.copy()
        if not rows:
            for col in _MARKS_NUMERIC:
                df[col] = 0.0
            return df
        long = rows_to_df(rows, ["signal_sub_type", "na_buy", "na_sell"])
        for sub in ADMITTED_RULE_SUB_TYPES:
            part = long[
                long["signal_sub_type"] == float(sub)
            ][["code", "date", "na_buy", "na_sell"]].rename(columns={
                "na_buy": f"na_{sub}_buy",
                "na_sell": f"na_{sub}_sell",
            })
            df = df.merge(part, on=["code", "date"], how="left")
        for col in _MARKS_NUMERIC:
            df[col] = df[col].fillna(0.0)
        return df

    async def _fetch_rule_fires(
        self, conn, sec_type: str, codes: list, df: pd.DataFrame,
    ) -> pd.DataFrame:
        """The positive rules' own fires (one row per (code, date, rule,
        side)) merged onto the frame and folded into the per-rule
        columns (``rule_<sub>_action`` / ``_confidence`` / ``_signal`` /
        ``_reference``): a rule that fired one side carries that side's
        action (+1 / −1) and evidence; both sides on a day nets to NO
        signal (the family's tie rule — the columns stay NULL)."""
        view = render_sql_view(
            _RULE_FIRES_VIEW,
            sec_type_code=SEC_TYPE_CODE[sec_type],
            codes=sorted(set(codes)),
        )
        rows = await conn.fetch(view.sql, *view.params)
        df = df.copy()
        for col in RULE_COLUMNS:
            df[col] = np.nan
        if not rows:
            return df
        # The long rows (one per (code, date, rule, side) by the PK)
        # pivot into the per-rule columns WITHOUT a row-multiplying
        # merge: each (rule, side) is one (code, date)-unique merge (the
        # PK guarantees the uniqueness), then a rule's two sides net by
        # the family's tie rule in where-chain folds.
        long = rows_to_df(rows, list(_RULE_VIEW_NUMERIC))
        side_frames: dict = {}
        for sub in CUSTOM_RULE_SUB_TYPES:
            for action_code, side in (
                    (ACTION_CODE["buy"], "buy"), (ACTION_CODE["sell"], "sell")):
                part = long[
                    (long["signal_sub_type"] == float(sub))
                    & (long["action"] == float(action_code))
                ][["code", "date", "confidence", "signal", "signal_reference"]]
                part = part.rename(columns={
                    "confidence": f"rule_{sub}_{side}_confidence",
                    "signal": f"rule_{sub}_{side}_signal",
                    "signal_reference": f"rule_{sub}_{side}_reference",
                })
                df = df.merge(part, on=["code", "date"], how="left")
                side_frames[(sub, side)] = True
        for sub in CUSTOM_RULE_SUB_TYPES:
            act_col, conf_col, sig_col, ref_col = _rule_cols(sub)
            b_conf = df[f"rule_{sub}_buy_confidence"]
            s_conf = df[f"rule_{sub}_sell_confidence"]
            has_buy = b_conf.notna()
            has_sell = s_conf.notna()
            buy_wins = has_buy & ~has_sell
            sell_wins = has_sell & ~has_buy
            unset = b_conf.fillna(0.0) * 0.0 + np.nan
            df[act_col] = unset.mask(buy_wins, 1.0).mask(sell_wins, -1.0)
            df[conf_col] = (
                b_conf.where(buy_wins).fillna(s_conf.where(sell_wins)))
            df[sig_col] = (
                df[f"rule_{sub}_buy_signal"].where(buy_wins)
                .fillna(df[f"rule_{sub}_sell_signal"].where(sell_wins))
            )
            df[ref_col] = (
                df[f"rule_{sub}_buy_reference"].where(buy_wins)
                .fillna(df[f"rule_{sub}_sell_reference"].where(sell_wins))
            )
        side_cols = [
            f"rule_{sub}_{side}_{field}"
            for sub in CUSTOM_RULE_SUB_TYPES
            for side in ("buy", "sell")
            for field in ("confidence", "signal", "reference")
        ]
        return df.drop(columns=side_cols)

    # ------------------------------------------------------------------
    # The rule dims' own-history sizing
    # ------------------------------------------------------------------
    def annotate_rule_dims(self, df: pd.DataFrame, normalizer) -> int:
        """Size each RULE dim's events by its recorded confidence's
        own-history percentile rank — the family stage's rule applied
        per rule series (a ``custom:<sub_type>`` dim is its own signal
        type). Per rule and side, over each code's fired rows in date
        order: the rank of the confidence within the rule's own earlier
        fires of that side, mapped onto the normalizer's band; written
        to ``rule_<sub>_norm_conf`` (NaN on non-fired rows) when the
        stage is on. Returns the events sized.

        cudf layout: ONE host boundary — the rule columns unwrap once
        via ``host_array`` and the blocked expanding rank is the
        normalizer's own helper."""
        if df.empty or not getattr(normalizer, "enabled", False):
            return 0
        columns = safe_columns(df)
        needed = [c for sub in CUSTOM_RULE_SUB_TYPES
                  for c in (f"rule_{sub}_action", f"rule_{sub}_confidence")]
        if any(col not in columns for col in needed):
            return 0
        codes = host_array(df["code"])
        dates_us: np.ndarray | None = None
        if "date" in safe_columns(df):
            dates_us = host_array(df["date"]).astype("int64")
        n = codes.shape[0]
        sized = 0
        for sub in CUSTOM_RULE_SUB_TYPES:
            action = host_array(df[f"rule_{sub}_action"]).astype(
                np.float64, copy=False)
            confidence = host_array(df[f"rule_{sub}_confidence"]).astype(
                np.float64, copy=False)
            fired = ~np.isnan(action) & ~np.isnan(confidence)
            magnitude = np.full(n, np.nan, dtype=np.float64)
            rows = np.flatnonzero(fired)
            if rows.size:
                row_codes = codes[rows]
                new_code = np.empty(rows.size, dtype=bool)
                new_code[0] = True
                new_code[1:] = row_codes[1:] != row_codes[:-1]
                starts = np.flatnonzero(new_code)
                ends = np.append(starts[1:], rows.size)
                for first, last in zip(starts.tolist(), ends.tolist()):
                    block = rows[first:last]
                    for side_rows in (
                        block[action[block] > 0.0],
                        block[action[block] < 0.0],
                    ):
                        if side_rows.size:
                            magnitude[side_rows] = normalizer.magnitude_of(
                                expanding_weak_rank(
                                    confidence[side_rows],
                                    dates_us[side_rows]
                                    if dates_us is not None else None))
                            sized += int(side_rows.size)
            df[f"rule_{sub}_norm_conf"] = magnitude
        return sized

    # ------------------------------------------------------------------
    # The no-action suppression (the admitted marks' contract)
    # ------------------------------------------------------------------
    def _suppress(self, df: pd.DataFrame, params: dict) -> pd.DataFrame:
        """The ADMITTED no-action marks applied — WEIGHTED since
        2026-12-17 (user-directed "the no action also has weight"): a
        rule's weight (``params.no_action.rules``, the signal-weight
        vocabulary; a stored boolean True/False maps 1.0/0.0; absent =
        1.0) scales how hard its marked day-sides suppress the family's
        OWN same-side signal — the pooled day-side weight W = the
        strongest enabled marking rule's weight there, the fires scale
        by ``1 - min(W, 1)`` (W >= 1 the full drop — exactly the
        pre-weight block the 2026-12-16 integration shipped: the fire
        counts zero, the same-side rule dims read 0 — and a W in (0, 1)
        a partial damp that can tie a marginal day to no signal). All
        this BEFORE the net folds and the gate dims build (the old comb
        ``NoActionOffset`` semantic, strictly family-local same-side).
        Gated on ``params.no_action.enabled`` (default ON); the fetch
        attached the raw per-rule ``na_<sub>_<side>`` marks config-free.
        The scaled day-side factors ride ``na_scale_buy`` /
        ``na_scale_sell`` for ``apply_signals``' dim columns; the
        fetch-time net is RE-FOLDED from the scaled counts (it predates
        the marks).

        cudf layout: NaN-seeded / where-chain folds on the frame's own
        columns — never a host-built Series."""
        block = (params or {}).get("no_action", {})
        enabled = bool(block.get("enabled", True))
        if not enabled or df.empty:
            return df
        columns = safe_columns(df)
        if any(col not in columns for col in _MARKS_NUMERIC):
            return df
        weights = parse_no_action_rules(block.get("rules"))
        w_buy = None
        w_sell = None
        on_subs: list = []
        for sub in ADMITTED_RULE_SUB_TYPES:
            weight = weights[str(sub)]
            if weight <= 0.0:
                continue
            on_subs.append(sub)
            b_col, s_col = _mark_cols(sub)
            rule_buy = (df[b_col].fillna(0.0) > 0.5).astype(np.float64) * weight
            rule_sell = (df[s_col].fillna(0.0) > 0.5).astype(np.float64) * weight
            w_buy = rule_buy if w_buy is None else np.maximum(w_buy, rule_buy)
            w_sell = rule_sell if w_sell is None else np.maximum(w_sell, rule_sell)
        if w_buy is None or w_sell is None:
            return df
        if not bool((w_buy > 0.0).any()) and not bool((w_sell > 0.0).any()):
            return df
        scale_buy = 1.0 - w_buy.clip(0.0, 1.0)
        scale_sell = 1.0 - w_sell.clip(0.0, 1.0)
        n_buy = df["n_buy"]
        n_sell = df["n_sell"]
        # the digest counts FIRED events fully cancelled (a marked day
        # the family did not fire that side cancels nothing) + the
        # partially damped ones
        buy_cancelled = int(((w_buy >= 1.0) & (n_buy > 0)).sum())
        sell_cancelled = int(((w_sell >= 1.0) & (n_sell > 0)).sum())
        buy_damped = int(((w_buy > 0.0) & (w_buy < 1.0) & (n_buy > 0)).sum())
        sell_damped = int(((w_sell > 0.0) & (w_sell < 1.0) & (n_sell > 0)).sum())
        marked_days = int(((w_buy > 0.0) | (w_sell > 0.0)).sum())
        df["n_buy"] = n_buy * scale_buy
        df["n_sell"] = n_sell * scale_sell
        for field in _EVIDENCE_FIELDS:
            df[f"buy_{field}"] = df[f"buy_{field}"].where(scale_buy > 0.0)
            df[f"sell_{field}"] = df[f"sell_{field}"].where(scale_sell > 0.0)
        # the per-rule dims scale through the day-side factors
        # (apply_signals multiplies each side column by them; a full
        # drop reads 0 there, exactly the pre-weight block's drop)
        df["na_scale_buy"] = scale_buy
        df["na_scale_sell"] = scale_sell
        # re-fold the net from the scaled counts (0/0 = a tie = no
        # signal — a both-sides-fully-marked day nets to nothing; a
        # partially damped side can tie a marginal day to no signal)
        df = self._net(df)
        logger.info(
            "[no-action] suppression (custom marked fired events "
            "scaled): buy %d + %d damped, sell %d + %d damped — "
            "admitted marked days %d of %d (admission rule weights on: %s)",
            buy_cancelled, buy_damped, sell_cancelled, sell_damped,
            marked_days, len(df),
            ",".join(f"{s}:{weights[str(s)]:g}" for s in on_subs) or "none")
        return df

    # ------------------------------------------------------------------
    # Apply — the family's netted signal + the rules' own dims
    # ------------------------------------------------------------------
    def apply_signals(self, df: pd.DataFrame, params: dict) -> pd.DataFrame:
        """The base's netted replay, then each positive rule's own
        PER-SIDE signal columns ``sig_custom_<sub>_<side>`` — the gate's
        ``custom:<sub>:<side>`` dims (``_kernel.gate_dims``): the rule's
        sized confidence positive on its BUY fire days and negated on
        its SELL fire days (the size its normalization gave the rule —
        the rule's own own-history rank per side; the flat
        ``EVENT_CONFIDENCE`` replay when the stage is off or the fetch
        predates the sizing). A day the rule did not fire, or tied both
        sides (the family's tie rule), reads 0 on BOTH of the rule's
        dims. The ADMITTED no-action marks cancel their day-side first
        (the ``no_action`` block — ``_suppress``)."""
        df = self._suppress(df, params)
        df = super().apply_signals(df, params)
        if df.empty:
            for col in SIGNAL_DIM_OUTPUTS:
                df[col] = 0.0
            return df
        conf = float(self.EVENT_CONFIDENCE)
        columns = safe_columns(df)
        scale_buy = (
            df["na_scale_buy"] if "na_scale_buy" in columns else None)
        scale_sell = (
            df["na_scale_sell"] if "na_scale_sell" in columns else None)
        for sub in CUSTOM_RULE_SUB_TYPES:
            act_col = f"rule_{sub}_action"
            norm_col = f"rule_{sub}_norm_conf"
            buy_col, sell_col = (
                f"sig_custom_{sub}_{side}" for side in DIM_SIDES)
            if act_col not in columns:
                df[buy_col] = 0.0
                df[sell_col] = 0.0
                continue
            action = df[act_col]
            if norm_col in columns:
                magnitude = df[norm_col].fillna(conf)
                signed = action * magnitude
            else:
                signed = action * conf
            buy_sig = signed.where(action == 1.0, 0.0).fillna(0.0)
            sell_sig = (
                (-signed).where(action == -1.0, 0.0).fillna(0.0)
            )
            # the weighted no-action suppression's day-side factors
            # (``_suppress``; absent = 1 — no marks on the frame)
            if scale_buy is not None:
                buy_sig = buy_sig * scale_buy
            if scale_sell is not None:
                sell_sig = sell_sig * scale_sell
            df[buy_col] = buy_sig
            df[sell_col] = sell_sig
        return df

    # ------------------------------------------------------------------
    # The per-day net
    # ------------------------------------------------------------------
    @staticmethod
    def _net(df: pd.DataFrame) -> pd.DataFrame:
        """Fold the day's two fire counts into the base's evidence
        columns: the side with more fires is the day's action and its
        representative rule (lowest sub type code) the evidence; a tie
        or no fire leaves every ``hist_*`` column NULL (no signal — the
        base apply maps NULL to 0).

        cudf layout: NaN-seeded columns from the frame's own counts
        (never a host-built Series) and ``where`` / ``fillna`` chains.
        """
        n_buy = df["n_buy"]
        n_sell = df["n_sell"]
        buy_wins = n_buy > n_sell
        sell_wins = n_sell > n_buy
        unset = n_buy.fillna(0.0) * 0.0 + np.nan

        df["hist_action"] = (
            unset.mask(buy_wins, float(ACTION_CODE["buy"]))
                .mask(sell_wins, float(ACTION_CODE["sell"]))
        )
        for field in _EVIDENCE_FIELDS:
            df[f"hist_{field}"] = (
                df[f"buy_{field}"].where(buy_wins)
                .fillna(df[f"sell_{field}"].where(sell_wins))
            )
        return df

    # ------------------------------------------------------------------
    # Reason — the custom tier's own voice
    # ------------------------------------------------------------------
    def build_signal_reason(self, row, side: str, params: dict,
                            confidence: float) -> str:
        """Phrase the picked-up custom fire: the net side's
        representative rule, the day's fire counts, its gap vs the rule
        bar and the tier confidence."""
        sub, value, reference, conf_bp = self.event_reason_parts(row)
        return (f"custom {side}: custom rule {sub} fired "
                f"({self._count(row, 'n_buy')} buy / "
                f"{self._count(row, 'n_sell')} sell on the day) — "
                f"gap={value}σ vs bar={reference}, tier confidence="
                f"{conf_bp}bp -> {confidence:.1f}/100")

    @staticmethod
    def _count(row, col: str) -> str:
        """A fire count as a word (NaN-safe)."""
        try:
            n = int(row.get(col))
        except (TypeError, ValueError):
            return "NA"
        return str(n)


ALGO = CustomSignalAlgo()

__all__ = [
    "COUNT_COLUMNS",
    "RULE_COLUMNS",
    "SIGNAL_DIM_OUTPUTS",
    "CustomSignalAlgo",
    "ALGO",
]
