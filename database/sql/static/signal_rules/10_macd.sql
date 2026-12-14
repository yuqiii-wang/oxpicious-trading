-- macd — the family knowledge document (see 00_schema.sql).
-- 2026-10-26 first seed: the classic MACD signal-line crossover as a
-- rule cell (the typical-EMA study's product — the most typical EMA
-- usage is the classic MACD set 12/26/9; the tech_stats tables carry
-- ema12/ema26 since the same day, replacing the nearby non-standard
-- span 10).
INSERT INTO static.signal_rules_docs (signal_type, document, updated_at)
SELECT ld.code,
       $json${
  "source": "macd = ema12 - ema26 READ from stats.{etf,index,stock}_tech_stats (the builds' precomputed typical EMAs, LEFT JOINed per code+date — never a self-customized EMA recompute; the strategy-tier MacdAlgo's source verbatim); signal = EMA9(macd) computes inline (an EMA of the MACD line has no precomputed column); hist = macd - signal; the recorded value is the histogram as pct of close, reference 0.0; the family's incremental-skip horizon is the tech_stats max(date)",
  "sub_signals": {
    "macd_cross_up": {
      "meaning": "The MACD line crosses above its EMA9 signal line — the classic bullish crossover, the momentum turn",
      "trigger": "macd > signal AND prev_macd <= prev_signal (the classic 12/26/9 spans)"
    },
    "macd_cross_dn": {
      "meaning": "The MACD line crosses below its EMA9 signal line — the classic bearish crossover",
      "trigger": "macd < signal AND prev_macd >= prev_signal (the classic 12/26/9 spans)"
    },
    "macd_tiny_cross": {
      "meaning": "NO BUY (negative confidence): a cross-up whose |histogram| is a rounding-scale share of price — the tiny-amplitude cross, the lines barely separated (marked +0.11% vs kept +0.94%)",
      "trigger": "a fired cross-up BUY day whose |hist| / price < 2e-5"
    },
    "macd_quiet_sell": {
      "meaning": "NO SELL (negative confidence): a cross-down fired in a VOLATILITY CONTRACTION — a drift, not a blow-off (marked -0.75% vs kept +0.57%)",
      "trigger": "a fired cross-down SELL day whose rv20 sits 52.5%+ below its own yearly mean (rv20/mean252 - 1 < -0.525, shifted)"
    },
    "macd_panic_sell": {
      "meaning": "NO SELL (negative confidence): a cross-down inside the PANIC WINDOW — vol expanded vs rv60 AND the 60-row move is down or flat, the Daniel-Moskowitz state: MACD lags an exhausted decline, the blend harvests the rebound (marked -1.31% / 30% vs kept +0.56% / 60%)",
      "trigger": "a fired cross-down SELL day with rv20/rv60 - 1 >= 0.40 AND the 60-row close move <= 0 (shifted)"
    }
  }
}$json$::jsonb,
       '2026-10-27'::timestamp
FROM static.label_dim ld
WHERE ld.domain = 'signal_type' AND ld.label = 'macd'
ON CONFLICT (signal_type) DO UPDATE
SET document = EXCLUDED.document,
    updated_at = EXCLUDED.updated_at;
