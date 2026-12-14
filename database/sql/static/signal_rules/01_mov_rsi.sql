-- mov_rsi — the family knowledge document (see 00_schema.sql).
INSERT INTO static.signal_rules_docs (signal_type, document, updated_at)
SELECT ld.code,
       $json${
  "sub_signals": {
    "rsi14_1pct": {
      "meaning": "The deep capitulation — RSI below its own 1% tail",
      "trigger": "rsi_14days < trailing-10y 1% quantile (bottom side, buy) / > 99% quantile (top side, sell)"
    },
    "rsi14_2pct": {
      "meaning": "The 2% tail episode, excluding days already claimed by the 1% tail",
      "trigger": "rsi_14days in its own 2% tail band (nested under the 1% carve)"
    },
    "rsi14_3pct": {
      "meaning": "The shallow 3% tail episode — the widest net, excluding deeper claims",
      "trigger": "rsi_14days in its own 3% tail band (nested under the 2% carve)"
    },
    "rsi10_1pct": {
      "meaning": "The deep capitulation — RSI below its own 1% tail",
      "trigger": "rsi_10days < trailing-10y 1% quantile (bottom side, buy) / > 99% quantile (top side, sell)"
    },
    "rsi10_2pct": {
      "meaning": "The 2% tail episode, excluding days already claimed by the 1% tail",
      "trigger": "rsi_10days in its own 2% tail band (nested under the 1% carve)"
    },
    "rsi10_3pct": {
      "meaning": "The shallow 3% tail episode — the widest net, excluding deeper claims",
      "trigger": "rsi_10days in its own 3% tail band (nested under the 2% carve)"
    },
    "rsi14_fswing": {
      "meaning": "The Wilder failure swing (2026-11-19, the RSI canon study's graduate: +1.78% pooled, hit 73%) — the capitulation that FAILS to make a new price-extreme in RSI space",
      "trigger": "inside an rsi_14days tail3 episode: trough (min RSI within 40 rows) -> bounce high (max RSI within the next 20 rows) -> re-dip HOLDING above the trough -> BUY the first RSI cross back above the bounce high (within 60 rows, min segment 5); BUY-only — rides the same per-code adaptive trailing-10y 3% quantile bar (shift 1)"
    },
    "rsi10_fswing": {
      "meaning": "The Wilder failure swing on the measured-best buy window (2026-11-19: +2.14% pooled, hit 75%)",
      "trigger": "inside an rsi_10days tail3 episode: trough -> bounce high -> re-dip holding above the trough -> BUY the first cross back above the bounce high; BUY-only — same pattern constants and adaptive bars as rsi14_fswing"
    },
    "rsi_squeeze_buy": {
      "meaning": "NO BUY (negative confidence): a bottom-tail breach fired out of a COMPRESSED 60-row close range — the compression -> breakdown premise inverts the pierce-reversion trigger (2026-11-27 noise study: marked +0.43% vs kept +2.09%)",
      "trigger": "a fired bottom-tail BUY day whose 60-row close range (max-min over close) / price < 6%"
    },
    "rsi_quiet_sell": {
      "meaning": "NO SELL (negative confidence): a top-tail breach fired in a VOLATILITY CONTRACTION — a drift, not a blow-off (marked +0.18% vs kept +1.42%)",
      "trigger": "a fired top-tail SELL day whose rv20 sits 60%+ below its own yearly mean (rv20/mean252 - 1 < -0.60, shifted)"
    },
    "rsi_chop_sell": {
      "meaning": "NO SELL (negative confidence): a top-tail breach in a RANGE-BOUND market — oscillation without net travel (Kaufman ER20 < 0.09; marked -0.22% / 44% vs kept +1.44% / 74%)",
      "trigger": "a fired top-tail SELL day whose 20-row Kaufman efficiency ratio < 0.09"
    },
    "rsi_lone_buy": {
      "meaning": "NO BUY (negative confidence): a bottom-tail breach that is the market's ONLY one that day — no participation, an idiosyncratic dip (marked +0.64% / 62% vs +2.08% / 73%)",
      "trigger": "a fired bottom-tail BUY day on which <= 1 index of the run's universe fired the same action (silent below a 100-code universe)"
    }
  }
}$json$::jsonb,
       '2026-10-27'::timestamp
FROM static.label_dim ld
WHERE ld.domain = 'signal_type' AND ld.label = 'mov_rsi'
ON CONFLICT (signal_type) DO UPDATE
SET document = EXCLUDED.document,
    updated_at = EXCLUDED.updated_at;
