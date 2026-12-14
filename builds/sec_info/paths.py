"""Path constants for the sec_info build.

All on-disk locations used by this package:
  · SZSE_REPORTS_DIR — temps/szse_etf_reports/<code>/<code>_<YYYYQn>_*.csv
  · ISSUERS_JSON_PATH — database/sec_statics/sec_issuers.json (curated registry)
"""
from __future__ import annotations

import os

from _common.build_commons import PROJECT_ROOT

SZSE_REPORTS_DIR = os.path.join(PROJECT_ROOT, "temps", "szse_etf_reports")
ISSUERS_JSON_PATH = os.path.join(
    PROJECT_ROOT, "database", "sec_statics", "sec_issuers.json")
