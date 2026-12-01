"""builds.bond.chinabond — China bond (中债国债) daily yield-curve builder.

Aggregates temps/chinabond/chinabond_bzqx_treasury_bond_*.csv yearly files
into a daily yield-curve frame → stats.debt_treasury (0d … 50y tenors).
CSV ONLY — canonical CSVs are produced by downloads (xlsx->csv conversion);
a missing CSV next to its xlsx source is a downloads bug and raises.
"""
from __future__ import annotations

import glob
import os

import numpy as np
import pandas as pd

from downloads._common import read_build_csv
from builds._commons.safe_parse import safe_to_datetime
from _common.df_utils import py_date_scalar, safe_columns
from builds.bond.paths import CHINABOND_DIR

import logging
logger = logging.getLogger(__name__)

CHINABOND_TENOR_MAP = [
    ("0d",  "cb_0d"),
    ("1m",  "cb_1m"),
    ("2m",  "cb_2m"),
    ("3m",  "cb_3m"),
    ("6m",  "cb_6m"),
    ("9m",  "cb_9m"),
    ("1y",  "cb_1y"),
    ("2y",  "cb_2y"),
    ("3y",  "cb_3y"),
    ("5y",  "cb_5y"),
    ("7y",  "cb_7y"),
    ("10y", "cb_10y"),
    ("15y", "cb_15y"),
    ("20y", "cb_20y"),
    ("30y", "cb_30y"),
    ("40y", "cb_40y"),
    ("50y", "cb_50y"),
]

# Term spreads (期限利差): the base tenor every longer tenor is measured
# against, and the tenors above it that get a term_spread_<tenor> column
# (the treasury counterpart of debt_credit_curve.spread_pct — that one
# prices credit risk, this one prices maturity).
TERM_SPREAD_BASE_COL = "cb_1y"
_BASE_POS = [col for _, col in CHINABOND_TENOR_MAP].index(TERM_SPREAD_BASE_COL)
TERM_SPREAD_TENORS = [
    (tok, f"term_spread_{tok}") for tok, _ in CHINABOND_TENOR_MAP[_BASE_POS + 1:]
]


def add_treasury_term_spreads(df):
    """Attach term_spread_<tenor> = cb_<tenor> − cb_1y for every tenor above
    the 1Y base that the frame carries (elementwise float arithmetic —
    cuDF-native; NaN where either leg is missing)."""
    cols = safe_columns(df)
    if TERM_SPREAD_BASE_COL not in cols:
        return df
    base = df[TERM_SPREAD_BASE_COL]
    for _tok, spread_col in TERM_SPREAD_TENORS:
        yield_col = f"cb_{spread_col.replace('term_spread_', '')}"
        if yield_col in cols:
            df[spread_col] = df[yield_col] - base
    return df


def assert_chinabond_converted() -> None:
    """Every chinabond xlsx must have its canonical csv counterpart."""
    root = CHINABOND_DIR
    xl = {os.path.basename(p).replace(".xlsx", ".csv")
          for p in glob.glob(os.path.join(root, "chinabond_bzqx_treasury_bond_*.xlsx"))}
    cs = set(os.path.basename(p)
             for p in glob.glob(os.path.join(root, "chinabond_bzqx_treasury_bond_*.csv")))
    missing = sorted(xl - cs)
    if missing:
        raise FileNotFoundError(
            f"[CHINABOND] {len(missing)} chinabond xlsx have no converted "
            f"CSV (e.g. {missing[:3]}) — downloads conversion bug, fix "
            f"downloads instead of reading xlsx in builds"
        )


def read_chinabond_csv(path):
    """Read one chinabond_bzqx_*.csv file (long format) and pivot wide."""
    try:
        df = read_build_csv(path, dtype={"日期": str, "标准期限说明": str})
    except Exception:
        return None
    if df is None or len(df) == 0:
        return None
    # safe_columns: `col in df.columns` is a cudf fallback PER CHECK
    cols = safe_columns(df)
    if "日期" not in cols or "标准期限说明" not in cols or "收益率(%)" not in cols:
        return None
    df["日期"] = df["日期"].astype(str).str.strip().str.replace("/", "-", regex=False)
    df = df[df["日期"].str.match(r"^\d{4}-\d{2}-\d{2}$", na=False)]
    if len(df) == 0:
        return None
    # ISO-guaranteed by the regex above — clean format fast path
    # (pd.to_datetime(errors="coerce") is not implemented in cuDF)
    df["日期"] = safe_to_datetime(df["日期"]).astype("datetime64[ns]")
    df = df.dropna(subset=["日期"])
    df["标准期限说明"] = df["标准期限说明"].astype(str).str.strip().str.lower()
    df["收益率(%)"] = pd.to_numeric(df["收益率(%)"], errors="coerce")
    wide = df.pivot_table(
        index="日期", columns="标准期限说明", values="收益率(%)", aggfunc="last",
    ).reset_index()
    return wide


def build_chinabond_df(start_date=None, end_date=None, verbose=True, files=None):
    """Aggregate all chinabond_bzqx_treasury_bond_*.csv files into a daily
    China bond yield-curve frame.

    Args:
        files: if provided, read only these files (incremental mode — caller
               already filtered to files overlapping with missing dates).
               If None, glob all files.
    """
    if files is None:
        assert_chinabond_converted()
        pattern = os.path.join(CHINABOND_DIR, "chinabond_bzqx_treasury_bond_*.csv")
        files = sorted(glob.glob(pattern))
    if verbose:
        logger.info(f"    [CHINABOND] reading {len(files)} chinabond_bzqx_treasury_bond_*.csv files")

    all_chunks = []
    n_bad: int = 0
    for path in files:
        df = read_chinabond_csv(path)
        if df is None or len(df) == 0:
            n_bad += 1
            continue
        all_chunks.append(df)
    if not all_chunks:
        return pd.DataFrame()
    big = pd.concat(all_chunks, ignore_index=True)
    cols = safe_columns(big)
    rename = {src: tgt for src, tgt in CHINABOND_TENOR_MAP if src in cols}
    keep_cols = ["日期"] + [src for src, _ in CHINABOND_TENOR_MAP if src in cols]
    big = big[keep_cols].rename(columns=rename)
    big = big.rename(columns={"日期": "date"})
    # re-check AFTER the rename — agg keys are the TARGET tenor names
    cols = safe_columns(big)
    tenor_cols = [tgt for _, tgt in CHINABOND_TENOR_MAP if tgt in cols]
    agg_dict = {c: lambda s: s.dropna().iloc[-1] if len(s.dropna()) else np.nan
                for c in tenor_cols}
    big = big.groupby("date", as_index=False).agg(agg_dict)
    # groupby(as_index=False) already sorted by date and returned a fresh
    # index — no re-sort/reset; the trailing masks yield fresh frames
    big = add_treasury_term_spreads(big)

    if start_date:
        big = big[big["date"] >= np.datetime64(start_date, "ns")]
    if end_date:
        big = big[big["date"] <= np.datetime64(end_date, "ns")]

    if verbose:
        if len(big):
            logger.info(f"    [CHINABOND] {len(big)} daily yield-curve records "
                  f"(skipped {n_bad} bad files), "
                  f"{py_date_scalar(big['date'].min())} → {py_date_scalar(big['date'].max())}")
            if "cb_1y" in safe_columns(big) and big["cb_1y"].notna().any():
                logger.info(f"    [CHINABOND] 1Y yield range: "
                      f"{big['cb_1y'].min():.4f}% → {big['cb_1y'].max():.4f}%")
        else:
            logger.info(f"    [CHINABOND] no records in range")
    return big
