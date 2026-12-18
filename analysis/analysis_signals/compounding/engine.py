"""The COMPOUNDING pass's measurement
(analysis.analysis_signals.compounding.engine).

WHAT A TWIN IS. Every standalone TRADING cell (signal_rules: is_valid
TRUE, standalone tier) gets a CO-FIRE TWIN — the SAME rule whose
population is the plain cell's triggers on the (code, date) day-sides
where at least MIN_FAMILIES detection families fire the SAME side. The
twin is measured with the engines' own arithmetic, so its evidence sits
beside the plain cell's on the same footing:

  - the forward blend is the engines' RuleEntry._attach_forward_for
    (0/3/5/10/20d close-to-close, weights .10/.15/.50/.15/.10; a trigger
    measures only when its full 20d future is realized),
  - the day's trend is the engines' own attach_trend classification
    (history rows carry no trend column — the cell's trend split is
    re-derived on the base frame with the SAME classifier the family
    frames run; the regime split rides the history row's own stored
    regime_state),
  - the per-cell measure is evaluation.cell_stats and the verdict the
    same CellGate dir_ave bar the plain row carries (rule_params.gate);
    buys additionally clear the pooled evidence tier
    (evaluation.pooled_evidence) over the sub type's co-fire population
    — the engine's own safety net, applied to the twin's population.

WHY THE PLAIN ENGINES ARE UNTOUCHED. The pass reads what the families
RECORDED (their history rows and rule cells) after the family loop —
order-independent, no same-day cross-family ordering problem inside the
engines, and the plain rows stay bit-identical (the study's method: the
measured evidence of the already-fired day-sides).

A twin is emitted only when its co-fire population carries the side's
SAMPLE_FLOOR (2 sells / 3 buys measurable triggers) — under it there is
no evidence, only a count; a twin whose population does not clear the
bar is still written, with is_valid FALSE (the record that compounding
does not hold for that cell). The twin has NO history_signals rows —
its events are the plain cell's on the co-fire day-sides.

THE PAIR RULES (2026-12-15, user-directed "show the rule name as
<signal-1> + <signal-2>, e.g., RSI + MA Cross"). The co-fire twin
above pools EVERY partner family; which family actually compounds with
the cell is the PAIR grain — one pair rule per (cell x partner family)
"signal-1 (the cell) + signal-2 (the family)", its population the
cell's triggers on the day-sides THAT family fired the same side
(whatever else fired). A pair is listed only when its population
carries the side's sample floor (the twin's own rule), judged by the
cell's own dir_ave bar (buys additionally by the pooled tier over the
sub type's pair population across codes — the twin's safety net at the
pair grain), with the cell's triggers WITHOUT the family as the
comparison (rest = plain minus the pair). The pairs ride inside the
twin's evidence block (rule_params.compounding.pairs): the user-set PK
keeps ONE compounding variant per cell, so a pair is evidence of its
twin, not a second rule row — the rules API lists them as the
"<signal-1> + <signal-2>" rules. The pair populations are current
state only (no dated snapshots of their own — the twin's snapshot row
stays the any-family measure).

THE OPTIONS CO-FIRE WINDOW (2026-12-16, user-directed "options wall and
vix by what combination with that regular signals can give a good
result, such as on high vix while underlying asset price is of recent
low indicated by rsi or ma/ema, should signal ... implement signals
rules as compounding"). An options signal and a regular signal almost
never fire the SAME day (the same-day pair grain listed 0 options pairs
on the index underlyings): their co-fire is an EPISODE relation. So for
a pair whose bearer OR partner is an options family the partner counts
when its same-side signal lies within the prior
config.OPTIONS_PAIR_WINDOW_ROWS traded rows of the code's own grid —
past-only (the rule is decidable on the trigger day). An options cell's
OWN twin takes the window for its any-family population too (its same-
day one is empty; rule_params.compounding.window_rows names it). The
strike-wall family joins as a PARTNER only (its observational breaches
carry the breach's own side — fetch.py); it never bears a twin and never
counts as a same-day co-fire family. Every regular x regular pair and
twin keeps the same-day grain bit-for-bit: the window is computed ONLY
at the option underlyings of the scope (the codes with options events —
3 at index, 4 at etf), on each grid that carries a bearer trigger there.
Study: temp_scripts/options_compound_study/, doc
docs/options_compounding_study_2026-12-16.md.

Compute layout (cudf-dtypes): whole-frame pandas — merges, drop-
duplicates and the per-cell groupbys ride GPU under cudf.pandas; the
per-event facts / partner bookkeeping is ONE host boundary (host_array
in, plain numpy + dicts out — never re-wrapped into proxied Series).
Frames are keyed by a numeric code_id (the code's index in the sorted
scope) so every host array is plain numpy. The working set is one LONG
frame (rows = codes x dates, the size of a single family's input frame
— about 10^6 rows x 12 numeric columns x 8 B x 3 = 0.3 GB at the
all-index universe), linear in the universe, far under the 8 GiB VRAM
gate; every op is per-code, so a wider scope chunks along code edges
(the fetch already does, _FETCH_CODE_CHUNK).
"""
from __future__ import annotations

import logging
import math
from collections import Counter, defaultdict
from types import SimpleNamespace
from typing import Iterable

import numpy as np
import pandas as pd

from _common.df_utils import host_array, safe_columns
from _common.labels import (ACTION_CODE, SIGNAL_TYPE_CODE,
                            SIGNAL_TYPE_LABEL, TREND_CODE)
from analysis.trends import attach_trend
from analysis.analysis_signals import config as cfg
from analysis.analysis_signals.engines.evaluation import (
    CellGate,
    cell_stats,
    pooled_evidence,
)
from analysis.analysis_signals.engines.rule_base import RuleEntry

