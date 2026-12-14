/**
 * ruleParams — the PURE readers of a rule cell's rule_params payload
 * (the shared vocabulary of the rules-era panels): the cell's display
 * key and the breach-bar word decoded from the family's bar_def.
 * Pure .ts (no component) so the panels stay fast-refresh clean.
 */
import type { SignalRule } from "@/lib/api-client";

export const ruleCellKey = (r: SignalRule): string =>
  `${r.signal_sub_type}|${r.trend}|${r.regime_state}|${r.action}`;

const fmtPct = (v: number): string => {
  const s = (v * 100).toFixed(v * 100 % 1 === 0 ? 0 : 2).replace("-", "−");
  return s;
};

/** Plain number word (no ×100 — for values already in display units:
 *  the hedge_pairs bars carry pct/σ/ρ units natively). */
const fmtNum = (v: number): string =>
  Number.isInteger(v) ? String(v) : String(v).replace("-", "−");

/** The breach-bar display word from the cell's rule_params.bar_def —
 *  each family's own bar vocabulary, read defensively (unknown kinds
 *  fall back to the raw def). Pure; exported for reuse/tests. (The
 *  shared variant-axes' gate suffixes — bar_def.pe_gate /
 *  bar_def.ohlcv_gate — left the rows with the 2026-11-01
 *  variant-axes unlink.) */
export function ruleBarLabel(barDef: Record<string, unknown> | undefined):
  string {
  if (!barDef || typeof barDef !== "object") return "—";
  return baseBarWord(barDef);
}

/** The family bar word (the variant suffixes the wrapper once appended
 *  left with the 2026-11-01 variant-axes unlink). */
