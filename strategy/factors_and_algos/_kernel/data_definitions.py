"""Kernel vocabulary + blend-state codes — boundary constants only.

The convolution-kernel comb's closed vocabularies, mirrored by the
trainer's search space and the UI's rendering. No pandas, no compute:
the blend that applies the kernels lives in
:mod:`strategy.factors_and_algos._kernel.pipeline`, the trainer that
searches them in :mod:`strategy.factors_and_algos._kernel.train`.
"""
from __future__ import annotations

from typing import NamedTuple, Tuple

#: The closed vocabulary of a SIGNAL's gate weight (2026-12-14,
#: user-directed "0 / 0.25 / 0.5 / 0.75 / 1 / 1.25 / 1.5 / 1.75 / 2
#: should apply on custom and short term mov signals"; it was 0 / 0.5 /
#: 1 / 2) — how hard one of the gate DIMS (the custom rules + the
#: Short-Term Movs families, the ONLY action sources) counts at t and in
#: a day's potentials. Ratios matter, not scale: the gate is a weighted
#: AVERAGE and the blend clips to ±100, so only the relative magnitudes
#: shape the signal — the intermediate steps tell a weak family from a
#: dropped one (0.25 / 0.75) and an overweight one from a doubled one
#: (1.25 / 1.5 / 1.75). Eight alternatives per gate dim coordinate for
#: the trainer's Stage A.
SIGNAL_WEIGHT_LEVELS = (
    0.0,    # the family is out of the gate
    0.25,   # a quarter
    0.5,    # half weight
    0.75,   # three quarters
    1.0,    # unit weight (the naive gate)
    1.25,   # a quarter over
    1.5,    # one and a half
    1.75,   # three quarters over
    2.0,    # double weight
)

#: The closed vocabulary of the OTHER kernel weights — a history cell's
#: buy / sell weight (one lag day × descriptor) and a continuous dim's
#: weight (both confidence SCALERS of a decision the gate already made).
#: Three alternatives per coordinate for the trainer's Stages B / C.
KERNEL_WEIGHT_LEVELS = (
    0.0,   # that input contributes nothing (a history cell out on that
           # side, a continuous dim inert)
    0.5,   # half weight
    1.0,   # unit weight (the naive kernel)
    2.0,   # double weight
)

#: The closed vocabulary of the AMPLIFICATION factor — how much an
#: agreeing history score adds on top of the gate. 0 = the history is
#: inert (the gate fires alone — the production default); 2 = the
#: history can double the gate's conviction up to the ±100 clip. The
#: fine steps (0.25 / 0.75 / 1.5) calibrate against the confidence
#: distribution: both scores are weighted AVERAGES of ±100 signals, so
#: A scales how far the agreeing history pushes the blended confidence
#: (and through qty = confidence, the BUY size). Searched ONLY by the
#: trainer's Stage C — the scaling stage (the hierarchy studies
#: the gate and the history structure first).
AMPLIFY_LEVELS = (
    0.0,
    0.25,
    0.5,
    0.75,
    1.0,
    1.5,
    2.0,
)

#: Levels compare within this tolerance (JSON round-trips of 0.5 / 1 / 2).
LEVEL_EPS: float = 1e-9

#: The history kernel's lag days — the first axis of the HISTORY
#: DESCRIPTOR TENSOR, one row per lag: t-1 .. t-10 (2026-12-15,
#: user-directed "let extend to 10d history" — it was t-1 .. t-5, the
#: 2026-12-14 day-potential matrix, user-directed "aggregate them per
#: day to as t-1, ..., t-5 a day buy/sell potential kernel matrix"; the
#: study — skill Part 33 — found the longer reach pays only together
#: with the confidence-level descriptors: lags 6..10 go live on about
#: half the codes there, and 10 days of the `total` reading alone
#: measured no out-of-sample gain).
HISTORY_LAGS: tuple = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10)

#: THE TWO SIDES of a history cell — the tensor's last axis (per lag day
#: and descriptor: how hard that day's BUY reading counts, how hard its
#: SELL reading counts). The readings are the accumulated families'
#: gate-weighted side measures on that day.
POTENTIAL_SIDES: tuple = ("buy", "sell")


