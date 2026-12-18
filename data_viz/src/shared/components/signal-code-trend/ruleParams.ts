/**
 * ruleParams — the PURE readers of a rule cell's rule_params payload
 * (the shared vocabulary of the rules-era panels): the cell's display
 * key and the breach-bar word decoded from the family's bar_def.
 * Pure .ts (no component) so the panels stay fast-refresh clean.
 */
import type {
  SignalCompounding,
  SignalCompoundingPair,
  SignalRule,
} from "@/lib/api-client";
import { SIGNAL_TYPE_LABELS, signalSubWord } from "./families";

/** Whether the row is a CO-FIRE TWIN (signal_rules.is_compounding —
 *  the compounding pass's evidence variant of a plain trading cell,
 *  2026-12-15). Custom-tier rows carry no flag → false. */
export const isCompoundingRule = (
  r: Pick<SignalRule, "is_compounding">,
): boolean => r.is_compounding === true;

/** The PLAIN cell's key — "sub|trend|regime|action"; a twin shares it
 *  with the cell it variants (the host chart's bolded-cell key). */
export const ruleBaseKey = (r: SignalRule): string =>
  `${r.signal_sub_type}|${r.trend}|${r.regime_state}|${r.action}`;

/** The PAIR a PAIR VIEW-ROW names — rule_params.compounding.pair, set
 *  by compoundingPairRows on a client-built row (never on a server
 *  row); null on every other row. */
export const pairOf = (r: SignalRule): SignalCompoundingPair | null =>
  (compoundingOf(r) as (SignalCompounding & { pair?: SignalCompoundingPair }) | null)
    ?.pair ?? null;

/** A pair rule's CO-FIRE WINDOW in traded rows — 0 = the same-day grain;
 *  > 0 = the options co-fire window (the bearer or the partner is an
 *  options family: signal-2's same-side signal within that many prior
 *  rows of the code's own grid). */
export const pairWindowRows = (
  pair: SignalCompoundingPair | null | undefined,
): number => pair?.window_rows ?? 0;

/** The window token on a pair view-row — "w≤10r"; empty on a same-day
 *  pair (the default grain carries no token). */
export const pairWindowWord = (
  pair: SignalCompoundingPair | null | undefined,
): string => {
  const w = pairWindowRows(pair);
  return w > 0 ? `w≤${w}r` : "";
};

/** The row's own key: the base key, suffixed "|cofire" on a twin (and
 *  the partner family on a pair view-row) so a cell, its co-fire twin
 *  and each of its pair rules never collide as a row / expansion key. */
export const ruleCellKey = (r: SignalRule): string => {
  if (!isCompoundingRule(r)) return ruleBaseKey(r);
  const pair = pairOf(r);
  return `${ruleBaseKey(r)}|cofire${pair != null ? `|${pair.family}` : ""}`;
};

/** A twin's evidence block (rule_params.compounding); null on a plain
 *  row or a twin whose payload lacks it. */
export const compoundingOf = (r: SignalRule): SignalCompounding | null =>
  isCompoundingRule(r) ? (r.rule_params?.compounding ?? null) : null;

/** The partner families outside the equity registry (the custom tier
 *  keeps its own rule tables — its fires are a PARTNER family of the
 *  compounding pass); every other partner reads SIGNAL_TYPE_LABELS. */
const PARTNER_LABELS: Record<string, string> = { custom: "Custom" };

/** A partner family's display label (signal-2 of a pair rule). */
export const partnerLabel = (family: string): string =>
  SIGNAL_TYPE_LABELS[family] ?? PARTNER_LABELS[family] ?? family;

/** The pair rule's NAME — "<signal-1> + <signal-2>" (the family labels:
 *  "RSI + MA Cross"; the cell's own sub signal rides the caller's
 *  suffix). Null on a row that names no pair. */
export const compoundingPairName = (r: SignalRule): string | null => {
  const pair = pairOf(r);
  if (pair == null) return null;
  const one = SIGNAL_TYPE_LABELS[r.signal_type] ?? r.signal_type;
  return `${one} + ${partnerLabel(pair.family)}`;
};

/** The COMPOUNDING VIEW's rows (2026-12-15, user-directed "add a
 *  filter … is compounding, then show the rule name as <signal-1> +
 *  <signal-2>"): each co-fire twin's pair rules listed as their own
 *  rows — the twin's row with the PAIR's evidence swapped in (measure,
 *  the action chip's confidence base, the pair-grain verdict) and the
 *  pair marked on the block (rule_params.compounding.pair). Rows keep
 *  the server's cell order; a cell's pairs sort by the partner's
 *  label. Twins without a pair (no single partner clears the sample
 *  floor) and plain rows list nothing. `pairFamily` narrows the rows to
 *  the pair rules that name that family on EITHER side — the cell is
 *  the family (signal-1) or the partner is (signal-2; the options scope
 *  lists a regular cell + the picked options family beside the options
 *  cells' own pairs, 2026-12-16); undefined = every pair. */
