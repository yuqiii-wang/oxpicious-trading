-- Oracle — one DEBT series' full pivot-action history from
-- analysis.oracle_signals (sec_type 4 — the ChinaBond curve x tenor
-- yield series; v7 grammar, the action in BOND terms: buy at a yield
-- local high, sell at a yield local low — the pipeline feeds the engine
-- the inverted 1/y yield), one row per graded pivot (confidence NULL while
-- the forward window is unrealized; pivots below the no-action floor
-- are not in the table at all; the ext_* legs carry the next OPPOSITE
-- PLACED pivot, the row's hindsight swing target, NULL at the
-- frontier, ext_price the positive yield). No bars join — the UI's
-- overlay line runs on the curve's own yield series (the debt curves
-- readers serve it: treasury wide table / credit long table). The
-- action decodes through the label index (oracle_action) — no CASE.
-- Serves GET /api/analysis/oracle/series
-- args:
--   codes: value text[] — the 'cgb_10y'-shape series key
--   sec_type: value smallint — LABEL_CODE.sec_type["debt"]
--   action_decode: fragment — labelDecodeSql("oracle_action", "v.action")
    SELECT
      v.date,
      {{action_decode}} AS action,
      v.window_days,
      v.ext_date,
      v.ext_offset,
      v.ext_price,
      v.confidence
    FROM analysis.oracle_signals v
    WHERE v.sec_type = {{sec_type}}
      AND v.code = ANY({{codes}}::text[])
    ORDER BY v.date ASC
