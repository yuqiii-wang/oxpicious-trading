"""analysis.signal_rules_audit — the SIDE-BALANCE step (buy/sell bias).

The standalone signal families' two sides are NOT mirror images. This
step measures, per SERIES (one family's window | axis — rsi14, mom5,
hv20 …), where the buy/sell count imbalance comes from and what it
costs to remove it, and writes the ladder to
``analysis_signals.signal_side_balance`` (the DDL banner carries the
column semantics):

  - every candidate of a WIDENED bar grid is measured with the
    production machinery — the family's own engine builds the
    candidates off the widened config grid (``widened_grid``), and a
    recording SUBCLASS of the entry stands in for ``run_cells``
    (``_RecordingRunCells``: the same ``EpisodeDetector`` /
    ``cell_stats`` / ``CellGate`` / ``pooled_evidence`` legs, every
    candidate recorded, nothing emitted) — the shipped steps reproduce
    the stored tier exactly (2026-12-13: 0-row difference on the RSI
    checks, ±5 Bollinger);
  - per step: the band's cells / gate pass / raw episodes / post-gate
    fires, the GATED edge (in sample — the gate selects on it), the
    UNGATED edge (every cell — the band's raw quality) and the
    WALK-FORWARD edge (cells selected on the first half at the
    production gate, evaluated on the last ``WALK_FORWARD_EVAL_YEARS``
    calendar years — the honest out-of-sample read);
  - the cumulative ``*_at_bar`` view and the EVEN row — the thin
    side's interpolated bar at which its fires reach the other side's
    shipped total — carrying the stylized long/flat stance comparison.

COMPUTE LAYOUT (the cudf-dtypes contract): the episode detection and
the per-cell measurement run whole-frame through the production
primitives (GPU); the ladder reduction is the ONE sanctioned host-numpy
boundary per family — a single ``host_array`` unwrap per recorded
column, then positional gathers / ``bincount`` aggregations, the fire
positions kept as int64 row indices (never ``np.searchsorted`` on proxy
positions). Rows materialize through the pydantic ``BalanceRow``
contract at the write boundary.
"""
from __future__ import annotations

import importlib
import json
import math
from contextlib import contextmanager
from typing import Iterator

import numpy as np
from pydantic import BaseModel

from _common.db_commons import bulk_upsert_async
from _common.df_utils import host_array
from _common.labels import SIGNAL_SUB_TYPE_CODE, SIGNAL_TYPE_CODE
from _common.sql_writes import load_sql_write

from analysis.analysis_signals import config as sig_cfg
from analysis.analysis_signals.engines.evaluation import (
    cell_stats,
    pooled_evidence,
)
from analysis.analysis_signals.engines.rule_base import RuleEntry
from analysis.signal_rules_audit.config import (
    BALANCE_SPECS,
    BALANCE_TABLE,
    WALK_FORWARD_EVAL_YEARS,
    BalanceSpec,
)
from analysis.trends import EpisodeDetector

_PURGE_ACTION = "analysis/signal_rules_audit/steps/signal_side_balance/purge_scope"
_FWD_LEGS = tuple(h for h in sig_cfg.FORWARD_BLEND_DAYS if h > 0)
_TRADING_DAYS_PER_YEAR = 252.0


# ---------------------------------------------------------------------------
# The recording stand-in for RuleEntry.run_cells
# ---------------------------------------------------------------------------
class BandMeasure:
    """One recorded candidate — the band between its bar and the next
    deeper one (host numpy; ``fav`` = the sign-aligned forward blend in
    PERCENT, NaN where the 20d future is not realized)."""

    __slots__ = (
        "sub_type", "action", "bar", "bar_def", "params", "fire_pos",
        "n_cells", "n_cells_pass", "n_episodes", "n_fires",
        "n_g", "s_g", "s2_g", "h_g", "n_u", "s_u", "h_u",
        "n_wf", "s_wf", "h_wf",
    )

    def __init__(self, **kw: object) -> None:
        for name in self.__slots__:
            setattr(self, name, kw[name])


