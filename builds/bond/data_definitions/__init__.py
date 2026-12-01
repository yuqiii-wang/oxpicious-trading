"""builds.bond data definitions — one module per typed row contract.

The debt family's DB row carriers (class-first pydantic per
oxpicious-dev-conventions — they never ride inside frame compute,
materializing only at the write boundary). Each model mirrors its table's
DDL under database/sql/ (stats/debt_calendar.sql, stats/debt_identity.sql,
static/debt_classification.sql); OUT_COLUMNS / KEY_COLUMNS derive from the
model's field order so the frame→row contract stays single-sourced.

Re-exports are LAZY (PEP 562 ``__getattr__``): importing a name loads only
its own module, so a definition module can import back from here without
circular-import cycles."""

_EXPORTS = {
    "DebtCalendarRow": "debt_calendar_row",
    "DebtCurveIdentityRow": "debt_curve_identity_row",
    "DebtCurveRef": "debt_curve_ref",
    "CurveIdentityScope": "curve_identity_scope",
}

__all__ = sorted(_EXPORTS)


def __getattr__(name: str):
    """Load the name's own module on first access (no eager fan-out)."""
    import importlib

    stem = _EXPORTS.get(name)
    if stem is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(importlib.import_module(f".{stem}", __name__), name)


def __dir__() -> list[str]:
    return sorted(__all__)
