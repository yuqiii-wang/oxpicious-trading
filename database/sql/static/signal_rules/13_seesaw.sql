-- seesaw — the family knowledge document (see 00_schema.sql).
-- 2026-12-07 seed: the Stock-Bond See-Saw (股债跷跷板) as standalone
-- rule cells (user-directed "study Stock-Bond See-Saw and implement it
-- to analysis signal short term tech to debt and reversely non-debt
-- as new signal rules"): the flight-to-quality wash — the index in
-- its own RSI bottom-tail capitulation (the mov_rsi bar machinery
-- verbatim) WHILE the code's OWN see-saw gauge is ON (the rolling
-- Pearson corr of its daily return with the 10Y CGB yield change above
-- the gauge bar — the analysis.debt_stock_bond_seesaw /
-- hedge-pairs-DEBT definition). Measured
-- (temp_scripts/seesaw_signal_rules_study{,2}_2026-12-07.py, 10 test
-- indices + the 4 flagships, strict T+1 blends, K=5): the ON gate
-- improves every wash cell (pooled t 2.2-3.3 at > 0); the STRONGER
-- gauge c120 > 0.05 sharpens to t 3.2-3.8 (+1.4..+2.3%); 4/6 years
-- positive — 2022 and 2026 negative (the 2026 leg is the
-- year-low-yield cluster the hedge_pairs LEVEL VETO exists for). The
-- TIME-SHIFTED placebo reads similar or better — the same control
-- result the hedge_pairs wash shipped with (its value: the avoidance +
-- the year count, not a per-day causal lift) — the gate ships as the
-- rule's identity with the evidence stated, never dressed. ALL-BUY
-- (the blow-off sell side measured negative twice in the repo's
-- record — the equity asymmetry). The candidates per cell are the
-- GAUGE LADDER (strongest first: c120>0.05, c120>0, c60>0.05) — the
-- winner self-picked by the measured gate. The reverse direction
-- (equity → bond) lives in the debt scope of Short-Term Movs
-- (analysis.debt_seesaw_signal — the SeesawSignalStep: SELL the bond
-- at the driver blow-off while the yield sits in its bottom-third
-- trailing-year zone [−0.25..−0.36% on 000300, t −3.5..−3.9]; the
-- flight-to-quality bond BUY measured an honest negative; the
-- yield-high turn [+0.204%, t 6.45, hit 88%] is that type's BUY leg).
INSERT INTO static.signal_rules_docs (signal_type, document, updated_at)
SELECT ld.code,
       $json${
  "source": "the index's own closes (the response axis) + the code's Wilder RSI(10/14) and per-code adaptive percentile bars computed at the fetch boundary (the mov_rsi bar machinery — trailing 1260-row quantiles (5y cap), min 252, shifted one row) + the 10Y CGB yield series (stats.debt_treasury.cb_10y) merged by date + the code's OWN see-saw gauge — the rolling Pearson corr of (daily return, Δyield bp) over the trailing windows (the debt_stock_bond_seesaw definition through the shared corr_from_running_sums; NULL below half the headline window of pairs). Universe INDEX-ONLY (etf/stock resolve empty and skip); not live-wired (the breach check has no yield-corr machinery)",
  "sub_signals": {
    "ss10_1pct": {
      "meaning": "RSI(10) below its own trailing-5y bottom-1% adaptive bar while the code's see-saw gauge is ON (corr of the code's daily return with the 10Y yield change above the gauge bar — the flight-to-quality wash: a market-wide de-risking, not the code's own story). ALL-BUY; at-least tail population (a deeper wash also fires here — no nested carve, the hedge-trio precedent for monotone per-tail conditions). The winning gauge candidate rides bar_def (c120>0.05 / c120>0 / c60>0.05)",
      "trigger": "rsi_10days < its trailing-1260d bottom-1% quantile (shifted one row) AND ss_c{gauge_window} > gauge_min_corr; measured evidence: pooled t 2.2-3.8, 4/6 years positive (2022/2026 negative — stated, never dressed)"
    },
    "ss10_2pct": {
      "meaning": "The same see-saw-gated wash at the wider bottom-2% tail (at-least — claims the 1% days too)",
      "trigger": "rsi_10days < its trailing-1260d bottom-2% quantile (shifted) AND the see-saw gauge ON"
    },
    "ss10_3pct": {
      "meaning": "The see-saw-gated wash at the bottom-3% tail (at-least)",
      "trigger": "rsi_10days < its trailing-1260d bottom-3% quantile (shifted) AND the see-saw gauge ON"
    },
    "ss10_5pct": {
      "meaning": "The see-saw-gated wash at the widest bottom-5% tail (at-least)",
      "trigger": "rsi_10days < its trailing-1260d bottom-5% quantile (shifted) AND the see-saw gauge ON"
    },
    "ss14_1pct": {
      "meaning": "The classic Wilder RSI(14) window — the see-saw-gated wash at the bottom-1% tail (at-least); the study's strongest pooled cell at c120>0 (+1.86% t 3.33)",
      "trigger": "rsi_14days < its trailing-1260d bottom-1% quantile (shifted) AND the see-saw gauge ON"
    },
    "ss14_2pct": {
      "meaning": "The RSI(14) wash at the bottom-2% tail (at-least)",
      "trigger": "rsi_14days < its trailing-1260d bottom-2% quantile (shifted) AND the see-saw gauge ON"
    },
    "ss14_3pct": {
      "meaning": "The RSI(14) wash at the bottom-3% tail (at-least)",
      "trigger": "rsi_14days < its trailing-1260d bottom-3% quantile (shifted) AND the see-saw gauge ON"
    },
    "ss14_5pct": {
      "meaning": "The RSI(14) wash at the widest bottom-5% tail (at-least)",
      "trigger": "rsi_14days < its trailing-1260d bottom-5% quantile (shifted) AND the see-saw gauge ON"
    }
  }
}$json$::jsonb,
       '2026-12-07'::timestamp
FROM static.label_dim ld
WHERE ld.domain = 'signal_type' AND ld.label = 'seesaw'
ON CONFLICT (signal_type) DO UPDATE
SET document = EXCLUDED.document,
    updated_at = EXCLUDED.updated_at;
