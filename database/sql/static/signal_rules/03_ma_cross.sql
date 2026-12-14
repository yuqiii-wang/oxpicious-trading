-- ma_cross — the family knowledge document (see 00_schema.sql).
INSERT INTO static.signal_rules_docs (signal_type, document, updated_at)
SELECT ld.code,
       $json${
  "sub_signals": {
    "ma20_cross": {
      "meaning": "The MA20 reclaim — the first close back above MA20, conditioned on the cross excess (the signed discount at the last below-day); the engine picks the excess bar per (code, trend) from {1, 2, 3}%",
      "trigger": "gap20 >= 0 today, gap20 < 0 yesterday, yesterday's gap <= the cell's excess bar"
    },
    "ma60_cross": {
      "meaning": "The MA60 reclaim — the same conditioned reclaim on the intermediate window",
      "trigger": "gap60 >= 0 today, gap60 < 0 yesterday, yesterday's gap <= the cell's excess bar"
    },
    "ma20_retest": {
      "meaning": "The failed rally / double top — an MA20 breakdown that closes a re-test rally whose above-episode started within 20 traded days of the previous episode's end",
      "trigger": "first close below MA20 after a short-gap above-run (episode gap <= 20 traded days)"
    },
    "ma120_gap": {
      "meaning": "The raw-gap band breach below MA120 (the Bollinger band-breach architecture on the raw gap axis); the engine picks the gap bar per (code, trend) from {3, 5, 8}%",
      "trigger": "gap120 <= the cell's gap bar"
    },
    "ma252_gap": {
      "meaning": "The raw-gap band breach below the YEAR window MA252 — the deepest-trend discount; the engine picks the gap bar per (code, trend) from {3, 5, 8}%",
      "trigger": "gap252 <= the cell's gap bar"
    },
    "ma_quiet_sell": {
      "meaning": "NO SELL (negative confidence): a failed-rally (ma20_retest) sell fired in a VOLATILITY CONTRACTION — a drift, not a blow-off (marked -0.37% / 52% vs kept +0.53% / 58%)",
      "trigger": "a fired ma20_retest SELL day whose rv20 sits 57.5%+ below its own yearly mean (rv20/mean252 - 1 < -0.575, shifted)"
    },
    "ma_thin_turnover_buy": {
      "meaning": "NO BUY, DORMANT (negative confidence): a ma252_gap deep-gap trigger on THIN TURNOVER — no participants behind the gap (marked +0.06% / 51% vs kept +1.84% / 67%). Dormant since the 2026-11-27 rebuild: its scope sub types stopped passing the family gate",
      "trigger": "a fired ma252_gap BUY day whose amt_ratio (day amount / its 252d turnover MA) < 0.70"
    }
  }
}$json$::jsonb,
       '2026-10-27'::timestamp
FROM static.label_dim ld
WHERE ld.domain = 'signal_type' AND ld.label = 'ma_cross'
ON CONFLICT (signal_type) DO UPDATE
SET document = EXCLUDED.document,
    updated_at = EXCLUDED.updated_at;
