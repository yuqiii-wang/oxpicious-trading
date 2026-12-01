-- hedge_pairs — the family knowledge document (see 00_schema.sql).
INSERT INTO static.signal_rules_docs (signal_type, document, updated_at)
SELECT ld.code,
       $json${
  "sub_signals": {
    "hp_entry_trio": {
      "meaning": "All three curves (both legs + the market) in their own RSI capitulation tails the same day — the co-wash; BUY the inverse-vol pair",
      "trigger": "all three curves (both legs + the market) close with RSI(10 or 14) below their own bottom-tail bars the same day (the self-picked window x tail grid {10, 14} x {1, 2, 3, 5, 10, 15, 20}% — at-least populations; the frequency floor's window-major pick, RSI(10) preferred, under the loose gate)"
    },
    "hp_entry_spread": {
      "meaning": "The pair's long-short SPREAD curve (w_a*r_a - w_b*r_b compounded, leg A long / leg B short, no market curve) in its own RSI bottom tail — the classic pairs CONVERGENCE trade; the response axis is the spread value's forward blend (the long-A/short-B PnL)",
      "trigger": "the spread's Wilder RSI(10 or 14) below its own bottom-tail bar (the self-picked window x tail grid {10, 14} x {1, 2, 3, 5, 10, 15, 20}% — at-least populations; the same frequency-floor + loose-gate winner policy as the trio)"
    },
    "hp_exit_trio": {
      "meaning": "The blow-off mirror — all three curves at their RSI exhaustion tails; the MEASURED asymmetry check, never shipped (thin exit timing; tops continue)",
      "trigger": "rsi_a > bar_a(w, p) AND rsi_b > bar_b(w, p) AND rsi_mkt > bar_mkt(w, p), at-least populations over w in {10, 14} x p in {1,2,3,5,10,15,20}"
    },
    "hp_exit_spread": {
      "meaning": "The spread's TOP-TAIL EXIT — the same long-short spread curve at its RSI EXHAUSTION tail (the rotation blow-off): SELL the leader leg A / BUY the laggard leg B, the one-sell-one-buy mirror of the entry (shipped 2026-10-25 evening on the 2024-04-18 diagnosis — the showcase pair's dividend-over-tech blow-off the bottom-only era could never fire)",
      "trigger": "the spread's Wilder RSI(10 or 14) above its own top-tail bar, at-least populations over w in {10, 14} x p in {1,2,3,5,10,15,20} under the per-year coverage floor + loose gate (measured: 44 winners / 850 events, pooled +0.20% t=3.41 6/6 years; the raw-grid negative stands as the honest background — relative strength persists, the edge lives in the per-pair winners)"
    },
    "hp_debt_wash": {
      "meaning": "The DEBT mode's BUY-the-index rule (2026-11-29; the yield-LEVEL refactor and its level re-think 2026-11-30): a broad-market flagship index in its own RSI capitulation tail while its ChinaBond YIELD leg — any curve x tenor of config HP_DEBT_YIELD_LEGS (the treasury curve at 1Y/5Y/10Y/30Y; the 中短期票据 / 城投债 / 二级资本债 / 同业存单 credit curves at 1Y/3Y/5Y) — rallies, under two regime conditions: the LEVEL VETO (the yield more than 10 → 5bp above its trailing-year low — at the all-year low the index is not bought either) and the SEE-SAW ON (the 120-row corr of the index's return with the yield's change > 0 — the two legs actually hedge). THE BOND'S STANCE FOLLOWS THE LEVEL (user-directed 'when local bond yield is low, should consider sell not buy'): the INDEX leg is bought; the BOND leg's action is set by the yield's POSITION in its trailing-year range — SOLD at or below the bottom third (the bond at the expensive end of its range is not bought: BUY index / SELL bond), bought as the hedge above it (BUY index / BUY bond). The response axis is the index leg's own forward blend. Pair code '<index>~<curve>_<tenor>' over the benchmark_broadmarket flagships with PE. Why (temp_scripts/hp_debt_level_matrix_study_2026-11-30.py + hp_debt_rethink_study_2026-11-30.py): the wash's events by the yield's zone — low third 168 events with the index leg +2.78% (hit 76%) but the bond leg only +0.05% (hit 60%); middle 54 with +1.00% / +0.16% (91%); top 31 with +0.80% / +0.21% (100%); across all days the bond's forward return ranks with the level at every horizon (60d +1.04% / 79% at the low end vs +1.59% / 98% at the high end). The axiom holds as a ranking, not as a short: the bond still rises in the low zone in 5 of 6 years, so the sell is the pair's stance and never a stand-alone short rule. The trigger's own evidence (hp_debt_level_seesaw_study_2026-11-30.py): the events removed by the level veto averaged +0.29% (hit 44%) and by the see-saw −0.23%, the kept +2.25% (hit 68%)",
      "trigger": "rsi_a < bar_a(w, p) AND yield_z <= -z (the rally rungs z in {2, 1.5, 1} σ under the trailing 20-row mean; NONE the loosest at-least rung — no rally condition) AND dlo_b > x (the yield's bp above its trailing 252-row low; x the ladder {10, 5}, widest first) AND seesaw_c120 > 0, at-least populations over w in {10, 14} x p in {1,2,3,5}% under the per-year coverage floor + loose gate; the bond leg's member action = sell when pos_b <= HP_DEBT_BOND_SELL_POS (1/3 — the yield's position in its trailing 252-row range), else buy (the engine's selection replayed, temp_scripts/hp_debt_rules_replay4_2026-11-30.py: 56 cells, n=253, +2.16%, hit 72%, 0 events in the autumn-2026 cluster the rally-only rule fired 57 on; about two thirds of the events carry the bond's sell)"
    },
    "hp_debt_witness_yield": {
      "meaning": "The BOND leg's WITNESS record on a hp_debt_wash event (payload vocabulary only, no rule rows behind it): the pair's own yield leg (its code rides the record), its yield-level z against its trailing 20-row mean vs the event's rally rung (at or below the bar on a rally rung; context on the none rung), the regime readings the rule fired under — the yield's bp above its trailing-year low, its POSITION in that range, the pair's see-saw correlation — and the STANCE that position sets: 'sell' at or below the bottom third (the bond is not held — BUY index / SELL bond), 'buy' above it (held as the hedge); the day's yield level of THAT leg rides along",
      "trigger": "record emitted by hp_debt_wash at the event day; its action is the bond leg's stance (sell / buy by the yield's range position); no rule of its own"
    },
    "hp_debt_yield_high": {
      "meaning": "The DEBT mode's BUY-the-bond rule — 'high yield → buy' (2026-11-30): the yield leg turns back BELOW its trailing-year (252-row) 95th-percentile band high after at least 5 rows above it — the bond has sat at its all-year LOW price (yields stretched to their year high) and the yield just turned down: the bond rally starts. BUY the bond leg; the index rides as the pair's other leg (bought with the pair, joining from its own tail when washed). The response axis is the bond leg's own forward blend. The band is point-in-time (the prior day's trailing-window percentiles — the Yield Streaks card's period-252 band without its within-month look-ahead); the state is the card's HIGH yield streak, the trigger its END",
      "trigger": "hi_turn_b: yld > bhi for the 5 prior rows AND yld <= bhi today (bhi = the 95th percentile of the trailing 252 rows, shifted one row) — one candidate, the config bars are the fired bars. Measured UNSELECTED (temp_scripts/hp_debt_rules_replay2_2026-11-30.py section 4): the turn +0.204% blend20 / hit 88% (2022 and 2023 at 100%) against the bond's +0.10% unconditional; the BREAK day itself measures −0.08% (the yield keeps rising first — yield-curve momentum), so the turn and not the break is the trigger; a HIGH streak needs a selloff to the year's highs (2022–2023 and early 2026 in this sample), so no pair meets the >= 1/yr floor and every cell ships as the floor policy's best-candidate fallback"
    },
    "hp_debt_witness_level": {
      "meaning": "The yield curve's WITNESS record on a hp_debt_yield_high event — the leg BOUGHT (payload vocabulary only, no rule rows behind it): the pair's own yield leg at the turn — its yield level vs its trailing-year band high after the HIGH streak — carrying the streak's run, the yield's bp below its year high and the pair's see-saw reading",
      "trigger": "record emitted by hp_debt_yield_high at the event day; no rule of its own"
    }
  }
}$json$::jsonb,
       '2026-11-30 12:00'::timestamp
FROM static.label_dim ld
WHERE ld.domain = 'signal_type' AND ld.label = 'hedge_pairs'
ON CONFLICT (signal_type) DO UPDATE
SET document = EXCLUDED.document,
    updated_at = EXCLUDED.updated_at;
