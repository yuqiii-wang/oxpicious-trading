-- Trends & Regimes day series — the ALIGNMENT rule's underlying: one
-- security's per-date five-leg MA-chain alignment off analysis.
-- mov_ave_spreads_detail (the MA-spread pipeline's core table — IMPORTED
-- verbatim, never recomputed): the ma_alignment state and the 0..5 score it
-- is a pure function of (count of positive legs among price_vs_ma5,
-- ma5_vs_ma20, ma20_vs_ma60, ma60_vs_ma120, ma120_vs_ma252). Both NULL on
-- a row whose MA history is insufficient (ma252 needs 252 rows) — never a
-- verdict. The alignment_state SMALLINT code decodes through
-- static.label_dim 'ma_alignment' at this boundary.
-- Serves GET /api/analysis/signals/trend-regimes/series (the alignment sub type)
-- args:
--   sec_type:          value smallint — static.label_dim 'sec_type' code
--   codes:             value text[] — the security's STORED code forms (a
--                      stock's bare pick = its suffix variants; etf / index /
--                      industry keys are one form)
--   alignment_decode:  fragment — labelDecodeSql("ma_alignment", "s.alignment_state")
    SELECT s.date,
           s.alignment_state,
           {{alignment_decode}} AS alignment_state_label,
           s.alignment_score
    FROM analysis.mov_ave_spreads_detail s
    WHERE s.sec_type = {{sec_type}}::smallint
      AND s.code = ANY({{codes}}::text[])
    ORDER BY s.date
