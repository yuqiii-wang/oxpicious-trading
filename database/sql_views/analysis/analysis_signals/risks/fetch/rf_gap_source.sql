-- Risks pipeline (analysis/analysis_signals/risks) — the roof_floor_gap
-- risk type's SOURCE closes: the ma-spread roof/floor anchor table's
-- (code, date) rows at the pipeline's range window period (the
-- Roof/Floor Gaps import — analysis.analysis_signals.risks.steps.
-- roof_floor_gap computes the rolling range position off these closes;
-- today_close is identical across a date's period rows, the period
-- filter just dedupes to one row per (code, date) via the PK prefix).
-- Full history per code: the rolling range window and the trailing
-- rank kernel each need the code's whole trailing context.
-- Serves analysis.analysis_signals.risks (RiskSources.fetch_roof_floor_gap).
-- args:
--   sec_type:  value smallint — 0 etf / 1 index / 2 stock (the scopes
--              the roof_floor_gap type covers)
--   codes:     value text[] — the run's PASSED code scope
--   window:    value int — the range window period (the pipeline's
--              config.GAP_WINDOW; kept in sync by hand)
    SELECT s.code,
           extract(epoch FROM s.date)::float8 AS date_epoch,
           s.today_close::float8 AS close
    FROM analysis.mov_ave_spreads_roof_and_floor_lines s
    WHERE s.sec_type = {{sec_type}}::smallint
      AND s.code = ANY({{codes}}::text[])
      AND s.period = {{window}}::int
    ORDER BY s.code, s.date