class HistoryDescriptor(NamedTuple):
    """One DESCRIPTOR of a lag day — one number the history kernel reads
    off a day's fired signals on one side (0 when the side did not fire
    that day). ``index`` is the descriptor's registry position — the
    order the blend's weights pack in."""

    name: str
    reads: str
    index: int


#: THE HISTORY DESCRIPTORS (2026-12-15, user-directed "The history
#: potential design in singleton strategy is too naive, need add dim such
#: as signal count, total confidence, etc" — the study is skill Part 33):
#: what a lag day carries per side, over the accumulated families. A
#: history cell is one (lag day, descriptor, side) with its own weight.
HISTORY_DESCRIPTORS: Tuple[HistoryDescriptor, ...] = (
    HistoryDescriptor(
        "any", "the side fired that day", 0),
    HistoryDescriptor(
        "count", "signal count — the gate weight of the families that "
                 "fired, % of the gate total", 1),
    HistoryDescriptor(
        "total", "total confidence — the fired families' gate-weighted "
                 "confidence, % of the gate total (the former day "
                 "potential)", 2),
    HistoryDescriptor(
        "mean", "the fired signals' gate-weighted average confidence", 3),
    HistoryDescriptor(
        "max", "the strongest single fired signal's confidence", 4),
)

#: The descriptors' names in registry order.
HISTORY_DESCRIPTOR_NAMES: Tuple[str, ...] = tuple(
    spec.name for spec in HISTORY_DESCRIPTORS)

#: The descriptors the TRAINER SWEEPS (2026-12-15, user-directed "for
#: history potential, let only do count, total, and max, remove other
#: factors"): Stage B's cells are these × the ten lag days × the two
#: sides — 60 coordinates. ``any`` and ``mean`` are retired FROM THE
#: SEARCH, not from the registry: a stored kernel that names them (a row
#: trained before this change) reads and blends exactly as recorded until
#: it is retrained — the registry keeps their names, readings and packing
#: index, and only the search space leaves them out.
SEARCHED_HISTORY_DESCRIPTORS: Tuple[str, ...] = ("count", "total", "max")

if not set(SEARCHED_HISTORY_DESCRIPTORS) <= set(HISTORY_DESCRIPTOR_NAMES):
    raise ValueError(
        "SEARCHED_HISTORY_DESCRIPTORS names a descriptor the registry "
        "does not list: "
        f"{sorted(set(SEARCHED_HISTORY_DESCRIPTORS) - set(HISTORY_DESCRIPTOR_NAMES))}")

#: The descriptor a stored history row names when it carries none — a
#: v10 / v11 day row (the former day potential).
DEFAULT_HISTORY_DESCRIPTOR: str = "total"

#: THE CONTINUOUS KERNEL FAMILIES (2026-12-13, user-directed "add these
#: kernel: only Today, one valuation kernel ..., one risk kernel ..., one
#: position kernel"): the three kernels that process CONTINUOUS data —
#: each reads a dense daily series at TODAY only, never a lag, and turns
#: its state into a signed TILT on the gate/history decision (positive =
#: favours HOLDING: a bigger BUY, a smaller SELL) scaled by a weight.
#: Only the EVENT kernels (the gate, the history) read the signals; the
#: continuous kernels only ever SCALE a decision the gate already fired.
#: EVERY DIM IS A RULE since 2026-12-14 (user-directed "refactor
#: CONTINUOUS KERNELS to that every dim is mapped to a rule, e.g., pe as
#: a dim, pe ratio another dim"): a family is the RULE KIND, applied to
#: every dim of its series the scope publishes — each valuation curve,
#: each risk curve, the position — and every dim carries its OWN weight
#: (the registry: :mod:`strategy.factors_and_algos._kernel.sources`). All
#: default to weight 0 = inert, so an untrained kernel is bit-identical
#: to the blend without them.
CONTINUOUS_KERNELS: tuple = (
    "valuation",   # a valuation curve's own-history rank — cheap tilts
                   # towards buying (and away from selling)
    "risk",        # a risk curve's own-history rank — the curve's high
                   # end tilts away from buying (and towards selling)
    "position",    # the strategy's own rolling position — its LIGHT side
                   # only (2026-12-15): a book below the middle of its
                   # range tilts away from buying (and towards selling),
                   # a heavy one adds nothing
)

