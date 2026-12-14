"""The FORECAST step (analysis.analysis_signals.valuation.steps.forward_extremes) — the rule
document's ``evaluation`` measured on one frame -> the
analysis_signals.valuation_performance DATED FORECAST RUNS.

THE RUN HISTORY IS A FORECAST MADE ON A HISTORY DATE (2026-12-07,
user-directed "the run history per date should have forecast to future
1,2,3,5y", then "remove legacy lookback implementation, the history run is
for on a history date to do forecast" and "ok to set empty if less than one
month"; 2026-12-06 "for evaluation, let do 1y, 2y, 3y, 5y forecast the
highs and lows" / "just evaluate the curve highs/lows even if it is based
on benchmark offset, rather than src underlying movement curves";
2026-12-07 "add another dim for underlying curve not pe no benchmark the
curve 1,2,3,5 year highs and lows"). Valuation does not trigger buy/sell —
a rule's reading has two SIDES — and every horizon is a forecast on TWO
TARGET curves:

  target 0 curve       the rule's OWN CURVE (a PE level with no
                       benchmark, a benchmark-offset spread — measured
                       alike). This is the primary target: the evidence
                       the rules panel shows.
  target 1 underlying  the security's UNDERLYING movement curve, NO
                       benchmark (never the PE; on debt the spread's
                       offset is never re-applied) — aligned onto the
                       curve's row grid by date.

  run      a date D of the rule's own curve — each month's LAST row, a
           month counting only once a later row exists (the newest month
           is still open — it becomes a run when the next month's first
           row lands). EVERY month end is a run.
  high/low the max / the min of the TARGET's level over the H GRID rows
           AFTER D (1y / 2y / 3y / 5y = 252 / 504 / 756 / 1260 rows), as
           a change vs the level AT D — a pct change of the level for a
           ratio curve / a price chain, a bp change for a spread / a raw
           yield / a premium. EACH TARGET in its own unit (the rule
           document's curve ``change_unit`` vs the underlying spec's —
           equal on every rule until 2026-12-07's premium rules, whose
           bp curve rides a pct-moving underlying on the equity arm).
           Realized once the H rows have elapsed; LIVE — the extremes so
           far — while fewer exist.
  days     SINCE THE MONTH END, HOW MANY ROWS to reach each extreme over
           the window time (2026-12-07, user-directed "split the window
           to show since monthly end, how many days to pass to reach
           max/min over the window time"): fwd_high_rows / fwd_low_rows
           are the grid-row offset AFTER D at which the target FIRST
           reaches the extreme (the first occurrence — ties keep the
           earliest; 1 = the very next row). NULL wherever the extreme
           is NULL. On a live window the offset is within the rows so
           far and can still move as rows arrive.
  empty    fewer than MIN_ROWS (21 = one month) grid rows after D: the
           run's fwd_high / fwd_low are NULL and fwd_rows the rows so
           far (user-directed "ok to set empty if less than one month").
  side     the side in force at D — the date's own trailing rank inside
           a side's zone (the rule document's ``side_zone``); NULL when
           neither (or the rank is still in its warm-up).

The zone-entry statistics the step measured before (each side's MATURED
entries and their count / mean / median / quartiles — a LOOK BACK at the
curve's past) were removed 2026-12-07 (user-directed "remove legacy
lookback implementation"): no measure looks back.

Layout per cudf-dtypes: the WHOLE-FRAME passes run on the GPU — the
underlying's left hash join onto the grid, the grouped shift that marks
each month's last row, per (horizon, target) one grouped rolling max +
min shifted back by H (the COMPLETE forward window) and the change vs
the date's level. ONE host core then evaluates every run: the complete
windows are the gathered rolling extremes; the LIVE windows (the newest
dates — fewer than H rows after them) come from a per-(code, target)
FULL-VALUE array passed to the host core, a suffix maximum / minimum
scan in numpy (exact, bit-stable: a window's extremes do not change when
its last row turns it from live to complete). The days-to-extreme
offsets ride the same host core: a complete window's FIRST arrival of
the extreme is a sliding-window gather (``sliding_window_view`` over the
code's values anchored at the month ends, ``nanargmax`` / ``nanargmin``
— the first occurrence of the same exact maximum the rolling agg stored);
a live window's arrival comes off a suffix first-occurrence scan of the
same arrays. No per-group dataframe compute."""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import (
    grouped_rolling_agg,
    grouped_shift,
    host_array,
)
from _common.labels import (
    VALUATION_HORIZON_CODE,
    VALUATION_SIDE_CODE,
    VALUATION_SUB_TYPE_CODE,
    VALUATION_TARGET_CODE,
)

