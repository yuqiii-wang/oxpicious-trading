-- The custom rules tier's POSITIVE fires per (code, date), both sides
-- counted — the strategy's `custom` signal family: the GATE KERNEL's
-- today-only input (strategy/factors_and_algos/_custom/algo.py; it is
-- never accumulated into the history lag kernels).
-- analysis_signals.custom_signals is the Signals Custom page's event
-- history. Its NEGATIVE-confidence rows — the NO-ACTION rules, NO BUY /
-- NO SELL — are advice AGAINST an action, never replayable trades, and
-- stay out (the history_signals pickup convention). A day may carry
-- both sides (a legal buy + sell pair), so this is a per-side COUNT
-- aggregate joined on the day: which side wins is a conditional the
-- fetch nets in Python, never a CASE here. Each side's evidence columns
-- come from ONE row — that side's lowest signal_sub_type code (the
-- history_signals pickup's representative-rule convention).
-- The primary key (code, sec_type, signal_type, signal_sub_type, date,
-- action) serves the scope: the code set partitions and seeks it.
-- args:
--   sec_type_code: value int — the scope's static.label_dim 'sec_type' code
--   buy_code: value int — the static.label_dim 'action' code of buy
--   sell_code: value int — the static.label_dim 'action' code of sell
--   codes: value text[] — the run's PASSED scope (_common.code_scope.CodeScope), never a stored list
WITH buys AS (
    SELECT c.code, c.date,
           count(*)::int AS n_buy,
           (array_agg(c.signal_sub_type ORDER BY c.signal_sub_type))[1]
               AS buy_sub_type,
           (array_agg(c.signal ORDER BY c.signal_sub_type))[1]
               AS buy_signal,
           (array_agg(c.signal_reference ORDER BY c.signal_sub_type))[1]
               AS buy_reference,
           (array_agg(c.confidence ORDER BY c.signal_sub_type))[1]
               AS buy_confidence
    FROM analysis_signals.custom_signals c
    WHERE c.sec_type = {{sec_type_code}}::smallint
      AND c.action = {{buy_code}}::smallint
      AND c.confidence >= 0
      AND c.code = ANY({{codes}}::text[])
    GROUP BY c.code, c.date
), sells AS (
    SELECT c.code, c.date,
           count(*)::int AS n_sell,
           (array_agg(c.signal_sub_type ORDER BY c.signal_sub_type))[1]
               AS sell_sub_type,
           (array_agg(c.signal ORDER BY c.signal_sub_type))[1]
               AS sell_signal,
           (array_agg(c.signal_reference ORDER BY c.signal_sub_type))[1]
               AS sell_reference,
           (array_agg(c.confidence ORDER BY c.signal_sub_type))[1]
               AS sell_confidence
    FROM analysis_signals.custom_signals c
    WHERE c.sec_type = {{sec_type_code}}::smallint
      AND c.action = {{sell_code}}::smallint
      AND c.confidence >= 0
      AND c.code = ANY({{codes}}::text[])
    GROUP BY c.code, c.date
)
SELECT coalesce(b.code, s.code) AS code,
       coalesce(b.date, s.date) AS date,
       coalesce(b.n_buy, 0)::int AS n_buy,
       coalesce(s.n_sell, 0)::int AS n_sell,
       b.buy_sub_type, b.buy_signal, b.buy_reference, b.buy_confidence,
       s.sell_sub_type, s.sell_signal, s.sell_reference, s.sell_confidence
FROM buys b
FULL OUTER JOIN sells s
  ON b.code = s.code AND b.date = s.date