#: The frame columns of the continuous dims: the fetch carries each
#: curve's as-of own-history rank under ``kernel_rank_<dim>`` and the
#: blend writes each live dim's score under ``kernel_dim_<dim>`` (the
#: reason builder's evidence) — a dim name's dots become underscores.
RANK_COL_PREFIX: str = "kernel_rank_"
SCORE_COL_PREFIX: str = "kernel_dim_"

#: The SIGNAL NORMALIZATION stage (2026-12-14, user-directed "for
#: constituent signals, before loading, let do normalization that signal
#: need to reference itself to normalize confidence so that all signal
#: types have the same weight from the beginning with normalized
#: confidence"): the kernel comb's INPUT stage, run when a family's events
#: are FETCHED — before the strategy run's blend and before the trainer's
#: search. A picked-up event is no longer the flat full-size replay: its
#: size is its recorded bp confidence ranked against the SAME family's
#: earlier events of the SAME SIDE on the same code (own-history
#: percentile rank, causal and expanding — the house ``pct_rank``
#: anchoring), mapped onto the engine scale inside a band:
#:     conf = 100 · (floor + (1 − floor) · rank)
#: Every family's events share one distribution on that band however
#: different their bp scales are (a macd sell reads a 29bp median, a
#: custom fire 443bp — a 15x spread), so all signal types carry the same
#: weight from the beginning, and the size still follows the evidence.
NORMALIZED_CONF_COL: str = "hist_norm_conf"

#: The normalization band's floor as a fraction of full size. The gate is
#: a weighted AVERAGE over all gate families, so a LONE event reads
#: ``conf / N`` and fires only when that clears the dust threshold
#: (5.0). At 0.75 the weakest event (75) still fires alone for up to
#: ``N = 15`` — the index nightly's family count (``75 / 15 = 5.0``) —
#: so the normalization only SCALES a decision and never removes one:
#: the same principle as the gate-control invariants. A lower floor lets
#: weak lone events drop through the threshold (measured on the 10 test
#: indices: 0.5 keeps 57% of the lone events firing at N = 15, 0.0 keeps
#: 31%), and a portfolio of MORE than 15 families at 0.75 starts losing
#: its weakest lone events too.
DEFAULT_NORMALIZE_FLOOR: float = 0.75

#: The families that join the GATE kernel at t but are NEVER accumulated
#: into a day's potentials (2026-12-13, user-directed "add custom signal
#: to gate kernel (no accumulative not added to history convolutional
#: kernel)"): a custom-rule fire is a day-0 trigger, its lagged copies
#: carry no episode information. They take a gate weight like any family
#: and never enter the history's buy / sell potentials.
TODAY_ONLY_FAMILIES: tuple = ("custom",)

#: The families that join the gate ONLY through their individual RULE
#: DIMS (2026-12-15, user-directed "remove custom (netted)"): the custom
#: family's NETTED signal is no longer a gate dim — the Signals → Custom
#: page's three positive rules are, one dim each
#: (``custom:<sub_type>``, :mod:`strategy.factors_and_algos._kernel.gate_dims`).
#: The netted signal still exists on the frame: it stays a co-fire
#: PARTNER (the family counts once toward ``MIN_FAMILIES``) and the
#: family stays today-only (never accumulated). A stored gate map that
#: still keys ``custom`` is read with that key IGNORED (a kernel trained
#: before the removal keeps its other weights; retrain to weight the
#: rules).
RULE_DIM_FAMILIES: tuple = ("custom",)