from analysis.analysis_signals.valuation.rules import HORIZON_ROWS, ValuationRule

#: The run frame's column order — analysis_signals.valuation_performance's
#: columns minus the write boundary ones (rule_params, created_at).
OUT_COLUMNS = (
    "sec_type", "code", "valuation_type", "valuation_sub_type",
    "target", "date", "horizon", "side", "horizon_rows",
    "fwd_high", "fwd_high_rows", "fwd_low", "fwd_low_rows", "fwd_rows",
)

#: The frame's FLOAT8 columns (the write boundary's numeric set — NaN
#: becomes NULL: the forecast is EMPTY). The *_rows offsets are integral
#: counts carried as float (NaN = NULL) and cast to int at the boundary.
MEASURE_COLUMNS = ("fwd_high", "fwd_low", "fwd_high_rows", "fwd_low_rows")

#: The day-offset columns — float in the frame, a Python int (or None)
#: at the write boundary (the DB columns are INTEGER).
COUNT_MEASURE_COLUMNS = ("fwd_high_rows", "fwd_low_rows")

#: The run rows — each code's month ends with their positions, dates and
#: own rank, plus the COMPLETE-window forward extremes per (target,
#: horizon) (the shifted rolling max / min at the month-end row; NaN =
#: fewer than H rows follow the date — the host core reads those LIVE
#: windows off the full-value arrays).
_ME_COLUMNS = ("code", "pos", "date", "_rank")

#: The per-(code, target) FULL-VALUE arrays passed to the host core —
#: every grid value of the target (the LIVE forward windows are suffixes
#: of it; the COMPLETE windows' day-offset gathers read it through
#: ``sliding_window_view``). Replaces the 2026-12-07 first cut's
#: HORIZON_MAX tail once the offsets needed the whole array.
HORIZON_MAX = max(HORIZON_ROWS.values())

#: A target array in the host core: its first and last grid position, the
#: SUFFIX max / min scans (the extremes of the rows from each position up
#: to the curve's end — fmax / fmin, so a grid date the underlying lacks
#: never poisons them), its own values (the level AT a date) and the
#: FIRST-OCCURRENCE offsets of those suffix extremes (the smallest index
#: >= i whose value equals the suffix extreme at i; len = none).
_Tail = tuple[int, int, np.ndarray, np.ndarray, np.ndarray,
              np.ndarray, np.ndarray]

_EMPTY_OUT = pd.DataFrame(columns=list(OUT_COLUMNS))