from .config import (COMPOUNDING_VERSION, DEFINITION, DEFINITION_OPTIONS,
                     GRID_BASE_CLEAN, MIN_FAMILIES,
                     OPTIONS_PAIR_WINDOW_ROWS)
from .data_definitions import (
    CompoundingBlock,
    GateDigest,
    PairEvidence,
    PassDigest,
    Partners,
    PooledDigest,
    Population,
    TwinSpec,
)

logger = logging.getLogger(__name__)

# the cell key inside the pass (signal_rules' PK minus the tier /
# verdict / axis flags — a twin is keyed exactly like its plain cell);
# the code rides as code_id, its index in the sorted scope
KEYS = ["code_id", "signal_type", "signal_sub_type", "trend",
        "regime_state", "action"]
_FWD_HS = [h for h in cfg.FORWARD_BLEND_DAYS if h > 0]
_ACTION_LABEL = {ACTION_CODE["buy"]: "buy", ACTION_CODE["sell"]: "sell"}

# the engines' forward-blend attach bound to a stand-in ``self``: the
# method reads only the static column-name helper, so the pass gets the
# family frames' EXACT arithmetic with no copy to drift
_FWD_SELF = SimpleNamespace(_blend_col_names=RuleEntry._blend_col_names)


class CompoundingResult:
    """What one measurement produced: the twin specs for the INSERT …
    SELECT write, their dated snapshot rows, the digest, and the plain
    population re-measured per cell ((code, st, sub, trend, regime,
    action) -> (n, dir_ave_pct)) — the last is the verification handle:
    it must reproduce the plain cells' own snapshots whenever both were
    measured on the same horizon."""

    def __init__(self, twins: list[TwinSpec], perf_rows: list[dict],
                 digest: PassDigest,
                 plain_recomputed: dict[tuple, tuple[int, float]]) -> None:
        self.twins = twins
        self.perf_rows = perf_rows
        self.digest = digest
        self.plain_recomputed = plain_recomputed


def _measure_of(n: int, dir_ave: float, std: float, hit: float) -> dict:
    """The snapshot measure block with run_cells' own rounding (the
    engine's measure dict — PERCENT, 4 decimals; std / t None at n < 2
    or a zero std)."""
    t_stat = (dir_ave / (std / math.sqrt(n))
              if n >= 2 and math.isfinite(std) and std > 1e-12 else None)
    return {
        "n_episodes": n,
        "dir_ave_pct": round(dir_ave * 100.0, 4),
        "dir_std_pct": round(std * 100.0, 4) if math.isfinite(std) else None,
        "t_stat": round(t_stat, 4) if t_stat is not None else None,
        "hit_rate": round(hit, 4),
    }


