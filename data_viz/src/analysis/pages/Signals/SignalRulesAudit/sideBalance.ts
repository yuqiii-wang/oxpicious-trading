/**
 * The side-balance LADDER's row model (pure): the API's ladder rows
 * grouped into SERIES (a family's window | axis, keyed by its anchor sub
 * type), each side's steps ordered tight → loose, with the shipped
 * totals and the EVEN row resolved — what the ladder chart and its
 * verdict read. Grouping and ordering only; every number is the
 * pipeline's (the UI computes no balance statistic).
 */
import type { SignalSideBalanceRow, SignalSideStance } from "@shared/types";
import { barStepWord, familyLabel, fmtBp, fmtInt, seriesLabel, sideRatioWord } from "./format";

export type BarKind = "tail" | "sigma";

export interface SeriesLadder {
  /** The anchor sub type code — the series' identity and pick value. */
  key: number;
  signal_type: number;
  family: string;
  label: string;
  kind: BarKind;
  /** "up" = a larger step is looser (tails); "down" = a smaller one. */
  loosen: "up" | "down";
  as_of: string;
  computed_at: string;
  /** Both sides' rows, tight → loose, buy before sell at equal steps. */
  rows: SignalSideBalanceRow[];
  buy: SignalSideBalanceRow[];
  sell: SignalSideBalanceRow[];
  /** The LOOSEST shipped step of each side — its at-bar columns are
   *  the side's shipped totals (fires, edges). */
  shippedBuy: SignalSideBalanceRow | null;
  shippedSell: SignalSideBalanceRow | null;
  even: SignalSideBalanceRow | null;
}

/** Ascending = deep (tight) → loose. */
export function loosenessKey(step: number, loosen: "up" | "down"): number {
  return loosen === "up" ? step : -step;
}

export function barKindOf(kind: unknown): BarKind {
  return kind === "fixed_sigma" ? "sigma" : "tail";
}

const NO_ROWS: SignalSideBalanceRow[] = [];

export function groupSeries(rows: SignalSideBalanceRow[] | undefined): SeriesLadder[] {
  const byKey = new Map<number, SignalSideBalanceRow[]>();
  for (const r of rows ?? NO_ROWS) {
    const list = byKey.get(r.series_sub_type);
    if (list) list.push(r);
    else byKey.set(r.series_sub_type, [r]);
  }
  const out: SeriesLadder[] = [];
  for (const [key, list] of byKey) {
    const head = list[0];
    const family = familyLabel(head.signal_type_label, head.signal_type);
    const loosen = head.params.loosen === "down" ? "down" : "up";
    const kind = barKindOf(head.bar_def.kind);
    const sorted = [...list].sort(
      (a, b) =>
        loosenessKey(a.bar_step, loosen) - loosenessKey(b.bar_step, loosen) ||
        a.action - b.action,
    );
    const loosestShipped = (action: number): SignalSideBalanceRow | null => {
      const shipped = sorted.filter((r) => r.action === action && r.is_shipped);
      if (shipped.length === 0) return null;
      return shipped.reduce((acc, r) =>
        loosenessKey(r.bar_step, loosen) > loosenessKey(acc.bar_step, loosen) ? r : acc,
      );
    };
    out.push({
      key,
      signal_type: head.signal_type,
      family,
      label: seriesLabel(
        head.signal_type_label ?? "",
        head.params,
        head.series_sub_type_label ?? String(key),
      ),
      kind,
      loosen,
      as_of: head.as_of,
      computed_at: head.computed_at,
      rows: sorted,
      buy: sorted.filter((r) => r.action === 0),
      sell: sorted.filter((r) => r.action === 1),
      shippedBuy: loosestShipped(0),
      shippedSell: loosestShipped(1),
      even: sorted.find((r) => r.is_even) ?? null,
    });
  }
  // the registry's family order, then the series label (numeric
  // collation — RSI(6) before RSI(10) before RSI(14))
  return out.sort(
    (a, b) =>
      a.signal_type - b.signal_type ||
      a.label.localeCompare(b.label, "en", { numeric: true }),
  );
}

export interface LadderVerdict {
  /** The shipped totals and where the imbalance comes from. */
  shipped: string;
  /** The even bar — or why it is unreachable inside the swept grid. */
  even: string;
  /** The walk-forward edge at the shipped bars and at the even bar. */
  edge: string;
  /** The uneven-vs-even answer for this series: the added rungs' edge and
   *  the stance move; null without an even row. */
  balance: string | null;
  /** The stylized long/flat stance comparison; null without an even row. */
  stance: string | null;
}

const sideWord = (action: number): "buy" | "sell" => (action === 0 ? "buy" : "sell");

const pctOf = (num: number, den: number): string =>
  den > 0 ? `${Math.round((100 * num) / den)}%` : "—";

const sumOf = (
  rows: SignalSideBalanceRow[],
  pick: (r: SignalSideBalanceRow) => number | null,
): number => rows.reduce((acc, r) => acc + (pick(r) ?? 0), 0);

const fmtSharpe = (v: number | null): string =>
  v == null || !Number.isFinite(v) ? "—" : v.toFixed(2);

