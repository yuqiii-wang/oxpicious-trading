-- Risks pipeline (analysis/analysis_signals/risks) — the INDUSTRY
-- scope's data-defined roof_floor_gap universe: every industry_id the
-- ma-spread roof/floor lines table covers at sec_type 3 (the pipeline's
-- admission is its own source — industry has no CodeScope base-stats
-- table and no importance ranks, the margin_industry_universe
-- precedent). Reads the (sec_type, date) index over the period-252
-- rows only (~one row-set per industry-date, ~175k rows).
-- Executed by analysis/analysis_signals/risks/fetch.py
-- (RiskSources.fetch_roof_floor_gap_industry_universe).
-- args: none
    SELECT DISTINCT s.code
    FROM analysis.mov_ave_spreads_roof_and_floor_lines s
    WHERE s.sec_type = 3
      AND s.period = 252
    ORDER BY s.code
