"""mfi — the Money Flow Index family (analysis.analysis_signals.engines.
signal_families.money_flow.mfi, 2026-12-07).

The ma-spread money_flow step's MFI (analysis.mov_ave_money_flow —
100 * P / (P + Ng), P / Ng the window's turnover on days the typical
price rose / fell: Quong & Soudack 1989's volume-weighted RSI, the
"R SI with volume") as rule cells. MFI < 20..30 = money flowing OUT at
an extreme (the washed-out capitulation), > 70..80 = money flowing IN at
an extreme (the exhausted top) — but a FIXED level either never triggers
or triggers constantly, so the bars are PER-CODE ADAPTIVE percentile
quantiles (the mov_rsi convention).

  mfi{14,10}_{1,2,3,5}pct  the nested tail grid — BUY below the code's
                           own bottom-tail quantile over its trailing 10y
                           (the money-flow capitulation), SELL above the
                           top tail (exit timing); the deepest claim
                           counts once
  mfi{14,10}_fswing        the Wilder failure swing (the mov_rsi canon
                           study's graduate, on the MFI): trough, bounce
                           high, a re-dip that HOLDS above the trough,
                           the first cross back above the bounce high —
                           BUY-only, riding the family's widest (5%) tail
                           breach episodes
  mfi14_div                the price / MFI divergence — BUY a price
                           LOWER low whose MFI holds HIGHER (money no
                           longer leaving at the new low), SELL a price
                           HIGHER high whose MFI is LOWER (the RSI
                           divergence axis the RSI study measured OUT —
                           recorded here as the money-flow reading,
                           judged by its own cells)

Windows 14 (the creators' and every platform's default) and 10. OHLCV
needs: turnover only — a close + turnover source computes the family.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import (
    grouped_rolling_quantile,
    grouped_shift,
    host_array,
)

from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.rule_base import Candidate
from analysis.analysis_signals.engines.signal_families.money_flow._base import (
    MoneyFlowEntry,
)
from analysis.analysis_signals.engines.signal_families.mov_rsi.engine import (
    _fswing_scan,
)
from analysis.trends import REENTRY_EXIT_DAYS


class MfiEntry(MoneyFlowEntry):
    """mfi — one entry: the (window, tail pct) grid + the failure swing
    + the divergence. Universe: the requested codes with turnover-bearing
    money-flow rows."""

    FAMILY = "mfi"
    PACKAGE = "money_flow"
    SUB_TYPES = (
        tuple(f"mfi{w}_{p}pct"
              for w in cfg.MFI_ENTRY_WINDOWS for p in cfg.MFI_TAIL_PCTS)
        + tuple(f"mfi{w}_fswing" for w in cfg.MFI_FSWING_WINDOWS)
        + ("mfi14_div",)
    )
    # the divergence's reading window (the creators' default)
    DIV_WINDOW = 14

    def run(self, frame: pd.DataFrame) -> tuple[list[dict], list[dict]]:
        rules: list[dict] = []
        history: list[dict] = []
        if frame.empty:
            return rules, history
        for w in cfg.MFI_ENTRY_WINDOWS:
            r, h = self._tail_window(frame, w)
            rules.extend(r)
            history.extend(h)
        for w in cfg.MFI_FSWING_WINDOWS:
            r, h = self._fswing_window(frame, w)
            rules.extend(r)
            history.extend(h)

        # ---- the divergence ----------------------------------------------
        col = f"mfi_{self.DIV_WINDOW}"
        cols = self.attach_divergence(frame, col, cfg.MFI_DEPTH_SCALE, "mfi")
        r, h = self.run_divergence(
            frame, f"mfi{self.DIV_WINDOW}_div", col, cols,
            depth_unit=f"{cfg.MFI_DEPTH_SCALE:g} mfi points",
            bar_def={"kind": "divergence", "reading": col,
                     "pivot_half_width": cfg.DIV_PIVOT_HALF_WIDTH,
                     "max_pivot_gap": cfg.DIV_MAX_PIVOT_GAP},
            extra_params={"window": self.DIV_WINDOW,
                          "value_unit": "mfi points"},
        )
        rules.extend(r)
        history.extend(h)
        return rules, history

    def _tail_window(self, frame: pd.DataFrame, w: int,
                     ) -> tuple[list[dict], list[dict]]:
        """The nested tail grid of one MFI window (the mov_rsi
        convention): per-code adaptive trailing-10y quantile bars
        shifted one row, widest-first carving."""
        col = f"mfi_{w}"
        mfi = frame[col].astype("float64")
        keys = ["code"]
        bars: dict[int, tuple[pd.Series, pd.Series]] = {}
        for pct in sorted(cfg.MFI_TAIL_PCTS):
            q = pct / 100.0
            frame[f"_mfi{w}_bar_b{pct}"] = grouped_shift(
                frame.assign(_raw=grouped_rolling_quantile(
                    frame, keys, col, cfg.MFI_BAR_WINDOW_DAYS,
                    cfg.MFI_BAR_MIN_PERIODS, q,
                )), keys, ["_raw"], out_names=["_s"], periods=1,
            )["_s"]
            frame[f"_mfi{w}_bar_s{pct}"] = grouped_shift(
                frame.assign(_raw=grouped_rolling_quantile(
                    frame, keys, col, cfg.MFI_BAR_WINDOW_DAYS,
                    cfg.MFI_BAR_MIN_PERIODS, 1.0 - q,
                )), keys, ["_raw"], out_names=["_s"], periods=1,
            )["_s"]
            bars[pct] = (frame[f"_mfi{w}_bar_b{pct}"],
                         frame[f"_mfi{w}_bar_s{pct}"])

        deeper_buy = pd.Series(False, index=frame.index, dtype="bool")
        deeper_sell = pd.Series(False, index=frame.index, dtype="bool")
        rules: list[dict] = []
        history: list[dict] = []
        for pct in sorted(cfg.MFI_TAIL_PCTS):
            bar_b, bar_s = bars[pct]
            buy_deep = (mfi < bar_b).fillna(False)
            sell_deep = (mfi > bar_s).fillna(False)
            common = {
                "k": REENTRY_EXIT_DAYS,
                "value_col": col,
                "depth_factor": 0.5,
                "extra_params": {
                    "window": w,
                    "value_unit": "mfi points",
                    "bar_def": {
                        "kind": "rolling_quantile",
                        "tail_pct": pct,
                        "window_days": cfg.MFI_BAR_WINDOW_DAYS,
                        "shift": 1,
                    },
                },
            }
            r_buy, h_buy = self.run_cells(
                frame, f"mfi{w}_{pct}pct", "buy",
                [Candidate(
                    key=f"tail{pct}",
                    mask=buy_deep & ~deeper_buy,
                    reference=bar_b,
                    depth=(bar_b - mfi) / cfg.MFI_DEPTH_SCALE,
                )],
                **common,
            )
            r_sell, h_sell = self.run_cells(
                frame, f"mfi{w}_{pct}pct", "sell",
                [Candidate(
                    key=f"tail{pct}",
                    mask=sell_deep & ~deeper_sell,
                    reference=bar_s,
                    depth=(mfi - bar_s) / cfg.MFI_DEPTH_SCALE,
                )],
                **common,
            )
            rules.extend(r_buy)
            rules.extend(r_sell)
            history.extend(h_buy)
            history.extend(h_sell)
            deeper_buy = deeper_buy | buy_deep
            deeper_sell = deeper_sell | sell_deep
        return rules, history

    def _fswing_window(self, frame: pd.DataFrame, w: int,
                       ) -> tuple[list[dict], list[dict]]:
        """The Wilder failure swing on MFI(w), BUY-only, inside the
        family's widest-tail breach episodes (the mov_rsi pattern scan
        verbatim — the shared host-numpy core)."""
        col = f"mfi_{w}"
        mfi = frame[col].astype("float64")
        keys = ["code"]
        frame[f"_mfi{w}_fs_bar"] = grouped_shift(
            frame.assign(_raw=grouped_rolling_quantile(
                frame, keys, col, cfg.MFI_BAR_WINDOW_DAYS,
                cfg.MFI_BAR_MIN_PERIODS,
                cfg.MFI_FSWING_TAIL_PCT / 100.0,
            )), keys, ["_raw"], out_names=["_s"], periods=1,
        )["_s"]
        breach = (mfi < frame[f"_mfi{w}_fs_bar"]).fillna(False)

        # -- the host boundary: the sequential pattern scan (the mov_rsi
        # failure-swing engine's layout) -----------------------------------
        codes = host_array(frame["code"])
        mfi_np = host_array(mfi)
        breach_np = host_array(breach).astype(bool)
        bnd = np.flatnonzero(np.r_[True, codes[1:] != codes[:-1]])
        bnd = np.r_[bnd, len(codes)]
        val = np.zeros(len(frame))
        ref = np.zeros(len(frame))
        dps = np.zeros(len(frame))
        for i in range(len(bnd) - 1):
            s, e = int(bnd[i]), int(bnd[i + 1])
            tv, tr, td = _fswing_scan(mfi_np[s:e], breach_np[s:e],
                                      REENTRY_EXIT_DAYS)
            pos = np.flatnonzero(tv)
            if len(pos):
                val[s + pos] = tv[pos]
                ref[s + pos] = tr[pos]
                dps[s + pos] = td[pos]
        frame[f"_mfi{w}_fs_val"] = val
        frame[f"_mfi{w}_fs_ref"] = ref
        frame[f"_mfi{w}_fs_dp"] = dps

        return self.run_cells(
            frame, f"mfi{w}_fswing", "buy",
            [Candidate(
                key="fswing",
                mask=(frame[f"_mfi{w}_fs_val"] != 0.0).fillna(False),
                reference=frame[f"_mfi{w}_fs_ref"],
                depth=frame[f"_mfi{w}_fs_dp"],
            )],
            k=REENTRY_EXIT_DAYS,
            value_col=col,
            depth_factor=0.5,
            extra_params={
                "pattern": "wilder_failure_swing",
                "window": w,
                "value_unit": "mfi points",
                "bar_def": {
                    "kind": "rolling_quantile",
                    "tail_pct": cfg.MFI_FSWING_TAIL_PCT,
                    "window_days": cfg.MFI_BAR_WINDOW_DAYS,
                    "shift": 1,
                },
                "trough_window": cfg.RSI_FSWING_TROUGH_WINDOW,
                "bounce_window": cfg.RSI_FSWING_BOUNCE_WINDOW,
                "horizon": cfg.RSI_FSWING_HORIZON,
                "min_seg": cfg.RSI_FSWING_MIN_SEG,
            },
        )
