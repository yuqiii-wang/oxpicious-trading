-- cmf — the family knowledge document (see 00_schema.sql).
-- 2026-12-07 seed: the Chaikin Money Flow (the ma-spread money_flow
-- step's analysis.mov_ave_money_flow) as rule cells. Signal type 17;
-- needs turnover + the published high/low (NOT computable on a close +
-- turnover or close-only source).
INSERT INTO static.signal_rules_docs (signal_type, document, updated_at)
SELECT ld.code,
       $json${
  "source": "analysis.mov_ave_money_flow (the ma-spread pipeline's money_flow step), LEFT JOINed per code+sec_type+date onto the base OHLCV frame. The money-flow multiplier MFM = ((close - low) - (high - close)) / (high - low) in [-1, +1] (0 on a published zero-range bar) times turnover = ad_mfv, the day's money flow volume; CMF(N) = sum(ad_mfv) / sum(turnover) over the last N VALID rows, in [-1, +1] — positive = the window's money flowed in at the closes. Volume = trading_amount (成交额). The response measured is the code's own forward blend (the trade is the security, the CMF column is the trigger); the family's universe is the requested codes whose money-flow rows carry BOTH turnover and the published range",
  "sub_signals": {
    "cmf20_cross": {
      "meaning": "The 20-row Chaikin Money Flow crossing a buffer line — BUY crossing UP (money turning net-positive: the closes sit in the upper part of the range on the heavy days), SELL crossing DOWN (exit timing). Each cell picks its better candidate: the zero line (the turn itself) or the +/-0.10 strength line (the cleaner turn — a drift through zero does not count)",
      "trigger": "BUY: cmf_20 > b AND prior cmf_20 <= b for b in {0, +0.10}; SELL: cmf_20 < -b AND prior cmf_20 >= -b. Recorded value = cmf_20, reference = the buffered line, depth = the overshoot / 0.25"
    },
    "cmf20_div": {
      "meaning": "The price / CMF divergence between two consecutive price swing points: BUY a price LOWER low whose CMF holds HIGHER (accumulation under the new low), SELL a price HIGHER high whose CMF is LOWER (distribution under the new high)",
      "trigger": "two consecutive price pivot lows (the extreme of the 3 rows on either side) at most 60 rows apart with price lower at the second and CMF higher — the trigger is the second pivot's confirmation day (3 rows after it, no look-ahead); the mirror at pivot highs for the SELL. Recorded value = the trigger day's CMF, reference = the first pivot's CMF, depth = the CMF gap / 0.10"
    }
  },
  "principles": {
    "pressure": "CMF is the window's net money-flow pressure — how much of its turnover closed in the upper half of the day's range minus the lower half; it typically stays within +/- 0.50 and reads strong beyond +/- 0.25",
    "windows": "the standard 20-row window, counted in VALID rows (a row without the published range or turnover is skipped)",
    "episodes": "one signal per episode, first day, delay 0; K=5 plain absorb on the code's own traded rows",
    "asymmetry": "the SELL side is EXIT TIMING (the equity asymmetry — the sell gate 0, the per-cell evidence judges the exit)",
    "regime": "REGIME-FREE (pooled) + the TREND split",
    "ohlcv_needs": "turnover + the published high/low — the multiplier IS the close's position inside the day's range, so no close-only substitute exists"
  }
}$json$::jsonb,
       '2026-12-07'::timestamp
FROM static.label_dim ld
WHERE ld.domain = 'signal_type' AND ld.label = 'cmf'
ON CONFLICT (signal_type) DO UPDATE
SET document = EXCLUDED.document,
    updated_at = EXCLUDED.updated_at;
