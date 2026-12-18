-- options_vix — the family knowledge document (see signal_rules_docs.sql).
-- 2026-12-17 VIX-PEAK RESHAPE (user-directed "on significant rise of vix,
-- it often signals underlying asset price local extreme, should sell or
-- buy ... study more how to measure VIX peaks"; the measured forms
-- temp_scripts/vix_peak_study_2026-12-17/p2_forms.out.txt over all 7
-- underlyings): the peak bar moved from the vol-ATH LEVEL test (prior-120
-- max x 1.02 — an all-time-high bar that missed every spike below the
-- ATH: the 2026-05 沪深300ETF euphoria peak vol30 20.21 vs prior-max
-- 24.13 never fired) to the STATISTICAL-EXTREME test vol_z_20 >= 2.0
-- (the stored 20-session z, same-day observable), keeping the rise leg
-- (vol_chg > +10%) and the side split. Panic (close below its
-- 5-sessions-ago close): +1.15% blend t 3.37 n=124 hit 60% 7/7 years
-- positive (z 2.5 +1.66% n=77, z 1.5 +0.86% n=219 — 2.0 the balanced
-- edge; the ATH form's 33 events are a near-subset, the OR adds only 3,
-- +1.17%). Euphoria (close above): -1.31% AS A SELL, hit 52% — tops
-- continue again, the flag stays the ungated consider-SELL WAIT row.
-- The former vol_prior_max fetch feature retired with the bar.
-- 2026-12-16 EUPHORIA FLAG (user-directed "correct or add rules, ok to
-- implement compounding rules, on vix peak must consider buy or sell if
-- underlying observed significant rise or fall"): ovix_euphoria_peak —
-- the panic peak's MIRROR, the peak's consider-SELL leg — added as
-- OBSERVATIONAL wait rows (the standalone SELL measured out AGAIN on the
-- current data: the euphoria population reads -9.12%/event as a sell,
-- hit 0%, all 2024 on the index scope — tops continue; ETF +1.80% n=3
-- t 1.19, no edge) whose value is the consider-sell flag on the chart
-- and a sell-side WINDOW PARTNER of the compounding pass
-- (OBSERVATION_SIDE; never a bearer). The peak now emits BOTH ways:
-- close below its 5-sessions-ago level = the panic-peak BUY, close above
-- it = the euphoria-peak flag.
-- 2026-12-15 seed (the type code 4 RECLAIMED from the 2026-12-09 retired
-- family): the options -> underlying signal study
-- (docs/options_to_underlying_signal_study_2026-12-15.md;
-- temp_scripts/options_signal_study_2026-12-15{,_part2}.py). What the
-- derivative chain's implied vol says about TRADING THE UNDERLYING: the
-- 30-day model-free implied vol (analysis.options_vol_index, the VIX
-- methodology on settlement prices) re-prices faster than the
-- underlying settles, so its EVENTS are readable — the ATR break WITH a
-- vol response (+0.92%, 62% hit, t 2.86, 6 of 7 years; the SAME price
-- break WITHOUT it -0.42%, 41%, t -2.14 — the proven leg), the vol
-- spike >= +20% / 5 sessions gated by realized vol elevated (+1.91%,
-- t 3.03; +1.46% and lost 2022-2023 ungated), the vol collapse
-- vol_z_20 < -2 (exit timing: +0.77% SELL reading, 63%), the panic
-- peak (a new 120-session vol high: 10 events +3.59%). Persistent
-- states (the 1-year vol rank, the VRP level, the term ratio) flip
-- sign with the year on non-overlapping windows and are NOT signals.
--
-- 2026-12-16 BARS LOOSENED (user-directed "loosen the options rules to
-- populate more signals"; the measured sweep
-- temp_scripts/options_compound_study/p5_loosen{,b}.out.txt — each bar
-- moved to the plateau edge, every side's pooled verdict intact):
-- atr k 2.0 -> 1.5 (86 index events +0.37% 52% t 1.44; the ETF side
-- stays pooled-out either way), spike's RV gate 0 -> -0.5 (62 events
-- +1.78% t 3.09; the +20% bar itself STAYS — a looser bar kills the
-- ETF pooled verdict, t -0.10 at 12%), zlo -2.0 -> -1.5 (116 events
-- +0.44% t 2.04; ETF 30 events +1.15% t 2.37 — both scopes' t
-- improve), peak excess 1.05 -> 1.02 (16 events +2.46% 75%; ETF 7
-- +3.07% 100%). The deeper loosens measured out (dilution past the
-- bar: atr k1.5 + chg>5 +0.14%, zlo -1.0 +0.15%, peak 1.00 +0.80%).
--
-- The confidence depth is the event's size past its own bar (in bar
-- units). REGIME-FREE with the trend split (the study's cell shape: the
-- ATR rule needs its fall-trend cell, the spike trades both). NOT
-- live-wired.
INSERT INTO static.signal_rules_docs (signal_type, document, updated_at)
SELECT ld.code,
       $json${
  "source": "the derivative options chain's 30-day model-free implied vol (analysis.options_vol_index — the VIX methodology on the chain's settlement prices; 'the VIX') + its stats panel (analysis.options_vol_index_stats: the stored 20-session vol z vol_z_20, the 20-session realized vol rv_20), LEFT JOINed per (underlying, date) onto the base OHLCV frame of the UNDERLYING (the response axis — the family trades the underlying, never the option). The trigger features compute at the fetch boundary on the options-VALID subsequence (the sessions with a vol-index row — the study's frame): the 5-session vol change (vol_chg, %), the close's 5-session change, the day move in ATR20 units (day_atr — the ATR is the mean |close - prior close| over the prior 20 options sessions, shifted one), the realized-vol z over its last 20 REPORTED rv_20 observations (rv_z). Universe = the option underlyings on the measured venues (the CFFEX index options 000300 / 000852 / 000016 at index, the SZSE ETF options at etf — config OPTIONS_UNIVERSE_EXCHANGES)",
  "principles": {
    "events_not_states": "the vol index's EVENTS are signals; its PERSISTENT STATES are not: the 1-year vol rank (>= 0.90: +2.50% fwd20 on non-overlapping windows but 2026 +0.54%), the VRP level and the term ratio flip sign with the year — a state that persists for months inherits the market's direction over those months. The literature's VRP / term-structure predictors are 1-6-month monthly-sampled effects; at the house's 20-day blend they show nothing usable",
    "the_proven_leg": "the options leg proves itself on exactly one event: an ATR break WITH a vol response bounces (+0.92%, 62%, t 2.86) while the SAME price break WITHOUT it does not (-0.42%, 41%, t -2.14) — the panic day that bounces is the one the options market re-prices. The realized-vol z alone is a price-only control (+1.34%) — the edge is not the options leg's alone, which is why every rule keeps its price or realized-vol condition",
    "payoff": "the edge accrues over 1-3 months, it is not a 1-5-day snap-back (ATR break & vol response +0.54 / +0.88 / +1.16 / +0.75 / +1.80 / +2.76% at 1/3/5/10/20/60d); expect +1% to +1.5% on the house blend and +2% to +3% at 20-60 days, hit 60-70%; signals cluster in crises (2020-02, 2022-04, 2024-01/02, 2024-09/10, 2025-04, 2026-07, 2026-10/11) and are absent in calm quarters; expect losses in a prolonged low-vol grind (the spike rule: 2022 -1.86% with RV elevated)",
    "exit": "the vol collapse (ovix_zlo) is the natural exit; it fades by 60d. The 2026-10 family's corr20 exit is unsupported (the corr axis adds nothing)",
    "confidence": "the depth is the event's size past its own bar in bar units (a 3 x ATR break at 2 x reads 0.5, a 40% spike at 20% reads 1.0): >= +50% spikes read +3.28% (4 events), a new 120-session vol high +6.11% at 20d per episode",
    "measured_out": "never candidates: the self-adaptive spike bar (own trailing q95: halves +0.11% / +1.75% — the fixed +20% bar is better), the corr20 axis of the 2026-10 family (+1.72% but 1 of 2 years), 'spike while spot is up' (halves +4.73% / +0.02%), the term-structure crosses (entry +0.34%, exit -0.16%), a 20% vol drop (+0.49%, t 1.31), the euphoria-peak mirror (3 events)"
  },
  "sub_signals": {
    "ovix_atr_vol": {
      "meaning": "The panic day that bounces: the underlying breaks >= 1.5 x its ATR20 DOWN and the options market RESPONDS (the vol index rose > +10% over 5 sessions). BUY — the only rule whose options leg is proven by a same-event price-only twin (at the original 2 x bar: 58 index events +0.92% blend, 62% hit, t 2.86, positive in 6 of 7 years; the twin without the vol response -0.42%, 41%). Bar loosened 2026-12-16 to 1.5 — 86 index events +0.37%, 52%, t 1.44 (the vol-response leg stays strict: the shallower chg>5 forms diluted past the bar)",
      "trigger": "day_atr <= -1.5 (the day's close-to-close move over the mean |move| of the prior 20 options sessions) AND vol_chg > +10 (the vol index's 5-options-session change, %); recorded value = the day move in ATR units, reference -1.5; depth = |day_atr| / 1.5 - 1"
    },
    "ovix_spike": {
      "meaning": "The fear spike: the vol index rose >= +20% over 5 sessions while REALIZED vol is not depressed (rv_20's z over its trailing 20 reported observations > -0.5) — implied fear confirmed by actual movement. BUY (at the original rv_z > 0 gate: 54 index events +1.91% blend, 52% hit, t 3.03). Gate loosened 2026-12-16 to -0.5 — 62 index events +1.78%, 55%, t 3.09; the +20% bar itself STAYS (a looser bar kills the ETF pooled verdict: t -0.10 at 12%)",
      "trigger": "vol_chg >= 20 (the vol index's 5-options-session change, %) AND rv_z > -0.5 (rv_20's z over its last 20 reported observations); recorded value = vol_chg (%), reference 20; depth = vol_chg / 20 - 1"
    },
    "ovix_zlo": {
      "meaning": "The vol collapse: the vol index sinks more than 1.5 sigma below its own 20-session mean — fear drained, the complacent calm after a wash. SELL — EXIT TIMING for the longs the panic rules opened (at the original -2 bar: 57 index events, +0.77% SELL reading, 63% hit, t 2.05; fades by 60d). Bar loosened 2026-12-16 to -1.5 — 116 index events +0.44%, 59%, t 2.04; ETF 30 events +1.15%, t 2.37 (both scopes' t improve)",
      "trigger": "vol_z_20 < -1.5 (the stored 20-session z of analysis.options_vol_index_stats); recorded value = vol_z_20, reference -1.5; depth = (-1.5 - vol_z_20) / 1.5"
    },
    "ovix_panic_peak": {
      "meaning": "The panic peak: the vol index at a STATISTICAL extreme — the stored vol_z_20 >= 2.0, its 20-session z — reached by a significant rise (the 5-session vol change > +10%) while the underlying sits below its level 5 sessions ago — fear spiking INTO a selloff. BUY (the 2026-12-17 peak reshape, user-directed 'on significant rise of vix, it often signals underlying asset price local extreme ... study more how to measure VIX peaks': the former vol-ATH level bar — prior-120 max x 1.02 — was an all-time-high test that missed every spike below the ATH, e.g. the 2026-05 沪深300ETF euphoria peak 20.21 vs prior-max 24.13; the z-extreme population over all 7 underlyings +1.15% blend, t 3.37, n=124, hit 60%, 7/7 years positive; z 2.5 +1.66% n=77, z 1.5 +0.86% n=219 — 2.0 the balanced edge; the ATH form's 33 events are a near-subset, the OR adds only 3)",
      "trigger": "vol_z_20 >= 2.0 (the stored 20-session z of analysis.options_vol_index_stats) AND vol_chg > +10 (the vol index's 5-options-session change, %) AND the close < its close 5 options sessions ago; recorded value = vol_z_20, reference 2.0; depth = vol_z_20 / 2.0 - 1"
    },
    "ovix_euphoria_peak": {
      "meaning": "The euphoria peak: the vol index at a STATISTICAL extreme (vol_z_20 >= 2.0) on a significant rise while the underlying sits ABOVE its level 5 sessions ago — fear repricing INTO a rally. OBSERVATIONAL (wait row — the consider-SELL flag, the panic peak's mirror): the standalone SELL measured out three times (the 2026-10 study's ATH mirror -9.12%/event hit 0%; the 2026-12-16 re-measurement; the 2026-12-17 z-form re-measure -1.31%/event hit 52% — the blow-off tops CONTINUE, so the flag records the context and COMPOUNDS: a regular SELL signal (momentum / bollinger rise-tail, macd cross_dn, ...) firing within the options co-fire window after it gains a '+ Options VIX' pair rule)",
      "trigger": "vol_z_20 >= 2.0 AND vol_chg > +10 AND the close > its close 5 options sessions ago; recorded value = vol_z_20, reference 2.0; action = wait (is_valid FALSE — never a trading row, never live)"
    }
  }
}$json$::jsonb,
       '2026-12-17'::timestamp
FROM static.label_dim ld
WHERE ld.domain = 'signal_type' AND ld.label = 'options_vix'
ON CONFLICT (signal_type) DO UPDATE
SET document = EXCLUDED.document,
    updated_at = EXCLUDED.updated_at;