class _RecordingRunCells:
    """Mixin for the swept entry SUBCLASS (built per family by
    ``swept_entry_cls``): ``run_cells`` measures EVERY candidate with the
    production primitives and records; it emits nothing. The widened
    grid's audit-only sub type names carry no label_dim code."""

    _bands: list[BandMeasure]

    def run_cells(self, df, sub_type, action, candidates, k, value_col,
                  *args, **kwargs) -> tuple[list, list]:
        entry: RuleEntry = self  # type: ignore[assignment]
        keys = entry.cell_keys
        response_col = kwargs.get("response_col", "price")
        blend_col, ok_col, _ = entry._blend_col_names(response_col)
        extra = kwargs.get("extra_params") or {}
        detector = EpisodeDetector(k)
        trend_series = df["trend"] if entry.TREND_AWARE_REENTRY else None
        ctx_series = None
        if entry.CELL_SPLIT_EPISODES and entry.USES_TREND_SPLIT:
            ctx = df["trend"].astype("int64")
            if not entry.REGIME_FREE:
                ctx = ctx * 8 + df["regime"].astype("int64")
            ctx_series = ctx
        # the frame's code index — rebuilt per call (never cached across
        # calls: an entry may hand run_cells a differently ordered frame)
        codes = host_array(df["code"])
        code_idx = np.searchsorted(np.unique(codes), codes).astype("int64")
        sgn = 1.0 if action == "buy" else -1.0
        gate_bar = sig_cfg.GATE_DIR_AVE_MIN[action]
        wf_first_year = self._wf_first_year   # type: ignore[attr-defined]

        for cand in candidates:
            if not (cand.key.startswith("tail") or cand.key.endswith("sigma")):
                continue        # not a bar step (fswing / divergence / cross …)
            trig_mask = detector.triggers(df, cand.mask, trend=trend_series,
                                          context=ctx_series)
            pos = np.flatnonzero(host_array(trig_mask).astype(bool)) \
                .astype("int64")
            bar_def = dict(extra.get("bar_def") or {})
            bar = float(bar_def.get("tail_pct", bar_def.get("k", math.nan)))
            params = {kk: vv for kk, vv in extra.items() if kk != "bar_def"}
            if pos.size == 0:
                self._bands.append(self._empty(sub_type, action, bar,
                                               bar_def, params))
                continue
            trig = df[trig_mask]
            ok = host_array(trig[ok_col]).astype(bool)
            cid = code_idx[pos] * 64
            if "trend" in keys:
                cid = cid + host_array(trig["trend"]).astype("int64") * 8
            else:
                cid = cid + 4 * 8
            if "regime" in keys:
                cid = cid + host_array(trig["regime"]).astype("int64")
            else:
                cid = cid + 4
            years = host_array(trig["date"]).astype("datetime64[D]") \
                .astype("datetime64[Y]").astype("int64") + 1970
            fav = np.full(pos.size, np.nan, "float64")
            # the cells = the sorted unique ids over ALL triggers (a cell
            # holding only not-yet-measurable triggers exists and FAILS
            # the gate — production's cell_stats never sees it)
            cell_ids, cell_idx = np.unique(cid, return_inverse=True)
            n_cells = int(cell_ids.size)
            s_ave = np.full(n_cells, -np.inf, "float64")
            measurable = trig[trig[ok_col].fillna(False)]
            if not measurable.empty:
                st = cell_stats(measurable, action, keys,
                                blend_col=blend_col)
                ids_m = np.unique(cid[ok])
                slot = np.searchsorted(cell_ids, ids_m)
                s_ave[slot] = host_array(st["dir_ave"]).astype("float64")
                fav[ok] = host_array(measurable[blend_col]) \
                    .astype("float64") * sgn * 100.0
            cell_idx = cell_idx.astype("int64")
            fin = np.isfinite(fav)
            passed = s_ave >= gate_bar
            tp = passed[cell_idx]
            fires = int(tp.sum())
            pass_cells = int(passed.sum())
            g = tp & fin
            if action == "buy":
                # the POOLED EVIDENCE TIER (the production verdict): a
                # demoted BUY side emits nothing
                facts = [
                    {"year": int(y), "fav": float(v),
                     **{f"f{h}": 0.0 for h in _FWD_LEGS}}
                    for y, v in zip(years[g].tolist(), fav[g].tolist())
                ]
                verdict = pooled_evidence(facts)
                if verdict is None or not verdict["passed"]:
                    fires = 0
                    pass_cells = 0
                    g = np.zeros_like(g)
                    tp = np.zeros_like(tp)
            self._bands.append(BandMeasure(
                sub_type=sub_type, action=action, bar=bar, bar_def=bar_def,
                params=params, fire_pos=pos[tp],
                n_cells=n_cells, n_cells_pass=pass_cells,
                n_episodes=int(pos.size), n_fires=fires,
                n_g=int(g.sum()), s_g=float(fav[g].sum()),
                s2_g=float((fav[g] ** 2).sum()),
                h_g=int((fav[g] > 0).sum()),
                n_u=int(fin.sum()), s_u=float(fav[fin].sum()),
                h_u=int((fav[fin] > 0).sum()),
                **self._walk_forward(fav, years, cell_idx, fin, n_cells,
                                     gate_bar * 100.0, wf_first_year),
            ))
        return [], []

    @staticmethod
    def _walk_forward(fav: np.ndarray, years: np.ndarray,
                      cell_idx: np.ndarray, fin: np.ndarray, n_cells: int,
                      gate_pct: float, first_eval_year: int) -> dict:
        """Cells selected on the FIRST half (trigger year <
        ``first_eval_year``) at the production gate, evaluated on the
        evaluation years."""
        h1 = fin & (years < first_eval_year)
        h2 = fin & (years >= first_eval_year)
        n1 = np.bincount(cell_idx[h1], minlength=n_cells)
        s1 = np.bincount(cell_idx[h1], weights=fav[h1], minlength=n_cells)
        with np.errstate(invalid="ignore", divide="ignore"):
            ave1 = np.where(n1 > 0, s1 / np.maximum(n1, 1), np.nan)
        sel = (n1 > 0) & (ave1 >= gate_pct)
        e = h2 & sel[cell_idx]
        return dict(n_wf=int(e.sum()), s_wf=float(fav[e].sum()),
                    h_wf=int((fav[e] > 0).sum()))

    @staticmethod
    def _empty(sub_type: str, action: str, bar: float, bar_def: dict,
               params: dict) -> BandMeasure:
        return BandMeasure(
            sub_type=sub_type, action=action, bar=bar, bar_def=bar_def,
            params=params, fire_pos=np.zeros(0, "int64"),
            n_cells=0, n_cells_pass=0, n_episodes=0, n_fires=0,
            n_g=0, s_g=0.0, s2_g=0.0, h_g=0, n_u=0, s_u=0.0, h_u=0,
            n_wf=0, s_wf=0.0, h_wf=0)

    def sub_type_code(self, sub_type: str) -> int:
        """The widened grid's audit-only names decode to no code."""
        return SIGNAL_SUB_TYPE_CODE.get(sub_type, -1)


