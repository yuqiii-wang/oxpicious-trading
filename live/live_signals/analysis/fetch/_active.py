"""Active rule-cell fetchers of the live breach check
(live.live_signals.analysis.fetch._active).

The RULE CELLS of analysis_signals.signal_rules ARE the current
threshold set the live tier breaches (the rules-era rewire, 2026-10-15
— signal_thresholds was dropped with the 2026-10-14 redesign): every
row is current (the pipeline wipes and rewrites the family scope each
run), one row per (code, sec_type, signal_type, signal_sub_type,
trend, regime_state, action) cell, carrying its own action, bar
definition (rule_params.bar_def) and confidence scale
    (rule_params.confidence) — plus the per-code market-regime label and
the signal rules tier's own TREND classification recorded as breach
context. Plain SELECTs — the direction / decision live on the stored
rows. The starvation scale (a cell under its sample floor trades at
min(n/floor, 1) of the confidence, 2026-10-19) is RECOMPUTED here
since 2026-10-20 (the gate digest left the slimmed cell snapshot):
the LATEST performance snapshot's n_episodes against the rule's own
rule_params.gate.sample_floor constant — merged into the confidence
dict like the base.
"""
from __future__ import annotations

import datetime
import json

from asyncpg import Connection

from _common.labels import (
    ACTION_CODE,
    NO_ACTION_SUB_TYPE_CODE,
    SEC_TYPE_CODE,
    SEC_TYPE_LABEL,
    SIGNAL_TYPE_CODE,
    SIGNAL_TYPE_LABEL,
    SIGNAL_SUB_TYPE_LABEL,
)
from _common.sql_views import frag, render_sql_view

from live.live_signals.analysis.fetch._values import SIGNAL_VALUE_SOURCE
from live.live_signals.config import (
    SIGNALS_TABLE,
    SIGNAL_PERFORMANCE_TABLE,
    TREND_DAYS_TABLE,
)


