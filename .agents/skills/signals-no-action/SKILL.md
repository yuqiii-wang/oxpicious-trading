---
name: signals-no-action
description: >
  The NO-ACTION / negative-confidence tier of analysis_signals in
  oxpicious-trading: the independent per-family INVALIDATION module
  (engines/no_action — when each signal family's fired triggers are
  NOISY or MISLEADING: the mov_rsi/bollinger band walks, the
  bollinger squeeze breakdown, the ma_cross whipsaw chop, the
  rebound PE dead zone, the macd chop, and the cross-family
  recent-days same-type FATIGUE filter), its sibling the REJECT
  tier (engines/reject — deeply negative measured cell means, the
  -2.0% bar + 20-traded-row system-birth probation), the
  analysis_signals.no_action_signals table, the reason-code
  vocabulary, and the CONSERVATISM contract (overlay-never-
  suppress, isolation A/B, calibration-gated rules, no-action
  << positive). Use for ANY work touching no-action signals,
  negative confidence, signal invalidation conditions, the fatigue
  filter, or questions like "when is this signal family
  rejection, study every signal on what scenarios it will get noisy
  — even when the user does not mention no-action explicitly
  (2026-11-27: the per-family NOISE study — the QUIET-MARKET rules,
  a compressed close range for buys / a volatility contraction for
  sells / the macd tiny-amplitude cross; the "frequent up-and-down
  fluctuation" hypothesis measured NOT noise). Architecture of the
  positive tier is the sibling skill signals-live-vs-history; the
  families' trigger semantics live in signals-biz-logic. The CUSTOM
  rules tier's no-action rules (analysis_signals.custom — no_jump and
  the five ONE-SIDED rules that resolve a jump day by its prior
  knowledge, 2026-12-13) are this skill's last section: use it for
  "no jump" / "no action" work on the Custom signals page too.
---

# The no-action tier — invalidation conditions, fatigue, and the negative-confidence contract

Two negative-confidence layers, both ADVICE AGAINST an action
("do NOT buy/sell here", NEVER the inverse action), both kept
OUTSIDE the positive-confidence computation:

- **REJECT** (`engines/reject.py`, 2026-11-16) — the CELL-level
  verdict: a cell whose best candidate measured a DEEPLY negative
  dir_ave (strictly below `REJECT_DIR_AVE_MAX` −2.0%; the band
  [−2.0%, the gate bar) stays SILENT) emits its rule row at
  `is_valid FALSE` + negative-confidence history rows, UNLESS the
  SIGNAL-CLUSTER PROBATION suppresses it (the cell's SYSTEM BIRTH —
  first-ever `history_signal_performance` snapshot, read through
  the `cell_birth_dates` view — falls within the past
  `REJECT_FIRST_APPEARANCE_DAYS` = 20 of the code's own traded
  rows). Lives inside the run_cells emission but as its own module;
  never feeds pooled facts or boost anchors; the live tier fires
  reject cells with the symmetric bp clamp. 2026-11-18: `is_valid`
  joined `pk_signal_rules` (superset-key migration from
  `temp_scripts/`) — the reject verdict row registers under its OWN
  identity, independent of the positive row's slot; `RULES_PK`
  (run.py) and the `audit_family_rows` cell keys (history rows
  reconstruct `is_valid` from the confidence sign) carry the flag.
- **NO-ACTION** (`engines/no_action/`, 2026-11-18) — the DAY-level
  overlay: per-family trigger-time INVALIDATION conditions plus the
  FATIGUE filter, computed INDEPENDENTLY per signal type after the
  positive run, written to its OWN table
  (`analysis_signals.no_action_signals`), never touching a positive
  row. This skill's main subject.

The deep study behind every condition:
`docs/no_action_invalidation_study_2026-11-18.md`; the module
architecture: `docs/no_action_module_design_2026-11-18.md`; the
rejection study: `docs/negative_confidence_reject_study_2026-11-16.md`;
the HURT study + the strict gate:
`docs/no_action_hurt_study_2026-11-19.md` (temp_scripts/
no_action_hurt_study.py — the full-universe harness, authoritative
for gate purposes since 2026-11-19).

## The standing rule that governs every invalidation condition

Measured repeatedly: **sharp falls revert; sharp rises continue.**
No BUY-side invalidation may fire on plunge depth or velocity —
big-drop days are the measured BUY edge everywhere tested (rf floor
>7% one-day drops +6.84% @98.2% hit; the 2025-04-07 / 2026-10-15
capitulations fire on exactly those days). Misleading-BUY conditions
are STRUCTURAL only (squeeze breakdowns, whipsaw chop, dead-zone
valuation, fatigue). Misleading-SELL conditions are the band walks /
continuation states ("tops continue", sell side pooled negative for
every window in the record).

## Per family — valid vs noisy/misleading (the one-by-one study)

Each row: VALID = where the measured edge lives. NOISY = the
conditions under which a fired trigger misleads. ENCODED = what the
shipped design already does (do NOT double-invalidate). RULE = the
no-action rule (reason_code).

