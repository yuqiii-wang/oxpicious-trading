/**
 * Custom page meta — the local vocabulary + the chart-marker adapter.
 * The CUSTOM rules tier renders its own words here (it does not ride
 * the trading-signals API's family registry); the chart markers reuse
 * the shared SignalCodeTrendChart through a TradingSignal adapter.
 * Since the 2026-11 cell migration the rules rows are CELLS (sub ·
 * trend · regime · action) — the panel renders the shared
 * cell-context chips for the two context axes; this module stays the
 * family/sub-type vocabulary + the bar/stretch/evidence words.
 *
 * The PICK FAMILIES (2026-12-12, user-directed "in analysis signals
 * simple, there are three ema6 slope, collapse them into one btn EMA6
 * Slope, then put the three rules under diff sub types in EMA6
 * Slope"): the pick strip's buttons are rule FAMILIES — the EMA6-slope
 * rules collapse under the ONE EMA6 Slope pick and read as its sub
 * types in the rules + history panels (their Sub/Rule columns keep
 * the per-sub-type words; the turn sub type 6602 was REMOVED
 * 2026-12-12 and ema6_slope_drop RENAMED ema6_slope_deacceleration,
 * so the family carries the gap + deacceleration subs now). A UI
 * grouping ONLY: the DB/API rows keep their own signal_sub_type codes
 * (6600–6604) and every filter is client-side.
 *
 * THE NO JUMP FAMILY (2026-12-13, the fourth rule, sub type 6604): the
 * tier's NO-ACTION rule — a close-to-close jump day (beyond 4.5σ of the
 * gauge's own trailing 2-year std) carries a NO BUY and a NO SELL row.
 * Its words branch on `isNoJumpParams` at four places: the bar is the
 * JUMP bar (the fires sit BEYOND it), the stretch is the spacing since
 * the code's previous extreme, the evidence is the near-extreme rate
 * (the rule's own premise — also its validity reading), and the
 * expansion carries the 2-YEAR AUDIT that set the bar plus the
 * measured cost of acting (customNoJumpAuditRows /
 * customNoJumpActingWord) instead of a confidence ladder.
 *
 * THE NO ACTION FAMILY (2026-12-13, user-directed "study and add
 * history ... ema ... and close to close gap as prior knowledge to make
 * no action decision ... also study only what usually no action rules
 * should be, then implement as sub signal rules in custom signals"):
 * the ONE-SIDED no-action rules — sub types 6605..6609 — resolve the
 * jump day by its PRIOR KNOWLEDGE (the prior-5-traded-row EMA6 move,
 * the day's turnover against the code's own normal, the ETF universe's
 * jump breadth) and record ONE row, the action they advise against;
 * no_panic_sell reads a NON-jump day's distance below its EMA6. No Jump
 * keeps the direction-neutral remainder. The six `no_*` sub types ride
 * the ONE No Action pick (prefix-keyed, like the EMA6 Slope family);
 * `isNoActionParams` selects the family's words, `isOneSidedNoActionParams`
 * the one-sided rows' own (the measured-harm validity reading, the
 * line's bars and the study record in the expansion).
 */
import type {
  CustomConfidenceTier,
  CustomNoActionStudyCell,
  CustomNoJumpAudit,
  CustomNoJumpDirection,
  CustomNoJumpNearLeg,
  CustomRuleParams,
  CustomRule,
  CustomSignal,
} from "@shared/types";
import type { TradingSignal } from "@/lib/api-client";

/** The NO-ACTION family's pick key — every no-action rule's sub type
 *  starts with 'no_' (no_jump and the five one-sided rules; a future
 *  no-action rule joins the family automatically). */
export const NO_ACTION_FAMILY = "no_action";

/** The pick-strip family words per custom rule family. */
export const CUSTOM_FAMILY_LABELS: Record<string, string> = {
  open_close_gap: "Open-Close Gap",
  ema6_slope: "EMA6 Slope",
  [NO_ACTION_FAMILY]: "No Action",
};

/** The pick strip's family order — the rules' definition order
 * (open_close_gap first, the EMA6 Slope family second, the no-action
 * family last); a family the map does not know yet (a future rule)
 * follows alphabetically. */
export const CUSTOM_FAMILY_ORDER: string[] = [
  "open_close_gap",
  "ema6_slope",
  NO_ACTION_FAMILY,
];

/** The family a sub type rides: the ema6_slope prefix and the 'no_'
 *  prefix group (a future ema6 / no-action rule joins its family
 *  automatically); anything else is its own family. */
