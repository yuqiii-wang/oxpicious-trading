-- ad — the family knowledge document (see 00_schema.sql).
-- 2026-12-07 seed: the Accumulation/Distribution line (the ma-spread
-- money_flow step's analysis.mov_ave_money_flow) as rule cells. Signal
-- type 18; needs turnover + the published high/low (NOT computable on a
-- close + turnover or close-only source).
INSERT INTO static.signal_rules_docs (signal_type, document, updated_at)
SELECT ld.code,
       $json${
  "source": "analysis.mov_ave_money_flow (the ma-spread pipeline's money_flow step), LEFT JOINed per code+sec_type+date onto the base OHLCV frame. ad_mfv = the day's money flow volume (the multiplier ((close - low) - (high - close)) / (high - low) times turnover); the A/D LINE is its running total — rebuilt in-engine as the per-code cumsum because its level depends on where the history starts (the table stores the increments and the anchor-free oscillator only); ad_osc = the Chaikin oscillator EMA3 - EMA10 of the line, read in units of its own trailing 60-row mean |ad_osc|. Volume = trading_amount (成交额). The response measured is the code's own forward blend (the trade is the security, the A/D readings are the trigger); the family's universe is the requested codes whose money-flow rows carry BOTH turnover and the published range",
  "sub_signals": {
    "ad_div": {
      "meaning": "The price / A-D-line divergence between two consecutive price swing points: BUY a price LOWER low whose line holds HIGHER (accumulation under the new low — the volume-weighted flow did not confirm the price break), SELL a price HIGHER high whose line is LOWER (distribution under the new high)",
      "trigger": "two consecutive price pivot lows (the extreme of the 3 rows on either side) at most 60 rows apart with price lower at the second and the line higher — the trigger is the second pivot's confirmation day (3 rows after it, no look-ahead); the mirror at pivot highs for the SELL. Recorded value = the line's change from the first pivot at the trigger day, in flow units (the trailing mean |ad_mfv| x 20; reference 0), depth = the pivots' line gap in flow units"
    },
    "ad_osc_cross": {
      "meaning": "The Chaikin oscillator (EMA3 - EMA10 of the line — the money-flow momentum) crossing a buffer in its own normalized units. BUY crossing UP (the flow momentum turning positive; candidates: 0 — the turn itself / +0.5 — the confirmed turn), SELL crossing DOWN (exit timing)",
      "trigger": "BUY: ad_osc / trailing-mean-|ad_osc| > b AND its prior value <= b for b in {0, +0.5}; SELL: the mirrored cross below -b. Recorded value = the normalized oscillator, reference = the buffered line, depth = the overshoot"
    },
    "ad_mismatch": {
      "meaning": "The line's 20-row change against the price's own 20-row change — BUY the line RISING at least z flow units while the price did not rise (stealth accumulation under a flat-to-falling price; candidates z over {0.25, 0.5}), SELL the line FALLING while the price did not fall (distribution under a flat-to-rising price)",
      "trigger": "BUY: (line - line 20 rows ago) / (trailing mean |ad_mfv| x 20) >= z AND close / close 20 rows ago - 1 <= 0; SELL: the mirrored pair. Recorded value = the normalized line change, reference = +/-z, depth = the overshoot"
    }
  },
  "principles": {
    "line": "the A/D line adds each day's multiplier-weighted volume — a cumulative measure of whether volume is flowing into (accumulation) or out of (distribution) the security; only its CHANGES and divergences are meaningful, never its level",
    "episodes": "one signal per episode, first day, delay 0; K=5 plain absorb on the code's own traded rows",
    "asymmetry": "the SELL sides are EXIT TIMING (the equity asymmetry — the sell gate 0, the per-cell evidence judges the exit)",
    "regime": "REGIME-FREE (pooled) + the TREND split",
    "ohlcv_needs": "turnover + the published high/low — the multiplier IS the close's position inside the day's range, so no close-only substitute exists"
  }
}$json$::jsonb,
       '2026-12-07'::timestamp
FROM static.label_dim ld
WHERE ld.domain = 'signal_type' AND ld.label = 'ad'
ON CONFLICT (signal_type) DO UPDATE
SET document = EXCLUDED.document,
    updated_at = EXCLUDED.updated_at;
