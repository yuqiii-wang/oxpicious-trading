"""builds.bond.cds — ChinaMoney CDS index family (CFETS-SHCH CDS指数) builder.

Aggregates temps/chinamoney/cds/cds_his_<cds_index>_<YYYYMM01>_<YYYYMMLAST>
.csv month chunks (downloads.bond.cds daily + downloads.bond.cds.archive)
into the LONG-format CDS frame → stats.debt_cds (date, cds_index, tenor)
× index_bp — one row per (trading date, index, tenor) quote in basis
points. CSV ONLY — canonical CSVs are written directly from the
CDSIndexHis JSON records by downloads; a missing CSV next to its raw JSON
chunk is a downloads bug and raises (a 0-byte json is the confirmed-empty
MARKER, not a chunk — it carries no rows and needs no CSV).

cudf layout (per cudf-dtypes): whole-frame pandas throughout (read →
regex-clean → safe_to_datetime → Series.map over the label-code lookups →
drop_duplicates on the PK keys), all cuDF-native — Series.map(dict) on
string columns is the credit_curve precedent (no numba engine has touched
the module when the builder runs inside builds.bond). No host boundary:
the pipeline's scoped_rows does the ONE unwrap at the write boundary.

The overlapping-file note: a chunk file's dates enter the frame from
EVERY cds_his_*.csv on disk (legacy/hand-repair twins included), so the
PK dedupe keeps the last file's row per (date, cds_index, tenor).
"""
from __future__ import annotations

import glob
import os

import numpy as np
import pandas as pd

from downloads._common import read_build_csv
from builds._commons.safe_parse import safe_to_datetime
from _common.df_utils import py_date_scalar, safe_columns
from _common.labels import BOND_TENOR_CODE, CDS_INDEX_CODE
from builds.bond.paths import CDS_DIR

import logging
logger = logging.getLogger(__name__)

TABLE = "stats.debt_cds"
KEY_COLUMNS = ["date", "cds_index", "tenor"]

# The CDS source's tenor tokens are clean uppercase Nd/Nm/Ny (3M, 6M, 9M,
# 1Y..5Y) — lowercased straight into the bond_tenor codes. No alias table:
# the CDSIndexHis endpoint has published exactly these eight tokens since
# launch (the credit-curve legacy shapes, 0.5y/0.333333y/0y, do not occur
# here; a new token is a loud drop, never a silent string label in the
# frame).
CDS_TENOR_TOKENS = tuple(token.lower() for token in (
    "3M", "6M", "9M", "1Y", "2Y", "3Y", "4Y", "5Y",
))


def assert_cds_converted() -> None:
    """Every cds JSON chunk must have its canonical csv counterpart.

    The 0-byte EMPTY MARKERS are exempt: downloads writes one for a month
    the source confirmed carries no data (carbon_neutral's pre-launch
    months 2025-12 → 2026-10) and an empty month has no CSV to convert.
    A saved chunk json is floored at MIN_CHUNK_BYTES, so 0 bytes can only
    be a marker, never a truncated write of real records.
    """
    root = CDS_DIR
    js = {os.path.basename(p).replace(".json", ".csv")
          for p in glob.glob(os.path.join(root, "cds_his_*.json"))
          if os.path.getsize(p) > 0}
    cs = set(os.path.basename(p)
             for p in glob.glob(os.path.join(root, "cds_his_*.csv")))
    missing = sorted(js - cs)
    if missing:
        raise FileNotFoundError(
            f"[CDS] {len(missing)} cds_his_*.json chunks have no canonical "
            f"CSV (e.g. {missing[:3]}) — downloads conversion bug, fix "
            f"downloads instead of reading raw JSON in builds"
        )


