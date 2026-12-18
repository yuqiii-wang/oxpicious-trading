"""analysis.smallcap_rotation.compute — the series builder.

Whole-frame pandas (cudf-first): one wide close frame → returns → the
composite / comparator / excess columns → the crowd gauge join + its
trailing percentile rank → the forward excess columns → the spread
study (2026-12-17: the ROLLING-window gaps vs BOTH comparators, the
rot20 rolls, the comparators' forward returns, their shock z-scores).
TWO comparators since the 2026-12-17 study (user-directed "should
study small cap vs large cap, and small cap vs broadmarket index") —
config.COMPARATORS walks the two column families with identical
whole-frame ops; no per-group loops. The ONE host boundary is the
per-row ``theme_members`` string, built at the WRITE boundary
(``__main__``) from the contributing-members bool matrix this module
returns beside the frame — object columns never enter the compute
frame (the cudf-dtypes contract).

The compute is deliberately FULL-FRAME every run (~1700 rows): the
forward excess needs future rows and the cumulative curves are
horizon-invariant, so a trailing re-derive is free and deterministic.
"""
import numpy as np
import pandas as pd

from _common.df_utils import grouped_rolling_rank_pct, safe_columns

from analysis.smallcap_rotation import config


class RotationSeriesBuilder:
    """closes + crowd gauge -> the study series frame (one row per
    date where the composite and BOTH comparators' returns exist)."""

    def build(
        self,
        closes: pd.DataFrame,
        crowd: pd.DataFrame,
        members: list[str],
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        """Returns (out_frame, contributing_mask).

        out_frame: config.OUT_COLUMNS (minus the ``theme_members``
        string — the caller materializes it from the mask), indexed by
        date (datetime64[us]).
        contributing_mask: bool frame (date x member code) — True where
        that member's return entered that day's composite mean.
        """
        wide = closes.pivot(index="date", columns="code", values="close").sort_index()
        rets = wide.pct_change(fill_method=None)

        # ONE metadata transfer — never per-code `c in rets.columns`
        # probes (the cudf-dtypes membership rule).
        present = set(safe_columns(rets))
        member_cols = [c for c in members if c in present]
        comparator_codes = [code for _, code in config.COMPARATORS]
        missing = [c for c in comparator_codes if c not in present]
        if missing:
            raise ValueError(
                f"comparator {missing[0]} has no closes in the source")
        if not member_cols:
            raise ValueError(
                f"theme {config.THEME_INDUSTRY_ID} resolved no member closes")

        member_rets = rets[member_cols]
        theme_ret = member_rets.mean(axis=1)
        theme_n = member_rets.notna().sum(axis=1)

        keep = theme_ret.notna()
        for code in comparator_codes:
            keep &= rets[code].notna()
        out = pd.DataFrame({"theme_ret": theme_ret.where(keep)}).loc[keep].copy()
        out["theme_n"] = theme_n.loc[keep].astype("int64")

        ann = np.sqrt(config.TRADING_DAYS_PER_YEAR)

        # Per-comparator column families (whole-frame ops each): the
        # daily return + excess, the 20-row realized vol, the forward
        # excess / own-forward columns, the rolling spread + rot20 roll,
        # and the shock z (the crowd x shock study's conditioning raw
        # quantity; the +/-2.0 significance threshold lives with the
        # bucketing, in the shock_crowd view).
        theme_curve = (1.0 + out["theme_ret"].fillna(0.0)).cumprod()
        log_theme = np.log1p(out["theme_ret"].fillna(0.0))
        for stem, code in config.COMPARATORS:
            comp_ret = rets[code].loc[keep]
            out[f"{stem}_ret"] = comp_ret
            out[f"rel_ret_{stem}"] = out["theme_ret"] - comp_ret
            out[f"{stem}_vol_20"] = comp_ret.rolling(config.VOL_WINDOW).std() * ann
            comp_curve = (1.0 + comp_ret.fillna(0.0)).cumprod()
            for h in config.FWD_HORIZONS:
                out[f"fwd_excess_{stem}_{h}"] = (
                    theme_curve.shift(-h) / theme_curve - 1.0
                    - (comp_curve.shift(-h) / comp_curve - 1.0)
                )
            for h in config.FWD_OWN_HORIZONS:
                out[f"fwd_{stem}_{h}"] = comp_curve.shift(-h) / comp_curve - 1.0
            out[f"spread_{stem}"] = (
                np.exp(log_theme.rolling(config.SPREAD_WINDOW_ROWS).sum())
                - np.exp(
                    np.log1p(comp_ret.fillna(0.0))
                    .rolling(config.SPREAD_WINDOW_ROWS)
                    .sum()
                )
            ) * 100.0
            out[f"rot20_{stem}"] = out[f"rel_ret_{stem}"].rolling(
                config.ROT_WINDOW).sum()
            out[f"{stem}_z"] = comp_ret / comp_ret.rolling(
                config.Z_WINDOW, min_periods=60).std()

        # The crowd gauge rides its own date axis; a date without a
        # defined crowdedness row keeps NULL gauge columns. The pool is
        # the LARGE-CAP index (config.LARGE_CAP_CODE) — the same pool
        # whose crowding the rotation study measures.
        crowd_s = crowd["score_ma5"].reindex(out.index)
        out["crowd_large"] = crowd_s
        pct = grouped_rolling_rank_pct(
            crowd_s.dropna().to_frame("score_ma5").assign(_g=np.int64(1)),
            "_g", "score_ma5",
            window=config.PCT_WINDOW, min_periods=config.MIN_PCT_OBS,
        ).reindex(out.index)
        out["crowd_large_pct"] = pct
        out["is_crowd_event"] = (pct.fillna(-1.0) >= config.EVENT_PCT) & pct.notna()

        contributing = member_rets.notna().loc[keep].reset_index()
        return out.reset_index(), contributing