export const customFamilyOf = (subType: string): string =>
  subType.startsWith("ema6_slope")
    ? "ema6_slope"
    : subType.startsWith("no_")
    ? NO_ACTION_FAMILY
    : subType;

export const customFamilyLabel = (family: string): string =>
  CUSTOM_FAMILY_LABELS[family] ?? family;

/** The pick strip's options — the FAMILIES of the sub types the
 * security carries (the caller unions its rules + history sub types),
 * the known order first. */
export const customFamilyOptions = (subTypes: string[]): string[] => {
  const seen = new Set<string>();
  for (const s of subTypes) seen.add(customFamilyOf(s));
  return [...seen].sort((a, b) => {
    const ia = CUSTOM_FAMILY_ORDER.indexOf(a);
    const ib = CUSTOM_FAMILY_ORDER.indexOf(b);
    if (ia !== -1 && ib !== -1) return ia - ib;
    if (ia !== -1) return -1;
    if (ib !== -1) return 1;
    return a.localeCompare(b);
  });
};

/** The rules-panel + history-panel words per custom sub type (the
 *  per-rule rows under a family pick — the Sub signal / Rule columns;
 *  the turn sub type 6602 was REMOVED 2026-12-12 and 6603 renamed
 *  drop → deacceleration, user-directed; the one-sided no-action
 *  rules 6605..6609 joined the No Action family 2026-12-13). */
export const CUSTOM_SUB_TYPE_LABELS: Record<string, string> = {
  open_close_gap: "Open-Close Gap",
  ema6_slope_gap: "EMA6 Slope Gap",
  ema6_slope_deacceleration: "EMA6 Slope Deacceleration",
  no_jump: "No Jump",
  no_capitulation_sell: "No Capitulation Sell",
  no_breakout_sell: "No Breakout Sell",
  no_climax_buy: "No Climax Buy",
  no_lone_jump_buy: "No Lone Jump Buy",
  no_panic_sell: "No Panic Sell",
};

/** The rules table's row key — the CELL identity (sub · trend ·
 *  action; the regime axis is the constant pooled 'all', never a key
 *  member). */
export const customRuleKey = (r: CustomRule): string =>
  `${r.signal_sub_type}|${r.trend}|${r.action}`;

export const customRuleName = (r: CustomRule): string =>
  CUSTOM_SUB_TYPE_LABELS[r.signal_sub_type] ?? r.signal_sub_type;

export const customSubTypeLabel = (subType: string): string =>
  CUSTOM_SUB_TYPE_LABELS[subType] ?? subType;

/** TRUE for the NO-ACTION rule's payload (sub type 6604) — the four
 *  words below and the rules expansion branch on it. */
export const isNoJumpParams = (
  p: CustomRuleParams | null | undefined,
): boolean => p?.kind === "no_jump";

/** The ONE-SIDED no-action kinds (sub types 6605..6609): each rule
 *  blocks the ONE action its measured days say loses. */
export const CUSTOM_ONE_SIDED_KINDS: readonly string[] = [
  "no_capitulation_sell",
  "no_breakout_sell",
  "no_climax_buy",
  "no_lone_jump_buy",
  "no_panic_sell",
];

/** TRUE for a ONE-SIDED no-action rule's payload (6605..6609). */
export const isOneSidedNoActionParams = (
  p: CustomRuleParams | null | undefined,
): boolean => CUSTOM_ONE_SIDED_KINDS.includes(p?.kind ?? "");

/** TRUE for any row of the NO ACTION family (No Jump + the one-sided
 *  rules): the fixed negative no-action confidence, the previous-extreme
 *  spacing columns, the "no action" confidence reading. */
export const isNoActionParams = (
  p: CustomRuleParams | null | undefined,
): boolean => isNoJumpParams(p) || isOneSidedNoActionParams(p);

/** The no-action word of a row's declined action — what the chip
 *  reads (NO BUY / NO SELL); "BOTH" for the direction-neutral No Jump. */
export const customDeclinedWord = (p: CustomRuleParams): string =>
  isNoJumpParams(p) ? "BUY + SELL" : p.declined === "buy" ? "BUY" : "SELL";

// -- the no_jump words' number formatters (local; the gap / EMA6 words
// interpolate their own) -----------------------------------------------

const pct0 = (v: number | null | undefined): string =>
  v == null ? "—" : `${(v * 100).toFixed(0)}%`;
const pct1 = (v: number | null | undefined): string =>
  v == null ? "—" : `${(v * 100).toFixed(1)}%`;
const signedPct = (v: number | null | undefined): string =>
  v == null ? "—" : `${v >= 0 ? "+" : ""}${v.toFixed(2)}%`;