const fmtTot = (v: number): string =>
  `${v >= 0 ? "+" : "−"}${fmtInt(Math.round(Math.abs(v)))}%`;

const stanceWord = (s: SignalSideStance): string =>
  `${pctOf(s.exposure * 100, 100)} exposure · Sharpe ${fmtSharpe(s.sharpe)} · ${fmtTot(s.tot_ret_pct)}`;

/** The verdict lines under the ladder chart — the pipeline's numbers read
 *  aloud (sums over the shipped rungs, the even row, the stance); the UI
 *  computes no balance statistic of its own. */
export function ladderVerdict(ladder: SeriesLadder): LadderVerdict {
  const word = (step: number): string => barStepWord(step, ladder.kind);
  const sideRows = (action: number): SignalSideBalanceRow[] =>
    ladder.rows.filter((r) => r.action === action);
  const shippedRows = (action: number): SignalSideBalanceRow[] =>
    sideRows(action).filter((r) => r.is_shipped);
  const buyFires = ladder.shippedBuy?.n_fires_at_bar ?? 0;
  const sellFires = ladder.shippedSell?.n_fires_at_bar ?? 0;
  const [big, small] = buyFires >= sellFires ? [0, 1] : [1, 0];
  const thin = sideWord(small);
  const other = sideWord(big);

  const gate = (action: number): string =>
    pctOf(
      sumOf(shippedRows(action), (r) => r.n_cells_pass),
      sumOf(shippedRows(action), (r) => r.n_cells),
    );
  const shipped = `Shipped bars — buy ${fmtInt(buyFires)} fires ⇄ sell ${fmtInt(sellFires)}`
    + ` (${sideRatioWord(buyFires, sellFires)}). At those bars the raw episodes run`
    + ` buy ${fmtInt(sumOf(shippedRows(0), (r) => r.n_episodes))} ⇄ sell`
    + ` ${fmtInt(sumOf(shippedRows(1), (r) => r.n_episodes))}; the evidence gate keeps`
    + ` ${gate(0)} of the buy cells and ${gate(1)} of the sell cells.`;

  const even = ladder.even;
  const thinRows = sideRows(small);
  const loosestThin = thinRows[thinRows.length - 1];
  const evenLine = even != null
    ? `Even bar — a ${thin} bar of ≈${word(even.bar_step)} matches the ${other} side's shipped total.`
    : `Even bar — unreachable inside the swept grid: loosening the ${thin} bar to`
      + ` ${loosestThin != null ? word(loosestThin.bar_step) : "—"} still yields only`
      + ` ${fmtInt(loosestThin?.n_fires_at_bar)} fires against the ${other} side's`
      + ` ${fmtInt(big === 0 ? buyFires : sellFires)}.`;

  const edgeLine = `Walk-forward edge — buy ${fmtBp(ladder.shippedBuy?.edge_wf_at_bar_bp)}`
    + ` · sell ${fmtBp(ladder.shippedSell?.edge_wf_at_bar_bp)} at the shipped bars`
    + (even != null
      ? `; at the even bar the ${thin} side reads ${fmtBp(even.edge_wf_at_bar_bp)}`
        + ` and the added rung alone ${fmtBp(even.edge_wf_bp)}`
        + ` (beyond drift ${fmtBp(even.excess_wf_at_bar_bp)}).`
      : ".");

  const st = even?.stance ?? null;
  const balance = even == null
    ? null
    : `Uneven vs even — evening adds ${thin} rungs with a ${fmtBp(even.edge_wf_bp)}`
      + ` walk-forward edge`
      + (st == null
        ? "."
        : ` and moves the stance from Sharpe ${fmtSharpe(st.shipped.sharpe)}`
          + ` / ${fmtTot(st.shipped.tot_ret_pct)} to ${fmtSharpe(st.even.sharpe)}`
          + ` / ${fmtTot(st.even.tot_ret_pct)}.`);
  const stance = st == null
    ? null
    : `Stance (long from a buy to the next sell, per code over the scope) —`
      + ` shipped: ${stanceWord(st.shipped)};`
      + ` evened (${thin} bar at the next looser rung ${word(st.even_step_loose)}):`
      + ` ${stanceWord(st.even)};`
      + ` buy & hold: ${stanceWord(st.buy_hold)}.`;

  return { shipped, even: evenLine, edge: edgeLine, balance, stance };
}

/** The default pick: among the series that HAVE an even bar (the ones
 *  the ladder answers on), the one with the LARGEST shipped imbalance —
 *  buy/sell fires furthest from 1 on the log scale; ties → the first.
 *  Without any even series, the most imbalanced one overall. */
export function mostBiasedIndex(series: SeriesLadder[]): number {
  const scoreOf = (s: SeriesLadder): number => {
    const b = s.shippedBuy?.n_fires_at_bar ?? 0;
    const sll = s.shippedSell?.n_fires_at_bar ?? 0;
    return b > 0 && sll > 0 ? Math.abs(Math.log(b / sll)) : 99;
  };
  let best = 0;
  let bestScore = -1;
  series.forEach((s, i) => {
    const score = scoreOf(s) + (s.even != null ? 100 : 0);
    if (score > bestScore) {
      bestScore = score;
      best = i;
    }
  });
  return best;
}