def swept_entry_cls(spec: BalanceSpec) -> type[RuleEntry]:
    """The family's entry class with the recording ``run_cells`` — a
    fresh subclass per sweep (the engine modules are never edited)."""
    mod = importlib.import_module(spec.entry_module)
    base = getattr(mod, spec.entry_class)
    return type(f"Swept{spec.entry_class}", (_RecordingRunCells, base), {})


@contextmanager
def widened_grid(spec: BalanceSpec) -> Iterator[None]:
    """Widen ONE config grid for the duration of a family's sweep.

    The engines read their grids off ``analysis.analysis_signals.config``
    at run time (``sorted(cfg.RSI_TAIL_PCTS)`` …), so the audit widens
    the module attribute inside this context and restores it in
    ``finally`` — scoped to the sweep's own process (the audit runs as
    its own ``python -m``; nothing else reads the grid meanwhile).
    Bollinger names its sub types off a module-level k → label map, so
    the audit-only ks join it for the same span.
    """
    saved = getattr(sig_cfg, spec.grid_attr)
    setattr(sig_cfg, spec.grid_attr, spec.extended)
    labels = labels_saved = None
    if spec.family == "bollinger":
        mod = importlib.import_module(spec.entry_module)
        labels = getattr(mod, "_K_LABELS", None)
        if labels is not None:
            labels_saved = dict(labels)
            for k in spec.extended:
                labels.setdefault(k, f"boll20_{f'{k:g}'.replace('.', 'p')}std")
    try:
        yield
    finally:
        setattr(sig_cfg, spec.grid_attr, saved)
        if labels is not None and labels_saved is not None:
            labels.clear()
            labels.update(labels_saved)