const liftWord = (v: number | null | undefined): string =>
  v == null ? "—" : `×${v.toFixed(2)}`;
/** A sign-aligned forward blend in % (the sign always shown). */
const blendWord = (v: number | null | undefined): string =>
  v == null ? "—" : `${v >= 0 ? "+" : ""}${v.toFixed(2)}%`;
const hitWord = (v: number | null | undefined): string =>
  v == null ? "—" : `${(v * 100).toFixed(0)}%`;

/** The rule row's near-extreme leg at one horizon (null = the
 *  horizon is not in the row's ladder). */
export const noJumpLeg = (
  p: CustomRuleParams,
  days: number | null | undefined,
): CustomNoJumpNearLeg | null =>
  days == null ? null : (p.performance?.near?.find((x) => x.days === days) ?? null);

/** The near-extreme leg as one word: the rate on the jump days vs the
 *  same reading on the other days, and their ratio. */
const nearWord = (leg: CustomNoJumpNearLeg | null): string =>
  leg?.rate == null
    ? "—"
    : `${pct1(leg.rate)} vs ${pct1(leg.base)} ${liftWord(leg.lift)}`;

/** The no-action rules' shared JUMP gauge — the day's close-to-close
 *  gap in the CLOSE gauge's own trailing σ (the ex-rights guard
 *  applies: a move the board's daily limit cannot produce is no
 *  reading). */
const jumpGaugeWord = (p: CustomRuleParams): string =>
  `day's close-to-close gap |close − prev close| (in its own trailing ` +
  `${p.gap_std_window ?? 510}-row σ, min ${p.gap_std_min_periods ?? 60}, ` +
  `shifted 1) > ${p.gap_bar ?? 4.5}σ`;

/** The bar word — what the trigger day reads against: the day's gap
 *  (the larger of its two gauge readings) under its rule's reading —
 *  the gap rules' fires sit UNDER their quiet bar, the deacceleration
 *  rule's BEYOND its big-gap bar, no_jump's BEYOND its jump bar (the
 *  close-to-close gauge alone), the one-sided no-action rules' the same
 *  jump bar resolved by the day's prior knowledge (no_panic_sell: no
 *  jump bar — the close's distance below its EMA6). (The legacy
 *  'ema6_slope_drop' kind — the same rule's rows written before the
 *  2026-12-12 rename at ad-hoc scopes — reads the deacceleration
 *  branch.) */
export const customBarWord = (p: CustomRuleParams): string =>
  isNoJumpParams(p)
    ? `${jumpGaugeWord(p)} — the JUMP day (fires BEYOND the bar: NO BUY ` +
      `+ NO SELL, direction-neutral — only the jump days no one-sided No ` +
      `Action rule resolves); a move the board's daily limit cannot ` +
      `produce (an ex-rights break in the unadjusted stock series) is no ` +
      `reading`
    : isOneSidedNoActionParams(p)
    ? p.kind === "no_panic_sell"
      ? `no jump bar — a NON-jump day (one with a close-to-close reading ` +
        `within ${p.gap_bar ?? 4.5}σ) whose close sits ` +
        `${-(p.factors?.below_ema_pct ?? -3)}% or more BELOW its EMA6: the ` +
        `panic-sell state (fires BEYOND the bar)`
      : `${jumpGaugeWord(p)} — the JUMP day, resolved ONE-SIDED by what ` +
        `the earlier days already showed: fires NO ${customDeclinedWord(p)} ` +
        `only (first match wins over the other one-sided rules; No Jump ` +
        `takes the remainder)`
    : p.kind === "ema6_slope_deacceleration" || p.kind === "ema6_slope_drop"
    ? `day's gap (the larger of open-to-close and close-to-close, each in ` +
      `its own trailing ${p.gap_std_window ?? 255}-row σ, min ` +
      `${p.gap_std_min_periods ?? 60}, shifted 1) > ${p.gap_bar ?? 1.0}σ — ` +
      `the BIG-gap day (fires BEYOND the bar, direction-neutral)`
    : `day's gap (the larger of open-to-close and close-to-close, each in ` +
      `its own trailing ${p.gap_std_window ?? 255}-row σ, min ` +
      `${p.gap_std_min_periods ?? 60}, shifted 1) < ${p.gap_bar}σ — both gauges quiet`;

/** The two gap rules' TRIGGER-DAY condition (the 2026-12-13 rule study,
 *  user-directed "study improvements ... by adding more conditions ..."):
 *  the episode's FIRST quiet / narrow day decides — the BUY day's close
 *  position inside its range, the SELL day's turnover against its own
 *  recent mean. Empty on a row written before the study (no fields). */
