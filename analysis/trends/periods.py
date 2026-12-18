"""The INCREMENTAL RSI-RANK PERIOD COUNTER (analysis.trends.periods).

User-directed 2026-12-02 ("period and date have the same result … a
period can be a max of 5d … once periods have covered some dates,
should check other rsi for others … the total days is still same as
all biz days, but a period counts as one unit … by 1d by 1d, got
1000d, so 10% is 100d; by periods 1/3 are 4d, 1/3 are 3d, 1/3 are 2d,
10% periods will be 300d; the most difficult thing is to design an
incremental period count: by first 10% date there are only 3%
periods, then pick up another 5%, see if periods count can reach 10%,
then continue until periods reached 10%").

WHY the first cut was wrong: it kept the date mode's own day cutoff and
only re-grouped the qualifying days, so the shaded dates were identical
in both modes. Measured on index 000001 (temp_scripts/
rsi_periods_design_study_2026-12-02.py): RSI(14) at the 10% day
threshold forms 71 periods = 4.2% of the 1680 biz days — the tail days
are LESS clustered than the user's model assumes, so a target stated as
"a pct of all periods" is already met and never widens.

THE COUNTER:
  base           the group's BUSINESS-DAY count N (the ranks table's row
                 count — "the total days is still same as all biz
                 days"). The base does not change between the modes.
  unit           ONE period counts as ONE unit against that base ("a
                 period counts as one unit") — so "10%" asks for
                 ceil(5% x N) RISE periods + ceil(5% x N) DROP periods
                 (the chip's even top/bottom split), e.g. 100 periods
                 on 1000 days, which at ~3 days a period shades ~300
                 days against the date mode's 100.
  ladder         start at the chip's own DAY threshold t = pct (the
                 date mode's cutoff, split evenly: cut_w(t) =
                 ceil(t/2 x N_w) per window); count the periods it
                 forms; if either side is short, pick up another 5%
                 (t += LADDER_STEP) and count again — continue until
                 BOTH sides reach the target, or cap at t = 100% (there
                 every day qualifies, so the periods are the whole
                 history's partition — `reached` False when even that
                 is short).
  period         a maximal run of CONSECUTIVE same-side qualifying days
                 on the group's own traded-day axis (calendar gaps are
                 not rows), at most MAX_PERIOD_DAYS = 5 days long — a
                 longer run splits into consecutive 5-day segments; one
                 day is a period too.
  fill order     the windows in the caller's FILL ORDER. The first
                 window's periods take their dates ("once periods have
                 covered some dates"); each later window contributes
                 periods only on the OTHER dates ("should check other
                 rsi for others") — a date belongs to the first window
                 in fill order under which it qualifies at t. The
                 sequential-clip result reduces to that assignment (the
                 union of the clipped periods equals the union of the
                 unclipped ones), so both tiers assign, then group
                 consecutive days of one (window, side).

THE SERVING PATH is read-time SQL — the pct and the fill order are
free UI parameters. The views MIRROR this module step by step and are
A/B-validated against it (temp_scripts/rsi_periods_ab_2026-12-02.py —
period sets + the meta, every window set x pct chip):

  database/sql_views/data_viz/api/services/analysis/
    mov-ave-spreads/extras/rsi_periods.sql   (analysis.mov_ave_rsi_ranks;
    both sides read the trailing-1260-row rank axis — the 5y lookback
    cap — and the view bounds its pooled rows to the trailing 5y)
    debt/rsi_periods.sql                     (analysis.debt_rsi_ranks)

FLOAT PARITY: the ladder and the cutoffs are IEEE-double arithmetic
(`pct + 0.05 * k`, `ceil((t / 2) * n)`) in both tiers with the SAME
operation order — never round, never re-associate (SQL spells
`0.05::float8 * k` so the step stays a float8 product, not a numeric).

GPU LAYOUT (cudf.pandas): one whole-frame pass per ladder step — the
window assignment is a column-wise where-chain (no per-row work), the
run ids ride the shared grouped shift + cumsum, and the per-group
verdict reads one small aggregated frame on the host. Loops only over
the structural iterables (ladder steps, windows).
"""
from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd
import pydantic

from _common.df_utils import grouped_shift, host_array

# A period's maximum length (trading rows): a qualifying run longer
# than this splits into consecutive segments of <= MAX_PERIOD_DAYS
# days. One period can also be a single day.
MAX_PERIOD_DAYS = 5

# The ladder's step: widen the DAY threshold by this fraction at a time
# ("pick up another 5%") until both sides reach the period target.
LADDER_STEP = 0.05

# Side codes the class and the mirrored SQL views emit: +1 = the top
# end of the rank axis (RSI stretched high — rises), -1 = the bottom
# end (drops). The TS API maps them to "rise" / "drop".
SIDE_RISE = 1
SIDE_DROP = -1

_PERIOD_COLUMNS = [
    "rsi_window", "side", "period_no", "start_date", "end_date", "days",
]

_DEFAULT_KEYS = ("sec_type", "code")