| family | VALID when | NOISY/misleading when | already ENCODED | no-action rule |
|---|---|---|---|---|
| mov_rsi | bottom-tail BUY at capitulation corners (bottom/fall trend, hot/panic regime; rsi10_1pct +1.91% @72.2%) | SELL at top-tail mid-RISE with agreeing guard — the band walk, tops continue; BUY out of a COMPRESSED 60-row close range; SELL in a volatility contraction; SELL while the 20-row path is RANGE-BOUND (a low Kaufman efficiency ratio, ER20 < 0.09); a BUY that is the market's only RSI breach that day (+0.64% / 62% vs +2.08% / 73%) | sell gate 0, trend-aware absorb, rsi3-sell gone | `rsi_squeeze_buy` NO BUY (60-row close range < 6%) + `rsi_quiet_sell` NO SELL (rv20 ≤ 40% of its yearly mean) — SHIPPED 2026-11-27 (the noise study); `rsi_chop_sell` NO SELL (Kaufman ER20 < 0.09; marked −0.22% / 44% vs kept +1.44% / 74%, zero overlap with the quiet sell) — SHIPPED 2026-11-27 (2nd batch, bar tightened 2026-11-28); `rsi_lone_buy` NO BUY (<= 1 index firing that day) — SHIPPED 2026-11-27 (4th batch); `rsi_bandwalk_sell` RETIRED (vacuous). No PLUNGE rule ever |
| bollinger | −k pierce from normal/wide band at capitulation corners; +k as stationed-top exit; the market-wide washout pierces (fresh 60-row low: +6.78% / 96% — INVERTED as noise) | BUY out of a SQUEEZED band (compression→breakdown continues, −0.15% measured); SELL riding an expanding band with positive SMA slope (NOT noise — inverted, +4.71% / 95%); SELL in a volatility contraction | boll5 untriggerable, W=20 only, squeeze-reversal candidate measured out | `boll_squeeze_breakdown` NO BUY (a −k breach out of a squeezed band) — RETIRED 2026-11-28: the row-level separation (6–7/7 yrs) never passed the within-cell leg (CI [−8,+123]) and is FLAT once each trigger date counts once (−17bp [−68,+43], both sub types) — the compression → breakdown premise does not hold on these indices' fired pierces; `boll_quiet_sell` NO SELL (rv20 ≤ 40% of its yearly mean) — SHIPPED 2026-11-27, independently re-measured by the family agent at its own cut (−0.20% / 42% vs +0.96% / 65%, within +96 [+36,+179], date-equal +111 — holds per date); `boll_bandwalk_sell` NO SELL (top-tercile rising width + slope) — RETIRED 2026-11-19 (hurts: marked sells BETTER 7/7 yrs). A band breach that is the market's only one that day separates on both sides (buys −0.30% / 48% vs +1.74% / 69%, 7/7 yrs) but the family is at its 3% budget — an open decision |
| ma_cross | first close back above MA with real cross excess, uninterrupted run; gdepth deep gaps (buy only); retest sell as exit timing; the 9:1 DECLINE-day exit in a bear market (below the MA252: +0.68% / 78%) | BUY when recent history is below↔above flips — the whipsaw range wearing a new run (NOT noise — the marked buys measured BETTER); a RETEST sell in a volatility contraction (the per-index sub type only); a ma252_gap deep-gap BUY on THIN TURNOVER (day amount < 70% of its 252d turnover MA — no participants behind the gap; ma120_gap does NOT separate); the 9:1 decline-day exit AFTER a washout — the market's prior-20-session return ≤ −3%, a market day ≤ −2%, or market vol expansion (the selling climax: the exit at that close is the worst short-term price, the next day rises 79–81%; each state costs 6–18% of the family's sells — a market-context mark, decision 16/19); a hairline trigger close ≤ 0.4% above the MA60 (the inconclusive cross: +51bp/date, 7/7 yrs — NOT shipped, decision 17) | `is_typical` split (NULL on every fired row), EMA out, no gdepth top side | `ma_quiet_sell` NO SELL (rv20 ≤ 42.5% of its yearly mean; RE-SCOPED 2026-11-28 to `ma20_retest` — 88 marks, −0.37% / 52% vs kept +0.53% / 58%, within-cell +111 [+26,+245], date-level +88bp [+12,+183]; its former 181 marks on the market-level `ma_9to1_dn` exit were FLAT once each date counted once: −4bp, 1/7 yrs, the row-level −1.19% was 118 rows of 2025) — SHIPPED 2026-11-27; `ma_thin_turnover_buy` NO BUY (ma252_gap, amt_ratio < 0.70: marked +0.06% / 51% vs kept +1.84% / 67%, 4/6 yrs) — SHIPPED 2026-11-28 (the turnover seam); `ma_whipsaw` NO BUY (≥3 MA flips in trailing 20 traded rows) — RETIRED 2026-11-19 (inverted); `ma_orderly_bounce_buy` NO BUY (a reclaim cross that is the first bounce of an orderly decline — ER20 ≥ 0.175 with a net DOWN 20-row move) — IMPLEMENTED, NOT ACTIVE: row-weighted +0.82% / 61% vs +2.49% / 70% but only +16bp at the DATE level (the marked days cluster — the row-weighted gap is kept rows piling into a few market-wide rally days) |
| options_wall (REMOVED 2026-12-09) | deep zone-edge breach with VRP passing (pooled t=3.07) | VRP-declined falling knife; wall staleness after expiry roll (UNMEASURED) | the `_rej` wait twin IS the no-action record; strike/center/nearest-expiry gone | none v1 — staleness is a recorded calibration candidate |
| options_vix (REMOVED 2026-12-09) | the corr×spike INTERACTION; panic peak at a re-armed vol ATH; ATR break from a low base | single-axis traps; euphoria tops that continue; price-stop exits | interaction by construction; measured-out cells emit nothing; exits on corr normalization | none v1 — gap-day atr_break is a recorded candidate |
| momentum | log-return bottom tails (bottom-trend +2.01%); top-tail sells as strongest exit timing (+2.94%) — the MARKET-WIDE washoffs (41+ indices breaching a day: +3.56% / 86%) | cross-axis redundancy (momshort≈mom5); dip-in-uptrend conditioning adds nothing; BUY out of a COMPRESSED 20-row close range; a breach that is the market's ONLY one that day (buys +0.51% / 62% vs +2.67% / 79%; sells +0.46% / 64% vs +1.91% / 78%) | log transform, plain K=5 absorb | `mom_squeeze_buy` NO BUY (20-row close range < 4%) — SHIPPED 2026-11-27; `mom_lone_buy` NO BUY + `mom_lone_sell` NO SELL (<= 1 index firing that day) — SHIPPED 2026-11-27 (4th batch); a breach-size rule does NOT separate (excess over the bar: flat) |
| rf_break | 3-day-confirmed, trend-matched breaks; floor legs own the reversion (floor-bias 1.24–1.35×) | one-day gap spends the roof move; ANY roof sell (refuted t −0.8..−6.0); unconfirmed crosses; a break out of a COMPRESSED 20-row close range (false breakout — FLOOR side only; on the roof side compression is healthy); a FLOOR-side break in a volatility contraction. NEVER a rule on the roof side: the same contraction is the family's BEST cohort (+5.6% / 93%) | gap guard (roof-only 7%), persistence+trend gate, ALL-BUY, ×0.78 roof scale | `rf_squeeze_break` NO BUY (20-row close range < 5.5%, FLOOR sub types only — floor +0.04% / 56% vs kept +3.12% / 76%, 7/7 yrs; the roof-side marks were healthy, +1.33% / 73%) — SHIPPED 2026-11-27, re-scoped the same day; `rf_floor_quiet_buy` NO BUY (floor-side break with rv20 ≤ 62% of its yearly mean: +0.34% / 49% vs +3.10% / 76%, 7/7 yrs; the within-cell CI touches 0 — the bar is budget-bound) — SHIPPED 2026-11-27 (3rd batch). A floor/roof break that is the market's only one that day also separates (+0.69% / 56% vs +2.74% / 73%, 7/7 — the ROOF side too) but the family is at its 3% budget; the REFERENCE for encoded invalidation — never re-suppress what the mask excludes |
| rebound | capit trough-break (fwd20 +3.42%); fail-sell at the R cliff; reclaim BUY (+4.32%/+7.91%) | capit at MIDDLE PE (±1% around the code's own median — the barbell dead zone: NOT noise on the fired population); a capit / reclaim out of a COMPRESSED 20-row close range | R boundary exact by construction; the pe variant axis was UNLINKED 2026-11-01 (measurement stands, rows gone) | `rebound_squeeze_buy` NO BUY (20-row close range < 3%; the marked cohort measures NEGATIVE) — SHIPPED 2026-11-27; `rebound_volcontr_buy` NO BUY (CAPITULATION sub types only: rv20 more than 40% below its own 60-row level — a capitulation in a volatility lull; −1.06% / 29% vs +1.17% / 61%, 5/7 yrs; the same lull on RECLAIM buys is fine, +0.53% / 70%) — SHIPPED 2026-11-27 (2nd batch); `rebound_pe_deadzone` NO BUY (own PE percentile in [0.4, 0.6)) — RETIRED 2026-11-19 |
| macd | fall-trend cross-up buys (+6.07% @77.8%); rise continuation; top/unknown cross-down exit | a tiny-AMPLITUDE cross (the lines barely separated); cross-down in a volatility contraction. NOT noise: rapid cross alternation — more flips = BETTER crosses at every cut | K=5 absorb; trend split; |hist| sigma depth | `macd_tiny_cross` NO BUY (\|histogram\| < 0.002% of price) + `macd_quiet_sell` NO SELL (rv20 ≤ 47.5% of its yearly mean) — SHIPPED 2026-11-27; `macd_chop` NO BUY/NO SELL (≥2 cross episodes in 10 rows AND \|hist\| below own trailing p25) — RETIRED 2026-11-19 (inverted). A cross-up that is the market's only one that day separates (−0.00% / 48% vs +0.94% / 58%) but the buys are at their 3% budget — an open decision; `macd_panic_sell` NO SELL (rv20/rv60 − 1 ≥ 0.40 AND a 60-row decline — the Daniel-Moskowitz panic window: MACD lags an exhausted decline, the blend harvests the rebound; −1.31% / 30% vs +0.56% / 60%, 7/7 yrs, 0 overlap with the quiet sell) — SHIPPED 2026-11-28 (6th batch); bearish divergence REFUTED, late crosses INVERTED (+1.88%/74.4%) |
| crowdedness | the tech_washout capitulation catch (+1.95%); drain / drain-floor buys as the crowd flushes; the MARKET-WIDE blow-offs (31+ indices selling a day: +2.02% / 78%) | a crowd trigger on an index in a COMPRESSED 20-row close range (the pool reading says nothing about a still index); a pile-in / euphoria SELL that at most 3 indices fire that day (−0.50% / 48% vs +1.26% / 69%); a tech-washout BUY that at most 5 indices fire that day — ONE pool's idiosyncratic hot-set collapse, not a market washout (−0.40% / 44.4% vs +1.99% / 71.0%; the profile is monotone in the fire count); a tech-EUPHORIA sell in a volatility CONTRACTION (a drift, not a blow-off: −0.01% / 52% vs +1.18% / 68%; the pile-in sells do NOT separate in the same contraction); the literature's "topping" evidence is INVERTED (a long run-up, a wide gap, the 252-row high, hot-set RSI ≥ 70 mark the BEST sells); calm regime | K=0 strict episodes, the loose gate, the direction gates | `crowd_squeeze_buy` NO BUY (20-row close range < 2.5%; 7/7 yrs, holds date-equal) — SHIPPED 2026-11-27; `crowd_lone_sell` NO SELL (<= 3 indices firing that day) — SHIPPED 2026-11-27 (4th batch); `crowd_lone_washout_buy` NO BUY (crowd_tech_washout, <= 5 indices firing that day; 0.4% own share, 2.68% union with the squeeze rule) — SHIPPED 2026-11-28 (7th batch, the tech_washout rule-type study); `crowd_quiet_sell` NO SELL (crowd_tech_euphoria only, rv20 / yearly mean − 1 < −0.35: −0.01% / 52% vs +1.18% / 68%, within-cell +127 [+46,+200], DATE gap +101 [+48,+148], 5/7 yrs, hold-out both halves) — SHIPPED 2026-11-28 (batch 11, the tech_euphoria rule-type study). A vol lull on the buys is genuine in the pooled rows but not date-robust, and together with the squeeze would exceed the 3% family budget — NOT shipped |
| hedge_pairs | the trio wash BUY; real: market vol expansion, deep market declines, heavy turnover, Wilder-absolute RSI depth (rsi_mean < 24.4: +2.71% / 78%) | the blow-off mirror (measured thinner twice, discarded); a trio wash on a LOW-BREADTH day (≤ 100 pairs in the tail state: −0.86% / 34.5% vs +0.76% / 56%; date-level +185bp [+94,+272], 5/5 yrs — the lone-trigger state, date-confirmed 2026-11-28); a narrow pair range (range60 ≤ 6%: within +116, date +84) — both portfolio-scope, decision 7; the spread entry's fired edge is HALF manufactured (placebo median +0.49% vs real +1.02%) and its published failure modes are inverted | mirror check-discarded every run | out of scope v1 (portfolio tier) |

## The per-family NOISE study (2026-11-27) — the QUIET-MARKET rules

User-directed: "study in signal negative confidence as rejection,
study every signal on what scenarios it will get noisy, must raise
sub agent to study signal type one by one, e.g., macd will get
invalidated if curve moves ups and down too freq". One sub-agent per
family, all on ONE measurement harness (`temp_scripts/noise_study/
_harness.py`; the study doc `docs/no_action_noise_study_2026-11-27.md`;
the per-family scripts, JSON results and findings under
`temp_scripts/noise_study/`). Read-only, plain host pandas (the
harness imports pandas first on purpose — the studies never touch
the GPU).

WHAT THE HARNESS ADDS over the 2026-11-18/19 studies (which measured
ONE condition per family at ONE bar on row-weighted means):

- a SWEEP per scenario (the gradient — a real noise axis is MONOTONE
  in its cut; a single-bar contrast is not evidence);
- a WITHIN-CELL contrast: each marked day against the UNMARKED days
  of its own (code, sub type, action, day trend, day regime) cell —
  the pooled delta can separate merely by selecting weaker CELLS (the
  gate's own territory); the within-cell delta asks whether the
  condition separates INSIDE an otherwise valid signal;
- month-block bootstrap CIs (year-month blocks resampled — the
  cross-sectional AND the ~20d serial dependence; index signals fire
  on hundreds of codes the same day, rows are not independent) and
  DATE-EQUAL means (each trigger date weighted once — mandatory
  reading for the market-level / pool-level families);
- the early (≤2023) / late (≥2024) halves and per-year separation;
- a SCALE test — CORRECTED 2026-11-27 (2nd batch): the original form
  (the blend divided by the trigger day's own realized vol) is BIASED
  when the condition itself selects volatility — the denominator is
  what the condition selects on, and a contraction is followed by
  expansion — and it read "scale only" for genuine noise. Use the
  scale-INVARIANT cohort stats instead (`_scale_diag2.py`): for genuine
  noise the hit rate, the MEDIAN and the cohort's own mean/std all fall
  with the mean; a pure scale effect (the return multiplier shrinks)
  leaves them unchanged;
- a DATE-LEVEL lens (`_date_level.py` — a leg of the gate for every NEW
  candidate since the 2nd batch): marked days CLUSTER (a market-wide
  state stamps many codes the same day), so weight each date once (a
  date's value = the mean of its rows) and require a MATERIAL gap to
  the kept dates. The shipped rules show 43–123bp there; the withdrawn
  `ma_orderly_bounce_buy` showed +16bp against a +167bp row-weighted gap;
- `marked_fails_gate`: the marked cohort's own mean below the side's
  gate bar (it would not qualify as a signal on its own evidence);
- the automatic verdict (`CANDIDATE` only when mean AND hit separate,
  ≥ 2/3 years, CI excludes 0, share ≤ 3%).

THE HEADLINE FINDINGS (full index universe, 523 codes):

1. **"Moves up and down too frequently" is NOT a noise axis.** Return
   sign reversals in the trailing 20 / 60 rows (the literal
   hypothesis): flat in 15 of 17 family × action cells, separating in
   one (rf_break buys — and fragile: flat under date-equal weighting),
   inverting in none. For macd every pure-frequency cut marked the
   BETTER signals (≥ 4 flips in 10 rows: buys +2.72% vs kept +0.90%,
   sells +1.18% vs +0.54%); the registered flip-based rules
   (`macd_chop`, `ma_whipsaw`) were retired on exactly this.
2. **The noise state is a QUIET market.** Narrow 60-row range (buys):
   separates in 8 of 9 families; volatility contraction (sells): 5
   of 8; thin turnover: 4 of 9 buy families; low Kaufman efficiency:
   5 of 9. Volatility EXPANSION is the opposite — it marks the BEST
   signals (inverts in 7 of 9 buy families: the standing asymmetry).
3. **Scale vs noise — re-read with the fair lens** (the first reading
   used the biased vol-normalized delta): compression is genuine BUY
   noise in mov_rsi, bollinger, rf_break (FLOOR side), rebound,
   crowdedness and momentum. On the BUY side a volatility contraction
   / lull is genuine in rf_break (floor) and crowdedness (the latter
   blocked by the family budget), thin in rebound capitulation, and
   NOT noise in mov_rsi / bollinger / macd / momentum / the per-index
   ma_cross rules (hit unchanged — still fine signals); vol
   contraction is genuine SELL noise in mov_rsi / bollinger / macd /
   ma_cross. A lull on ma_cross's two MARKET-LEVEL sub types
   (breadth thrust / 9:1 up) is 27 dates — pseudo-replicated rows.
6. **For macd the noise is AMPLITUDE, not frequency**: a cross-up
   whose |histogram| is a rounding-scale share of price (bottom 2%:
   < 0.002%) measures +0.01% vs +0.94% kept — the only macd BUY axis
   that separates; the sell side separates on volatility contraction
   only.
5. **A trigger the market did not join is the SECOND generic
   mechanism** (2026-11-27, 4th batch): the count of DISTINCT indices
   firing that action that day (read off the run's own fired rows).
   "<= 1 index" marks a weak cohort in nearly every family — momentum
   buys +0.51% / 62% vs +2.67% / 79%, momentum sells +0.46% / 64% vs
   +1.91% / 78%, mov_rsi buys +0.64% / 62% vs +2.08% / 73%, bollinger
   buys −0.30% / 48% vs +1.74% / 69%, rf_break buys +0.69% / 56% vs
   +2.74% / 73% (7/7 yrs, the ROOF side too), macd buys −0.00% / 48%
   vs +0.94% / 58% — 6–7 of 7 years, halves agreeing, MONOTONE in the
   count (momentum buys: 41+ indices +3.56% / 86%). The cleanest axis
   of the study: a marked day has at most the bar's firing indices,
   so it cannot be a clustering artefact. Shipped where the family
   budget allowed (`mom_lone_buy`, `mom_lone_sell`, `rsi_lone_buy`,
   `crowd_lone_sell` <= 3, `crowd_lone_washout_buy` <= 5 on the tech-washout
   sub type); in bollinger / macd / rf_break the family
   is at its 3% cap (an open decision). The per-index ma_cross reclaim
   crosses do NOT separate on it.
6. **Confidence calibration is in-sample by construction** — the
   recorded confidence (the cell's own measured mean × depth ×
   starvation scale) is monotone in the outcome in every family (buy
   decile 1 → 10: mov_rsi 0.3 → 6.7%, macd 0.3 → 2.7%, …), but the
   cell's mean is computed over the same episodes: a consistency
   check, not a discovery. The bottom-2% confidence cohort measures ≈0
   and fails the gate in crowdedness / macd / rebound buys.

## THE ONE-VIEW — what works, what doesn't, in which scenarios

For every fired signal, three readings, all measured (2026-11-27/28
noise study, full index universe; details + numbers in
`docs/no_action_noise_study_2026-11-27.md`):

**WHAT WORKS (the edge — never mark these):** the per-family VALID
column of the table above. The common threads: market-wide moves
(a trigger 41+ indices fire the same day is the family's BEST cohort
everywhere measured — momentum +3.56% / 86%, mov_rsi washouts +5.15% /
96%, rebound crash-day +5.54% / 93%); capitulation DEPTH and tail
saturation (deep breaches, tails visited repeatedly — INVERTED as
noise, i.e. they mark the best signals); vol EXPANSION; hot/panic
regimes in a FALL trend for buys.

**WHAT DOESN'T (mark NO BUY / NO SELL — the shipped rules):** the
rules table above. Two generic mechanisms behind all of them:
1. the QUIET market — a trigger out of a compressed close range
   (buys), in a volatility contraction (sells, and rf's floor-side
   buys), in a volatility lull (rebound capitulation), on a
   range-bound path (mov_rsi sells), at a rounding-scale amplitude
   (macd crosses), on thin turnover (ma252_gap) — AND its MIRROR,
   the PANIC window (macd_panic_sell: a declining market in vol
   EXPANSION is the worst exit-timing spot; crashes cluster there
   and the following move is the rebound);
2. NO MARKET PARTICIPATION — a trigger that is the market's only one
   that day (momentum / mov_rsi buys, momentum sells, crowd sells
   ≤ 3 indices, a tech-washout buy ≤ 5 indices): an idiosyncratic move
   wearing the family's costume. The bar is a per-family constant
   (`NO_ACTION_LONE_MAX_CODES`, `NO_ACTION_WASHOUT_LONE_CODES`) picked
   under the 3% family budget; the rule is silent on a narrow run scope
   (< `NO_ACTION_LONE_MIN_UNIVERSE` codes fired — no evidence, no claim).

**MEASURED NOT-NOISE (flat or INVERTED — never re-propose):**
- direction-change COUNTS of any kind (RSI / MA / MACD flips in 10–60
  rows) — more flips = BETTER signals at every cut in every family;
- BUY-side plunge rules of any form (drop depth, crash-day, plunge
  velocity, "buy after a fall") — the standing asymmetry: sharp falls
  revert (rebound crash-day +5.54% / 93%, mov_rsi deep breaches +4.45% /
  91%, macd buys after a 60-row fall +2.21%);
- SELL-side "exhaustion" depth / persistence (mov_rsi top-tail ≥ 4
  days in 60: marked BETTER 1/6 years; hairline top breaches BETTER);
- the 60-row efficiency (ER60-low) on sells in bollinger / ma_cross /
  macd — only mov_rsi's ER20 survived (rsi_chop_sell);
- macd cross-down on a big move day (regime-dependent, 4/7 years);
- a tiny breach alone (momentum excess below the bar — flat);
- vol contraction / lull on the buys in mov_rsi / bollinger / macd /
  momentum (hit unchanged — still fine signals) and on ma_cross's
  per-index rules;
- RSI–price divergence (classic) — no information either side;
- the "stale adaptive bar" hypothesis (old reference bars mark BETTER);
- re-entry passes, hairline breach excess, one-window-alone (marked
  better or over budget);
- confidence-decile marks (the pooled delta inverts WITHIN the cell —
  the confidence is in-sample by construction);
an orderly RISE into an MA reclaim (the mirror of the withdrawn
  orderly-bounce rule);
- the literature's MA-reclaim "confirmations" (ma_reclaim_cross, 473
  contrasts): the reclaimed MA's slope (72% of the fired reclaims are
  of a FALLING MA), a weak-trend ADX, the −DI cross not done, volume
  confirmation, a "late" jump through the MA, the flat-MA sideways
  market, the participation count — all flat at the date level
  (cluster effects); a Faber-style 200-day regime filter and a bear
  MA stack are INVERTED (the best reclaims); the time-delay /
  "two closes" filter is not a trigger-time observable. The one
  date-level survivor — the ma60_cross TRIGGER-CLOSE band (close ≤
  0.4% above the MA60: +51bp/date, 7/7 yrs) — is NOT shipped: hit leg
  −3.01pp on the 3pp bar, the marked cohort still +1.99% / 69%, 37%
  of the sub type (study decision 17);
- FROM THE RULE-TYPE FLEET (inverted or unmeasurable — never re-propose
  as marks): hedge_pairs' published failure modes (a wide spread gap, a
  steep MA60 slope = "divergence risk", a falling knife, a slow
  half-life, crowded days, heavy volume) mark the BEST entries / exits,
  and the family's fired edge is a winner-policy selection (on placebo
  data the same in-sample pick yields a median +0.206% against the real
  +0.213%); options_vix's high-vol-base spike is the better half (9
  fired rows), every depth / velocity mark selects the best rows, and
  "wait for the vol to turn down" COSTS 2.53pp (the lanes are 9–11
  fired rows each — too thin to mark); options_wall's call breach (13
  fired rows): a VRP gate would have refused seven sells that all paid,
  blow-off days and the 252-row high inverted; vol_crush's fired edge is
  a selection artifact (its gate walks forward at −0.735%), a lone
  crush / thin turnover / a long calm age / the calmest vol decile
  inverted; mom5's low volume on the move is flat and a one-day crash,
  deep tails and prior-quarter losers are inverted — its one new axis
  is the MARKET's volatility state (a market-context mark); the 9:1
  decline exit's failure states are whole-DATE market states (late
  capitulation, the big day, market vol expansion) that cost 6–18% of
  the family's sells;
