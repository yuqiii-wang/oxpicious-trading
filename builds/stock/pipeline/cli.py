"""CLI argument parsing for the stock builder (python -m builds.stock)."""
from __future__ import annotations

import argparse

from _common.build_commons import add_common_build_args


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments for the stock build pipeline."""
    ap = argparse.ArgumentParser(
        description="Build SZSE + SSE + BSE stock OHLCV+PE and insert to database (missing dates only)."
    )
    ap.add_argument("--limit", type=int, default=None, help="Dev: first N files only")
    ap.add_argument("--code", default=None,
                    help="Filter to a single stock code (e.g. 000001.SZ) for testing")
    ap.add_argument("--analyze", action="store_true",
                    help="ANALYZE the stock tables after the write passes — "
                         "refreshes planner statistics that bulk writes leave "
                         "stale (opt-in: the refresh costs ~1min on the full "
                         "tables; run it after a --force rebuild so the UI's "
                         "prepared-statement reads keep their index plans)")
    add_common_build_args(ap)
    # --archive (the repair run mode; user-directed 2026-12-16) — declared on
    # the parser actually parsed, validated here right after it (this parser
    # is strict; StockBuild itself delegates leniently with
    # allow_unknown_args and never sees the flag).
    from _common.archive_compare import add_archive_arg, validate_archive_mode

    add_archive_arg(ap)
    args = ap.parse_args()
    validate_archive_mode(args)
    return args


def normalize_code(code: str | None) -> str | None:
    """Normalize --code: strip whitespace and append an exchange suffix to
    bare 6-digit codes (inferred from the leading digit)."""
    if not code:
        return None
    c = code.strip()
    if "." not in c:
        if c.startswith("6"):
            c += ".SS"
        elif c.startswith(("0", "1", "3")):
            c += ".SZ"
        elif c.startswith(("4", "8", "9")):
            c += ".BJ"
        else:
            c += ".SZ"
    return c
