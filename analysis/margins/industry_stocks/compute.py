"""Pandas transformation for analysis.margins.industry_stocks.

``compute_composition_industry_stats`` aggregates the INTERPOLATED stock
margin history over the COMPOSITION-UNION membership into per-(date,
industry_id) side stats: the SUM of member flows (raw columns) plus the
AVERAGE over members with a NON-NULL NON-ZERO value (*_norm columns —
the same semantics as the stock side of
analysis.margins.compute.compute_industry_stats).

The composition difference from compute_industry_stats is the MEMBERSHIP:
a stock fans out to EVERY industry whose member indices' compositions
hold it (the merge), not to its single primary industry — a stock in
several member indices of the same industry still counts ONCE per
industry (the membership itself is DISTINCT (industry_id, stock_code)).

LABEL-CODE CONTRACT (the cudf-dtypes rule): industry_id / industry_label
strings never ride the big merge/groupby chain — one shared factorization
of the run's industry ids keys the compute on the int32 ``industry_code``
and the small code frame re-attaches the TEXT identity at the write
boundary.

VRAM-FIT CHUNKING (the vram-chunking rule): the merged intermediate
scales with the composition universe (a broadly-held stock fans out to
every industry holding it), so industries are batched — a batch NEVER
splits an industry (cuts ride group edges, making the output
bit-identical to the unchunked pass) and the batch size is derived at
run time from the free-VRAM probe (0.75 × free, minus the resident
history frame's reserve) with each member's CONTRIBUTING history-row
count as the work unit. A run-time MemoryError halves the current batch
along its industry edges and retries from the same offset (while-loop —
never a fixed-step for, which would leave uncomputed gaps).
"""
from __future__ import annotations

import gc
import logging

import numpy as np
import pandas as pd

from _common.df_utils import host_array, host_unique, safe_columns
from _common.df_utils._thresholds import (
    VRAM_USAGE_CAP,
    estimate_df_memory_bytes,
)
from analysis.margins.industry_stocks.config import _CHUNK_NUMERIC_COLS

logger = logging.getLogger(__name__)

_OUTPUT_COLUMNS = [
    "date", "industry_id", "industry_label",
    "stock_margin_balance", "stock_margin_buy",
    "stock_margin_balance_norm", "stock_margin_buy_norm",
]


# ---------------------------------------------------------------------------
#  VRAM-fit batching (industry-edge chunks)
# ---------------------------------------------------------------------------

def _vram_budget_bytes() -> float | None:
    """Free-VRAM budget at RUN time (0.75 × free — the house cap), or
    None when cupy / CUDA is unavailable (no GPU = host RAM, no VRAM
    cap → a single batch). The sanctioned in-pipeline probe."""
    try:
        import cupy as cp
        free_bytes, _total = cp.cuda.runtime.memGetInfo()
        return VRAM_USAGE_CAP * float(free_bytes)
    except Exception:
        return None


def _industry_batches(
    membership: pd.DataFrame,
    rows_per_code: dict[str, int],
    budget_bytes: float | None,
    history_rows: int,
) -> list[list[int]]:
    """Cut the industry axis into VRAM-fit batches (group edges only).

    Walks the industries in (sorted) membership order accumulating each
    industry's merged-row estimate — Σ over its membership rows of
    ``rows_per_code[stock_code]`` (each (industry, stock) pair fans out
    to that stock's history rows) — and cuts when the accumulated batch
    would exceed the budget left after reserving the resident history
    frame. ``budget_bytes is None`` (no GPU) yields ONE batch (host RAM
    has no VRAM cap). Every batch holds ≥ 1 industry.
    """
    industries = sorted(membership["industry_code"].unique().tolist())
    if budget_bytes is None or len(industries) <= 1:
        return [industries]

    reserve = estimate_df_memory_bytes(history_rows, 4)
    effective = budget_bytes - reserve
    if effective <= 0:
        return [[c] for c in industries]

    # Per-industry merged-row estimate (small frames — host-side walk).
    mem_rows = membership["stock_code"].map(rows_per_code).fillna(0)
    rows_by_industry: dict[int, int] = (
        membership.assign(__rows=mem_rows)
        .groupby("industry_code")["__rows"].sum().astype("int64").to_dict()
    )

    batches: list[list[int]] = []
    current: list[int] = []
    current_rows = 0
    for code in industries:
        ind_rows = int(rows_by_industry.get(code, 0))
        if current and estimate_df_memory_bytes(
            current_rows + ind_rows, _CHUNK_NUMERIC_COLS,
        ) > effective:
            batches.append(current)
            current = []
            current_rows = 0
        current.append(code)
        current_rows += ind_rows
    if current:
        batches.append(current)
    return batches


# ---------------------------------------------------------------------------
#  Aggregation
# ---------------------------------------------------------------------------