- warm-up rows (< 60 rows of history) and jump-day crosses (macd:
  marked BETTER — crisis selection).

THE PRODUCTION FORM (the bar a rule class can evaluate at trigger
time): the rules tier's prepared frame carries `price` (the close)
and NO high/low, so compression is read off the CLOSE range —
`(max price − min price) / price` over W rows below a CONSTANT per
family. The per-code trailing-quantile ("adaptive") form was measured
too and marks a DIFFERENT population — it does not reproduce
mov_rsi's separation (−26bp vs +169bp for the constant).

| rule | action | bar | marked vs kept | within-cell | share |
|---|---|---|---|---|---|
| `rf_squeeze_break` | NO BUY (FLOOR sub types) | 20-row close range < 5.5% | +0.04% / 56% vs +3.12% / 76% | +202bp [+152,+241], 7/7 yrs | 1.5% |
| `rf_floor_quiet_buy` | NO BUY (FLOOR sub types) | rv20 / yearly mean − 1 < −0.38 | +0.34% / 49% vs +3.10% / 76% | +94bp [−2,+200] (touches 0 — budget-bound), 7/7 yrs | 1.2% |
| `rsi_squeeze_buy` | NO BUY | 60-row close range < 6% | +0.43% vs +2.09% | +89bp [+23,+129], 6/6 yrs | 1.3% |
| `rsi_chop_sell` | NO SELL | Kaufman ER20 < 0.09 (moved 0.10 → 0.09 on the per-action share check: sells were 3.09% of the family's fired sells) | −0.22% / 44% vs +1.44% / 74% | +179bp [+74,+305], 5/6 yrs | 1.6% |
| `mom_squeeze_buy` | NO BUY | 20-row close range < 4% | +0.85% vs +2.68% | +98bp [+32,+167], 6/6 yrs | 1.4% |
| `rebound_squeeze_buy` | NO BUY | 20-row close range < 3% | −0.01% vs +1.31% | +73bp [+0,+136], 6/6 yrs | 1.7% |
| `rebound_volcontr_buy` | NO BUY (capitulation sub types) | rv20 / rv60 − 1 < −0.40 | −1.06% / 29% vs +1.17% / 61% | +201bp [+49,+279], 5/7 yrs | 1.3% |
| `crowd_squeeze_buy` | NO BUY | 20-row close range < 2.5% | +0.41% vs +1.40% | +44bp [+18,+81], 7/7 yrs | 2.3% |
| `rsi_quiet_sell` | NO SELL | rv20 / yearly mean − 1 < −0.60 | +0.18% vs +1.42% | +102bp [+28,+188] | 1.3% |
| `boll_quiet_sell` | NO SELL | … < −0.60 | −0.22% vs +0.95% | +93bp [+40,+194] | 1.1% |
| `ma_quiet_sell` | NO SELL (ma20_retest) | rv20 / yearly mean − 1 < −0.575 — RE-SCOPED 2026-11-28 to the retest sub type (was all sells: the 9:1-down scope was flat at date level) | −0.37% / 52% vs +0.53% / 58% | +111bp [+26,+245], pooled [+17,+197], 6/7 yrs, date-level +88 [+12,+183] | 0.2% |
| `macd_quiet_sell` | NO SELL | … < −0.525 | −0.75% vs +0.57% | +143bp [+26,+266], 4/6 yrs (164 of 270 marks in 2025) | 1.9% |
| `macd_tiny_cross` | NO BUY | \|histogram\| / price < 2e-5 | +0.11% vs +0.94% | +74bp [+13,+140], 5/7 yrs | 2.3% |
| `mom_lone_buy` | NO BUY | the market's ONLY momentum breach that day (<= 1 index) | +0.51% / 62% vs +2.67% / 79% | +216bp [+135,+282], 6/6 yrs, date-equal +0.49 / +1.02 | 0.9% |
| `mom_lone_sell` | NO SELL | <= 1 index | +0.46% / 64% vs +1.91% / 78% | +169bp [+93,+251], 6/6 yrs | 1.8% |
| `rsi_lone_buy` | NO BUY | <= 1 index | +0.64% / 62% vs +2.08% / 73% | +99bp [+33,+165], 6/6 yrs | 0.9% |
| `crowd_lone_sell` | NO SELL | <= 3 indices | −0.50% / 48% vs +1.26% / 69% | +178bp [+96,+262], 6/7 yrs | 1.7% |
| `ma_thin_turnover_buy` | NO BUY (ma252_gap) | amt_ratio (day amount / its 252d turnover MA) < 0.70 | +0.06% / 51% vs +1.84% / 67% | +162bp [+94,+225], 4/6 yrs | 1.6% (cache population) |
| `macd_panic_sell` | NO SELL | rv20/rv60 − 1 ≥ 0.40 AND the 60-row move ≤ 0 (the Daniel-Moskowitz panic window — vol EXPANSION, the mirror of the quiet rules) | −1.31% / 30% vs +0.56% / 60% | +222bp [+37,+393], 7/7 yrs | 1.0% |
| `crowd_lone_washout_buy` | NO BUY (crowd_tech_washout) | <= 5 indices fire the washout that day (one pool's idiosyncratic hot-set collapse; the profile is monotone in the fire count 0.38 → 4.93) | −0.40% / 44.4% vs +1.99% / 71.0% | +195bp [+98,+286], pooled [+95,+363], date-equal +118 [+28,+214], 6/7 yrs | 0.4% (union with `crowd_squeeze_buy` 2.68%) |
| `crowd_quiet_sell` | NO SELL (crowd_tech_euphoria) | rv20 / yearly mean − 1 < −0.35 (a tech-euphoria sell born of a drift, not a blow-off; the PILE-IN sells do not separate in the same contraction — never marked) | −0.01% / 52% vs +1.18% / 68% | +127bp [+46,+200], pooled [+41,+192], 5/7 yrs, DATE gap +101 [+48,+148], hold-out early +108 [+40,+197] / late +190 [+34,+286] | 1.3% (union with `crowd_lone_sell` 2.87% of the sells) |

Twenty active rules (the retired `boll_squeeze_breakdown` — date-level
flat, −17bp [−68,+43] on both its sub types — left the set on
2026-11-28; its class and label 2 stay for the vocabulary) — one is
**DORMANT** (`ma_thin_turnover_buy`:
the
ma_cross deep-gap sub types (ma120_gap / ma252_gap) stopped passing the
family's own gate at the 2026-11-27 rebuild (0 fired rows, 0 rules rows
in the DB; the study cache held 12,698) — it will emit only when those
cells pass again. The shared builders + the generic rule classes
live in `engines/no_action/quiet_market.py` (`attach_close_range`,
`attach_vol_contraction`, `attach_vol_lull`, `attach_efficiency`;
`QuietRangeBuy`, `QuietVolSell`, `QuietVolBuy`, `VolLullBuy`,
`QuietChopSell`) and `engines/no_action/participation.py` (`LoneTrigger`
— reads the driver's context, adds nothing to the frame); the
concrete classes in the family modules (`rsi_rules`, `boll_rules`,
`ma_rules`, `macd_rules`, `rebound_rules`, `rf_rules`,
`momentum_rules`, `crowd_rules`). The vol bar is PER FAMILY — one
constant left macd with too few marks to separate. Bars:
`NO_ACTION_QUIET_RANGE_WINDOW` / `NO_ACTION_QUIET_RANGE_PCT` /
`NO_ACTION_QUIET_VOL_RATIO` / `NO_ACTION_QUIET_CHOP_*` /
`NO_ACTION_VOL_LULL_RATIO` / `NO_ACTION_LONE_MAX_CODES` /
`NO_ACTION_LONE_MIN_UNIVERSE` / `NO_ACTION_WASHOUT_LONE_CODES` /
`NO_ACTION_THIN_TURNOVER_RATIO` / `NO_ACTION_PANIC_VOL_RATIO` /
`NO_ACTION_PANIC_MOVE_WINDOW` /
`NO_ACTION_MACD_TINY_HIST_REL`; labels 7–18 and 20–28 in the three
mirrors (19 = the inactive `ma_orderly_bounce_buy`). SCOPE IS PART OF THE MEASUREMENT: a rule is
scoped to the sub types where the harm is — the all-buys rebound lull
would have marked healthy RECLAIM buys (+0.53% / 70%), the rf rules on
the roof side mark healthy breakouts, the withdrawn MA rule's harm sat
on market-level sub types. Measure BY SUB TYPE GROUP before choosing
`SUB_TYPES`.

CAVEATS THAT STAND: (1) IN-SAMPLE — every bar is the widest cut under
the 3% budget whose within-cell CI excludes 0, selected from hundreds
of swept cells (2020–2026); the run-time audit digest is the forward
check. (2) Consumer lift is small by construction (share × delta ≈
+2–4bp per taken trade) — the value of a mark is the LABEL on a cohort
that would not qualify on its own evidence, not a performance boost.
(3) The studies measured the fired population AS OF the 2026-11-26
data horizon (`temp_scripts/noise_study/_cache/`).
(4) `attach_vol_contraction` MUST divide by the SHIFTED baseline —
the 2026-11-27 pre-flight caught an unshifted read (the day leaking
into its own bar; 1–7 threshold rows off per family); the pre-flight
(`temp_scripts/noise_study/_preflight_rules.py`) runs the production
driver on the study cache and requires an exact mark-count match —
re-run it after touching any rule class.
(5) A family report's CANDIDATE list is an IN-SAMPLE selection from
hundreds of sweeps (232 across the seven landed reports; 101 passed
the strict gate — all but a handful were already-shipped rules at
other cuts, cohorts that are still strong signals, or conditions the
rules frame cannot compute). Run `_strict_triage.py` over the saved
JSON, then re-measure each survivor in the PRODUCTION form, per
SUB-TYPE GROUP, with the fair scale lens AND the date-level lens.
Mind the harness's `range20` / `range60`: they are the HIGH-LOW range;
the shipped rules read the CLOSE range — rebuild it from `close`.
(6) The run-time audit digest (`_audit_digest`) is EXACT since the
2nd batch: it keys marks by the fired ROW's identity and compares them
with the unmarked rows inside the rule's declared scope (its action,
its sub types). Before, it keyed by (code, day) and pooled both
actions into the kept cohort, so same-day signals of other sub types
counted as marked.
(7) The 3% budget is per FAMILY — all its rules' marks together:
check the UNION with the rules already shipped before adding one
(`_overlap_budget.py`). crowdedness's lull is genuine noise but
cannot fit beside `crowd_squeeze_buy` (3.8–4.4% together).
(8) Budget arithmetic must use PRODUCTION counts: the pipeline's
frame marks ~7% more rows than the study cache in rf_break — a bar
that measured 2.83% on the cache came out 3.05% (OVER BUDGET) in the
rebuild. Leave real margin (the first run's `[no-action] <family>
… marks / … positive fired days (x%, budget 3%)` line is the
authority), and read it after every rebuild.
(9) The participation rules count firing codes over the RUN's code
scope — below `NO_ACTION_LONE_MIN_UNIVERSE` codes they never mark (a
narrow `--codes` run would otherwise read every trigger as lone).
They read the run's own fired rows through `NoActionCtx.fired_codes`
and add nothing to the frame.
(10) The TURNOVER SEAM (2026-11-28, user-directed "from build stats
as src to load to analysis then to signal"): every family's input
fetch already SELECTs `amt_ratio` = `stats.*.trading_amount` /
`analysis.mov_ave_trading_amt.trading_amt_ma252` (the 252d SMA
INCLUDING the current day); `finalize_input_frame` buckets it into
`amt_climax` and now KEEPS the raw column in the prepared frame, so
no-action rules can read continuous turnover cuts (the thin-turnover
rule; the engines ignore the extra column — the isolation md5 bar
verifies). New turnover rules: add the family to
`NO_ACTION_THIN_TURNOVER_RATIO`, subclass with a `SUB_TYPES` scope
measured per sub type (ma120_gap does NOT separate where ma252_gap
does), and mind the production-vs-cache share inflation before
picking the bar. CAVEAT learned the same day: measure the production
population FIRST — the shipped rule's scope (ma252_gap) turned out
gate-dead (0 emitted rows since the 11-27 rebuild), so a rule scoped
to a sub type can ship DORMANT; check
`SELECT COUNT(*) FROM history_signals WHERE signal_type = <fam> AND
signal_sub_type = <sub>` before quoting expected marks.
(11) A REPLICA MUST BE BUILT ON THE ENGINE'S ROW SET (2026-11-28): every
family's input view applies `OHL_EST_FILTER` (`COALESCE(b.is_ohl_
estimated, FALSE) = FALSE`) — 17.28% of the index base rows are
estimated (29 codes entirely: the engine frame is EMPTY for them and
they can never fire; 167 partially; 327 clean). A replica built on the
COMPLETE base frame reports phantom "the recorded bar no longer
reproduces / vendor-revised closes / stale bars" mismatches on the
partially-estimated codes — mov_rsi 0.00% → 94–100% on those codes,
momentum "73.2% of bars reproduce, 142 codes never" — while the
engine's recipe on its own row set matches at 0.00% / 100.00%. Three
rule-type reports had to be corrected on it. Join the base frame to
`stats.index_basic_stats.is_ohl_estimated` and drop the estimated rows
BEFORE any rolling / quantile / shift; the study cache's `base_index.
parquet` holds ALL rows. What IS real on the partially-estimated codes:
the engine sees a GAPPED series (bars, lookbacks and forward windows
count surviving rows — a sparse early sample). Related: the harness
frame's family columns can be its OWN recomputation (ma_cross's
`gap60` equals the engine's recorded gap on 0.12% of rows) — measure
on the recorded `signal` when the rule reads a column the engine
records.
(12) THE HIT-RATE LEG HAS A FLOOR. The strict gate asks ≥ 3pp; every
shipped BUY rule measures −5pp or wider, and conditions whose hit rate
is unchanged were ruled "still a fine signal" (the §10.2 scale lens).
A candidate sitting ON the 3pp bar (ma60_cross's trigger-close band,
2026-11-28: −3.01pp, −2.48pp one cut wider, −2.41pp on the column
form) is fragile — read the hit leg across cuts and variants before
shipping, and check what fraction of its OWN sub type the rule would
mark (the band is 37% of ma60_cross; the 33,702-row 9:1-up sub type
dilutes the family share to 2.3%). A marked cohort that would
qualify as a signal on its own evidence (+2% / 69%) is not what a
mark is for.
(13) THE CODE + DATE FIXED-EFFECTS LENS IS UNINFORMATIVE for this
tier — do not use it as a gate leg: every shipped rule collapses to
≈ 0 under it (rf_squeeze_break +308 → −33bp, mom_lone_buy +216 → 0,
rsi_quiet_sell +124 → −10), because the rules read cross-sectional
market states that a date fixed effect absorbs by construction
(`_twoway_fe_calib.py`). The standard lenses are the within-cell
contrast, the date-equal gap, and the per-code median gap (the
shipped rules: +49…+287bp, kept > marked in 62–93% of codes).
(14) THE DATE-LEVEL LENS IS PER SUB-TYPE GROUP (2026-11-28, the scope
audit — study §10.6.3): a rule that spans sub types can pass
family-wide on the row level while most of its marks sit on a sub type
where they are flat once each date counts once (`ma_quiet_sell`: 181 of
269 marks on the market-level 9:1-decline exit, −4bp, 1/7 years →
re-scoped; `boll_squeeze_breakdown`: flat on both sub types →
retired). Run `_scope_audit.py` (and `_scope_audit2.py` for the full
leg set) after any rule change; read flags by size — thin groups
(< ~100 marks) straddle for lack of data. The run-time `_audit_digest`
is row-weighted and cannot see this failure mode.
(15) THE CELL GATE IS AN IN-SAMPLE SELECTION (three rule-type lanes
measured it; study decision 21): the per-(code, trend) gate keeps the
cells whose own realized mean passes the bar, so the fired
population's edge is in-sample by construction — vol_crush's gate
walks forward at −0.735% / 32.8% against +1.228% / 71.7% fired; the
9:1-decline exit's gate manufactures its whole edge (fired +0.44%,
gate-silent −0.76%); the ungated MA reclaim is flat at the date level
and an early-only gate keeps about half the fired edge. Read recorded
cell means / confidences as in-sample numbers; a cross-family
walk-forward audit of the gate is the open study.

SHIPPED-STATE VERIFICATION (2026-11-27, full index universe,
`--force` twice — once with `--no-no-action`, once with the tier on):
per-code md5 of `signal_rules` + `history_signals` IDENTICAL for all
eight families (the isolation bar); 3,715 marks — mov_rsi 465 (1.3%),
bollinger 293 (1.6%), ma_cross 269 (0.3%), macd 616 (2.5%, incl. the panic rule), momentum
382 (0.9%), rf_break 459 (1.9%), rebound 238 (1.4%), crowdedness 1,130
(1.4%); every in-run digest reproduced the study (e.g. macd_quiet_sell
marked −0.78% vs kept +0.72%, ma_quiet_sell −0.92% vs +0.83%); 0 marks
without a positive twin; NO new `[cudf fallback]` signature. The
singleton strategy consumes them: a UI Run Strategy on 000015 (the
11-family portfolio, default comb = no-action ON) logged
`[comb] no-action suppression (marked fired days zeroed): … macd:buy 1,
macd:sell 4 …` and no marked family contributed on its own marked date
(9 such contributions before the marks). NOTE a forced rebuild also
purges the stale history of cells that stopped passing the gate (the
daily incremental run never removes them — ~15k rows here): compare
positive tables tier-off vs tier-on, never against the pre-rebuild
state. The 2nd/3rd/4th/5th batches (2026-11-27/28, same method) are
all rebuilt and verified with the FINAL code — 8 families, every
positive-table md5 identical to the tier-off baseline, 5,524 marks:
mov_rsi 845 (2.4%; chop bar 0.09 after the per-action share check
flagged 3.09%), bollinger 293 (1.6%), ma_cross 269 (0.3%),
macd 479 (2.0%), momentum 896 (2.1%), rf_break 652 (2.7%),
rebound 408 (2.4%), crowdedness 1682 (2.1%); 0 marks without a
positive twin; every family×action share under 3%. The singleton
strategy consumes them (UI Run Strategy on 000015 → seq 31408:
271 decisions vs 281 before, the suppression digest carries
crowdedness:sell 8 / momentum:buy 3 / mov_rsi:buy 3 from the new
rules, and the old roof-side rf_break:buy mark is correctly gone).
ONE RULE SHIPPED DORMANT: `ma_thin_turnover_buy` — its scope
(ma252_gap) is gate-dead (0 emitted rows since the 11-27 rebuild;
the study cache held 12,698 deep-gap rows), so it marks nothing until
those cells pass again — check a scope's live population before
quoting expected marks. Study doc:
`docs/no_action_noise_study_2026-11-27.md`.

THE 2026-11-28 CORRECTIONS (batches 9–10, from the rule-type fleet and
the scope audit): `ma_quiet_sell` RE-SCOPED to `ma20_retest` (88 marks;
its 181 marks on the market-level `ma_9to1_dn` exit were flat at the
date level) and `boll_squeeze_breakdown` RETIRED (date-level flat on
both sub types). After batch 10: 19 active rules (one DORMANT), 5,473
marks — mov_rsi 845, bollinger 84, ma_cross 88, macd 616, momentum
896, rf_break 652, rebound 408, crowdedness 1,884. Isolation for both
corrections: ma_cross md5 identical to its baseline; bollinger
tier-on ≡ tier-off at the same data state (md5 `91e8a7b8…`, a
row-level diff of 17,856 history rows / 4,190 rules with zero
differences). TWO ISOLATION LESSONS: (1) a stored tier-off baseline is
valid only at the data state it was taken — a forced rebuild
regenerates the WHOLE history from the current store, so after a new
trading day the positive tables legitimately differ (bollinger: +344
trend days, +96 history rows); (2) take a fresh tier-off control at
the same state and REPEAT a pass that disagrees before concluding
anything — the first bollinger pass ran across the nightly pipeline's
`builds.market_regimes` refresh and differed by 2 history rows from
the next two passes. Check the maintainer log (`logs/<date>/
server_cluster.maintainer.log`) for an in-flight nightly pipeline
before a forced rebuild, and do not stack rebuilds on it. (3) A new
reason needs a label row in `_common/labels.py` — a FINGERPRINT ROOT
of the resident supervisor (`server_cluster/`, `_common/`, `.py`
content only): the save restarts every resident server ~2 minutes
later and interrupts an in-flight nightly pipeline pass (the maintainer
resumes it). Time label edits and forced rebuilds for when the
maintainer log shows no in-flight pass; `analysis/`, `temp_scripts/`
and `__pycache__` are NOT watched (the 2026-11-28 restarts were
`server_cluster/` edits, not pycache clears). The closing UI rerun on
000015 (11:27) carried both corrections in its suppression digest —
`bollinger:buy` gone, `macd:sell` 6 (the panic rule) — at 271 decisions
and a realized P&L of 56.72.

THE 2026-11-28 SHIP (batch 11): `crowd_quiet_sell` (label 28) — a
tech-euphoria SELL in a volatility contraction, measured in the
production form BEFORE any code was written (`_crowd_quiet_prodform.py`
— 418 marks reproduced exactly, DATE gap +101 [+48,+148]) and scoped by
the same measurement (the pile-in sells do not separate). Pre-flight
ALL MATCH; a fresh tier-off control then tier-on — md5 `f720070c…`
identical (408 codes); 400 marks in production, digest −0.003% vs kept
+1.175%. **FINAL STATE: 20 active rules (one DORMANT), 5,874 marks** —
mov_rsi 845, bollinger 84, ma_cross 88, macd 616, momentum 896,
rf_break 652, rebound 408, crowdedness 2,285; per-action shares from
the live tables (`_budget_check.py`): mov_rsi 2.17 / 2.93, bollinger 0
/ 0.99, ma_cross 0 / 0.19, macd 2.21 / 2.79, momentum 2.23 / 1.80,
rf_break 2.48 / —, rebound 2.82 / 0, crowdedness 2.70 / 2.87 (buy /
sell) — all under the 3% cap. The closing UI rerun (12:02): 267
decisions (118 BUY / 149 SELL), realized P&L 55.44 (was 56.72), the
digest's `crowdedness:sell` 8 → 22 — the new rule's marks on 000015.
NOTE the −1.28: the four sell decisions the rule removed were net
profitable on THIS index — a single-index path; the rule's evidence is
universe-wide and a mark's contract is the label on a cohort that would
not qualify on its own evidence.

## The FATIGUE filter (the recent-days same-type rule — implemented, calibrated, RETIRED)

Per `(code, signal_type, action)`: when the trailing `W` of the
code's OWN traded rows contain ≥ `N` distinct FIRED days of that
triple, fired days BEYOND the Nth carry `fatigue`. Distinct DATES
count once (a crisis day firing rsi14+rsi10+rsi6 together is ONE
day of the same wash); buy and sell fatigue count separately;
market-wide bursts deliberately NOT counted (the cross-sectional
washout is where the BUY edge is strongest). THE CALIBRATION
(2026-11-18) RETIRED IT: every cell of the N{3,4,5} × W{10,20,40}
grid, every family, both actions, measured the marked population
BETTER than the kept one (e.g. mov_rsi buys at N4/W20: marked
+3.23% vs kept +1.75%) — same-type recency marks the CRISIS
CLUSTERS (2024-02, 2025-04, 2026-10), and marking those no-action
would advise against the system's best signals. The filter stays
implemented behind `NO_ACTION_FATIGUE_ENABLED = False`; re-enable
only with a re-measured separating grid.

## The calibration verdict (2026-11-18) — what actually ships

`temp_scripts/no_action_calibration_study.py` measured every
candidate on the SHIPPED fired population (per action,
sign-aligned forward blend). The structural finding: **on
gate-passing fired populations the invalidation conditions mostly
select STRONGER outcomes, not weaker — the positive tier's
measured gates already absorbed the invalidation** (a cell fires
only where its population measured positive; the noisy corners
were measured out). Per-rule verdicts:

- **SHIPPED 2026-11-19 — RETIRED 2026-11-28: `boll_squeeze_breakdown`** —
  the only candidate whose marked population measured worse at every
  scope on the ROW-level legs (the SHIPPED cut was
  `NO_ACTION_BOLL_SQUEEZE_Q = 0.02`: marked fired buys **+0.76% vs
  kept +1.75%**, hit 63.1% vs 69.1%, at 2.4% share, 6/7 years). It
  never passed the within-cell leg (CI [−8,+123]) and the date-level
  lens — added after it shipped — is FLAT: marked dates +0.62% vs kept
  dates +0.45% (−17bp [−68,+43], 3/7 years) on both sub types; the
  row-level gap was kept rows piling into the crisis-rebound dates.
  Re-activate only with date-level evidence.
- **RETIRED — vacuous**: `rsi_bandwalk_sell` (every fired RSI sell
  sits mid-rise with a positive guard BY CONSTRUCTION — a top-tail
  breach requires prior rises; the condition marks 100% of the
  sell population).
- **RETIRED — wrong direction**: `boll_bandwalk_sell` (1.77% vs
  0.80% sells — the fired bandwalk sells are the GOOD sells),
  `ma_whipsaw` (2.04% vs 1.41% buys), `rebound_pe_deadzone` (3.07%
  vs 1.52% buys — the variant-era measurement did not transfer to
  the gate-passing population), `macd_chop` (both actions better,
  34% share).
- **RETIRED — the fatigue filter** (see above).

Config: `NO_ACTION_ACTIVE_RULES` — the 2026-11-27/28 rules (the table
above; `boll_squeeze_breakdown` was in it until its 2026-11-28
retirement); the retired rules stay implemented for the vocabulary and
are re-activatable only with new measurements (re-running the
calibration study is the gate).

## Module architecture (the isolation contract)

- `engines/no_action/` — `NoActionRule` ABC (base.py) + one module
  per family + a registry keyed by family label, FILTERED by the
  calibration verdict (`config.NO_ACTION_ACTIVE_RULES`;
  `NO_ACTION_FATIGUE_ENABLED` gates the cross-family filter);
  pydantic-ready config carriers; class-first per
  `oxpicious-dev-conventions`. Two generic modules hold the shared
  mechanisms the family modules subclass: `quiet_market.py` (the
  close-range / volatility / efficiency builders) and
  `participation.py` (`LoneTrigger` — reads `NoActionCtx.fired_codes`,
  the per-day distinct firing codes built by the driver from the
  run's own fired rows). Builds its OWN masks from the
  prepared frame (shared `analysis.trends` / `_common.df_utils`
  helpers allowed; NEVER imports a family engine's
  gate/verdict/confidence code).
- Invoked per family in `run.py run_family` AFTER the positive
  entry loop (frame + in-memory fired `history_rows` in hand);
  writes ONLY `no_action_signals` (force: purge scope + chunked
  COPY; incremental: split upsert; ANALYZE after writes).
- The A/B bar (run the family with the tier off vs on): per-code
  md5 of `signal_rules` + `history_signals` IDENTICAL. Breaking
  this is the worst regression this tier can suffer.
- No rule cells, no live wiring (invariant 5: the live tier never
  writes a bar the strategy tier didn't stamp — no-action has no
  bars), no pooled facts, no boost anchors, no strategy-tier seam
  edits (the `confidence >= 0` filters read history_signals only).
- Rows: the fired row's identity (code, sec_type, signal_type,
  signal_sub_type, date, time) + the declined action + `reason_code`
  + negative-bp confidence + rule_params (condition constants + the
  measured-support digest). CHECK confidence BETWEEN −10000 AND 0.

## The STRICT GATE (the abuse guards — tightened 2026-11-19 by the hurt study)

The 2026-11-19 full-universe hurt study (docs/
no_action_hurt_study_2026-11-19.md) re-measured EVERY registered
rule at scale and found every retired rule HURTS (hurt_bp = marked −
kept: bollinger fatigue −226bp, mov_rsi fatigue −136bp,
boll_bandwalk_sell −132bp in 0/7 years, ma_whipsaw −88bp in 0/7
years, macd_chop −24/−43bp at ~1/3 share, rebound_pe_deadzone −30bp
marked-better 4/6 years, rsi_bandwalk_sell vacuous at 100% share) —
the squeeze rule is the only one that helps (+100..120bp, 6-7/7
years at every cut). THE FIVE HURT MECHANISMS the gate exists to
block: (1) VACUITY — the condition implied by the trigger marks
~100% of the population; (2) CRISIS-CLUSTER SELECTION — same-type
recency IS the capitulation signature, and sharp falls revert, so
recency marks the BEST cohort; (3) CONTINUATION MISREAD — the
corner inverts the average (band-walk sells capture the deepest
rolls); (4) RANGE MECHANICS — flip-heavy history is a range and
range-floor reclaims are the best long entries; (5) NON-TRANSFER +
DILUTION — variant-era evidence does not transfer to the
gate-passing population, and wide marks hurt every measured time.
The common root: the positive gates already measured every fired
population as edge-positive; a merely "scary-looking" trigger-time
state correlates with sharpness/recency, which correlates with the
EDGE (the standing asymmetry), not with noise.

A rule ships (or stays shipped) only if ALL of:

1. **Overlay-only**: a no-action row exists ONLY on a day the
   positive tier fired. Positive rows are never suppressed,
   discounted, or rewritten — the user sees both and decides.
2. **Measured harm, not plausibility, at FULL-UNIVERSE scale**: the
   marked population measures materially worse than kept — mean AND
   hit — under the family contract blend. A study-code-only pass is
   not a pass.
3. **Year-stable separation**: marked < kept in at least 2/3 of
   measurable years — average-only contrasts fail (every retired
   rule demonstrates a failure mode).
4. **Rarity < 3%** of the family's same-action fired rows
   (`NO_ACTION_MAX_SHARE = 0.03`, tightened 2026-11-19 from 0.10),
   met at a SEPARATING CUT of the rule's own bar (the squeeze rule
   re-cut q0.10 → q0.02 the same day for exactly this reason).
5. **Structural premise inversion**: the condition inverts the
   trigger's own measured premise (compression → downside
   continuation inverts pierce-reversion) — never a merely
   scary-looking state; never a BUY-side plunge-depth/velocity
   condition (big-drop days are the measured BUY edge).
6. **Run-time audit**: every run re-measures each active rule's
   marked vs unmarked populations and logs the digest + the share
   against the budget; an inversion or an OVER BUDGET line retires
   the rule at the next calibration pass (the log is the alarm).
7. **Budget**: the combined negative tier (reject + no-action)
   stays well under the positive count; the run summary logs the
   shares. no-action ≈ positive volume means the bars are wrong.
8. **Re-calibration before re-activation**, on the full universe,
   sweep included; failing rules stay documented-but-retired here as
   honest negatives.

## Adding / retiring a rule

1. Propose the condition as trigger-time-observable + measured
   support or adjacency (cite the study doc / docs/ study), and
   name which trigger PREMISE it structurally inverts (strict-gate
   guideline 5 — a merely scary-looking state is rejected by
   mechanism).
2. Extend `temp_scripts/no_action_hurt_study.py` (the FULL-UNIVERSE
   harness — the authoritative scope since 2026-11-19;
   no_action_calibration_study.py stays as the historical record);
   require the whole STRICT GATE: separation at full-universe scale
   in >= 2/3 of measurable years, mean AND hit, at a separating cut
   under the 3% share (WSL conda).
3. Add the rule class + registry entry + config bars + a
   `no_action_reason` label row in ALL THREE mirrors (the SQL seed
   under `database/sql/static/label_dim/`, `_common.labels`, the TS
   `label-codes.ts` — per `db-smallint-type-codes`).
4. Rebuild the family (`--sec-type index --families <one>
   --force`), check the A/B isolation md5 + the run summary's
   share, verify the UI decodes the reason.
5. Retiring = flip the config bar off (or remove the registry
   entry) + record the honest negative in this skill's table.

## What the UI shows

No-action rows UNION into the trading-signals history view with
their reason decoded via `static.label_dim`; negative confidence
renders through the EXISTING conventions — the NO BUY / NO SELL
chip (magnitude-ramped on |confidence|) and the VETO CROSS marker
(user-directed 2026-12-13: a SMALLER ✕ in the action's own color —
green for no-buy, red for no-sell; replaced the former
action-triangle + white-✕ composite; `crossedMarkerSpec` in
`data_viz/src/shared/charts/signalMarker.ts`) — plus the reason word
in the history panel's row/expansion.
Reject rules rows render "gate REJECTED" in the rules panel
expansion (`rule_params.gate.reject_bar_pct`).

## Singleton strategy use (2026-11-18 — the Part-16 mirror)

The singleton strategy CAN USE the marks: the reject tier's
integration pattern, verbatim (skill `singleton-strategy-tuning`
Part 17):

- The strategy fetch carries the marks as EVIDENCE columns
  (`na_action` / `na_confidence`, own DISTINCT-ON LEFT JOIN from
  `no_action_signals` in `analysis_source.py`) — the positive pickup
  is untouched, the marks are never replayed as trades.
- `strategy.factors_and_algos._comb.no_action.NoActionOffset`
  (pipeline stage 0b, config `CombParams.no_action`, DEFAULT OFF):
  a mark zeroes the family's OWN same-side signal on the marked bar —
  the suppression cancels the marked fired event itself (the tier's
  claim, directly). Same-side only, family-local only (cross-family
  structurally absent — the Part-16 transfer finding), nothing
  invented.
- The TRAINER does not explore it (since the 2026-12-10 matrix
  refactor — the former `set_c_comb_grid` na-ON twin cells are gone
  with the whole param set): Train Model optimizes only the weight
  matrix's diagonal, and every trained row is written with `no_action`
  at its default (OFF). Production ran WITH the overlay by default
  until 2026-12-10 (the default comb stack carried it ON); the default
  is plain matrix netting now — every optional stage OFF (skill
  `singleton-strategy-tuning` Part 23).
- Enable per run: `--comb-json '{"no_action": {"enabled": true}}'`;
  per config: the `no_action` group in the algo_configs row.

## The CUSTOM tier's no-action rules (2026-12-13 — `no_jump` + the five ONE-SIDED rules)

A SECOND home of the negative-confidence contract: the custom rules tier
(`analysis.analysis_signals.custom`, the Signals Custom page
`/analysis/signals/custom` — its OWN table pair `analysis_signals.
custom_rules` + `custom_signals`, signal_type 20, fired AS DEFINED).
Its no-action rows carry the FIXED confidence −150bp
(`config.NO_JUMP_CONF_BP`) = NO BUY / NO SELL, the same reading as this
tier's marks (advice against the action, never the inverse action; the
shared chip + the chart's veto cross on `confidence < 0`), and they stay
OUT of every replayable pickup (`strategy/kernel/custom_fires.sql`
filters `confidence >= 0`). No measured gate here: a mark is justified
by the STUDY record riding every rule row (`rule_params.study`), and
`is_valid` is only the informational per-code reading.

User-directed, verbatim (2026-12-13): "about no jump in custom
analysis signals, study and add history 5d or more day ema5 and ohlc and
close to close gap as prior knowledge to make no action decision, such
as already observed large rise/falls in earlier days, also study to
improve the no action rules to increase more actions; also study only
what usually no action rules should be, then implement as sub signal
rules in custom signals" — then "let do ema6 or ma5": the prior-path leg
reads the PRECOMPUTED EMA6 (`stats.*_tech_stats.ema6`; the MA5 twin
reproduced every reading) — no new EMA5 series exists.

THE JUMP DAY (unchanged, the fourth rule `no_jump` 6604): the day's
close-to-close gap beyond **4.5σ** of the CLOSE gauge's own trailing
510-row std (shifted 1, behind the EX-RIGHTS GUARD — a move the board's
daily limit cannot produce in the unadjusted stock series is no
reading). `no_jump` used to fire BOTH sides on every jump day; since
2026-12-13 it is the DIRECTION-NEUTRAL REMAINDER.

THE PRIOR KNOWLEDGE (the day-state the study reads on a jump day;
`engine.JumpDayState._attach_prior_knowledge`):
- `m` = the earlier days' own move: `(close[T-1] − EMA6[T-1-5]) /
  close[T-1] × 100` over the PRIOR 5 traded rows (the day excluded) — a
  large fall ≤ −4%, a large rise ≥ +4% (`config.NA_PRIOR_*`);
- `turnover_x` = the day's amount over its own PRIOR 252-row mean (the
  day excluded, min 60 readings; no reading = no selection);
- `breadth` (etf) = the share of the universe's codes PRESENT that date
  jumping the same way — LONE < 5%, JOINED ≥ 5%, a reading only over
  ≥ 50 codes present (`NA_LONE_*`); a UNIVERSE reading, so a narrowed
  etf run fetches the universe frame (`__main__._breadth_frame`) and a
  code recomputed on demand is exact;
- `px_vs_ema` = the close vs its EMA6 in %.

THE DECISION TABLE — first match wins, every jump day lands in exactly
ONE rule (the pre-flight asserts the partition):

| scope | day-state | rule (the side it declines) |
|---|---|---|
| index | UP jump, turnover ≥ 3.0× | `no_climax_buy` 6607 (NO BUY) — the volume-climax blow-off |
| index | UP jump, turnover < 3.0× | `no_breakout_sell` 6606 (NO SELL) — the move continues |
| index | DOWN jump, turnover < 1.6× or m ≤ −4% | `no_capitulation_sell` 6605 (NO SELL) — the drop reverts |
| etf | LONE jump: UP, or DOWN with m ≥ +4% | `no_lone_jump_buy` 6608 (NO BUY) — a lone ETF jump fades |
| etf | LONE DOWN jump with m < +4%, or any JOINED DOWN jump | `no_capitulation_sell` 6605 |
| etf | JOINED UP jump with m < +4% | `no_breakout_sell` 6606 |
| stock | any UP jump | `no_breakout_sell` 6606 |
| stock | DOWN jump with m ≤ −4% | `no_capitulation_sell` 6605 |
| all | every other jump day (incl. a missing reading) | `no_jump` 6604 — NO BUY + NO SELL |
| etf | a NON-jump day (with a close reading) whose close sits ≥ 3% below its EMA6 | `no_panic_sell` 6609 (NO SELL) — the panic-sell state, outside the jump day |

THE STUDY (window 2020-01-02..2026-12-11 over the three nightly scopes;
the measured record rides `config.NO_ACTION_STUDY` and every one-sided
rule row). Six pre-registered lenses, each TRUE when the DECLINED action
LOST: row mean < 0, row hit < 50%, DATE-EQUAL mean < 0 (each (scope,
date) counts once — a market-wide state stamps hundreds of codes the
same day), the ≤ 2022 half < 0, the ≥ 2023 half < 0, ≥ 2/3 of the
measurable years < 0. RESOLUTION RULE (`temp_scripts/
no_action_prior_lib3.Reader.verdict`): a side is blocked only where its
action loses ≥ 5 of 6 lenses, both halves agree, |date-equal| ≥ 30bp,
≥ 20 distinct dates; the other side is then FREE; anything less stays
under the neutral `no_jump`; a line ships only if it also holds at its
neighbouring bars. The record (declined action's sign-aligned forward
blend, row bp / date-equal bp, hit, halves, lenses lost): index
no_climax_buy n=1,552 −235 / −52 .29 −114/−34 6of6 · no_breakout_sell
2,939 −272 / −29 .33 −8/−44 6of6 · no_capitulation_sell 1,875 −244 / −41
.28 −18/−65 6of6; etf no_lone_jump_buy 5,790 −155 / −228 .38 −288/−182
6of6 · no_capitulation_sell 5,395 −120 / −85 .38 −105/−67 6of6 ·
no_breakout_sell 1,791 −280 / −131 .32 −56/−148 5of6 · no_panic_sell
26,960 −80 / −77 .43 −92/−64 6of6 (in every size tercile); stock
no_breakout_sell 6,934 −95 / −112 .52 −118/−108 5of6 · no_capitulation_sell
461 −180 / −50 .39 −44/−54 6of6.

WHAT PARTICIPATION DOES (the mechanism the cross-tab found — study 3c):
the ETF "any up jump fades" reading was a COMPOSITION — a LONE ETF jump
(small and mid-sized funds' idiosyncratic spike, not a thin print: the
fade GROWS with turnover) loses on all six lenses (−228bp date-equal
over 1,248 dates) while a JOINED market-wide ETF jump CONTINUES; on the
index the split is turnover (the climax up jump is the one buying that
loses).

HONEST NEGATIVES — measured, NOT shipped, never re-propose as marks:
- "don't chase a run-up" is FALSE on ordinary days: after an observed
  large rise (m ≥ +4%) buying PAYS on all six lenses on index and etf;
- "don't panic-sell" ships on etf only — on index the ≥ 2023 half
  collapses to the drift, on stock the state IS the stock drift
  (increment ≤ +13bp);
- days right after a jump, and a compressed prior path, are no both-sided
  no-action state;
- ETF JOINED·UP after a large rise (m ≥ +4%) is fragile (the halves flip
  with the breadth bar) → left neutral; index up-jump after m ≥ +6 is
  marginal (t −0.5) → not shipped;
- the OHLC-RANGE leg (study 2 block D — the close's position inside the
  PRIOR 20 rows' high-low range, non-jump days): the one cell whose six
  lens signs all agree — an index break ABOVE the range after a quiet
  prior path (m < 1.5%), selling −39bp row / −18bp date-equal over 302
  dates — sits UNDER the 30bp date-equal materiality bar and no other
  scope's cell clears the lenses → not shipped (a candidate if the bar
  is ever revisited, never a negative); the jump day's own OHLC enters
  as its close-to-close gap and its turnover.

THE EFFECT (more actions — the user's second ask): jump-day marks
71,308 → 43,069 rows (−39.6%: index 17,426 → 10,872, etf 32,522 →
18,287, stock 21,360 → 13,910): each jump day now blocks only the side
its day-state measurably loses, the other side is free; plus 31,220 ETF
`no_panic_sell` NO SELL rows on non-jump days.

ENGINE (class-first): `JumpDayState` (ONE prepared frame per scope
shared by every no-action rule — the gauge + the prior knowledge + one
host pass; `register(rule)`, `prepare(frame)` memoized on `id(frame)`,
`events(rule)`, `evidence()`), `NoActionRule(CustomRule)` (the
registration contract: `select(work)`, `mask_name`, `on_jump_day`,
`own_prev`, `value_col`, `one_sided`), `OneSidedNoActionRule` (the
measured-harm `NoActionGate` + `NoActionParams` payload: `declined`,
`value_unit`, `factors` = the line's own bars, `condition`, `study`,
`gate`, `performance`), the five rule classes, the factory
`no_action_rules(sec_type_code, breadth_frame=None)` (the one-sided
rules in precedence order, `no_jump` LAST = the remainder, then the
panic rule). A one-sided rule ships ONE rule row (its `sides` = the
declined action). The rules step, the API and the kernel reader are
unchanged (the label index decodes the new sub types).
LAYOUT LESSON (the pre-flight caught it): `np.where` over FRAME columns
returned a host ndarray under cudf.pandas 26.08 (`.where` then
AttributeError) — frame-column conditionals are a Series-native
where-chain (`a.where(cond, b)`); `np.isfinite(Series)` IS intercepted.
The validity reading is PER CODE over the code's own marked days (bar
< 0% over ≥ 10 measured days, `NO_ACTION_MIN_FIRES`): a market-wide
state stamps few days per code, so most such rows read "—" (etf
no_breakout_sell 0 / 2,416) — the pooled record is the study rows on the
row's expansion, and the UI says so.

VERIFIED 2026-12-13: the read-only full-scope pre-flight
(`temp_scripts/check_no_action_scopes_2026-12-13.py` — shape, the
partition, counts vs the study, every rule row's JSON, 0
`[cudf fallback]` lines; its first run caught the etf breadth crash AND
the `NoJumpParams` payload fields the refactor had dropped — pydantic
silently ignores unknown constructor kwargs, so a payload model that
loses a field still "works"), then ONE service-API `--force` per nightly
scope from the page's own context (`POST /api/monitor/stream/run`,
`{service: analysis.analysis_signals.custom, force: true, args:
["--sec-type", st, …, "--force"]}`, stock with `--codes important`;
`monitor.service_audit` 22:56:25 → 22:57:29 index 61.8s, 22:58:29 →
23:01:15 etf 164.1s, 23:07:08 → 23:08:56 stock 105.5s, all normal exits,
0 `[cudf fallback]` lines in each run's log): the three gap / EMA6
rules' rows are BIT-IDENTICAL before → after (per-scope md5 incl.
confidence: signals 29,497 / 29,319 / 75,431 index, 40,269 / 46,123 /
107,356 etf, 18,553 / 29,288 / 51,327 stock; their rule rows too —
`temp_scripts/custom_baseline_2026-12-13.py`), the no-action rows read
exactly the pre-flight's counts, the custom tier's daily check view 0
findings (`run_custom_daily_check_2026-12-13.py`), and a NARROWED etf
run (the page's per-security rebuild) reproduces the full-scope marks
EXACTLY (`check_no_action_narrowed_etf_2026-12-13.py`: 6 codes, events
+ per-code evidence identical on all five rules — its two
`[cudf fallback] Rolling.quantile` lines come from the SHARED input
fetch on a small frame, the same signature in today's mov_ave_spread /
debt_analytics / pe_and_dividends.pe / pe_and_dividends.dividends logs, not from this tier). Labels
6605..6609 in
the three mirrors + the regenerated KG seed
(`apply_no_action_2026-12-13.py` → `check_label_dim` OK →
`generate_kg_data_labels.py` → `apply_kg.py`). Study scripts:
`temp_scripts/no_action_prior_study_{3_decision,3b_final,3c_
participation,3d_cross,3e_table,3f_record}.py` (+ `.out.txt`) over the
shared `no_action_prior_lib3.py`. UI record: `analysis-signal-ui` (the
custom row).

## The CUSTOM tier's CONFLICT no-action rules (2026-12-16 — `no_conflict_buy` 6610 + `no_conflict_sell` 6611)

User-directed ("investigate strategy singleton custom no action, there
are only a few no action signals, study more to populate more no
action; ok to add compounding to study signal combination; study
existing no action rules to understand general purposes of the no
action which should be to avoid buy/sell with already missed
opportunities"): the investigation found the custom marks few for a
STRUCTURAL reason — every custom no-action rule but the ETF
`no_panic_sell` fires ONLY on jump days (|gap| > 4.5σ ≈ 2% of days), so
index had ~230 marks vs 7,359 positive fires in the last 60 trading
days; the marks also never reach the singleton strategy (the
`strategy/kernel/custom_fires` view filters `confidence >= 0`, and the
old comb `NoActionOffset` consumer is GONE since the 2026-12-10
param-set refactor — advisory-only on the Custom page). The general
purpose read off the shipped rules: the custom tier's marks are
already mostly "the opportunity is gone" states (the blow-off, the
reverting drop, the priced panic), only jump-day-scoped.

THE STUDY (`temp_scripts/custom_noaction_missed_study_2026_12_16.py`
+ the per-scope `.out.txt` + `custom_noaction_conflict_pooled_
2026-12-16.py` — the three POSITIVE rules' fired populations over the
shared 2026-12-13 study caches, the DECLINED action's SIGN-ALIGNED
forward blend — CAUTION: the first draft measured the raw blend and
inverted every SELL-side reading; the saved outputs are the corrected
sign-aligned run): candidate "missed opportunity" states on the fired
populations — the trailing-20-row extreme's age + distance (late
rebound / rolled-off top), the prev-5-row extreme distance, the
trigger day's own move (day chase), the same rule's same-side recency,
and the COMPOUNDING lenses (same-day same-side / OPPOSITE-side regular
fires from `analysis_signals.history_signals`, confidence >= 0). The
same six lenses + the same pre-registered resolution rule
(≥ 5/6, both halves agree, |deq| ≥ 30bp, ≥ 20 dates) judged every
state. THE HONEST NEGATIVES: every lateness state measured out (flat
to slightly negative — "don't chase" is false on these fired
populations too, consistent with the 2026-12-13 negatives); the
same-side co-fire is a CONFIRMATION (buy +82..+195bp row, sell
+56..+95bp edge — never a mark); the within-5-rows window dilutes.

THE SHIPPED STATE — the compounding study's CANCEL lens as a mark: on
a day a POSITIVE custom rule fired, an OPPOSITE-side regular-family
signal fired the SAME day (same code). Two rules, both shipped on all
three scopes at the fixed −150bp, the same one-sided payload shape
(study record `config.NO_ACTION_CONFLICT_STUDY`, gate = the declined
action's measured loss, `factors.window_rows = 0`):
- `no_conflict_buy` 6610 — NO BUY on a custom BUY fire the day a
  regular SELL fired (a top-tail day wearing the reversal's costume —
  the rebound is already gone). POOLED: index −39bp date-equal on 5 of
  6 lenses (its own gap-rule cell 5/6 with the ≤2022 half +9), etf
  −40 / 6 of 6, stock −60 / 6 of 6; kept buys measure positive
  everywhere.
- `no_conflict_sell` 6611 — NO SELL on a custom SELL fire the day a
  regular BUY fired (a washout day — the exit's top is behind it).
  POOLED: index −39 / 6 of 6, etf −85 (t −12.8), stock −128
  (t −12.1); kept sells measure positive everywhere. Per-rule cells
  9/9 CANDIDATE.
Share note: the pooled conflict share is 7.5–19% of a scope's fired
side — above the standalone tier's 3% family budget BY DESIGN (the
custom marks are day-state overlays, the `no_panic_sell` precedent),
and the marked cohorts fail their own side's gate everywhere.

ENGINE: a SECOND shared state beside `JumpDayState` —
`ConflictState` (`engine.py`, jump-free): the run's OWN three positive
rules' event frames (set via `set_inputs` AFTER the positive loop —
see the wiring lesson) + the scope's regular fires
(`fetch/fetch_regular_fires` → the view
`database/sql_views/analysis/analysis_signals/custom/regular_fires.sql`
— the tier's daily step runs AFTER analysis_signals in
`analysis_daily`, so same-day current); the flags build as composite
int64 keys (code id × span + day) matched by one `np.searchsorted` per
side, attached as host bool arrays; one host pass materializes the
fired rows + the per-code evidence (`materialize_gap_events`, the
recorded signal = the day's gap reading vs reference 0.0, spacing =
the code's previous conflict day). TWO RUN BUGS the rebuild caught:
(1) the runner fed `set_inputs` BEFORE appending the last positive
rule's own events — the deacc fires (56% of the population) were
missing from the marks; append FIRST, then feed the state. (2) the
fire inputs' codes must be filtered to the FRAME's codes — the scope
includes codes whose fetch returned no rows (all-OHLC-estimated), and
their `np.searchsorted` insertion positions collide with another
code's key range (171 false index marks before the filter). Labels
6610/6611 in the three mirrors + the regenerated KG seed
(`apply_no_conflict_2026-12-16.py` → `generate_kg_data_labels.py` →
`apply_kg.py`); the DDL banners of both tables document the rules
(the COMMENT statements re-applied verbatim). REBUILT 2026-12-16 (one
service-API `--force` per scope, stock `--codes important`; the final
code): index 8,056 + 15,233, etf 6,617 + 12,018, stock 3,665 + 7,986
marks — 0 marks without a positive twin, 0 without the opposite-side
regular fire (`verify_no_conflict_2026-12-16.py`), 0 new
`[cudf fallback]` signatures (the real_pd.concat on the REAL events
frames is required — the proxy `pd.concat` falls back). UI verified
on 000001 index: the No Action pick carries both rules, the rules
table + expansion render the bar/stretch/factor words, the fixed
−150bp confidence row, the acting-on-it digest and the per-scope
study record.

THE SINGLETON CONSUMPTION (2026-12-16, user-directed "integrate no
action to singleton strategy in Model config … set up rules to ensure
high confidence evidence shall then ship to singleton"): the ONE-SIDED
rules' admitted marks now flow into the singleton strategy as a
suppression — see skill `singleton-strategy-tuning` Part 40 for the
full contract. Short form: the admission view
`strategy/kernel/custom_no_action_marks` ships a mark only when its
rule row on THAT security carries measured harm (gate passed + ≥ 10
marked days + declined blend ≤ −0.25%); `no_jump` 6604 is excluded by
design (the direction-neutral both-sided block the prior-knowledge
study dismantled). The custom family's `apply_signals` zeroes the
marked side's own fires that day (family-local same-side, the old
`NoActionOffset` semantic re-based onto the kernels era), gated by the
top-level `no_action` params block (default ON, carried verbatim by
the trainer's ship). ~52–58% of each scope's marks admitted.
