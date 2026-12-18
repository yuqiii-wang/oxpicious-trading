"""options_wall — the strike-wall breach / reclaim flags plus the
corridor exit-class rules (2026-12-15, widened 2026-12-17): the close
crossing / returning inside the largest near-term open-interest strike
(engine.WallBreachFlagEntry — OBSERVATIONAL wait rows; the study docs/
options_to_underlying_signal_study_2026-12-15.md) and the OI-mass
corridor's exit-class rules (engine.WallCorridorEntry — the 2026-12-17
rule-design study's trading graduate ow_exit_flush_low + the
ow_exit_noise_low wait flag; docs/options_wall_rules_study_2026-12-17.md)."""
from .engine import WallBreachFlagEntry, WallCorridorEntry

__all__ = ["WallBreachFlagEntry", "WallCorridorEntry"]
