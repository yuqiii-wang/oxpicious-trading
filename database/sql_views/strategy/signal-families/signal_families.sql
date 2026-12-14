-- The Singleton Strategy SIGNAL TAGS menu: the analysis signal families
-- with recorded trigger events for the sec_type — the families whose
-- events a strategy run can pick up (the 2026-11-07 signals-picked-up
-- refactor: the strategy tier NEVER detects, it only replays these
-- events). The menu is DATA-DRIVEN: a family appears once its events
-- exist.
-- Two event tables feed it: analysis_signals.history_signals (the
-- standalone-tier families) and, since 2026-12-13 (user-directed "add
-- custom signal to gate kernel"), analysis_signals.custom_signals — the
-- Signals Custom page's rules as the `custom` family, which joins a
-- mixed portfolio's GATE KERNEL at t only (never a history lag input).
-- The stored sec_type / signal_type / action columns are SMALLINT label
-- codes — the filter carries the codes, the response decodes the family
-- name back to the label the UI/Python algo names speak.
-- Serves GET /api/strategy/singleton/signal-families.
-- args:
--   signal_type_decode: fragment — labelDecodeSql("signal_type", "h.signal_type")
--   sec_type_code: fragment — LABEL_CODE.sec_type[secType]
--   wait_code: fragment — LABEL_CODE.action.wait
--   hedge_pairs_code: fragment — LABEL_CODE.signal_type.hedge_pairs
WITH events AS (
    SELECT h.signal_type, h.code, h.date
    FROM analysis_signals.history_signals h
    WHERE h.sec_type = {{sec_type_code}}
      -- standalone tier only: the TRUE tier fires inside its portfolio
      -- coordination, never as a standalone strategy signal
      AND h.is_in_portfolio = FALSE
      -- wait rows are observational only (never picked up by a strategy);
      -- NEGATIVE-confidence rows (the 2026-11-16 REJECT tier, engines/
      -- reject.py) are advice AGAINST the action — not replayable trades
      AND h.action <> {{wait_code}}
      AND h.confidence >= 0
      -- hedge_pairs is the PORTFOLIO family: its events sit at composite
      -- pair codes with no basic_stats OHLC series — not a standalone tag
      AND h.signal_type <> {{hedge_pairs_code}}
    UNION ALL
    -- the custom rules' POSITIVE fires, one row per fire (the family's
    -- own NO-ACTION rows carry a negative confidence and stay out)
    SELECT c.signal_type, c.code, c.date
    FROM analysis_signals.custom_signals c
    WHERE c.sec_type = {{sec_type_code}}
      AND c.confidence >= 0
)
SELECT {{signal_type_decode}} AS name,
       count(*)::int AS n_events,
       count(DISTINCT h.code)::int AS n_codes,
       max(h.date) AS latest_date
FROM events h
GROUP BY h.signal_type
ORDER BY name
