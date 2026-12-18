"""_common.code_scope — the RUN-SCOPE contract every security pipeline
shares (analysis.* / strategy.* entry points that walk a sec_type's codes).

A pipeline's code scope is ALWAYS a passed argument — never a constant in
the pipeline module, its SQL views, the UI, or an orchestration file
(user-directed 2026-11-29: the 10 indices are for test only; development
runs include all indices; the scope is passed in as a param / arg, not
hardcoded to UI, py or sql):

  no --codes / --codes all   the sec_type's FULL universe — every code
                             with a close row in its base stats table,
                             resolved at RUN TIME (the nightly / dev
                             scope; what the UI's run buttons submit)
  --codes test               the named TEST scope — TEST_INDEX_CODES
                             below (the 10 study indices): test runs
                             only, never orchestrated
  --codes watch              the user-curated WATCH LIST — the sec_type's
                             rows of strategy.watch_list, resolved at RUN
                             TIME (the daily forecast's scope, 2026-12-16:
                             daily = watch list, the full universe runs
                             Saturday in the strategy_weekend tier)
  --codes A B ...            an explicit list (a one-off study, a UI
                             per-security run)

This module is the ONE home of the named test scope; nothing else carries
the list. Pipelines declare the arg through :meth:`CodeScope.add_arg`,
parse the argv value through :meth:`CodeScope.parse` (a comma string and
a nargs='+' list both parse) and resolve it against the connection with
:meth:`CodeScope.resolve`.
"""
from __future__ import annotations

import argparse
from typing import Literal, Sequence

from pydantic import BaseModel, ConfigDict

from _common.labels import (
    BOND_TENOR_CODE,
    BOND_TENOR_MEAN_CODES,
    SEC_TYPE_CODE,
)
from _common.sql_views import frag, render_sql_view

__all__ = [
    "ALL_CODES",
    "TEST_CODES",
    "IMPORTANT_CODES",
    "WATCH_CODES",
    "IMPORTANT_MAX_RANK",
    "TEST_INDEX_CODES",
    "SEC_TYPE_BASE_STATS_TABLE",
    "DEBT_TREASURY_CURVE",
    "DEBT_TREASURY_TENOR_TOKENS",
    "DEBT_CREDIT_TENOR_CODES",
    "CodeScope",
]

# the sentinel words --codes accepts in place of explicit codes
ALL_CODES = "all"
TEST_CODES = "test"
IMPORTANT_CODES = "important"
WATCH_CODES = "watch"

# Curated top importance ranks (0 = mega-heavyweights, 1 = heavyweights +
# 000300/000688 index constituents in stats.sec_importance_ranks).
IMPORTANT_MAX_RANK = 1

# The named TEST scope — the 10 study indices. TEST RUNS ONLY: a quick
# verification pass over a small, long-history set. Never a nightly /
# orchestration scope and never a filter inside a pipeline, a view or the
# UI (those take the scope as an argument).
TEST_INDEX_CODES: tuple[str, ...] = (
    "000001", "931743", "931160", "931071", "000015", "930708",
    "931994", "931594", "000683", "000991",
)

# the base OHLCV table per sec_type — the 'all' universe's source (the
# same tables strategy._common.constants.SEC_TYPE_BASIC_STATS_TABLE maps)
SEC_TYPE_BASE_STATS_TABLE: dict[str, str] = {
    "index": "stats.index_basic_stats",
    "etf": "stats.etf_basic_stats",
    "stock": "stats.stock_basic_stats",
}

# Standard ChinaBond yield-curve universe for sec_type='debt' (matches
# analysis.oracle_signals' DEBT_* vocabulary so signals and oracle align 1:1).
DEBT_TREASURY_CURVE = "cgb"
DEBT_TREASURY_TENOR_TOKENS: tuple[str, ...] = (
    "1y", "5y", "10y", "30y", "all", "short", "long",
)
DEBT_CREDIT_TENOR_CODES: tuple[int, ...] = (
    BOND_TENOR_CODE["1y"], BOND_TENOR_CODE["3y"],
    BOND_TENOR_CODE["5y"], BOND_TENOR_CODE["10y"],
    *BOND_TENOR_MEAN_CODES,
)

# universe reads (database/sql_views/_common/code_scope/)
_UNIVERSE_VIEW = "_common/code_scope/sec_type_universe"
_IMPORTANT_VIEW = "_common/code_scope/sec_type_important"
_WATCH_VIEW = "_common/code_scope/watch_list"
_DEBT_UNIVERSE_VIEW = "_common/code_scope/debt_universe"


