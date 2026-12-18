-- serves: GET /api/analysis/signals-audit/sides?period=<year>
-- The per-SUB-TYPE buy/sell split for ONE calendar-year period — the
-- Signal Rules Audit page's family table expansion: each standalone
-- sub type's buy and sell EVENT rows in the period (history_signals
-- standalone trading tier) beside the CURRENT rule CELLS per side
-- (signal_rules: the gate-passing trading cells and the veto cells
-- — is_valid FALSE with a real action: the REJECT-tier verdicts and
-- the no-action invalidation rules — whole-history current state,
-- not period-split). A
-- sub type carrying events but no cell any more (or the reverse, a
-- cell whose history was rebuilt) still lists: the two grains ride a
-- FULL JOIN.
-- args:
--   sec_type: value smallint — the audit's security scope (0=etf 1=index 2=stock)
--   period: value int — the calendar year
--   signal_type_decode: fragment — labelDecodeSql("signal_type", "j.signal_type")
--   sub_type_decode: fragment — labelDecodeSql("signal_sub_type", "j.signal_sub_type")
WITH events AS (
    SELECT h.signal_type,
           h.signal_sub_type,
           count(*) FILTER (WHERE h.action = 0)::bigint AS n_buy,
           count(*) FILTER (WHERE h.action = 1)::bigint AS n_sell
    FROM analysis_signals.history_signals h
    WHERE h.sec_type = {{sec_type}}::smallint
      AND h.is_in_portfolio = FALSE
      AND h.confidence >= 0
      AND h.action IN (0, 1)
      AND h.date >= make_date({{period}}::int, 1, 1)
      AND h.date < make_date({{period}}::int + 1, 1, 1)
    GROUP BY h.signal_type, h.signal_sub_type
    UNION ALL
    -- the CUSTOM tier's positive fires (2026-12-16 audit widening;
    -- the -150bp no-action marks stay out)
    SELECT c.signal_type,
           c.signal_sub_type,
           count(*) FILTER (WHERE c.action = 0)::bigint AS n_buy,
           count(*) FILTER (WHERE c.action = 1)::bigint AS n_sell
    FROM analysis_signals.custom_signals c
    WHERE c.sec_type = {{sec_type}}::smallint
      AND c.confidence >= 0
      AND c.action IN (0, 1)
      AND c.date >= make_date({{period}}::int, 1, 1)
      AND c.date < make_date({{period}}::int + 1, 1, 1)
    GROUP BY c.signal_type, c.signal_sub_type
),
cells AS (
    SELECT r.signal_type,
           r.signal_sub_type,
           count(*) FILTER (WHERE r.action = 0 AND r.is_valid)::bigint     AS cells_buy,
           count(*) FILTER (WHERE r.action = 1 AND r.is_valid)::bigint     AS cells_sell,
           count(*) FILTER (WHERE r.action = 0 AND NOT r.is_valid)::bigint AS reject_buy,
           count(*) FILTER (WHERE r.action = 1 AND NOT r.is_valid)::bigint AS reject_sell
    FROM analysis_signals.signal_rules r
    WHERE r.sec_type = {{sec_type}}::smallint
      AND r.is_in_portfolio = FALSE
      AND r.action IN (0, 1)
      -- PLAIN cells only (2026-12-15): a co-fire twin (is_compounding
      -- TRUE) is an evidence variant of its cell — never a second cell
      AND NOT r.is_compounding
    GROUP BY r.signal_type, r.signal_sub_type
    UNION ALL
    -- the CUSTOM tier's rule rows (2026-12-16): the TRADING rules
    -- (sub < 6604) are the pass cells (is_valid = the informational
    -- reading; invalid ones stay out — the tier fires as defined, it
    -- never vetoes); the NO-ACTION tier (sub >= 6604) IS the veto
    -- column — every mark counts on its DECLINED side regardless of
    -- the premise reading
    SELECT r.signal_type,
           r.signal_sub_type,
           count(*) FILTER (WHERE r.action = 0 AND r.is_valid)::bigint AS cells_buy,
           count(*) FILTER (WHERE r.action = 1 AND r.is_valid)::bigint AS cells_sell,
           0::bigint AS reject_buy,
           0::bigint AS reject_sell
    FROM analysis_signals.custom_rules r
    WHERE r.sec_type = {{sec_type}}::smallint
      AND r.signal_sub_type < 6604
    GROUP BY r.signal_type, r.signal_sub_type
    UNION ALL
    SELECT r.signal_type,
           r.signal_sub_type,
           0::bigint AS cells_buy,
           0::bigint AS cells_sell,
           count(*) FILTER (WHERE r.action = 0)::bigint AS reject_buy,
           count(*) FILTER (WHERE r.action = 1)::bigint AS reject_sell
    FROM analysis_signals.custom_rules r
    WHERE r.sec_type = {{sec_type}}::smallint
      AND r.signal_sub_type >= 6604
    GROUP BY r.signal_type, r.signal_sub_type
),
joined AS (
    -- the FULL JOIN keys: a sub type may exist on ONE side only
    SELECT COALESCE(e.signal_type, c.signal_type)       AS signal_type,
           COALESCE(e.signal_sub_type, c.signal_sub_type) AS signal_sub_type,
           COALESCE(e.n_buy, 0)     AS n_buy,
           COALESCE(e.n_sell, 0)    AS n_sell,
           COALESCE(c.cells_buy, 0)   AS cells_buy,
           COALESCE(c.cells_sell, 0)  AS cells_sell,
           COALESCE(c.reject_buy, 0)  AS reject_buy,
           COALESCE(c.reject_sell, 0) AS reject_sell
    FROM events e
    FULL JOIN cells c
      ON c.signal_type = e.signal_type
     AND c.signal_sub_type = e.signal_sub_type
)
SELECT j.signal_type,
       {{signal_type_decode}}   AS signal_type_label,
       j.signal_sub_type,
       {{sub_type_decode}}      AS signal_sub_type_label,
       j.n_buy,
       j.n_sell,
       j.cells_buy,
       j.cells_sell,
       j.reject_buy,
       j.reject_sell
FROM joined j
ORDER BY j.signal_type, j.signal_sub_type
