"""Compute steps for analysis.macro_analytics — one class per derived
table (class-first per oxpicious-dev-conventions: each step owns its
source frames + config and builds its output frame in ``build()``), plus
the two shared modules: the overnight-window lookup (session_calendar)
and the running-sums pair statistics (pair_stats)."""