# ---------------------------------------------------------------------------
# The ladder reduction (host numpy over the recorded bands)
# ---------------------------------------------------------------------------
def _f(v: float) -> float | None:
    """A finite float → itself; anything else → NULL."""
    return float(v) if v is not None and math.isfinite(v) else None


def _mean(s: float, n: int) -> float:
    return s / n if n > 0 else math.nan


def _looseness(spec: BalanceSpec, bar: float) -> float:
    """The sort key that reads deep (tight) → loose: ascending for the
    tail families (a larger percent is looser), descending for the
    sigma bands (a smaller k is looser)."""
    return bar if spec.loosen == "up" else -bar


def _stance(fire_buy: np.ndarray, fire_sell: np.ndarray,
            code_idx: np.ndarray, ret_next: np.ndarray) -> dict:
    """The stylized LONG/FLAT stance per code: long from a buy fire (at
    that close) until the next sell fire; flat otherwise. PnL = the
    stance times the NEXT day's close-to-close return (the tier's
    delay-0 convention). Code-local cumsums — a sell before the code's
    first buy never arms a later buy-free stretch."""
    bounds = np.flatnonzero(np.r_[True, code_idx[1:] != code_idx[:-1], True])
    state = np.zeros(code_idx.size, dtype="float64")
    r = np.nan_to_num(ret_next)
    for i in range(len(bounds) - 1):
        s, e = int(bounds[i]), int(bounds[i + 1])
        state[s:e] = np.clip(
            np.cumsum(fire_buy[s:e].astype("int64"))
            - np.cumsum(fire_sell[s:e].astype("int64")), 0, 1)
    return _stance_metrics(state, r, fire_sell)


def _stance_metrics(state: np.ndarray, r: np.ndarray,
                    fire_sell: np.ndarray) -> dict:
    pnl = state * r
    mean = float(pnl.mean())
    sd = float(pnl.std())
    if not (math.isfinite(mean) and math.isfinite(sd)):
        return {"exposure": round(float(state.mean()), 6), "sharpe": None,
                "tot_ret_pct": 0.0, "round_trips": int((state * fire_sell).sum()),
                "avg_hold_days": None}
    exits = float((state * fire_sell).sum())
    return {
        "exposure": round(float(state.mean()), 6),
        "sharpe": round(mean / sd * math.sqrt(_TRADING_DAYS_PER_YEAR), 4)
        if sd > 1e-12 else None,
        "tot_ret_pct": round(float(pnl.sum() * 100.0), 2),
        "round_trips": int(exits),
        "avg_hold_days": round(float(state.sum() / exits), 2)
        if exits > 0 else None,
    }


