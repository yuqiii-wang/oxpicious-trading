-- Strategy risk runner — the daily closes over each seq's decision span
-- (the price-based drawdown stats), every seq of the pass in ONE query.
-- The per-seq span [lo, hi] = that seq's min / max decision exec_date; a
-- (code, lo, hi) key travels on every row so two seqs of one code with
-- different spans never bleed into each other.
-- Serves strategy/_risks/runner.py (RiskRunner._bulk_load).
-- args:
--   bars_table: fragment — the sec_type's SEC_TYPE_BASIC_STATS_TABLE
--   codes: value text[] — per-seq code
--   lo: value date[] — per-seq span start
--   hi: value date[] — per-seq span end
SELECT p.code, p.lo, p.hi, b.date, b.close AS close_price
FROM unnest({{codes}}::text[], {{lo}}::date[], {{hi}}::date[])
     AS p(code, lo, hi)
JOIN {{bars_table}} b
  ON b.code = p.code
 AND b.date >= p.lo AND b.date <= p.hi
 AND b.close IS NOT NULL
ORDER BY p.code, p.lo, p.hi, b.date
