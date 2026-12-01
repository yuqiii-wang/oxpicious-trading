"""builds.bond.pboc_oma — PBoC Open Market Announcements (公开市场业务公告) builder.

Reads temps/pboc_oma_news/oma_combined.csv (produced by download_pboc_oma.py)
→ stats.pboc_oma (composite PK date+title, no FK to debt_calendar;
always truncate+reload since announcements may occur on non-trading
days and the dataset is small).
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from _common.df_utils import py_date_scalar

from builds._commons.safe_parse import safe_to_datetime
from builds.bond.paths import PBOC_OMA_CSV

import logging
logger = logging.getLogger(__name__)


def build_oma_df(start_date=None, end_date=None, verbose=True):
    """Build a PBoC OMA (Open Market Announcements) frame from oma_combined.csv.

    Each row is one high-level policy notice such as overnight-reverse-repo
    scheduling, outright-repo tool introduction, central-bank bill policy,
    MLF policy changes, or interest-rate adjustments. Multiple announcements
    can share a pub_date.

    NOTE: Primary dealer news (type='primary_dealer') is excluded from the
    database load as it's not relevant to the OMO analysis.

    Unlike the other debt_* tables, pboc_oma has NO foreign key to
    the debt calendar (announcements may occur on non-trading days) and uses a
    composite PK (date, title).

    Returns DataFrame columns:
        date, title, type, content, detail_url, keywords,
        serial_year, serial_no, detail_slug
    """
    if verbose:
        logger.info(f"    [PBOC-OMA] reading {PBOC_OMA_CSV}")

    if not os.path.exists(PBOC_OMA_CSV):
        if verbose:
            logger.warning(f"    [PBOC-OMA] WARNING: {PBOC_OMA_CSV} not found; "
                  f"run `python download_pboc_oma.py` first.")
        return pd.DataFrame()

    df = pd.read_csv(PBOC_OMA_CSV, dtype=str, encoding="utf-8-sig", keep_default_na=False)
    if len(df) == 0:
        if verbose:
            logger.info(f"    [PBOC-OMA] no records in {PBOC_OMA_CSV}")
        return pd.DataFrame()

    df = df.rename(columns={"pub_date": "date"})
    # clean format fast path (pd.to_datetime(errors="coerce") is not
    # implemented in cuDF); [ns] keeps real-pandas paths working if the
    # frame is ever unwrapped downstream
    df["date"] = safe_to_datetime(df["date"]).astype("datetime64[ns]")
    df = df.dropna(subset=["date"])

    # Exclude primary dealer news from the database load
    df = df[df["type"] != "primary_dealer"].copy()
    if len(df) == 0:
        if verbose:
            logger.info(f"    [PBOC-OMA] no records after excluding primary_dealer")
        return pd.DataFrame()

    keep = ["date", "title", "type", "content", "detail_url",
            "keywords", "serial_year", "serial_no", "detail_slug"]
    df = df[keep].copy()
    df = df.sort_values(["date", "title"])

    if start_date:
        df = df[df["date"] >= np.datetime64(start_date, "ns")]
    if end_date:
        df = df[df["date"] <= np.datetime64(end_date, "ns")]

    if verbose:
        if len(df):
            type_counts = df["type"].value_counts().to_dict()
            type_summary = ", ".join(f"{t}={n}" for t, n in type_counts.items())
            logger.info(f"    [PBOC-OMA] {len(df)} announcements, "
                  f"{py_date_scalar(df['date'].min())} → {py_date_scalar(df['date'].max())} "
                  f"[{type_summary}]")
        else:
            logger.info(f"    [PBOC-OMA] no records in range")
    return df