const gapTriggerDayWord = (p: CustomRuleParams): string =>
  p.close_pos_max == null || p.turnover_max == null
    ? ""
    : `; the episode's FIRST day decides — a failing one emits nothing: ` +
      `BUY only when the day closes below ` +
      `${Math.round(p.close_pos_max * 100)}% of its range ((close − low) ` +
      `/ (high − low)), SELL only when its turnover stays under ` +
      `${p.turnover_max}× its own trailing ` +
      `${p.turnover_mean_window ?? 20}-row mean (the day itself included)`;

/** The deacceleration rule's clauses from the same study (empty on a
 *  row written before it): the SELL's close-to-close bar, the BUY's
 *  day-before turn over an unbroken stretch, its 10-day drop floor and
 *  its close-position bar. The skip tolerance rides the stretch phrase
 *  itself. */
const deaccStudyWord = (p: CustomRuleParams): string =>
  p.skip_days == null
    ? ""
    : (p.sell_cc_bar != null && p.sell_cc_bar > 0
        ? `; the SELL's big day must ALSO move > ${p.sell_cc_bar}σ ` +
          `close-to-close`
        : "") +
      (p.buy_turn_lag != null && p.buy_turn_lag > 0
        ? `; the BUY's turn may instead sit on the day BEFORE the big ` +
          `day, over an UNBROKEN stretch`
        : "") +
      (p.buy_drop10_min_pct != null
        ? `; the BUY also needs the 10-day EMA move ≤ ` +
          `−${p.buy_drop10_min_pct}%` +
          (p.buy_close_pos_max != null
            ? ` and a close below ` +
              `${Math.round(p.buy_close_pos_max * 100)}% of the day's range`
            : "")
        : "");

/** The stretch word — the rule's qualifying stretch: the ema6 gap
 *  rule's ≥5-day consistent-EMA6-slope run ending the day BEFORE the
 *  trigger (it fires INSIDE it), the deacceleration rule's ≥2-day
 *  ABOVE/BELOW-AVERAGE-EMA6-slope run (slope vs its own trailing
 *  255-row mean, shifted 1 — sell on the above-average climb, buy on
 *  the below-average decline; one skipped day tolerated since the
 *  2026-12-13 rule study), or open_close_gap's ≥5-day ≥60%
 *  directional-gap window with its two-alternative displacement test —
 *  the two gap rules' with the trigger-day condition of the same study.
 *  no_jump and the one-sided no-action rules have no qualifying stretch
 *  — their rows carry the spacing since the code's PREVIOUS extreme
 *  (the previous jump day; no_panic_sell: the previous day in the
 *  panic state). */