class ActiveSignalStore:
    """The active rule cells + day-context probes (conn-scoped store).

    Constructed once per check connection: ``ActiveSignalStore(conn)``
    — every former conn-first module function of this file is a method
    with the same name, SQL and sequencing (``conn`` became
    ``self._conn``)."""

    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    async def fetch_regime_state(
        self, sec_type: str, code: str,
        on_date: datetime.date,
    ) -> int:
        """The code's market regime CODE ON ``on_date`` — the
        stats.market_regimes day label code (0 calm / 1 hot / 2 panic /
        3 quiet; replaces the retired fetch_is_market_hyped episode probe).
        A single (code, date) point lookup, partition-pruned by the
        code-leading PK. As-of-safe by construction: the daily labels are
        static historical rows built from shift-1 trailing inputs (every
        label is known at its own day's close), so a --date D replay sees
        exactly the D verdict. RECORD context for the breach row, never a
        gate; 0 (calm) when the day has no state row — the engine's own
        default (prepare_frame's regime join fills calm)."""
        # live/live_signals/analysis/fetch/_active/fetch_regime_state
        view = render_sql_view(
            "live/live_signals/analysis/fetch/_active/fetch_regime_state",
            sec_type=SEC_TYPE_CODE[sec_type], code=code, on_date=on_date,
        )
        row = await self._conn.fetchrow(view.sql, *view.params)
        return row["regime"] if row is not None else 0

    async def fetch_trend_state(
        self, sec_type: str, code: str,
        on_date: datetime.date,
    ) -> int | None:
        """The code's TREND code at the latest analysis.trend_days row
        at-or-before ``on_date`` — the signal rules tier's OWN
        classification (trends.attach_trend: 0 top / 1 bottom / 2 rise /
        3 fall / 5 unknown — rise/fall the RSI re-entry episodes since
        2026-10-15; trailing inputs shifted one row so the label is known
        at its own day's close). The DAY-CONTEXT MATCH input: only the
        rule cell whose (trend, regime) equals the day's context may fire.
        None when the store has no row (the analysis_signals pipeline
        never ran / the code is too young) — no cell can then match."""
        # live/live_signals/analysis/fetch/_active/fetch_trend_state
        view = render_sql_view(
            "live/live_signals/analysis/fetch/_active/fetch_trend_state",
            trend_days_table=frag(TREND_DAYS_TABLE),
            sec_type=SEC_TYPE_CODE[sec_type], code=code, on_date=on_date,
        )
        row = await self._conn.fetchrow(view.sql, *view.params)
        return None if row is None else row["trend"]

    async def fetch_active_signals(
        self, sec_type: str, code: str,
        as_of: datetime.date | None = None,
    ) -> list[dict]:
        """The code's ACTIVE RULE CELLS (the current threshold set): every
        analysis_signals.signal_rules row of the LIVE-WIRED families (the
        SIGNAL_VALUE_SOURCE keys — mov_rsi / bollinger / vwap / mfi; the
        options and ma_cross families are not live-evaluable and never
        ride this set, and the cmf / ad families have no entry in the map
        — their crosses / divergences have no level-breach expression).
        Each row carries its own action, its (trend, regime) cell key and
        its CONSTANT rule definition — the bar definition
        (rule_params.bar_def: rolling_quantile for the mov_rsi / mfi
        per-code percentile tails / fixed_sigma for bollinger's ±k /
        vwap_stretch for the stretch band) and the confidence SCALE
        (rule_params.confidence: depth_factor / depth_cap), plus the
        stretch band's k (rule_params.k — vwap_stretch's constant rides
        rule_params TOP level, not the bar_def). The confidence BASE is
        the cell's MEASURED dir_ave —
        the latest history_signal_performance snapshot at-or-before
        ``as_of`` (the 2026-10-19 split, slimmed 2026-10-20 to the cell's
        own measure block; None as_of = the latest snapshot), merged
        into the confidence dict here (the STARVATION scale RECOMPUTED
        from the same snapshot's n_episodes + the rule's
        gate.sample_floor constant — the digest left the slimmed snapshot;
        the live evaluator applies it like the history writer does). The live tier decides buy/sell
        from THESE, never from family logic. wait rows are EXCLUDED — they
        are the strategy tier's observational records (the starvation
        wait era ended 2026-10-19 — under-floor cells now trade at a
        reduced confidence), never a live
        bar; the is_in_portfolio tier rows are excluded too (the schema's
        tier flag — the hedge family's mov_rsi SOURCE layer rides it since
        the 2026-10-24 fresh trio; those cells fire only inside their
        portfolio coordination, never standalone). The NO-ACTION rule
        sub types (2026-12-13) are excluded as well — not live-wired,
        no bar to breach. The shared
        VARIANT-AXIS cells (2026-10-26: is_pe_boosted / is_ohlcv_boosted
        TRUE) left the schema 2026-11-01 (the axes unlinked from the PKs
        and the emitters) — no exclusion needed any more."""
        live_type_codes = [
            SIGNAL_TYPE_CODE[t] for t in sorted(SIGNAL_VALUE_SOURCE)
        ]
        # the NO-ACTION rule sub types (the 7000+ block, 2026-12-13
        # migration) ride the same signal_rules table as their family's
        # positive cells — a mov_rsi / bollinger registration row would
        # otherwise enter the active set and meet an evaluator that has
        # no bar for it. They are NOT live-wired (no SIGNAL_VALUE_SOURCE
        # entry — the cmf/ad precedent: the invalidation conditions
        # have no level-breach expression) — excluded explicitly here,
        # never relied on the eval-time bar-derivation skip. (The
        # fetch_active_codes view needs no such exclusion: a no-action
        # registration row exists only where a mark was emitted, and a
        # mark exists only on a fired day — the family's positive rows
        # put the code in the universe regardless.)
        no_action_sub_codes = sorted(NO_ACTION_SUB_TYPE_CODE.values())
        # NOT migrated to a sql_views template: the original binds as_of as
        # $4 while it appears FIRST in the SQL text (inside the LATERAL join)
        # — the loader numbers slots by first-use order, so the rendered text
        # could never byte-match the original.
        # the confidence base = the cell's measured dir_ave at the
        # LATEST performance snapshot at-or-before the checked date (a
        # --date replay uses the measurement known that day; the cell
        # key equijoins the snapshot's PK minus its date). The
        # STARVATION scale is RECOMPUTED here (2026-10-20, the gate
        # digest left the cell snapshot with the combined-tier move):
        # min(n_episodes / the rule's gate.sample_floor constant, 1)
        # — NULL when the rule carries no floor (no haircut).
        # The COMPOUNDING axis (2026-12-15): PLAIN cells and PLAIN
        # snapshots only — a co-fire twin (is_compounding TRUE) is an
        # evidence variant of its cell, never a second fire of the same
        # trigger; equi-joined on both sides so a twin's snapshot can
        # never be a plain cell's confidence base (or the reverse).
        rows = await self._conn.fetch(
            f"SELECT s.code, s.sec_type, s.signal_type, s.signal_sub_type, "
            f"       s.action, s.trend, s.regime_state, "
            f"       s.rule_params->'bar_def'    AS bar_def, "
            f"       s.rule_params->'confidence' AS confidence, "
            f"       s.rule_params->>'window'    AS window, "
            f"       s.rule_params->>'k'         AS k, "
            f"       perf.base_pct, perf.sample_scale "
            f"FROM {SIGNALS_TABLE} s "
            f"LEFT JOIN LATERAL ( "
            f"    SELECT p.dir_ave_pct AS base_pct, "
            f"           LEAST(p.n_episodes::float8 / NULLIF("
            f"               (s.rule_params->'gate'"
            f"                ->>'sample_floor')::float8, 0), "
            f"               1.0) AS sample_scale "
            f"    FROM {SIGNAL_PERFORMANCE_TABLE} p "
            f"    WHERE p.code = s.code AND p.sec_type = s.sec_type "
            f"      AND p.signal_type = s.signal_type "
            f"      AND p.signal_sub_type = s.signal_sub_type "
            f"      AND p.trend = s.trend "
            f"      AND p.regime_state = s.regime_state "
            f"      AND p.action = s.action "
            f"      AND NOT p.is_compounding "
            f"      AND ($4::date IS NULL OR p.date <= $4::date) "
            f"    ORDER BY p.date DESC LIMIT 1 "
            f") perf ON TRUE "
            f"WHERE s.sec_type = $1 AND s.code = $2 "
            f"  AND s.signal_type = ANY($3) "
            f"  AND s.action <> {ACTION_CODE['wait']} "
            f"  AND NOT s.is_in_portfolio "
            f"  AND NOT s.is_compounding "
            f"  AND s.signal_sub_type <> ALL($5) "
            f"ORDER BY s.signal_type, s.signal_sub_type, s.trend, "
            f"         s.regime_state, s.action",
            # the stored sec_type / signal_type columns are SMALLINT label
            # codes (the label-code contract) — the param carries the code
            # and the returned codes decode to the labels the rest of the
            # live tier speaks (SIGNAL_VALUE_SOURCE / the live row write)
            SEC_TYPE_CODE[sec_type], code, live_type_codes, as_of,
            no_action_sub_codes,
        )
        out: list[dict] = []
        for r in rows:
            rec = dict(r)
            rec["sec_type"] = SEC_TYPE_LABEL.get(rec["sec_type"], rec["sec_type"])
            rec["signal_type"] = SIGNAL_TYPE_LABEL.get(
                rec["signal_type"], rec["signal_type"],
            )
            # signal_sub_type is its SMALLINT code — decode to the label
            # here: the live tier's evaluator and row write speak the label
            # strings (live.live_signals keeps TEXT)
            rec["signal_sub_type"] = SIGNAL_SUB_TYPE_LABEL.get(
                rec["signal_sub_type"], rec["signal_sub_type"],
            )
            # asyncpg hands jsonb fragments back as JSON TEXT without a
            # codec — parse the cell's bar_def / confidence to dicts once
            # here (the evaluator indexes them)
            for key in ("bar_def", "confidence"):
                if isinstance(rec.get(key), str):
                    rec[key] = json.loads(rec[key])
            # the confidence base (the measured dir_ave, PERCENT) joins the
            # rule's scale here — rules_confidence_bp reads one confidence
            # dict; a cell without a snapshot (pre-migration residue) keeps
            # no base and the breach confidence falls to the 0 default
            base_pct = rec.pop("base_pct", None)
            if base_pct is not None:
                conf = rec["confidence"] \
                    if isinstance(rec["confidence"], dict) else {}
                rec["confidence"] = {**conf, "base_pct": base_pct}
            # the starvation haircut (min(n/floor, 1), 2026-10-19;
            # recomputed in the fetch since the 2026-10-20 slimming) — the
            # evaluator multiplies it into the breach confidence exactly
            # like the history writer's confidence_pct; None (no floor on
            # the rule / no snapshot) means no haircut
            sample_scale = rec.pop("sample_scale", None)
            if sample_scale is not None:
                conf = rec["confidence"] \
                    if isinstance(rec["confidence"], dict) else {}
                rec["confidence"] = {**conf,
                                     "sample_scale": float(sample_scale)}
            if rec["window"] is not None:
                rec["window"] = int(rec["window"])
            if rec.get("k") is not None:
                rec["k"] = float(rec["k"])
            out.append(rec)
        return out

    async def fetch_active_codes(self, sec_type: str) -> list[str]:
        """Codes with rule cells of the LIVE-WIRED families for the
        sec_type (the batch mode's universe) — wait rows excluded, the
        observational records never define the live universe, and the
        is_in_portfolio tier rows never define it either (the schema's
        tier flag)."""
        live_type_codes = [
            SIGNAL_TYPE_CODE[t] for t in sorted(SIGNAL_VALUE_SOURCE)
        ]
        # live/live_signals/analysis/fetch/_active/fetch_active_codes
        view = render_sql_view(
            "live/live_signals/analysis/fetch/_active/fetch_active_codes",
            signals_table=frag(SIGNALS_TABLE),
            wait_action_code=frag(str(ACTION_CODE["wait"])),
            sec_type=SEC_TYPE_CODE[sec_type],
            signal_type_codes=live_type_codes,
        )
        rows = await self._conn.fetch(view.sql, *view.params)
        return [r["code"] for r in rows]
