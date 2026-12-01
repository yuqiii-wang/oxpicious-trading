"""Internal yield band-break streak step for analysis.debt_analytics.

Band-BREAK excursion streaks of the ChinaBond yield series — one row
per excursion streak per (curve, tenor, period, pct_type) in
analysis.debt_yield_streaks: the valuation-streaks pattern
(analysis.pe_and_dividends.pe pct_bands + pct_streaks, itself the
mov_ave_high_low_pct_streaks pattern) applied to the yield LEVEL, fused
into one step — the month-anchored bands are computed IN-MEMORY and
never stored (unlike the PE card, the UI re-detects its shading from
the raw series, so the episodes carry their end-month band values and
are self-contained).

=======================================================================
  FINANCIAL SEMANTICS
=======================================================================

SERIES UNIVERSE — the treasury curve ('cgb', the config's cb_1y / 5y /
10y / 30y columns of stats.debt_treasury) plus every ChinaBond CREDIT
curve (stats.debt_credit_curve) at the standard tenors it publishes of
{1y, 3y, 5y, 10y} (NCD <= 1y, so 1y only). A (curve, tenor) pair with
no published rows simply produces no series.

BANDS — for each calendar month of a series' history, anchor the window
at the month's LAST published observation (the in-progress last month
anchors on its latest observation) and look back over a TRAILING window
of `period` observations (252 / 504 / 756 / 1260, min
yield_streaks_min_periods = 252):

    low  = pct-th percentile of the window's yields
    high = (100 - pct)-th percentile

for pct_type 1 / 5 / 10. Each banded day is tested against its OWN
month's band.

STREAK — a day is OUT-OF-BAND when its yield is ABOVE the month's high
or BELOW the low. A HIGH streak = the yield is stretched vs its own
trailing history (yields historically HIGH — the sell side of the bond
market); a LOW streak = compressed (yields historically LOW). An
excursion streak is the maximal consolidation of same-side
out-of-band observations where re-entries into the band of up to
yield_streaks_gap_tolerance (5) consecutive PUBLISHED observations are
bridged (they stay inside the span and count in day_count); a longer
in-band gap ends the streak, so does a side switch. start_date /
end_date bound the FIRST and LAST out-of-band rows; trailing in-band
observations are NOT part of the streak. Per-streak measures over the
whole span (bridged included): start/end/max/min value, day_count,
std_dev = population std (ddof=0) of day-over-day yield changes.

The SIDE is NOT stored — the API derives it by comparing end_value
against the END month's band legs (band_high / band_low carried on the
row; a streak never switches sides, so the end day's own-month band
decides exactly). Values and band legs are rounded to the table's
4-dp storage precision BEFORE classification, so the stored-vs-derived
side can never disagree (the pe_pct_streaks quantization rule).

NO STOCK-CALENDAR FILTER (unlike the PE streaks): the debt curves
publish per interbank session — the sources carry no ffilled holiday
rows — so spans / gap tolerance / day_count count PUBLISHED
observations, including the interbank make-up (调休) weekend sessions
the stock calendar does not have.

=======================================================================
  REBUILD SEMANTICS (episodes SHIFT — wholesale via the writer)
=======================================================================

Episodes shift when new data arrives (the last streak is open-ended;
trailing in-band observations may later become a bridged gap), so no
PK-coverage diff can maintain the table —
``DebtTableWriter.REPLACE_TABLES`` DELETE + COPY-rebuilds it on every
run (the pe_pct_streaks wholesale-rebuild precedent). This step is a
pure compute class per the pipeline convention: sources in, output
frame out; the writer owns the DB.

=======================================================================
  GPU / HOST BOUNDARY
=======================================================================

Layout per cudf-dtypes: the observation frame, its month keys, the
anchor detection (shift-compare), the band↔day merges and the final
assembly are whole-frame pandas on the cudf.pandas proxy; the trailing
percentiles run through the shared ``grouped_rolling_quantile`` (CPU
fallback — the accepted convention). The episode construction per
(period, pct_type) is the ONE sanctioned host-numpy boundary core: the
merged day×band frame is unwrapped once via ``host_array`` per combo,
the run-length / episode machinery is plain numpy (deterministic
dtypes, no proxied-array poisoning), and the per-streak aggregation
materializes through the REAL DataFrame ctor (the pe_pct_streaks
machinery verbatim, keyed on the small int ``series_code`` instead of
the (sec_type, code) string pair). The (curve, tenor) identity rides
host-side (``_SERIES_KEYS`` list) and joins back at the write boundary
— strings never enter the episode frames.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import host_array, grouped_rolling_quantile, safe_columns
from analysis.debt_analytics import config
from analysis.debt_analytics.data_definitions import YIELD_STREAKS_OUT_COLUMNS


class YieldStreaksStep:
    """Band-break excursion streaks of the ChinaBond yield series.

    ``curve`` — the treasury frame [date, cb_1y .. cb_30y] (the config's
    tenor columns, ``DebtSources.fetch_treasury_curve``); ``credit`` —
    the credit curves' long frame [curve, date, tenor, yield_pct]
    (``DebtSources.fetch_credit_curves``). Both are FULL-history frames
    — the trailing windows need up to 1260 prior observations per
    anchor."""

    def __init__(self, cfg: config.DebtAnalyticsConfig,
                 curve: pd.DataFrame, credit: pd.DataFrame) -> None:
        self.cfg = cfg
        self.curve = curve
        self.credit = credit

    def build(self) -> pd.DataFrame:
        """Compute every series' excursion streaks — a frame in
        YIELD_STREAKS_OUT_COLUMNS order (empty when no series has enough
        history)."""
        empty = pd.DataFrame(columns=YIELD_STREAKS_OUT_COLUMNS)
        obs, keys = self._observation_frame()
        if obs.empty:
            return empty
        episodes = self._excursion_streaks(obs)
        if episodes.empty:
            return empty
        return self._attach_series(episodes, keys)

    # -- series assembly -------------------------------------------------

    def _observation_frame(
        self,
    ) -> tuple[pd.DataFrame, list[tuple[str, int]]]:
        """The full-history yield observation frame [series_code, date,
        value] + its host-side (curve, tenor) key list.

        series_code is the SMALL int16 stand-in for the (curve, tenor)
        string pair — the frame-only label passenger (strings never ride
        the compute frame; they join back at ``_attach_series``). The
        treasury legs come off the wide frame column by column, the
        credit series off the long frame's (curve, tenor) groups; both
        drop NULL yields and sort by date."""
        keys: list[tuple[str, int]] = []
        parts: list[pd.DataFrame] = []

        def _add(key: tuple[str, int], obs: pd.DataFrame) -> None:
            """Register one series' observations under its int16 code."""
            code = len(keys)
            keys.append(key)
            v = obs.dropna(subset=["value"])
            if v.empty:
                return
            v = v.sort_values("date").reset_index(drop=True)
            v["series_code"] = np.int16(code)
            parts.append(v[["series_code", "date", "value"]])

        for col, tenor_code in self.cfg.yield_streaks_treasury_legs:
            _add((self.cfg.yield_streaks_curve, int(tenor_code)),
                 self.curve[["date", col]].rename(columns={col: "value"}))

        credit = self.credit
        if not credit.empty and "yield_pct" in safe_columns(credit):
            for (curve, tenor), grp in credit.groupby(
                    ["curve", "tenor"], sort=False):
                _add((str(curve), int(tenor)),
                     grp[["date", "yield_pct"]]
                     .rename(columns={"yield_pct": "value"}))

        if not parts:
            return pd.DataFrame(
                columns=["series_code", "date", "value"]), keys
        obs = pd.concat(parts, ignore_index=True)
        obs["_ym"] = (
            obs["date"].dt.year.astype("int64") * 100
            + obs["date"].dt.month.astype("int64")
        )
        return obs, keys

    # -- bands + episodes --------------------------------------------------

    def _excursion_streaks(self, obs: pd.DataFrame) -> pd.DataFrame:
        """Compute the excursion streaks of every (period, pct_type)
        combo over the whole observation frame.

        Bands: month-anchored trailing percentiles per series (the
        anchor detection is window-independent — one pass). Episodes:
        the host-numpy run-length machinery per combo (the module
        docstring's boundary). Returns the aggregated episode rows
        [series_code, period, pct_type, start/end dates, values, band
        legs, std_dev, day_count]; empty when no series breaks out."""
        out_cols = ["series_code", "period", "pct_type", "start_date",
                    "end_date", "start_value", "end_value", "max_value",
                    "min_value", "band_high", "band_low", "std_dev",
                    "day_count"]

        # ---- Month anchors: last observation row of each
        # (series, month) — rows are sorted, so a row is its month's
        # last observation iff the NEXT row changes series or month
        # (the final row always anchors; its shifted comparators are
        # NaN → ne() is True). The IN-PROGRESS last month anchors on
        # its latest observation — it re-anchors on every run.
        grp_changed = (
            obs["_ym"].ne(obs["_ym"].shift(-1))
            | obs["series_code"].ne(obs["series_code"].shift(-1))
        )
        anchor_pos = np.flatnonzero(host_array(
            grp_changed.fillna(True).astype(bool).to_numpy(dtype=bool)))
        if anchor_pos.size == 0:
            return pd.DataFrame(columns=out_cols)
        sc_anchor = host_array(obs["series_code"].to_numpy())[anchor_pos]
        ym_anchor = host_array(obs["_ym"].to_numpy())[anchor_pos]

        gap = self.cfg.yield_streaks_gap_tolerance
        min_periods = self.cfg.yield_streaks_min_periods
        frames: list[pd.DataFrame] = []
        for period in self.cfg.yield_streaks_periods:
            for pct in self.cfg.yield_streaks_pcts:
                # ---- Trailing percentiles at the anchors (one CPU
                # rolling-quantile pass per leg; NaN anchors = the
                # window is short of min_periods — the band does not
                # exist yet).
                low_v = host_array(grouped_rolling_quantile(
                    obs, "series_code", "value", window=period,
                    min_periods=min_periods, q=pct / 100.0,
                ).to_numpy())[anchor_pos]
                high_v = host_array(grouped_rolling_quantile(
                    obs, "series_code", "value", window=period,
                    min_periods=min_periods, q=(100 - pct) / 100.0,
                ).to_numpy())[anchor_pos]
                valid = ~(np.isnan(low_v) | np.isnan(high_v))
                if not valid.any():
                    continue
                band = pd.DataFrame({
                    "series_code": sc_anchor[valid],
                    "_ym": ym_anchor[valid],
                    # NUMERIC(8,4) target — round BEFORE classification
                    # (the stored-vs-derived side rule).
                    "band_high": np.round(high_v[valid], 4),
                    "band_low": np.round(low_v[valid], 4),
                })

                # ---- Each banded day joins its own month's band
                # (inner hash join on the int key pair).
                m = obs.merge(band, on=["series_code", "_ym"], how="inner")
                if m.empty:
                    continue
                m = m.sort_values(
                    ["series_code", "date"]).reset_index(drop=True)
                episodes = self._combo_episodes(m, period, pct, gap)
                if not episodes.empty:
                    frames.append(episodes)

        if not frames:
            return pd.DataFrame(columns=out_cols)
        return pd.concat(frames, ignore_index=True)[out_cols]

    def _combo_episodes(self, m: pd.DataFrame, period: int, pct: int,
                        gap: int) -> pd.DataFrame:
        """One combo's episode construction on the merged day×band
        frame ``m`` — the sanctioned host-numpy boundary (unwrap once,
        plain numpy run-length machinery, REAL-ctor materialization;
        the pe_pct_streaks machinery keyed on series_code)."""
        sc = host_array(m["series_code"].to_numpy())
        dates = host_array(m["date"].to_numpy())
        values = np.round(
            host_array(m["value"].to_numpy()).astype("float64"), 4)
        high_vals = np.round(
            host_array(m["band_high"].to_numpy()).astype("float64"), 4)
        low_vals = np.round(
            host_array(m["band_low"].to_numpy()).astype("float64"), 4)

        # ---- Side classification: +1 above band, -1 below, 0 in-band.
        n = len(m)
        side = np.zeros(n, dtype=np.int8)
        side[values > high_vals] = 1
        side[values < low_vals] = -1
        out = side != 0
        if not out.any():
            return pd.DataFrame()

        # ---- Series-group boundaries (contiguous after the sort) and
        # consecutive-in-band runs.
        gc = np.ones(n, dtype=bool)
        gc[1:] = sc[1:] != sc[:-1]
        grp = np.cumsum(gc)  # per-series group id
        reset = out | gc
        # np.array forces a WRITABLE copy — pandas ≥3 to_numpy()
        # returns a read-only view under CPU pandas (cudf.pandas
        # materializes writable).
        consec = np.array(
            pd.Series(reset).groupby(reset.cumsum()).cumcount(),
            dtype=np.int64,
        )
        consec[out] = 0

        # ---- Side of the most recent out-of-band row (ffill), masked
        # before the series' first out row so the fill never leaks
        # across series.
        pos_f = np.arange(n, dtype=np.float64)
        out_pos = np.where(out, pos_f, np.nan)
        first_out = np.array(
            pd.Series(out_pos).groupby(grp).transform("min"),
            dtype=np.float64,
        )
        last_side = np.array(
            pd.Series(
                np.where(out, side, np.nan).astype(np.float64)
            ).ffill(),
            dtype=np.float64,
        )
        has_open = out | (pos_f > first_out)  # NaN cmp -> False
        last_side[~has_open] = 0.0  # 0 = no open episode yet

        # ---- Episode continuity: gap_before = in-band run length
        # immediately before the row; prev_side = the previous row's
        # open-episode side. Both masked at series starts (a streak
        # never continues across series).
        gap_before = np.r_[gap + 1, consec[:-1].astype(np.int64)]
        gap_before[gc] = gap + 1
        prev_side = np.r_[0.0, last_side[:-1]]
        prev_side[gc] = 0.0
        cont_out = (
            out & (prev_side != 0) & (prev_side == side)
            & (gap_before <= gap)
        )
        new_ep = out & ~cont_out
        # Episode id: cumsum of break-events, scoped per series group
        # (the group baseline excludes a new_ep firing on the group's
        # own first row — see pe_pct_streaks).
        gcum = np.cumsum(new_ep)
        grp_start = host_array(
            pd.Series(
                (gcum - new_ep.astype(np.int64)).astype(np.float64)
            )
            .where(pd.Series(gc)).ffill().fillna(0.0)
            .to_numpy()
        ).astype(np.int64)
        ep_id = gcum - grp_start  # 1-based per-series episode ordinal

        # ---- Episode rows: out rows + bridged in-band rows.
        in_keep = (
            ~out & (last_side != 0) & (consec <= gap) & (ep_id > 0)
        )
        ep_rows = out | in_keep
        if not ep_rows.any():
            return pd.DataFrame()

        pos = np.arange(n, dtype=np.int64)
        sub = pd.DataFrame({
            "series_code": sc.astype(np.int16), "date": dates,
            "value": values, "band_high": high_vals, "band_low": low_vals,
            "ep_id": ep_id, "pos": pos, "is_out": out,
        })[ep_rows]
        # ---- Drop trailing in-band rows: a streak ends at its last
        # OUT-OF-BAND row (trailing in-band days are a candidate next
        # bridge, not part of the streak).
        gkey = [sub["series_code"], sub["ep_id"]]
        last_out_pos = (
            sub["pos"].where(sub["is_out"]).groupby(gkey)
            .transform("max")
        )
        sub = sub[sub["pos"] <= last_out_pos].copy()

        # ---- Per-streak measures (vectorized group ops; band legs
        # ride the END row — the side decider).
        g = sub.groupby(gkey, sort=False)
        first_pos = g["pos"].transform("min")
        last_pos = g["pos"].transform("max")
        # value of the first row / of the last row via masked group max
        # (avoids agg 'first'/'last' dispatch).
        sub["_start_value"] = (
            sub["value"].where(sub["pos"] == first_pos)
            .groupby(gkey).transform("max")
        )
        sub["_end_value"] = (
            sub["value"].where(sub["pos"] == last_pos)
            .groupby(gkey).transform("max")
        )
        sub["_band_high"] = (
            sub["band_high"].where(sub["pos"] == last_pos)
            .groupby(gkey).transform("max")
        )
        sub["_band_low"] = (
            sub["band_low"].where(sub["pos"] == last_pos)
            .groupby(gkey).transform("max")
        )
        # Population std (ddof=0) of within-streak yield diffs
        # (single-day streaks -> 0.00).
        dd = g["value"].diff()
        dd_cnt = dd.groupby(gkey).transform("count")
        dd_var = (
            (dd - dd.groupby(gkey).transform("mean")) ** 2
        ).groupby(gkey).transform("sum") / dd_cnt
        sub["_std"] = np.sqrt(dd_var.fillna(0.0))

        agg = sub.groupby(gkey, sort=False, as_index=False).agg(
            start_date=("date", "min"),
            end_date=("date", "max"),
            start_value=("_start_value", "max"),
            end_value=("_end_value", "max"),
            max_value=("value", "max"),
            min_value=("value", "min"),
            band_high=("_band_high", "max"),
            band_low=("_band_low", "max"),
            day_count=("pos", "count"),
            std_dev=("_std", "max"),
        )
        agg["period"] = np.int64(period)
        agg["pct_type"] = np.int64(pct)
        return agg

    # -- write-boundary assembly -------------------------------------------

    def _attach_series(
        self, episodes: pd.DataFrame,
        keys: list[tuple[str, int]],
    ) -> pd.DataFrame:
        """Join the (curve, tenor) identity back onto the episode rows
        and round to the table's storage precision."""
        lookup = pd.DataFrame({
            "series_code": np.arange(len(keys), dtype=np.int16),
            "curve": [k[0] for k in keys],
            "tenor": np.asarray([k[1] for k in keys], dtype=np.int16),
        })
        out = episodes.merge(lookup, on="series_code", how="inner")
        out = out.sort_values(
            ["curve", "tenor", "period", "pct_type", "start_date"],
        ).reset_index(drop=True)
        for c in ("start_value", "end_value", "max_value", "min_value",
                  "band_high", "band_low"):
            # NUMERIC(8,4) target — round at the boundary so the stored
            # precision matches the classification's quantization.
            out[c] = out[c].round(4)
        # NUMERIC(12,6) target.
        out["std_dev"] = out["std_dev"].round(6)
        out["day_count"] = out["day_count"].astype("int64")
        out["period"] = out["period"].astype("int64")
        out["pct_type"] = out["pct_type"].astype("int64")
        out["tenor"] = out["tenor"].astype("int64")
        return out[YIELD_STREAKS_OUT_COLUMNS]