export const customStretchWord = (p: CustomRuleParams): string =>
  isNoJumpParams(p)
    ? `no qualifying stretch — every jump day no one-sided No Action rule ` +
      `resolves fires (the direction-neutral remainder); the row's cutoff ` +
      `date is the code's PREVIOUS jump day (itself at the first jump), ` +
      `stretch_days the traded rows since it and side_share the jump-day ` +
      `density of that spacing (2 / rows since)`
    : isOneSidedNoActionParams(p)
    ? p.kind === "no_panic_sell"
      ? `no qualifying stretch — every day in the panic state fires NO ` +
        `SELL; the row's cutoff date is the code's PREVIOUS day in the ` +
        `state (itself at the first), stretch_days the traded rows since ` +
        `it and side_share the state-day density of that spacing (2 / ` +
        `rows since)`
      : `no qualifying stretch — every jump day the line resolves fires ` +
        `NO ${customDeclinedWord(p)}; the row's cutoff date is the code's ` +
        `PREVIOUS jump day (itself at the first jump), stretch_days the ` +
        `traded rows since it and side_share the jump-day density of that ` +
        `spacing (2 / rows since)`
    : p.kind === "ema6_slope_deacceleration" || p.kind === "ema6_slope_drop"
    ? `prev stretch ≥${p.slope_avg_stretch_days ?? 2}d of EMA` +
      `${p.ema_span ?? 6} slope on ONE side of its own trailing ` +
      `${p.slope_avg_window ?? 255}-row average (min ` +
      `${p.slope_avg_min_periods ?? 60}, shifted 1 — the day's own ` +
      `slope never enters its average; EMA${p.ema_span ?? 6} = the ` +
      `precomputed tech_stats EMA of close, vs its prior day): all ` +
      `ABOVE → the sell side, all BELOW → the buy side, ending the ` +
      `day BEFORE the trigger` +
      (p.skip_days != null && p.skip_days > 0
        ? ` (tolerating ${p.skip_days} skipped day inside it — a pause ` +
          `in the run; its cutoff / length count that day, side_share ` +
          `< 1)`
        : "") +
      `; the trigger is the day's gap > ` +
      `${p.gap_bar ?? 1.0}σ with the curve's curvature (the slope's ` +
      `own one-row change) turned AGAINST the stretch beyond ` +
      `${p.min_curv_pct ?? 0.002}% of close — SELL the climb's ` +
      `rollover (negative curvature), BUY the decline's ` +
      `deacceleration (positive curvature); an accelerating ` +
      `(curvature still with the stretch) or almost-unchanged ` +
      `(within-noise) day never fires; the 2026-12-12 trigger ` +
      `adjustments — the BUY fires only after a real recent decline ` +
      `(the 5-day EMA move ≤ −${p.buy_drop_min_pct ?? 2}%), the SELL ` +
      `skips the rollover of an extended rally (the 10-day EMA move ≥ ` +
      `${p.sell_ext_bar_pct ?? 4}%) unless the climb is a vertical ` +
      `spike (its stretch's mean slope ≥ ${p.spike_slope_z ?? 2}σ of ` +
      `the slope's own trailing sigma)` +
      deaccStudyWord(p) +
      `; every qualifying day fires`
    : p.kind === "ema6_slope_gap"
    ? `prev stretch ≥${p.slope_stretch_days ?? 5}d of consistent EMA` +
      `${p.ema_span ?? 6} slope (EMA${p.ema_span ?? 6} = the ` +
      `precomputed tech_stats EMA of close, recent days ` +
      `weighted heavier, vs its prior day — every daily ` +
      `slope the same sign: all >0 → the sell side, all <0 → the buy ` +
      `side), ending the day BEFORE the trigger` + gapTriggerDayWord(p)
    : `stretch ≥${p.stretch_min_days ?? 5}d ≥` +
      `${Math.round((p.stretch_majority ?? 0.6) * 100)}% ` +
      `down/up-gap days (a directional move >${p.gap_bar}σ on either gauge) ` +
      `incl. displacement (≥1 day >${p.displacement_bar ?? 1.25}σ or ≥` +
      `${p.displacement_alt_days ?? 2} days >` +
      `${p.displacement_alt_bar ?? 1.0}σ)` +
      ` (cap ${p.stretch_max_days ?? 60}d)` + gapTriggerDayWord(p);

/** The evidence digest word — informational (no gate): n · dir_ave ·
 *  hit, the newest measured fire's date. The no_jump rule's: its jump
 *  days, the near-extreme rate at the proof horizon (its premise) and
 *  the typical spacing of its extremes. A one-sided no-action rule's:
 *  its marked days and what the DECLINED action measured on them. */
export const customEvidenceWord = (p: CustomRuleParams): string => {
  const perf = p.performance;
  if (isNoJumpParams(p)) {
    if (!perf || perf.n === 0) return "no jump days yet";
    const spacing = perf.median_days_to_next == null
      ? "—"
      : `${Math.round(perf.median_days_to_next)}d`;
    return `${perf.n} jump days · next within ${p.near_days ?? "?"} rows ` +
    `${nearWord(noJumpLeg(p, p.near_days))} · spacing median ${spacing}` +
    (perf.through ? ` · through ${perf.through}` : "");
  }
  if (isOneSidedNoActionParams(p)) {
    if (!perf || perf.n === 0) return "no marked days yet";
    return `${perf.n} NO ${customDeclinedWord(p)} days · the declined ` +
      `${customDeclinedWord(p)} ${blendWord(perf.dir_ave_pct)} · hit ` +
      `${hitWord(perf.hit_rate)}` +
      (perf.through ? ` · through ${perf.through}` : "");
  }
  if (!perf || perf.n === 0) return "no fires yet";
  const dir = perf.dir_ave_pct == null ? "—" :
    `${perf.dir_ave_pct >= 0 ? "+" : ""}${perf.dir_ave_pct.toFixed(2)}%`;
  const hit = perf.hit_rate == null ? "—" :
    `${(perf.hit_rate * 100).toFixed(0)}%`;
  return `${perf.n} fires · dir_ave ${dir} · hit ${hit}` +
    (perf.through ? ` · through ${perf.through}` : "");
};

/** The one-sided no-action VALIDITY reading's sentence (the rule row's
 *  expansion): the no-action tier's own reading — the DECLINED action
 *  measured negative (a loss) on the security's marked days over ≥
 *  `min_fires` measured days. Informational only (the rule marks as
 *  defined). */