def read_cds_csv(path):
    """Read one cds_his_<slug>_*.csv file into the long-grain frame.

    Returns DataFrame (date datetime64[ns], cds_index int, tenor int,
    index_bp float64), or None for an empty/unparsable file. Rows whose
    slug or tenor token is not in the label mirrors are dropped loudly —
    a new index/tenor joins the label mirrors FIRST (db-smallint-type-
    codes), never rides a string into the frame.
    """
    try:
        df = read_build_csv(path, dtype={"date": str, "cds_index": str})
    except Exception:
        return None
    if df is None or len(df) == 0:
        return None
    cols = safe_columns(df)
    for required in ("date", "cds_index", "prd", "index_bp"):
        if required not in cols:
            return None
    df["date"] = df["date"].astype(str).str.strip()
    df = df[df["date"].str.match(r"^\d{4}-\d{2}-\d{2}$", na=False)]
    if len(df) == 0:
        return None
    # ISO-guaranteed by the regex above — clean format fast path
    # (pd.to_datetime(errors="coerce") is not implemented in cuDF)
    df["date"] = safe_to_datetime(df["date"]).astype("datetime64[ns]")
    df = df.dropna(subset=["date"])

    # slug → SMALLINT code (Series.map — cuDF-native hash op)
    slug = df["cds_index"].astype(str).str.strip()
    df["cds_index"] = slug.map(CDS_INDEX_CODE)
    bad_slugs = _missing_values(slug, df["cds_index"])
    if bad_slugs:
        logger.warning(
            f"    [CDS] {path}: dropped {len(bad_slugs)} row(s) with cds_index "
            f"slugs not in the label mirrors: {bad_slugs[:6]} — register the "
            f"domain rows first")
    # tenor token → SMALLINT code (lowercase → BOND_TENOR_CODE)
    token = df["prd"].astype(str).str.strip().str.lower()
    df["tenor"] = token.map(BOND_TENOR_CODE)
    bad_tokens = _missing_values(token, df["tenor"])
    if bad_tokens:
        logger.warning(
            f"    [CDS] {path}: dropped {len(bad_tokens)} row(s) with tenor "
            f"tokens not in bond_tenor: {bad_tokens[:6]} — a real new CDS tenor "
            f"joins the label mirrors, source-format noise does not")
    df = df.dropna(subset=["cds_index", "tenor"])
    if len(df) == 0:
        return None
    # The codes emit as python ints at the write boundary
    # (records_from_frame's int branch) — a float64 code column would send
    # float8 at a SMALLINT column. astype on NaN-bearing floats is the
    # fallback class; the dropna above guarantees none.
    df["cds_index"] = df["cds_index"].astype("int64")
    df["tenor"] = df["tenor"].astype("int64")
    df["index_bp"] = pd.to_numeric(df["index_bp"], errors="coerce")
    df = df.dropna(subset=["index_bp"])
    if len(df) == 0:
        return None
    return df[["date", "cds_index", "tenor", "index_bp"]]


def _missing_values(raw, coded):
    """The distinct raw strings whose code lookup missed — a host-side
    set over the small string column (the sanctioned boundary core; the
    label strings never stay in the returned frame)."""
    miss = raw[coded.isna()]
    if len(miss) == 0:
        return []
    arr = miss.to_numpy(dtype=object)
    return sorted({str(v) for v in arr})


def build_cds_df(start_date=None, end_date=None, verbose=True, files=None):
    """Aggregate all cds_his_*.csv month chunks into the long CDS frame.

    Args:
        files: if provided, read only these files (incremental mode — caller
               already filtered to files overlapping with missing dates).
               If None, glob all files.
    """
    if files is None:
        assert_cds_converted()
        pattern = os.path.join(CDS_DIR, "cds_his_*.csv")
        files = sorted(glob.glob(pattern))
    if verbose:
        logger.info(f"    [CDS] reading {len(files)} cds_his_*.csv files")

    all_chunks = []
    n_bad: int = 0
    for path in files:
        df = read_cds_csv(path)
        if df is None or len(df) == 0:
            n_bad += 1
            continue
        all_chunks.append(df)
    if not all_chunks:
        return pd.DataFrame()
    big = pd.concat(all_chunks, ignore_index=True)
    # Overlapping chunk files (the stabilized month-end key's refresh
    # twins) — the PK dedupe keeps the last file's row per key.
    big = big.drop_duplicates(subset=KEY_COLUMNS, keep="last")
    big = big.sort_values(KEY_COLUMNS)

    if start_date:
        big = big[big["date"] >= np.datetime64(start_date, "ns")]
    if end_date:
        big = big[big["date"] <= np.datetime64(end_date, "ns")]

    if verbose:
        if len(big):
            per_index = big.groupby("cds_index")["date"].agg(["min", "max", "count"])
            logger.info(f"    [CDS] {len(big):,} long-grain rows "
                        f"(skipped {n_bad} bad chunks), "
                        f"{py_date_scalar(big['date'].min())} → {py_date_scalar(big['date'].max())}")
            for code, row in per_index.iterrows():
                label = next((k for k, v in CDS_INDEX_CODE.items() if v == code), code)
                logger.info(f"      · {label:<15}: {int(row['count']):>6,} rows, "
                            f"{py_date_scalar(row['min'])} → {py_date_scalar(row['max'])}")
        else:
            logger.info("    [CDS] no records in range")
    return big