def _aggregate_batch(
    history: pd.DataFrame,
    batch_mem: pd.DataFrame,
) -> pd.DataFrame:
    """Aggregate ONE industry batch (never split mid-industry).

    batch_mem: [stock_code, industry_code] — the batch's membership rows.
    Returns the batch's per-(date, industry_code) aggregates with the
    zero-SUM → NULL rule applied (a 0 SUM means NO member contributed on
    that date — missing data, never a genuine zero-margin day).
    """
    merged = history.merge(
        batch_mem, left_on="code", right_on="stock_code", how="inner",
    )
    if merged.empty:
        return pd.DataFrame(
            columns=["date", "industry_code", "stock_margin_balance",
                     "stock_margin_buy", "stock_margin_balance_norm",
                     "stock_margin_buy_norm"]
        )

    # SUM treats 0/NULL as no contribution — fillna(0) is sufficient.
    merged["rz_balance"] = pd.to_numeric(
        merged["rz_balance"], errors="coerce"
    ).fillna(0)
    merged["rz_buy"] = pd.to_numeric(
        merged["rz_buy"], errors="coerce"
    ).fillna(0)
    # NORM inputs: values <= 0 → NaN so the grouped MEAN skips them
    # (average of the non-null non-zero members only).
    merged["__balance_pos"] = merged["rz_balance"].where(
        merged["rz_balance"] > 0
    )
    merged["__buy_pos"] = merged["rz_buy"].where(merged["rz_buy"] > 0)

    agg = merged.groupby(
        ["date", "industry_code"], as_index=False
    ).agg(
        **{
            "stock_margin_balance": ("rz_balance", "sum"),
            "stock_margin_buy": ("rz_buy", "sum"),
            "stock_margin_balance_norm": ("__balance_pos", "mean"),
            "stock_margin_buy_norm": ("__buy_pos", "mean"),
        }
    )
    for c in ("stock_margin_balance", "stock_margin_buy",
              "stock_margin_balance_norm", "stock_margin_buy_norm"):
        agg[c] = agg[c].where(agg[c] > 0)
    return agg


def compute_composition_industry_stats(
    history: pd.DataFrame,
    membership: pd.DataFrame,
) -> pd.DataFrame:
    """Aggregate the interpolated stock margin history over the
    composition-union membership into per-(date, industry_id) stats.

    Inputs:
      history    — DataFrame [code, date, rz_balance, rz_buy]
                   INTERPOLATED by interpolate.MarginHistoryInterpolator
                   (the same pass analysis.margins runs before its own
                   aggregations; a member's bridged value counts as a
                   contribution on its bridged dates).
      membership — DataFrame [industry_id, industry_label, stock_code]
                   (fetch_composition_membership, already intersected
                   with the active-rongzi universe).

    Output:
      DataFrame with columns matching
      analysis.margin_industry_stock_composition: [date, industry_id,
      industry_label, stock_margin_balance, stock_margin_buy,
      stock_margin_balance_norm, stock_margin_buy_norm]. One row per
      (date, industry_id).
    """
    if history.empty or membership.empty:
        return pd.DataFrame(columns=_OUTPUT_COLUMNS)

    # ---- ONE shared industry factorization (label-code contract) -----
    labels = host_unique(membership["industry_id"])
    code_of = {u: i for i, u in enumerate(labels)}
    membership = membership.sort_values(
        ["industry_id", "stock_code"]
    ).reset_index(drop=True)
    membership["industry_code"] = (
        membership["industry_id"].map(code_of).astype("int32")
    )

    # Per-industry label cache (first non-empty wins) — small frame,
    # GPU-native merge at the write boundary (no .map(lambda) UDF).
    code_frame = (
        membership[
            membership["industry_label"].notna()
            & (membership["industry_label"] != "")
        ]
        .sort_values("industry_code")
        .groupby("industry_code", as_index=False)
        .agg(industry_id=("industry_id", "first"),
             industry_label=("industry_label", "first"))
    )
    all_ids = pd.DataFrame({
        "industry_code": np.arange(len(labels), dtype="int32"),
        "industry_id": list(labels),
    })
    # Label only — code_frame carries industry_id too, and merging that
    # column would suffix it to industry_id_x / industry_id_y.
    all_ids = all_ids.merge(
        code_frame[["industry_code", "industry_label"]],
        on="industry_code", how="left",
    )

    # ---- Per-code history row counts (the batching work unit) --------
    # ONE host unwrap of the small per-code groupby result (Series.items()
    # is a cudf fallback signature) — documented boundary: host dict for
    # the batch planner.
    rows_by_code = history.groupby("code").size()
    keys = np.asarray(host_array(rows_by_code.index), dtype=object)
    vals = np.asarray(host_array(rows_by_code), dtype="int64")
    rows_per_code = {str(k): int(v) for k, v in zip(keys, vals)}

    # ---- VRAM-fit industry batches (group edges only) ----------------
    budget = _vram_budget_bytes()
    batches = _industry_batches(
        membership, rows_per_code, budget, len(history),
    )
    if budget is not None and len(batches) > 1:
        logger.info(
            f"    [VRAM-fit sizing] {len(batches)} industry batches "
            f"(budget={budget / 1e9:.1f} GB, history reserve="
            f"{estimate_df_memory_bytes(len(history), 4) / 1e9:.1f} GB) "
            f"— full-width exceeds free VRAM"
        )

    # ---- Batch walk with the MemoryError halving-retry ---------------
    mem_columns = ["stock_code", "industry_code"]
    parts: list[pd.DataFrame] = []
    i = 0
    while i < len(batches):
        batch = batches[i]
        batch_mem = membership[
            membership["industry_code"].isin(batch)
        ][mem_columns]
        try:
            part = _aggregate_batch(history, batch_mem)
            parts.append(part)
            i += 1
            del part, batch_mem
        except MemoryError:
            if len(batch) <= 1:
                raise
            mid = len(batch) // 2
            batches[i:i + 1] = [batch[:mid], batch[mid:]]
            logger.warning(
                f"    [VRAM-fit] batch OOM — halved to {mid}+"
                f"{len(batch) - mid} industries, retrying same offset"
            )
            gc.collect()

    if not parts:
        return pd.DataFrame(columns=_OUTPUT_COLUMNS)

    result = pd.concat(parts, ignore_index=True)
    del parts
    gc.collect()

    # ---- Write boundary: re-attach the TEXT identity ------------------
    result = result.merge(
        all_ids[["industry_code", "industry_id", "industry_label"]],
        on="industry_code", how="left",
    )
    result["industry_label"] = result["industry_label"].fillna("")

    return (
        result.sort_values(["date", "industry_code"])[_OUTPUT_COLUMNS]
        .reset_index(drop=True)
    )