export const customNoActionValidWord = (p: CustomRuleParams): string => {
  const g = p.gate;
  const tooFew = (g?.n ?? 0) < (g?.min_fires ?? 0);
  return `the no-action tier's OWN reading (informational — never a ` +
    `suppressor): a ${customDeclinedWord(p)} on this code's ${p.kind} days ` +
    `measured ${blendWord(g?.dir_ave_pct)} (the sign-aligned forward blend) ` +
    `over ${g?.n ?? 0} measured days — the bar < ${g?.bar_pct ?? 0}% over ≥ ` +
    `${g?.min_fires ?? "?"} days · ${g?.passed ? "passed"
      : tooFew
      ? "not passed — too few marked days on this code for a reading (the " +
        "pooled record is in the study rows below)"
      : "not passed"}`;
};

/** What the DECLINED action measured on this security's marked days (a
 *  one-sided no-action rule row's expansion): a NEGATIVE figure = acting
 *  on that side LOST — what the rule advises against. */
export const customNoActionActingWord = (p: CustomRuleParams): string => {
  const perf = p.performance;
  return perf == null || perf.n === 0
    ? `what a ${customDeclinedWord(p)} on this code's ${p.kind} days ` +
      `measured (the tier's forward blend, sign-aligned): no measured day yet`
    : `what a ${customDeclinedWord(p)} on this code's ${perf.n} ` +
      `${p.kind} days measured (the tier's forward blend, sign-aligned): ` +
      `${blendWord(perf.dir_ave_pct)} — hit ${hitWord(perf.hit_rate)}` +
      ` — a negative figure = acting on that side LOST, the advice the ` +
      `rule gives`;
};

/** The one-sided lines' FACTOR words — what each recorded bar reads
 *  (the engine's factor names of `NoActionRule.factors`). */
const FACTOR_WORDS: Record<string, (v: number) => string> = {
  turnover_x: (v) => `turnover ≥ ${v}× the code's own normal`,
  turnover_x_under: (v) => `turnover < ${v}× the code's own normal`,
  turnover_window: (v) => `the normal = the prior ${v}-traded-row amount mean`,
  turnover_min_periods: (v) => `min ${v} readings (no reading = no fire)`,
  lone_share_max: (v) => `lone = under ${pct0(v)} of the ETFs jump the same way`,
  joined_share_min: (v) => `joined = at least ${pct0(v)} of the ETFs jump the same way`,
  min_universe: (v) => `over at least ${v} ETFs present`,
  prior_fall_pct: (v) => `large fall = the prior EMA6 move ≤ ${v}%`,
  prior_rise_pct: (v) => `large rise = the prior EMA6 move ≥ +${v}%`,
  prior_rise_under_pct: (v) => `no large rise = the prior EMA6 move < +${v}%`,
  prior_days: (v) => `the prior move reads ${v} traded rows (the day excluded)`,
  below_ema_pct: (v) => `close ≤ ${v}% vs its EMA6`,
};

/** The line's own bars — one [label, value] per recorded factor of a
 *  one-sided no-action rule row (empty on a row that records none). */
export const customNoActionFactorRows = (
  p: CustomRuleParams | null | undefined,
): Array<[string, string]> =>
  Object.entries(p?.factors ?? {}).map(([key, v]): [string, string] => [
    `the line · ${key}`,
    v == null ? "—" : (FACTOR_WORDS[key]?.(v) ?? String(v)),
  ]);

const bpWord = (bp: number | null | undefined): string =>
  bp == null ? "—" : `${bp >= 0 ? "+" : ""}${bp.toFixed(1)}bp`;

/** One measured cell of the no-action table as a word. */
const studyCellWord = (c: CustomNoActionStudyCell): string => {
  const neutral = c.rule === "no_jump";
  const side = neutral ? "a BUY's" : `the declined ${c.rule.endsWith("_buy") ? "buy" : "sell"}'s`;
  const halves = c.h1_bp == null || c.h2_bp == null
    ? ""
    : ` · ≤2022 ${bpWord(c.h1_bp)} / ≥2023 ${bpWord(c.h2_bp)}`;
  const legs = c.legs_lost == null ? "" : ` · lost on ${c.legs_lost} of 6 lenses`;
  return `${side} forward blend ${bpWord(c.dir_ave_bp)} row-mean · ` +
    `${bpWord(c.deq_bp)} date-equal over ${c.n.toLocaleString()} rows / ` +
    `${c.dates.toLocaleString()} dates · hit ${(c.hit_rate * 100).toFixed(1)}%` +
    halves + legs +
    (neutral ? " — no action advised against (the neutral remainder)" : "");
};

