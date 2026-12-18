"""Typed payloads of the COMPOUNDING pass
(analysis.analysis_signals.compounding.data_definitions).

The twin's DEFINITION + EVIDENCE block (``rule_params.compounding``)
and the pass's own rows — pydantic so the JSONB ride is one declared
shape. The measured numbers follow the engine's snapshot conventions
(engines/rule_base.py run_cells): dir_ave_pct / dir_std_pct / hit_rate
rounded to 4 decimals in PERCENT, t_stat None at n < 2 or a zero std.
"""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field


class Population(BaseModel):
    """One population's size and sign-aligned mean forward blend."""
    n: int
    dir_ave_pct: float


class Partners(BaseModel):
    """What the twin's triggers co-fired with (same side, same day)."""
    mean_families: float = Field(description="mean same-side families on the co-fire days (incl. the cell's own)")
    top_family: str | None = Field(None, description="the most frequent partner family (a code label)")
    top_share: float | None = Field(None, description="share of the co-fire days it fired on")


class GateDigest(BaseModel):
    """The twin's own cell gate — the same dir_ave bar as the plain cell."""
    passed: bool
    sample_scale: float = Field(description="min(n / sample_floor, 1) — the starvation haircut reference")


class PooledDigest(BaseModel):
    """The pooled evidence tier over the sub type's co-fire population
    (engines/evaluation.py pooled_evidence), the buy-side safety net."""
    n: int
    dir_ave_pct: float
    t_stat: float | None
    hit_rate: float
    passed: bool
    starved: bool
    conf_scale: float


class PairEvidence(BaseModel):
    """One PAIR RULE of a twin's cell — "<signal-1> (the cell) +
    <signal-2> (this partner family)": the cell's triggers on the
    day-sides THIS family fired the same side, whatever else fired
    (2026-12-15, the user's "RSI + MA Cross" rule names)."""
    family: str = Field(description="the partner family's signal_type code label (signal-2)")
    window_rows: int = Field(
        0,
        description="0 = the partner fired the same side the SAME day; the options co-fire window's rows when the bearer or the partner is an options family (the partner's same-side signal within the prior W traded rows of the code's own grid)")
    n: int
    dir_ave_pct: float
    dir_std_pct: float | None = Field(None, description="NULL at n < 2 / non-finite")
    t_stat: float | None = Field(None, description="NULL at n < 2 / zero std")
    hit_rate: float
    rest: Population | None = Field(
        None, description="the cell's triggers WITHOUT this family same side (plain minus the pair) — the comparison the compounding claim reads against")
    passed: bool = Field(description="the cell's own dir_ave bar on the pair's population")
    sample_scale: float = Field(description="min(n / sample_floor, 1) at the pair grain")
    pooled: PooledDigest | None = Field(
        None, description="buys: the pooled evidence tier over the sub type's pair population across codes; None when no pair cell of the pool passed the gate")
    valid: bool = Field(description="passed and (sell | pooled passed) — the twin's own verdict rule at the pair grain")


class CompoundingBlock(BaseModel):
    """``rule_params.compounding`` of a co-fire twin."""
    version: int
    definition: str
    window_rows: int | None = Field(
        None,
        description="None = the same-day co-fire; an options cell's own twin carries the OPTIONS CO-FIRE WINDOW's rows (its population is the day-sides where another family fired the same side within the prior W traded rows)")
    min_families: int
    as_of: date = Field(description="the pass's measurement horizon (the base frame's max date)")
    plain: Population = Field(description="the plain population re-measured on the pass's frame (every measurable trigger)")
    cofire: Population = Field(description="the twin's population — the co-fire day-sides")
    cofire_share: float = Field(description="cofire.n / plain.n")
    lone: Population | None = Field(None, description="the complement (plain minus co-fire) — the lone-family triggers")
    conflict: Population | None = Field(None, description="the plain triggers that met an opposite-side signal the same day (the study's cancel side — a descriptor, not a variant)")
    partners: Partners
    gate: GateDigest
    pooled: PooledDigest | None = Field(None, description="None when no twin of the pool cleared the cell gate")
    pairs: list[PairEvidence] = Field(
        default_factory=list,
        description="the PAIR RULES (version 2+): one per partner family whose pair population carries the side's sample floor — the '<signal-1> + <signal-2>' rules the UI's compounding filter lists; empty when no single partner clears the floor")


class TwinSpec(BaseModel):
    """One twin row the pass hands the INSERT … SELECT write: the cell
    key, the twin's own gate verdict and its compounding block."""
    code: str
    signal_type: int
    signal_sub_type: int
    trend: int
    regime_state: int
    action: int
    is_valid: bool
    compounding: CompoundingBlock


class PassDigest(BaseModel):
    """The pass's log line / return — what was measured and written."""
    sec_type: str
    n_codes: int
    n_cells: int = Field(0, description="plain trading cells in scope (the twin bearers)")
    n_events: int = Field(0, description="positive standalone events in scope")
    n_cell_events: int = Field(0, description="events attributed to a plain trading cell with a base-frame row")
    n_cofire_events: int = Field(0, description="their measurable co-fire day-sides")
    n_twins: int = 0
    n_valid: int = 0
    n_pairs: int = Field(0, description="pair rules listed (cell x partner family at or past the sample floor)")
    n_pairs_valid: int = Field(0, description="pair rules whose own verdict passed")
    n_options_twins: int = Field(0, description="twins of the options cells (the options co-fire window population)")
    n_options_pairs: int = Field(0, description="pair rules across the options window (the bearer or the partner an options family)")
    n_starved_skipped: int = Field(0, description="cells whose co-fire population stayed under the sample floor")
    n_frame_withheld: int = Field(0, description="twins withheld by the frame check (the re-measured plain population did not reproduce the plain cell's own snapshot)")
    as_of: date | None = None