function baseBarWord(barDef: Record<string, unknown>): string {
  const kind = String(barDef.kind ?? "");
  const num = (k: string): number | null => {
    const v = barDef[k];
    return typeof v === "number" ? v : null;
  };
  switch (kind) {
    case "rolling_quantile": {
      const tail = num("tail_pct");
      return tail == null ? "own tail quantile"
        : `own ${tail}% tail · ${String(barDef.window_days ?? "")}d`;
    }
    case "rsi_tail_seesaw": {
      // the seesaw family (2026-12-07): the RSI(w) bottom-tail wash
      // (the mov_rsi bar machinery) gated by the code's own see-saw
      // gauge — bar_def.window / tail_pct / gauge_window /
      // gauge_min_corr (the corr of the code's daily return with the
      // 10Y CGB yield change above the gauge bar)
      const tail = num("tail_pct");
      const gw = num("gauge_window");
      const gc = num("gauge_min_corr");
      return `RSI ${String(barDef.window ?? "")} ≤ own `
        + `${tail != null ? tail : "?"}% tail · see-saw `
        + `c${gw != null ? gw : "?"}`
        + (gc != null ? ` > ${gc}` : "");
    }
    case "recent_extreme": {
      // the crowdedness family's v3 recent-extreme state: the crowd at
      // its trailing-window low/high gated by the underlying's own
      // trailing return direction (bar_def.side + trend_window)
      const w = String(barDef.window_days ?? "");
      const tw = String(barDef.trend_window ?? "");
      const low = barDef.side === "low";
      const state = low ? "low" : "high";
      const dir = low ? "↑" : "↓";
      return `crowd ${w}d ${state} · idx ${dir}${tw}d`;
    }
    case "crowd_floor": {
      // the crowdedness family's v4 drain_floor: the crowd composite
      // at its trailing-window bottom percentile while the index
      // ticks up (bar_def.pos_cut + trend_window)
      const w = String(barDef.window_days ?? "");
      const tw = String(barDef.trend_window ?? "");
      return `crowd ${w}d floor · idx ↑${tw}d`;
    }
    case "hot_tech_washout":
      // the v4 tech_washout: the hot set's px-vs-MA60 percentile under
      // water (the fresh-depth or amount-climax arm)
      return "hot tech washed out · vol climax";
    case "hot_tech_euphoria": {
      // the v4 tech_euphoria(_div): the crowd ma5 blow-off stretch
      // while the hot set is extended (+ the score divergence arm)
      return barDef.div === true
        ? "hot crowd stretched · div"
        : "hot crowd stretched";
    }
    case "fixed_sigma": {
      const k = num("k");
      return k == null ? "±kσ" : `±${k}σ`;
    }
    case "cross_excess": {
      const bar = num("min_below_gap");
      return bar == null ? "cross excess bar"
        : `excess ≤ ${fmtPct(bar)}%`;
    }
    case "gap_pct": {
      const below = num("below");
      return below == null ? "gap bar" : `gap ≤ ${fmtPct(below)}%`;
    }
    case "episode_gap": {
      const gap = num("max_gap_days");
      return gap == null ? "retest window" : `retest gap ≤ ${gap}d`;
    }
    // the hedge_pairs trio (2026-10-24; the tail grid widened and the
    // BOTH-WINDOWS union cell landed 2026-10-25): all THREE curves
    // (both legs + the broad market) in their own adaptive RSI tails
    // the same day — bar_def.windows carries EACH surviving window's
    // self-picked tail (the cell fires on either window's resonance;
    // the single window/tail fields decode the pre-union rows); the
    // mirror kind is the blow-off asymmetry check
    case "trio_rsi_tail":
    case "trio_rsi_tail_mirror": {
      const tail = num("tail_pct");
      const win = num("bar_window_days");
      const rsi = num("window");
      const cmp = kind === "trio_rsi_tail_mirror" ? "≥" : "≤";
      const wins = Array.isArray(barDef.windows)
        ? (barDef.windows as Array<Record<string, unknown>>)
          .filter((w) => w != null && typeof w === "object")
          .map((w) => ({
            window: typeof w.window === "number" ? w.window : null,
            tail: typeof w.tail_pct === "number" ? w.tail_pct : null,
          }))
          .filter((w) => w.tail != null)
        : [];
      if (wins.length > 0) {
        return `trio ${wins.map((w) => `RSI(${w.window ?? "?"})${cmp}${fmtNum(w.tail as number)}%`).join(" · ")} tail`
          + (win != null ? ` · ${win}d` : "");
      }
      return tail == null
        ? "trio RSI own tail quantile"
        : `trio RSI(${rsi ?? 14}) ${cmp} own ${fmtNum(tail)}% tail`
          + (win != null ? ` · ${win}d` : "");
    }
    // the hedge_pairs SPREAD sub (2026-10-25): the pair's long-short
    // spread curve (leg A long / leg B short, no market curve) vs its
    // own adaptive RSI tail — tail_pct is the WINNING candidate's tail
    // (the bar the measured gate self-picked for the pair); the mirror
    // kind is the asymmetry check
    case "spread_rsi_tail":
    case "spread_rsi_tail_mirror": {
      const tail = num("tail_pct");
      const win = num("bar_window_days");
      const rsi = num("window");
      return tail == null
        ? "spread RSI own tail quantile"
        : `spread RSI(${rsi ?? 14}) ${
          kind === "spread_rsi_tail_mirror" ? "≥" : "≤"
        } own ${fmtNum(tail)}% tail`
          + (win != null ? ` · ${win}d` : "");
    }
    // hedge_pairs (2026-10-18 market-decoupled rework): the legs'
    // gauge is the Short-Term-Movs signal itself — Wilder RSI vs the
    // leg's OWN adaptive percentile tail (the mov_rsi convention);
    // tail_pct arrives in percent. (The per-code component rules are
    // REAL mov_rsi rows — their bar_def kind "rolling_quantile" is
    // the shared case above.)
    case "hp_entry_legs_rsi": {
      const tail = num("tail_pct");
      const witness = num("witness_window");
      return `legs' RSI ≤ own ${fmtNum(tail ?? 0)}% tail`
        + (witness != null ? ` · paired ≤ ${witness}d` : "");
    }
    // the 2026-10-23 more-triggers graduates II (docs/
    // portfolio_more_triggers_study_2026-10-23.md): the market-free
    // legs pair (the trio without the market witness) + the two
    // ONE-leg cross-washes (a floor breakdown on one leg + an RSI
    // capitulation witness on the other leg / the market)
    case "hp_entry_rsi_legs": {
      const tail = num("tail_pct");
      const witness = num("witness_window");
      return `both legs' RSI ≤ own ${fmtNum(tail ?? 0)}% tail`
        + (witness != null ? ` · paired ≤ ${witness}d` : "");
    }
    case "hp_entry_wash_rsi": {
      const w = num("window");
      const wit = num("witness_window");
      const rsi = num("rsi_tail_pct");
      return `one leg < ${w ?? 120}d floor + other leg RSI ${
        fmtNum(rsi ?? 3)}% lo`
        + (wit != null ? ` · paired ≤ ${wit}d` : "");
    }
    case "hp_entry_wash_mkt1": {
      const w = num("window");
      const wit = num("witness_window");
      const mkt = num("mkt_tail_pct");
      return `one leg < ${w ?? 120}d floor + market RSI ${
        fmtNum(mkt ?? 3)}% lo`
        + (wit != null ? ` · paired ≤ ${wit}d` : "");
    }
    case "hp_exit_mkt_high": {
      const tail = num("tail_pct");
      const witness = num("witness_window");
      return `mkt RSI ≥ own ${fmtNum(tail ?? 0)}% hi tail`
        + (witness != null ? ` · ≤ ${witness}d` : "");
    }
    case "hp_catchup_rsi_hi": {
      const tail = num("tail_pct");
      return tail != null
        ? `lag RSI ≥ own ${fmtNum(tail)}% hi tail`
        : "laggard exhaustion";
    }
    case "hp_harvest": {
      const z = num("ratio_z");
      return z != null ? `|ratio z| ≥ ${fmtNum(z)}` : "ratio extreme";
    }
    // the 2026-10-20 momentum tilt (the harvest's opposite pair,
    // docs/hedge_pairs_spread_rotation_study_2026-10-20.md): at the
    // ratio divergence the drift measured CONTINUATION — the buy side
    // takes the strong leg, the sell side trims the laggard (both
    // legs selected by sign(ratio_z) same day)
    case "hp_mom_tilt": {
      const z = num("ratio_z");
      return z != null
        ? `mom tilt |ratio z| ≥ ${fmtNum(z)}`
        : "momentum tilt";
    }
    case "hp_stop_regime": {
      const broke = num("rho_off_break");
      const hedge = num("hedgeable_rho");
      const witness = num("witness_window");
      return `offset ρ ≥ ${fmtNum(broke ?? 0)}`
        + (hedge != null ? ` · hedgeable ρ ≤ ${fmtNum(hedge)}` : "")
        + (witness != null ? ` within ${witness}d` : "");
    }
    // the 2026-10-19 more-triggers graduates (docs/
    // hedge_pairs_more_triggers_study_2026-10-19.md): the rf washout
    // (both legs' Donchian-floor witnesses; the _mkt twin adds the
    // market's RSI lo-tail witness), the deep hedgeable turn-on, and
    // the weak leg's MA reclaim
    case "hp_entry_wash": {
      const w = num("window");
      const wit = num("witness_window");
      const mkt = num("mkt_tail_pct");
      return `both legs < ${w ?? 120}d floor`
        + (wit != null ? ` · paired ≤ ${wit}d` : "")
        + (mkt != null ? ` · mkt RSI ${fmtNum(mkt)}% lo` : "");
    }
    case "hp_entry_rho50": {
      const rho = num("rho_deep");
      return `offset ρ ≤ ${fmtNum(rho ?? -0.5)}`;
    }
    case "hp_entry_catchup_reclaim": {
      const ma = num("ma_window");
      return `weak leg re-crosses MA${ma ?? 60}`;
    }
    // the rebound family (2026-10-26): the drop→rebound→resolution
    // cells — the drop bar (min_drop_pct below the trailing-Wd high)
    // resolved by capit / fail / reclaim
    // (the news_wash family's news_state / news_interaction bar
    // decoders were removed 2026-11-22 with the family; the amplifier
    // tier that absorbed its rules was itself removed 2026-12-09)
    case "rebound_resolution": {
      const d = num("min_drop_pct");
      const win = num("window");
      const word = ({
        capit: "drop",
        fail: "stall",
        reclaim: "reclaim",
      } as Record<string, string>)[String(barDef.resolution ?? "")];
      return `${word ?? "rebound"} ≥ ${d != null ? fmtNum(d) : "5"}%`
        + (win != null ? ` · ${win}d high` : "");
    }
    // the macd family (2026-10-26): the classic signal-line crossover
    // cells — the bar is the EMA9 signal line itself (value = the
    // histogram as pct of close); the word renders the classic spans
    case "macd_cross": {
      const s = num("ema_short");
      const l = num("ema_long");
      const g = num("ema_signal");
      return "signal-line cross"
        + (s != null && l != null && g != null
          ? ` · EMA${fmtNum(s)}/${fmtNum(l)}/${fmtNum(g)}` : "");
    }
    // the money-flow families (2026-12-07, over analysis.mov_ave_money_
    // flow): the VWAP cross / stretch / slope legs, the CMF cross, the
    // A-D oscillator cross + trend mismatch, and the price / reading
    // DIVERGENCE the mfi / cmf / ad families share (bar_def.reading
    // names the indicator leg)
    case "vwap_cross": {
      // the close crossing a VWAP line (bar_def.line: vwap_20 / the
      // month-to-date vwap_month)
      const line = String(barDef.line ?? "");
      const leg = line === "vwap_month"
        ? "VWAP (month-to-date)"
        : `VWAP(${line.replace("vwap_", "")})`;
      return `close crosses ${leg}`;
    }
    case "vwap_stretch": {
      // the close k·σ stretched from the VWAP (σ = the volume-weighted
      // band sd; the k candidates 1.5 / 2 / 2.5 ride the cell params)
      const win = num("window");
      return `close stretched k·σ from VWAP(${win ?? 20})`;
    }
    case "vwap_slope": {
      // the slope-confirmed VWAP touch: BUY the low dipping a rising
      // VWAP and holding above it / SELL the high popping a falling one
      const low = barDef.leg === "low_dip";
      return low
        ? "low dips a rising VWAP(20) · holds above"
        : "high pops a falling VWAP(20) · holds below";
    }
    case "divergence": {
      // the reading leg: mfi_W / cmf_W → MFI(W) / CMF(W), ad_line
      const raw = String(barDef.reading ?? "");
      const m = /^(mfi|cmf)_(\d+)$/.exec(raw);
      const reading = raw === "ad_line"
        ? "A/D line"
        : m != null ? `${m[1]!.toUpperCase()}(${m[2]})` : raw;
      const half = num("pivot_half_width");
      const gap = num("max_pivot_gap");
      return `price / ${reading} divergence`
        + (half != null ? ` · pivots ±${half}` : "")
        + (gap != null ? ` · ≤ ${gap}d apart` : "");
    }
    case "cmf_cross": {
      // CMF crossing zero (the buffered candidates cross above +b /
      // below −b for b in 0 / 0.10 — the buffers ride the cell params)
      return `CMF(${num("window") ?? 20}) crosses 0`;
    }
    case "ad_osc_cross": {
      // the Chaikin oscillator (EMA fast − EMA slow of the A-D line)
      // crossing zero, read in its own trailing-|osc| units
      const f = num("fast");
      const s = num("slow");
      return "A/D oscillator crosses 0"
        + (f != null && s != null ? ` · EMA${fmtNum(f)}−EMA${fmtNum(s)}` : "");
    }
    case "trend_mismatch": {
      // the A/D line's N-row slope against the price's own N-row change
      // — opposite signs (BUY the line rising under a non-rising price,
      // SELL the line falling under a non-falling price; the z bar —
      // units of the line's mean |ad_mfv| × N — rides the cell params)
      const sw = num("slope_window");
      return `A/D line ${sw ?? 20}d slope vs price ${sw ?? 20}d change`
        + " · opposite signs";
    }
    default:
      return kind ? kind : "—";
  }
}
