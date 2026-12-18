"""options_vix — the options vol-index panic family (2026-12-15): the
derivative chain's implied-vol EVENTS as rule cells on the UNDERLYING
(engine.OvixPanicEntry; the study docs/
options_to_underlying_signal_study_2026-12-15.md)."""
from .engine import OvixPanicEntry

__all__ = ["OvixPanicEntry"]
