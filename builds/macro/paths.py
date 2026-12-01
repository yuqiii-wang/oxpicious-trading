"""builds.macro.paths — Source file paths for the macro daily build.

Source data produced by downloads.macro.gold_silver (full-history
per-instrument CSVs, overwritten each run):
  - temps/gold_silver/sge_au99.99.csv   (SGE gold spot)
  - temps/gold_silver/sge_ag99.99.csv   (SGE silver spot)
  - temps/gold_silver/comex_gc.csv      (sina COMEX gold)
  - temps/gold_silver/comex_si.csv      (sina COMEX silver)
  - temps/gold_silver/comex_ng.csv      (sina NYMEX nat gas)
  - temps/gold_silver/comex_cl.csv      (sina NYMEX WTI crude)
  - temps/gold_silver/binance_btc.csv   (Binance mirror Bitcoin)
  - temps/gold_silver/binance_eth.csv   (Binance mirror Ethereum)

The csv_stem values MUST match downloads/macro/gold_silver/_endpoints.py
(the registry in builds/macro/instruments.py is the sync point).
"""
from __future__ import annotations

import os

from _common.build_commons import PROJECT_ROOT

from builds.macro.instruments import INSTRUMENTS

GOLD_SILVER_DIR: str = os.path.join(PROJECT_ROOT, "temps", "gold_silver")

INSTRUMENT_CSVS: dict[str, str] = {
    inst.code: os.path.join(GOLD_SILVER_DIR, f"{inst.csv_stem}.csv")
    for inst in INSTRUMENTS
}
