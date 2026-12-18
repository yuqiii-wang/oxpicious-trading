-- options_wall — the family knowledge document (see signal_rules_docs.sql).
-- 2026-12-15 seed (the type code 3 RECLAIMED from the 2026-12-09 retired
-- family): the options -> underlying signal study
-- (docs/options_to_underlying_signal_study_2026-12-15.md;
-- temp_scripts/options_signal_study_2026-12-15{,_part2}.py). The strike
-- walls are the largest near-term (<= 45 DTE) open-interest strike on
-- each side (analysis.options_wall_gex_stats); the breach is the close
-- crossing one. Measured on the house blend (index scope, K=5 episode
-- first days): put breach 155 events +0.07% (48% hit, t 0.41), call
-- breach 93 events +0.07% (52%, t 0.35) — ZERO against their own
-- price-only controls (new 20-day low -0.09% / high +0.41%), in every
-- split (new low / not, the VRP gate gated +0.07% vs failed -0.04%,
-- big walls +0.04%); the wall POSITION states flip sign with the year
-- on non-overlapping windows. So the two breaches are OBSERVATIONAL
-- ungated wait rows, never a trading row.
--
-- 2026-12-17 WIDENING (the options_wall rule-design study,
-- docs/options_wall_rules_study_2026-12-17.md,
-- temp_scripts/options_wall_rules_study_2026-12-17.py; trading
-- promotion user-approved): the study declared 14 populations the
-- prior work never measured, online research first. ONE TRADING
-- GRADUATE: ow_exit_flush_low — the OI-mass corridor of
-- analysis.options_bands (the strikes enclosing the central half of
-- pooled chain OI) stamps a fresh-cross event per session with an
-- exit-quality class by the breach depth in sigma20 units (dev_z); the
-- EXIT_LOW graded FLUSH (dev_z >= 1.5) is the capitulation snap-back:
-- 15 index events +1.64% blend 73% hit t 2.34, clusters n=12 +1.28%
-- t 2.04, both halves positive, 5d +1.68 / 20d +4.39 / 60d +5.78 all
-- t >= 2, ALL fall-trend — while the NOISE twin CONTINUES (-0.90% t
-- -2.34): the exit-class split IS the signal (re-measures, at the
-- house contract, the bands table's own 2026-10-05 re-study reading).
-- Three wait rows ride along: ow_exit_noise_low (the continuation
-- flag, sell-side window partner; the effect mean-reverts by 60d and
-- the ETF scope does not confirm), ow_put_reclaim / ow_call_relose
-- (the breach lifecycle completed; the put reclaim reads +0.24% 5/7
-- years on the index — below the t bar, inverted on the 1.5-year ETF
-- sample). Measured OUT (never candidates): the approach x wall-OI
-- defense/abandonment split (the hypothesized separation is absent —
-- the abandoned wall reads mildly POSITIVE as a buy, the opposite of
-- the break-risk lore), the wall-shift events (put-wall-shift-up
-- first day +0.30% t 1.55), the high-side corridor mirrors, corridor
-- REENTER, the chain put-OI thrust (event t 1.92 but CLUSTER t 0.02
-- — within-cluster), the chain call-OI thrust (the best
-- non-graduate: +0.24% t 1.37, 6/7 years — watch), the RR25 skew
-- spike (index nothing; the steep-skew-reads-lower direction shows
-- only on the ETF sample), and every wall/vol state (greedy
-- non-overlap t < 1.9). The study also found + fixed the bands
-- build's dropped zone-rows pass-through (options_bands
-- wall_side_broken / wall_state_prior NULL on every row since —
-- P11, the 2026-10-05 re-study's strongest cell, re-measures after
-- the bands rebuild). Cells: the flags POOLED on both axes (trend 4 /
-- regime 4); the corridor entry SPLITS the trend (all flush events
-- fall-trend) and pools the regime. NOT live-wired.
INSERT INTO static.signal_rules_docs (signal_type, document, updated_at)
SELECT ld.code,
       $json${
  "source": "the strike-level open-interest walls of analysis.options_wall_gex_stats (per underlying + date: the CALL wall / PUT wall = the largest near-term <= 45-DTE open-interest strike on each side, with their distance from spot in percent — POSITIVE while spot sits inside the walls, NEGATIVE once breached) plus, since the 2026-12-17 study, the OI-mass corridor events of analysis.options_bands (the fresh-cross EXIT_LOW / EXIT_HIGH / REENTER events with their exit-quality class FLUSH / BREAK / NOISE by the breach depth dev_z in sigma20 units), LEFT JOINed per (underlying, date) onto the base OHLCV frame of the underlying (the response axis). The trigger features (the wall distance one options session back; the corridor event + class + depth) compute at the fetch boundary on the options-VALID subsequence — the sessions with a vol-index row. Universe = the option underlyings on the measured venues (the CFFEX index options at index, the SZSE ETF options at etf — config OPTIONS_UNIVERSE_EXCHANGES)",
  "principles": {
    "observational_flags": "THE 2026-12-15 BREACHES + THE 2026-12-17 RECLAIMS ARE WAIT ROWS, NEVER TRADES: no 2026-12-15 wall event clears the bar in any split (the breach reads ZERO on the house blend against its own price-only controls) and the reclaims measure below the t bar (put reclaim +0.24% t 1.29, 5/7 years, ETF-inverted -1.13 t -2.41), so all four flags emit ungated WAIT rows — the measured evidence recorded as-is (action = wait, is_valid FALSE), excluded from the live tier and the strategy tier by action, read by the compounding pass as side-mapped WINDOW PARTNERS (OBSERVATION_SIDE). Their value is the context flag on the chart and the recorded evidence",
    "breach": "the breach is the wall distance's SIGN FLIP between two consecutive options sessions (inside the walls -> beyond): the close crossing BELOW the put wall (ow_put_breach) or ABOVE the call wall (ow_call_breach); the reclaim is the sign flip BACK inside after a breach (ow_put_reclaim / ow_call_relose — the lifecycle completed); one event per episode (K = 5 out-of-band sessions absorb)",
    "corridor_flush": "THE TRADING GRADUATE (2026-12-17, user-approved promotion): the corridor's EXIT_LOW day graded FLUSH (dev_z >= 1.5 — the breach deeper than 1.5 sigma20) is the capitulation snap-back: 15 index events +1.64% blend 73% hit t 2.34, both halves positive, the forward legs all t >= 2 (5d +1.68, 20d +4.39, 60d +5.78), all fall-trend. The exit-class split IS the signal — the NOISE twin (dev_z < 0.5) CONTINUES (-0.90% t -2.34). ow_exit_flush_low runs the STANDARD gate + pooled path (the CellGate buy bar and the pooled tier judge it every run); depth = the breach depth past the FLUSH bar",
    "corridor_noise": "the EXIT_LOW graded NOISE (dev_z < 0.5) is the sub-fluctuation cross that CONTINUES — index sell-read +0.90% t 2.34 but the continuation is a 5-session effect (the 5d leg t -3.21) and the 60d leg mean-reverts (+3.26 buy), the ETF scope does not confirm: OBSERVATIONAL wait rows + a sell-side OBSERVATION_SIDE window partner, never a trade",
    "measured_out": "the 2026-12-15 study measured out every breach refinement: the breach on a new 20-day low (-0.45% at the blend), the 2026-10 VRP gate (gated +0.07% vs failed -0.04%), big walls (>= 6% of the near-term OI), the wall hold / approach events, expiry pinning (a direct test), GEX sign, PCR extremes, and the persistent wall-position states. The 2026-12-17 study added: the approach x wall-OI defense/abandonment split (the hypothesized separation is absent — the abandoned wall reads mildly POSITIVE as a buy, the opposite of the break-risk lore), the wall-shift events (put-wall-shift-up first day +0.30% t 1.55; the shifted-up STATE +0.30 t 1.31 5/7 years — watch, not a rule), the high-side corridor mirrors (EXIT_HIGH & FLUSH n=5; EXIT_HIGH & NOISE inconsistent between scopes), corridor REENTER (index flat; the ETF readings its 2025 drift), the chain put-OI thrust (event t 1.92 but CLUSTER t 0.02 — within-cluster), the chain call-OI thrust (the best non-graduate: +0.24% t 1.37, clusters +0.49 t 1.77, 6/7 years — watch), the RR25 skew spike (index nothing; the steep-skew-reads-lower direction ETF-only), and every wall/vol state on greedy non-overlap windows (t < 1.9)"
  },
  "sub_signals": {
    "ow_put_breach": {
      "meaning": "The close crosses BELOW the PUT wall — the largest near-term open-interest put strike: the support the options market built gave way. OBSERVATIONAL (wait row): the study's 155 index events read +0.07% on the house blend (48% hit, t 0.41) — no edge at the blend, in any split",
      "trigger": "put_wall_dist_pct < 0 on the session AND >= 0 on the prior options session (analysis.options_wall_gex_stats.put_wall_dist_pct: the put wall strike vs spot, percent); recorded value = the wall distance (%)"
    },
    "ow_call_breach": {
      "meaning": "The close crosses ABOVE the CALL wall — the largest near-term open-interest call strike: the resistance the options market built gave way. OBSERVATIONAL (wait row): the study's 93 index events read +0.07% on the house blend (52% hit, t 0.35) — no edge at the blend; the old family's SELL reading (-0.51% per episode at 20 days) did not hold either",
      "trigger": "call_wall_dist_pct < 0 on the session AND >= 0 on the prior options session (analysis.options_wall_gex_stats.call_wall_dist_pct: the call wall strike vs spot, percent); recorded value = the wall distance (%)"
    },
    "ow_exit_flush_low": {
      "meaning": "TRADING (the 2026-12-17 study's one graduate, user-approved promotion): the OI-mass corridor's EXIT_LOW day graded FLUSH — spot closed below the prior session's corridor bottom (the OI-CDF P25 edge) with a capitulation-grade breach depth (dev_z >= 1.5 sigma20): the flush snaps back. 15 index events +1.64% blend 73% hit t 2.34, both halves positive, 5d +1.68 / 20d +4.39 / 60d +5.78 all t >= 2, ALL fall-trend; the NOISE twin continues (-0.90% t -2.34) — the class split carries the edge. Caveat recorded: the 1.5-year ETF sample reads the 3 events -1.66 (all inside 2026's rolling decline)",
      "trigger": "options_bands.event = 'EXIT_LOW' AND options_bands.exit_class = 'FLUSH' on the options-valid subsequence (dev_z >= OW_EXIT_FLUSH_DEV_Z 1.5); recorded value = the breach depth dev_z (sigma20 z units); depth = dev_z / 1.5 - 1"
    },
    "ow_exit_noise_low": {
      "meaning": "The corridor's EXIT_LOW day graded NOISE (dev_z < 0.5) — the sub-fluctuation cross that CONTINUES in the breach direction: index sell-read +0.90% (t 2.34) but only for ~5 sessions (the 60d leg mean-reverts) and the ETF scope does not confirm. OBSERVATIONAL (wait row) + a sell-side window partner of the compounding pass",
      "trigger": "options_bands.event = 'EXIT_LOW' AND options_bands.exit_class = 'NOISE' on the options-valid subsequence (dev_z < OW_EXIT_NOISE_DEV_Z 0.5); recorded value = the breach depth dev_z (sigma20 z units)"
    },
    "ow_put_reclaim": {
      "meaning": "The close returns ABOVE the PUT wall after a breach — the breached support re-established (the breach lifecycle completed). OBSERVATIONAL (wait row): +0.24% on the house blend (t 1.29, 5/7 years, beats its 20-session-low control +0.03) — below the t bar; INVERTED on the 1.5-year ETF sample (-1.13% t -2.41). A buy-side window partner of the compounding pass",
      "trigger": "put_wall_dist_pct >= 0 on the session AND < 0 on the prior options session; recorded value = the wall distance (%)"
    },
    "ow_call_relose": {
      "meaning": "The close returns BELOW the CALL wall after a breach — the breached resistance re-established. OBSERVATIONAL (wait row): the index reads flat (+0.02%); the ETF reading (+1.21% t 2.82 as a buy) is its 2025 drift. A sell-side window partner of the compounding pass",
      "trigger": "call_wall_dist_pct >= 0 on the session AND < 0 on the prior options session; recorded value = the wall distance (%)"
    }
  }
}$json$::jsonb,
       '2026-12-17'::timestamp
FROM static.label_dim ld
WHERE ld.domain = 'signal_type' AND ld.label = 'options_wall'
ON CONFLICT (signal_type) DO UPDATE
SET document = EXCLUDED.document,
    updated_at = EXCLUDED.updated_at;
