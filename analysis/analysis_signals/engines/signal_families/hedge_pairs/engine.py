"""hedge_pairs — the negative-correlation pair family (fresh
2026-10-24; SIMPLIFIED the same day, user-directed: "simple conditions
when three curves resonate and make portfolio signal trigger, the
triggered portfolio signals can set cell level signals — does not need
to source from existing short term tech signals"), the PORTFOLIO
tier's one family. The universe is ALL INDUSTRY PAIRS since 2026-11-07
(user-directed "for hedge pairs add all industries (would have
(n ** 2) / 2 pairs of n industries)") — every unordered pair of the
pool-'all' industry composites, the freshest offsets score/rho as
nullable metadata, the pinned showcase pair first; the scored-disjoint
era (opposite score > 0.5, greedy one-pair-per-industry) is retired
and the measured gate self-picks the tradable pairs on evidence. ONE
shipped sub type, ONE simple condition — the RESONANCE:

  hp_entry_trio (BUY)  all THREE curves sit in their own Wilder-RSI
      capitulation tails the same day (each vs its own per-code
      adaptive percentile bar — the mov_rsi bar convention, computed
      inline by the family's own fetch). The candidates span the
      WINDOW x TAIL grid (2026-10-25, user-directed "also add rsi10
      as trigger as well" then "ensure rsi10 be shown up"):
      HP_LEG_RSI_WINDOWS (10 first — the faster RSI(10) is the
      PRIMARY trigger wherever its candidate meets the floor, its
      pooled evidence measuring as strong as the classic's; 14 — the
      classic slower wash, the fallback) x
      HP_LEG_TAIL_PCTS (1..20% after the widenings — 25/30 measured
      out), AT-LEAST populations per window: the per-curve conditions
      are monotone within a window, so a deeper wash also satisfies a
      shallower bar, and the cell's bar is its winner's tail
      percentile with the deeper days firing inside it (deeper = more
      confidence via depth). The per-cell winner is run_cells'
      FREQUENCY-FLOOR policy (HP_MIN_EVENTS_PER_YEAR = 1.0,
      user-directed "the signals are too rare, loosen it to at least
      once per year") under the LOOSE GATE (HP_GATE_DIR_AVE_MIN /
      HP_POOLED_DIR_AVE_MIN = 0, user-directed "loosen the gate, only
      obviously bad signals should get rejected"): each pair's bar =
      the FIRST gate-passing candidate in the window-major,
      deepest-first order meeting >=1 trigger/yr over the pair's own
      horizon; a candidate is measured out ONLY when its measured
      forward mean is negative (the pooled verdict keeps t >= 1 + the
      expanding-year majority). The winner's tail + window ride
      rule_params.bar_def.tail_pct / .window. The market-wide wash is
      bought THROUGH the pair: the inverse-vol long-long construction
      is the hedge that makes the rebound's drawdown shallower than
      either leg's own — the audited max-drawdown-reduction benefit
      (history_portfolio_signal_performance). The recorded value is
      the winning window's rsi_mean (the three curves' mean RSI) vs
      the trio bar mean.

  the cell-level signals  the triggered portfolio signal SETS them
      itself: each event's member records are the family's own
      per-curve WITNESS records (the per-ROLE payload labels
      hp_rsi_witness_mkt / _leg_a / _leg_b — 2026-10-25; no rule rows
      behind them; hp_rsi_witness stays for old-history decode), one
      per curve, each at its
      OWN day (the start of the curve's deepest-alive breach run) —
      no sourcing from the standalone mov_rsi tier, no component-code
      rule rows at all. Each witness's confidence LINKS to the
      portfolio event's own basis-point record by the witness's
      RELATIVE SIGNAL STRENGTH (its own breach depth over the
      coordinated witnesses' mean depth, capped 2x — see
      trio/witnesses.py). The cell_signals linkage array stays empty
      (every member is a pair-frame facet — the documented 06 case).

  the sell mirror   all three curves at their RSI exhaustion tails —
      the blow-off — runs as the MEASURED ASYMMETRY CHECK
      (trio/mirror.py) and emits NOTHING: measured 2026-10-24 the
      mirror is structurally thin exit timing (27 cells / 33 events /
      +1.90% vs the buy side's 48 / 120 / +4.82%) — coordinated tops
      CONTINUE. The hp_exit_trio label (5829) stays registered; no
      writer emits it.

  hp_entry_spread (BUY, 5834 — 2026-10-25, user-directed "one buy one
      sell by the spread between two negative corr curves,
      disregarding the benchmark curve"; study temp_scripts/
      spread_pair_study.py): the pair's long-short SPREAD curve
      (sr = w_a*r_a - w_b*r_b compounded — the fetch's own lagged
      inverse-vol weights, leg A long / leg B short, NO market curve)
      in its own Wilder-RSI(14/10) BOTTOM tail vs its own adaptive
      percentile bar — the classic pairs CONVERGENCE trade: BUY the
      laggard leg A, SELL the leader leg B. Response axis = the
      spread value's forward blend (the long-A/short-B PnL — the
      family declares the spread in FORWARD_PRICE_COLS). The measured
      record: the RAW population is NEGATIVE (pooled -0.08..-0.17%
      across every window x tail — the 2026-10-20 ratio-z negative
      reproduces on the RSI axis), the edge lives in the per-pair
      WINNERS the self-adaptive gate picks (25/48 pairs, pooled
      +0.55% t=4.70 hit 61% 5/6 years — the rules-era cell mode
      verbatim); the winner is run_cells' FREQUENCY-FLOOR policy
      (HP_MIN_EVENTS_PER_YEAR — the trio's convention, since the
      2026-10-25 evening the PER-YEAR COVERAGE semantics: >= floor
      triggers in EVERY eligible calendar year, the horizon AVERAGE
      retired — it left 21/44 spread winners with a whole empty year)
      over the same WINDOW x TAIL AT-LEAST grid. The top-tail
      CONTINUATION (buy the leader — +0.46% t=6.15 6/6 years over its
      winners) stays the honest positive recorded for a future sub,
      NOT shipped. Each event's member records are set by the
      triggered signal
      itself: ONE member per leg at the event day — leg A the bought
      laggard (hp_spread_buy_leg 5835), leg B the sold leader
      (hp_spread_sell_leg 5836) — carrying the leg's OWN RSI vs its
      own bar on the sub's winner window (its breach-run start when
      the leg sits in its own tail), confidence linked by the leg's
      role-aligned breach depth over the two members' mean (the
      trio's relative-strength link; a leg at no tail floors at 1bp
      — the trade rides the spread's own tail, not the leg's).

  hp_exit_spread (SELL, 5837 — 2026-10-25 evening, user-directed
      "2024-04-18 can also be a good event date to pick, re-study the
      rule why failed, and fix it"; studies temp_scripts/
      diag_spread_20240418.py + spread_peryear_study.py): the TOP-TAIL
      EXIT — the same long-short SPREAD curve at its RSI EXHAUSTION
      tail (the rotation blow-off): SELL the leader leg A / BUY the
      laggard leg B, the one-sell-one-buy MIRROR of the entry (exit
      timing — never pooled-gated, the equity asymmetry). The
      diagnosis that prompted it: the bottom-only era could never
      fire the rotation blow-offs — the showcase pair's 2024-04-16..19
      dividend-over-tech exhaustion (srsi10 75..82 past its own top
      t5/t2 bars, the spread peaking exactly 2024-04-18/19 then
      rolling over) was measured by the discarded mirror check and
      thrown away, while the same days' DILUTE bottom washes (t15/
      t20 depth only) sat below the deep avg-floor winners of the
      washed pairs. The measured record under the per-year floor
      policy: 44 winners / 850 events, pooled +0.20% t=3.41 hit 56%
      6/6 measurable years (the raw-grid negative stands as the
      honest background — relative strength persists; the edge lives
      in the per-pair winners, the entry's evidence structure
      verbatim). The members mirror the entry's roles: leg A the
      SOLD leader (hp_spread_sell_leg), leg B the BOUGHT laggard
      (hp_spread_buy_leg), each read at its own role-side tail.

  hp_debt_wash (BUY, 5838 — the DEBT mode, 2026-11-29; the SECOND pair
      universe riding the same run: each broad-market FLAGSHIP index x a
      ChinaBond YIELD leg, config HP_DEBT_YIELD_LEGS — a separate run
      would wipe the industry pairs' portfolio rows). The rule is the
      pair's TWO legs (the same-day two-leg refactor, user-directed
      "refactor the rule that there should be two legs") under two
      regime conditions since the 2026-11-30 YIELD-LEVEL refactor
      (user-directed "2026-10-16 should have no signal … if approach to
      all year low, should consider sell … on low yield consider sell,
      high yield consider buy, totally refactor portfolio rules
      disregarding the current set up"): the index in its own RSI
      capitulation tail AND the yield leg RALLYING (its yield at or
      below z σ under its trailing 20-row mean — the rungs 2 / 1.5 / 1
      σ, NONE the loosest at-least rung) AND the LEVEL VETO — the yield
      MORE than 10 → 5 bp above its trailing-year LOW (approaching the
      all-year low is the bond at its all-year HIGH, the SELL stance:
      never a hedge to buy) AND the SEE-SAW ON — the rolling 120-row
      corr of the index's return with the yield's change > 0 (the two
      legs actually hedge). No market curve. The index is bought with
      the yield leg as the hedge; the response axis is the index leg's
      own forward blend (debt/wash.py — the 2026-10-16 anatomy, the
      study and the measured sell side live there).

  hp_debt_yield_high (BUY, 5840 — the DEBT mode's "high yield → buy",
      2026-11-30): the yield leg turns back BELOW its trailing-year band
      high after >= 5 rows above it — the bond at its all-year LOW price
      turning up. BUY the bond leg (the index rides as the pair's other
      leg); the response axis is the bond leg's own forward blend
      (debt/yield_high.py — why the turn and not the break).

  hp_debt_blowoff (SELL, 5842 — the DEBT mode's blow-off MIRROR,
      2026-12-02, user-directed "try both direction that for now only
      anchor debt curve sell only, also add buy as well, also do
      opposite for index curve"): the wash mirrored — the index in its
      own RSI blow-off TOP tail within the ANCHOR WINDOW of a
      yield-SPIKE signal class (a SELLOFF rung, its yield at or above
      +zσ over its trailing 20-row mean, or the recently-LOW level-RSI
      entry; NONE the loosest at-least rung), under the MIRRORED LEVEL
      VETO (the yield MORE than 10 → 5 bp BELOW its trailing-year HIGH
      — the yield pressing its year high is the turn rule's territory)
      and the SAME SEE-SAW ON. SELL the index leg; the bond leg's
      stance by the SAME recent-high determination — BOUGHT at the
      selloff events (the axiom's cheap-bond side). The response axis
      is the index leg's own forward blend (debt/blowoff.py — the
      mirror's anatomy + the bond side's honest digest).

The orchestrating rows (signal_type 7 at the 'A~B' pair codes, pooled
both axes) carry the portfolio fragments run_family peels into the
portfolio tables: _portfolio_rule_params (the construction),
_portfolio_performance (the benefit audit + gate digest + dd lens),
_portfolio_event_members (the witness records).

THE CONDITION HARD HOOK (2026-10-26, user-directed "rule condition
text is concat from cell signal names and actions"): the stored
condition texts are BUILT FROM the actual emitted rows, never the
config grids — the sub's trigger sentence from the row's own winner
bar_def, each witness record's condition from its mapped registered
cells' own (window, tail) vocabulary (fragments.py builders) — so the
text cannot drift from the cell signals the rule maps (the drift it
fixes: the old grid-recited text claimed RSI(10/14) x tails 1..20
while the mapped signals showed rsi6 and no 15/20%).

The PORTFOLIO SUB SPLIT (2026-10-25, user-directed "add
portfolio_sub_type in portfolio_signal_rules, then migrate trio wash
and spread to as portfolio_sub_type"): each orchestrating sub maps to
ONE portfolio rule — hp_entry_trio -> trio_wash, the spread subs ->
spread (config HP_PORTFOLIO_SUB_TYPES) — and the pair carries SEPARATE
portfolio_signal_rules rows per rule, each with its OWN ids array,
per-sub coordination spec and audit. The REGISTERED mov_rsi cells
(the is_in_portfolio TRUE tier — real signal_rules rows, a SEPARATE
row from any standalone twin because is_in_portfolio is a PK member
there) never sit IN the portfolio signals: each portfolio rule MAPS
them through its signal_rule_ids only (user-directed "rsi signals
themselves should not sit in portfolio signals — by portfolio
signal_rule_ids to map them"): the shared MARKET cells ride every
pair's trio_wash row only (the spread disregards the benchmark curve),
a LEG cell rides its own pair's trio_wash AND spread rows (the legs
witness both rules).

LAYOUT: this module is the family ENTRY only (the registry class + the
fetch/wipe/run orchestration). The sub behaviour is IMPLEMENTED AS
MIXINS MERGED INTO this class — trio/ (hp_entry_trio + the mirror
check + the event witnesses, composed as TrioSub), spread/
(hp_entry_spread / hp_exit_spread + the leg members, SpreadSub),
standalone/ (the registered mov_rsi cells, StandaloneSub) and
fragments.py (the portfolio-fragment writer, PortfolioFragmentsMixin)
— over the shared _commons/ (constants, bar_def builders, pair grids
+ dd lenses, benefit/gate audit, member-record helpers). Every run
step is a method of HedgePairTrioEntry; _commons stays leaf-level
free helpers.

THE CHUNKED RUN (2026-11-07, the all-industries scale): the ~5.5k-pair
frame cannot materialize whole on the GPU (~9M rows x the gauge
columns), so run() walks the universe in HP_PAIR_CHUNK chunks — each
chunk one self-contained mini-run of the proven per-pair machinery
(build_pair_chunk -> the forward blends -> trio / spread entry /
spread exit -> the chunk's fragment collection). Every engine step is
per-pair or per-(pair, date) — eligible years, tail picks, cell
measurement, benefit, lenses, member records — so the chunk partition
changes nothing per pair. The ONE cross-pair coupling is the POOLED
EVIDENCE TIER: it judges each chunk's own (sub_type, action)
population (hundreds of pairs -> thousands of measurable triggers per
pool — statistically the full-universe verdict; the hedge bars are
the loose family-scoped ones). The registered standalone cells run
once over the whole comp frame after the chunk loop; the portfolio
fragment stamping (conditions + params, which read the registered
rows' vocabulary) runs last.

THE DEBT-ONLY RUN (2026-11-30, user-directed "add the debt only force
mode"): ``--debt-only`` carries the DEBT mode's pairs ALONE — a debt
rule change no longer walks the ~12 industry chunks (~30 min) for a
mode that takes ~3 (``debt_only`` on the entry: no industry chunk, no
trio / spread). The component frame is still the WHOLE family's (every
leg + the market + the flagships): the registered standalone cells'
POOLED evidence tier judges that population, exactly as the full run
does — judged on the 4 debt-mode curves alone the marginal cells flip
against the nightly (measured 2026-11-30: rsi10_10pct/buy at 000001
and 000688) — and only the debt mode's component codes' cells are
emitted (_standalone_codes). Every wipe / freshness test / portfolio
rewrite is code-scoped to the debt pair codes (run.py's run_family).
The ONE cross-universe coupling left is the shared MARKET cells:
沪深300 is the broad market AND a debt flagship, so the run
re-registers its standalone cells under fresh surrogate ids while the
industry rows it leaves in place reference the OLD ones — run.py
snapshots them by cell identity before the wipe and remaps the
references after the write (the end state equals the full run's).
"""
from __future__ import annotations

