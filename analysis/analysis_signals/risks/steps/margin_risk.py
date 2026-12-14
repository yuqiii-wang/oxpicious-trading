"""The margin risk step (analysis.analysis_signals.risks.steps.margin_risk)
— each scope industry's margin financing balance (融资余额, yuan) as its
EMA6 (2026-12-12, user-directed "use ema6 margin rather than pure
margin, do replacement") and the EMA6 curve's own-history trailing
percentile rank -> analysis_signals.risk rows (risk_type 0 = margin).

THE EMA6 IS THE MARGIN TRENDS PAGE'S CONSTRUCTION (its
industry_series_ema.sql overlay): span 6, alpha = 2/(6+1), the
industry-standard adjust=False recursion y_t = a*x_t + (1-a)*y_{t-1}
with y_0 = x_0 — the same construction stats.*_tech_stats.ema6 uses
for close — applied to the per-member-NORMALIZED stock + ETF balance
average (the fetch view's curve). The recursion steps STABLE-ROW to
STABLE-ROW: the frame is compacted to the stable rows BEFORE the EMA
pass — a member-change date (either side's member count differs from
the previous date's — the fetch view's flag, the SAME detection as the
page) and a null-curve date (all-null normalized day) contribute no
input AND no decay step, exactly the page's walk. Compacting first
matters: pandas' default ewm DECAYS across a NaN row (probed 2026-12-12:
[10, NaN, 20] span-6 -> 13.5897 vs the walk's 12.8571), so masking to
NaN would blend the gap into the average — and dropping the rows keeps
the input NaN-free so ``compute_emas`` takes its GPU path (no pandas
fallback). An excluded date owns NO row of its own either (the line
breaks there on the page; ``value`` is NOT NULL here). What replaces
the pure margin level is both the stored level (``value``) and the
rank basis: the trailing rank orders the EMA6 curve, not the raw
balance.

Mirrors analysis.analysis_signals.valuation.steps.pe_valuation: ONE
row per stable level. The trailing rank is undefined inside the
warm-up head (fewer than ``min_obs`` observations) and stays NaN
there — the write boundary turns it into NULL.

Layout per cudf-dtypes: WHOLE-FRAME passes only — one boolean frame
filter to the stable rows, one ``compute_emas`` (NaN-free input, the
GPU kernel path), one ``grouped_rolling_rank_pct`` (756 / min 252,
imported from valuation so the two cards' percentile reads stay
comparable) + constant-code attach. No host core, no per-group loop;
frame stays proxied end to end and materializes at the write
boundary."""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import compute_emas, grouped_rolling_rank_pct

from analysis.analysis_signals.risks import config

_EMPTY_OUT = pd.DataFrame(columns=list(config.OUT_COLUMNS))


class MarginRiskStep:
    """Computes the margin balance risk rows (risk_type 0 = margin) for
    one sec_type's scope.

    ``source`` — the fetch frame [code, date, margin_balance,
    member_changed] (full history per code; ``margin_balance`` NaN on
    a null-curve date, ``member_changed`` int 0/1). Class attributes
    ``source_col``, ``member_flag_col`` and ``type_code`` allow future
    risk families to subclass cleanly, mirroring PeValuationStep."""

    #: the fetch frame's raw curve column (EMA6'd into ``value``)
    source_col = "margin_balance"
    #: the fetch frame's member-change flag column (int 0/1)
    member_flag_col = "member_changed"
    #: the EMA span folded into ``value`` (the Margin Trends ema6)
    ema_span = 6
    #: the static.label_dim 'risk_type' stamp
    type_code = config.TYPE_MARGIN
    #: the static.label_dim 'risk_sub_type' stamp — WHICH RULE the
    #: curve carries (the curve grain IS the rule grain, 2026-12-12)
    sub_label = "balance"
    sub_type_code = config.SUB_BALANCE

    def __init__(self, cfg: config.RiskConfig, source: pd.DataFrame,
                 sec_type_code: int) -> None:
        self.cfg = cfg
        self.source = source
        self.sec_type_code = sec_type_code

    def build(self) -> pd.DataFrame:
        """The OUT_COLUMNS-ordered frame [sec_type, code, date,
        risk_type, risk_sub_type, value, pct_rank] — one row per
        (code, date) with a STABLE level (member-change and null-curve
        dates excluded; pct_rank NaN inside the warm-up head)."""
        if self.source.empty:
            return _EMPTY_OUT.copy()
        df = self.source.sort_values(["code", "date"]).reset_index(drop=True)
        stable = (df[self.source_col].notna()
                  & ~df[self.member_flag_col].eq(1))
        # compact to the STABLE rows BEFORE the EMA — the recursion then
        # steps stable-row -> stable-row (the page's walk verbatim; a
        # NaN row would decay under pandas' default ewm) and the input
        # stays NaN-free for the GPU kernel path
        df = df[stable].reset_index(drop=True)
        df = compute_emas(df, "code", self.source_col, [self.ema_span])
        ema_col = f"ema{self.ema_span}"
        df["pct_rank"] = grouped_rolling_rank_pct(
            df, "code", ema_col, self.cfg.window, self.cfg.min_obs)
        out = df[["code", "date"]].copy()
        out["value"] = df[ema_col].astype("float64")
        out["pct_rank"] = df["pct_rank"].astype("float64")
        out["sec_type"] = np.int16(self.sec_type_code)
        out["risk_type"] = np.int16(self.type_code)
        out["risk_sub_type"] = np.int16(self.sub_type_code)
        return out[list(config.OUT_COLUMNS)]
