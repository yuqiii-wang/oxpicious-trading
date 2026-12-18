"""Entry point for analysis.analysis_signals.trend_regimes.

Run via ``python -m analysis.analysis_signals.trend_regimes``.

The Trends & Regimes page's RULE layer (2026-12-14, user-directed "in
analysis signal add a new card metadata, which is to describe the day
signal meta ... both have existing data in DB, import them as the
underlying to display, no duplicate computation, but need to write rules
(reference valuation rules)"; the tier renamed to Trends & Regimes
2026-12-16).

Per sec_type (index / etf / stock / industry):
  1. Write the RULE layer (TrendRegimesRulesStep): the GENERAL rule rows
     of analysis_signals.trend_regimes_rules — one rule per (sec_type,
     trend_regime_type, trend_regime_sub_type), a JSON document in the
     valuation rules' shape naming the rule's UNDERLYING (the EXISTING
     store the page displays — analysis.trend_days, stats.market_regimes,
     analysis.mov_ave_spreads_detail), the day states it takes and how
     the rule is read, with NO params. A reconcile purge drops the
     general rows of combos the registry (rules.py) no longer carries.
  2. Upsert analysis.analysis_identity (name='trend_regimes').

THAT IS THE WHOLE PIPELINE: the page's data is IMPORTED, never
recomputed — this tier owns no substrate table, fetches no frame and
computes nothing (GPU-less: bootstrap_runtime(require_gpu=False)); the
API's sql views read the owning pipelines' tables directly. There is
therefore NO dated data to build incrementally: the rules step is already
a full idempotent rewrite on every run, so ``--force`` (accepted for the
pipeline contract) changes nothing — it is logged and proceeds the same
way. ``--archive`` (2026-12-16) is the same declared-and-logged no-op:
no upstream dated table exists to key-compare against.

SCOPE: no code scope applies (the rule rows are GENERAL documents, code
'*'); ``--sec-type`` narrows the run to one scope's rule rows. The page
has no ad-hoc run button — a security with no underlying rows is outside
the OWNING pipeline's scope (a stock beyond the important codes has no
trend_days rows; the signals tier, not this module, writes them)."""
from __future__ import annotations

import time

# Runtime bootstrap — pre-check → silence warnings → cudf.pandas hook →
# UTF-8 stdout. The pipeline computes nothing on the GPU, so the VRAM
# check is skipped (the live.* GPU-less entry points' convention).
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime(require_gpu=False)

from _common.data_analysis import DataAnalysis  # noqa: E402
from _common.log_setup import setup_logging  # noqa: E402

from analysis.analysis_signals.trend_regimes import config  # noqa: E402
from analysis.analysis_signals.trend_regimes.rules import (  # noqa: E402
    TrendRegimesRulesStep,
)

logger = setup_logging("trend_regimes")


class TrendRegimesAnalysis(DataAnalysis):
    """``python -m analysis.analysis_signals.trend_regimes`` — the Trends
    & Regimes page's rule documents (the only write of the tier; the
    page's underlying stores are imported, never recomputed).

    The connection is owned by the DataAnalysis amain() template
    (self.conn writes + the identity upsert)."""

    title = ("ANALYZE TREND REGIMES — the Trends & Regimes page's rule "
             "documents (INDEX + ETF + STOCK + INDUSTRY)")
    component = "trend_regimes"
    sec_types = tuple(config.SEC_TYPES)

    def add_arguments(self, parser) -> None:
        self.add_force_arg(parser)
        self.add_sec_type_arg(parser, choices=tuple(config.SEC_TYPES))
        # --archive (user-directed 2026-12-16): declared for the task
        # contract, validated centrally (DataPipeline.parse_argv);
        # cannot decide anything meaningful here (see run).
        self.add_archive_arg(parser)

    def header_fields(self) -> dict:
        return {
            "table": config.RULES_TABLE,
            "scope": (self.args.sec_type if self.args.sec_type
                      else "all sec_types"),
            "mode": ("FORCE (same rows — the rule step is a full "
                     "idempotent rewrite on every run)"
                     if self.args.force
                     else "archive (no-op — full idempotent rewrite "
                          "every run)"
                     if self.args.archive
                     else "rule documents (imported underlying — nothing "
                          "computed)"),
        }

    # -- the run -------------------------------------------------------------

    async def run(self) -> None:
        t0 = time.time()
        sec_types = self.resolve_sec_types()
        if self.args.force:
            logger.info("[trend_regimes] --force: the rule step is a full "
                        "idempotent rewrite on every run — nothing extra "
                        "to rebuild.")
        # --archive no-op reason (user-directed 2026-12-16, rule: tasks
        # where the comparison cannot decide anything): this tier owns
        # no dated substrate — its target analysis_signals.
        # trend_regimes_rules is a GENERAL rule registry (one row per
        # sec_type x trend_regime_type x trend_regime_sub_type, code '*')
        # fully rewritten idempotently on EVERY run; there is no upstream
        # dated table to key-compare against, so the archive run IS the
        # plain run.
        if self.args.archive:
            logger.info("[trend_regimes] --archive: no-op — the rule step "
                        "is already a full idempotent rewrite on every "
                        "run (no dated source table to compare).")

        logger.info("=" * 78)
        logger.info("  TREND REGIMES  sec_types=%s", ",".join(sec_types))
        logger.info("=" * 78)

        n_rules = await TrendRegimesRulesStep(self.conn).write(sec_types)
        await self.upsert_identity(
            config.ANALYSIS_NAME, config.ANALYSIS_DETAIL_NAME,
            config.ANALYSIS_DESCRIPTION)
        logger.info("[done] %d rule row(s) written across %d sec_type(s) "
                    "(%.1fs).", n_rules, len(sec_types), time.time() - t0)


if __name__ == "__main__":
    TrendRegimesAnalysis().execute()