import logging

import pandas as pd

from _common.labels import SIGNAL_TYPE_CODE

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.rule_base import RuleEntry
from analysis.analysis_signals.fetch.inputs._hedge_pairs import (
    build_pair_chunk,
    fetch_hedge_pair_components,
    resolve_hedge_pair_universe,
)
from analysis.analysis_signals.fetch.inputs._hedge_pairs_debt import (
    DebtPairInputs,
)

from analysis.analysis_signals.engines.signal_families.hedge_pairs._commons.constants import (
    HP_TYPE,
)
from analysis.analysis_signals.engines.signal_families.hedge_pairs.debt import (
    DebtSub,
)
from analysis.analysis_signals.engines.signal_families.hedge_pairs.fragments import (
    PortfolioFragmentsMixin,
)
from analysis.analysis_signals.engines.signal_families.hedge_pairs.spread import (
    SpreadSub,
)
from analysis.analysis_signals.engines.signal_families.hedge_pairs.standalone import (
    StandaloneSub,
)
from analysis.analysis_signals.engines.signal_families.hedge_pairs.trio import (
    TrioSub,
)

logger = logging.getLogger(__name__)


class HedgePairTrioEntry(TrioSub, SpreadSub, DebtSub, StandaloneSub,
                         PortfolioFragmentsMixin, RuleEntry):
    """The pair-native trio entry — the family's ONE registry entry:
    it owns the fetch, the single wipe scope and the whole shipped
    vocabulary (the orchestrating trio cells at the 'A~B' codes). The
    portfolio signal's member records are set by the event itself
    (per-curve witnesses), never sourced from another family's tier.
    The blow-off mirror runs as the measured asymmetry check and
    emits nothing (rows discarded — see trio/mirror.py)."""

    FAMILY = "hedge_pairs"
    PACKAGE = "hedge_pairs"
    # SIX shipped sub types: the trio co-wash (the market-wide wash
    # bought through the pair) + the SPREAD convergence entry (2026-10-25,
    # user-directed one-buy-one-sell on the two curves' spread, no
    # benchmark) + the SPREAD top-tail EXIT (the same day, user-directed
    # "2024-04-18 can also be a good event date to pick" — the showcase
    # pair's mid-April-2024 blow-off top, previously only the discarded
    # mirror check) + the DEBT-mode wash (2026-11-29: a broad-market
    # index in its RSI capitulation tail while its ChinaBond yield leg
    # rallies — the pair's two legs, no market curve; the index bought
    # with the yield leg as the hedge; since 2026-11-30 under the
    # yield-LEVEL veto and the SEE-SAW) + the DEBT-mode HIGH-yield turn
    # (2026-11-30: BUY the bond as the yield turns back below its
    # trailing-year band high) + the DEBT-mode blow-off MIRROR
    # (2026-12-02, user-directed "try both direction that for now only
    # anchor debt curve sell only, also add buy as well, also do
    # opposite for index curve": SELL the index at its RSI blow-off top
    # tail under the yield-SPIKE anchor, the bond BOUGHT by the same
    # recent-high determination).
    # The trio blow-off mirror stays the measured asymmetry check
    # (never shipped — coordinated tops continue).
    SUB_TYPES = ("hp_entry_trio", "hp_entry_spread", "hp_exit_spread",
                 "hp_debt_wash", "hp_debt_yield_high", "hp_debt_blowoff")
    REGIME_FREE = True
    USES_TREND_SPLIT = False
    WRITES_TREND_DAYS = False        # composite pair codes are not
                                     # securities
    OHLCV_BOOST = False
    # the TWO response axes: the pair VALUE (the trio's cells — the
    # inverse-vol long-long portfolio) and the long-short SPREAD curve
    # (the spread sub's cells — the long-A/short-B PnL); prepare_frame
    # attaches each one's forward-blend set
    FORWARD_PRICE_COLS = ("price", "spread")
    # the DEBT-ONLY run mode (2026-11-30 — the module docstring's last
    # paragraph): run_family stashes it on the entry before the fetch
    # (the --debt-only switch, hedge_pairs alone). False = the whole
    # family: the all-industry-pairs chunks + the debt pairs
    debt_only: bool = False

    def __init__(self, conn, sec_type, codes, boost: bool | None = None,
                 read_conn=None):
        super().__init__(conn, sec_type, codes, boost=boost,
                         read_conn=read_conn)
        self._pairs: list[dict] = []
        self._legs_df: pd.DataFrame | None = None
        self._comp: pd.DataFrame | None = None
        # the DEBT mode's inputs (None when the mode has no pair this
        # run — no broad-market flagship with a PE source)
        self._debt: DebtPairInputs | None = None
        # the per-chunk fragment stashes the final portfolio stamping
        # reads (the chunk frames' host grids live only inside the
        # chunk loop — the stashes keep the per-pair RESULTS)
        self._benefit_by_pair: dict[str, dict] = {}
        self._lens_by_cell: dict[tuple[str, int], dict | None] = {}

    async def fetch_frame(self) -> pd.DataFrame:
        """The COMPONENT frame (the registered standalone cells'
        population — the market + every leg). The pair universe + the
        legs' close frame are stashed for run()'s chunked builds. The
        DEBT mode's flagship closes join the component frame (their
        standalone cells register like any leg); the yield leg's price
        image stays out of it (a pseudo-code that registers nothing).
        The DEBT-ONLY mode fetches the SAME frame: the registered
        cells' POOLED evidence tier judges the whole component
        population (a 4-curve pool would flip marginal cells against
        the full run — measured 2026-11-30: rsi10_10pct/buy at 000001
        and 000688); only the industry CHUNKS are skipped (run())."""
        self._pairs = await resolve_hedge_pair_universe(self.read_conn)
        legs = sorted(
            {p["leg_a"] for p in self._pairs}
            | {p["leg_b"] for p in self._pairs},
        )
        extra_legs: pd.DataFrame | None = None
        if cfg.HP_DEBT_MODE:
            # the debt inputs' class (DebtPairInputs) is a pure fetch
            # holder — construct it with the lag-gated READ conn
            self._debt = DebtPairInputs(self.read_conn)
            if await self._debt.build():
                extra_legs = self._debt.index_legs
            else:
                self._debt = None
        self._legs_df, self._comp = await fetch_hedge_pair_components(
            self.read_conn, legs, extra_legs_df=extra_legs,
        )
        if self.debt_only:
            if self._debt is None:
                raise RuntimeError(
                    "[hedge_pairs] --debt-only: the debt mode resolved no "
                    "pair (no broad-market flagship with a PE source) — "
                    "nothing to run")
            logger.info("[hedge_pairs] DEBT-ONLY mode: the industry pairs "
                        "are fetched for their component curves only (the "
                        "registered cells' pooled tier) — no industry "
                        "chunk runs; the industry pairs' rows stay as "
                        "they are")
        return self._comp

    async def prepare_frame(self) -> pd.DataFrame:
        """The hedge family's own prepare — NO trend/regime attaches:
        every hedge cell is pooled both axes (the trend/regime columns
        are never read — cell keys are (code,) only), the pair codes
        are composite (WRITES_TREND_DAYS False — trend_days never sees
        them), and the pair chunks attach their OWN forward blends at
        build time (run()). The comp frame rides as fetched (the
        registered standalone cells measure their own attach)."""
        return await self.fetch_frame()

    def _standalone_codes(self) -> list[str]:
        """The component codes whose REGISTERED STANDALONE cells this
        run writes (the mov_rsi is_in_portfolio TRUE tier): the market
        + every leg of the pairs it runs — the whole family's
        components, or in the DEBT-ONLY mode the market + the debt
        flagships alone (the industry legs' cells are judged in the
        pooled tier, never re-registered)."""
        codes = {cfg.HP_MARKET_CODE}
        if not self.debt_only:
            codes |= ({p["leg_a"] for p in self._pairs}
                      | {p["leg_b"] for p in self._pairs})
        if self._debt is not None:
            # the DEBT mode's flagship equity legs register their
            # standalone cells too (the yield leg registers nothing)
            codes |= {p["leg_a"] for p in self._debt.pairs}
        return sorted(codes)

    def rule_wipe_scopes(self) -> list[tuple[int, list[str], bool | None]]:
        """The family's scopes: its own type at the pair codes, both
        tiers (the composite scopes own their codes outright) PLUS the
        REGISTERED STANDALONE cells' tier — the mov_rsi type at the
        component codes, is_in_portfolio TRUE only (the sourced layer's
        own tier; the standalone mov_rsi runs' FALSE tier at their own
        codes is never touched). In the DEBT-ONLY mode the pair codes
        are the debt pairs and the component codes the market + the
        debt flagships (_standalone_codes) — the industry pairs' rows
        at both types are outside every scope (left in place; the
        shared market cells' references are remapped by run_family)."""
        return [
            (HP_TYPE, self.codes, None),
            (SIGNAL_TYPE_CODE["mov_rsi"], self._standalone_codes(), True),
        ]

    def run(self, frame: pd.DataFrame) -> tuple[list[dict], list[dict]]:
        """The CHUNKED all-pairs run (see the module docstring's layout):
        per HP_PAIR_CHUNK chunk one self-contained mini-run of the
        proven per-pair machinery, then the registered standalone
        cells (the whole comp frame, once) and the final portfolio
        fragment stamping (the conditions read the registered rows'
        vocabulary — after the standalone registration). The DEBT-ONLY
        mode skips the industry chunks (no trio / spread): the debt
        chunk + the registered cells alone, the latter cut down to the
        debt mode's component codes."""
        rules: list[dict] = []
        history: list[dict] = []
        if self._legs_df is None or self._legs_df.empty or frame.empty:
            logger.warning("[hedge_pairs] no component closes — nothing "
                           "to do")
            return rules, history
        pair_info = {p["code"]: p for p in self._pairs}
        # the DEBT-ONLY mode runs no industry chunk (the ~12 x ~2 min
        # walks the mode does not need)
        n_chunks = 0 if self.debt_only else (
            (len(self._pairs) + cfg.HP_PAIR_CHUNK - 1)
            // cfg.HP_PAIR_CHUNK)
        for ci in range(n_chunks):
            chunk_pairs = self._pairs[
                ci * cfg.HP_PAIR_CHUNK:(ci + 1) * cfg.HP_PAIR_CHUNK]
            pair_frame = build_pair_chunk(self._legs_df, chunk_pairs,
                                          self._comp)
            if pair_frame.empty:
                logger.warning(f"[hedge_pairs] chunk {ci + 1}/{n_chunks}: "
                               f"empty pair frame — skipped")
                continue
            logger.info(f"[hedge_pairs] chunk {ci + 1}/{n_chunks}: "
                        f"{len(chunk_pairs)} pairs, {len(pair_frame)} "
                        f"rows")
            # the response axes' forward blends (price + spread — the
            # trio's pair value and the spread subs' long-short PnL)
            pair_frame = self._attach_forward(pair_frame)
            # the subs, in the shipped order: the trio co-wash (+ the
            # measured blow-off mirror check inside it), the spread
            # convergence entry, the spread top-tail exit; then the
            # chunk's fragment collection (grids, benefit, lenses +
            # the event member records — they read THIS chunk's frame)
            trio_rules, trio_history = self._run_trio(pair_frame)
            rules += trio_rules
            history += trio_history
            entry_rules, entry_history = self._run_spread_entry(pair_frame)
            rules += entry_rules
            history += entry_history
            exit_rules, exit_history = self._run_spread_exit(pair_frame)
            rules += exit_rules
            history += exit_history
            self._collect_chunk_fragments(pair_frame, rules, history)
        # the DEBT mode's chunk (2026-11-29): the broad-market flagship
        # index x ChinaBond yield-leg pairs (config HP_DEBT_YIELD_LEGS) —
        # hp_debt_wash (the two-leg rule: the index washed while the
        # yield leg rallies, under the yield-LEVEL veto and the SEE-SAW)
        # + hp_debt_yield_high (BUY the bond at the high-yield turn) on
        # the same per-pair machinery (build + forward blends + the
        # level / trend / see-saw gauges + the rules + the fragment
        # collection); one chunk, the pair count is small
        if self._debt is not None:
            debt_rules, debt_history = self._run_debt_mode()
            rules += debt_rules
            history += debt_history
            pair_info.update({p["code"]: p for p in self._debt.pairs})
        # the registered standalone mov_rsi cells (the sourced layer) —
        # measured over the WHOLE comp frame (the pooled evidence tier
        # judges the full run's population); the DEBT-ONLY mode emits
        # the debt mode's component codes' rows only (its wipe scope)
        s_cells, s_events = self._register_standalone()
        if self.debt_only:
            keep = set(self._standalone_codes())
            s_cells = [r for r in s_cells if r["code"] in keep]
            s_events = [r for r in s_events if r["code"] in keep]
            logger.info(f"[hedge_pairs] DEBT-ONLY mode: {len(s_cells)} "
                        f"registered cells emitted at {sorted(keep)} "
                        f"({len(s_events)} events)")
        rules += s_cells
        history += s_events
        # the portfolio fragments on the orchestrating rows (the stored
        # rule conditions read the registered cells' vocabulary)
        self._stamp_portfolio_fragments(rules, history, pair_info)
        return rules, history
