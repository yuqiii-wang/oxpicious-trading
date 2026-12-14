"""The NO-ACTION tier's rule base (analysis.
analysis_signals.engines.no_action — 2026-11-18, user-directed:
"for no action and rejection for negative confidence, ensure they
sit in a diff independent module, every signal type computed as
independent from its regular positive confidence computation").

The SECOND negative-confidence layer beside engines/reject.py
(cell-level measured means): this one is DAY-level — per-family
trigger-time INVALIDATION conditions (the quiet-market rules, the
participation rules) plus the cross-family FATIGUE filter (retired
behind its config gate). Every rule marks FIRED POSITIVE days only
(overlay semantics — a mark never exists without its positive twin,
and positive rows are never suppressed, rewritten, or discounted).
Since the 2026-12-13 migration (user-directed "migrate them out to
as independent sub signal type rules ... follow the same set up
logic as a proper rule ... but it is for no action with negative
confidence score") the marks are STANDARD history_signals rows under
each rule's OWN signal_sub_type (the 7000+ label block,
NO_ACTION_SUB_TYPE_CODE) — emitted through the family's rule entry
(sibling module entry.py) beside the positive cells, never a
separate table: the strategy/live seams that filter confidence >= 0
exclude them by the sign, the exact convention the reject tier
pioneered.

INDEPENDENCE CONTRACT — the module builds its own masks from the
prepared frame's raw columns (price / trend / gaps / pe / macd_hist)
with the shared _common.df_utils + analysis.trends LIBRARY helpers;
it never imports a family engine, CellGate, run_cells, or any
positive-path verdict/confidence code. Shared libraries are allowed;
positive-path logic is not.

LAYOUT (cudf-dtypes): conditions are whole-frame grouped ops on the
GPU (grouped_rolling_agg / grouped_rolling_quantile / grouped_shift,
elementwise where-chains, fillna-before-compare). ONE sanctioned
host boundary: the rebound PE percentile (a per-code gather/index
algorithm over prior-only values — host_array in, host ndarray
back into the frame) and the driver's positional day-flag stamping;
both documented in their docstrings.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import ClassVar

import numpy as np
import pandas as pd

from _common.df_utils import host_array
from _common.labels import (
    ACTION_CODE,
    NO_ACTION_SUB_TYPE_CODE,
    SIGNAL_SUB_TYPE_CODE,
)

from analysis.analysis_signals import config as cfg


class NoActionCtx:
    """The driver's per-run lookup context handed to every rule:

      pos_index   (code, date_epoch_us) -> frame row position — the
                  fired-row -> frame-row join (the frame is unique
                  per (code, date); built host-side once)
      fired_days  action code -> set of (code, date_epoch_us) — the
                  DISTINCT FIRED DAYS per action (the fatigue
                  filter's counting basis; distinct dates, so a
                  crisis day firing several sub types counts once)
      fired_codes action code -> date_epoch_us -> the DISTINCT CODES
                  that fired that action that day — the market's
                  participation in a trigger (the LoneTrigger rules'
                  counting basis; ``fired_code_count`` reads it)
      n_codes     the DISTINCT CODES among the run's fired rows — the
                  run's universe; the participation rules never mark
                  below NO_ACTION_LONE_MIN_UNIVERSE (a narrow code
                  scope would read every trigger as lone)
    """

    def __init__(self, frame: pd.DataFrame) -> None:
        codes = host_array(frame["code"])
        dates_us = host_array(frame["date"]).astype("int64")
        self.pos_index: dict[tuple[str, int], int] = {
            (str(codes[i]), int(dates_us[i])): i
            for i in range(len(codes))
        }
        self.fired_days: dict[int, set[tuple[str, int]]] = {a: set()
                                                            for a in
                                                            (0, 1)}
        self.fired_codes: dict[int, dict[int, set[str]]] = {a: {}
                                                            for a in
                                                            (0, 1)}
        self.n_codes: int = 0

    def add_fired(self, code: str, day, action: int) -> None:
        """Register one fired row's (code, day, action) in the day and
        participation indexes."""
        key = fired_day_key(code, day)
        self.fired_days[action].add(key)
        self.fired_codes[action].setdefault(key[1], set()).add(key[0])

    def fired_code_count(self, code: str, day, action: int) -> int:
        """How many DISTINCT codes fired ``action`` on ``day`` (the
        row's own code included) — 0 when the day is unknown."""
        codes = self.fired_codes.get(action, {}).get(
            fired_day_key(code, day)[1])
        return len(codes) if codes else 0


def fired_day_key(code: str, day) -> tuple[str, int]:
    """The (code, date_epoch_us) key of a fired row's python date."""
    return code, int(np.datetime64(day, "us").astype("int64"))


def fired_row_key(row: dict) -> tuple:
    """The identity of ONE fired row — (code, sub type, action,
    date_epoch_us); several rows share a fired DAY (other sub types,
    the other action), so the audit digest keys its marked rows by
    this, never by the day alone."""
    return (row["code"], row["signal_sub_type"], row["action"],
            fired_day_key(row["code"], row["date"])[1])


class NoActionRule(ABC):
    """One invalidation condition. Subclasses declare their scope
    (family / declined actions / sub types) and implement ``attach``
    (add the rule's CONTEXT_COLS to the frame — whole-frame grouped
    ops, in place) and ``matches`` (mark this fired row given its
    frame-row context values). The driver materializes the marked
    rows — rules never touch the write path."""

    REASON: ClassVar[str]
    #: the family label this rule scopes to (None = cross-family)
    FAMILY: ClassVar[str | None] = None
    #: the declined action LABELS ("buy"/"sell")
    ACTIONS: ClassVar[tuple[str, ...]] = ()
    #: the declined sub type LABELS (None = every sub type)
    SUB_TYPES: ClassVar[tuple[str, ...] | None] = None
    #: the frame columns ``attach`` adds (the driver extracts them
    #: host-side and hands their values to ``matches``)
    CONTEXT_COLS: ClassVar[tuple[str, ...]] = ()

    def action_codes(self) -> tuple[int, ...]:
        return tuple(ACTION_CODE[a] for a in self.ACTIONS)

    def sub_type_codes(self) -> tuple[int, ...] | None:
        if self.SUB_TYPES is None:
            return None
        return tuple(SIGNAL_SUB_TYPE_CODE[s] for s in self.SUB_TYPES)

    @abstractmethod
    def attach(self, frame: pd.DataFrame, ctx: NoActionCtx) -> None:
        """Add self.CONTEXT_COLS to ``frame`` in place (never remove
        or reorder rows; every column the rule adds starts with
        ``_na_`` and is dropped by the driver after evaluation)."""

    def matches(self, row: dict, ctxv: dict) -> bool:
        """The per-fired-row verdict: ``row`` is a positive fired
        history row (dict), ``ctxv`` maps this rule's CONTEXT_COLS to
        the fired day's frame-row values. The base implementation
        scopes on action/sub type and delegates the condition to
        ``condition``."""
        if row["action"] not in self.action_codes():
            return False
        subs = self.sub_type_codes()
        if subs is not None and row["signal_sub_type"] not in subs:
            return False
        return self.condition(row, ctxv)

    def condition(self, row: dict, ctxv: dict) -> bool:
        """The condition leg — override when the verdict needs the
        row (e.g. a per-sub-type context column); the default reads
        the rule's single boolean CONTEXT_COLS[0]."""
        return bool(ctxv.get(self.CONTEXT_COLS[0], False))

    def confidence_bp(self) -> int:
        """The rule's recorded negative confidence (bp) — a small
        DELIBERATE magnitude: the marker is the product, the
        magnitude a severity hint (config NO_ACTION_CONF_BP)."""
        return int(cfg.NO_ACTION_CONF_BP[self.REASON])

    def params(self) -> dict:
        """The rule_params fragment stamped on every emitted row:
        the reason vocabulary + the condition constants (the
        constant-rule convention — the UI renders them verbatim)."""
        return {"reason": self.REASON,
                "family": self.FAMILY,
                "actions": list(self.ACTIONS),
                "sub_types": list(self.SUB_TYPES or []),
                "condition": self.condition_params()}

    def condition_params(self) -> dict:
        return {}


def materialize(row: dict, rule: NoActionRule) -> dict:
    """One history_signals row under the RULE'S OWN sub type (the
    7000+ block — the 2026-12-13 migration: the mark is an independent
    sub signal type rule, no longer an overlay row riding the twin's
    identity): the fired twin's identity + values restated (the
    OVERLAY semantics — a mark never suppresses its twin, both rows
    stay visible), the declined action, and the rule's fixed NEGATIVE
    confidence (config NO_ACTION_CONF_BP — the marker is the product,
    the magnitude a severity hint)."""
    return {
        "code": row["code"], "sec_type": row["sec_type"],
        "signal_type": row["signal_type"],
        "signal_sub_type": NO_ACTION_SUB_TYPE_CODE[rule.REASON],
        "date": row["date"], "time": row["time"],
        "is_in_portfolio": False,
        "action": row["action"],
        "signal": row["signal"],
        "signal_reference": row["signal_reference"],
        "confidence": rule.confidence_bp(),
        "is_day_close_trigger": row.get("is_day_close_trigger", True),
        "regime_state": row.get("regime_state"),
        "is_typical": row.get("is_typical"),
    }


def positive_fired_rows(history_rows: list[dict]) -> list[dict]:
    """The OVERLAY BASIS: the run's POSITIVE trading rows only —
    confidence >= 0 (the reject tier's negative rows are advice,
    not actions), real buy/sell actions (never the wait twin), the
    standalone tier (never the portfolio-sourced events)."""
    return [r for r in history_rows
            if r.get("confidence", 0) >= 0
            and r.get("action") in (ACTION_CODE["buy"],
                                    ACTION_CODE["sell"])
            and not r.get("is_in_portfolio", False)]


__all__ = ["NoActionCtx", "NoActionRule", "fired_day_key", "fired_row_key",
           "materialize", "positive_fired_rows"]