/** The STUDY behind the one-sided no-action rules — the measured
 *  record's expansion rows on every one-sided rule row: the window and
 *  the pre-registered resolution rule, this line's own cells in every
 *  scope it ships, the cells left under the neutral No Jump, and the
 *  honest negatives (readings that did NOT survive). */
export const customNoActionStudyRows = (
  p: CustomRuleParams | null | undefined,
): Array<[string, string]> => {
  const s = p?.study;
  if (!s) return [];
  return [
    [
      "study · window",
      `${s.window_start}..${s.window_end} over the three nightly scopes — ` +
        `the pre-registered resolution rule: ${s.resolution_rule}`,
    ],
    ...s.cells
      .filter((c) => c.rule === p?.kind || c.rule === "no_jump")
      .map((c): [string, string] => [
        `study · ${c.sec_type} · ${c.rule === p?.kind ? "this line" : "left neutral"}`,
        studyCellWord(c),
      ]),
    ["study · negatives", s.negatives.join(" · ")],
  ];
};

/** The no_jump VALIDITY reading's sentence (the rule row's expansion):
 *  the rule's own premise on the security — the next jump day came
 *  within `near_days` traded rows at least ×`lift_min` as often as on
 *  the other days, over ≥ `min_fires` measured jump days. Informational
 *  only (the rule fires as defined). */
export const customNoJumpValidWord = (p: CustomRuleParams): string => {
  const g = p.gate;
  return `the rule's OWN premise (informational — never a suppressor): ` +
    `the next jump day within ${g?.near_days ?? p.near_days ?? "?"} traded ` +
    `rows on ${nearWord(noJumpLeg(p, p.near_days))} of this code's ` +
    `${g?.n ?? 0} measured jump days, the bar ×${g?.lift_min ?? "?"} over ` +
    `≥ ${g?.min_fires ?? "?"} jump days · ` +
    `${g?.passed ? "passed" : "not passed"}`;
};

/** One direction's measured cost of acting — n · the declined action's
 *  sign-aligned forward blend · hit rate. */
const actingLeg = (d: CustomNoJumpDirection | undefined): string =>
  d == null || d.n === 0
    ? "no measured day"
    : `n=${d.n} ${signedPct(d.dir_ave_pct)} (hit ${pct0(d.hit_rate)})`;

/** What the DECLINED action measured on this security's jump days (the
 *  no_jump rule row's expansion): a NO BUY row reads a BUY's blend, a
 *  NO SELL row a SELL's — split by the jump's direction. A positive
 *  figure = acting on that side of the jump PAID (the rule's premise is
 *  the clustering of extremes, not a direction). */
export const customNoJumpActingWord = (
  p: CustomRuleParams,
  action: "buy" | "sell",
): string =>
  `what a ${action.toUpperCase()} on this code's jump days measured ` +
  `(the tier's forward blend, sign-aligned): up jump — ` +
  `${actingLeg(p.performance?.up)}; down jump — ` +
  `${actingLeg(p.performance?.down)}`;

/** The 2-YEAR AUDIT that set the bar — the measured record's expansion
 *  rows on every no_jump rule row: the window and the selection rule,
 *  the sweep over the candidate bars, the per-scope proof at the chosen
 *  bar, the near-extreme ladder, the lift in every calendar year and
 *  the measured cost of acting. One [label, value] per section. */
