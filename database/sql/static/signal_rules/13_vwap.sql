-- vwap — the family knowledge document (see 00_schema.sql).
-- 2026-12-07 seed: the rolling / month-anchored Volume Weighted Average
-- Price (the ma-spread money_flow step's analysis.mov_ave_money_flow)
-- as rule cells — the window's volume-weighted average cost against the
-- close. Signal type 15; computable on close + turnover sources (the
-- typical price is the close where the range is not published), the
-- bounce / reject need the published range.
INSERT INTO static.signal_rules_docs (signal_type, document, updated_at)
SELECT ld.code,
       $json${
  "source": "analysis.mov_ave_money_flow (the ma-spread pipeline's money_flow step), LEFT JOINed per code+sec_type+date onto the base OHLCV frame. VWAP(N) = sum(w * TP) / sum(w) over the last N VALID rows with the share-equivalent weight w = turnover / typical price and TP = (high + low + close) / 3 (the close where the range is not published) — it reproduces the textbook sum(TP x shares) / sum(shares) from turnover alone (never sum(TP x turnover), which counts the price level twice); vwap_20_sd is the volume-weighted sigma of TP around vwap_20; vwap_20_dev = (close - vwap_20) / vwap_20_sd. Volume = trading_amount (成交额). The response measured is the code's own forward blend (the trade is the security, the VWAP columns are the trigger); the family's universe is the requested codes whose money-flow rows carry turnover",
  "sub_signals": {
    "vwap20_cross": {
      "meaning": "The close crosses the rolling 20-row VWAP — the ~monthly volume-weighted average cost. BUY crossing UP = the average holder of the window turns into profit (the buyers in control); SELL crossing DOWN = exit timing. Each cell picks its better candidate: any cross, or a cross of a VWAP that is itself RISING / FALLING over 5 rows (the average cost already turning the same way)",
      "trigger": "BUY: close > vwap_20 AND prior close <= prior vwap_20; SELL: close < vwap_20 AND prior close >= prior vwap_20. Recorded value = close / vwap_20 - 1, reference 0, depth = the gap in vwap_20_sd"
    },
    "vwapmo_cross": {
      "meaning": "The same two crosses of the MONTH-ANCHORED VWAP (the same weighted sums since the calendar month's first row — the reference execution desks benchmark against). BUY the cross up / SELL the cross down, the same any / slope candidates",
      "trigger": "BUY: close > vwap_month AND prior close <= prior vwap_month; SELL: close < vwap_month AND prior close >= prior vwap_month. Recorded value = close / vwap_month - 1, reference 0, depth = the gap in vwap_20_sd"
    },
    "vwap20_stretch": {
      "meaning": "The close stretched at least k volume-weighted sigma from the rolling VWAP — BUY below (vwap_20_dev <= -k: the stretched-low reversion), SELL above (>= +k: the stretched high, exit timing). k is a per-cell candidate over {1.5, 2.0, 2.5} (the cell's best gate-passing claim)",
      "trigger": "BUY: vwap_20_dev <= -k; SELL: vwap_20_dev >= +k. Recorded value = vwap_20_dev, reference = -k / +k, depth = the overshoot in sigma"
    },
    "vwap20_bounce": {
      "meaning": "The trend pullback that HOLDS — the prior 3 closes all above a RISING vwap_20, the day's low dips to or through it and the close holds above: the volume-weighted support answered. BUY only",
      "trigger": "vwap_20 rising over 5 rows AND close(-1..-3) > vwap_20(-1..-3) AND low <= vwap_20 AND close > vwap_20, on a row whose source carries the published range (input_mode ohlcv). Recorded value = close / vwap_20 - 1, reference 0, depth = (vwap_20 - low) / vwap_20_sd"
    },
    "vwap20_reject": {
      "meaning": "The mirror at a FALLING vwap_20 — the prior 3 closes all below it, the high pops to or through it and the close holds below: the volume-weighted resistance answered. SELL only (exit timing)",
      "trigger": "vwap_20 falling over 5 rows AND close(-1..-3) < vwap_20(-1..-3) AND high >= vwap_20 AND close < vwap_20, on a row whose source carries the published range (input_mode ohlcv). Recorded value = close / vwap_20 - 1, reference 0, depth = (high - vwap_20) / vwap_20_sd"
    }
  },
  "principles": {
    "average_cost": "VWAP is the window's volume-weighted average price — the level the window's money was actually exchanged at; price above it = the average buyer in profit, below = in loss",
    "windows": "the rolling 20-row VWAP (the daily-bar stand-in for the session VWAP, which degenerates on one bar) and the month-anchored VWAP; counted in VALID rows (a row without turnover is skipped, it never NULLs the rows after it)",
    "bars": "no fixed level anywhere — the line itself is the bar and the band is the code's own volume-weighted sigma",
    "episodes": "one signal per episode, first day, delay 0; K=5 plain absorb on the code's own traded rows",
    "asymmetry": "the SELL sides are EXIT TIMING (the equity asymmetry — the sell gate 0, the per-cell evidence judges the exit)",
    "regime": "REGIME-FREE (pooled) + the TREND split (a rise-trend reclaim and a fall-trend break measure differently)",
    "ohlcv_needs": "turnover for the crosses and the stretch (the typical price is the close where the range is not published); the bounce / reject additionally the published high/low (input_mode ohlcv)"
  }
}$json$::jsonb,
       '2026-12-07'::timestamp
FROM static.label_dim ld
WHERE ld.domain = 'signal_type' AND ld.label = 'vwap'
ON CONFLICT (signal_type) DO UPDATE
SET document = EXCLUDED.document,
    updated_at = EXCLUDED.updated_at;
