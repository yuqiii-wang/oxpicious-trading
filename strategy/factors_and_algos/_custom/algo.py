"""The CUSTOM rules as a strategy signal family — ``custom``.

The Analysis Signals "Custom" page's rules tier
(``analysis_signals.custom_signals``: open_close_gap, the EMA6-slope
rules, …) picked up by the Singleton Strategy (2026-12-13, user-directed
"add custom signal to gate kernel (no accumulative not added to history
convolutional kernel)"):

  - IN MIXED MODE the family joins the GATE KERNEL at t like any other
    family — and ONLY there. It is a TODAY-ONLY family
    (``_kernel.data_definitions.TODAY_ONLY_FAMILIES``): never
    accumulated into the five history lag kernels. A custom-rule fire is
    a day-0 trigger; its lagged copies carry no episode information.
  - IN BINARY MODE (``--algo custom``) it runs alone like any family.

The pickup contract is the analysis-source base's
(:class:`strategy.factors_and_algos._algo.analysis_source.
AnalysisSignalAlgoBase`) — signals are PICKED UP, never recomputed; a
replayed event is a FLAT full-size replay (±``EVENT_CONFIDENCE``). This
subclass owns only what the custom tier's shape needs:

  - its events live in ``custom_signals``, not ``history_signals`` — the
    fetch reads the view ``strategy/kernel/custom_fires``: the POSITIVE
    fires counted per (code, date) on each side. The NEGATIVE-confidence
    rows (the NO-ACTION rules — NO BUY / NO SELL) are advice AGAINST an
    action, never replayable trades, and stay out (the ``confidence >=
    0`` guard, as the history_signals pickup);
  - a day may carry BOTH sides (a legal buy + sell pair — the two sides'
    qualifying stretches are different windows), so a day's signal is
    the NET of its fire counts: more buys → BUY, more sells → SELL, a
    tie → no signal. The evidence columns name the net side's
    representative rule (its lowest sub type code — the base pickup's
    convention).

cudf note: the netting is whole-frame ``where``-chains on the fetched
counts; the fetch itself is the base's (shared bars + one rendered
view, merged client-side).
"""
from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from _common.labels import ACTION_CODE, SEC_TYPE_CODE, SIGNAL_TYPE_CODE
from _common.sql_views import render_sql_view
from strategy.factors_and_algos._algo.analysis_source import (
    AnalysisSignalAlgoBase,
)
from strategy.factors_and_algos._algo.fetch_base import rows_to_df

_FIRES_VIEW = "strategy/kernel/custom_fires"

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


class CustomSignalAlgo(AnalysisSignalAlgoBase):
    """The ``custom`` signal family — the custom rules' fires, netted
    per day. Fetch + netting only; ``apply_signals`` and the event-field
    formatting are the base's."""

    SIGNAL_TYPE_CODE: int = SIGNAL_TYPE_CODE["custom"]
    ALGO_NAME: str = "custom"

    #: Documentation-only constant (the DB algo_configs default row
    #: shows WHERE the signals come from). Never read by code.
    DEFAULT_PARAMS: dict = {
        "signal_source": "analysis_signals.custom_signals",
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
        ``hist_*`` evidence columns. Non-fire bars carry NULL counts."""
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
        return self._net(df)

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

__all__ = ["COUNT_COLUMNS", "CustomSignalAlgo", "ALGO"]
