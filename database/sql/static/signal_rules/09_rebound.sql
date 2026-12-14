-- rebound — the family knowledge document (see 00_schema.sql).
-- 2026-10-26 first seed: the drop→rebound→resolution family from the
-- ma-spread rebound study (temp_scripts/ma_spread_rebound_study.py,
-- docs/ma_spread_rebound_study_2026-10-26.md). The PE-conditioned
-- variant half (the is_pe_boosted PK axis) was UNLINKED 2026-11-01
-- (user-directed "keep the pe and ohlcv boosted logic in py, however,
-- offload to unlink from the computation ... delete is pe and ohlcv
-- boosted col as from pk") — the family emits the PLAIN population
-- only; the PE-variant logic stays dormant in
-- analysis/analysis_signals/engines/_pe_boost.
INSERT INTO static.signal_rules_docs (signal_type, document, updated_at)
SELECT ld.code,
       $json${
  "sub_signals": {
    "rebound_capit_60": {
      "meaning": "The close breaks the running trough after a big drop from the trailing-60d high — the capitulation V-bottom",
      "trigger": "close < trough (episode active: dd <= -5%|10% from hi60[t-1])"
    },
    "rebound_capit_252": {
      "meaning": "The close breaks the running trough after a big drop from the trailing-252d high — the deep capitulation",
      "trigger": "close < trough (episode active: dd <= -5%|10% from hi252[t-1])"
    },
    "rebound_fail_60": {
      "meaning": "The rebound stalls within 10% of the last 60d high and rolls over (recovery ratio R in [0.90, 1.0)) — the failed reclaim",
      "trigger": "close < peak x 0.97 with R in [0.90, 1.0)"
    },
    "rebound_fail_252": {
      "meaning": "The failed reclaim of the trailing-252d high — the yearly-anchor stall",
      "trigger": "close < peak x 0.97 with R in [0.90, 1.0)"
    },
    "rebound_reclaim_60": {
      "meaning": "The close reclaims the trailing-60d high after the drop — the full-reclaim continuation",
      "trigger": "close > hi60[t-1] (episode active)"
    },
    "rebound_reclaim_252": {
      "meaning": "The close reclaims the trailing-252d high after the drop — the yearly-anchor reclaim",
      "trigger": "close > hi252[t-1] (episode active)"
    },
    "rebound_squeeze_buy": {
      "meaning": "NO BUY (negative confidence): a capitulation / reclaim trigger fired out of a COMPRESSED 20-row close range (marked -0.01% vs kept +1.31%)",
      "trigger": "a fired capitulation/reclaim BUY day whose 20-row close range (max-min over close) / price < 3%"
    },
    "rebound_volcontr_buy": {
      "meaning": "NO BUY (negative confidence, CAPITULATION sub types only): a trough-break capitulation in a VOLATILITY LULL — rv20 contracted 40%+ against rv60 (marked -1.06% / 29% vs kept +1.17% / 61%); the same lull on reclaim buys is fine — never marked",
      "trigger": "a fired capitulation BUY day whose rv20/rv60 - 1 < -0.40 (shifted)"
    }
  }
}$json$::jsonb,
       '2026-10-27'::timestamp
FROM static.label_dim ld
WHERE ld.domain = 'signal_type' AND ld.label = 'rebound'
ON CONFLICT (signal_type) DO UPDATE
SET document = EXCLUDED.document,
    updated_at = EXCLUDED.updated_at;
