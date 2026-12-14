"""builds.bond.paths — Source file paths for the debt-market daily build.

Source data produced by the downloads side:
  - temp_data/analysis_output/pboc_repo_news/instruments_combined.csv
  - temps/pboc_lpr_news/lpr_combined.csv
  - temps/pboc_oma_news/oma_combined.csv
  - temps/shibor/shibor_his_*.csv        (converted from xlsx by downloads)
  - temps/chinabond/chinabond_bzqx_treasury_bond_*.csv (same)
  - temps/chinabond/chinabond_bzqx_<credit_curve>_*.csv (same — the 12
    credit curves of stats.debt_credit_curve; <credit_curve> = the
    static.label_dim 'credit_curve' labels)
  - temps/chinamoney/frr_his_*.csv       (written directly from the
    FrrHis JSON records by downloads — the repo fixing rates 回购定盘利率
    of stats.debt_repo_fixing)
  - temps/chinamoney/cds/cds_his_<cds_index>_*.csv (same — the month
    chunks of the CFETS-SHCH CDS指数 family of stats.debt_cds;
    <cds_index> = the static.label_dim 'cds_index' labels)
"""
from __future__ import annotations

import os

from _common.build_commons import PROJECT_ROOT

PBOC_INSTRUMENTS_CSV: str = os.path.join(
    PROJECT_ROOT, "temp_data", "analysis_output", "pboc_repo_news", "instruments_combined.csv"
)
PBOC_LPR_CSV: str = os.path.join(
    PROJECT_ROOT, "temps", "pboc_lpr_news", "lpr_combined.csv"
)
PBOC_OMA_CSV: str = os.path.join(
    PROJECT_ROOT, "temps", "pboc_oma_news", "oma_combined.csv"
)
SHIBOR_DIR: str = os.path.join(PROJECT_ROOT, "temps", "shibor")
CHINABOND_DIR: str = os.path.join(PROJECT_ROOT, "temps", "chinabond")
CHINAMONEY_DIR: str = os.path.join(PROJECT_ROOT, "temps", "chinamoney")
CDS_DIR: str = os.path.join(CHINAMONEY_DIR, "cds")
