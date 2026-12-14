"""builds.bond.frr — ChinaMoney repo fixing rates (回购定盘利率) builder.

Aggregates temps/chinamoney/frr_his_*.csv yearly chunks into a daily
repo-fixing frame → stats.debt_repo_fixing (FR001/FR007/FR014 银行间 +
FDR001/FDR007/FDR014 银银间). CSV ONLY — canonical CSVs are written
directly from the FrrHis JSON records by downloads (the dqs/rest Excel
twin 403s without the dqs session dance, so there is no xlsx leg here);
a missing CSV next to its raw JSON chunk is a downloads bug and raises.
"""
from __future__ import annotations

import glob
import os

import numpy as np
import pandas as pd

from downloads._common import read_build_csv
from builds._commons.safe_parse import safe_to_datetime
from _common.df_utils import py_date_scalar, safe_columns
from builds.bond.paths import CHINAMONEY_DIR

import logging
logger = logging.getLogger(__name__)

FRR_RATE_MAP = [
    ("FR001",  "fr_001"),
    ("FR007",  "fr_007"),
    ("FR014",  "fr_014"),
    ("FDR001", "fdr_001"),
    ("FDR007", "fdr_007"),
    ("FDR014", "fdr_014"),
]


def assert_frr_converted() -> None:
    """Every frr JSON chunk must have its canonical csv counterpart.

    A 0-byte json is the downloads confirmed-empty MARKER (a window the
    source answered with no data) — no rows to convert, no CSV owed.
    """
    root = CHINAMONEY_DIR
    js = {os.path.basename(p).replace(".json", ".csv")
          for p in glob.glob(os.path.join(root, "frr_his_*.json"))
          if os.path.getsize(p) > 0}
    cs = set(os.path.basename(p)
             for p in glob.glob(os.path.join(root, "frr_his_*.csv")))
    missing = sorted(js - cs)
    if missing:
        raise FileNotFoundError(
            f"[FRR] {len(missing)} frr_his_*.json chunks have no canonical "
            f"CSV (e.g. {missing[:3]}) — downloads conversion bug, fix "
            f"downloads instead of reading raw JSON in builds"
        )


def read_frr_csv(path):
    """Read one frr_his_*.csv file. Returns DataFrame indexed by date."""
    try:
        df = read_build_csv(path, dtype={"date": str})
    except Exception:
        return None
    if df is None or len(df) == 0:
        return None
    # safe_columns: `col in df.columns` is a cudf fallback PER CHECK
    cols = safe_columns(df)
    if "date" not in cols:
        return None
    df["date"] = df["date"].astype(str).str.strip()
    df = df[df["date"].str.match(r"^\d{4}-\d{2}-\d{2}$", na=False)]
    if len(df) == 0:
        return None
    # ISO-guaranteed by the regex above — clean format fast path
    # (pd.to_datetime(errors="coerce") is not implemented in cuDF)
    df["date"] = safe_to_datetime(df["date"]).astype("datetime64[ns]")
    df = df.dropna(subset=["date"])
    for src_col, _ in FRR_RATE_MAP:
        if src_col in cols:
            df[src_col] = pd.to_numeric(df[src_col], errors="coerce")
    return df


def build_frr_df(start_date=None, end_date=None, verbose=True, files=None):
    """Aggregate all frr_his_*.csv chunks into a daily repo-fixing frame.

    Args:
        files: if provided, read only these files (incremental mode — caller
               already filtered to files overlapping with missing dates).
               If None, glob all files.
    """
    if files is None:
        assert_frr_converted()
        pattern = os.path.join(CHINAMONEY_DIR, "frr_his_*.csv")
        files = sorted(glob.glob(pattern))
    if verbose:
        logger.info(f"    [FRR] reading {len(files)} frr_his_*.csv files")

    all_chunks = []
    n_bad: int = 0
    for path in files:
        df = read_frr_csv(path)
        if df is None or len(df) == 0:
            n_bad += 1
            continue
        all_chunks.append(df)
    if not all_chunks:
        return pd.DataFrame()
    big = pd.concat(all_chunks, ignore_index=True)
    big = big.sort_values("date")
    cols = safe_columns(big)
    rename = {src: tgt for src, tgt in FRR_RATE_MAP if src in cols}
    keep_cols = ["date"] + [src for src, _ in FRR_RATE_MAP if src in cols]
    big = big[keep_cols].rename(columns=rename)
    # re-check AFTER the rename — agg keys are the TARGET fixing names
    cols = safe_columns(big)
    agg_dict = {tgt: lambda s: s.dropna().iloc[-1] if len(s.dropna()) else np.nan
                for _, tgt in FRR_RATE_MAP if tgt in cols}
    big = big.groupby("date", as_index=False).agg(agg_dict)
    # already datetime64 — passthrough (no cuDF to_datetime coercion)
    big["date"] = safe_to_datetime(big["date"])
    # groupby(as_index=False) already sorted by date and returned a fresh
    # index — no re-sort/reset; the trailing masks yield fresh frames
    big = big.dropna(subset=["date"])

    if start_date:
        big = big[big["date"] >= np.datetime64(start_date, "ns")]
    if end_date:
        big = big[big["date"] <= np.datetime64(end_date, "ns")]

    if verbose:
        if len(big):
            logger.info(f"    [FRR] {len(big)} daily repo-fixing records "
                  f"(skipped {n_bad} bad chunks), "
                  f"{py_date_scalar(big['date'].min())} → {py_date_scalar(big['date'].max())}")
            if "fr_007" in safe_columns(big) and big["fr_007"].notna().any():
                logger.info(f"    [FRR] FR007 range: {big['fr_007'].min():.4f}% → "
                      f"{big['fr_007'].max():.4f}%")
        else:
            logger.info(f"    [FRR] no records in range")
    return big