#: The position dim's reference floor, in lots (one lot = one
#: full-confidence BUY = 100 qty units). "Low" / "high" position is
#: judged against the larger of this floor or the strategy's own
#: trailing-window peak, so a strategy that never held more than one
#: lot reads a full-confidence BUY as its full position. The book the
#: level is read off is the UN-SCALED walk — the one this dim leaves
#: behind (:mod:`strategy.factors_and_algos._kernel.position`).
FULL_LOT: float = 1.0

#: The position dim's rolling reference window, in bars — the standard
#: year (the trailing peak of the held position the "high" position is
#: judged against; since 2026-12-15 only the LOW side of that reading
#: scales a decision).
DEFAULT_POSITION_WINDOW: int = 252

#: A carried-forward valuation / risk reading older than this many bars
#: (a quarter) reads NEUTRAL — a curve that stopped publishing is no
#: cheapness / risk evidence, not a stale one.
STALE_BARS: int = 63

#: Evidence rounding of the blend's ``kernel_*`` evidence columns (the
#: reason JSON reads them at 2 dp; the raw columns keep 4 so no round
#: trip through the frame can move the 2-dp face).
EVIDENCE_DP: int = 4

#: ``kernel_state`` column codes — the per-bar decision state the blend
#: writes for the reason builder / UI (smallint codes, never text).
STATE_INACTIVE: int = 0   # no weighted gate signal today — history may
                          # carry a value but NO action triggers
STATE_GATE: int = 1       # gate fires alone (no history to weigh in)
STATE_AMPLIFY: int = 2    # gate agrees with the history side — the
                          # history convolution results amplify the gate
STATE_NULLIFY: int = 3    # gate disagrees — the gate NULLIFIES the
                          # history signals and fires on its own weight

#: ``training_trials.stage`` codes — WHICH STAGE of the hierarchical
#: search evaluated a trial (smallint codes, label_dim domain
#: ``training_stage``). NULL = a pre-staged row (the former flat sweep
#: over all coordinates together, 2026-12-12 and earlier).
STAGE_BASELINE: int = 0   # the reference kernels (gate-only naive /
                          # full-naive) graded before the stages run
STAGE_GATE: int = 1       # Stage A — family selection: the gate weights
                          # sweep alone, history off
STAGE_HISTORY: int = 2    # Stage B — temporal structure: the history
                          # weights sweep, the Stage A gate frozen
STAGE_SCALING: int = 5    # Stage C — scaling (since 2026-12-14): the
                          # amplification factor and the continuous
                          # kernels' dim weights calibrated on the frozen
                          # gate + history
# The two stages Stage C replaced (runs recorded 2026-12-12..14, when the
# scalers were swept one after the other) — kept for the ledger's history.
STAGE_AMPLIFY: int = 3    # the former Stage C — amplification alone
STAGE_TODAY: int = 4      # the former Stage D — the today kernels alone

__all__ = [
    "AMPLIFY_LEVELS",
    "CONTINUOUS_KERNELS",
    "DEFAULT_HISTORY_DESCRIPTOR",
    "DEFAULT_NORMALIZE_FLOOR",
    "DEFAULT_POSITION_WINDOW",
    "EVIDENCE_DP",
    "FULL_LOT",
    "HISTORY_DESCRIPTORS",
    "HISTORY_DESCRIPTOR_NAMES",
    "HISTORY_LAGS",
    "HistoryDescriptor",
    "KERNEL_WEIGHT_LEVELS",
    "LEVEL_EPS",
    "NORMALIZED_CONF_COL",
    "POTENTIAL_SIDES",
    "RANK_COL_PREFIX",
    "RULE_DIM_FAMILIES",
    "SIGNAL_WEIGHT_LEVELS",
    "SCORE_COL_PREFIX",
    "SEARCHED_HISTORY_DESCRIPTORS",
    "STAGE_AMPLIFY",
    "STAGE_BASELINE",
    "STAGE_GATE",
    "STAGE_HISTORY",
    "STAGE_SCALING",
    "STAGE_TODAY",
    "STALE_BARS",
    "STATE_AMPLIFY",
    "STATE_GATE",
    "STATE_INACTIVE",
    "STATE_NULLIFY",
    "TODAY_ONLY_FAMILIES",
]