class RsiPeriodsMeta(pydantic.BaseModel):
    """One group's ladder verdict — the caption's numbers."""

    #: the picked period pct (the target's fraction of the base).
    pct: float
    #: the base — the group's business-day count.
    biz_days: int
    #: periods asked per side: ceil(pct/2 x biz_days).
    target_periods: int
    #: the DAY threshold the ladder stopped at (1.0 = the cap).
    day_pct: float
    rise_periods: int
    drop_periods: int
    #: total days the periods cover.
    days: int
    #: False = even the 100% day threshold fell short of the target.
    reached: bool


class RsiPeriodsResult:
    """The counter's output: the period rows + one meta per group.

    `periods` carries (*keys, rsi_window, side, period_no, start_date,
    end_date, days) — `rsi_window` is the window NUMBER whose period
    took the dates, `side` the SIDE_RISE / SIDE_DROP code, `period_no`
    1..K within (group, window, side) by earliest start. `metas` is
    keyed by the group's key tuple.
    """

    def __init__(self, periods: pd.DataFrame, metas: dict[tuple, RsiPeriodsMeta]) -> None:
        self.periods = periods
        self.metas = metas


class RsiRankPeriods:
    """The incremental period counter over the ranks frame.

    Construct with the chip's pct fraction and the rank columns of the
    picked windows in FILL ORDER; `periods()` walks the ladder.
    """

    def __init__(
        self,
        top_pct: float,
        rank_cols: Sequence[str],
        keys: Sequence[str] = _DEFAULT_KEYS,
        *,
        step: float = LADDER_STEP,
        max_days: int = MAX_PERIOD_DAYS,
    ) -> None:
        if not 0.0 < top_pct <= 1.0:
            raise ValueError(f"top_pct must be in (0, 1], got {top_pct}")
        if len(rank_cols) == 0:
            raise ValueError("rank_cols needs at least one window")
        self.top_pct = float(top_pct)
        self.rank_cols = list(rank_cols)
        self.keys = list(keys)
        self.step = step
        self.max_days = max_days

    # -- the ladder -------------------------------------------------------

    def ladder(self) -> list[float]:
        """The day thresholds in walk order: pct, pct + 5%, … capped at
        100% (the cap listed once)."""
        out: list[float] = []
        k = 0
        while True:
            t = min(self.top_pct + self.step * k, 1.0)
            if not out or t != out[-1]:
                out.append(t)
            if t >= 1.0:
                return out
            k += 1

    @staticmethod
    def window_at_cutoff(t: float, rank: pd.Series, keys: list[str]) -> pd.Series:
        """+1 / -1 / 0 side of one window's ranks at DAY threshold t —
        the date mode's cutoff (ceil(t/2 x N_w) per window, split
        evenly, rise precedence on a degenerate 1-day history)."""
        n = rank.groupby(keys, sort=False).transform("max")
        cut = np.ceil((t / 2.0) * n)
        is_top = (rank.notna() & (rank <= cut)).astype("int64")
        is_bottom = (rank.notna() & (rank > cut) & (rank > n - cut)).astype("int64")
        return is_top - is_bottom

    def periods(self, base: pd.DataFrame) -> RsiPeriodsResult:
        """Walk the ladder per group.

        Args:
          base: frame carrying the key columns, `date` (python date
              objects — the ranks rebuilds' opaque sort-key convention;
              a [us] datetime column crashes the cudf→CPU sort
              fallback) and every rank column of `rank_cols` (float64
              dense whole-history rank, NaN = unranked), one row per
              (group, date).

        Returns:
          RsiPeriodsResult — each group stops at its own first ladder
          step where both sides reach the target (the cap otherwise).
        """
        keys = self.keys
        work = base.sort_values([*keys, "date"]).reset_index(drop=True)
        work["_p"] = work.groupby(keys, sort=False).cumcount()
        # The base: the group's business-day count (its row count).
        work["_biz"] = work.groupby(keys, sort=False)["_p"].transform("count")

        picked: dict[tuple, pd.DataFrame] = {}
        metas: dict[tuple, RsiPeriodsMeta] = {}
        pending = work
        steps = self.ladder()
        for i, t in enumerate(steps):
            last = i == len(steps) - 1
            per = self._periods_at(pending, t)
            pending = self._settle(pending, per, t, last, picked, metas)
            if pending.empty:
                break
        real_pd = getattr(pd, "_fsproxy_slow", pd)
        if not picked:
            return RsiPeriodsResult(
                real_pd.DataFrame({c: [] for c in [*keys, *_PERIOD_COLUMNS]}), metas)
        out = real_pd.concat(list(picked.values()), ignore_index=True)
        out = out.sort_values(
            [*keys, "rsi_window", "side", "start_date"],
            ascending=[True] * len(keys) + [True, False, True],
            kind="mergesort",
        ).reset_index(drop=True)
        out["period_no"] = (
            out.groupby([*keys, "rsi_window", "side"], sort=False).cumcount().astype("int64") + 1
        )
        return RsiPeriodsResult(
            out[[*keys, *_PERIOD_COLUMNS]].reset_index(drop=True), metas)

    # -- one ladder step ---------------------------------------------------

    def _periods_at(self, work: pd.DataFrame, t: float) -> pd.DataFrame:
        """The periods every group forms at DAY threshold t."""
        keys = self.keys
        real_pd = getattr(pd, "_fsproxy_slow", pd)
        n = len(work)
        work = work.assign(
            _assigned=np.zeros(n, dtype=bool),
            _w=np.zeros(n, dtype=np.int64),
            _side=np.zeros(n, dtype=np.int64),
        )
        for j, col in enumerate(self.rank_cols):
            sj = self.window_at_cutoff(t, work[col], [work[c] for c in keys])
            take = (sj != 0) & (~work["_assigned"])
            work["_w"] = np.where(take, j + 1, work["_w"])
            work["_side"] = np.where(take, sj, work["_side"])
            work["_assigned"] = work["_assigned"] | take
        q = work.loc[work["_assigned"], [*keys, "date", "_p", "_w", "_side"]]
        if q.empty:
            return real_pd.DataFrame(
                {c: [] for c in [*keys, "rsi_window", "side", "start_date", "end_date", "days"]})
        prev = grouped_shift(
            q.assign(_pp=q["_p"], _pw=q["_w"], _ps=q["_side"]), keys,
            ["_pp", "_pw", "_ps"], out_names=["_qp", "_qw", "_qs"],
            periods=1, sort=False,
        )
        # A run continues only on the NEXT traded day under the SAME
        # (window, side); any break (a non-qualifying day, another
        # window's period, the other side) opens a new period.
        boundary = (
            prev["_qp"].isna()
            | ((q["_p"] - prev["_qp"]) != 1)
            | (q["_w"] != prev["_qw"])
            | (q["_side"] != prev["_qs"])
        )
        q = q.assign(_start=boundary.fillna(True).astype("int64"))
        q["_run"] = q.groupby(keys, sort=False)["_start"].cumsum()
        q["_d"] = q.groupby([*keys, "_run"], sort=False).cumcount()
        q["_chunk"] = (q["_d"] // self.max_days).astype("int64")
        per = q.groupby(
            [*keys, "_w", "_side", "_run", "_chunk"], sort=False, as_index=False,
        ).agg(
            start_date=("date", "min"),
            end_date=("date", "max"),
            days=("date", "size"),
        )
        windows = np.asarray(host_array(per["_w"].to_numpy()), dtype="int64")
        per["rsi_window"] = np.asarray(self.window_numbers, dtype="int64")[windows - 1]
        return per.drop(columns=["_w", "_run", "_chunk"]).rename(columns={"_side": "side"})

    def _settle(
        self, pending: pd.DataFrame, per: pd.DataFrame, t: float, last: bool,
        picked: dict[tuple, pd.DataFrame], metas: dict[tuple, RsiPeriodsMeta],
    ) -> pd.DataFrame:
        """Verdict per still-pending group at ladder step t: keep the
        periods of the groups whose both sides reached the target (or
        at the cap), and return the groups still short. The per-group
        reads are two tiny aggregated frames → python dicts (the
        sanctioned small-frame host boundary)."""
        keys = list(self.keys)
        real_pd = getattr(pd, "_fsproxy_slow", pd)
        scored = per.assign(
            _r=(per["side"] == SIDE_RISE).astype("float64"),
            _d=(per["side"] == SIDE_DROP).astype("float64"),
            _y=per["days"].astype("float64"),
        ).groupby(keys, sort=False)[["_r", "_d", "_y"]].sum().reset_index()
        score = {
            tuple(r[c] for c in keys): r
            for r in scored.to_dict(orient="records")
        }
        bases = {
            tuple(r[c] for c in keys): r["_biz"]
            for r in pending[[*keys, "_biz"]].drop_duplicates().to_dict(orient="records")
        }
        short_keys: list[list] = []
        for gkey, biz in bases.items():
            s = score.get(gkey)
            rise = int(s["_r"]) if s is not None else 0
            drop = int(s["_d"]) if s is not None else 0
            days = int(s["_y"]) if s is not None else 0
            target = int(np.ceil((self.top_pct / 2.0) * biz))
            reached = rise >= target and drop >= target
            metas[gkey] = RsiPeriodsMeta(
                pct=self.top_pct, biz_days=int(biz), target_periods=target,
                day_pct=t, rise_periods=rise, drop_periods=drop,
                days=days, reached=reached,
            )
            if reached or last:
                mask = per[keys[0]] == gkey[0]
                for c, v in zip(keys[1:], gkey[1:]):
                    mask = mask & (per[c] == v)
                picked[gkey] = per.loc[mask].reset_index(drop=True)
            else:
                short_keys.append(list(gkey))
        if not short_keys:
            return pending.iloc[0:0]
        return pending.merge(
            real_pd.DataFrame(short_keys, columns=keys), on=keys, how="inner",
        ).reset_index(drop=True)

    @property
    def window_numbers(self) -> list[int]:
        """The window NUMBER of each rank column (rank_rsi_14days /
        rank_yrsi_30 -> 14 / 30)."""
        return [int("".join(ch for ch in col if ch.isdigit())) for col in self.rank_cols]