class BalanceRow(BaseModel):
    """One ladder row — the write-boundary contract of
    analysis_signals.signal_side_balance."""

    sec_type: int
    signal_type: int
    series_sub_type: int
    action: int
    bar_step: float
    is_shipped: bool
    is_even: bool
    bar_def: dict
    params: dict
    n_cells: int
    n_cells_pass: int
    n_episodes: int
    n_fires: int
    edge_bp: float | None
    hit_rate: float | None
    t_stat: float | None
    n_ungated: int
    edge_ungated_bp: float | None
    hit_ungated: float | None
    n_wf: int
    edge_wf_bp: float | None
    hit_wf: float | None
    n_fires_at_bar: int
    edge_at_bar_bp: float | None
    edge_ungated_at_bar_bp: float | None
    edge_wf_at_bar_bp: float | None
    excess_wf_at_bar_bp: float | None
    stance: dict | None
    as_of: object      # datetime.date

    _FLOATS = ("edge_bp", "hit_rate", "t_stat", "edge_ungated_bp",
               "hit_ungated", "edge_wf_bp", "hit_wf", "edge_at_bar_bp",
               "edge_ungated_at_bar_bp", "edge_wf_at_bar_bp",
               "excess_wf_at_bar_bp", "bar_step")

    def round_floats(self) -> "BalanceRow":
        """4-dp rounding; a non-finite measure (no measurable trigger, an
        undefined drift) becomes NULL — never NaN into a NUMERIC."""
        for name in self._FLOATS:
            v = getattr(self, name)
            setattr(self, name, _f(v) if name != "bar_step"
                    else round(v, 3))
        return self