export const compoundingPairRows = <R extends SignalRule>(
  rules: R[],
  pairFamily?: string,
): R[] => {
  const out: R[] = [];
  for (const r of rules) {
    const c = compoundingOf(r);
    if (c?.pairs == null) continue;
    const pairs = [...c.pairs]
      .filter((p) => pairFamily == null
        || r.signal_type === pairFamily || p.family === pairFamily)
      .sort((a, b) => partnerLabel(a.family).localeCompare(partnerLabel(b.family)));
    for (const p of pairs) {
      const conf = r.rule_params.confidence;
      out.push({
        ...r,
        is_valid: p.valid,
        rule_params: {
          ...r.rule_params,
          measure: {
            n_episodes: p.n,
            dir_ave_pct: p.dir_ave_pct,
            dir_std_pct: p.dir_std_pct ?? null,
            t_stat: p.t_stat ?? null,
            hit_rate: p.hit_rate,
          },
          confidence: conf == null ? conf : { ...conf, base_pct: p.dir_ave_pct },
          compounding: { ...c, pair: p } as SignalCompounding,
        },
      });
    }
  }
  return out;
};

/** The pair view-row's Sub-signal word: the bare sub word of the
 *  cell's own sub signal (the muted suffix beside "<signal-1> +
 *  <signal-2>"). */
export const pairSubWord = (r: SignalRule): string =>
  signalSubWord(r.signal_type, r.signal_sub_type);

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
    // the options -> underlying families (2026-12-15, the study
    // docs/options_to_underlying_signal_study_2026-12-15.md): the
    // options_vix event bars over the 30-day vol index + the close, and
    // the options_wall breach flag (the wall distance's sign flip)
    case "ovix_atr_vol": {
      // the day move past k x its ATR20 DOWN, with the vol index's
      // 5-options-session response (bar_def.atr_window / atr_break_k /
      // vol_chg_window / vol_chg_min_pct)
      const k = num("atr_break_k");
      const w = num("atr_window");
      const vw = num("vol_chg_window");
      const vc = num("vol_chg_min_pct");
      return `day ≤ −${k != null ? fmtNum(k) : 2}×ATR${w ?? 20}`
        + (vc != null ? ` · VIX ${vw ?? 5}d > +${fmtNum(vc)}%` : "");
    }
    case "ovix_spike": {
      // the vol index's 5-session spike past the bar with the realized
      // vol elevated (rv_20's z over bar_def.rv_z_window above rv_z_min)
      const vw = num("vol_chg_window");
      const vc = num("vol_chg_min_pct");
      const rw = num("rv_z_window");
      const rz = num("rv_z_min");
      return `VIX ${vw ?? 5}d ≥ +${fmtNum(vc ?? 20)}%`
        + (rz != null ? ` · RV z${rw ?? 20} > ${fmtNum(rz)}` : "");
    }
    case "ovix_zlo": {
      // the vol index under its own rolling-z bar — the collapse
      const vw = num("vol_z_window");
      const z = num("vol_z_max");
      return `VIX z${vw ?? 20} < ${z != null ? fmtNum(z) : "−2"}`;
    }
    case "ovix_panic_peak": {
      // a statistical vol extreme (the stored vol_z_20 >= peak_z_min)
      // reached by a significant rise, on a down leg (the close below
      // its level vol_chg_window sessions back) — the 2026-12-17 peak
      // reshape (the former prior-window max × excess level bar left)
      const zw = num("peak_z_window");
      const zm = num("peak_z_min");
      const vw = num("vol_chg_window");
      const vc = num("vol_chg_min_pct");
      return `VIX z${zw ?? 20} ≥ ${zm != null ? fmtNum(zm) : 2}`
        + (vc != null ? ` · VIX ${vw ?? 5}d > +${fmtNum(vc)}% · close ↓` : "");
    }
    case "ovix_euphoria_peak": {
      // the panic peak's mirror — the same z-extreme escalation bar on
      // an UP leg: the observational consider-SELL flag (OBSERVATION_SIDE
      // window partner of the compounding pass)
      const zw = num("peak_z_window");
      const zm = num("peak_z_min");
      const vw = num("vol_chg_window");
      const vc = num("vol_chg_min_pct");
      return `VIX z${zw ?? 20} ≥ ${zm != null ? fmtNum(zm) : 2}`
        + (vc != null ? ` · VIX ${vw ?? 5}d > +${fmtNum(vc)}% · close ↑` : "");
    }
    case "ow_breach": {
      // the close crossing a wall (bar_def.distance_col names the side:
      // put_dist = below the put wall, call_dist = above the call wall)
      return barDef.distance_col === "put_dist"
        ? "close crosses below the put wall"
        : "close crosses above the call wall";
    }
    case "ow_reclaim": {
      // the close returning INSIDE a wall after a breach (the
      // 2026-12-17 study's lifecycle completion — wait rows)
      return barDef.distance_col === "put_dist"
        ? "close returns above the put wall (breach reclaimed)"
        : "close returns below the call wall (breach re-lost)";
    }
    case "ow_exit_flush": {
      // the OI-mass corridor's EXIT_LOW graded FLUSH — the
      // capitulation-grade breach snaps back (the 2026-12-17 study's
      // trading graduate); dev_z_min = the FLUSH bar in sigma20 units
      const dz = num("dev_z_min");
      return `corridor exit LOW · flush (depth ≥ ${dz != null ? fmtNum(dz) : "1.5"} σ)`;
    }
    case "ow_exit_noise": {
      // the corridor's EXIT_LOW graded NOISE — the sub-fluctuation
      // cross that continues (the observational continuation flag)
      const dz = num("dev_z_max");
      return `corridor exit LOW · noise (depth < ${dz != null ? fmtNum(dz) : "0.5"} σ)`;
    }
    default:
      return kind ? kind : "—";
  }
}