export const customNoJumpAuditRows = (
  a: CustomNoJumpAudit,
): Array<[string, string]> => [
  [
    "audit (2 years)",
    `${a.window_start}..${a.window_end} over the three nightly scopes ` +
    `(index all, etf all, stock important) — the bar is the SMALLEST ` +
    `whose jump days stay within ${pct0(a.rarity_max)} of the measurable ` +
    `days in every scope AND whose next jump day comes within ` +
    `${a.near_days} traded rows at least ${liftWord(a.lift_min)} as often ` +
    `as on the other days`,
  ],
  [
    "sweep · share",
    a.sweep.map((s) => `${s.bar}σ ${pct1(s.share)}`).join(" · ") +
      " — of the days beyond the bar (pooled)",
  ],
  [
    `sweep · next ${a.near_days} rows`,
    a.sweep
      .map((s) => `${s.bar}σ ${pct1(s.near)} vs ${pct1(s.base)}`)
      .join(" · ") + " — jump days vs the other days (pooled)",
  ],
  [
    "scopes at the bar",
    a.scopes
      .map((s) => `${s.sec_type} ${s.jump_days} jump days (${pct1(s.share)} ` +
        `of days), next within ${a.near_days} rows ${pct1(s.near)} vs ` +
        `${pct1(s.base)} (${liftWord(s.lift)})`)
      .join(" · "),
  ],
  [
    "next extreme within",
    a.horizons
      .map((h) => `${h.rows} row${h.rows === 1 ? "" : "s"}: ${pct1(h.near)} ` +
        `vs base ${pct1(h.base)}`)
      .join(" · ") + " — jump days vs the other days (pooled)",
  ],
  [
    "every year (lift)",
    // in the audit's scope order (a JSONB object's keys come back in
    // the server's own order — etf before index)
    a.scopes
      .map((s) => `${s.sec_type}: ${(a.per_year_lift[s.sec_type] ?? []).map(liftWord).join(" / ")}`)
      .join(" · ") + " — 2020 → 2026",
  ],
  [
    "acting (audit)",
    a.cost_of_acting
      .map((c) => `${c.sec_type} ${c.direction} jump n=${c.n} ` +
        `${signedPct(c.dir_ave_pct)} (hit ${pct0(c.hit_rate)})`)
      .join(" · ") +
      " — a BUY's forward blend on a jump day, by scope and direction",
  ],
];

/** The CONFIDENCE design sentence (the rules expansion's confidence
 *  row; MFE20 basis 2026-12-13, user-directed: a trigger's confidence
 *  should exceed 1.0%): every fire's confidence is the measured MFE20
 *  of its strength tier; the signed blend edge rides the tier's
 *  edge_bp as the measured record. */
export const customConfidenceWord = (): string =>
  `each fire's confidence = the MEASURED MFE20 (bp) of its strength ` +
  `tier — the tier's mean max favorable excursion within 20 traded ` +
  `rows (the best move in the signal's direction the trade offered) ` +
  `on this security type; every tier measures ≥ 192bp so every ` +
  `trigger reads above 1.0% by measurement (never a floor); each ` +
  `tier's signed forward-blend edge rides edge_bp as the measured ` +
  `record (negative = the tier measured against the action)`;

/** One ladder tier's word: its name, what places a fire in it, the
 *  MEASURED MFE20 (what its fires record) and the SIGNED blend edge
 *  (the measured record — whether acting on it paid). */
export const customTierWord = (t: CustomConfidenceTier): string => {
  const mfe = `${t.bp}bp (${(t.bp / 100).toFixed(2)}%)`;
  const edge = t.edge_bp < 0
    ? `${t.edge_bp}bp — measured against the action`
    : `${t.edge_bp > 0 ? "+" : ""}${t.edge_bp}bp`;
  return `${t.name} — ${t.condition}. MFE20 ${mfe} → records ` +
    `${t.confidence}bp · edge ${edge}`;
};

/** The chart-marker adapter: CustomSignal rows as the shared chart's
 *  TradingSignal marker shape. The marker layer reads date / action /
 *  signal_type / signal_sub_type / confidence_pct / is_rejection — the
 *  remaining fields are inert defaults (the tier has no regime
 *  machinery; the Custom history panel renders the real facts).
 *  confidence / confidence_pct ride the served values: the three gap /
 *  EMA6 rules' tier MFE20 (always positive — a plain triangle) and
 *  every NO-ACTION rule's fixed NEGATIVE marker (No Jump's NO BUY / NO
 *  SELL pair, a one-sided rule's one NO BUY or NO SELL row — the marker
 *  layer's own veto-cross reading on `confidence < 0`, so the chart
 *  needs no no-action branch).
 *  The breach-reading fields ride the served excess (negative on the
 *  gap rules' fires — they sit UNDER the bar; POSITIVE on the
 *  deacceleration rule's and every no-action rule's — they fire BEYOND
 *  it). */
export const asTradeSignals = (signals: CustomSignal[]): TradingSignal[] =>
  signals.map((s) => ({
    code: "",
    code_name: null,
    sec_type: "",
    signal_type: "custom",
    signal_sub_type: s.signal_sub_type,
    date: s.date,
    time: "15:00:00",
    action: s.action,
    signal_excess: s.signal_excess,
    signal_excess_pct: s.signal_excess_pct,
    signal: s.signal,
    signal_threshold: s.signal_reference,
    confidence: s.confidence,
    confidence_pct: s.confidence_pct,
    is_day_close_trigger: true,
    regime_state: "calm",
    is_typical: null,
    is_rejection: false,
    is_no_action: false,
    no_action_reason: null,
    count_20d: 0,
  }));