class SeriesLadder:
    """One series' bands by side, ordered deep → loose, and its rows."""

    def __init__(self, spec: BalanceSpec, signal_type: int,
                 bands: list[BandMeasure], drift_eval_pct: float) -> None:
        self.spec = spec
        self.signal_type = signal_type
        self.bands = sorted(bands, key=lambda b: _looseness(spec, b.bar))
        self.drift_eval_pct = drift_eval_pct
        self.by_side: dict[str, list[BandMeasure]] = {"buy": [], "sell": []}
        for b in self.bands:
            self.by_side[b.action].append(b)
        shipped = [b for b in self.bands if b.bar in spec.shipped]
        if not shipped:
            raise ValueError("series carries no shipped step")
        anchor = min(shipped, key=lambda b: _looseness(spec, b.bar))
        if anchor.sub_type not in SIGNAL_SUB_TYPE_CODE:
            # a shipped anchor naming no label_dim code (a grid literal
            # renamed the registered step — e.g. a float 1.0 naming
            # "rsi14_1.0pct" over the registered "rsi14_1pct") is no
            # writable series: raise the caller's skip-and-log ValueError,
            # never kill the run (and never write a fake -1 identity —
            # series_sub_type is part of the table's PK)
            raise ValueError(f"shipped anchor {anchor.sub_type!r} decodes"
                             f" to no SIGNAL_SUB_TYPE_CODE")
        self.series_sub_type = SIGNAL_SUB_TYPE_CODE[anchor.sub_type]
        self.as_of = None

    def _cum(self, side: str, upto: int) -> dict:
        up = self.by_side[side][: upto + 1]
        return dict(
            fires=sum(b.n_fires for b in up),
            n_g=sum(b.n_g for b in up), s_g=sum(b.s_g for b in up),
            s2_g=sum(b.s2_g for b in up), h_g=sum(b.h_g for b in up),
            n_u=sum(b.n_u for b in up), s_u=sum(b.s_u for b in up),
            h_u=sum(b.h_u for b in up),
            n_wf=sum(b.n_wf for b in up), s_wf=sum(b.s_wf for b in up),
            h_wf=sum(b.h_wf for b in up),
            episodes=sum(b.n_episodes for b in up),
            cells=sum(b.n_cells for b in up),
            pass_cells=sum(b.n_cells_pass for b in up))

    def _shipped_upto(self, side: str) -> int:
        return max(i for i, b in enumerate(self.by_side[side])
                   if b.bar in self.spec.shipped)

    def _row(self, b: BandMeasure, i: int, is_even: bool = False) -> BalanceRow:
        c = self._cum(b.action, i)
        side = b.action
        sgn = 1.0 if side == "buy" else -1.0
        n_g, n_u, n_wf = b.n_g, b.n_u, b.n_wf
        edge_g = _mean(b.s_g, n_g)
        var_g = (b.s2_g / n_g - edge_g * edge_g) if n_g > 1 else math.nan
        wf_at = _mean(c["s_wf"], c["n_wf"])
        return BalanceRow(
            sec_type=0, signal_type=self.signal_type,
            series_sub_type=self.series_sub_type,
            action=0 if side == "buy" else 1,
            bar_step=round(b.bar, 3),
            is_shipped=b.bar in self.spec.shipped, is_even=is_even,
            bar_def=b.bar_def,
            params={**b.params, "loosen": self.spec.loosen},
            n_cells=b.n_cells, n_cells_pass=b.n_cells_pass,
            n_episodes=b.n_episodes, n_fires=b.n_fires,
            edge_bp=100.0 * edge_g if n_g > 0 else None,
            hit_rate=b.h_g / n_g if n_g > 0 else None,
            t_stat=(edge_g / math.sqrt(var_g / n_g)
                    if n_g > 1 and math.isfinite(var_g) and var_g > 1e-18
                    else None),
            n_ungated=n_u,
            edge_ungated_bp=100.0 * _mean(b.s_u, n_u) if n_u > 0 else None,
            hit_ungated=b.h_u / n_u if n_u > 0 else None,
            n_wf=n_wf,
            edge_wf_bp=100.0 * _mean(b.s_wf, n_wf) if n_wf > 0 else None,
            hit_wf=b.h_wf / n_wf if n_wf > 0 else None,
            n_fires_at_bar=c["fires"],
            edge_at_bar_bp=100.0 * _mean(c["s_g"], c["n_g"])
            if c["n_g"] > 0 else None,
            edge_ungated_at_bar_bp=100.0 * _mean(c["s_u"], c["n_u"])
            if c["n_u"] > 0 else None,
            edge_wf_at_bar_bp=100.0 * wf_at if c["n_wf"] > 0 else None,
            excess_wf_at_bar_bp=100.0 * (wf_at - sgn * self.drift_eval_pct)
            if c["n_wf"] > 0 else None,
            stance=None, as_of=self.as_of,
        ).round_floats()

    def rows(self, code_idx: np.ndarray, ret_next: np.ndarray) -> list[BalanceRow]:
        out: list[BalanceRow] = []
        for side in ("buy", "sell"):
            if not self.by_side[side]:
                continue
            for i in range(len(self.by_side[side])):
                out.append(self._row(self.by_side[side][i], i))
        out.extend(self._even_rows(code_idx, ret_next))
        return out

    def _fire_mask(self, side: str, upto: int, n_rows: int) -> np.ndarray:
        m = np.zeros(n_rows, dtype=bool)
        for b in self.by_side[side][: upto + 1]:
            m[b.fire_pos] = True
        return m

    def _even_rows(self, code_idx: np.ndarray, ret_next: np.ndarray) -> list[BalanceRow]:
        """The EVEN row on the series' thin side — the interpolated bar
        at which its at-bar fires reach the other side's shipped total
        (linear inside the bracketing band), with the stance comparison
        of the shipped bars against the bracketing LOOSER step."""
        if not self.by_side["buy"] or not self.by_side["sell"]:
            return []
        n_rows = code_idx.size
        shipped = {s: self._cum(s, self._shipped_upto(s))["fires"]
                   for s in ("buy", "sell")}
        thin, other = (("sell", "buy") if shipped["sell"] < shipped["buy"]
                       else ("buy", "sell"))
        target = shipped[other]
        bands = self.by_side[thin]
        prev_i = self._shipped_upto(thin)
        prev = self._cum(thin, prev_i)
        if prev["fires"] >= target:
            return []           # already even / past it at the shipped bar
        for i in range(prev_i + 1, len(bands)):
            c = self._cum(thin, i)
            if c["fires"] < target:
                prev_i, prev = i, c
                continue
            f = (target - prev["fires"]) / max(c["fires"] - prev["fires"], 1)
            a, b = bands[prev_i].bar, bands[i].bar
            looser = bands[i]
            row = self._row(looser, i, is_even=True)
            row.bar_step = round(a + f * (b - a), 3)
            row.bar_def = {
                **looser.bar_def,
                ("tail_pct" if "tail_pct" in looser.bar_def else "k"):
                    row.bar_step,
                "interpolated": True,
            }
            row.n_cells = int(round(f * looser.n_cells))
            row.n_cells_pass = int(round(f * looser.n_cells_pass))
            row.n_episodes = int(round(f * looser.n_episodes))
            row.n_fires = min(target - prev["fires"], row.n_episodes)
            row.n_ungated = int(round(f * looser.n_u))
            row.n_wf = int(round(f * looser.n_wf))
            row.n_fires_at_bar = target
            row.edge_at_bar_bp = _lerp_opt(
                100.0 * _mean(prev["s_g"], prev["n_g"]), row.edge_at_bar_bp, f)
            row.edge_ungated_at_bar_bp = _lerp_opt(
                100.0 * _mean(prev["s_u"], prev["n_u"]),
                row.edge_ungated_at_bar_bp, f)
            row.edge_wf_at_bar_bp = _lerp_opt(
                100.0 * _mean(prev["s_wf"], prev["n_wf"]),
                row.edge_wf_at_bar_bp, f)
            sgn = 1.0 if thin == "buy" else -1.0
            if row.edge_wf_at_bar_bp is not None:
                # the drift benchmark is in PERCENT — the row's edges in bp
                row.excess_wf_at_bar_bp = round(
                    row.edge_wf_at_bar_bp - sgn * 100.0 * self.drift_eval_pct,
                    4)
            # the overrides above land AFTER _row's rounding — normalize
            # again (a non-finite measure becomes NULL, never NaN)
            row.round_floats()
            # the stylized stance: shipped bars vs the thin side at the
            # bracketing LOOSER step, beside buy & hold
            ship_b = self._fire_mask("buy", self._shipped_upto("buy"), n_rows)
            ship_s = self._fire_mask("sell", self._shipped_upto("sell"), n_rows)
            thin_mask = self._fire_mask(thin, i, n_rows)
            other_mask = self._fire_mask(other, self._shipped_upto(other),
                                         n_rows)
            even_b, even_s = ((other_mask, thin_mask) if thin == "sell"
                              else (thin_mask, other_mask))
            state_bh = np.ones(n_rows)
            row.stance = {
                "thin_side": thin,
                "even_step_loose": b,
                "shipped": _stance(ship_b, ship_s, code_idx, ret_next),
                "even": _stance(even_b, even_s, code_idx, ret_next),
                "buy_hold": _stance_metrics(state_bh,
                                            np.nan_to_num(ret_next),
                                            np.zeros(n_rows, bool)),
            }
            return [row]
        return []               # unreachable inside the swept grid