class ForwardExtremesStep:
    """Measures one rule's dated forecast runs on one frame.

    ``rule`` — the GENERAL rule document (the forecast definition: the
    curve's change unit, horizons, the one-month minimum, the zone edge,
    the cheap end).
    ``frame`` — the scope's [code, date, value, pct_rank] rows, full
    history per code (the CURVE target + the dates' ranks).
    ``underlying`` — the scope's UNDERLYING movement frames
    [code, date, underlying] (the second target; None = forecast the
    curve target only). ``sec_type_code`` / ``valuation_type_code`` ride
    every output row.

    FAMILY-GENERIC (2026-12-08, the Signals Risks twin
    analysis.analysis_signals.risks' RisksForwardExtremesStep): every
    closed-vocabulary stamp rides a CLASS ATTRIBUTE — the four
    static.label_dim maps and the two output column names below carry
    the valuation defaults, and a subclass overrides them to re-stamp
    the SAME engine on its own vocabulary. The engine reads the rule
    document duck-typed (``evaluation`` + ``side_zone`` +
    ``sub_type_label``), never the concrete ValuationRule class."""

    #: the run frame's type-column names (the DB columns the frame
    #: projects onto): the valuation defaults; the risks twin overrides
    #: both to 'risk_type' / 'risk_sub_type'.
    TYPE_COLUMN = "valuation_type"
    SUB_TYPE_COLUMN = "valuation_sub_type"
    #: the closed-vocabulary stamps (the static.label_dim mirrors): the
    #: valuation defaults; the risks twin overrides all four.
    SUB_TYPE_CODE_MAP = VALUATION_SUB_TYPE_CODE
    HORIZON_CODE_MAP = VALUATION_HORIZON_CODE
    SIDE_CODE_MAP = VALUATION_SIDE_CODE
    TARGET_CODE_MAP = VALUATION_TARGET_CODE

    def __init__(self, rule: ValuationRule, frame: pd.DataFrame, *,
                 sec_type_code: int, valuation_type_code: int,
                 underlying: pd.DataFrame | None = None) -> None:
        self.rule = rule
        self.frame = frame
        self.underlying = underlying
        self.sec_type_code = sec_type_code
        self.valuation_type_code = valuation_type_code

    @classmethod
    def _out_columns(cls) -> tuple[str, ...]:
        """The run frame's column order — OUT_COLUMNS with this
        subclass's two type-column names."""
        return (
            "sec_type", "code", cls.TYPE_COLUMN, cls.SUB_TYPE_COLUMN,
            "target", "date", "horizon", "side", "horizon_rows",
            "fwd_high", "fwd_high_rows", "fwd_low", "fwd_low_rows",
            "fwd_rows",
        )

    def build(self) -> pd.DataFrame:
        """The OUT_COLUMNS-ordered run rows — one per (code, target,
        horizon, month end): every completed month of every code is a
        run. Empty when the frame holds no completed month."""
        if self.frame.empty:
            return pd.DataFrame(columns=list(self._out_columns()))
        df = self.frame.sort_values(["code", "date"]).reset_index(drop=True)
        # the UNDERLYING movement curve aligned onto the curve's row
        # grid — one left hash join on (code, date); a curve date the
        # underlying lacks reads null there
        if self.underlying is not None and not self.underlying.empty:
            df = df.merge(
                self.underlying.rename(
                    columns={"underlying": "_tunder"}),
                on=["code", "date"], how="left")
            # a hash join may reorder — re-stabilize the grid order the
            # grouped passes below rely on
            df = df.sort_values(["code", "date"]).reset_index(drop=True)
        else:
            df["_tunder"] = np.nan
        df["_tcurve"] = df["value"]
        # month keys as year * 12 + month (cudf-safe — never to_period)
        df["_month"] = df["date"].dt.year * 12 + df["date"].dt.month
        # the per-code row counts — merged BEFORE the grid takes its
        # final index, so the run rows below and the frame share ONE
        # RangeIndex
        sizes = df.groupby("code", sort=False).size()
        df = df.merge(sizes.rename("_n").reset_index(), on="code", how="left")
        df = df.sort_values(["code", "date"]).reset_index(drop=True)
        df["pos"] = df.groupby("code", sort=False).cumcount()

        # -- THE RUNS: a month's last row, counted only once a later row
        #    exists (the newest month is still open) ---------------------
        df = grouped_shift(
            df, "code", ["_month"], ["_next_month"], periods=-1, sort=False)
        me_mask = df["_next_month"].notna() & (df["_next_month"] != df["_month"])
        month_ends = df.loc[me_mask, ["code", "pos", "date", "pct_rank"]].rename(
            columns={"pct_rank": "_rank"})
        if month_ends.empty:
            return pd.DataFrame(columns=list(self._out_columns()))

        # -- the per-(code, target) FULL-VALUE frames for the host core:
        #    every grid value — the LIVE windows' suffix scans and the
        #    COMPLETE windows' first-arrival gathers both read them
        targets: list[tuple[int, str]] = [
            (self.TARGET_CODE_MAP["curve"], "_tcurve")]
        if bool(df["_tunder"].notna().any()):
            targets.append((self.TARGET_CODE_MAP["underlying"], "_tunder"))

        real_ctor = getattr(pd.DataFrame, "_fsproxy_slow", pd.DataFrame)
        tails: dict[int, pd.DataFrame] = {}
        for target_code, col in targets:
            t = df.loc[:, ["code", "pos", col]].rename(
                columns={col: "_val"})
            tails[target_code] = real_ctor({
                "code": np.asarray(host_array(
                    t["code"].to_numpy()), dtype=object),
                "target": np.full(len(t), target_code, dtype=np.int16),
                "pos": host_array(t["pos"].to_numpy()).astype(np.int64),
                "_val": host_array(
                    t["_val"].to_numpy(dtype=np.float64, na_value=np.nan)),
            })

        # -- the COMPLETE forward windows, per (horizon, target) ----------
        # each target is stated in ITS OWN change unit: the curve target
        # rides the rule's ``change_unit``, the underlying its spec's
        # (equal on every rule that predates 2026-12-07's premium rules —
        # the equity-bond premium is the first bp-curve / pct-underlying
        # combination)
        spec = self.rule.evaluation
        curve_code = self.TARGET_CODE_MAP["curve"]
        underlying_unit = spec.underlying.change_unit
        for horizon_label, rows_n in spec.horizons_rows.items():
            h = int(rows_n)
            horizon_code = self.HORIZON_CODE_MAP[horizon_label]
            for target_code, col in targets:
                unit = (spec.change_unit if target_code == curve_code
                        else underlying_unit)
                # the forward window: the H-row trailing max / min at row
                # t+H covers [t+1, t+H] — shifted back onto the date t;
                # NaN on the last H rows of a code (the window is LIVE —
                # the host core reads it off the tail). min_periods=1: a
                # grid date the underlying lacks never blanks the window
                df["_rmax"] = grouped_rolling_agg(
                    df, "code", col, h, min_periods=1, agg="max",
                    sort=False)
                df["_rmin"] = grouped_rolling_agg(
                    df, "code", col, h, min_periods=1, agg="min",
                    sort=False)
                df = grouped_shift(
                    df, "code", ["_rmax", "_rmin"], ["_hi", "_lo"],
                    periods=-h, sort=False)
                if unit == "pct":
                    # a zero level (e.g. a real reported zero margin
                    # balance) has no defined % change — mask <= 0 to NaN
                    # so division yields NaN cleanly instead of inf
                    base = df[col].where(df[col] > 0.0)
                    df["_fhi"] = (df["_hi"] / base - 1.0) * 100.0
                    df["_flo"] = (df["_lo"] / base - 1.0) * 100.0
                else:
                    df["_fhi"] = df["_hi"] - df[col]
                    df["_flo"] = df["_lo"] - df[col]
                # the COMPLETE-window extremes at the run rows (the CHANGE
                # vs the level AT the date)
                fn = f"_fwd{target_code}_{horizon_code}"
                month_ends[fn + "h"] = df.loc[month_ends.index, "_fhi"]
                month_ends[fn + "l"] = df.loc[month_ends.index, "_flo"]
            df = df.drop(columns=["_rmax", "_rmin", "_hi", "_lo",
                                  "_fhi", "_flo"])

        # -- the HOST core: every run of every code -------------------------
        me_cols = list(_ME_COLUMNS) + [
            c for c in month_ends.columns if c.startswith("_fwd")]
        me_host = real_ctor(
            {c: host_array(month_ends[c].to_numpy()) for c in me_cols})
        out = self._evaluate(
            me_host, tails,
            tuple(target_code for target_code, _ in targets), self.rule)
        n = len(out["date"])
        return real_ctor({
            "sec_type": np.full(n, self.sec_type_code, dtype=np.int16),
            **out,
            self.TYPE_COLUMN: np.full(n, self.valuation_type_code,
                                      dtype=np.int16),
            self.SUB_TYPE_COLUMN: np.full(
                n, self.SUB_TYPE_CODE_MAP[self.rule.sub_type_label],
                dtype=np.int16),
        })[list(self._out_columns())]

    # -- the host core -------------------------------------------------------

    @classmethod
    def _evaluate(cls, me: pd.DataFrame, tails: dict[int, pd.DataFrame],
                  target_order: tuple[int, ...],
                  rule: ValuationRule) -> dict[str, np.ndarray]:
        """Every run (month end) of every code -> the run columns
        (OUT_COLUMNS minus the three constant label columns).

        ``me`` — the run rows [code, pos, date, _rank, _fwd<t>_<h>h,
        _fwd<t>_<h>l ...]: the COMPLETE-window forward extremes per target
        x horizon (NaN = fewer than H rows follow the date, or no usable
        value in the window); ``tails`` — the per-target [code, target,
        pos, _val] frames of each code's FULL grid values (the LIVE
        windows' suffix scans + the COMPLETE windows' first-arrival
        gathers); ``target_order`` — the targets in output order. Both
        REAL frames; the loop walks run rows of plain numpy, never a cudf
        frame.

        Per run row and (target, horizon): a COMPLETE window (>= H rows
        after the date) takes the gathered rolling extremes + the
        precomputed first-arrival offsets; a LIVE one (fewer) the full
        array's suffix after the date — the extremes so far + the first
        offset within them; either is left EMPTY (NaN) below the rule's
        ``min_rows``."""
        spec = rule.evaluation
        mes = me.sort_values(["code", "pos"], kind="stable")
        mcode = mes["code"].to_numpy()
        mpos = mes["pos"].to_numpy().astype(np.int64)
        mdate = host_array(mes["date"].to_numpy())
        mrank = host_array(mes["_rank"].to_numpy()).astype(np.float64)

        # the complete-window forward columns, keyed (target, horizon)
        fwd_cols: dict[tuple[int, int], tuple[np.ndarray, np.ndarray]] = {}
        for cname in mes.columns:
            if not cname.startswith("_fwd"):
                continue
            body = cname[4:]
            t_code, h_code = body[:-1].split("_")
            arr = host_array(mes[cname].to_numpy()).astype(np.float64)
            key = (int(t_code), int(h_code))
            hi_arr, lo_arr = fwd_cols.get(key, (None, None))
            fwd_cols[key] = (arr, lo_arr) if body[-1] == "h" else (hi_arr, arr)

        # the per-(code, target) full arrays: (start_pos, last_pos, suffix
        # max, suffix min, the values, the suffix extremes' first-arrival
        # offsets)
        tail_info: dict[tuple[str, int], _Tail] = {}
        for target_code, tdf in tails.items():
            if tdf.empty:
                continue
            tcode = tdf["code"].to_numpy()
            tpos = tdf["pos"].to_numpy().astype(np.int64)
            tval = host_array(
                tdf["_val"].to_numpy(dtype=np.float64, na_value=np.nan))
            new_c = np.ones(len(tdf), dtype=bool)
            new_c[1:] = tcode[1:] != tcode[:-1]
            t_starts = np.flatnonzero(new_c)
            t_ends = np.append(t_starts[1:], len(tdf))
            for s, e in zip(t_starts, t_ends, strict=True):
                vals = tval[s:e]
                sfx_hi = np.fmax.accumulate(vals[::-1])[::-1]
                sfx_lo = np.fmin.accumulate(vals[::-1])[::-1]
                # the FIRST index >= i whose value equals the suffix
                # extreme at i (a NaN never equals — the scans skip the
                # grid dates the underlying lacks); len(vals) = none
                n_vals = len(vals)
                nxt_hi = ForwardExtremesStep._first_at_or_after(
                    vals == sfx_hi, n_vals)
                nxt_lo = ForwardExtremesStep._first_at_or_after(
                    vals == sfx_lo, n_vals)
                tail_info[(str(tcode[s]), int(target_code))] = (
                    int(tpos[s]), int(tpos[e - 1]), sfx_hi, sfx_lo, vals,
                    nxt_hi, nxt_lo)

        side_zone: dict[int, tuple[float, float]] = {
            cls.SIDE_CODE_MAP[label]: rule.side_zone(label)
            for label in cls.SIDE_CODE_MAP}
        horizons: list[tuple[int, int]] = [
            (cls.HORIZON_CODE_MAP[label], int(h))
            for label, h in spec.horizons_rows.items()]
        min_rows = int(spec.min_rows)
        change_unit = spec.change_unit
        underlying_unit = spec.underlying.change_unit
        curve_code = cls.TARGET_CODE_MAP["curve"]

        # the COMPLETE windows' first-arrival offsets, per (target,
        # horizon), aligned with the run rows: a sliding-window gather of
        # the code's full values anchored at the month ends — the FIRST
        # occurrence of the exact maximum / minimum the rolling agg
        # stored (a NaN never equals, so a grid date the underlying lacks
        # is skipped). Only the finite-extreme rows are gathered (an
        # all-NaN window has no arrival); the rest stay NaN.
        days_cols: dict[tuple[int, int], tuple[np.ndarray, np.ndarray]] = {}
        for (t_code, h_code), (hi_arr, _lo_arr) in fwd_cols.items():
            h_rows = int(dict(horizons)[h_code])
            hi_days = np.full(len(mes), np.nan)
            lo_days = np.full(len(mes), np.nan)
            cand = np.isfinite(hi_arr)
            if not cand.any():
                days_cols[(t_code, h_code)] = (hi_days, lo_days)
                continue
            for cde in np.unique(mcode[cand]):
                rows_idx = np.flatnonzero(cand & (mcode == cde))
                tail = tail_info.get((str(cde), t_code))
                if tail is None:
                    continue
                vals = tail[4]
                if len(vals) < h_rows:
                    continue
                windows = np.lib.stride_tricks.sliding_window_view(
                    vals, h_rows)[mpos[rows_idx] + 1]
                hi_days[rows_idx] = np.nanargmax(windows, axis=1) + 1
                lo_days[rows_idx] = np.nanargmin(windows, axis=1) + 1
            days_cols[(t_code, h_code)] = (hi_days, lo_days)

        col: dict[str, list] = {name: [] for name in cls._out_columns()
                                if name not in ("sec_type", cls.TYPE_COLUMN,
                                                cls.SUB_TYPE_COLUMN)}
        for k in range(len(mes)):
            cde = str(mcode[k])
            m = int(mpos[k])
            r = float(mrank[k])
            # the side in force on the date (its own rank inside a zone)
            side: int | None = None
            if np.isfinite(r):
                for side_code, (z_lo, z_hi) in side_zone.items():
                    if z_lo <= r <= z_hi:
                        side = side_code
                        break
            for target_code in target_order:
                tail = tail_info.get((cde, target_code))
                rows_after = (tail[1] - m) if tail is not None else 0
                # the target's own change unit (see build(): equal on
                # every pre-premium rule)
                unit = (change_unit if target_code == curve_code
                        else underlying_unit)
                # the date's LIVE window — the extremes over ALL the rows
                # after it, shared by every horizon not fully elapsed
                live_hi_lo: tuple[float, float] = (
                    ForwardExtremesStep._suffix(tail, m, unit)
                    if 0 <= rows_after < HORIZON_MAX else (np.nan, np.nan))
                live_days: tuple[float, float] = (
                    ForwardExtremesStep._suffix_days(tail, m)
                    if 0 <= rows_after < HORIZON_MAX else (np.nan, np.nan))
                for h_code, h in horizons:
                    complete = rows_after >= h
                    if complete:
                        pair = fwd_cols.get((target_code, h_code))
                        fh = (float(pair[0][k])
                              if pair is not None else np.nan)
                        fl = (float(pair[1][k])
                              if pair is not None else np.nan)
                        days = days_cols.get((target_code, h_code))
                        fhd = (float(days[0][k])
                               if days is not None else np.nan)
                        fld = (float(days[1][k])
                               if days is not None else np.nan)
                    else:
                        fh, fl = live_hi_lo
                        fhd, fld = live_days
                    rows = h if complete else rows_after
                    # EMPTY below one month of rows, or with nothing usable
                    if rows < min_rows or not (
                            np.isfinite(fh) and np.isfinite(fl)):
                        fh = fl = fhd = fld = np.nan
                    col["code"].append(cde)
                    col["date"].append(mdate[k])
                    col["target"].append(target_code)
                    col["horizon"].append(h_code)
                    col["side"].append(side)
                    col["horizon_rows"].append(h)
                    col["fwd_high"].append(fh)
                    col["fwd_high_rows"].append(fhd)
                    col["fwd_low"].append(fl)
                    col["fwd_low_rows"].append(fld)
                    col["fwd_rows"].append(rows)
        return {
            "code": np.asarray(col["code"], dtype=object),
            "date": np.asarray(col["date"], dtype="datetime64[us]"),
            "target": np.asarray(col["target"], dtype=np.int16),
            "horizon": np.asarray(col["horizon"], dtype=np.int16),
            "side": np.asarray(col["side"], dtype=object),
            "horizon_rows": np.asarray(col["horizon_rows"], dtype=np.int16),
            **{c: np.asarray(col[c], dtype=np.float64)
               for c in MEASURE_COLUMNS},
            "fwd_rows": np.asarray(col["fwd_rows"], dtype=np.int64),
        }

    @staticmethod
    def _first_at_or_after(eq: np.ndarray, none_value: int) -> np.ndarray:
        """For each position i of a boolean array: the SMALLEST j >= i
        with ``eq[j]`` True (``none_value`` when none). One reversed
        prefix-minimum scan — O(n), no per-position loop."""
        idx = np.where(eq, np.arange(len(eq), dtype=np.int64),
                       np.int64(none_value))
        return np.minimum.accumulate(idx[::-1])[::-1]

    @staticmethod
    def _suffix(tail: _Tail | None, m: int,
                change_unit: str) -> tuple[float, float]:
        """The LIVE forward window of the run at grid position ``m`` — the
        (high, low) of the rows AFTER it up to the curve's end (the
        tail's suffix), stated as a change vs the level AT ``m`` (pct /
        bp). (nan, nan) when the tail does not cover the date, no usable
        row follows, or the date's own level is missing (no change is
        computable)."""
        if tail is None:
            return np.nan, np.nan
        start_pos, _, sfx_hi, sfx_lo, vals, _nxt_hi, _nxt_lo = tail
        o = m + 1 - start_pos
        if o < 1 or o >= len(sfx_hi):
            return np.nan, np.nan
        base = vals[o - 1]
        if not np.isfinite(base):
            return np.nan, np.nan
        if change_unit == "pct":
            if base <= 0.0:
                return np.nan, np.nan
            return ((float(sfx_hi[o]) / base - 1.0) * 100.0,
                    (float(sfx_lo[o]) / base - 1.0) * 100.0)
        return float(sfx_hi[o]) - base, float(sfx_lo[o]) - base

    @staticmethod
    def _suffix_days(tail: _Tail | None,
                     m: int) -> tuple[float, float]:
        """The LIVE forward window's first-arrival offsets of the run at
        grid position ``m`` — SINCE the date, how many rows until the
        target FIRST reaches the suffix high / low (the extremes the
        ``_suffix`` change reading states; the first occurrence — ties
        keep the earliest). (nan, nan) when the tail does not cover the
        date (the same guard as ``_suffix``) or no usable row follows —
        the extreme itself is NULL there, so the offset is too."""
        if tail is None:
            return np.nan, np.nan
        start_pos, _, _, _, vals, nxt_hi, nxt_lo = tail
        o = m + 1 - start_pos
        n = len(vals)
        if o < 1 or o >= n:
            return np.nan, np.nan
        j_hi = int(nxt_hi[o])
        j_lo = int(nxt_lo[o])
        return (
            float(j_hi - o + 1) if j_hi < n else np.nan,
            float(j_lo - o + 1) if j_lo < n else np.nan,
        )