class CompoundingEngine:
    """Measures the co-fire twins of one (sec_type, codes) scope."""

    def __init__(self, grids: dict[str, pd.DataFrame],
                 events: pd.DataFrame, cells: pd.DataFrame, *,
                 sec_type: str, sec_type_code: int, codes: list[str],
                 family_grid: dict[int, str],
                 split_families: Iterable[int]) -> None:
        # the DAY GRIDS (config.FAMILY_GRIDS): grid name -> (code, date,
        # price); each family's events measure on its own engine's grid
        self._grids = dict(grids)
        self._family_grid = {int(k): str(v) for k, v in family_grid.items()}
        self._events = events
        self._sec_type = sec_type
        self._st = int(sec_type_code)
        self._codes = sorted(codes)
        # the families whose cells split by the day's trend; every other
        # family stamps the pooled 'all' trend on its cells
        self._split = sorted(set(int(s) for s in split_families))
        # THE OPTIONS FAMILIES' type codes: a pair whose bearer or partner
        # is one of them rides the co-fire window
        self._options_types = sorted(int(SIGNAL_TYPE_CODE[f])
                                     for f in cfg.OPTIONS_FAMILIES)
        self._code_index = {c: i for i, c in enumerate(self._codes)}
        # the twin bearers keyed by the pass's cell key + their gate bars
        cid = pd.DataFrame({"code": self._codes,
                            "code_id": np.arange(len(self._codes),
                                                 dtype="int64")})
        cells = cells.merge(cid, on="code", how="inner") \
            if not cells.empty else cells
        self._cells = cells[KEYS] if not cells.empty else cells
        self._bars: dict[tuple, tuple[float, int]] = {
            tuple(int(rec[k]) for k in KEYS):
                (float(rec["gate_min_pct"]), int(rec["sample_floor"]))
            for rec in (cells[KEYS + ["gate_min_pct", "sample_floor"]]
                        .to_dict("records") if not cells.empty else [])
        }

    # -- the measurement -------------------------------------------------
    def measure(self) -> CompoundingResult:
        e, cells = self._events, self._cells
        digest = PassDigest(sec_type=self._sec_type, n_codes=len(self._codes),
                            n_cells=len(self._bars), n_events=len(e))
        if cells.empty or e.empty:
            return CompoundingResult([], [], digest, {})

        # every grid carries the family frames' measurement axes: the
        # engines' own trend classification and forward blend, computed
        # on exactly the rows the family's engine measures on
        frames: dict[str, pd.DataFrame] = {}
        as_of: dict[str, object] = {}
        cid = pd.DataFrame({"code": self._codes,
                            "code_id": np.arange(len(self._codes),
                                                 dtype="int64")})
        for name, g in self._grids.items():
            if g is None or g.empty:
                continue
            attach_trend(g)
            RuleEntry._attach_forward_for(_FWD_SELF, g, "price")
            # the row's ordinal among its code's rows — the options
            # co-fire window's unit (the code's own traded rows)
            g["_pos"] = g.groupby("code", sort=False).cumcount()
            frames[name] = g.merge(cid, on="code", how="inner")
            as_of[name] = host_array(g["date"]).max() \
                .astype("datetime64[D]").astype("O")
        if not frames:
            return CompoundingResult([], [], digest, {})
        digest.as_of = max(as_of.values())
        # the OBSERVATIONAL options events (the wall breaches + the
        # euphoria-peak flag, fired_events' is_obs arm) are WINDOW
        # partners only — they never join the same-day co-fire
        # families below
        obs = e["is_obs"].fillna(False).astype("bool") \
            if "is_obs" in safe_columns(e) \
            else pd.Series(False, index=e.index)
        f = e.loc[~obs]

        # -- the fired DAY-SIDES: one row per (code, date, action, family)
        fam = f[["code", "date", "action", "signal_type"]] \
            .drop_duplicates()
        day = fam.groupby(["code", "date", "action"], sort=True) \
            .size().rename("n_fam").reset_index()
        day["day_id"] = np.arange(len(day), dtype="int64")
        fam = fam.merge(
            day[["code", "date", "action", "day_id"]],
            on=["code", "date", "action"], how="inner",
        ).sort_values(["day_id", "signal_type"]).reset_index(drop=True)
        buy_code, sell_code = ACTION_CODE["buy"], ACTION_CODE["sell"]
        buy_days = day.loc[day["action"] == buy_code, ["code", "date"]] \
            .assign(buy_any=1)
        sell_days = day.loc[day["action"] == sell_code, ["code", "date"]] \
            .assign(sell_any=1)

        # -- the families' events, attributed to their PLAIN trading cell
        ev = f.loc[~f["is_custom"].fillna(False).astype("bool")] \
            .drop(columns=["is_custom"])
        ev["regime_state"] = ev["regime_state"].astype("int64")
        frame_cols = ["code", "date", "trend", "_blend", "_blend_ok"] \
            + [f"_fwd{h}" for h in _FWD_HS]
        # each family's events join their OWN grid's measurement columns
        # (an event on a row its family's frame lacks never measured)
        grid_of = pd.DataFrame(
            {"signal_type": list(self._family_grid),
             "grid": list(self._family_grid.values())})
        ev = ev.merge(grid_of, on="signal_type", how="left") \
            if not ev.empty else ev.assign(grid=pd.Series([], dtype="object"))
        if not ev.empty:
            ev["grid"] = ev["grid"].fillna(GRID_BASE_CLEAN)
        parts = []
        for name, part in ev.groupby("grid"):
            fr = frames.get(str(name))
            if fr is None:
                continue
            # the grid name rides along: the options co-fire window is
            # measured on the bearer's own grid
            parts.append(part.merge(fr[frame_cols + ["_pos"]],
                                    on=["code", "date"], how="inner"))
        if not parts:
            return CompoundingResult([], [], digest, {})
        ev = pd.concat(parts, ignore_index=True) \
            .rename(columns={"trend": "day_trend"})
        ev = ev.merge(
            day[["code", "date", "action", "day_id", "n_fam"]],
            on=["code", "date", "action"], how="left",
        )
        ev["cofire"] = ev["n_fam"] >= MIN_FAMILIES
        # the PARTNER PRESENCE matrix: per day-side, which families
        # fired — a PAIR rule's population (the cell x one partner
        # family) is the cell's triggers on the day-sides THAT family
        # fired the same side, whatever else fired
        partner_types = sorted({int(t) for t in host_array(
            fam["signal_type"]).tolist()})
        pres_cols = [f"_p{t}" for t in partner_types]
        pres = fam.assign(_fired=1).pivot(
            index="day_id", columns="signal_type", values="_fired")
        pres.columns = [f"_p{int(c)}" for c in safe_columns(pres)]
        ev = ev.merge(pres.reset_index(), on="day_id", how="left")
        for c in pres_cols:
            ev[c] = ev[c].fillna(0).astype("int8")
        ev = ev.merge(buy_days, on=["code", "date"], how="left") \
            .merge(sell_days, on=["code", "date"], how="left")
        cols = safe_columns(ev)
        for c in ("buy_any", "sell_any"):
            if c not in cols:
                ev[c] = np.zeros(len(ev), dtype="int64")
        ev["opp"] = (ev["sell_any"].where(ev["action"] == buy_code,
                                          ev["buy_any"])
                     .fillna(0).astype("int64") > 0)
        split = ev["signal_type"].isin(self._split)
        ev["trend"] = np.where(split, ev["day_trend"].astype("int64"),
                               TREND_CODE["all"]).astype("int64")
        ev = ev.merge(cid, on="code", how="inner") \
            .merge(cells[KEYS], on=KEYS, how="inner")
        digest.n_cell_events = int(len(ev))

        # -- THE OPTIONS CO-FIRE WINDOW: the pair presence columns _pp{t}
        # (the same-day _p{t} everywhere except across the options
        # window), the options cells' own window population + their
        # bookkeeping families
        ev, partner_types, opt_types, fam_w = self._attach_options_window(
            ev, e, frames, partner_types, cid)

        # -- the measurable triggers: the full 20d future realized
        m_all = ev.loc[ev["_blend_ok"].fillna(False).astype("bool")]
        m_cf = m_all.loc[m_all["cofire"]]
        m_opp = m_all.loc[m_all["opp"]]
        digest.n_cofire_events = int(len(m_cf))
        if m_cf.empty:
            return CompoundingResult([], [], digest, {})

        cf = self._per_cell(m_cf)
        al = self._per_cell(m_all)
        op = self._per_cell(m_opp)
        pair_stats = self._pair_stats(m_all, partner_types)

        # -- the host boundary: per-event facts + partner bookkeeping —
        # the regular bearers on the same-day families, the options
        # cells' twins on their WINDOW families (the options window)
        opt_mask = m_cf["_opt"].fillna(False).astype("bool")
        facts_by_pool, partners_by_cell, nfam_by_cell = \
            self._event_bookkeeping(m_cf.loc[~opt_mask], fam)
        if opt_mask.any():
            f2, p2, n2 = self._event_bookkeeping(
                m_cf.loc[opt_mask], fam_w, day_col="bk_day",
                nfam_col="bk_nfam")
            for pool, items in f2.items():
                facts_by_pool[pool].extend(items)
            partners_by_cell.update(p2)
            nfam_by_cell.update(n2)

        # -- the cell gate, then the pooled tier over the passing cells
        pending: list[tuple] = []
        n_starved = 0
        for cell, rec in cf.items():
            action = cell[-1]
            label = _ACTION_LABEL.get(action)
            bar, floor = self._bars.get(cell, (0.0, 0))
            if label is None:
                continue
            n = int(rec["n"])
            if n < max(floor, 1):
                n_starved += 1
                continue
            dir_ave = float(rec["dir_ave"])
            gate = CellGate(gate_min={label: bar / 100.0},
                            floors={label: floor})
            pending.append((
                cell, label, n, dir_ave, float(rec["dir_std"]),
                float(rec["hit"]), gate.passes(label, n, dir_ave),
                gate.sample_scale(label, n),
            ))
        passed_cells = {p[0] for p in pending if p[6]}
        pooled_by_pool: dict[tuple, dict | None] = {}
        for pool, items in facts_by_pool.items():
            passing = [f for cell, f in items if cell in passed_cells]
            pooled_by_pool[pool] = pooled_evidence(passing) if passing \
                else None

        # -- each pending twin's PAIR RULES (the cell x one partner
        # family) under the cell's own gate, then the pooled tier over
        # the PASSING pair cells (the buys' safety net at the pair grain)
        cell_ids, ev_cell = self._cell_ids(m_cf)
        pair_rows: dict[tuple, list[tuple]] = {}
        pair_pass: set[tuple[int, int]] = set()
        for cell, label, *_ in pending:
            bar, floor = self._bars.get(cell, (0.0, 0))
            gate = CellGate(gate_min={label: bar / 100.0},
                            floors={label: floor})
            rows = []
            for pt in partner_types:
                rec = pair_stats.get(pt, {}).get(cell)
                if rec is None:
                    continue
                n_p = int(rec["n"])
                if n_p < max(floor, 1):
                    continue
                dir_p = float(rec["dir_ave"])
                ok = gate.passes(label, n_p, dir_p)
                if ok:
                    pair_pass.add((cell_ids[cell], pt))
                rows.append((pt, n_p, dir_p, float(rec["dir_std"]),
                             float(rec["hit"]), ok,
                             gate.sample_scale(label, n_p)))
            pair_rows[cell] = rows
        pair_pooled = self._pair_pooled(m_cf, partner_types, ev_cell,
                                        pair_pass)

        # -- the twins + their dated snapshots
        twins: list[TwinSpec] = []
        perf_rows: list[dict] = []
        n_valid = 0
        n_pairs = 0
        n_valid_pairs = 0
        n_opt_twins = 0
        n_opt_pairs = 0
        for cell, label, n, dir_ave, std, hit, passed, sample_scale \
                in pending:
            code_id, st, sub, trend, regime, action = cell
            code = self._codes[code_id]
            pooled = pooled_by_pool.get((st, sub, action))
            valid = bool(passed and (
                label == "sell"
                or (pooled is not None and pooled["passed"])))
            n_valid += int(valid)
            al_rec = al.get(cell)
            if al_rec is not None:
                n_all, mean_all = int(al_rec["n"]), float(al_rec["dir_ave"])
            else:
                n_all, mean_all = n, dir_ave
            lone = None
            if n_all > n:
                lone = Population(
                    n=n_all - n,
                    dir_ave_pct=round(
                        (n_all * mean_all - n * dir_ave)
                        / (n_all - n) * 100.0, 4),
                )
            op_rec = op.get(cell)
            partners = partners_by_cell.get(cell, Counter())
            nfams = nfam_by_cell.get(cell, [MIN_FAMILIES])
            top_family, top_count = (partners.most_common(1)[0]
                                     if partners else (None, 0))
            # the twin's AS-OF is its family's own grid horizon — the
            # engine's _performance_as_of convention
            twin_as_of = as_of[self._family_grid.get(st, GRID_BASE_CLEAN)]
            pairs = [
                self._pair_evidence(
                    pt, n_p, dir_p, std_p, hit_p, ok, scale,
                    n_all, mean_all, label,
                    pair_pooled.get((st, sub, action, pt)),
                    window_rows=(OPTIONS_PAIR_WINDOW_ROWS
                                 if (st in opt_types or pt in opt_types)
                                 else 0))
                for pt, n_p, dir_p, std_p, hit_p, ok, scale
                in pair_rows.get(cell, [])
            ]
            n_pairs += len(pairs)
            n_valid_pairs += sum(p.valid for p in pairs)
            # the options cells' own twins ride the co-fire window
            options_twin = st in opt_types
            if options_twin:
                n_opt_twins += 1
                n_opt_pairs += len(pairs)
            else:
                n_opt_pairs += sum(p.window_rows > 0 for p in pairs)
            block = CompoundingBlock(
                version=COMPOUNDING_VERSION,
                definition=DEFINITION_OPTIONS if options_twin
                else DEFINITION,
                window_rows=OPTIONS_PAIR_WINDOW_ROWS if options_twin
                else None,
                min_families=MIN_FAMILIES,
                as_of=twin_as_of,
                plain=Population(n=n_all,
                                 dir_ave_pct=round(mean_all * 100.0, 4)),
                cofire=Population(n=n,
                                  dir_ave_pct=round(dir_ave * 100.0, 4)),
                cofire_share=round(n / n_all, 4) if n_all else 0.0,
                lone=lone,
                conflict=None if op_rec is None else Population(
                    n=int(op_rec["n"]),
                    dir_ave_pct=round(float(op_rec["dir_ave"]) * 100.0, 4),
                ),
                partners=Partners(
                    mean_families=round(sum(nfams) / len(nfams), 4),
                    top_family=(SIGNAL_TYPE_LABEL.get(top_family)
                                if top_family is not None else None),
                    top_share=round(top_count / n, 4),
                ),
                gate=GateDigest(passed=bool(passed),
                                sample_scale=round(sample_scale, 4)),
                pooled=None if pooled is None else PooledDigest(
                    n=pooled["n"], dir_ave_pct=pooled["dir_ave_pct"],
                    t_stat=pooled["t_stat"], hit_rate=pooled["hit_rate"],
                    passed=pooled["passed"], starved=pooled["starved"],
                    conf_scale=pooled["conf_scale"],
                ),
                pairs=pairs,
            )
            twins.append(TwinSpec(
                code=code, signal_type=st, signal_sub_type=sub,
                trend=trend, regime_state=regime, action=action,
                is_valid=valid, compounding=block,
            ))
            perf_rows.append({
                "code": code, "sec_type": self._st,
                "signal_type": st, "signal_sub_type": sub, "trend": trend,
                "regime_state": regime, "action": action,
                "is_compounding": True,
                "date": twin_as_of, **_measure_of(n, dir_ave, std, hit),
                "is_in_portfolio": False,
            })
        digest.n_twins = len(twins)
        digest.n_valid = n_valid
        digest.n_starved_skipped = n_starved
        digest.n_pairs = n_pairs
        digest.n_pairs_valid = n_valid_pairs
        digest.n_options_twins = n_opt_twins
        digest.n_options_pairs = n_opt_pairs
        plain_recomputed = {
            (self._codes[cell[0]],) + cell[1:]:
                (int(rec["n"]), round(float(rec["dir_ave"]) * 100.0, 4))
            for cell, rec in al.items()
        }
        return CompoundingResult(twins, perf_rows, digest, plain_recomputed)

    # -- whole-frame helpers ---------------------------------------------
    @staticmethod
    def _per_cell(sub: pd.DataFrame) -> dict[tuple, dict]:
        """cell_stats per action over a measurable-trigger frame — the
        engine's own per-cell measure (n / dir_ave / std / hit), keyed
        by the pass's cell key."""
        out: dict[tuple, dict] = {}
        parts = []
        for action, label in _ACTION_LABEL.items():
            side = sub.loc[sub["action"] == action]
            if not side.empty:
                parts.append(cell_stats(side, label, KEYS))
        if not parts:
            return out
        for rec in pd.concat(parts, ignore_index=True).to_dict("records"):
            out[tuple(int(rec[k]) for k in KEYS)] = rec
        return out

    @staticmethod
    def _pair_stats(m_all: pd.DataFrame,
                    partner_types: list[int]) -> dict[int, dict[tuple, dict]]:
        """cell_stats per partner family over the cell's measurable
        triggers on THAT family's same-side day-sides (the pair rules'
        populations; across the options co-fire window where the bearer
        or the partner is an options family — the _pp{t} presence
        columns) — the whole-frame pass; a family never pairs with
        itself."""
        own = m_all["signal_type"]
        out: dict[int, dict[tuple, dict]] = {}
        for pt in partner_types:
            sub = m_all.loc[(m_all[f"_pp{pt}"] == 1) & (own != pt)]
            if not sub.empty:
                out[pt] = CompoundingEngine._per_cell(sub)
        return out

    @staticmethod
    def _cell_ids(sub: pd.DataFrame) -> tuple[dict[tuple, int], np.ndarray]:
        """The measurable co-fire triggers' dense cell ids (host numpy
        over the int64 key columns): the sorted cell -> its id, and each
        trigger row's id — the pair pooled tier's (cell, partner)
        lookup."""
        keys = np.stack([host_array(sub[k]).astype("int64") for k in KEYS],
                        axis=1)
        uniq, ev_cell = np.unique(keys, axis=0, return_inverse=True)
        return ({tuple(int(v) for v in row): i
                 for i, row in enumerate(uniq)},
                np.asarray(ev_cell, dtype="int64").reshape(-1))

    @staticmethod
    def _pair_evidence(pt: int, n_p: int, dir_p: float, std_p: float,
                       hit_p: float, passed: bool, scale: float,
                       n_all: int, mean_all: float, label: str,
                       pooled: dict | None, *,
                       window_rows: int = 0) -> PairEvidence:
        """One pair rule's evidence block — the engines' snapshot
        rounding (_measure_of), the cell's triggers WITHOUT the family
        as the comparison, the cell's own verdict rule (a buy also
        clears the pooled tier); ``window_rows`` > 0 marks a pair across
        the options co-fire window."""
        m = _measure_of(n_p, dir_p, std_p, hit_p)
        return PairEvidence(
            family=SIGNAL_TYPE_LABEL.get(pt, str(pt)),
            window_rows=int(window_rows),
            n=m["n_episodes"],
            dir_ave_pct=m["dir_ave_pct"],
            dir_std_pct=m["dir_std_pct"],
            t_stat=m["t_stat"],
            hit_rate=m["hit_rate"],
            rest=None if n_all <= n_p else Population(
                n=n_all - n_p,
                dir_ave_pct=round(
                    (n_all * mean_all - n_p * dir_p)
                    / (n_all - n_p) * 100.0, 4)),
            passed=bool(passed),
            sample_scale=round(scale, 4),
            pooled=None if pooled is None else PooledDigest(
                n=pooled["n"], dir_ave_pct=pooled["dir_ave_pct"],
                t_stat=pooled["t_stat"], hit_rate=pooled["hit_rate"],
                passed=pooled["passed"], starved=pooled["starved"],
                conf_scale=pooled["conf_scale"]),
            valid=bool(passed and (
                label == "sell"
                or (pooled is not None and pooled["passed"]))),
        )

    def _pair_pooled(self, m_cf: pd.DataFrame, partner_types: list[int],
                     ev_cell: np.ndarray,
                     pair_pass: set[tuple[int, int]]
                     ) -> dict[tuple, dict | None]:
        """The pooled evidence tier per (family, sub type, action,
        partner family) over the PASSING pair cells' triggers — ONE
        host boundary: the pair-event long form ((trigger, partner)
        rows — a trigger joins once per same-side partner family),
        masked to the passing (cell, partner) pairs, grouped by pool
        and handed to engines/evaluation.pooled_evidence pool by pool."""
        if not pair_pass:
            return {}
        pt_index = {pt: j for j, pt in enumerate(partner_types)}
        pass_mat = np.zeros((int(ev_cell.max()) + 1, len(partner_types)),
                            dtype="bool")
        for cid, pt in pair_pass:
            pass_mat[cid, pt_index[pt]] = True
        a_pres = host_array(
            m_cf[[f"_pp{t}" for t in partner_types]]).astype("int64")
        a_st = host_array(m_cf["signal_type"]).astype("int64")
        a_sub = host_array(m_cf["signal_sub_type"]).astype("int64")
        a_ac = host_array(m_cf["action"]).astype("int64")
        a_year = host_array(m_cf["date"].dt.year).astype("int64")
        a_blend = host_array(m_cf["_blend"]).astype("float64")
        a_fwd = {h: host_array(m_cf[f"_fwd{h}"]).astype("float64")
                 for h in _FWD_HS}
        ev_idx, pt_idx = [], []
        for j, pt in enumerate(partner_types):
            sel = np.nonzero((a_pres[:, j] != 0) & (a_st != pt))[0]
            ev_idx.append(sel)
            pt_idx.append(np.full(sel.size, j, dtype="int64"))
        ev_idx = np.concatenate(ev_idx)
        pt_idx = np.concatenate(pt_idx)
        keep = pass_mat[ev_cell[ev_idx], pt_idx]
        ev_idx, pt_idx = ev_idx[keep], pt_idx[keep]
        out: dict[tuple, dict | None] = {}
        if ev_idx.size == 0:
            return out
        pool_keys = np.stack(
            [a_st[ev_idx], a_sub[ev_idx], a_ac[ev_idx],
             np.asarray(partner_types, dtype="int64")[pt_idx]], axis=1)
        pools, pool_id = np.unique(pool_keys, axis=0, return_inverse=True)
        pool_id = np.asarray(pool_id, dtype="int64").reshape(-1)
        order = np.argsort(pool_id, kind="stable")
        counts = np.bincount(pool_id, minlength=pools.shape[0])
        starts = np.concatenate(([0], np.cumsum(counts)))
        sorted_ev = ev_idx[order]
        buy_code = ACTION_CODE["buy"]
        for p in range(pools.shape[0]):
            facts = []
            for i in sorted_ev[starts[p]:starts[p + 1]]:
                sgn = 1.0 if int(a_ac[i]) == buy_code else -1.0
                facts.append({
                    "year": int(a_year[i]),
                    "fav": float(a_blend[i]) * 100.0 * sgn,
                    **{f"f{h}": float(a_fwd[h][i]) * 100.0 * sgn
                       for h in _FWD_HS},
                })
            out[tuple(int(v) for v in pools[p])] = pooled_evidence(facts)
        return out

    def _attach_options_window(
            self, ev: pd.DataFrame, e: pd.DataFrame,
            frames: dict[str, pd.DataFrame], partner_types: list[int],
            cid: pd.DataFrame) -> tuple[pd.DataFrame, list[int], set[int],
                                        pd.DataFrame | None]:
        """THE OPTIONS CO-FIRE WINDOW (see the module docstring). Adds to
        ``ev``: ``_pp{t}`` — the PAIR presence per partner family (the
        same-day ``_p{t}`` everywhere except across the options window),
        ``_opt`` — the row belongs to an options cell (its twin's
        population is the window co-fire), ``cofire`` re-judged for
        those rows, and ``bk_day`` / ``bk_nfam`` — the bookkeeping day-
        side id and same-side family count (the same-day ones for every
        other row). Returns the frame, the partner types (the same-day
        families plus every family firing at the option underlyings),
        the options types present in the scope, and the options cells'
        window family book (``fam_w``; None when the scope has none).
        ONE host boundary per grid: the presence matrices. The day grid
        rides the join key — ``_pos`` is an ordinal among the CODE's rows
        of ONE grid, so two grids' rows must never match each other."""
        keys = ["grid", "code_id", "_pos", "action"]
        st_ev = host_array(ev["signal_type"]).astype("int64")
        opt_present = sorted({int(t) for t in host_array(e["signal_type"])
                              .tolist() if int(t) in self._options_types})
        if not opt_present:
            # no options signal in the scope: every pair is same-day
            for t in partner_types:
                ev[f"_pp{t}"] = ev[f"_p{t}"]
            ev["_opt"] = np.zeros(len(ev), dtype="bool")
            ev["bk_day"] = ev["day_id"]
            ev["bk_nfam"] = ev["n_fam"]
            return ev, list(partner_types), set(), None
        window_codes = sorted({str(c) for c in host_array(
            e.loc[e["signal_type"].isin(opt_present), "code"]).tolist()})
        u_ids = np.array([self._code_index[c] for c in window_codes],
                         dtype="int64")
        fires = e.loc[e["code"].isin(window_codes),
                      ["code", "date", "action", "signal_type"]] \
            .drop_duplicates().merge(cid, on="code", how="inner")
        partner_types = sorted(
            set(int(t) for t in partner_types)
            | {int(t) for t in host_array(fires["signal_type"]).tolist()}
            | {int(t) for t in st_ev.tolist()})
        types = np.asarray(partner_types, dtype="int64")
        wcols = [f"_w{t}" for t in partner_types]
        at_u = np.isin(host_array(ev["code_id"]), u_ids)
        on_grids = host_array(ev["grid"])
        st0 = host_array(ev["signal_type"]).astype("int64")
        pres_parts: list[pd.DataFrame] = []
        opt_parts: list[pd.DataFrame] = []
        for gname in sorted({str(x) for x in on_grids.tolist()}):
            fr = frames.get(gname)
            if fr is None:
                continue
            sel = (on_grids == gname) & at_u
            if not sel.any():
                continue
            ev["_sel"] = sel.astype("int8")
            need = ev.loc[ev["_sel"] == 1, keys].drop_duplicates() \
                .sort_values(keys).reset_index(drop=True)
            pres = self._window_presence(fr, fires, need, u_ids, types,
                                         OPTIONS_PAIR_WINDOW_ROWS, wcols)
            pres_parts.append(pres)
            opt_sel = sel & np.isin(st0, np.asarray(opt_present,
                                                    dtype="int64"))
            if opt_sel.any():
                ev["_sel"] = opt_sel.astype("int8")
                need_o = ev.loc[ev["_sel"] == 1, keys].drop_duplicates()
                opt_parts.append(pres.merge(need_o, on=keys,
                                            how="inner"))
        if not pres_parts:
            # options events in the scope but no cell event on a grid row
            # at their codes: nothing to pair — every pair is same-day
            for t in partner_types:
                ev[f"_pp{t}"] = ev[f"_p{t}"]
            ev["_opt"] = np.zeros(len(ev), dtype="bool")
            ev["bk_day"] = ev["day_id"]
            ev["bk_nfam"] = ev["n_fam"]
            return ev, list(partner_types), set(), None
        ev = ev.drop(columns=["_sel"]).merge(
            pres_parts[0] if len(pres_parts) == 1
            else pd.concat(pres_parts, ignore_index=True),
            on=keys, how="left")
        for c in wcols:
            ev[c] = ev[c].fillna(0).astype("int8")
        # the options cells' window book: day-side ids over their own
        # day-sides + the same-side families inside each window
        fam_w = None
        wday = np.full(len(ev), -1, dtype="int64")
        if opt_parts:
            po = opt_parts[0] if len(opt_parts) == 1 else \
                pd.concat(opt_parts, ignore_index=True)
            mat = host_array(po[wcols]).astype("bool")
            d_i, t_i = np.nonzero(mat)
            fam_w = pd.DataFrame({
                "day_id": d_i.astype("int64"),
                "signal_type": types[t_i],
            }).sort_values("day_id").reset_index(drop=True)
            ids = pd.DataFrame({
                "grid": host_array(po["grid"]),
                "code_id": host_array(po["code_id"]).astype("int64"),
                "_pos": host_array(po["_pos"]).astype("int64"),
                "action": host_array(po["action"]).astype("int64"),
                "_wday": np.arange(len(po), dtype="int64"),
            })
            ev = ev.merge(ids, on=keys, how="left")
            wday = host_array(ev["_wday"].fillna(-1)).astype("int64")
            ev = ev.drop(columns=["_wday"])
        # the pair presence + the options cells' own window population
        # (every per-row array is read off THIS frame — after the merges)
        st_ev = host_array(ev["signal_type"]).astype("int64")
        is_opt = np.isin(st_ev, np.asarray(opt_present, dtype="int64"))
        wmat = host_array(ev[wcols]).astype("int64")
        cols = safe_columns(ev)
        for t in partner_types:
            if f"_p{t}" not in cols:
                ev[f"_p{t}"] = np.zeros(len(ev), dtype="int8")
        pmat = host_array(ev[[f"_p{t}" for t in partner_types]]) \
            .astype("int64")
        use_w = is_opt[:, None] | np.isin(
            types, np.asarray(opt_present, dtype="int64"))
        pp = pd.DataFrame(np.where(use_w, wmat, pmat).astype("int8"),
                          columns=[f"_pp{t}" for t in partner_types])
        ev = pd.concat([ev.reset_index(drop=True), pp], axis=1)
        own = np.searchsorted(types, st_ev)
        n_fam_w = 1 + wmat.sum(axis=1) - wmat[np.arange(len(ev)), own]
        same_day = host_array(ev["n_fam"]) >= MIN_FAMILIES
        ev["_opt"] = is_opt
        ev["cofire"] = np.where(is_opt, n_fam_w >= MIN_FAMILIES, same_day)
        ev["bk_day"] = np.where(is_opt, wday,
                                host_array(ev["day_id"]))
        ev["bk_nfam"] = np.where(is_opt, n_fam_w,
                                 host_array(ev["n_fam"]))
        return ev, partner_types, set(opt_present), fam_w

    @staticmethod
    def _window_presence(fr: pd.DataFrame, fires: pd.DataFrame,
                         need: pd.DataFrame, u_ids: np.ndarray,
                         types: np.ndarray, w: int,
                         wcols: list[str]) -> pd.DataFrame:
        """The WINDOW presence of every family on one grid's day-sides
        at the option underlyings: ``_w{t}`` = 1 where family t fired the
        same side on one of the day's prior w rows of the code's own
        grid (the day itself included). ONE host boundary: the grid rows
        at the underlyings are the code-contiguous axis, a fire is a
        boolean per (row, family, side), and the running last-fire
        ordinal per (family, side) gives the window in one cumulative
        pass per code; materialized through the REAL DataFrame ctor on
        the requested ``need`` day-sides."""
        rows = fr.loc[fr["code_id"].isin(u_ids),
                      ["code_id", "date", "_pos"]] \
            .sort_values(["code_id", "_pos"]).reset_index(drop=True)
        rows["_row"] = np.arange(len(rows), dtype="int64")
        f = fires.merge(rows[["code_id", "date", "_row"]],
                        on=["code_id", "date"], how="inner")
        n, T = len(rows), len(types)
        fire = np.zeros((n, T, 2), dtype="bool")
        if len(f):
            tf = host_array(f["signal_type"]).astype("int64")
            j = np.searchsorted(types, tf)
            keep = (j < T) & (types[np.minimum(j, T - 1)] == tf)
            if keep.any():
                # the keep mask rides an int8 column (never a boolean
                # ndarray key on a proxied frame)
                f["_keep"] = keep.astype("int8")
                fk = f.loc[f["_keep"] == 1]
                fire[host_array(fk["_row"]).astype("int64"),
                     np.searchsorted(types,
                                     host_array(fk["signal_type"])
                                     .astype("int64")),
                     host_array(fk["action"]).astype("int64")] = True
        r_code = host_array(rows["code_id"]).astype("int64")
        r_pos = host_array(rows["_pos"]).astype("int64")
        pres = np.zeros((n, T, 2), dtype="bool")
        bounds = np.flatnonzero(np.diff(r_code)) + 1
        starts = np.concatenate(([0], bounds))
        ends = np.concatenate((bounds, [n]))
        for s0, e0 in zip(starts, ends):
            pos = r_pos[s0:e0]
            last = np.maximum.accumulate(
                np.where(fire[s0:e0], pos[:, None, None], -1), axis=0)
            pres[s0:e0] = (last >= 0) & (last >= pos[:, None, None] - w)
        u_code, first = np.unique(r_code, return_index=True)
        n_code = host_array(need["code_id"]).astype("int64")
        n_pos = host_array(need["_pos"]).astype("int64")
        n_act = host_array(need["action"]).astype("int64")
        row = first[np.searchsorted(u_code, n_code)] + n_pos
        sel = pres[row, :, n_act].astype("int8")
        return pd.concat([need.reset_index(drop=True),
                          pd.DataFrame(sel, columns=wcols)], axis=1)

    def _event_bookkeeping(self, m_cf: pd.DataFrame,
                           fam: pd.DataFrame, *,
                           day_col: str = "day_id",
                           nfam_col: str = "n_fam") -> tuple[dict, dict, dict]:
        """ONE host boundary: the co-fire triggers' pooled facts per
        (family, sub type, action) and their partner families per cell.
        Every array here is plain numpy (the frames are code_id keyed).
        ``day_col`` / ``nfam_col`` select the day-side book: the
        same-day one (the defaults) or the options cells' window one."""
        a_cid = host_array(m_cf["code_id"]).astype("int64")
        a_day = host_array(m_cf[day_col]).astype("int64")
        a_st = host_array(m_cf["signal_type"]).astype("int64")
        a_sub = host_array(m_cf["signal_sub_type"]).astype("int64")
        a_tr = host_array(m_cf["trend"]).astype("int64")
        a_rg = host_array(m_cf["regime_state"]).astype("int64")
        a_ac = host_array(m_cf["action"]).astype("int64")
        a_year = host_array(m_cf["date"].dt.year).astype("int64")
        a_blend = host_array(m_cf["_blend"]).astype("float64")
        a_fwd = {h: host_array(m_cf[f"_fwd{h}"]).astype("float64")
                 for h in _FWD_HS}
        a_nfam = host_array(m_cf[nfam_col]).astype("int64")
        f_day = host_array(fam["day_id"]).astype("int64")
        f_sig = host_array(fam["signal_type"]).astype("int64")
        starts = np.searchsorted(f_day, a_day, side="left")
        ends = np.searchsorted(f_day, a_day, side="right")
        buy_code = ACTION_CODE["buy"]
        facts_by_pool: dict[tuple, list] = defaultdict(list)
        partners_by_cell: dict[tuple, Counter] = defaultdict(Counter)
        nfam_by_cell: dict[tuple, list] = defaultdict(list)
        for i in range(len(a_day)):
            own = int(a_st[i])
            partners = f_sig[starts[i]:ends[i]]
            cell = (int(a_cid[i]), own, int(a_sub[i]), int(a_tr[i]),
                    int(a_rg[i]), int(a_ac[i]))
            counter = partners_by_cell[cell]
            for p in partners:
                if int(p) != own:
                    counter[int(p)] += 1
            nfam_by_cell[cell].append(int(a_nfam[i]))
            sgn = 1.0 if int(a_ac[i]) == buy_code else -1.0
            facts_by_pool[(own, int(a_sub[i]), int(a_ac[i]))].append(
                (cell, {
                    "year": int(a_year[i]),
                    "fav": float(a_blend[i]) * 100.0 * sgn,
                    **{f"f{h}": float(a_fwd[h][i]) * 100.0 * sgn
                       for h in _FWD_HS},
                }),
            )
        return facts_by_pool, partners_by_cell, nfam_by_cell
