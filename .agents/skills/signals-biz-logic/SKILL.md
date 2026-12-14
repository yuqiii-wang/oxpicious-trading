---
name: signals-biz-logic
description: >
  The FINANCIAL/BUSINESS semantics of the NINE standalone signal
  families plus the hedge_pairs PORTFOLIO family (the fresh typical
  trio, 2026-10-24) in oxpicious-trading — mov_rsi (RSI percentile
  tails, entry windows 14/10/6), bollinger (fixed-σ band breach,
  window 20), ma_cross
  (price-vs-MA events, NOT a golden cross, + the market-level
  breadth thrust / 9:1 days), options_wall (VRP-gated
  OI-wall breach), options_vix (vol spike inside a deep-fear corr
  regime + the vol-ATH panic peak + the ATR volatility-expansion
  breakout), momentum (log-return tail breaches
  over vol-adaptive lookbacks), rf_break (the roof/floor Donchian
  breakout — the prior day's window-extreme level, a STRUCTURAL
  bar), rebound (the drop→rebound→resolution family: the
  capitulation trough-break BUY, the failed-reclaim exit-timing SELL,
  the full-reclaim continuation BUY — each in a plain and a
  PE-conditioned variant), macd (the
  classic 12/26/9 signal-line crossover, 2026-10-26),
  MEANS as a trade
  (side, population, trigger, exit timing), the measured discoveries
  behind every parameter (equity asymmetry, band walks, re-entry
  artifacts, VRP gating, spike-regime interaction, the 2026-10-16
  sub-rule study's graduates and honest negatives), and the
  best-practice audit of each design. Use for ANY work that
  interprets, tunes, or changes the trigger logic, thresholds, sides,
  or populations of these families, or answers "what does this signal
  mean" / "is this parameter right" — even when the user does not
  mention signals explicitly. Architecture (rule cells, pipeline,
  live wiring) is the sibling skill signals-live-vs-history.
---

# Signal families — business logic and evidence (rules era)

**options_wall / options_vix were REMOVED 2026-12-09 (user-directed: the options signal families and their UI page are gone — the derivative options data they read, `analysis.options_*`, stays). The sections below are the historical record of what they were.**


The BIZ side of the signals: what each family means as a trade, and
the measured evidence behind every rule. Architecture — the rule-cell
tier, pipeline, trend/regime splits, live wiring — is the sibling
skill `signals-live-vs-history`; load that one for tier/pipeline work,
this one before touching trigger logic, parameters, sides, or
populations.

Implementation shape follows the repo's class-first preference
(`oxpicious-dev-conventions`): each family's semantics live in its
`rule_base` engine subclass, and new evidence/config carriers are
pydantic models — the biz rules below are never re-expressed as loose
module-level static functions.

## The one principle everything descends from: equity asymmetry

Measured repeatedly on the 10 study indices: **sharp falls revert;
sharp rises continue.** The two sides of every family are NOT mirror
images:

- The sell gate is 0 (any measured reversal edge) vs the buy 0.25%
  (`config/__init__.py` GATE_DIR_AVE_MIN; LOOSENED 2026-10-16 from
  0.75% — the moderate, user-directed step; measured graduation 350 →
  613 passing cells at index scope) — overbought extremes are
  MOMENTUM for drift-up names; a SELL is EXIT TIMING for longs, never
  a short entry.
- Sample floors 2 sells / 3 buys (loosened 2026-10-16 from 3/4) —
  sell evidence is structurally thinner under positive drift. Since
  2026-10-19 the floors are the CONFIDENCE REFERENCE, not a gate
  (user-directed): a cell under its floor trades at the starvation
  scale min(n / floor, 1) of the confidence — thin evidence
  discounts the claim instead of silencing it.
- ma_cross gdepth has NO top side: deep gaps ABOVE the MA measured
  uniformly negative.

This matches the published record: short-term reversal after sharp
drops (Dunis et al. 2011, Da 2011), continuation near highs (George &
Hwang 2004), short-sale constraints (Zhu et al.). Any proposal to
"symmetrize" the sides must beat these numbers, not an aesthetic.

### The side-balance ladder — the asymmetry measured at full scale (2026-12-13)

User-directed ("usually the buy and sell actions are not even, there
are biases ... by what adjusted params to what extended loosened
condition the buy/sell will be even, and if uneven param set up could
boost performance"). Measured on the FULL index universe (523 indices)
with the production machinery over WIDENED bar grids (study:
`docs/signal_side_balance_study_2026-12-13.md`; harness under
`temp_scripts/side_balance_*`):

- WHERE the imbalance comes from: (1) the raw distribution at the same
  bar — rsi14 raw episodes buy/sell 12,723 / 8,314 (1.53x), hv20
  21,060 / 11,995 (1.76x); the two tails are not mirror images (RSI /
  Bollinger buys fire only in FALL-trend states, sells only in RISE);
  (2) the evidence gate — sell cells pass far less often (rsi14 62% buy
  / 40% sell; hv20 58 / 33); (3) buy-only families (rf_break); (4) the
  cross families under the asymmetric gate (macd 10,306 buys vs 13,677
  sells — a symmetric 0.25% gate reads 10,306 vs 9,238).
- UNGATED the sell side is NEGATIVE at every bar of every nested
  family (rsi14 −138bp at a 1% tail ... −34bp at 20%). The gated
  in-sample sell edge (+130 ... +215bp) COLLAPSES out of sample: the
  walk-forward edge (cells selected ≤ 2023 at the production gate,
  evaluated 2024–2026) is negative on every series but momlong.
- THE EVEN BAR (the thin side loosened until the counts match the
  other side's shipped total): sell tail ≈ 5.9% rsi6 · ≈ 7.1% rsi10 ·
  ≈ 6.6% rsi14 · ≈ 5.0% mom5 · ≈ 6.5% mom20 · ≈ 5.4% momshort · ≈ 6.0%
  mommid · ≈ 4.5% momlong · ≈ 7.0% mfi10 · ≈ 10.6% mfi14; Bollinger is
  1.10x as shipped (even at a sell band ≈ 1.97σ). hv20 (4.14x) and ewma
  (3.02x) are UNREACHABLE inside a 40% tail. Tail families loosen UP (a
  larger percent), the sigma bands loosen DOWN (a smaller k) —
  `BalanceSpec.loosen`.
- EVEN vs UNEVEN: every rung that has to be ADDED to the sell side
  carries a negative walk-forward edge (−16 ... −110bp). Evening lowers
  the total return in 8 of the 11 reachable series and raises the
  Sharpe in 10 of 11, because exposure roughly halves (rsi14 61% → 37%,
  mom5 56% → 12%). Buy & hold over the scope (+11,096%, Sharpe 0.15)
  has the highest total return and a higher Sharpe than 8 of the 11
  shipped stances (three beat it on Sharpe: Bollinger 0.17, momshort
  0.17, mom5 0.16). THE BUYS CLEAR THE DRIFT, THE SELLS FORGO IT: the
  walk-forward years drifted only +24bp (rsi14 buys +92bp, sells
  −116bp). THE ASYMMETRY STANDS: count-evenness is bought with losing
  sells; the stances' edge is return per unit of exposure.
- THE DRIFT BENCHMARK IS PER CODE, REALIZED ROWS ONLY: +9bp over the
  whole frame, −4bp to 2023, +24bp in 2024–2026 (`balance.py` computes
  it off the engine's own `_blend` column; a ladder row's
  `excess_wf_at_bar_bp` = its walk-forward edge − sign × that drift).
  The study script's first `frame_drift` printed +38 / +85 — WRONG:
  it shifted prices by ROW POSITION across the whole frame, so the
  rows near each code's end divided one index's price by another's
  (fixed 2026-12-13; recheck `temp_scripts/side_balance_drift_recheck`).
  Never forward-shift a multi-code frame without the code boundary.
- The OTHER direction reads off the same ladder: tightening the BUY
  side to its deepest rung (rsi14 at buy 1% only: 2,431 buys vs 3,287
  sells, +194bp walk-forward) evens the counts with the best signals,
  but shrinks the buy side by two thirds — a scope decision, not a bar.
- NO production gate or bar was changed by the study (an open owner
  decision). The two candidates: a symmetric 0.25% gate for the cross
  families, and a 5% buy tail on RSI / momentum (the added buy rung
  keeps a positive walk-forward edge — rsi14 +58bp, mom20 +70bp,
  mom5 +27bp — mostly above the period's +24bp drift).
- The ladder is a PRODUCT SURFACE: `python -m analysis.signal_rules_audit
  --balance` → `analysis_signals.signal_side_balance` →
  `GET /api/analysis/signals-audit/balance` → the Signal Rules Audit
  page's side-balance panel (`analysis-signal-ui`). The step sweeps the
  five NESTED-CARVE families only — mov_rsi, bollinger, momentum,
  volatility, mfi (`analysis/signal_rules_audit/config.py`
  `BALANCE_SPECS`: entry module/class, the config grid attribute it
  widens for the sweep's own process, the shipped + extended grids);
  the at-least families (vwap20_stretch) and the single-candidate
  crosses (macd / vwap / cmf / ad) have no bar ladder — their only
  lever is the evidence gate. GRID LITERALS ARE NEVER COERCED (ints stay
  ints — the engines format their sub type names off them: a float 1.0
  would name `rsi14_1.0pct` and lose the registered code).

## The shared evaluation contract (how "does it work" is decided)

Every family is judged identically, so parameter debates end in
measurements, not taste:

- Per-cell measurement on each code's own full history: a cell is one
  (code, sub signal, trend[, regime], action) tuple; a strategy IS
  its delay-0 profile (the trigger is each qualifying episode's FIRST
  day).
- The profitability metric is the FIXED forward blend `dir_ave` (next
  0.10 / 3d 0.15 / 5d 0.50 / 10d 0.15 / 20d 0.10); the gate is the
  sign-aligned mean clearing the side's bar at the sample floor.
- One signal per EPISODE, never per day: qualifying runs merge, and a
  run only ends after MORE THAN 5 consecutive trading days out of band
  (K=5, `analysis.trends.episodes.REENTRY_EXIT_DAYS`) on the code's
  OWN traded days. The K discovery: the deep-tail band's mean
  INVERTED (+1.47% → −1.39%) without absorbing, because 18.1% of
  inter-day gaps were holiday closures — the "reversion" was a
  re-entry artifact. K swept over {0,1,2,3,5,8,10}; 5 is past the
  knee.
- TREND-AWARE absorb (mov_rsi only, 2026-10-15): the K window merges
  only SAME-trend re-entries. Measured A/B (index force rebuild): +6
  episodes all in extreme-trend cells; 4 of 5 changed buy cells
  IMPROVED dir_ave (000683 1pct bottom 2.58→3.11%, 000991
  1.20→1.67%); the canonical rescued event: 000001's 2026-01
  exhaustion absorbed into a rise-trend cell that fails the sell gate
  — trend-aware it fires 2026-01-13 in the top cell. bollinger /
  momentum keep the plain absorb until their own A/B is measured.
- Confidence = the cell's measured dir_ave (base) scaled by breach
  depth (capped 2×) and by the STARVATION SCALE min(n / floor, 1)
  (2026-10-19 — under-floor cells trade at reduced confidence) —
  never a fitted curve; the deeper the pierce, the stronger the
  claim, up to the family's depth normalizer.
- STARVED CELLS TRADE (2026-10-19; retiring the 2026-10-16 wait
  record): a cell with episodes below the sample floor emits its REAL
  action at the starvation scale min(n / floor, 1) of the confidence
  (gate.starved + gate.conf_scale on the performance snapshot). The
  monotone guarantee for extreme events survives in a trading form:
  nested carving assigns a deep breach to its DEEPEST claim, and
  those deepest-claim cells starve exactly at the extreme corners
  where the events land (the 2024-09-30 / 2026-10-15 studies, and
  000001's 2025-04-08 tariff-crash wait rows that prompted the
  change) — the record is now a REDUCED-CONFIDENCE trading row, not a
  not-trading-yet wait. Measured-out cells (dir_ave below the bar,
  any n) emit no TRADING rows — since 2026-11-16 (user-directed,
  engines/reject.py — a module separate from the positive path) a
  cell whose best candidate measured a NEGATIVE dir_ave emits the
  REJECT tier: its real action at NEGATIVE confidence = "do NOT take
  this action at this price", never the inverse action (a negative
  SELL means do-not-sell, not buy) — SINCE 2026-11-18 (user-directed
  "only reject on high confidence, there should be very few no action
  than action") only when the mean is DEEPLY negative: strictly below
  REJECT_DIR_AVE_MAX (−2.0%, 8× the buy gate bar in the adverse
  direction — at that bar ~38% of the hairline-era 11-16 rejects
  would qualify, ≈8% of the action-rule count, recorded confidences
  ≈ −150..−600bp); the band [the reject bar, the gate bar) stays
  silent — unproven or not strongly negative, never rejected. SINCE
  2026-11-18 (user-directed)
  the tier carries the SIGNAL-CLUSTER PROBATION (config
  REJECT_FIRST_APPEARANCE_DAYS = 20, the whole decision in
  RejectEval.select): a cell whose SYSTEM BIRTH — its first-ever
  history_signal_performance snapshot, the never-purged record of
  when the cell first measured anything — falls within the past 20
  of the code's own traded rows before the frame horizon is still
  fresh and does NOT reject yet (NO BUY / NO SELL suppressed alike —
  "no sell" is the SELL-side reject rendering, not a separate tier;
  the in-frame first-trigger age needs no guard, the full-20d-forward
  measurement requirement already implies it).
  Reject semantics per family:
  docs/negative_confidence_reject_study_2026-11-16.md.
- THE POOLED STARVATION RETREAT (2026-10-19, later the same day —
  the per-cell retreat one level up): the pooled tier's n ≥ 10 floor
  stopped BLOCKING too. The statistics legs (the 0.25% bar, t ≥ 1,
  the measurable-year sign majority) stay VERDICT legs; n between
  POOLED_TRADE_FLOOR (3) and POOLED_MIN_N (10) TRADES at the pooled
  completeness scale min(n / 10, 1), folded into the same
  gate.conf_scale the live tier already applies (pooled.starved +
  pooled.conf_scale on the snapshot). What prompted it: the
  2026-10-19 loosening rebuild measured ow_put buy n=7 +6.17% t=3.96
  and ovix_spike n=9 +3.33% t=4.55 — both REJECTED on n alone while
  statistically significant. Below the trade floor the side still
  emits nothing (the etf ovix_spike_hivol n=1 is the honest example).

## The market-regime layer (stats.market_regimes)

Four per-code states from the code's OWN trailing history: return-based
EWMA(span=20) vol z-score and log-amount z-score over trailing 255
days, SHIFTED one row (no look-ahead), bars 1.0/1.0: calm 0 (~71%),
hot 1 (vol AND amount — stress), panic 2 (vol without volume — the
unwind), quiet 3 (volume without movement — accumulation); 4 'all' is
the POOLED stamp, never a regime row.

The premise (`docs/market_regimes_study.md`): sign-aligned reversal
after tail breaches is 5-9× stronger in hot/panic than calm/quiet.
Regimes are SPLITS, never weights (regime-weighted orderings measured
WORSE than equal — double-counting). Usage: mov_rsi, bollinger and
momentum keep the regime split; ma_cross went regime-free 2026-10-12
(per-regime cells thin and sign-flippy); the options families pool
(trend 4 / regime 4) for sparsity. Days with no regime row default
calm — a stale build silently reads as calm. (The 2026-10-15
regime-join double-conversion bug stamped every cell calm for the
whole early rules era; fixed + rebuilt — mov_rsi 58 → 25 cells and
non-calm populations finally measured separately.)

## mov_rsi — the RSI percentile family

A BUY fires when Wilder RSI(W) falls below the code's OWN bottom
1/2/3% tail quantile over the trailing 10y — the capitulation; a SELL
when it exceeds the top tail — the exhaustion exit. Bars are
PER-CODE ADAPTIVE percentile quantiles (never fixed 30/70 — the
2026-10-05 fixed-band attempt collapsed occurrence 35,868 → 3,370).
The entry grid `RSI_ENTRY_WINDOWS = (14, 10, 6)` (2026-10-16):

- **14** the Wilder classic — convention, kept.
- **10** the measured best buy window (2026-10-15 window study,
  temp_scripts/rsi_window_study/: rsi10_1pct +1.91% @72.2% pooled,
  positive 8/10 codes, 5/6 years).
- **6** the study's runner-up, added 2026-10-16 after the rules-era
  reproduction (temp_scripts/subrule_candidates_study.py: rsi6_1pct
  buy pooled +1.78% @71.2 — the study's own number — with
  gate-passing buy cells at every tail pct; mov_rsi 25 → 37 cells,
  113 → 167 events).
- rsi3 was measured for the SELL side (the threshold era's "broadest
  sell coverage") and MEASURED OUT 2026-10-16: pooled −1.05% @50.7 —
  the passing cells ride a −5.46% top cell. Do not re-add without new
  evidence.
- Sell side pooled NEGATIVE for every window (the asymmetry again) —
  sells survive only as per-cell exit-timing populations.

The population is the whole tail EPISODE (a code enters shallow and
burrows deep). Live: a STATE family — keeps flagging while the breach
persists, against the stored adaptive bar. An ohlcv-boost opt-in (the
day-0 anatomy trust score); its sides fail the ship gates honestly —
the 2026-10-16 run: bottom FAIL gates, top FAIL gates, `ohlcv_boost_
conf` all NULL.

## boll_std — the Bollinger fixed-σ family

A BUY fires when the close's σ-depth z = (price − SMA_W)/σ_W pierces
−k; a SELL at +k. Window 20 ONLY in the rules era (sub types
boll20_{2,2.5,3}std, `BOLL_KS`); population σ (ddof=0) matches
charting convention; z already IS the Gaussian depth score
(Φ⁻¹(1−q) == |z|), so no percentile layer.

- STRUCTURAL FACT (measured 2026-10-16): a W=5 band can NEVER breach
  2σ with population σ — max |z| over an n-point window is
  (n−1)/√n = 1.79 for n=5. boll5 is untriggerable at k ≥ 2 by
  construction; do not re-add without changing the σ convention.
- Squeeze → breakout (the audit's candidate future rule) was MEASURED
  OUT 2026-10-16: downside breakout after bandwidth compression
  pooled −0.15% (compression → breakdown CONTINUES here, not a
  reversal).
- PROPOSED (2026-10-16, pending): `boll60_2p5std` buy — pooled
  +1.96% @67.1% — John Bollinger's own "scale k with the window"
  rule (2σ at 20, 2.5σ at 60) made systematic; sell side at W60
  pooled negative. See docs/sub_rules_proposal_2026-10-16.md.
- Confidence scales 0.25 per σ of breach depth. Entry-style
  (SUDDEN/RE-ENTER) semantics ride the episode layer; no curve tier
  since 2026-10-14 (measured monotonicity was weak — re-adding
  requires new measurements, not a design argument).

## ma_cross — the price-vs-MA event family

NOT a golden cross / death cross (published MA-over-MA backtests run
mixed-to-negative). "Cross" = PRICE crossing back over a SINGLE MA,
conditioned and gated. Three entries (regime-free, trend split):

- **ma20_cross / ma60_cross** (buy): the first close back ABOVE the
  MA conditioned on the CROSS EXCESS — the signed discount at the
  last below-day; the engine picks the per-(code, trend) bar from
  {1, 2, 3}% (self-adaptive). Current evidence: cross20 pooled
  +2.06%, cross60 +1.92%.
- **ma20_retest** (sell): an MA breakdown closing a re-test rally
  whose above-episode started within 20 traded days of the previous
  episode's end — the failed rally / double top. 25 cells, pooled
  +0.08% (cells pass individually; exit-timing).
- **ma120_gap / ma255_gap** (buy ONLY): the raw-gap band breach below
  the MA at {3, 5, 8}% (gdepth). NO top side — deep above the MA is
  momentum. Pooled +1.97% / +2.28%.
- EMA twins (ex/eretest/ed/eg of the threshold era) were re-measured
  2026-10-16 and MEASURED OUT: SMA dominates at every kind under the
  rules-era cells (EMA cross pooled +0.32/+0.33% vs SMA +2.06/+1.92;
  EMA gdepth +0.52/+0.75 vs SMA +1.97/+2.28). The fetched egap
  columns may ride the frame, but no EMA rule graduates.
- PROPOSED (2026-10-16): `ma60_retest` sell (+0.40% @59.3%, 19 cells
  — the threshold-era dn60 +0.91% directionally reproduces) and
  `ma120/255_deep_turn` buy (the first up-day after a −8/−12% gap
  below the MA — the dropped deep-discount turn; −12% at MA120 pooled
  +1.37% @57.8%, 9 cells; complements gdepth's breach with the
  reclaim timing).
- is_typical = the trigger's excursion is an UNINTERRUPTED run so far
  — the whipsaw split; ALL conditioning is trigger-time-observable
  (episode FINAL sizes are hindsight and never condition anything).

## options_wall — the VRP-gated OI-wall family (REMOVED 2026-12-09)

"Dominant OI walls repel spot": the chain-dominant wall per side from
`analysis.options_walls`; a close MEANINGFULLY past a wall is a
reversion trade back toward it. Universe: the options underlyings
(000300/000016/000852 + SZSE ETFs; SSE ETFs excluded — accumulated-
volume OI). Rules era: breach-only (K=0 strict consecutive-day
episodes; pooled cells; confidence FLAT).

The SPARSITY FACT (2026-10-19 study, docs/
options_wall_sparsity_study_2026-10-19.md): the bar is the dominant
OI zone's OUTER edge, which sits median ~12% from spot (the zones
chain sparse deep strikes; the OI mass/center sits ~3% away) — only
~1.2% of days breach it at all, and that rare population IS the
edge. Density attempts measured OUT the same day: the nearest-
expiry dominant pick (1 gated pass), zone-entry at the near edge
(89% of days, +0.03%), and walls-as-STRIKES (max-OI and gamma×OI
picks from stats.options_greeks — 229/341 gated events at
+0.16%/+0.04%, far below the bar; SpotGamma-style strike walls are
proximate and EDGELESS here — the deep zone-edge breach is the
reversion event, matching the dealer-hedging story where a raw wall
breach otherwise ACCELERATES).

- **ow_put_025pct** (buy): close ≤ put_wall_low × (1 − width),
  VRP-GATED — vrp_ratio (implied vol30 vs rolling-20d realized)
  beyond its own trailing-255d percentile bar (the bar: 0.80 → 0.70
  → 0.60 across 2026-10-19's two steps; p50 halves the edge — do
  not go lower). The width collapsed to the SINGLE 0.10% (the
  {0.25, 0.10} grid measured a no-op — breach-day counts identical;
  the sub_type NAME's 025 is historical label vocabulary). The
  bar's warmup is the SHORT min_periods=120, not the 255d window —
  the full-window warmup erased whole codes (000016's entire put
  population sat in it). Current rebuild (2026-10-19, index): TWO
  trading cells — 000852 n=8 +5.44% hit 100% (the 2024-07/09
  window), 000016 n=8 +0.56% hit 75% (2023-12/2024-01) — pooled
  n=16 t=3.07 at FULL pooled confidence (the starvation scale is
  gone, n ≥ 10). The VRP-fail twin (`_rej`, wait) records the
  falling-knife population (+0.74% @40% — no edge ungated).
- **ow_call_025pct** (sell, ungated): close ≥ call_wall_high ×
  (1 + width) — exit timing. Index n=13 pooled +1.29% t=1.29
  (000300 n=10 + 000016 n=3).
- MEASURED OUT 2026-10-16: the put-wall CENTER approach
  (`ow_put_center_vrp`) — its threshold-era edge (n=68 @72.1% +1.31)
  is GONE on the current wall population (+0.09% @44.7; the ungated
  twin −0.01%). The call approach rally needs etf scope to evaluate
  (its threshold-era population was 84% one ETF, 159919).
- UNIVERSE GROWTH (P2) is source-blocked: the SZSE trend service
  only serves from 2025-07-01 (the 4 ETF codes' whole history);
  backfilling needs SZSE's historical-archive endpoint or a vendor.

## options_vix — the vol-spike-in-fear-regime family (REMOVED 2026-12-09)

BUY THE PANIC, conditionally. Axes: corr20 (the PUBLISHED 20-session
corr of spot log-return vs vol log-change, linearly interpolated
per code onto every session IN-ENGINE — signal and UI read ONE
series), slope5 (5-day vol slope), z252 (vol level z), on the repo's
own 30d implied-vol index. The premise: corr alone ≈ baseline, spike
alone weak — the INTERACTION is the edge.

- **ovix_spike** (buy): corr20 < −0.75 & slope5 > +10% — the bar
  LOOSENED 2026-10-19 from −0.80 (the measured ovix_spike_wide
  coverage play graduated into the main bar: pooled n=21 +1.17% @
  the 2026-10-16 study; the 000852 Feb-2024 crisis bottomed −0.74,
  just past the old bar). Cell (000852, index): n=6 +4.26% hit 100%
  at the pooled starvation ×0.9 (pooled n=9 t=4.55).
- **ovix_spike_hivol** (buy): spike & z252 > 1 — the interaction at
  its strongest (threshold era: +3.74% @83% fwd20). Cell: n=5
  +4.12% hit 100% at ×0.6 (pooled n=6 t=4.17).
- **ovix_panic_peak** (buy, 2026-10-15): the vol30 VALUE SPACE — vol
  > prior 120-session max × 1.05 & slope5 > +10% & spot below its
  5-session-ago close. The diagnosis: in V-spike crises the corr axis
  stays moderate (000852 Feb-2024 interp corr bottomed −0.74), and
  the K=8 absorb fires level conditions at crisis ONSET — the PEAK
  never gets its own marker; the escalation margin re-arms at the NEW
  extreme, and the downside leg separates fear from upside euphoria
  (the 2024-10-08 stimulus top excluded). Cells: 000852 n=5 +4.85%
  @80, 000300 n=4 +2.32% @75.
- **ovix_euphoria_peak** (sell, 2026-10-19): the panic-peak MIRROR —
  the same escalation bar with spot ABOVE its 5-sessions-ago close,
  the blow-off-top exit the buy legs deliberately exclude. The
  2026-10-19 off-spike study (temp_scripts/ovix_off_spike_study.py +
  ovix_grid_study.py) measured the mirror honestly: euphoria tops
  mostly CONTINUE (000016/000300 euphoria cells measured out — the
  asymmetry holding on the mirror side), and the leg trades only
  where the blow-off actually rolled over — 000852 2024-10-08 n=1
  +8.15% hit 100% at the starvation ×0.5 (sells never pooled-gated).
  The same study MEASURED OUT the candidate bar grids: corr
  {−0.75,−0.70} × slope-window {5,3} on spike/hivol/peak added ZERO
  events (the missed spikes fail both legs or have no measured
  edge), and the atr slope3 grid LOST 9 net events on
  precision-noise winner flips — do not re-add without new
  measurements.
- **ovix_atr_break** (buy, 2026-10-16): the spot day-return in
  close-to-close ATR units past the self-adaptive {1.5, 2, 2.5, 3}
  bar (k=1.5 added 2026-10-19 — the gate + pooled tier still judge
  it; the measured 2026-10-15 class fired at −2.51 ATR) while vol
  slope5 fires — the fast repricing from a LOW base (corr −0.60..
  −0.72 vs the −0.75 bar, vol −17..−28% below its 120d max, slope5
  +28%). Fired 2026-10-15 on 000852 (−2.51 ATR); crisis-leg history
  2024-10-09, 2025-04-07, 2026-02-02, 2026-03-23. Index: 45 events /
  3 cells (the winners stayed deep — the K=8 absorb merges the
  shallower runs).
- **ovix_fear_unwind** (sell): corr20 crosses back above −0.5 with a
  40-session deep-fear witness (corr min < the −0.75 bar) — exit
  timing. The 2026-10-19 index rebuild MEASURED IT OUT at the cell
  gate (the eased witness re-populated it below the 0 bar); the etf
  cells carry it (2 cells / 7 events).
- MEASURED OUT 2026-10-16: `ovix_rollover` (+0.48% @n=12 vs the
  threshold-era +2.32% @73 — the published-corr interpolation changed
  this population's character; 0 passing cells). ovix_spike_wide is
  RETIRED AS A NAME (2026-10-19): its −0.75 widening IS the main bar.
- Exits ride every rule doc: primary exit corr20 ≥ −0.5; a −8% stop
  halves the win rate — tight stops are HARMFUL here; max hold 60.
- OVIX_REENTRY_EXIT_DAYS = 8 (crisis regimes fire daily). Pooled,
  no curve, confidence FLAT, NOT live-wired.

## momentum — the log-return momentum family (2026-10-15)

A BUY fires when a lookback axis's LOG-RETURN ln(1 + momentum) falls
below the code's OWN bottom 1/2/3% tail quantile over the trailing
10y — the cumulative-crash capitulation; a SELL when it exceeds the
top tail — the run-up exhaustion exit. Self-adaptive at TWO levels:

- The LOOKBACKS are vol-adaptive upstream (`analysis.mov_ave_momentum`
  picks short/mid/long n per (code, regime) by equal-expected-move
  targeting) alongside the fixed 5/20d anchors — five axes:
  mom5 / mom20 / momshort / mommid / momlong.
- The BARS are per-code trailing percentile quantiles of the axis's
  OWN log-return; the confidence depth is normalized by the axis's
  OWN trailing sigma (a 5d and a 100d breach compare in sigma units).

The log transform is the enabler: raw ROC is bounded below (−100%) /
unbounded above, so percentile tails in raw space are dominated by
that asymmetry; ln(1 + momentum) is the symmetric additive space
where a trailing quantile tracks the code's own volatility level.
Plain K=5 absorb (trend-aware splitting is a measured A/B away, the
boll_std precedent). First builds (2026-10-15/16, index scope): 59
cells / 238 events; bottom-trend buys pooled +2.01% (16 cells),
fall-trend buys +1.35% (7 cells), and the strongest sells are
top-trend exits (pooled +2.94%, 19 cells). Two honest flags: `momshort` ≈ `mom5` (the vol-adaptive short
lookback sits at 5 days for the study indices — the two sub signal
types emit near-identical cells; upstream decides); the classic
cross-axis dip-in-uptrend (short-axis tail conditioned on long-axis
sign) measured +3.05% BUT its falling-knife control measured +2.61% —
the conditioning adds almost nothing and cells starve below the
floor. Revisit when the population doubles.

## hedge_pairs — the fresh typical trio (2026-10-24)

The PORTFOLIO family, re-implemented from scratch (user-directed:
"most typical negative correlation two curve and one broadmarket
solution, typical and simple; do not reference old demised logic, but
do check asymmetry of buy sell actions"). The prior sub inventory
(5812-5827 — washes, cross-washes, coordination widenings, harvest,
tilts, stops) is DEMISED; its labels stay in static.label_dim for
old-history decode only, and its honest negatives STAND (ratio-z mean
reversion measured negative per-open under every stop rule; leg
Donchian ROOF breakouts, naked Donchian-on-ratio, portfolio gdepth,
the knife state all measured out — do not re-add without new
evidence).

THE TYPICAL SOLUTION on the trio structure: TWO negatively-correlated
leg curves + ONE broad-market curve (000300). THE UNIVERSE (widened
2026-11-07, user-directed "for hedge pairs add all industries (would
have (n ** 2) / 2 pairs of n industries)"): ALL INDUSTRY PAIRS —
every unordered pair of the pool-'all' industry composites (106 →
5,565 pairs), each riding its freshest offsets reading as NULLABLE
metadata (the scored-disjoint era — trailing 255d opposite score >
0.5, greedy one-pair-per-industry — is retired; the measured gate
self-picks the tradable pairs on evidence, so a positively-correlated
pair's washes simply measure out), the PINNED showcase
DIV_GENERAL~TECH_GENERAL — the page's default 红利 vs 科技 — first.
The construction is the classic:
inverse-vol weights over the 60d return window, lagged one row,
long-long; pair value = 100·exp(cumsum(log1p(w_a·r_a + w_b·r_b))) —
the response axis AND the audited benefit gauge.

- **hp_entry_trio** (BUY, 5828): all THREE curves in their own
  Wilder-RSI(14) capitulation tails the SAME day (each vs its own
  per-code adaptive trailing-2550d percentile bar — the mov_rsi
  convention verbatim; the candidate grid HP_LEG_TAIL_PCTS holds
  AT-LEAST populations, the per-cell winner picks the tail and records
  it on rule_params.bar_def.tail_pct). The grid WIDENED 2026-10-25
  (user-directed "tails 1/2/3% is too strict, update that portfolio
  can self pick up rsi as well"): {1,2,3} → {1,2,3,5,10}. The same
  day, LOOSENED TO A FREQUENCY FLOOR (user-directed "the signals are
  too rare, loosen it to at least once per year", study
  temp_scripts/trio_freq_study.py): the grid gained 15/20 (25/30
  measured out at pooled +0.24%/+0.14% — the honest negative stands),
  the candidates became AT-LEAST populations (the per-curve tail
  conditions are MONOTONE — a deeper wash also satisfies a shallower
  bar — so the cell's bar is its winner's tail percentile and the
  deeper days fire inside it with more confidence; the old nested
  carve would have dropped a pair's deepest washes from its own
  shallow-winner cell), and run_cells gained the FREQUENCY-FLOOR
  winner policy (config HP_MIN_EVENTS_PER_YEAR = 1.0): each pair's
  bar = the DEEPEST gate-passing tail meeting >=1 trigger/yr over the
  pair's own horizon — the best-dir_ave winner (always the deepest
  tail) left 41/48 pairs under 1 event/yr, the floor policy puts all
  48 at >=1/yr with the pooled verdict passing (n=501, +1.50%,
  t=10.5, 6/6 measurable years positive); the best-dir_ave winner
  stays the fallback when no tail reaches the floor. The same day,
  the RSI WINDOW GRID, then the BOTH-WINDOWS UNION (user-directed
  "also add rsi10 as trigger as well" → "ensure rsi10 be shown up" →
  "both rsi10 and rsi14 are under the same trio wash rule sub type
  ... rsi14 have three cell signals, but also rsi10 another three
  cell signals"): the candidates span WINDOW x TAIL —
  HP_LEG_RSI_WINDOWS (10, 14) — and the winner-takes-all across
  windows was REPLACED by the per-window tail pre-selection
  (_pick_window_tails: the deepest at-least tail meeting the
  frequency floor under the loose gate per window, the best-dir_ave
  fallback) with the CELL's population the UNION of both windows'
  picks — a day fires when EITHER window's trio resonates (the
  primary RSI(10) takes precedence on overlap; the K-absorb merges
  same-wash episodes across windows); the emitted bar_def carries
  BOTH windows' picks (bar_def.windows [{window, tail_pct}, ...] —
  the UI's trio bar decoder renders both; the recorded signal is the
  triggering window's own rsi_mean; the event witnesses DETECT the
  event's own window and ride it on the payload). The same day, the
  LOOSE GATE (user-directed "loosen the gate, only obviously bad
  signals should get rejected"): the family's OWN evidence bars
  HP_GATE_DIR_AVE_MIN / HP_POOLED_DIR_AVE_MIN = 0 — a candidate is
  measured out ONLY when its measured forward mean is negative, and
  the pooled verdict keeps its STATISTICS legs (t >= 1 + the
  expanding-year sign majority) with the mean bar at "not negative";
  the global 0.25% bars stay the standalone families' discipline
  (run_cells gained gate_min / pooled_dir_ave_min overrides). The
  market-wide
  wash bought THROUGH the pair — the negative covariance is the hedge.
  Recorded value = rsi_mean vs the trio bar mean; depth in RSI points
  /10. The portfolio rule_params also carry a top-level NAME
  ("trio wash", config HP_PORTFOLIO_NAME — user-directed the same
  day). First index rebuild: 48 cells / 129 events / 120 measurable
  episodes, avg dir_ave +4.82% @94.7% hit — the pooled member stats
  t-stat 2.2-4.1 per pair. The widening's own rebuild (2026-10-25,
  index --force): 48 cells / 128 events; winners 26× tail1 / 12×
  tail2 / 7× tail3 / 3× tail5, NO tail10 (the dilute wash never beats
  a deeper tail's dir_ave — the self-pick kept the edge where it
  lives); the blow-off mirror (check-only) densified 27→37 cells /
  33→98 events, still discarded.
- **the blow-off mirror** (hp_exit_trio, 5829 — CHECK-ONLY, never
  shipped; user-directed "just one as a start"): all three curves at
  their RSI exhaustion tails, measured through the same candidate
  machinery every run with the rows DISCARDED (one logged asymmetry
  record). The measurement: 27 cells / 33 events / +1.90% —
  STRUCTURALLY THINNER than the buy (a quarter of the episodes), the
  pair-level continuation finding reproduced ("tops continue"). Do
  not source coordinated sells without new evidence — twice measured
  now.
- MEMBERS (SIMPLIFIED 2026-10-24, user-directed): the TRIGGERED
  portfolio signal sets its own cell-level member records — one
  WITNESS per curve at the curve's OWN day (its deepest-alive RSI-tail
  breach run start, RSI vs its own bar, the tail it sits at), each
  carrying the curve's PER-ROLE sub type since 2026-10-25
  (user-directed "diff legs or roles should have diff sub types"):
  hp_rsi_witness_mkt 5831 / _leg_a 5832 / _leg_b 5833 — payload-only
  labels, no rule rows behind them (the shared hp_rsi_witness 5830
  decodes old rows). NO sourcing from the mov_rsi tier,
  no component-code rule rows, cell_signals empty (every member is a
  pair-frame record); the group ids = the pair's own orchestrating
  rows. The same day, the STORED RULE CONDITIONS (user-directed "add
  Rule condition in Rule params ... all UI data must be sourced from
  DB"): the portfolio rule_params.subs.hp_entry_trio carries the sub's
  plain-language `condition` line + the per-witness `cell_signals`
  records KEYED BY RSI WINDOW ({rsi10: [...], rsi14: [...]} — each
  record {sub_type, code, role, condition, bar}; user-directed "rsi10
  and rsi14 should be part of key field rather than merged inside a
  lengthy description for better search") — engine-written,
  the UI parses them verbatim (the cell-signals table and the roster
  trigger line no longer compose prose from the fragments; documented
  in the 03_portfolio_signal_rules.sql header grammar).
- THE BENEFIT AUDIT (history_portfolio_signal_performance): the
  pair value's own max drawdown vs each leg's standalone — the first
  rebuild's gate-passing pairs sit +5.5..+12.9pp shallower than the
  MEAN leg (47/48 groups is_valid; the benefit-boost scale 1 + 0.25 ×
  min(benefit/5, 2) recorded, never a discount). The dd lens
  (forward worst-trough within 20 pair-days, clamped at 0) rides
  beside it.

## rf_break — the roof/floor breakout family (2026-10-16; ALL-BUY since 2026-10-26)

The turtle breakout on the repo's own roof/floor machinery: the
trigger is the close crossing the PRIOR day's level
(`analysis.mov_ave_spreads_roof_floor_estimates`) per the (METHOD,
WINDOW) grid — donchian (method 1, the window's max intraday high /
min low) and median (method 5, the NaN-skipping median of the five
estimate methods — the cross-method CONSENSUS level, smoother than
the raw wick extreme) x windows {60, 120, 255, 500}. WHY IT EXISTS
(the two event studies): 2024-09-30 and 2026-10-15 breached every
percentile bar massively but produced no signals — the (top, hot)
sell cells and (bottom, calm) buy cells starve at exactly the extreme
corners where these events land, while options_wall's FIXED
0.25%-past-the-wall bar caught the same days. A STRUCTURAL bar cannot
thin out the way a trailing percentile does.

**THE 2026-10-26 LEGACY CLEANUP (user-directed "remove roof for buy,
floor for sell decisions, but totally replace with the above
findings")**: the CATCH-ALL sub types are RETIRED (labels 5600-5633
decode-only now) — the any-breach roof BUY (diluted ~2x by the
shallow band; 78 cells / 628 events in the last catch-all build) and
the any-breach floor SELL (measured sign-flipping by level
agreement — see the gap study below; 35 cells / 237 events after the
inversion fix). The family is ALL-BUY (the gdepth/deep precedent —
no sell rides it). The inventory:

- **rf{W}{infix}_roof_deep BUY** — the depth-gated continuation past
  the self-adaptive k bar from RF_ROOF_DEEP_BARS {1,2,3}% (the
  depth-split study's monotone-UP gradient; rf255_med catch-all
  +0.90% vs deep2 +2.00% @65.6 hit). The depth-split graduates
  shipped 2026-10-26 morning.
- **rf{W}{infix}_floor_deep BUY** — the capitulation V-bottom past
  RF_FLOOR_DEEP_BARS {2,3,5}% (the deeper below the consensus floor
  the harder the forward bounce; rf500_med deep5 forward +4.66% @85%
  up-rate; the crash-era events 2024-02-02/05, 2025-04-07,
  2026-10-15). Measured GAP-AGNOSTIC (twice — flat across both
  solidity axes; the washout works regardless of level agreement).
- **rf{W}_floor_bounce BUY** (5680-5683) — the two-method gap
  study's graduate: the close breaks the prior day's MEDIAN
  consensus floor while the DONCHIAN wick floor still holds below —
  the consensus-broken / wick-intact dip, wick-bounded by
  construction. Measured at ALL FOUR windows (t 3.0-4.5, hit 57-67%:
  W60 +1.51% n=164, W120 +1.54% n=104, W255 +2.50% n=66, W500
  +2.64% n=42); the mirrored sell measures −1.5..−2.6 everywhere.
  The controlled-dip twin of floor_deep's washout — the two floor
  buys tile the whole breach range, and the structural
  wick-intact condition is what the depth study's numeric shallow
  band could not express. Rebuild: 32 cells / 317 events, every
  cell positive (+0.43..+7.59%), all in fall-trend cells.
- **NO cross-window carving** — the carve-out variant (deepest
  window claims the day) was measured FIRST and STARVED the mid
  windows: the 255d cells lost their strongest days to the 500d
  claim and fell below the gate floor, and the 2024-09-30 events
  VANISHED with them. The windows are different claim strengths (a
  new 60d high and the simultaneous new 255d high are different
  facts); each fires its own sub type.
- **THE DEPTH-SPLIT STUDY (2026-10-26, user-hypothesized
  "shallow touch of the roof sells the valuation top, deep breach buys
  the regime change; floor mirrored" — temp_scripts/
  rf_depth_split_study.py): REFUTED in both shallow legs, CONFIRMED
  and SHARPENED in both deep legs — with the floor's deep leg
  REVERSED.** Measured on the directional breach depth per
  (method, window), production contract, all 10 indices:
  (1) roof SHALLOW (≤0.5..3% beyond the level) is NOT a sell —
  pool% negative for the sell at every k (forward +0.5..+1.4%:
  shallow roof breaches drift UP; the roof is anchoring support, not
  resistance — George-Hwang 52-week-high underreaction); roof
  approach-without-crossing measures the same (no sell edge).
  (2) roof DEEP (>1-2%) IS the stronger buy — the depth gradient is
  monotone UP (rf255_med: catch-all +0.90% vs deep2 +2.00% @65.6
  hit; consistent across all 8 method×window sections) — SHIPPED
  the same day as the rf{W}{infix}_roof_deep sub types (user-
  directed): BUY past the self-adaptive k bar from
  RF_ROOF_DEEP_BARS {1,2,3}%, the ma_cross gdepth precedent; the
  catch-all cells stay (different claim strengths).
  (3) floor SHALLOW (≤k below the level) has NO bounce edge
  (pool% −0.83..+1.32, ~50% hit — the hypothesized floor-buy is
  flat).
  (4) floor DEEP measures EXACTLY BACKWARDS vs the hypothesis: the
  deeper below the prior floor, the harder the forward bounce
  (rf500_med_floor_deep5 sell pool −4.66% = forward +4.66% @85%
  up-rate; the gradient worsens monotonically with depth in all 8
  sections) — the deep consensus-floor breakdown is the CAPITULATION
  V-BOTTOM (the falling knife reverses at depth; the fall-trend
  mid-band floor SELL cells stood as exit timing until the same
  day's legacy cleanup retired them).
  SHIPPED the same day as the rf{W}{infix}_floor_deep sub types
  (user-directed): the capitulation BUY past the self-adaptive k
  bar from RF_FLOOR_DEEP_BARS {2,3,5}%. First deep rebuild (index,
  --force): 276 cells / 1,955 events (the deep legs added 175 cells
  / 857 events); 15 of the 16 deep sub types emit — donchian
  rf255_roof_deep POOLED-REJECTED honestly (n=95, +1.71%, t=2.83,
  but 3/6 years positive — the year-majority leg), the floor_deep
  cells carry the washout class (best cells ~+5.23%; the crash-era
  events land 2024-02-02/05, 2025-04-07 — 931160 fired five
  floor_deep buys on the tariff-crash day — and 2026-10-15).
  The shallow legs of the hypothesis (roof-touch sell,
  floor-touch buy) MEASURED OUT — roof breaches drift up at
  every depth, floor touches carry no bounce edge (the numeric
  shallow band, that is — the gap study's structural wick-intact
  condition below IS the bounce). The prompt case
  000001@2026-05-13 (+0.264%) sits in the
  shallow tier at every grid k — right call that day, systematic
  loser across the population.
- **THE SOLID/WEAK STUDIES (2026-10-26, user-directed; temp_scripts/
  rf_solid_weak_study.py + rf_gap_study.py)**: whether the breached
  level's AGREEMENT carries information. First axis — the five
  methods' dispersion (relative terciles; the absolute spread scales
  with the window, medians 7-25%): floor sells split cleanly (tight
  tier +0.65% sell-aligned vs wide tier −1.31% POOLED, wide tier
  negative in 8/8 method×window sections — the unconditioned floor
  sell mixes exit edge and bounce) and roof_deep dilutes on wide
  gaps (2.26 vs 1.48 pooled); roof catch-alls and floor_deep FLAT.
  Second axis (user-directed "only need to care about donchian and
  median") — the |donchian − median| gap on the engine's own frame:
  the floor findings REPRODUCE (med floor sell tight −0.07 vs wide
  −2.06 @35.9; 8/8 again), and the CONFIRMATION MATRIX found the
  floor_bounce graduate above (medonly: consensus broken / wick
  intact bounces, t>3 at all windows; dononly — wick broken /
  consensus intact — too thin, n=4-42, honest negative). These
  findings are WHY the catch-alls were retired rather than
  re-conditioned: the pooled verdicts flip by level agreement, and
  the buy legs own the reversion. THE ROOF-SELL FOLLOW-UP (same day,
  user-directed "also study for sell signal as well for roof to
  sell, on weak roof no action"; temp_scripts/
  rf_roof_sell_study.py): MEASURED OUT COMPLETELY — every sell
  variant (any breach / shallow ≤1,2% / approach-within-1,2% below)
  x every tier x both methods pools NEGATIVE sell-aligned
  (t −0.8..−6.0), and the SOLID tier — the hypothesized sellable
  roof — is the STRONGEST up-drift (don_any_tight forward +1.13%
  pooled, t=−5.36): a tight-agreement roof is anchoring SUPPORT,
  not resistance; the roof side is purely the buy side. The wide
  tier's rare positive pockets (W120/W255 donchian any_wide +1.2/
  +1.1 @n≈40) pool to t=0.2 — noise, and the weak tier is no-action
  by the hypothesis's own rule. Do not re-add a roof sell without
  new evidence.
- The trigger day's own level never sets its own bar (shift 1);
  regime-free with a trend split (the ma_cross precedent — and both
  studies' starving corners were regime artifacts).
- **THE ROOF SIDE SCALE (2026-11-18, user-directed "roof break
  signals are reduced unless very confident"; the floor-bias study's
  product step — temp_scripts/rf_floor_bias_retest_squeeze_study.py +
  rf_roof_scale_study.py, docs/rf_floor_bias_retest_squeeze_study_
  2026-11-18.md)**: the FLOOR-BIAS CONFIRMATION (matched-depth
  floor/roof 1.24–1.35x at every band ≥1%, shipped pools +1.78% vs
  +1.39%, year majority 7/7 vs 3/6, floor monotone-UP with window
  while roof flat) implemented as the roof_deep legs' CONFIDENCE
  RECIPROCAL — every rf{W}{infix}_roof_deep history row rides
  ×RF_ROOF_CONF_SCALE (0.78) UNLESS its own breach pct sits inside
  RF_ROOF_CONF_ZONE [2, 5]% ("very confident": both studies' sweet
  band, (1,2] the weakest at +0.50/+1.25 and (2,3] the strongest at
  +1.66/+2.08). The >5% blow-off stays REDUCED (mixed evidence: the
  donchian plain pool −2.08 @22% hit n=18 does not reproduce on the
  cell winners +1.84 — conflict reads as caution, not an extra-low
  tier; the C3 0.5 blow-off tier MEASURED WORSE than baseline on the
  alignment study and is an honest negative). Per-trigger via the
  generic run_cells `conf_scale_fn` hook (positive trading rows only,
  REJECT rows keep their mirrored scale; `confidence_params`
  documents the constants on every roof rule's
  rule_params.confidence.side_scale), floor legs untouched at 1.0.
  Measured on the production cell winners: the zone scale improves
  confidence alignment (lift 1.596 vs 1.593, wasted mass 0.330 →
  0.327); flat-only (order-blind, lift unchanged) and the cell-t leg
  (+0.008 lift) rejected. The same study CONFIRMED the H2/H3
  negatives as design boundaries: no monotone retest premium on
  either side (the TWICE-TESTED floor is the weakest bucket +0.18 —
  fresh-level breaks are the strong class, +2.85/+2.04), and 120d
  narrowness measured BACKWARDS on the floor (wide-band floor breaks
  +2.44 @6/6 yrs vs narrow ≤0.6 −0.26 @1/6 — the bollinger
  squeeze-breakdown negative reproduced from the roof/floor
  machinery); the hypothesized strong corner (narrow + multi-tested
  floor) is the measured NEGATIVE pocket (−0.24 vs +1.61). Do not
  re-add retest-count or narrowness conditioning without new
  evidence.
- **THE PERSISTENCE + TREND CONFIRMATION (2026-11-18, user-directed
  "update the roof/floor break to as multiple days remained exceeded
  the bands and the upward/downward trend maintained")**: the break
  trigger is no longer the episode-first CROSS — the close must have
  REMAINED beyond the band for RF_BREAK_PERSIST_DAYS (3) CONSECUTIVE
  trading days of the window's own level (the signal day = the
  CONFIRMATION day the run reaches its Nth day; the episode
  K-absorb still dedupes re-qualifications), AND the code's own
  trend state must agree with the break direction
  (RF_BREAK_TREND_GATE: roof legs only on rise/top, floor legs only
  on fall/bottom — the trend gate is a POPULATION condition, so the
  family's cells only exist in the direction-matched trends). The
  candidate's own day condition (the deep k bar, the bounce's
  wick-intact guard) rides on the confirmation day; bar_def
  documents persist_days + trend_gate on every rule. The forward
  blend measures from the confirmation day — a built-in N−1-day
  delay vs the first cross, the confirmation's cost by design.
  First rebuild: 8,960 cells / 31,527 events (the confirmation
  honestly shrinks the 11,096 / 57,979 cross-semantics build).
  Implementation warning from the verification pass: the
  persistence mask multiplies grouped shifts of the RAW breach
  indicator — shifting the ACCUMULATED run computes an (N+1)-day
  window product instead of the N-day one (the first cut's bug,
  caught by the DB spot-check reconstructing breach runs from the
  estimates table).
- **THE DEPTH-UNIT FIX (2026-11-18, user-approved; caution-logged
  the same day)**: `cand.depth = br / _RF_DEPTH_UNIT` had divided a
  PERCENT breach by the FRACTION 0.02 since the 2026-10-16 first
  build — the depth term pinned at its cap 2.0 on EVERY rf row (any
  breach > 0.04%) and the deeper-pierce-stronger-claim invariant
  never varied. `_RF_DEPTH_UNIT = 2.0` (percent units) now; the
  whole family's confidences were re-priced by the same-day
  rebuild. Prior rf confidence records are void for depth-shape
  comparisons.
- **THE ROOF GAP GUARD (2026-11-18, user-directed "stop rf break
  signal if one day rise/drop is too large that the day opportunity
  is lost"; temp_scripts/rf_gap_guard_study.py)**: a roof_deep
  trigger is STOPPED when the max ONE-DAY rise over the
  confirmation window (the last RF_BREAK_PERSIST_DAYS traded days)
  reaches RF_BREAK_GAP_BAR_PCT (7%) — the move came from a single
  spent jump. Measured on the shipped persistence+trend population:
  trigger-day rises ≤7% all +1.45..+2.72% blend, the ≥7% class
  −1.41% @32.2% hit (the bar drops 974 triggers; kept +2.41% vs
  pool +2.19%). **ROOF-ONLY BY EVIDENCE — do not symmetrize**: the
  floor side measured the EXACT INVERSE, big-drop days monotone UP
  as the washout's edge ((5,7] +5.22 @88.8%, >7% +6.84 @98.2% hit;
  every exclusion bar makes the floor worse, kept +2.5..+3.0 vs
  dropped +5.1..+8.0) — the 2025-04-07 / 2026-10-15 capitulation
  events fire on exactly such days. Guard semantics: a mask-level
  exclusion, so the episode can re-fire once the huge day exits the
  3-day window (a fresh episode, the gate judges what survives);
  bar_def.gap_guard documents the constants on every roof rule.
  Final build: 8,958 rules / 30,365 events (the guard shaved ~1,162
  roof events); exhaustive leak check on the extreme-day dates
  (2024-09-30 / 2024-10-08 / 2025-04-07 / 2026-10-15): 164/164 roof
  events reconstruct under the bar, 0 leaks.

## The 2026-10-16 event-study additions to the existing families

- **ovix_atr_break** (options_vix, BUY): the spot day-return in
  close-to-close ATR units past the self-adaptive bar (now
  {1.5, 2, 2.5, 3} — k=1.5 added 2026-10-19) while vol slope5 fires —
  the 2026-10-15 class (fast repricing from a LOW base: corr −0.60..−0.72 vs
  the fear bar, vol −17..−28%
  below its 120d max vs the +5% bar, slope5 +28%). Fired 2026-10-15
  on 000852 (−2.51 ATR); crisis-leg history 2024-10-09, 2025-04-07,
  2026-02-02, 2026-03-23. 3 cells / 45 events at index scope (the
  winners stayed deep — see the options_vix section).
- **ma_breadth_thrust** (ma_cross, BUY): the Zweig thrust — the 10d
  EMA of adv/(adv+dec) over the sec_type's OWN universe from below
  0.40 to above 0.615 within 10 sessions. Fired 2024-09-24 (0.616 vs
  0.615 — the policy-rally day 1). 33 events 2020-2024.
- **ma_9to1_up / ma_9to1_dn** (ma_cross, BUY / SELL): the 9:1
  advance-decline days at the ≥50-code floor — up = the thrust
  companion, dn = the capitulation washout exit (fired 2026-09-24 at
  10.2:1 as the breakdown started, and the 2024-08-05/14 lows).
  362/589 events.
- **ohlcv boost turnover-climax axis**: the day's trading_amount /
  its 255d MA bucketed {0 normal, 1 ≥1.5x heavy, 2 ≥2.5x climax} as
  the 4th trust axis (beta_amt); bollinger + momentum + rf_break opt
  in. First build: bollinger's TOP side SHIPS (g1 +0.3bp, g2 2/3
  years); mov_rsi/momentum/rf sides honestly fail gates. SINCE
  2026-10-26 (user-directed "create shared pe and ohlcv logic") the
  same axis is ALSO the shared OHLCV-boost VARIANT gate
  (engines/_ohlcv_boost.OhlcvBoostGate, amt_climax >= HEAVY) — bollinger (both sides)
  and rf_break's deep legs emit turnover-confirmed variant rows on
  the is_ohlcv_boosted PK beside their plain rows, each judged
  independently by the measured gate; the PE-EXTREMES variant joined
  rf_break's floor legs (the rebound barbell) the same day.
- **the twins retirement (2026-10-16)**: the boost's only product is
  confidence, so the boost-twin history rows were replaced by the
  per-cell `signal_rules.ohlcv_boost_conf` column (the trust-weighted
  base sum(w·y)/sum(w), pct, NULL where the side boosted nothing) —
  shown next to the plain base in the rules panel. First stamping at
  index scope: bollinger top 26 cells (−0.94%..+3.40%); mov_rsi,
  momentum, rf_break all-NULL (gates/pool).

## rebound — the drop→rebound→resolution family (2026-10-26)

The ma-spread rebound study's graduates
(temp_scripts/ma_spread_rebound_study.py,
docs/ma_spread_rebound_study_2026-10-26.md) as rule cells, user-
directed ("implement above as a new signal family rebound, there
should be with and without pe"). A BIG DROP (close >= the depth
candidate below the trailing-Wd running max of close, shifted 1)
activates an episode; the trough-break, the stall just below the last
high, and the full reclaim are the three causal RESOLUTIONS (sub
types per window {60, 255}; the depths {10%, 5%} are the candidates
the gate self-picks):

- **rebound_capit_{W}** (BUY): the trough-break — the CAPITULATION
  V-bottom. The study's strongest fwd20 population after big drops
  (+3.42% pooled, +4.95% after >20% crashes) — the H1 claim measured
  BACKWARDS at the bottom: the weak-rebound bucket is dominated by
  new-lows and carries the strongest positive forwards, the repo's
  standing asymmetry again (the rf floor_deep capitulation).
  First rebuild: 28 cells (16 at W60 / 12 at W255), all gate-valid.
- **rebound_fail_{W}** (SELL, exit timing): the FAILED RECLAIM — the
  rebound stalls within 10% of the last high (recovery ratio R in
  [0.90, 1.0)) and rolls over. THE REFINED H1: the further-drop
  population lives at the TOP of the rebound range, not the bottom —
  the last high is a CLIFF, not a gradient (clearing it flips the
  forward sign +4.32% vs landing just short −1.5..−1.9% dir_ave).
  18 cells.
- **rebound_reclaim_{W}** (BUY): the FULL RECLAIM (R ≥ 1, close above
  the prior high) — the study's H2 graduate, the strongest next-leg
  population anywhere in the study (de-overlapped fwd20 +4.32% /
  fwd60 +7.91%, the new-low rate 19% vs 77% base, fmax60 20.4% vs
  13.0% — the NEXT rebound really is bigger). 13 cells.

THE PE CONDITIONING (the is_pe_boosted PK axis — every sub type
emits a PLAIN and a PE-gated cell set, judged independently): the
capitulation bounce is BARBELL-shaped in the code's own PE percentile
(cheap20 +6.64% fwd20 — the valuation floor; rich20 +2.18% but
+6.46% fwd60 — the knife takes a month to stop, the snapback real;
middle-PE ±1% with NO 60d edge — the dead zone) → the PE-gated capit
requires the EXTREMES (pe_pct ≤ 0.4 or ≥ 0.6). The failed-reclaim
further-drop claim and the reclaim continuation only exist OUTSIDE
cheap PE (stalled rebounds recover at cheap valuations +2.04%;
zero cheap-PE reclaims in the study — expensive markets V-bottom,
cheap markets bottom slowly) → their PE gate is pe_pct ≥ 0.2
(pe_pct = today's PE among the code's own PRIOR PE readings, min 255
obs — stats.index_valuation.pe). The gate definition rides
rule_params.bar_def.pe_gate (the UI bar word renders it).

First force rebuild (index): 117 cells / 598 events — every sub type
trades in BOTH variants, all gate-valid; the study's per-window /
per-depth candidate structure follows the rf_break precedent (no
cross-window carving; the trigger day never sets its own bar).

## macd — the classic MACD crossover family (2026-10-26)

The typical-EMA study's product (user-directed "study what most
typical ema is, eg used 6d 12d 26d, etc, and implement it to replace
the nearby ema period if any" + "2nd task is macd signal in short
term tech"). THE STUDY: the most typical EMA usage is the classic
MACD set **12/26/9** — Gerald Appel's original, the industry default
on every charting platform (Investopedia / Interactive Brokers);
standalone EMAs cluster at 9/20/50/200. The repo's `ema10` was the
nearby non-standard period standing in for the typical 12 (the
strategy-tier MacdAlgo literally snapped 12→10 for lack of the
column) — REPLACED the same day: `stats.{index,etf,stock}_tech_stats`
now carry ema12 + ema26 (the backfill: temp_scripts/
apply_ema_typical_spans.py, ~9M rows across the three sec_types,
spot-checked against the pandas ewm convention), and MacdAlgo's
defaults are the classic 12/26/9.

- **macd_cross_up** (BUY, 6000): the MACD line (EMA12 − EMA26)
  crosses ABOVE its EMA9 signal line — the classic momentum turn.
  One episode per cross run, K=5 absorb (a re-cross within 5 traded
  days is the same whipsaw episode, first day fired, delay 0).
- **macd_cross_dn** (SELL, 6001): the bearish crossover — EXIT
  TIMING for longs, never a short (the equity asymmetry).
- Value source (REBASED 2026-10-27, user-directed "check if macd
  uses the newly build ema data rather than self-customizing
  re-compute"): the fetch READS the builds' precomputed ema12/ema26
  columns (stats.{etf,index,stock}_tech_stats, LEFT JOINed — the
  strategy-tier MacdAlgo's source verbatim, ONE EMA construction in
  the repo) and only the EMA9 signal line computes inline (an EMA of
  the MACD line has no precomputed column); the family's horizon is
  the tech_stats max(date). A/B vs the self-computed build: cross
  days preserved except 11 marginal flips (values within the
  NUMERIC(18,4) storage rounding), 35→36 cells / 429→432 events, all
  audited.
- The recorded value = the histogram as a PCT OF CLOSE (cross-
  security comparable, the strategy algo's normalization); reference
  0.0; confidence depth = the cross day's |histogram| in its own
  trailing-10y sigma (the momentum depth convention, factor 0.5).
- REGIME-FREE with a trend split (the ma_cross cross-event
  precedent). NOT live-wired.
- First force rebuild (index, 2026-10-26): 35 cells / 429 events,
  EVERY cell gate-valid — buys strongest in the fall-trend cells
  (931743 fall +6.07% @77.8% hit, 000001 fall +1.51%, 931160 fall
  +1.31% @69.2%), rise-trend cells the continuation population
  (+0.67..+0.73%), sells exit timing across top/unknown trends
  (000683 unknown +1.54%, 931160 unknown +1.43%). The fall-trend
  buy edge + the rise-trend continuation is exactly the measured
  asymmetry shape.

## volatility — the realized-vol leverage-effect tail family (2026-11-18)

The analysis.volatility panel (the daily per-security realized-vol
build) as rule cells. THE RESEARCH PREMISE (the user's phrasing
"local top volatility signals local low price"): the LEVERAGE EFFECT
(Black 1976; French, Schwert & Stambaugh 1987, JF — negative returns
raise future volatility more than positive ones) puts realized-vol
PEAKS at price TROUGHS (the VIX record closes 2008-10-24 /
2020-03-16 landed within days of the exact price lows), and GARCH
clustering + mean reversion (Engle/Bollerslev) make a top-tail vol
breach an EPISODE, not a regime. The low-volatility anomaly
(Ang-Hodrick-Xing-Zhang 2006; Blitz-van Vliet) is CROSS-SECTIONAL —
high-vol names underperform across securities; it is never a
time-series sell, which is why the crush sell carries its own
price-stretch gate and stays exit timing. The repo's own measured
populations (rf floor_deep, rebound_capit, ovix panic_peak) are the
same washout class.

- **spike BUY**: the vol axis (hv_20 — the 20-row close-to-close
  realized vol — or ewma_vol, the RiskMetrics fast vol λ=0.94 that
  reacts in days) pierces ABOVE its own trailing-YEAR top-q adaptive
  quantile (252 rows, min 60, shifted 1 — the panel's own
  pct_rank_252 convention, LOCAL not all-history) AND price sits
  below its 5-rows-ago close — the FEAR LEG (the ovix panic/euphoria
  direction split: keeps upside euphoria like 2024-09-30 out of the
  buy population). Nested carving {5,10,15,20}%; depth = the breach
  in the axis's own trailing sigma (same local window, shifted 1),
  factor 0.5. THE SAME-DAY REWORK (user-directed "too few signals —
  a rough check on 000001 volatility should have 2 dozens local
  volatility spikes"): the first grid's trailing-2520d top-{1,2,3}%
  all-history tails were DEGENERATE on the panel's ~7y history — the
  whole-history tail sits so high only the 2024-10 mega-cluster ever
  breached it (000001: 4 events total, all 2024-10); the local-year
  tails match the visible spikes (000001 episodes with the fear leg:
  5%→6, 10%→9, 15%→15, 20%→19) AND keep the edge — pooled over the
  10 study indices every tail clears the buy bar hugely (study
  temp_scripts/vol_spike_count_study.py: +1.15..+1.88% blend,
  t=3.3..4.9, hit 57-67%); the first grid's labels 6200-6205 are
  decode-only now.
- **crush SELL** (exit timing): the vol axis below its own bottom-q
  local tail while price sits within 2% (0.98×) of its
  trailing-60-row high (shifted 1) — COMPLACENCY AT THE TOP. A naked
  low-vol sell would fire through every calm uptrend.
- REGIME-FREE with a trend split (the ma_cross/macd/rf_break
  precedent — the vol tail breach already carries the stress state);
  plain K=5 absorb; OHLCV boost off; NOT live-wired; data-driven
  universe (the codes with volatility rows at the sec_type — index
  only while the vol panel's run scope is the 10 study indices;
  etf/stock resolve empty and skip). Sub types hv20_{5,10,15,20}pct +
  ewma_{5,10,15,20}pct (labels 6210-6217); the vol panel's own
  252-row pct_rank/z gauges are panel-side readings, never the
  family's bars. DISPLAY: the Short-Term Movs chart swaps to the
  family's trigger source on the volatility pick
  (SignalVolatilityChart — the Commons Volatility top chart: close +
  HV 20d + EWMA % annualized, markers ON the close curve; the
  crowdedness precedent).
- First LOCAL-tail force rebuild (index, 2026-11-18): 171 cells /
  582 events — 000001 alone 74 events across ~45 dates (2020-07
  burst, the 2022-03/04/05 crash cluster, 2024-01, 2024-10,
  2025-04-07 tariff crash, the 2026 spikes — the ~two dozen visible
  local spikes now covered); every sub's avg dir_ave clears its bar
  (buys +1.50..+3.05%, sells +0.65..+3.07%, hit 50-100%); 0
  no-action marks. (The degenerate first build: 61 cells / 87
  events, buys +3.5..+5.4% — the edge was never in question, the
  population was.)

## The money-flow families — vwap / mfi / cmf / ad (2026-12-07)

Volume-weighted money-flow indicators as rule cells, IMPORTED from the
ma-spread pipeline's internal step: `analysis.mov_ave_money_flow` (one
row per source-price day, built by `analysis.mov_ave_spread`'s
`MoneyFlowStep`, config `analysis/mov_ave_spread/config/money_flow.py`)
— the four engines under `engines/signal_families/money_flow/` compute
no indicator, they read the table (user-directed: "implement in
ma-spread … analysis signals short term tech importing data from
ma-spread"). Volume = the house turnover `trading_amount` (成交额); the
typical price TP = (H+L+C)/3 where the day's range is PUBLISHED (not
`is_ohl_estimated`, both bounds present), the close otherwise; the
VWAP weight w = turnover / TP (share-equivalent).

- **WHICH INPUTS EACH INDICATOR NEEDS — the degraded-input study**
  (user-directed "if ohlcv is present also enable and implement below,
  also study if only close and volume are present, and no volume but
  just ohl"): VWAP and MFI need turnover + close (TP falls back to the
  close); CMF and the A/D family need the PUBLISHED high/low as well —
  the money-flow multiplier (2C−H−L)/(H−L) is the close's position in
  the day's range and is undefined without one. So: OHLCV → all four;
  close + volume → VWAP + MFI only; OHLC without volume → none (every
  indicator is turnover-weighted); close only → none. Every row is
  stamped with its mode (`input_mode`, label domain `ohlcv_input`: 0
  ohlcv / 1 close_volume / 2 ohlc_only / 3 close_only); a family's
  universe = the requested codes with ≥ 1 row carrying its inputs
  (`MONEY_FLOW_READY_SQL` → `resolve_money_flow_universe`), and the
  Short-Term Movs pick strip DISABLES a family's button on a security
  that cannot compute it, the reason as the tooltip.
- **WINDOWS COUNT VALID ROWS**: every rolling value is taken over the
  last N rows that carry the indicator's inputs — a day without them is
  NULL itself and never breaks the window (a strict last-N-rows rule
  would NULL 10.3% of ETF rows at 20 rows: 37,704 interior no-turnover
  rows across 543 codes). The A/D LINE is not stored (its level depends
  on where the history starts): the table holds the increments `ad_mfv`
  and the oscillator `ad_osc` (EMA3−EMA10 of the line); the line is the
  per-code running total.
- **The measured input-mode mix (first fill 2026-12-07, 9,425,866
  rows)**: index ohlcv 698,813 / close_volume 123,705 / ohlc_only 350 /
  close_only 26,827; etf ohlcv 1,022,033 / ohlc_only 40,204 /
  close_only 4,364; stock ohlcv 7,273,242 / ohlc_only 11,198; industry
  and macro ALL ohlc_only (no turnover in the ma-spread source → none
  of the four computes there). Verified against an independent host
  recomputation on every scope (all 14 columns to 6-dp rounding,
  identical NULL patterns — `temp_scripts/money_flow_value_check_2026-12-07.py`
  + `..._etf_stock_2026-12-08.py`).
- **vwap** (VwapEntry, signal_type 15, sub types 6400-6404): VWAP(N) =
  Σw·TP / Σw — the window's volume-weighted average cost (price above =
  the average holder in profit). `vwap20_cross` BUY the close crossing
  UP through the rolling 20-row VWAP / SELL the cross DOWN (exit
  timing), each with an any-cross and a slope-confirmed candidate (the
  VWAP itself rising / falling); `vwapmo_cross` the same on the
  MONTH-anchored VWAP (the sums since the month's first row);
  `vwap20_stretch` BUY the close ≥ k·σ BELOW VWAP(20) (k ∈ {1.5, 2,
  2.5}, σ = the volume-weighted band sd) / SELL ≥ k·σ above;
  `vwap20_bounce` BUY the pullback that holds (the prior 3 closes above
  a RISING VWAP, the low dips to or through it, the close holds above);
  `vwap20_reject` SELL the mirror — the last two need the published
  range (the wick).
- **mfi** (MfiEntry, 16, 6410-6422): MFI = 100·P/(P+Ng) over the
  window's turnover on TP-up / TP-down days (Quong & Soudack 1989 —
  the volume-weighted RSI). `mfi{14,10}_{1,2,3,5}pct` the nested tail
  grid on the code's OWN trailing-10y adaptive quantiles (BUY the
  money-flow capitulation, SELL the exhausted top — a fixed 20/80
  either never fires or fires constantly); `mfi{14,10}_fswing` the
  Wilder failure swing (BUY-only); `mfi14_div` the price / MFI
  divergence (BUY a lower price low on a higher MFI low, SELL a higher
  high on a lower MFI high).
- **cmf** (CmfEntry, 17, 6430-6431): CMF(20) = Σ ad_mfv / Σ turnover
  (−1..1; Chaikin's accumulation/distribution pressure). `cmf20_cross`
  BUY the cross UP through a buffer (0 / +0.10) / SELL the cross DOWN
  through the mirror; `cmf20_div` the price / CMF divergence (both
  actions).
- **ad** (AdEntry, 18, 6440-6442): `ad_div` the price / A-D-line
  divergence (both actions, the line read in mean |ad_mfv| units);
  `ad_osc_cross` the Chaikin oscillator crossing ±b (b ∈ {0, 0.5} in
  units of its own trailing mean |osc|; BUY up / SELL down);
  `ad_mismatch` the line's 20-row slope against the price's 20-row
  change (BUY the line rising ≥ z while the price did not rise — stealth
  accumulation; SELL the line falling while the price did not fall; z ∈
  {0.25, 0.5}).
- Shared frame: REGIME-FREE with a trend split, trend-aware reentry
  off, OHLCV boost off, plain K=5 absorb, depth factor 0.5; the
  divergence scan is ONE host-numpy boundary (`_base.attach_divergence`
  → `divergence_scan`: pivots ±3 rows, ≤ 60 rows apart, the trigger the
  confirmation day after the second pivot). LIVE + FORECAST WIRING
  (2026-12-08, user-directed "the four families join those consumers"):
  vwap and mfi JOINED both consumers — live `SIGNAL_VALUE_SOURCE` "mf"
  (the vwap20_stretch cells over the stored vwap_20_dev with rule_params
  top-level k; the mfi{W}_{P}pct tails over the stored mfi with their
  own mf_bars) and the forecast's `SCENARIO_FAMILIES` (the stretch band
  and the tail grid project onto the synthetic day via
  `ScenarioValues.vwap_dev` / `.mfi` — the synthetic day joins as the
  range-less TP = close row carrying the last real turnover; the mfi
  tail bars ride the stored mfi history). cmf and ad stay OUT of both
  (`SKIPPED_FAMILIES` there, no map entry here) — every one of their
  triggers reads the day's PUBLISHED RANGE (the flow multiplier), which
  a synthetic close has none of; vwap's cross / bounce / reject cells
  and mfi's fswing / divergence stay per-cell kind-skipped. DISPLAY: the
  Short-Term Movs pick
  swaps to `SignalMoneyFlowChart` (close + the family's own trigger
  axes, markers on the close; `ruleParams.ts` decodes the bar words
  vwap_cross / vwap_stretch / vwap_slope / divergence / cmf_cross /
  ad_osc_cross / trend_mismatch).

## Does it hold against published best practice? (audited 2026-10-14; momentum + the 2026-10-16 study folded in)

**RSI — HOLDS, stricter than the standard.** Per-code percentile bars
(the "adjust per market" rule, made systematic), the window grid
measured rather than assumed, the sell-side exit-only policy IS the
overbought-persistence warning encoded as a gate. The unimplemented
RSI-price DIVERGENCE confirmation remains a new axis to study, not a
missing fix.

**Bollinger — HOLDS.** 20/2σ default; the (20) × (2, 2.5, 3) grid
lets the measured gate pick per k; the band-walk warning is the
gated sell side. The squeeze/BandWidth breakout was measured
(2026-10-16) and does NOT hold as a reversal here — recorded as an
honest negative. The scale-k-with-window rule (boll60 at 2.5σ) is
the graduating extension.

**MA cross — HOLDS by divergence from the criticized design.**
Whipsaw → the uninterrupted-run split + K=5 absorb; lag → the trigger
is the price-vs-MA event itself; no blind following → every cell
clears the measured gate. EMA superiority claims did NOT survive the
rules-era measurement — SMA stands.

**MACD — HOLDS as the textbook construction, made self-adaptive by
the cell machinery.** The classic 12/26/9 spans ship verbatim (the
typical-setting study, not a tuned grid); the whipsaw criticism is
answered by the K=5 episode absorb (one signal per cross run); the
zero-line/lag criticisms are the reason the cells split by trend and
the gate judges each population on evidence; no blind following — a
cell whose cross-up population doesn't clear the bar emits nothing.
The EMA basis here is NOT in tension with ma_cross's SMA verdict:
MACD is DEFINED on EMAs (the "moving average convergence/divergence"
of two EMAs is the indicator), while ma_cross's price-vs-MA reclaim
is a structural event where SMA measured better.

**options_wall / options_vix — HOLD as the VRP/interaction
literature.** The put side never trades ungated (the variance risk
premium is the load-bearing piece — Carr & Wu 2009;
Bollerslev-Tauchen-Zhou); the vix family's edge is the corr×spike
INTERACTION, never a single axis. Tiny samples are handled honestly:
pooled cells, floors, no curve, flat scale, explicit rejection twin.

**momentum — the log-return tails ARE the short-term-reversal
literature** (the same premise as RSI/bollinger, measured on the
cumulative-return axis); intermediate-momentum CONTINUATION is
deliberately not productized — the top-side sells are exit timing,
consistent with the asymmetry. The classic dip-in-uptrend construct
was measured and did NOT separate from its control.

**Episodes — textbook event-study hygiene** (Kothari & Warner 2006;
Brown & Warner 1985): one-signal-per-episode at the first day, K=5
hysteresis, trigger-time-observable conditioning only.

## Biz rules that must not silently regress

1. Sell gate 0 / buy 0.25%, floors 2/3 (LOOSENED 2026-10-16 from
   0.75% / 3/4 — the moderate user-directed step; the asymmetry IS
   still the design, at a lower bar).
2. One signal per episode, first day, delay 0; K=5 on the code's OWN
   traded days (mov_rsi's absorb is TREND-AWARE; bollinger/momentum
   keep plain absorb until their own A/B).
3. mov_rsi / momentum bars are per-code percentile quantiles — never
   fixed levels; bollinger bars are fixed ±kσ — never percentiles;
   momentum values are LOG-RETURN ln(1+momentum) — never raw ROC.
4. Nested widest-first carving — a deep breach counts once, at its
   deepest claim.
5. gdepth, deep and the rf_break legs (roof_deep / floor_deep /
   floor_bounce — the family is ALL-BUY since the 2026-10-26 legacy
   cleanup) are BUY-ONLY; momentum/bollinger/rsi sells are
   exit timing, never short entries.
6. ma_cross conditioning uses trigger-time-observable state only.
7. No curve without measured monotonicity (the curve tier died
   2026-10-14 for measured weakness).
8. Regimes are SPLITS, never weights; in the live tier the
   day-context match makes the cell's OWN regime a firing gate (a
   cell fires only on the days of the regime population it measured;
   a pooled 'all' 4 cell matches any day state on that axis) while
   the breach row records the day regime as CONTEXT (re-worded
   2026-10-21 — the old "context, never a gate" line predated the
   rules-era day-context match).
9. options_wall put-side breaches are NEVER emitted ungated; sparse
   options families pool at the gate; the VRP-fail twin is wait.
10. options_vix: corr alone and spike alone are baseline — never
    productize a single-axis variant; exits ride corr normalization
    (fear_unwind) or the euphoria-top mirror (vol-ATH escalation with
    spot above its 5-session-ago close) — never tight stops. The
    peak legs' direction split (spot below 5d-ago buys, above sells)
    is the family's fear-vs-euphoria separator — measured out on
    2026-10-19: the corr/slope bar grids add zero events, the atr
    slope3 grid loses net events.
11. boll5 is structurally untriggerable at k ≥ 2 (max |z| =
    (n−1)/√n); rsi3-sell, EMA variants, the wall-center approach,
    ovix_rollover and the squeeze breakout are MEASURED OUT (2026-10-
    16) — re-adding any requires new measurements.
12. The boost is a trust-weighted measurement, never a gate on the
    PLAIN rows: the per-cell `ohlcv_boost_conf` stamp retired with
    the 2026-10-20 slimming (the derivation audit remains) and the
    measurement never adds/reweights the plain history rows — they
    are the population of record. SINCE 2026-10-26 (user-directed)
    the boost is ALSO a VARIANT axis again: the turnover-confirmed
    population emits SEPARATE rows on the is_ohlcv_boosted PK
    (bollinger, rf_break deep legs) — each variant judged
    independently by the same gate, so a negatively-optimizing
    variant emits nothing; the PE-conditioned variants (rebound all
    subs, rf_break floor legs) share the machinery
    (engines/_pe_boost / engines/_ohlcv_boost) and never fire live (excluded from the
    live active set).
13. STARVED cells (episodes below the floor) TRADE at the starvation
    confidence scale min(n / floor, 1) (2026-10-19, retiring the
    2026-10-16 wait rows; readers RECOMPUTE the scale since 2026-10-20
    from the snapshot's n_episodes + the rule's gate.sample_floor —
    the digest left the slimmed cell snapshot) — the extreme-event
    monotone guarantee (a
    deeper fluctuation never yields less record than a milder one)
    kept as a reduced-confidence trading record; the dir_ave bar is
    the only verdict, so measured-out cells (any n) emit no trading
    rows — since 2026-11-16 the NEGATIVE-measuring ones emit the
    REJECT tier (engines/reject.py: the real action at negative
    confidence — REJECT the action at this price, never the inverse)
    — SINCE 2026-11-18 only when the mean clears the high-confidence
    bar (REJECT_DIR_AVE_MAX −2.0%) AND the cell is out of the
    system-birth probation (first-ever measurement snapshot within
    the past 20 traded rows ⇒ still fresh, no reject;
    RejectEval.select decides)
    — and the only wait rows left are the ungated VRP twins (never
    trade, never fire live).
14. The POOLED floor is a CONFIDENCE reference too (2026-10-19): the
    statistics legs (bar / t / year majority) are the BUY side's
    verdict; n in [POOLED_TRADE_FLOOR, POOLED_MIN_N) trades at
    min(n / POOLED_MIN_N, 1), below the trade floor emits nothing.
    The options families' bars as of the 2026-10-19 sparsity study:
    wall width SINGLE 0.10% (the grid measured a no-op), VRP gate
    0.60 with the SHORT 120-row warmup (the full-window warmup
    erased whole codes), corr bar −0.75 (spike_wide graduated into
    it), ATR ks include 1.5. options_wall put breaches never emit
    ungated; the deep zone-edge breach is the family's only
    edge-carrying population (strike walls / near-edge / center /
    nearest-expiry all measured out).
15. rf_break breaks are CONFIRMED breaks (2026-11-18): the trigger
    is the Nth consecutive trading day beyond the band
    (RF_BREAK_PERSIST_DAYS = 3 — the confirmation day, not the
    first cross) AND the direction-matched trend state
    (RF_BREAK_TREND_GATE — roof rise/top, floor fall/bottom; the
    cells only exist in those trends). The roof_deep legs'
    confidence additionally rides the roof side scale ×0.78 unless
    the breach is very confident (2–5% beyond the roof), and the
    roof gap guard STOPS the trigger when one day's rise over the
    window reaches 7% (RF_BREAK_GAP_BAR_PCT — ROOF-ONLY: big-drop
    days are the floor washout's measured edge, never exclude
    them). The trigger day's breach pct feeds the depth term at
    PERCENT units (the 2026-11-18 depth fix — 2% beyond the level
    = depth 1.0, capped 2).

## Where the numbers live (single sources of truth)

- Gate bars, floors, blend weights, family grids:
  `analysis/analysis_signals/config/__init__.py`
- The rule engines: `engines/rule_base.py` + one engine package per
  family under `engines/signal_families/`
- The measured evidence per cell: the LATEST
  `analysis_signals.history_signal_performance` snapshot (n /
  dir_ave_pct / std / t / hit + the is_in_portfolio flag — the
  2026-10-19 split slimmed 2026-10-20; the rules API
  re-merges it into its rule_params response as `measure`) — the
  evidence the UI renders, one dated snapshot per daily run; the
  PORTFOLIO tier's combined audit (the members' pooled stats, the
  drawdown benefit, the benefit-boost scale) lives in
  `analysis_signals.history_portfolio_signal_performance`
- The 2026-10-16 sub-rule study (graduates + honest negatives):
  `docs/sub_rules_proposal_2026-10-16.md`; the harness:
  `temp_scripts/subrule_candidates_study.py`
- The rule-cells API: `GET /api/live-data/trading-signals/rules`;
  history via `/history` (the live 20d slice UNIONed)

## What the UI displays (rules-era, 2026-10-15)

Short-Term Movs (`/analysis/signals/recent-movements`) and the
Options page (`/analysis/signals/options`) render the two surfaces:
**SignalRulesPanel** (one row per rule cell: action chip, the TREND
chip — the per-PK asymmetry axis, the regime word, the BAR decoded
from rule_params.bar_def, the EVIDENCE n · dir_ave ▲/▼ · hit%, the
confidence base; expanding shows the knowledge doc + gate digest) and
**SignalHistoryPanel** (one row per signal date: value, REFERENCE
(signal_reference), EXCESS, confidence bp, regime as recorded
context). One signal-family pick drives rules + chart markers +
history. Display rules that must not regress: regimes are CONTEXT
columns never gates; the evidence column makes the gate visible; no
depth-response curves; identical bars across all trends of one sub
signal would be a red flag. Variant-axes display (2026-10-26): the
rules row's bar word renders the PE / AMT gate suffixes
(bar_def.pe_gate / .ohlcv_gate — the ruleBarLabel generic suffix;
the old BOOST column died with the ohlcv_boost_conf snapshot in the
2026-10-20 slimming), and the Short-Term Movs history panel carries
the PE boosted / OHLCV boosted columns (✓ where the event replays
the boosted variant — i.e. generation actually used the boost; – on
the plain population) in the main table AND the per-date expansion.

## References (the best-practice audit's sources)

- RSI: OANDA / Investopedia / thinkorswim RSI references.
- Bollinger: Investopedia, Fidelity; John Bollinger's own rules
  (bollingerbands.com — scale k with window; band walks vs squeezes).
- MA crossover: Quantified Strategies / Cabot SPY 50/200 tests.
- Asymmetry: Dunis et al. 2011; Da, NY Fed SR 513; George & Hwang,
  J. Finance 2004; Zhu et al. on short selling.
- Regimes: Daniel & Moskowitz, "Momentum Crashes" (JFE 2016); the
  Markov regime-switching tradition.
- Episodes: Kothari & Warner 2006; Brown & Warner 1985.
- VRP / contrarian vol: Carr & Wu, RFS 2009; Bollerslev-Tauchen-Zhou;
  Fassas 2019; ECB WP1675.

## The portfolio_sub_type split (2026-10-25, latest)

User-directed: "add portfolio_sub_type in portfolio_signal_rules, then
migrate trio wash and spread to as portfolio_sub_type" + "rsi signals
themselves should not sit in portfolio signals, by portfolio
signal_rule_ids to map them". A pair now carries TWO portfolio RULES —
**trio wash** (0: the hp_entry_trio orchestration, all three curves in
their own RSI capitulation tails) and **spread** (1: the
hp_entry_spread + hp_exit_spread orchestrations, the long-short
spread's RSI bottom/top tail) — each its own portfolio_signal_rules
row with its own ids, coordination spec, is_valid and audit. The
REGISTERED mov_rsi cells (the is_in_portfolio TRUE tier) are NEVER
portfolio rows: each rule MAPS them through signal_rule_ids only —
the shared market cells (000300) map to trio wash alone (the spread
disregards the benchmark curve BY CONSTRUCTION — its condition never
reads the market), a leg cell maps to its pair's BOTH rules (the legs
witness both). The mapping mirrors each rule's witness semantics
verbatim; the rsi rows keep their own unified evidence and remain
duplicated from any standalone twin purely by the PK's tier axis.

### The witness mapping record (2026-10-25, last)

The stored witness records (rule_params.subs.<sub>.cell_signals) now
carry `mapped_signals` — the registered mov_rsi sub types the rule
maps at that witness's own curve, action-side aligned (the trio's
three witnesses are all buy-side washes; the spread entry's leg A
maps buy cells / leg B sell cells, the exit flips). Duplicating the
lists across the trio's two windows (and the legs across both
portfolio rules) is deliberate: every witness states its own mapping,
and the per-witness mapping is exactly what its condition claims —
the market/leg curve's own RSI wash — nothing more.

## The all-indexes daily scope + the all-industry-pairs hedge universe (2026-11-07)

User-directed: "in analysis signals, only a small num of codes are
run daily, now add for all indexes, and for hedge pairs add all
industries (would have (n ** 2) / 2 pairs of n industries)". Two
universe widenings, no trigger-logic change:

1. **The standalone families' daily population is the FULL index
   universe** (524 codes with close data; was the 10 study indices).
   Every family's bars/measures stay per-code adaptive and
   code-local, so the per-code evidence is unchanged — the
   populations double ~50×: more cells per (trend, regime) corner,
   thinner cells trading at the starvation scale, the pooled
   (sub_type, action) verdicts on 50× populations. The equity
   asymmetry and every measured-negative rule stand; expect the
   measured-out share to rise (a fixed 0.25% bar over a wider,
   noisier cross-section — the gate rejects on evidence).
2. **hedge_pairs trades ALL INDUSTRY PAIRS** (5,565; was the 48
   scored-disjoint pairs). The score floor is no longer a universe
   filter — a positively-correlated pair's trio resonance is
   structurally rare (both legs + the market wash the same day) and
   its cells measured-out on their own; the pairs that trade are the
   measured-negative-corr ones the gate keeps. The offsets score/rho
   stay on each pair's rule_params as nullable metadata (the UI's
   construction block reads them). Architecture of the chunked run:
   the sibling skill signals-live-vs-history (2026-11-07 entry).