def _lerp_opt(a: float, b: float | None, f: float) -> float | None:
    if b is None:
        return None
    if not math.isfinite(a):
        return round(b, 4)
    return round(a + f * (b - a), 4)


# ---------------------------------------------------------------------------
# The step
# ---------------------------------------------------------------------------
class SideBalanceStep:
    """The side-balance sweep → analysis_signals.signal_side_balance
    (current-state per scope: purged, then rewritten)."""

    title = BALANCE_TABLE
    key_columns = ["sec_type", "signal_type", "series_sub_type", "action",
                   "bar_step"]

    def __init__(self, specs: dict[str, BalanceSpec] | None = None) -> None:
        self.specs = specs or BALANCE_SPECS

    async def _sweep_family(self, conn, read_conn, sec_type: str,
                            spec: BalanceSpec, sec_code: int) -> list[BalanceRow]:
        from _common.code_scope import CodeScope

        entry_cls = swept_entry_cls(spec)
        codes = await CodeScope.parse("all").resolve(conn, sec_type)
        entry = entry_cls(conn, sec_type, codes, boost=False, read_conn=read_conn)
        entry._bands = []
        frame = await entry.prepare_frame()
        if frame.empty:
            print(f"[{self.title}] {spec.family}: empty frame — skipped")
            return []
        n_rows = len(frame)
        dates = host_array(frame["date"]).astype("datetime64[D]")
        as_of = dates.max().astype("O")
        # the walk-forward boundary: the last N calendar years evaluate
        wf_first_year = int(as_of.year) - WALK_FORWARD_EVAL_YEARS + 1
        entry._wf_first_year = wf_first_year
        # the frame's own price axis for the stance sim + the drift
        blend_col, blend_ok_col, _ = entry._blend_col_names("price")
        codes_all = host_array(frame["code"])
        uniq, code_idx = np.unique(codes_all, return_inverse=True)
        price = host_array(frame["price"]).astype("float64")
        last = np.r_[code_idx[1:] != code_idx[:-1], True]
        # the NEXT day's close-to-close return; a code's last row, a
        # missing / zero price and any non-finite outcome read 0 (a zero
        # price would otherwise put an inf into the stance payload — and
        # an inf is not JSON)
        ret_next = np.zeros(n_rows)
        with np.errstate(divide="ignore", invalid="ignore"):
            ret_next[:-1] = price[1:] / price[:-1] - 1.0
        bad = (~np.isfinite(ret_next[:-1]) | (price[:-1] <= 0)
               | (price[1:] <= 0) | (code_idx[1:] != code_idx[:-1]))
        ret_next[:-1][bad] = 0.0
        ret_next[last] = 0.0
        years = dates.astype("datetime64[Y]").astype("int64") + 1970
        blend = host_array(frame[blend_col]).astype("float64")
        blend_ok = host_array(frame[blend_ok_col]).astype(bool) \
            & np.isfinite(blend) & (years >= wf_first_year)
        drift_eval_pct = (100.0 * float(blend[blend_ok].mean())
                          if blend_ok.any() else math.nan)
        with widened_grid(spec):
            entry.run(frame)
        bands: list[BandMeasure] = entry._bands
        # group into series by the engine's own params (window / axis)
        grouped: dict[str, list[BandMeasure]] = {}
        for b in bands:
            if b.bar != b.bar:
                continue
            grouped.setdefault(json.dumps(b.params, sort_keys=True, default=str), []) \
                .append(b)
        rows: list[BalanceRow] = []
        signal_type = SIGNAL_TYPE_CODE[spec.family]
        for series_key, series_bands in grouped.items():
            try:
                ladder = SeriesLadder(spec, signal_type, series_bands,
                                      drift_eval_pct)
            except ValueError as exc:
                # a band group carrying no shipped step is no ladder
                # (a per-step param leaked into the key) — say so, keep
                # the other series
                print(f"[{self.title}] {spec.family}: series"
                      f" {series_key} skipped — {exc}", flush=True)
                continue
            ladder.as_of = as_of
            for row in ladder.rows(code_idx, ret_next):
                row.sec_type = sec_code
                rows.append(row)
        n_ship = sum(1 for r in rows if r.is_shipped)
        print(f"[{self.title}] {spec.family}: {len(grouped)} series, "
              f"{len(rows)} ladder rows ({n_ship} shipped steps, "
              f"{sum(1 for r in rows if r.is_even)} even), as of {as_of}, "
              f"walk-forward from {wf_first_year}, drift "
              f"{100.0 * drift_eval_pct:+.0f}bp", flush=True)
        return rows

    async def run(self, conn, read_conn, sec_code: int, sec_type: str) -> int:
        purge_sql = load_sql_write(_PURGE_ACTION)
        await conn.execute(purge_sql, sec_code)
        rows: list[BalanceRow] = []
        for spec in self.specs.values():
            rows.extend(await self._sweep_family(conn, read_conn, sec_type,
                                                 spec, sec_code))
        if not rows:
            print(f"[{self.title}] no ladder rows at sec_type={sec_type}")
            return 0
        payload = []
        for r in rows:
            d = r.model_dump()
            d["bar_def"] = json.dumps(d["bar_def"], default=str)
            d["params"] = json.dumps(d["params"], default=str)
            d["stance"] = (json.dumps(d["stance"], default=str)
                           if d["stance"] is not None else None)
            payload.append(d)
        written = await bulk_upsert_async(conn, BALANCE_TABLE, payload,
                                          key_columns=self.key_columns)
        print(f"[{self.title}] sec_type={sec_type}: {written} row(s) written")
        return written
