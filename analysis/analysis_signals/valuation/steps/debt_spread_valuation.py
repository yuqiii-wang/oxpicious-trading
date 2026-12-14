"""The debt spread valuation step (analysis.analysis_signals.valuation.steps.
debt_spread_valuation) — each ChinaBond curve x tenor series' spread and
cross-asset VALUATION TYPES + their own-history trailing percentile
ranks:

  valuation type 1 spread_treasury — credit yield minus the SAME-TENOR
    treasury yield, basis points, read verbatim from
    stats.debt_credit_curve.spread_pct (builds.bond's computation: a
    composite mean tenor's treasury leg is a bucket mean, which no
    tenor-column re-derivation reproduces — the source column is the
    definition). The cgb series has NO rows (spread to its own curve is
    degenerate).
  valuation type 2 spread_policy — yield minus the OMO policy step rate P
    (imported verbatim: PolicyBoundStep._observations / _step_rate —
    the 7D reverse-repo observations carried forward at most
    tender_carry_days, the overnight 1.25% riding the same observation
    set from the 2026-11-02 re-anchor), basis points.
  valuation type 5 bond_equity_premium — the REVERSE equity-bond premium
    (债股性价比, 2026-12-07): the series' raw yield minus the SSE
    Composite's (000001) earnings yield (100 / its analysis.pe PE), in
    basis points — the equity-bond premium read from the bond's side
    (HIGH = the bond cheap vs equities). Rows exist where BOTH the yield
    and the benchmark PE publish (inner merge on date).

The series registry IS the debt-analytics one —
``build_yield_observation_frame`` over the SAME config object the
policy-bound step ships with — so the gradient covers exactly the
curves the Short-Term Movs debt panel covers, keyed '<curve>_<tenor>'
('cgb_10y' shape; the tenor label decodes host-side from the small key
list via the label_dim mirror).

Layout per cudf-dtypes (the PolicyBoundStep boundary, reused): the
registry frame + the credit-spreads frame + the benchmark-PE frame
unwrap ONCE into REAL DataFrames (the boundary), everything downstream
stays real pandas/numba — the three ranks are WHOLE-FRAME grouped
passes through the shared kernel (``grouped_rolling_rank_pct``, the
policy-bound window imported from the debt config), the policy step is
ONE searchsorted gather, and the output materializes through the REAL
DataFrame ctor with the (curve, tenor) strings joined back from the
registry's key list. Dates stay datetime64[us] end to end (the
incremental key merge compares [us] on both sides)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import grouped_rolling_rank_pct, host_array, safe_columns
from _common.labels import CODE_MAPS

from analysis.debt_analytics.config import DebtAnalyticsConfig
from analysis.debt_analytics.steps.policy_bound import PolicyBoundStep
from analysis.debt_analytics.steps.roof_floor import (
    build_yield_observation_frame,
)

from analysis.analysis_signals.valuation import config

_EMPTY_OUT = pd.DataFrame(columns=["code", "date", "value", "pct_rank"])


class DebtSpreadValuationStep:
    """Computes the two spread metrics and the reverse premium over the
    shared series registry.

    ``curve`` / ``credit`` / ``omo_7d`` — the debt-analytics fetch
    frames (treasury wide, credit yields long, OMO observations).
    ``spreads`` — this package's credit-spreads fetch [curve, date,
    tenor, spread_pct]. ``benchmark_pe`` — the equity leg of the reverse
    premium, the SSE Composite's PE by date (this package's fetch,
    [date, pe]); unwrapped into the REAL boundary like the other frames.
    """

    def __init__(self, cfg: config.ValuationConfig,
                 curve: pd.DataFrame, credit: pd.DataFrame,
                 spreads: pd.DataFrame, omo_7d: pd.DataFrame,
                 benchmark_pe: pd.DataFrame) -> None:
        self.cfg = cfg
        self.debt_cfg: DebtAnalyticsConfig = cfg.debt
        self.curve = curve
        self.credit = credit
        self.spreads = spreads
        self.omo_7d = omo_7d
        self.benchmark_pe = benchmark_pe

    def build(self) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        """(spread_treasury_rows, spread_policy_rows,
        bond_equity_premium_rows) — [code, date, value, pct_rank] frames
        (the valuation type code is attached at assembly; cgb carries
        policy + premium rows). ONE row per published level — pct_rank
        is NaN inside the warm-up head. Empty frames when the sources
        are empty."""
        obs, keys = build_yield_observation_frame(
            self.debt_cfg, self.curve, self.credit)
        if obs.empty or not keys:
            return _EMPTY_OUT.copy(), _EMPTY_OUT.copy(), _EMPTY_OUT.copy()

        real_ctor = getattr(pd.DataFrame, "_fsproxy_slow", pd.DataFrame)
        w = self.cfg.debt_window
        min_obs = self.cfg.debt_min_obs

        # -- the host-side series identity (small key list) --------------
        tenor_label = CODE_MAPS["bond_tenor"]
        series_str = np.asarray(
            [f"{c}_{tenor_label[int(t)]}" for c, t in keys], dtype=object)
        series_pos = np.arange(len(keys), dtype=np.int64)

        # -- valuation type 2: spread to the policy step (policy-bound P) --
        policy = PolicyBoundStep(
            self.debt_cfg, self.curve, self.credit, self.omo_7d)
        obs_days, obs_rates = policy._observations()

        # -- unwrap ONCE: the registry obs -> the real working frame -----
        s_code = host_array(obs["series_code"].to_numpy())
        s_days = host_array(obs["date"].to_numpy())
        s_value = host_array(
            obs["value"].to_numpy(dtype=np.float64, na_value=np.nan))
        work = real_ctor({
            "series_code": np.asarray(s_code, dtype=np.int64),
            "date": s_days,
            "value": s_value,
        }).sort_values(["series_code", "date"]).reset_index(drop=True)

        work["_policy"] = PolicyBoundStep._step_rate(
            work["date"].to_numpy(dtype="datetime64[us]"),
            obs_days, obs_rates,
            np.timedelta64(self.debt_cfg.tender_carry_days, "D"))
        work["spread_bp"] = (work["value"] - work["_policy"]) * 100.0
        work["pct_rank"] = grouped_rolling_rank_pct(
            work, "series_code", "spread_bp", w, min_obs)
        policy_rows = self._materialize(
            real_ctor, work, series_str, series_pos)

        # -- valuation type 1: spread to treasury (the source column) ----
        sp = self.spreads
        if not sp.empty and "spread_pct" in safe_columns(sp):
            sp = sp.dropna(subset=["spread_pct"])
        if sp.empty:
            treasury_rows = _EMPTY_OUT.copy()
        else:
            # Attach the series code with ONE small-lookup merge (the
            # cuDF-native hash join; never a per-row dict walk), then
            # unwrap once into the real work frame.
            lookup = pd.DataFrame({
                "curve": [c for c, _ in keys],
                "tenor": [int(t) for _, t in keys],
                "series_code": series_pos,
            })
            merged = sp.merge(lookup, on=["curve", "tenor"], how="inner")
            sp_code = host_array(merged["series_code"].to_numpy())
            sp_days = host_array(merged["date"].to_numpy())
            sp_val = host_array(
                merged["spread_pct"].to_numpy(dtype=np.float64,
                                              na_value=np.nan))
            sp_work = real_ctor({
                "series_code": np.asarray(sp_code, dtype=np.int64),
                "date": sp_days,
                "spread_bp": sp_val * 100.0,  # pct points -> bp
            }).sort_values(["series_code", "date"]).reset_index(drop=True)
            sp_work["pct_rank"] = grouped_rolling_rank_pct(
                sp_work, "series_code", "spread_bp", w, min_obs)
            treasury_rows = self._materialize(
                real_ctor, sp_work, series_str, series_pos)

        # -- valuation type 5: the reverse premium vs the SSE Composite's
        #    earnings yield (the benchmark PE merged by date — BOTH merge
        #    sides REAL, the boundary's rule) ---------------------------
        bp = self.benchmark_pe
        if (bp.empty or "pe" not in safe_columns(bp)
                or bp["pe"].notna().sum() == 0):
            premium_rows = _EMPTY_OUT.copy()
        else:
            bp_days = host_array(bp["date"].to_numpy())
            bp_val = host_array(
                bp["pe"].to_numpy(dtype=np.float64, na_value=np.nan))
            ey = real_ctor({
                "date": bp_days,
                "ey_pct": 100.0 / np.asarray(bp_val, dtype=np.float64),
            }).dropna(subset=["ey_pct"])
            prem = work.merge(ey, on="date", how="inner")
            prem["premium_bp"] = (prem["value"] - prem["ey_pct"]) * 100.0
            prem["pct_rank"] = grouped_rolling_rank_pct(
                prem, "series_code", "premium_bp", w, min_obs)
            premium_rows = self._materialize(
                real_ctor, prem, series_str, series_pos,
                value_col="premium_bp")

        return treasury_rows, policy_rows, premium_rows

    @staticmethod
    def _materialize(real_ctor, work: pd.DataFrame, series_str: np.ndarray,
                     series_pos: np.ndarray,
                     value_col: str = "spread_bp") -> pd.DataFrame:
        """The work frame -> the output rows (read the kernel outputs
        back as host arrays — the boundary's exit side). ONE row per
        defined level (``value_col`` carries it): the trailing rank is
        NaN inside the warm-up head and rides along as NaN (NULL at the
        write boundary)."""
        w_code = work["series_code"].to_numpy(dtype=np.int64)
        w_days = work["date"].to_numpy()
        w_value = work[value_col].to_numpy(dtype=np.float64)
        w_rank = work["pct_rank"].to_numpy(dtype=np.float64)
        keep = np.isfinite(w_value)
        return real_ctor({
            "code": series_str[w_code[keep]],
            "date": w_days[keep],
            "value": w_value[keep],
            "pct_rank": w_rank[keep],
        })