class CodeScope(BaseModel):
    """One run's code scope — the parsed ``--codes`` value.

    ``kind`` is the closed vocabulary ``all`` (the sec_type's universe) /
    ``test`` (the named test scope) / ``important`` (curated rank 0-1 codes
    in stats.sec_importance_ranks) / ``watch`` (the user-curated
    strategy.watch_list rows) / ``codes`` (the explicit ``codes``).
    """
    model_config = ConfigDict(frozen=True)

    kind: Literal["all", "test", "important", "watch", "codes"] = "all"
    codes: tuple[str, ...] = ()

    # -- parsing ----------------------------------------------------------

    @classmethod
    def parse(cls, raw: str | Sequence[str] | None) -> "CodeScope":
        """Parse a ``--codes`` argv value: ``None`` / empty → all; the
        single sentinel ``all`` / ``test`` / ``important`` / ``watch``;
        else the explicit codes (commas and whitespace separate — the
        comma-string and the nargs='+' CLI shapes both land here). A
        sentinel mixed with codes is an error."""
        if raw is None:
            tokens: list[str] = []
        elif isinstance(raw, str):
            tokens = [t for t in raw.replace(",", " ").split()]
        else:
            tokens = [str(t).strip() for t in raw]
        tokens = [t for t in tokens if t]
        if not tokens:
            return cls()
        sentinels = [
            t for t in tokens
            if t in (ALL_CODES, TEST_CODES, IMPORTANT_CODES, WATCH_CODES)
        ]
        if sentinels:
            if len(tokens) != 1:
                raise ValueError(
                    f"--codes {sentinels[0]!r} takes no other codes "
                    f"(got {tokens})"
                )
            return cls(kind=sentinels[0])
        return cls(kind="codes", codes=tuple(dict.fromkeys(tokens)))

    @staticmethod
    def add_arg(parser: argparse.ArgumentParser) -> None:
        """Declare ``--codes`` on an entry point's parser (nargs='+',
        default None = all)."""
        parser.add_argument(
            "--codes", nargs="+", default=None, metavar="CODE",
            help="Run scope: 'all' (default) = every code of the "
                 "--sec-type with data — the nightly / dev scope; "
                 "'important' = curated importance_rank <= 1 codes from "
                 "stats.sec_importance_ranks (e.g. important stocks); "
                 "'watch' = the user-curated watch list "
                 "(strategy.watch_list rows of the --sec-type); "
                 "'test' = the named test scope (the 10 study indices — "
                 "test runs only, index); or explicit codes.",
        )

    # -- reading ----------------------------------------------------------

    @property
    def is_all(self) -> bool:
        return self.kind == "all"

    @property
    def is_test(self) -> bool:
        return self.kind == "test"

    @property
    def is_important(self) -> bool:
        return self.kind == "important"

    @property
    def is_watch(self) -> bool:
        return self.kind == "watch"

    @property
    def is_narrowed(self) -> bool:
        """True unless the scope is the sec_type's full universe."""
        return self.kind != "all"

    def describe(self) -> str:
        """The scope's log / header label."""
        if self.kind == "all":
            return "all codes of the sec_type"
        if self.kind == "test":
            return f"test scope ({len(TEST_INDEX_CODES)} indices)"
        if self.kind == "important":
            return f"important scope (importance_rank <= {IMPORTANT_MAX_RANK})"
        if self.kind == "watch":
            return "watch-list scope (strategy.watch_list)"
        return f"{len(self.codes)} explicit code(s)"

    async def resolve(self, conn, sec_type: str) -> list[str]:
        """The scope's codes for ``sec_type`` (sorted): ``all`` resolves
        the universe at run time — every code with a close row in the
        sec_type's base stats table (or standard curve×tenor series for
        ``debt``); ``important`` resolves curated rank <= 1 codes in
        stats.sec_importance_ranks with close rows; ``watch`` resolves the
        user-curated strategy.watch_list rows of the sec_type; ``test`` is
        the named test scope (index only); ``codes`` is the explicit list
        as given."""
        if self.kind == "test":
            if sec_type != "index":
                raise ValueError(
                    f"--codes {TEST_CODES!r} is the INDEX test scope — "
                    f"not defined for sec_type {sec_type!r}"
                )
            return sorted(TEST_INDEX_CODES)
        if self.kind == "codes":
            return sorted(self.codes)
        if self.kind == "watch":
            view = render_sql_view(_WATCH_VIEW, sec_type=sec_type)
            rows = await conn.fetch(view.sql, *view.params)
            return sorted(r["code"] for r in rows)
        if self.kind == "important":
            base_table = SEC_TYPE_BASE_STATS_TABLE.get(sec_type)
            if base_table is None:
                raise ValueError(
                    f"--codes {IMPORTANT_CODES!r} is not defined for "
                    f"sec_type {sec_type!r}"
                )
            view = render_sql_view(
                _IMPORTANT_VIEW,
                base_table=frag(base_table),
                sec_type_code=SEC_TYPE_CODE[sec_type],
                max_rank=IMPORTANT_MAX_RANK,
            )
            rows = await conn.fetch(view.sql, *view.params)
            return sorted(r["code"] for r in rows)
        if sec_type == "debt":
            view = render_sql_view(
                _DEBT_UNIVERSE_VIEW,
                treasury_curve=DEBT_TREASURY_CURVE,
                tenor_tokens=list(DEBT_TREASURY_TENOR_TOKENS),
                tenor_codes=list(DEBT_CREDIT_TENOR_CODES),
            )
            rows = await conn.fetch(view.sql, *view.params)
            return sorted(r["code"] for r in rows)
        base_table = SEC_TYPE_BASE_STATS_TABLE.get(sec_type)
        if base_table is None:
            raise ValueError(
                f"no base stats table for sec_type {sec_type!r}"
            )
        view = render_sql_view(_UNIVERSE_VIEW, base_table=frag(base_table))
        rows = await conn.fetch(view.sql, *view.params)
        return sorted(r["code"] for r in rows)
